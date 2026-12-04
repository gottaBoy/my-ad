# Native Owner Admission Prerequisite

Date: 2026-12-04, America/New_York. Placement: this machine (local), the user's
DGX Spark workspace. Worker base: `1db18a4`; coordinator plan read from local
`main` commit `8ce10a8`. This implements the scoped prerequisite in
`carla-owner-adapter-plan-20261204.md`, using the existing owner protocol,
owner/cache audits, bridge mock, and build003 context as references.

Subsequent change: `8337eae` replaces the initial single destruction ledger
with three required cleanup stages and sticky failure outcomes. This document
retains the initial implementation/review/test history; the current lifecycle
API and direct-first rejection policy are described in
[the lifecycle integration record](carla-lifecycle-integration-20261204.md).

| Boundary | Result |
| --- | --- |
| Reusable native component, CPU fixture | PASS |
| Reviewed-source patch applicability and selected hook shape | PASS |
| Patch applied to ORIGINAL UE or build003 snapshot | UNAPPLIED |
| Full UE compilation, linking, effective macros | UNBUILT / UNPROVEN |
| Real cross-thread bridge | NOT_IMPLEMENTED |
| `profile_enabled` | false |
| `engine_runtime_tested`, `gpu_runtime_tested` | false |
| `carla_runtime_accepted`, `fault_reproduced` | false |
| ThreadSanitizer | NOT_RUN |

## Files And Creation

All changes are new files in the assigned worker worktree. Manual edits used
`apply_patch`; the patch itself was generated with `git diff` from a temporary,
selected-file source copy. No build wrapper, Makefile, existing bridge mock,
coordinator plan/results/todo, receipt, manifest, or third-party file changed.

| File | Purpose |
| --- | --- |
| `scripts/carla/carla_owner_admission.h` | The ONE canonical C++ implementation, used directly by the native fixture and referenced by the proposed UE patch |
| `scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch` | UNAPPLIED six-file proposal against the actual reviewed UE working bytes |
| `scripts/carla/check_owner_adapter_patch.py` | Check-only applicability, identity, disabled-branch equivalence, and selected-function hook checks; applies only to a temporary copy |
| `tests/carla_owner_adapter_fixture.cpp` | Small synchronous CPU caller/owner ledger; no queue, worker dispatch, Vulkan types, or engine stubs |
| `tests/test_carla_owner_adapter_native.py` | Bounded host GCC compile/run checks for the canonical header |
| `tests/test_carla_owner_adapter_patch.py` | Real selected-source checks and 21 remove/move/split/weaken hook mutations |
| This document | Implementation, exact validation commands, identities, and remaining conditions |

The canonical header is not copied into the patch or installed into UE. Its
include directory is not added to any engine build configuration in this stage.
The proposal names `carla_owner_admission.h`; a future reviewed integration must
provide that exact canonical input and its build identity.

## Component Semantics

`Gate` copies share one reference-counted control state. Tokens, producers, and
retirement reservations retain that state independently of the wrapper object.
There are no raw owner/resource pointers, backend results, callbacks, queue,
worker, dispatch implementation, or worker join claim in the component.

An immutable process-unique identity and explicit positive generation reject
foreign/stale entry. A new owner generation requires a new Gate; there is no
reopen/reset operation. Producers are explicit handles: closing one prevents
its subsequent entry without revoking tokens already issued to it. Global
retirement closes entry for every producer attached to that state.

The three decisions remain separate:

1. `enter(key, producer)` counts an outer operation before owner access.
2. `Token::first_access()` competes atomically with retirement under the same
   mutex. If close wins, the token has an explicit no-result decline and cannot
   commit backend work. If permission wins, its protected synchronous work can
   drain during `Closing`.
3. `Token::commit_backend()` commits one irrevocable synchronous backend decision.
   Poison prevents new commits, including original-thread fallback decisions,
   but does not revoke prior commits or alter their actual returned result.

`backend_returned()` records that the committed synchronous call returned.
`finish()` records completed consume/publication or explicit no-result cleanup;
it does NOT release admission. The token destructor releases the active count,
so return construction and local-owner cleanup remain inside the outer scope.
The caller must keep the token through every use of borrowed resources.

Lifecycle (`Open -> Closing -> Closed`) and poison are independent. An unfinished
access/commit token or unfinished retirement marks the state abandoned and
keeps it in `Closing`; later retirement returns `Unsafe`, even if active count
has reached zero. That outcome does not authorize destruction. Always-on
invariants use `abort`, not `assert`, so `-DNDEBUG` does not remove them.
Allocation/thread/runtime failures with exceptions disabled can terminate the
CPU process; they are not converted into results or safe teardown claims.

`retire()` elects one teardown leader and drains active tokens. Followers wait
until the leader finishes or abandonment makes the state unsafe. A same-thread
nested reservation permits the normal outer Shutdown -> Device Destroy path;
one shared destruction ledger prevents duplicate owner destruction. The leader
cannot finish while a nested reservation remains outstanding. Raw work, backend
calls, fallback, publication, and teardown run after the mutex has been released;
condition-variable waits release it as well.

`Retirement::may_teardown()` now reports live authorization under the state
mutex: a nonempty, unfinished leader/nested reservation on its owner thread,
with a drained, ready, nonabandoned `Closing` state. Its private locked predicate
is also used by `require_owner()` while begin/end/finish already hold that mutex,
so those assertions do not acquire the mutex recursively. Poison remains
orthogonal to retirement permission.

There is deliberately no timeout, forced cancellation, detach, or fabricated
result. A backend/caller that never finishes can prevent retirement indefinitely.
The state machine does not prove callers avoid other callback-required locks.

## Proposed Real Hooks

Storage follows the actual constructors/member order, not a lookup through a
retiring raw Device. `FVulkanDynamicRHI` declares its gate and compute producer
before its `Device` pointer, so they exist before its constructor body calls
`SelectDevice()`. The Device constructor captures a shared-state Gate copy from
the live RHI. Its own gate member precedes its VkDevice member and survives its
destructor body. `Destroy()` uses that captured state without following `RHI`.

The outer `FVulkanDynamicRHI::RHICreateComputePipelineState` acquires entry and
first-access permission before its first `Device->PipelineStateCache` use.
One token is passed through the manager call and both serialized and ordinary
creation branches. Cache-hit returns remain inside that outer token. The token
is declared before the returned RHI reference, marked finished after the manager
returns, and destroyed after return construction and local reference cleanup.

The actual `CarlaPipelineHistory::CreateComputePipeline` synchronous call is
immediately bracketed by backend commit/return recording. Device loss poisons
future commits; the actual result, pipeline object, and existing publication
logic continue along the original path. This adds no new dispatch or fallback.
Failure/non-null-handle cleanup and returned-RHI-object lifetime remain
unproved engine responsibilities.

`FVulkanDynamicRHI::Shutdown` reserves and drains at its very start, before
optional cache save, Prepare, or resource release, and retains the logical
reservation through the entire teardown. `FVulkanDevice::Destroy` enters the
same gate before validation-cache/member mutations, including its existing
direct destructor route without Prepare. Manager destruction only checks the
existing drained reservation; it never starts a close or waits under its locks.

The proposal defaults `CARLA_VULKAN_OWNER_ADAPTER` to `0`. Every added hook,
member, and signature change is guarded; selecting the disabled branch yields
the original token sequence in all six files (constructor whitespace aside).
The enabled branch has an unconditional, explicit `#error`: setting a build
flag cannot enable this proposal while its prerequisites remain unproved.
Admission/poison/unsafe failures use an explicit process-fatal `std::abort`
placeholder, never a guessed VkResult, usable handle, or unprotected fallback.
That engine failure policy itself still requires review.

One concrete remaining teardown gap is exposed rather than hidden: if direct
Device Destroy wins before normal RHI Shutdown, the Device body can be retired
once, but the remaining RHI/instance cleanup policy is unproved. Proposed
Shutdown aborts on the already-closed reservation before cache save or raw
Device access. The CPU component's generic follower/idempotence test does not
prove this engine-specific cleanup tail. Concurrent invocation also still
requires valid C++ RHI/Device objects while their member gate handles are read;
admission cannot make calling a method on an already-deleted object valid.

## Initial Validation

The following results describe initial commit `eac2e25`; they did not cover the
public retirement-predicate defect later identified in independent review.
Commands executed in the assigned worktree:

```text
python3 -B -m unittest -v tests.test_carla_owner_adapter_native
  6 tests PASS, 0 skipped
python3 -B -m unittest -v tests.test_carla_owner_adapter_patch
  6 tests PASS, 0 skipped
python3 -B -m unittest -v tests.test_carla_owner_adapter_native tests.test_carla_owner_adapter_patch
  12 tests PASS, 0 skipped (final combined run after checker strengthening)
python3 -B -m unittest -v tests.test_carla_bridge_cpu_native tests.test_carla_owner_protocol
  33 tests PASS, 0 skipped
python3 -B scripts/carla/check_owner_adapter_patch.py
  OWNER_ADAPTER_PATCH_CHECK_PASS, 6 files / 357351 source bytes
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine apply --check /home/my/orca/workspaces/my-ad/carla-owner-adapter/scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch
  exit 0; read-only ORIGINAL applicability check
```

The new native tests compile the SAME header in both disabled and enabled CPU
harness configurations using existing host `g++`, C++17, `-O2 -g -DNDEBUG
-Wall -Wextra -Werror -pthread -fno-exceptions -fno-rtti
-fno-elide-constructors`. The enabled CPU harness does not include the UE
proposal's compile stop; it is not an enabled-engine build.

The 12 native cases cover close-before-access with zero raw/backend/fallback/
publication; access-before-close; synchronous fallback; cache-hit return-copy
construction and local cleanup; producer close; stale identity/generation;
two independently admitted calls with poison blocking the uncommitted one;
precommitted actual status/handle propagation after poison in Closing;
concurrent Shutdown/direct-destroy in both orders; abandoned call; and failed
retirement with a waiting follower receiving the same unsafe outcome. The last
two deliberately record zero owner destruction. There is
also a disabled CPU branch case and separate forced fixture/invariant failures.
Events/CVs fix the interleavings without sleeps or random scheduling.
Fake access/backend/publication/teardown callbacks reenter gate observation;
the concurrent-close cases exercise those callbacks while both closers wait.

Compile/run subprocesses reuse `test_carla_bridge_cpu_native.native_command`:
at most 2 affinity CPUs, 1 GiB AS hard maximum, core 0, sanitized environment,
45 s compile / 10 s run wall limits, 35 s compile / 5 s run CPU limits, and
64 MiB compile / 4 MiB run file limits. Tighter inherited limits are preserved.
No sanitizer attempt or limit relaxation occurred. ELF inspection found no
Vulkan, CUDA, NVIDIA, UE, or CARLA dynamic dependency.

The checker verifies exact current source identities, runs ORIGINAL
`git apply --check`, applies only to a temporary six-file copy, checks hook
placement in real functions, and compares disabled token sequences. Mutations
remove/move first access/teardown/commit, move raw use before permission,
finish early, omit token propagation, split the gate, remove poison or
manager checks, accept incomplete destruction, enable by default, or remove the
compile stop. The checker is a limited lexical shape check, not a C++ parser,
UE preprocessor, whole-program proof, stub compile, or engine build.

## Independent Review And Correction

Independent review of `eac2e25` reported P2 `msg_0ddfdf6a97b9` from reviewer
dispatch `ctx_98fab272ecd7`: the public `may_teardown()` checked only the
historical reservation kind. It therefore returned true for a moved-from
reservation, a finished leader in `Closed`, and a leader invalidated by an
unfinished nested reservation even while a fresh `retire()` returned `Unsafe`.
Those were incorrect authorization answers. The proposal's subsequent
`begin_owner_destruction()` assertion still rejected those states, so the
finding did not demonstrate an engine teardown bypass.

The correction changes only the canonical header, native fixture/tests, and
this report. `may_teardown()` now locks the shared state and applies the same
live owner predicate as the internal assertions. `require_owner()` calls that
private predicate with its existing lock held, avoiding recursive locking.
The begin/end/finish checks, reservation lifetime through real teardown,
nested destruction ledger, and orthogonal poison semantics are preserved.
The UE patch and checker are unchanged; no ORIGINAL or prepared UE input was
modified.

Five explicit deterministic native regressions cover moved-from denial,
finished/AlreadyClosed denial, nested abandonment invalidating a live leader
and returning `Unsafe` with zero destruction, wrong-thread denial for both
leader and nested reservations, and live leader/nested authorization through
poison and nested completion. The wrong-thread observer is joined before any
reservation move/finish, so it does not race the reservation's object lifetime.
Existing fixture destruction paths also assert live permission before teardown
and false permission after finish. All checks remain active under `-DNDEBUG`;
the existing C++17, no-exceptions/no-rtti, sanitized environment and CPU/AS/core/
wall/CPU-time/file bounds above are unchanged. No sleep, queue, sanitizer, or
resource-limit relaxation was added.

Actually executed after the correction on 2026-12-04:

```text
python3 -B -m unittest -v tests.test_carla_owner_adapter_native tests.test_carla_owner_adapter_patch
  17 tests PASS (11 native + 6 patch), 0 skipped
  12 original enabled native cases + 5 explicit retirement regressions
  disabled CPU branch, always-on failures and ELF dependency check PASS
  ORIGINAL applicability + temporary selected-file hook/mutation checks PASS
python3 -B -m unittest -v tests.test_carla_bridge_cpu_native tests.test_carla_owner_protocol
  33 tests PASS, 0 skipped
git diff --check
  exit 0
```

The correction totals 50 passing unittest methods with zero skips. The focused
patch suite reverified all six ORIGINAL source identities in the table below,
including the intentionally dirty Pipeline file. These results supersede the
initial CPU validation for the corrected component, while preserving the
independent review finding and its original coverage gap. Full UE remains
UNAPPLIED/UNBUILT, bridge remains NOT_IMPLEMENTED, the proposal remains default
off and blocked from enabling, all profile/runtime/GPU/product boundary flags
remain false, and ThreadSanitizer remains NOT_RUN.

## Read-Only Source Identities

ORIGINAL root:
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`.
UE HEAD stayed `5502950e1644fc3863fbd7274150d36c7ff3523c`.
All source paths below are relative to `Engine/Source/Runtime/VulkanRHI/`.

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `Public/VulkanDynamicRHI.h` | 24591 | `05628e683a745a39cd6910dd797ed87cb5c1f0a4687f8d73de114d01ec4bfde1` |
| `Private/VulkanDevice.h` | 17895 | `5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1` |
| `Private/VulkanPipeline.h` | 22959 | `b522f53f92ac8d858958f34f9a3fb3a52c4900a6a2a1a7629c072a83f184d593` |
| `Private/VulkanRHI.cpp` | 88265 | `4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd` |
| `Private/VulkanDevice.cpp` | 64358 | `1e5fd5522e7ba12eeeac6ad5ea7a13bbe25859756701927a0102e2e0a2eaf3b7` |
| `Private/VulkanPipeline.cpp` | 139283 | `63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952` |

Six unique source files total 357351 B per complete read. Source reads were
restricted to these small files/regions; repeated direct selected-source reads
stayed below 16 MiB, within the 32 MiB / 32-file ceiling. No source-tree scan,
binary/PCH/object rehash, generated-CARLA read/execute, or build003 snapshot write
occurred. The checker opens every source path component no-follow, checks an
ordinary file below 2 MiB, compares fd metadata around the read, verifies full
SHA256, and rechecks file identities/content after checking. The original
Pipeline file remains intentionally dirty with the existing 16 added lines.

## Remaining Conditions

Full-program producer closure and valid RHI/Device object lifetime before gate
acquisition are not proved. This proposal covers the reviewed outer compute
entry, not every direct caller, graphics/cache user, module-last-reference path,
partial initialization case, returned object use, device recreation, or shipping
configuration. In-place generation/reset is unsupported.

No real worker is connected, so there is no producer enumeration, worker join
evidence, or claim that an accepted bridge job has been drained. Future bridge
integration must keep the same token through accepted completion/consumption
and publication, provide real worker shutdown/join, and preserve actual API
results and failure-handle responsibility.

Caller-held locks, callback sinks/reentrancy, allocator/layer/runtime settings,
cache users, effective build macros, and source-to-binary/action/cache identity
remain as described in the existing audits and build003 context. No engine
compiler/preprocessor, generated program, UE/CARLA, Vulkan, driver, GPU,
Docker, Craft, network/install, or system changes were executed. CPU PASS and
patch applicability do not close those conditions or establish a GPU fix.

## Coordinator Review And Integration

The initial independent review `ctx_98fab272ecd7` reported the P2 above in
`msg_0ddfdf6a97b9`. Re-review `ctx_28795854c2a0`, receipt
`msg_6f51f1957139`, confirmed it resolved in `ea29eaf`, with no new concrete
finding. The reviewer executed six bounded native unittest methods, comprising
the five predicate regressions and all twelve original deterministic cases
(17 scenario runs), all passing with zero skips. No reviewer source edits,
engine compilation, or runtime execution occurred.

The coordinator cherry-picked the implementation and correction as `2f0e653`
and `1a52667`. The two new modules are included in `make test-carla-compat`;
`make test-carla-owner-adapter` runs only those modules, and
`make carla-owner-adapter-check` invokes the check-only helper.

Actually executed in the main checkout on December 4, 2026:

```text
make carla-owner-adapter-check
  OWNER_ADAPTER_PATCH_CHECK_PASS, 6 source files / 357351 B
  patch_applied_to_original=false, full_ue_build=UNBUILT
make test-carla-compat
  349 unittest methods PASS in 28.742s, 0 skipped
make -n test-carla-owner-adapter
  Correct command expansion; dry run only, not another test execution
```

The 349 includes the 17 new methods; the author and reviewer counts are
separate runs and are not added to this total. The new native subprocesses
retain their existing resource bounds. All original UE inputs remain
unmodified; neither the used build003 snapshot nor its staged executable was
built, resealed, repaired or run in this stage. The default-off compile stop and
all remaining conditions above are unchanged. A Chinese
[learning guide](carla-owner-adapter-learning-20261204.md) explains the files,
commands, token scope, review correction and the distinction from engine
integration.
