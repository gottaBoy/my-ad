# E3 Selected Compile Evidence

Date: 2026-12-04, America/Los_Angeles. This is an implementation and fixture
report, not an actual UE compile result. It implements the E3 interfaces in the
[implementation contract](carla-ue-compile-only-implementation-contract-20261204.md)
and the approved
[PCH amendment](carla-ue-compile-pch-amendment-20261204.md).
E1's helper/catalog and E2's task/runner remain separately owned.

## Entry Points And Scope

`scripts/carla/ue_compile_evidence.py` has no CLI, import-time filesystem reads,
task/runner imports, or environment-based module discovery. It explicitly loads
the adjacent E1 helper when called. The contract's two function signatures are
unchanged except for the approved optional `image_builtins=None` keyword.

`collect_selected_evidence` returns only
`{path: selected/compile-evidence.json, bytes, sha256}`, after executing the
selected replays and passing independent validation. It raises `ValueError` or
`OSError` on incomplete proof. E2 must separately require actual UBT/container
exit zero, validate preparation, and preserve runtime scope flags. This helper
does not establish UBT success or interpret action labels as execution proof.

`validate_selected_evidence` hashes and parses retained files against the passed
host roots and after inventory, reconstructs the exact derived responses, and
returns the validated dictionary. It never executes a compiler. Input roots map
only the three fixed task roots; image headers use the independently supplied
builtin seal. The success claims remain:

```text
status = SELECTED_COMPILE_PASS_PARTIAL
source_to_binary = UNKNOWN
full_action_binding = false
thread_start_linkage = UNPROVEN
ubt_pch_provenance = UNKNOWN
selected_replay_pch_provenance = EXECUTED_PRODUCER | NOT_USED
```

## Supported Responses

Only target-directory `.o.rsp`, `.gch.rsp`, and `.pch.rsp` are action inputs.
The exact `CarlaUnreal.rsp` linker input is never executed or counted as proof.
Each action can reference one target `*.Shared.rsp`; that shared file cannot
reference another response. Unreferenced shared responses, unknown response
names, duplicate selected-TU coverage, duplicate output/dependency/source
operands, missing actions, and ambiguous PCH producers fail.

The lexer accepts the GNU whitespace, single/double quote, attached
`-I"/path"`, `-isystem"/path"`, `-D...`, and `-MF"/path"` forms sampled locally.
It rejects shell expansion syntax, embedded control characters, escaped path
traversal, and unknown options. The frozen accepted options are `SAFE_FLAGS`,
the restricted warning/optimization regexes, and the explicitly parsed
include/define/output/target/language/standard options in the module.
`-Xclang`, plugins, config files, driver wrappers, alternate tool paths,
modules, extra actions, extra output options, and recursive responses fail.

Inputs retain their actual source, include order, forced Definitions, ABI flags,
exceptions/RTTI flags, target, and `-std=c++20`. The target is exactly
`aarch64-unknown-linux-gnueabi`, with the fixed v23 sysroot and snapshot libc++
include directories. The known literal `--sysroot=../Extras/.../aarch64-...`
spelling is recognized as that one fixed SDK input, not a traversal allowance.
Unknown C/Objective-C/assembly dialects or implicit standard/RTTI/exception
configuration fail. Symlink ancestors/leaves and external sources fail.

Direct selected sources must be one of the six E1 TUs. Unity files must be
target `Module.*.cpp` files containing only generated comments and literal
`.cpp` include members. Unity members are retained by identity and mapped to
the six fixed TUs. A unity action is replayed once, at most six TU actions.

Each selected action executes the fixed inventoried snapshot `sdk_clang`:

```text
clang++ @selected/<fixed-derived-response>.rsp
cwd = /workspace/unreal-engine/Engine/Source
```

The compile response retains `-c`; only object/dependency outputs are redirected.
The macro/include responses replace the compile mode with `-E -dM` or `-E -H`
and remove original dependency/output options. No include or declaration is
injected. Object outputs must be AArch64 ELF relocatables.

Every target compile/PCH response has an actual after-inventory `.d` with the
matching original output target and source/forced input dependencies. Original
dependencies are observations of inputs, not proof that UBT executed an action.
All target forced Definitions closures and dependency text are checked for
conflicting target definitions/undefinitions. Known conditions on the five
fixed macros can suppress inactive defaults; a potentially active conflicting
definition under an unknown condition is rejected. Computed or conditional
forced Definitions structures are unsupported. The effective macro dump from
each replay must independently contain all five target macros equal to `1`.
The dependency scan now performs bounded backslash-newline splicing before
comment replacement. Comments become whitespace, including comments splitting
a directive across physical lines; comments and ordinary/raw string contents
cannot inject conditionals. LF/CRLF splices, an initial UTF-8 BOM, and the `%:`
directive digraph are recognized. Bare CR, spaced continuations, unterminated
comments/literals, and spliced raw literals are explicitly incomplete. This is
a restricted directive scanner, not general C++ preprocessing.

## PCH And Header Proof

Producers are mapped by their parsed actual output, not inferred from a
similar filename. The producer response, wrapper, original dependency file,
and original PCH identity must be in the after inventory. The supported wrapper
has a literal SharedDefinitions include followed by an engine `*SharedPCH.h`
include, optionally followed by the exact sampled ISPC exclusion guard.
Missing, ambiguous, recursive, or unfamiliar producers remain incomplete.

At most six distinct producers execute their actual `-c -x c++-header`
response, `-E -dM`, and `-E -H` under the same budget as the TUs. Derived PCHs
must have Clang's `CPCH` container signature. Their producer dependency,
include, macro, command, tool, exit, and output evidence is retained.
Consumer `-include-pch` arguments are replaced only with the matching derived
PCH. Original and derived paths/identities and the producer action index are
recorded, and the derived PCH is rehashed before/after every consumer command.
UBT's original PCH retains UNKNOWN provenance.

Direct `-H` paths must have corresponding real preprocessed line markers and
compile dependencies. Headers hidden inside a derived PCH are attributed to its
executed producer, with the producer include sequence followed by the direct
consumer sequence recorded separately. Six canonical headers must originate
from the pinned new `Engine/Source` files; all eleven Vulkan declarations must
originate from the pinned snapshot Vulkan include root. Shadow or system Vulkan
headers fail. `VK_NO_PROTOTYPES` must be defined when Vulkan is consumed; its
actual value, including an empty replacement, is retained. No forced Vulkan
include, synthetic namespace, or substitute type probe is used.

The `vulkan_context` labels mean the unchanged actual TU/PCH input compiled
with those declarations and namespace lookup. They do not prove runtime
dispatch correctness. Effective `__cplusplus`, exception macros, `__GXX_RTTI`,
all `_LIBCPP*` macros, ABI command definitions, include paths and flags are
recorded and checked. NoLink leaves final thread/library linkage unproven.

Only dependency parsing accepts the amendment's exact v23
`../Extras/.../rockylinux8/` prefix; its remaining components must be canonical.
Other relative escapes fail. The one additional image header root is
`/usr/lib/llvm-18/lib/clang/18/include`, requiring E2's independent complete
image seal. The portable image identity contains only
`image_id,root,manifest,files`; `files_root` is never serialized as provenance.
Task validation uses the actual fixed image root; mapped host validation uses
exactly `attempt/input/image-builtins/<root-relative-path>`, with no additional
`include` component and no host `/usr` reads. E2 owns complete extraction,
manifest sealing and complete actual-image-tree checks; E3 rehashes referenced
headers against that independently passed seal.

## Frozen Child Schema

All dictionaries reject unknown keys; numeric identities reject booleans.
`identity` means exactly `{bytes: int, sha256: lowercase-hex64}`.
File references below are zero-based integer indexes into `files`.

| Object | Exact Fields |
| --- | --- |
| Top level | `schema_version,profile,status,tus,actions,pch_actions,macro_scan,files,execution_roots,execution_output,environment,limits,image_builtins,source_to_binary,full_action_binding,thread_start_linkage,ubt_pch_provenance,selected_replay_pch_provenance` |
| TU | `root,path,action` |
| File | `id,scope,root,path,role,retained,bytes,sha256` |
| Action | `id,response,source,members,tool,cwd,pch,configuration,runs,macros,include_order,dependencies,effective_include_order,effective_dependencies,vulkan_context,original_argv` |
| PCH action | All Action fields plus `original_pch,original_dependency,derived_pch` |
| PCH substitution | `original,derived,producer,original_path,derived_path,derived_relative` |
| Run | `kind,argv,response,stdout,stderr,product,dependency,exit_record,exit,tool_before,tool_after` |
| Macro scan | `response,kind,source,shared,forced,pch,macros,configuration,original_dependency,dependencies` |
| Configuration | `standard,target,exceptions_flag,rtti_flag,libcxx_includes,abi_defines` |
| ABI definition | `option,value` |
| Effective macros | `target,__cplusplus,exceptions,__GXX_RTTI,libcxx,VK_NO_PROTOTYPES` |
| Exception macros | `__cpp_exceptions,__EXCEPTIONS` |
| Vulkan context | `VK_NO_PROTOTYPES,declarations,namespace_dispatch`, or null |
| Raw exit file | `kind,exit` |
| Incomplete file | `schema_version,profile,status,reason,started_processes,retained_file_records` |

`schema_version` is integer 1. File scopes are `snapshot`, `image`, or `output`;
roots are the corresponding fixed root, `image`, or null. File paths are
canonical root-relative paths, or `selected/...` for outputs. Roles are the
closed `FILE_ROLES` set and describe first use. Actual response/Definitions/
unity/wrapper/`.d` text is copied to `selected/input-NNNNNN.txt`, recorded
in `retained`. Snapshot and image header dependencies are independently hashed in place.
Successful output files must exactly match the sealed file set.

Actions/runs have deterministic order. Runs are `compile,macros,includes`, with
integer exit zero; `dependency` is null outside compile. `tool_before` and
`tool_after` are identities. Macro `target` is exactly the five E1 names.
Other effective macro values are strings or null, with libc++ names/values
derived from the actual dump. `pch` is empty or one exact substitution object.
PCH actions have no imported PCH. `original_argv` retains the expanded actual
response with the fixed replay compiler, without claiming UBT's executed tool
command; `argv` names the fixed derived response. `declarations` and
`namespace_dispatch` are `ACTUAL_TU_COMPILED` or `ACTUAL_PCH_COMPILED`.

## Bounds, Validation And Remaining Work

The selected total is 16 GiB, including objects/PCHs, preprocessing outputs,
responses, logs, exits and JSON. Single evidence files remain at most 8 GiB;
stdout/stderr/macro dumps at most 128 MiB; JSON/response/dependency text at most
4 MiB; lines at most 1 MiB. Conditional nesting is bounded at 256;
macro/include/marker counts inherit the task entry bound and marker path text
is limited to 128 MiB. There are at most 20,000 target responses, 20,000
expanded arguments per response, six producers, six TU actions and 36 derived
processes. Hashing, including collection's independent revalidation, shares a
600 GiB counter. Host validation has a bounded 1,800-second parse/hash window.

Every derived process uses the passed total deadline and initial-free baseline,
the existing disk check/environment, no shell, no environment expansion, and
process-group cleanup even after a parent exits. No unbounded `communicate` is
used. The task's inherited 2 TiB native process fsize is not replaced by an
8 GiB generation cap: output polling is an acceptance/stop bound. Failure kills
the group, reserves existing bounded raw exits/essential metadata and the
encoded incomplete record before truncating bulk output, then retains logs
before other bulk files. Raw exit records have a 256-byte acceptance ceiling.
Before starting a child, the helper requires room for `MAX_JSON` plus all
36 maximum-sized exit records and a minimal incomplete record that fits
`MAX_JSON`. Failure metadata keeps its schema and trims only the reason when
needed to meet the JSON cap. Failed independent validation removes the success
seal.

Original delivery verification: all 37 tests passed in 12.146 seconds with
`python3 -B -m unittest -v
tests.test_carla_ue_compile_evidence`, exercising a synthetic executable protocol,
including unity, forced and PCH-hidden macros/includes, producer ambiguity/
recursion/failure, image-copy mapping, quoting/injections, missing proof,
mutations, source/output rebinding, raw exit/signal, process groups, shared
deadlines, logs, disk/file/cumulative budgets and isolated import. These fixtures
do not compile UE, provide production types, or establish actual Clang/PCH ABI
compatibility. Real preparation, Docker extraction, UBT/UHT/UE preprocessing/
compilation and all runtime/GPU work remain unexecuted.

Small historical text research used only the explicitly selected Vulkan
compile/shared response, PCH producer response/wrapper, Vulkan Definitions,
unity source and the first 8,192 bytes of the producer `.d`, conservatively
below 128 KiB. Total non-fixture selected research remained below 2 MiB, within
the 16 MiB allowance. No old inventory, binary PCH, object, binary, full tree
scan, used-build003 validation/reseal/repair or ORIGINAL write occurred.

E4 must integrate the final E1/E2 bytes and independently review this child
schema and supported forms before any actual run. Unseen response options,
wrapper layouts, conditionals, PCH container/dependency behavior, include traces
or output sizes remain explicit incomplete outcomes. Full target completion
within four hours/64 GiB growth, actual Engine.Cpp20 PCH and namespace/STL
compatibility, and final thread linkage remain unproved.

## Independent Review Corrections

The independent review of `196e87ae720cb3398de80945cb716946e63bef8a`
identified two P2 findings. Before editing, I verified the retained probe's
SHA256 as `a5a644adfea00335a9a7016bcb9d2f61246c95a7b669e3c1206518c91cc5fa55`
and reproduced all three defect cases with this exact command:

```sh
timeout 60s python3 -I -B -S /tmp/carla-e3-independent-review-repros.py \
  ReviewProbe.test_target_macro_spliced_directive_is_missed \
  ReviewProbe.test_target_macro_comment_before_name_is_missed \
  ReviewProbe.test_partial_cleanup_can_erase_existing_raw_exit
```

The three methods passed their defect assertions in 1.552 seconds: each macro
spelling was collected and host-revalidated with seven all-target rows claiming
all macros were one, and the scaled 256-byte cleanup erased a 26-byte raw exit.
These were inert protocol/text reproductions with 36 synthetic Python children,
no compiler/preprocessor. I did not change the retained reviewer script; its
`/tmp` path was absent after the subsequent Orca restarts.

The corrected all-target scan rejects both splice/comment spellings in an
unselected source and in its separate dependency header before any replay
starts. Host reconstruction independently rejects each after resealing the
changed input/after identity, proving the rejection comes from directive
semantics instead of a stale hash. Regressions also cover spliced/commented
`#undef`, split macro names, multiline/block/line comments, known inactive
defaults, potentially active unknown conditions, commented conditionals,
literal masking, and physical/logical line and 256-level conditional bounds.
The physical-line count is limited by `MAX_ENTRIES`; both physical and
normalized logical text retain the 1 MiB line ceiling. No target action was
removed, and selected dumps do not substitute for unselected input checks.

The corrected cleanup keeps the original raw exit bytes before allocating any
space to bulk products. The exact scaled reviewer layout now keeps all
26 exit bytes and only 102 object bytes, leaving the 128-byte metadata reserve.
Compound exhaustion tests run an inert child to completion with exit 7 or
`-SIGTERM`, then exercise the same cumulative-limit failure and collector
cleanup. Each keeps the signed real exit, a truthful bounded incomplete record,
no success seal, and a final selected-output total within 32 KiB.

If externally reduced caps or already present mandatory records cannot fit,
cleanup never silently truncates the raw exits: it truncates bulk files and
raises `SELECTED_METADATA_LIMIT`. The collector exposes
`SELECTED_FAILURE_RETENTION_INCOMPLETE` with the original failure if it cannot
retain the incomplete record. No child starts when guaranteed metadata
capacity is insufficient. An artificial preexisting exit larger than the
entire reduced aggregate cap therefore remains intact with an explicit
failure rather than a false claim that both retention and the aggregate bound
were met. Fixed production caps and bounded helper-written records satisfy the
preflight capacity check.

Recovery edits present after the restarts also add a strict process-group PID
guard and four tests. Non-integer/coercible values, PID 0/1, and the caller's
PID/group/session are rejected before a signal syscall; genuine owned child
groups retain cleanup. The first rejected-input regressions used an
unconstrained `Popen` mock; they now fail immediately on any unexpected launch
instead of allowing a mock process into cleanup. The recovery edits were
preserved and verified with the two P2 corrections.

Correction validation uses the focused regression names
`test_unselected_spliced_commented_defines_and_undefs_are_rejected`,
`test_host_reconstructs_unselected_directive_normalization`,
`test_normalized_directives_preserve_inactive_and_unknown_conditions`,
`test_directive_normalization_has_explicit_bounds`,
`test_directive_physical_line_and_conditional_depth_bounds`,
`test_partial_cleanup_preserves_existing_exit_before_bulk`,
`test_compound_exhaustion_preserves_nonzero_and_signal_with_incomplete_record`,
and `test_impossible_metadata_budget_is_explicit_and_nondestructive`.
The focused nine-method selection passed in 2.898 seconds, zero skips:

```sh
python3 -B -m unittest -v tests.test_carla_ue_compile_evidence \
  -k unselected -k directive -k partial_cleanup \
  -k compound_exhaustion -k impossible_metadata
```

The full 49-method evidence suite passed in 15.109 seconds, zero skips;
the whitespace check passed:

```sh
python3 -B -m unittest -v tests.test_carla_ue_compile_evidence
git diff --check
```

The correction reads only the independent report, retained tiny probe and
relevant helper/test/report text, conservatively below 4 MiB of the 16 MiB
allowance. It changes no catalog, cross-agent API, accepted evidence claim,
runtime authorization or fixed production output/process/disk deadline.
Independent re-review and E4 integration remain required; no actual
preparation, Docker, UE/compiler/preprocessor, ORIGINAL or build003 operation
was performed.
