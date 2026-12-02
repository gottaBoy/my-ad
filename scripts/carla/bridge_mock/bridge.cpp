#include "bridge.h"

#include <algorithm>
#include <stdexcept>
#include <system_error>
#include <utility>

namespace bridge_mock {

std::optional<Snapshot> Snapshot::capture(const Input& input) {
  if (input.next || input.specialization || input.allocator ||
      (input.flags & derivative_flag) || input.base_handle ||
      input.stage != compute_stage || !input.name) {
    return std::nullopt;
  }
  if (input.stage_next &&
      (input.stage_next->type != subgroup_type || input.stage_next->next)) {
    return std::nullopt;
  }
  Snapshot snapshot;
  std::size_t length = 0;
  while (length < snapshot.name_.size() && input.name[length] != '\0') {
    ++length;
  }
  if (length == snapshot.name_.size()) {
    return std::nullopt;
  }
  snapshot.input_ = input;
  std::copy_n(input.name, length + 1, snapshot.name_.begin());
  snapshot.has_subgroup_ = input.stage_next != nullptr;
  if (snapshot.has_subgroup_) {
    snapshot.subgroup_ = *input.stage_next;
  }
  snapshot.rebind();
  return snapshot;
}

Snapshot::Snapshot(Snapshot&& other) noexcept
    : input_(other.input_), name_(other.name_), subgroup_(other.subgroup_),
      has_subgroup_(other.has_subgroup_) {
  rebind();
}

Snapshot& Snapshot::operator=(Snapshot&& other) noexcept {
  if (this != &other) {
    input_ = other.input_;
    name_ = other.name_;
    subgroup_ = other.subgroup_;
    has_subgroup_ = other.has_subgroup_;
    rebind();
  }
  return *this;
}

void Snapshot::rebind() noexcept {
  input_.name = name_.data();
  input_.stage_next = has_subgroup_ ? &subgroup_ : nullptr;
}

struct Admission::State {
  State(Bridge* bridge, std::shared_ptr<void> owners)
      : bridge(bridge), owners(std::move(owners)) {}
  ~State() {
    // Outer owners are released by the original caller after consumption.
    owners.reset();
    bridge->release_admission();
  }
  Bridge* bridge;
  std::shared_ptr<void> owners;
  enum class Use { Fresh, Dispatched, CancelAcknowledged, Direct };
  Use use = Use::Fresh;
};

enum class Phase { Queued, Running, Terminal };

struct Job {
  Job(Bridge* bridge, Snapshot snapshot, Admission admission)
      : bridge(bridge), snapshot(std::move(snapshot)),
        admission(std::move(admission)) {}
  Bridge* bridge;
  Snapshot snapshot;
  Admission admission;
  Phase phase = Phase::Queued;  // Protected only by Bridge::queue_mutex_.
  std::mutex mutex;
  std::condition_variable cv;
  std::condition_variable observation;
  bool terminal = false;
  bool consumed = false;
  std::size_t predicate_checks = 0;
  Result result;
  // Consumption, rather than the worker's reference drop, owns final storage.
  // An abandoned accepted call retains owners and prevents unsafe teardown.
  std::shared_ptr<Job> until_consumed;
};

Admission::Admission(std::shared_ptr<State> state) : state_(std::move(state)) {}
Ticket::Ticket(std::shared_ptr<Job> job) : job_(std::move(job)) {}

Bridge::Bridge(Backend backend, Hooks hooks)
    : backend_(std::move(backend)), hooks_(std::move(hooks)) {}

Bridge::~Bridge() { shutdown(); }

Admission Bridge::admit(std::uint64_t generation, std::shared_ptr<void> owners) {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  if (closed_ || poisoned_ || generation != generation_ || !owners) {
    return {};
  }
  {
    std::lock_guard<std::mutex> queue_lock(queue_mutex_);
    if (std::this_thread::get_id() == worker_id_) {
      return {};
    }
  }
  auto state = std::make_shared<Admission::State>(this, std::move(owners));
  ++active_;
  return Admission(std::move(state));
}

bool Bridge::allowed(const Admission& admission) const {
  return admission.state_ && admission.state_->bridge == this &&
         !closed_ && !poisoned_;
}

void Bridge::release_admission() {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  if (active_ == 0) {
    std::terminate();
  }
  --active_;
  owner_cv_.notify_all();
}

bool Bridge::start() {
  // The owner mutex serializes startup and closes admission before join.
  if (worker_.joinable()) {
    return true;
  }
  if (fail_start_) {
    return false;
  }
  try {
    worker_ = std::thread(&Bridge::run, this);
  } catch (const std::system_error&) {
    return false;
  } catch (const std::bad_alloc&) {
    return false;
  }
  return true;
}

Submission Bridge::submit(const Admission& admission, const Input& input) {
  std::unique_lock<std::mutex> owner_lock(owner_mutex_);
  if (!allowed(admission)) {
    return {};
  }
  {
    std::lock_guard<std::mutex> queue_lock(queue_mutex_);
    if (std::this_thread::get_id() == worker_id_) {
      return {};  // Callback recursion has no safe synchronous fallback.
    }
  }
  if (admission.state_->use != Admission::State::Use::Fresh) {
    return {};
  }
  if (disabled_) {
    return {Outcome::Declined, {}};
  }
  auto snapshot = Snapshot::capture(input);
  if (!snapshot || fail_allocation_) {
    return {Outcome::Declined, {}};
  }
  std::shared_ptr<Job> job;
  try {
    job = std::make_shared<Job>(this, std::move(*snapshot), admission);
  } catch (const std::bad_alloc&) {
    return {Outcome::Declined, {}};
  } catch (const std::system_error&) {
    return {Outcome::Declined, {}};
  }
  if (!start()) {
    return {Outcome::Declined, {}};
  }
  {
    std::lock_guard<std::mutex> queue_lock(queue_mutex_);
    if (queue_.size() == capacity_) {
      return {Outcome::Declined, {}};
    }
    try {
      queue_.push_back(job);
    } catch (const std::bad_alloc&) {
      return {Outcome::Declined, {}};
    }
    job->until_consumed = job;
    admission.state_->use = Admission::State::Use::Dispatched;
    queue_cv_.notify_one();
  }
  return {Outcome::Accepted, Ticket(std::move(job))};
}

Result Bridge::fallback(const Admission& admission, const Input& input) {
  {
    std::lock_guard<std::mutex> lock(owner_mutex_);
    if (!allowed(admission) ||
        (admission.state_->use != Admission::State::Use::Fresh &&
         admission.state_->use != Admission::State::Use::CancelAcknowledged)) {
      return {};
    }
    {
      std::lock_guard<std::mutex> queue_lock(queue_mutex_);
      if (std::this_thread::get_id() == worker_id_) {
        return {};
      }
    }
    admission.state_->use = Admission::State::Use::Direct;
  }
  return invoke(input);
}

Result Bridge::invoke(const Input& input) {
  {
    std::lock_guard<std::mutex> lock(owner_mutex_);
    if (poisoned_) {
      return {};
    }
    // This protected decision commits the call as inflight. It may enter or
    // finish the backend after poison; poison forbids new decisions, not work
    // already committed. Shutdown retains its admitted outer owners.
  }
  try {
    if (hooks_.after_dispatch_commit) {
      hooks_.after_dispatch_commit(input);
    }
    DriverResult result = backend_(input);
    if (result.status == device_lost ||
        (result.status == success && result.handle == 0)) {
      poison();
    }
    return {result.status == success && result.handle == 0
                ? Outcome::Fatal
                : Outcome::Completed,
            result};
  } catch (...) {
    poison();
    return {Outcome::Unknown, std::nullopt};
  }
}

void Bridge::poison() {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  poisoned_ = true;
}

void Bridge::finish(std::shared_ptr<Job> job, Result result) {
  Job* terminal = job.get();
  std::unique_lock<std::mutex> lock(terminal->mutex);
  terminal->result = result;
  terminal->terminal = true;
  terminal->cv.notify_all();
  terminal->observation.notify_all();
  if (hooks_.before_final_unlock) {
    hooks_.before_final_unlock();
  }
  job.reset();
  // until_consumed keeps storage alive. The worker holds no owning reference
  // and makes no notification or access to job contents after the final unlock.
}

void Bridge::run() {
  {
    std::lock_guard<std::mutex> lock(queue_mutex_);
    worker_id_ = std::this_thread::get_id();
  }
  for (;;) {
    std::shared_ptr<Job> job;
    {
      std::unique_lock<std::mutex> lock(queue_mutex_);
      queue_cv_.wait(lock, [this] { return stop_ || !queue_.empty(); });
      if (queue_.empty()) {
        return;
      }
      job = std::move(queue_.front());
      queue_.pop_front();
      job->phase = Phase::Running;
    }
    bool poisoned;
    {
      std::lock_guard<std::mutex> lock(owner_mutex_);
      poisoned = poisoned_;
    }
    Result result = poisoned ? Result{} : invoke(job->snapshot.input());
    {
      std::lock_guard<std::mutex> lock(queue_mutex_);
      job->phase = Phase::Terminal;
    }
    finish(std::move(job), result);
  }
}

bool Ticket::cancel_queued() {
  if (!job_) {
    return false;
  }
  Bridge* bridge = job_->bridge;
  {
    std::lock_guard<std::mutex> lock(bridge->queue_mutex_);
    if (job_->phase != Phase::Queued) {
      return false;
    }
    auto position = std::find(bridge->queue_.begin(), bridge->queue_.end(), job_);
    if (position == bridge->queue_.end()) {
      throw std::logic_error("queued ticket missing from FIFO");
    }
    bridge->queue_.erase(position);
    job_->phase = Phase::Terminal;
  }
  // Cancellation cannot expose completion until the queue reference is removed.
  bridge->finish(job_, {Outcome::Cancelled, std::nullopt});
  return true;
}

bool Ticket::diagnose_running_deadline() {
  if (!job_) {
    return false;
  }
  std::lock_guard<std::mutex> lock(job_->bridge->queue_mutex_);
  return job_->phase == Phase::Running;
}

Result Ticket::consume() {
  if (!job_) {
    throw std::logic_error("cannot consume an unaccepted ticket");
  }
  Admission retained;
  std::shared_ptr<Job> storage;
  Result result;
  {
    std::unique_lock<std::mutex> lock(job_->mutex);
    while (!job_->terminal) {
      ++job_->predicate_checks;
      job_->observation.notify_all();
      job_->cv.wait(lock);
    }
    if (job_->consumed) {
      throw std::logic_error("ticket result already consumed");
    }
    job_->consumed = true;
    result = job_->result;
    retained = std::move(job_->admission);
    storage = std::move(job_->until_consumed);
  }
  if (result.outcome == Outcome::Cancelled) {
    std::lock_guard<std::mutex> lock(retained.state_->bridge->owner_mutex_);
    retained.state_->use = Admission::State::Use::CancelAcknowledged;
  }
  return result;
}

void Ticket::notify_spurious() {
  std::lock_guard<std::mutex> lock(job_->mutex);
  job_->cv.notify_all();
}

void Ticket::wait_for_predicate_checks(std::size_t count) {
  std::unique_lock<std::mutex> lock(job_->mutex);
  job_->observation.wait(lock, [this, count] {
    return job_->predicate_checks >= count;
  });
}

void Ticket::wait_for_terminal() {
  std::unique_lock<std::mutex> lock(job_->mutex);
  job_->observation.wait(lock, [this] { return job_->terminal; });
}

void Bridge::shutdown() {
  std::lock_guard<std::mutex> shutdown_lock(shutdown_mutex_);
  {
    std::lock_guard<std::mutex> lock(owner_mutex_);
    if (closed_) {
      return;
    }
    closed_ = true;
  }
  if (hooks_.on_shutdown_closed) {
    hooks_.on_shutdown_closed();
  }
  {
    std::lock_guard<std::mutex> lock(queue_mutex_);
    stop_ = true;
    queue_cv_.notify_all();
  }
  if (worker_.joinable()) {
    worker_.join();
  }
  {
    std::lock_guard<std::mutex> lock(queue_mutex_);
    joined_ = true;
  }
  if (hooks_.on_workers_joined) {
    hooks_.on_workers_joined();
  }
  std::unique_lock<std::mutex> lock(owner_mutex_);
  owner_cv_.wait(lock, [this] { return active_ == 0; });
}

bool Bridge::joined() const {
  std::lock_guard<std::mutex> lock(queue_mutex_);
  return joined_;
}

bool Bridge::poisoned() const {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  return poisoned_;
}

std::thread::id Bridge::worker_id() const {
  std::lock_guard<std::mutex> lock(queue_mutex_);
  return worker_id_;
}

void Bridge::disable() {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  disabled_ = true;
}

void Bridge::inject_start_failure() {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  fail_start_ = true;
}

void Bridge::inject_allocation_failure() {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  fail_allocation_ = true;
}

}  // namespace bridge_mock
