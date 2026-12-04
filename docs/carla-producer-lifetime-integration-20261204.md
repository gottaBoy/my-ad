# CARLA Producer Lifetime Integration Evidence

Date: 2026-12-04, America/New_York. Placement: this machine (local), the
user's DGX Spark workspace. Work item C, worker base `091b90d`; coordinator
plan read from main commit `91c73d9`.

**Coverage is PARTIAL. The bridge is NOT_IMPLEMENTED, default-off, and
profile/engine/runtime/GPU/product acceptance flags remain false.**
Registered PSO completion plus normal exit ordering supplies a useful existing
exclusion interval: the registered synchronous child and its immediate parent
result handling finish before normal owner deletion. It does not provide
admission before every C++ RHI/Device object access, close all producers, or
retain returned objects' owners indefinitely.

The [new JSON](../config/carla/producer-lifetime-evidence-20261204.json) contains
22 complete file identities, 83 exact range hashes, 15 concrete path records,
10 required completion/exit links and seven nonempty unknowns. Each path names
its entry, first owner access, parent completion, existing exit ordering and
remaining gap. The checker verifies that fixed receipt structure and bytes;
it does not infer the correctness of the prose or prove whole-program safety.

## Existing Guarantees

Paths below are relative to `Engine/Source/Runtime/`. `PSC` means
`RHI/Private/PipelineStateCache.cpp`; `VP` means
`VulkanRHI/Private/VulkanPipeline.cpp`. JSON receipt IDs name exact full paths
and inclusive ranges; they are not runtime observations.

| Actual producer/path | Access and completion timing | Existing exclusion and limit |
| --- | --- | --- |
| Normal synchronous: `GetAndOrCreateComputePipelineState` -> `InternalCreateComputePipelineState(false)` | PSC:3232-3259 assigns `CachedState->RHIPipeline` and handles failure before return; caller publishes the state at 3311. No parent event on this branch. | A serial game/render caller finishes before its own exit. There is no owner lease or automatic tracking of an unrelated concurrent synchronous caller. |
| Normal asynchronous: `TGraphTask<FCompilePipelineStateTask>::DoTask` -> `CompilePSO` | PSC:2942 synchronously assigns the RHI result, then checks failure and precache validity/bookkeeping at 2943-2963; only later signals the **Pipeline event** at 3099. Normal requests add that event as a dispatch prerequisite at 3305-3308/3315-3317. | `WaitForAllTasks` visits registered cache states and `WaitCompletion`. This orders registered calls before normal RHI deletion; it is not a scheduling close. |
| File-cache compute: `FShaderPipelineCacheTask::PrecompilePipelineBatch` -> `Precompile` -> `GetAndOrCreateComputePipelineState(..., true)` | `ShaderPipelineCache.cpp:1121-1137,1486-1510` can return a state pointer and record the batch before async create finishes. PSC deliberately omits its command-list prerequisite for file-cache requests. | The normal PSO cache event/drain, not file batch completion, is the driver-create completion link. Shader scheduling/IO shutdown is separate. |
| Precache task graph: `PrecacheComputePipelineState` -> `TryAddNewState` -> `OnNewPipelineStateCreated` | PSC:2018-2063 registers state/event before dispatch, releases the precache lock before launch at 2089, and 3971-3973 selects task graph. `PrecacheFinished` is followed by the later Pipeline event. | PSC:2114-2151 polls `IsComplete` while releasing the lock between iterations; `WaitForAllTasks` includes it. No permanent producer close is present. |
| Precache dedicated pool: `FPSOPrecacheAsyncTask` lambda -> `CompilePSO` | PSC:3979-3986 owns/starts the task; 629-638 invokes the lambda. `FAsyncTaskBase::DoWork` decrements only after `DoTaskWork` returns; `DoThreadedWork` then signals `DoneEvent`. `IsDone` synchronizes completion. | `FPipelineStateAsync::IsComplete` requires both the Pipeline event and pool task `IsDone`; `WaitCompletion` calls `EnsureCompletion`. Shutdown then destroys this actual PSO pool. |
| Precache synchronous: `OnNewPipelineStateCreated(false)` | PSC:3991-3993 assigns the RHI return then calls `PrecacheFinished`. `TryAddNewState` subsequently avoids dereferencing the possibly deleted new state. | No-event state registration does not represent an unrelated concurrent synchronous call for shutdown. Serial-caller ordering is the available premise. |
| Direct global `RHICreateComputePipelineState` | `DynamicRHI.h:1136-1140` reads raw `GDynamicRHI` and dispatches virtually before any proposed member Gate is readable. VP:3157 then accesses `Device->PipelineStateCache`. | A direct caller is not automatically in a PSO cache event. Concurrent delete exclusion is UNPROVED. |
| Direct `GetOrCreateComputePipeline` | Public at `VulkanPipeline.h:503`; raw getters at `VulkanDynamicRHI.h:265-268` and `VulkanDevice.h:483-486`. VP:3160-3207 accesses manager/map even on cache hits; ordinary creation publishes later, serialized creation retains write lock. | The selected compute files show the manager forwarding call. This bounded observation does not exclude other direct callers or provide pre-member object lifetime. |

The Pipeline event explicitly dispatched by `CompilePSO` is **not** the
`TGraphTask` parent event. `TaskGraphInterfaces.h:1200-1223` dispatches the latter
after `DoTask` and task destruction. Both follow synchronous compute result
handling; the manually signalled Pipeline event can precede task destruction.
For the dedicated pool, `AsyncWork.h:283-351,421-447,524-555` and the stored
precompile task provide the additional completion synchronization. An event
observed complete is not a claim that a future bridge thread has been joined.

`FQueuedThreadPool::Allocate` returns `FQueuedThreadPoolBase`
(`ThreadingBase.cpp:1392-1395`), whose `Destroy` abandons queued work, waits
threads to finish, then calls `KillThread`/`WaitForCompletion`
(:1255-1298,1119-1135). `FPSOPrecacheAsyncTask::TryAbandonTask` is false;
`FAsyncTaskBase::Abandon` executes nonabandonable work synchronously. Registered
PSOs are drained before their pool is destroyed. `ShutdownThreadPool`'s
`exchange(nullptr)` does not close future producers: `Get` can allocate again.
Destroying a pool under an unclosed producer therefore needs further proof.

## Actual Exit Chain

The new Launch/Core scope is independent of the old frozen SOURCE_AUDIT
contract. No old contract or receipt was broadened or resealed.

1. `FEngineLoop::Exit` sets `GIsRunning=0` (:5003-5012). Its local existing
   `PipelineStateCache::WaitForAllTasks` call at :5132 precedes `AppPreExit`.
   It then calls `ShutdownRenderingThread` (:5149),
   `FShaderPipelineCache::Shutdown` (:5152), global shader-map shutdown
   (:5156) and shader-code-library shutdown (:5159).
2. `StopRenderingThread` checks game-thread affinity, broadcasts the stop
   delegate before flushing, calls `FlushRenderingCommands`, deletes the RHI
   thread and waits the rendering thread
   (`RenderingThread.cpp:709-801`). `FRHIThread::~FRHIThread` queues its return
   task and calls `WaitForCompletion` (:243-252). These are the existing
   rendering/RHI thread completion calls, not joins for an independent worker.
3. `FShaderPipelineCache::~FShaderPipelineCache` waits
   `NextPrecompileCacheTask`, closes cache tasks and waits transferred
   shader read/fetch requests (`ShaderPipelineCache.cpp:1639-1679,1550-1572,
   594-619`). `NextPrecompileCacheTask` schedules the next cache on the game
   thread (:1681-1705); it is not each compute driver's completion.
4. Launch calls module shutdown callbacks at :5189 and destroys selected
   general/background pools at :5205-5222 before `RHIExit` (:5224);
   task-graph shutdown comes **after** RHIExit (:5226).
   Those module/plugin bodies and each possible general-pool implementation
   were not audited.
5. `RHIExit` (`DynamicRHI.cpp:423-450`) calls
   `PipelineStateCache::Shutdown`, immediate-list `FlushRHIThread`,
   `GDynamicRHI->Shutdown`, delete, and only then assigns null.
   PSO shutdown drains normal/precache states, clears caches, calls
   `FPipelineFileCacheManager::Shutdown`, and destroys the PSO pool
   (PSC:4256-4302). The file manager's implementation is not expanded here.
   Immediate flush waits its submission event and tracked outstanding tasks
   (`RHICommandList.cpp:1254-1274,1329-1351,1545-1571`).
6. `FVulkanDynamicRHI::Shutdown` optionally saves cache, prepares Device,
   releases render resources/samplers and flushes pending deletes, then
   destroys/deletes Device, destroys instance and unloads Vulkan
   (`VulkanRHI.cpp:603-678`). Device destruction deletes contexts before the
   pipeline manager, clears deferred deletion, deinitializes bindless state
   and destroys VkDevice (`VulkanDevice.cpp:1288-1411`).
   Manager destruction deletes layouts **before** acquiring cache exclusive
   guards (VP:1190-1227); a cache read guard is not an owner lease.

When `GIsThreadedRendering` is false, `StopRenderingThread` returns at :714-717.
Its delegate and flush/join tail do not run. Normal async PSO dispatch requires
a separate RHI thread, while precache separately uses
`FApp::ShouldUseThreadingForPerformance`; no-render-thread does not establish
that every producer is synchronous. `FlushRenderingCommands` has explicit
game-thread queue pumping when rendering is disabled (:1314-1356), but the
stop function's early-return branch does not invoke it.

`LatchRenderThreadConfiguration` calls the same stop function and then
`StartRenderingThread` (:803-833). A stop delegate is therefore neither a
permanent RHI retirement hook nor a guarantee that it runs in all exit modes.
The NullRHI branch of RHIExit only flushes lists/resources; it is not the Vulkan
Shutdown/delete branch.

## Missing Implementation Hooks

The [owner adapter implementation](carla-owner-adapter-implementation-20261204.md)
and base six-file proposal put Gate/Producer members before Device and capture
a Gate copy during Device construction. This preserves the shared control
state. It does not preserve either C++ containing object. Reading
`CarlaOwnerGate`, obtaining its key/producer, entering a virtual method, and
the destructor's initial `Device != VK_NULL_HANDLE` check already require a
live object. No independently copied control API can silently supply that
missing ownership relation.

The smallest credible next implementation needs these concrete boundaries:

1. A stable externally owned lifetime/publication barrier must be acquired
   **before** the global `RHICreateComputePipelineState` wrapper loads
   `GDynamicRHI` or invokes its vtable, and before any allowed raw Device/manager
   getter path. Physical RHI/Device deletion must obey the same barrier and
   wait for admitted callers, including their result consumption and scope
   cleanup. Cached raw pointers must be forbidden or explicitly brought under
   that policy. Reuse the canonical admission component where possible;
   merely copying its shared state does not pin a published C++ owner.
2. Close **new parent enrollment/scheduling** at `RHIExit` entry, before PSO
   shutdown/flush, using that stable external lifetime controller. Enroll
   `InternalCreateComputePipelineState` parents before task dispatch and
   precache parents before `OnNewPipelineStateCreated` launches graph/pool
   work; retain a permit through synchronous child return and caller checks.
   Direct synchronous entry needs equivalent enrollment. Accepted queued
   parents must execute with their retained authorization rather than obtain
   a new permit from a closed producer.
3. Preserve the distinction between closing producer enrollment and retiring
   owner access. Calling the current inner `Gate::retire` at RHIExit entry
   would deny `first_access` to queued parents that have not reached Vulkan,
   even though the PSO drain still waits them. Drain admitted parents first,
   then retire/drain the inner owner gate and actually join the future worker
   before deletion. Producer handles/control publication must not be
   recreatable after close; the existing single member producer is not an
   enumeration of all parent paths.
4. Route direct Destroy/destructor and initialization failure through the
   same external deletion exclusion and explicit construction/cleanup policy.
   `SelectDevice` can request exit with Device still null
   (`VulkanRHI.cpp:829-842`); `InitGPU` creates VkDevice before contexts and
   managers finish initialization (`VulkanDevice.cpp:1174-1264`).
   The destructor tests only VkDevice nonnull, whereas `Destroy` immediately
   dereferences `ImmediateContext`. These observations do not certify a
   partial-initialization destructor. Agent A owns lifecycle hook changes;
   this work changes none of them.

There is no narrowly correct one-line early-close change supported by these
receipts. This proposal requires explicit parent-token propagation and an
external owner deletion rule, not an unbounded registry of raw pointers.
Application/plugin producer and last-reference quiescence remain unproved.

`FComputePipelineState` and `FRHIComputePipelineState` retain shader refs;
`CreateComputePipelineFromShader` retains its local module ref. Neither retains
Device. Module destruction uses static raw Device to enqueue deletion;
shader/pipeline destruction also accesses Device. Returned RHI refs, borrowed
layouts, forced deferred deletion and Device generation/address reuse require
a separate tail-lifetime proof. The proposed outer create token covers module
scope cleanup, map publication and return construction, but ends before
`CompilePSO`'s caller-side checks; the existing registered parent drain supplies
that immediate tail's ordering only on the established normal exit path.

The [callback source map](carla-callback-wait-source-map-20261203.md) still has
unproved allocator/debug/log/ensure/stack sinks, lock retention and recursion.
No new receipt clears those unknowns or the target macro/build/runtime gates.

## Validation And Bounds

Created only this document, the new JSON, the fixed
`scripts/carla/check_producer_lifetime_evidence.py` and
`tests/test_carla_producer_lifetime_evidence.py`. Manual edits used
`apply_patch`; file/range SHA fields and the required link index were filled
mechanically from selected read-only bytes. No engine/source/build003 write,
old receipt change, engine compile/preprocess, native repro, binary/PCH/object
rehash, generated UE/CARLA, Vulkan/driver/GPU, Docker/Craft, network/install or
system mutation was performed.

The engine root is fixed to
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`.
The verifier CLI has no root/report/command/skip override and no subprocess.
It borrows `ReadOnlyInputs`, strict JSON/schema helpers from the existing
`check_bridge_source_audit.py`; those are trusted tooling, not runtime source
evidence. Reads pin bounded ordinary files without following any path-component
symlink, compare before/after file identities and rewalk all identities at the
end. The 83 ranges use exactly
`b"".join(data.splitlines(keepends=True)[start-1:end])`, without decoding or
newline conversion. Success checks bytes/structure and retains `PARTIAL`.

Every unique engine input, including selected search inputs without a relevant
hit (`VulkanCommands.cpp`), has its complete bytes/SHA in `source_files`.
Largest file: LaunchEngineLoop.cpp, 230,260 bytes; total unique bytes:
1,710,614. The selected source set is exactly the 22 paths in the verifier's
`RANGES`; all are below 2 MiB. Exact-path no-follow reads and bounded in-memory
symbol searches followed known RHI/VulkanRHI/RenderCore entry points, with
explicit Launch/Core followups. No engine-wide content scan was used.

Full engine-source reads, including duplicate whole-file reads:

| Pass | Purpose | Files read | Bytes |
| --- | --- | ---: | ---: |
| 1 | Exact selected entry/exit symbol locations | 10 | 995292 |
| 2 | PSO/shader-cache followup ranges | 2 | 232404 |
| 3 | Exit/render/Device followup ranges | 6 | 543639 |
| 4 | Parent/task completion followups | 5 | 395406 |
| 5 | Owner/ref/getter followups | 6 | 277323 |
| 6 | File-cache, pool, references and selected consumers | 11 | 1104304 |
| 7 | Constructor/pool/getter followups | 9 | 609414 |
| 8 | Mechanical receipt generation | 22 | 1710614 |
| 9 | Initial real-root verifier | 22 | 1710614 |
| 10 | Concrete pool allocation followup | 1 | 53245 |
| 11 | Additional pool allocation receipt | 1 | 53245 |
| 12 | Final real-root verifier | 22 | 1710614 |
| Total | 22 unique normal small source files | 117 | 9396114 |

The total is below the 32 MiB limit. Identity-only final rechecks read metadata,
not source bytes. Tests below use temporary inert files and do not read engine
source. Git revision is unchecked context, not a binary/source identity claim.

Actually executed:

```text
python3 -I -B -S scripts/carla/check_producer_lifetime_evidence.py
  Initial: PASS, 22 files / 1710614 bytes / 82 ranges / 15 paths / 10 links.
  Final: PASS, 22 files / 1710614 bytes / 83 ranges / 15 paths / 10 links.
  Both: PRODUCER_LIFETIME_EVIDENCE_VERIFIED, coverage PARTIAL,
        bridge NOT_IMPLEMENTED, all runtime/profile/product flags false.
python3 -B -m unittest -v tests.test_carla_producer_lifetime_evidence
  20 tests PASS, 0 skipped (initial focused run).
python3 -B -m unittest -v tests.test_carla_producer_lifetime_evidence tests.test_carla_bridge_source_audit
  60 tests PASS (20 new focused + 40 existing helper/schema tests), 0 skipped.
git diff --cached --check
  PASS, exit 0.
```

Focused negatives reject promoted coverage/status/flags, removed required
parent/exit links, omitted unknowns/receipts, changed source/hash/ranges,
resealed too-short sources, traversal/symlink/special-file inputs, oversized
inputs and final identity drift. Existing helper fixture tests also exercise
read-time replacement and mutation. They establish receipt-checker behavior
with synthetic text, not engine lifetime or concurrency correctness.

## Independent Review And Main Integration

Reviewer `ctx_7775ea27b22c`, receipt `msg_af9d74238410`, found no concrete
implementation or semantic blocker. It independently corroborated the key
registered result/event, graph/pool completion and Launch/render/shader/RHI
exit ordering, and the pre-member-Gate lifetime limitation. It ran the twenty
focused fixture tests with zero skips and one real-root verifier; all passed.
Its bounded semantic source reads totaled 3285351 B across the selected
twenty-two unique files, including repeats. The minor timezone label was
corrected to the coordinator workspace's America/New_York.

The coordinator integrated the four-file delivery as `1a86e26`, added
`make carla-producer-lifetime-check` and `make test-carla-producer-lifetime`,
and included the test module in `make test-carla-compat`. Main actually ran:

```text
make carla-producer-lifetime-check
  PRODUCER_LIFETIME_EVIDENCE_VERIFIED, PARTIAL
  22 files / 1710614 B / 83 ranges / 15 paths / 10 links
make test-carla-producer-lifetime
  20 unittest methods PASS in 0.289s, 0 skipped
```

The previous 349-test full compatibility run is historical; it was not rerun
as part of this C-only integration. All runtime/profile flags remain false,
and no engine sources or used build003 artifacts were changed. The
[Chinese learning record](carla-producer-lifetime-learning-20261204.md)
explains why retaining Gate state is not retaining the containing C++ owner.

After the subsequent lifecycle integration `8337eae`, main executed the
expanded full compatibility target: 374 methods passed in 31.244 s, zero
skips, including these twenty evidence tests. This later combined checkpoint
does not change the C-only run history or its PARTIAL coverage.
