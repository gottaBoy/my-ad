# T7 Fixed Final-Link Implementation

This is implementation and synthetic fixture evidence, not a real UE link result.
Work is isolated from E5 and main. The reviewed main dependencies through
`098f8ea` were merged into this branch as `98f6d98`; no E1/E3 helper or static
treatment catalog is changed by the T7 implementation.

## Fixed Workflow

`ue-gbh-compile-link-20261205` removes only the terminal `-NoLink` from the
reviewed UBT argv. It inherits the same pinned image, isolation, 2 CPU/jobs,
32 GiB memory/swap, pids 512, core 0, 2 TiB fsize, 4-hour task/host deadline,
disk monitor, header tar bounds, log/evidence/JSON/hash limits and false runtime
scope. Old profiles and default helper calls retain their existing behavior.

The preparation CLI accepts the one explicit link enumeration. Its schema 3 is
exactly schema 2 plus `execution_profile` set to that enumeration; `profile`
remains the frozen compile-only treatment. The same 17 treated files, macros,
marker and catalog apply. Before scanning, preparation omits only the exact
CarlaUnreal executable and `.target` receipt in addition to existing omissions;
their reasons enter selection/cache policy. Base/effective manifests are new and
truthful. The link runner rejects schema 1/2, incorrect mappings, prior attempts,
and before-inventory final products. It cannot reuse E5's schema 2 or used input.

The adjacent, no-CLI `ue_final_link_evidence.py` is copied and sealed beside the
existing readonly task package. It requires actual six-TU/PCH proof, real UBT and
container exit 0, a new ARM64 ELF and matching target receipt. It supports one
unique inventoried final clang++ response and exact retained UBT invocation.
One controlled replay changes only final output and adds fixed lld map/cref/trace
diagnostics. The approved T7.5 allowance is 38 derived/proof/bootstrap invocations:
36 E3, one link replay and one offline dotnet build, plus the existing primary
UBT invocation. All descendants share the original four hours, pids, CPU and
memory limits. Private sources/tool outputs and selected/link products share
16 GiB; the count is not a bound on individual MSBuild descendant processes.

The host reconstructs original/derived argv, reparses response inputs, rehashes
retained files and snapshot objects/archives, checks the real exit, parses ELF
architecture/symbol/version/DT_NEEDED data, and binds thread providers to the
cross-reference map and exact input trace. The replay ELF must be byte-identical
to the newly generated UBT ELF. Ignored unresolved symbols, plugin/config flags,
unknown response/script/input forms, unsafe paths and changed tools fail.
Failures retain raw link exit metadata and bounded logs/partial products.
Only complete proof can yield `LINK_PASS_PARTIAL`; source-to-binary remains
UNKNOWN, full-action binding false, bridge NOT_IMPLEMENTED and runtime flags false.

The initial supported link form is intentionally narrow: GNU clang driver
responses, explicit canonical snapshot input paths, regular AArch64 ELF objects
or ordinary archives, and the exact safe flag set in the helper. Generic `-l`
resolution, linker scripts and implicit/unsealed inputs have no acceptance
fallback. The two approved image archive paths have independent host input
copies and task verification against actual immutable image files; the host
does not substitute its `/usr` for image authority.

## Private Bootstrap Checkpoint

`ue_private_link_ubt.py` is an adjacent no-CLI helper copied/sealed with its fixed
JSON catalog and default-whitespace patch. Only the link profile may select its
new `/output/private-ubt/bin/UnrealBuildTool.dll`; old commands remain unchanged.
The fixed offline invocation uses `dotnet build --no-restore --configuration
Development --maxcpucount:2 --nologo` on the copied project. The helper records
original inputs, proposed source bytes, actual process exit/logs, copied source
identities and generated DLL/deps/runtimeconfig/shared assembly identities.
Host validation reconstructs the proposal and closure, verifies copied sources
and original sources, rejects probing/native runtime fallback, and checks both
new generated and sealed bin layouts. It accepts no preexisting private tree.

The exact source proposal changes only LinuxToolChain strict unresolved policy
and direct clang action, UEBuildTarget post-build script suppression, and private
EpicGames.Build root/private-DLL discovery. Root discovery binds the real
`/workspace/unreal-engine/Engine/Build/Build.version` and rejects root overrides;
child metadata/dynamic compilation resolves the same private DLL. The third
source is honestly labelled dependency snapshot, with no fabricated Git blob.

| Source | Base Bytes / SHA256 | Treated Bytes / SHA256 |
| --- | --- | --- |
| LinuxToolChain.cs | 71692 / `c4f4fa7eb912e23584332c4ddba50d4a41d2ff8cffed020af097f22e7ebe484b` | 70054 / `61cda997ab56f98bb08b17c4a11c829970ccd7568036329530bc018c8edc9f9d` |
| UEBuildTarget.cs | 245762 / `e79283ceb59a467c1f9b8e9041b97010f77772f660af469b38f443bb2a12aa6c` | 244906 / `061ce3221cefaa2550314f5157383b80caab94b3d6c6843647530f5ea8bde83b` |
| Shared/EpicGames.Build/Unreal.cs | 20024 / `4e9d99ec9e8393d4d1fc4a3d2aced86742cdf1eaaffbcf65db945a199e9e7135` | 17637 / `8289cab6a0d3a4dc94e95a3822b05f07536d1a7addc94a0a2db7da60ccc2345c` |

Catalog: 1615 bytes, SHA256
`2968281bce4dd40c8b151596ba7adf8a0a129f233a799df5eab6004029848422`.
Patch: 10884 bytes, SHA256
`c60f109dcfed1cedaaccf1bd091fd82ad2d13b25410142960d351560409dd990`.
A bounded read of all three actual base sources (337478 bytes) verified every
base/treated hash and exact generated patch; no source was applied or compiled.

The host adds stopped-container streams only for exact
`/usr/lib/llvm-18/lib/libc++.a` and `libc++abi.a`. Across the builtin header and
both archive streams, one shared deadline/budget enforces 120 seconds,
160 MiB serialized, 16 MiB metadata/padding/trailer, 64 KiB per PAX,
16384 physical/logical entries and 128 MiB payload. Headers retain 8 MiB per
file; an archive must be one regular exact basename with no extra directory
layer, links or special entries. Sorted full-path manifests bind private
readonly copies. Task validation hashes actual image archives while host
validation hashes its own retained copies. File, manifest, helper and image
identity drift fails.

This checkpoint deliberately refuses external package folders, unresolved source
items/globs, executable MSBuild targets/imports and ambient Directory.Build files
before starting the bootstrap. It is structural implementation, not a claim
that the real projects already satisfy this gate. The exact transitive assets
union and a separately approved/readable package cohort remain required;
the preliminary single-UBT assets observation is not the complete union.

## Declared Assets Union

The approved metadata freeze is
`config/carla/private-link-ubt-assets-20261205.json`: 824466 bytes, SHA256
`35ad8f17e6367c4c482382e0f7ddaeae1624ee811504345ad511de733ac7e082`.
It is not packaged as an execution input, does not authorize bootstrap, and
retains `DECLARED_ASSET_UNION_INCOMPLETE` / `build_authorized=false`.

The recursive traversal follows both source ProjectReference and assets
project/restore edges. It reaches 11 projects, including EpicGames.MsBuild and
EpicGames.Oodle beyond the eight direct shared references; 46 csproj/assets/
generated-import/local-import files total 1052163 bytes read and 1052163 bytes
rehashed. This phase caps unique metadata reads at 4 MiB, 256 files, 64 projects,
32768 listed package files and the original JSON/time bounds. Package contents,
implicit SDK files, source globs and binary references were not scanned.
It freezes 123 distinct package ID/version identities, all 4094 listed paths,
1139 requested role records and 75 source/assets parent edges. Placeholder
`_._` entries are explicitly distinguished from actual package files.

The manifest preserves every source metadata identity, package content-hash
declaration, source assets, framework/target, compile/runtime/resource/build/
runtimeTargets/generated-import role and its metadata. Duplicate or colliding
package/files, escaping paths, unlisted used assets, unknown roles, malformed
RID references, mismatched project identities, JSON numeric forgery, links,
late content drift and research budget exhaustion reject the freeze. Unknown
property/import evaluation, tasks, source items, RID graphs and image SDK inputs
remain explicit incomplete diagnostics and cannot enable bootstrap.

There are 14 unique unread package `.props`/`.targets` imports, 139 unresolved
runtime-target role records, 55 unresolved source-item diagnostics and 18
unevaluated property diagnostics. Declared packages are under
`/root/.nuget/packages/`; exact metadata shows `/root` owned by uid/gid 0 with
mode 0700, and `/home/my/.nuget` and `/home/my/.nuget/packages` do not exist.
No root cache was followed, read or chmodded. Existence/readability/content in
the pinned image is still unknown. The exact image SDK graph declaration is
`/usr/share/dotnet/sdk/8.0.425/PortableRuntimeIdentifierGraph.json`; the host copy
is not image authority.

The approved metadata-only implementation is limited to the 14 frozen import
paths, with exact integer indices 0 through 13 and no new CLI. Controlled
stopped-container copies accept only one regular basename, and map it to
`input/private-ubt-package-metadata/<lowerID>/<version>/<relative>`.
The task consumes readonly copies and never reads image `/root`. Full retained
before/after inspect JSON binds pinned image, full container ID, unchanged
fresh state and no source-overlapping mounts. Independent host reconstruction
checks copied content, complete file set, manifest and inspection identities.
Its 64 KiB/file and 1 MiB incremental payload share the existing 160 MiB raw,
16 MiB metadata, 128 MiB payload, 16384 entries and 120 seconds across all
streams. Raw copy exits, stderr and partial files survive failure.

Parent authority uses fixed read-only HEAD requests on the existing
`unix:///var/run/docker.sock`, for exactly 41 canonical source ancestor paths
before/after copying (82 requests maximum). No trailing slash or `/.` coercion
is accepted. Raw headers cap at 16 KiB, decoded stat at 8 KiB; request, response
and retained stat bytes count toward the same raw/metadata limits and sampled
monitor. The parser requires HTTP 200, no body/chunk/redirect, strict duplicate
keys/headers/base64/types, expected basename, empty LinkTarget and Go ModeDir
without symlink/special bits. It records exact raw request/response/stat bytes.
The narrow reviewed daemon semantic cohort is Docker/27.5.1 (linux), API
headers 1.44 through 1.47; absent/other versions are explicitly incomplete,
not automatically trusted. This proves bounded stable directory metadata on
the fixed fresh immutable container, not inode/device/ctime identity, an
atomic snapshot or protection against concurrent privileged daemon mutation.

The portable manifest has exactly schema/profile/status/declaration/image ID/
container ID/source root/inspection identities/sorted file rows plus fixed
`parent_evidence` descriptor. It serializes no local root. The separate parent
record contains exact before/after raw HEAD evidence and must reparse identically.
Complete file sealing also checks directory and already-hashed file metadata
after the walk, rejecting observed late additions/replacements/contents drift.

Copied XML remains declarative only. UTF-8, byte/node bounds, DTD/entity,
property-function, task/target, unknown property and outside-cohort import
checks run without MSBuild evaluation. No package assets relocation or imported
XML execution is enabled. Any new import needs a reviewed version.
Full source/SDK/package closure and explicit original-to-treated assets/import
relocation remain prerequisites for real bootstrap.

## Shared Failure Retention

The coordinator's scaled P2 reproduction exposed that link failure cleanup
counted selected outputs but omitted the private tree. The link helper now
counts both protected trees before allocating its remaining bulk allowance.
The task adds one combined cleanup after all controlled descendants are reaped,
covering private, selected and link roots together. It preserves raw exits and
essential failure records first, then complete validated stage provenance,
and trims only unsealed failed bulk. Actual sealed private source/bin/generated
output records and build logs remain intact; later unsealed private temporary
files do not gain protection merely by sharing that directory.

Unvalidated stage success seals are removed. The original failure and raw return
codes remain, and impossible mandatory capacity is an explicit incomplete
retention result after unsealed bulk is truncated, never a bounded claim.
The final walk checks observed file/directory drift; the host independently
recounts a claimed bounded failed result. Selected evidence's original API is
unchanged. Bootstrap and E3 partial cleanup cannot each spend a fresh 16 GiB.
Private/bootstrap/selected/link evidence also shares one 600 GiB hash allowance
and the original task deadline, while original inventory/old-profile behavior
is retained.

The host handles a hard OOM/monitor kill or missing task-finally report only
after preserved no-follow attempt pins, exact owned stopped inspection and
full-ID removal response are confirmed. Uncertain stop/removal/ancestry means
INCOMPLETE with no truncation, unlink or rename. One cleanup episode shares the
remaining original host time/hash allowance and a bounded traversal counter;
it does not renew a budget per stage. If task cleanup already completed, the
host performs a validated read-only recount.

Where bounded revalidation succeeds, existing private/selected seals and all
referenced stage bytes remain unchanged. Otherwise the private proof is copied
exclusively, no-follow and byte-for-byte to fixed
`private-ubt/failed-private-ubt-provenance.json`, measured again, and only then
removed from its old success-name entry. Existing backup files/links refuse
the operation. The host records verification INCOMPLETE, the original descriptor,
backup identity and reason; it cannot upgrade prior proof into current success.
Proof path maps must fit the fixed Programs source/bin/generated layout before
they can select protected bytes. A malformed map preserves the entire fixed
private tree instead of authorizing arbitrary paths or silent provenance loss.
Mandatory capacity overflow and post-cleanup recount drift stay explicitly
incomplete, with actual read-only totals where remaining bounds permit them.
Missing child exits remain UNKNOWN; actual attach/container/OOM/stopped/removal
evidence remains separate. The fallback cannot grant LINK_PASS_PARTIAL or
promote/reseal an attempt.

## Concrete Current-Cohort Stop

Read-only research used the fixed UE Git HEAD
`5502950e1644fc3863fbd7274150d36c7ff3523c`, limited to selected UBT source,
project files and the bounded transitive metadata described above. No source
was applied or built.
`LinuxToolChain.cs` both emits `--unresolved-symbols=ignore-in-shared-libs`
and executes final linking through `Link-*.link.sh`, including dump commands.
`UEBuildTarget.cs` re-enables project/Rules/plugin post-build scripts after
`-NoLink` is removed. BuildMode's `ActionTypeFilter` selects one enum by equality,
so it cannot retain compile/link/metadata while excluding post-build steps.

The production link preflight therefore explicitly rejects this frozen stock
cohort before UBT. It records the actual incompatible source identity in the
diagnostic and never invents a suppression flag or treats source edits as a new
DLL. The coordinator assigned a private-UBT proposal/build-provenance substep;
that separate cohort needs exact source/DLL seals and review before real use.
The current private bootstrap rejects unresolved real source/resource items
(including the UBT HintPath/Compile declarations) before any build invocation;
external package folders and unsealed SDK/import resolution are additional
independent stops. Metadata availability or XML-copy success cannot bypass them.

The UBT csproj targets net8.0, imports the generated/untracked
`Shared/UnrealEngine.csproj.props`, references eight shared projects directly, and
uses NuGet packages. Its observed 328125-byte `obj/project.assets.json` names
`/root/.nuget/packages/`, `/root/.nuget/NuGet/NuGet.Config` and SDK 8.0.425.
These observations do not prove an accessible offline package closure for uid
1000 or authorize restore/download. Missing or escaping build inputs must remain
INCOMPLETE; no private DLL has been built.

## Verification And Limits

The existing isolated-build module passes 139 methods; the focused T7 module
passes 15 methods and the private bootstrap/archive/union/metadata module passes 54 methods
with zero skips. The final scoped combination
`python3 -m unittest tests.test_carla_isolated_build tests.test_carla_final_link tests.test_carla_private_link_ubt -q`
passes all 208 methods in 45.670 seconds. `git diff --check` and bounded Python
syntax checks pass. Focused T7 tests exercise
synthetic ELF/link protocol success and host checks, mapping/freshness, missing
and forged evidence, ignored-unresolved flags, wrong architecture/tool/output,
tool/input drift, copied isolated imports, raw exits, timeout/log/disk failure and
the concrete stock-cohort rejection. Protocol subprocesses are Python only,
bounded to two affinity CPUs, 1 GiB address space, core 0, 3 CPU seconds, wall/file
limits. Synthetic output is not actual C++/pthread/UE link proof.
Bootstrap fixtures also cover an independently reconstructed synthetic success,
cached-output rejection, original/copied source and output mutations, missing or
forged manifests, external NuGet/unknown MSBuild input refusal, raw failure and
timeout exits, log/disk bounds, managed layout/probing rejection and isolated
adjacent imports. Archive fixtures cover aggregate second-stream bounds, exact
mapping, header/archive size distinction, invalid members and sealed-copy drift.
Union fixtures include assets-only transitive projects, complete declared roles,
unknown imports/RIDs, source identity drift on the first validation call,
escaping/colliding/unlisted assets, missing inputs and all metadata research
bounds. These are synthetic protocol tests, not package availability evidence.
Metadata tests cover exact whitelist, real adjacent loading, strict portable
receipts, first-call copied-tree drift, source parent symlinks/Go modes, HTTP
status/headers/base64/JSON corruption, path/socket injection, fixed socket
timeout/close, exact copy argv and real Python child exit/timeout retention.
Nine focused shared-retention cases cover the scaled P2, compound private/
selected/link exhaustion, failed bootstrap bulk, raw exits, validated provenance,
later unsealed bulk, impossible mandatory capacity and cleanup directory drift.
Ten host-retention methods cover OOM/missing task-finally and monitor kill,
stopped/removal/identity/ancestry failures, exact private drift backup and map
preservation, verified-stage preservation, backup collision/link, malformed
map/mandatory overflow, completed retention, recount mismatches, selected
revalidation and exhausted time/hash/disk/traversal allowances. The integrated
runner also exercises OOM, missing task result and actual sampled monitor
refusal using the synthetic container/link protocol.

Actual T7 execution, final T8 cohort freezing, real private tool bootstrap/provenance,
independent review, root cross-suite integration and diagnostic hash registry
integration remain coordinator gates. No Docker, full preparation, genuine UE
compiler/linker/preprocessor, target, shader, device, runtime or GPU executed.

## Delivery Identities

Scoped implementation commits before the final metadata/retention delta are
`f2d074f` (profile/link workflow), `e667666` (private tool/bootstrap and shared
image archive streams) and `4adbf27` (non-executable declaration freeze).
No main/E5, E1/E3 static source/catalog, canonical runtime proposal or diagnostic
registry file changed here. Coordinator owns the next exact diagnostic pair
revision and independent review before integration/execution.

| Final Source | Bytes | SHA256 |
| --- | --- | --- |
| isolated_build_task.py | 63853 | `b5d8093331fabea8c12cb8913bd4eb9e3b1ade53e1cd15e2797222df1aa49ee1` |
| run_isolated_baseline.py | 124523 | `787b0f131af98bf2191dc488470d0bd14b09a3b6f1a81231cbe9b3b16053e490` |
| ue_private_link_ubt.py | 74730 | `7303e6d00c7358ae5078f5e920f2734fca54229bf37ebb1d83803ac862c0936c` |
| ue_final_link_evidence.py | 43537 | `b0e92a0e5cc03ff58ac5a69d2dc9243a5a158fe0744a9b31a658d51697d414f5` |

Remaining concrete work needs reviewed real image metadata/package availability,
full source item/SDK/package import closure, explicitly frozen assets/import
relocation, actual private tool build/provenance, and any additional observed
link form support. No current result claims these complete or infers actual
std::thread/pthread resolution from synthetic ELF/map fixtures.
