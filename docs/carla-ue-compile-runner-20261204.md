# E2 Fixed UE Compile-Only Runner

Recorded 2026-12-05, Asia/Tokyo. This scoped implementation follows
[the fixed plan](carla-ue-compile-only-plan-20261205.md) and
[the implementation contract](carla-ue-compile-only-implementation-contract-20261204.md).
It is ready for E1/E3 integration review, not a real preparation or UE compile result.

## Behavior

The host and task accept the explicit `ue-gbh-compile-only-20261205` profile.
Its UBT command is the existing fixed CarlaUnreal Game/LinuxArm64/arm64/Development
argv with only a final `-NoLink`. `UE_SDKS_ROOT` remains absent. The old control and
dotnet profiles retain their command, staging, classification, and default helper
call behavior.

The new profile requires preparation schema 2 with the matching profile; schema 1
cannot select it, and schema 2 cannot silently select either old build profile.
The runner seals the effective manifest and overlay receipt alongside the unchanged
base manifest, preparation receipt, original tracked patches, and bounded source
identities. Before evidence binds to `compile-input-manifest.jsonl`. Both task and
host compare the fixed 17 treated files and 11 Vulkan declaration headers against
the helper's frozen catalog identities in before/after evidence.

The runner copies only `ue_compile_profile.py`, `ue_compile_evidence.py`, and
`ue-compile-only-20261205.json` beside the fixed task source in the existing readonly
`/task` mount. It records host/copy bytes and SHA256, checks the exact package file
set, and checks sources and copies after copying, before starting, at the final
start boundary, and after cleanup. Helpers load through explicit adjacent importlib
module specs using bounded, verified source bytes; the loader neither uses adjacent
bytecode nor writes it. A fixture verifies this packaging under `python -I -B -S`
with a poisoned `PYTHONPATH`. No new script, catalog, input, or executor CLI exists.

The task calls E3's collect and validate APIs with the contract's exact `task_api`
surface. The host independently calls validate with retained host roots and hashes.
Only genuine UBT/container exit 0 plus validated selected proof can produce
`COMPILE_ONLY_PASS_PARTIAL` and task exit 0. No binary or target receipt is required
or staged; neither a cached binary nor log action labels establishes success.
`source_to_binary=UNKNOWN`, `full_action_binding=false`,
`thread_start_linkage=UNPROVEN`, bridge `NOT_IMPLEMENTED`, and all runtime/scope
flags remain false.

The 4-hour task deadline starts on task entry and is shared by preflight hashes,
before/after inventories, UBT, and E3's derived actions. The host's attached 4-hour
bound includes the task inventories and evidence work. The new profile inherits
2 TiB process fsize and the attached host monitor: 1-second samples, maximum
5-second gap, last 64 samples, 256 GiB reserve, and 64 GiB sampled growth stop.
These remain monitoring thresholds, not a hard disk quota. Existing pinned image,
runc, uid/gid 1000, readonly rootfs, cap-drop ALL, NNP, no network/devices, 32 GiB
memory and swap limits, 2 CPU/jobs, pids 512, core 0, 8 GiB evidence file cap,
600 GiB hash cap, 256 MiB inventories, 4 MiB JSON, and 128 MiB logs remain.

Evidence failures retain `selected-compile-evidence` as the failure phase, real
UBT exit, bounded logs, inventories, and partial selected output. A bounded UBT
child killed for timeout/log/reserve failure records its reaped raw returncode.
The host retains post-container state, including OOM/exit evidence, and always
uses owned-container cleanup and original-source/seal verification after a start.

## Scoped Verification

Initial delivery: `python3 -m unittest discover -s tests -p test_carla_isolated_build.py -q`:
105 passing tests, including 81 existing cases and 24 new E2 cases. New cases use
explicit fake E1/E3 fixture APIs and tiny files; they prove E2 integration and
rejection behavior, not actual compiler evidence. The only executed child used for
the timeout check is bounded Python, and the hermetic import check is also Python.
`git diff --check` passes.

Negatives cover profile/schema mismatch, missing/changed metadata and helpers,
helper drift at both inspect boundaries, effective/base/original seal drift,
omitted fixed evidence, forged proof, changed replay output, macro=0, no actions,
cached binaries/log labels, stage/scope/environment forgery, raw failed/signal
exits, timeout, OOM, and monitor failure.

The additional diagnostic compatibility command,
`python3 -m unittest discover -s tests -p test_carla_dotnet_startup_diagnostic.py -q`,
stops at import with `isolation helpers do not match one reviewed revision pair`.
Unittest reports one loader error; no diagnostic cases execute. The diagnostic
launcher freezes runner/task hash pairs, so its owner must review and add the new
pair and update its old-environment fixture, which currently derives a historical
hash from the current task source. Those files are outside E2 ownership.

## Remaining Integration

The coordinator must integrate the committed E1 helper/catalog/preparation and E3
evidence helper, then run the combined preparation/build/evidence suites and the
diagnostic compatibility suite after its reviewed hash update. Check real helper
imports from copied `/task`, schema 2 effective-manifest binding, and host validation
against E3's frozen child schema. No combined E1/E3 tests were executed in the
initial delivery; the follow-up below adds limited real-helper fixture integration.

E3's reported opaque PCH/include-provenance limitation must remain an explicit
incomplete evidence failure until a reviewed producer-proof implementation exists;
UBT exit 0 cannot bypass it. No complete real preparation, Docker, UBT, UHT, UE
compiler/preprocessor, runtime, GPU, installation, download, or ORIGINAL/build003
mutation occurred. Real-run authorization and integration review remain with the
coordinator; no runtime or final thread-linkage claim is made.

## Builtin Provenance Follow-Up

Implemented the E2 portion of the approved PCH/image-header amendment, including
the independent review's additional raw transport limits. E1 author commit
`502a065d317459d2c42accf80b8a29bc3946c0d6` was cherry-picked as dependency
`17588db`, and E3 author commit `196e87ae720cb3398de80945cb716946e63bef8a`
as dependency `91df504`; no E1/E3 source or static catalog was edited.
A focused E2 test loads the real committed E1 helper/catalog and checks the
fixed 28-path interface.

Only the new compile profile reads headers from the already validated, never
started controlled container. The command is exactly `docker container cp
<full-controlled-id>:/usr/lib/llvm-18/lib/clang/18/include -`. No image program
executes. A selector drains stdout and bounded stderr, samples the host monitor,
enforces the extraction deadline, and kills/reaps the Docker client on failure.
Raw copy exit, transport counts, partial copies, and stderr are retained.

The extractor uses raw 512-byte headers and `TarInfo.frombuf`, never tar automatic
extraction or a generic reader that consumes hidden extensions. Before reading
declared metadata/payload, it enforces 160 MiB serialized input, 16 MiB aggregate
headers/metadata/padding/trailer, 64 KiB per PAX extension, 16384 physical headers
and logical members, 8 MiB per file, 128 MiB total files, and 4 MiB manifest.
Only POSIX ustar and per-member PAX are accepted; PAX keys are limited to
`path,mtime,atime,ctime,uid,gid,uname,gname`, with bounded, validated values.
Global PAX, size/linkpath overrides, GNU long names, sparse/xattr/unknown extensions,
links, special files, duplicates, traversal, missing end blocks, excess padding,
and nonzero trailing data fail explicitly. Root and parent directories must
precede their children; unsupported actual archive forms remain incomplete.

Exactly one `include/` prefix is removed. Files are created with exclusive,
no-follow opens under private new `attempt/input/image-builtins`, without applying
archive ownership or permissions. The sorted manifest contains only the exact
`path,bytes,sha256` file rows using full fixed image paths. All copied files and
the manifest enter the independent input seal and are rechecked before start,
at the final inspect boundary, during host validation, and after cleanup.

The task verifies the entire actual image builtin tree against that manifest
before UBT and after selected evidence. Compiler includes retain the actual image
root; the copied tree is evidence input only. Host validation rebuilds its object
from the fixed retained input paths and rejects changed manifests, copied bytes,
extra files, numeric-type substitutions, image/root changes, and task-reported
local paths. It never hashes host `/usr` as image provenance.

E3 confirmed `files_root` is a local `Path`, excluded from the portable identity.
Both APIs receive only the documented optional `image_builtins` keyword: task
collect/validate receive the actual image tree; host validate receives the
independently sealed copied tree. No `task_api` attributes were added. The object
contains exactly `image_id,root,manifest,files,files_root`.

Extraction is limited to 120 seconds and the remaining host 4-hour budget.
The attached build receives only the remaining host time. Separate extraction
and attached monitors share the original free-space baseline, so extraction
does not reset the 64 GiB growth budget. Existing task deadline, resource limits,
source preservation, partial failure output, and old profile behavior remain.

Follow-up verification: the scoped build command above passes 129 tests, including
24 added follow-up methods; `git diff --check` passes. Malicious tar/PAX, bounds,
timeouts, actual/copy/manifest mutations, raw copy exits, cleanup, source seals,
and host-only copied dependency reads are covered. Three additional integration
methods load the actual E1/E2/E3 copied package from a readonly fixture under
`python -I -B -S`, hand the five-field seal to actual E3 collect/validation,
validate E3's exact child schema, and reject a changed retained builtin dependency.
The successful child-schema fixture uses E3's synthetic pinned-input catalog and
Python output-protocol executable; it does not compile C++. No API mismatch was
found. Full combined suites remain for the coordinator.

Transport and protocol fixtures execute only bounded Python children. No Docker
extraction, genuine compiler/preprocessor, UE, runtime, GPU, or ORIGINAL/build003
mutation occurred.

The coordinator restored the initial diagnostic pair on main in `46fb291`.
`scripts/carla/run_dotnet_startup_diagnostic.py:HELPER_REVISIONS["0db625b"]`
expects runner SHA256 `e8b6570bbb967347b7fdcf1470d432dd7b0dbf6930edf28ba51ac6c480871b34`
and task SHA256 `e658afbfb433da5941a4ff238c46037da74ebfde9d368e5200f5dbdd8fc87807`.
After review, add a new exact pair for these stabilized follow-up bytes:
runner `bd58fd0371a19d04bc7c2dc2d86d3c55bd3d0e6e3a04258b59f51d635b73a0d3`;
task `bdb148cf39b51e6ddd82f66d1bf9a9a498e44fe3287867ebbf993c7391ea315d`.
Keep historical pairs intact and rerun the diagnostic suite; its historical
fixture was already corrected by the coordinator. Diagnostic files remain outside
this change. E3 producer replay integration and E4 review still gate any real run.

## Read-Time Directory Drift Fix

Addressed the P2 from independent review
`e9f005870c6ca24e1b4943fd1eab48bdbbdcdbb4`. The previous inventory could miss an
unlisted file added after its containing directory was enumerated but while a
known header was being hashed. A later stable check rejected the extra file;
the first call could incorrectly retain the original complete-file-set seal.

`builtin_files()` now keeps one no-follow descriptor for each tree directory
until the entire hash walk finishes. It binds the fixed root to held ancestor
descriptors and checks ancestor namespace identity. Each tree directory records
device/inode, mode, uid/gid, link count, size, and nanosecond mtime/ctime.
Child descriptors must match their enumerated metadata before being queued;
queued directories are checked again before processing. The current directory
is checked after its enumeration and file hashing, and a final bounded metadata
sweep rechecks every directory, including already completed siblings.

The checks reject observed additions, replacements, metadata drift, and ancestor
namespace changes during the walk, including when a moved leaf retains its inode.
They do not claim an atomic filesystem snapshot or prevent mutation after the
verification returns. Directory descriptors are bounded by the existing entry
limit plus the root's ancestor chain, and are closed on success or failure.
Existing no-follow/private checks, fixed image-path mapping, time/count/byte
bounds, single-file hash checks, and APIs remain unchanged. There is one walk and
one final metadata sweep; no retry or stabilization loop was added.

Validation: the focused `ImageBuiltinDirectoryDriftTests` class passed all nine
initial methods after correcting private permissions in its deep-tree fixture.
The final scoped build command passes 139 tests with zero skips, including ten
new directory methods, the deterministic first-call addition regression,
previously visited root/sibling drift, restored file-set metadata drift, queued
and active child replacement, preserved-leaf ancestor replacement, permission
drift, valid deep/empty directories, and existing count/deadline bounds.
`git diff --check` passes. No combined main suite or diagnostic suite was rerun,
and no real preparation, Docker, compiler/preprocessor, UE, runtime, GPU, or
ORIGINAL/build003 operation occurred.

The runner source is unchanged at SHA256
`bd58fd0371a19d04bc7c2dc2d86d3c55bd3d0e6e3a04258b59f51d635b73a0d3`.
The corrected task SHA256 is
`7826724c5d7ffab4c1d5aa9b037048a0b62fef67807062681dd515f6f99ea334`.
The coordinator must add this exact reviewed pair to the diagnostic helper
registry, preserve historical pairs, and arrange independent follow-up review.
