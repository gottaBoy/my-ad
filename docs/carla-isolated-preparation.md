# Isolated Compile Baseline Preparation

This is the local preparation entry point for the
[isolated build contract](carla-isolated-build-contract.md). It prepares actual
independent inputs for a later compile-only attempt. It does not run Docker,
UBT, CMake, a target executable, or runtime/GPU probes.

```sh
python3 -B scripts/carla/prepare_isolated_baseline.py
python3 -B scripts/carla/prepare_isolated_baseline.py --execute
```

The default performs a bounded, read-only selected-input metadata scan, records
Git HEAD/tracked patch identities, checks disk capacity, and prints `PLAN_ONLY`.
It creates no run directory and copies no source tree. A failed plan prints
`ISOLATED_BASELINE_PREPARE_FAILED` and exits 1. Plan descriptors for inventory
files are placeholders, not completed manifests.

`--execute` creates a fresh private directory under
`/home/my/workspace/autodrive/my-ad/artifacts/carla-isolated-baseline/` named
`baseline-<UTC YYYYMMDDTHHMMSSZ>-<32 hex unique characters>`. It retains the
directory, partial files, preparation log, and failure receipt on a failed
attempt. It never replaces an existing run. Only completed copy and full
verification produce `ISOLATED_BASELINE_PREPARED`.

```text
preparation.json
preparation-log.jsonl
snapshot-manifest.jsonl
source-identity/carla-tracked.patch
source-identity/carla-bounded.jsonl
source-identity/ue-tracked.patch
source-identity/ue-bounded.jsonl
source-identity/cmake_cache-tracked.patch
source-identity/cmake_cache-bounded.jsonl
snapshot/carla/
snapshot/unreal-engine/
snapshot/cmake-cache/
output/
```

## Fixed Inputs

The CLI has only `--execute` and help. It has no source-root, image, output,
command, job, or resource override. It always uses the existing main checkout:

| Key | Original |
| --- | --- |
| `carla` | `/home/my/workspace/autodrive/my-ad/third_party/carla` |
| `ue` | `/home/my/workspace/autodrive/my-ad/third_party/unreal-engine` |
| `cmake_cache` | `/home/my/workspace/autodrive/my-ad/artifacts/carla/cmake-ue-arm64` |

The image identity is fixed to
`sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064`.
Preparation records it; the runner must independently inspect the existing
local ARM64 image. Nothing pulls, fetches, installs, elevates privileges, or
changes original ownership/permissions.

CARLA and UE are copied with local tracked changes, untracked inputs, existing
Git metadata, content, PCH, objects, and libraries. Only these exact runtime
paths are omitted:

| Root | Path |
| --- | --- |
| `carla` | `Unreal/CarlaUnreal/DerivedDataCache` |
| `carla` | `Unreal/CarlaUnreal/Saved/Logs` |
| `ue` | `Engine/DerivedDataCache` |
| `ue` | `Engine/Saved/Logs` |

These are runtime derived data/historical logs outside the fixed direct UBT
compile operation. Asset content is retained because its complete build-use
closure has not been proved. Every omission policy appears in both
`cache_policy.omitted_categories` and `selection.omissions`; absence of an
omitted directory is not a complete dependency-closure proof.

The cache selection contains `Unreal/{Definitions,Includes,Libraries,Options}.def`,
the five archives below, and recursive cache directories explicitly named in
`Includes.def`. Duplicate includes are removed and nested includes collapse
under their selected ancestor. Unselected cache paths are not copied.

```text
liblibsqlite3.a
LibCarla/libcarla-server.a
_deps/zlib-build/libz.a
_deps/libpng-build/libpng16.a
_deps/rpclib-build/librpc.a
```

Generated paths accept only `/workspace/carla`, `/workspace/unreal-engine`,
and `/artifacts/carla/cmake-ue-arm64`. Unknown prefixes, traversal, missing
expected archives, and unavailable include directories fail. Empty
include/options tokens and duplicate library references are allowed.
`RECASTBUILDER_PATH` is preserved as a definition string; its tool and runtime
use are not accepted by this compile-only preparation.

## Copy And Limits

Copies use new regular inodes owned by the current user. Readable root-owned
sources are allowed. File executability is retained, user write access is
provided, and special permission bits are stripped on copies. Source hardlinks
become independent files. Snapshot regular files and symlinks must have one
link; external writable hardlink aliases fail validation.

Every ancestor is opened with no-follow directory operations; special input
files, symlink roots/ancestors, overlapping roots, and traversal are refused.
Ordinary internal symlinks are recorded and rewritten relative to the snapshot,
then their complete in-snapshot target chains are checked. Dangling, cyclic,
or escaping ordinary links fail. The eight exact plugin `.def` links under
`Unreal/CarlaUnreal/Plugins/Carla/` and
`Unreal/CarlaUnreal/Plugins/CarlaTools/` are rewritten relative to
`snapshot/cmake-cache/Unreal/`; originals are unchanged. Each directory accepts
only `Definitions.def`, `Includes.def`, `Libraries.def`, and `Options.def`,
with the exact same-name `/artifacts/carla/cmake-ue-arm64/Unreal/` target.
This exception rejects other plugin names, basenames, and external targets.
The runner must mount this same independent cache read-only at both
`/workspace/cmake-cache` and `/artifacts/carla/cmake-ue-arm64`.

Only the contract's nine exact SDK paths and two exact UBT aliases may retain
image targets. SDK links keep `/usr/lib/llvm-18/bin/<tool>`; the additional
pairs are:

| UE Relative Path | Exact Image Target |
| --- | --- |
| `Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-ar` | `/usr/bin/llvm-ar-18` |
| `Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-objcopy` | `/usr/bin/llvm-objcopy-18` |

All eleven manifest rows have `target_scope: "image"`. Host preparation never
follows, stats, or reads those host targets, so host-dangling links are valid.
Every other link has `target_scope: "snapshot"`. Wrong SDK/UBT directories,
basenames, or image targets fail; the runner must hash and preflight these
tools inside the pinned image.

| Bound | Fixed Value |
| --- | --- |
| Selected scan and Git identity wall time | 120 seconds total |
| Copy/hash wall time | 7,200 seconds |
| Full validation wall time | 7,200 seconds |
| Selected entries, including directories | 2,000,000 total |
| Entries in one directory / depth | 50,000 / 128 |
| Selected logical file bytes | 600 GiB |
| Each JSONL / each JSONL line | 1 GiB / 32 KiB |
| Receipt/log / tracked patch per source | 1 MiB / 64 MiB |
| Generated definition file / unique cache includes | 1 MiB / 512 |
| Free reserve / additional build growth | 256 GiB / 64 GiB |

No recursive `du` is used. Metadata scanning streams records and sorts only
bounded directory listings. JSONL is consumed line by line; full manifests
and file data are never loaded into a JSON array. Files are hashed/copied
in at most 1 MiB chunks with deadline checks, limited to each sealed file
size. One excess byte may be read solely to detect growth; it is never
hashed or copied. The shared actual-copy counter enforces the 600 GiB
logical cap before each write and must match the sealed selection at
completion. Growing files fail while retaining at most their sealed bytes.

Allocation estimation assumes dense copies, rounds files to 4 KiB, and adds
directory/link overhead. Before copying, free space must cover this selected
allocation, bounded identity/manifest/patch overhead, 64 GiB of build growth,
and 256 GiB of reserve. Capacity is checked before writing inventories,
periodically during scanning, before each copied entry, throughout file
copying, and at full validation. Sparse sources do not imply sparse copies.
An initial over-budget scan, later drift, timeout, or low capacity is a
failed preparation, not an invitation to expand limits or modify originals.

## Receipt And Validation

The version 1 receipt has exactly these top-level keys:

```text
schema_version, status, run_dir, source_roots, snapshot_roots, image_id,
scope, snapshot_manifest, source_identity, cache_policy, limits,
selection, verification, errors
```

All five scope booleans remain false. `cache_policy.source_to_binary` remains
`UNKNOWN`; copied objects/PCH/libraries have unproved provenance/reuse.
`verification.atomic_source_snapshot` remains false.

`snapshot_manifest` is `{path, bytes, sha256, entries}`, with the fixed
run-relative path `snapshot-manifest.jsonl`. Each line has `root`
(`carla`, `ue`, or `cmake_cache`), a canonical relative `path`, `type`,
and `source_identity`. File rows additionally have `bytes` and `sha256`.
Symlink rows have `original_target`, `target`, and `target_scope`.

`source_identity.<root>` has `head`,
`tracked_patch: {path, bytes, sha256}`, and
`bounded_identity: {path, bytes, sha256, entries}`. The corresponding JSONL
inventories include directories and original file/link metadata. Metadata
identity is `[dev, ino, mode, size, mtime_ns, ctime_ns]`; root-directory inventory
paths are the empty string. The cache has `head: null` and an explicitly
recorded empty tracked patch. Git capture uses only `/usr/bin/git` with a
minimal fixed environment and executable search path; inherited loader,
shell, Git helper, and configuration-injection variables are not passed.
Before diff, a bounded read-only configuration query rejects any effective
configured `filter.<driver>.clean` or `filter.<driver>.process` driver,
including included repository configuration. This refusal applies to plans,
copies, and both validators: `--no-ext-diff` and `--no-textconv` alone do
not disable clean/process conversion. Optional locks, lazy fetch, external
diffs, text conversion, hooks, prompts, and network protocols are disabled.

The selected-original inventories and full manifest are hash-bound by the
small receipt. `selection` records logical/allocation bytes, entry count,
collapsed cache paths, and omission policy. `errors` contains structured
`{stage, code, message}` failures. The initial on-disk receipt stays failed/
incomplete until full verification succeeds.

Failed metadata scans keep final `selection` totals unset at zero. The error
message labels observed entry/logical/allocation counts as incomplete; an
executed attempt also retains these as a structured `partial_scan` log event
with `complete: false` and `entries_observed`, `logical_bytes_observed`, and
`allocation_bytes_observed`. These counters describe only the bounded scan
prefix reached before failure and do not estimate the full selected tree.
The preparation receipt schema remains unchanged.

```python
receipt = prepare.validate_prepared_snapshot(Path(run_dir))
receipt = prepare.validate_original_sources(Path(run_dir))
```

Both public functions are read-only, return the validated receipt, and raise
on failure without repairing anything. They enforce fixed roots, image,
limits, scope/cache claims, safe receipt paths, bounded manifests, hashes,
Git identity, and every selected original's full data hash and metadata.
The full **pre-build** validator additionally verifies every selected snapshot
file/hash/link, independent inode, safe ownership/permissions, no extra/missing
names or directories, and free reserve plus build growth.

Build tools are expected to change copies. The **post-build**
`validate_original_sources` verifies originals and sealed receipt/manifest/
identity files without opening the built snapshot. The runner must separately
pin the pre-start receipt, manifest, and identity receipt bytes/hashes and
compare those sealed values after the build. A self-consistent rewritten
receipt is not a signature or an external trust anchor.

Original preservation covers selected bytes, symlink text, Git HEAD/tracked
patch, and the listed metadata fields. Access time is not a provenance field:
reads request `O_NOATIME` when allowed, but readable root-owned files may
receive normal filesystem access-time updates. This is a sequential copy,
not an atomic filesystem snapshot. Concurrent mutation away and back,
transitive build closure, cached-input provenance, and source-to-binary
association remain explicit unknowns.

## Verification

```sh
python3 -B -m unittest discover -s tests -p test_carla_isolated_preparation.py -v
```

Tests create small real Git repositories and copies in temporary directories.
They cover dirty tracked patches, cache selection, image-tool exceptions,
path traversal, symlink escape/cycles/ancestors, hardlink aliases, file hashes,
extra/missing files, receipt tampering, count/byte/deadline/disk limits,
drift, retained failure reports, fresh-run collisions, original preservation,
and the distinct pre-build/post-build interfaces. Clean/process filter
fixtures prove no helper executes or writes originals; growth fixtures
append after opening a source and prove sealed and aggregate write bounds.
They do not copy the actual large trees or start a build/container.
