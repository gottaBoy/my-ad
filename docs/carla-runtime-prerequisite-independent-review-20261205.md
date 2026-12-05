# T8 First Fixes Independent Review

Reviewed December 5, 2026, America/Los_Angeles, on the user-named local machine.
This review covers exact commits
`74fb2ffe1e308beef3ecfcc16b12fde3fd81e8ae` and
`58f20c35b30aeb65a21c7248b7c1004ce27a9cca`.
The comparison is their scoped delta from author merge `6a5f4db`;
that merge has no code differences from merged-main
`098f8eac15347429def8cb0b1c29a8914aa57c7e` in scripts/tests.
Past main changes in the ancestry are not new T8 work.

## Findings

No concrete correctness finding was identified in these first fixes.
This verdict covers the Linux startup/join change and the narrow
constructor/partial-Shutdown containment proposal. It does not close all T8
items or authorize a runtime claim.

## Startup And Join

`carla_compute_worker.h:189-211` retains the existing single queue core.
The job is allocated before startup but neither `queued_`, self-retention nor
an accepted Ticket is published until `start_locked()` succeeds.
Linux startup at lines 272-281 directly checks `pthread_create`'s returned
error; it does not call the throwing `std::thread` constructor.
Failure releases the unpublished request. The existing Permit handoff is
restored to Fresh before the caller can perform its once-only fallback;
no backend commit occurs on the failed startup path.

Startup and close share `queue_mutex_`. The new thread must acquire that
mutex before publishing its observed ID or taking work. A successful create
sets `worker_started_` under the mutex; after close no submission can modify
it. Shutdown's read therefore follows the same synchronization.

At lines 225-248, backend recursion and actual typed worker TLS are checked
before join serialization. The typed TLS remains set through native
thread-exit callbacks; the saved `std::thread::id` remains an observation,
not authority. The native join runs without the queue/Permit/Gate mutex.
Only successful join, or having no successfully created thread, permits
`joined_`. A nonzero join result remains sticky under `shutdown_mutex_`:
subsequent shutdown does not retry it or report a join.

`Service::shutdown_and_retire()` still requires successful shutdown before
Gate retirement. Successful shutdown still joins the worker and waits for
all Permit scopes. Accepted drain, completion consumption, cancellation
acknowledgement, final completion unlock, token tail and observer ordering
were not changed. Join failure cannot grant owner cleanup, and unsafe
destruction still fails closed.

Other exception-enabled platforms retain the old `std::thread`/catch path.
Other no-exceptions platforms now decline before acceptance until an
error-returning launcher is reviewed. Mutex/CV initialization, unrelated
allocation failures, cancellation of a native thread, and destruction of a
still-used containing object are not made recoverable by this change.

## UE Proposal

The real declaration order is Instance, shared owner Gate, Producer, Context,
then Device. The Context is constructed before the constructor body invokes
CreateInstance/SelectDevice. Original `InitInstance()` calls `Device->InitGPU()`
at VulkanRHI.cpp:924, and sets `GIsRHIInitialized` only at line 1147 after
the subsequent initialization work. These are observations of the selected
actual source, not inferred from the fixture's simplified member declarations.

`check_owner_adapter_patch.py:199-213` adds exactly the three intended
service-guarded checks. A null Instance stops before SelectDevice; a missing
Device stops before normal construction completes. Shutdown first uses the
real Context shutdown/join and serialized retirement, then handles
AlreadyClosed and checks `may_teardown()`. Only the authorized live retirement
reads Device/readiness and records sticky IncompleteCleanup before aborting
when either is missing. It cannot begin live-device cleanup or dereference
Device on that rejected path.

In particular, repeated AlreadyClosed shutdown returns before the new Device
read. Concurrent retirement followers cannot use the readiness check to race
the leader's cleanup. The change does not turn the global initialization flag
into proof of every possible partial-init/replacement state: full InitGPU
rollback and those lifetime gaps remain explicit prerequisites.

Applied both old and new proposals with default `git apply --check` and
`git apply` to private six-file copies, then ran the exact committed
`check_hooks()`. Only VulkanRHI.cpp changed; the other five applied outputs
are byte-identical. The new VulkanRHI.cpp is 90185 bytes, SHA256
`563db1e046acb3ccb9a3ab54472ee3cd8d0dfb0e2f21e828b42f7a263ee196bf`.
The checker rejects selected hook removal/mutation and requires the
default-off source token equivalence and unconditional enabled compile stop.
The complete compute body/result/handle/allocator/dispatch behavior and G
parent scopes are unchanged by this delta.

This checker is lexical and the selected-source tests use limited UE shims.
Neither establishes UE STL integration, effective full-TU macro behavior,
full object lifetime or real runtime cleanup.

## Independent Checks

Exported only the fixed test/code dependencies from exact `58f20c3` into
`/tmp/carla-t8-review-QONwGv`; the initial export list incorrectly included
nonexistent `tests/__init__.py` and failed before test execution. The corrected
export used the actual files. A temporary test loader supplied the `tests`
namespace without changing any exported implementation/test file.

```text
PYTHONDONTWRITEBYTECODE=1 timeout 60s python3 -B \
  /tmp/carla-t8-review-QONwGv/review_t8_selected.py
Ran 7 tests in 15.432s
OK
```

All seven passed with zero skips:

- Actual API EAGAIN/EPERM/EINVAL declines, no commit, once-only original
  fallback, foreign/recursive refusal and later distinct successful startup.
- Real native start/join with TLS-exit callbacks, cancellation, queue/drain
  and unrelated closer behavior.
- Sticky EDEADLK join refusal with no cleanup, plus shutdown-and-retire's
  expected SIGABRT before retirement.
- Actual extracted compute wrapper's startup API failure and original-caller
  execution, preserving one-call/result/guard checks.
- Extracted constructor/Shutdown checks for missing Instance, missing Device,
  partial readiness, null Device and complete/repeated AlreadyClosed shutdown.
- The committed hook mutation method, including all three new checks.

The four native methods ran both exception-enabled and
`-fno-exceptions -fno-rtti` configurations. The three source methods use the
same canonical H/W/V/owner code and copied real Vulkan declarations.
There were five bounded GCC builds and fourteen scenario processes:
eight native and six selected-source processes. Two native children were
expected SIGABRT under core 0; the retained join-error children deliberately
use `_Exit` and emit no PASS marker. The partial-source abort sink is a
documented shim, not successful UE cleanup.

All native subprocesses used the existing helper: at most two affinity CPUs,
1 GiB AS, core 0, compile wall/CPU/file 45s/35s/64 MiB and run
10s/5s/4 MiB, preserving tighter inherited limits, with NDEBUG and always-on
checks. The OS fault wrappers intercept the actual linked pthread symbols;
successful calls create real threads. No kernel resource exhaustion was induced.

The separate selected-source audit passed default apply, exact hooks, member
ordering and final source-drift checks. `git diff --check 6a5f4db 58f20c3`
also passed. The author's 50/20-method groups, full native/source suites,
legacy runner suite and combined main suites were not repeated.

## Identity And Limits

Git and post-test export hashes matched:

| Input | Bytes | SHA256 |
| --- | ---: | --- |
| W | 20420 | `81b15885508f8d32927697925ea3a004e27bb63714b82a070c3c6e780a6541b8` |
| owner | 19128 | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |
| A/H patch | 10304 | `34717bac9dcc0849f057c7d925321410e67c67b08daa7e5e389e856757eb1e2e` |
| owner patch checker | 29182 | `85ca562ff4af50d7f5793ce98ae4c82cd4cc7068b565beb793575f918a0e8708` |

H, V, owner and G are byte-identical to the stated merged-main baseline.
ORIGINAL reads were limited to six fixed patch sources and eleven fixed
Vulkan declaration headers: 17 unique inputs, 1445783 unique bytes and
2832497 original bytes read including repeated checks. Compilers used
temporary declaration copies. Selected text and temporary fixture reads
remained within the 16-MiB scope; no broad tree, artifact, binary, PCH or
object scan was performed.

Only this review document was added to the reviewer's worktree. Main,
author files, E5, original/tool/catalog inputs, receipts, snapshots and
build003 were untouched. No Docker, full preparation, UE translation-unit
compiler/preprocessor, UBT/UHT, generated target, Vulkan loader/driver/GPU,
runtime, installation, network or system change ran; TSAN remains NOT_RUN.

New W/patch bytes still require a final frozen cohort and matching UE
compile/link evidence. E5's old 866 source cohort cannot certify them.
Producer/getter/resource-last-reference coverage, full partial-init rollback,
callback/caller lock dependencies, error-handle cleanup and other explicitly
open T8 items remain unresolved. The proposal remains default-off,
UNAPPLIED/UNBUILT, bridge NOT_IMPLEMENTED and all profile/runtime/product
acceptance flags false.
