# T7.5 Stopped-Image Metadata Inventory

Implementation checkpoint on the isolated `carla-e2-compile-runner` branch,
based on reviewed `949dd6f2a1db811ace83151184fb7c92ff82cb1e`.
This revision supplies a usable metadata capture entry without preparing or
mounting a UE snapshot. It does not establish package availability on this
machine, complete SDK/source closure, a private UBT DLL, or UE link success.
No Docker/socket/HEAD/copy, .NET, compiler, linker, target or GPU execution
was performed for this implementation.

## Entry and First Capture Plan

The entry is `scripts/carla/inventory_private_ubt_metadata.py`.
Its no-argument invocation prints `PLAN_ONLY`, creates no artifacts or
container, and does not contact Docker:

```sh
python3 -I -B -S scripts/carla/inventory_private_ubt_metadata.py
```

After this exact revision is independently reviewed, frozen and separately
authorized, the first capture command would be:

```sh
python3 -I -B -S scripts/carla/inventory_private_ubt_metadata.py --capture
```

There are no image, socket, root, source-path, profile, container-ID, tool,
command or executor options. Capture requires invoking uid:gid `1000:1000`.
Each invocation allocates a new mode-0700 directory under the fixed
`/home/my/workspace/autodrive/my-ad/artifacts/carla-private-ubt-metadata`,
named `carla-private-ubt-metadata-<UTC timestamp>-<UUID hex>`. Existing runs
are neither overwritten nor reused. This directory is independent of all
E5 preparation/used-snapshot evidence.

The actual create argv appears in the plan and receipt. Its fixed policy is:

- Image `sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064`,
  cached Linux/ARM64 only, `--pull=never`, runtime `runc`.
- User `1000:1000`, workdir `/`, readonly root, zero mounts or tmpfs,
  network/ipc `none`, private cgroup namespace, cap-drop `ALL`,
  no-new-privileges, no devices, restart `no`, no healthcheck or daemon log.
- Two CPUs, memory and memory+swap each 32 GiB, pids 512, core limit zero,
  fsize 2 TiB. No container process is launched; no jobs execute.
- Entrypoint `/usr/bin/env`, arguments `-i /usr/bin/true`. This is a fixed
  inert command declaration, not a command that this workflow starts.
- Existing full-ID/image/owner/run ownership labels and full effective
  isolation validation, including exact fresh-created/zero-start timestamps.

The entry reuses the adjacent runner's Docker CLI, Unix socket, strict
inspect parser, tar parser, directory FD pins and disk monitor. Docker CLI
configuration is a new private empty directory for the attempt. Its fixed
transport inventory is seven control commands: image inspect, create,
four inspections (created, before copy, after copy, cleanup), and ordinary
full-ID removal; plus exactly 14 indexed member copies and 82 indexed
parent HEAD requests. It cannot start/run/exec/stop/kill/pull or perform an
arbitrary copy. The container remains created and never started.

Cleanup rechecks the full metadata-only configuration and never-started
state immediately before ordinary removal. Changed image/labels/config,
mounts, timestamps, running state or restart count prevents removal.
There is no force removal or generic stop/kill fallback. An exhausted
deadline, monitor failure or uncertain identity produces cleanup
`INCOMPLETE` and preserves the known full container ID for separate review;
it does not grant extra time or silently claim cleanup.

## Evidence and Limits

`inventory-result.json` records source identities, the exact plan, raw
control command states, extraction states, disk monitor, cleanup proof,
copied metadata manifest and declaration-only XML diagnostics.
Success is only `METADATA_INVENTORY_CAPTURED_UNEVALUATED`, always with
`build_authorized=false`. Missing/unsupported/drifting evidence is
`METADATA_INVENTORY_INCOMPLETE`, with exit status 1.

Original control stdout/stderr are exclusive no-follow `control-N.*`
files. Every original tar stdout is retained as
`package-metadata-N.tar`; copy stderr and actual copy return codes remain
in the existing fixed copy records. Observed and retained byte counts and
complete/prefix state are distinct. Parser refusal, timeout, short write,
flush failure or overflow may leave only a prefix. Missing/not-started
exits stay `None`, never an invented success or container exit.
Measurement failure preserves an explicit incomplete descriptor and the
original operation error. The host independently hashes original control
and copy files, reparses full inspection stdout, binds the serialized
before/after inspection objects to those originals, and revalidates the
complete copied file tree/manifests.

Before/after parent files retain exact base64 HEAD request/response bytes
and the reviewed strict parsed stats. Unsupported daemon headers also
appear as bounded, explicitly untrusted diagnostic text. Acceptance still
requires the existing Docker/27.5.1 Linux and API 1.44--1.47 semantic
cohort; a different actual server stays incomplete. Canonical ancestor
requests, Go directory modes, no symlink/link target, stable directory
metadata and no overlapping mounts remain mandatory. This is a bounded
metadata observation of a fresh immutable-image container, not an atomic
snapshot or a defense against concurrent privileged daemon mutation.

One original 120-second deadline covers source-copy setup, controls,
all HEADs, all copies, validation and cleanup. The shared budget is not
reset between stages or streams: raw 160 MiB, metadata 16 MiB, payload
128 MiB, 16384 physical headers/logical entries, PAX 64 KiB. The fixed
metadata set remains 14 files, 64 KiB each and 1 MiB total. Control
streams are each at most 4 MiB and also charge shared raw/metadata
counters; copy stderr likewise charges shared counters. Detection of an
over-limit block does not authorize retaining it.

The same reserve-256-GiB/growth-64-GiB sampled disk policy starts before
source-copy bulk and runs through cleanup. Final reports require its
complete validated observations and reserved report headroom. The reused
monitor retains its legacy `ATTACHED_LOOP` schema/phase names; there is no
attached container start here. Fixed source copies, bounded raw streams,
HEAD records and copied metadata remain below the existing 8-GiB evidence,
600-GiB hash, 4-MiB JSON and 128-MiB log ceilings; none receives a fresh
budget. No UE preparation or derived build product is created.

XML inspection never evaluates SDKs, properties, conditions or tasks.
Copied targets containing executable/unknown forms remain retained with
incomplete XML diagnostics, even when their image availability was
successfully captured. That status supplies no bootstrap permission.

## Narrow Shared Changes

`create_arguments`, `validate_container`, `collect_package_metadata` and
`check_package_metadata` gain the approved exact-bool
`metadata_only=False`. True requires the fixed link profile and
`preparation=None`; all other mode/profile/preparation combinations fail
closed. False retains existing build commands, mounts, profiles and
defaults. Metadata validation/collection cannot manufacture a new deadline.

`DockerCLI.call(state=None)` optionally retains observed byte counts,
complete/prefix state and the actual final CLI return code. Its legacy
no-state path retains its existing bounds and behavior. Watched non-start
calls are admitted only for the fixed metadata entry's exact image/create/
owned-inspect/removal inventory with bounded binary sinks and its original
deadline. The approved `raw_stdout=None` sink passes only through the
existing indexed metadata-copy transport and pump. Malformed/text sinks,
short writes and observer errors fail closed; no duplicate generic Docker
implementation was introduced.

No E1/E3 helper, static treatment catalog, diagnostic registry, runtime
source, preparation mapping, Makefile, root TODO or main file was changed.

## Next Closed-Mapping Proposal

`scripts/carla/private_ubt_closure_design.py` has no CLI or import-time
source/package/image scan. Its bounded `proposal()` reads only the 46
already-pinned metadata paths and verifies their exact source identities
again. The actual research invocation observed 11 projects, 57 explicit
imports and 11 `Microsoft.NET.Sdk` declarations, using 2,928,792 bytes
including the pinned declaration and revalidation, below 4 MiB/256 files/
64 projects. Three further views of already-listed small XML files did
not expand that source set or approach the 4-MiB cap.

The helper supplies structured JSON-pointer key/value relocation proposals
for all 11 assets documents and node/field proposals for generated XML.
Original `/workspace/unreal-engine/<relative>` maps to
`/output/private-ubt/source/<relative>`, retaining relative project and
import layout. Original `/root/.nuget/packages/<lower-ID>/<version>/<member>`
maps to readonly `/task/private-ubt-packages/<lower-ID>/<version>/<member>`.
Generated `NuGetPackageRoot`, `NuGetPackageFolders`, absolute package
properties and `SourceRoot` items need explicit treated bytes. Existing
`$(MSBuildThisFileDirectory)project.assets.json` stays relative to its
new private obj directory. Output/source/package roots, dictionary project
edge keys and values must all agree. These are proposals only:
no relocation was applied and no future treated hash was invented.

Of the 55 explicit source-item records, 47 have literal candidate paths;
eight contain unevaluated paths/globs. Their existence, condition-selected
membership and bytes are unproven. Default SDK source items, platform/
restricted globs, ambient Directory.Build inputs, SDK resolver/import/
props/targets files, reference assemblies, runtime/tool assemblies and
package build/analyzer/tool effects still need an independently frozen
namespace and exact inputs. The 139 runtime-target records span 33 RID
names; no ARM64 or host RID selection was inferred.

The committed `docs/carla-private-ubt-package-seeds-20261205.json` is an
exact declared path/role seed list derived solely from the frozen
123-package/4094-path/1139-role/75-edge union. It is not an available or
exhaustive execution closure. It contains 246 distinct requested members
from 113 package versions, with 1084 member role records and all 55
non-file placeholder roles retained separately. The existing 14 imports
are included, leaving 232 additional candidate member requests.

The sorted relative member list is 21016 bytes,
SHA256 `7a5d2aeefd946dd79afcdd0537305460c8821ccb5ff89bc53fd3e72cfd5d127a`.
Its exact 726 deduplicated canonical ancestors yield 1452 parent HEADs;
adding 492 before/after member HEADs yields 1944 total HEADs and 246
member copies for a future reviewed cohort. The sorted ancestor list is
51229 bytes, SHA256
`a57472473b3bda09802b17c8a7c07d09e7487b55bbacec210309b17836e40c0a`.
The complete seed artifact is 455652 bytes, SHA256
`47b3b8b5454c7ad66b8fd012cf09841160ecfe268ce7f10b1ea9017ec69cba38`.

Future member-size inventory would need a new exact whitelist review.
Proposed bounds remain 8 MiB/member and the same remaining shared
128-MiB payload/160-MiB raw/16-MiB metadata/16384-entry/120-second limits;
actual sizes and hashes are unknown. Each copy would retain exact basename
mapping and before/after no-follow parent/member evidence. Missing,
oversize, extra, symlink/special, changed or unsupported input stays
incomplete; neither time nor capacity is renewed to fit 1944 requests.

Only three SDK metadata seeds are proposed, each at most 64 KiB, together
192 KiB, from the pinned image through a later reviewed stopped copy:

```text
/usr/share/dotnet/sdk/8.0.425/Sdks/Microsoft.NET.Sdk/Sdk/Sdk.props
/usr/share/dotnet/sdk/8.0.425/Sdks/Microsoft.NET.Sdk/Sdk/Sdk.targets
/usr/share/dotnet/sdk/8.0.425/PortableRuntimeIdentifierGraph.json
```

Their existence/content has not been read or copied. They are discovery
seeds, not a whole SDK seal or implicit-closure authorization. A newly
discovered import requires a new exact cohort review.

Assets also declare `/root/.nuget/NuGet/NuGet.Config`. Its contents are
outside capture authority and were not read; no-restore necessity is
unestablished. If a concrete requirement arises, propose a minimal
credential-free private configuration rather than copying this ambient
potential credential source.

The existing image dotnet/MSBuild engine might eventually evaluate a fully
sealed cohort, but that capability and its runtime/resolver closure are
not proven here. The helper records a proposed single exact
`dotnet msbuild <fixed private csproj> -nologo -maxcpucount:2
-property:Configuration=Development -getProperty:<fixed list>
-getItem:<fixed list>` evaluation-only argv and fixed environment. It
would add one controlled invocation (39 derived/bootstrap/proof calls,
plus the existing primary UBT call) under the same total four hours,
CPU/memory/pid/log/JSON/derived limits. This 39th call is NOT authorized.
It requires separate engine/argv/input/implicit SDK/property-function/
resolver/runtime/side-effect and budget review before invocation.
Evaluation can execute property functions or resolvers even without a
build target. All existing source/SDK/package bootstrap stops remain.

## Validation and Source Identities

The production changes were tested with a 177-method combined run:
new inventory/design tests, the complete isolated-build suite, and the
existing metadata/shared-image-stream suites; PASS, zero skips,
22.893 seconds. The final focused run additionally covers the explicit
no-argument CLI assertion and starts monitoring before source-copy bulk;
its result is recorded below. These are synthetic protocol/regression
tests, not actual image capture, bootstrap, compiler or link proof.

Final focused run: 24 methods PASS, zero skips, 7.788 seconds (20 inventory/
transport methods and four closure-design methods). This includes the final
monitor-before-source-copy order and explicit no-argument entrypoint check;
the broader runner/helper changes had already passed the 177-method run.
The reproducible commands were:

```sh
timeout 120s taskset -c 0,1 prlimit --as=1073741824 --cpu=90 --core=0 --fsize=16777216 \
  python3 -I -B -S -c 'import sys,unittest;sys.path.insert(0,"tests");suite=unittest.defaultTestLoader.loadTestsFromNames(["test_carla_private_ubt_metadata_inventory","test_carla_private_ubt_closure_design","test_carla_isolated_build","test_carla_private_link_ubt.PackageMetadataTests","test_carla_private_link_ubt.SharedImageStreamTests"]);result=unittest.TextTestRunner(verbosity=1).run(suite);sys.exit(not result.wasSuccessful())'
timeout 60s taskset -c 0,1 prlimit --as=1073741824 --cpu=45 --core=0 --fsize=16777216 \
  python3 -I -B -S -c 'import sys,unittest;sys.path.insert(0,"tests");suite=unittest.defaultTestLoader.loadTestsFromNames(["test_carla_private_ubt_metadata_inventory","test_carla_private_ubt_closure_design"]);result=unittest.TextTestRunner(verbosity=1).run(suite);sys.exit(not result.wasSuccessful())'
```

Commands use two affinity CPUs, 1-GiB AS, core zero, file limit 16 MiB,
bounded CPU/wall time. Each inert direct-Python fixture child keeps the
existing CPU-3-second and other child limits and is reaped; the new test
modules execute 14 such children per full focused run. Fixtures cover
never-started/no-mount controls, identity/cleanup drift, unknown daemon,
symlink parent/root, missing copy/raw exit/stderr, original stream drift,
partial raw retention, malformed state/text sinks, short writes, flush/
observer failures, byte/deadline exhaustion and no cleanup renewal, real
adjacent/copied imports under `python -I -B -S`, old defaults, declarative
relocation/seed identity and source drift/path escape/XML entity refusal.

Default Git whitespace checks passed for the full `098f8ea`-to-final
delta, the staged delta and the workingtree delta separately. No whitespace
exception or application flag was used.

Relevant exact sources:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `inventory_private_ubt_metadata.py` | 23732 | `844e6d0280a9a2abbb5fe1078b3b2ff1be2f1a6d8df8478b3e9b425b1fc75183` |
| `private_ubt_closure_design.py` | 17353 | `ed43dff54bcacec90834350bbd93f47c18e556e26c0336081009c7f40ef8730a` |
| `run_isolated_baseline.py` | 139325 | `1d52e0460a058c53c368548287fed3101b887cd3ff3253dbc4c6bd53b56dc911` |
| `isolated_build_task.py` (unchanged) | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |
| `ue_private_link_ubt.py` (unchanged) | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |

The coordinator owns any diagnostic registration of the new exact
runner/task pair. The previous reviewed cohort, E5 evidence and old helper
identities were not rewritten. Actual metadata capture still requires
independent review/final source freezing and separate execution approval;
it cannot establish availability in advance, SDK closure or link success.
