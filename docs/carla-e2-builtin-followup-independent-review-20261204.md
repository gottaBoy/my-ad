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
