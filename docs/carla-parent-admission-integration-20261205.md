# CARLA External Publication And Parent Admission

Date: 2026-12-05, Asia/Tokyo. Placement: this machine (local), the user's
DGX Spark workspace. Worker base `b27147c`, branch
`gottaBoy/carla-parent-admission`; completion plan read from the main workspace
at `c48f4a7`. The task's concatenated `my-adb27147c` path does not exist; the
actual main path is `/home/my/workspace/autodrive/my-ad`.

**Reusable CPU capability implemented; selected UE proposal UNAPPLIED,
default-off, unconditionally blocked when enabled, coverage PARTIAL.**
This work does not enable an engine bridge or change profile/runtime/product
acceptance. No existing owner header, queue, patch, test, Makefile, receipt or
coordinator document was edited.

## Ownership And Closure

`carla_parent_admission.h` is the canonical implementation. A stable external
`Controller<T>` has exactly one publication slot and a finite parent bound
(4096 by default). It adopts exclusive ownership from `std::unique_ptr<T>&`
only when publication succeeds. Sharing its control state alone does not own
the C++ object: the explicit adoption and controller-only physical deletion
rule are necessary. No registry enumerates raw pointers, and there is no
second queue, execution service or task scheduler.

The state sequence is `Empty -> Open -> Closing -> Deleting -> Deleted`.
Publication after `Deleted` increments the generation, even when placement
construction reuses exactly the same address. Foreign controller identities,
stale generations, publication while open/closing/deleting, outstanding
retirement followers and capacity exhaustion are rejected. There is no reset,
unpublish or reopening of a generation. `close(Empty)` explicitly returns
`NotPublished`; it is not a claim that an object was closed or deleted.

Enrollment precedes pointer fetch and scheduling. A move-only `Permit<T>`
retains an active parent until its destructor, including after `consume()`.
The result phases are `Accepted -> Executing -> ResultReady -> Consumed`;
`not_scheduled()` is an explicit actual no-work outcome before execution.
`access()` is the protected pointer-fetch API and remains valid for accepted
parents after close. The producer separately calls `scheduling_complete()`
after actual scheduling and cache/event registration, or its synchronous or
no-work outcome. Phase and scheduling updates share the state mutex, so a
task may execute while its producer finishes registration.

Two drains are necessary:

1. `retire(key)` closes new enrollment and reserves a single cleanup leader.
   Before PSO shutdown, `drain_scheduling()` waits accepted producers that
   have not finished dispatch/registration. Otherwise a pre-close accepted
   producer could still add a state after the PSO cache's drain snapshot.
2. The leader releases no parent authorization, runs existing task-container
   shutdown/flushes outside the controller mutex, then `drain()` waits all
   execution, result handling and retained scope cleanup. Only then may
   `owner()` expose the exact owner to inner retirement and cleanup.
   `cleanup_complete(true)` reports the actual inner cleanup/join outcome;
   `destroy()` deletes that exact adopted pointer and generation once.

The cleanup/join outcome is an integration obligation, not inferred by the
outer controller. The reservation is bound to its current thread; followers
wait for actual deletion or sticky failure and never replay cleanup.
Reentrant retirement on the leader thread returns `Reentrant` without waiting.
Snapshots, enrollment rejection and destructor/cleanup/backend callbacks run
without a held controller lock. CV waits release that lock. A retiring caller
must not itself retain a parent or hold resources needed by accepted parents.
This does not settle the broader callback wait graph.

Any unfinished parent, missing scheduling completion, abandoned retirement,
explicit parent failure or failed cleanup leaves sticky `Failed`, retaining
the first failure. No later operation authorizes deletion or replacement.
Failed ownership is deliberately retained/leaked in the single slot rather
than freed implicitly when the last shared control reference disappears.
Destroying the controller with a live publication likewise records failure
and does not implicitly delete it. This is bounded unsafe containment, not a
successful shutdown or a recovery strategy. The external controller must
outlive publication operations and their callbacks; retained permits/reservations
keep its state available, not the controller facade's C++ lifetime.

## Selected UE Proposal

The three actual ORIGINAL inputs are the current working bytes, not pristine
Git substitutes. Their paths below are relative to `Engine/Source/Runtime/RHI/`.

| File / ORIGINAL location | Proposed behavior |
| --- | --- |
| `Public/DynamicRHI.h:1007,1136-1140` | Externally owned controller; ordinary direct entry enrolls before any raw `GDynamicRHI` load. The retained-parent overload calls `Parent.access()` before loading the compatibility alias or dispatching virtually, checks pointer equality, preserves the actual result and marks `result_ready()`. Queued tasks call this overload without re-enrollment after close. |
| `Private/DynamicRHI.cpp:35,71,294,323` | One controller definition. Normal creation retains the original raw alias for initialization; successful initialization explicitly transfers ownership to the controller. Initialization is serialized and concurrent compute entry before publication is unsupported. NullRHI keeps its original engine/process lifetime and is not adopted. |
| `Private/DynamicRHI.cpp:423-450` | Retirement closes scheduling at entry. Leader drains accepted scheduling before existing PSO shutdown, preserves the original immediate flush, drains parents, invokes the exact retained owner's Shutdown, then controller-authorized deletion. Followers cannot repeat PSO shutdown or physical delete. NullRHI flushes and the original resource-tracking conditions remain. |
| `Private/PipelineStateCache.cpp:3232-3328` | Normal entry enrolls before cache lookup. The synchronous path retains authorization through result assignment, hitch/failure checks, cache publication and return-scope cleanup; a cache hit records an actual no-work outcome. Async dispatch explicitly passes the same retained parent into the task. |
| `Private/PipelineStateCache.cpp:2776,2942,3099` | `FCompilePipelineStateTask` stores the shared scope's permit as its first member, released after dependent members. CompilePSO uses the retained overload, keeps original failure/precache/shader handling and consumes only after the selected result/bookkeeping/breadcrumb tail. The later task destruction still retains the parent. |
| `Private/PipelineStateCache.cpp:2018,2480,3940-4000` | Public precache entry enrolls before the raw cache pointer load, then explicitly propagates the parent through the member/template/OnNew APIs. Existing duplicate/disabled/null-shader branches record no work. Task-graph and pool launch arguments retain the same parent; sync retains it through PrecacheFinished and outer bookkeeping. |

The UE scope uses `std::shared_ptr<Permit<FDynamicRHI>>` to retain one
move-only permit in both producer and task scopes. The producer performs only
scheduling completion once dispatch/registration returns; the executing task
performs result consumption. The last retained scope releases admission.
This is explicit capability propagation, with no TLS borrowing or implicit
fresh enrollment by accepted tasks.

The proposal changes only RHI files. The reviewed A owner proposal changes
six VulkanRHI files, so patch target sets are disjoint. Semantic composition
still requires A's inner three-stage cleanup and W's actual service drain/join
to complete inside the Shutdown interval, after outer parents drain.
`cleanup_complete(true)` after a normally returned void Shutdown is conditional
on that composition: it does not invent a worker join or a recoverable cleanup
result. No owner API change or second queue was needed here.

NullRHI receives the original direct path and existing flush behavior, without
claiming new lifetime protection. Unsupported initialization/replacement
orders and admission refusal use explicit abort containment in the enabled
proposal, not fabricated null RHI results or forced cancellation. Shader
references, original failure handlers, task/pool choices and thread predicates
remain in place. No patch was applied to ORIGINAL or a used build copy.

## Files And Verification

| New file | Purpose |
| --- | --- |
| `scripts/carla/carla_parent_admission.h` | Single canonical publication, scheduling, retained parent and exact deletion implementation |
| `scripts/carla/patches/ue-rhi-parent-admission-default-off.patch` | Actual three-file UE hook proposal, default 0 plus unconditional enabled `#error` |
| `scripts/carla/check_parent_admission_patch.py` | Fixed-root identities, read-only ORIGINAL apply check, temporary selected-copy application, disabled token equivalence and exact selected hook-shape checks |
| `tests/carla_parent_admission_fixture.cpp` | Same canonical code and reviewed owner header; CV/event interleavings, explicit task scopes and fake callbacks |
| `tests/test_carla_parent_admission_native.py` | Bounded host GCC builds, 21 scenarios, NDEBUG invariants, CLI and ELF checks |
| `tests/test_carla_parent_admission_patch.py` | Real hook/mutation checks and selected actual compute fragments compiled against fake UE task types |
| This document | Contract, ownership, composition, evidence and remaining gates |

The 21 canonical scenarios include acceptance before close, close before
enrollment, queued execution after close, registration after close, direct sync
protection, multiple parents/moves, finite capacity, foreign/stale keys,
publication visibility, exact address reuse, replacement, concurrent close
and a follower arriving during deletion, abandonment/failure with zero false
destruction, reservation moves/wrong-thread rejection, and reentrant fake
backend/cleanup/destructor callbacks. No sleeps or randomized scheduling are
used. Two invalid API cases abort under NDEBUG; fixture forced failure also
remains effective.

The 22 single-mutation checks reject lost/moved pointer protection, new
enrollment in a retained call, dropped result/consume/scheduling transitions,
missing scheduling/parent drains, ownership/publication/deletion bypass,
missing graph/pool propagation, hidden compile stops and default-on changes.
This lexical comparison is deliberately limited; it is not semantic
source-wide safety or a C++ compiler.

The selected fragment build extracts the actual global wrappers, task member
and constructor declarations, CompilePSO compute branch, normal InternalCreate
and precache OnNew bodies from the temporarily patched files. Fake types
exercise normal sync/graph and precache sync/graph/pool plus direct entry:
six actual fake backend results and six controlled deletions. Fake dispatch
is immediate and there is no new queue. This establishes only that those
fragments compile against those fake types. It does not compile full tasks,
the generic cache template, whole translation units, UE headers or UE ABI.
An additional host-only extraction of the actual enabled guard must fail
compilation with its unconditional `#error`.

Native commands use existing `native_command` and `BUILD_FLAGS`: C++17,
`-O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread -fno-exceptions -fno-rtti`;
canonical fixture also uses `-fno-elide-constructors`. The selected fake task
build permits unused fake parameters with `-Wno-unused-parameter`. Compile
wall/CPU/file bounds are 45s/35s/64MiB; run bounds are 10s/5s/4MiB; at most
2 affinity CPUs, AS 1GiB, core 0, retaining tighter inherited limits.

Original delivery verification at `5e42106` (history):

```text
python3 -B -m unittest -v tests.test_carla_parent_admission_native tests.test_carla_parent_admission_patch tests.test_carla_owner_adapter_native
  26 unittest methods PASS, 0 skipped, 8.540s
  11 new methods + 15 existing owner methods; repeated development runs
  are not added to this count.
python3 -I -B -S scripts/carla/check_parent_admission_patch.py
  PARENT_ADMISSION_PATCH_CHECK_PASS
  3 source files / 251903 bytes; coverage PARTIAL; full_ue_build UNBUILT
  Includes read-only git apply --check on ORIGINAL, applies only to a
  temporary selected copy, and compares final ORIGINAL bytes/identities.
git diff --cached --check -- . ':(exclude)scripts/carla/patches/ue-rhi-parent-admission-default-off.patch'
  PASS, exit 0
git -c core.whitespace=-blank-at-eol,-space-before-tab diff --cached --check -- scripts/carla/patches/ue-rhi-parent-admission-default-off.patch
  PASS, exit 0; explicit artifact-only context-whitespace exceptions
```

The final test command builds eight temporary host programs/compile attempts:
two canonical parent fixtures, four existing owner fixtures, the selected fake
UE fragment program, and one expected compile-stop failure. Parent fixture
coverage includes 21 successful scenario processes, two expected SIGABRT
invariants, one forced assertion failure and four CLI rejections. The selected
fragment program runs six fake creates, with no output and exit 0. ELF checks
found no engine/GPU runtime dependencies.

Development found and corrected a duplicate constructor anchor, a comment lexer that
mistook URL text inside a string for a comment, and an address-reuse fixture
assertion that incorrectly assumed lifetime deletion count was always zero.
A one-line-context formatting experiment failed applicability and was
discarded. The `5e42106` artifact retained literal ORIGINAL context tabs/blank
lines, so its default whitespace check failed and the two historical
exception commands above were used. Those exceptions are not current
acceptance checks, and the offending representation is not required.
The default-policy correction below preserves every applied source byte.

## Source Identity And Read Bounds

Fixed ORIGINAL root:
`/home/my/workspace/autodrive/my-ad/third_party/unreal-engine`,
HEAD `5502950e1644fc3863fbd7274150d36c7ff3523c`.

| Selected source | Bytes | SHA256 |
| --- | ---: | --- |
| `Public/DynamicRHI.h` | 67725 | `9e47fb56ce09392c6de43059439f90396bd912f994fb7af342c0d95f7bf1d2a9` |
| `Private/DynamicRHI.cpp` | 34272 | `bbae01d79f0474b1eac43b7164b94b8c062e19b9492c1305263b59d1850a5b5f` |
| `Private/PipelineStateCache.cpp` | 149906 | `c79572ec0223dfb780426217bb879a02783deec8b7b4578c16a8997e19a8e5a3` |

Only these three unique ORIGINAL files were read: 251903 unique bytes.
The checker reuses the reviewed helper's bounded ordinary-file, every-component
no-follow opens and stable fd metadata, and compares before/after complete
bytes, hashes and identities. Git apply reads are conservatively charged one
complete selected set per invocation; temporary files do not expand ORIGINAL
scope. There was no engine tree scan or binary/PCH/object rehash. The existing
C report and selected receipt/link/path records were read without rerunning
its 22-file ORIGINAL verifier.

Conservative accounting through the final verification above is 112
full-file-equivalent reads / 9470317 bytes, below 32 MiB: seven selected
`sed`/`rg` reads charged the complete file (653712 bytes), and 35 complete
selected-set passes (8816605 bytes) cover generation/debug reads, checker/test
before/after reads and one full set charged per ORIGINAL `git apply --check`.
This is a content-read budget, not a claim about the number of OS read syscalls;
metadata and temporary-copy reads are separate. Only three unique ORIGINAL
files were involved, below the 24-file cap.

## Representation Cleanup

Cleanup date: 2026-12-05, Asia/Tokyo. The coordinator reported independent
review `ctx_889d5b3f5bf9` / `msg_9f32f6d5453e` found no concrete correctness
blocker within the single-slot / selected-compute PARTIAL scope. Cleanup
dispatch `ctx_a097090826f8` changes only this document and the patch artifact.
The five semantic G files remain exactly at
`5e4210642006ab784aedbbafcfa79def58d1ddf3`; no W or owner file was changed.

Before rewriting, a fixed-input temporary verifier pinned all seven G files
and six supporting files to their complete bytes at `5e42106`, read the three
ORIGINAL inputs with the existing no-follow helper, checked the old patch
read-only against ORIGINAL, and independently applied it to a selected
temporary copy. The old artifact is 21361 bytes, SHA256
`c2e451428f341a56a09777c56479f719cc3ea32121f40e6bdbf3f359dcac610f`.

`DynamicRHI.h` and `DynamicRHI.cpp` now use clean unchanged context anchors,
bare empty context records and identical delete/add pairs for tab-indented
context. No source tabs or actual patched bytes changed. The original
PipelineStateCache constructor edit lies between unchanged lines containing
trailing whitespace, with only tab-indented lines inside that interval.
Converting all those lines to pairs leaves no clean trailing context anchor
for default Git application; crossing the interval includes the trailing
whitespace in the artifact. The initial textual generator rejected that
interval before changing the repository.

The coordinator then explicitly authorized investigating a compact Git binary
**delta** for only `PipelineStateCache.cpp`, conditional on unchanged checks,
default apply flags, complete byte equality and no literal source payload.
In a temporary Git repository only, a binary attribute classified that one
input and default `git diff --binary --full-index` emitted two compact delta
records. No attributes, whitespace policy or configuration changed in this
repository or ORIGINAL. No reconstructed engine source or literal/full-source
binary payload is committed.

The binary section is 2230 bytes including its headers and final artifact
comment; the complete rewritten patch is 9388 bytes, SHA256
`9948d02b6cb9a077604807145bc2f1e761758d2de0f718b6b55010530cd09c96`.
Its full-index line is:

```text
index 229afea1812a47370ed5b97615f7f9690b175493..9a949bd537bf74b084cfd59ad91d69beb92b990c 100644
```

| Inspected Git record | Delta bytes | Compressed bytes | Base -> result bytes | Copy / insert bytes |
| --- | ---: | ---: | --- | --- |
| Forward `delta 3384` | 3384 | 983 | 149906 -> 153450 | 150506 / 2944 |
| Reverse `delta 419` | 419 | 400 | 153450 -> 149906 | 149874 / 32 |

The verifier decoded the Git base85/zlib records, parsed their size headers
and copy/insert instructions, checked every copy bound and result length,
and found no `literal` record. Repeated source copies explain the forward
copy count exceeding the base size; the payload contains only 2944 forward
insert bytes, not the complete 150 KiB source.

The index preimage identifies the exact pinned current working-file bytes,
not a substituted pristine tree or an assumption that the engine tree is
clean. This path's HEAD blob was also observed as
`229afea1812a47370ed5b97615f7f9690b175493`; other engine modifications are
neither overwritten nor certified. Default `git apply --check` reads the
current selected file and validates the delta against that preimage without
`--index`, `--binary`, `--unidiff-zero` or whitespace options.

Readable PSC semantic review remains available in the reviewed text proposal:

```text
git show 5e4210642006ab784aedbbafcfa79def58d1ddf3:scripts/carla/patches/ue-rhi-parent-admission-default-off.patch
```

The unchanged checker's `propose()` also retains the readable selected
insertions. The new artifact still names all three actual targets explicitly;
the unchanged checker applies it to selected copies and compares the same
enabled hook shape and disabled original tokens. No checker relaxation,
hidden source reformat or new enabling procedure was introduced.

Both patches were independently applied to separate temporary copies of the
same pinned three-file inputs. All three resulting full byte strings,
lengths and SHA256 hashes match, in addition to enabled/disabled token
equivalence and disabled equivalence to ORIGINAL:

| Applied source, relative to RHI | Old bytes | New bytes | Identical old/new SHA256 |
| --- | ---: | ---: | --- |
| `Public/DynamicRHI.h` | 69443 | 69443 | `7900e6cb299b09885c3e712396fb4c9f2ae2d92f542cb4c0f0be5e7a6bceab52` |
| `Private/DynamicRHI.cpp` | 36481 | 36481 | `2fa2436c2d3cdf5aff6a98813ca00b1a7d7c71102e136de3d89bd8f5b6a1e609` |
| `Private/PipelineStateCache.cpp` | 153450 | 153450 | `dac17977dbc1c2f8ab9b73e88cde21c7e0a8de9db729d3379119ff7b54a5d147` |

The five semantic G files were pinned and remain unchanged:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/carla_parent_admission.h` | 15761 | `6cb15d6aaa0066abf51d787f547de0c1119f558fcbcccba8ff0b6f647b1f40a5` |
| `scripts/carla/check_parent_admission_patch.py` | 22373 | `e52035ff26875ad1ee4706e3816231605868e2f7d4ab702e8c302ffa4c3a6c47` |
| `tests/carla_parent_admission_fixture.cpp` | 18036 | `48e9a75339cf30ee014a7e1dbadd0c00beeefc69d7f8351919b608f6b8b6b7e0` |
| `tests/test_carla_parent_admission_native.py` | 4685 | `ad785bab8d168fa08ac340b89f39bea821781848b01d4be199bfe67c5a7b490f` |
| `tests/test_carla_parent_admission_patch.py` | 16547 | `aa9090c30f8c2741792e1972b9602ee2f1c4fc23ba16754572a02435c5b7778b` |

The six pinned supporting files likewise match their base-commit full bytes:

| File | Bytes | SHA256 |
| --- | ---: | --- |
| `scripts/carla/carla_owner_admission.h` | 19128 | `f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72` |
| `scripts/carla/check_owner_adapter_patch.py` | 18973 | `a50fe5460308b244705a700177913f0170d334b8c9f72d1eecd3f7e888d9977e` |
| `scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch` | 15169 | `40645feaac3c8d57ec8a1cdf064eb72b9976101c1d4f14faf8f37b73382c9d7f` |
| `tests/test_carla_bridge_cpu_native.py` | 11625 | `367715e919945c578c17683606e6fe0e9be51aea2df50ba4f61e4965e04d7aa1` |
| `tests/test_carla_owner_adapter_native.py` | 7996 | `adc14a67a563ffbf1811bd04643673804715943c76fc220674290f48f6bfa3af` |
| `tests/carla_owner_adapter_fixture.cpp` | 28090 | `6e989569570f3048f7c31cd601639650f4a8cf0fe309e5fc6e7f5093e95dde87` |

Cleanup commands actually executed:

```text
python3 -I -B -S /tmp/carla-parent-format-ctxa097.py prepare
python3 -I -B -S /tmp/carla-parent-format-ctxa097.py rewrite
python3 -I -B -S /tmp/carla-parent-format-ctxa097.py compare
  PATCH_REPRESENTATION_BYTES_IDENTICAL
  Read-only ORIGINAL old/new apply checks, separate selected-copy applies,
  all three complete byte comparisons and both branch comparisons PASS.
python3 -I -B -S scripts/carla/check_parent_admission_patch.py
  PARENT_ADMISSION_PATCH_CHECK_PASS; PARTIAL / UNBUILT / runtime flags false
python3 -B -m unittest -v tests.test_carla_parent_admission_native tests.test_carla_parent_admission_patch
  11 methods PASS, 0 failures, 0 skips, 4.902s
python3 -I -B -S /tmp/carla-parent-format-ctxa097.py final
  SOURCE_AND_SEMANTIC_IDENTITIES_UNCHANGED; four verifier source-set passes
git diff --check
git diff --check b27147c
git diff --cached --check
git diff --cached --check b27147c
git show --check HEAD
git diff --check b27147c HEAD
  Default-policy checks PASS, exit 0; HEAD here is the cleanup commit.
```

The focused run keeps the existing 2-CPU affinity, 1 GiB AS, core 0,
C++17/no-exceptions/no-RTTI/NDEBUG and wall/CPU/file bounds unchanged.
It includes the canonical parent scenarios, hook mutations, actual
enabled-guard compile rejection and fake selected-compute compilation.
The 15 owner methods and wider compatibility suite were not rerun for this
representation-only cleanup.

Premature failures are retained as history: an initial pin list included a
nonexistent `tests/__init__.py`, rejected before any ORIGINAL read; two textual
generation attempts rejected the constructor interval before a repository
edit. The first delta candidate trimmed a required binary-record terminator;
Git reported a corrupt record and left PSC unchanged in the selected copy,
so the full-byte comparison rejected it before any repository edit. Keeping
the terminator and a final artifact comment corrected that candidate; only
the subsequent fully compared representation was written here.

The final ORIGINAL recheck uses the same no-follow helper and verifies full
bytes and fd/path identity metadata against the initial three-file snapshot,
plus unchanged HEAD. This cleanup's conservative budget is 13 full selected
set passes / 39 full-file-equivalent reads / 3274739 bytes: four passes in
the temporary comparison verifier, three in the standalone checker, six in
the focused test class and its CLI check. Only the same three ORIGINAL files
were read, totaling 251903 unique bytes; metadata and temporary-copy reads
are separate. No new tree scan, prepared/ORIGINAL write, build003 change,
engine compile/preprocess, runtime execution or whole-producer claim occurred.

All current whitespace checks use repository defaults, with no path
exclusions, flags or policy changes. Historical `5e42106` retains its original
failure; the cleanup commit and combined G change from `b27147c` use the
corrected artifact. Default-off, unconditional enabled `#error`, PARTIAL
scope, inner cleanup/actual join obligations and all remaining gates below
are unchanged.

## Remaining Gates

The controller protects only objects explicitly adopted by it and callers
enrolled before access. Every competing physical delete and owner teardown
must obey that rule. Concurrent direct Vulkan Destroy, partial initialization,
cached raw Device/manager getters, independent application/plugin producers
and other RHI wrappers remain outside this selected integration. A token check
inside a member or a new signature cannot retroactively protect an already
loaded raw pointer or vtable. Existing game/render/RHI thread prerequisites
and absence of conflicting direct teardown are still required.

Returned RHI pipeline/shader refs, borrowed layouts and last-reference or
deferred-deletion work after parent scope exit do not inherit a parent permit.
Those tails can still touch Device; no complete tail-lifetime policy is added.
The original no-render-thread, NullRHI, file-cache and pool evidence remains
conditional, and graphics/work-graph paths are not enrolled here.

Actual future worker drain/join, callbacks and caller-held locks, allocator/
debug/log/ensure sinks, failure handles, effective macro/include paths and
build input/action/output identity remain gates. No engine compiler,
preprocessor or build was run; host-only extracted fake fragments do not
change this. No UE/CARLA/Vulkan/driver/GPU execution, Docker, Craft, network,
installation or system write occurred. Full engine compilation and runtime
acceptance remain unperformed; `bridge=NOT_IMPLEMENTED`, `coverage=PARTIAL`,
`profile_enabled=false`, `engine_runtime_tested=false`,
`gpu_runtime_tested=false`, `carla_runtime_accepted=false`,
`fault_reproduced=false`.

## Independent Review And Main Integration

Review `ctx_889d5b3f5bf9`, receipt `msg_9f32f6d5453e`, found no concrete
correctness blocker within the stated single-slot/selected-compute scope.
Twenty-six methods passed with zero skips, including the fifteen adjacent
owner methods. The representation cleanup above changed no semantic files.

Main integrated the implementation and cleanup as `2f8c401` and `03eb001`.
The coordinator independently applied both old and new patches to separate
temporary selected copies and compared all three complete byte strings and
hashes above. The five semantic files remain identical to `5e42106`, the
9388-byte artifact has only the two inspected delta records for PSC and no
literal source payload, and ORIGINAL bytes/metadata stayed unchanged.

`make carla-parent-admission-check` passed in main: three sources / 251903 B,
PARTIAL, UNAPPLIED/UNBUILT and all runtime/profile flags false. The two G test
modules were added to `make test-carla-compat`, which actually passed
432 methods in 61.712 s, zero skips, including G's eleven focused methods.
The prior W/V-only 421-method checkpoint remains historical. Added
`make test-carla-parent-admission`; read the
[learning guide](carla-worker-vulkan-learning-20261205.md) for file purposes.
Inner UE service wiring, complete producers/ref tails and runtime acceptance
remain unproved; adopting one publication does not certify all raw callers.
