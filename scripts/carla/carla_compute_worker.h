#ifndef CARLA_COMPUTE_WORKER_H
#define CARLA_COMPUTE_WORKER_H

#include "carla_owner_admission.h"

#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <mutex>
#include <new>
#include <optional>
#include <system_error>
#include <thread>
#include <type_traits>
#include <utility>

#if defined(__linux__)
#include <pthread.h>
#endif

#ifndef CARLA_COMPUTE_SHARED_BACKEND_MARKER
#define CARLA_COMPUTE_SHARED_BACKEND_MARKER 0
#endif
// Only a single expanded token 0 or 1 is valid. #if alone treats an unknown
// identifier as zero, which would silently select separate legacy TLS.
#define CARLA_COMPUTE_DETAIL_MODE_STRING_IMPL(value) #value
#define CARLA_COMPUTE_DETAIL_MODE_STRING(value) CARLA_COMPUTE_DETAIL_MODE_STRING_IMPL(value)
static_assert(
    sizeof(CARLA_COMPUTE_DETAIL_MODE_STRING(CARLA_COMPUTE_SHARED_BACKEND_MARKER)) == 2 &&
        (CARLA_COMPUTE_DETAIL_MODE_STRING(CARLA_COMPUTE_SHARED_BACKEND_MARKER)[0] == '0' ||
         CARLA_COMPUTE_DETAIL_MODE_STRING(CARLA_COMPUTE_SHARED_BACKEND_MARKER)[0] == '1'),
    "CARLA compute backend marker mode must be 0 or 1 after macro expansion");
#undef CARLA_COMPUTE_DETAIL_MODE_STRING
#undef CARLA_COMPUTE_DETAIL_MODE_STRING_IMPL
#if CARLA_COMPUTE_SHARED_BACKEND_MARKER
#if !defined(__linux__)
#error CARLA shared compute backend marker requires reviewed Linux linkage
#endif
// One provider in the process; every participating module must use mode 1.
extern "C" __attribute__((visibility("default")))
bool* carla_compute_backend_marker_v1() noexcept;
#endif

namespace carla_compute {

enum class Outcome { Accepted, Declined, Completed, Cancelled, Rejected, Fatal, Unknown };
enum class ResultClass { Healthy, Poison, Fatal };

template <class Value>
struct BackendReply {
  using value_type = Value;
  std::optional<Value> value;
};

template <class Value>
struct Result {
  Outcome outcome = Outcome::Rejected;
  std::optional<Value> driver;
};

struct Observer {
  virtual ~Observer() = default;
  virtual void after_backend_commit(bool) noexcept {}
  virtual void before_final_unlock() noexcept {}
  virtual void on_shutdown_closed() noexcept {}
  virtual void on_workers_joined() noexcept {}
};

namespace detail {

inline void require(bool value) { carla_owner::detail::require(value); }
inline bool& in_backend() {
#if CARLA_COMPUTE_SHARED_BACKEND_MARKER
  return *carla_compute_backend_marker_v1();
#else
  static thread_local bool active = false;
  return active;
#endif
}
struct BackendScope {
  BackendScope() { require(!in_backend()); in_backend() = true; }
  ~BackendScope() { in_backend() = false; }
};

// Intrusive ownership makes the sole per-job allocation explicitly nothrow.
// There is no separately allocated shared_ptr control block or FIFO storage.
template <class T>
class Ref {
 public:
  Ref() = default;
  explicit Ref(T* value) : value_(value) {}
  Ref(const Ref& other) : value_(other.value_) { retain(); }
  Ref(Ref&& other) noexcept : value_(other.value_) { other.value_ = nullptr; }
  Ref& operator=(Ref other) noexcept { swap(other); return *this; }
  ~Ref() { reset(); }
  void reset() {
    T* value = value_;
    value_ = nullptr;
    if (value && value->references.fetch_sub(1, std::memory_order_acq_rel) == 1) delete value;
  }
  void swap(Ref& other) noexcept { std::swap(value_, other.value_); }
  explicit operator bool() const { return value_ != nullptr; }
  T* get() const { return value_; }
  T* operator->() const { return value_; }
 private:
  void retain() {
    if (value_) value_->references.fetch_add(1, std::memory_order_relaxed);
  }
  T* value_ = nullptr;
};

// Extracted from bridge_mock's bounded FIFO, predicate wait, cancellation and
// final-unlock protocol. Both the legacy facade and Service instantiate THIS.
template <class Payload, class Value, class Execute>
class Queue {
  enum class Phase { Queued, Running, Terminal };
  struct Job {
    explicit Job(Payload payload) : payload(std::move(payload)) {}
    std::atomic<std::size_t> references{1};
    Payload payload;
    Phase phase = Phase::Queued;  // queue_mutex_
    std::mutex mutex;
    std::condition_variable cv;
    std::condition_variable observation;
    bool terminal = false;
    bool consumed = false;
    std::size_t predicate_checks = 0;
    std::optional<Value> result;
    Ref<Job> until_consumed;
  };

 public:
  struct Completion {
    Value result;
    Payload payload;
  };
  class Ticket {
   public:
    Ticket() = default;
    bool accepted() const { return static_cast<bool>(job_); }
    bool cancel_queued() {
      if (!job_) return false;
      {
        std::lock_guard<std::mutex> lock(queue_->queue_mutex_);
        if (job_->phase != Phase::Queued) return false;
        require(queue_->queued_.get() == job_.get());
        queue_->queued_.reset();
        job_->phase = Phase::Terminal;
      }
      queue_->finish(job_, Value{Outcome::Cancelled, std::nullopt});
      return true;
    }
    bool diagnose_running_deadline() const {
      if (!job_) return false;
      std::lock_guard<std::mutex> lock(queue_->queue_mutex_);
      return job_->phase == Phase::Running;
    }
    std::optional<Completion> consume() {
      if (!job_) return std::nullopt;
      Ref<Job> storage;
      std::optional<Completion> completion;
      {
        std::unique_lock<std::mutex> lock(job_->mutex);
        while (!job_->terminal) {
          ++job_->predicate_checks;
          job_->observation.notify_all();
          job_->cv.wait(lock);
        }
        if (job_->consumed) return std::nullopt;
        job_->consumed = true;
        completion.emplace(Completion{std::move(*job_->result), std::move(job_->payload)});
        job_->result.reset();
        storage = std::move(job_->until_consumed);
      }
      return completion;
    }
    void notify_spurious() const {
      require(static_cast<bool>(job_));
      std::lock_guard<std::mutex> lock(job_->mutex);
      job_->cv.notify_all();
    }
    void wait_for_predicate_checks(std::size_t count) const {
      require(static_cast<bool>(job_));
      std::unique_lock<std::mutex> lock(job_->mutex);
      job_->observation.wait(lock, [&] { return job_->predicate_checks >= count; });
    }
    void wait_for_terminal() const {
      require(static_cast<bool>(job_));
      std::unique_lock<std::mutex> lock(job_->mutex);
      job_->observation.wait(lock, [&] { return job_->terminal; });
    }
   private:
    Ticket(Queue* queue, Ref<Job> job) : queue_(queue), job_(std::move(job)) {}
    Queue* queue_ = nullptr;
    Ref<Job> job_;
    friend class Queue;
  };
  struct Submission {
    Outcome outcome;
    Ticket ticket;
  };

  explicit Queue(Execute execute, Observer* observer = nullptr)
      : execute_(std::move(execute)), observer_(observer) {
    static_assert(std::is_nothrow_invocable_r<Value, Execute&, Payload&>::value,
                  "worker executor must be noexcept");
    static_assert(std::is_nothrow_move_constructible<Payload>::value,
                  "request ownership transfer must be noexcept");
    static_assert(std::is_nothrow_move_constructible<Value>::value,
                  "completion transfer must be noexcept");
  }
  Queue(const Queue&) = delete;
  Queue& operator=(const Queue&) = delete;
  ~Queue() { require(shutdown()); }

  Submission submit(Payload payload) {
    std::lock_guard<std::mutex> lock(queue_mutex_);
    if (in_backend() || on_worker_thread()) {
      return {Outcome::Rejected, {}};
    }
    if (closed_ || disabled_ || fail_allocation_ || queued_) return {Outcome::Declined, {}};
    Ref<Job> job;
#if defined(__cpp_exceptions)
    try {
#endif
      job = Ref<Job>(new (std::nothrow) Job(std::move(payload)));
#if defined(__cpp_exceptions)
    } catch (const std::bad_alloc&) {
      return {Outcome::Declined, {}};
    } catch (const std::system_error&) {
      return {Outcome::Declined, {}};
    }
#endif
    if (!job || !start_locked()) return {Outcome::Declined, {}};
    queued_ = job;
    job->until_consumed = job;
    queue_cv_.notify_one();
    return {Outcome::Accepted, Ticket(this, std::move(job))};
  }
  void close() {
    bool changed = false;
    {
      std::lock_guard<std::mutex> lock(queue_mutex_);
      if (!closed_) {
        closed_ = true;
        changed = true;
      }
      queue_cv_.notify_all();
    }
    if (changed && observer_) observer_->on_shutdown_closed();
  }
  bool shutdown() {
    // Test this before taking shutdown_mutex_: callbacks never wait behind a
    // thread that is joining them, and cannot join their own native thread.
    if (in_backend() || on_worker_thread()) return false;
    close();
    std::lock_guard<std::mutex> shutdown_lock(shutdown_mutex_);
    if (joined()) return true;
#if defined(__linux__)
    // close() synchronized with start_locked(). No submit can start another
    // thread now; shutdown_mutex_ gives exactly one native join attempt.
    if (join_error_ != 0) return false;
    if (worker_started_) {
      join_error_ = pthread_join(worker_, nullptr);
      if (join_error_ != 0) return false;  // Never report a failed join as joined.
    }
#else
    if (worker_.joinable()) worker_.join();
#endif
    {
      std::lock_guard<std::mutex> lock(queue_mutex_);
      joined_ = true;
    }
    if (observer_) observer_->on_workers_joined();
    return true;
  }
  bool joined() const {
    std::lock_guard<std::mutex> lock(queue_mutex_);
    return joined_;
  }
  std::thread::id worker_id() const {
    std::lock_guard<std::mutex> lock(queue_mutex_);
    return worker_id_;
  }
  bool on_worker_thread() const {
    return current_queue() == this;
  }
  void disable() { std::lock_guard<std::mutex> lock(queue_mutex_); disabled_ = true; }
  void inject_start_failure() { std::lock_guard<std::mutex> lock(queue_mutex_); fail_start_ = true; }
  void inject_allocation_failure() {
    std::lock_guard<std::mutex> lock(queue_mutex_); fail_allocation_ = true;
  }

 private:
  static Queue*& current_queue() {
    static thread_local Queue* current = nullptr;
    return current;
  }
  bool start_locked() {
#if defined(__linux__)
    if (worker_started_) return true;
    if (fail_start_) return false;
    // pthread_create reports its error directly, including with exceptions
    // disabled. Publish neither a job nor a joinable handle until it succeeds.
    const int error = pthread_create(&worker_, nullptr, &Queue::run_native, this);
    if (error != 0) return false;
    worker_started_ = true;
    return true;
#else
    if (worker_.joinable()) return true;
    if (fail_start_) return false;
#if defined(__cpp_exceptions)
    try {
      worker_ = std::thread(&Queue::run, this);
    } catch (const std::system_error&) {
      return false;
    } catch (const std::bad_alloc&) {
      return false;
    }
    return true;
#else
    // Other no-exceptions platforms need a reviewed error-returning launcher.
    // Decline before acceptance instead of calling a throwing constructor.
    return false;
#endif
#endif
  }
#if defined(__linux__)
  static void* run_native(void* queue) noexcept {
    static_cast<Queue*>(queue)->run();
    return nullptr;
  }
#endif
  void finish(Ref<Job> job, Value result) {
    Job* terminal = job.get();
    std::unique_lock<std::mutex> lock(terminal->mutex);
    terminal->result.emplace(std::move(result));
    terminal->terminal = true;
    terminal->cv.notify_all();
    terminal->observation.notify_all();
    if (observer_) observer_->before_final_unlock();
    job.reset();
    // until_consumed owns storage. The worker performs NO job access or
    // notification after this final completion-mutex unlock.
  }
  void run() {
    // Keep this typed TLS identity through native thread-exit destructors.
    // A saved std::thread::id can be reused by an unrelated thread after exit.
    current_queue() = this;
    {
      std::lock_guard<std::mutex> lock(queue_mutex_);
      worker_id_ = std::this_thread::get_id();
    }
    for (;;) {
      Ref<Job> job;
      {
        std::unique_lock<std::mutex> lock(queue_mutex_);
        queue_cv_.wait(lock, [&] { return closed_ || queued_; });
        if (!queued_) return;
        job = std::move(queued_);
        job->phase = Phase::Running;
      }
      Value result = execute_(job->payload);
      {
        std::lock_guard<std::mutex> lock(queue_mutex_);
        job->phase = Phase::Terminal;
      }
      finish(std::move(job), std::move(result));
    }
  }
  Execute execute_;
  Observer* observer_;
  mutable std::mutex queue_mutex_;
  std::condition_variable queue_cv_;
  Ref<Job> queued_;  // Bounded FIFO: exactly one waiting slot plus one running.
  bool closed_ = false;
  bool disabled_ = false;
  bool fail_start_ = false;
  bool fail_allocation_ = false;
  bool joined_ = false;
#if defined(__linux__)
  pthread_t worker_{};
  bool worker_started_ = false;  // queue_mutex_; immutable after close().
  int join_error_ = 0;  // shutdown_mutex_; a failed join remains unsafe.
#else
  std::thread worker_;
#endif
  std::thread::id worker_id_;
  std::mutex shutdown_mutex_;
};

}  // namespace detail

// Snapshot owns/rebinds its pointer graph. BackendReply preserves the backend's
// EXACT result type. No graphics API declaration, handle conversion, or loader.
template <class Snapshot, class Backend, class Classifier>
class Service {
 public:
  using Reply = std::invoke_result_t<Backend&, const Snapshot&>;
  using BackendResult = typename Reply::value_type;
  using Report = Result<BackendResult>;
  class Permit;
  class Ticket;
 private:
  struct Payload {
    Snapshot snapshot;
    Permit* permit;
  };
  struct Execute {
    Service* service;
    Report operator()(Payload& payload) noexcept { return service->execute(payload); }
  };
  using Core = detail::Queue<Payload, Report, Execute>;

 public:
  // Declare the token BEFORE this scoped permit, after first_access and BEFORE
  // capture/owner access. Use finish() after publication/local result cleanup.
  // While handed off, ONLY Service may mutate the token; consume synchronizes
  // its return to the caller. Keep caller module/cache guards in this scope.
  class Permit {
   public:
    Permit(Service& service, carla_owner::Token& token)
        : service_(&service), token_(token), caller_(std::this_thread::get_id()) {
      detail::require(static_cast<bool>(token));
      std::lock_guard<std::mutex> lock(service_->owner_mutex_);
      ++service_->active_;
    }
    Permit(const Permit&) = delete;
    Permit& operator=(const Permit&) = delete;
    ~Permit() {
      {
        std::unique_lock<std::mutex> lock(mutex_);
        // Dropping an accepted ticket cannot turn abandonment into safe
        // destruction. Its self-retained job blocks here until consumption.
        cv_.wait(lock, [&] { return use_ != Use::Accepted; });
      }
      std::lock_guard<std::mutex> lock(service_->owner_mutex_);
      detail::require(service_->active_ != 0);
      --service_->active_;
      service_->owner_cv_.notify_all();
    }
    void finish() {
      detail::require(std::this_thread::get_id() == caller_);
      std::lock_guard<std::mutex> lock(mutex_);
      detail::require(use_ != Use::Accepted && use_ != Use::Finished);
      token_.finish();
      use_ = Use::Finished;
    }
   private:
    enum class Use { Fresh, Accepted, CancelAcknowledged, Complete, Finished };
    Service* service_;
    carla_owner::Token& token_;
    const std::thread::id caller_;
    std::mutex mutex_;
    std::condition_variable cv_;
    Use use_ = Use::Fresh;
    friend class Service;
    friend class Ticket;
  };
  class Ticket {
   public:
    Ticket() = default;
    bool accepted() const { return ticket_.accepted(); }
    bool cancel_queued() { return ticket_.cancel_queued(); }
    bool diagnose_running_deadline() const { return ticket_.diagnose_running_deadline(); }
    Report consume() {
      if (detail::in_backend() || std::this_thread::get_id() != caller_) return {};
      auto completion = ticket_.consume();
      if (!completion) return {};
      Permit& permit = *completion->payload.permit;
      {
        std::lock_guard<std::mutex> lock(permit.mutex_);
        detail::require(std::this_thread::get_id() == permit.caller_);
        detail::require(permit.use_ == Permit::Use::Accepted);
        permit.use_ = completion->result.outcome == Outcome::Cancelled
                          ? Permit::Use::CancelAcknowledged : Permit::Use::Complete;
        permit.cv_.notify_all();
      }
      return std::move(completion->result);
    }
    void notify_spurious() const { ticket_.notify_spurious(); }
    void wait_for_predicate_checks(std::size_t count) const { ticket_.wait_for_predicate_checks(count); }
    void wait_for_terminal() const { ticket_.wait_for_terminal(); }
   private:
    explicit Ticket(typename Core::Ticket ticket)
        : ticket_(std::move(ticket)), caller_(std::this_thread::get_id()) {}
    typename Core::Ticket ticket_;
    std::thread::id caller_;
    friend class Service;
  };
  struct Submission {
    Outcome outcome = Outcome::Rejected;
    Ticket ticket;
  };

  Service(Backend backend, Classifier classifier, Observer* observer = nullptr)
      : backend_(std::move(backend)), classifier_(std::move(classifier)),
        observer_(observer), core_(Execute{this}, observer) {
    static_assert(std::is_nothrow_invocable_r<Reply, Backend&, const Snapshot&>::value,
                  "backend must be noexcept, including callbacks");
    static_assert(std::is_nothrow_invocable_r<ResultClass, Classifier&, const BackendResult&>::value,
                  "result classifier must be noexcept");
  }
  Service(const Service&) = delete;
  Service& operator=(const Service&) = delete;
  ~Service() { detail::require(shutdown()); }

  Submission submit(Permit& permit, Snapshot snapshot) {
    if (detail::in_backend() || core_.on_worker_thread() || permit.service_ != this ||
        std::this_thread::get_id() != permit.caller_) return {};
    std::lock_guard<std::mutex> lock(permit.mutex_);
    if (permit.use_ != Permit::Use::Fresh) return {};
    // Set the handoff before publication; the worker commits under THIS same
    // mutex and the canonical poison guard, never a racy token reference.
    permit.use_ = Permit::Use::Accepted;
    auto submission = core_.submit(Payload{std::move(snapshot), &permit});
    if (submission.outcome != Outcome::Accepted) permit.use_ = Permit::Use::Fresh;
    return {submission.outcome, Ticket(std::move(submission.ticket))};
  }
  Report fallback(Permit& permit, const Snapshot& snapshot) {
    return fallback_with(permit, [&]() noexcept { return backend_(snapshot); });
  }
  // For a capture/shape decline the ORIGINAL caller can pass its original
  // synchronous body, without manufacturing a supported snapshot.
  template <class Callable>
  Report fallback_with(Permit& permit, Callable&& callable) {
    static_assert(std::is_nothrow_invocable_r<Reply, Callable&>::value,
                  "original backend body must be noexcept");
    if (detail::in_backend() || core_.on_worker_thread() || permit.service_ != this ||
        std::this_thread::get_id() != permit.caller_) return {};
    {
      std::lock_guard<std::mutex> lock(permit.mutex_);
      if (permit.use_ != Permit::Use::Fresh &&
          permit.use_ != Permit::Use::CancelAcknowledged) return {};
      permit.use_ = Permit::Use::Complete;
      if (!permit.token_.commit_backend()) return {};
    }
    return invoke(permit, std::forward<Callable>(callable), true);
  }
  void close() { core_.close(); }
  bool shutdown() {
    if (!core_.shutdown()) return false;
    std::unique_lock<std::mutex> lock(owner_mutex_);
    owner_cv_.wait(lock, [&] { return active_ == 0; });
    return true;
  }
  // External producers/parents must be closed and drained by their controller
  // first. Join has no owner-Gate mutex held, and precedes ANY cleanup permit.
  carla_owner::Retirement shutdown_and_retire(const carla_owner::Gate& gate) {
    detail::require(shutdown());
    return gate.retire();
  }
  bool joined() const { return core_.joined(); }
  std::thread::id worker_id() const { return core_.worker_id(); }
  bool on_worker_thread() const noexcept { return core_.on_worker_thread(); }
  void disable() { core_.disable(); }
  void inject_start_failure() { core_.inject_start_failure(); }
  void inject_allocation_failure() { core_.inject_allocation_failure(); }

 private:
  Report execute(Payload& payload) noexcept {
    Permit& permit = *payload.permit;
    {
      std::lock_guard<std::mutex> lock(permit.mutex_);
      detail::require(permit.use_ == Permit::Use::Accepted);
      if (!permit.token_.commit_backend()) return {};
    }
    return invoke(permit, [&]() noexcept { return backend_(payload.snapshot); }, false);
  }
  template <class Callable>
  Report invoke(Permit& permit, Callable&& callable, bool fallback) noexcept {
    detail::BackendScope scope;
    if (observer_) observer_->after_backend_commit(fallback);
    Reply reply = callable();
    Outcome outcome = Outcome::Completed;
    bool poison = !reply.value;
    if (reply.value) {
      auto classification = classifier_(*reply.value);
      poison = classification != ResultClass::Healthy;
      if (classification == ResultClass::Fatal) outcome = Outcome::Fatal;
    } else {
      outcome = Outcome::Unknown;
    }
    {
      std::lock_guard<std::mutex> lock(permit.mutex_);
      if (poison) permit.token_.poison();
      permit.token_.backend_returned();
    }
    return {outcome, std::move(reply.value)};
  }
  Backend backend_;
  Classifier classifier_;
  Observer* observer_;
  Core core_;
  std::mutex owner_mutex_;
  std::condition_variable owner_cv_;
  std::size_t active_ = 0;
};

}  // namespace carla_compute

#endif
