#include "carla_parent_admission.h"

class FDynamicRHI;

// Separate TU from Service::invoke: both must observe W's SAME canonical TLS.
bool construction_backend_denied(carla_parent::Construction<FDynamicRHI>& construction) {
  if (!carla_compute::detail::in_backend()) return false;
  const bool access = !construction.access() && !construction.snapshot();
  const bool borrow = !construction.borrow_resource();
  const bool publish = !construction.publish();
  const bool failure = !construction.fail();
  struct LocalOwner {};
  carla_parent::Controller<LocalOwner> controller;
  auto owner = std::make_unique<LocalOwner>();
  const bool adoption = !controller.adopt_for_construction(owner) && owner &&
      controller.snapshot().lifecycle == carla_parent::Lifecycle::Empty;
  return access && borrow && publish && failure && adoption;
}

bool construction_backend_abandon(
    std::optional<carla_parent::Construction<FDynamicRHI>>& construction) {
  if (!carla_compute::detail::in_backend()) return false;
  construction.reset(); // Housekeeping may retain failure; it grants no authority.
  return !construction;
}
