#include "carla_backend_dso_api.h"
#include "carla_parent_admission.h"

#include <array>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <optional>
#include <thread>

namespace {
void check(bool condition) {
  if (!condition) {
    std::fputs("backend_dso_guard: fixture invariant failed\n", stderr);
    std::abort();
  }
}
struct Owner {
  explicit Owner(unsigned* deleted) : deleted(deleted) {}
  ~Owner() { ++*deleted; }
  unsigned* deleted;
};
using Controller = carla_parent::Controller<Owner>;
using Construction = carla_parent::Construction<Owner>;
struct Probe {
  unsigned deleted = 0;
  std::array<Controller, 3> controls;
  std::array<std::optional<Construction>, 3> constructions;
  Probe() {
    for (unsigned index = 0; index < controls.size(); ++index) {
      auto owner = std::make_unique<Owner>(&deleted);
      auto adopted = controls[index].adopt_for_construction(owner);
      check(adopted.has_value());
      constructions[index].emplace(std::move(*adopted));
      check(constructions[index].has_value() && !owner);
      check(constructions[index]->access() && constructions[index]->snapshot());
    }
  }
};
// Fixture-owned capabilities, never an alternative backend marker/authority.
thread_local std::unique_ptr<Probe> pending;
void retire(Controller& controller) {
  auto retirement = controller.retire(controller.key());
  check(retirement.kind() == carla_parent::RetirementKind::Leader);
  check(retirement.drain_scheduling() && retirement.drain());
  check(retirement.drain_resources([] { return true; }));
  check(retirement.cleanup_complete(true) && retirement.destroy());
}
void prepare() {
  check(!carla_compute::detail::in_backend() && !pending);
  pending = std::make_unique<Probe>();
}
void probe(BackendDsoRecord* result) {
  check(pending != nullptr);
  result->guard_marker = reinterpret_cast<std::uintptr_t>(&carla_compute::detail::in_backend());
  result->guard_active = carla_compute::detail::in_backend();
  auto& constructions = pending->constructions;
  if (!constructions[0]->access()) result->denied |= 1;
  if (!constructions[0]->snapshot()) result->denied |= 2;
  if (!constructions[0]->borrow_resource()) result->denied |= 4;
  if (!constructions[1]->publish()) result->denied |= 8;
  if (!constructions[2]->fail()) result->denied |= 16;
  Controller controller;
  auto owner = std::make_unique<Owner>(&pending->deleted);
  auto adopted = controller.adopt_for_construction(owner);
  if (!adopted && owner &&
      controller.snapshot().lifecycle == carla_parent::Lifecycle::Empty) {
    result->denied |= 32;
  } else {
    check(adopted && !owner);
    check(adopted->publish());
    retire(controller);
  }
  // A separate caller thread must have independent false TLS, may adopt its
  // own object, and may NOT use this thread's Construction capabilities.
  Probe* current = pending.get();
  std::thread caller([&] {
    result->separate_marker = reinterpret_cast<std::uintptr_t>(&carla_compute::detail::in_backend());
    bool valid = !carla_compute::detail::in_backend() &&
                 result->separate_marker != result->guard_marker &&
                 !current->constructions[0]->access() &&
                 !current->constructions[0]->snapshot() &&
                 !current->constructions[0]->borrow_resource();
    unsigned deleted = 0;
    Controller separate;
    auto owned = std::make_unique<Owner>(&deleted);
    auto construction = separate.adopt_for_construction(owned);
    valid = valid && construction && construction->access() && construction->snapshot();
    auto lease = construction->borrow_resource();
    valid = valid && lease && lease.access();
    lease = {};
    valid = valid && construction->publish();
    retire(separate);
    result->separate_thread_ok = valid && deleted == 1;
  });
  caller.join();
}
void complete(BackendDsoRecord* result) {
  check(pending && !carla_compute::detail::in_backend());
  for (unsigned index = 0; index < pending->controls.size(); ++index) {
    auto& controller = pending->controls[index];
    auto& construction = pending->constructions[index];
    if (controller.snapshot().lifecycle == carla_parent::Lifecycle::Constructing)
      check(construction->publish());
    if (controller.snapshot().lifecycle == carla_parent::Lifecycle::Open) {
      {
        auto parent = controller.enroll();
        check(parent && parent.access());
        auto lease = parent.borrow_resource();
        check(lease && lease.access());
        parent.result_ready(); parent.consume(); parent.scheduling_complete();
      }
      retire(controller);
    } else {
      check(controller.snapshot().lifecycle == carla_parent::Lifecycle::Failed);
      ++result->guard_retained; // Reproduced bypass fail() keeps ownership sticky.
    }
  }
  // The adoption-probe owner was deleted in either its declined unique_ptr
  // scope or a successful (unsafe) adoption. No manual delete of sticky owners.
  result->guard_deleted = pending->deleted;
  pending.reset();
}
bool idle() { return !carla_compute::detail::in_backend() && !pending; }
const BackendGuardApi api{1, CARLA_DSO_MODULE, prepare, probe, complete, idle};
}
CARLA_DSO_EXPORT const BackendGuardApi* carla_backend_guard_api() { return &api; }
