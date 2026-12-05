// Exercise the actual shared service and existing result/owner ledger.
#define main canonical_worker_fixture_main
#include "carla_compute_worker_fixture.cpp"
#undef main

#if defined(__cpp_exceptions)
#include "bridge_mock/bridge.h"
#endif
#include <cerrno>

namespace {
std::atomic<int> next_start_error{0};
std::atomic<int> create_calls{0}, create_successes{0}, join_calls{0};
std::atomic<int> last_start_error{0};
std::atomic<int> next_join_error{0};
}

extern "C" int __real_pthread_create(
    pthread_t*, const pthread_attr_t*, void* (*)(void*), void*);
extern "C" int __real_pthread_join(pthread_t, void**);
extern "C" int __wrap_pthread_create(
    pthread_t* thread, const pthread_attr_t* attributes,
    void* (*entry)(void*), void* argument) {
  ++create_calls;
  const int injected = next_start_error.exchange(0);
  const int error = injected ? injected :
      __real_pthread_create(thread, attributes, entry, argument);
  last_start_error = error;
  if (error == 0) ++create_successes;
  return error;
}
extern "C" int __wrap_pthread_join(pthread_t thread, void** result) {
  ++join_calls;
  const int injected = next_join_error.exchange(0);
  if (injected) return injected;
  return __real_pthread_join(thread, result);
}

namespace {
void failed_start(int error, bool later_success) {
  const int initial_join = join_calls;
  const int initial_create = create_calls;
  const int initial_success = create_successes;
  int auxiliary_joins = 0;
  {
    Fixture fixture;
    {
      auto token = fixture.enter();
      Worker::Permit permit(fixture.worker, token);
      next_start_error = error;
      auto submission = fixture.worker.submit(permit, Snapshot(0));
      check(last_start_error == error && create_calls == initial_create + 1 &&
            create_successes == initial_success, "real startup API error not observed");
      check(submission.outcome == Outcome::Declined && !submission.ticket.accepted(),
            "OS failure accepted or published job");
      check(fixture.context.total == 0 && fixture.observation.commits == 0 &&
            fixture.observation.finishes == 0 &&
            fixture.worker.worker_id() == std::thread::id(), "failed start dispatched backend");
      Worker foreign(Backend{&fixture.context}, {});
      check(foreign.submit(permit, Snapshot(0)).outcome == Outcome::Rejected,
            "foreign service accepted permit after start error");
      struct RejectRecursion : Before {
        Worker* worker;
        Worker::Permit* permit;
        void call(Context&, const Snapshot&) noexcept override {
          check(worker->submit(*permit, Snapshot(2)).outcome == Outcome::Rejected,
                "fallback recursively submitted");
          no_result(worker->fallback(*permit, Snapshot(2)));
          check(!worker->shutdown(), "fallback callback reentered shutdown");
        }
      } callback;
      callback.worker = &fixture.worker;
      callback.permit = &permit;
      fixture.context.before = &callback;
      const int before_auxiliary_join = join_calls;
      std::thread wrong_caller([&] {
        check(fixture.worker.submit(permit, Snapshot(2)).outcome == Outcome::Rejected,
              "foreign caller submitted after startup error");
        no_result(fixture.worker.fallback(permit, Snapshot(2)));
      });
      wrong_caller.join();
      auxiliary_joins = join_calls - before_auxiliary_join;
      fixture.context.take(fixture.worker.fallback_with(permit, [&]() noexcept {
        check(fixture.owner.snapshot().active == 1, "fallback owner lost");
        Snapshot original(0);
        return fixture.context.call(original);
      }), 0);
      check(fixture.context.threads[0] == std::this_thread::get_id() &&
            fixture.observation.commits == 1 && fixture.observation.fallback_commits == 1,
            "startup fallback was not original caller exactly once");
      no_result(fixture.worker.fallback(permit, Snapshot(0)));
      permit.finish();
      fixture.context.before = nullptr;
    }
    if (later_success) {
      auto token = fixture.enter();
      Worker::Permit permit(fixture.worker, token);
      const int before = create_calls;
      auto submission = fixture.worker.submit(permit, Snapshot(1));
      check(submission.ticket.accepted() && create_calls == before + 1 &&
            last_start_error == 0, "distinct later request could not start");
      fixture.context.take(submission.ticket.consume(), 1);
      check(fixture.context.threads[1] == fixture.worker.worker_id() &&
            fixture.context.threads[1] != std::this_thread::get_id(),
            "pthread worker_id observation or dedicated execution failed");
      permit.finish();
    }
    const int before_join = join_calls;
    fixture.finish();
    check(join_calls == before_join + (later_success ? 1 : 0),
          "failed start joined invalid handle or successful start not joined once");
    const int after_join = join_calls;
    check(fixture.worker.shutdown() && join_calls == after_join,
          "idempotent shutdown joined native thread twice");
  }
  check(join_calls == initial_join + auxiliary_joins + (later_success ? 1 : 0),
        "destructors joined an already joined/nonexistent worker");
}

void legacy_start() {
#if defined(__cpp_exceptions)
  const int before_create = create_calls;
  const int before_join = join_calls;
  int backend_calls = 0;
  {
    bridge_mock::Bridge bridge([&](const bridge_mock::Input&) {
      ++backend_calls;
      return bridge_mock::DriverResult{bridge_mock::success, 98};
    });
    auto owner = std::make_shared<int>(1);
    auto admission = bridge.admit(bridge.generation(), owner);
    bridge_mock::Input input;
    next_start_error = EAGAIN;
    auto submission = bridge.submit(admission, input);
    check(submission.outcome == Outcome::Declined && !submission.ticket.accepted() &&
          create_calls == before_create + 1 && last_start_error == EAGAIN &&
          backend_calls == 0, "legacy facade did not use same real startup boundary");
    auto result = bridge.fallback(admission, input);
    check(result.outcome == Outcome::Completed && result.driver &&
          result.driver->handle == 98 && backend_calls == 1, "legacy fallback changed");
    const auto rejected = bridge.fallback({}, input);
    check(rejected.outcome == Outcome::Rejected && !rejected.driver,
          "legacy foreign admission fallback accepted");
    admission = {};
    bridge.shutdown();
    check(bridge.joined() && join_calls == before_join, "legacy joined nonexistent worker");
  }
  check(join_calls == before_join, "legacy destructor joined invalid handle");
#else
  fail("legacy facade retains its exception-enabled contract");
#endif
}

void successful_start() {
  const int before_create = create_calls;
  const int before_success = create_successes;
  const int before_join = join_calls;
  {
    Fixture fixture;
    {
      auto token = fixture.enter();
      Worker::Permit permit(fixture.worker, token);
      auto submission = fixture.worker.submit(permit, Snapshot(0));
      check(submission.ticket.accepted() && create_calls == before_create + 1 &&
            create_successes == before_success + 1, "real pthread start missing");
      fixture.context.take(submission.ticket.consume(), 0);
      check(fixture.context.threads[0] == fixture.worker.worker_id() &&
            fixture.context.threads[0] != std::this_thread::get_id() &&
            fixture.observation.commits == 1 && fixture.observation.fallback_commits == 0,
            "normal native worker identity/commit changed");
      permit.finish();
    }
    fixture.finish();
    check(join_calls == before_join + 1, "real native join missing");
    fixture.worker.shutdown();
  }
  check(join_calls == before_join + 1, "native join repeated on destruction");
}

[[noreturn]] void join_error_retained(bool attempt_retirement) {
  Fixture fixture;
  {
    auto token = fixture.enter();
    Worker::Permit permit(fixture.worker, token);
    auto submission = fixture.worker.submit(permit, Snapshot(0));
    check(submission.ticket.accepted(), "join-error setup was not accepted");
    fixture.context.take(submission.ticket.consume(), 0);
    permit.finish();
  }
  const int before = join_calls;
  next_join_error = EDEADLK;
  check(!fixture.worker.shutdown() && !fixture.worker.joined() &&
        join_calls == before + 1, "join error falsely reported native join");
  check(!fixture.worker.shutdown() && join_calls == before + 1,
        "sticky join failure retried native join");
  check(fixture.owner.snapshot().lifecycle == carla_owner::Lifecycle::Open &&
        fixture.cleanup_stages == 0, "join failure retired/deleted owner");
  if (attempt_retirement) {
    std::puts("COMPUTE_NATIVE_JOIN_ERROR_BEFORE_RETIRE");
    std::fflush(stdout);
    fixture.worker.shutdown_and_retire(fixture.owner);
    fail("join failure allowed owner retirement");
  }
  std::puts("COMPUTE_NATIVE_JOIN_ERROR_RETAINED");
  std::fflush(stdout);
  // A failed join cannot authorize destruction. End this bounded child without
  // pretending that its retained service had a successful shutdown/destructor.
  std::_Exit(0);
}
}

int main(int argc, char** argv) {
  if (argc != 2) return 2;
  if (std::strcmp(argv[1], "start-errors") == 0) {
    failed_start(EAGAIN, false);
    failed_start(EPERM, false);
    failed_start(EINVAL, true);
  } else if (std::strcmp(argv[1], "success") == 0) {
    successful_start();
    // These existing cases exercise worker TLS through native exit callbacks,
    // recursive/foreign denial, cancellation, accepted drain and owner cleanup.
    recursive();
    queue_fifo();
    cancellation();
    drain_queued();
    thread_exit_callback();
    joined_thread_id();
  } else if (std::strcmp(argv[1], "legacy-error") == 0) {
    legacy_start();
  } else if (std::strcmp(argv[1], "join-error") == 0) {
    join_error_retained(false);
  } else if (std::strcmp(argv[1], "join-error-retire") == 0) {
    join_error_retained(true);
  } else return 2;
  std::puts("COMPUTE_NATIVE_START_CPU_PASS");
  return 0;
}
