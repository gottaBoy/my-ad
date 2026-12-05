# T7.5 Stopped-Image Metadata Inventory

The final publication/accounting correction section supersedes earlier
named-pending/rename descriptions and source identities, which are retained
as checkpoint history.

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

## Correction After Independent Review e665270

The implementation and identity table above describe the original
`1edf391f0474dcc025e25032fb7d6c028694c089` checkpoint. Independent review
`e665270e7d29568d34809549a79d404c68b4ecf2` identified two P2 defects:
self-consistently resealed raw tar was not bound to the copied payload,
and final validation could finish after the original deadline yet publish
success. This follow-up corrects both acceptance conditions; independent
rereview is still required. Whole T7.5/source/SDK/package/private-DLL/link
status remains INCOMPLETE.

`extract_builtin_tar(verify_only=False)` now has one narrow exact-bool
verification mode, valid only with an exact fixed metadata index 0--13
and no image-archive mode. It uses the same header/PAX/type/path/size/
payload/padding/end-block/trailer parser. True never accesses an artifact
path or pin, mkdirs, creates an output, writes, truncates or extracts to a
temporary directory. Unsupported modes/types fail before mutations.
Default False retains the existing extraction path and its checks.

Final host verification opens each original indexed tar through the
existing no-follow regular-file primitive. One bounded read pass computes
its full raw identity while the shared strict parser computes the single
member's payload identity. Both the retained descriptor and the fixed
source/index must match. The decoded payload must equal the portable
manifest's file identity, whose complete actual copied tree is sealed
before and again after all raw reparses. The entry also retains its
existing full container/inspection/manifest check. Resealing a different
raw tar does not reseal the copied member, and a retained/parser stream
split now fails the complete entry after preserving actual cleanup/exits.

The verifier independently reconstructs the original input aggregate from
the validated raw control files, 82 retained/reparsed HEAD records, 14
stderr files and 14 reparsed tar streams. It checks the original shared
raw/metadata/payload/header/member/count limits, and requires exact
typed equality with the original capture counters. Bad, excessive,
boolean, missing or different counters are rejected, never repaired.
`verified_original_input_budget` is a recomputation, not a second capture
or an allocation of another 14 copies. The capture counter object remains
unchanged. New local verification reads are accounted separately and do
not become newly observed transport bytes.

One `EvidenceIO` instance carries the original absolute 120-second
deadline from execute setup through initial/final source seals,
source-copy reads/writes, retained stream hashes, control reads, raw
reparses, copied-tree checks, retained source hashes and publication.
Its file hashes pass that deadline to the existing identity primitive.
Before/after checks cover bounded reads and hash calls, including empty
files and EOF, and pure validation segments. Metadata-only shared
collector/check reads and inspection hashes are similarly bracketed and
use that same deadline; default build branches keep their old behavior.
There is no new private-helper, task, E3 or public tool/path API.

The local I/O ledger conservatively reserves per-operation upper bounds
against the existing 600-GiB hash allowance and the narrower existing
16384-entry count. The same instance spans capture and final validation;
it is not reset per stage. A one-time 1-GiB/256-operation reservation
covers the fixed existing collector/final-check adjacent-helper and
metadata read segments outside the adapter; there are fewer than 256
such segments, each bounded by 4 MiB. Each verify-only parser call also
reserves the existing loader's three bounded adjacent-source reads.
Explicit reads count completed bytes separately from reserved maxima;
failed operations retain their reservation instead of inventing a
completed measurement. All fixed reservations for this fourteen-file
workflow remain below 6 GiB, within the existing 600-GiB total, and the
actual tested local reads are much smaller. This bookkeeping creates no
new file, source, package, transport or time authority.

Success publication is now a separate bounded report step. After final
source/pin checks, the candidate JSON is serialized, checked against the
original deadline, written exclusively as `inventory-result.pending`,
then checked again after the completed write and immediately before
renaming to the authoritative `inventory-result.json`. Expiry before
publication downgrades the final receipt to INCOMPLETE; a pending file is
never authoritative or promoted after failure. The existing two-JSON
report headroom covers a retained candidate plus failure receipt. After
expiry only bounded failure facts may be retained, without new hashes,
copies or successful validation. A cleanup already proven complete stays
complete, and real raw exits/prefix evidence are preserved. This uses
bounded deadline observations, not a claim of atomic filesystem/time
attestation or preemption of a blocked filesystem operation.

Correction validation used the final narrow combination of:

```text
test_carla_private_ubt_metadata_inventory
test_carla_isolated_build.ImageBuiltinTarTests
test_carla_private_link_ubt.PackageMetadataTests
test_carla_private_link_ubt.SharedImageStreamTests
```

Result: 57 methods, 0 skips, 0 failures, 0 errors, 30.162 seconds, exit 0.
This includes 11 new correction methods, the existing inventory/transport
methods and relevant legacy extraction/shared-stream cases. An earlier
10-method correction-only run passed in 17.580 seconds; those methods
overlap the 57 and are not added to its count.

The final command preserved tighter inherited limits:

```sh
timeout 100s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD \
  python3 -I -B -S -c 'import json,os,resource,sys,time,unittest;os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,ceiling in ((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,75),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind);bound=min([ceiling]+[value for value in(soft,hard) if value!=resource.RLIM_INFINITY]);resource.setrlimit(kind,(bound,bound))
sys.path.insert(0,"tests");names=["test_carla_private_ubt_metadata_inventory","test_carla_isolated_build.ImageBuiltinTarTests","test_carla_private_link_ubt.PackageMetadataTests","test_carla_private_link_ubt.SharedImageStreamTests"];suite=unittest.defaultTestLoader.loadTestsFromNames(names);print(json.dumps({"planned_methods":suite.countTestCases(),"modules":names,"affinity":sorted(os.sched_getaffinity(0)),"limits":{str(k):resource.getrlimit(k)for k in(resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)}}),flush=True);started=time.monotonic();result=unittest.TextTestRunner(verbosity=1).run(suite);print(json.dumps({"actual_methods":result.testsRun,"skips":len(result.skipped),"failures":len(result.failures),"errors":len(result.errors),"elapsed_seconds":round(time.monotonic()-started,3)}),flush=True);sys.exit(not result.wasSuccessful())'
```

Observed affinity was `[0,1]`, AS 1 GiB, CPU 75 seconds, core zero and file
16 MiB. Existing inert direct-Python transport children retain their
original tighter child limits and reaping assertions. No real Docker,
socket, image, HEAD, copy, .NET, SDK/package evaluation, compiler, linker,
UE, target, GPU or resource-exhaustion workload ran.

New actual-helper regressions reject both review mismatch repros,
truncated/extra/duplicate/wrong-basename/link/sparse/directory/global-PAX/
unsupported-PAX/oversize/padding/trailer/end-block cases, invalid verify
mode types, and forged aggregate counters. Positive bounded PAX and
unchanged capture pass. Write-operation guards and complete artifact
byte/inode/mtime/ctime snapshots prove read-only verification. Deadline
cases cover final source seals, the final raw EOF, zero-byte hashing,
control reads, source-copy completion and expiry after candidate write;
the final receipt stays INCOMPLETE and retains valid cleanup facts.

For history, the independent review's exact original-revision combined
178-method run passed with zero skips in 22.857 seconds. Its separate
planned 15-method final-link run exited 137 after nine progress dots with
no summary or established cause: that run remains INCOMPLETE, is not a
pass or a product OOM finding, and was not blindly repeated here. Neither
result substitutes for this correction's 57-method validation.

Corrected source identities:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `inventory_private_ubt_metadata.py` | 34352 | `958429d7f603753fdae15d1c9343fb38f18b85c8db10e62ff42d80f9abcf9153` |
| `run_isolated_baseline.py` | 141071 | `34a0f6527053386e33e0116d5da80eab16d616e726b193dbe4c89f1003936a3d` |
| `test_carla_private_ubt_metadata_inventory.py` | 43098 | `0e7afc194260f79e8774eb70f35d8c9c6ed0095e2b3850c579115de6452127bb` |
| `isolated_build_task.py` (unchanged) | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |
| `ue_private_link_ubt.py` (unchanged) | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |

The coordinator owns registration of the new exact runner/task pair after
independent acceptance. The 246-member/726-ancestor/1944-HEAD seed set
remains a proposal; capture authority remains 14/41/82. No NuGet.Config
contents or SDK seeds were read, the 39th call remains unauthorized, and
no real capture or build evidence is claimed by these synthetic results.

## Publication and Accounting Correction After Review 46dd896

Independent rereview `46dd896c0ff460a37feb77715aff34c3324c8c54` closed the
original raw-binding and deadline P2s at `f9b312d`, then found a new
publication P2 and an inspection-bound accounting P3. This correction
preserves the earlier closures and remains subject to exact-byte
independent rereview before integration or capture. Whole T7.5/closure/
private-DLL/link remains INCOMPLETE.

Before changing publication, two complete synthetic-entry regressions
reproduced the review findings against the ordinary rename implementation:
an existing final sentinel was overwritten, and a substituted pending
symlink became the final receipt. That four-method development run exited
1 with two expected publication failures and two passing inspection-cap
tests, zero errors/skips, in 5.374 seconds. It is defect reproduction,
not a passing correction run.

The coordinator approved the exact unnamed-inode boundary in
`msg_7e02105e760d`: standard Python/Linux filesystem APIs only, fixed
names and the held owned attempt directory FD, no new shared API,
binding, capability, source root, process or execution permission.
The candidate now has no replaceable named pending leaf. Creation is:

```text
os.open(".", O_TMPFILE | O_RDWR | O_CLOEXEC, 0600, dir_fd=held_attempt_fd)
```

The FD remains open through writing, bounded byte verification and
publication/readback. The code requires a private empty regular inode
owned by the invoking uid/gid with nlink zero, writes only bounded result
JSON, flushes it, and checks stable device/inode/type/mode/ownership/size/
mtime/ctime plus exact bytes. Before and after staging, any object at
`inventory-result.pending` refuses success without opening, unlinking or
modifying that object.

The sole success publication operation is:

```text
os.link("/proc/self/fd/<internally-held-candidate-fd>",
        "inventory-result.json",
        dst_dir_fd=the_same_held_attempt_fd,
        follow_symlinks=True)
```

This uses Linux's proc-self-FD linkat alternative. Destination creation
has actual atomic no-replace semantics: an existing final regular file or
symlink returns EEXIST instead of being replaced. Source identity comes
from the internally held unnamed inode rather than a named pending
lookup. After publication, the final no-follow metadata must match the
pinned candidate, with the sole link-count transition zero to one and
exact stable bytes. Two reads each request at most the serialized length;
metadata checks detect size drift without an extra EOF byte probe.
Parent pins and the original absolute deadline remain checked across
these bounded stages and acceptance.

There is no rename/replace or named-candidate fallback. Unsupported
O_TMPFILE, proc-FD, link or filesystem behavior is INCOMPLETE. The real
bounded temporary-filesystem positive case passed with matching candidate
and destination device/inode/bytes and nlink one. Real-kernel collision
tests preserved preexisting final file and symlink inodes/bytes and all
symlink targets. This proves those fixture operations on the test
filesystem, not support or a successful capture on the future attempt
filesystem.

Failure handling is fixed-name and exclusive/no-follow. The ordinary
failure receipt remains `inventory-result.json` when absent; if it
conflicts or post-link verification fails, the only alternative is
`inventory-result.failure.json`. Any failure marker, of any type,
invalidates success. A leftover candidate-looking JSON must never be
accepted solely from its internal CAPTURED status. Both fixed destinations
conflicting means no third report is created: existing bytes/inodes and
targets remain untouched and bounded in-memory facts identify that no
new failure path was available. A candidate is closed before failure
files are attempted; uncertain candidate closure conservatively retains
only in-memory failure facts rather than risking a third live inode.
Returned status, selected failure path, errors, already-proven cleanup
and raw exits remain explicit. No foreign pending/final/failure leaf is
deleted. Candidate/failure allocation stays within the original two-JSON
inode/headroom bound.

The receipt now records `publication_protocol=UNNAMED_FD_LINK_NOREPLACE_V1`
and `publication_failure_path`. Publication reads reserve 8 MiB/two read
operations inside the same existing I/O ledger before JSON serialization.
They are conservatively reserved, not added afterward to the frozen
`completed_read_bytes` field. That field remains only explicit adapter/
raw-reparse completed measurements, not a complete observed ledger of
unadapted helper or publication reads. No deadline or transport/hash/
JSON/file budget is renewed.

For P3, metadata-only before/after inspection serialization is explicitly
bounded to MAX_JSON (4 MiB) before writing, with the original deadline
checked around the segment. Both actual unadapted inspection identity
calls now explicitly pass `limit=MAX_JSON`, with the same deadline.
The normal `metadata_only=False` write/hash path retains its old behavior.
Direct call wrappers in the full synthetic capture observe exactly these
two configured limits and their actual serialized sizes; oversized
serialization is rejected before creating the phase file or hashing it.
No reservation or JSON limit was increased.

Accounting history is retained accurately. The independent f9b312d
diagnostic measured 5,990,451 explicit completed bytes
(5,847,091 adapter bytes plus 143,360 raw-reparse bytes), while observing
154 unadapted segments including two configured 8-GiB inspection hashes.
The 42 final-parser loader segments were correctly bounded by MAX_JSON.
The review's first instrumentation process exited 1 after Mock
side-effect stack frames polluted classification; its second direct
wrapper process also exited 1 because the claimed per-segment 4-MiB
assertion was false. Neither failed diagnosis is a pass or an exhaustion
finding. The measurements and reservations above describe their exact
historical revision, not a fabricated current complete read total.

The old planned 15-method final-link run still remains INCOMPLETE after
exit 137/nine progress dots, with no summary or established cause. It was
not reinterpreted as a pass/product OOM and was not blindly repeated.
The prior rereview's 57-method/zero-skip result was 30.370 seconds; it is
separate from this correction's tests.

Current focused regressions cover actual unchanged publication, real
file/symlink no-replace collisions introduced at publication, introduced
pending regular/symlink objects, pinned candidate byte/inode substitution,
existing/late failure markers, repeated no-overwrite attempts, unsupported
filesystem operations, post-link error/deadline failure-marker outcomes,
and exact configured inspection serialization/hash caps. They use actual
complete entry/persistence functions and real filesystem link operations,
with only bounded protocol transports substituted. The previous three
raw/source-deadline triggers, default PLAN_ONLY, no-mount/never-started
cleanup, legacy extraction and stream bounds remain in the focused
combination. No actual Docker/socket/image/HEAD/copy/create/start/remove,
SDK/package content/evaluation, .NET/UE/compiler/link/target/GPU,
installation or system mutation was performed.

Final exact-byte combination: **69 methods, 0 skips, 0 failures,
0 errors, 57.200 seconds, exit 0**. It contains the previous focused
57 methods plus 12 publication/accounting methods. The earlier
11-method publication run passed in 24.405 seconds, and an intermediate
69-method run passed in 55.670 seconds before the final candidate read
loop was tightened to avoid an unnecessary EOF probe. Those overlapping
runs are not added to the final method count. The final positive case
also instruments actual FD read requests to prove each verification pass
stays within the serialized length.

Final command, preserving tighter inherited limits:

```sh
timeout 100s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD \
  python3 -I -B -S -c 'import json,os,resource,sys,time,unittest;os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,ceiling in ((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,75),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind);bound=min([ceiling]+[value for value in(soft,hard) if value!=resource.RLIM_INFINITY]);resource.setrlimit(kind,(bound,bound))
sys.path.insert(0,"tests");names=["test_carla_private_ubt_metadata_inventory","test_carla_isolated_build.ImageBuiltinTarTests","test_carla_private_link_ubt.PackageMetadataTests","test_carla_private_link_ubt.SharedImageStreamTests"];suite=unittest.defaultTestLoader.loadTestsFromNames(names);print(json.dumps({"planned_methods":suite.countTestCases(),"modules":names,"affinity":sorted(os.sched_getaffinity(0)),"limits":{str(k):resource.getrlimit(k)for k in(resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)}}),flush=True);started=time.monotonic();result=unittest.TextTestRunner(verbosity=1).run(suite);print(json.dumps({"actual_methods":result.testsRun,"skips":len(result.skipped),"failures":len(result.failures),"errors":len(result.errors),"elapsed_seconds":round(time.monotonic()-started,3)}),flush=True);sys.exit(not result.wasSuccessful())'
```

Observed limits were affinity `[0,1]`, AS 1 GiB, CPU 75 seconds, core
zero, file 16 MiB. Inert Python fixture children retain their existing
tighter child controls and reaping checks. There was no resource-exhaustion
workload or repeated interrupted final-link harness.

Corrected source identities:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `inventory_private_ubt_metadata.py` | 39647 | `9c567943a14f3bcd5e9713b540be884d2ab27816da99e9a0adf6470c856a5886` |
| `run_isolated_baseline.py` | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| `test_carla_private_ubt_metadata_inventory.py` | 59513 | `5bdfeaa16f205a575ecbcd94d8484d79cced1222715cf356cfe99f7895e9b8ff` |
| `isolated_build_task.py` (unchanged) | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |
| `ue_private_link_ubt.py` (unchanged) | 80236 | `3a352078448a4f4f492d7b56a5692296866eb1f24c485bd9d15b668ffde0a832` |

Only entry/runner/focused tests/this report changed. Task/private helper/
E3/catalog/diagnostic registry/root main and previous evidence were not
edited. Current copy authority remains 14/41/82; the 246-member seed set,
SDK seeds, NuGet.Config contents and 39th call remain outside authority.
There is no crash-durability, atomic-time or defense-against-unbounded
concurrent namespace mutation claim beyond the actual bounded observations.

## Normal Candidate-Close Tail Correction

Independent review `dca4da070d28fa5519391a7ab26d00f7225011c4` confirmed the
earlier raw-binding, source-deadline, no-replace/candidate-binding and
inspection-JSON-cap corrections at `1f2ee31`, but found a synchronous
normal-close tail not covered by the final guards. The candidate context
could close normally, create a fixed failure marker or advance the clock
before returning, then the entry returned success without another guard.
The review's 69-method/55.528-second pass and two defect repros/3.633-second
result describe that older candidate; they are not correction passes.

This narrow correction adds six production lines after successful exit
from `_result_candidate` and before success return. It rechecks the same
held parent FD and directory pins, fixed pending/failure absence, and the
same original absolute deadline. Refusal uses the existing exclusive
fixed failure-facts branch with the candidate already closed. There is
no new hash, proof replay, capture, report target, framework, API, I/O
allowance or time budget. The approved unnamed FD publisher and
`_CandidateCloseUncertain` memory-only refusal path are unchanged.

The two new complete-entry regressions use actual Linux anonymous
candidate creation/link and a wrapper that first calls the actual
candidate `os.close` successfully. Only afterward does it either
exclusively create the fixed failure marker or set clock 121 with the
original deadline 120. Both return INCOMPLETE, preserving cleaned=true,
all fourteen recorded synthetic copy raw-zero exits and truthful selected
failure paths. The injected marker's exact bytes/inode remain unchanged
when both report destinations conflict. The expiry case writes the
existing exclusive failure marker, whose body matches the returned
failure outcome. Each leaves only the two fixed report names, no third
JSON inode. The prior candidate-looking final is not accepted by its
internal status alone.

No runner/task/private helper, shared parser, catalog, registry, main
source or previous evidence changed. The earlier no-crash-durability,
no-atomic-time and bounded namespace-observation limits still apply.
Existing old exit137 evidence remains INCOMPLETE/cause unknown and was
not reinterpreted or blindly rerun.

Final exact-revision validation: **22 methods, 0 skips, 0 failures,
0 errors, 37.892 seconds, exit 0**. The selection includes all fourteen
publication/accounting methods, the three original raw/source-deadline
triggers, both default PLAN_ONLY checks, unchanged capture, and the
never-started/identity/deadline cleanup constraints. The earlier
three-method run of the two new close-tail cases and the actual positive
publication also passed in 5.450 seconds; it overlaps the 22 methods and
is not added to that count. No broad proof suite was repeated.

Actual final command:

```sh
timeout 90s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD \
  python3 -I -B -S -c 'import json,os,resource,sys,time,unittest;os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,ceiling in ((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,60),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind);bound=min([ceiling]+[value for value in(soft,hard) if value!=resource.RLIM_INFINITY]);resource.setrlimit(kind,(bound,bound))
sys.path.insert(0,"tests");prefix="test_carla_private_ubt_metadata_inventory.";names=[prefix+"MetadataPublicationTests",prefix+"MetadataReviewRegressionTests.test_resealed_different_raw_payload_is_rejected_by_actual_helper",prefix+"MetadataReviewRegressionTests.test_retained_and_parser_split_fails_complete_entry_after_cleanup",prefix+"MetadataReviewRegressionTests.test_original_deadline_expires_during_final_source_seals_after_successful_cleanup",prefix+"MetadataInventoryTests.test_default_plan_has_no_transport_snapshot_or_filesystem_side_effect",prefix+"MetadataInventoryTests.test_no_argument_entrypoint_prints_plan_without_capture",prefix+"MetadataInventoryTests.test_previously_started_running_and_identity_drift_never_remove",prefix+"MetadataInventoryTests.test_single_deadline_cannot_be_renewed_for_copy_or_cleanup",prefix+"MetadataInventoryTests.test_capture_reuses_real_collectors_and_seals_original_streams_without_start"];suite=unittest.defaultTestLoader.loadTestsFromNames(names);print(json.dumps({"planned_methods":suite.countTestCases(),"names":names,"affinity":sorted(os.sched_getaffinity(0)),"limits":{str(k):resource.getrlimit(k)for k in(resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)}}),flush=True);started=time.monotonic();result=unittest.TextTestRunner(verbosity=1).run(suite);print(json.dumps({"actual_methods":result.testsRun,"skips":len(result.skipped),"failures":len(result.failures),"errors":len(result.errors),"elapsed_seconds":round(time.monotonic()-started,3)}),flush=True);sys.exit(not result.wasSuccessful())'
```

Observed limits were affinity `[0,1]`, AS 1 GiB, CPU 60 seconds, core zero
and file 16 MiB, preserving tighter inherited limits. These are synthetic
protocol and bounded temporary-filesystem tests, not metadata capture or
closure/build proof.

Exact corrected identities:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `inventory_private_ubt_metadata.py` | 40000 | `bdc05af9b347ec2732f3ae1ca310706ba5db4a3ad93e722ec8e6a36236612e8a` |
| `test_carla_private_ubt_metadata_inventory.py` | 62904 | `7f2c36fb77d13cc11cfad45aa3f2db583c8b1db42421b8f86172eb64305e3d1d` |
| `run_isolated_baseline.py` (unchanged) | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| `isolated_build_task.py` (unchanged) | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |

Whole T7.5/closure/private DLL/link remains INCOMPLETE. Current authority
is still 14/41/82; no actual capture, Docker/socket, SDK/NuGet/39th call,
.NET/UE/compiler/link/target/GPU or integration was performed. Exact-byte
independent rereview remains required before integration or capture.

## Final Leaf Rebinding After Normal Close

Rereview `04fe11b27a8667c41bb2538bc8510aab5eb2a3c3` closed the previous
normal-close marker/deadline triggers at `7ae79ab`, but found that the
actual final leaf was not rebound after that same synchronous close.
Its 22-method/43.444-second pass and four direct cases/9.084 seconds are
historical reviewer evidence, not this correction's passing validation.

This correction adds three production lines to the existing after-close
guard block. It performs a no-follow stat of only the fixed
`inventory-result.json` through the same held parent FD and compares
the existing complete `_candidate_state` with the verified `published`
snapshot saved inside the candidate context. That comparison includes
device/inode, regular-file type/mode, uid/gid, size, nlink, mtime and ctime;
it is not inode-only and remains effective when an inode number is reused.
Missing, replaced or symlink final evidence refuses success via the
existing exclusive fixed failure-facts path. No body is reread or hashed,
and no path, API, report inode, hash/capture/time allowance or publisher
behavior is added.

The two new complete-entry regressions first close the actual Linux
candidate FD normally, then inject one synchronous regular-file
replacement or symlink replacement of the fixed final. Both return
INCOMPLETE, keep cleaned=true and all fourteen recorded synthetic copy
raw-zero exits, preserve foreign bytes/inodes and symlink targets, and
write only the existing fixed failure marker. The marker body matches
the returned failure facts and the report-name count stays two.
Previous pending/failure/pins/deadline checks and the close-uncertain
memory-only path remain unchanged.

Final exact-revision result: **24 methods, 0 skips, 0 failures, 0 errors,
41.385 seconds, exit 0**. This focused selection includes all sixteen
publication/accounting methods, the three original raw/source-deadline
triggers, PLAN_ONLY checks, unchanged capture and cleanup constraints.
The earlier five-method run of both new replacements, the old marker/
clock tails and valid publication passed in 9.202 seconds; it overlaps
the 24 and is not added to the method count.

Actual final command:

```sh
timeout 90s env -u LD_LIBRARY_PATH -u LD_DEBUG -u LD_DEBUG_OUTPUT -u LD_AUDIT -u LD_PRELOAD \
  python3 -I -B -S -c 'import json,os,resource,sys,time,unittest;os.sched_setaffinity(0,sorted(os.sched_getaffinity(0))[:2])
for kind,ceiling in ((resource.RLIMIT_AS,1073741824),(resource.RLIMIT_CPU,60),(resource.RLIMIT_CORE,0),(resource.RLIMIT_FSIZE,16777216)):
 soft,hard=resource.getrlimit(kind);bound=min([ceiling]+[value for value in(soft,hard) if value!=resource.RLIM_INFINITY]);resource.setrlimit(kind,(bound,bound))
sys.path.insert(0,"tests");prefix="test_carla_private_ubt_metadata_inventory.";names=[prefix+"MetadataPublicationTests",prefix+"MetadataReviewRegressionTests.test_resealed_different_raw_payload_is_rejected_by_actual_helper",prefix+"MetadataReviewRegressionTests.test_retained_and_parser_split_fails_complete_entry_after_cleanup",prefix+"MetadataReviewRegressionTests.test_original_deadline_expires_during_final_source_seals_after_successful_cleanup",prefix+"MetadataInventoryTests.test_default_plan_has_no_transport_snapshot_or_filesystem_side_effect",prefix+"MetadataInventoryTests.test_no_argument_entrypoint_prints_plan_without_capture",prefix+"MetadataInventoryTests.test_previously_started_running_and_identity_drift_never_remove",prefix+"MetadataInventoryTests.test_single_deadline_cannot_be_renewed_for_copy_or_cleanup",prefix+"MetadataInventoryTests.test_capture_reuses_real_collectors_and_seals_original_streams_without_start"];suite=unittest.defaultTestLoader.loadTestsFromNames(names);print(json.dumps({"planned_methods":suite.countTestCases(),"names":names,"affinity":sorted(os.sched_getaffinity(0)),"limits":{str(k):resource.getrlimit(k)for k in(resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)}}),flush=True);started=time.monotonic();result=unittest.TextTestRunner(verbosity=1).run(suite);print(json.dumps({"actual_methods":result.testsRun,"skips":len(result.skipped),"failures":len(result.failures),"errors":len(result.errors),"elapsed_seconds":round(time.monotonic()-started,3)}),flush=True);sys.exit(not result.wasSuccessful())'
```

Observed affinity `[0,1]`, AS 1 GiB, CPU 60 seconds, core zero and file
16 MiB preserve tighter inherited limits. These are synthetic protocol
and bounded real temporary-filesystem tests. No actual capture, Docker/
socket, SDK/NuGet content, .NET/UE/compiler/link/target/GPU, installation
or system mutation was performed. No broad or old interrupted harness
was rerun; old exit137 remains INCOMPLETE/cause unknown.

Exact corrected identities:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `inventory_private_ubt_metadata.py` | 40264 | `691c9681b534dae9147d106face4a171813ac08a427c8d1fd42f6ae641b8fe8d` |
| `test_carla_private_ubt_metadata_inventory.py` | 65777 | `b5bad3f0c2e0950d66392dc1f431bcc74d02c772ce7407ab583bb3e33723a8e1` |
| `run_isolated_baseline.py` (unchanged) | 141477 | `f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883` |
| `isolated_build_task.py` (unchanged) | 69241 | `c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451` |

Only the entry, focused tests and this report changed. Current authority
is still 14/41/82 with no SDK seeds/NuGet/39th call. Whole T7.5/closure/
private DLL/link remains INCOMPLETE. The bounded-observation limitations
and need for exact-byte independent rereview before integration or capture
are unchanged.
