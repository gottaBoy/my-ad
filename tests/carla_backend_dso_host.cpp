#include "carla_backend_dso_api.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <limits.h>
#include <string>
#include <unistd.h>

namespace {
[[noreturn]] void fail(const char* message) {
  std::fprintf(stderr, "backend_dso_host: %s\n", message);
  std::exit(2);
}
void* load(const std::string& root, const char* name, int flags) {
  void* handle = dlopen((root + "/" + name).c_str(), RTLD_NOW | flags);
  if (!handle) fail(dlerror());
  return handle;
}
template<class T> T symbol(void* handle, const char* name) {
  void* value = dlsym(handle, name);
  if (!value) fail(dlerror());
  return reinterpret_cast<T>(value);
}
}
int main(int argc, char** argv) {
  if (argc != 2 || (std::strcmp(argv[1], "local") && std::strcmp(argv[1], "global"))) return 2;
  const int flags = !std::strcmp(argv[1], "local") ? RTLD_LOCAL : RTLD_GLOBAL;
  char executable[PATH_MAX + 1]{};
  const auto length = readlink("/proc/self/exe", executable, PATH_MAX);
  if (length <= 0 || length >= PATH_MAX) fail("cannot locate self-built fixture directory");
  std::string root(executable, static_cast<std::size_t>(length));
  root.resize(root.find_last_of('/'));
  // Only these three sibling self-built fixture libraries, never user paths.
  void* worker_handle = load(root, "libbackend_a.so", flags);
  void* first_handle = load(root, "libbackend_b.so", flags);
  void* second_handle = load(root, "libbackend_c.so", flags);
  const auto* worker = symbol<WorkerEntry>(worker_handle, "carla_backend_worker_api")();
  const auto* first = symbol<GuardEntry>(first_handle, "carla_backend_guard_api")();
  const auto* second = symbol<GuardEntry>(second_handle, "carla_backend_guard_api")();
  if (worker->version != 1 || first->version != 1 || second->version != 1 ||
      first->module != 1 || second->module != 2 || first == second) fail("fixture API mismatch");
  bool bypass = false;
  for (const auto* guard : {first, second}) {
    for (bool fallback : {false, true}) {
      BackendDsoRecord result;
      worker->run(guard, fallback, &result);
      if (result.commits != 1 || result.calls != 1 || result.consumed != 1 ||
          result.joined != 1 || result.cleanup_stages != 3 || !result.worker_identity_ok ||
          !result.marker_restored || !result.separate_thread_ok || !worker->idle() || !guard->idle())
        fail("normal canonical protocol/teardown invariant failed");
      const bool safe = result.worker_active && result.guard_active && result.denied == 63 &&
                        result.worker_marker == result.guard_marker &&
                        result.guard_deleted == 4 && result.guard_retained == 0;
      bypass = bypass || !safe;
      std::printf("{\"module\":%u,\"fallback\":%s,\"worker_active\":%u,"
                  "\"guard_active\":%u,\"denied\":%u,\"same_marker\":%s,"
                  "\"worker_marker\":%llu,\"guard_marker\":%llu,\"separate_marker\":%llu,"
                  "\"deleted\":%u,\"retained\":%u,\"separate_thread\":%u,"
                  "\"commits\":%u,\"calls\":%u,\"consumed\":%u,\"joined\":%u,"
                  "\"cleanup_stages\":%u,\"status\":\"%s\"}\n",
                  guard->module, fallback ? "true" : "false", result.worker_active,
                  result.guard_active, result.denied,
                  result.worker_marker == result.guard_marker ? "true" : "false",
                  static_cast<unsigned long long>(result.worker_marker),
                  static_cast<unsigned long long>(result.guard_marker),
                  static_cast<unsigned long long>(result.separate_marker),
                  result.guard_deleted, result.guard_retained, result.separate_thread_ok,
                  result.commits, result.calls, result.consumed, result.joined,
                  result.cleanup_stages, safe ? "SHARED_MARKER" : "GUARD_BYPASS");
    }
  }
  if (dlclose(second_handle) || dlclose(first_handle) || dlclose(worker_handle))
    fail("fixture dlclose failed");
  return bypass ? 3 : 0; // A reproduced guard bypass is never reported as PASS.
}
