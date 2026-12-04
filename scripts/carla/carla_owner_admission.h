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
enum class CleanupStage { Pending, Running, Complete };
enum class CleanupStep { Run, Done, Rejected };
enum class CleanupOutcome { Incomplete, Complete, Unrecoverable };
enum class CleanupFailure {
  None, AbandonedOperation, UnfinishedRetirement, DirectDestroyBeforeRhiCleanup,
  ReentrantRhiCleanup, InvalidStageOrder, OutstandingNestedRetirement,
  IncompleteCleanup, OperationFailed
};

inline const char* cleanup_failure_reason(CleanupFailure failure) {
  switch (failure) {
    case CleanupFailure::None: return "none";
    case CleanupFailure::AbandonedOperation: return "admitted operation unfinished";
    case CleanupFailure::UnfinishedRetirement: return "retirement unfinished";
    case CleanupFailure::DirectDestroyBeforeRhiCleanup:
      return "direct Destroy requires live-device RHI resource release, sampler cleanup and Prepare first";
    case CleanupFailure::ReentrantRhiCleanup: return "reentrant RHI cleanup";
    case CleanupFailure::InvalidStageOrder: return "invalid cleanup stage order";
    case CleanupFailure::OutstandingNestedRetirement: return "nested retirement unfinished";
    case CleanupFailure::IncompleteCleanup: return "whole RHI cleanup unfinished";
    case CleanupFailure::OperationFailed: return "cleanup operation failed";
  }
  return "unknown cleanup failure";
}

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
  CleanupStage rhi_device_cleanup = CleanupStage::Pending;
  CleanupStage device_destruction = CleanupStage::Pending;
  CleanupStage rhi_tail = CleanupStage::Pending;
  CleanupFailure cleanup_failure = CleanupFailure::None;
};

inline void fail_cleanup_locked(State& state, CleanupFailure failure) {
  require(failure != CleanupFailure::None);
  if (state.cleanup_failure == CleanupFailure::None) state.cleanup_failure = failure;
  state.abandoned = true;
  state.lifecycle = Lifecycle::Closing;
  state.cv.notify_all();
}

inline bool cleanup_complete_locked(const State& state) {
  return state.rhi_device_cleanup == CleanupStage::Complete &&
         state.device_destruction == CleanupStage::Complete &&
         state.rhi_tail == CleanupStage::Complete;
}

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
      detail::fail_cleanup_locked(*state, CleanupFailure::AbandonedOperation);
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
        finished_(other.finished_), running_stage_(other.running_stage_) {}
  Retirement(const Retirement&) = delete;
  Retirement& operator=(const Retirement&) = delete;
  Retirement& operator=(Retirement&&) = delete;
  ~Retirement() {
    if (state_ && !finished_ &&
        (kind_ == RetirementKind::Leader || kind_ == RetirementKind::Nested)) {
      std::lock_guard<std::mutex> lock(state_->mutex);
      detail::fail_cleanup_locked(*state_, CleanupFailure::UnfinishedRetirement);
    }
  }
  RetirementKind kind() const { return kind_; }
  bool may_teardown() const {
    if (!state_) return false;
    std::lock_guard<std::mutex> lock(state_->mutex);
    return may_teardown_locked();
  }

  // Includes optional cache save, Prepare, ReleaseRHIForAllResources, samplers,
  // ray tracing and pending deletes, all while the Device body is still live.
  CleanupStep begin_rhi_device_cleanup() {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    require_owner();
    if (kind_ != RetirementKind::Leader ||
        state_->rhi_device_cleanup != CleanupStage::Pending) {
      return reject_locked(CleanupFailure::ReentrantRhiCleanup);
    }
    if (state_->device_destruction != CleanupStage::Pending ||
        state_->rhi_tail != CleanupStage::Pending) {
      return reject_locked(CleanupFailure::InvalidStageOrder);
    }
    state_->rhi_device_cleanup = CleanupStage::Running;
    running_stage_ = RunningStage::RhiDevice;
    return CleanupStep::Run;
  }
  void end_rhi_device_cleanup() { end_stage(RunningStage::RhiDevice); }

  // Normal Shutdown -> Destroy nesting is allowed after live-device cleanup.
  // A direct-first call cannot establish that precondition: reject BEFORE any
  // Device mutations, and retain all unfinished stages as unrecoverable.
  CleanupStep begin_device_destruction() {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    require_owner();
    if (state_->device_destruction == CleanupStage::Complete) return CleanupStep::Done;
    if (state_->rhi_device_cleanup != CleanupStage::Complete) {
      return reject_locked(CleanupFailure::DirectDestroyBeforeRhiCleanup);
    }
    if (running_stage_ != RunningStage::None ||
        state_->device_destruction != CleanupStage::Pending ||
        state_->rhi_tail != CleanupStage::Pending) {
      return reject_locked(CleanupFailure::InvalidStageOrder);
    }
    state_->device_destruction = CleanupStage::Running;
    running_stage_ = RunningStage::Device;
    return CleanupStep::Run;
  }
  void end_device_destruction() { end_stage(RunningStage::Device); }

  // Covers delete Device and the ENTIRE instance/delegate/library tail.
  CleanupStep begin_rhi_tail() {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    require_owner();
    if (kind_ != RetirementKind::Leader || running_stage_ != RunningStage::None ||
        state_->nested_retirements != 0 ||
        state_->rhi_device_cleanup != CleanupStage::Complete ||
        state_->device_destruction != CleanupStage::Complete ||
        state_->rhi_tail != CleanupStage::Pending) {
      return reject_locked(CleanupFailure::InvalidStageOrder);
    }
    state_->rhi_tail = CleanupStage::Running;
    running_stage_ = RunningStage::RhiTail;
    return CleanupStep::Run;
  }
  void end_rhi_tail() { end_stage(RunningStage::RhiTail); }

  void fail_cleanup(CleanupFailure reason) {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    require_owner();
    reject_locked(reason);
  }

  bool finish() {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    require_owner();
    if (running_stage_ != RunningStage::None) {
      reject_locked(CleanupFailure::IncompleteCleanup);
      return false;
    }
    if (kind_ == RetirementKind::Leader && state_->nested_retirements != 0) {
      reject_locked(CleanupFailure::OutstandingNestedRetirement);
      return false;
    }
    if (kind_ == RetirementKind::Leader && !detail::cleanup_complete_locked(*state_)) {
      reject_locked(CleanupFailure::IncompleteCleanup);
      return false;
    }
    finished_ = true;
    if (kind_ == RetirementKind::Leader) {
      state_->lifecycle = Lifecycle::Closed;
      state_->cv.notify_all();
    } else {
      detail::require(state_->nested_retirements != 0);
      --state_->nested_retirements;
    }
    return true;
  }

 private:
  enum class RunningStage { None, RhiDevice, Device, RhiTail };
  Retirement(std::shared_ptr<detail::State> state, RetirementKind kind)
      : state_(std::move(state)), kind_(kind) {}
  CleanupStep reject_locked(CleanupFailure reason) {
    detail::fail_cleanup_locked(*state_, reason);
    finished_ = true;
    return CleanupStep::Rejected;
  }
  void end_stage(RunningStage stage) {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    require_owner();
    detail::require(running_stage_ == stage);
    auto& shared_stage = stage == RunningStage::RhiDevice ? state_->rhi_device_cleanup
                         : stage == RunningStage::Device ? state_->device_destruction
                                                        : state_->rhi_tail;
    detail::require(shared_stage == CleanupStage::Running);
    shared_stage = CleanupStage::Complete;
    running_stage_ = RunningStage::None;
  }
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
  RunningStage running_stage_ = RunningStage::None;
  friend class Gate;
};

struct Snapshot {
  Lifecycle lifecycle;
  bool poisoned;
  bool abandoned;
  std::size_t active;
  std::size_t retirement_waiters;
  CleanupStage rhi_device_cleanup;
  CleanupStage device_destruction;
  CleanupStage rhi_tail;
  CleanupFailure cleanup_failure;
  CleanupOutcome cleanup_outcome;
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

  bool owns_device_destruction() const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    return state_->lifecycle == Lifecycle::Closing &&
           state_->retirement_ready && !state_->abandoned && state_->active == 0 &&
           state_->retiring_thread == std::this_thread::get_id() &&
           state_->rhi_device_cleanup == CleanupStage::Complete &&
           state_->device_destruction == CleanupStage::Running;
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
    const auto outcome = state_->abandoned ? CleanupOutcome::Unrecoverable
                         : state_->lifecycle == Lifecycle::Closed ? CleanupOutcome::Complete
                                                                 : CleanupOutcome::Incomplete;
    return {state_->lifecycle, state_->poisoned, state_->abandoned,
            state_->active, state_->retirement_waiters, state_->rhi_device_cleanup,
            state_->device_destruction, state_->rhi_tail, state_->cleanup_failure, outcome};
  }
  const std::shared_ptr<detail::State> state_;
};

}  // namespace carla_owner

#endif
