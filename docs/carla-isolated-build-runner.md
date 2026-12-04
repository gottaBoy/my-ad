# Isolated Compile Baseline Runner

This entry runs the existing CarlaUnreal Game / LinuxArm64 / arm64 /
Development target in the prepared copies. GPU and UE/CARLA runtime execution
remain paused, all five runtime scope fields remain false, and the Vulkan
bridge remains `NOT_IMPLEMENTED`.

The CLI accepts `--execute`, the required `--preparation-dir`, and a fixed
`--profile`: `control` (default) or `dotnet-fsize-2tib`. Planning needs no existing preparation directory and
does not copy inputs, contact Docker, or create files:

```bash
python3 -B scripts/carla/run_isolated_baseline.py \
  --preparation-dir /home/my/workspace/autodrive/my-ad/artifacts/carla-isolated-baseline/baseline-<UTC>-<unique>
```

After coordinator review, execution uses the same path with `--execute`:

```bash
python3 -B scripts/carla/run_isolated_baseline.py --execute \
  --preparation-dir /home/my/workspace/autodrive/my-ad/artifacts/carla-isolated-baseline/baseline-<UTC>-<unique>
```

The fixed process-size profile has the same plan-only default:

```bash
python3 -B scripts/carla/run_isolated_baseline.py --profile dotnet-fsize-2tib \
  --preparation-dir /home/my/workspace/autodrive/my-ad/artifacts/carla-isolated-baseline/baseline-<UTC>-<unique>
```

Only a separately assigned execution adds `--execute`. There are no numeric,
image, command, target, source or output overrides.

Execution requires uid/gid `1000:1000`, the fixed local preparation helper,
and an existing prepared receipt. The runner dynamically imports
`prepare_isolated_baseline.validate_prepared_snapshot(Path)` before creating
the container and again before starting it. It requires the canonical
extended receipt, all three fixed source/snapshot roots, and the fixed image
ID. A missing helper or validator fails closed. It never prepares another
copy, substitutes a validator, repairs inputs, installs dependencies, or
pulls/builds an image.

The runner seals `preparation.json`, the streamed snapshot manifest, and each
original identity/patch receipt by bytes and SHA256. It pins and compares
every ancestor's device/inode, mode and owner/group, including run, output,
attempt, snapshot roots and every bind source. Moving the same leaf inode
under a replacement ordinary ancestor is rejected before start. It rechecks
the effective container configuration at the start boundary.
After execution it uses the separate read-only
`validate_original_sources(Path)` interface, including after a stopped timed
out attempt; it does not compare modified build copies with their pre-build
contents.

## Fixed Execution

The pinned cached image is
`sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064`.
Docker connects only to `unix:///var/run/docker.sock` with an empty private
client config and a clean client environment. The client config directory
is passed to the Docker client through an inherited directory FD, so its
location cannot be redirected by an ancestor rename.

The task invokes this fixed command directly, with an empty inherited
environment replaced by the recorded fixed build environment:

```text
/usr/share/dotnet/dotnet
/workspace/unreal-engine/Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.dll
CarlaUnreal LinuxArm64 Development -architecture=arm64
-project=/workspace/carla/Unreal/CarlaUnreal/CarlaUnreal.uproject
-game -NoDumpSyms -MaxParallelActions=2
-NoUBA -NoUBALocal -NoXGE -NoFASTBuild -NoSNDBS
-Verbose -Log=/output/ubt.log
```

The fixed environment omits `UE_SDKS_ROOT` in both build and startup
diagnostic tasks. An empty value still enables AutoSDK in the selected UE
code, then yields an empty SDK directory: UBT002 exited 6 at
`UEBuildPlatformSDK.SetupManualSDK()` when `Directory.CreateDirectory("")`
threw. Omission lets the existing Linux SDK discovery use its in-tree
fallback; no SDK path, download or installer is introduced.
The launcher's `env -i` and the task's explicit subprocess environment also
discard an inherited host `UE_SDKS_ROOT`. Control and the explicit fsize
profile both use this correction. Historical controls and UBT002 recorded
the empty variable and remain immutable; the correction does not establish
a successful new UBT attempt.

The working directory is `/workspace/unreal-engine/Engine/Source`.
No `Build.sh`, `.unrealrc`, CMake invocation, dependency rebuild, independent
SCW invocation, target executable, shader probe, or runtime probe is launched.
UBT can invoke its required existing build tools, including UHT.

## Fixed Process Profile

The [UBT process-fsize plan](carla-dotnet-ubt-fsize-plan.md) separates
process generation limits from evidence acceptance. `control` retains
8 GiB process fsize. `dotnet-fsize-2tib` sets Docker and task soft/hard
process fsize to exactly 2199023255552 bytes (2 TiB). The task checks and
records its effective limits; the host checks exact profile/limit types,
the effective Docker settings twice before start, and the task result.
The UBT argv, cwd, build environment and W^X remain unchanged.

`MAX_FILE`, file hashing, selected artifact validation and stage acceptance
remain 8 GiB per file. The process limit is a separate field; it never
enlarges those validators. Outputs too large for acceptance fail instead
of increasing the bound. The raised process limit also applies to regular
files and is inherited by UBT descendants: there is no memfd exemption
or claim that native compiler children retain an 8 GiB generation cap.
No loader hook, runtime patch or managed-startup limit reset is used.

The new profile also observes host disk space through a duplicate of the
fixed prepared-run directory FD, with all actual ancestors rechecked by
`BindPins`. It uses `fstatvfs` and directory identity checks, never a
per-sample source-tree enumeration/hash. The synchronous attached-client
loop samples even with silent pipes, targeting one second; an observed gap
over five seconds, monitor exception, changed FD/ancestry, free space below
256 GiB or observed filesystem free-space loss over 64 GiB fails the run.
Its baseline is taken immediately before attached execution. The task's
existing disk reserve/growth checks remain in place.

The report retains the baseline, sample count, minimum free space, maximum
free-space loss/gap, up to 64 samples, fixed root identity and monitor errors.
Samples distinguish attached observations from the final static check after
cleanup/preservation validation. Finite, typed evidence, a finished/closed
inactive monitor and an error-free interval history are required for any
accepted partial output. Monitoring creates no background thread and makes
no Docker calls. On failure, the attached client is reaped before serial
full-ID/label-bound container cleanup.

Before a passing report, observed minimum free space must retain 256 GiB
after an additional `2 * MAX_JSON` (8 MiB) report allocation allowance, and
observed maximum free-space loss plus that allowance must remain at most
64 GiB. The actual serialized report is at most `MAX_JSON` (4 MiB), leaving
allocation rounding/directory headroom. This budgets known final writes;
insufficient headroom fails even when UBT returned zero and new output exists.
Failure/cleanup/persistence evidence is retained through the original pinned
attempt. A nested task classification can describe observed output, but
monitor/cleanup/persistence failure forces the runner to
`ISOLATED_BUILD_FAILED` with source binding `UNKNOWN`.

Host disk conditions are sampled abort/acceptance thresholds, not filesystem
quotas or an 8 GiB kernel generation guarantee. Shared filesystem activity
affects attribution; scheduling, writes and stopping can overshoot; later
external changes can occur after a correct check. Kernel memory/CPU and
private tmpfs limits remain fixed. These limitations do not excuse omitting
the runner's own report writes.

The helper APIs retain default control behavior: no-argument
`planned_command`, three-argument `create_arguments`, five-argument
`validate_container`, and existing Docker call/start signatures still work.
An optional profile and attached monitor extend them explicitly. The
diagnostic launcher's custom default command/mount expectations continue
to use control inspection, with no silent 2 TiB default. Changed helper
sources deliberately fail its old hash allowlist until the coordinator
reviews this difference and adds the exact new pair; this build change
does not modify or bypass diagnostic pins.

The container has a read-only rootfs, explicit `runc`, user `1000:1000`,
network/IPC isolation, private cgroup namespace, dropped `ALL` capabilities,
no-new-privileges, no restart, no healthcheck, and daemon logging `none`.
GPU/device requests, driver mounts, additional binds, and socket mounts are
rejected. The exact binds are:

| Prepared Input | Container Destination | Access |
| --- | --- | --- |
| `snapshot/carla` | `/workspace/carla` | writable |
| `snapshot/unreal-engine` | `/workspace/unreal-engine` | writable |
| `snapshot/cmake-cache` | `/workspace/cmake-cache` | read-only |
| same isolated cache | `/artifacts/carla/cmake-ue-arm64` | read-only |
| attempt's fixed task copy | `/task` | read-only |
| attempt's initially empty output | `/output` | writable |

The duplicate cache source is required for the eight rewritten `.def` links,
four each under `Plugins/Carla` and `Plugins/CarlaTools`, and the existing
generated link response. No original source or historical
artifact directory is mounted. Cache archives, `.def` files, and selected
include directories come from preparation's narrow manifest.

The task preflights and hashes dotnet, UBT, the copied clang wrappers,
`/usr/lib/llvm-18/bin/clang` and `clang++`, all nine exact approved SDK
image-tool links, and both exact UBT aliases:

| UE-Relative Link | Required Link Text |
| --- | --- |
| `Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-ar` | `/usr/bin/llvm-ar-18` |
| `Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-objcopy` | `/usr/bin/llvm-objcopy-18` |

These 11 exact image links are resolved only inside the pinned read-only
container; their final targets must be executable regular `/usr` files.
The task records requested paths, exact link texts, resolved paths, and
file hashes. The host checks those records and excludes the exact image-link
paths from regular snapshot inventories without following their targets. UBT
runtimeconfig/deps JSON and companion assemblies are included in the
artifact inventory. The two fixed image libc++/libc++abi static archives
are hashed separately as selected link inputs. Missing or non-executable tools fail without execution,
installation, or network repair.

Evidence traversal uses directory FDs, bounded `scandir`, and no-follow
entry metadata. It recognizes exact image aliases before classification
and checks only their own symlink type/text; it never follows their targets
through `DirEntry.is_dir` or `stat`. Recognized generated `.def` cache links
remain represented by the cache files; other symlinks and special entries
fail closed.

## Limits And Reports

CPU quota and build parallelism are both 2. Memory and memory-plus-swap are
32 GiB, PID count is 512, and the whole attached container attempt is limited
to four hours. Core size is zero. Process fsize is 8 GiB for control and
2 TiB for the explicit profile; individual evidence/stage files are still
accepted only up to 8 GiB.
There is no address-space restriction or UID-wide `RLIMIT_NPROC`, so the old
CPU fixture's much smaller limits remain untouched.

Private tmpfs HOME and tmp are 256 MiB and 1 GiB respectively. Each attached
stream and each UBT stdout/stderr file is bounded to 128 MiB; `ubt.log` is
monitored and an oversized copy is truncated to that bound after the build
process group stops, with a recorded failure. Docker does not retain its own
unbounded log copy. A build starts only with 256 GiB free reserve plus a
64 GiB growth budget; the task rechecks free space every five seconds while
UBT runs and checks reserve before staging.

Sealing accepts preparation's canonical streamed manifest/identity receipts
up to 1 GiB each and 2,000,000 preparation entries. The separate selected
build evidence enumeration/hashing is bounded to 500,000 traversed entries, 600 GiB logical
bytes, 256 MiB per JSONL inventory, 64 KiB per inventory line, and 30 minutes
per inventory/hash pass; each file also has an 8 GiB limit. These additional
bounds may reject a preparation that exceeds the runner's evidence budget.
Incomplete inventories and failure reports remain on disk.

Each invocation gets a fresh
`preparation/output/carla-isolated-<UTC>-<unique>/` directory containing:

- Host image, pre-start, start-boundary, and post-build inspect JSON;
  bounded attached stdout/stderr and `runner-result.json`.
- A sealed small task source copy and the original preparation identity
  references, selection, and cache policy.
- Task `output/task-result.json`, bounded UBT logs, and streamed before/after
  artifact inventories with hashes for selected response/definition files,
  unity/generated sources, headers, PCH, objects, static libraries, linker
  scripts, target receipts, and UBT assemblies.
- For a proven changed binary with an observed successful link, a new
  `output/stage/CarlaUnreal` and `CarlaUnreal.target`, each independently
  hashed by the host and compared with the isolated source output.

Attempt creation, task-copy writes, inspect JSON, attached logs and final
reports use held parent directory FDs with exclusive no-follow file opens.
They never reopen an attempt ancestor by pathname for writing, including
on error/finally paths. The final result is replaced atomically inside that
owned directory. After ancestry drift, the runner fails and can retain the
failure through the original attempt FD; `retained_attempt_path` records
its current kernel-reported location, and `report_retained_via_fd=true`
identifies this recovery. Ancestry or persistence failure cannot retain a
source-preservation or successful runner claim. If persistence also fails,
the CLI returns the failure with `report_persisted=false`; verified container
cleanup remains a separate factual outcome.

The host binds the before inventory to the sealed preparation manifest,
checks the after selection and file hashes, checks the fixed target receipt
and AArch64 ELF header, and checks stage copies. It never follows paths from
logs or receipts to launch commands or discover arbitrary target outputs.

Cleanup uses only the full container ID, matching owner/run/image labels,
and a freshly proven stopped state. Stop/kill actions recheck ownership;
there is no broad prune or forced removal of running containers. Cleanup
failure is separate evidence and forces `ISOLATED_BUILD_FAILED` with
`cleaned=false`.

## Meaning Of Results

`BUILD_NO_NEW_OUTPUT` means a zero UBT exit did not prove a changed binary
plus an observed link. The task exits 3 and the runner exits nonzero.
An existing ELF, an unchanged hash, a timestamp, or receipt `BuildId` cannot
promote that result. A byte-identical rebuild is conservatively unproved.

`BUILD_OUTPUT_PARTIAL` means UBT/container exits were zero, a link action was
observed in retained logs, binary content changed relative to the sealed
pre-build inventory, and the host verified the fixed binary/receipt and
stage copies. `action_kind` distinguishes observed `COMPILATION`, `RELINK`,
and `NO_ACTION`; receipt content reuse is recorded separately.
The CLI returns zero for this completed partial attempt, not for a complete
source provenance gate.

This implementation never emits `BUILD_COMPLETE` or a full
source-to-binary claim. Cached objects, PCH and libraries are explicitly
`CACHED_UNPROVED`, even when hashed. Log labels do not provide complete
executed compiler/linker argv or dependency closure, and a changed binary
does not prove every input was rebuilt. Source-to-binary therefore remains
`PARTIAL` or `UNKNOWN`. Establishing full binding requires an independently
reviewed clean rebuild scope and complete executed action/input records.
New outputs do not establish the origin of any historical executable.

`BUILD_FAILED`, `MISSING_DEPENDENCY`, `BUILD_TASK_FAILED`, and
`ISOLATED_BUILD_FAILED` preserve the failing stage, real exits where
available, incomplete evidence, and cleanup outcome. These results cannot
pass through a successful cleanup or an existing binary.

Each nonzero UBT process return adds a deterministic `stage: "ubt"` entry
to `task-result.json`'s `errors`. A positive return records
`code: "PROCESS_EXIT"` and `raw_returncode`. A negative return records
`code: "PROCESS_SIGNAL"`, the unchanged `raw_returncode`, positive `signal`,
and `signal_name` from Python's signal enumeration, or `UNKNOWN_SIGNAL`
when that number has no known name. For example, `-25` records signal 25
and `SIGXFSZ`; this identifies the terminating signal without identifying
the faulting operation or its cause.

The raw `ubt_exit`, task/container exit normalization, output classification,
and stage requirements are unchanged. A signal or positive failure never
promotes an existing or changed binary to accepted new output. Process
diagnostics are recorded immediately after the child returns and retained
if a later inventory or validation step raises. Zero UBT exits add no
process error, including the unchanged-output case that still exits 3.

The runner retains these entries under `task_result.errors`. Its top-level
`errors` covers launcher, validation, persistence, and cleanup failures and
can remain empty when UBT itself fails. The host checks the deterministic
process entries against `ubt_exit` before any early failure return, including
`BUILD_TASK_FAILED` and `MISSING_DEPENDENCY`. A nonzero integer return
requires exactly one canonical process record; separate later exception
records remain in the error array. Missing, duplicated, or altered process
entries are rejected, including boolean or floating-point returncode/signal
fields that compare equal to integers in Python. Null and zero returns
cannot carry process signal/exit errors; a preflight or launch exception
may legitimately retain `ubt_exit: null` and its exception without a process
record. Early failure results remain nonzero with source binding `UNKNOWN`,
without a claim that inventories completed. Completed-inventory results
still pass the existing host inventory, action, and classification checks.
These diagnostics apply to new attempts; historical result files are not
rewritten. Separate startup/syscall diagnostics remain independent.

## Fixture Verification

```bash
python3 -B -m unittest discover -s tests -p test_carla_isolated_build.py -v
```

The tests use small temporary trees, fake Docker, and a bounded local
transport fixture. They exercise path/schema/identity rejection, receipt
sealing, exact mounts and isolation mutations, final inspect, real simulated
UBT exits, timeout/cleanup, output drift, manifest binding, cache/no-op
classification, tool preflight, and missing dependencies. They do not copy
the real source trees, start a container, or invoke UBT/a compiler/runtime.
Injected Docker fixture factories receive `(attempt_path, AttemptDirectory)`;
the second argument supplies the pinned directory used by the real client.

On 2026-12-03, all 49 runner tests passed, including exact UBT alias
target/basename rejection, host no-follow inventory checks, preserved-leaf
ancestor replacement, attempt creation/write races, failure-report retention,
Docker client config FD inheritance, and five focused no-follow evidence
tests that trap `DirEntry` target classification and preserve ordinary
selection, missing-evidence checks, and traversal limits. The initial
32-test delivery also passed integration with preparation
`89daca86196d55df90f5d3e26858e8541263b910` using its real small-copy fixture,
both real read-only validators, FakeDocker compilation, and host output
verification and cleanup. The alias/ancestor follow-up also passed this
integration against `33f0de2757b2cb9a5618536016a770b234311b26`, including its
11 image aliases and the pinned final report. These follow-ups used only
temporary/fake fixtures; no main-tree copy, real Docker, compiler, or runtime
execution was involved.

The process-fsize change starts from the committed `d8483e0` helper pair;
all 61 existing build fixtures passed before the change and retain their
control assertions. Eighteen new checks cover the fixed profile, unchanged
argv/environment/evidence cap, effective/profile typing, default
diagnostic-style command/mount specialization and old Docker call
signatures, silent sampling without tree enumeration, finite bounded
monitor evidence, FD/ancestor identity, report headroom, log ceilings and
failure/cleanup/persistence retention. All 79 build fixtures pass.
Both build CLI profiles pass read-only planning. The unchanged diagnostic
entry deliberately rejects this new helper pair at its import hash check;
its full suite must be rerun after the coordinator reviews and appends the
pair, not bypassed here. No actual UBT/tool/container or prepared-tree
validation/copy is part of this implementation verification.

SDK-root regression fixtures run only small Python subprocesses through
the existing build capture and `env -i` boundaries, with an inherited
host sentinel. They require the variable to be absent in both profiles
and reject reintroduced empty/nonempty environment claims during host
validation. The runner source, process/evidence limits, UBT command and
isolation/monitor APIs are unchanged by this environment correction.
