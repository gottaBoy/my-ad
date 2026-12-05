# E2 Builtin Follow-Up Independent Review

Reviewed December 4, 2026, America/New_York, on the user-named local machine.
Scope is only E2 follow-up
`b8c8dac31787f868881ee03178a0ada343e86c19`, now integrated as `3cf2d2f`.
The separately cherry-picked E1/E3 dependencies are not E2 changes.
The initial E2 review in
`carla-e2-initial-runner-independent-review-20261204.md` remains prior scope.

## Finding: P2 Complete-Tree Verification Misses Read-Time Additions

`scripts/carla/isolated_build_task.py:361-386` enumerates each directory into
an `entries` list, then hashes those entries without rechecking the directory's
identity or change metadata. `image_builtin_inputs()` at lines 417-425 compares
only the resulting file map with the manifest. Consequently,
`run_isolated_baseline.py:544-550` can return an unchanged seal even when an
unlisted file was added to a directory during that verification.

A deterministic, tiny fixture against the exact committed runner/task
reproduced this:

1. Create private `image-builtins/nested/known.h` and a matching one-file
   manifest, then obtain the original seal.
2. At the real `file_identity(known.h)` call inside the next tree inventory,
   create private `nested/unlisted.h`, then call the original hash function.
   This places the addition after directory enumeration, during verification.
3. Call the real `check_builtin_seals(input_dir, original_seal)`.
   It returns the original seal successfully; `unlisted.h` exists but is absent
   from the returned `files` map.
4. Repeat the check without the mutation hook. It correctly rejects the extra
   file, showing that the first check missed read-time drift.

Only a hash-call hook scheduled the filesystem mutation. The inventory,
manifest parser, individual file hashing and seal comparison were the actual
committed implementations. There were no sleeps or timing-dependent assertions.
The fixture used two small inert header files, one manifest and private
0700/0600 directories/files.

Pin and recheck visited directory identities and change metadata across
enumeration and file/child processing, including queued child-directory identity
checks. Reject mutations observed during a complete-tree verification and add
deterministic addition/ancestor-replacement regressions.

This finding concerns the declared complete-file-set seal under concurrent
host-side mutation. A later stable verification catches a persistent addition.
It does not demonstrate an end-to-end false compile PASS, acceptance of an
unsealed compiler dependency, or mutation of the actual read-only image tree.
Individual known-file content and no-follow checks remain in place.

## Other Reviewed Boundaries

Read the full current PCH amendment, including its raw tar transport, aggregate
metadata/padding/trailer, PAX, termination and single-prefix mapping rules.
Reviewed only the E2 four-file delta and resulting relevant code, with selected
E3 interface definitions to check the handoff.

The raw parser checks octal numeric fields and POSIX magic before
`TarInfo.frombuf`; it does not use automatic tar extraction or hidden extension
consumption. Declared file/PAX sizes and aggregate budgets are checked before
their payload reads. Reads are chunked, raw transport is bounded, metadata and
padding are counted, two end blocks are required, and trailing stdout is drained
and rejected if nonzero or excessive. Restricted per-member PAX rejects duplicate,
unknown, sparse, size and linkpath fields. Link/special/unsupported members,
traversal, duplicate effective paths, absent parents and nonzero padding are
rejected. No additional concrete parser finding was identified.

The host validates the fixed image and fresh controlled container before the
fixed full-ID `container cp` operation. The source root and output operand are
constant; no follow-link flag or image program is introduced. Existing no-network,
device, read-only-rootfs, resource and ownership checks remain. File creation is
exclusive and no-follow, under a new private root, removing exactly one `include/`
prefix.

Manifest rows have fixed fields, sorted full image paths and exact integer
sizes. Host authority is rebuilt from retained input paths and compared with the
extraction seal; it does not come from task-reported `files_root` or host `/usr`.
The task compares the actual image tree with the manifest before UBT and after
selected evidence. New reported-image comparisons use canonical JSON, preventing
the bool/float numeric equality issue previously found in E1.

The five-field object and optional `image_builtins` keyword match E3's committed
interface. Collection/task validation receive the actual image root; host
validation receives the retained copied root. Portable evidence excludes
`files_root`; no `task_api` attributes or static catalog fields were added.
This is an interface assessment, not approval of E3's proof implementation.

Extraction uses the smaller of 120 seconds and remaining host time; attached
execution receives the remaining host deadline. Extraction and attached monitors
share the original free-space baseline. Raw copy exit/stderr and partial output
remain on failures, with owned-container cleanup and input seal checks. Old
profiles/default helper calls do not select extraction or the new keyword
handoff. The source-to-binary, linkage and runtime boundaries remain unchanged.

## Actual Validation

Exported only the exact committed runner, task and build test module into
`/tmp/carla-e2-followup-review-0fqur0` using `git archive`.
The custom repro is
`/tmp/carla-e2-followup-review-0fqur0/repro_directory_drift.py`.

```text
PYTHONDONTWRITEBYTECODE=1 timeout 15s python3 -B <repro>
Ran 1 test in 0.002s
OK
REPRO: first seal check accepted during directory drift; stable retry rejected
```

One custom test method was invoked three times: two initial harness runs stopped
at the fixture's group-writable directory/file permissions before reaching the
probe; after explicit private permissions, the final run passed, confirming the
finding. All invocations had zero skips. No existing unittest method or the
author's 129-method suite was rerun.

Independent Git byte checks confirmed the production files match `3cf2d2f`:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `run_isolated_baseline.py` | 88501 | `bd58fd0371a19d04bc7c2dc2d86d3c55bd3d0e6e3a04258b59f51d635b73a0d3` |
| `isolated_build_task.py` | 50043 | `bdb148cf39b51e6ddd82f66d1bf9a9a498e44fe3287867ebbf993c7391ea315d` |

`git diff --check b8c8dac^ b8c8dac` passed.

Also inspected the coordinator's then-pending diagnostic diff: it adds only the
exact `HELPER_REVISIONS["3cf2d2f"]` pair above. AST extraction and Git hashes
matched both entries; historical rows and diagnostic environment/acceptance
checks were unchanged. No diagnostic test suite was rerun.

## Limits And Remaining Gates

Reads stayed within the 16-MiB selected-text allowance. Only this report was
added to the reviewer's worktree; author/main implementation files, ORIGINAL,
prepared copies and build003 were not modified.

No real preparation, Docker extraction, UE tool, compiler, preprocessor, runtime,
GPU, broad source/artifact inventory, PCH/object/binary scan, network, installation
or system change ran. Tests of synthetic tar/protocol data do not establish that
the real fixed image's archive layout or file set is supported.

The P2 above remains open. The coordinator's combined 294-test result is reported
evidence, not an independently repeated result here. The separately reported E3
protected-macro and partial-cleanup findings remain their own review/fix gates;
this review does not close them or authorize actual execution.
`source_to_binary=UNKNOWN`, `full_action_binding=false`,
`thread_start_linkage=UNPROVEN`, `bridge=NOT_IMPLEMENTED`, and false
runtime/product/profile flags remain required.

## Follow-Up: P2 Resolved

Independently reviewed exact author fix
`5e8295ad3402d14d9c17cfa51433eae6de175eae` on December 5, 2026,
America/New_York. The original finding above remains historical evidence and
is closed by this fix. No new concrete correctness finding was identified in
the corrected `builtin_files()` mechanics.

At `isolated_build_task.py:374-405`, each no-follow directory descriptor is
registered with `ExitStack` immediately, including before a pin validation
can fail. Held ancestor descriptors anchor the namespace; each tree directory
also records link count, size and nanosecond mtime/ctime alongside
device/inode/mode/uid/gid. Child pins must match the enumerated metadata.

Checks before processing queued directories and after file hashing compare
both the held descriptor and its name through the held parent
(`388-396`, `408-436`). The final sweep at lines 437-440 covers previously
completed directories, so later sibling work cannot hide an observed addition
or replacement. The preserved-root-inode ancestor case is covered by the held
ancestor namespace identities.

One descriptor is retained per tree directory plus the root's ancestor chain.
The existing 16384-entry bound includes the tree root and every encountered
entry, so tree descriptor retention is bounded by it. All retained descriptors
close on success or failure; they are close-on-exec. File hashing retains its
existing temporary, scoped descriptors and no-follow/content checks. Ancestor,
queued/current-directory and final-sweep checks use the supplied deadline;
the traversal count and file/total-byte limits remain. There is no retry loop.

The same corrected helper serves the retained private host tree and actual
image tree. `owned=False` continues to permit image ownership without relaxing
no-follow or directory drift checks. Fixed path mapping, manifests, schemas
and default APIs are unchanged. A Git AST comparison confirmed that the
task outside `builtin_files()` is unchanged, and the runner is byte-identical
to the previous E2 delivery.

The implementation and report explicitly avoid an atomic snapshot claim.
They detect the observed mutations covered by the checks; they do not prevent
mutation after verification or establish an immutable host filesystem.

### Independent Validation

Exported the exact committed runner, task and build test module into
`/tmp/carla-e2-drift-fix-review-C0JhO1`. Ran:

```text
PYTHONDONTWRITEBYTECODE=1 timeout 20s python3 -B \
  /tmp/carla-e2-drift-fix-review-C0JhO1/review_drift_fix.py
Ran 8 tests in 0.012s
OK
```

All eight passed, zero skips. Two independent checks reran the original
first-call addition trigger with rejection required, and verified that retained
descriptors are non-inheritable and every opened descriptor is closed after
both a valid walk and a drift failure. Six selected committed methods covered:

- Late mutation of a completed sibling during later hashing.
- Queued child replacement rejected before reading the replacement's files.
- Active directory replacement with identical file bytes.
- Replaced ancestor with the original root inode moved back into place.
- A valid 12-level tree, empty directories and both ownership modes.
- Existing entry-count and expired-deadline rejection.

The remaining four new regression methods were read but not rerun. The full
139-method build suite, E3 suites, diagnostic suite and combined main suite were
not repeated.

Git blob and post-test export checks matched:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `run_isolated_baseline.py` | 88501 | `bd58fd0371a19d04bc7c2dc2d86d3c55bd3d0e6e3a04258b59f51d635b73a0d3` |
| `isolated_build_task.py` | 52541 | `7826724c5d7ffab4c1d5aa9b037048a0b62fef67807062681dd515f6f99ea334` |

`git diff --check 5e8295a^ 5e8295a` passed. The corrected pair still needs its
coordinator-owned diagnostic registry update and integration checks.

Only selected text/Git objects and tiny temporary files were used, within
16 MiB. No main/author implementation or process-group work was touched; no
real extraction, full preparation, Docker, UE, compiler, preprocessor, runtime
or GPU operation ran. The separate E3 corrections and actual-execution gates
remain outside this P2 closure, with all prior UNKNOWN/UNPROVEN/
NOT_IMPLEMENTED/false boundaries intact.
