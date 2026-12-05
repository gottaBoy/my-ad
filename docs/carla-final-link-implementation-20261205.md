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
diagnostics; total commands are at most 36 E3 plus one link, with selected/link
products sharing 16 GiB and the existing deadline/disk limits.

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
resolution, linker scripts, implicit/unsealed inputs and image archive paths
have no acceptance fallback. Image inputs require the separately approved exact
two-archive extraction/seal extension, not host `/usr` reads.

## Concrete Current-Cohort Stop

Read-only research used the fixed UE Git HEAD
`5502950e1644fc3863fbd7274150d36c7ff3523c`, limited to selected UBT source,
project files and one small existing assets JSON. No source was applied or built.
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

The UBT csproj targets net8.0, imports the generated/untracked
`Shared/UnrealEngine.csproj.props`, references eight shared projects directly, and
uses NuGet packages. Its observed 328125-byte `obj/project.assets.json` names
`/root/.nuget/packages/`, `/root/.nuget/NuGet/NuGet.Config` and SDK 8.0.425.
These observations do not prove an accessible offline package closure for uid
1000 or authorize restore/download. Missing or escaping build inputs must remain
INCOMPLETE; no private DLL has been built.

## Verification And Limits

The existing isolated-build module passes 139 methods; the focused T7 module
passes 14 methods with zero skips. Focused T7 tests exercise
synthetic ELF/link protocol success and host checks, mapping/freshness, missing
and forged evidence, ignored-unresolved flags, wrong architecture/tool/output,
tool/input drift, copied isolated imports, raw exits, timeout/log/disk failure and
the concrete stock-cohort rejection. Protocol subprocesses are Python only,
bounded to two affinity CPUs, 1 GiB address space, core 0, 3 CPU seconds, wall/file
limits. Synthetic output is not actual C++/pthread/UE link proof.

Actual T7 execution, final T8 cohort freezing, private tool bootstrap/provenance,
independent review, complete module combination and diagnostic hash registry
integration remain coordinator gates. No Docker, full preparation, genuine UE
compiler/linker/preprocessor, target, shader, device, runtime or GPU executed.
