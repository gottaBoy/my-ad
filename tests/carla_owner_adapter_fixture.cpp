#include "carla_owner_admission.h"

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>

#ifndef CARLA_VULKAN_OWNER_ADAPTER
#define CARLA_VULKAN_OWNER_ADAPTER 0
#endif

namespace {
using namespace carla_owner;

[[noreturn]] void fail(const char* reason) {
  std::fprintf(stderr, "owner_adapter_fixture: %s\n", reason);
  std::fflush(stderr);
  std::_Exit(2);
}
void check(bool value, const char* reason) {
  if (!value) fail(reason);
}

class Event {
 public:
  void set() {
    std::lock_guard<std::mutex> lock(mutex_);
    ready_ = true;
    cv_.notify_all();
  }
  void wait() {
    std::unique_lock<std::mutex> lock(mutex_);
    cv_.wait(lock, [this] { return ready_; });
  }
 private:
  std::mutex mutex_;
  std::condition_variable cv_;
  bool ready_ = false;
};

struct Result {
  int actual_status;
  std::uint64_t actual_handle;
};

struct Fixture {
  Gate gate{19};
  Producer producer = gate.register_producer();
  std::atomic<int> raw{0}, backend{0}, fallback{0}, published{0}, destroyed{0};

  Token enter() {
    auto token = gate.enter(gate.key(), producer);
    check(static_cast<bool>(token), "valid enter refused");
    return token;
  }
  void access() {
    const auto state = gate.snapshot();  // Reentry proves no gate mutex is held.
    check(state.active != 0 && !state.destruction_finished, "unprotected raw access");
    ++raw;
  }
  Result call(bool original_fallback = false) {
    const auto state = gate.snapshot();
    check(state.active != 0 && destroyed == 0, "backend outlived admission");
    ++backend;
    if (original_fallback) ++fallback;
    return {-73, 901};  // Fixture data, deliberately not a VkResult/usable handle.
  }
  void publish(Result actual) {
    check(actual.actual_status == -73 && actual.actual_handle == 901,
          "actual result was changed");
    check(gate.snapshot().active != 0 && destroyed == 0, "publication after teardown");
    ++published;
  }
  void destroy(Retirement& retirement) {
    check(retirement.may_teardown(), "reservation no longer permits teardown");
    check(gate.owns_drained_retirement(), "teardown lacks drained reservation");
    if (retirement.begin_owner_destruction()) {
      check(gate.snapshot().active == 0 && destroyed == 0, "early or duplicate teardown");
      ++destroyed;  // Fake callback runs without a gate mutex.
      retirement.end_owner_destruction();
    }
    retirement.finish();
    check(!retirement.may_teardown(), "finished reservation still permits teardown");
  }
  void direct_destroy(const Gate& captured_gate) {
    auto retirement = captured_gate.retire();
    if (retirement.kind() == RetirementKind::AlreadyClosed) return;
    check(retirement.may_teardown(), "unsafe direct destroy");
    destroy(retirement);
  }
  void shutdown() {
    auto retirement = gate.retire();
    if (retirement.kind() == RetirementKind::AlreadyClosed) return;
    check(retirement.kind() == RetirementKind::Leader, "unsafe shutdown");
    // The normal direct-destroy helper is nested in the SAME gate reservation.
    direct_destroy(gate);
    retirement.finish();
  }
  void verify_closed() {
    const auto state = gate.snapshot();
    check(state.lifecycle == Lifecycle::Closed && state.active == 0 &&
              !state.abandoned && state.destruction_finished && destroyed == 1,
          "safe fake teardown not established");
  }
};

#if CARLA_VULKAN_OWNER_ADAPTER
void close_before_access(Fixture& f) {
  auto token = f.enter();
  std::thread closer([&] { f.shutdown(); });
  f.gate.wait_for_closing();
  check(!token.first_access() && token.rejection() == Rejection::Closed,
        "closing lost before first access");
  check(!token.commit_backend(), "declined token committed");
  token.finish();  // Explicit no-result terminal; zero raw/backend/publication.
  check(f.raw == 0 && f.backend == 0 && f.fallback == 0 && f.published == 0 &&
            f.destroyed == 0, "closed path invoked raw work or invented a result");
  token = {};
  closer.join();
  f.verify_closed();
}

void access_before_close(Fixture& f, bool fallback) {
  auto token = f.enter();
  check(token.first_access(), "permission refused");
  std::thread closer([&] { f.shutdown(); });
  f.gate.wait_for_closing();
  f.access();
  check(token.commit_backend(), "existing permission revoked by Closing");
  const auto actual = f.call(fallback);
  token.backend_returned();
  f.publish(actual);
  token.finish();
  check(f.gate.snapshot().active == 1 && f.destroyed == 0,
        "finish released before outer return/local cleanup");
  token = {};
  closer.join();
  f.verify_closed();
}

// C++ return-copy construction and the local owner's destructor must both run
// before the outer token destructor. Disabling elision makes this deterministic.
struct Returned {
  Fixture* fixture;
  bool local;
  explicit Returned(Fixture& f) : fixture(&f), local(true) {}
  Returned(const Returned& other) : fixture(other.fixture), local(false) {
    check(fixture->gate.snapshot().active == 1 && fixture->destroyed == 0,
          "return construction escaped token");
    ++fixture->published;
  }
  ~Returned() {
    if (local) {
      check(fixture->gate.snapshot().active == 1 && fixture->destroyed == 0,
            "local cleanup escaped token");
      ++fixture->raw;
    }
  }
};

Returned synchronous_cache_hit(Fixture& f, Event& returning) {
  auto token = f.enter();
  check(token.first_access(), "cache hit permission refused");
  f.access();
  Returned result(f);
  returning.set();
  f.gate.wait_for_closing();
  token.finish();
  return result;
}

void cache_hit(Fixture& f) {
  Event returning;
  std::thread closer([&] {
    returning.wait();
    f.shutdown();
  });
  const auto result = synchronous_cache_hit(f, returning);
  check(result.fixture == &f, "lost cached result");
  closer.join();
  check(f.backend == 0 && f.fallback == 0 && f.published == 1 && f.raw == 2,
        "cache hit did not retain outer scope");
  f.verify_closed();
}

void producer_close(Fixture& f) {
  auto existing = f.enter();
  auto second_producer = f.gate.register_producer();
  f.producer.close();
  f.producer.close();
  auto refused = f.gate.enter(f.gate.key(), f.producer);
  check(!refused && refused.rejection() == Rejection::ProducerClosed,
        "closed producer accepted a new call");
  auto other = f.gate.enter(f.gate.key(), second_producer);
  check(static_cast<bool>(other), "unrelated producer closed");
  check(existing.first_access() && other.first_access(),
        "producer close revoked an existing token");
  existing.finish();
  other.finish();
  existing = {};
  other = {};
  f.shutdown();
  check(!f.gate.register_producer(), "registered producer after global close");
  f.verify_closed();
}

void stale(Fixture& f) {
  auto key = f.gate.key();
  ++key.generation;
  auto generation = f.gate.enter(key, f.producer);
  check(!generation && generation.rejection() == Rejection::StaleGeneration,
        "stale generation admitted");
  Gate replacement{19};
  auto identity = f.gate.enter(replacement.key(), f.producer);
  check(!identity && identity.rejection() == Rejection::StaleIdentity,
        "foreign identity admitted");
  auto producer = replacement.register_producer();
  auto foreign = f.gate.enter(f.gate.key(), producer);
  check(!foreign && foreign.rejection() == Rejection::InvalidProducer,
        "foreign producer admitted");
  auto copy = f.gate;
  auto token = copy.enter(f.gate.key(), f.producer);
  check(static_cast<bool>(token), "stable gate copy split identity");
  token = {};
  f.shutdown();
  auto closed = copy.enter(f.gate.key(), f.producer);
  check(!closed && closed.rejection() == Rejection::Closed, "closed gate reopened");
  f.verify_closed();
}

void uncommitted_poison(Fixture& f) {
  auto first = f.enter();
  auto uncommitted = f.enter();
  check(first.first_access() && uncommitted.first_access(), "permission refused");
  check(f.gate.snapshot().active == 2, "second call lacks independent admission");
  check(first.commit_backend(), "first commit refused");
  const auto actual = f.call();
  first.backend_returned();
  first.poison();
  check(!uncommitted.commit_backend() &&
            uncommitted.rejection() == Rejection::Poisoned,
        "uncommitted call bypassed poison");
  // The same commit decision governs original-thread fallback; no second call.
  check(!uncommitted.commit_backend(), "fallback bypassed poison");
  uncommitted.finish();
  f.publish(actual);
  first.finish();
  check(!f.gate.enter(f.gate.key(), f.producer), "poison accepted future dispatch");
  first = {};
  uncommitted = {};
  f.shutdown();
  check(f.gate.snapshot().poisoned, "close overwrote poison");
  f.verify_closed();
}

void precommitted_poison(Fixture& f) {
  Event committed, proceed;
  std::thread caller([&] {
    auto token = f.enter();
    check(token.first_access() && token.commit_backend(), "commit refused");
    committed.set();
    proceed.wait();
    const auto actual = f.call(true);
    token.backend_returned();
    f.publish(actual);
    token.finish();
  });
  committed.wait();
  std::thread closer([&] { f.shutdown(); });
  f.gate.wait_for_closing();
  f.gate.poison();
  check(f.gate.snapshot().lifecycle == Lifecycle::Closing && f.destroyed == 0 &&
            f.backend == 0, "poison skipped drain or backend started early");
  proceed.set();
  caller.join();
  closer.join();
  f.verify_closed();
}

void concurrent_closes(Fixture& f, bool direct_first) {
  // Captured while the owner exists; no later owner lookup obtains the gate.
  const Gate device_gate = f.gate;
  auto token = f.enter();
  check(token.first_access(), "permission refused");
  std::thread first([&] {
    if (direct_first) f.direct_destroy(device_gate);
    else f.shutdown();
  });
  f.gate.wait_for_closing();
  std::thread second([&] {
    if (direct_first) f.shutdown();
    else f.direct_destroy(device_gate);
  });
  f.gate.wait_for_retirement_waiters(1);
  check(f.gate.snapshot().active == 1 && f.destroyed == 0,
        "concurrent close skipped admission");
  f.access();
  check(token.commit_backend(), "close revoked access permission");
  const auto actual = f.call();
  token.backend_returned();
  f.publish(actual);
  token.finish();
  check(f.destroyed == 0, "destruction preceded final token release");
  token = {};
  first.join();
  second.join();
  f.direct_destroy(device_gate);
  f.verify_closed();
}

void abandonment(Fixture& f, bool during_retirement) {
  if (during_retirement) {
    std::thread follower;
    {
      auto reservation = f.gate.retire();
      check(reservation.kind() == RetirementKind::Leader, "reservation refused");
      follower = std::thread([&] {
        auto waiting = f.gate.retire();
        check(waiting.kind() == RetirementKind::Unsafe && f.destroyed == 0,
              "follower accepted failed retirement as safe teardown");
      });
      f.gate.wait_for_retirement_waiters(1);
      // No finish: leader failure wakes the follower with Unsafe, never Closed.
    }
    follower.join();
  } else {
    auto token = f.enter();
    check(token.first_access() && token.commit_backend(), "commit refused");
    // No result/consume/publication/finish: abandonment cannot authorize teardown.
  }
  auto refused = f.gate.retire();
  const auto state = f.gate.snapshot();
  check(refused.kind() == RetirementKind::Unsafe && state.abandoned &&
            state.lifecycle != Lifecycle::Closed && f.destroyed == 0,
        "abandonment masqueraded as safe destruction");
  check(!f.gate.enter(f.gate.key(), f.producer), "abandoned gate accepted new work");
}

void retirement_moved_from(Fixture& f) {
  Retirement empty;
  check(!empty.may_teardown(), "empty reservation permits teardown");
  auto original = f.gate.retire();
  check(original.may_teardown(), "live leader permission refused");
  auto moved = std::move(original);
  check(original.kind() == RetirementKind::Leader && !original.may_teardown(),
        "moved-from leader permits teardown");
  check(moved.may_teardown(), "move lost the live reservation");
  f.destroy(moved);
  f.verify_closed();
}

void retirement_finished(Fixture& f) {
  auto retirement = f.gate.retire();
  check(retirement.may_teardown(), "live leader permission refused");
  f.destroy(retirement);
  check(retirement.kind() == RetirementKind::Leader &&
            f.gate.snapshot().lifecycle == Lifecycle::Closed &&
            !retirement.may_teardown(), "finished leader permits teardown");
  auto closed = f.gate.retire();
  check(closed.kind() == RetirementKind::AlreadyClosed && !closed.may_teardown(),
        "already-closed reservation permits teardown");
  f.verify_closed();
}

void retirement_abandoned_nested(Fixture& f) {
  auto leader = f.gate.retire();
  check(leader.may_teardown(), "live leader permission refused");
  {
    auto nested = f.gate.retire();
    check(nested.kind() == RetirementKind::Nested && nested.may_teardown() &&
              leader.may_teardown(), "live nested reservation permission refused");
    // Unfinished nested teardown invalidates its still-live leader.
  }
  const auto state = f.gate.snapshot();
  auto unsafe = f.gate.retire();
  check(state.lifecycle == Lifecycle::Closing && state.abandoned &&
            state.active == 0 && !state.destruction_finished &&
            !leader.may_teardown() && unsafe.kind() == RetirementKind::Unsafe &&
            !unsafe.may_teardown() && f.destroyed == 0,
        "nested abandonment reports safe teardown permission");
}

void retirement_wrong_thread(Fixture& f) {
  auto leader = f.gate.retire();
  auto nested = f.gate.retire();
  check(leader.may_teardown() && nested.may_teardown(),
        "owner-thread reservation permission refused");
  std::thread observer([&] {
    check(!leader.may_teardown() && !nested.may_teardown(),
          "wrong thread received teardown permission");
  });
  observer.join();  // No reservation move/finish can race the observer.
  check(leader.may_teardown() && nested.may_teardown(),
        "observation consumed the owner-thread reservation");
  nested.finish();
  check(!nested.may_teardown() && leader.may_teardown(),
        "finishing nested reservation lost leader permission");
  f.destroy(leader);
  f.verify_closed();
}

void retirement_live_nested_poison(Fixture& f) {
  auto leader = f.gate.retire();
  check(leader.may_teardown(), "live leader permission refused");
  f.gate.poison();
  check(leader.may_teardown() && f.gate.snapshot().poisoned,
        "poison revoked drained retirement permission");
  auto nested = f.gate.retire();
  check(nested.kind() == RetirementKind::Nested && nested.may_teardown(),
        "poison revoked live nested reservation");
  f.destroy(nested);
  check(!nested.may_teardown() && leader.may_teardown() &&
            f.gate.snapshot().lifecycle == Lifecycle::Closing,
        "nested completion consumed outer retirement");
  leader.finish();
  check(!leader.may_teardown() && f.gate.snapshot().poisoned,
        "finish retained permission or overwrote poison");
  f.verify_closed();
}
#endif

void report(const char* name, const Fixture& f) {
  std::printf(
      "{\"status\":\"OWNER_ADAPTER_CPU_PASS\",\"scenario\":\"%s\","
      "\"raw_accesses\":%d,\"backend_calls\":%d,\"fallback_calls\":%d,"
      "\"publications\":%d,\"owner_destructions\":%d,"
      "\"engine_integration\":false,\"bridge\":\"NOT_IMPLEMENTED\","
      "\"profile_enabled\":false,\"gpu_runtime_tested\":false,"
      "\"carla_runtime_accepted\":false,\"fault_reproduced\":false}\n",
      name, f.raw.load(), f.backend.load(), f.fallback.load(),
      f.published.load(), f.destroyed.load());
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 2) fail("expected exactly one scenario");
#ifdef CARLA_OWNER_FORCE_FAILURE
  check(false, "forced always-on assertion failure");
#endif
#ifdef CARLA_OWNER_INVARIANT_FAILURE
  detail::require(false);
#endif
  const char* name = argv[1];
  Fixture f;
#if CARLA_VULKAN_OWNER_ADAPTER
  if (!std::strcmp(name, "close-before-access")) close_before_access(f);
  else if (!std::strcmp(name, "access-before-close")) access_before_close(f, false);
  else if (!std::strcmp(name, "synchronous-fallback")) access_before_close(f, true);
  else if (!std::strcmp(name, "cache-hit-return")) cache_hit(f);
  else if (!std::strcmp(name, "producer-close")) producer_close(f);
  else if (!std::strcmp(name, "stale-identity-generation")) stale(f);
  else if (!std::strcmp(name, "uncommitted-poison")) uncommitted_poison(f);
  else if (!std::strcmp(name, "precommitted-poison")) precommitted_poison(f);
  else if (!std::strcmp(name, "shutdown-direct-destroy")) concurrent_closes(f, false);
  else if (!std::strcmp(name, "direct-destroy-shutdown")) concurrent_closes(f, true);
  else if (!std::strcmp(name, "abandoned-call")) abandonment(f, false);
  else if (!std::strcmp(name, "failed-retirement")) abandonment(f, true);
  else if (!std::strcmp(name, "retirement-moved-from")) retirement_moved_from(f);
  else if (!std::strcmp(name, "retirement-finished")) retirement_finished(f);
  else if (!std::strcmp(name, "retirement-abandoned-nested")) retirement_abandoned_nested(f);
  else if (!std::strcmp(name, "retirement-wrong-thread")) retirement_wrong_thread(f);
  else if (!std::strcmp(name, "retirement-live-nested-poison")) retirement_live_nested_poison(f);
  else fail("unknown scenario");
#else
  if (std::strcmp(name, "default-disabled")) fail("unknown disabled scenario");
  // CPU harness's unchanged synchronous branch; this is not a UE build proof.
  ++f.raw;
  ++f.backend;
  ++f.published;
#endif
  report(name, f);
}
