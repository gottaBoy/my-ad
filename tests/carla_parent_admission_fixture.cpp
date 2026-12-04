#include "carla_parent_admission.h"
#include "carla_owner_admission.h"

#include <atomic>
#include <cstdio>
#include <cstring>
#include <functional>
#include <string>
#include <thread>
#include <type_traits>

namespace {
void check(bool value) {
  if (!value) {
    std::fputs("parent fixture: always-on assertion failed\n", stderr);
    std::exit(2);
  }
}
class Event {
 public:
  void set() {
    std::lock_guard<std::mutex> lock(mutex_);
    set_ = true;
    cv_.notify_all();
  }
  void wait() {
    std::unique_lock<std::mutex> lock(mutex_);
    cv_.wait(lock, [this] { return set_; });
  }
 private:
  std::mutex mutex_;
  std::condition_variable cv_;
  bool set_ = false;
};
struct Counts {
  std::atomic<int> loads{0}, calls{0}, consumes{0}, tails{0}, cleanups{0}, deletes{0};
};
struct Owner;
using Controller = carla_parent::Controller<Owner>;
using Permit = carla_parent::Permit<Owner>;
using SharedParent = std::shared_ptr<Permit>;
struct Owner {
  explicit Owner(Counts& counts) : counts(counts) {}
  virtual ~Owner() {
    check(gate.snapshot().lifecycle == carla_owner::Lifecycle::Closed);
    if (on_delete) on_delete();
    ++counts.deletes;
  }
  virtual int compute() {
    check(value == 37);
    auto token = gate.enter(gate.key(), producer);
    check(token && token.first_access());
    if (on_compute) on_compute();
    check(token.commit_backend());
    ++counts.calls;
    token.backend_returned();
    token.finish();
    return value;
  }
  void cleanup() {
    auto retirement = gate.retire();
    check(retirement.kind() == carla_owner::RetirementKind::Leader);
    check(retirement.begin_rhi_device_cleanup() == carla_owner::CleanupStep::Run);
    if (on_cleanup) on_cleanup();
    retirement.end_rhi_device_cleanup();
    check(retirement.begin_device_destruction() == carla_owner::CleanupStep::Run);
    retirement.end_device_destruction();
    check(retirement.begin_rhi_tail() == carla_owner::CleanupStep::Run);
    retirement.end_rhi_tail();
    check(retirement.finish());
    ++counts.cleanups;
  }
  Counts& counts;
  carla_owner::Gate gate{1};
  carla_owner::Producer producer = gate.register_producer();
  int value = 37;
  std::function<void()> on_compute, on_cleanup, on_delete;
};
struct World {
  Counts counts;
  Controller controller;
  Owner* alias = nullptr;  // The selected UE global compatibility alias.
  explicit World(std::size_t capacity = 4096) : controller(capacity) {}
  void publish() {
    std::unique_ptr<Owner> owner(new Owner(counts));
    alias = owner.get();  // Serialized initialization, never a producer read.
    check(controller.publish(owner) && !owner);
  }
  void destroy() {
    auto retirement = controller.retire(controller.key());
    check(retirement.kind() == carla_parent::RetirementKind::Leader);
    check(retirement.drain());
    check(retirement.owner() == alias);
    retirement.owner()->cleanup();
    check(retirement.cleanup_complete(true));
    check(retirement.destroy());
    check(!retirement.destroy());
    alias = nullptr;
  }
};
int protected_wrapper(World& world, Permit& parent) {
  Owner* protected_owner = parent.access();
  // No raw alias or virtual dispatch before the accepted permit.
  check(world.controller.snapshot().parents > 0);
  Owner* raw = world.alias;
  ++world.counts.loads;
  check(raw == protected_owner);
  int result = raw->compute();
  parent.result_ready();
  return result;
}
struct Tail {
  explicit Tail(Counts& counts) : counts(counts), prior_deletes(counts.deletes) {}
  ~Tail() { check(counts.deletes == prior_deletes); ++counts.tails; }
  Counts& counts;
  const int prior_deletes;
};
// The same explicit member/argument lifetime shape as the selected UE proposal.
// There is no test queue, scheduler, cancellation or alternate execution core.
struct SelectedCompileTask {
  SharedParent parent;  // First member, destroyed after all dependent members.
  World& world;
  Tail shader_scope;
  SelectedCompileTask(World& world, SharedParent parent)
      : parent(std::move(parent)), world(world), shader_scope(world.counts) {}
  void compile() {
    Tail local_scope(world.counts);
    check(protected_wrapper(world, *parent) == 37);
    ++world.counts.consumes;
    parent->consume();
  }
};
SharedParent enroll(World& world) {
  auto parent = std::make_shared<Permit>(world.controller.enroll());
  check(bool(*parent));
  return parent;
}
void consume(World& world, Permit& parent) {
  Tail scope(world.counts);
  check(protected_wrapper(world, parent) == 37);
  ++world.counts.consumes;
  parent.consume();
  parent.scheduling_complete();
}
void closed_before_enroll(World& world) {
  world.publish();
  Event closed;
  std::thread rejected_caller([&] {
    closed.wait();
    auto rejected = world.controller.enroll();
    check(!rejected && rejected.rejection() == carla_parent::Rejection::Closed);
  });
  check(world.controller.close(world.controller.key()) == carla_parent::CloseResult::Started);
  closed.set();
  rejected_caller.join();
  world.destroy();
  check(world.counts.loads == 0);
}
void queued_after_close(World& world) {
  world.publish();
  auto parent = enroll(world);
  Event launch, finished, allow_tail;
  std::thread task([&world, parent, &launch, &finished, &allow_tail] {
    SelectedCompileTask selected(world, parent);
    launch.wait();
    check(world.controller.snapshot().lifecycle == carla_parent::Lifecycle::Closing);
    // The inner owner must remain Open until accepted parents have drained.
    check(world.alias->gate.snapshot().lifecycle == carla_owner::Lifecycle::Open);
    selected.compile();
    finished.set();
    allow_tail.wait();
  });
  parent->scheduling_complete();
  parent.reset();
  std::thread closer([&world] { world.destroy(); });
  world.controller.wait_for_closing();
  launch.set();
  finished.wait();
  check(world.counts.deletes == 0 && world.counts.consumes == 1);
  allow_tail.set();
  task.join();
  closer.join();
  check(world.counts.tails == 2 && world.counts.deletes == 1);
}
void direct_sync(World& world) {
  world.publish();
  Event accessed, release;
  world.alias->on_compute = [&] {
    check(world.controller.snapshot().parents == 1);
    accessed.set();
    release.wait();
  };
  std::thread direct([&world] {
    auto parent = world.controller.enroll();
    check(bool(parent));
    consume(world, parent);
  });
  accessed.wait();
  std::thread closer([&world] { world.destroy(); });
  world.controller.wait_for_closing();
  check(world.counts.deletes == 0);
  release.set();
  direct.join();
  closer.join();
}
void multiple(World& world) {
  world.publish();
  auto first = world.controller.enroll();
  auto second = world.controller.enroll();
  check(first && second);
  auto moved = std::move(first);
  check(!first && moved);
  check(world.controller.close(world.controller.key()) == carla_parent::CloseResult::Started);
  consume(world, moved);
  consume(world, second);
  moved = {};
  check(world.controller.snapshot().parents == 1 && world.counts.deletes == 0);
  second = {};
  world.destroy();
}
void identities(World& world) {
  world.publish();
  const auto key = world.controller.key();
  Controller foreign;
  auto wrong = world.controller.enroll(foreign.key());
  check(!wrong && wrong.rejection() == carla_parent::Rejection::ForeignController);
  auto stale = key;
  ++stale.generation;
  check(world.controller.enroll(stale).rejection() == carla_parent::Rejection::StaleGeneration);
  check(world.controller.close(foreign.key()) == carla_parent::CloseResult::ForeignController);
  check(world.controller.close(stale) == carla_parent::CloseResult::StaleGeneration);
  check(world.controller.retire(foreign.key()).kind() == carla_parent::RetirementKind::ForeignController);
  check(world.controller.retire(stale).kind() == carla_parent::RetirementKind::StaleGeneration);
  std::unique_ptr<Owner> replacement(new Owner(world.counts));
  check(!world.controller.publish(replacement) && bool(replacement));
  replacement->cleanup();
  replacement.reset();
  world.destroy();
  world.publish();
  check(world.controller.key().generation == key.generation + 1);
  check(world.controller.enroll(key).rejection() == carla_parent::Rejection::StaleGeneration);
  check(world.controller.retire(key).kind() == carla_parent::RetirementKind::StaleGeneration);
  world.destroy();
}
void concurrent_close(World& world, bool during_delete) {
  world.publish();
  Event reserved, finish;
  if (during_delete) {
    world.alias->on_delete = [&] { reserved.set(); finish.wait(); };
  }
  std::thread leader([&] {
    auto retirement = world.controller.retire(world.controller.key());
    check(retirement.kind() == carla_parent::RetirementKind::Leader);
    if (!during_delete) { reserved.set(); finish.wait(); }
    check(retirement.drain());
    retirement.owner()->cleanup();
    check(retirement.cleanup_complete(true) && retirement.destroy());
  });
  reserved.wait();
  std::thread follower([&] {
    check(world.controller.close(world.controller.key()) == carla_parent::CloseResult::AlreadyClosing);
    auto retirement = world.controller.retire(world.controller.key());
    check(retirement.kind() == carla_parent::RetirementKind::AlreadyDeleted);
  });
  world.controller.wait_for_retirement_waiters(1);
  finish.set();
  leader.join();
  follower.join();
  check(world.controller.close(world.controller.key()) == carla_parent::CloseResult::AlreadyDeleted);
  check(world.controller.retire(world.controller.key()).kind() == carla_parent::RetirementKind::AlreadyDeleted);
}
void abandonment(World& world, const char* scenario) {
  world.publish();
  if (std::strcmp(scenario, "abandoned-retirement") == 0) {
    auto retirement = world.controller.retire(world.controller.key());
    check(retirement.drain());
  } else if (std::strcmp(scenario, "cleanup-failed") == 0) {
    auto retirement = world.controller.retire(world.controller.key());
    check(retirement.drain());
    check(!retirement.cleanup_complete(false));
    check(!retirement.destroy());
  } else {
    auto parent = world.controller.enroll();
    if (std::strcmp(scenario, "abandoned-execution") == 0) (void)parent.access();
    if (std::strcmp(scenario, "unconsumed-result") == 0) {
      check(protected_wrapper(world, parent) == 37);
    }
    if (std::strcmp(scenario, "explicit-failure") == 0) parent.fail();
  }
  check(world.controller.snapshot().lifecycle == carla_parent::Lifecycle::Failed);
  check(world.controller.enroll().rejection() == carla_parent::Rejection::Failed);
  check(world.controller.retire(world.controller.key()).kind() == carla_parent::RetirementKind::Failed);
  std::unique_ptr<Owner> empty;
  check(!world.controller.publish(empty));
  check(world.counts.deletes == 0);
}
void reentrant(World& world) {
  world.publish();
  world.alias->on_compute = [&] { check(world.controller.snapshot().parents == 1); };
  world.alias->on_cleanup = [&] {
    check(world.controller.snapshot().parents == 0);
    check(world.controller.retire(world.controller.key()).kind() == carla_parent::RetirementKind::Reentrant);
    check(!world.controller.enroll());
  };
  world.alias->on_delete = [&] {
    check(world.controller.snapshot().lifecycle == carla_parent::Lifecycle::Deleting);
    check(!world.controller.enroll());
    check(world.controller.retire(world.controller.key()).kind() == carla_parent::RetirementKind::Reentrant);
  };
  { auto parent = world.controller.enroll(); consume(world, parent); }
  world.destroy();
}
void capacity(World& world) {
  world.publish();
  auto first = world.controller.enroll();
  check(bool(first));
  check(world.controller.enroll().rejection() == carla_parent::Rejection::Capacity);
  first.not_scheduled();
  first.scheduling_complete();
  first = {};
  { auto next = world.controller.enroll(); check(bool(next)); next.not_scheduled(); next.scheduling_complete(); }
  world.destroy();
}
void empty(World& world) {
  check(world.controller.enroll().rejection() == carla_parent::Rejection::NotPublished);
  check(world.controller.close(world.controller.key()) == carla_parent::CloseResult::NotPublished);
  check(world.controller.retire(world.controller.key()).kind() == carla_parent::RetirementKind::NotPublished);
  world.publish();
  world.destroy();
}
void publication(World& world) {
  Event published;
  std::thread reader([&] {
    published.wait();
    auto parent = world.controller.enroll();
    consume(world, parent);
  });
  world.publish();
  published.set();
  reader.join();
  world.destroy();
}
struct ReusedOwner final : Owner {
  explicit ReusedOwner(Counts& counts) : Owner(counts) {}
  static void* operator new(std::size_t, void* slot) { return slot; }
  static void operator delete(void*) {}
  static void operator delete(void*, void*) {}
};
void address_reuse(World& world) {
  std::aligned_storage_t<sizeof(ReusedOwner), alignof(ReusedOwner)> storage;
  std::unique_ptr<Owner> first(new (&storage) ReusedOwner(world.counts));
  world.alias = first.get();
  const auto address = reinterpret_cast<std::uintptr_t>(world.alias);
  check(world.controller.publish(first));
  const auto old_key = world.controller.key();
  world.destroy();
  std::unique_ptr<Owner> second(new (&storage) ReusedOwner(world.counts));
  world.alias = second.get();
  check(reinterpret_cast<std::uintptr_t>(world.alias) == address);
  check(world.controller.publish(second));
  check(world.controller.key().generation == old_key.generation + 1);
  check(world.controller.enroll(old_key).rejection() == carla_parent::Rejection::StaleGeneration);
  { auto parent = world.controller.enroll(); consume(world, parent); }
  world.destroy();
}
void failed_follower(World& world) {
  world.publish();
  Event reserved, abandon;
  std::thread leader([&] {
    auto retirement = world.controller.retire(world.controller.key());
    check(retirement.kind() == carla_parent::RetirementKind::Leader);
    reserved.set();
    abandon.wait();
    // The unfinished reservation is an unsafe outcome, not deletion.
  });
  reserved.wait();
  std::thread follower([&] {
    auto retirement = world.controller.retire(world.controller.key());
    check(retirement.kind() == carla_parent::RetirementKind::Failed);
  });
  world.controller.wait_for_retirement_waiters(1);
  abandon.set();
  leader.join();
  follower.join();
  check(world.controller.snapshot().failure == carla_parent::Failure::AbandonedRetirement);
  check(world.counts.deletes == 0);
}
void ticket_rules(World& world) {
  world.publish();
  auto original = world.controller.retire(world.controller.key());
  check(!original.cleanup_complete(true));
  check(!original.destroy());
  auto moved = std::move(original);
  check(moved.drain());
  bool wrong_thread = true;
  std::thread wrong([&] { wrong_thread = moved.cleanup_complete(true) || moved.destroy(); });
  wrong.join();
  check(!wrong_thread);
  moved.owner()->cleanup();
  check(moved.cleanup_complete(true) && moved.destroy());
}
void scheduling_barrier(World& world) {
  world.publish();
  auto parent = enroll(world);
  Event scheduling_drained;
  std::thread closer([&] {
    auto retirement = world.controller.retire(world.controller.key());
    check(retirement.drain_scheduling());
    scheduling_drained.set();  // The point at which PSO shutdown may start.
    check(retirement.drain());
    retirement.owner()->cleanup();
    check(retirement.cleanup_complete(true) && retirement.destroy());
  });
  world.controller.wait_for_closing();
  check(world.controller.snapshot().schedulers == 1);
  std::unique_ptr<SelectedCompileTask> task(new SelectedCompileTask(world, parent));
  parent->scheduling_complete();  // Actual accepted registration after close.
  parent.reset();
  scheduling_drained.wait();
  check(world.counts.deletes == 0);
  check(world.alias->gate.snapshot().lifecycle == carla_owner::Lifecycle::Open);
  task->compile();
  task.reset();
  closer.join();
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 2) return 2;
  const std::string scenario(argv[1]);
  World world(scenario == "capacity" ? 1 : 4096);
#if defined(CARLA_PARENT_FORCE_FAILURE)
  check(false);
#endif
  if (scenario == "close-before-enroll") closed_before_enroll(world);
  else if (scenario == "queued-after-close") queued_after_close(world);
  else if (scenario == "direct-sync") direct_sync(world);
  else if (scenario == "multiple") multiple(world);
  else if (scenario == "identities") identities(world);
  else if (scenario == "concurrent-close") concurrent_close(world, false);
  else if (scenario == "concurrent-delete") concurrent_close(world, true);
  else if (scenario == "reentrant") reentrant(world);
  else if (scenario == "capacity") capacity(world);
  else if (scenario == "empty") empty(world);
  else if (scenario == "publication") publication(world);
  else if (scenario == "address-reuse") address_reuse(world);
  else if (scenario == "failed-follower") failed_follower(world);
  else if (scenario == "ticket-rules") ticket_rules(world);
  else if (scenario == "scheduling-barrier") scheduling_barrier(world);
  else if (scenario == "abandoned-parent" || scenario == "abandoned-execution" ||
           scenario == "unconsumed-result" || scenario == "explicit-failure" ||
           scenario == "abandoned-retirement" || scenario == "cleanup-failed") {
    abandonment(world, argv[1]);
  } else if (scenario == "invariant-access") {
    Permit absent;
    absent.access();
  } else if (scenario == "invariant-consume") {
    world.publish();
    auto parent = world.controller.enroll();
    parent.consume();
  } else return 2;
  std::printf("{\"status\":\"PARENT_ADMISSION_CPU_PASS\",\"scenario\":\"%s\","
              "\"loads\":%d,\"calls\":%d,\"consumes\":%d,\"tails\":%d,"
              "\"cleanups\":%d,\"deletes\":%d,\"engine_integration\":false,"
              "\"profile_enabled\":false,\"gpu_runtime_tested\":false}\n",
              argv[1], world.counts.loads.load(), world.counts.calls.load(),
              world.counts.consumes.load(), world.counts.tails.load(),
              world.counts.cleanups.load(), world.counts.deletes.load());
}
