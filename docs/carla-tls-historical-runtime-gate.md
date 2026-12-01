# Historical TLS Runtime Gate

Subsequent coordinator update: the rootfs was not available during the static
review below. The exact cached image was later found, a complete never-started
filesystem snapshot was verified, and a separately reviewed CPU-only launcher
completed nine fixture cases. See [the CPU result record](carla-tls-cpu-results-20261201.md).
This static checker still never launches code or opens its own execution gate;
matching files alone remain insufficient. CARLA/GPU acceptance remains absent.

## Current Decision

S3 is split into **S3a: static identity comparison** and **S3b: isolated CPU
execution**. This change implements S3a only. S3b remains **CLOSED / NOT_RUN**;
neither a host fixture pass nor matching library files opens it.

Inputs reviewed:

- `docs/carla-craft-compat-20261130.md`
- `docs/carla-craft-review-brief.md`
- `scripts/carla/validate_tls_archive.py`
- `scripts/carla/probe_tls_offline.py`

Those four files were absent from this isolated child checkout. They were read
in `/home/my/workspace/autodrive/my-ad`, without copying or modifying them.
The historical image reference comes from
[the bridge REA](carla-vulkan-bridge-rea-20261107.md):

```text
sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064
```

The archive contains two library samples, not a complete exported rootfs or an
execution environment. No usable historical rootfs was supplied or found at
the explicitly checked archive locations `rootfs` and `runtime-rootfs`.
`/var/lib/docker` is root-owned (`root:root`, mode `0710`); it was not traversed.
No Docker CLI, daemon/socket, image lookup, pull, extraction, container creation,
or start was attempted. Whether the historical image is still cached is unknown.
Do not use sudo, change ownership/permissions, or substitute the current host
runtime to bypass this blocker.

## Static Check

[check_tls_historical_runtime.py](../scripts/carla/check_tls_historical_runtime.py)
uses only Python standard-library file reads and ELF header parsing. It has no
subprocess, dynamic-library loading, container-launch, or file-mutation path.
It does not run `ldd`, the archived loader's `--version`/`--list`, libc, archive
scripts, CARLA, UE, Craft, Vulkan, CUDA, or NVIDIA tools/libraries.

It checks:

- Exact captured container paths, byte lengths and pinned SHA256 values for
  `/usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1` and
  `/usr/lib/aarch64-linux-gnu/libc.so.6`, including duplicate/missing identities.
- The captured resolver mapping pathname is the pinned loader pathname.
- Both archive files and any candidate rootfs files are ELF64, little-endian,
  AArch64, ET_DYN, version 1, with a 64-byte ELF header.
- Absolute input roots, bounded regular files, stable file metadata across
  each read, and no symlinks in any path component. Reads use directory file
  descriptors and `O_NOFOLLOW`, not a resolve-then-open check. Leaf metadata
  is inspected with `O_PATH` first; only a verified regular inode is reopened
  through its pinned `/proc/self/fd` handle. A device node is never opened
  for I/O.
- A candidate rootfs, its traversed subdirectories and both library files
  belong to the current non-root user. Root-owned/inaccessible inputs fail
  closed without permission changes. Ancestors outside the rootfs may be
  root-owned.
- The checker itself is non-root on Linux, has no nonempty `LD_*` variables,
  and its readable, bounded `/proc/self/maps` has no NVIDIA/Vulkan/CUDA library
  names. These are checker-process guards, not a sandbox or a claim about
  unrelated host processes.

The loader SHA256 is
`1f4fe51e11324b5bcc01ef1fd3859b5dd344ec16a8674d74ce618ef65016fbaf`
(187776 bytes); libc is
`79fd4ecae5fb5fab4e17ec4f145d2b79026559dce52f01a478b0a04fef3dff06`
(1661968 bytes). These pins are local historical evidence, not signatures.
The NVIDIA sample named in the capture is never opened.

```bash
python3 scripts/carla/check_tls_historical_runtime.py \
  --evidence-dir /absolute/path/to/rea-bridge-20261107
```

Without an explicitly supplied rootfs, the JSON report records validated
archive identities and exits **2 / BLOCKED**. A missing, inaccessible,
root-owned, symlinked, changed, wrong-architecture or mismatched input also
exits 2. No input is silently skipped and no host library fallback exists.

Only when an existing, authorized user-owned rootfs is available:

```bash
python3 scripts/carla/check_tls_historical_runtime.py \
  --evidence-dir /absolute/path/to/rea-bridge-20261107 \
  --runtime-rootfs /absolute/path/to/existing-user-owned-rootfs
```

Exit **0 / STATIC_IDENTITIES_MATCH** means only the two file samples match.
Every report retains `runtime_execution_gate=CLOSED`,
`historical_container_runtime_tested=false`,
`historical_image_identity_verified=false`, and
`carla_runtime_accepted=false`. It never labels the container or CARLA as PASS.
The image digest is a reference, not a verified rootfs-to-image binding.
The check is a one-time file sample, not an immutable or atomic binding to a
future process's mapped memory.

## Before S3b

A separately reviewed launcher and explicit CPU-execution authorization are
required. This document is not that authorization, and this script cannot
launch anything. Required evidence and controls:

1. Make an authorized user-owned export available with provenance linking it
   to the exact historical image ID, plus the image's Linux/arm64 metadata.
   Do not infer provenance from the two matching library hashes alone.
2. Re-run the full historical evidence validator and S3a. Bind the launcher's
   immutable inputs to the verified files; record the fixture source/binary
   hashes, interpreter path and resolved dependencies. A current host-built
   C++ fixture might require newer glibc/libstdc++; do not copy arbitrary host
   libraries into the historical runtime to make it execute.
3. Review the effective, dedicated CPU-only runtime configuration, not the
   existing GPU Compose service or profile. Deny privileged mode, host
   namespaces, device requests/passthrough, NVIDIA runtime/hooks/CDI, `/dev/dri`,
   `/dev/nvidia*`, `/dev/kfd`, Docker/container sockets, host library/driver
   mounts, network access, and inherited loader injection. Environment
   variables such as `NVIDIA_VISIBLE_DEVICES=void` are not device isolation.
4. Use a non-root process, read-only rootfs/inputs, a separate user-owned output
   directory, dropped capabilities/no-new-privileges, bounded CPU/memory/PIDs,
   timeouts and cleanup. Expose only the standard CPU process devices.
5. Run only the reviewed self-built TLS fixture in early/late/preload modes.
   Keep mode, thread/iteration/repetition counts, affinity and source constant
   against S2; do not preload NVIDIA code or touch TCB/DTV/descriptor memory.
   Record actual loader/libc and dependency identities and fixture process
   library maps; missing observations or unexpected GPU mappings fail closed.
6. Report each fresh process's result and exit code separately. A fixture pass
   does not reproduce the UE/NVIDIA fault, prove causality, justify a UE worker
   patch, or authorize any GPU test. S4-S6 remain unchanged.

Do not manually execute the two archived library samples on the host as a
substitute for the unavailable runtime. They are not a complete container.

## Verification

Files added in this child worktree:

- `scripts/carla/check_tls_historical_runtime.py`
- `tests/test_carla_tls_historical_runtime.py`
- `docs/carla-tls-historical-runtime-gate.md`

Run the focused tests without starting a container or compiling a target:

```bash
python3 -m unittest discover -s tests -p 'test_carla_tls_historical_runtime.py' -v
```

The tests cover matched identities without runtime promotion, missing and
root-owned inputs, pinned capture mutations, wrong ELF architecture/class/
byte order/type, hashes, symlinked roots/intermediates/leaves, FIFOs, bounded
reads, changes during reads, malformed captures, loader injection, GPU library
maps, structured exit codes, and the checker's restricted import/API surface.
Synthetic fixtures are created only in temporary test directories.

Local real-archive command:

```bash
python3 scripts/carla/check_tls_historical_runtime.py \
  --evidence-dir /home/my/workspace/autodrive/my-ad/artifacts/rea-bridge-20261107
```

Observed: archive identities `VERIFIED`, both `ELF64_LE_AARCH64_ET_DYN`;
rootfs `UNAVAILABLE`; exit **2 / BLOCKED** at `runtime_rootfs`.
This is the expected fail-closed result, not a successful historical runtime
comparison. No third-party trees, formal binaries, original archive files,
drivers or system settings were changed.

Additional local commands and results:

```text
python3 -m unittest discover -s tests -p 'test_carla_tls_historical_runtime.py' -v
  24 tests passed
python3 -m unittest discover -s /home/my/workspace/autodrive/my-ad/tests -p 'test_carla_tls_offline.py' -v
  12 tests passed, including temporary self-built native CPU fixtures
python3 /home/my/workspace/autodrive/my-ad/scripts/carla/validate_tls_archive.py --evidence-dir /home/my/workspace/autodrive/my-ad/artifacts/rea-bridge-20261107
  HISTORICAL_EVIDENCE_VALIDATED, exit 0
python3 scripts/carla/check_tls_historical_runtime.py --evidence-dir /home/my/workspace/autodrive/my-ad/artifacts/rea-bridge-20261107 --runtime-rootfs /var/lib/docker
  BLOCKED at runtime_rootfs, permission denied, exit 2 (negative boundary check only)
git diff --check
  clean
git diff --no-index --check /dev/null <each of the three new files>
  no whitespace diagnostics (exit 1 denotes new-file differences)
```

The `/var/lib/docker` negative check does not treat Docker's storage directory
as a valid rootfs or reveal whether an image is present. The unchanged original
archive validator was run from the main checkout because it is absent here;
the native CPU tests build and clean only their temporary fixture directory.
No full repository suite, historical-runtime process, GPU regression, or
product acceptance test was run.
