#include "bridge.h"

#include <algorithm>
#include <stdexcept>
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
  while (length < snapshot.name_.size() && input.name[length] != '\0') ++length;
  if (length == snapshot.name_.size()) return std::nullopt;
  snapshot.input_ = input;
  std::copy_n(input.name, length + 1, snapshot.name_.begin());
  snapshot.has_subgroup_ = input.stage_next != nullptr;
  if (snapshot.has_subgroup_) snapshot.subgroup_ = *input.stage_next;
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
    owners.reset();  // The original caller owns the outer resource release.
    bridge->release_admission();
  }
  Bridge* bridge;
  std::shared_ptr<void> owners;
  enum class Use { Fresh, Dispatched, CancelAcknowledged, Direct };
  Use use = Use::Fresh;  // Bridge::owner_mutex_
};

Admission::Admission(std::shared_ptr<State> state) : state_(std::move(state)) {}
Ticket::Ticket(Core::Ticket ticket) : ticket_(std::move(ticket)) {}
Bridge::Bridge(Backend backend, Hooks hooks)
    : backend_(std::move(backend)), hooks_(std::move(hooks)),
      core_(Execute{this}, this) {}
Bridge::~Bridge() { shutdown(); }

Admission Bridge::admit(std::uint64_t generation, std::shared_ptr<void> owners) {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  if (closed_ || poisoned_ || generation != generation_ || !owners ||
      carla_compute::detail::in_backend() ||
      core_.on_worker_thread()) return {};
  auto state = std::make_shared<Admission::State>(this, std::move(owners));
  ++active_;
  return Admission(std::move(state));
}
bool Bridge::allowed(const Admission& admission) const {
  // Closing new admission never revokes an already admitted caller fallback.
  return admission.state_ && admission.state_->bridge == this && !poisoned_;
}
void Bridge::release_admission() {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  carla_compute::detail::require(active_ != 0);
  --active_;
  owner_cv_.notify_all();
}
Submission Bridge::submit(const Admission& admission, const Input& input) {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  if (!allowed(admission) || carla_compute::detail::in_backend() ||
      core_.on_worker_thread() ||
      admission.state_->use != Admission::State::Use::Fresh) return {};
  if (closed_) return {Outcome::Declined, {}};
  auto snapshot = Snapshot::capture(input);
  if (!snapshot) return {Outcome::Declined, {}};
  auto submission = core_.submit(Payload{std::move(*snapshot), admission});
  if (submission.outcome == Outcome::Accepted) {
    admission.state_->use = Admission::State::Use::Dispatched;
  }
  return {submission.outcome, Ticket(std::move(submission.ticket))};
}
Result Bridge::fallback(const Admission& admission, const Input& input) {
  {
    std::lock_guard<std::mutex> lock(owner_mutex_);
    if (!allowed(admission) || carla_compute::detail::in_backend() ||
        core_.on_worker_thread() ||
        (admission.state_->use != Admission::State::Use::Fresh &&
         admission.state_->use != Admission::State::Use::CancelAcknowledged)) return {};
    admission.state_->use = Admission::State::Use::Direct;
  }
  return invoke(input);
}
Result Bridge::invoke(const Input& input) noexcept {
  {
    std::lock_guard<std::mutex> lock(owner_mutex_);
    if (poisoned_) return {};
    // This is the legacy facade's irrevocable poison-guarded decision.
  }
  carla_compute::detail::BackendScope scope;
  // Exception containment belongs ONLY to this exception-enabled fake facade.
  // Service requires a noexcept backend and has no catch/unwinding contract.
  try {
    if (hooks_.after_dispatch_commit) hooks_.after_dispatch_commit(input);
    DriverResult result = backend_(input);
    if (result.status == device_lost || (result.status == success && !result.handle)) poison();
    return {result.status == success && !result.handle ? Outcome::Fatal : Outcome::Completed, result};
  } catch (...) {
    poison();
    return {Outcome::Unknown, std::nullopt};
  }
}
void Bridge::poison() {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  poisoned_ = true;
}
Result Execute::operator()(Payload& payload) noexcept {
  return bridge->invoke(payload.snapshot.input());
}
bool Ticket::cancel_queued() { return ticket_.cancel_queued(); }
bool Ticket::diagnose_running_deadline() { return ticket_.diagnose_running_deadline(); }
Result Ticket::consume() {
  auto completion = ticket_.consume();
  if (!completion) throw std::logic_error("ticket result unavailable or already consumed");
  if (completion->result.outcome == Outcome::Cancelled) {
    auto& retained = completion->payload.admission;
    std::lock_guard<std::mutex> lock(retained.state_->bridge->owner_mutex_);
    retained.state_->use = Admission::State::Use::CancelAcknowledged;
  }
  return std::move(completion->result);
}
void Ticket::notify_spurious() { ticket_.notify_spurious(); }
void Ticket::wait_for_predicate_checks(std::size_t count) { ticket_.wait_for_predicate_checks(count); }
void Ticket::wait_for_terminal() { ticket_.wait_for_terminal(); }
void Bridge::shutdown() {
  // Native thread-exit callbacks run after the backend guard has cleared.
  if (carla_compute::detail::in_backend() || core_.on_worker_thread()) return;
  std::lock_guard<std::mutex> shutdown_lock(shutdown_mutex_);
  {
    std::lock_guard<std::mutex> lock(owner_mutex_);
    closed_ = true;
  }
  carla_compute::detail::require(core_.shutdown());
  std::unique_lock<std::mutex> lock(owner_mutex_);
  owner_cv_.wait(lock, [this] { return active_ == 0; });
}
void Bridge::before_final_unlock() noexcept {
  if (hooks_.before_final_unlock) hooks_.before_final_unlock();
}
void Bridge::on_shutdown_closed() noexcept {
  if (hooks_.on_shutdown_closed) hooks_.on_shutdown_closed();
}
void Bridge::on_workers_joined() noexcept {
  if (hooks_.on_workers_joined) hooks_.on_workers_joined();
}
bool Bridge::joined() const { return core_.joined(); }
bool Bridge::poisoned() const {
  std::lock_guard<std::mutex> lock(owner_mutex_);
  return poisoned_;
}
std::thread::id Bridge::worker_id() const { return core_.worker_id(); }
void Bridge::disable() { core_.disable(); }
void Bridge::inject_start_failure() { core_.inject_start_failure(); }
void Bridge::inject_allocation_failure() { core_.inject_allocation_failure(); }

}  // namespace bridge_mock
