# Read-only bridge source receipt validator

The fixed schema and CLI authority is
[the source-audit contract](carla-bridge-source-audit-contract.md).
`scripts/carla/check_bridge_source_audit.py` independently checks the two audit
reports against local source bytes. It does not evaluate the correctness of
finding summaries or establish engine ownership, cache synchronization, callback
safety, a reproduced fault, GPU behavior, or CARLA acceptance.

Run from the repository:

```sh
python3 -B scripts/carla/check_bridge_source_audit.py
python3 -B scripts/carla/check_bridge_source_audit.py \
  --ue-root /home/my/workspace/autodrive/my-ad/third_party/unreal-engine
```

The default checkout is `third_party/unreal-engine` beneath this repository.
The report paths are fixed:

- `config/carla/bridge-owner-audit-20261202.json`
- `config/carla/bridge-cache-audit-20261202.json`

`--ue-root` selects an existing absolute local source directory. There are no
report, execution, download, skip, revision, or boundary promotion options.
Missing reports or source checkout fail with exit 2. No engine process, git,
compiler, network, or subprocess is invoked; the validator uses Python's standard
library and only reads inputs.

Each report must have the contract's exact fields and types, with no duplicate
JSON keys or non-finite numbers. Both audit kinds must occur exactly once.
The validator enforces collection and text limits, canonical source paths,
declared evidence paths, cross-collection ID uniqueness, `NOT_IMPLEMENTED`
proposals, `STATIC_REVIEW_ONLY` conclusions, and the fixed scope flags.

Reports are bounded to 1 MiB and source files to 2 MiB. Only the three source
directories and four extensions in the contract are allowed. Every input path
component is opened without following symlinks. Linux `O_PATH` first pins the
leaf inode and checks that it is a bounded regular file; `/proc/self/fd` then
opens that pinned regular inode for bounded reads. Devices and FIFOs are rejected
before opening them for data I/O. This requires Linux with `O_PATH` and procfs.

Before and after reading, file device, inode, mode, size, nanosecond mtime, and
nanosecond ctime must match, including the current leaf directory entry. Directory
device, inode, and mode identities are retained across path walks. After both
reports have been validated, the validator rewalks every report and source path
and compares the recorded identities again, including shared files read only
once. This detects drift across the two reports without claiming an atomic
filesystem snapshot or protecting against changes after the final observation.

Source receipts compare exact byte size and SHA256. Evidence ranges are 1-based
inclusive, at most 120 lines, and must exist. Their SHA256 uses
`b"".join(source_bytes.splitlines(keepends=True)[start - 1:end])` exactly.
There is no decoding, newline conversion, or added terminal newline.

Success emits `SOURCE_AUDIT_VERIFIED` JSON and exits 0. `verified_files` counts
unique canonical relative paths across both reports; `verified_ranges` counts
every evidence occurrence, including repeated ranges. Failure emits
`SOURCE_AUDIT_FAILED` JSON with an `error` and exits 2. Both results retain
`revision_checked`, `engine_integration`, `gpu_runtime_tested`,
`carla_runtime_accepted`, and `fault_reproduced` as literal `false`.
Git HEAD remains unchecked context; matching receipts establish only that the
referenced byte ranges matched the local files during validation.

The pure fixture suite runs independently of the audit workers and checkout:

```sh
python3 -B -m unittest discover -s tests -p test_carla_bridge_source_audit.py -v
```

Fixtures contain explicitly synthetic, inert text and deterministic file/range
hashes. Mutations cover schema fields and boundaries, JSON parsing, count and
string limits, paths, symlinks and loops, special files, byte/range hashes,
line endings, read bounds, and input changes during reads or final rechecks.
Coordinated thread mutations exercise concurrent writes without sleeps.
These tests never turn synthetic success into engine evidence.

Real-report validation is a separate command, not an automatically passing
integration test. In a worker checkout missing either fixed report or the UE
checkout, record that real validation was `NOT_RUN`, with the missing inputs.
The coordinator must run the entry point against the delivered reports and the
existing local checkout before accepting the real receipts.

The [completed main-workspace record](carla-bridge-source-audit-results-20261202.md)
verified both delivered reports against 27 distinct files and 181 evidence
occurrences. Independent owner, cache and validator reviews requested no fixes.
`make carla-bridge-source-audit` rechecks the real receipts;
`make test-carla-bridge-source-audit` runs only the synthetic fixture suite.
The ownership, callback, build-identity and runtime safety gates remain open.
