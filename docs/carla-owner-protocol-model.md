# Standalone CPU Owner Protocol Model

This Python stdlib model implements the
[owner admission contract](carla-bridge-owner-protocol-contract.md) with fake
owners, backend statuses, and handles. Its scope follows the
[source audit findings](carla-bridge-source-audit-results-20261202.md): outer
admission starts before owner access and lasts through original-thread fallback,
result consumption, and map publication.

Run locally from the repository root:

```bash
python3 -I -B -S scripts/carla/owner_protocol_mock.py --all
python3 -I -B -S scripts/carla/owner_protocol_mock.py shutdown-waits-consume
python3 -B -m unittest discover -s tests -p test_carla_owner_protocol.py -v
```

The model imports only Python standard-library CPU modules. No compilation,
installation, engine, GPU, Vulkan, CARLA, Docker, Craft, network, driver, or
system changes are involved. The existing bridge mock remains separate.

## Decisions And Lifetime

The control block remains alive for the model's entire lifetime. Lifecycle
(`Open -> Closing -> Closed`) and health (`Healthy -> Poisoned`) are orthogonal:
poison can occur while Open or Closing, never changes lifecycle, and never
bypasses drain or join. Poison on Closed is rejected.

Three distinct decisions use the same condition-variable mutex:

1. `enter(generation, producer)` obtains an outer token while global admission,
   generation, and that producer allow entry. This touches control-block state,
   with no raw owner access.
2. `first_access_permission(token)` atomically grants access while globally
   Open and healthy. `capture_and_access(token)` normally makes this decision
   before accessing the fake device, manager, layout, module, and cache.
3. A worker dequeue or safe original-thread fallback commits one irrevocable
   backend decision. Poison blocks every decision that has not committed.

If shutdown closes admission before first-access permission, the caller receives
an explicit `Declined` disposition. It consumes that disposition and releases
its token, with zero owner access, backend call, fallback, or map publication.
This is a model disposition; actual UE cancellation/fatal handling is unimplemented.

If permission wins, the caller can begin raw work later and drain under Closing.
It retains its outer token through capture, cache hit, worker or safe fallback,
backend result consumption, and handle publication. No admission mutex is held
across raw work, backend execution, callbacks, publication, or thread join;
condition waits release it. A separate ledger lock protects simulated raw work.

`close_producer` only prevents new tokens from that producer. Existing tokens
can still obtain first-access permission while the global gate is Open and
healthy; other registered producers remain usable.

Poison cancels queued work and rejects future tokens and uncommitted fallback.
A pre-poison backend commitment can start its actual backend call after poison
and propagate its real fake status/handle, including an error status with a
nonzero handle. It cannot create a second backend call or silently retry.
Declines have no backend result or published handle.

`begin_shutdown`, `prepare_for_destroy`, and `direct_destroy` share one gate.
One closer closes global admission and all producers, waits for active tokens
to reach zero, signals the worker to stop, joins it outside the gate mutex,
then destroys the owner ledger. Concurrent closers wait for this same result;
only one worker join and one destruction occur. Direct destruction works before
the Prepare analogue has ever been called. Waiting for backend idleness alone
does not satisfy admission, consumption, publication, or destruction checks.

## Fixed Cases

Every fixed case runs one worker and checks token lifetime, completed
consumption, drain, actual worker join, and exactly-once destruction of each of
the five fake owners. Backend counts include original-thread fallback calls;
fallback counts are a subset.

| Scenario | Backend | Fallback | Peak Active |
| --- | ---: | ---: | ---: |
| `enter-before-access` | 1 | 0 | 1 |
| `cache-hit-covered` | 1 | 0 | 1 |
| `unsupported-fallback-covered` | 1 | 1 | 1 |
| `queue-full-fallback-covered` | 2 | 1 | 2 |
| `producer-close-race` | 1 | 0 | 1 |
| `shutdown-waits-consume` | 1 | 0 | 1 |
| `direct-destroy-shared-gate` | 1 | 0 | 1 |
| `generation-reject` | 0 | 0 | 0 |
| `poison-no-fallback` | 1 | 0 | 1 |
| `inflight-after-poison` | 2 | 1 | 2 |

`poison-no-fallback` uses one independent token whose fake backend triggers
poison and returns its real loss result. It then rejects future admission,
keeping peak active at one. A separate test covers a running and queued pair
with two independent admitted tokens, without changing the fixed JSON counts.

Each single-case command emits exactly one JSON object with exactly the
contract fields:

```json
{
  "schema_version": 1,
  "status": "OWNER_PROTOCOL_CASE_PASS",
  "scenario": "enter-before-access",
  "backend_calls": 1,
  "fallback_calls": 0,
  "active_peak": 1,
  "destroyed_after_join": true,
  "engine_integration": false,
  "gpu_runtime_tested": false,
  "carla_runtime_accepted": false,
  "fault_reproduced": false
}
```

`--all` buffers all ten cases before emitting one aggregate report. That report
has `schema_version: 1`, `status: OWNER_PROTOCOL_MODEL_PASS`,
`all_workers_joined: true`, the four false boundary fields, the ordered `cases`
array, and `thread_sanitizer` with `status: NOT_RUN` and an explanation.
ThreadSanitizer was not run on an instrumented native program, and this Python
model does not claim a sanitizer result. Sanitizer metadata is kept out of the
frozen single-case schema.

Validation rejects duplicate fields, missing or extra fields, reordered or
incomplete case sets, wrong scenario counts, non-finite JSON, and incorrect
types. JSON booleans and floating-point values cannot replace integer counters.
Errors exit 2, give a reason on stderr, and emit no partial stdout or PASS
result. Failure cleanup stops worker threads without inventing consumed
results, releasing unsafe tokens, or claiming safe owner destruction.

## Deterministic Evidence

The tests use `threading.Event`, `Condition.wait_for`, and thread joins.
Acknowledged predicates establish order; there are no sleeps or random retries.
Five-second latch/condition/join bounds turn a deadlock into failure. A timeout
never establishes success.

Supplemental tests force both shutdown-first and first-access-permission-first,
including raw work and safe original-thread fallback after Closing. They also
pause queue-full fallback during map publication and verify that owner
destruction still waits for consumption and the final token release.

The two-token poison test pauses the first independent token in its backend,
admits and queues a second independent token, and checks peak active two.
The first returns a simulated loss result and poisons health; the second
receives a decline without backend result or fallback. Both dispositions are
consumed, both tokens released, future calls rejected, and the worker joined
before exactly-once destruction. Backend/fallback totals are one/zero.

The concurrent-closer test pauses an active backend, starts separate shutdown
and direct-destroy threads, and waits for leader and follower acknowledgements
inside their shared gate. It runs both entrypoint orderings, proves callbacks
can acquire the gate while closers wait, and checks that both closers return
after a single actual join and destruction. Further tests cover poison during
Closing, post-poison backend starts with pre-poison commitment, stale
generation, producer close, missing consume, double consume/release,
premature destruction, wrong schemas, and a real fake-backend exception.

A supplemental failure test runs both concurrent closer orderings and injects
an owner-ledger destruction error after token drain and the worker's actual
join. Events acknowledge both closers and the destruction attempt before the
error is released. Both closers receive an explicit `ProtocolError` for that
same recorded failure, with one join, zero ledger destructions, no live caller
or worker threads, and no safe-shutdown claim. The CLI rejects the persistent
shutdown failure with exit 2, a stderr reason, and empty stdout.

CLI subprocess tests use existing Python in isolated mode, with at most two
allowed CPUs, 1 GiB address space, 10 CPU seconds, 4 MiB file size, and no core
dump. Inherited soft/hard limits are only lowered; parent limits, affinity, and
process-count limits are unchanged. No address-space limit is relaxed to make
ThreadSanitizer pass. The model itself does not alter resource limits.

## Meaning Of A Pass

A pass proves the stated ordering and accounting properties of this portable
CPU model. Python's mutex/CV ordering and explicit latches are the evidence;
this is neither a native memory-race proof nor a real-engine integration test.

Actual UE producer registration, ownership placement, callback/build-macro
coverage, cancellation/fatal behavior, cache users and allocator lock ordering,
target binary identity, and runtime behavior remain design-only unknowns.
The four engine/GPU/CARLA/fault fields remain false. No driver hang, device
loss, TLS fault, or CARLA defect is reproduced or repaired by this model;
real bridge implementation, GPU A/B/A, and product acceptance remain paused.

The [final main-workspace record](carla-owner-protocol-results-20261203.md)
includes the 10-case bounded run, the committed destruction-failure regression,
and the distinction between model ordering evidence and real UE acceptance.
`make carla-owner-protocol` runs all fixed cases;
`make test-carla-owner-protocol` runs the focused suite.
