# Callback Wait Graph CPU Model

This implements the [frozen contract](carla-callback-wait-contract.md) using only
Python's standard library. Run from this local DGX Spark repository:

```sh
python3 -B scripts/carla/callback_wait_model.py --all
python3 -B -m unittest discover -s tests -p test_carla_callback_wait.py -v
```

The CLI reads the fixed ten scenarios in
`config/carla/bridge-callback-waits-20261203.json` and the two existing owner/cache
audit JSON files. It accepts no input path, command, backend, lock policy or
engine source option. It does not read UE source files or invoke a subprocess,
thread, engine, GPU, Vulkan, CARLA, driver, Docker, Craft or network operation.
The unit test additionally invokes this same CLI in an isolated Python subprocess,
limited to two affinity CPUs, 1 GiB address space, 10 CPU seconds, 15 seconds wall
time, 4 MiB files and zero core dumps, preserving tighter inherited limits.
The ordinary CLI command does not set these test subprocess limits.

## Meaning of a Graph

Actors represent logical execution stages, not necessarily distinct OS threads.
A callback on a worker can be a separate graph actor without implying another
thread. `A -> B` declares that A is synchronously blocked until B completes.
All dependencies, holders and requests must coexist at one simultaneous snapshot,
and holders must retain their listed locks throughout these waits. These are
explicit input assumptions. The analyzer cannot infer temporal coexistence from
a graph or from audit finding references.

An eventual completion relationship or asynchronous scheduling alone supplies no
blocking wait edge. If caller releases a lock before waiting, omit that holder;
if caller only schedules work and does not block, omit caller's wait edge.
Tests apply both mutations to a cyclic fixture and verify the cycle disappears.
These hypothetical mutations do not recommend releasing a real UE guard: doing
so could invalidate resource lifetime or cache protection and needs separate review.

The analyzer first adds declared mandatory blocking dependencies. It then adds
requester-to-holder edges for conflicting requests: Shared conflicts with an
Exclusive holder; Exclusive conflicts with either holder mode. Shared/Shared
and an unheld independent lock produce no edge. Conflicting self requests
produce self cycles because the modeled locks are not reentrant.

A directed cycle produces `CYCLE` first, even if coverage is incomplete or
unknowns remain. The report retains every unknown and returns a closed witness
whose consecutive actors are connected by actual graph edges. An acyclic graph
with incomplete coverage or nonempty unknowns produces `UNKNOWN`; only an acyclic
graph declared complete with no unknowns produces `SAFE_IN_MODEL`.
`analyze_case(case)` is the pure, expected-label-independent analysis function
for already validated synthetic cases.

## Fixed Cases

| Scenario | Classification |
| --- | --- |
| `independent-callback-lock` | `SAFE_IN_MODEL` |
| `shared-read-compatible` | `SAFE_IN_MODEL` |
| `caller-compute-lock` | `CYCLE` |
| `cache-write-upgrade` | `CYCLE` |
| `wrapper-lock-before-enqueue` | `CYCLE` |
| `shutdown-lock-across-drain` | `CYCLE` |
| `recursive-worker-wait` | `CYCLE` |
| `unknown-log-sink` | `UNKNOWN` |
| `null-allocator-debug-unknown` | `UNKNOWN` |
| `external-cache-users-unknown` | `UNKNOWN` |

Each scenario explicitly declares simultaneous blocking waits, retained locks,
and conditional callback targets where no target was observed. The cache audit
observes optional caller `ComputePipelineLock`, caller cache Shared scopes,
wrapper diagnostic locks and debug callback logging paths; the hypothetical
worker waits and callback lock targets are additional assumptions, not observed
UE facts. `source_refs` must resolve to `findings` in the matching existing
`owner-lifecycle` or `cache-callbacks` report. Unknown/proposal IDs are rejected.
Finding prose is never executed or treated as semantic proof, and these
references cannot establish that a lock and a wait actually coexist.

## Input and Failure Behavior

Every input file is bounded to 256 KiB. The existing
`check_bridge_source_audit.py` supplies strict JSON parsing, audit-schema
validation and `ReadOnlyInputs`; the helper and audit files are unchanged.
This only validates the audit JSON and finding references, not UE byte receipts
or the correctness of their conclusions.

The model enforces exact fields and JSON types, fixed case names/order/expected
labels, ASCII lowercase names, all collection/text limits, actor references,
unique actors/locks/dependencies/holder actors/request actors and valid lock
modes. It rejects contradictory Exclusive holder snapshots, duplicate JSON keys,
NaN, Infinity, floating point overflow and bool/float substitutes for integers.

Read paths reject root, ancestor and leaf symlinks, including loops. Linux
`O_PATH` pins regular leaf inodes before any data open, rejecting special files
without reading devices or blocking on FIFOs. Bounded reads check file identity,
size and timestamps before and after reading; a final recheck walks all input
paths again after analysis. This detects observed drift but does not provide an
atomic filesystem snapshot or protection after the final observation. It requires
Linux `O_PATH` and procfs.

Success emits one JSON report, `CALLBACK_WAIT_MODEL_PASS`, after all ten cases
and final input checks pass, with exit 0. All format, read, reference or expected
classification failures return exit 2 with a reason on stderr and empty stdout.
There is no partial PASS. Tests independently check the expected classifications
and actual witness edges, plus compatibility, conflicts, self/long/disconnected
cycles, broken edges, actor ordering, unknown priority, strict schemas, bounds,
finding categories, symlinks, special files, read drift and CLI rejection.

## Limits and Open Gates

Coverage means coverage of the explicitly declared hypothetical graph, not
coverage of real UE code, callbacks, runtime configurations or OS threads.
Shared/Shared compatibility assumes no additional writer dependency. The model
does not simulate RW fairness, writer preference, starvation, lock upgrade
atomicity, future scheduling, asynchronous interleavings or resource ownership.
Those omissions cannot establish real safety from an acyclic snapshot.
`SAFE_IN_MODEL` is never proof of UE safety, and `CYCLE` is never a claim that
a real UE deadlock was reproduced. No timeout is used as cycle evidence.

Real callback affinity, reentry, transitive logging/ensure/stack trace
dependencies, target binary macros, cache users outside the compute queue,
owner admission, teardown and producer coverage remain separate evidence gates.
The report always has `profile_enabled=false`, `engine_integration=false`,
`gpu_runtime_tested=false`, `carla_runtime_accepted=false` and
`fault_reproduced=false`; there is no option to enable a bridge.
ThreadSanitizer is `NOT_RUN` because this is Python graph analysis without an
instrumented native build. No actual backend or intentionally blocked runtime
threads are constructed, and no GPU or CARLA acceptance is implied.

The [final main-workspace record](carla-callback-wait-results-20261203.md)
contains the independently reviewed ten-case result, raw run path, input hashes,
cycle-witness checks and remaining real integration evidence requirements.
Use `make carla-callback-wait` to rerun the fixed graphs and
`make test-carla-callback-wait` for the focused tests.
