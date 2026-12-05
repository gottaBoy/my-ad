#ifndef CARLA_PARENT_ADMISSION_H
#define CARLA_PARENT_ADMISSION_H

#include "carla_compute_worker.h"

#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <limits>
#include <memory>
#include <mutex>
#include <optional>
#include <thread>
#include <utility>

// One externally owned publication slot, not a queue or a raw-pointer registry.
namespace carla_parent {

enum class Lifecycle { Empty, Constructing, Open, Closing, Deleting, Deleted, Failed };
enum class Rejection {
  None, NotPublished, Closed, Failed, ForeignController, StaleGeneration, Capacity
};
enum class CloseResult { Started, AlreadyClosing, AlreadyDeleted, NotPublished,
                         Failed, ForeignController, StaleGeneration };
enum class RetirementKind { Leader, AlreadyDeleted, NotPublished, Failed,
                            ForeignController, StaleGeneration, Reentrant };
enum class Failure { None, AbandonedParent, AbandonedRetirement, CleanupFailed,
                     ControllerDestroyed, ResourceEpochOverflow,
                     ConstructionClosed, ConstructionFailed, AbandonedConstruction };

struct Key {
  std::uint64_t controller = 0;
  std::uint64_t generation = 0;
};

struct Snapshot {
  Lifecycle lifecycle;
  Key key;
  std::size_t parents;
  std::size_t schedulers;
  std::size_t retirement_waiters;
  Failure failure;
  std::size_t resources;
  std::uint64_t resource_epoch;
  std::size_t constructions;
};

namespace detail {
inline void require(bool condition) {
  if (!condition) std::abort();  // Always on, including NDEBUG.
}
inline std::uint64_t identity() {
  static std::atomic<std::uint64_t> serial{1};
  const auto value = serial.fetch_add(1, std::memory_order_relaxed);
  require(value != 0 && value != std::numeric_limits<std::uint64_t>::max());
  return value;
}
template <class T> struct State {
  State(std::size_t bound, std::size_t resource_bound)
      : id(identity()), capacity(bound), resource_capacity(resource_bound) {
    require(bound != 0 && resource_bound != 0);
  }
  const std::uint64_t id;
  const std::size_t capacity;
  const std::size_t resource_capacity;
  std::mutex mutex;
  std::condition_variable cv;
  Lifecycle lifecycle = Lifecycle::Empty;
  std::uint64_t generation = 0;
  // Exclusively adopted ownership. Only Retirement::destroy deletes this.
  // Failed/abandoned ownership is deliberately retained, never implicitly freed.
  T* object = nullptr;
  std::size_t parents = 0;
  std::size_t schedulers = 0;
  std::size_t resources = 0;
  std::uint64_t resource_epoch = 0;
  bool resource_drain_complete = false;
  std::size_t constructions = 0;
  std::thread::id constructing_thread;
  std::size_t retirement_waiters = 0;
  std::thread::id retiring_thread;
  Failure failure = Failure::None;
};
template <class T> inline void fail(State<T>& state, Failure reason) {
  if (state.failure == Failure::None) state.failure = reason;
  state.lifecycle = Lifecycle::Failed;
  state.cv.notify_all();
}
enum class Phase { Accepted, Executing, ResultReady, Consumed, NotScheduled };
template <class T> inline void resource_changed(State<T>& state) {
  if (state.resource_epoch == std::numeric_limits<std::uint64_t>::max()) {
    fail(state, Failure::ResourceEpochOverflow);
  } else {
    ++state.resource_epoch;
    state.cv.notify_all();
  }
}
}  // namespace detail

template <class T> class Controller;
template <class T> class Retirement;
template <class T> class Permit;
template <class T> class ResourceLease;
template <class T> class Construction;

// Notification only: no pointer-fetch authority and no active resource count.
// Safe to copy while a ref is live and notify AFTER its last Release queued it.
template <class T> class ResourceWake {
 public:
  ResourceWake() = default;
  void notify() const {
    if (!state_) return;
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (key_.controller != state_->id || key_.generation != state_->generation ||
        !state_->object || state_->lifecycle == Lifecycle::Deleting ||
        state_->lifecycle == Lifecycle::Deleted) return;
    detail::resource_changed(*state_);
  }
 private:
  ResourceWake(std::shared_ptr<detail::State<T>> state, Key key)
      : state_(std::move(state)), key_(key) {}
  std::shared_ptr<detail::State<T>> state_;
  Key key_;
  friend class ResourceLease<T>;
};

// Pins the exact object adopted by Controller, through the final cleanup scope.
// Minted by an executing accepted parent or explicit Construction capability;
// neither minting path is a raw-pointer lookup or a device-readiness proof.
template <class T> class ResourceLease {
 public:
  ResourceLease() = default;
  ResourceLease(ResourceLease&& other) noexcept
      : state_(std::move(other.state_)), key_(other.key_) {}
  ResourceLease& operator=(ResourceLease&& other) noexcept {
    if (this != &other) { release(); state_ = std::move(other.state_); key_ = other.key_; }
    return *this;
  }
  ResourceLease(const ResourceLease&) = delete;
  ResourceLease& operator=(const ResourceLease&) = delete;
  ~ResourceLease() { release(); }
  explicit operator bool() const { return static_cast<bool>(state_); }
  Key key() const { return key_; }
  T* access() const { return access(key_); }
  T* access(Key expected) const {
    if (!state_) return nullptr;
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (expected.controller != key_.controller || expected.generation != key_.generation ||
        key_.controller != state_->id || key_.generation != state_->generation ||
        state_->resources == 0 || !state_->object ||
        state_->lifecycle == Lifecycle::Deleting || state_->lifecycle == Lifecycle::Deleted) {
      return nullptr;
    }
    return state_->object; // Closing/Failed never revoke already-held cleanup.
  }
  ResourceWake<T> wake() const { return ResourceWake<T>(state_, key_); }
 private:
  ResourceLease(std::shared_ptr<detail::State<T>> state, Key key)
      : state_(std::move(state)), key_(key) {}
  void release() {
    if (!state_) return;
    auto state = std::move(state_);
    std::lock_guard<std::mutex> lock(state->mutex);
    detail::require(key_.controller == state->id && key_.generation == state->generation &&
                    state->resources != 0);
    --state->resources;
    detail::resource_changed(*state);
  }
  std::shared_ptr<detail::State<T>> state_;
  Key key_;
  friend class Permit<T>;
  friend class Construction<T>;
};

// Explicit prepublication ownership of a complete C++ object. No public
// enrollment, backend or raw-pointer lookup manufactures this capability.
template <class T> class Construction {
 public:
  Construction(Construction&& other) noexcept
      : state_(std::move(other.state_)), key_(other.key_), owner_(other.owner_),
        caller_(other.caller_), active_(other.active_) { other.active_ = false; }
  Construction(const Construction&) = delete;
  Construction& operator=(const Construction&) = delete;
  Construction& operator=(Construction&&) = delete;
  ~Construction() {
    if (!active_) return;
    std::lock_guard<std::mutex> lock(state_->mutex);
    detail::require(state_->constructions == 1);
    --state_->constructions;
    state_->constructing_thread = {};
    detail::fail(*state_, Failure::AbandonedConstruction);
  }
  Key key() const { return key_; }
  T* access() const {
    if (!state_) return nullptr;
    std::lock_guard<std::mutex> lock(state_->mutex);
    return valid_locked() ? owner_ : nullptr;
  }
  std::optional<Snapshot> snapshot() const {
    if (!state_) return std::nullopt;
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (!valid_locked()) return std::nullopt;
    return Snapshot{state_->lifecycle, key_, state_->parents, state_->schedulers,
                    state_->retirement_waiters, state_->failure, state_->resources,
                    state_->resource_epoch, state_->constructions};
  }
  ResourceLease<T> borrow_resource() {
    if (!state_) return {};
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (!valid_locked() || state_->resources == state_->resource_capacity) return {};
    ++state_->resources;
    return ResourceLease<T>(state_, key_);
  }
  // The caller must establish actual Init/PostInit success before publication.
  // This changes admission only; it never declares a device stage successful.
  bool publish() {
    if (!state_) return false;
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (!valid_locked()) return false;
    --state_->constructions;
    state_->constructing_thread = {};
    state_->lifecycle = Lifecycle::Open;
    active_ = false;
    state_->cv.notify_all();
    return true;
  }
  bool fail() {
    if (!state_) return false;
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (!valid_locked()) return false;
    // Failed ownership is retained. No generic rollback boolean permits delete.
    detail::fail(*state_, Failure::ConstructionFailed);
    return true;
  }

 private:
  Construction(std::shared_ptr<detail::State<T>> state, Key key)
      : state_(std::move(state)), key_(key), owner_(state_->object),
        caller_(std::this_thread::get_id()) {}
  bool valid_locked() const {
    return !carla_compute::detail::in_backend() &&
           active_ && caller_ == std::this_thread::get_id() &&
           state_->constructing_thread == caller_ && state_->constructions == 1 &&
           state_->lifecycle == Lifecycle::Constructing &&
           state_->failure == Failure::None && state_->object == owner_ &&
           state_->id == key_.controller && state_->generation == key_.generation;
  }
  std::shared_ptr<detail::State<T>> state_;
  const Key key_;
  T* const owner_;
  const std::thread::id caller_;
  bool active_ = true;
  friend class Controller<T>;
};

// Move-only authorization issued before scheduling. A caller may retain this
// permit in an explicit shared task scope; that does not own T independently.
template <class T> class Permit {
 public:
  Permit() = default;
  Permit(Permit&& other) noexcept { take(other); }
  Permit& operator=(Permit&& other) noexcept {
    if (this != &other) {
      release();
      take(other);
    }
    return *this;
  }
  Permit(const Permit&) = delete;
  Permit& operator=(const Permit&) = delete;
  ~Permit() { release(); }
  explicit operator bool() const { return state_ != nullptr; }
  Rejection rejection() const { return rejection_; }
  Key key() const { return key_; }
  // The producer calls this after actual dispatch AND cache/event registration,
  // or after its actual synchronous/no-work outcome. It may race execution.
  void scheduling_complete() {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    detail::require(scheduling_ && valid_locked() && state_->schedulers != 0);
    scheduling_ = false;
    --state_->schedulers;
    state_->cv.notify_all();
  }

  // This is the first permitted pointer fetch. Closing does not revoke it.
  T* access() {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    detail::require(phase_ == detail::Phase::Accepted && valid_locked());
    phase_ = detail::Phase::Executing;
    return state_->object;
  }
  ResourceLease<T> borrow_resource() {
    if (!state_) return {};
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (phase_ != detail::Phase::Executing || !valid_locked() ||
        state_->resources == state_->resource_capacity) return {};
    ++state_->resources;
    return ResourceLease<T>(state_, key_);
  }
  void result_ready() { advance(detail::Phase::Executing, detail::Phase::ResultReady); }
  void consume() { advance(detail::Phase::ResultReady, detail::Phase::Consumed); }
  // Only when no execution was scheduled or started, with an actual no-work
  // outcome. Destruction alone is never interpreted as cancellation.
  void not_scheduled() { advance(detail::Phase::Accepted, detail::Phase::NotScheduled); }
  void fail() {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    detail::fail(*state_, Failure::AbandonedParent);
  }

 private:
  explicit Permit(Rejection reason) : rejection_(reason) {}
  Permit(std::shared_ptr<detail::State<T>> state, Key key)
      : state_(std::move(state)), key_(key) {}
  bool valid_locked() const {
    return key_.controller == state_->id && key_.generation == state_->generation &&
           state_->object && state_->parents != 0 &&
           (state_->lifecycle == Lifecycle::Open ||
            state_->lifecycle == Lifecycle::Closing);
  }
  void advance(detail::Phase from, detail::Phase to) {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    detail::require(phase_ == from && valid_locked());
    phase_ = to;
  }
  void take(Permit& other) {
    state_ = std::move(other.state_);
    key_ = other.key_;
    phase_ = other.phase_;
    scheduling_ = other.scheduling_;
    rejection_ = other.rejection_;
  }
  void release() {
    if (!state_) return;
    auto state = std::move(state_);
    std::lock_guard<std::mutex> lock(state->mutex);
    detail::require(state->parents != 0 && key_.generation == state->generation);
    if (scheduling_ ||
        (phase_ != detail::Phase::Consumed && phase_ != detail::Phase::NotScheduled)) {
      detail::fail(*state, Failure::AbandonedParent);
    }
    if (scheduling_) {
      detail::require(state->schedulers != 0);
      --state->schedulers;
    }
    --state->parents;
    state->cv.notify_all();
  }
  std::shared_ptr<detail::State<T>> state_;
  Key key_;
  detail::Phase phase_ = detail::Phase::Accepted;
  bool scheduling_ = true;
  Rejection rejection_ = Rejection::None;
  friend class Controller<T>;
};

// A logical reservation. No controller lock survives an API call.
template <class T> class Retirement {
 public:
  Retirement() = default;
  Retirement(Retirement&& other) noexcept
      : state_(std::move(other.state_)), key_(other.key_), kind_(other.kind_),
        drained_(other.drained_), cleanup_(other.cleanup_), finished_(other.finished_) {}
  Retirement(const Retirement&) = delete;
  Retirement& operator=(const Retirement&) = delete;
  Retirement& operator=(Retirement&&) = delete;
  ~Retirement() {
    if (state_ && kind_ == RetirementKind::Leader && !finished_) {
      std::lock_guard<std::mutex> lock(state_->mutex);
      detail::fail(*state_, Failure::AbandonedRetirement);
    }
  }
  RetirementKind kind() const { return kind_; }
  // Before shutting down cache/task containers, exclude accepted producers
  // that have not yet finished dispatch/registration. Execution may continue.
  bool drain_scheduling() {
    detail::require(state_ != nullptr);
    std::unique_lock<std::mutex> lock(state_->mutex);
    if (!leader_locked()) return false;
    state_->cv.wait(lock, [this] {
      return state_->schedulers == 0 || state_->lifecycle == Lifecycle::Failed;
    });
    return leader_locked() && state_->schedulers == 0;
  }
  // Call only after releasing resources required by accepted parents. The UE
  // proposal first drains/destroys existing PSO task containers.
  bool drain() {
    detail::require(state_ != nullptr);
    std::unique_lock<std::mutex> lock(state_->mutex);
    if (!leader_locked()) return false;
    state_->cv.wait(lock, [this] {
      return state_->parents == 0 || state_->lifecycle == Lifecycle::Failed;
    });
    drained_ = leader_locked() && state_->parents == 0;
    return drained_;
  }
  template <class Progress> bool drain_resources(Progress&& progress) {
    detail::require(state_ != nullptr);
    std::unique_lock<std::mutex> lock(state_->mutex);
    if (!leader_locked() || !drained_ || state_->parents != 0) return false;
    for (;;) {
      // Snapshot BEFORE flushing: enqueue between progress and wait cannot
      // lose its wake. The callback may delete resources and reenter G.
      const auto epoch = state_->resource_epoch;
      lock.unlock();
      const bool supported = progress();
      lock.lock();
      if (!leader_locked()) return false;
      if (!supported) {
        detail::fail(*state_, Failure::CleanupFailed);
        finished_ = true;
        return false;
      }
      if (state_->resources == 0) {
        state_->resource_drain_complete = true;
        return true;
      }
      state_->cv.wait(lock, [&] {
        return state_->resources == 0 || state_->resource_epoch != epoch || !leader_locked();
      });
      if (!leader_locked()) return false;
    }
  }
  T* owner() const {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    detail::require(leader_locked() && drained_ && state_->parents == 0);
    return state_->object;
  }
  // Reports the ACTUAL inner retirement/cleanup and future worker join outcome.
  // It is a caller obligation, not something the outer controller can infer.
  bool cleanup_complete(bool succeeded) {
    detail::require(state_ != nullptr);
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (!leader_locked() || !drained_ || state_->parents != 0) return false;
    if (!succeeded) {
      detail::fail(*state_, Failure::CleanupFailed);
      finished_ = true;
      return false;
    }
    if (state_->resources != 0 || state_->constructions != 0) return false;
    cleanup_ = true;
    return true;
  }
  bool destroy() {
    detail::require(state_ != nullptr);
    T* object;
    {
      std::lock_guard<std::mutex> lock(state_->mutex);
      if (!leader_locked() || !drained_ || !cleanup_ || state_->parents != 0 ||
          state_->resources != 0 || state_->constructions != 0) return false;
      state_->lifecycle = Lifecycle::Deleting;
      object = state_->object;
    }
    // Destructors, callbacks and all actual work run outside the mutex.
    delete object;
    {
      std::lock_guard<std::mutex> lock(state_->mutex);
      detail::require(state_->lifecycle == Lifecycle::Deleting &&
                      state_->object == object && state_->generation == key_.generation);
      state_->object = nullptr;
      state_->lifecycle = Lifecycle::Deleted;
      state_->retiring_thread = {};
      finished_ = true;
      state_->cv.notify_all();
    }
    return true;
  }

 private:
  Retirement(std::shared_ptr<detail::State<T>> state, Key key, RetirementKind kind)
      : state_(std::move(state)), key_(key), kind_(kind) {}
  bool leader_locked() const {
    return kind_ == RetirementKind::Leader && !finished_ &&
           state_->lifecycle == Lifecycle::Closing && state_->failure == Failure::None &&
           key_.controller == state_->id && key_.generation == state_->generation &&
           state_->constructions == 0 &&
           state_->retiring_thread == std::this_thread::get_id();
  }
  std::shared_ptr<detail::State<T>> state_;
  Key key_;
  RetirementKind kind_ = RetirementKind::Failed;
  bool drained_ = false;
  bool cleanup_ = false;
  bool finished_ = false;
  friend class Controller<T>;
};

template <class T> class Controller {
 public:
  explicit Controller(std::size_t capacity = 4096, std::size_t resource_capacity = 65536)
      : state_(std::make_shared<detail::State<T>>(capacity, resource_capacity)) {}
  Controller(const Controller&) = delete;
  Controller& operator=(const Controller&) = delete;
  ~Controller() {
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (state_->object && state_->lifecycle != Lifecycle::Deleting) {
      detail::fail(*state_, Failure::ControllerDestroyed);
    }
  }
  // Ownership is transferred only on success. Construction/initialization and
  // creation of the raw compatibility alias must be externally serialized.
  bool publish(std::unique_ptr<T>& object) {
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (!object || (state_->lifecycle != Lifecycle::Empty &&
                    state_->lifecycle != Lifecycle::Deleted) ||
        state_->retirement_waiters != 0 ||
        state_->generation == std::numeric_limits<std::uint64_t>::max()) return false;
    detail::require(state_->object == nullptr && state_->parents == 0 &&
                    state_->schedulers == 0 && state_->resources == 0);
    state_->object = object.release();
    ++state_->generation;
    state_->resource_drain_complete = false;
    state_->lifecycle = Lifecycle::Open;
    state_->cv.notify_all();
    return true;
  }
  std::optional<Construction<T>> adopt_for_construction(std::unique_ptr<T>& object) {
    if (carla_compute::detail::in_backend()) return std::nullopt;
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (!object || (state_->lifecycle != Lifecycle::Empty &&
                    state_->lifecycle != Lifecycle::Deleted) ||
        state_->retirement_waiters != 0 || state_->constructions != 0 ||
        state_->generation == std::numeric_limits<std::uint64_t>::max()) return std::nullopt;
    detail::require(!state_->object && state_->parents == 0 &&
                    state_->schedulers == 0 && state_->resources == 0);
    state_->object = object.release();
    ++state_->generation;
    state_->constructions = 1;
    state_->constructing_thread = std::this_thread::get_id();
    state_->resource_drain_complete = false;
    state_->lifecycle = Lifecycle::Constructing;
    state_->cv.notify_all();
    return Construction<T>(state_, Key{state_->id, state_->generation});
  }
  Key key() const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    return {state_->id, state_->generation};
  }
  bool cleanup_ready(const T* expected_owner) const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    return state_->object == expected_owner && state_->lifecycle == Lifecycle::Closing &&
           state_->failure == Failure::None && state_->parents == 0 &&
           state_->resources == 0 && state_->constructions == 0 &&
           state_->resource_drain_complete &&
           state_->retiring_thread == std::this_thread::get_id();
  }
  Permit<T> enroll() const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    return enroll_locked({state_->id, state_->generation});
  }
  Permit<T> enroll(Key expected) const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    return enroll_locked(expected);
  }
  CloseResult close(Key expected) const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    if (expected.controller != state_->id) return CloseResult::ForeignController;
    if (expected.generation != state_->generation) return CloseResult::StaleGeneration;
    if (state_->lifecycle == Lifecycle::Empty) return CloseResult::NotPublished;
    if (state_->lifecycle == Lifecycle::Failed) return CloseResult::Failed;
    if (state_->lifecycle == Lifecycle::Constructing) {
      detail::fail(*state_, Failure::ConstructionClosed);
      return CloseResult::Failed;
    }
    if (state_->lifecycle == Lifecycle::Deleted) return CloseResult::AlreadyDeleted;
    if (state_->lifecycle != Lifecycle::Open) return CloseResult::AlreadyClosing;
    if (state_->lifecycle == Lifecycle::Open) state_->lifecycle = Lifecycle::Closing;
    state_->cv.notify_all();
    return CloseResult::Started;
  }
  // Reserve the single cleanup leader without draining yet. Followers wait for
  // actual physical deletion or sticky failure; they never repeat cleanup.
  Retirement<T> retire(Key expected) const {
    std::unique_lock<std::mutex> lock(state_->mutex);
    auto result = [&](RetirementKind kind) { return Retirement<T>(state_, expected, kind); };
    if (expected.controller != state_->id) return result(RetirementKind::ForeignController);
    if (expected.generation != state_->generation) return result(RetirementKind::StaleGeneration);
    if (state_->lifecycle == Lifecycle::Constructing) {
      detail::fail(*state_, Failure::ConstructionClosed);
      return result(RetirementKind::Failed);
    }
    if (state_->lifecycle == Lifecycle::Empty) return result(RetirementKind::NotPublished);
    if (state_->lifecycle == Lifecycle::Failed) return result(RetirementKind::Failed);
    if (state_->lifecycle == Lifecycle::Deleted) return result(RetirementKind::AlreadyDeleted);
    if (state_->retiring_thread == std::this_thread::get_id()) {
      return result(RetirementKind::Reentrant);
    }
    if (state_->lifecycle == Lifecycle::Open) state_->lifecycle = Lifecycle::Closing;
    state_->cv.notify_all();
    if (state_->retiring_thread != std::thread::id{}) {
      ++state_->retirement_waiters;
      state_->cv.notify_all();
      state_->cv.wait(lock, [this] {
        return state_->lifecycle == Lifecycle::Deleted || state_->lifecycle == Lifecycle::Failed;
      });
      --state_->retirement_waiters;
      state_->cv.notify_all();
      return result(state_->lifecycle == Lifecycle::Deleted
                        ? RetirementKind::AlreadyDeleted : RetirementKind::Failed);
    }
    state_->retiring_thread = std::this_thread::get_id();
    return result(RetirementKind::Leader);
  }
  Snapshot snapshot() const {
    std::lock_guard<std::mutex> lock(state_->mutex);
    return {state_->lifecycle, {state_->id, state_->generation}, state_->parents, state_->schedulers,
            state_->retirement_waiters, state_->failure, state_->resources, state_->resource_epoch,
            state_->constructions};
  }
  void wait_for_closing() const {
    std::unique_lock<std::mutex> lock(state_->mutex);
    state_->cv.wait(lock, [this] {
      return state_->lifecycle != Lifecycle::Open && state_->lifecycle != Lifecycle::Empty;
    });
  }
  void wait_for_retirement_waiters(std::size_t count) const {
    std::unique_lock<std::mutex> lock(state_->mutex);
    state_->cv.wait(lock, [this, count] { return state_->retirement_waiters >= count; });
  }

 private:
  Permit<T> enroll_locked(Key expected) const {
    if (expected.controller != state_->id) return Permit<T>(Rejection::ForeignController);
    if (expected.generation != state_->generation) return Permit<T>(Rejection::StaleGeneration);
    if (state_->lifecycle == Lifecycle::Empty || state_->lifecycle == Lifecycle::Constructing)
      return Permit<T>(Rejection::NotPublished);
    if (state_->lifecycle == Lifecycle::Failed) return Permit<T>(Rejection::Failed);
    if (state_->lifecycle != Lifecycle::Open) return Permit<T>(Rejection::Closed);
    if (state_->parents == state_->capacity) return Permit<T>(Rejection::Capacity);
    ++state_->parents;
    ++state_->schedulers;
    return Permit<T>(state_, expected);
  }
  const std::shared_ptr<detail::State<T>> state_;
};
}  // namespace carla_parent
#endif
