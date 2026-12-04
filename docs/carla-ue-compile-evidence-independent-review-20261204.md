# E3 Independent Evidence Review

Review record: 2026-12-04, America/Los_Angeles, matching the E implementation
contract's record context. Placement: this machine (local), the user-named
DGX Spark workspace. Reviewed delivery:
`196e87ae720cb3398de80945cb716946e63bef8a`, not a later E2 implementation.
This review found two concrete issues requiring correction before accepting
E3's evidence gates. It made no implementation, author-worktree, main,
ORIGINAL, prepared-input or build003 changes.

## Findings

**P2: Legal preprocessing spellings bypass the all-target macro conflict scan.**
`scripts/carla/ue_compile_evidence.py:637` reads dependency text one physical
line at a time; the directive matcher at line 644 and macro-name matcher at
line 664 do not perform backslash-newline splicing or recognize comments
between a directive and its macro name. Both following valid preprocessing
spellings define the target macro to zero:

```cpp
#def\
ine CARLA_RHI_PARENT_ADMISSION 0
```

```cpp
#define /**/ CARLA_RHI_PARENT_ADMISSION 0
```

The first becomes an ordinary `#define` after line splicing; the second's
comment becomes whitespace. The scanner ignores each, then `_scan` records
the expected value `"1"` in the row at lines 744-751. Host revalidation calls
the same scan at lines 1358-1359, so it repeats the missed conflict.

I added one otherwise valid **unselected** target response/source/dependency
to the existing inert fixture, separately for each spelling. Each case
produced seven `macro_scan` rows and a descriptor which the independent host
validator accepted as `SELECTED_COMPILE_PASS_PARTIAL`; the conflicting
unselected row reported `CARLA_RHI_PARENT_ADMISSION="1"`. The six selected
synthetic compiler actions still emitted the expected five macros. There
were 18 synthetic protocol child processes per case and no real compiler.

This defeats the explicitly required all-target consistency check; the
effective macro dumps of the six selected actions cannot detect the
unselected action's differing definition. It is not evidence that an actual
UE build passed with inconsistent macros, or a reason to reject the declared
partial compiler-proof scope. The missing regression is an unselected
source/header dependency containing a valid spliced/commented conflicting
directive, rather than only a plain command-line or plain-line conflict.
Use a bounded preprocessing-token treatment for the accepted forms, or fail
closed when unsupported directive syntax could affect a protected macro.
Preserve the existing conditional-depth/line/byte bounds and fail-closed
handling of unknown active conditions.

**P2: Partial-output cleanup can erase an already retained raw process exit.**
`scripts/carla/ue_compile_evidence.py:850` reserves `MAX_JSON` bytes for the
incomplete record, sorts all selected filenames, and spends the remaining
allowance on earlier files. At lines 865-869 it truncates later files to zero
when that allowance is exhausted, without reserving or prioritizing
`*-exit.json`. The cleanup is called after `_run` writes the raw exit at
lines 930-932, through the collector's failure branch at lines 1184-1199.

A direct inert reproduction used the same production functions with scaled
caps: `DERIVED_BYTES=256`, `MAX_JSON=128`, an earlier
`action-00-compile.o` containing 250 bytes, and a later existing
`action-01-compile-exit.json` containing
`{"kind":"compile","exit":7}` plus LF. `_selected_sizes` first rejected the
cumulative size; `_bound_partial` then kept 128 object bytes and truncated
the 26-byte raw exit to **zero bytes**, while the final total passed the
output bound. No subprocess or actual object/PCH was involved in this probe.

The same filename-order policy applies at the production 16 GiB ceiling.
The run remains failed, so this is evidence loss rather than false successful
compile acceptance. It contradicts the required retention of raw derived
process failures and the report's claim to preserve raw exits. Keep the
bounded exit/essential metadata records before allocating the remaining
allowance to truncatable bulk products/logs, or define an equally explicit
bounded retention rule which does not silently destroy an existing exit.
Add the missing cumulative-exhaustion-plus-nonzero-exit regression; the
existing tests exercise those conditions separately.

## Reviewed Mechanics

I read all 1,463 production lines, the 848-line fixture suite and its child
schema/report, the shared compile-only plan and implementation contract, and
the complete PCH amendment. The amendment used for this review contains the
separate exact operand exception:

```text
--sysroot=../Extras/ThirdPartyNotUE/SDKs/HostLinux/Linux_x64/v23_clang-18.1.0-rockylinux8/aarch64-unknown-linux-gnueabi
```

I did not interpret the dependency-prefix exception as general command-path
normalization. Four adjacent malformed spellings were independently rejected:
a trailing `/../escape`, trailing `/.`, trailing `//`, and a changed SDK
version. E1's helper/catalog bytes on main matched `972af3c`; the previously
closed E1 numeric-type issue is not reopened here.

No additional concrete finding was identified in these reviewed mechanisms:

- Actual target response/shared/forced/unity/PCH parsing restricts command
  options and root mappings, rejects unsupported recursive/ambiguous PCH
  producers, and reconstructs fixed selected commands without a shell.
  Unseen actual compiler forms remain incomplete rather than silently
  accepted. The original outputs/dependencies are bound to parsed operands.
- Selected producer replay, derived PCH substitution and consumer binding are
  explicit. Original UBT PCH provenance remains `UNKNOWN`; selected replay
  provenance is separate. Final linkage stays `UNPROVEN`, and no action-label
  or identical-file observation is promoted to full UBT action binding.
- Host reconstruction checks schema/commands, retained response bytes, tool
  identities, output/exit mappings, dependency/include relationships, and
  exact selected output sets. Seven additional resealed bool/float
  substitutions were rejected: schema version, process limit, TU action ID,
  action ID, file size, tool size and run exit.
- Canonical/Vulkan provenance and PCH-hidden header attribution are checked
  against the passed fixed identities. The namespace labels are limited to
  successful actual TU/PCH compilation; they do not prove dispatch or runtime
  behavior. Synthetic trace/marker fixtures are not actual header provenance.
- Image dependencies require the independently supplied seal and fixed root
  mapping; host copies have no extra `include/` layer. E3 does not acquire
  authority from task-reported `files_root`. Complete image extraction,
  manifest sealing and actual-image-tree verification belong to E2 and were
  not certified by this review.
- The shared deadline and initial-free disk baseline reach derived processes,
  hashing/revalidation and output polling. The six-TU/six-producer/36-process,
  16 GiB derived, per-file/log/text/line/count/hash bounds remain explicit.
  Process-group cleanup includes descendants of an exited parent.
  The failure-retention exception is the second finding above.

This is source review plus inert protocol testing. It is not authentication
of an actual compiler invocation by a hostile self-reported JSON document.
The design relies on controlled execution, trusted fixed helper/tool inputs,
sealed preparation and the separate E2 host/task checks. Those trust
boundaries and the incomplete full-action binding are stated, not a new
finding.

## Commands And Results

I ran five existing methods, not the complete 37-method author suite:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest -v \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_executed_pch_producer_substitution_and_hidden_include_provenance \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_pch_host_rejects_forged_substitution_and_mutation \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_independent_image_builtin_seal_and_host_copies \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_dependency_only_sysroot_spelling \
  tests.test_carla_ue_compile_evidence.SelectedEvidenceTest.test_host_reparses_schema_commands_and_output_binding
```

Working directory:
`/home/my/orca/workspaces/my-ad/carla-e3-compile-evidence`.
Result: **5 methods passed in 4.580s, 0 skips**. These used 96 synthetic
compiler-protocol child executions, including two sets of producer replays;
host validation itself was guarded against compiler execution.

The one-off probes are retained locally at
`/tmp/carla-e3-independent-review-repros.py`, SHA256
`a5a644adfea00335a9a7016bcb9d2f61246c95a7b669e3c1206518c91cc5fa55`.
They pin the three E3 delivery files against the exact Git commit and import
the author's unchanged inert fixture. Commands:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-e3-independent-review-repros.py
# At this first invocation the file contained only the two macro probes.
PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-e3-independent-review-repros.py \
  ReviewProbe.test_host_scalar_types_are_rejected \
  ReviewProbe.test_command_sysroot_exception_is_exact
PYTHONDONTWRITEBYTECODE=1 python3 -I -B -S /tmp/carla-e3-independent-review-repros.py \
  ReviewProbe.test_partial_cleanup_can_erase_existing_raw_exit
```

Results: **2 methods / 1.450s, 2 methods / 0.774s, 1 method / 0.008s, all
0 skips**. The first two methods pass by asserting the current erroneous
acceptance; the final method passes by asserting the observed exit loss.
They are defect reproductions, not corrected behavior. The other two methods
verify 11 expected rejections. These probes used 54 synthetic protocol child
executions; the sysroot and cleanup probes started none.

Combined review execution: **10 methods, 0 skips**, 150 synthetic protocol
child executions. The synthetic executable is a small Python protocol
emitter with its fixture's 3-second child CPU/core-zero limits and bounded
collector deadlines; it does not parse or compile C++. No real clang,
preprocessor, UE TU, UBT/UHT or native fixture compilation was run.
The author's historical 37 tests are not added to this count.

Also checked `git show --check 196e87a`, which passed. The settled author
checkout remained at the exact commit and clean. My own branch was clean
before creating this report; only this report is committed by the review.

## Identity And Scope

| Reviewed input | Bytes | SHA256 |
| --- | ---: | --- |
| `ue_compile_evidence.py` at `196e87a` | 75352 | `508a7154b8e14d7c56749d01cfdcdedae57a392f7f9c637fa8876c14cf99ce20` |
| Evidence tests at `196e87a` | 42354 | `22ea3c7c77ec4e9d3736389de8dc9f3109fe08ab551ced3c22a236e16ece6e64` |
| Author report at `196e87a` | 13594 | `d7560e14eb8e25dbca96ac86f2b603b07f38bcd37a7faf808ac6954f5a229fad` |
| Fixture task helper at `196e87a` | 31747 | `46e54880e3dc939f8fa626b58a83c10b6dbfa94c424883c9e07dbd771b6f4251` |
| E1 profile helper at `972af3c` | 9748 | `7f7ccf17588d85b03663ad6a6f91879550bd1e7bfcfa9dfa2e02a9ccb545d185` |
| E1 catalog at `972af3c` | 18615 | `5663a1a99c2dfde4add82b480fae6cec7e39fd38d2b2f97d7be0c6633427d4ba` |

The E3 fixture explicitly injects a synthetic profile/catalog; it is not an
E1 preparation or integration run. I checked the real E1 helper/catalog
separately on coordinator main. Looking for the separately owned E1 helper
in the old E3 Git tree/checkout failed before I used the correct fixed E1
commit/main location; no input was created or substituted there.

The reviewed PCH amendment's SHA256 was
`f95a5a97839973be12f070c43dc2bb711cddb72be5003f7b177f030124847735`.
Main advanced during the review; I retained the exact E3 scope and did not
review or claim completion for the concurrent E2 builtin follow-up.
Selected repository text, repeated Git reads and source imports were
conservatively below 4 MiB, within the 16 MiB review allowance. There were
**zero direct ORIGINAL reads or writes**, no actual inventory/artifact tree
scan, and no real PCH/object/binary reads. Only small synthetic fixture
products used the protocol's CPCH/ELF-shaped bytes.

No preparation, Docker/extraction, compiler/preprocessor, generated UE/CARLA,
Vulkan loader/driver/GPU/runtime, install, download, system mutation or
build003 operation occurred. E3 remains implementation/fixture evidence:
actual compile and image/tool/header/PCH compatibility are unexecuted,
`source_to_binary=UNKNOWN`, `full_action_binding=false`,
`thread_start_linkage=UNPROVEN`, `ubt_pch_provenance=UNKNOWN`; the real bridge
is NOT_IMPLEMENTED and all runtime/profile acceptance flags remain false.
