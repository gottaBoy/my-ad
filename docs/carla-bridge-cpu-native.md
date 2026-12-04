# Portable CPU Bridge Mock

This is a Linux C++17 ownership and queue fixture, not an engine bridge. It uses
only the existing GCC and standard C++/POSIX facilities. It does not include,
load, or link a GPU driver, graphics API, UE, or CARLA.

The CLI and exact per-scenario JSON are frozen in
[the CPU contract](carla-bridge-cpu-contract.md). From
`scripts/carla/bridge_mock`, the fixed build is:

```text
g++ -std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread -I .. bridge.cpp probe.cpp -o bridge_cpu_mock
bridge_cpu_mock snapshot-move
```

After the reviewed worker extraction, this working-tree build includes the
canonical `carla_compute_worker.h` and `carla_owner_admission.h` from the parent
directory. The evidence runner instead copies both into its flat build snapshot
and compiles only those retained inputs. The old mock and the typed service
share one queue/completion implementation; the mock remains a CPU fixture.
See the [dedicated service record](carla-compute-worker-integration-20261205.md)
and [typed Vulkan adapter record](carla-vulkan-compute-adapter-20261205.md).

There is one dedicated `std::thread`, a FIFO with one queued slot, and a separate
owner active-count admission that starts before input capture. The original
caller retains admission through direct fallback or completed-result
consumption and its outer scope. Shutdown closes new admissions, drains and joins
the worker, then waits for the outer active count without holding a worker lock.
The fixture ledger also rejects fake resource destruction before worker join.

Queue membership decides execution versus cancellation. Completion fields and
once-only consumption use a different mutex; queue and completion mutexes are
never held together. Completion notification happens under the completion lock.
The worker releases its job reference before its final completion unlock; a
consumption-owned self reference retains the accepted storage until the caller
consumes it. An accepted call that is abandoned without consumption deliberately
retains its owners and prevents teardown. Callers must consume accepted tickets;
this fixture provides no unsafe abandonment or force-stop operation.

Only the bounded entry name and supported single subgroup node are copied.
Explicit move construction and assignment rebind their pointers. Exact supplied
mock handles, flags, type fields and base index are retained. Unknown chains,
specialization, allocator callbacks, derivative requests and unsupported stages
decline before publication. Startup and allocation failures have explicit local
injection points. A safe decline may use the original caller path once; poison,
closed admission, recursion and an unknown accepted outcome cannot use fallback.

The backend is the sole source of fake driver-call counts and mock status/handle
values. The ledger consumes known handles exactly once, including an error with
a non-null handle. Success with a null handle becomes an invariant-fatal outcome
while preserving the actual result. Exceptions after dispatch yield unknown with
no invented status or handle. Simulated device loss poisons the owner before the
worker can enter the already queued second request; it completes that request
with no driver result.

The protected poison check in `invoke` is the irrevocable execution decision.
A call committed before poison is already inflight and may enter or finish the
backend after poison. Its real result and known handle still propagate exactly;
there are no new execution decisions after poison. A supplementary test gates a
concurrent caller fallback after this decision, lets the worker report loss,
rejects uncommitted and queued work, then releases the committed fallback and
checks its actual nonzero status, non-null handle, caller identity and cleanup.
The hook waits outside the owner mutex and cannot supply a backend result.

Native validation:

```text
python3 -B -m unittest -v tests.test_carla_bridge_cpu_native
```

On December 2, 2026, local Linux AArch64 with GCC 13.3.0 passed nine unittest
methods, including all 17 exact scenarios and their driver/fallback counts. The tests
really compile the implementation; missing implementation is a build failure,
not a skip. Only missing Linux/GCC, or the optional `readelf` dependency check,
can skip. All build and run subprocesses use at most two affinity CPUs, a 1 GiB
address-space limit, no core dumps, bounded CPU/wall time, and file limits
of 64 MiB for build or 4 MiB for runs, preserving tighter inherited limits.

CV gates, not sleeps, force publication/completion visibility, spurious wait
predicate reevaluation, running-deadline ownership retention, queued cancellation,
outer owner shutdown, final completion access, and FIFO drain before join.
Additional compiled unit entry points check safe unsupported-input fallback
versus shutdown, cancellation acknowledgement before fallback, committed fallback
crossing poison, and supplied null cache preservation. The cancelled request has
its own sentinel and destruction ledger, separate from the running request's
owner. Its root reference is dropped before publication and the observer uses
only an event-synchronized non-owning admission pointer. Gates check the sentinel
through final cancellation access, caller consumption/fallback and the outer
scope, followed by exactly one destruction on that caller.
A separate compiled variant deliberately fails an always-on
check under `-DNDEBUG`: exit 2, a failure reason on stderr, and no PASS output.
These variants add no production scenario or execution option.

The native suite requests each scenario's own `/proc/self/maps` after its test
threads join through the optional `CARLA_BRIDGE_MOCK_MAPS` environment variable.
Tests check exact JSON types/fields, actual executable mapping, absent
GPU/driver dependencies, exclusive/no-follow output creation, and maps output
failure handling. Maps output walks absolute paths from `/` and relative paths
from an open `.` directory, opens every parent with
`openat(O_DIRECTORY | O_NOFOLLOW)`, retains those directory descriptors through
the write, and creates the final regular file exclusively with `O_NOFOLLOW`.
Symlinks in any supplied parent component are rejected, as are `..` components;
ordinary absolute/relative paths and `.` parent components work. Read, write and
close failures, including directory descriptor close failures, fail the case.

ThreadSanitizer was built separately with `-fsanitize=thread` using the same
resource bounds. Its runtime exited 66 before scenario execution:

```text
WARNING: Program is run with limited virtual address space, which wouldn't work with ThreadSanitizer.
Re-execing with unlimited virtual address space.
ERROR: ThreadSanitizer setrlimit() failed 22
```

This is not a sanitizer pass. The address-space hard limit was not lifted.
Deterministic tests do not prove every C++ interleaving, handle a driver hang or
crash, or validate unknown partial driver side effects after an exception.
Real owner/teardown integration, common cache synchronization, unsafe callback
integration, GPU behavior, and CARLA acceptance remain design-only and untested.
