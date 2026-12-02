# CARLA Vulkan Compute Bridge: Design And Static Gates

Review date: 2026-12-01 (Asia/Singapore, host time).
Status: **DESIGN ONLY; no bridge implemented or run**.
This change is documentation and CPU-only static tests. It makes no CARLA, UE,
Vulkan, NVIDIA, Docker GPU, or Craft execution claim.

Follow-up on 2026-12-02: a standalone portable
[CPU ownership/queue mock](carla-bridge-cpu-results-20261202.md) now implements
and tests the modeled lifecycle. It uses a fake backend and does not implement
the actual UE/Vulkan bridge described here; runtime gates remain unchanged.

The subsequent [read-only source audits](carla-bridge-source-audit-results-20261202.md)
map actual owner/teardown and cache/callback paths, with independently checked
byte receipts. They retain unresolved admission, shutdown, callback and build
identity requirements; no actual bridge hook or runtime acceptance is added.

## Evidence And Scope

Read with `carla-vulkan-bridge-rea-20261107.md`. A dedicated same-process thread
is a secondary hypothesis, not a demonstrated TLS repair. The November 7 preload
control advanced compute creation but still failed with device loss and a host
Xid. Neither preload nor a new thread is a product acceptance result.

The child worktree has no `third_party/unreal-engine` checkout. The source was
reviewed **read-only** in the existing local checkout:

```text
UE root: /home/my/workspace/autodrive/my-ad/third_party/unreal-engine
UE HEAD: 5502950e1644fc3863fbd7274150d36c7ff3523c
VulkanPipeline.cpp SHA256:
  63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952
VulkanPipeline.h SHA256:
  b522f53f92ac8d858958f34f9a3fb3a52c4900a6a2a1a7629c072a83f184d593
```

Paths below are relative to `Engine/Source/Runtime/VulkanRHI/Private`. HEAD alone
does not identify local engine changes; the file hashes identify the reviewed
inputs. The tests can explicitly select this checkout with `CARLA_UE_ROOT`.

`docs/carla-native-worker.md` and `tests/test_carla_worker.py` concern the separate
InterchangeWorker parser process over TCP. Its protocol, process cleanup, and
evidence validation are useful fail-closed examples, **not** a Vulkan worker
implementation or evidence that process-local Vulkan handles can cross IPC.

Initial prototype scope, only after separate approval: one compute create per
job, same process, same device, dedicated native thread, blocking original API
semantics, opt-in and disabled by default. Graphics and GPU execution are not
covered. No engine edits or prototype execution belong to this design change.

## Verified Insertion Point

| Location | Observed contract |
| --- | --- |
| `VulkanPipeline.cpp:3209` | `FVulkanPipelineStateCacheManager::CreateComputePipelineFromShader` constructs the pipeline and looks up its layout. |
| `:3221` | `TRefCountPtr<FVulkanShaderModule> ShaderModule` stays in the function's outer scope. |
| `:3223` | `PipelineInfo` is zero-initialized. Root `pNext`, specialization pointer, and base-pipeline fields start zero. Bindless flags are then preserved. |
| `:3229` | `ANSICHAR EntryPoint[24]` is on the caller stack; `stage.pName` points to it. |
| `:3244` | A stack `VkPipelineShaderStageRequiredSubgroupSizeCreateInfo` is attached conditionally to `stage.pNext`; it has no nested pointer target. |
| `:3264` | The caller holds `FScopedPipelineCache PipelineCacheShared = GlobalPSOCache.Get(EPipelineCacheAccess::Shared)`. |
| `:3329` | Calls `CarlaPipelineHistory::CreateComputePipeline(Device->GetInstanceHandle(), PipelineCacheShared.Get(), PipelineInfo, &Pipeline->Pipeline)`. |
| `:3331` | Records the real result before the cache scope ends. The non-success branch later calls `Pipeline->SetValid(false)`. |
| `:423` | Non-shipping wrapper has direct and diagnostic driver-call branches. The diagnostic branch acquires `GraphicsCreateLock`, selects `SubmittedCache`, and writes driver entry/return records. |
| `:820` | Shipping has a separate inline wrapper; a non-shipping-only prototype must leave it unchanged and must not claim shipping coverage. |
| `VulkanPipeline.h:553` | `FScopedRWAccessor` locks in its constructor and unlocks in its destructor; `Shared` permits API-internally-synchronized use, not exclusive access. |
| `VulkanPipeline.cpp:1190` | Manager teardown deletes layouts before taking exclusive cache guards; a cache guard alone cannot protect layout or device teardown. |

The narrow future hook is **at entry to the non-shipping
`CarlaPipelineHistory::CreateComputePipeline`, before any wrapper lock**. The
existing outer caller, module reference, cache guard, result record, and validity
handling remain in place. The worker executes the synchronous wrapper body once
with an explicit worker-context bypass; it must never enqueue itself again.
The bypass must be tied to this service's thread identity, not a caller-set hint.
This preserves diagnostic locks and driver-thread markers around the real call.
Moving only the raw driver call below `GraphicsCreateLock` would require another
lock-order review and is not the chosen design.

## Preconditions And Ownership

These are requirements, not APIs already implemented in UE:

- **Device identity:** use the exact captured `Device->GetInstanceHandle()` and
  the existing UE-loaded Vulkan dispatch function. Do not create another device
  or independently resolve a different dispatch path. A device generation token
  prevents stale queued jobs from using a later device at a reused address.
- **Owner admission:** admit jobs only while device and cache-manager teardown
  are excluded. A per-device stopping state plus active-call count must cover
  the outer `CreateComputePipelineFromShader` operation, before its first layout
  or module access through result consumption, including synchronous fallback.
  Reuse UE's existing creation/teardown exclusion if it proves this guarantee;
  otherwise a separately reviewed guard is required at that outer boundary.
  The worker dispatch hook alone cannot establish it. The exact UE teardown
  hook remains an implementation gate; a raw pointer or cache read lock is not
  this guarantee.
- **Module:** retain the existing `TRefCountPtr<FVulkanShaderModule>` until the
  worker has ceased reading it. Copying its raw handle is not retaining it.
- **Layout:** use the exact `Layout->GetPipelineLayout()`. `FVulkanPipeline` does
  not own the layout (`VulkanPipeline.cpp:1114`); manager/device admission must
  exclude layout-map destruction throughout the synchronous wait.
- **Cache:** retain the original `PipelineCacheShared` on the original thread
  in its original scope. The worker receives the handle value, never the guard.
  It neither acquires that cache lock nor releases the caller's lock. Null is
  preserved only if it was already the supplied value; no substitution or
  private cache is permitted.
- **Cache synchronization:** `Shared` is not serialization among creators. Verify
  cache creation flags before enabling the bridge: an externally synchronized
  cache needs a common exclusion policy for **all** users, including graphics,
  merges, queries, and destruction. Serializing just bridge jobs is insufficient.
  The initial profile requires the existing internally synchronized cache
  contract and preserves the diagnostic mixed-call lock configuration.
- **No mixed interventions:** reject bridge enablement combined with
  `CarlaVulkanSubmitNullPipelineCache`, preload changes, or other shader/cache/
  device interventions in the initial comparison. Control and bridge must differ
  only in the host thread running the original call.

### Input Graph

The proposed job owns a small value snapshot and uses caller-scoped resource
lifetimes. It does not invent `DeviceLease`/`CacheLease` classes or transfer locks.

| Field | Initial supported policy |
| --- | --- |
| `VkComputePipelineCreateInfo` | Copy values, including flags and base fields; require root `pNext == nullptr`, no derivative flag and null `basePipelineHandle`. Other shapes decline before publication. |
| `stage` | Preserve flags, stage, module and `sType`; require compute stage and null `pSpecializationInfo`. Future specialization support needs owned map entries and data bytes, not a shallow copy. |
| `stage.pName` | Copy into a bounded 24-byte job-owned entry buffer and verify termination. Rebind the pointer after the job reaches its final address. |
| `stage.pNext` | Null or exactly one `VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_REQUIRED_SUBGROUP_SIZE_CREATE_INFO` node with null tail. Copy its values into an aligned job-owned node and rebind the pointer. Preserve `requiredSubgroupSize`. |
| Unknown/cyclic `pNext` | Decline before enqueue; no generic `memcpy` of unknown structures, no ignoring or stripping extension nodes. |
| `pAllocator` | Preserve `VULKAN_CPU_ALLOCATOR`. Initial profile supports null only; non-null policy stays on the original path until callbacks, reentrancy and compatible eventual destruction have been reviewed. |
| `VkPipeline` output | Job-local initialized-null slot; caller receives the actual result/handle after completion, and the existing pipeline owner keeps destruction responsibility. |

No queued pointer may reference `EntryPoint`, the stack subgroup node, a moving
job's old address, or temporary containers. A synchronous borrow could also be
valid if its entire graph remained live through completion, but it is not this
snapshot policy. Even with deep copies, Vulkan handles and owner admission must
remain live; copying a handle never extends its lifetime.

Allocator/validation/debug callbacks can run on the worker and reenter engine
code. They must not wait for the blocked caller, its held locks, or this worker's
own queue. Copying a callbacks structure does not copy its `pUserData` object.
Allocator state needed by an eventual `vkDestroyPipeline` must outlive the
pipeline, not merely the create job.

## Lifecycle And Synchronization

Service states: `Running -> Stopping -> Joined`, with a separate poisoned state
that rejects new bridge admissions. Per-job states:
`Captured -> Queued -> Running -> Completed -> Consumed`; or
`Queued -> Cancelled -> Consumed` if cancellation wins before execution.

These are logical states, not an unprotected shared enum. Queue membership and
the execute-versus-cancel decision are protected by the queue mutex; terminal
completion/result fields are protected by the per-job completion mutex. Never
hold both mutexes at once. A cancellation winner removes the queued reference,
releases the queue mutex, then acknowledges cancellation under the completion
mutex; a loser waits for execution rather than submitting again.
Owner admission is an active-count token, not a mutex held across the wait:
increment/check under the owner mutex, release that mutex, and decrement after
consumption. Shutdown closes admission under the same owner mutex and waits for
the count with that mutex released.

1. The caller already holds owner admission from the outer create operation
   and validates every supported input shape. Snapshot construction and pointer
   rebinding finish before publication.
2. Publish the job through a mutex-protected queue. The worker acquires that
   same queue mutex before reading and removes the queue's reference before
   execution. Mutex unlock/lock supplies release/acquire ordering. Plain flags,
   `volatile`, sleeps and thread names provide no happens-before relationship.
3. A bounded FIFO on a dedicated native thread executes the original synchronous
   wrapper body exactly once. No task-graph helping, RHI task, work stealing,
   owner teardown, or shader/layout creation is needed to execute the job.
   Worker diagnostic records identify both the original caller and actual
   driver-call thread under one job id.
4. After the synchronous wrapper returns and releases its locks, the worker
   acquires the per-job completion mutex, writes the real `VkResult`, output
   handle and terminal state, and notifies the completion condition while still
   holding that mutex. Unlocking it is the worker's final access to the job.
   In particular it must not signal a job-owned event after that final unlock.
5. The caller waits on that condition in a predicate loop, tolerates spurious
   wakes, and acquires the same completion mutex before consuming the result.
   The worker's final unlock happens-before consumption and storage release.
   The caller does not return or leave the original module/cache scope until
   the worker has stopped accessing the job.
6. The caller consumes the result once, records it through the existing history
   code, and retains existing pipeline validity and destruction handling.
   It releases caller-owned guards and the owner-admission token itself.
7. Shutdown atomically stops admissions, wakes the service, and drains accepted
   jobs while device/layout/cache state is still valid. Do not wait for workers
   while holding a lock they need. Join the worker, then let normal UE teardown
   destroy pipelines, layouts, caches and device in its existing order.

Lock order for the chosen hook: caller retains owner admission and the existing
cache guard; worker takes existing wrapper diagnostic locks but never takes
owner teardown locks or caller cache/map locks. The optional
`CarlaVulkanSerializeComputePipelineCreation` caller also holds
`ComputePipelineLock` across the call; worker callbacks must not reenter it.
An independent cache-exclusive operation can block while the caller waits, but
must not block the worker's completion path. These are review conditions, not a
claim that every validation/allocator configuration already satisfies them.

The one-worker queue is bounded. Full queue, recursive worker submission, unsafe
callbacks, and stopping state are declined before acceptance; no second helper
thread, detached task, or unbounded queued reference is a fallback.

## Failure Semantics

Keep bridge disposition (`Declined`, `Completed`, `Fatal`) separate from
`VkResult`. Pre-dispatch bridge failure is not a result returned by Vulkan.

| Event | Required outcome |
| --- | --- |
| Disabled, unsupported shape, queue full, or worker startup fails while owner admission remains valid | Decline before acceptance, retain the original call's owners, then execute the original same-thread path once; record the decline so it cannot be counted as a bridge run. |
| Device/manager admission is closed, generation changed, or device is poisoned | No new driver call on either thread. Route through the existing engine cancellation/fatal policy before using affected handles; an invented Vulkan success/error or unguarded same-thread fallback is forbidden. The exact engine error integration is an implementation gate. |
| Job snapshot allocation fails | Same pre-dispatch decline policy; do not manufacture a Vulkan result or success. |
| Accepted job returns | Propagate the exact real `VkResult` and actual output. Do not convert a nonzero success/status such as `VK_PIPELINE_COMPILE_REQUIRED_EXT` into `VK_SUCCESS`; retain the existing `Result != VK_SUCCESS` validity policy. |
| Non-success result | Publish no usable pipeline as success. Keep any driver-returned non-null handle under the existing owner/cleanup policy; never silently overwrite a real handle with null and leak it. |
| `VK_SUCCESS` with null handle | Invariant failure, not success acceptance; retain diagnostics and follow the engine fatal/error policy, never fabricate a handle. |
| Device loss reported anywhere in the experiment | Preserve it; stop new bridge jobs and use UE's existing device-loss handling. No second device, retry, or continued PASS classification. |
| Deadline before execution | Atomic cancellation must win against `Queued -> Running`; caller may fall back only while owner admission is valid and after queue removal and cancellation acknowledgement prove the worker cannot execute or retain a reference to that request. |
| Deadline after execution starts | Diagnostic deadline only: keep waiting and retaining owners. Vulkan creation has no bridge cancellation primitive. Do not detach, retry, return, or force-stop the thread. |
| Worker exception/invariant failure after dispatch | No fallback or guessed VkResult: result may be unknown. If worker exit can be proven, retain diagnostics and use the engine fatal/error path; otherwise retain owners and require process-level containment. |
| Driver crash or hang | Not an in-process recoverable worker error. A separate process supervisor may terminate the entire UE process; it must not free in-use objects or accept wrapper exit as UE success. |

An indefinite driver call means safe shutdown may also be indefinite. This is an
explicit limitation, not a promise of bounded recovery. Same-process worker
isolation does not contain driver SIGSEGV, device loss, or host GPU effects.

## Forbidden Shortcuts

- No process/IPC handle transfer and no reuse of the InterchangeWorker protocol.
- No new device, shader module, pipeline layout, private/null replacement cache,
  changed allocator, altered flags, stripped subgroup chain, or substituted
  entry point.
- No TLS descriptor patch, fake TCB/DTV, skipped driver write, fabricated pipeline
  or fabricated `VK_SUCCESS`.
- No shallow copying of pointer graphs; no timeout return while the worker can
  still read stack or job storage.
- No worker re-locking/releasing caller-owned guards, recursive enqueue,
  executor that requires the blocked RHI/task thread, forced thread termination,
  or detached thread.
- No claim that same-name Vulkan symbol export intercepts UE's loaded dispatch,
  that `r.pso.CreateOnRHIThread=1` covers every call, or that compute covers
  graphics/device-loss failures.
- No experiment completion, GDB/wrapper exit 0, synthetic fixture PASS, or
  successful pipeline creation presented as full CARLA/sensor acceptance.

## Static Tests And Acceptance Gates

`tests/test_carla_vulkan_bridge_design.py` reads source text only. Live-source
tests fail if `CARLA_UE_ROOT` is explicitly provided but missing/invalid; when no
checkout is available they skip with a stated reason. Mutation fixtures confirm
the checker rejects shortened module/cache/stack scopes, changed device/cache/
allocator arguments, lost subgroup initialization, and lost result handling.
They do not execute or implement a bridge, prove C++ memory ordering, or count a
skipped source test as source acceptance.

```sh
python3 -B -m unittest -v tests.test_carla_vulkan_bridge_design tests.test_carla_worker
CARLA_UE_ROOT=/home/my/workspace/autodrive/my-ad/third_party/unreal-engine \
  python3 -B -m unittest -v tests.test_carla_vulkan_bridge_design
```

Gates for any separately authorized implementation, in order:

1. **Source:** pin the actual build's engine hashes, recheck the narrow wrapper
   hook and both wrapper branches, keep shipping disabled, and review exact
   owner-admission/shutdown integration. Static lexical checks are assumptions
   guards, not a C++ proof.
2. **CPU ownership:** fake driver/executor tests of null and subgroup `pNext`,
   deep-copy/rebinding after a move, rejected specialization/unknown chains,
   same-device generation, retained module/cache/layout state, startup failure,
   queue saturation, and active-job teardown races. Fake handles are not real
   Vulkan objects or runtime evidence.
3. **CPU synchronization:** deterministic latch-controlled tests for
   publication/completion visibility, spurious wakes, cancellation versus
   running, once-only consumption, recursive callbacks, lock order, and joined
   teardown. Add ThreadSanitizer coverage of the portable queue where supported;
   source-token checks alone cannot satisfy this gate.
4. **Failure/rollback:** exact result/status propagation; no duplicate call or
   leaked result handle; device-loss propagation; unknown-result fatal policy;
   disabled path unchanged; declined work never counted as bridge success.
5. **Runtime authorization:** no runtime gate may be run under this static
   task. Before a later run, require explicit approval and a maintenance window
   or interruptible GPU because of the recorded host Xid; preserve driver,
   binary, environment and cache provenance.
6. **Runtime evidence:** separately approve a repeated disabled/enabled/disabled
   comparison with identical inputs and confirmed actual driver-thread identity,
   warm/cold caches and orderly shutdown. Require UE exit status, all creation
   results, no device loss/host fault, and independent CARLA RPC and sensor
   acceptance. Absence of the original SIGSEGV alone is insufficient.

## Unresolved Unknowns

- Which exact production binary matches the reviewed engine files, and whether
  the design should ever cover shipping builds.
- The correct UE owner-admission and worker-join points before layout-manager
  and device destruction; no such bridge lifetime mechanism was found or added.
- Cache creation flags and every host user in each target product configuration;
  `Shared` does not prove external synchronization.
- Allocator and validation/debug callback thread affinity, reentrancy, eventual
  destruction policy, and driver-side TLS interactions.
- Input graphs and flags in configurations beyond this compute construction
  path, and whether future extension nodes need output copy-back.
- Whether changing threads affects the observed DTV/TLS failure at all, who
  cleared the module slot, and the cause of the subsequent device loss.

## API Reference Boundary

Khronos primary references consulted for API assumptions (not this engine's
enabled feature set): `vkCreateComputePipelines`, Fundamentals / Object Lifetime,
Memory Allocation / Host Memory, and Pipelines / Multiple Pipeline Creation.
The first requires a cache from the supplied device and external synchronization
for externally synchronized caches; none supplies an asynchronous lifetime lease
or cancellation mechanism for this bridge. Revalidate against the actual build's
Vulkan headers before implementation.

```text
https://docs.vulkan.org/refpages/latest/refpages/source/vkCreateComputePipelines.html
https://docs.vulkan.org/spec/latest/chapters/fundamentals.html
https://docs.vulkan.org/spec/latest/chapters/memory.html
https://docs.vulkan.org/spec/latest/chapters/pipelines.html
```
