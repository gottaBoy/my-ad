# Initial E2 Runner Independent Review

Reviewed December 4, 2026, America/New_York, in the user-named local
workspace. This review covers initial E2 commit
`5f3ad8499df82a59eccf78ac82ffd2340b41664b`, integrated as `0db625b`.

## Findings

No concrete correctness finding was identified in this scoped delta.
This is an implementation review, not a preparation, Docker, compiler or
runtime result. E3 and the later E2 image-header extraction delta were still
in progress and are outside this verdict.

E1's numeric-type finding is closed separately by
`d080641554184e5df1d949467e3c1e94d2c6fa9a` / main `972af3c`; this review
assumes that fixed preparation validator is integrated.

## Reviewed Behavior

At `run_isolated_baseline.py:94-149`, the explicit build profile must match
preparation schema 2 and its fixed profile; the old profiles require schema 1.
The new descriptors require exact integer sizes/counts and fixed paths.
The runner seals the base and effective manifests, overlay, original source
identities and preparation receipt at lines 152-177. It repeats pre-start
validation, then uses original-only post-build validation at lines 1179-1183
and, on failure paths after a start, lines 1213-1224. It does not require the
used snapshot to remain pristine.

The compile helper package is explicit and adjacent. The new loader at
`isolated_build_task.py:224-243` reads through no-follow helpers, compares
bounded source bytes with their identity, executes those bytes without
adjacent bytecode, and rechecks identity. Host source/copy checks cover
copying, both start boundaries and final cleanup
(`run_isolated_baseline.py:1094-1109`, `1130-1142`, `1225-1229`).
These checks seal the trusted repository helpers for the attempt; they do
not make arbitrary replacement Python code trustworthy.

The before inventory comes from the effective manifest for this profile.
The fixed 17 treated inputs and 11 Vulkan headers are mandatory and checked
against the frozen E1 catalog both before and after the build, including
independent host hashes (`isolated_build_task.py:276-296`,
`run_isolated_baseline.py:962-994`). E1 remains the authority for the exact
catalog/path contents.

The new command appends only `-NoLink`. Existing no-argument helper calls,
control/dotnet command defaults, environment and legacy staging path remain.
New-profile classification requires the validated E3 proof header and real
UBT exit 0; host validation independently requires container exit 0 and
revalidates the proof. A binary or action label alone cannot grant success.
The new profile cannot enter target staging, and host validation rejects a
stage field or directory (`isolated_build_task.py:687-721`, `842-857`;
`run_isolated_baseline.py:918-925`, `987-1014`).

The task deadline starts before preflight and is passed to dependency/tool
hashes, inventories, UBT and E3 collection. It is checked again after E3
validation. The attached host transport covers the task's inventory and
evidence work with its existing wall bound and disk monitor. Reserve/growth,
log, hash, file, JSON, memory, CPU, process and no-network/device policies
remain in place. Sampling thresholds are not a hard disk quota.

The selected-evidence failure path retains its phase, UBT exit, logs,
inventories and partial selected files without promoting them to valid
evidence. New `BuildFailure` handling retains a reaped UBT raw returncode on
the bounded timeout/log/reserve path. A launch failure has no invented child
returncode. Host OOM/exit mismatch, monitor failure, original drift or cleanup
failure cannot retain a successful overall status.

## Test Coverage And Checks

Read the production diff, resulting task/runner code, new fixture APIs and
24 new test methods, with relevant legacy coverage and contract sections.
The new tests explicitly replace E1/E3 APIs and use tiny files. They cover
wiring, matching, drift rejection, proof/no-stage classification, raw failure
diagnostics and shared deadline propagation; they do not establish real E3
proof semantics or actual compiler/include/PCH provenance.

The author/main 105-method build suite was not rerun. No new contradiction
requiring a fixture reproduction was found, so no unittest method or fixture
subprocess was executed for this E2 review; test pass/fail/skip counts are not
claimed.

An independent Git byte comparison confirmed all four author files are
identical to their `0db625b` integration:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/run_isolated_baseline.py` | 69119 | `e8b6570bbb967347b7fdcf1470d432dd7b0dbf6930edf28ba51ac6c480871b34` |
| `scripts/carla/isolated_build_task.py` | 42620 | `e658afbfb433da5941a4ff238c46037da74ebfde9d368e5200f5dbdd8fc87807` |
| `tests/test_carla_isolated_build.py` | 134915 | `860b6d047a87cbaf6587bf1d1193bc8289c43c5223ad9e2e32528a2d78986086` |
| `docs/carla-ue-compile-runner-20261204.md` | 5865 | `93c75ef4775d35c05d42819346dd446b10309e92c7dd0bb63c810445a5f0912b` |

`git diff --check 5f3ad84^ 5f3ad84` passed. Only selected text and Git
objects were read, within the 16-MiB allowance; no engine/artifact inventory,
PCH/object/binary scan, real preparation, Docker, UE tool, compiler,
preprocessor, runtime, GPU, installation, network or system change occurred.
Only this review document was added in the reviewer's worktree.

## Remaining Gates

Final E2 image-header extraction and E3 proof construction/validation require
their own review, followed by combined real-helper fixture tests and the
reviewed diagnostic hash-pair check. Contract `28c5fea` does not itself prove
those pending implementations. Actual preparation or execution requires its
separate integration gate.

Any future compile-only success must retain `source_to_binary=UNKNOWN`,
`full_action_binding=false`, `thread_start_linkage=UNPROVEN`,
`bridge=NOT_IMPLEMENTED`, and false runtime/product/profile scope flags.
