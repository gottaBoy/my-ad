# CPU TLS Pool Fixture

This fixture widens the existing synthetic AArch64 TLS check to two unloadable
DSOs and three bounded worker-lifetime scenarios. It remains CPU-only: it does
not load CARLA, UE, Vulkan, CUDA, NVIDIA libraries, or a driver.

`pool_module.cpp` is compiled twice from the same source:

```text
g++ -std=c++17 -O2 -g -DNDEBUG -fPIC -shared -Wall -Wextra -Werror \
  -fvisibility=hidden -ftls-model=global-dynamic -mtls-dialect=desc \
  -DTLS_POOL_ID=1 pool_module.cpp -o libtls_pool_1.so
g++ -std=c++17 -O2 -g -DNDEBUG -fPIC -shared -Wall -Wextra -Werror \
  -fvisibility=hidden -ftls-model=global-dynamic -mtls-dialect=desc \
  -DTLS_POOL_ID=2 pool_module.cpp -o libtls_pool_2.so
g++ -std=c++17 -O2 -g -DNDEBUG -Wall -Wextra -Werror \
  pool_probe.cpp -ldl -pthread -o tls_pool_probe
```

The module exports only:

```cpp
extern "C" std::uint64_t* tls_pool_cells();
```

The returned module-local `thread_local` array contains a guard word
`0x12345678 + TLS_POOL_ID` and a value word initialized to zero. The TLS object
has internal linkage and hidden visibility, and has no destructor.

The executable accepts exactly:

```text
tls_pool_probe MODE BUILD_DIR THREADS ROUNDS ITERATIONS MAPS_OUTPUT TRACE_OUTPUT
```

`MODE` is `pool-reuse`, `pool-reload`, or `thread-recreate`. The native bounds
are threads `1..4`, rounds `1..20`, and iterations `1..1000`. `BUILD_DIR` must
be canonical and contain both canonical regular nonsymlink files
`libtls_pool_1.so` and `libtls_pool_2.so`. One optional entry named
`tls_pool_probe` is allowed only if it is a canonical regular nonsymlink file
equivalent to `/proc/self/exe`, the very running executable. Both a directory
containing only the two DSOs and the runner's combined three-file build
directory are supported. No other entry is allowed. Keep sources and observer
files outside that directory; observer paths must not overwrite a DSO or alias
the running executable. Each accessor is checked with `dladdr` before it is
used.

`pool-reuse` loads both modules once, runs a persistent pool through all rounds,
and checks that each worker retains its own value in both modules. `pool-reload`
starts the persistent pool before the first `dlopen`; every round loads both
modules, runs one acknowledged job per worker, joins the round logically, and
then unloads both modules. `thread-recreate` creates and joins a fresh worker set
for every loaded module generation. All worker coordination uses mutex and
condition-variable happens-before edges.

Before any successful `dlclose`, every worker acknowledges that its accessor
calls have ended and its local function/TLS pointers have gone out of scope or
been cleared. Persistent workers wait under the mutex between rounds; fresh
workers stay alive at a final barrier while their TLS addresses are checked,
then join. The caller clears its published jobs before unloading. The probe
checks `/proc/self/maps` for the exact canonical DSO path after `dlclose`. A
resident DSO is an error with exit status `2`; it cannot produce the success
JSON. `MAPS_OUTPUT` is captured while the final round's modules are still
loaded. `TRACE_OUTPUT` is bounded JSONL containing paired `module_load`,
`round_complete`, and verified `module_unload` events. Reuse loads use round
`1` and reuse unloads use the final round; the other modes pair both events
within each round.

Successful stdout is one JSON object with status `POOL_FIXTURE_PASS` and the
requested bounded counts. Errors use exit status `2` and plain stderr beginning
with `POOL_FIXTURE_FAIL: `. No GPU or CARLA acceptance is claimed:
`gpu_libraries_mapped`, `carla_runtime_accepted`, and `fault_reproduced` are
always `false`.

The native test compiles the two DSOs with the required TLSDESC flags, checks
relocations, exports, and dynamic dependencies with `readelf`, and exercises
all three scenarios at minimum and default bounds. Compiler and probe child
processes have at most two affinity CPUs and finite timeouts. Negative cases
include malformed inputs, incomplete/extra/symlink/wrong-identity modules,
inherited accessors, broken initial/retained TLS values and guards, observer
errors, and a deliberately `NODELETE` test module. The runner's combined
three-file layout is also tested at default bounds, with different-file and
symlink executable impostors, additional entries, and observer aliases rejected.
Child-only output-size limits force maps and trace write failures after jobs
have started, checking
cleanup without success output. Only temporary self-built fixture variants
are loaded.

Run the focused native tests from the repository root:

```text
python3 -B -m unittest -v tests.test_carla_tls_pool_native
```

The default native invocation uses `4 20 1000`, completes `80` jobs, and reports
`2` loads/closes/unload checks in reuse mode or `40` of each in the other modes.
The trace contains at most `100` JSONL records. These CPU checks do not
establish a cause for the historical CARLA/NVIDIA fault. Thread-start and
allocator failures are handled by join/cleanup paths but are not fault
injected by the native tests.

The [recorded host and historical-image comparison](carla-tls-pool-results-20261202.md)
passed nine processes on each side. It preserves the intermediate compiler-limit
failure and explicitly leaves the original CARLA/NVIDIA fault unresolved.
