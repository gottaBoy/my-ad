#include "carla_backend_dso_api.h"
#include "carla_compute_worker.h"

#include <cstdio>
#include <cstdlib>
#include <cerrno>
#include <memory>
#include <new>

extern "C" int __real_pthread_create(pthread_t*, const pthread_attr_t*,
                                    void* (*)(void*), void*);
namespace {
void check(bool condition) {
  if (!condition) {
    std::fputs("backend_dso_worker: fixture invariant failed\n", stderr);
    std::abort();
  }
}
// Only fixture startup plumbing: prepare actual Construction capabilities on
// the native worker BEFORE W::run/BackendScope, and clean them after W::run.
// It does not supply or bypass a canonical authorization decision.
const BackendGuardApi* startup_guard = nullptr;
BackendDsoRecord* startup_result = nullptr;
struct Start {
  void* (*body)(void*);
  void* argument;
  const BackendGuardApi* guard;
  BackendDsoRecord* result;
};
void* start(void* input) {
  std::unique_ptr<Start> context(static_cast<Start*>(input));
  context->guard->prepare();
  void* returned = context->body(context->argument);
  context->guard->complete(context->result);
  return returned;
}
struct Input {
  const BackendGuardApi* guard;
  BackendDsoRecord* result;
  std::thread::id caller;
  bool fallback;
  void* service;
  bool (*on_worker)(void*);
};
struct Backend {
  carla_compute::BackendReply<int> operator()(const Input& input) noexcept {
    auto& result = *input.result;
    result.worker_marker = reinterpret_cast<std::uintptr_t>(&carla_compute::detail::in_backend());
    result.worker_active = carla_compute::detail::in_backend();
    result.worker_identity_ok = (std::this_thread::get_id() == input.caller) == input.fallback &&
                               input.on_worker(input.service) == !input.fallback;
    ++result.calls;
    input.guard->probe(&result);
    check(carla_compute::detail::in_backend());
    return {42};
  }
};
struct Classifier {
  carla_compute::ResultClass operator()(int result) const noexcept {
    check(result == 42);
    return carla_compute::ResultClass::Healthy;
  }
};
struct Observer : carla_compute::Observer {
  explicit Observer(BackendDsoRecord& result) : result(result) {}
  void after_backend_commit(bool) noexcept final { ++result.commits; }
  void on_workers_joined() noexcept final { ++result.joined; }
  BackendDsoRecord& result;
};
using Service = carla_compute::Service<Input, Backend, Classifier>;
void run(const BackendGuardApi* guard, bool fallback, BackendDsoRecord* result) {
  check(guard && guard->version == 1 && guard->idle() && !carla_compute::detail::in_backend());
  carla_owner::Gate owner(1);
  const auto producer = owner.register_producer();
  Observer observer(*result);
  Service service(Backend{}, Classifier{}, &observer);
  if (fallback) {
    guard->prepare();
    service.disable();
  }
  startup_guard = guard;
  startup_result = result;
  {
    auto token = owner.enter(owner.key(), producer);
    check(token && token.first_access());
    Service::Permit permit(service, token);
    Input snapshot{guard, result, std::this_thread::get_id(), fallback, &service,
                   [](void* value) { return static_cast<Service*>(value)->on_worker_thread(); }};
    auto submission = service.submit(permit, snapshot);
    Service::Report report;
    if (fallback) {
      check(submission.outcome == carla_compute::Outcome::Declined &&
            !submission.ticket.accepted());
      report = service.fallback(permit, snapshot);
      guard->complete(result);
    } else {
      check(submission.outcome == carla_compute::Outcome::Accepted &&
            submission.ticket.accepted());
      report = submission.ticket.consume();
    }
    check(report.outcome == carla_compute::Outcome::Completed && report.driver &&
          *report.driver == 42);
    ++result->consumed;
    permit.finish();
  }
  startup_guard = nullptr;
  startup_result = nullptr;
  auto retirement = service.shutdown_and_retire(owner);
  check(service.joined());
  check(retirement.begin_rhi_device_cleanup() == carla_owner::CleanupStep::Run);
  retirement.end_rhi_device_cleanup(); ++result->cleanup_stages;
  check(retirement.begin_device_destruction() == carla_owner::CleanupStep::Run);
  retirement.end_device_destruction(); ++result->cleanup_stages;
  check(retirement.begin_rhi_tail() == carla_owner::CleanupStep::Run);
  retirement.end_rhi_tail(); ++result->cleanup_stages;
  check(retirement.finish());
  result->marker_restored = !carla_compute::detail::in_backend() && guard->idle();
}
bool idle() { return !carla_compute::detail::in_backend(); }
const BackendWorkerApi api{1, run, idle};
}
extern "C" int __wrap_pthread_create(pthread_t* thread, const pthread_attr_t* attributes,
                                    void* (*body)(void*), void* argument) {
  check(startup_guard && startup_result);
  auto context = std::unique_ptr<Start>(new (std::nothrow)
      Start{body, argument, startup_guard, startup_result});
  if (!context) return ENOMEM;
  const int error = __real_pthread_create(thread, attributes, start, context.get());
  if (error == 0) context.release();
  return error;
}
CARLA_DSO_EXPORT const BackendWorkerApi* carla_backend_worker_api() { return &api; }
