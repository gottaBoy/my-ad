#ifndef CARLA_OWNER_ADMISSION_H
#define CARLA_OWNER_ADMISSION_H

#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <limits>
#include <memory>
#include <mutex>
#include <thread>
#include <utility>

// Host lifetime control only: no queue, worker, resource pointer, or API result.
namespace carla_owner {

enum class Lifecycle { Open, Closing, Closed };
enum class Rejection {
  None, Closed, Poisoned, StaleIdentity, StaleGeneration, ProducerClosed,
  InvalidProducer, InvalidPhase, Abandoned
};
enum class RetirementKind { Leader, Nested, AlreadyClosed, Unsafe };

struct Key {
  std::uint64_t identity = 0;
  std::uint64_t generation = 0;
};

namespace detail {

[[noreturn]] inline void invariant_failure() { std::abort(); }
inline void require(bool value) {
  if (!value) invariant_failure();  // Deliberately remains active under NDEBUG.
}

inline std::uint64_t next_identity() {
  static std::atomic<std::uint64_t> serial{1};
  const auto result = serial.fetch_add(1, std::memory_order_relaxed);
  require(result != 0 && result != std::numeric_limits<std::uint64_t>::max());
  return result;
}

struct State {
  explicit State(std::uint64_t generation)
      : key{next_identity(), generation} { require(generation != 0); }
  const Key key;
  std::mutex mutex;
  std::condition_variable cv;
  Lifecycle lifecycle = Lifecycle::Open;
  bool poisoned = false;
  bool abandoned = false;
  std::size_t active = 0;
  std::size_t retirement_waiters = 0;
  std::thread::id retiring_thread;
  bool retirement_ready = false;
  std::size_t nested_retirements = 0;
  bool destruction_started = false;
  bool destruction_finished = false;
};

struct ProducerState {
  bool open = true;  // Protected by the associated State::mutex.
};

enum class Phase { Entered, Access, Committed, ResultReady, Declined, Finished };

}  // namespace detail

class Gate;

class Producer {
 public:
  Producer() = default;
  explicit operator bool() const { return producer_ != nullptr; }
  void close() const {
    if (!state_) return;
    std::lock_guard<std::mutex> lock(state_->mutex);
    producer_->open = false;
  }

 private:
  std::shared_ptr<detail::State> state_;
  std::shared_ptr<detail::ProducerState> producer_;
  friend class Gate;
};

// Move-only and confined to one caller. Moving transfers the outer operation.
// After access, finish() is mandatory, including explicit no-result cleanup.
class Token {
 public:
  Token() = default;
  Token(Token&& other) noexcept { take(other); }
  Token& operator=(Token&& other) noexcept {
    if (this != &other) {
      release();
      take(other);
    }
    return *this;
  }
  Token(const Token&) = delete;
  Token& operator=(const Token&) = delete;
  ~Token() { release(); }

  explicit operator bool() const { return state_ != nullptr; }
  Rejection rejection() const { return rejection_; }

  bool first_access() {
    if (!state_) return false;
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (phase_ != detail::Phase::Entered) return invalid_phase();
    if (state_->abandoned) return decline(Rejection::Abandoned);
    if (state_->lifecycle != Lifecycle::Open) return decline(Rejection::Closed);
    if (state_->poisoned) return decline(Rejection::Poisoned);
    phase_ = detail::Phase::Access;
    return true;
  }

  // Used once, immediately before an irrevocable synchronous backend decision.
  // An existing access permission survives Closing; poison forbids new commits.
  bool commit_backend() {
    if (!state_) return false;
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (phase_ != detail::Phase::Access) return invalid_phase();
    if (state_->abandoned) return decline(Rejection::Abandoned);
    if (state_->poisoned) return decline(Rejection::Poisoned);
    phase_ = detail::Phase::Committed;
    return true;
  }

  void backend_returned() {
    detail::require(state_ && phase_ == detail::Phase::Committed);
    phase_ = detail::Phase::ResultReady;
  }

  void poison() const {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    state_->poisoned = true;
  }

  // Call after consume/publication or no-result cleanup. This does not release
  // admission: the destructor also covers return construction and local owners.
  void finish() {
    detail::require(state_ &&
                    (phase_ == detail::Phase::Access ||
                     phase_ == detail::Phase::ResultReady ||
                     phase_ == detail::Phase::Declined));
    phase_ = detail::Phase::Finished;
  }

 private:
  explicit Token(Rejection reason) : rejection_(reason) {}
  explicit Token(std::shared_ptr<detail::State> state) : state_(std::move(state)) {}
  bool decline(Rejection reason) {
    rejection_ = reason;
    phase_ = detail::Phase::Declined;
    return false;
  }
  bool invalid_phase() {
    rejection_ = Rejection::InvalidPhase;
    return false;
  }
  void take(Token& other) {
    state_ = std::move(other.state_);
    phase_ = other.phase_;
    rejection_ = other.rejection_;
  }
  void release() {
    if (!state_) return;
    auto state = std::move(state_);
    std::lock_guard<std::mutex> lock(state->mutex);
    detail::require(state->active != 0);
    if (phase_ != detail::Phase::Entered && phase_ != detail::Phase::Finished) {
      state->abandoned = true;
      state->lifecycle = Lifecycle::Closing;
    }
    --state->active;
    state->cv.notify_all();
  }
  std::shared_ptr<detail::State> state_;
  detail::Phase phase_ = detail::Phase::Entered;
  Rejection rejection_ = Rejection::None;
  friend class Gate;
};

// A logical teardown reservation, never a held mutex. The leader must retain it
// through teardown and finish explicitly; followers cannot perform teardown.
class Retirement {
 public:
  Retirement() = default;
  Retirement(Retirement&& other) noexcept
      : state_(std::move(other.state_)), kind_(other.kind_),
        finished_(other.finished_) {}
  Retirement(const Retirement&) = delete;
  Retirement& operator=(const Retirement&) = delete;
  Retirement& operator=(Retirement&&) = delete;
  ~Retirement() {
    if (state_ && !finished_ &&
        (kind_ == RetirementKind::Leader || kind_ == RetirementKind::Nested)) {
      std::lock_guard<std::mutex> lock(state_->mutex);
      state_->abandoned = true;
      state_->lifecycle = Lifecycle::Closing;
      state_->cv.notify_all();
    }
  }
  RetirementKind kind() const { return kind_; }
  bool may_teardown() const {
    if (!state_) return false;
    std::lock_guard<std::mutex> lock(state_->mutex);
    return may_teardown_locked();
  }

  // The normal Shutdown -> Destroy recursion uses the same reservation and
  // destruction ledger; a concurrent direct Destroy is a waiting follower.
  bool begin_owner_destruction() {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    require_owner();
    if (state_->destruction_finished) return false;
    detail::require(!state_->destruction_started);
    state_->destruction_started = true;
    return true;
  }
  void end_owner_destruction() {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    require_owner();
    detail::require(state_->destruction_started && !state_->destruction_finished);
    state_->destruction_finished = true;
  }
  void finish() {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    require_owner();
    detail::require(!finished_ &&
                    (!state_->destruction_started || state_->destruction_finished));
    finished_ = true;
    if (kind_ == RetirementKind::Leader) {
      detail::require(state_->nested_retirements == 0);
      state_->lifecycle = Lifecycle::Closed;
      state_->cv.notify_all();
    } else {
      detail::require(state_->nested_retirements != 0);
      --state_->nested_retirements;
    }
  }

 private:
  Retirement(std::shared_ptr<detail::State> state, RetirementKind kind)
      : state_(std::move(state)), kind_(kind) {}
  bool may_teardown_locked() const {
    return state_ &&
           (kind_ == RetirementKind::Leader || kind_ == RetirementKind::Nested) &&
           !finished_ && !state_->abandoned &&
           state_->lifecycle == Lifecycle::Closing &&
           state_->retirement_ready && state_->active == 0 &&
           state_->retiring_thread == std::this_thread::get_id();
  }
  void require_owner() const { detail::require(may_teardown_locked()); }
  std::shared_ptr<detail::State> state_;
  RetirementKind kind_ = RetirementKind::Unsafe;
  bool finished_ = false;
  friend class Gate;
};

struct Snapshot {
  Lifecycle lifecycle;
  bool poisoned;
  bool abandoned;
  std::size_t active;
  std::size_t retirement_waiters;
  bool destruction_finished;
};

// Copies share ONE stable state. A Device captures its copy at construction;
// teardown need not dereference the RHI or an owner to look up admission.
class Gate {
 public:
  explicit Gate(std::uint64_t generation) : state_(std::make_shared<detail::State>(generation)) {}
  Key key() const { return state_->key; }

  Producer register_producer() const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (state_->lifecycle != Lifecycle::Open || state_->poisoned || state_->abandoned) return {};
    Producer producer;
    producer.state_ = state_;
    producer.producer_ = std::make_shared<detail::ProducerState>();
    return producer;
  }

  Token enter(Key expected, const Producer& producer) const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (expected.identity != state_->key.identity) return Token(Rejection::StaleIdentity);
    if (expected.generation != state_->key.generation) return Token(Rejection::StaleGeneration);
    if (producer.state_ != state_ || !producer.producer_) return Token(Rejection::InvalidProducer);
    if (state_->abandoned) return Token(Rejection::Abandoned);
    if (state_->lifecycle != Lifecycle::Open) return Token(Rejection::Closed);
    if (state_->poisoned) return Token(Rejection::Poisoned);
    if (!producer.producer_->open) return Token(Rejection::ProducerClosed);
    ++state_->active;
    return Token(state_);
  }

  void poison() const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    state_->poisoned = true;
  }

  Retirement retire() const {
    std::unique_lock<std::mutex> lock(state_->mutex);
    if (state_->abandoned) return Retirement(state_, RetirementKind::Unsafe);
    if (state_->lifecycle == Lifecycle::Closed) {
      return Retirement(state_, RetirementKind::AlreadyClosed);
    }
    if (state_->lifecycle == Lifecycle::Open) {
      state_->lifecycle = Lifecycle::Closing;
      state_->retiring_thread = std::this_thread::get_id();
      state_->cv.notify_all();
    } else if (state_->retiring_thread == std::this_thread::get_id()) {
      detail::require(state_->retirement_ready);
      ++state_->nested_retirements;
      return Retirement(state_, RetirementKind::Nested);
    } else {
      ++state_->retirement_waiters;
      state_->cv.notify_all();
      state_->cv.wait(lock, [this] {
        return state_->lifecycle == Lifecycle::Closed || state_->abandoned;
      });
      --state_->retirement_waiters;
      return Retirement(state_, state_->abandoned ? RetirementKind::Unsafe
                                                 : RetirementKind::AlreadyClosed);
    }
    state_->cv.wait(lock, [this] { return state_->active == 0 || state_->abandoned; });
    if (state_->abandoned) return Retirement(state_, RetirementKind::Unsafe);
    state_->retirement_ready = true;
    return Retirement(state_, RetirementKind::Leader);
  }

  Snapshot snapshot() const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    return snapshot_locked();
  }

  bool owns_drained_retirement() const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    return state_->lifecycle == Lifecycle::Closing &&
           state_->retirement_ready && !state_->abandoned && state_->active == 0 &&
           state_->retiring_thread == std::this_thread::get_id();
  }

  // Observation only, also useful to CPU tests without timing/sleep races.
  void wait_for_closing() const {
    std::unique_lock<std::mutex> lock(state_->mutex);
    state_->cv.wait(lock, [this] { return state_->lifecycle != Lifecycle::Open; });
  }
  void wait_for_retirement_waiters(std::size_t count) const {
    std::unique_lock<std::mutex> lock(state_->mutex);
    state_->cv.wait(lock, [this, count] { return state_->retirement_waiters >= count; });
  }

 private:
  Snapshot snapshot_locked() const {
    return {state_->lifecycle, state_->poisoned, state_->abandoned,
            state_->active, state_->retirement_waiters, state_->destruction_finished};
  }
  const std::shared_ptr<detail::State> state_;
};

}  // namespace carla_owner

#endif
