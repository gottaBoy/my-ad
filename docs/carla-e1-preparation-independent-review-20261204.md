# E1 Preparation And PCH Contract Review

Reviewed December 4, 2026, America/New_York, on the user-named local DGX Spark.
This is an independent, bounded, read-only implementation assessment.

## Finding: P2 Metadata Type Equality

E1 commit `502a065d317459d2c42accf80b8a29bc3946c0d6` accepts malformed
schema-2 metadata at
`scripts/carla/prepare_isolated_baseline.py:1109-1114`.
`validate_compile_metadata()` compares the parsed overlay and effective rows
with expected dictionaries using ordinary Python equality. Consequently,
`True == 1` and `float(n) == n` bypass the intended exact numeric types.

Two separate tiny temporary preparations reproduced this:

- Change `compile-overlay.json`'s `schema_version` from `1` to `true`, update
  its descriptor, and run full pre-build validation.
- Change a `FIXED_TREATMENT` effective-manifest row's `bytes` to an
  integer-valued float, update the manifest descriptor and corresponding
  overlay descriptor, and run full pre-build validation.

Both returned `ISOLATED_BASELINE_PREPARED` with preparation schema 2.
Only inert temporary fixture files were modified. No actual source or
historical receipt was changed.

This does not demonstrate acceptance of changed treatment bytes, a compile
PASS, or a runtime promotion. It does violate the new strict receipt/manifest
contract and leaves malformed metadata for downstream consumers. Add local,
type-aware validation of the new metadata, including exact integer types,
before comparing it with the frozen expected structure. Canonical JSON
comparison with the expected structure is another suitable local approach.
Add both negative regressions; preserve schema-1 behavior.

## Reviewed E1 Boundaries

The fixed catalog is 18,615 bytes, SHA256
`5663a1a99c2dfde4add82b480fae6cec7e39fd38d2b2f97d7be0c6633427d4ba`.
The helper freezes both its complete bytes and canonical content, exact
17 overlay paths, six selected TUs, and 11 Vulkan-header paths.

Independent Git checks matched all 20 catalog source/blob references.
The six canonical-header and three patch blobs also matched their recorded
bytes/SHA256, reading 96,473 selected Git bytes. This check did not reread
the original engine source files or reproduce the author's patch-order run.

The implementation keeps the original manifest and source identities separate
from effective inputs. The two target-cache omissions occur before descending
into those directories. Non-overlay effective bytes remain bound to the base;
the 11 changed source/rule files and six new headers have frozen identities
and distinct origins. Post-build validation checks originals and metadata
without requiring a used snapshot to remain pristine.

Additional copy/fixture/metadata costs are reserved before copying. Overlay
operations use the copy budget/deadline, bounded Git output, no-follow reads,
private new files, and fixed Git objects. No further concrete issue was found
in the reviewed E1 delta. The author's 55 preparation tests were not rerun.

## PCH And Image-Header Contract

The amendment at `2b50f39` correctly distinguishes explicitly executed derived
PCH producers from unknown UBT PCH provenance. Replaying a producer does not
retroactively establish the original UBT action graph. Producer/consumer
mapping must remain unique and identity-bound; recursive, ambiguous or missing
producers must fail. Consumer replacement must be limited to the recorded
derived PCH argument. The 36-command, 16-GiB derived-output, shared-deadline and
existing resource limits remain acceptance conditions, not evidence already
collected.

The exact dependency-only sysroot prefix normalization is coherent. It must
not become general traversal normalization or apply to executable, command,
source or output paths.

One contract clarification is needed before final E2 extraction review:
amendment lines 81-85 bound regular-file data, entries, manifest and elapsed
time, but do not state a numeric bound for the entire serialized tar stream.
Bound raw transport bytes as well, including metadata, extended headers,
padding and trailers, before a tar parser can allocate or skip them. Define
which metadata formats are rejected, and test oversized metadata and endless
padding/stream cases. This is a pending E2/E3 integration condition, not a
finding against unreviewed extractor code.

Extraction also needs an explicit single `include/` prefix mapping into
`attempt/input/image-builtins`, consistent with `files_root` in amendment
lines 119-121. Host validation must construct identities independently from
sealed inputs; task-reported paths or identities cannot supply that authority.
Complete task-side image-root verification, pre-start input sealing and
deadline/disk monitoring remain required. No actual archive layout, image
file set, producer command or selected compile was observed in this review.

## Narrow Diagnostic Follow-up

Reviewed the diagnostic changes in `46fb291`. Its added `0db625b` helper pair
matches the two committed Git blobs exactly:

- runner: `e8b6570bbb967347b7fdcf1470d432dd7b0dbf6930edf28ba51ac6c480871b34`
- task: `e658afbfb433da5941a4ff238c46037da74ebfde9d368e5200f5dbdd8fc87807`

The AST registry replacement is confined to the temporary empty-SDK fixture.
Production historical rows and environment equality remain intact. The new
compile helpers load lazily for the explicit compile-only profile; this pin
addition introduces no new diagnostic import-time helper dependency.

From an exact temporary export of `46fb291`, these two methods passed with
zero skips:

```text
DiagnosticTests.test_reviewed_helper_pair_with_empty_sdk_root_fails_environment_equality_guard
DiagnosticTests.test_no_source_mounts_and_build_limits_unchanged
```

No additional provenance or diagnostic acceptance broadening was found.

## Scope And Limits

Reads were limited to selected implementation, tests, catalog, contract/docs
and Git objects, within the 16-MiB allowance. Reproductions used tiny inert
temporary roots and `PYTHONDONTWRITEBYTECODE=1`; no full preparation, source
scan, artifact inventory, PCH/object/binary read, Docker, UE tool, compiler,
preprocessor, generated target, loader/driver/GPU, installation, network or
system change ran. Author and main worktrees were not modified.

E2/E3 final implementations and actual execution remain outside this review.
E4 is not complete until the finding and pending integration checks are
closed. Compile-only success must retain `source_to_binary=UNKNOWN`,
`full_action_binding=false`, `thread_start_linkage=UNPROVEN`,
`bridge=NOT_IMPLEMENTED`, and false runtime/product/profile flags.

## Follow-Up: P2 Resolved

Independently reviewed author fix
`d080641554184e5df1d949467e3c1e94d2c6fa9a` on December 4, 2026.
The original finding above remains historical evidence; it is closed by this
fix. No new concrete blocker was found in the scoped numeric-type review.

`prepare_isolated_baseline.py:255-257` now compares canonical JSON values.
The overlay and effective-manifest checks at lines 1115-1127 therefore reject
boolean schema versions and integer-valued float byte counts, even when the
affected descriptors have been updated correctly.

Strict schema-2 descriptors at lines 1070-1082 require exact fields and integer
`bytes`/`entries`. The schema-2-only comparison selected at line 1172 also
protects limits, selection totals, original metadata and final metadata
rechecks. Remaining ordinary equality checks use already type-checked values,
fixed strings, or identities from the unchanged frozen catalog. Schema 1
retains its previous comparison behavior. The catalog and
`ue_compile_profile.py`, including treatment bytes, are unchanged.

Ran eight focused unittest methods with `PYTHONDONTWRITEBYTECODE=1`:

- The original boolean-overlay and float-effective-bytes negatives, including
  updated descriptors.
- The four additional regressions for nested overlay numbers, descriptor
  bool/float types, limits/selection numbers and original metadata numbers.
- Legitimate schema-2 provenance validation.
- The legacy public-validator/post-build-change case.

All eight passed, zero skips, in 6.345 seconds. The full 61-method suite was
not repeated. These were tiny temporary fixtures; no actual preparation,
Docker, UE tool, compiler, preprocessor, runtime or GPU execution occurred.
Author and main implementation files were not modified.

Contract `28c5fea` also supplies the requested tar clarification: 160 MiB raw
transport, 16 MiB aggregate metadata/padding/trailer, 64 KiB per extended
record, bounded physical/logical headers, restricted PAX fields and explicit
archive termination rules. It defines removal of exactly one `include/`
prefix into the fixed host root. This closes the documentation request,
not verification of E2/E3 implementation or actual extraction. Those remain
separate integration gates, as do actual PCH producer and compile evidence.
