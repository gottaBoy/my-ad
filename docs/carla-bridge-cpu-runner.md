# Bounded Local CPU Bridge Mock Runner

The runner implements the local execution and evidence boundary in the frozen
[CPU contract](carla-bridge-cpu-contract.md), read with the
[bridge design](carla-vulkan-bridge-design.md). It exercises separately reviewed
portable C++ sources with fake handles and a fake backend. A CPU mock pass does
not establish real UE ownership, Vulkan integration, driver safety, CARLA
acceptance, or reproduction of the historical fault.

```sh
python3 -B scripts/carla/run_bridge_cpu_mock.py
python3 -B -m unittest -v tests.test_carla_bridge_cpu_runner
```

The runner accepts no configuration arguments. It requires existing Linux
`/proc`, Python standard-library facilities, and GCC found only through
`/usr/bin:/bin`. Missing tools or reviewed sources fail with exit 2 and a
retained failure report. It never creates substitute native implementations,
installs dependencies, uses Docker, starts CARLA/UE/Craft, or invokes GPU APIs.

Each invocation creates a fresh directory:

```text
artifacts/carla-bridge-cpu/bridge-cpu-<UTC>-<unique>/
  run_bridge_cpu_mock.py
  build/bridge.h
  build/bridge.cpp
  build/probe.cpp
  build/bridge_cpu_mock
  compile/{command.json,stdout,stderr,exit,process.json}
  cases/<scenario>/{command.json,stdout,stderr,exit,process.json,maps}
  tmp/
  result.json
```

The three files under `build/` are source snapshots. Compilation runs in that
directory, sequentially, using the resolved existing GCC path and these exact
arguments:

```text
g++ -std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror -pthread bridge.cpp probe.cpp -o bridge_cpu_mock
```

The default and only case set is all 17 frozen scenarios, each once in a fresh
process, in contract order. Each native command is exactly
`bridge_cpu_mock SCENARIO`. Expected fake backend calls total 23, including
five caller fallback calls. Counts are checked separately for every scenario;
an aggregate count cannot replace those checks.

Each child receives a minimal environment containing only fixed `PATH`,
`LANG`, `LC_ALL`, GPU visibility exclusions and the run's `TMPDIR`. Runtime
children additionally receive `CARLA_BRIDGE_MOCK_MAPS`, pointing to a previously
absent case output file. Loader, compiler, Python and user environment injection
variables are not inherited. The native program must create its maps file
exclusively, reject symlinks and existing files, and sample `/proc/self/maps`
after joining its threads.

Children use at most two CPUs from the parent's allowed affinity, at most 1 GiB
address space, and no core dumps. Compilation has a 60-second CPU/wall ceiling;
each case has a 10-second CPU/wall ceiling. A 180-second deadline also bounds
the sequence of child commands. Tighter inherited hard limits win.
`RLIMIT_FSIZE` is 64 MiB for compiler children and 4 MiB for runtime children.
The parent drains both output pipes into independently capped 4 MiB logs,
including during compilation. It kills the child process group and reaps the
child on wall timeout or log overflow, retaining the actual exit or signal,
partial bounded logs, command, and failure details. It never changes the
parent's affinity/resource limits or the UID-wide `RLIMIT_NPROC`.

Native success requires exit 0, completely empty stderr, and exactly one JSON
object with the contract's complete field set. Every field is checked for both
exact value and exact Python/JSON type. Booleans cannot stand in for integers,
floats cannot stand in for integers, and integer zero cannot stand in for false.
Missing, extra, duplicated, malformed, nonfinite or trailing JSON fails.
`schema_version=1`, `BRIDGE_CPU_MOCK_CASE_PASS`, the requested scenario and its
counts, `all_workers_joined=true`, and all four product boundary flags are
mandatory. JSON alone is not proof of the native implementation's assertions.

The controller independently reads the retained raw exit, stdout, stderr and
maps. Maps must include an executable segment of the exact built path with the
actual file's device and inode. Bounded file bytes and SHA256 must agree with
the pinned executable receipt. Each mapped file is read and hashed with a
128 MiB bound; at most 16 distinct files and 4096 mapping entries are accepted.
Only the expected executable and standard C/C++ runtime libraries from system
library directories are allowed. GPU/driver names, unexpected binaries,
deleted files, missing/malformed maps, incorrect identity and unexpected
anonymous executable mappings fail. These are evidence checks, not a claim of
system sandbox isolation or proof that no transient library was ever loaded.

Source, header, controller, compiler and binary identities/hashes are retained.
Reads and new artifact files reject symlink components; new files use exclusive
creation. Receipts also retain size, mode and timestamps. The runner checks
source/controller/binary drift and previous artifact overwrites between cases
and at finalization. It then independently rechecks all 17 cases against their
raw evidence, rejecting missing, duplicate, extra or reordered cases.
Failure reports preserve previous successful cases, the failing case/stage,
and all evidence already produced; the first failure is retained alongside
additional final integrity errors. Failed runs exit 2. A fully verified run
exits 0 with `status=BRIDGE_CPU_MOCK_PASS` and `native_integration=PASS`.

Reports always retain boolean false for `engine_integration`,
`gpu_runtime_tested`, `carla_runtime_accepted` and `fault_reproduced`.
ThreadSanitizer is separately recorded as `NOT_RUN`; the runner does not relax
its ordinary memory limits for sanitizer shadow memory. A skipped or unavailable
sanitizer is never a pass.

The runner unit tests mutate every native schema field, types, counts and raw
evidence; exercise source/header/controller/binary and artifact drift; reject
symlinks, overwritten maps, missing tools and unexpected dependencies; and
exercise real limited subprocesses for timeout/reaping, log overflow and file
size failure. Their fake compiler produces inert evidence bytes, not a native
bridge implementation. The real integration test compiles and runs the
separately delivered sources when available. Before delivery it explicitly
skips with `NOT_RUN: reviewed native sources absent: bridge.h, bridge.cpp, probe.cpp`.
A skip establishes no native acceptance.

The [final main-workspace record](carla-bridge-cpu-results-20261202.md) includes
the delivered native implementation, review fixes and a real 17-case pass.
The runner's 34 tests, including native integration, passed without skips in
that workspace. `make carla-bridge-cpu` runs the fixture and
`make test-carla-bridge-cpu` runs both native and runner suites.
