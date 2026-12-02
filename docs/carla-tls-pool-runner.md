# Bounded CPU TLS Module Pool

Both existing CPU entry points accept `--profile module-pool`. The default
`loader-order` profile keeps its existing command, source manifest, nine cases,
and success JSON contracts. A loader-order pass cannot satisfy a module-pool
comparison.

```bash
python3 scripts/carla/probe_tls_offline.py --profile module-pool
python3 scripts/carla/run_tls_historical_cpu.py \
  --profile module-pool --preparation-dir /absolute/path/to/preparation
```

The second command only plans the comparison. Historical execution requires
coordinator review followed by an explicit `--execute` on that same command.
There are no arbitrary command, image, or library overrides. Source overrides
must exactly match the reviewed local profile sources. Missing native sources
fail; runners never create substitute native implementations.

The host snapshots exactly `pool_module.cpp` and `pool_probe.cpp`. The historical
snapshot adds `container_task.py`; its manifest contains `profile=module-pool`
and must have exactly that file/hash set. The isolated image command preserves
the existing `/usr/bin/env -i ... /usr/bin/python3 -I -B -S` entry point and adds
only `--profile module-pool`. Image configuration, effective container
configuration, snapshot receipts, full rootfs tar, dependency identities,
container exit, and identity-bound cleanup use the existing historical gate.
Host reports keep the two native hashes in `source_sha256` and separately
record the compile/validation helper's `container_task.py` hash in
`controller_source_sha256`; controller source drift during the run fails.

Both runners compile the same native sources with existing GCC tools.
`pool_module.cpp` is compiled twice with `TLS_POOL_ID=1` and `TLS_POOL_ID=2`,
C++17, `-O2 -g -DNDEBUG -fPIC -shared -Wall -Wextra -Werror`,
`-fvisibility=hidden -ftls-model=global-dynamic -mtls-dialect=desc`.
Both DSOs must contain `R_AARCH64_TLSDESC` relocations. `pool_probe.cpp` is
compiled as C++17 with `-O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread -ldl`.
The retained binaries are exactly `libtls_pool_1.so`, `libtls_pool_2.so`, and
`tls_pool_probe`, under the run's executable `build` directory.

There are three fresh processes per mode: `pool-reuse`, `pool-reload`, and
`thread-recreate`. Every process has four threads, 20 rounds, 1000 iterations,
two modules, and 80 completed jobs. Reuse loads and closes two modules total;
the other modes load and close 40. Each invocation has this fixed argument
shape:

```text
tls_pool_probe MODE BUILD_DIR 4 20 1000 MAPS_OUTPUT TRACE_OUTPUT
```

The wall-time bound is 180 seconds with at most two affinity CPUs. The
historical container retains the two-CPU quota, 1 GiB memory/no extra swap,
64 PIDs, no network/devices, read-only rootfs, dropped capabilities, and
no-new-privileges. Host pool subprocesses receive inherited hard/soft limits
of at most 1 GiB address space, 180 CPU seconds, and no core dumps; existing
tighter hard limits win. Fixed GCC compile commands use a 64 MiB per-file
limit, including assembler/debug temporaries and compiler output files.
Fixture runtime processes and other commands use a 4 MiB per-file limit.
Host reports record both ceilings in `compiler_file_limit_bytes` and
`runtime_file_limit_bytes`. This phase selection is internal to the reviewed
commands; there is no command-line file-size or command override. Compiler
and runtime stdout/stderr are still read with the separate 4 MiB log bound,
and fixture traces must remain within 128 KiB.
The host runs fixed reviewed commands, compiles sequentially, and starts at
most four native worker threads per fixture process. Host reports record
`worker_threads=4` and this `child_process_policy`, without a `pids_limit`
claim. The runner does not modify `RLIMIT_NPROC`, which counts unrelated
tasks across the invoking UID, or configure a host PID cgroup. The historical
Docker cgroup still requires exactly `PidsLimit=64`. The host process affinity
follows the existing host runner behavior.

Every success JSON object must exactly contain the native pool contract:
`POOL_FIXTURE_PASS`, matching mode, fixed counts, matching module load/close/
unload counts, and boolean `gpu_libraries_mapped=false`,
`carla_runtime_accepted=false`, and `fault_reproduced=false`. Integer fields
cannot be replaced with booleans, floats, or strings. Extra/missing fields and
duplicate JSON keys fail.

The bounded, newline-terminated JSONL trace is retained per process under
`traces/REPEAT-MODE.jsonl`. It has these exact event shapes, with integer
`module` values `1` and `2` in that order:

```json
{"event":"module_load","round":1,"module":1}
{"event":"round_complete","round":1,"jobs":4,"tls_isolation_verified":true}
{"event":"module_unload","round":20,"module":1,"unmapped":true}
```

For reuse, both load events precede round 1, every round completes in order,
and both unload events follow round 20. Other modes load both modules, complete
the round, and verify both unmapped after close on every round. Reuse has 24
events and each other mode has 100. The verifier requires the complete event
sequence, including every successful unload check, with a 128 KiB trace bound.
No extra events, skipped modules/rounds, duplicate fields, or reordered events
are accepted.

Stdout, stderr, exit files, raw final-case maps captured while modules remain
loaded, traces, build commands/logs, source copies, and binary hashes remain
available on failure. Required executable/DSO mappings are verified from actual
mapped device/inode identities and bounded file bytes. GPU/driver mappings and
unexpected output binaries fail. The historical launcher independently checks
all nine cases, raw JSON types, exact native/build commands, raw exits and
traces, pinned loader/libc, and every mapped image dependency against the
complete verified rootfs tar. A zero container exit and successful cleanup
remain mandatory.

Host success is `POOL_HOST_FIXTURE_PASS`; historical success is
`HISTORICAL_CPU_POOL_FIXTURE_PASS`. Pool plans and reports explicitly retain
`profile=module-pool` and `rounds=20`. These synthetic CPU outcomes never claim
CARLA runtime acceptance or reproduction/fix of the historical GPU fault.

```bash
python3 -m unittest discover -s tests -p 'test_carla_tls_pool_runner.py' -v
python3 -m unittest discover -s tests -p 'test_carla_tls_*.py' -v
```

Historical tests use fake Docker only. Native pool host coverage explicitly
skips when the separately reviewed native files or existing AArch64 tools are
absent. No Docker create/start/export/remove is performed by these tests.

The separately executed [host and historical-image comparison](carla-tls-pool-results-20261202.md)
passed all nine processes on each side, including independently verified
trace/unload evidence and historical-container cleanup. These are synthetic
CPU results; the CARLA/NVIDIA fault remains unresolved.
