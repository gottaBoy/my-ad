# Historical TLS Runtime Snapshot Preparation

Coordinator integration update: real preparation and independent revalidation
have since succeeded. The exact run, tar hash, stopped-container observations,
earlier failed attempts and guarded cleanup are recorded in
[the compatibility task log](carla-compat-todo.md).
The snapshot stage itself did not execute the historical CPU fixture.
A later separately reviewed launcher has now completed the
[historical CPU comparison](carla-tls-cpu-results-20261201.md); CARLA remains unaccepted.
The worker-only verification statements below describe its earlier test pass.

`scripts/carla/prepare_tls_runtime.py` prepares provenance for the pinned
historical Linux/arm64 Docker image without starting any container:

```text
sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064
```

The coordinator's read-only discovery found this exact image locally cached,
with size 2867192239, working directory `/workspace`, empty user, command
`["bash"]`, and no entrypoint, volumes, healthcheck or on-build instructions.
The local Docker default runtime was `runc`, and the user was uid/gid
1000:1000. The earlier static gate's unavailable-rootfs result meant that a
rootfs had not been supplied; it did not establish that this image was absent.
This implementation rechecks image identity and configuration when preparation
is actually run. It does not rely on a tag.

This worker implemented and tested preparation using mocks. It did not create,
export, remove or start a real container. Historical CPU execution, CARLA/UE,
Craft, GPU/NVIDIA code, image pulls/installs and product acceptance are outside
this script. The user's authorization to continue the historical CPU-only
comparison does not expand those boundaries.

## Preparation

When running the reviewed preparation step:

```bash
python3 scripts/carla/prepare_tls_runtime.py
```

The command creates one new private, user-owned directory:

```text
artifacts/carla-tls-runtime/snapshot-<UTC timestamp>-<random run ID>/
  docker-config/
  rootfs.tar
  libraries/ld-linux-aarch64.so.1
  libraries/libc.so.6
  provenance.json
```

`rootfs.tar` is the complete Docker container filesystem export. It is **not an
expanded executable rootfs**. Symlinks, hardlinks, device nodes, ownership,
permissions and scripts within it are never applied or executed. Only the two
specific regular library members are copied into `libraries/` as new 0600 files;
their archive ownership and modes are ignored. Run directories are created
0700. Existing artifact permissions are never changed.

The future CPU launcher must run the same pinned Docker image with its own
reviewed CPU isolation and fixture mounts. It must not execute the archived
loader/libc samples on the host or treat those two samples as an execution
environment. Snapshot verification does not test the historical runtime, bind
future process memory, reproduce the UE/NVIDIA fault, or accept CARLA.

The CLI uses a fixed local Unix Docker endpoint
`unix:///var/run/docker.sock`, an empty per-run Docker configuration directory,
and a minimal subprocess environment. It does not inherit Docker contexts,
remote hosts, proxy settings or loader injection. An unavailable endpoint or
different daemon configuration fails closed; it does not change permissions,
configure the daemon or search Docker's internal storage.

It checks the exact image ID, Linux/arm64 identity, bounded image size and
RootFS layer diff IDs. Unexpected image user, working directory, command,
entrypoint, volumes, healthcheck or on-build configuration blocks creation.
Docker inspect uses explicit JSON projections; private image `Config.Env`
is never published. Optional image config fields (`User`, `Entrypoint`,
`Volumes`, `Healthcheck`, `OnBuild`) and optional container config fields
(`Cmd`, `Volumes`, `Healthcheck`), plus container `Args`, use map indexing
in the projection because Docker
API responses may omit empty keys. Absent/null/defined empty forms are
accepted; nonempty surprises and incorrect types are rejected. Image ID,
Linux/arm64, working directory, command and layers remain required, as do
the container's user, entrypoint, labels and effective isolation settings.
Raw Docker stdout/stderr diagnostics are not persisted.

The only created container is fresh, named and labelled with a random run ID
and owner uid. Creation uses `--pull=never`, explicit `runc`, entrypoint
`/usr/bin/false`, the current non-root uid:gid, read-only rootfs, network
`none`, dropped capabilities and `no-new-privileges`. It has private/default
namespaces, IPC `none`, private cgroup namespace, no host mounts, devices,
device requests, added groups, extra hosts or inherited volume mounts.
Memory/swap are bounded to 256 MiB, CPU to one, and PIDs to 32. Docker's
`--entrypoint /usr/bin/false` override clears the image's default `["bash"]`
command because creation supplies no new command arguments. The exact process
contract is entrypoint `["/usr/bin/false"]`, path `/usr/bin/false` and no command
or arguments. `Config.Cmd` and `Args` must each be empty: omitted, null or `[]`;
all nonempty values and other types fail closed before export and removal.
The false entrypoint is never run.
There is no Docker start/run/exec operation in this implementation.

Actual effective image/process configuration, runtime, capabilities,
namespaces, network mode, mounts, device settings, restart policy and resource
limits are inspected before export, after export and immediately before
removal. State must remain `created`, with no running/paused/restarting/dead
state, pid zero, restart count zero and zero start/finish timestamps.
Configuration or identity differences retain a failure receipt and prevent
unsafe cleanup.

Cleanup uses only the returned full container ID, after rechecking the run
and owner labels, exact name/image and fresh stopped state. It uses plain
`docker container rm`, never force, volume cleanup or resource searches.
Concurrent starts cause plain removal to fail. Creation timeouts or invalid
create responses can leave an uncertain outcome: the receipt retains the
intended name/run ID, and the script does not guess which resource to remove.
A process crash can also leave its dedicated container; there is no blanket
cleanup path.

## Bounds And File Safety

The default export cap is 8 GiB and timeout is 600 seconds:

```bash
python3 scripts/carla/prepare_tls_runtime.py \
  --max-export-bytes 8589934592 --export-timeout 600
```

The hard caps are 16 GiB and 1800 seconds. Inspect/create/removal CLI calls
have 30-second bounds, JSON output is capped at 1 MiB, and stderr is capped
at 64 KiB. JSON nesting is capped at 32 levels and 100000 structure nodes.
Export bytes are streamed with SHA256 rather than buffered.
Preflight reserves the entire requested export bound plus 256 MiB of free
disk; each export write rechecks the reserve. A failed export retains its
partial tar and a non-verified receipt.

Validation hashes files in 1 MiB chunks. Tar parsing has a separate
1800-second deadline, at most one million headers/members, at most eight
consecutive extended headers and 64 KiB per extended metadata record.
`tarfile` structured parsing is used without automatic decompression.
GNU sparse and global PAX metadata fail closed. Malformed/truncated archives,
unsafe names, excessive/nonzero end padding, duplicate selected members,
out-of-bounds sizes and selected symlink/hardlink/device/FIFO members fail.
Selected names must be exactly their pinned `usr/lib/aarch64-linux-gnu/...`
paths, optionally preceded by one `./`.

Only these byte identities pass, using the existing static gate's ELF64,
little-endian, AArch64, ET_DYN constants:

| Library | Bytes | SHA256 |
| --- | ---: | --- |
| `ld-linux-aarch64.so.1` | 187776 | `1f4fe51e11324b5bcc01ef1fd3859b5dd344ec16a8674d74ce618ef65016fbaf` |
| `libc.so.6` | 1661968 | `79fd4ecae5fb5fab4e17ec4f145d2b79026559dce52f01a478b0a04fef3dff06` |

Revalidation opens every directory component with `O_NOFOLLOW`, checks
non-root ownership, rejects group/other-writable snapshot paths, and inspects
leaves with `O_PATH` before opening a pinned regular inode for I/O. Hardlinked
files are rejected. File metadata and the leaf pathname are checked again
after reads; root directory replacement is checked before return. No rootfs
expansion, `ldd`, dynamic loading, archived executable invocation, sudo,
Docker socket mount, GPU CLI or `/var/lib/docker` access occurs.

## Shared Receipt

Exit 0 means `status=RUNTIME_SNAPSHOT_VERIFIED`. Any preparation or cleanup
failure uses `RUNTIME_SNAPSHOT_FAILED` and exit 2. Failures after run creation
retain bounded diagnostics in `provenance.json`; preflight process/path errors
also produce structured failure JSON on stdout. A failed receipt is not
launchable. An uncertain container start state is `null`, never a claim that
an unverified container remained stopped.

Nonzero Docker calls include a sanitized `docker_error` object with
`operation`, numeric `exit_code` and a fixed `classification`, plus those
same details in the error message. Cleanup uses `cleanup_docker_error`.
Categories distinguish inspect-template failures, denied access, unavailable
daemon, missing image/container, unsupported option, signal termination and
unclassified command failure. At most 64 KiB of stderr is held privately to
choose a category; arbitrary daemon output, command arguments and environment
values are never copied into public diagnostics.

The stable interface consumed by the separate CPU launcher is:

```json
{
  "schema_version": 1,
  "status": "RUNTIME_SNAPSHOT_VERIFIED",
  "image_id": "sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064",
  "os": "linux",
  "architecture": "arm64",
  "image_layers": ["sha256:<layer diff ID>"],
  "snapshot": {"path": "rootfs.tar", "bytes": 0, "sha256": "<export SHA256>"},
  "libraries": {
    "ld-linux-aarch64.so.1": {
      "path": "libraries/ld-linux-aarch64.so.1",
      "bytes": 187776,
      "sha256": "1f4fe51e11324b5bcc01ef1fd3859b5dd344ec16a8674d74ce618ef65016fbaf"
    },
    "libc.so.6": {
      "path": "libraries/libc.so.6",
      "bytes": 1661968,
      "sha256": "79fd4ecae5fb5fab4e17ec4f145d2b79026559dce52f01a478b0a04fef3dff06"
    }
  },
  "source_container_id": "<full 64-character container ID>",
  "source_container_started": false,
  "source_container_removed": true,
  "historical_container_runtime_tested": false,
  "carla_runtime_accepted": false
}
```

The example's snapshot size/hash, container ID and layers are placeholders.
Additional fields record run/owner identity, sanitized stopped-state
observations, effective isolation and preparation stage.

`validate_prepared_snapshot(path)` accepts an absolute run-directory `Path`
and returns the validated receipt or raises a validation/I/O exception.
It performs no Docker calls and checks the receipt identity/status/state,
exact relative paths, bounds, complete tar SHA256/size, selected tar library
bytes and both saved library SHA256/ELF identities. CLI equivalent:

```bash
python3 scripts/carla/prepare_tls_runtime.py \
  --validate /absolute/path/to/artifacts/carla-tls-runtime/snapshot-...
```

This is a point-in-time local receipt, not a signature, immutable artifact or
independent proof against a malicious daemon or same-user editor. The launcher
must revalidate inputs and inspect its own effective container configuration;
offline receipt validation cannot establish future execution isolation.

## Verification

```bash
python3 -m unittest discover -s tests -p 'test_carla_tls_runtime_snapshot.py' -v
python3 -m unittest discover -s tests -p 'test_carla_tls_historical_runtime.py' -v
python3 -m py_compile scripts/carla/prepare_tls_runtime.py \
  tests/test_carla_tls_runtime_snapshot.py
git diff --check
```

All Docker interactions in the new tests use mocks. Synthetic ELF/tar files
are created only in temporary user-owned test directories. Coverage includes
the successful receipt/revalidation contract, unique runs, isolation and
identity mismatches, never-started state, guarded cleanup, bounded transport,
disk/timeout/output failures, unsafe archives and file/path mutations.
Local results: 46 snapshot tests and the existing 24 static-gate tests passed;
Python compile checks and whitespace checks passed.
Read-only image/info inspection with the same local socket, empty Docker
configuration and minimal subprocess environment succeeded against the pinned
image: Linux/arm64, 12 RootFS layers, all five optional image config fields
projected as null and default runtime `runc`. This verifies the actual image
template without creating a container; container omission tests use mocks.
No real preparation run or historical runtime comparison is claimed.
