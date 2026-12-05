#include "carla_compute_worker.h"

#if !CARLA_COMPUTE_SHARED_BACKEND_MARKER
#error CARLA backend marker provider must use shared mode 1
#endif

// Strong, versioned definition. Hidden consumers import this function rather
// than defining another marker. Missing/duplicate providers are link errors.
extern "C" __attribute__((visibility("default")))
bool* carla_compute_backend_marker_v1() noexcept {
  static thread_local bool active = false;
  return &active;
}
