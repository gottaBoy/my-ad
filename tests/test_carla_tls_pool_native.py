import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts/carla/tls_probe"
NATIVE = (
    platform.system() == "Linux"
    and platform.machine() in ("aarch64", "arm64")
    and all(shutil.which(name) for name in ("g++", "readelf"))
)


def clean_environment():
    environment = os.environ.copy()
    for name in (
        "LD_PRELOAD", "LD_AUDIT", "LD_LIBRARY_PATH", "LD_BIND_NOT",
        "LD_DEBUG", "LD_DEBUG_OUTPUT", "LD_PROFILE", "GLIBC_TUNABLES",
        "CXXFLAGS", "CPPFLAGS", "LDFLAGS", "LIBRARY_PATH", "COMPILER_PATH",
        "GCC_EXEC_PREFIX", "CPATH", "CPLUS_INCLUDE_PATH",
    ):
        environment.pop(name, None)
    return environment


def two_cpu_affinity():
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])


def limit_observer_files(size):
    import resource
    import signal

    two_cpu_affinity()
    resource.setrlimit(resource.RLIMIT_FSIZE, (size, size))
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)


def native_command(command, timeout=15, file_limit=None, **kwargs):
    prepare = (two_cpu_affinity if file_limit is None
               else lambda: limit_observer_files(file_limit))
    return subprocess.run(
        command, env=clean_environment(), capture_output=True, text=True,
        timeout=timeout, preexec_fn=prepare, **kwargs,
    )


def undefined_symbols(symbols):
    return {
        line.split()[-1].split("@")[0] for line in symbols.splitlines()
        if " UND " in line and line.split()[-1] != "UND"
    }


@unittest.skipUnless(NATIVE, "native TLSDESC fixture needs Linux AArch64 GCC tools")
class TlsPoolNativeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-tls-pool-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.modules = cls.root / "modules"
        cls.modules.mkdir()
        cls.executable = cls.root / "tls_pool_probe"
        cls.compile_options = [
            "g++", "-std=c++17", "-O2", "-g", "-DNDEBUG", "-fPIC", "-shared",
            "-Wall", "-Wextra", "-Werror", "-fvisibility=hidden",
            "-ftls-model=global-dynamic", "-mtls-dialect=desc",
        ]
        for module_id in (1, 2):
            native_command(
                cls.compile_options
                + [f"-DTLS_POOL_ID={module_id}", str(SOURCE / "pool_module.cpp"),
                   "-o", str(cls.modules / f"libtls_pool_{module_id}.so")],
                check=True,
                timeout=30,
            )
        native_command(
            [
                "g++", "-std=c++17", "-O2", "-g", "-DNDEBUG", "-Wall",
                "-Wextra", "-Werror", str(SOURCE / "pool_probe.cpp"), "-ldl",
                "-pthread", "-o", str(cls.executable),
            ],
            check=True,
            timeout=30,
        )

    def invoke(self, mode, build_dir=None, threads="4", rounds="2", iterations="17",
               maps_output=None, trace_output=None, file_limit=None,
               executable=None):
        output_dir = Path(tempfile.mkdtemp(prefix="run-", dir=self.root))
        maps = Path(maps_output) if maps_output is not None else output_dir / "maps"
        trace = (Path(trace_output) if trace_output is not None
                 else output_dir / "trace.jsonl")
        result = native_command(
            [
                str(executable or self.executable), mode,
                str(build_dir or self.modules),
                str(threads), str(rounds), str(iterations), str(maps), str(trace),
            ],
            file_limit=file_limit,
        )
        return result, maps, trace

    def combined_build(self):
        directory = Path(tempfile.mkdtemp(prefix="combined-", dir=self.root))
        for name in ("libtls_pool_1.so", "libtls_pool_2.so"):
            shutil.copy2(self.modules / name, directory / name)
        shutil.copy2(self.executable, directory / "tls_pool_probe")
        return directory

    def broken_modules(self, source=None, flags=()):
        directory = Path(tempfile.mkdtemp(prefix="broken-", dir=self.root))
        source_path = SOURCE / "pool_module.cpp"
        if source is not None:
            source_path = directory.parent / f"{directory.name}.cpp"
            source_path.write_text(source)
        for module_id in (1, 2):
            native_command(
                self.compile_options
                + [f"-DTLS_POOL_ID={module_id}", str(source_path), *flags,
                   "-o", str(directory / f"libtls_pool_{module_id}.so")],
                check=True, timeout=30,
            )
        return directory

    def test_all_modes_report_bounded_counts_and_unload_trace(self):
        for mode in ("pool-reuse", "pool-reload", "thread-recreate"):
            with self.subTest(mode=mode):
                result, maps, trace = self.invoke(mode)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual("", result.stderr)
                payload = json.loads(result.stdout)
                expected_loads = 2 if mode == "pool-reuse" else 4
                self.assertEqual(
                    {
                        "status": "POOL_FIXTURE_PASS",
                        "mode": mode,
                        "threads": 4,
                        "rounds": 2,
                        "iterations": 17,
                        "modules": 2,
                        "jobs_completed": 8,
                        "module_loads": expected_loads,
                        "module_closes": expected_loads,
                        "unload_checks": expected_loads,
                        "gpu_libraries_mapped": False,
                        "carla_runtime_accepted": False,
                        "fault_reproduced": False,
                    },
                    payload,
                )
                records = [json.loads(line) for line in trace.read_text().splitlines()]
                complete = [item for item in records
                            if item["event"] == "round_complete"]
                self.assertEqual(
                    [{"event": "round_complete", "round": round_number,
                      "jobs": 4, "tls_isolation_verified": True}
                     for round_number in (1, 2)],
                    complete,
                )
                loads = [item for item in records if item["event"] == "module_load"]
                unloads = [item for item in records if item["event"] == "module_unload"]
                self.assertEqual(expected_loads, len(loads))
                self.assertEqual(expected_loads, len(unloads))
                self.assertTrue(all(item["unmapped"] for item in unloads))
                if mode == "pool-reuse":
                    self.assertEqual({1}, {item["round"] for item in loads})
                    self.assertEqual({2}, {item["round"] for item in unloads})
                    self.assertEqual(["module_load"] * 2 + ["round_complete"] * 2
                                     + ["module_unload"] * 2,
                                     [item["event"] for item in records])
                else:
                    self.assertEqual(
                        {(item["round"], item["module"]) for item in loads},
                        {(item["round"], item["module"]) for item in unloads},
                    )
                    self.assertEqual(
                        (["module_load"] * 2 + ["round_complete"]
                         + ["module_unload"] * 2) * 2,
                        [item["event"] for item in records],
                    )
                self.assertEqual({1, 2}, {item["module"] for item in loads})
                self.assertTrue(all(type(item["module"]) is int for item in loads))
                maps_text = maps.read_text()
                self.assertIn(str(self.modules / "libtls_pool_1.so"), maps_text)
                self.assertIn(str(self.modules / "libtls_pool_2.so"), maps_text)
                self.assertFalse(any(name in maps_text.lower()
                                     for name in ("libcuda", "libnvidia", "libvulkan")))
                for key in ("threads", "rounds", "iterations", "modules",
                            "jobs_completed", "module_loads", "module_closes",
                            "unload_checks"):
                    self.assertIs(type(payload[key]), int)
                for key in ("gpu_libraries_mapped", "carla_runtime_accepted",
                            "fault_reproduced"):
                    self.assertIs(payload[key], False)

    def test_all_modes_accept_default_maximum_and_minimum_counts(self):
        for mode in ("pool-reuse", "pool-reload", "thread-recreate"):
            for threads, rounds, iterations in ((1, 1, 1), (4, 20, 1000)):
                with self.subTest(mode=mode, bounds=(threads, rounds, iterations)):
                    result, _, trace = self.invoke(
                        mode, threads=threads, rounds=rounds, iterations=iterations)
                    self.assertEqual(0, result.returncode, result.stderr)
                    payload = json.loads(result.stdout)
                    closes = 2 if mode == "pool-reuse" else 2 * rounds
                    self.assertEqual(threads * rounds, payload["jobs_completed"])
                    self.assertEqual(closes, payload["module_loads"])
                    self.assertEqual(closes, payload["module_closes"])
                    self.assertEqual(closes, payload["unload_checks"])
                    self.assertEqual(rounds + 2 * closes,
                                     len(trace.read_text().splitlines()))

    def test_combined_runner_layout_accepts_running_executable_in_all_modes(self):
        directory = self.combined_build()
        executable = directory / "tls_pool_probe"
        for mode in ("pool-reuse", "pool-reload", "thread-recreate"):
            with self.subTest(mode=mode):
                result, maps, trace = self.invoke(
                    mode, build_dir=directory, executable=executable,
                    threads=4, rounds=20, iterations=1000)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual("", result.stderr)
                closes = 2 if mode == "pool-reuse" else 40
                self.assertEqual(
                    {
                        "status": "POOL_FIXTURE_PASS", "mode": mode,
                        "threads": 4, "rounds": 20, "iterations": 1000,
                        "modules": 2, "jobs_completed": 80,
                        "module_loads": closes, "module_closes": closes,
                        "unload_checks": closes, "gpu_libraries_mapped": False,
                        "carla_runtime_accepted": False, "fault_reproduced": False,
                    },
                    json.loads(result.stdout),
                )
                records = [json.loads(line) for line in trace.read_text().splitlines()]
                self.assertEqual(20 + 2 * closes, len(records))
                self.assertEqual(20, sum(item["event"] == "round_complete"
                                         for item in records))
                self.assertEqual(
                    closes,
                    sum(item["event"] == "module_unload" and item["unmapped"]
                        for item in records),
                )
                maps_text = maps.read_text()
                for name in ("libtls_pool_1.so", "libtls_pool_2.so",
                             "tls_pool_probe"):
                    self.assertIn(str(directory / name), maps_text)

    def test_different_file_named_probe_is_rejected_before_loading(self):
        for kind in ("copied-probe", "text"):
            with self.subTest(kind=kind):
                directory = self.combined_build()
                if kind == "text":
                    (directory / "tls_pool_probe").write_text("not the running probe")
                result, maps, trace = self.invoke("pool-reload", build_dir=directory)
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertIn("must be the running executable", result.stderr)
                self.assertFalse(maps.exists())
                self.assertFalse(trace.exists())

    def test_symlinked_probe_is_rejected_even_when_it_is_running(self):
        directory = Path(tempfile.mkdtemp(prefix="probe-symlink-", dir=self.root))
        for name in ("libtls_pool_1.so", "libtls_pool_2.so"):
            shutil.copy2(self.modules / name, directory / name)
        executable = directory / "tls_pool_probe"
        executable.symlink_to(self.executable)
        result, maps, trace = self.invoke(
            "pool-reload", build_dir=directory, executable=executable)
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("regular nonsymlink path", result.stderr)
        self.assertFalse(maps.exists())
        self.assertFalse(trace.exists())

    def test_combined_layout_rejects_any_additional_entry(self):
        for kind in ("file", "directory", "renamed-probe"):
            with self.subTest(kind=kind):
                directory = self.combined_build()
                extra = directory / "unexpected"
                if kind == "directory":
                    extra.mkdir()
                elif kind == "renamed-probe":
                    os.link(directory / "tls_pool_probe", extra)
                else:
                    extra.write_text("unexpected entry")
                result, maps, trace = self.invoke(
                    "pool-reload", build_dir=directory,
                    executable=directory / "tls_pool_probe")
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertIn("unexpected entry", result.stderr)
                self.assertFalse(maps.exists())
                self.assertFalse(trace.exists())

    def test_observer_paths_cannot_alias_running_probe(self):
        directory = self.combined_build()
        executable = directory / "tls_pool_probe"
        alias = self.root / "probe-observer-alias"
        os.link(executable, alias)
        original = executable.read_bytes()
        for output in ("maps_output", "trace_output"):
            for path in (executable, alias):
                with self.subTest(output=output, path=path):
                    result, _, _ = self.invoke(
                        "pool-reuse", build_dir=directory, executable=executable,
                        **{output: path})
                    self.assertEqual(2, result.returncode)
                    self.assertEqual("", result.stdout)
                    self.assertIn(
                        "outside BUILD_DIR" if path == executable
                        else "must not overwrite the running executable",
                        result.stderr,
                    )
                    self.assertEqual(original, executable.read_bytes())

    def test_invalid_inputs_and_module_directory_fail_before_success(self):
        cases = [
            ["unknown", "4", "2", "17"],
            ["pool-reuse", "5", "2", "17"],
            ["pool-reuse", "4", "21", "17"],
            ["pool-reuse", "4", "2", "1001"],
            ["pool-reuse", "4x", "2", "17"],
            ["pool-reuse", "0", "2", "17"],
            ["pool-reuse", "-1", "2", "17"],
            ["pool-reuse", "+1", "2", "17"],
            ["pool-reuse", " 1", "2", "17"],
            ["pool-reuse", "", "2", "17"],
            ["pool-reuse", "999999999999999999999999", "2", "17"],
            ["pool-reuse", "1", "0", "17"],
            ["pool-reuse", "1", "2", "0"],
        ]
        for mode, threads, rounds, iterations in cases:
            with self.subTest(mode=mode, threads=threads, rounds=rounds):
                result, _, trace = self.invoke(mode, threads=threads, rounds=rounds,
                                               iterations=iterations)
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertTrue(result.stderr.startswith("POOL_FIXTURE_FAIL: "))
                self.assertFalse(trace.exists())

        missing = self.root / "missing"
        missing.mkdir()
        shutil.copy2(self.modules / "libtls_pool_1.so",
                     missing / "libtls_pool_1.so")
        for mode in ("pool-reuse", "pool-reload", "thread-recreate"):
            result, _, _ = self.invoke(mode, build_dir=missing)
            self.assertEqual(2, result.returncode)
            self.assertEqual("", result.stdout)

        invalid = self.root / "invalid-library"
        invalid.mkdir()
        shutil.copy2(self.modules / "libtls_pool_1.so",
                     invalid / "libtls_pool_1.so")
        (invalid / "libtls_pool_2.so").write_text("not an ELF library")
        result, _, _ = self.invoke("pool-reload", build_dir=invalid)
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)

    def test_wrong_module_identity_and_extra_entries_are_rejected(self):
        wrong = self.root / "wrong"
        wrong.mkdir()
        shutil.copy2(self.modules / "libtls_pool_2.so",
                     wrong / "libtls_pool_1.so")
        shutil.copy2(self.modules / "libtls_pool_2.so",
                     wrong / "libtls_pool_2.so")
        result, _, _ = self.invoke("pool-reuse", build_dir=wrong)
        self.assertEqual(2, result.returncode)
        self.assertIn("module identity", result.stderr)

        extra = self.root / "extra"
        extra.mkdir()
        for module_id in (1, 2):
            shutil.copy2(
                self.modules / f"libtls_pool_{module_id}.so",
                extra / f"libtls_pool_{module_id}.so",
            )
        (extra / "unexpected.txt").write_text("fixture")
        result, _, _ = self.invoke("pool-reuse", build_dir=extra)
        self.assertEqual(2, result.returncode)
        self.assertIn("unexpected entry", result.stderr)

    def test_module_path_symlinks_are_rejected(self):
        directory = Path(tempfile.mkdtemp(prefix="symlinks-", dir=self.root))
        for module_id in (1, 2):
            (directory / f"libtls_pool_{module_id}.so").symlink_to(
                self.modules / f"libtls_pool_{module_id}.so")
        result, _, _ = self.invoke("pool-reload", build_dir=directory)
        self.assertEqual(2, result.returncode)
        self.assertIn("not canonical", result.stderr)

    def test_dladdr_rejects_accessor_in_a_different_self_built_module(self):
        directory = Path(tempfile.mkdtemp(prefix="inherited-", dir=self.root))
        shutil.copy2(self.modules / "libtls_pool_2.so",
                     directory / "libtls_pool_2.so")
        wrapper = directory.parent / f"{directory.name}.cpp"
        wrapper.write_text('extern "C" int pool_wrapper() { return 0; }\n')
        native_command(
            self.compile_options
            + [str(wrapper), "-L", str(directory), "-Wl,--no-as-needed",
               "-l:libtls_pool_2.so", "-Wl,-rpath,$ORIGIN", "-o",
               str(directory / "libtls_pool_1.so")],
            check=True, timeout=30,
        )
        result, _, _ = self.invoke("pool-reload", build_dir=directory)
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("unexpected module", result.stderr)

    def test_initial_values_guards_and_retained_values_are_checked(self):
        original = (SOURCE / "pool_module.cpp").read_text()
        mutations = (
            (original.replace("0x12345678u", "0x22345678u"), "guard word"),
            (original.replace("TLS_POOL_ID), 0}", "TLS_POOL_ID), 17}"),
             "did not initialize"),
        )
        for source, error in mutations:
            modules = self.broken_modules(source)
            for mode in ("pool-reuse", "pool-reload", "thread-recreate"):
                with self.subTest(mode=mode, error=error):
                    result, _, trace = self.invoke(mode, build_dir=modules)
                    self.assertEqual(2, result.returncode)
                    self.assertEqual("", result.stdout)
                    self.assertIn(error, result.stderr)
                    self.assertNotIn("round_complete", trace.read_text())

        reset_between_rounds = original.replace(
            "return pool_cells;",
            "thread_local unsigned calls = 0;\n"
            "  if (++calls == 5) { pool_cells[1] = 0; }\n"
            "  return pool_cells;",
        )
        modules = self.broken_modules(reset_between_rounds)
        result, _, trace = self.invoke(
            "pool-reuse", build_dir=modules, threads=1, rounds=2, iterations=3)
        self.assertEqual(2, result.returncode)
        self.assertIn("was not retained", result.stderr)
        records = [json.loads(line) for line in trace.read_text().splitlines()]
        self.assertEqual(1, sum(item["event"] == "round_complete" for item in records))

        mutate_guard = original.replace(
            "return pool_cells;",
            "thread_local unsigned calls = 0;\n"
            "  if (++calls == 2) { ++pool_cells[0]; }\n"
            "  return pool_cells;",
        )
        modules = self.broken_modules(mutate_guard)
        result, _, _ = self.invoke("pool-reuse", build_dir=modules)
        self.assertEqual(2, result.returncode)
        self.assertIn("guard retention failed", result.stderr)

    def test_unload_is_not_claimed_when_module_remains_mapped(self):
        modules = self.broken_modules(flags=("-Wl,-z,nodelete",))
        for mode in ("pool-reuse", "pool-reload", "thread-recreate"):
            result, _, trace = self.invoke(mode, build_dir=modules)
            self.assertEqual(2, result.returncode)
            self.assertEqual("", result.stdout)
            self.assertIn("remained mapped after dlclose", result.stderr)
            self.assertNotIn("module_unload", trace.read_text())

    def test_observer_failures_join_workers_without_success(self):
        for mode in ("pool-reuse", "pool-reload", "thread-recreate"):
            for size, error in ((1024, "maps output"), (200, "trace output")):
                result, _, trace = self.invoke(mode, file_limit=size)
                self.assertEqual(2, result.returncode, result.stderr)
                self.assertEqual("", result.stdout)
                self.assertIn(error, result.stderr)
                self.assertIn("round_complete", trace.read_text())
            result, _, _ = self.invoke(
                mode, maps_output=self.root / "absent-parent" / "maps")
            self.assertEqual(2, result.returncode)
            self.assertEqual("", result.stdout)
            self.assertIn("observer output", result.stderr)
        result, _, _ = self.invoke(
            "pool-reload", trace_output=self.root / "absent-parent" / "trace")
        self.assertEqual(2, result.returncode)
        self.assertIn("observer output", result.stderr)

    def test_outputs_cannot_replace_modules_or_alias_each_other(self):
        module = self.modules / "libtls_pool_1.so"
        original = module.read_bytes()
        result, _, _ = self.invoke("pool-reload", maps_output=module)
        self.assertEqual(2, result.returncode)
        self.assertEqual(original, module.read_bytes())
        same = self.root / "same-output"
        result, _, _ = self.invoke(
            "pool-reuse", maps_output=same, trace_output=same)
        self.assertEqual(2, result.returncode)
        self.assertIn("must differ", result.stderr)

    def test_tlsdesc_and_cpu_only_dynamic_contract(self):
        for module_id in (1, 2):
            library = self.modules / f"libtls_pool_{module_id}.so"
            relocations = native_command(
                ["readelf", "-rW", str(library)], check=True, timeout=10).stdout
            self.assertIn("R_AARCH64_TLSDESC", relocations)
            dynamic = native_command(
                ["readelf", "-dW", str(library)], check=True, timeout=10).stdout
            symbols = native_command(
                ["readelf", "-Ws", str(library)], check=True, timeout=10).stdout
            self.assertNotIn("NODELETE", dynamic)
            self.assertNotIn("(NEEDED)", dynamic)
            self.assertNotIn("__cxa_thread_atexit", symbols)
            tls_symbols = [line.split() for line in symbols.splitlines()
                           if " TLS " in line]
            self.assertTrue(tls_symbols)
            self.assertTrue(all(fields[4] == "LOCAL" for fields in tls_symbols))
            exports = [
                line.split()[-1] for line in symbols.splitlines()
                if "GLOBAL DEFAULT" in line and " UND " not in line
            ]
            self.assertEqual({"tls_pool_cells"}, set(exports))
            for name in ("libnvidia", "libvulkan", "libcuda"):
                self.assertNotIn(name, dynamic)
                self.assertNotIn(name, symbols.lower())
            self.assertFalse(any(name.startswith(("vk", "cu", "nv"))
                                 for name in undefined_symbols(symbols)))
        dynamic = native_command(
            ["readelf", "-dW", str(self.executable)], check=True, timeout=10).stdout
        symbols = native_command(
            ["readelf", "-Ws", str(self.executable)], check=True, timeout=10).stdout
        for name in ("libnvidia", "libvulkan", "libcuda"):
            self.assertNotIn(name, dynamic)
            self.assertNotIn(name, symbols.lower())
        self.assertFalse(any(name.startswith(("vk", "cu", "nv"))
                             for name in undefined_symbols(symbols)))

    def test_wrong_argument_count_is_rejected_without_stdout(self):
        result = native_command(
            [str(self.executable), "pool-reuse"],
            timeout=10,
        )
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertTrue(result.stderr.startswith("POOL_FIXTURE_FAIL: "))


if __name__ == "__main__":
    unittest.main()
