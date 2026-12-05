#define main canonical_worker_fixture_main
#include "carla_compute_worker_fixture.cpp"
#undef main
#include "carla_parent_admission.h"
#include <vector>

namespace {
using Controller = carla_parent::Controller<Fixture>;
using Lease = carla_parent::ResourceLease<Fixture>;
struct Asset {
  Lease owner; // Last member cleanup, after the destructor's final enqueue/use.
  Report result;
  int id;
  std::atomic<int> refs{1};
  std::vector<Asset*>& pending;
  std::mutex& mutex;
  Asset(Lease lease, Report report, int id, std::vector<Asset*>& queue, std::mutex& lock)
      : owner(std::move(lease)), result(std::move(report)), id(id), pending(queue), mutex(lock) {}
  void release() {
    auto wake = owner.wake(); // Before decrement, while this is still alive.
    if (refs.fetch_sub(1) == 1) {
      {
        std::lock_guard<std::mutex> lock(mutex);
        pending.push_back(this); // CPU stand-in for the EXISTING UE delete queue.
      }
      wake.notify(); // No this/virtual/member access after publication.
    }
  }
  ~Asset() {
    Fixture* fixture = owner.access();
    check(fixture != nullptr, "last-ref destructor lost exact adopted owner");
    check(fixture->owner.snapshot().lifecycle == carla_owner::Lifecycle::Open,
          "inner owner retired before last-ref cleanup");
    fixture->context.take(std::move(result), id);
  }
};

void resource_flow(bool external, bool lost_wake, bool error = false) {
  Controller control;
  auto object = std::make_unique<Fixture>();
  Fixture* identity = object.get();
  if (error) identity->context.replies[0].status = Status::Ordinary;
  check(control.publish(object), "publish actual owner");
  std::vector<Asset*> pending;
  std::mutex pending_mutex;
  Asset* asset = nullptr;
  carla_parent::ResourceWake<Fixture> wake_after_delete;
  {
    auto parent = control.enroll();
    Fixture* fixture = parent.access();
    auto lease = parent.borrow_resource();
    check(lease.access() == identity, "owner lease identity");
    wake_after_delete = lease.wake();
    auto token = fixture->enter();
    Worker::Permit permit(fixture->worker, token);
    auto job = fixture->worker.submit(permit, Snapshot(0));
    check(job.ticket.accepted(), "same W queue accepted");
    asset = new Asset(std::move(lease), job.ticket.consume(), 0, pending, pending_mutex);
    if (external) ++asset->refs;
    permit.finish();
    parent.result_ready(); parent.consume(); parent.scheduling_complete();
    check(!parent.borrow_resource(), "consumed parent minted another resource");
  }
  Event after_flush, released;
  std::thread last_ref;
  if (external) {
    last_ref = std::thread([&] {
      after_flush.wait();
      check(control.snapshot().lifecycle == carla_parent::Lifecycle::Closing,
            "external reference did not survive close/create return");
      check(asset->owner.access() == identity, "Closing revoked cleanup authority");
      asset->release();
      released.set();
    });
  }
  auto retirement = control.retire(control.key());
  check(retirement.drain_scheduling() && retirement.drain(), "parent scopes drain");
  check(!control.enroll(), "close allowed fresh producer");
  check(!retirement.cleanup_complete(true) && !retirement.destroy(),
        "resource count failed to guard physical deletion");
  check(identity->worker.shutdown(), "actual W join before cache release/resource wait");
  asset->release(); // Drop the actual owning cache ref OUTSIDE all map locks.
  int progresses = 0;
  check(retirement.drain_resources([&] {
    ++progresses;
    check(progresses <= 3, "resource drain polled/spun");
    check(control.snapshot().parents == 0, "progress held G lock");
    check(control.retire(control.key()).kind() == carla_parent::RetirementKind::Reentrant,
          "nested callback retired twice");
    std::vector<Asset*> batch;
    {
      std::lock_guard<std::mutex> lock(pending_mutex);
      batch.swap(pending);
    }
    for (Asset* item : batch) delete item;
    if (external && progresses == 1) {
      after_flush.set();
      if (lost_wake) released.wait(); // Last Release occurs AFTER flush, BEFORE wait.
    }
    return true;
  }), "progress-driven final-ref drain failed");
  if (external) last_ref.join();
  check(control.snapshot().resources == 0 && control.cleanup_ready(identity),
        "resource authority not drained");
  auto inner = identity->worker.shutdown_and_retire(identity->owner);
  identity->cleanup(inner);
  check(identity->context.cleanups == 1, "nonnull handle not consumed exactly once");
  check(retirement.cleanup_complete(true) && retirement.destroy(), "delete after native enqueue");
  const auto epoch = control.snapshot().resource_epoch;
  wake_after_delete.notify();
  check(control.snapshot().resource_epoch == epoch, "Deleted wake authorized/changed owner");
}

void identity_and_capacity() {
  Controller control(2, 1), foreign;
  auto object = std::make_unique<Fixture>();
  check(control.publish(object), "identity publish");
  const auto first_key = control.key();
  {
    auto parent = control.enroll();
    check(!parent.borrow_resource(), "Accepted but not Executing parent minted lease");
    Fixture* owner = parent.access();
    auto lease = parent.borrow_resource();
    check(lease && !parent.borrow_resource(), "separate resource bound not enforced");
    auto bad = lease.key(); ++bad.controller;
    check(!lease.access(bad) && !lease.access(foreign.key()), "foreign getter dereferenced owner");
    bad = lease.key(); ++bad.generation;
    check(!lease.access(bad), "stale getter dereferenced owner");
    Lease moved(std::move(lease));
    check(!lease.access() && moved.access() == owner, "move did not retain exact borrow");
    control.close(first_key);
    moved = {};
    auto accepted_child = parent.borrow_resource();
    check(accepted_child.access() == owner && !control.enroll(),
          "accepted parent cannot complete resource creation across close");
    parent.result_ready(); parent.consume(); parent.scheduling_complete();
  }
  auto retirement = control.retire(first_key);
  check(retirement.drain_scheduling() && retirement.drain(), "identity parents drain");
  check(retirement.drain_resources([] { return true; }), "partial construction borrow released");
  retirement.owner()->finish();
  check(retirement.cleanup_complete(true) && retirement.destroy(), "first generation delete");
  auto next = std::make_unique<Fixture>();
  check(control.publish(next) && !control.enroll(first_key), "new generation accepted old identity");
  {
    auto parent = control.enroll();
    Fixture* owner = parent.access();
    auto lease = parent.borrow_resource();
    check(!lease.access(first_key) && lease.access() == owner, "new owner accepted stale getter");
    parent.result_ready(); parent.consume(); parent.scheduling_complete();
  }
  auto final = control.retire(control.key());
  check(final.drain_scheduling() && final.drain() &&
        final.drain_resources([] { return true; }), "new generation drain");
  final.owner()->finish();
  check(final.cleanup_complete(true) && final.destroy(), "new generation cleanup");
}

void unsupported_progress() {
  Controller control;
  auto object = std::make_unique<Fixture>();
  check(control.publish(object), "unsupported publish");
  auto retirement = control.retire(control.key());
  check(retirement.drain_scheduling() && retirement.drain(), "unsupported parent drain");
  check(!retirement.drain_resources([] { return false; }), "unsupported flush accepted");
  check(control.snapshot().failure == carla_parent::Failure::CleanupFailed &&
        !retirement.destroy(), "unsupported flush authorized deletion");
  // Deliberate sticky retained owner, not a successful cleanup result.
}
void epoch_overflow() {
  carla_parent::detail::State<Fixture> state(1, 1);
  state.resource_epoch = std::numeric_limits<std::uint64_t>::max();
  carla_parent::detail::resource_changed(state);
  check(state.lifecycle == carla_parent::Lifecycle::Failed &&
        state.failure == carla_parent::Failure::ResourceEpochOverflow &&
        state.resource_epoch == std::numeric_limits<std::uint64_t>::max(),
        "epoch wrapped instead of retaining sticky failure");
}
}
int main(int argc, char** argv) {
  if (argc != 2) return 2;
  if (!std::strcmp(argv[1], "external")) resource_flow(true, false);
  else if (!std::strcmp(argv[1], "lost-wake")) resource_flow(true, true);
  else if (!std::strcmp(argv[1], "cache-only")) resource_flow(false, false);
  else if (!std::strcmp(argv[1], "identity")) identity_and_capacity();
  else if (!std::strcmp(argv[1], "unsupported")) unsupported_progress();
  else if (!std::strcmp(argv[1], "error")) resource_flow(true, true, true);
  else if (!std::strcmp(argv[1], "epoch-overflow")) epoch_overflow();
  else return 2;
  std::puts("COMPUTE_RESOURCE_CPU_PASS");
  return 0;
}
