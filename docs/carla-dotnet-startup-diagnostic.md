# Fixed .NET Startup Diagnostic

This separate entry diagnoses startup under two fixed profiles. The default
`control` retains the reviewed 8 GiB file cap and existing observations;
`startup-fsize-2tib` changes only the version command's process file-size
treatment. Neither profile retries UBT, rebuilds a target, disables W^X,
or promotes the failed historical build. UE/CARLA/GPU runtime scope remains
false, the bridge remains `NOT_IMPLEMENTED`, source-to-binary remains
`UNKNOWN`, and cause status remains `UNRESOLVED`.

The CLI accepts `--execute` and `--profile` with exactly `control` (default)
or `startup-fsize-2tib`. Default planning creates no directory and makes no
Docker call:

```bash
python3 -B scripts/carla/run_dotnet_startup_diagnostic.py
```

After independent review, the coordinator can execute one fresh attempt:

```bash
python3 -B scripts/carla/run_dotnet_startup_diagnostic.py --execute
```

The two named profiles have fixed settings. There are no arbitrary image,
command, source, preparation, or numeric resource overrides.
Fresh private attempts live under
`/home/my/workspace/autodrive/my-ad/artifacts/carla-dotnet-startup/`.
No original source, prepared snapshot, or prior receipt is mounted or changed.
Only the independent fixed diagnostic task input is read-only mounted at
`/task`, and a new output is writable at `/output`.

## Fixed Observations

The control's direct commands use exactly the existing `build_environment()`:

```text
/usr/share/dotnet/dotnet --list-runtimes
/usr/share/dotnet/dotnet --list-sdks
/usr/share/dotnet/dotnet --version
```

Both environment builders now omit `UE_SDKS_ROOT` rather than assigning an
empty string. The empty value enabled AutoSDK in the selected UE code but
provided no directory, causing the retained UBT002 SDK-registration
exception. No SDK root is invented or inherited: `env -i` and the explicit
task subprocess environment discard a host value. This correction applies
to control and treatment; historical startup controls and receipts retain
their original empty-variable environment and are not rewritten.

Their cwd is `/output`; no source directory is available. Each command
records argv, cwd, environment, timeout, real returncode/signal, capture
errors, and retained stdout/stderr hashes. The executable is hashed inside
the pinned image. SDK inventory parsing accepts at most 16 bounded version
entries under the exact `/usr/share/dotnet/sdk` root. It hashes only their
`.version` and `dotnet.runtimeconfig.json`, at most 64 KiB per file, and
records missing metadata without repair. It does not scan SDK/runtime trees.

`--version` identifies an SDK; the runtime inventory does not prove which
CoreCLR was loaded. Selected runtime remains `UNKNOWN` unless tracing
observes and hashes the actual CoreCLR mapping.

Only when the first, non-debugged `--version` returns `-SIGXFSZ` does the task
attempt `/usr/bin/gdb` against the same fixed `dotnet --version`, environment
and resource caps. GDB uses batch/nx/nh, disabled auto-load/debuginfod,
startup-with-shell off, and disable-randomization off to preserve ASLR.
Its only program is the small fixed task-owned `gdb-capture.gdb`.
No GDB command is read from logs, receipts, source, or user input.

## Fixed File-Size Treatment

The [authoritative treatment plan](carla-dotnet-fsize-treatment-plan.md)
adds one standalone startup observation while preserving the control and
its immutable historical receipts. Planning remains read-only:

```bash
python3 -B scripts/carla/run_dotnet_startup_diagnostic.py --profile startup-fsize-2tib
```

Only a separately reviewed execution assignment uses:

```bash
python3 -B scripts/carla/run_dotnet_startup_diagnostic.py --profile startup-fsize-2tib --execute
```

The treatment runs only `/usr/share/dotnet/dotnet --version`, with the
control command's exact cwd/environment/W^X settings. It never runs
inventory commands, GDB, UBT, a compiler or UE/CARLA/GPU. Docker's fsize
soft/hard limits and the task's checked effective soft/hard limits are
exactly 2199023255552 bytes (2 TiB). All other bounds remain fixed.
The launcher specializes only that ulimit and the fixed task profile argv,
then reuses the pinned effective inspector for every other field.
It does not mutate the build helper or its 8 GiB evidence-file limits.

`DOTNET_FSIZE_TREATMENT_PASSED` requires a real zero version exit, no timeout
or capture error, exact stdout `8.0.425` plus one newline, validated source
and tool identities, matching host/task profiles and effective limits,
successful host monitoring and confirmed container cleanup. A nonzero or
signal exit, missing/wrong version output, monitor failure or incomplete
cleanup cannot pass. Version failures return nonzero as
`DOTNET_FSIZE_TREATMENT_FAILED`; infrastructure failures use
`DOTNET_DIAGNOSTIC_FAILED`. The host recomputes the task outcome from the
retained command and bytes. Selected runtime remains `UNKNOWN`, since this
new run observes no loaded CoreCLR mapping. All historical build, cause,
bridge, source-association and runtime scope fields retain their prior
failed/unknown/unaccepted values.

Raising process fsize also raises the regular-file length limit for the
process and its children. This is not a memfd-only exemption and does not
preserve a kernel-enforced 8 GiB regular-file cap or make 2 TiB a physical
disk/memory allowance. There is no startup hook, loader patch or late
limit reset.

The host watcher runs synchronously in the attached-client selector loop,
including when both streams are silent. It targets 100 ms samples, fails
on an observed gap greater than one second, and records actual maximum
gap, maximum direct regular-file length, aggregate logical bytes and
allocated bytes, minimum available space, maximum filesystem free-space
loss and the last 64 samples. Each sample distinguishes attached observation
from the final static check after cleanup. Allocation includes the fixed directories'
`st_blocks` as well as regular files. The baseline is taken through the
fresh attempt FD before task input/inspect creation.

Every sample checks held no-follow directory/file FDs and all actual
ancestor identities. Unknown, special, linked, missing or replaced entries
fail. A direct regular file over 8 GiB, aggregate logical/allocation over
64 MiB, available space below 256 GiB or observed free-space loss over
64 MiB fails. Actual violating extrema and named reasons remain in the
report. Before a passing report, finalization reserves 1 MiB (`MAX_JSON`)
of aggregate logical headroom and 2 MiB (`2 * MAX_JSON`) for allocation,
block rounding and directory updates. The same 2 MiB must fit both
observed minimum free space above the 256 GiB reserve and observed maximum
filesystem free-space loss below 64 MiB. The actual serialized report is
bounded to 1 MiB. Insufficient headroom forces a failed result even when
the version command returned zero, with cleanup and failure evidence
retained through the existing owned report path. Captured streams keep
their exact pre-write byte ceilings.

These file/disk conditions are sampled abort and acceptance thresholds,
not hard quotas: scheduling, write speed and stop/cleanup latency can
overshoot them; shared-filesystem activity affects attribution, and
unlinked-but-open files escape directory enumeration. Private tmpfs and
cgroup memory limits remain kernel bounds. No report calls the monitored
8 GiB/64 MiB thresholds kernel guarantees.
The final-report allowance accounts for the diagnostic's own known write;
later external filesystem changes remain a sampled limitation.

The watcher makes no Docker calls and spawns no thread. On failure, the
attached client is reaped, observation ends, and the existing serial
cleanup verifies the full container ID and labels before stopping/removing.
Changed ownership prevents cleanup; its error remains explicit.
Final acceptance requires finished/closed, inactive, error-free monitoring
with valid bounded sample and summary evidence. Watcher or persistence
failure cannot become a passing treatment report.

## Control Trace

The fixed GDB Python program first records `os.uname()` and bounded
`show architecture` output. Both must confirm Linux AArch64 before it
installs numeric syscall catchpoints: `memfd_create` 279 and `ftruncate`
46, followed by `SIGXFSZ`. These numbers use the Linux AArch64 generic
syscall table; they are not portable. No architecture is forced.
An unavailable/malformed architecture query, mismatch, or unsupported
numeric catchpoint stops setup before inferior launch and remains unresolved.
Numeric catches avoid dependence on GDB's optional syscall-name database.

There are still at most 128 observation stops and 64 retained syscall
observations. Each records its canonical name, number, catchpoint, thread
identity and phase basis. Catchpoint identity selects the syscall; phase
pairing follows that thread's ordered stops from the fresh fixed run.
The program saves entry FD/length before a return can overwrite `x0`,
retains raw ARM64 registers and observed signed returns, and separately
preserves pending entries if SIGXFSZ arrives before a matching return.
A pending entry has no invented return or assumed errno such as `EFBIG`.
These records are observations; the program does not label a syscall as
the established cause.

At the signal stop it captures siginfo, registers, a 12-frame backtrace,
and 16 instructions near PC. It verifies the inferior's parent, uid and
fixed argv before reading only that inferior's proc fields. Up to 16 saved
descriptor numbers have bounded readlink/stat/fdinfo evidence; link text
is never opened as a filename or executed. It verifies the actual inferior
environment and `/proc/<pid>/limits`, including 8 GiB fsize and zero core.
No host process or host GDB is inspected.

Observed CoreCLR/hostpolicy paths must match the exact image runtime path
shape. Their mapped device/inode is compared with the opened immutable
image file, then bounded content hashes are recorded. Only this observation
can set `selected_runtime.status=OBSERVED_CORECLR`; SDK/runtime inventory
alone cannot. The trace stays at most 1 MiB.

After capture, GDB passes `SIGXFSZ` normally. It records the final inferior
signal where available, and kills only its own identified remaining
inferior if normal exit did not complete. It never suppresses the signal,
ignores a syscall failure, changes fsize/W^X, or continues to UBT.
Missing GDB, missing GDB Python/syscall support, blocked ptrace, environment
or limit mismatch, incomplete capture, and non-reproduction remain explicit
limitations. No capability/security change or installation is attempted.

## Isolation And Bounds

The image is fixed to
`sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064`.
Docker uses only the local socket, a clean client environment, an empty
private config passed by directory FD, and `--pull=never`.

The launcher reuses the reviewed runner's every-ancestor pins, FD-based
attempt writes, exact effective inspector, and identity-bound cleanup through
a private imported helper module. Only its expected diagnostic label,
command and exact two-bind table are specialized. The build CLI/files are
unchanged; the two helper source hashes are pinned and rechecked.
The diagnostic bootstraps its private root through a held no-follow FD for
the user-owned artifacts parent, which may retain its existing 0775 mode.
It pins every actual ancestor, rejects a world-writable or unowned parent,
and requires a user-owned root with no group/other write permission.
The root's named identity is compared before/after opening with its FD
identity; ancestry or root replacement prevents attempt creation/start.
All later attempts and writes use private-root pins. No shared directory
is chmodded, and the build helper's private-leaf rule is unchanged.
The allowlist retains exact historical pairs from `613ffac`, `d8483e0`
and `b033190`, and adds the precise environment-fix pair under that fix's
commit identity, with `helper_revision` and both hashes recorded.
The runner hash is unchanged by SDK-root omission; only its task hash
changes. Historical pairs use the empty-variable environment and cannot
interoperate with the current diagnostic task: the independent environment
equality guard still rejects that mismatch before Docker. Old identities
are retained for historical attribution, not as an environment fallback.
The reviewed default command, inspector, transport and cleanup APIs remain
unchanged; arbitrary helper changes still fail the hash check.

The same effective restrictions remain required: runc, Linux/arm64,
1000:1000, read-only rootfs, network/IPC none, private cgroup namespace,
drop ALL capabilities, no-new-privileges, no GPU/devices/driver/socket
mounts, no healthcheck/restart, daemon log driver none, private HOME/tmp,
CPU 2, memory and memory-plus-swap 32 GiB each, and pids 512.
Core size remains 0; fsize is 8 GiB for control and exactly 2 TiB only for
the fixed treatment. There is no UID-wide nproc
or address-space limit. The inspector is checked twice before start.

The attached container deadline is 600 seconds; simple commands have at
most 120 seconds each and GDB at most 180 seconds within that deadline.
Direct captured streams are at most 16 MiB each; attached host streams
are capped more tightly at 8 MiB each. Task output has a 40 MiB aggregate
budget with space reserved for its final JSON; the entire retained attempt
has a 64 MiB bound. Evidence enumeration is limited to fixed small file
names and at most 32 entries, with no large source scans. At least 256 GiB
final disk reserve is required before, during and after the diagnostic.

The host re-hashes retained logs and JSON, checks fixed argv/env and real
container exit/OOM/restart, recomputes the classification, rejects
unconditional GDB execution or fabricated cause/runtime claims, and retains
the effective inspect and cleanup evidence. Stop/remove uses the full owned
container ID and labels; no prune or manual Docker fallback exists.
Ancestry drift retains a failure through the original attempt FD where
possible. Cleanup or report persistence failure forces a failed diagnostic.

## Reports And Interpretation

The attempt retains image/pre-start/start-boundary/post-diagnostic inspect,
attached streams, `runner-result.json`, a sealed input task, and task output:
command streams, `task-result.json`, and conditional fixed GDB program/trace.
The final result records helper/task identities, command tool hashes,
SDK metadata identities, output file hashes, limits and all retained errors.
Architecture context and the exact syscall-number mapping are copied into
the task result and checked against the retained trace by the host.

`DOTNET_STARTUP_NOT_REPRODUCED` means the non-debugged version command
returned zero; no GDB trial follows. `DOTNET_SIGXFSZ_CAPTURED` means the
signal was reproduced and the complete bounded trace/environment/limits
checks succeeded, with a canonical empty error array, an explicitly false
forced-kill flag, and normal termination confirmed by an integer final
signal exactly `SIGXFSZ`. The exact typed architecture, syscall-number and
catchpoint context must also be present. Cleanup alone cannot prove normal
signal delivery.
Missing fields, null/wrong/bool/float final signals, errors, forced kills,
or incomplete/truncated captures cannot receive that status.
`DOTNET_SIGXFSZ_UNRESOLVED` means the original signal reproduced but debugger
evidence was unavailable or incomplete; partial traces and their errors
remain retained, with `gdb_capture_complete=false`. Generated traces mark
delivery/capture failures `SIGXFSZ_PARTIAL` instead of completed capture.
These three completed control outcomes return CLI zero without passing
any build, provenance, or runtime gate.

Other startup failures or infrastructure/capture/cleanup errors report
`DOTNET_STARTUP_OTHER_FAILURE` or `DOTNET_DIAGNOSTIC_FAILED` and return
nonzero. Every outcome keeps `historical_build_status=BUILD_FAILED`,
`cause_confirmed=false`, `cause_status=UNRESOLVED` and all five runtime
scope fields false. A later cause assessment needs independent review of
actual captured FD/length/syscall/runtime evidence, not SIGXFSZ alone.

The first supervised diagnostic on 2026-12-03 reported installed
Microsoft.NETCore.App/AspNetCore.App 8.0.31 and SDK 8.0.425. Its initial
`--version` died with SIGXFSZ, while GDB failed before launching the inferior
with `Unknown syscall name 'memfd_create'.` Those inventory results do not
identify a loaded CoreCLR. That retained diagnosis remains unresolved with
selected runtime `UNKNOWN`; this compatibility change does not retry it.

## Fixture Verification

```bash
python3 -B -m unittest discover -s tests -p test_carla_dotnet_startup_diagnostic.py -v
```

Tests use only temporary files, FakeDocker, bounded Python subprocess
fixtures and a simulated GDB Python module/proc view. The simulated driver
checks that entry FD/length survive a changed return register, hashes an
observed runtime fixture, passes SIGXFSZ and confirms inferior exit. No
real Docker, .NET/GDB, UBT/compiler, prepared snapshot, or runtime execution
is part of implementation verification.

The 22 diagnostic fixtures and 49 existing runner fixtures passed together
on 2026-12-03 (71 tests, no skips). The real CLI plan-only check also passed
without creating an attempt or invoking Docker.

The review follow-up passed 32 diagnostic fixtures and the 49 runner
fixtures in this worktree together (81 tests, no skips). Seven bootstrap
fixtures cover the owned 0775 layout, root replacement on either side of
open, changed ancestors with a preserved parent inode, and unsafe roots.
Generated GDB simulations and full task/host fixtures retain delivery
errors, wrong/missing final signals and forced kills as unresolved.
Regression sensitivity checks reject the prior `f1ace69` bootstrap and
capture classifier without using actual Docker or tools.

Numeric-catch fixtures use a fake GDB that rejects syscall names and accepts
only the exact numeric catches. They cover architecture mismatch/unavailable
queries, unsupported numeric catches, malformed context, host summary drift,
interleaved thread pairing, overwritten `x0`, and SIGXFSZ before a return.
The old name-based catch form fails before inferior launch in this fixture.
Installed runtime inventory and a mapped CoreCLR deliberately have different
fixture versions, so inventory cannot become selected-runtime proof.
On 2026-12-03, ten focused compatibility checks and all 40 diagnostic plus
49 runner fixtures passed (89 combined tests, no skips). The exact
`a52860d` generated script was also rejected
by the name-database-free simulation with its original unknown-syscall error.
The real plan-only CLI passed with the worktree's explicit `613ffac` helper
revision, and read-only hashes confirmed main still has the accepted
`d8483e0` pair. No actual diagnostic was executed for this change.

The fixed-treatment implementation adds 20 focused tests while retaining
all 40 control/numeric tests. Its 60 diagnostic tests and 49 existing runner
tests pass together (109 tests, no skips). Scaled sparse/dense files and
fake clocks cover threshold boundaries, free-space loss, interval gaps,
watcher exceptions, inode/ancestor drift and incomplete evidence. Small
Python subprocess fixtures exercise silent attached transport and exact
pre-write ceilings; no Docker daemon, dotnet, GDB or compiler runs.
Both real CLI plan-only profiles pass with the explicit worktree helper
revision `613ffac`; the unchanged main helpers still match `d8483e0`.
No actual treatment, source scan/copy or resource-limit change has been
performed by this implementation task.

The final-report review fix adds four focused checks: a full-host regression
for exactly 256 GiB free/64 MiB observed loss, independent one-byte guard
boundaries, a full-host free-loss-only failure and just-enough headroom
acceptance. The regression reproduced the prior false pass before the fix.
Fixtures account for the retained report's allocated blocks and directory
growth, verify its serialized bound and retain version success alongside
the host resource failure. All 64 diagnostic and 49 existing runner tests pass together
(113 tests, no skips); control behavior, task source and helper pins remain
unchanged. No actual treatment or limit change is part of this verification.

SDK-root regression fixtures run small Python subprocesses through the
actual diagnostic capture and `env -i` boundaries. They check omission with
a host sentinel, exact equality of both environment builders, both profile
branches, generated fixed GDB environment and host rejection of reintroduced
empty/nonempty values. A temporary fixture with the exact historical
`b033190` helper bytes passes its old hash row but is rejected by the
current diagnostic task's environment equality guard. No real .NET, GDB,
UBT or Docker execution verifies this configuration correction.
