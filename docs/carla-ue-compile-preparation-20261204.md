# E1 fixed compile-only input preparation

Implemented on December 4, 2026, America/New_York, in the isolated
`carla-e1-compile-preparation` checkout from `09c72427bf3355d2530811eec4e785db9f5a9b8a`.
This is preparation code and small-fixture verification. No complete preparation,
Docker, UBT/UHT, UE compiler/preprocessor, runtime, Vulkan/GPU work, installation,
download, or operation on the used build003 snapshot was performed.

## Fixed catalog and source research

`config/carla/ue-compile-only-20261205.json` is a reviewable schema-1 catalog:
18,615 bytes, SHA256
`5663a1a99c2dfde4add82b480fae6cec7e39fd38d2b2f97d7be0c6633427d4ba`.
The helper freezes both that complete byte identity and its canonical JSON content
identity. Changing whitespace, fields, hashes, paths, commit, or schema requires a
reviewed helper/catalog revision.

The catalog's exact 17 `changes` rows contain
`root,path,kind,base,proposal,effective,source`. Each non-null file identity has
`bytes,sha256`. Ten UE source rows and the Carla Target.cs row record their source
repository HEAD, path, HEAD blob, and `working_blob` (the Git blob identity of the
actual selected bytes). The six header rows record only their fixed
`commit,path,blob` origin at
`866f4c431ff3af6ef715850aa0c086093d5fed98`, with null base/proposal identities.
`patches` records the three fixed Git origins and byte identities in G/B/H order.
`vulkan_headers` freezes the 11 declaration-header identities from the committed V
report, under `root,path,identity`; those ORIGINAL declaration files were not read
again for this implementation. `omissions`, `guards`, and `target_insertion`
complete the catalog.

Read exactly the ten selected UE source files and Carla Target.cs from fixed
ORIGINAL to create a small temporary fixture: 780,026 bytes. Six canonical headers
and three proposal patches came from fixed Git objects: 96,473 bytes. The initial
catalog construction read 876,499 bytes; including repeated pinned-object checks
and patch inspection, source research remained below 2 MiB and the 16 MiB bound.
No old inventories, PCH, objects, binaries, or used snapshot were read.

The dirty ORIGINAL `VulkanPipeline.cpp` base remains 139,283 bytes /
`63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952`.
ORIGINAL files, proposal patches, and canonical headers were never rewritten.
Both G/B/H and H/B/G passed default `git apply --check` and `git apply`, with
identical selected outputs. A second replay through the production preparation
functions, using retained temporary base bytes and pinned Git objects, verified
all 17 effective whole-file identities. The four exact guard wrappers and the
352-byte Target.cs insertion match the plan; the service's owner/nonshipping
prerequisite error remains present.

## Interfaces and sealed inputs

`ue_compile_profile.py` uses only the standard library, has no CLI and no
import-time host-source/catalog reads, and loads under `python3 -I -B -S`.
It supplies the contract constants, six `SELECTED_TUS`, 28
`FIXED_EVIDENCE_PATHS`, bounded no-follow `load_catalog(path)`,
`effective_identities(catalog)`, and `vulkan_identities(catalog)`. The identity
APIs return the contract's tuple-keyed dictionaries of `bytes,sha256`.
Malformed JSON structures, duplicate keys, unknown variants, and modified
catalogs raise `ValueError`; filesystem refusal can raise `OSError`.

`prepare_baseline(..., *, profile="control")` preserves existing fixture
parameters. The CLI accepts only `control` and
`ue-gbh-compile-only-20261205`; neither arbitrary roots/catalogs nor overlays or
commands are exposed. The default schema-1 receipt and public validator
signatures remain unchanged.

The fixed profile uses receipt schema 2: the exact schema-1 fields, with
`schema_version=2`, plus `profile`, `compile_input_manifest` and
`compile_overlay`. The original `snapshot_manifest` and `source-identity/*`
remain truthful base-copy records. Before the selected scan it omits exactly
the additional Carla and UE LinuxArm64 C++ cache subtrees. UBT tools, other
selected input, the fixed external libraries, and existing link rules remain.

Preparation first fully verifies the base copy and original identities. It then
checks both patch orders in small disposable selected fixtures, performs the
four guard wrappers and one target insertion, and copies the six pinned headers.
Each effective whole-file identity must equal the frozen catalog.

`compile-input-manifest.jsonl` has the same deterministic depth-first root/path
order as the base stream, with six headers merged into the UE stream. It has no
directories. File fields are exactly `root,path,type,bytes,sha256,origin`;
origins are `ORIGINAL_COPY`, `FIXED_TREATMENT`, or `PINNED_HEADER`.
Symlink rows retain the base row unchanged. The effective set is exactly the
base set plus the six headers, after the pre-scan omissions.

`compile-overlay.json` uses the contract's exact schema-1 fields:
`schema_version,profile,source_commit,catalog,base_manifest,effective_manifest,
omissions,changes`. Its 17 sorted changes use only `SOURCE_TREATMENT`,
`TARGET_DEFINITIONS`, and `PINNED_HEADER`. Nonheader `source` is null;
only headers have `commit,path,blob`. Original source provenance in the catalog
is not copied into these receipt source fields.

Pre-build validation checks every original/base identity and the independently
sealed effective manifest/receipt, hashes effective snapshot bytes, and rejects
extra/missing names. Post-build validation checks originals and all sealed
preparation metadata without requiring the used snapshot to remain pristine.
Fixed ORIGINAL HEADs and the 11 Vulkan identities are also checked during actual
preparation/validation, so drift from the recorded catalog stops the operation.

## Bounds and verification

Added treatment writes, both temporary patch fixtures and their Git rewrites,
headers, patch inputs, metadata, entries, block rounding, and directory overhead
are reserved before copying. `selection` still records the base selected-scan
totals; the fixed extra reserve is recomputed from catalog/limits for budget and
space checks. New operations share the copy deadline and aggregate copy limit.
No-follow ancestor walks, source pins, private permissions, independent inodes,
bounded reads/manifests, source drift rechecks, and growth/reserve checks remain.
Git runs with a private umask and a repository-discovery ceiling, preventing
temporary patches from using an enclosing project repository. Temporary fixture
creation and removal use no-follow parent descriptors.

Focused command:

```text
python3 -m unittest discover -s tests -p 'test_carla*preparation.py'
```

Initial E1 verification passed 55 tests: 37 unchanged old preparation tests and 18 catalog/profile
tests. New negatives cover unknown schema/profile, malformed catalog structures,
commit/blob/content changes, lost/duplicate guards, target conflicts, forged base
or effective origins, missing/changed/symlink headers, extra overlay paths,
pre-scan cache omission, added input budgets, shared deadlines, original drift,
post-build sealed metadata, and enclosing-repository isolation.
The separate real pinned-object replay verifies all 17 catalog identities with
default whitespace checking. `git diff --check` passes.

Read-only resource observation at approximately `2026-12-04T19:27:16Z`
(`2026-12-04T14:27:16-05:00`): `/dev/nvme0n1p2` available
1,010,684,985,344 bytes; RAM total 125,483,392 KiB and available
92,340,076 KiB; swap free 3,518,080 KiB. This is an observation, not a full
selection cost estimate or permission to execute preparation.

Full-source copy cost, actual UBT action/PCH behavior, real UE clang include/type
compatibility, target compile completion, thread linkage, and runtime acceptance
remain unproved. E2/E3 integration and E4 review remain coordinator work.
No actual UE compile PASS is claimed.

## Independent review correction

The independent review at `f0b8886a6860f9a88a675371365a3138209bdb85`
demonstrated P2: ordinary Python dictionary equality accepted overlay
`schema_version=true` as equal to `1`, and effective-row integer-valued float
`bytes` as equal to the expected integer. Its fixtures updated the affected
metadata descriptors, so the malformed values reached validation. This was a
strict metadata type acceptance gap; it did not demonstrate acceptance of
changed treatment bytes.

The correction uses canonical JSON comparisons for schema-2 overlay contents,
effective rows, fixed receipt fields, selection totals, and sealed original
identity values. Schema-2 file descriptors additionally require exact integer
`bytes` and, where present, exact integer `entries`, with the existing bounds.
The schema-1 comparison and descriptor behavior remains unchanged.
Catalog bytes/hashes, the 17 fixed paths and identities, origins, permissions,
resource limits, and public preparation/validator interfaces did not change.

Six added regression methods exercise the two review cases with updated
descriptors, nested overlay numeric types, descriptor bool/float types, equal
float limits/selection totals, and sealed original identity floats. Before the
fix, the four descriptor-updating methods produced eight failing assertions
because validation accepted those malformed fixtures. After the fix, the same
focused command passes 61 tests: 37 existing schema-1 tests and 24 catalog/profile
tests. `git diff --check` passes.

This correction used only repository text and tiny inert fixtures. It performed
no ORIGINAL/build003 operation, complete preparation, UE tool/compiler/
preprocessor execution, Docker, runtime, or GPU work. Independent follow-up
review and integration remain coordinator work.

## Package test import correction

The schema-2 test now imports its shared fixture explicitly from the repository's
`tests` package, without changing `sys.path`. The former top-level sibling import
worked during discovery but failed package-module execution with
`ModuleNotFoundError`, preventing all 24 catalog/profile methods from running.
The author reproduced that failure in the two-module preparation run: 38 tests
reported, including one failed import.

Both supported execution forms now pass all 61 preparation tests:

```text
python3 -B -m unittest discover -s tests -p 'test_carla*preparation.py'
python3 -B -m unittest -q tests.test_carla_isolated_preparation tests.test_carla_ue_compile_preparation
```

`git diff --check` passes. This change touches only the schema-2 test import and
this report; production code, the fixed catalog, and test assertions are
unchanged. The coordinator will rerun the full five-module integration suite.
No actual preparation, ORIGINAL/build003 operation, Docker, or UE execution
was performed.
