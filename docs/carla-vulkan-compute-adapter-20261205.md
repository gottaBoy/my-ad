# CARLA Vulkan Compute Input Adapter

Work item V, run `run_078db6d5540a`, dispatch `ctx_218dc7949294`.
Recorded December 4, 2026, America/New_York; the filename follows the
coordinator's December 5 plan naming. Placement is this machine (local), the
user's DGX Spark workspace. Base: `faea6b4`.

The new header implements a CPU input/backend adapter using the existing local
Vulkan declarations and the actual W canonical service. The fixed fixture runs
real host threads with typed fake wrapper functions. It does not call a driver.
Engine integration, profile enablement, runtime/GPU/CARLA acceptance and fault
reproduction remain false. Full UE is UNBUILT; sanitizer is NOT_RUN.

## Owned Files

| File | Purpose |
| --- | --- |
| `scripts/carla/carla_vulkan_compute_adapter.h` | Move-only bounded snapshot, exact typed wrapper invocation and classification |
| `tests/carla_vulkan_compute_adapter_fixture.cpp` | Fixed CPU scenarios using the same adapter and W service |
| `tests/test_carla_vulkan_compute_adapter.py` | Bounded host compile/run, local declaration identities, dependency and negative checks |
| This document | Contracts, actual evidence and remaining integration conditions |

There is no second queue, owner implementation, copied W header, loader or
specialization parser. No W-owned file, original owner proposal, callback file,
Makefile, coordinator document or old receipt was edited.

## Parameters And Graph

`Snapshot::capture(device, cache, info, allocator, wrapper)` accepts the original
real `VkDevice`, `VkPipelineCache`, `VkComputePipelineCreateInfo` and a function
pointer with this signature:

```cpp
VkResult (*)(VkDevice, VkPipelineCache,
             const VkComputePipelineCreateInfo&, VkPipeline*);
```

This matches `CarlaPipelineHistory::CreateComputePipeline`, including its
complete locks, diagnostics and already selected dispatch path. The adapter
does not resolve or invoke a raw loader function. A supplied wrapper and its
callbacks must not throw across the adapter's `noexcept` backend.

Every scalar is preserved, including both sTypes, root/stage flags, compute
stage, module, layout, base index, device, original null or non-null cache and
exact function pointer. No handle is converted to an integer. The initial
profile requires the expected root and stage sTypes, compute stage, null root
pNext, no specialization, no derivative bit, null base handle and null
allocator. A nonzero unused base index is retained. Non-null allocator declines
to the original caller path; callbacks are neither copied nor replaced.

The name owns at most 24 bytes including NUL. Stage pNext is null or exactly one
real `VkPipelineShaderStageRequiredSubgroupSizeCreateInfo` with the recognized
sType and null tail. Its requiredSubgroupSize is preserved. All owned pointers
are rebound on construction, every move and move assignment; moved-from
requests are invalid and cannot retain pointers into the destination.

Capture inspects only an unknown stage node's sType, then declines. A recognized
node with any non-null tail declines without following that tail. Root pNext
is rejected without dereference. There is no generic traversal, cycle walker
or arbitrary extension copy. Every unsupported capture returns empty before
publication and leaves the original graph untouched.

The caller must supply readable, correctly typed, stable storage until capture
finishes. A host pointer cannot establish readability, alignment, object
lifetime or freedom from concurrent mutation. The copied entry/node do not
retain the device, module, layout, cache or wrapper implementation. Existing
module references, cache guards and outer owner admission remain with the
caller through consumption, result publication and local cleanup.

## Canonical W Contract

The adapter includes `carla_compute_worker.h` directly and aliases:

```cpp
using Service = carla_compute::Service<Snapshot, Backend, Classifier>;
```

The tested header was read from W's actual author tree:
`/home/my/orca/workspaces/my-ad/carla-compute-worker/scripts/carla`.
At this validation it was uncommitted and not independently reviewed:

| Header | Bytes | SHA256 |
| --- | ---: | --- |
| `carla_compute_worker.h` | 19107 | `4e59542ad50f1b40548d0f5419c3eea5befadb3388c4fbe0aa93fbd143c6be14` |
| `carla_owner_admission.h` | 19128 | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |

The owner bytes match this V tree. Tests pin both W input identities across
each compilation, verify their presence in compiler dependencies and fail if
W is absent. No test-local service shim was used. These results apply to those
mutable W bytes; a later W change requires dependent validation.
The first passing run used the earlier 18,615-byte W header
`795f50cc7e3aa2bf122429441ea6076c8ec83467f71a48083bfaddccc9e7b3bf`;
W updated it between runs. The table identifies the final passing run.

Required caller order:

1. Enter the canonical owner token and successfully call `first_access()`
   before raw owner access.
2. Construct `Service::Permit(service, token)` before capture. Retain the
   original token in the caller; do not move or edit it while handed off.
3. Capture, then submit the moved snapshot. An accepted ticket must be
   consumed, even after a queued cancellation wins.
4. Publish/handle the actual result, complete caller cleanup, and call
   `permit.finish()`. Destroy the permit before the original token.
5. Close/drain external parents before `shutdown_and_retire(gate)`. Join and
   permit drain precede owner retirement and all three cleanup stages.

The actual W `submit(Permit&, Snapshot)` takes by value, unlike the preliminary
`Snapshot&&` description. A declined submission can consume the moved
snapshot. Use `fallback_with(permit, original_noexcept_callable)` on a safe
preaccept decline while the original graph remains alive. A capture decline
uses the same path without manufacturing a supported snapshot. A retained
supported snapshot can use `fallback(permit, snapshot)`.

`cancel_queued()` only authorizes fallback after `consume()` reports Cancelled.
Invalid, stale, poisoned and closed owner admissions cannot reach original
fallback. Poison after first access is checked again at the canonical backend
commit. A queued request that loses to poison has no API result and no retry.
Admission already granted before Closing still follows the existing owner
contract; it does not permit access after physical owner deletion.

## Exact Results And Cleanup

`ExactResult` holds the real `VkResult` and `VkPipeline`. Backend initializes a
local output slot to `VK_NULL_HANDLE`, passes its address to the captured typed
wrapper, and returns both values exactly. Error plus non-null output remains
non-null. `VK_PIPELINE_COMPILE_REQUIRED` remains `1000297000`; it never becomes
success. `VK_ERROR_DEVICE_LOST` is the real `-4` and classifies Poison.
`VK_SUCCESS` with null output classifies Fatal. Other returned errors retain
their actual status and handle, including `VK_ERROR_INCOMPATIBLE_DRIVER=-9`.

An empty `BackendReply<ExactResult>::value` carries absence of an actual API
result, not a guessed `VkResult`. The defensive moved-from request path invokes
no wrapper and returns empty; W reports Unknown and poisons future work.
A valid synchronous wrapper return always has an exact result. This does not
detect or recover a crash, hang, thrown exception or unknown driver invocation,
and it provides no retry.

The adapter never destroys, zeros after return, publishes or otherwise takes
ownership of a returned pipeline. Existing caller cleanup retains every
non-null handle, including one returned with an error. The CPU fixture records
that caller responsibility with a ledger; it never invokes vkDestroyPipeline.

## Local Declaration Identity

Fixed read-only root:
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine/Engine/Source/ThirdParty/Vulkan/Include`.
`vulkan_core.h` reports `VK_HEADER_VERSION=290` (Vulkan 1.3.290).
`VK_NO_PROTOTYPES` is defined before inclusion. Compiler dependency output
confirms exactly these 11 local declarations, totaling 1,088,432 bytes:

| Relative Header | Bytes | SHA256 |
| --- | ---: | --- |
| `vulkan/vulkan_core.h` | 1007428 | `24b258dbfc5f177206fbffcf35f3a87cf756ee6f883167b92ecaeab16a5aa005` |
| `vulkan/vk_platform.h` | 2828 | `c4cabbcf699c90cde344095ae54da9435d117951aad114ba3a540c5997d7906f` |
| `vk_video/vulkan_video_codec_h264std.h` | 13853 | `072ee6eac80e73d93bb4bfe0059f99e581fc8b55b1437236185bb4ff377914b1` |
| `vk_video/vulkan_video_codec_h264std_encode.h` | 6878 | `052a6e357be8d88bf4be0db1b3da5a9cc1a6011cf4b3533759ff588e1e26f9f1` |
| `vk_video/vulkan_video_codec_h265std.h` | 23416 | `0cbdfd6c45ee8ca902e9c961cd7e49a4d601d443ea0ef2a60a8496b127ed397c` |
| `vk_video/vulkan_video_codec_h265std_encode.h` | 7462 | `7239f9f4e811546639111e562a8be1ec73ad5bef1c23d5fad80889f35e125e9c` |
| `vk_video/vulkan_video_codec_h264std_decode.h` | 2722 | `e1708b3996a740eeedb79f51d0f0e379f9bcae13566538375acaf73301023b58` |
| `vk_video/vulkan_video_codec_h265std_decode.h` | 2428 | `800946aa19d83d305d504e2e4141bc938f989e0cf8872cef97480238eefef1ea` |
| `vk_video/vulkan_video_codec_av1std.h` | 16507 | `f3ab53dbfdeb36a349f674656d50bd507f2e4b3c883343da74aace0df4f02a02` |
| `vk_video/vulkan_video_codec_av1std_decode.h` | 4250 | `96f923dc01cd3e266c081d88fa020525a20d63ffe4ce09a4c807a04ef3aaf97e` |
| `vk_video/vulkan_video_codecs_common.h` | 660 | `78cf3c99d3d57afa7ab1782ec6018b4bcdbe273f2843d76e3375282db875b71e` |

The transitive video declarations are parsed because the real core header
includes them, not because the adapter supports video. Tests check fixed
identities and the dependency closure; missing local headers fail without
using system Vulkan declarations, downloading or installing anything.

## Validation

The initial build failed on GCC's `-Werror=self-move` in the fixture. A helper
now exercises self-assignment through two references without disabling the
warning. The next complete run passed all 14 unittest methods, zero skips,
in 3.025 seconds. A final run includes an additional overlength terminated
entry and mutation of the original subgroup's type/tail: all 14 methods passed,
zero skips, in 3.067 seconds against the final W identity above. There were
five host compiler invocations total: one failed attempt, then two executable
builds (ordinary and forced failure) in each complete passing run.

```text
CARLA_COMPUTE_WORKER_INCLUDE=/home/my/orca/workspaces/my-ad/carla-compute-worker/scripts/carla \
  python3 -B -m unittest -v tests.test_carla_vulkan_compute_adapter
```

The suite has nine fixed scenario executions: snapshot/moves; 16 unsupported
shapes; two exact dispatch/cache cases; six exact result/classification cases;
two synchronous fallback cases; admission rejection; queued poison;
acknowledged queued cancellation/fallback; and unknown-result containment.
They use CV/events, not sleeps or random scheduling. Guard pages demonstrate
that capture reads neither an unknown node's unavailable tail nor byte 25 of
an unterminated 24-byte name. All pipeline handles are addresses of explicit
test-local typed fake sentinels. No driver receives them.

Additional methods check four invalid CLI invocations, the NDEBUG forced
failure, fixed header identity/absence, `readelf -d` dynamic dependencies and
`nm -u` unresolved symbols. There are no Vulkan/CUDA/NVIDIA/UE/CARLA library
dependencies and no dlopen/dlsym/dlmopen or Vulkan dispatch resolver.

Existing GCC 13.3.0 compiles C++17 with `-O2 -g -DNDEBUG -Wall -Wextra -Werror
-pthread -fno-exceptions -fno-rtti -fno-elide-constructors`. Compile and run
subprocesses reuse the existing `native_command` bounds: at most two affinity
CPUs, 1 GiB AS, core 0; compile wall/CPU/file 45s/35s/64MiB, run
10s/5s/4MiB. Tighter inherited limits remain. No sanitizer attempt or AS
relaxation occurred.

Only the fixed 11 engine declaration files were opened. Each is below the
4 MiB per-file ceiling; the largest is 1,007,428 bytes. Direct selected reads,
identity passes and host compile declaration reads remain conservatively
below 24 MiB cumulative, within the 24-file/32-MiB source allowance.
No UE runtime source translation unit, whole-tree scan, binary/PCH/object
rehash, generated UE/CARLA, ORIGINAL/prepared/build003 write or reseal,
engine preprocessing/build, loader/device/GPU access, Docker, Craft, network,
installation or system change occurred.

## Engine Proposal Still Open

No new UE patch or check-only helper is delivered. Actual UE wrapper invocation
and service context integration are NOT_RUN, rather than represented by a
placeholder patch. The CPU adapter calls complete typed injected wrappers.

The existing owner proposal commits the token immediately before the original
wrapper call and marks backend return immediately after it. W requires its
uncommitted access-phase token in a caller-retained Permit constructed before
capture. A correct proposal must reconcile that boundary and propagate the
Permit without a second commit, keep it through caller publication/cleanup,
establish per-owner service construction/shutdown and select a wrapper-entry
bypass from that service's actual thread identity. This adapter does not
silently alter the owner or W APIs to approximate those requirements.

The intended hook remains at the original NONSHIPPING wrapper entry before
GraphicsCreateLock. The worker must execute the complete original wrapper body
once; a caller boolean or arbitrary raw loader function is insufficient.
Any future new patch must compose explicitly after the unchanged owner
proposal, preserve disabled token sequences and retain the unconditional
enabled `#error`. Shipping coverage is absent.

External parent admission, physical C++ owner lifetime, return-tail resource
lifetime, callback/log/allocator sinks and caller-held lock ordering remain
unproved. Effective includes/macros, independent engine input/action/output
identity and a separately authorized full build remain gates. CPU PASS does
not enable the bridge or close GPU A/B/A and CARLA RPC/tick/sensor/exit
acceptance.

## Dependent Verification Against Committed W

Follow-up dispatch `ctx_965784a09751`, task `task_9723df7feff7`, reran V
commit `09a2353a4e5523a21449632b05fa6d7d39e326be` against committed W
`ac02d5b10a2026e81a59102a92be8a36b8f53fe9`. The earlier mutable-input
execution dates, identities and results above remain historical records.
Only this report is changed by the follow-up; adapter and test source bytes
are unchanged. W was neither copied nor merged/cherry-picked into V.

Before and after the run, W HEAD was the exact commit above and its worktree
was clean. The working headers had the following identical sizes and SHA256
values on both checks. Reads of the corresponding committed Git blobs
(`git show` through `sha256sum`, with `git cat-file -s`) independently matched:

| Header | Bytes | SHA256 |
| --- | ---: | --- |
| W `carla_compute_worker.h` | 19206 | `827dac549912173a75e100d88393bbe8eaa6834bd81d64a80b61d316ec0a065b` |
| W and V `carla_owner_admission.h` | 19128 | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |

Exact command, executed once for this follow-up:

```text
CARLA_COMPUTE_WORKER_INCLUDE=/home/my/orca/workspaces/my-ad/carla-compute-worker/scripts/carla python3 -B -m unittest -v tests.test_carla_vulkan_compute_adapter
  Ran 14 tests in 2.969s
  OK
  skipped: 0
```

This complete run built the ordinary and forced-failure host fixtures. All
nine fixed scenario methods and all five additional methods passed, including
the expected forced failure and CLI refusals, actual W submit/fallback/cancel/
poison paths, exact Vulkan results and handle cleanup ledger, and readelf/nm
dependency checks. The fixture uses the canonical W header directly, with
header stability checked across both compilations. No replacement service,
queue, source edit or failure correction was needed.

The same fixed eleven local Vulkan declarations (1,088,432 bytes) matched all
identities in the table above, and both compiler dependency files confirmed
the same closure with no additional engine header. A separate post-run call
to `verify_vulkan_headers()` returned
`LOCAL_VULKAN_HEADERS_VERIFIED 11 1088432`. The existing native subprocess
bounds and flags were unchanged: at most two affinity CPUs, 1 GiB AS, core 0,
C++17/NDEBUG/no exceptions/no RTTI, compile 45s wall / 35s CPU / 64MiB file,
run 10s wall / 5s CPU / 4MiB file, preserving tighter inherited limits.
Sanitizer remains NOT_RUN. The 396-method compatibility suite was not repeated.

The coordinator reported independent V review
`ctx_16fb35561dcc` / `msg_0ebccd5b80c0` found no concrete correctness issue.
That reviewer ran ten selected methods with zero skips against the same
19,206-byte W header identity before this dependent rerun and required
validation against its final committed dependency. The complete 14-method
run above supplies that bounded CPU dependency evidence. W independent
review is still pending in this record; no W review result is inferred.

UE wrapper/context/construction/shutdown reconciliation remains
DEFERRED/NOT_RUN. A still commits Token before wrapper entry, while W needs
the caller-retained Permit before capture and owns backend commit/return;
future integration must propagate that Permit and implement a true service
thread identity bypass plus construction/shutdown. Safe by-value submit
decline continues to use `fallback_with` with retained original inputs.
The default-off unconditional enabled compile stop is unchanged, and all
engine/profile/runtime/GPU/product acceptance flags remain false. There was
no engine build, loader/driver/device/GPU call, container/network/system
change, original/prepared write, main merge or push.

## Main Integration Checkpoint

W's P2/P3 legacy facade and test-policy corrections passed independent
re-review `ctx_ab7b2e7c3168`; its Service/core and owner headers remain exactly
the dependency bytes recorded above. Main integrated W as `550c64d`/`4be3528`
and this adapter/report as `7bab766`/`8ae3a7c`.

The full main compatibility target explicitly unsets
`CARLA_COMPUTE_WORKER_INCLUDE`, so these fourteen adapter tests compile main's
canonical W/owner rather than a mutable author worktree. It passed 421
methods in 56.951 s after W/V, then 432 in 61.712 s after reviewed G, with
zero skips in both runs. The fourteen V methods are included, not added
again to those totals.

`make test-carla-vulkan-adapter` provides the focused target; its command
wiring was inspected with `make -n`, not counted as another execution. See the
[learning guide](carla-worker-vulkan-learning-20261205.md). Actual UE wrapper,
context, construction and shutdown wiring remains the next H implementation;
all engine/profile/GPU/runtime boundaries above remain unchanged.

H later introduced only the W read-only thread-identity accessor, changing W
to 19284 B / SHA256
`e3f95ac8f2bb29206548935af32382171ed0835009104233be2ff4c324e5a619`.
The adapter implementation is unchanged. Main `1cf41a5`/`866f4c4` actually
reran all fourteen V methods as part of 447 passing methods, zero skips.
This supersedes the dependency identity for that later checkpoint without
rewriting the earlier exact-byte runs. H's real UE hooks remain unapplied
and full engine compilation/runtime acceptance remains open.
