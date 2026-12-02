"""Bounded module-pool contract tests: fake Docker only, plus optional host native."""

import copy
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


baseline = load("pool_baseline_tests", ROOT / "tests/test_carla_tls_historical_cpu.py")
launcher, runner = baseline.launcher, baseline.runner
host = load("pool_host_probe", ROOT / "scripts/carla/probe_tls_offline.py")
MODES = ("pool-reuse", "pool-reload", "thread-recreate")
BINARIES = ("libtls_pool_1.so", "libtls_pool_2.so", "tls_pool_probe")


def success_result(mode):
    count = 2 if mode == "pool-reuse" else 40
    return {
        "status": "POOL_FIXTURE_PASS", "mode": mode, "threads": 4, "rounds": 20,
        "iterations": 1000, "modules": 2, "jobs_completed": 80,
        "module_loads": count, "module_closes": count, "unload_checks": count,
        "gpu_libraries_mapped": False, "carla_runtime_accepted": False,
        "fault_reproduced": False,
    }


def trace_events(mode):
    events = []
    for number in range(1, 21):
        if mode != "pool-reuse" or number == 1:
            events += [{"event": "module_load", "round": number, "module": module}
                       for module in (1, 2)]
        events.append({"event": "round_complete", "round": number, "jobs": 4,
                       "tls_isolation_verified": True})
        if mode != "pool-reuse" or number == 20:
            events += [{"event": "module_unload", "round": number, "module": module,
                        "unmapped": True} for module in (1, 2)]
    return events


def trace_bytes(events):
    return "".join(json.dumps(event) + "\n" for event in events).encode()


def build_commands():
    commands = {}
    for number in (1, 2):
        module = f"/output/build/libtls_pool_{number}.so"
        commands[f"compile-module-{number}"] = [
            "/usr/bin/g++", "-std=c++17", "-O2", "-g", "-DNDEBUG", "-fPIC", "-shared",
            "-Wall", "-Wextra", "-Werror", "-fvisibility=hidden",
            "-ftls-model=global-dynamic", "-mtls-dialect=desc", f"-DTLS_POOL_ID={number}",
            "/input/pool_module.cpp", "-o", module,
        ]
        commands[f"readelf-relocations-{number}"] = ["/usr/bin/readelf", "-rW", module]
    commands["compile-probe"] = [
        "/usr/bin/g++", "-std=c++17", "-O2", "-g", "-DNDEBUG", "-Wall", "-Wextra", "-Werror",
        "/input/pool_probe.cpp", "-pthread", "-ldl", "-o", "/output/build/tls_pool_probe",
    ]
    return commands


class PoolFakeDocker(baseline.FakeDocker):
    def _inspect(self):
        mutation, self.mutate = self.mutate, None
        try:
            value = super()._inspect()
        finally:
            self.mutate = mutation
        command = launcher.planned_command(self.input_dir, self.output_dir, "module-pool")[1:]
        value["Args"] = command
        value["Config"]["Cmd"] = command
        if mutation:
            mutation(value["HostConfig"], value["Config"])
        return value

    def start_attached(self, identifier, stdout, stderr):
        self.calls.append(("start", identifier))
        self.started = True
        output = self.output_dir
        for name in ("build", "build-logs", "maps", "processes", "traces"):
            (output / name).mkdir()
        for name, command in build_commands().items():
            (output / f"build-logs/{name}.command.json").write_text(json.dumps(command))
            (output / f"build-logs/{name}.stdout").write_text(
                "R_AARCH64_TLSDESC\n" if name.startswith("readelf") else ""
            )
            (output / f"build-logs/{name}.stderr").write_text("")
            (output / f"build-logs/{name}.exit").write_text("0\n")
        dependencies = baseline.fake_dependencies()
        initial = copy.deepcopy(dependencies)
        (output / "initial.maps").write_text(baseline.maps_text(initial))
        for name in BINARIES:
            binary = output / "build" / name
            binary.write_bytes(name.encode())
            metadata = binary.stat()
            path = f"/output/build/{name}"
            dependencies[path] = {
                "resolved_path": path, "bytes": metadata.st_size,
                "sha256": launcher.digest(binary), "device": metadata.st_dev,
                "inode": metadata.st_ino,
            }
        cases = []
        for repeat in range(1, 4):
            for mode in MODES:
                name = f"{repeat}-{mode}"
                native = success_result(mode)
                maps, trace = f"maps/{name}.maps", f"traces/{name}.jsonl"
                (output / maps).write_text(baseline.maps_text(dependencies))
                (output / trace).write_bytes(trace_bytes(trace_events(mode)))
                stdout_path, stderr_path = f"processes/{name}.stdout", f"processes/{name}.stderr"
                (output / stdout_path).write_text(json.dumps(native))
                (output / stderr_path).write_text("")
                (output / f"processes/{name}.exit").write_text("0\n")
                count = 2 if mode == "pool-reuse" else 40
                case = {
                    "repeat": repeat, "mode": mode, "exit": 0, "result": native,
                    "command": [
                        "/output/build/tls_pool_probe", mode, "/output/build", "4", "20", "1000",
                        f"/output/{maps}", f"/output/{trace}",
                    ],
                    "stdout": stdout_path, "stderr": stderr_path, "maps": maps, "trace": trace,
                    "trace_summary": {
                        "rounds_completed": 20, "jobs_completed": 80,
                        "module_loads": count, "module_closes": count, "unload_checks": count,
                    },
                    "dependencies": copy.deepcopy(dependencies),
                }
                for label, path in (
                    ("loader", "/usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1"),
                    ("libc", "/usr/lib/aarch64-linux-gnu/libc.so.6"),
                ):
                    case[label] = {**dependencies[path], "mapped_path": path}
                cases.append(case)
        self.result = {
            "schema_version": 1, "status": "HISTORICAL_CPU_POOL_FIXTURE_PASS",
            "profile": "module-pool", "rounds": 20,
            "scope": "Historical CPU-only synthetic TLS fixture; no CARLA/NVIDIA execution",
            "input": "/input", "output": "/output", "compile_parallel": 1,
            "carla_runtime_accepted": False, "fault_reproduced": False,
            "source_sha256": {name: launcher.digest(self.input_dir / name)
                              for name in launcher.POOL_SOURCE_NAMES},
            "binary_sha256": {name: launcher.digest(output / "build" / name) for name in BINARIES},
            "historical_container_runtime_tested": True, "tlsdesc_relocation_verified": True,
            "initial_dependencies": initial,
            "process_sandbox": {
                "uid": os.geteuid(), "gid": os.getegid(), "gpu_devices": [], "no_new_privs": "1",
                "cap_eff": "0000000000000000", "cap_prm": "0000000000000000",
                "cap_bnd": "0000000000000000",
                "cpu_affinity": [int(cpu) for cpu in launcher.current_identity()[2].split(",")],
            },
            "cases": cases,
        }
        (output / "result.json").write_text(json.dumps(self.result))
        return 0


class PoolContractTest(unittest.TestCase):
    def test_success_json_is_exact_and_typed_for_every_mode(self):
        for mode in MODES:
            value = success_result(mode)
            runner.validate_pool_result(value, mode)
            for field in value:
                changed = dict(value)
                changed.pop(field)
                with self.subTest(mode=mode, missing=field), self.assertRaises(ValueError):
                    runner.validate_pool_result(changed, mode)
            for key, wrong in (
                ("threads", True), ("rounds", 20.0), ("modules", "2"),
                ("jobs_completed", 79), ("module_closes", 0), ("unload_checks", 0),
                ("gpu_libraries_mapped", 0), ("carla_runtime_accepted", True),
                ("fault_reproduced", True), ("extra", "command"),
            ):
                with self.subTest(mode=mode, field=key), self.assertRaises(ValueError):
                    runner.validate_pool_result({**value, key: wrong}, mode)

    def test_trace_requires_every_round_module_and_quiescent_unload(self):
        for mode in MODES:
            events = trace_events(mode)
            summary = runner.validate_pool_trace(trace_bytes(events), mode)
            self.assertEqual(20, summary["rounds_completed"])
            for index in range(len(events)):
                with self.subTest(mode=mode, omitted=index), self.assertRaises(ValueError):
                    runner.validate_pool_trace(trace_bytes(events[:index] + events[index + 1:]), mode)
            changes = (
                lambda e: e.reverse(),
                lambda e: e[0].update(module=3),
                lambda e: e[0].update(round=True),
                lambda e: e[-1].update(unmapped=False),
                lambda e: next(x for x in e if x["event"] == "round_complete").update(jobs=3),
                lambda e: next(x for x in e if x["event"] == "round_complete").update(
                    tls_isolation_verified=1),
            )
            for change in changes:
                changed = copy.deepcopy(events)
                change(changed)
                with self.assertRaises(ValueError):
                    runner.validate_pool_trace(trace_bytes(changed), mode)
            for partial in (b"", trace_bytes(events)[:-1], b"x" * (runner.MAX_TRACE_BYTES + 1)):
                with self.assertRaises(ValueError):
                    runner.validate_pool_trace(partial, mode)
        with self.assertRaises(ValueError):
            runner.strict_json('{"event":"module_load","event":"module_unload"}')

    def test_profile_and_counts_cannot_be_overridden(self):
        for profile in ("unknown", "early", "/bin/sh"):
            with self.assertRaises(ValueError):
                launcher.planned_command(Path("/in"), Path("/out"), profile)
            with self.assertRaises(ValueError):
                host.run_probe(profile=profile)
        for kwargs in ({"repetitions": 1}, {"threads": 3}, {"iterations": 999}):
            with self.assertRaisesRegex(ValueError, "limits"):
                host.run_probe(profile="module-pool", **kwargs)

    def test_host_child_limits_and_environment_are_bounded(self):
        with mock.patch.object(runner.resource, "getrlimit", return_value=(-1, -1)), \
                mock.patch.object(runner.resource, "setrlimit") as set_limit:
            runner.host_resource_limits()
        self.assertEqual([
            mock.call(runner.resource.RLIMIT_AS, (1024**3, 1024**3)),
            mock.call(runner.resource.RLIMIT_CPU, (180, 180)),
            mock.call(runner.resource.RLIMIT_FSIZE, (4 * 1024**2, 4 * 1024**2)),
            mock.call(runner.resource.RLIMIT_CORE, (0, 0)),
        ], set_limit.call_args_list)
        self.assertFalse(any(call.args[0] == runner.resource.RLIMIT_NPROC
                             for call in set_limit.call_args_list))
        with mock.patch.dict(os.environ, {"LD_PRELOAD": "bad", "GLIBC_TUNABLES": "bad"}):
            self.assertEqual(
                {"PATH", "LANG", "LC_ALL", "CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES"},
                set(runner.clean_environment()),
            )

    def test_compiler_file_limit_is_fixed_and_honors_tighter_inherited_limits(self):
        for inherited, expected in ((-1, 64 * 1024**2), (32 * 1024**2, 32 * 1024**2)):
            def limits(kind):
                return (-1, inherited if kind == runner.resource.RLIMIT_FSIZE else -1)

            with mock.patch.object(runner.resource, "getrlimit", side_effect=limits), \
                    mock.patch.object(runner.resource, "setrlimit") as set_limit:
                runner.host_resource_limits("compile")
            self.assertEqual([
                mock.call(runner.resource.RLIMIT_AS, (1024**3, 1024**3)),
                mock.call(runner.resource.RLIMIT_CPU, (180, 180)),
                mock.call(runner.resource.RLIMIT_FSIZE, (expected, expected)),
                mock.call(runner.resource.RLIMIT_CORE, (0, 0)),
            ], set_limit.call_args_list)
        for invalid in ("unlimited", 64 * 1024**2, None):
            with mock.patch.object(runner.resource, "setrlimit") as set_limit, \
                    self.assertRaisesRegex(ValueError, "phase"):
                runner.host_resource_limits(invalid)
            set_limit.assert_not_called()

    def test_only_fixed_pool_gcc_commands_select_compiler_file_limit(self):
        with tempfile.TemporaryDirectory(prefix="pool-compile-contract-") as directory:
            root = Path(directory)
            build, logs = root / "build", root / "logs"
            build.mkdir()
            logs.mkdir()

            def compile_command(command, name, *args, **kwargs):
                if name.startswith("compile-"):
                    Path(command[command.index("-o") + 1]).write_bytes(b"test-only binary stub")
                return "R_AARCH64_TLSDESC\n"

            with mock.patch.object(runner, "run_command", side_effect=compile_command) as execute:
                runner.compile_pool_fixture(root, build, logs, time.monotonic() + 30,
                                            host_limits=True)
            self.assertEqual(5, execute.call_count)
            for call in execute.call_args_list:
                command, name = call.args[:2]
                self.assertTrue(call.kwargs["host_limits"])
                if name in ("compile-module-1", "compile-module-2", "compile-probe"):
                    self.assertEqual("compile", call.kwargs["host_phase"])
                    self.assertEqual("g++", Path(command[0]).name)
                    self.assertIn("-g", command)
                else:
                    self.assertEqual("readelf", Path(command[0]).name)
                    self.assertEqual("runtime", call.kwargs.get("host_phase", "runtime"))

    def test_logged_phases_enforce_child_limits_and_keep_the_log_read_bound(self):
        with tempfile.TemporaryDirectory(prefix="pool-logged-limits-") as directory:
            root = Path(directory)
            for phase, expected in (("compile", 64 * 1024**2), ("runtime", 4 * 1024**2)):
                def completed(command, **kwargs):
                    kwargs["preexec_fn"]()
                    kwargs["stdout"].write(b"bounded output")
                    return subprocess.CompletedProcess(command, 0)

                with mock.patch.object(runner.subprocess, "run", side_effect=completed), \
                        mock.patch.object(runner.resource, "getrlimit", return_value=(-1, -1)), \
                        mock.patch.object(runner.resource, "setrlimit") as set_limit:
                    result = runner.run_logged(
                        ["test-only-command"], runner.clean_environment(), phase, root, 10,
                        host_limits=True, host_phase=phase,
                    )
                self.assertEqual("bounded output", result.stdout)
                self.assertIn(mock.call(runner.resource.RLIMIT_FSIZE, (expected, expected)),
                              set_limit.call_args_list)

            for stream in ("stdout", "stderr"):
                def oversized(command, **kwargs):
                    kwargs[stream].write(b"x" * (runner.MAX_LOG_BYTES + 1))
                    return subprocess.CompletedProcess(command, 0)

                with mock.patch.object(runner.subprocess, "run", side_effect=oversized), \
                        self.subTest(stream=stream), self.assertRaisesRegex(ValueError, "bounded"):
                    runner.run_logged(
                        ["test-only-command"], runner.clean_environment(), f"oversized-{stream}",
                        root, 10, host_limits=True, host_phase="compile",
                    )
            with mock.patch.object(runner.subprocess, "run") as execute, \
                    self.assertRaisesRegex(ValueError, "phase"):
                runner.run_logged(["test-only-command"], {}, "invalid", root, 10,
                                  host_limits=True, host_phase="unlimited")
            execute.assert_not_called()


class PoolLauncherTest(unittest.TestCase):
    def setUp(self):
        baseline.HistoricalCpuLauncherTest.setUp(self)
        for name in ("pool_module.cpp", "pool_probe.cpp"):
            (self.source / name).write_text("test-only source stub\n")

    def execute(self, fake=None):
        fake = fake or PoolFakeDocker()
        with mock.patch.object(launcher, "DockerCLI", return_value=fake):
            result = launcher.execute(
                self.receipt, self.source, self.root / "runs", self.preparation, "module-pool"
            )
        return result, fake

    def validate(self, report, output):
        original_hashes = json.loads((output.parent / "input/manifest.json").read_text())["files"]
        return launcher.validate_runner_result(
            report, output, original_hashes, self.preparation, "module-pool"
        )

    def test_historical_pid_cgroup_limit_remains_exactly_64_for_both_profiles(self):
        for profile, fake_type in (("loader-order", baseline.FakeDocker),
                                   ("module-pool", PoolFakeDocker)):
            fake = fake_type()
            fake.name = "owned"
            fake.input_dir, fake.output_dir = self.root / "input", self.root / "output"
            args = launcher.create_arguments(
                fake.name, fake.input_dir, fake.output_dir, profile=profile
            )
            self.assertEqual("64", args[args.index("--pids-limit") + 1])
            observed = fake._inspect()
            launcher.validate_container_inspect(
                observed, fake.name, fake.container_id, fake.input_dir, fake.output_dir,
                profile=profile,
            )
            for wrong in (None, 0, -1, 63, 65, 64.0, "64", True):
                changed = copy.deepcopy(observed)
                changed["HostConfig"]["PidsLimit"] = wrong
                with self.subTest(profile=profile, pids=wrong), \
                        self.assertRaisesRegex(ValueError, "PidsLimit"):
                    launcher.validate_container_inspect(
                        changed, fake.name, fake.container_id, fake.input_dir, fake.output_dir,
                        profile=profile,
                    )

    def test_pool_plan_and_snapshot_pin_only_the_selected_profile(self):
        with mock.patch.object(launcher, "DockerCLI", side_effect=AssertionError("real Docker")):
            plan = launcher.plan(self.receipt, self.source, self.root / "output", "module-pool")
        self.assertEqual("PLAN_ONLY", plan["status"])
        self.assertEqual("module-pool", plan["profile"])
        self.assertEqual(20, plan["rounds"])
        self.assertEqual(list(launcher.POOL_SOURCE_NAMES), plan["source_files"])
        self.assertEqual(list(MODES), plan["modes"])
        self.assertEqual(["--profile", "module-pool"], plan["command"][-2:])
        self.assertNotIn("--profile", launcher.planned_command(self.source, self.root / "output"))
        snapshot, hashes = launcher.copy_snapshot(self.source, self.root / "snap", "module-pool")
        self.assertEqual(set(launcher.POOL_SOURCE_NAMES), set(hashes))
        self.assertEqual(hashes, runner.validate_input(snapshot, "module-pool"))
        with self.assertRaises(ValueError):
            runner.validate_input(snapshot)
        manifest = json.loads((snapshot / "manifest.json").read_text())
        manifest["files"]["probe.cpp"] = launcher.digest(self.source / "probe.cpp")
        (snapshot / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            runner.validate_input(snapshot, "module-pool")

    def test_valid_nine_case_pool_evidence_requires_cleanup_and_full_tar_dependencies(self):
        result, fake = self.execute()
        self.assertEqual("HISTORICAL_CPU_POOL_FIXTURE_PASS", result["status"], result.get("error"))
        self.assertEqual("module-pool", result["profile"])
        self.assertEqual(9, len(result["runner_result"]["cases"]))
        self.assertTrue(result["container_cleaned"])
        self.assertEqual(1, sum(call[0] == "start" for call in fake.calls))
        self.validate(result["runner_result"], fake.output_dir)
        dependency = "/usr/lib/aarch64-linux-gnu/libstdc++.so.6.0.30"
        forged = copy.deepcopy(result["runner_result"])
        forged["initial_dependencies"][dependency]["sha256"] = "0" * 64
        for case in forged["cases"]:
            case["dependencies"][dependency]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "snapshot hash differs"):
            self.validate(forged, fake.output_dir)

    def test_original_loader_pass_never_satisfies_pool_profile(self):
        with mock.patch.object(launcher, "DockerCLI", return_value=baseline.FakeDocker()):
            old = launcher.execute(self.receipt, self.source, self.root / "old", self.preparation)
        with self.assertRaises(ValueError):
            self.validate(old["runner_result"], Path(old["output_dir"]))
        pool, fake = self.execute()
        with self.assertRaises(ValueError):
            launcher.validate_runner_result(
                pool["runner_result"], fake.output_dir, pool["source_sha256"], self.preparation
            )

    def test_profile_counts_scope_and_hash_drift_fail_independent_validation(self):
        result, fake = self.execute()
        original = result["runner_result"]
        mutations = (
            lambda r: r.pop("profile"),
            lambda r: r.update(profile="loader-order"),
            lambda r: r.update(rounds=19),
            lambda r: r.update(rounds=20.0),
            lambda r: r.update(scope="CARLA fixed"),
            lambda r: r.update(carla_runtime_accepted=True),
            lambda r: r.update(fault_reproduced=True),
            lambda r: r["binary_sha256"].update(tls_pool_probe="0" * 64),
            lambda r: r["cases"].pop(),
            lambda r: r["cases"].__setitem__(1, copy.deepcopy(r["cases"][0])),
            lambda r: r["cases"][0].update(repeat=True),
            lambda r: r["cases"][0]["result"].update(threads=True),
            lambda r: r["cases"][0].update(command=["/bin/sh", "-c", "true"]),
            lambda r: r["cases"][0].update(trace="../../trace"),
            lambda r: r["cases"][0]["trace_summary"].update(unload_checks=0),
        )
        for change in mutations:
            forged = copy.deepcopy(original)
            change(forged)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.validate(forged, fake.output_dir)
        forged = copy.deepcopy(original)
        forged["source_sha256"]["probe.cpp"] = "0" * 64
        with self.assertRaises(ValueError):
            self.validate(forged, fake.output_dir)
        forged = copy.deepcopy(original)
        forged["source_sha256"]["pool_probe.cpp"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "source hashes"):
            self.validate(forged, fake.output_dir)

    def test_raw_logs_trace_exit_maps_and_binary_identity_cannot_be_forged(self):
        result, fake = self.execute()
        original = result["runner_result"]
        paths = {
            "processes/1-pool-reuse.stdout": b"{}",
            "processes/1-pool-reuse.stderr": b"warning",
            "processes/1-pool-reuse.exit": b"1\n",
            "traces/1-pool-reuse.jsonl": trace_bytes(trace_events("pool-reuse")[:-1]),
            "maps/1-pool-reuse.maps": b"1000-2000 r-xp 0 00:01 1 /lib/libnvidia.so\n",
            "build/libtls_pool_1.so": b"changed",
            "build-logs/compile-module-2.command.json": b'["/bin/sh"]',
            "build-logs/readelf-relocations-2.stdout": b"no TLS",
        }
        for name, wrong in paths.items():
            path = fake.output_dir / name
            saved = path.read_bytes()
            path.write_bytes(wrong)
            try:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.validate(original, fake.output_dir)
            finally:
                path.write_bytes(saved)
        stdout = fake.output_dir / "processes/1-pool-reuse.stdout"
        saved = stdout.read_bytes()
        for wrong in (b"[" + saved + b"]", saved.replace(b'"threads": 4', b'"threads": 4.0'),
                      saved.replace(b'"threads": 4', b'"threads": 4, "threads": 4')):
            stdout.write_bytes(wrong)
            try:
                with self.assertRaises(ValueError):
                    self.validate(original, fake.output_dir)
            finally:
                stdout.write_bytes(saved)
        path = "/output/build/libtls_pool_2.so"
        forged = copy.deepcopy(original)
        for case in forged["cases"]:
            case["dependencies"][path]["inode"] += 1
        with self.assertRaises(ValueError):
            self.validate(forged, fake.output_dir)

    def test_missing_module_mapping_fails_even_with_matching_report(self):
        result, fake = self.execute()
        report = copy.deepcopy(result["runner_result"])
        path = "/output/build/libtls_pool_2.so"
        for case in report["cases"]:
            case["dependencies"].pop(path)
            (fake.output_dir / case["maps"]).write_text(baseline.maps_text(case["dependencies"]))
        with self.assertRaisesRegex(ValueError, "required"):
            self.validate(report, fake.output_dir)

    def test_profile_or_command_and_image_config_mutation_prevents_start(self):
        for mutate in (
            lambda h, c: c.update(Cmd=["/bin/sh"]),
            lambda h, c: c.update(Cmd=launcher.planned_command(self.source, self.root)[1:]),
            lambda h, c: c.update(LoaderEnvironmentSafe=False),
            lambda h, c: h.update(Memory=0),
            lambda h, c: h.update(DeviceRequests=[{"Driver": "nvidia"}]),
        ):
            result, fake = self.execute(PoolFakeDocker(mutate=mutate))
            self.assertEqual("HISTORICAL_CPU_FIXTURE_FAIL", result["status"])
            self.assertFalse(any(call[0] == "start" for call in fake.calls))
            self.assertTrue(result["container_cleaned"])
        fake = PoolFakeDocker()
        image = fake.image_inspect()
        image["Config"]["OnBuild"] = ["RUN unexpected"]
        with mock.patch.object(fake, "image_inspect", return_value=image):
            result, _ = self.execute(fake)
        self.assertFalse(any(call[0] in ("create", "start") for call in fake.calls))

    def test_source_drift_and_failed_cleanup_cannot_pass(self):
        (self.source / "pool_probe.cpp").unlink()
        with mock.patch.object(launcher, "DockerCLI", side_effect=AssertionError("Docker")):
            result, _ = self.execute()
        self.assertEqual("HISTORICAL_CPU_FIXTURE_FAIL", result["status"])
        (self.source / "pool_probe.cpp").write_text("stub\n")
        fake = PoolFakeDocker()
        with mock.patch.object(fake, "remove", side_effect=ValueError("remove denied")):
            result, _ = self.execute(fake)
        self.assertEqual("HISTORICAL_CPU_FIXTURE_FAIL", result["status"])
        self.assertFalse(result["container_cleaned"])

    def test_partial_pool_failure_retains_raw_trace_and_case(self):
        output = self.root / "partial"
        output.mkdir()

        def incomplete(command, **kwargs):
            Path(command[-2]).write_text("partial maps")
            Path(command[-1]).write_bytes(trace_bytes(trace_events("pool-reuse")[:2]))
            kwargs["stdout"].write(b"partial stdout")
            kwargs["stderr"].write(b"native failed")
            return subprocess.CompletedProcess(command, 2)

        cases = []
        with mock.patch.object(runner.subprocess, "run", side_effect=incomplete), \
                self.assertRaises(runner.FixtureFailure):
            runner.run_fixture(
                Path("/output/build/tls_pool_probe"), Path("/output/build/libtls_pool_1.so"),
                output, 3, 4, 1000, time.monotonic() + 10, cases, profile="module-pool",
            )
        self.assertEqual(2, cases[0]["exit"])
        self.assertEqual(1, len(cases))
        self.assertEqual("native failed", (output / "processes/1-pool-reuse.stderr").read_text())
        self.assertEqual(2, len((output / "traces/1-pool-reuse.jsonl").read_text().splitlines()))
        self.assertEqual(2, json.loads((output / "cases.json").read_text())[0]["exit"])

    def test_source_manifest_profile_schema_and_source_bytes_are_pinned(self):
        snapshot, hashes = launcher.copy_snapshot(self.source, self.root / "snapshot", "module-pool")
        path = snapshot / "manifest.json"
        manifest = json.loads(path.read_text())
        for wrong in (
            {**manifest, "profile": "loader-order"},
            {key: value for key, value in manifest.items() if key != "profile"},
            {**manifest, "schema_version": True},
            [manifest],
        ):
            path.write_text(json.dumps(wrong))
            with self.assertRaises(ValueError):
                runner.validate_input(snapshot, "module-pool")
            with self.assertRaises(ValueError):
                launcher.verify_snapshot_hashes(snapshot, hashes, "module-pool")
        path.write_text(json.dumps(manifest))
        (snapshot / "pool_module.cpp").write_text("different source")
        with self.assertRaises(ValueError):
            runner.validate_input(snapshot, "module-pool")
        with self.assertRaises(ValueError):
            launcher.verify_snapshot_hashes(snapshot, hashes, "module-pool")


class PoolHostEntryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pool-entry-tests-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        for name in ("pool_module.cpp", "pool_probe.cpp"):
            (self.source / name).write_text("test-only source stub\n")
        for patcher in (
            mock.patch.object(host, "ROOT", self.root),
            mock.patch.object(host, "SOURCE", self.source),
            mock.patch.object(host, "pool_helpers", return_value=runner),
            mock.patch.object(host.os, "sched_setaffinity"),
            mock.patch.object(host.os, "sched_getaffinity", return_value={0, 1}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def report(self):
        return json.loads(next(self.root.glob("artifacts/carla-tls-offline/*/result.json")).read_text())

    def test_host_entry_snapshots_native_profile_and_uses_bounded_shared_runner(self):
        def compile_fixture(source, build, logs, deadline, host_limits=False):
            self.assertEqual({"pool_module.cpp", "pool_probe.cpp"}, {p.name for p in source.iterdir()})
            self.assertTrue(host_limits)
            for name in BINARIES:
                (build / name).write_bytes(b"test-only binary stub")
            return tuple(build / name for name in BINARIES[:2]), build / BINARIES[2], {
                name: host.digest(build / name) for name in BINARIES
            }

        def fixture(executable, module, output, repetitions, threads, iterations, deadline,
                    cases, **kwargs):
            self.assertEqual((3, 4, 1000), (repetitions, threads, iterations))
            self.assertEqual({"profile": "module-pool", "historical": False, "host_limits": True},
                             kwargs)
            cases.extend({"repeat": repeat, "mode": mode, "result": success_result(mode)}
                         for repeat in range(1, 4) for mode in MODES)
            return cases

        with mock.patch.object(runner, "compile_pool_fixture", side_effect=compile_fixture), \
                mock.patch.object(runner, "run_fixture", side_effect=fixture), \
                mock.patch.object(runner, "run_command", return_value="test tools\n") as run_command, \
                mock.patch("builtins.print"):
            self.assertEqual(0, host.run_probe(profile="module-pool"))
        result = self.report()
        self.assertEqual("POOL_HOST_FIXTURE_PASS", result["status"])
        self.assertEqual("module-pool", result["profile"])
        self.assertEqual(9, len(result["cases"]))
        self.assertEqual({"pool_module.cpp", "pool_probe.cpp"}, set(result["source_sha256"]))
        self.assertEqual(
            {"container_task.py": host.digest(Path(runner.__file__))},
            result["controller_source_sha256"],
        )
        self.assertNotIn("pids_limit", result)
        self.assertEqual(4, result["worker_threads"])
        self.assertEqual(
            "fixed reviewed commands, sequential compilation; no host-wide NPROC quota",
            result["child_process_policy"],
        )
        self.assertEqual(64 * 1024**2, result["compiler_file_limit_bytes"])
        self.assertEqual(4 * 1024**2, result["runtime_file_limit_bytes"])
        self.assertTrue(all(call.kwargs["host_limits"] for call in run_command.call_args_list))
        self.assertFalse(result["historical_container_runtime_tested"])
        self.assertFalse(result["fault_reproduced"])

    def test_missing_source_and_subprocess_limit_failure_retain_fail_reports(self):
        (self.source / "pool_probe.cpp").unlink()
        with mock.patch.object(runner, "compile_pool_fixture") as compile_fixture, \
                mock.patch("builtins.print"):
            self.assertEqual(2, host.run_probe(profile="module-pool"))
        self.assertFalse(compile_fixture.called)
        self.assertEqual("FAIL", self.report()["status"])
        (self.source / "pool_probe.cpp").write_text("test-only stub\n")
        with mock.patch.object(runner, "run_command",
                               side_effect=subprocess.SubprocessError("child limit setup failed")), \
                mock.patch("builtins.print"):
            self.assertEqual(2, host.run_probe(profile="module-pool"))
        reports = [json.loads(path.read_text())
                   for path in self.root.glob("artifacts/carla-tls-offline/*/result.json")]
        self.assertTrue(any("child limit setup failed" in report.get("error", "")
                            for report in reports))

    def test_host_controller_source_drift_fails_without_changing_native_manifest(self):
        controller = self.root / "container_task.py"
        controller.write_text("test-only controller source\n")
        original_hash = host.digest(controller)

        def drift(*args, **kwargs):
            controller.write_text("changed test-only controller source\n")
            raise ValueError("stop before compilation")

        with mock.patch.object(runner, "__file__", str(controller)), \
                mock.patch.object(runner, "run_command", side_effect=drift), \
                mock.patch("builtins.print"):
            self.assertEqual(2, host.run_probe(profile="module-pool"))
        result = self.report()
        self.assertEqual("fixture controller source changed during probe", result["error"])
        self.assertEqual({"container_task.py": original_hash}, result["controller_source_sha256"])
        self.assertEqual({"pool_module.cpp", "pool_probe.cpp"}, set(result["source_sha256"]))


@unittest.skipUnless(
    all((ROOT / "scripts/carla/tls_probe" / name).is_file()
        for name in ("pool_module.cpp", "pool_probe.cpp")),
    "reviewed native pool sources are absent in this worker; no substitute native code",
)
@unittest.skipUnless(
    platform.system() == "Linux" and platform.machine() in ("aarch64", "arm64")
    and all(shutil.which(name) for name in ("g++", "readelf")),
    "native pool coverage requires existing Linux AArch64 GCC tools",
)
class PoolNativeHostTest(unittest.TestCase):
    def test_nine_real_host_pool_cases_with_maps_and_traces(self):
        with tempfile.TemporaryDirectory(prefix="tls-pool-host-") as directory:
            output = Path(directory)
            build, logs = output / "build", output / "build-logs"
            build.mkdir()
            logs.mkdir()
            old_affinity = os.sched_getaffinity(0)
            try:
                os.sched_setaffinity(0, sorted(old_affinity)[:2])
                deadline = time.monotonic() + 180
                modules, executable, hashes = runner.compile_pool_fixture(
                    ROOT / "scripts/carla/tls_probe", build, logs, deadline, host_limits=True
                )
                cases = runner.run_fixture(
                    executable, modules[0], output, 3, 4, 1000, deadline,
                    profile="module-pool", historical=False, host_limits=True,
                )
            finally:
                os.sched_setaffinity(0, old_affinity)
            self.assertEqual(set(BINARIES), set(hashes))
            self.assertEqual(9, len(cases))
            for case in cases:
                self.assertEqual(80, case["result"]["jobs_completed"])
                self.assertEqual(20, case["trace_summary"]["rounds_completed"])


if __name__ == "__main__":
    unittest.main()
