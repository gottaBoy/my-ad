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

`python3 -m unittest discover -s tests -p test_carla_isolated_build.py -q`:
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
against E3's frozen child schema. No combined E1/E3 tests were executed here.

E3's reported opaque PCH/include-provenance limitation must remain an explicit
incomplete evidence failure until a reviewed producer-proof implementation exists;
UBT exit 0 cannot bypass it. No complete real preparation, Docker, UBT, UHT, UE
compiler/preprocessor, runtime, GPU, installation, download, or ORIGINAL/build003
mutation occurred. Real-run authorization and integration review remain with the
coordinator; no runtime or final thread-linkage claim is made.
