# E3 Correction Independent Re-review

Review date: 2026-12-05, Asia/Tokyo. Placement: this machine (local), the
user-named DGX Spark workspace. Exact correction:
`eb99b770ec6b1a98c98cfecf0ba19e1f8bbb88ef`.
The original review remains historical in
[the initial report](carla-ue-compile-evidence-independent-review-20261204.md).

## Findings

**Original macro-scan P2: CLOSED.** The original spliced `#define` and
comment-before-name inputs now fail with the target-macro conflict diagnostic
before any replay starts. Host reconstruction separately rejects resealed
unselected source/header conflicts, rather than depending only on stale hashes
or the selected six macro dumps. No new concrete correctness blocker was found
in the reviewed correction.

**Original raw-exit-retention P2: CLOSED.** Cleanup keeps existing bounded raw
exit bytes before truncating bulk files and reserves the encoded incomplete
record. The exact original scaled layout now retains the raw exit byte for
byte. Compound exhaustion plus exit 7 or `-SIGTERM` keeps the signed exit and a
bounded truthful incomplete record without a success seal.

One historical measurement correction: the literal
`{"kind":"compile","exit":7}` plus LF is **28 bytes**, not 26. Thus the
256-byte derived/128-byte reserve probe retains **100 bulk bytes**, not 102.
Both the original review and author follow-up prose used the incorrect
26/102 figures. Their observed defect and its correction remain valid.
The author regression calculates `256 - 128 - len(raw)` correctly. My first
adapted probe copied the incorrect hard-coded 102, failed that assertion, and
then passed after changing it to the actual byte-length calculation.

**Process-group safety addition: accepted in this scope.** The correction's
`_kill_group` is byte-identical to the guard already committed as `185fd00`.
Its four targeted safety methods pass. No implementation or main change was
made by this review.

## Correction Mechanics

At `scripts/carla/ue_compile_evidence.py:638`, `_directive_lines` now performs
LF/CRLF backslash-newline splicing before comment handling, carries block
comments across physical lines, and masks ordinary/raw literal contents.
This closes both original spellings without letting commented/literal text
inject conditional state. The scan recognizes the directive digraph and
initial BOM; protected macro conditions still use the previous restricted
`_condition` evaluator.

The corrected scanner remains deliberately bounded and incomplete:

- Physical and normalized logical lines have the 1 MiB ceiling; physical
  line count is bounded by `MAX_ENTRIES`, and conditional nesting by 256.
- Known inactive protected-macro defaults remain inactive. An unknown
  potentially active condition does not authorize a conflicting definition
  or undefinition.
- Bare CR, spaced continuations, unterminated comments/literals/raw literals,
  and spliced raw literals fail explicitly. This is not a general C++
  preprocessor or a claim to support arbitrary condition syntax.
- The source and dependency-header regressions cover spliced/commented
  definitions and undefinitions, split names, multiline comments, `%:`,
  BOM, conditional branches, and literal masking. Rejected collection inputs
  have a fail-fast `Popen` mock, so they cannot silently run a compiler.

At lines 963-1015, `_bound_partial` first identifies bounded helper-shaped
exit metadata, validates its exact `kind`/integer-or-null exit schema, and
subtracts mandatory records plus the failure-record reserve before allocating
space to bulk files. Logs precede other bulk products. It no longer spends
the allowance alphabetically on products before preserving raw exits.

At lines 1018-1036, `_failure_bytes` trims only the reason until the complete
schema fits, rejects an impossible minimal record, and `_run` checks capacity
for `MAX_JSON + 36 * 256` before starting a child. At lines 1346-1363 the
collector uses the actual encoded incomplete-record reserve and surfaces
`SELECTED_FAILURE_RETENTION_INCOMPLETE` if retention itself is impossible.
It does not claim that both aggregate bounds and preservation succeeded
when externally reduced caps make mandatory metadata larger than the budget:
bulk is truncated, exits stay intact, and an explicit failure is raised.
The fixed production caps fit the bounded helper-produced metadata.

At lines 950-960, `_kill_group` rejects non-exact integers, PID values at most
one, and the caller's PID/group/session before `killpg`. It does not coerce
mock objects or integer subclasses. `ProcessLookupError` is tolerated;
`PermissionError` remains visible. This numeric guard supplements the
existing trusted `Popen(start_new_session=True)` caller; it is not a general
ownership proof for arbitrary positive PIDs. The correction changes neither
that launch model nor the existing descendant-cleanup policy.

AST-selected source-text comparisons confirmed that `_condition`, `_tokens`,
`_parse`, `_definitions`, `_wrapper_definitions`, `_semantics`,
`_validate_selected_evidence` and `_validate_action` are unchanged from the
reviewed original delivery. No scope/status promotion, catalog change,
additional command path, PCH exception or runtime authorization was added.

## Independent Validation

The original temporary repro script was absent after the intervening
environment restarts. I reconstructed its two exact macro spellings and
250-byte bulk/later-exit layout in a new pinned probe:
`/tmp/carla-e3-correction-independent-review.py`, SHA256
`30f0112404ecce9425f5983d299ede97e5ca3fdf92536ae62f2345bd1369f100`.
It pins the correction helper, tests, report and trusted task helper against
the exact Git commit before import. It modifies only inert temporary files.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-e3-correction-independent-review.py
```

Final result: **3 methods passed in 0.106s, 0 skips, 0 child launches**.
Both macro probes assert rejection, no success descriptor, and
`started_processes=0`. The cleanup probe asserts the exact 28 raw exit
bytes, 100 retained bulk bytes, and 128 total retained bytes before reserving
the remaining 128 for metadata. The initial hard-coded-length failure is
recorded above and is not counted as a passing run.

The selected author regressions were run directly from the settled checkout,
without repeating the full 49:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_unselected_spliced_commented_defines_and_undefs_are_rejected \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_host_reconstructs_unselected_directive_normalization \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_normalized_directives_preserve_inactive_and_unknown_conditions \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_directive_normalization_has_explicit_bounds \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_directive_physical_line_and_conditional_depth_bounds \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_partial_cleanup_preserves_existing_exit_before_bulk \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_compound_exhaustion_preserves_nonzero_and_signal_with_incomplete_record \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_impossible_metadata_budget_is_explicit_and_nondestructive \
  tests.test_carla_ue_compile_evidence.ProcessGroupSafetyTest \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_mocked_process_on_pipe_error_never_sends_a_signal
```

Result: **12 methods passed in 3.039s, 0 skips**. This contains eight
macro/retention methods and four safety methods. It starts 38 synthetic
Python protocol children: two valid baseline collections of 18 modes each,
plus the two immediate exhaustion exits. Host revalidation is guarded
against executing a compiler; rejected collection and safety fixtures
cannot launch an unexpected process.

The compound test waits at most five seconds for its inert empty-pipe child
to exit before exercising the same cumulative failure/cleanup path. This
avoids confusing an output-poll kill with the intended exit 7 or signed
SIGTERM result. It checks no success seal, one started child, a bounded
incomplete record, retained exit, truncated product, and a final total within
the scaled 32 KiB budget.

Final independent selection: **15 methods, 0 skips**, not added to the
author's 49 or coordinator's 316-method integration checkpoint. The synthetic
executable retains its fixture CPU/core limits and collector deadlines.
No real compiler, preprocessor, PCH producer or UE build ran. Existing
descendant-cleanup integration tests were not redundantly rerun.

## Pinned Scope

| Correction input | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/ue_compile_evidence.py` | 84147 | `6e400466b641fdaf6978ba05578fd76b492bce9165db83beaef1ae66f3cc6aa6` |
| `tests/test_carla_ue_compile_evidence.py` | 59124 | `08f6118f9a52557a8c86ee8dc3483984c7bf8341edcb07af081827361b1c7241` |
| `docs/carla-ue-compile-evidence-20261204.md` | 19525 | `b76972aaf82b7d645ebd296b023b5758fc29bf52c099d8390d61f8f2753a4236` |

All three match exact `eb99b77` and integrated main `f7ac8b4`.
`git show --check eb99b77` passes. The author checkout contains an unrelated
existing modification to `tests/test_carla_isolated_build.py` making
dependency-test `Popen` mocks fail fast. I read and preserved it; it is not
part of this correction, imported by the selected tests, or claimed as
reviewed implementation. No implementation/author/main file was edited.

Selected repository/helper/test/report text and repeated reads remained
conservatively below 4 MiB of the 16 MiB allowance. There were no ORIGINAL,
prepared-input or build003 operations, real inventory/artifact scans,
Docker/extraction, downloads/install/system changes, generated UE/CARLA,
clang/preprocessor/UE runtime, Vulkan loader/driver/GPU or network operations.
The independently reviewed E2 correction and coordinator-owned diagnostic
pair were not changed or re-certified here.

Both original E3 P2 findings are closed for the reviewed source/fixture
scope. Actual E4 composition and E5 preparation/compiler/PCH/image behavior
remain separate execution evidence. `source_to_binary=UNKNOWN`,
`full_action_binding=false`, `thread_start_linkage=UNPROVEN`,
`ubt_pch_provenance=UNKNOWN`; bridge remains NOT_IMPLEMENTED and all
runtime/profile acceptance flags remain false.
