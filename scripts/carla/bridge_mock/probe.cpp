#include "bridge.h"

#include <algorithm>
#include <atomic>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <fcntl.h>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <utility>
#include <vector>

namespace {
using namespace bridge_mock;

[[noreturn]] void fail(const std::string& reason) {
  std::fprintf(stderr, "bridge_cpu_mock: %s\n", reason.c_str());
  std::fflush(stderr);
  // Failed fixture assertions terminate the process, including blocked test
  // gates. Successful scenarios always drain and join normally.
  std::_Exit(2);
}

void check(bool condition, const std::string& reason) {
  if (!condition) fail(reason);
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

class Gate {
 public:
  void enter() {
    entered_.set();
    released_.wait();
  }
  void wait() { entered_.wait(); }
  void open() { released_.set(); }
 private:
  Event entered_;
  Event released_;
};

class Thread {
 public:
  template <class Function>
  explicit Thread(Function function)
      : thread_([function = std::move(function)] {
          try {
            function();
          } catch (const std::exception& error) {
            fail(std::string("test thread exception: ") + error.what());
          } catch (...) {
            fail("unknown test thread exception");
          }
        }) {}
  ~Thread() {
    if (thread_.joinable()) {
      thread_.join();
    }
  }
  void join() {
    thread_.join();
  }
 private:
  std::thread thread_;
};

struct Resources {
  Resources(std::atomic<int>& destroyed, std::thread::id& destroy_thread,
            std::atomic<bool>& joined, std::atomic<bool>& early_destroy)
      : destroyed(destroyed), destroy_thread(destroy_thread), joined(joined),
        early_destroy(early_destroy) {}
  ~Resources() {
    if (!joined) early_destroy = true;
    destroy_thread = std::this_thread::get_id();
    ++destroyed;
  }
  std::atomic<int>& destroyed;
  std::thread::id& destroy_thread;
  std::atomic<bool>& joined;
  std::atomic<bool>& early_destroy;
  const std::uint64_t device = 101;
  const std::uint64_t cache = 102;
  const std::uint64_t module = 103;
  const std::uint64_t layout = 104;
};

struct RequestLedger {
  std::atomic<int> destroyed{0};
  std::thread::id destroy_thread;
};

struct RequestOwners {
  RequestOwners(std::shared_ptr<Resources> resources, RequestLedger& ledger)
      : resources(std::move(resources)), ledger(ledger) {}
  ~RequestOwners() {
    ledger.destroy_thread = std::this_thread::get_id();
    ++ledger.destroyed;
  }
  std::shared_ptr<Resources> resources;
  RequestLedger& ledger;
};

thread_local bool caller_fallback = false;

struct Seen {
  std::thread::id thread;
  std::string name;
  std::uint32_t subgroup = 0;
  std::uint32_t flags = 0;
  std::uint32_t stage_flags = 0;
  std::uint32_t type = 0;
  std::uint32_t stage_type = 0;
  int base_index = 0;
};

struct Fake {
  std::weak_ptr<Resources> resources;
  std::mutex mutex;
  std::vector<Seen> seen;
  std::vector<DriverResult> replies;
  std::map<std::uint64_t, int> live_handles;
  std::size_t calls = 0;
  std::size_t fallbacks = 0;
  std::size_t cleanups = 0;
  std::uint64_t expected_cache = 102;
  std::function<void(std::size_t, const Input&)> before;

  DriverResult call(const Input& input) {
    std::size_t index;
    {
      std::lock_guard<std::mutex> lock(mutex);
      index = calls++;
      fallbacks += caller_fallback ? 1 : 0;
      seen.emplace_back();
    }
    if (before) {
      before(index, input);
    }
    auto retained = resources.lock();
    check(static_cast<bool>(retained), "fake resources destroyed before backend");
    check(input.device == retained->device && input.cache == expected_cache &&
              (expected_cache == 0 || expected_cache == retained->cache) &&
              input.module == retained->module && input.layout == retained->layout,
          "fake resource identities changed");
    Seen record{std::this_thread::get_id(), input.name,
                input.stage_next ? input.stage_next->subgroup_size : 0,
                input.flags, input.stage_flags, input.type, input.stage_type,
                input.base_index};
    std::lock_guard<std::mutex> lock(mutex);
    seen[index] = std::move(record);
    DriverResult reply = index < replies.size()
                             ? replies[index]
                             : DriverResult{success, 1000 + index};
    if (reply.handle) {
      check(live_handles.emplace(reply.handle, reply.status).second,
            "fake returned a duplicate live handle");
    }
    return reply;
  }

  void take(const Result& result, Outcome outcome,
            std::optional<DriverResult> expected) {
    check(result.outcome == outcome, "unexpected bridge disposition");
    check(result.driver.has_value() == expected.has_value(),
          "bridge invented or discarded a driver result");
    if (!expected) {
      return;
    }
    check(result.driver->status == expected->status &&
              result.driver->handle == expected->handle,
          "bridge changed exact fake status or handle");
    if (expected->handle) {
      std::lock_guard<std::mutex> lock(mutex);
      auto found = live_handles.find(expected->handle);
      check(found != live_handles.end() && found->second == expected->status,
            "fake handle lost, altered, or cleaned twice");
      live_handles.erase(found);
      ++cleanups;
    }
  }
};

struct Counts {
  std::size_t driver;
  std::size_t fallback;
};

class Fixture {
 public:
  explicit Fixture(Hooks hooks = {})
      : resources(std::make_shared<Resources>(
            destroyed, destroy_thread, workers_joined, early_destroy)),
        bridge([this](const Input& input) { return fake.call(input); },
               observe_join(std::move(hooks))) {
    fake.resources = resources;
  }
  Admission admit() {
    Admission admission = bridge.admit(bridge.generation(), resources);
    check(static_cast<bool>(admission), "owner admission unexpectedly rejected");
    return admission;
  }
  Ticket submit(const Admission& admission, const Input& input = {}) {
    Submission submission = bridge.submit(admission, input);
    check(submission.outcome == Outcome::Accepted &&
              submission.ticket.accepted(),
          "supported request not accepted");
    return submission.ticket;
  }
  Result fallback(const Admission& admission, const Input& input = {}) {
    caller_fallback = true;
    Result result = bridge.fallback(admission, input);
    caller_fallback = false;
    return result;
  }
  void take_default(Ticket& ticket, std::size_t index = 0) {
    fake.take(ticket.consume(), Outcome::Completed,
              DriverResult{success, 1000 + index});
  }
  void release_after_join(Admission& admission) {
    auto retained = fake.resources.lock();
    check(static_cast<bool>(retained), "caller lost resources before shutdown");
    admission = {};
    bridge.shutdown();
    retained.reset();
  }
  Counts finish(std::thread::id expected_destroyer = std::this_thread::get_id()) {
    bridge.shutdown();
    check(bridge.joined(), "worker not joined");
    resources.reset();
    check(destroyed == 1 && fake.resources.expired(),
          "outer resources leaked or destroyed more than once");
    check(destroy_thread == expected_destroyer,
          "worker released original caller ownership");
    check(!early_destroy, "fake resources destroyed before worker join");
    check(fake.live_handles.empty(), "unconsumed fake pipeline handle");
    return {fake.calls, fake.fallbacks};
  }
  std::atomic<int> destroyed{0};
  std::atomic<bool> workers_joined{false};
  std::atomic<bool> early_destroy{false};
  std::thread::id destroy_thread;
  std::shared_ptr<Resources> resources;
  Fake fake;
  Bridge bridge;

 private:
  Hooks observe_join(Hooks hooks) {
    auto original = hooks.on_workers_joined;
    hooks.on_workers_joined = [this, original] {
      workers_joined = true;
      if (original) original();
    };
    return hooks;
  }
};

void no_result(const Result& result, Outcome outcome) {
  check(result.outcome == outcome && !result.driver,
        "terminal disposition unexpectedly contains a fake result");
}

Counts snapshot_move() {
  Fixture f;
  Gate backend;
  f.fake.before = [&](std::size_t, const Input&) { backend.enter(); };
  auto admission = f.admit();
  char name[24] = "copied_entry";
  Chain subgroup{subgroup_type, nullptr, 32};
  Input input;
  input.name = name;
  input.stage_next = &subgroup;
  input.flags = 128;
  input.stage_flags = 256;
  input.type = 41;
  input.stage_type = 42;
  input.base_index = 73;
  auto first = Snapshot::capture(input);
  check(first.has_value(), "supported snapshot rejected");
  const char* old_name = first->input().name;
  const Chain* old_subgroup = first->input().stage_next;
  Snapshot moved(std::move(*first));
  check(moved.input().name != old_name &&
            moved.input().stage_next != old_subgroup,
        "move constructor did not rebind snapshot pointers");
  auto assigned = Snapshot::capture(Input{});
  *assigned = std::move(moved);
  check(assigned->input().name != moved.input().name &&
            assigned->input().stage_next != moved.input().stage_next,
        "move assignment did not rebind snapshot pointers");
  std::strcpy(name, "mutated");
  subgroup.subgroup_size = 99;
  check(std::string(assigned->input().name) == "copied_entry" &&
            assigned->input().stage_next->subgroup_size == 32,
        "snapshot borrowed caller stack data");
  Ticket ticket = f.submit(admission, assigned->input());
  backend.wait();
  first.reset();
  assigned.reset();
  backend.open();
  f.take_default(ticket);
  check(f.fake.seen[0].name == "copied_entry" &&
            f.fake.seen[0].subgroup == 32 && f.fake.seen[0].flags == 128 &&
            f.fake.seen[0].stage_flags == 256 && f.fake.seen[0].type == 41 &&
            f.fake.seen[0].stage_type == 42 && f.fake.seen[0].base_index == 73,
        "published snapshot lost copied values");
  admission = {};
  return f.finish();
}

Counts unsupported_inputs() {
  Fixture f;
  auto admission = f.admit();
  int marker = 0;
  char unterminated[24];
  std::fill(std::begin(unterminated), std::end(unterminated), 'x');
  Chain unknown{999, nullptr, 1};
  Chain tail{subgroup_type, &unknown, 1};
  Chain cycle;
  cycle.next = &cycle;
  std::vector<Input> invalid(12);
  invalid[0].next = &unknown;
  invalid[1].stage_next = &unknown;
  invalid[2].stage_next = &tail;
  invalid[3].stage_next = &cycle;
  invalid[4].specialization = &marker;
  invalid[5].allocator = &marker;
  invalid[6].flags = derivative_flag;
  invalid[7].base_handle = 23;
  invalid[8].next = &cycle;
  invalid[9].stage = 999;
  invalid[10].name = nullptr;
  invalid[11].name = unterminated;
  for (const Input& input : invalid) {
    check(!Snapshot::capture(input), "unsupported shape captured");
    Submission submission = f.bridge.submit(admission, input);
    check(submission.outcome == Outcome::Declined &&
              !submission.ticket.accepted(),
          "unsupported shape published");
  }
  admission = {};
  return f.finish();
}

Counts declined(const std::string& scenario) {
  Fixture f;
  if (scenario == "disabled-fallback") {
    f.bridge.disable();
  } else if (scenario == "startup-failure") {
    f.bridge.inject_start_failure();
  } else {
    f.bridge.inject_allocation_failure();
  }
  auto admission = f.admit();
  Submission submission = f.bridge.submit(admission, Input{});
  check(submission.outcome == Outcome::Declined &&
            !submission.ticket.accepted(),
        "predispatch failure was accepted");
  f.fake.take(f.fallback(admission), Outcome::Completed,
              DriverResult{success, 1000});
  no_result(f.fallback(admission), Outcome::Rejected);
  check(f.fake.seen[0].thread == std::this_thread::get_id(),
        "fallback moved off original caller");
  admission = {};
  return f.finish();
}

Counts queued(const std::string& scenario) {
  Fixture f;
  Gate first_backend;
  f.fake.before = [&](std::size_t index, const Input&) {
    if (index == 0) {
      first_backend.enter();
    }
  };
  auto first_admission = f.admit();
  auto second_admission = f.admit();
  Input first_input;
  first_input.name = "first";
  Input second_input;
  second_input.name = "second";
  Ticket first = f.submit(first_admission, first_input);
  first_backend.wait();
  Ticket second = f.submit(second_admission, second_input);
  if (scenario == "queue-full") {
    auto third_admission = f.admit();
    Input third_input;
    third_input.name = "third";
    Submission third = f.bridge.submit(third_admission, third_input);
    check(third.outcome == Outcome::Declined && !third.ticket.accepted(),
          "bounded FIFO accepted third request");
    f.fake.take(f.fallback(third_admission, third_input), Outcome::Completed,
                DriverResult{success, 1001});
  } else {
    check(second.cancel_queued(), "queued cancellation did not win");
    check(!second.cancel_queued(), "queued cancellation won twice");
    no_result(second.consume(), Outcome::Cancelled);
    f.fake.take(f.fallback(second_admission, second_input), Outcome::Completed,
                DriverResult{success, 1001});
  }
  first_backend.open();
  f.take_default(first);
  if (scenario == "queue-full") {
    f.take_default(second, 2);
    check(f.fake.seen[2].name == "second", "FIFO dispatched wrong queued input");
  }
  check(f.fake.seen[0].name == "first" &&
            f.fake.seen[1].thread == std::this_thread::get_id(),
        "fake caller fallback identity or FIFO identity incorrect");
  first_admission = {};
  second_admission = {};
  return f.finish();
}

Counts visibility() {
  Gate final_access;
  Hooks hooks;
  hooks.before_final_unlock = [&] { final_access.enter(); };
  Fixture f(hooks);
  int published = 0;
  int completed = 0;
  std::atomic<bool> consumed{false};
  std::thread::id caller_id;
  f.fake.before = [&](std::size_t, const Input&) {
    check(published == 77, "publication did not make caller data visible");
    completed = 88;
  };
  Thread caller([&] {
    caller_id = std::this_thread::get_id();
    auto admission = f.admit();
    published = 77;
    Ticket ticket = f.submit(admission);
    f.take_default(ticket);
    check(completed == 88, "completion did not make worker data visible");
    consumed = true;
    f.release_after_join(admission);
  });
  final_access.wait();
  f.resources.reset();
  check(!consumed && f.destroyed == 0 && !f.fake.resources.expired(),
        "caller or resources finished before worker final access");
  final_access.open();
  caller.join();
  check(f.fake.seen[0].thread == f.bridge.worker_id() &&
            f.fake.seen[0].thread != caller_id,
        "backend did not execute on actual dedicated thread");
  return f.finish(caller_id);
}

Counts waiting(const std::string& scenario) {
  Fixture f;
  Gate backend;
  Event ticket_ready;
  Ticket observed;
  const Admission* observed_admission = nullptr;
  std::atomic<bool> consumed{false};
  std::thread::id caller_id;
  f.fake.before = [&](std::size_t, const Input&) { backend.enter(); };
  Thread caller([&] {
    caller_id = std::this_thread::get_id();
    auto admission = f.admit();
    observed_admission = &admission;
    Ticket ticket = f.submit(admission);
    observed = ticket;
    ticket_ready.set();
    f.take_default(ticket);
    consumed = true;
    f.release_after_join(admission);
  });
  ticket_ready.wait();
  backend.wait();
  observed.wait_for_predicate_checks(1);
  f.resources.reset();
  if (scenario == "deadline-running") {
    check(!observed.cancel_queued(), "running execution incorrectly cancelled");
    check(observed.diagnose_running_deadline(),
          "deadline did not recognize running execution");
    no_result(f.fallback(*observed_admission), Outcome::Rejected);
  }
  observed.notify_spurious();
  observed.wait_for_predicate_checks(2);
  check(!consumed && f.destroyed == 0 && !f.fake.resources.expired(),
        "spurious wake/deadline consumed result or released owners");
  backend.open();
  caller.join();
  return f.finish(caller_id);
}

Counts recursive() {
  Fixture f;
  f.fake.before = [&](std::size_t, const Input&) {
    auto nested_admission = f.bridge.admit(f.bridge.generation(), f.resources);
    check(!nested_admission, "worker callback acquired a new outer owner token");
    Submission nested = f.bridge.submit(nested_admission, Input{});
    check(nested.outcome == Outcome::Rejected && !nested.ticket.accepted(),
          "worker callback recursively accepted work");
    no_result(f.fallback(nested_admission), Outcome::Rejected);
  };
  auto admission = f.admit();
  Ticket ticket = f.submit(admission);
  f.take_default(ticket);
  admission = {};
  return f.finish();
}

Counts owner_shutdown() {
  Event closed;
  Event joined;
  Gate backend;
  Gate outer_scope;
  Hooks hooks;
  hooks.on_shutdown_closed = [&] { closed.set(); };
  hooks.on_workers_joined = [&] { joined.set(); };
  Fixture f(hooks);
  f.fake.before = [&](std::size_t, const Input&) { backend.enter(); };
  std::atomic<bool> shutdown_done{false};
  std::thread::id caller_id;
  Thread caller([&] {
    caller_id = std::this_thread::get_id();
    auto admission = f.admit();
    Ticket ticket = f.submit(admission);
    f.take_default(ticket);
    outer_scope.enter();
  });
  backend.wait();
  Thread closer([&] {
    f.bridge.shutdown();
    shutdown_done = true;
  });
  closed.wait();
  check(!f.bridge.admit(f.bridge.generation(), f.resources),
        "shutdown accepted a new outer call");
  f.resources.reset();
  check(!shutdown_done && f.destroyed == 0, "shutdown destroyed active owners");
  backend.open();
  outer_scope.wait();
  joined.wait();
  check(!shutdown_done && f.destroyed == 0,
        "shutdown ignored outer admission after result consumption");
  outer_scope.open();
  caller.join();
  closer.join();
  return f.finish(caller_id);
}

Counts generation_poison() {
  Fixture f;
  Gate backend;
  f.fake.replies = {{device_lost, 1700}};
  f.fake.before = [&](std::size_t, const Input&) { backend.enter(); };
  check(!f.bridge.admit(f.bridge.generation() + 1, f.resources),
        "stale generation admitted");
  auto first_admission = f.admit();
  auto queued_admission = f.admit();
  auto unused_admission = f.admit();
  Ticket first = f.submit(first_admission);
  backend.wait();
  Ticket second = f.submit(queued_admission);
  backend.open();
  f.fake.take(first.consume(), Outcome::Completed, DriverResult{device_lost, 1700});
  check(f.bridge.poisoned(), "device loss did not poison owner");
  no_result(second.consume(), Outcome::Rejected);
  check(!f.bridge.admit(f.bridge.generation(), f.resources),
        "poisoned owner accepted a new call");
  f.bridge.disable();
  Input unsupported;
  unsupported.specialization = &f;
  Submission refused = f.bridge.submit(unused_admission, unsupported);
  check(refused.outcome == Outcome::Rejected && !refused.ticket.accepted(),
        "disabled/unsupported path bypassed poison");
  no_result(f.fallback(unused_admission, unsupported), Outcome::Rejected);
  first_admission = {};
  queued_admission = {};
  unused_admission = {};
  return f.finish();
}

Counts result_propagation() {
  Fixture f;
  f.fake.replies = {{success, 501}, {17, 502}, {-5, 503}, {success, 0}};
  for (std::size_t index = 0; index < f.fake.replies.size(); ++index) {
    auto admission = f.admit();
    Ticket ticket = f.submit(admission);
    f.fake.take(ticket.consume(), index == 3 ? Outcome::Fatal : Outcome::Completed,
                f.fake.replies[index]);
  }
  check(f.fake.cleanups == 3, "error/non-null handle cleanup was not once-only");
  check(f.bridge.poisoned(), "success/null invariant did not stop new use");
  return f.finish();
}

Counts worker_exception() {
  Fixture f;
  f.fake.before = [](std::size_t, const Input&) {
    throw std::runtime_error("injected fake backend exception after dispatch");
  };
  auto admission = f.admit();
  Ticket ticket = f.submit(admission);
  no_result(ticket.consume(), Outcome::Unknown);
  check(f.bridge.poisoned(), "unknown backend result did not stop new use");
  no_result(f.fallback(admission), Outcome::Rejected);
  admission = {};
  return f.finish();
}

Counts consume_once() {
  Fixture f;
  auto admission = f.admit();
  Ticket ticket = f.submit(admission);
  f.take_default(ticket);
  bool refused = false;
  try {
    ticket.consume();
  } catch (const std::logic_error&) {
    refused = true;
  }
  check(refused && f.fake.cleanups == 1, "result consumed more than once");
  no_result(f.fallback(admission), Outcome::Rejected);
  admission = {};
  return f.finish();
}

Counts joined_shutdown() {
  Event closed;
  Event joined;
  Gate backend;
  Hooks hooks;
  hooks.on_shutdown_closed = [&] { closed.set(); };
  hooks.on_workers_joined = [&] { joined.set(); };
  Fixture f(hooks);
  f.fake.before = [&](std::size_t index, const Input&) {
    if (index == 0) {
      backend.enter();
    }
  };
  auto first_admission = f.admit();
  auto second_admission = f.admit();
  Input one;
  one.name = "one";
  Input two;
  two.name = "two";
  Ticket first = f.submit(first_admission, one);
  backend.wait();
  Ticket second = f.submit(second_admission, two);
  Thread closer([&] { f.bridge.shutdown(); });
  closed.wait();
  f.resources.reset();
  check(!f.bridge.joined() && f.destroyed == 0,
        "joined/resources released before accepted backend finished");
  backend.open();
  f.take_default(first);
  f.take_default(second, 1);
  joined.wait();
  check(f.bridge.joined() && f.destroyed == 0 &&
            f.fake.seen[0].name == "one" && f.fake.seen[1].name == "two" &&
            f.fake.seen[0].thread == f.fake.seen[1].thread,
        "shutdown did not drain FIFO on one worker before teardown");
  first_admission = {};
  second_admission = {};
  closer.join();
  return f.finish();
}

// Supplementary compiled-unit entry: does not expand the frozen scenario CLI.
[[maybe_unused]] void legacy_thread_exit_shutdown_unit() {
  Event closed;
  Event tls_entered;
  Event tls_returned;
  Event joined;
  Gate backend;
  Hooks hooks;
  hooks.on_shutdown_closed = [&] { closed.set(); };
  hooks.on_workers_joined = [&] { joined.set(); };
  Fixture f(hooks);
  struct ExitCleanup {
    Bridge* bridge;
    Event* entered;
    Event* returned;
    ~ExitCleanup() noexcept {
      entered->set();
      bridge->shutdown();
      returned->set();
    }
  };
  f.fake.before = [&](std::size_t, const Input&) {
    check(std::this_thread::get_id() == f.bridge.worker_id(),
          "legacy TLS cleanup registered outside actual worker");
    static thread_local ExitCleanup cleanup{&f.bridge, &tls_entered, &tls_returned};
    static_cast<void>(cleanup);
    backend.enter();
  };
  auto admission = f.admit();
  Ticket ticket = f.submit(admission);
  backend.wait();
  std::atomic<bool> shutdown_done{false};
  Thread closer([&] {
    f.bridge.shutdown();
    shutdown_done = true;
  });
  // The close hook runs with the facade's shutdown mutex held, before join.
  closed.wait();
  f.resources.reset();
  check(!f.bridge.joined() && f.destroyed == 0 && !shutdown_done,
        "legacy controller skipped running backend or retained owners");
  backend.open();
  f.take_default(ticket);
  tls_entered.wait();
  tls_returned.wait();
  joined.wait();
  check(f.bridge.joined() && f.workers_joined && !shutdown_done &&
            f.destroyed == 0 && !f.fake.resources.expired(),
        "legacy join/TLS return did not precede owner cleanup");
  admission = {};
  closer.join();
  Counts counts = f.finish();
  check(shutdown_done && counts.driver == 1 && counts.fallback == 0 &&
            f.fake.cleanups == 1 && f.destroyed == 1 && !f.early_destroy,
        "legacy thread-exit regression did not join and clean exactly once");
}

[[maybe_unused]] void unsupported_fallback_shutdown_unit() {
  Event closed;
  Gate backend;
  Gate outer_scope;
  Hooks hooks;
  hooks.on_shutdown_closed = [&] { closed.set(); };
  Fixture f(hooks);
  f.fake.before = [&](std::size_t, const Input&) { backend.enter(); };
  std::atomic<bool> shutdown_done{false};
  std::thread::id caller_id;
  Thread caller([&] {
    caller_id = std::this_thread::get_id();
    auto admission = f.admit();
    Input input;
    input.specialization = &f;  // Safe decline whose original path is supported.
    Submission refused = f.bridge.submit(admission, input);
    check(refused.outcome == Outcome::Declined && !refused.ticket.accepted(),
          "unsupported safe decline published work");
    f.fake.take(f.fallback(admission, input), Outcome::Completed,
                DriverResult{success, 1000});
    outer_scope.enter();
  });
  backend.wait();
  Thread closer([&] {
    f.bridge.shutdown();
    shutdown_done = true;
  });
  closed.wait();
  f.resources.reset();
  check(!shutdown_done && f.destroyed == 0,
        "fallback was omitted from active owner count");
  backend.open();
  outer_scope.wait();
  check(!shutdown_done && f.destroyed == 0,
        "fallback result escaped original outer owner scope");
  outer_scope.open();
  caller.join();
  closer.join();
  Counts counts = f.finish(caller_id);
  check(counts.driver == 1 && counts.fallback == 1 &&
            f.fake.seen[0].thread == caller_id,
        "safe unsupported fallback did not execute exactly once on caller");
}

[[maybe_unused]] void cancellation_acknowledgement_unit() {
  Gate backend;
  Gate final_cancel_access;
  Gate outer_scope;
  Hooks hooks;
  std::atomic<std::size_t> completions{0};
  hooks.before_final_unlock = [&] {
    if (completions++ == 0) final_cancel_access.enter();
  };
  Fixture f(hooks);
  RequestLedger cancelled_ledger;
  std::weak_ptr<RequestOwners> cancelled_request;
  f.fake.before = [&](std::size_t index, const Input&) {
    if (index == 0) {
      backend.enter();
    } else {
      check(!cancelled_request.expired() && cancelled_ledger.destroyed == 0,
            "cancelled request owners did not survive caller fallback");
    }
  };
  auto first_admission = f.admit();
  Ticket first = f.submit(first_admission);
  backend.wait();
  Event ready;
  Ticket observed;
  const Admission* observed_admission = nullptr;
  std::thread::id caller_id;
  std::atomic<bool> consumed{false};
  Thread caller([&] {
    caller_id = std::this_thread::get_id();
    auto owners = std::make_shared<RequestOwners>(f.resources, cancelled_ledger);
    cancelled_request = owners;
    auto admission = f.bridge.admit(f.bridge.generation(), owners);
    check(static_cast<bool>(admission), "cancelled request admission rejected");
    owners.reset();
    observed_admission = &admission;
    Ticket second = f.submit(admission);
    observed = second;
    ready.set();
    no_result(second.consume(), Outcome::Cancelled);
    consumed = true;
    f.fake.take(f.fallback(admission), Outcome::Completed,
                DriverResult{success, 1001});
    no_result(f.fallback(admission), Outcome::Rejected);
    outer_scope.enter();
  });
  ready.wait();
  observed.wait_for_predicate_checks(1);
  Thread canceller([&] {
    check(observed.cancel_queued(), "supplemental queued cancellation lost");
  });
  final_cancel_access.wait();
  f.resources.reset();
  check(!consumed && !cancelled_request.expired() &&
            cancelled_request.use_count() == 1 && cancelled_ledger.destroyed == 0,
        "cancellation consumed before final acknowledgement unlock");
  no_result(f.fallback(*observed_admission), Outcome::Rejected);
  final_cancel_access.open();
  canceller.join();
  outer_scope.wait();
  check(consumed && !cancelled_request.expired() &&
            cancelled_request.use_count() == 1 && cancelled_ledger.destroyed == 0,
        "cancelled request owners escaped caller outer scope");
  outer_scope.open();
  caller.join();
  check(cancelled_request.expired() && cancelled_ledger.destroyed == 1 &&
            cancelled_ledger.destroy_thread == caller_id,
        "cancelled request owners were not destroyed exactly once on caller");
  backend.open();
  f.take_default(first);
  f.release_after_join(first_admission);
  Counts counts = f.finish();
  check(counts.driver == 2 && counts.fallback == 1 && f.fake.cleanups == 2,
        "cancellation acknowledgement permitted duplicate backend entry");
}

[[maybe_unused]] void committed_fallback_crosses_poison_unit() {
  Gate loss_backend;
  Gate committed_fallback;
  Gate outer_scope;
  Hooks hooks;
  hooks.after_dispatch_commit = [&](const Input& input) {
    if (std::strcmp(input.name, "committed_fallback") == 0) {
      committed_fallback.enter();
    }
  };
  Fixture f(hooks);
  f.fake.replies = {{device_lost, 1700}, {17, 1701}};
  f.fake.before = [&](std::size_t index, const Input&) {
    if (index == 0) loss_backend.enter();
  };
  auto loss_admission = f.admit();
  auto queued_admission = f.admit();
  auto future_admission = f.admit();
  Ticket loss = f.submit(loss_admission);
  loss_backend.wait();
  Ticket queued = f.submit(queued_admission);
  std::thread::id caller_id;
  Thread caller([&] {
    caller_id = std::this_thread::get_id();
    auto admission = f.admit();
    Input input;
    input.name = "committed_fallback";
    input.specialization = &f;
    Submission declined = f.bridge.submit(admission, input);
    check(declined.outcome == Outcome::Declined && !declined.ticket.accepted(),
          "committed fallback did not start from a safe decline");
    f.fake.take(f.fallback(admission, input), Outcome::Completed,
                DriverResult{17, 1701});
    no_result(f.fallback(admission, input), Outcome::Rejected);
    outer_scope.enter();
  });
  committed_fallback.wait();
  loss_backend.open();
  f.fake.take(loss.consume(), Outcome::Completed, DriverResult{device_lost, 1700});
  check(f.bridge.poisoned(), "crossing test did not observe poison");
  no_result(queued.consume(), Outcome::Rejected);
  check(!f.bridge.admit(f.bridge.generation(), f.resources),
        "poison accepted new outer admission");
  Submission future = f.bridge.submit(future_admission, Input{});
  check(future.outcome == Outcome::Rejected && !future.ticket.accepted(),
        "poison accepted an uncommitted execution decision");
  no_result(f.fallback(future_admission), Outcome::Rejected);
  check(f.fake.calls == 1 && f.fake.fallbacks == 0,
        "queued or uncommitted work entered backend after poison");
  committed_fallback.open();
  outer_scope.wait();
  check(f.fake.calls == 2 && f.fake.fallbacks == 1 &&
            f.fake.seen[1].name == "committed_fallback" &&
            f.fake.seen[1].thread == caller_id &&
            f.fake.seen[1].thread != f.bridge.worker_id() &&
            f.fake.cleanups == 2 && f.fake.live_handles.empty(),
        "committed fallback lost its real result, handle, or caller identity");
  no_result(f.fallback(future_admission), Outcome::Rejected);
  loss_admission = {};
  queued_admission = {};
  future_admission = {};
  outer_scope.open();
  caller.join();
  Counts counts = f.finish();
  check(counts.driver == 2 && counts.fallback == 1,
        "committed fallback crossing poison changed exact backend counts");
}

[[maybe_unused]] void null_cache_unit() {
  Fixture f;
  f.fake.expected_cache = 0;
  auto admission = f.admit();
  Input input;
  input.cache = 0;
  Ticket ticket = f.submit(admission, input);
  f.take_default(ticket);
  admission = {};
  Counts counts = f.finish();
  check(counts.driver == 1 && counts.fallback == 0,
        "supplied null cache was not preserved");
}

const std::map<std::string, Counts> cases = {
    {"snapshot-move", {1, 0}}, {"unsupported-inputs", {0, 0}},
    {"disabled-fallback", {1, 1}}, {"startup-failure", {1, 1}},
    {"allocation-failure", {1, 1}}, {"queue-full", {3, 1}},
    {"completion-visibility", {1, 0}}, {"spurious-wakeup", {1, 0}},
    {"cancel-queued", {2, 1}}, {"deadline-running", {1, 0}},
    {"recursive-submit", {1, 0}}, {"owner-shutdown", {1, 0}},
    {"generation-poison", {1, 0}}, {"result-propagation", {4, 0}},
    {"worker-exception", {1, 0}}, {"consume-once", {1, 0}},
    {"joined-shutdown", {2, 0}},
};

[[maybe_unused]] Counts run(const std::string& scenario) {
  if (scenario == "snapshot-move") return snapshot_move();
  if (scenario == "unsupported-inputs") return unsupported_inputs();
  if (scenario == "disabled-fallback" || scenario == "startup-failure" ||
      scenario == "allocation-failure") return declined(scenario);
  if (scenario == "queue-full" || scenario == "cancel-queued")
    return queued(scenario);
  if (scenario == "completion-visibility") return visibility();
  if (scenario == "spurious-wakeup" || scenario == "deadline-running")
    return waiting(scenario);
  if (scenario == "recursive-submit") return recursive();
  if (scenario == "owner-shutdown") return owner_shutdown();
  if (scenario == "generation-poison") return generation_poison();
  if (scenario == "result-propagation") return result_propagation();
  if (scenario == "worker-exception") return worker_exception();
  if (scenario == "consume-once") return consume_once();
  if (scenario == "joined-shutdown") return joined_shutdown();
  throw std::runtime_error("unknown scenario");
}

[[maybe_unused]] void write_maps() {
  const char* configured_path = std::getenv("CARLA_BRIDGE_MOCK_MAPS");
  if (!configured_path) return;
  std::string path(configured_path);
  check(!path.empty() && path.back() != '/',
        "maps output path must name a file");
  std::vector<std::string> components;
  for (std::size_t start = 0; start < path.size();) {
    std::size_t end = path.find('/', start);
    if (end == std::string::npos) end = path.size();
    if (end != start) {
      std::string component = path.substr(start, end - start);
      check(component != "..", "maps output path forbids parent traversal");
      components.push_back(std::move(component));
    }
    start = end + 1;
  }
  check(!components.empty() && components.back() != ".",
        "maps output path must name a file");
  std::vector<int> directories;
  int parent = ::open(path.front() == '/' ? "/" : ".",
                      O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
  check(parent >= 0, "cannot open maps output anchor directory");
  directories.push_back(parent);
  for (std::size_t index = 0; index + 1 < components.size(); ++index) {
    int directory = ::openat(parent, components[index].c_str(),
                             O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    check(directory >= 0,
          "cannot open maps output parent without following symlinks");
    directories.push_back(directory);
    parent = directory;
  }
  int output = ::openat(parent, components.back().c_str(),
                        O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC,
                        S_IRUSR | S_IWUSR);
  check(output >= 0, "cannot exclusively create maps output");
  struct stat metadata {};
  if (::fstat(output, &metadata) != 0 || !S_ISREG(metadata.st_mode)) {
    ::close(output);
    throw std::runtime_error("maps output is not a regular file");
  }
  int source = ::open("/proc/self/maps", O_RDONLY | O_CLOEXEC);
  if (source < 0) {
    ::close(output);
    throw std::runtime_error("cannot read own proc maps");
  }
  bool ok = true;
  char buffer[4096];
  for (;;) {
    ssize_t count = ::read(source, buffer, sizeof(buffer));
    if (count < 0 && errno == EINTR) continue;
    if (count < 0) { ok = false; break; }
    if (count == 0) break;
    ssize_t offset = 0;
    while (offset < count) {
      ssize_t written = ::write(output, buffer + offset,
                                static_cast<std::size_t>(count - offset));
      if (written < 0 && errno == EINTR) continue;
      if (written <= 0) { ok = false; break; }
      offset += written;
    }
    if (!ok) break;
  }
  if (::close(source) != 0) ok = false;
  if (::close(output) != 0) ok = false;
  for (auto directory = directories.rbegin(); directory != directories.rend();
       ++directory) {
    if (::close(*directory) != 0) ok = false;
  }
  check(ok, "maps output read/write/close failed");
}
}  // namespace

int main(int argc, char** argv) {
  try {
#ifdef BRIDGE_MOCK_FORCE_FAILURE
    check(false, "forced always-on assertion failure");
#endif
#if defined(BRIDGE_MOCK_THREAD_EXIT_TEST)
    static_cast<void>(argc);
    static_cast<void>(argv);
    legacy_thread_exit_shutdown_unit();
    return 0;
#elif defined(BRIDGE_MOCK_UNIT_TESTS)
    static_cast<void>(argc);
    static_cast<void>(argv);
    unsupported_fallback_shutdown_unit();
    cancellation_acknowledgement_unit();
    committed_fallback_crosses_poison_unit();
    null_cache_unit();
    return 0;
#else
    check(argc == 2, "expected exactly one SCENARIO argument");
    std::string scenario = argv[1];
    auto expected = cases.find(scenario);
    check(expected != cases.end(), "unknown SCENARIO: " + scenario);
    Counts counts = run(scenario);
    check(counts.driver == expected->second.driver &&
              counts.fallback == expected->second.fallback,
          "fake driver/fallback counts differ from scenario contract");
    write_maps();
    std::cout << "{\"schema_version\":1,"
                 "\"status\":\"BRIDGE_CPU_MOCK_CASE_PASS\","
                 "\"scenario\":\"" << scenario << "\","
                 "\"driver_calls\":" << counts.driver << ","
                 "\"fallback_calls\":" << counts.fallback << ","
                 "\"all_workers_joined\":true,"
                 "\"engine_integration\":false,"
                 "\"gpu_runtime_tested\":false,"
                 "\"carla_runtime_accepted\":false,"
                 "\"fault_reproduced\":false}\n";
    return 0;
#endif
  } catch (const std::exception& error) {
    std::cerr << "bridge_cpu_mock: " << error.what() << '\n';
    return 2;
  } catch (...) {
    std::cerr << "bridge_cpu_mock: unknown fixture failure\n";
    return 2;
  }
}
