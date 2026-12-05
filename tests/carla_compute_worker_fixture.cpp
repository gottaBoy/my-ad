#include "carla_compute_worker.h"

#include <array>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

#ifdef CARLA_COMPUTE_ALLOCATOR_FAILURE
void* operator new(std::size_t, const std::nothrow_t&) noexcept { return nullptr; }
#endif

namespace {
using carla_compute::Outcome;
using carla_compute::ResultClass;

[[noreturn]] void fail(const char* reason) {
  std::fprintf(stderr, "compute_worker: %s\n", reason);
  std::fflush(stderr);
  std::_Exit(2);
}
void check(bool value, const char* reason) { if (!value) fail(reason); }

class Event {
 public:
  void set() { std::lock_guard<std::mutex> lock(mutex_); set_ = true; cv_.notify_all(); }
  void wait() { std::unique_lock<std::mutex> lock(mutex_); cv_.wait(lock, [&] { return set_; }); }
 private:
  std::mutex mutex_;
  std::condition_variable cv_;
  bool set_ = false;
};
class Latch {
 public:
  void enter() { entered_.set(); open_.wait(); }
  void wait() { entered_.wait(); }
  void open() { open_.set(); }
 private:
  Event entered_;
  Event open_;
};

struct Snapshot {
  explicit Snapshot(int id = 0) noexcept : id(id) { rebind(); }
  Snapshot(Snapshot&& other) noexcept
      : id(other.id), name(other.name), source(other.source), destination(other.destination) { rebind(); }
  Snapshot& operator=(Snapshot&& other) noexcept {
    id = other.id; name = other.name; source = other.source; destination = other.destination;
    rebind(); return *this;
  }
  Snapshot(const Snapshot&) = delete;
  int id;
  std::array<char, 24> name{{'e', 'n', 't', 'r', 'y', 0}};
  const char* entry = nullptr;
  const int* source = nullptr;
  int* destination = nullptr;
 private:
  void rebind() noexcept { entry = name.data(); }
};
enum class Status : int { Success = 0, Positive = 17, Ordinary = -9, Lost = -4 };
struct Handle { int identity; };
struct RawResult { Status status; Handle* handle; };
using Reply = carla_compute::BackendReply<RawResult>;
using Report = carla_compute::Result<RawResult>;
struct Context;
struct Before {
  virtual ~Before() = default;
  virtual void call(Context&, const Snapshot&) noexcept = 0;
};
struct Context {
  std::array<Handle, 8> handles{{{0}, {1}, {2}, {3}, {4}, {5}, {6}, {7}}};
  std::array<RawResult, 8> replies{};
  std::array<std::atomic<int>, 8> calls{};
  std::array<bool, 8> live{};
  std::array<std::thread::id, 8> threads{};
  std::mutex mutex;
  Before* before = nullptr;
  int unknown = -1;
  std::atomic<int> total{0};
  std::atomic<int> cleanups{0};
  Context() {
    for (std::size_t i = 0; i < replies.size(); ++i) replies[i] = {Status::Success, &handles[i]};
  }
  Reply call(const Snapshot& snapshot) noexcept {
    check(snapshot.id >= 0 && snapshot.id < 8, "invalid test request");
    const auto id = static_cast<std::size_t>(snapshot.id);
    check(std::strcmp(snapshot.entry, "entry") == 0, "owned snapshot move failed");
    check(calls[id].fetch_add(1) == 0, "backend called twice for a request");
    ++total;
    {
      std::lock_guard<std::mutex> lock(mutex);
      threads[id] = std::this_thread::get_id();
    }
    if (before) before->call(*this, snapshot);
    if (snapshot.source) check(*snapshot.source == 77, "publication visibility failed");
    if (snapshot.destination) *snapshot.destination = 88;
    if (unknown == snapshot.id) return {std::nullopt};
    std::lock_guard<std::mutex> lock(mutex);
    live[id] = replies[id].handle != nullptr;
    return {replies[id]};
  }
  void take(Report report, int id, Outcome expected = Outcome::Completed) {
    check(report.outcome == expected && report.driver.has_value(), "missing exact backend result");
    std::lock_guard<std::mutex> lock(mutex);
    const auto index = static_cast<std::size_t>(id);
    check(report.driver->status == replies[index].status &&
          report.driver->handle == replies[index].handle, "backend result/status/typed handle changed");
    if (report.driver->handle) {
      check(live[index], "handle lost or consumed twice");
      live[index] = false;
      ++cleanups;
    }
  }
};
struct Backend {
  Context* context;
#ifdef CARLA_COMPUTE_THROWING_BACKEND
  Reply operator()(const Snapshot& snapshot) { return context->call(snapshot); }
#else
  Reply operator()(const Snapshot& snapshot) noexcept { return context->call(snapshot); }
#endif
};
struct Classifier {
  ResultClass operator()(const RawResult& result) noexcept {
    if (result.status == Status::Success && !result.handle) return ResultClass::Fatal;
    return result.status == Status::Lost ? ResultClass::Poison : ResultClass::Healthy;
  }
};
using Worker = carla_compute::Service<Snapshot, Backend, Classifier>;

struct ThreadExitCheck {
  Worker* worker = nullptr;
  std::atomic<bool>* called = nullptr;
  ~ThreadExitCheck() {
    if (worker) {
      check(!worker->shutdown(), "thread-exit callback attempted self-join");
      *called = true;
    }
  }
};
ThreadExitCheck& thread_exit_check() {
  static thread_local ThreadExitCheck value;
  return value;
}

struct Observation : carla_compute::Observer {
  Latch* final_unlock = nullptr;
  Latch* fallback_commit = nullptr;
  Event closed;
  Event joined;
  std::atomic<int> finishes{0};
  std::atomic<int> commits{0};
  std::atomic<int> fallback_commits{0};
  void before_final_unlock() noexcept override {
    if (finishes++ == 0 && final_unlock) final_unlock->enter();
  }
  void after_backend_commit(bool fallback) noexcept override {
    ++commits;
    if (fallback) ++fallback_commits;
    if (fallback && fallback_commit) fallback_commit->enter();
  }
  void on_shutdown_closed() noexcept override { closed.set(); }
  void on_workers_joined() noexcept override { joined.set(); }
};
struct HoldFirst : Before {
  Latch hold;
  void call(Context&, const Snapshot& snapshot) noexcept override {
    if (snapshot.id == 0) hold.enter();
  }
};
void no_result(const Report& report, Outcome outcome = Outcome::Rejected) {
  check(report.outcome == outcome && !report.driver, "unexpected result or disposition");
}
struct Fixture {
  carla_owner::Gate owner{7};
  carla_owner::Producer producer = owner.register_producer();
  Context context;
  Observation observation;
  Worker worker{Backend{&context}, Classifier{}, &observation};
  std::atomic<int> cleanup_stages{0};
  carla_owner::Token enter() {
    auto token = owner.enter(owner.key(), producer);
    check(static_cast<bool>(token) && token.first_access(), "canonical access rejected");
    return token;
  }
  void cleanup(carla_owner::Retirement& retirement) {
    check(worker.joined(), "RHI cleanup authorized before native worker join");
    check(retirement.may_teardown(), "drained retirement missing");
    check(retirement.begin_rhi_device_cleanup() == carla_owner::CleanupStep::Run,
          "RHI live-device cleanup rejected");
    ++cleanup_stages;
    retirement.end_rhi_device_cleanup();
    {
      auto nested = owner.retire();
      check(nested.begin_device_destruction() == carla_owner::CleanupStep::Run, "body rejected");
      ++cleanup_stages;
      nested.end_device_destruction();
      check(nested.finish(), "nested finish failed");
    }
    check(retirement.begin_rhi_tail() == carla_owner::CleanupStep::Run, "tail rejected");
    ++cleanup_stages;
    retirement.end_rhi_tail();
    check(retirement.finish(), "whole cleanup failed");
  }
  void finish() {
    producer.close();
    auto retirement = worker.shutdown_and_retire(owner);
    cleanup(retirement);
    check(owner.snapshot().cleanup_outcome == carla_owner::CleanupOutcome::Complete,
          "canonical owner did not close all three stages");
    for (bool live : context.live) check(!live, "backend handle leak");
  }
};

void declines(const std::string& scenario) {
  Fixture f;
  {
    auto token = f.enter();
    Worker::Permit permit(f.worker, token);
    if (scenario == "disabled") f.worker.disable();
    if (scenario == "start-failure") f.worker.inject_start_failure();
    if (scenario == "allocation-failure") f.worker.inject_allocation_failure();
    if (scenario == "service-closed") { f.producer.close(); f.worker.close(); }
    if (scenario != "shape-decline") {
      auto submitted = f.worker.submit(permit, Snapshot(0));
      check(submitted.outcome == Outcome::Declined && !submitted.ticket.accepted(), "unsafe decline");
    }
    // Unsupported capture uses the original caller's typed synchronous body.
    f.context.take(f.worker.fallback_with(permit, [&]() noexcept {
      check(f.owner.snapshot().active == 1, "fallback lost canonical admission");
      Snapshot original(0);
      return f.context.call(original);
    }), 0);
    check(f.context.threads[0] == std::this_thread::get_id(), "fallback left original caller");
    no_result(f.worker.fallback(permit, Snapshot(0)));
    permit.finish();
    check(f.owner.snapshot().active == 1, "finish prematurely released token");
  }
  f.finish();
  check(f.context.total == 1 && f.context.cleanups == 1, "fallback count changed");
}

void queue_fifo() {
  Fixture f;
  HoldFirst first;
  f.context.before = &first;
  {
    auto token0 = f.enter();
    auto token1 = f.enter();
    auto token2 = f.enter();
    Worker::Permit p0(f.worker, token0), p1(f.worker, token1), p2(f.worker, token2);
    auto one = f.worker.submit(p0, Snapshot(0));
    check(one.ticket.accepted(), "first request declined");
    first.hold.wait();
    auto two = f.worker.submit(p1, Snapshot(1));
    check(two.ticket.accepted(), "waiting slot declined");
    auto full = f.worker.submit(p2, Snapshot(2));
    check(full.outcome == Outcome::Declined && !full.ticket.accepted(), "FIFO exceeded one slot");
    check(!one.ticket.cancel_queued() && one.ticket.diagnose_running_deadline(), "running timeout cancelled");
    std::thread wrong_caller([&] {
      check(f.worker.submit(p0, Snapshot(3)).outcome == Outcome::Rejected, "wrong caller submitted");
      no_result(f.worker.fallback(p0, Snapshot(3)));
      no_result(one.ticket.consume());
    });
    wrong_caller.join();
    no_result(f.worker.fallback(p0, Snapshot(0)));
    no_result(f.worker.fallback(p1, Snapshot(1)));
    f.context.take(f.worker.fallback(p2, Snapshot(2)), 2);
    no_result(f.worker.fallback(p2, Snapshot(2)));
    first.hold.open();
    f.context.take(one.ticket.consume(), 0);
    f.context.take(two.ticket.consume(), 1);
    no_result(one.ticket.consume());
    check(f.context.threads[0] == f.worker.worker_id() &&
          f.context.threads[1] == f.worker.worker_id() &&
          f.context.threads[2] == std::this_thread::get_id(), "dedicated thread/FIFO identity changed");
    p0.finish(); p1.finish(); p2.finish();
  }
  f.finish();
  check(f.context.total == 3 && f.context.cleanups == 3, "queue/fallback counts changed");
}

void drain_queued() {
  Fixture f;
  HoldFirst first;
  f.context.before = &first;
  std::thread closer;
  {
    auto token0 = f.enter(), token1 = f.enter();
    Worker::Permit p0(f.worker, token0), p1(f.worker, token1);
    auto one = f.worker.submit(p0, Snapshot(0));
    first.hold.wait();
    auto two = f.worker.submit(p1, Snapshot(1));
    check(two.ticket.accepted(), "queued drain request declined");
    closer = std::thread([&] { f.finish(); });
    f.observation.closed.wait();
    check(!f.worker.joined() && f.cleanup_stages == 0 && f.owner.snapshot().active == 2,
          "close skipped running/queued canonical operations");
    first.hold.open();
    f.context.take(one.ticket.consume(), 0);
    f.context.take(two.ticket.consume(), 1);
    f.observation.joined.wait();
    check(f.context.threads[0] == f.context.threads[1] && f.context.total == 2 &&
          f.cleanup_stages == 0 && f.owner.snapshot().active == 2,
          "FIFO drain/join lost outer publication lifetime");
    p0.finish(); p1.finish();
  }
  closer.join();
  check(f.cleanup_stages == 3, "queued drain did not complete all owner stages");
}

void visibility_join() {
  Fixture f;
  Latch final_access, publication;
  f.observation.final_unlock = &final_access;
  Event ready;
  Worker::Ticket observed;
  std::atomic<bool> consumed{false};
  std::atomic<bool> local_guard_alive{false};
  std::atomic<bool> teardown_done{false};
  std::thread::id guard_destroyer;
  std::thread::id caller_id;
  std::thread caller([&] {
    caller_id = std::this_thread::get_id();
    auto token = f.enter();  // BEFORE borrowed values, module/cache guard and capture.
    struct Guard {
      std::atomic<bool>& alive;
      std::thread::id& destroyer;
      Guard(std::atomic<bool>& alive, std::thread::id& destroyer) : alive(alive), destroyer(destroyer) {
        alive = true;
      }
      ~Guard() { destroyer = std::this_thread::get_id(); alive = false; }
    } caller_guard(local_guard_alive, guard_destroyer);
    Worker::Permit permit(f.worker, token);
    int published = 77, completed = 0;
    Snapshot snapshot(0);
    snapshot.source = &published; snapshot.destination = &completed;
    auto submission = f.worker.submit(permit, std::move(snapshot));
    check(submission.ticket.accepted(), "visibility request declined");
    observed = submission.ticket;
    ready.set();
    f.context.take(submission.ticket.consume(), 0);
    check(completed == 88, "worker completion invisible");
    consumed = true;
    publication.enter();  // caller result publication and local cleanup still covered.
    permit.finish();
  });
  ready.wait();
  final_access.wait();
  check(!consumed && f.owner.snapshot().active == 1 && local_guard_alive, "final unlock lost owners");
  std::thread closer([&] { f.finish(); teardown_done = true; });
  f.observation.closed.wait();
  check(!teardown_done && f.cleanup_stages == 0 && !f.worker.joined(), "premature cleanup/join");
  final_access.open();
  publication.wait();
  f.observation.joined.wait();
  check(consumed && local_guard_alive && f.owner.snapshot().active == 1 &&
        f.cleanup_stages == 0 && !teardown_done, "join ignored consume/publication outer scope");
  publication.open();
  caller.join();
  closer.join();
  check(!local_guard_alive && guard_destroyer == caller_id &&
        f.context.threads[0] != caller_id && f.cleanup_stages == 3, "caller cleanup moved to worker");
}

void spurious_deadline() {
  Fixture f;
  HoldFirst first;
  f.context.before = &first;
  Event ready;
  Worker::Ticket observed;
  std::atomic<bool> consumed{false};
  std::thread caller([&] {
    auto token = f.enter();
    Worker::Permit permit(f.worker, token);
    auto submission = f.worker.submit(permit, Snapshot(0));
    observed = submission.ticket;
    ready.set();
    f.context.take(submission.ticket.consume(), 0);
    consumed = true;
    permit.finish();
  });
  ready.wait(); first.hold.wait();
  no_result(observed.consume());  // A foreign observer cannot steal the result.
  observed.wait_for_predicate_checks(1);
  observed.notify_spurious();
  observed.wait_for_predicate_checks(2);
  check(!observed.cancel_queued() && observed.diagnose_running_deadline(), "running deadline not diagnostic");
  check(!consumed && f.owner.snapshot().active == 1, "spurious wake/deadline released outer token");
  first.hold.open();
  caller.join();
  f.finish();
}

void cancellation() {
  Fixture f;
  HoldFirst first;
  Latch final_cancel;
  f.context.before = &first;
  f.observation.final_unlock = &final_cancel;
  Event ready, fallback_done;
  Worker::Ticket observed;
  std::atomic<bool> consumed{false};
  {
    auto token = f.enter();
    Worker::Permit permit(f.worker, token);
    auto one = f.worker.submit(permit, Snapshot(0));
    first.hold.wait();
    std::thread caller([&] {
      auto second_token = f.enter();
      Worker::Permit second_permit(f.worker, second_token);
      auto two = f.worker.submit(second_permit, Snapshot(1));
      observed = two.ticket; ready.set();
      no_result(two.ticket.consume(), Outcome::Cancelled);
      consumed = true;
      f.context.take(f.worker.fallback(second_permit, Snapshot(1)), 1);
      no_result(f.worker.fallback(second_permit, Snapshot(1)));
      second_permit.finish(); fallback_done.set();
    });
    ready.wait();
    observed.wait_for_predicate_checks(1);
    std::thread canceller([&] { check(observed.cancel_queued(), "queued cancellation failed"); });
    final_cancel.wait();
    check(!consumed && f.context.calls[1] == 0 && f.owner.snapshot().active == 2,
          "cancel acknowledgement escaped final unlock");
    final_cancel.open();
    canceller.join();
    fallback_done.wait();
    caller.join();
    check(!observed.cancel_queued(), "cancel acknowledged twice");
    first.hold.open();
    f.context.take(one.ticket.consume(), 0);
    permit.finish();
  }
  f.finish();
  check(f.context.total == 2 && f.context.cleanups == 2, "cancel fallback duplicated backend");
}

void poison_crossing() {
  Fixture f;
  HoldFirst first;
  Latch committed_fallback;
  f.context.before = &first;
  f.context.replies[0].status = Status::Lost;  // -4, deliberately not old mock -9.
  f.context.replies[3].status = Status::Positive;
  f.observation.fallback_commit = &committed_fallback;
  {
    auto t0 = f.enter(), t1 = f.enter(), t2 = f.enter();
    Worker::Permit p0(f.worker, t0), p1(f.worker, t1), p2(f.worker, t2);
    auto one = f.worker.submit(p0, Snapshot(0));
    first.hold.wait();
    auto queued = f.worker.submit(p1, Snapshot(1));
    std::thread fallback([&] {
      auto token = f.enter();
      Worker::Permit permit(f.worker, token);
      f.context.take(f.worker.fallback(permit, Snapshot(3)), 3);
      no_result(f.worker.fallback(permit, Snapshot(3)));
      permit.finish();
    });
    committed_fallback.wait();
    first.hold.open();
    f.context.take(one.ticket.consume(), 0);
    no_result(queued.ticket.consume());
    check(f.owner.snapshot().poisoned && f.context.calls[1] == 0, "queued backend bypassed canonical poison");
    no_result(f.worker.fallback(p1, Snapshot(1)));
    no_result(f.worker.fallback(p2, Snapshot(2)));
    check(f.context.total == 1, "uncommitted fallback bypassed canonical poison");
    auto denied = f.owner.enter(f.owner.key(), f.producer);
    check(!denied && denied.rejection() == carla_owner::Rejection::Poisoned, "poison allowed new admission");
    committed_fallback.open();
    fallback.join();
    check(f.context.total == 2 && f.context.cleanups == 2, "precommitted result lost across poison");
    p0.finish(); p1.finish(); p2.finish();
  }
  f.finish();
}

void closing_fallback() {
  Fixture f;
  std::thread closer, joiner;
  {
    auto token = f.enter();
    Worker::Permit permit(f.worker, token);
    f.producer.close();
    f.worker.close();
    joiner = std::thread([&] { check(f.worker.shutdown(), "join failed"); });
    f.observation.joined.wait();
    closer = std::thread([&] {
      auto retirement = f.owner.retire();
      check(f.worker.shutdown(), "worker shutdown failed");
      f.cleanup(retirement);
    });
    f.owner.wait_for_closing();
    auto submission = f.worker.submit(permit, Snapshot(0));
    check(submission.outcome == Outcome::Declined, "service close accepted new work");
    f.context.take(f.worker.fallback(permit, Snapshot(0)), 0);
    permit.finish();
    check(f.cleanup_stages == 0 && f.owner.snapshot().active == 1,
          "Closing revoked outer access or skipped token drain");
  }
  joiner.join();
  closer.join();
  check(f.cleanup_stages == 3 &&
        f.owner.snapshot().cleanup_outcome == carla_owner::CleanupOutcome::Complete,
        "Closing fallback failed to drain and finish cleanup");
}

void results(bool unknown) {
  Fixture f;
  f.context.replies[1].status = Status::Positive;
  f.context.replies[2].status = Status::Ordinary;
  f.context.replies[3].handle = nullptr;
  if (unknown) f.context.unknown = 0;
  for (int id = 0; id < (unknown ? 1 : 4); ++id) {
    auto token = f.enter();
    Worker::Permit permit(f.worker, token);
    auto submission = f.worker.submit(permit, Snapshot(id));
    if (unknown) no_result(submission.ticket.consume(), Outcome::Unknown);
    else f.context.take(submission.ticket.consume(), id, id == 3 ? Outcome::Fatal : Outcome::Completed);
    no_result(f.worker.fallback(permit, Snapshot(id)));
    permit.finish();
  }
  check(f.owner.snapshot().poisoned, "unknown/invariant result did not poison owner");
  f.finish();
  check(f.context.cleanups == (unknown ? 0 : 3), "exact nonzero status handle cleanup failed");
}

void recursive() {
  Fixture f;
  struct Recursive : Before {
    Worker* worker;
    Worker::Permit* permit;
    void call(Context&, const Snapshot&) noexcept override {
      check(worker->submit(*permit, Snapshot(1)).outcome == Outcome::Rejected, "recursive submit accepted");
      no_result(worker->fallback(*permit, Snapshot(1)));
      check(!worker->shutdown(), "callback shutdown joined its own worker");
    }
  } callback;
  callback.worker = &f.worker;
  {
    auto token = f.enter();
    Worker::Permit permit(f.worker, token);
    callback.permit = &permit;
    f.context.before = &callback;
    auto submitted = f.worker.submit(permit, Snapshot(0));
    f.context.take(submitted.ticket.consume(), 0);
    permit.finish();
  }
  f.finish();
  check(f.context.total == 1, "recursive call entered backend");
}

void abandoned_ticket() {
  Fixture f;
  Event dropped;
  Latch rescue;
  std::atomic<bool> shutdown_done{false};
  std::thread caller([&] {
    auto token = f.enter();
    Worker::Permit permit(f.worker, token);
    auto submitted = f.worker.submit(permit, Snapshot(0));
    auto recovery = submitted.ticket;
    submitted.ticket = {};  // Lose the primary ticket; the accepted job retains itself.
    recovery.wait_for_terminal();
    dropped.set();
    rescue.enter();
    f.context.take(recovery.consume(), 0);
    permit.finish();
  });
  dropped.wait(); rescue.wait();
  std::thread closer([&] { f.finish(); shutdown_done = true; });
  f.observation.joined.wait();
  check(!shutdown_done && f.owner.snapshot().active == 1 && f.cleanup_stages == 0 &&
        f.context.cleanups == 0, "unconsumed accepted job falsely retired owner");
  rescue.open();
  caller.join(); closer.join();
}

void abandoned_permit_blocks() {
  Fixture f;
  std::thread closer;
  {
    auto token = f.enter();
    Worker::Permit permit(f.worker, token);
    auto submitted = f.worker.submit(permit, Snapshot(0));
    submitted.ticket.wait_for_terminal();
    submitted.ticket = {};  // No recovery copy: this accepted result is abandoned.
    closer = std::thread([&] {
      f.worker.shutdown();
      fail("abandoned admission incorrectly allowed shutdown");
    });
    f.observation.joined.wait();
    check(f.owner.snapshot().active == 1 && f.cleanup_stages == 0 &&
          f.context.cleanups == 0 && f.context.live[0], "abandonment released resources");
    std::puts("{\"status\":\"COMPUTE_WORKER_ABANDONED_RETAINED\","
              "\"active\":1,\"native_worker_joined\":true,"
              "\"retained_handle\":true,\"cleanup_stages\":0}");
    std::fflush(stdout);
    // The bounded parent intentionally times out and reaps this child. Leaving
    // the permit blocks forever; it cannot discard the handle or free owners.
  }
  fail("abandoned permit destructor incorrectly returned");
}

void joined_thread_id() {
  Fixture f;
  {
    auto token = f.enter();
    Worker::Permit permit(f.worker, token);
    auto submitted = f.worker.submit(permit, Snapshot(0));
    f.context.take(submitted.ticket.consume(), 0);
    permit.finish();
  }
  check(f.worker.shutdown(), "first native join failed");
  // Native IDs may be reused immediately. An unrelated closer must still be
  // allowed even when its ID happens to equal the now-retired worker's ID.
  std::thread closer([&] { check(f.worker.shutdown(), "retired worker ID rejected valid closer"); });
  closer.join();
  f.finish();
}

void thread_exit_callback() {
  Fixture f;
  std::atomic<bool> called{false};
  struct ExitCallback : Before {
    Worker* worker;
    std::atomic<bool>* called;
    void call(Context&, const Snapshot&) noexcept override {
      auto& callback = thread_exit_check();
      callback.worker = worker;
      callback.called = called;
    }
  } callback;
  callback.worker = &f.worker;
  callback.called = &called;
  f.context.before = &callback;
  {
    auto token = f.enter();
    Worker::Permit permit(f.worker, token);
    auto submitted = f.worker.submit(permit, Snapshot(0));
    f.context.take(submitted.ticket.consume(), 0);
    permit.finish();
  }
  f.finish();
  check(called, "native thread-exit callback did not run before cleanup");
}

}  // namespace

int main(int argc, char** argv) {
#ifdef CARLA_COMPUTE_FORCE_FAILURE
  fail("forced always-on fixture failure");
#endif
  if (argc != 2) return 2;
  const std::string scenario = argv[1];
  if (scenario == "disabled" || scenario == "start-failure" ||
      scenario == "allocation-failure" || scenario == "service-closed" ||
      scenario == "shape-decline" || scenario == "allocation-null") declines(scenario);
  else if (scenario == "queue-fifo") queue_fifo();
  else if (scenario == "drain-queued") drain_queued();
  else if (scenario == "visibility-join") visibility_join();
  else if (scenario == "spurious-deadline") spurious_deadline();
  else if (scenario == "queued-cancel") cancellation();
  else if (scenario == "poison-crossing") poison_crossing();
  else if (scenario == "closing-fallback") closing_fallback();
  else if (scenario == "exact-results") results(false);
  else if (scenario == "unknown-result") results(true);
  else if (scenario == "recursive") recursive();
  else if (scenario == "abandoned-ticket") abandoned_ticket();
  else if (scenario == "abandoned-permit") abandoned_permit_blocks();
  else if (scenario == "joined-thread-id") joined_thread_id();
  else if (scenario == "thread-exit-callback") thread_exit_callback();
  else return 2;
  std::printf("{\"status\":\"COMPUTE_WORKER_CPU_PASS\",\"scenario\":\"%s\","
              "\"engine_integration\":false,\"gpu_runtime_tested\":false,"
              "\"carla_runtime_accepted\":false,\"thread_sanitizer\":\"NOT_RUN\"}\n", argv[1]);
  return 0;
}
