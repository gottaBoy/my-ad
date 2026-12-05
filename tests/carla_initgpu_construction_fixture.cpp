#include "carla_parent_admission.h"

#include <atomic>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <memory>
#include <thread>
#include <type_traits>

static void verify(bool value) { if (!value) std::abort(); }
static std::atomic<unsigned> deleted{0};
struct Owner { ~Owner() { ++deleted; } };
using Controller = carla_parent::Controller<Owner>;
using Construction = carla_parent::Construction<Owner>;
static_assert(!std::is_default_constructible<Construction>::value, "no forged construction");
static_assert(!std::is_copy_constructible<Construction>::value, "one obligation");
static_assert(!std::is_move_assignable<Construction>::value, "no dropped obligation");

static void finish(Controller& controller) {
  auto retirement = controller.retire(controller.key());
  verify(retirement.kind() == carla_parent::RetirementKind::Leader);
  verify(retirement.drain_scheduling() && retirement.drain());
  verify(retirement.drain_resources([] { return true; }));
  verify(retirement.cleanup_complete(true) && retirement.destroy());
}

static void publication() {
  Controller controller;
  auto owner = std::make_unique<Owner>();
  Owner* exact = owner.get();
  auto construction = controller.adopt_for_construction(owner);
  verify(construction && !owner && construction->access() == exact);
  const auto key = construction->key();
  const auto before = controller.snapshot();
  verify(before.lifecycle == carla_parent::Lifecycle::Constructing &&
         before.constructions == 1 && !before.parents && !before.schedulers);
  verify(!controller.enroll() && !controller.cleanup_ready(exact));
  auto lease = construction->borrow_resource();
  verify(lease && lease.access() == exact && controller.snapshot().resources == 1);
  verify(!lease.access({key.controller + 1, key.generation}));
  auto rejected_owner = std::make_unique<Owner>();
  verify(!controller.adopt_for_construction(rejected_owner) && rejected_owner);
  rejected_owner.reset();
  std::atomic<bool> denied{false};
  std::thread worker([&] {
    denied = !construction->access() && !construction->borrow_resource() &&
             !construction->publish() && !construction->fail();
  });
  worker.join();
  verify(denied);
  auto moved = std::move(*construction);
  verify(!construction->access() && moved.access() == exact);
  verify(moved.publish());
  verify(!moved.publish() && !moved.access() && !moved.borrow_resource());
  verify(controller.key().controller == key.controller &&
         controller.key().generation == key.generation &&
         controller.snapshot().constructions == 0);
  {
    auto parent = controller.enroll(key);
    verify(parent && parent.access() == exact);
    parent.result_ready();
    parent.consume();
    parent.scheduling_complete();
  }
  auto wake = lease.wake();
  auto retirement = controller.retire(key);
  verify(retirement.drain_scheduling() && retirement.drain());
  verify(!retirement.cleanup_complete(true) && !retirement.destroy());
  const auto epoch = controller.snapshot().resource_epoch;
  lease = {};
  verify(controller.snapshot().resource_epoch > epoch);
  verify(retirement.drain_resources([] { return true; }));
  verify(retirement.cleanup_complete(true) && retirement.destroy());
  auto replacement = std::make_unique<Owner>();
  auto next = controller.adopt_for_construction(replacement);
  verify(next && next->key().generation == key.generation + 1 && next->publish());
  const auto current_epoch = controller.snapshot().resource_epoch;
  wake.notify();
  verify(controller.snapshot().resource_epoch == current_epoch);
  verify(!controller.enroll(key));
  finish(controller);
  Controller legacy;
  auto portable = std::make_unique<Owner>();
  verify(legacy.publish(portable) && !portable && legacy.snapshot().constructions == 0);
  finish(legacy);
  verify(deleted == 4);
}

static void retained(const char* mode) {
  Controller controller(4, 1);
  Owner* retained = nullptr;
  {
    auto owner = std::make_unique<Owner>();
    retained = owner.get();
    auto construction = controller.adopt_for_construction(owner);
    verify(construction && !owner);
    verify(controller.snapshot().constructions == 1);
    if (!std::strcmp(mode, "capacity")) {
      auto lease = construction->borrow_resource();
      verify(lease && !construction->borrow_resource());
      verify(construction->fail() && !construction->publish());
      verify(lease.access() == retained); // Failed retains last-cleanup authority.
    } else if (!std::strcmp(mode, "fail")) {
      verify(construction->fail());
    } else if (!std::strcmp(mode, "close")) {
      verify(controller.close(construction->key()) == carla_parent::CloseResult::Failed);
    } else if (!std::strcmp(mode, "retire")) {
      // Zero ordinary counts must not cause a same-thread wait or permit deletion.
      auto retirement = controller.retire(construction->key());
      verify(retirement.kind() == carla_parent::RetirementKind::Failed);
      verify(!retirement.drain() && !retirement.cleanup_complete(true) && !retirement.destroy());
    } else if (!std::strcmp(mode, "foreign-close")) {
      std::thread closer([&] {
        verify(controller.close(construction->key()) == carla_parent::CloseResult::Failed);
      });
      closer.join();
    } else if (std::strcmp(mode, "abandon")) {
      std::abort();
    }
    if (std::strcmp(mode, "abandon")) {
      verify(!construction->publish() && !construction->borrow_resource());
    }
    verify(deleted == 0);
  }
  verify(controller.snapshot().lifecycle == carla_parent::Lifecycle::Failed &&
         controller.snapshot().constructions == 0 && !controller.cleanup_ready(retained));
  verify(controller.retire(controller.key()).kind() == carla_parent::RetirementKind::Failed);
  verify(!controller.enroll() && deleted == 0);
  // Deliberately retained adopted ownership is reclaimed only by process exit.
}

int main(int argc, char** argv) {
  if (argc != 2) return 2;
  if (!std::strcmp(argv[1], "publication")) publication();
  else if (!std::strcmp(argv[1], "capacity") || !std::strcmp(argv[1], "fail") ||
           !std::strcmp(argv[1], "close") || !std::strcmp(argv[1], "retire") ||
           !std::strcmp(argv[1], "foreign-close") || !std::strcmp(argv[1], "abandon")) {
    retained(argv[1]);
  } else return 2;
  std::cout << "CONSTRUCTION_CPU_PASS\n";
}
