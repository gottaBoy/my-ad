# Debug Callback Shared State Correction

Original execution: 2026-12-04, America/New_York (workspace record context).
The original report and sink receipt incorrectly named America/Los_Angeles;
that metadata is corrected without changing the original execution date.
Cleanup record: 2026-12-05, Asia/Tokyo (coordinator's current user context).
Placement: this machine (local), the
user-named local DGX Spark workspace. Work item B only; worker base `091b90d`,
with the coordinator's subsequently committed plan `91c73d9` read from the main
checkout. No owner/lifecycle, six-file owner proposal, Makefile, old receipts,
frozen model/contract, ORIGINAL/prepared engine or build003 changes.

**Concrete proposed state correction; UNAPPLIED / UNBUILT / default off and
non-enablable. The real bridge is NOT_IMPLEMENTED.** `profile_enabled`,
`engine_integration`, `gpu_runtime_tested`, `carla_runtime_accepted` and
`fault_reproduced` are all false. TSAN actual status: **NOT_RUN**, no TSAN
compile/run attempted and no sanitizer limits relaxed. Host tests do not
certify the whole callback, its sinks, or a UE build.

## Deliverables

All eight files are new:

| File | Purpose |
| --- | --- |
| `scripts/carla/carla_vulkan_debug_callback_state.h` | The single canonical bounded state implementation; no UE types, allocator, mutex, engine container, sink, queue or worker. |
| `scripts/carla/patches/ue-vulkan-debug-callback-state.patch` | Optional, independent `CARLA_VULKAN_DEBUG_CALLBACK_STATE=0` proposal against the real one-file callback/setup source. |
| `scripts/carla/check_callback_state_patch.py` | Fixed ORIGINAL root/identity, read-only applicability, temporary selected-file application, disabled token equivalence and enabled hook checks. No arbitrary root, command or patch CLI. |
| `tests/carla_callback_state_fixture.cpp` | Always-on host assertions; canonical state tests and exact extracted patched callback with limited shims. |
| `tests/test_carla_callback_state_native.py` | Resource-bounded host GCC builds/runs, concurrency/reentry/output assertions and four implementation mutations. |
| `tests/test_carla_callback_state_patch.py` | Applicability, disabled equivalence, ten hook mutations and bounded CLI rejection. |
| This document | Integration behavior, actual sink mapping, evidence and unresolved conditions. |
| `config/carla/bridge-callback-state-sinks-20261204.json` | New fixed selected-source receipt: 24 files, bytes/full SHA256 and relevant inclusive line ranges, separate from the old frozen audit. |

The source root is
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`, observed HEAD
`5502950e1644fc3863fbd7274150d36c7ff3523c`.
`Engine/Source/Runtime/VulkanRHI/Private/VulkanDebug.cpp` is **169810 bytes**,
SHA256 `e3f74ff5c5d132e396b7ec822bea0482fe0bf00b8b657e9373c2fe0a378fd254`.
Its selected Git status was clean. HEAD alone does not identify the target
binary or certify the other locally modified UE source.

## State Decisions

The original `DebugUtilsCallback:158-174` has a mutable function-static
`TStaticArray<TSet<uint32>, Count>` with unprotected `Contains` and later
`Add`. Its diagnostic `:184-196` has a plain static `FString` and resolved
flag. Concurrent callbacks can race; a reentrant sink runs before the
original `Add`. `MsgBucket` can remain `Count` when no known type bit is
present (`:64-110`), allowing an out-of-bounds lookup.

The proposed enabled branch calls the same header tested on the host:

- Each of five buckets has 256 atomic 64-bit slots. A key packs an occupied
  bit plus the original 32-bit CRC, preserving CRC-based identity including
  zero and `UINT32_MAX`. Strong compare/exchange claims a code **before**
  any original log/debug sink. Stable, non-evicted entries and linear probing
  make competing equal-code claims converge on one winner. This is a claim
  guarantee, not a promise that the winning sink eventually emits/returns.
- One decision uses at most 256 probes, no retry-until-unlocked loop, allocation,
  external function or held lock. Compile-time checks require the actual
  atomic types to be always lock-free. Unsupported targets fail to compile.
  Saturation prints all unrecorded codes, including their repeats; recorded
  codes stay filtered. No eviction or false suppression on capacity overflow.
- A false unique-filter snapshot prints without modifying history. Re-enabling
  retains prior recorded history. The original per-bucket CRC meaning and
  early message exclusions remain; unknown buckets now always print without
  recording or indexing the table. Known bits mixed with unsupported bits
  keep the original bucket selection and `ensure` expressions.
- Setup parses the original `CarlaVulkanValidationStackTrace=` option into a
  **local** `FString`, converts to ANSI, then publishes an owned byte copy
  before assigning/invoking the messenger create. No state reservation exists
  during `FCommandLine`, `FParse`, conversion, allocation or associated reentry.
  Publication itself is one atomic reservation, bounded primitive copy and
  release-store. Readers acquire `Ready` before touching the immutable bytes.
- Pattern storage holds at most 1023 ANSI bytes plus NUL. Overlength publishes
  `TooLong`, keeps validation/debug output active and explicitly logs that
  the optional stack pattern is unavailable. There is no silent truncation.
  Empty means no stack option. The first publisher wins permanently; later
  setup cannot mutate the published bytes.
- Unresolved/publishing/overflow readers immediately return no pattern. They
  never wait, parse or enter a C++ function-static initializer. A reentrant
  callback during externally performed parsing can decide and return; no
  initializing thread must finish before it can proceed. Namespace state has
  a C++17 `constexpr` constructor; the host test also declares a constexpr
  instance and checks the helper ELF lacks `__cxa_guard_*`.

Necessary behavior changes are explicit: bounded dedup history, fail-open
unknown/saturated codes, claim-before-output suppression of recursive same-code
ordinary output, and earlier immutable bounded diagnostic option capture.
Matching stack diagnostics still run for **every** matching delivered callback,
including a unique-filter duplicate. Repeated/overlapping setup or command-line
mutation is not certified: a `Busy` publication can leave an early callback
without its optional stack until the other publisher completes; a later setup
uses the first published option. Stable command-line configuration and setup
serialization need build/integration evidence. No new lock fixes the CVar
implementation or those external lifetimes.

The patch retains the original sink format strings, original exclusions,
severity/type checks and `VK_FALSE` return. It does not silence validation,
change supplied allocators, dispatch, message registration flags or callbacks,
or add any cache/owner/bridge synchronization. Macro selection with value zero
has an equivalent complete source token sequence. Value one hits an explicit
unconditional `#error` naming callback sink, build/include and owner
prerequisites. The canonical header include path/hookup is **UNBUILT**.
Removing that error is not an accepted enabling procedure.

## Observed Sink Paths

Paths below are relative to `Engine/Source/Runtime/`; receipt IDs identify the
full paths/hashes/ranges in the new JSON. These are observed source branches,
with runtime configuration and registrations conditional. No engine-wide scan
or target preprocessing was done.

| Actual source path | Serialization, waits and scope |
| --- | --- |
| `VulkanRHI/Private/VulkanDebug.cpp:24-39,112-116,170-196` (`debug`) | Report macro can call low-level output and `UE_LOG(Warning)`; callback also has `ensure` and optional stack dump. No callback-local synchronization covers those sinks. |
| `Core/Public/Logging/LogMacros.h:239-300` -> `Core/Private/Logging/StructuredLog.cpp:975-1092` (`log-macros-h`, `structured`) | Active `UE_LOG` branch invokes `BasicLog`. Message-spec/trace work and optional structured-record construction precede serialization. `GConvertBasicLogToLogRecord` selects `SerializeRecord`; otherwise `FMsg::LogV`. Effective macros/trace implementation are UNKNOWN. |
| `Core/Private/Logging/LogMacros.cpp:53-105` (`log-macros-cpp`) | `LogV` formats a growable builder, selects `GWarn` for Warning/Error/Display/SetColor and otherwise `GLog`, then invokes virtual `Serialize` in `AutoRTFM::Open`. Structured branch similarly chooses `GWarn`/`GLog`. This is a real forwarding path; actual `GWarn` subtype remains UNKNOWN. |
| `Core/Private/HAL/FeedbackContextAnsi.cpp:7-78`; `Core/Private/Misc/FeedbackContext.cpp:24-85,137-159`; `Core/Public/Misc/FeedbackContext.h:225-249` | If installed, ANSI feedback can synchronously `printf`/`fflush(stdout)`, forward through the base and `AuxOut`. Base may record commandlet history under `WarningsAndErrorsCritical`, call `GLogConsole`, and use `GLog->IsRedirectingTo` then `Serialize`/`SerializeRecord`. ANSI `IsUsingLocalPrint` itself has function-static command-line initialization. Reentry during that initialization is not certified. |
| `Core/Private/Misc/OutputDeviceRedirector.cpp:194-255,612-715` (`redirector`) | `BroadcastTo` invokes virtual sinks. Serialize/SerializeRecord retain `FOutputDevicesReadScopeLock` while invoking unbuffered sinks **on the calling thread**. On contention the read scope cancels its counter and takes an actual `FReadScopeLock(OutputDevicesLock)` waiting for a writer. Buffering does not cover unbuffered sinks or formatting/allocation. |
| Same `:268-366,369-406,426-497,612-715` | Add/remove hold the write scope: actual `WriteLock`, set writer bit, then `Sleep(0)` until read counters clear. Primary scope also takes `WriteLock`. Primary-thread logging flushes/invokes buffered sinks under primary scope; non-primary logging queues buffered data and notifies the primary thread, while keeping the read scope through that decision/allocation. This maps engine logging behavior, not a new bridge queue. |
| Same `:551-570,733-742,413-422` | `GLog->Flush()` takes primary scope and invokes registered sink `Flush` under it. Separate `FlushThreadedLogs` can wait on `ThreadIdleEvent` under `ThreadLock` Read; `TryStopThread` holds ThreadLock Write across `Thread.Join`. The callback stack/ensure chain directly reaches `Flush`, **not an observed direct call to `FlushThreadedLogs` or Join**. Further sink/delegate chains are UNKNOWN. |
| `Core/Private/Misc/OutputDeviceFile.cpp:535-580` -> `Core/Private/Misc/OutputDeviceHelper.cpp:108-139` -> file output `:205-274,138-157` | **If registered and reached**, file `Serialize` formats through the helper's `FArchive::Serialize` to its `FAsyncWriter`. `BufferPosCritical` is held across buffer-capacity `FlushBuffer`; that function can synchronously serialize or spin/yield with `SleepNoStats(0)` until `SerializeRequestCounter==0`. Forced flush and `FOutputDeviceFile::Flush:406-413` reach the same wait. Writer-side `RunCritical`/archive I/O appear at `:73-157,280-299`. Actual file-sink registration, archive and filesystem waits remain UNKNOWN. |
| `Core/Public/Misc/AssertionMacros.h:407-428` -> `Core/Private/Misc/AssertionMacros.cpp:766-815,699-716,395-578` | Eligible `ensure` call-site atomic flag enters `CheckVerifyImpl` then formatting. `AssertionMacros_Private::FormatMutex` stays locked **across** `FDebug::EnsureFailed`, including thread-local `EnsureHandler`, static-failure reporting, logging, stackwalk, `GLog->Flush`, delegates and optional platform report. `FormatMutex` is a nonrecursive `FWordMutex`; different-call-site reentrant ensure is therefore an unresolved self-wait condition, not solved by the leaf state. |
| `Core/Private/Async/WordMutex.cpp:22-79`; `Core/Public/Async/WordMutex.h:14-45` | Observed real contention path spins/yields up to its spin limit then enqueues a stack node and calls `Self.Event.Wait()`. The mutex explicitly does not support recursion. The platform manual-reset-event implementation was not expanded. |
| `Core/Private/Misc/AssertionMacros.cpp:154-251,571-576` | `FErrorHistWriter` holds `FailDebugMutex` across `StaticFailDebugV`'s low-level output and error-history updates (and `GError` work within that scope). Optional `PLATFORM_USE_REPORT_ENSURE` separately holds it around `ReportEnsure`. The source's per-ensure previous-error state is reached under FormatMutex in the mapped macro path; arbitrary external entry to public `EnsureFailed` is not certified. |
| Same `:732-763,280-358` -> `Core/Private/Unix/UnixPlatformStackWalk.cpp:718-759,790-810`; generic stack `:177-228` | Diagnostic stack dump allocates through `FMemory::SystemMalloc`, walks the current stack, logs formatted lines through `FMsg::Logf`, calls `GLog->Flush`, then frees. Generic walk calls Unix capture (`backtrace`) and human-readable symbol formatting. No demonstrated route here requests `ComputePipelineLock` or cache Write. |
| Unix stack `:135-137,718-759,301-325,363-424,530-606` (`unix-stack`) | **Concrete remaining state concern:** namespace plain `bool GHandlingEnsure` is written/reset by both `StackWalkAndDumpEx` overloads and read in symbol work. Concurrent dumps therefore need their own concurrency/reentry review; the fixture's fake stack sink does not execute this. Symbol work also reaches `dladdr`, symbol-file open/read/lseek and external library behavior. |
| `Core/Public/Linux/LinuxPlatformMisc.h:9-20`; generic misc `:890-895`; Unix misc `:333-337` | Linux inherits Unix low-level output. Formatted low-level output forwards its growable formatting result to Unix's `fprintf(stderr, "%s", TCHAR_TO_UTF8(Message))`. Libc stream serialization, conversion/allocator locks and OS I/O blocking are not audited here; this is not proof of a wait on any UE caller-held cache/map lock. |

`Core/Private/Unix/UnixPlatformStackWalk.cpp:813-851` also contains a
signal-handler completion polling wait for **another thread's** stack walk.
The mapped callback stack dump selects the current-thread path; this separate
wait must not be invented as an edge on that path. Similarly,
`UnixPlatformOutputDevices.cpp:18-32` only exposes an error-device singleton in
the reviewed file; it does not establish runtime log/feedback registration.
`OutputDevice.h:140-150` confirms virtual serialization but cannot identify
the objects installed in `GWarn`, `GLogConsole`, `AuxOut` or the redirector.
The stack line logger has a distinct entry: `LogMacros.h:49-57` ->
`FMsg::LogfImpl` (`LogMacros.cpp:18-49`) chooses `GWarn->Log` or
`GLog->RedirectLog`. The latter's forwarding to `Serialize` is observed in
`OutputDeviceRedirector.cpp:723-731`; the implementation of non-null
`GWarn`'s `FOutputDevice::Log` was not expanded within the 24-file limit.
It must not be silently treated as the already mapped `LogV` entry.

The concrete remaining constraints are nonrecursive ensure formatting across
arbitrary sinks/handlers, real redirector/sink lock scopes and waits, and Unix
stackwalk shared state. There is **no observed complete**
`callback -> ComputePipelineLock` or `callback -> cache Write` chain and no
claim of a current real UE deadlock. A callback/sink that requests a caller-held
guard still requires an actual chain and simultaneous retained-lock snapshot.
Runtime sink registration, complete FMemory/LLM/layers/driver/loader behavior,
thread affinity, full macros/trace path, owner lifetime and callback teardown
coverage remain UNKNOWN. Null allocation callbacks do not remove the
independently registered debug messenger or these debug sinks.

## Validation And Limits

Source exploration used targeted `rg`, `sed`/`cat`, hashes and Git reads in
the specifically named files/limited Core subdirectories. The receipt lists
exactly **24 distinct selected small sources / 592656 unique source bytes**,
all below 2 MiB; full-source reads, hash rechecks and bounded callback checker
reads stayed below the 32 MiB task budget. No unrestricted engine scan.
An attempted `Core/Private/Logging/LogOutputDevice.cpp` path did not exist and
was not read. Full byte identities and all 59 range bounds were rechecked for
the receipt (one initial small-file end-line typo was corrected); no original
source was written.

Executed during the original 2026-12-04 America/New_York work:

```sh
python3 -I -B -S scripts/carla/check_callback_state_patch.py
python3 -B -m unittest tests.test_carla_callback_state_native tests.test_carla_callback_state_patch -v
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine apply --check /home/my/orca/workspaces/my-ad/carla-callback-state/scripts/carla/patches/ue-vulkan-debug-callback-state.patch
```

The checker returned `CALLBACK_STATE_PATCH_CHECK_PASS`: one real callback
source, ORIGINAL read-only check, actual temporary selected-file apply,
disabled token equivalence, compile stop and canonical include checks, stable
ORIGINAL inode/size/time/full SHA/HEAD before and after. This is a bounded
shape check, **not** a UE preprocessor, semantic analyzer or build.

Historical failure at `8e45a21`: `git diff --cached --check` flagged the new
`.patch` artifact's literal unified context prefixes (space before original
UE tabs, space-only blank context lines and the final blank context line).
The original work checked whitespace with `*.patch` excluded. Its assertion
that this offending representation was required was incorrect: identical
delete/add pairs can preserve the patched source bytes while avoiding those
context prefixes. The cleanup and full default-policy revalidation are
recorded separately below; no whitespace-policy exception remains necessary.

Final focused suite: **22 tests passed, 0 failures, 0 skips**. Seven bounded
standalone GCC builds; 24 fixture processes total: 15 passing scenarios,
four intentionally rejected implementation mutations, four rejected CLI
invocations and one forced always-on assertion failure. Additional `nm` and
`readelf` checks passed. During development, expected-rejection test assertions
were corrected to target the intended checker rejection and preserve the
reviewed guard count after the checker was tightened.

| Exact selected patched callback case | Calls | Log lines | Debug chunks | Ensure failures | Fake stack calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| First message overlaps another callback while its first sink is held | 2 | 1 | 0 | 0 | 0 |
| Duplicate and unique-filter toggles | 6 | 4 | 0 | 0 | 0 |
| Five bucket boundaries, zero/unknown types, mixed-bit original ensures | 16 | 9 | 0 | 2 | 0 |
| Pattern matches include suppressed duplicate | 3 | 4 | 0 | 0 | 2 |
| Fake sink reenters same code after state decision | 2 | 3 | 0 | 0 | 2 |
| Null ID plus all existing named/substr exclusions | 10 | 1 | 0 | 1 | 0 |
| Original non-Android debugger output format/chunks | 2 | 1 | 2 | 0 | 0 |
| Unresolved option returns, then immutable option published | 2 | 2 | 0 | 0 | 1 |

Each exact-callback run asserts the precise emitted strings/order and actual
selected function's `VK_FALSE` result, not merely counts. The extracted text
comes from the **actually patched temporary real source**, with its real
report macro and callback function, selecting only the callback-specific
guard. It is compiled with explicitly limited ASCII/Vulkan type, CVar,
deterministic-key CRC, log/debug/ensure/stack shims. It does **not** compile
Setup, real UE FString/encoding/CRC, logging, allocation, ensure, stackwalk,
messenger registration or UE headers/translation unit. Shims are not evidence
that those sinks are safe. Setup publication order/conversion length is
source-checked only.

Seven direct canonical cases cover simultaneous equal-code claims, toggle
history, zero/max CRC and invalid buckets, colliding-table saturation,
owned/empty/maximum/overflow patterns, concurrent publication/read access and
parse-time reentry. Four native negative mutations remove the atomic claim,
remove bucket bounds, remove Ready publication and allow reinitialization;
all fail. Ten patch mutations remove/hide the compile stop, remove the
include/claim, move the claim after output, add a lock at the sink, reintroduce
callback parsing, move publication after registration, corrupt the byte length and clamp unknown
buckets. All are rejected. These are focused regressions, not a race-detector
result or a proof of every interleaving.

Host: existing `/usr/bin/g++` Ubuntu GCC `13.3.0-6ubuntu2~24.04.1`, `aarch64`.
Commands reuse the existing `native_command`/`limits` from
`tests/test_carla_bridge_cpu_native.py`: C++17, `-O2 -g -DNDEBUG -Wall -Wextra
-Werror -pthread -fno-exceptions -fno-rtti`; always-on fixture assertions.
Each child retains tighter inherited limits, at most two available affinity
CPUs, 1 GiB AS hard/soft ceiling, core 0, compile CPU 35s/wall 45s/file 64 MiB,
other child CPU 5s/wall 10s/file 4 MiB; sanitized PATH/LANG/LC_ALL/TZ. Tests
use condition-variable rendezvous, no sleeps, new queues or detached workers.

No original/prepared writes, build003 modifications/reseal, engine
compile/preprocess/build, generated UE/CARLA, Vulkan/driver/GPU execution,
Docker/Craft, network, install or system changes occurred. The only compiled
code is the bounded standalone fixture and selected callback text with shims.
Unresolved sink/stackwalk constraints, effective target macros/configuration,
header/build provenance, owner prerequisites and actual integration remain;
keep the enabled proposal's compile stop and the real bridge disabled.

## Representation And Metadata Cleanup

Cleanup record: 2026-12-05, Asia/Tokyo, following independent review
`ctx_b530c9b4f3be` / `msg_e6828c8511eb` and cleanup dispatch
`ctx_9141dc38c323`. The original execution and sink receipt remain dated
2026-12-04, now correctly identified as America/New_York workspace context;
the earlier America/Los_Angeles label was metadata error. The original runs
above have not been relabeled as December 5 runs.

Only the patch representation, this report and the receipt's timezone field
changed. Offending tab/blank context lines became identical source-byte
delete/add pairs; hunk boundaries retain clean context anchors. Neither UE
tabs nor actual patched source bytes were reformatted. The first direct
context conversion passed `git diff --check` but failed default
`git apply --check`; the corresponding preliminary suite completed eight
tests and stopped two classes at applicability setup errors. Correcting the
hunk boundaries resolved that representation failure.

A fixed-input one-off comparison loaded the old patch from
`8e45a2109c0bb01d637705e22f742b98995e1dd4`, checked both old and new patches
read-only against ORIGINAL, independently applied each to a temporary
selected-file copy, and compared the resulting full byte strings. It also
checked both enabled/disabled token sequences, disabled equivalence to
ORIGINAL, unchanged ORIGINAL identity/HEAD, and exact base-commit bytes for
the canonical helper, checker, fixture and both test files. Result:
`PATCH_REPRESENTATION_BYTES_IDENTICAL`, five semantic files unchanged.

| Compared source | Bytes | SHA256 |
| --- | ---: | --- |
| ORIGINAL, unchanged | 169810 | `e3f74ff5c5d132e396b7ec822bea0482fe0bf00b8b657e9373c2fe0a378fd254` |
| Applied old patch | 172268 | `2f88db81da10bcee141be23183de4ddccc0dc4d4bb038b6daf24f98001ff233f` |
| Applied rewritten patch | 172268 | `2f88db81da10bcee141be23183de4ddccc0dc4d4bb038b6daf24f98001ff233f` |

Cleanup revalidation commands:

```sh
python3 -I -B -S /tmp/carla-callback-format-verification-ctx9141.py
python3 -I -B -S scripts/carla/check_callback_state_patch.py
git -C /home/my/workspace/autodrive/my-ad/third_party/unreal-engine apply --check /home/my/orca/workspaces/my-ad/carla-callback-state/scripts/carla/patches/ue-vulkan-debug-callback-state.patch
python3 -B -m unittest tests.test_carla_callback_state_native tests.test_carla_callback_state_patch -v
git diff --check
git diff --check 091b90d
git diff --cached --check
git show --check HEAD
```

Final cleanup run: **22 tests passed, 0 failures, 0 skips**, under the same
existing native runner limits stated above. Seven bounded standalone GCC
builds and 24 fixture processes covered the same 15 passing scenarios,
negative mutations, invalid CLI inputs and forced assertion failure.
`CALLBACK_STATE_PATCH_CHECK_PASS`, read-only ORIGINAL applicability,
temporary application, both branch token comparisons and disabled equivalence
all passed. Working/staged/commit whitespace checks, including the full
combined B change against `091b90d`, pass with repository default rules and
no path exclusions or policy changes; historical `8e45a21` still records its
original whitespace failure.

Semantics and constraints are unchanged: default macro zero, enabled
unconditional `#error`, original callback/setup output/return behavior,
canonical atomic state, sink/owner prerequisites and build/include unknowns.
The proposal remains UNAPPLIED / UNBUILT / non-enablable, bridge
NOT_IMPLEMENTED, all runtime/profile flags false, and TSAN NOT_RUN. This
cleanup adds no engine integration, runtime, GPU or CARLA claim, and did not
run the A/C full suite or modify other workers' files.

## Coordinator Integration

The coordinator inspected the exact three-file formatting/metadata delta and
confirmed the five semantic implementation/test files unchanged. The combined
B delta passes the default whitespace check; implementation/cleanup were
integrated as `c61a918` and `0da43ec`. The original implementation had already
passed independent review `ctx_b530c9b4f3be` / `msg_e6828c8511eb`.

`make carla-callback-state-check` actually passed in main, verifying the
169810-byte ORIGINAL and temporary patch applicability with the default-off
and compile-stop checks intact. Added `make test-carla-callback-state` and both
test modules to `make test-carla-compat`; `make -n test-carla-callback-state`
verified command wiring only, not another test execution. The
[Chinese learning guide](carla-callback-state-learning-20261205.md)
explains each file, bounded behavior, shim limits and unresolved sink paths.
The common-worker and parent-admission implementations remain separate active
tasks; this callback checkpoint does not claim they are integrated.

Main's expanded `make test-carla-compat` actually passed 396 unittest methods
in 37.629 s, zero skips, including all 22 B methods. The coordinator also
independently compared both patch representations in separate temporary
selected-file copies: identical 172268 B / SHA256
`2f88db81da10bcee141be23183de4ddccc0dc4d4bb038b6daf24f98001ff233f`,
five semantic files unchanged from `8e45a21`, and unchanged ORIGINAL identity.
No-follow receipt reads and final drift checks matched all 24 sink source
identities (592656 B) and the bounds of 59 range locations. Those are location
receipts, not per-range hash certificates or a whole callback safety proof.
Default whitespace checks and 53 local links across the six updated documents
passed. No G/W/V implementation or engine/runtime result is included.
