# Historical CPU TLS Comparison

Coordinator update: this launcher has been reviewed, merged as `98f34cd`, and
executed in the exact historical image. All nine cases passed with pinned
loader/libc identities, independently verified dependencies, zero container
exit, and successful cleanup. The host baseline also passed all nine cases.
See [the December 1 results](carla-tls-cpu-results-20261201.md) for actual run paths
and the limits of this negative fault-reproduction result. CARLA, UE, Craft and
NVIDIA/GPU code were not run; no CARLA fix is claimed.

`scripts/carla/run_tls_historical_cpu.py` implements the S3 CPU-only
comparison launcher, subject to coordinator review before execution. It runs a
self-built AArch64 TLS fixture in the pinned
cached image:

```text
sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064
```

The default command is plan-only. It requires the preparation directory
produced by `prepare_tls_runtime.py`, whose
`validate_prepared_snapshot()` function must return a
`RUNTIME_SNAPSHOT_VERIFIED` receipt bound to the image, Linux/arm64 metadata,
rootfs snapshot, and the historical loader/libc identities.

```bash
python3 scripts/carla/run_tls_historical_cpu.py \
  --preparation-dir /absolute/path/to/preparation
```

Execution is explicit and still requires the same receipt:

```bash
python3 scripts/carla/run_tls_historical_cpu.py \
  --execute \
  --preparation-dir /absolute/path/to/preparation
```

The launcher uses only the local Unix Docker endpoint, a minimal environment,
and an empty per-run Docker config directory. It never inherits
`DOCKER_HOST`, contexts, API-version settings, or loader environment variables.
Bounded inspect projections exclude private image/container environment values;
only a boolean initial-loader-environment safety check is retained. Image
loader-injection variable names, including empty values, fail closed before
start.

The launcher performs a fresh `docker image inspect` for the exact digest,
matches its complete RootFS layer list to the receipt, accepts only the known
image command `["bash"]` and working directory `/workspace`, and rejects
unexpected image users, volumes, entrypoints, healthchecks, or on-build hooks.
It explicitly overrides that command and directory, uses `--pull=never` and
`--no-healthcheck`,
creates one uniquely named and labelled container, inspects its effective
configuration before starting it, and removes only that identity after it has
stopped. Labels bind the full ID, run token/name, owner UID, and pinned image
to cleanup; a cleanup failure is recorded and cannot become a fixture pass.
The container uses `runc`, the non-root invoking UID/GID, a read-only rootfs,
private namespaces, no network, no devices, dropped capabilities,
no-new-privileges, at most two affinity CPUs selected from the invoking
process, a two-CPU quota, exactly 1 GiB memory with no extra swap, 64 PIDs,
and a writable 256 MiB `/tmp` tmpfs with `nosuid,nodev,noexec`. PID, UTS, and
user namespace options use Docker's isolated defaults; IPC is `none` and
cgroup namespaces are explicitly private.

`/input` is a bounded, regular-file source snapshot mounted read-only, and
`/output` is a fresh user-owned report directory. Optional source overrides
must have the same hashes as the reviewed local source; unsafe path components,
symlinks, multiply linked inputs, and unowned output roots are refused.
The exact entrypoint is `/usr/bin/env -i`, followed by explicit PATH/locale
and `/usr/bin/python3 -I -B -S`. It starts in `/output`, not the image's
`/workspace`; Python user-site and startup customization cannot run first.

The runner checks its UID/GID, effective/permitted/bounding capabilities,
NoNewPrivs, visible GPU device paths, and actual initial process maps before
compiling. It compiles `module.cpp` and `probe.cpp` with the image's `g++`, checks
the `R_AARCH64_TLSDESC` relocation, and runs fresh processes for `early`,
`late`, and `preload` load orders (three repetitions, four threads, 1000
reads). Each process records stdout, stderr, exit status, its actual
`/proc/self/maps`, and bounded byte/SHA256 identities for every file-backed
dependency, bound to the mapped path/device/inode. The probe emits maps before
its module handle is destroyed, and the exact executable and self-built DSO
must be present. Retained executables and DSOs are built in `/output/build`,
never on the no-exec `/tmp`; compiler temporaries may use `/tmp`.
Partial cases, timeout logs, build stdout/stderr/exits, and failure reports are
retained.

The launcher independently validates all nine mode/repetition cases, raw
stdout and maps, source and retained binary hashes, pinned loader/libc
identities, a clean container exit state, and cleanup. It independently hashes
every mapped image dependency from the verified complete rootfs tar, including
libstdc++, libm, and libgcc where mapped, without `ldd` or loading those files.
It revalidates the complete preparation receipt/tar after execution and rejects
drift before labelling a pass.
GPU devices, NVIDIA/CUDA/Vulkan/driver mappings, inherited loader variables,
capabilities, uid/gid changes, and `NoNewPrivs` failures are fatal.

A successful report is labelled `HISTORICAL_CPU_FIXTURE_PASS` and always
contains `carla_runtime_accepted=false` and `fault_reproduced=false`. It is a
synthetic CPU fixture comparison and makes no CARLA, UE, NVIDIA, or GPU fix
claim. No Docker container is started by the focused unit tests.

## Verification

```bash
python3 -m unittest discover -s tests -p 'test_carla_tls_historical_cpu.py' -v
python3 -m unittest discover -s tests -p 'test_carla_tls_offline.py' -v
```

The historical suite uses fake Docker for configuration/lifecycle and bounded
transport checks. Its native test compiles only the self-built CPU fixture on
the host and checks nine maps snapshots; it does not exercise a historical
runtime. The original five-argument probe invocation and stdout JSON remain
unchanged. Re-run the host baseline from the exact same C++ source before any
historical comparison after an instrumentation change.

The December 1, 2026 worker host baseline was re-run after maps instrumentation:
`artifacts/carla-tls-offline/tls-offline-20261201T153544Z-mfe8hlth/result.json`
records `FIXTURE_PASS` for all nine cases, four threads, 1000 reads, affinity
`0,1`, host glibc 2.39, and GCC 13.3.0. Its `probe.cpp` SHA256 is
`7019aa097e1ea4028d12ea4835c5f70787c0b06f8017e04c417d259fdcf59d33`.
This is host-only evidence, not historical-container execution. The worker's
only real Docker invocation was read-only `docker container create --help`;
no container create, start, export, or removal was performed.
