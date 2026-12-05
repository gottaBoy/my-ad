#ifndef CARLA_BACKEND_DSO_API_H
#define CARLA_BACKEND_DSO_API_H

#include <cstdint>

#define CARLA_DSO_EXPORT extern "C" __attribute__((visibility("default")))
struct BackendDsoRecord {
  std::uintptr_t worker_marker = 0;
  std::uintptr_t guard_marker = 0;
  std::uintptr_t separate_marker = 0;
  unsigned worker_active = 0;
  unsigned guard_active = 0;
  unsigned denied = 0;
  unsigned separate_thread_ok = 0;
  unsigned commits = 0;
  unsigned calls = 0;
  unsigned consumed = 0;
  unsigned joined = 0;
  unsigned cleanup_stages = 0;
  unsigned worker_identity_ok = 0;
  unsigned marker_restored = 0;
  unsigned guard_deleted = 0;
  unsigned guard_retained = 0;
};
struct BackendGuardApi {
  unsigned version;
  unsigned module;
  void (*prepare)();
  void (*probe)(BackendDsoRecord*);
  void (*complete)(BackendDsoRecord*);
  bool (*idle)();
};
struct BackendWorkerApi {
  unsigned version;
  void (*run)(const BackendGuardApi*, bool, BackendDsoRecord*);
  bool (*idle)();
};
using GuardEntry = const BackendGuardApi* (*)();
using WorkerEntry = const BackendWorkerApi* (*)();
#endif
