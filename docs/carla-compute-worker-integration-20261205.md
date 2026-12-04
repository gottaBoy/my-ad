# CARLA Dedicated Compute Service

Date: 2026-12-05, Asia/Tokyo. Placement: this machine (local), the user's
DGX Spark workspace. Work item W, based on `b27147c`; the coordinator's
capability plan was read from main `c48f4a7`. The A lifecycle and C producer
integration reports were read before implementation.

This delivers a reusable, portable C++17 synchronous compute service with an
actual dedicated native thread and the actual canonical owner token. It does
not enable a UE bridge, implement the Vulkan adapter, load a driver, create
devices, or establish GPU/CARLA acceptance. The engine proposal remains
unapplied and its enablement/build gates remain unresolved.

## Shared Implementation

`scripts/carla/carla_compute_worker.h` contains the only queue/completion
implementation, `carla_compute::detail::Queue`. Both the old `bridge_mock`
facade and `carla_compute::Service` instantiate it. The original algorithm was
extracted from `bridge_mock/bridge.cpp`: one dedicated thread, one waiting
FIFO slot in addition to the running job, separate completion mutex,
predicate-based waits, terminal queued cancellation, once-only consumption,
self-retention until consumption, and the worker's final completion unlock.
There is no second queue or per-job auxiliary execution queue.

The old one-element deque is represented directly by one intrusive job
reference. Jobs use one `new (std::nothrow)` allocation; intrusive atomic
reference counts avoid a separately allocating shared-pointer control block.
An accepted job retains itself until consumption. Before the final completion
unlock, the worker drops its owning job reference; it never accesses or
notifies that job afterward. Cancellation uses the same finish path after
removing the waiting queue reference.

The legacy facade retains its fake snapshot, admission/resource accounting
and exception-enabled fake-backend wrapper. Its 17 CLI names, JSON schema,
23 backend calls, five caller fallbacks and false engine/runtime flags remain
unchanged. Fake exception handling is confined to that facade; it does not
establish a UE unwinding contract.

## Typed API

The header includes no Vulkan declarations and performs no handle casts.
The stable public API supplied to coordinator/V during implementation is:

```cpp
using Worker = carla_compute::Service<Snapshot, Backend, Classifier>;
// Backend::operator()(const Snapshot&) noexcept:
//   carla_compute::BackendReply<ExactBackendResult>{optional_result}
// Classifier::operator()(const ExactBackendResult&) noexcept:
//   ResultClass::Healthy, ResultClass::Poison, or ResultClass::Fatal
//
// Worker::Report has Outcome outcome and optional<ExactBackendResult> driver.
// Worker::Permit permit(worker, caller_retained_canonical_token);
// worker.submit(permit, std::move(snapshot)) -> {outcome, ticket}
// ticket.consume() -> Worker::Report
// worker.fallback(permit, snapshot) -> Worker::Report
// worker.fallback_with(permit, noexcept_original_body) -> Worker::Report
// permit.finish();  // after publication / exact-result cleanup
```

Backend, classifier, snapshot transfer and result transfer must be nonthrowing;
compile-time assertions enforce the relevant signatures and moves. Snapshot
owns its supported pointer graph and rebinds interior pointers when moved.
The backend result may contain actual pointer/opaque handle types and any
exact result enum/structure. The service never maps these into mock integers.
Backend and classifier must support concurrent calls from the dedicated
thread and original callers executing different permits. The backend must
complete synchronously and retain no borrowed snapshot/input past its return.

`Healthy` preserves every exact result, including nonzero statuses and
error/non-null handles. `Poison` additionally poisons the canonical owner,
without replacing the result or changing its `Completed` disposition.
`Fatal` poisons and returns `Fatal` with the exact result retained, allowing
an adapter to classify its success/null invariant. An empty `BackendReply`
means the wrapper returned without a known result: the service poisons and
returns `Unknown`, with no invented backend code. No committed/unknown call
may fall back or retry. The caller consumes and publishes or cleans each
actual returned handle exactly once, using its real backend ownership rules.

The classifier is injected. The native fixture deliberately classifies typed
status `-4` as loss while preserving ordinary status `-9`; the legacy mock's
`device_lost = -9` is not encoded in the service.

## Token Handoff And Scope

The original caller obtains its canonical `carla_owner::Token` and completes
`first_access()` **before** input capture, raw-owner access or module/cache
guard construction. Declare the token before those guards and before the
permit, so the token is released after their return-scope cleanup. The
canonical owner header and all A/P2 lifecycle semantics are unchanged.

```cpp
auto token = gate.enter(expected_key, producer);
if (!token || !token.first_access()) return reject_without_backend();
CallerModuleAndCacheGuards guards;  // original caller, original ownership
Worker::Permit permit(worker, token);
auto snapshot = Snapshot::capture(original_input);
Worker::Report report;
if (!snapshot) {
  report = worker.fallback_with(permit, original_noexcept_body);
} else {
  auto submission = worker.submit(permit, std::move(*snapshot));
  if (submission.outcome == carla_compute::Outcome::Accepted)
    report = submission.ticket.consume();
  else if (submission.outcome == carla_compute::Outcome::Declined)
    report = worker.fallback_with(permit, original_noexcept_body);
  // Rejected is final: no fallback.
}
publish_or_cleanup_exact_result(report);
permit.finish();
return construct_return_value(report);  // token still retained here
```

One token has one scoped permit. The permit is noncopyable/nonmovable and
references the actual token. Do not move, release or directly mutate that
token while the permit exists; use `permit.finish()`. Do not move the permit,
its guards or its borrowed owners to the worker. `Service`, observer and all
containing C++ objects must outlive calls, ticket operations and shutdown.
Consumed ticket storage can be destroyed on the caller, but ticket methods
must not be invoked after service destruction.

This is an explicit synchronized borrow, not concurrent unsynchronized use
of `Token`. Under the permit mutex, `submit` changes Fresh to Accepted before
queue publication. The worker locks that same mutex and calls
`token.commit_backend()` once, immediately before entering the backend.
That operation's canonical owner-state mutex is the irrevocable poison
decision. Neither mutex is held during the backend or its callbacks.
After the wrapper actually returns, the worker locks the permit mutex and
calls `backend_returned()` exactly once. Completion is then published under
the job mutex. The original caller's `consume()` acquires completion and
returns the permit to Complete, then `finish()` locks the permit mutex before
the caller touches token phase again. These mutex edges order all mutable
token phase/rejection accesses. Other owner operations only inspect canonical
shared state under its own mutex.

Only the original caller may submit, consume or fall back on that permit.
Other threads may observe a copied ticket or request queued cancellation.
Foreign result consumption returns Rejected without stealing completion.
Backend recursion, including submission to another service, fallback and
shutdown/self-join, is rejected using a shared thread-local backend guard.
A typed thread-local queue identity rejects worker calls through native
thread-exit destructors; an OS-reused numeric thread identity cannot reject
an unrelated closer after exit. A deterministic thread-exit callback attempts
shutdown while the control thread joins it and proves rejection before the
join serialization mutex, then proves that callback finished before cleanup.

## Declines, Poison And Cancellation

Disabled service, an unsupported capture, full waiting slot, injected start
failure, actual nothrow job-allocation null, injected allocation failure and
closed service can safely decline before acceptance. The original caller may
execute one fallback using its retained outer access permission. Closing new
service submissions or canonical owner admissions does not invalidate an
already established Access permission; fallback does not reject merely
because the service is closed or its worker already joined.

Each accepted job has only one worker dispatch opportunity. Poison is checked
at the actual canonical commit, so queued jobs that have not committed return
Rejected without entering the backend. A fresh old permit's fallback also
cannot commit after poison. A call already committed before poison can start
or finish its real backend afterward; its real status and handle survive.
An old permit submitted during poison may become an accepted terminal
rejection, never a fallback authorization.

`cancel_queued()` succeeds only while the queue mutex proves that job remains
in the sole waiting slot. It removes that reference and publishes Cancelled
through the normal completion mutex. The permit remains Accepted until the
original caller consumes the cancellation **after the final completion
unlock**. Only then is it CancelAcknowledged, authorizing one original-caller
fallback. The worker never committed this token. Running or terminal jobs
cannot be cancelled. `diagnose_running_deadline()` only observes Running;
it does not return a result, release resources, detach, time out consumption,
retry or authorize fallback.

## Shutdown And Retirement

`close()` closes new queue submissions and wakes the worker. Earlier accepted
jobs drain in FIFO order even after close. `shutdown()` performs the actual
native join, then waits for all bound permit scopes to leave, including result
consumption, publication and `permit.finish()`. Join holds neither a canonical
owner Gate mutex, a permit mutex nor a completion mutex. Its serialization
mutex is not used by backend callbacks; a callback's shutdown is rejected
before taking it. Observer hooks are nonthrowing diagnostic/test hooks and
must not reenter shutdown or methods requiring the hook's currently held
completion mutex.

`shutdown_and_retire(gate)` is the control-thread orchestration API. It
completes shutdown and join **before** requesting canonical retirement, so
the returned reservation cannot authorize live-device RHI cleanup before
join. A standalone `Gate::retire()` has no knowledge of a service: engine
integration must use the orchestration boundary, or equivalently prove join
before allowing that reservation to begin any cleanup. Never destroy a
service or call blocking shutdown on the caller while its own permit is
still in scope. No token is prematurely finished/released to unblock join.

The external G lifetime controller must first close new parent enrollment
and protect physical owner publication/deletion. Accepted parents must retain
their authority through first owner access, child return, result checks and
scope cleanup. They must drain before the service and owners can be destroyed,
including parents that have not yet bound a service permit. W does not close
the inner Gate at RHIExit entry or claim that a member Gate pins its containing
C++ RHI/Device object.

The native integration holds an actual backend, its final unlock and caller
publication separately. It also closes while one job runs and another waits.
It asserts join before every `begin_rhi_device_cleanup()` call, then runs the
canonical live-device cleanup, nested Device destruction and whole RHI tail.
The Closing fallback case additionally joins before releasing the old outer
token, then permits its fallback while canonical lifecycle is Closing.

Abandoning an accepted ticket never discards its result or borrows: the
self-retained job remains, the scoped permit destructor blocks until consume,
and service shutdown waits for that permit. The true abandonment test loses
every ticket and confirms an active token, retained non-null result and zero
cleanup stages after the native worker has joined. Its parent deliberately
hits the unchanged 10-second wall limit and kills/reaps that child; the child
never reports PASS or successful shutdown. A separate recoverable ticket-loss
case retains a recovery copy and proves ordinary shutdown can finish after
consumption. No library timeout or unsafe forced cleanup is provided.

## Failure Boundaries

`new (std::nothrow)` returning null is a real recoverable preaccept allocation
failure. A separately built fixture overrides that exact allocation entry to
return null, and proves the original caller executes once without starting
a worker. The injected failure controls are deterministic preflight tests.

In an exception-enabled host build, `std::thread` construction and job
mutex/CV construction failures reported as `std::system_error` or
`std::bad_alloc` are caught before acceptance. In the production
`-fno-exceptions` build, actual OS thread creation failure, internal
`std::thread` allocation failure, mutex/CV initialization failure, or standard
allocation inside the caller's snapshot/canonical Gate may terminate. A
no-exceptions compile is **not** proof of recovery from those failures.
Injected start failure proves a safe preflight-decline path, not actual OS
resource exhaustion recovery. A platform requiring recoverable native thread
creation under UE's exception policy needs a separately reviewed launcher
integration; this service does not hide that remaining requirement.

The backend is statically required to be `noexcept`; it and its transitive
callbacks must honor that contract. The service does not catch UE exceptions
or claim recovery when a nonthrowing callback violates its promise. The old
mock exception scenario remains exception-enabled and contained in its own
facade.

## Files And Verification

| File | Purpose |
| --- | --- |
| `scripts/carla/carla_compute_worker.h` | Shared extracted queue/completion and canonical-owner typed service |
| `scripts/carla/bridge_mock/bridge.h`, `bridge.cpp` | Existing fake API delegates to that same queue |
| `scripts/carla/run_bridge_cpu_mock.py` | Snapshot/build plumbing includes both required canonical headers |
| `tests/carla_compute_worker_fixture.cpp` | Actual native thread, canonical owner, typed injected backend and deterministic CV cases |
| `tests/test_carla_compute_worker_native.py` | Bounded production compile, cases, actual allocation-null, abandonment and negative signature checks |
| `tests/test_carla_bridge_cpu_native.py` | Canonical include path for direct native compilation |
| `tests/test_carla_bridge_cpu_runner.py` | Snapshot, header drift/missing/symlink and legacy runner regression |
| This document | API, synchronization, command evidence and remaining integration boundaries |

The runner retains exact bytes/identities for `bridge.h`, `bridge.cpp`,
`probe.cpp`, `carla_compute_worker.h` and `carla_owner_admission.h`, plus its
controller. It compiles a flat snapshot without using headers outside that
snapshot. Fixed scenario names/schema/counts and raw process/maps checks are
unchanged. Tests reject missing, symlinked or drifting canonical dependencies.
For a direct working-tree compile, add `-I scripts/carla`; the runner's
snapshot compile command retains its original arguments.

Initial focused runs: nine legacy native tests, 34 runner tests and five
production-service tests passed with no skips. After adding concurrent close,
actual allocation-null and dependency negatives, the combined run was:

```text
python3 -B -m unittest -v tests.test_carla_compute_worker_native \
  tests.test_carla_bridge_cpu_native tests.test_carla_bridge_cpu_runner \
  tests.test_carla_owner_adapter_native tests.test_carla_owner_protocol
  89 unittest methods PASS, 0 skipped, 24.839s
```

The final production changes additionally cover native thread-ID reuse,
foreign consumer rejection, join-before-Closing fallback authorization and
true abandonment. The first expanded 90-method run had 89 passes and one test
harness failure: Python represents an empty captured timeout stderr as
`None`, whereas the assertion required `b""`; the retained-state/timeout
behavior was correct. The assertion now accepts both empty representations
and the child additionally asserts and reports its retained non-null handle.
The final run, including the native thread-exit callback, was:

```text
python3 -B -m unittest -q tests.test_carla_compute_worker_native \
  tests.test_carla_bridge_cpu_native tests.test_carla_bridge_cpu_runner \
  tests.test_carla_owner_adapter_native tests.test_carla_owner_protocol
  90 unittest methods PASS, 0 skipped, 35.600s
  7 compute service + 9 legacy native + 35 runner + 15 owner adapter
  + 24 owner protocol methods
```

The compute method runs eighteen deterministic native scenarios; the other
methods include actual allocation-null, the intentional abandonment timeout,
negative throwing-signature compilation, always-on assertion failure, CLI
negatives and host-only ELF inspection. Existing owner-adapter cases retain
their A three-stage/P2 semantics. Earlier/repeated runs are not added to the
ninety unique method count.

The actual `python3 -B scripts/carla/run_bridge_cpu_mock.py` CLI also passed
after the final header change: `BRIDGE_CPU_MOCK_PASS`, native integration
PASS, 17 cases, 23 backend calls, five fallbacks, all engine/GPU/product flags
false and TSAN NOT_RUN. Reviewable raw compiler/process/maps/source evidence
and `result.json` are retained in:

```text
artifacts/carla-bridge-cpu/bridge-cpu-20261204T172452Z-b5zkpij0/
```

The artifact directory stamp is the runner's actual UTC clock. It is not a
changed receipt or a substituted date. The immediately prior CLI run at
`bridge-cpu-20261204T172219Z-yoreo_jd` also passed, but snapshots the previous
header and is not presented as the final source identity.

Final source identities retained by the final runner:

| Source | SHA256 |
| --- | --- |
| `bridge.h` | `7319615a1103acea0b0cc26a50613e310f4142c01d42bc7f21ae33eee43c0daa` |
| `bridge.cpp` | `7d5b2a407d97d737c1866a9169733fe5e10bdf1475d51e730e2e150746a9526e` |
| `probe.cpp` (unchanged) | `96855d2e21d65639abd9e7636a036e0e6ea25e8d42ce5f1dda57b34c7bf4e24d` |
| `carla_compute_worker.h` (19206 B) | `827dac549912173a75e100d88393bbe8eaa6834bd81d64a80b61d316ec0a065b` |
| `carla_owner_admission.h` (19128 B, unchanged) | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |

All native compiler/process checks use the existing host GCC and inherited
bounded helper: at most two affinity CPUs, AS 1 GiB, core zero, compile
wall/CPU/file 45s/35s/64 MiB, runtime 10s/5s/4 MiB, preserving tighter limits.
Production compile uses C++17, `-O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread
-fno-exceptions -fno-rtti -fno-elide-constructors`. The old evidence runner
keeps its own unchanged fixed 180s total, 60s compile and 10s per-case policy.
The intentional abandonment timeout does not relax any limit. Assertions
remain effective with NDEBUG; the negative throwing-signature build must
fail. Host-only ELF checks reject GPU/engine dependencies.

ThreadSanitizer is **NOT_RUN**, not PASS. No engine compiler/preprocessor,
full build, generated CARLA, Vulkan/driver/GPU, Docker/Craft, network,
installation or system changes were run. No original/prepared sources, old
receipts, UE proposals, Makefile or other workers' files were changed.

Remaining work belongs to G's actual external producer/object lifetime and
returned-reference tail, V's exact Vulkan snapshot/backend adapter, callback
sink and lock preconditions, platform thread-start failure policy, and the
actual default-off UE inclusion/build/runtime integration. This W delivery
does not close those conditions or change any profile/runtime/product flag.

The coordinator subsequently reported V commit `09a2353` with fourteen
bounded adapter tests against an earlier W header (19107 B, SHA256 starting
`4e59542a`). These are not W test results and need a dependent rerun against
the final header above; the public typed API is unchanged. Existing A UE
proposal hooks commit before the original wrapper and mark backend return
afterward, while W's permit owns that pair. Real integration must reconcile
those ownership points and never execute both pairs on the same token.
Actual wrapper/context/construction/shutdown changes remain deferred and
NOT_RUN; no UE proposal or engine source was edited here.
