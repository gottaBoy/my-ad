"""Independent evidence mutations; fake subprocesses never implement the native mock."""

import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "bridge_cpu_runner_tests", ROOT / "scripts/carla/run_bridge_cpu_mock.py"
)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)
EXPECTED = (
    ("snapshot-move", 1, 0), ("unsupported-inputs", 0, 0),
    ("disabled-fallback", 1, 1), ("startup-failure", 1, 1),
    ("allocation-failure", 1, 1), ("queue-full", 3, 1),
    ("completion-visibility", 1, 0), ("spurious-wakeup", 1, 0),
    ("cancel-queued", 2, 1), ("deadline-running", 1, 0),
    ("recursive-submit", 1, 0), ("owner-shutdown", 1, 0),
    ("generation-poison", 1, 0), ("result-propagation", 4, 0),
    ("worker-exception", 1, 0), ("consume-once", 1, 0),
    ("joined-shutdown", 2, 0),
)


def case_result(scenario, calls=1, fallbacks=0):
    return {
        "schema_version": 1, "status": "BRIDGE_CPU_MOCK_CASE_PASS",
        "scenario": scenario, "driver_calls": calls, "fallback_calls": fallbacks,
        "all_workers_joined": True, "engine_integration": False,
        "gpu_runtime_tested": False, "carla_runtime_accepted": False,
        "fault_reproduced": False,
    }


def maps_line(path, permissions="r-xp", inode=None, device=None):
    metadata = path.stat()
    device = metadata.st_dev if device is None else device
    inode = metadata.st_ino if inode is None else inode
    return (f"1000-2000 {permissions} 00000000 "
            f"{os.major(device):02x}:{os.minor(device):02x} {inode} {path}\n")


class ResultContractTest(unittest.TestCase):
    def test_exact_frozen_seventeen_names_counts_and_total(self):
        self.assertEqual(
            [(name, *counts) for name, counts in runner.SCENARIOS.items()], list(EXPECTED)
        )
        self.assertEqual(17, len(EXPECTED))
        self.assertEqual(23, sum(calls for _, calls, _ in EXPECTED))
        self.assertEqual(5, sum(fallbacks for _, _, fallbacks in EXPECTED))
        contract = (ROOT / "docs/carla-bridge-cpu-contract.md").read_text()
        for name, calls, fallbacks in EXPECTED:
            value = case_result(name, calls, fallbacks)
            self.assertEqual(value, runner.validate_result(json.dumps(value), name))
            self.assertIn(f"| `{name}` |", contract)
            row = next(line for line in contract.splitlines() if line.startswith(f"| `{name}` |"))
            self.assertTrue(row.endswith(f"| {calls} | {fallbacks} |"))
        with self.assertRaises(ValueError):
            runner.expected_result("arbitrary")

    def test_each_field_rejects_wrong_types_values_missing_extra_and_duplicate(self):
        for scenario, calls, fallbacks in EXPECTED:
            value = case_result(scenario, calls, fallbacks)
            for field, original in value.items():
                missing = dict(value)
                del missing[field]
                with self.subTest(scenario=scenario, missing=field), self.assertRaises(ValueError):
                    runner.validate_result(json.dumps(missing), scenario)
                variants = [None, [], {}, "wrong", True, False, 0, 1, 0.0, 1.0, 99]
                for wrong in variants:
                    if type(wrong) is type(original) and wrong == original:
                        continue
                    with self.subTest(scenario=scenario, field=field, wrong=wrong):
                        with self.assertRaises(ValueError):
                            runner.validate_result(json.dumps({**value, field: wrong}), scenario)
                duplicate = json.dumps(value)[:-1] + f", {json.dumps(field)}: {json.dumps(original)}}}"
                with self.subTest(scenario=scenario, duplicate=field), self.assertRaises(ValueError):
                    runner.validate_result(duplicate, scenario)
            for extra in ("extra", "mode", "engine", "fault"):
                with self.assertRaises(ValueError):
                    runner.validate_result(json.dumps({**value, extra: False}), scenario)

    def test_malformed_nonfinite_multiple_and_nonobject_json_fail(self):
        value = json.dumps(case_result("snapshot-move"))
        for data in ("", "{", value[:-1], value + value, "PASS\n" + value,
                     "null", "[]", '"PASS"', "NaN", "Infinity",
                     '{"key": NaN}', '{"key": Infinity}', b"\xff"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                runner.validate_result(data, "snapshot-move")

    def test_another_valid_scenario_cannot_satisfy_the_requested_case(self):
        for name, calls, fallbacks in EXPECTED:
            other = "snapshot-move" if name != "snapshot-move" else "spurious-wakeup"
            with self.assertRaises(ValueError):
                runner.validate_result(json.dumps(case_result(other, calls, fallbacks)), name)

    def test_no_command_source_library_image_or_resource_cli_overrides(self):
        for arguments in (
            ["--command", "/bin/true"], ["--source-dir", "/tmp"], ["--library", "anything"],
            ["--image", "anything"], ["--memory", "2000000000"], ["--timeout", "99999"],
            ["--scenario", "snapshot-move"], ["--repetitions", "2"],
        ):
            with self.subTest(arguments=arguments), mock.patch("sys.stderr"), \
                    self.assertRaises(SystemExit) as raised:
                runner.main(arguments)
            self.assertEqual(2, raised.exception.code)


class FileAndMapsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.executable = self.directory / "bridge_cpu_mock"
        self.executable.write_bytes(b"fake executable identity for evidence mutation only")
        self.executable.chmod(0o700)
        self.receipt = runner.bounded_read(self.executable, runner.COMPILER_FILE_BYTES)[1]
        self.maps = self.directory / "maps"
        self.maps.write_text(maps_line(self.executable))

    def test_actual_device_inode_bytes_and_hash_are_retained(self):
        dependency = runner.validate_maps(self.maps, self.executable, self.receipt)
        self.assertEqual(self.receipt["sha256"], dependency[str(self.executable)]["sha256"])
        self.assertEqual(self.receipt["device"], dependency[str(self.executable)]["device"])
        self.assertEqual(self.receipt["inode"], dependency[str(self.executable)]["inode"])
        self.assertEqual(self.receipt["bytes"], dependency[str(self.executable)]["bytes"])

    def test_missing_malformed_deleted_wrong_identity_and_gpu_maps(self):
        original = maps_line(self.executable)
        mutations = [
            "", "invalid\n", original.rstrip("\n"), "2000-1000 r-xp 0 00:00 0\n",
            original.replace(str(self.executable), str(self.executable) + " (deleted)"),
            maps_line(self.executable, inode=self.receipt["inode"] + 1),
            maps_line(self.executable, device=os.makedev(255, 255)),
            maps_line(self.executable, permissions="r--p"),
            "1000-2000 rw-p 00000000 00:00 0 [heap]\n",
            "1000-2000 rwxp 00000000 00:00 0\n",
        ]
        for word in runner.GPU_WORDS:
            mutations.append(original + f"3000-4000 r-xp 00000000 00:00 12 /tmp/{word}\n")
        for text in mutations:
            self.maps.write_text(text)
            with self.subTest(text=text), self.assertRaises((OSError, ValueError)):
                runner.validate_maps(self.maps, self.executable, self.receipt)
        self.maps.unlink()
        with self.assertRaises(FileNotFoundError):
            runner.validate_maps(self.maps, self.executable, self.receipt)

    def test_oversized_mapped_device_fields_raise_value_error_with_context(self):
        for major, minor in (("f" * 64, "00"), ("00", "f" * 64)):
            self.maps.write_text(
                f"1000-2000 r-xp 00000000 {major}:{minor} "
                f"{self.receipt['inode']} {self.executable}\n"
            )
            with self.subTest(major=major, minor=minor):
                with self.assertRaisesRegex(ValueError, "invalid mapped device") as raised:
                    runner.validate_maps(self.maps, self.executable, self.receipt)
                self.assertIsInstance(raised.exception.__cause__, OverflowError)
                self.assertIn(str(raised.exception.__cause__), str(raised.exception))
                self.assertIn(f"{major}:{minor}", str(raised.exception))
                self.assertIn(str(self.executable), str(raised.exception))

    def test_mapped_symlink_loop_raises_value_error_with_context(self):
        loop = self.directory / "mapped-loop"
        loop.symlink_to(loop.name)
        self.maps.write_text(maps_line(self.executable).replace(str(self.executable), str(loop)))
        with self.assertRaisesRegex(ValueError, "cannot resolve mapped path") as raised:
            runner.validate_maps(self.maps, self.executable, self.receipt)
        self.assertIsInstance(raised.exception.__cause__, (RuntimeError, OSError))
        self.assertIn(str(raised.exception.__cause__), str(raised.exception))
        self.assertIn(str(loop), str(raised.exception))

    def test_unexpected_binary_and_dependency_paths_fail(self):
        for name in ("unexpected", "libc.so.6"):
            other = self.directory / name
            other.write_bytes(b"unexpected binary")
            self.maps.write_text(maps_line(self.executable) + maps_line(other))
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "unexpected"):
                runner.validate_maps(self.maps, self.executable, self.receipt)

    def test_real_system_runtime_dependency_identity_is_checked(self):
        candidates = list(Path("/usr/lib").glob("*/libc.so.6"))
        if not candidates:
            self.skipTest("existing system libc not found in the standard library directory")
        library = candidates[0].resolve(strict=True)
        self.maps.write_text(maps_line(self.executable) + maps_line(library))
        actual = runner.validate_maps(self.maps, self.executable, self.receipt)
        expected = runner.bounded_read(library, runner.MAX_MAPPED_FILE_BYTES)[1]
        self.assertEqual(expected["sha256"], actual[str(library)]["sha256"])
        self.maps.write_text(
            maps_line(self.executable) + maps_line(library, inode=library.stat().st_ino + 1)
        )
        with self.assertRaisesRegex(ValueError, "device/inode"):
            runner.validate_maps(self.maps, self.executable, self.receipt)

    def test_hash_drift_and_replaced_executable_are_rejected(self):
        for field, wrong in (
            ("sha256", "0" * 64), ("device", self.receipt["device"] + 1),
            ("inode", self.receipt["inode"] + 1), ("bytes", self.receipt["bytes"] + 1),
        ):
            changed = {**self.receipt, field: wrong}
            with self.subTest(field=field), self.assertRaises(ValueError):
                runner.validate_maps(self.maps, self.executable, changed)
        before = self.executable.read_bytes()
        self.executable.write_bytes(b"x" * len(before))
        with self.assertRaises(ValueError):
            runner.validate_maps(self.maps, self.executable, self.receipt)
        self.executable.unlink()
        self.executable.write_bytes(before)
        with self.assertRaises(ValueError):
            runner.validate_maps(self.maps, self.executable, self.receipt)

    def test_bounded_reads_reject_symlinks_directories_fifos_and_oversize(self):
        link = self.directory / "link"
        link.symlink_to(self.executable)
        folder = self.directory / "folder"
        folder.symlink_to(self.directory, target_is_directory=True)
        fifo = self.directory / "fifo"
        os.mkfifo(fifo)
        for path in (link, folder / self.executable.name, fifo, self.directory):
            with self.subTest(path=path), self.assertRaises((OSError, ValueError)):
                runner.bounded_read(path, runner.MAX_LOG_BYTES)
        with self.assertRaises(ValueError):
            runner.bounded_read(self.executable, 1)
        for path in (Path("relative"), self.directory / ".." / "invalid"):
            with self.assertRaises(ValueError):
                runner.bounded_read(path, 16)

    def test_new_files_cannot_overwrite_follow_symlinks_or_parent_symlinks(self):
        link = self.directory / "link"
        link.symlink_to(self.executable)
        parent_link = self.directory / "parent"
        parent_link.symlink_to(self.directory, target_is_directory=True)
        for path in (self.executable, link, parent_link / "new"):
            with self.subTest(path=path), self.assertRaises(OSError):
                runner.write_new(path, b"overwritten")
        self.assertEqual(self.receipt, runner.bounded_read(self.executable, 1024)[1])

    def test_maps_symlink_and_executable_symlink_fail(self):
        self.maps.unlink()
        self.maps.symlink_to(self.executable)
        with self.assertRaises(OSError):
            runner.validate_maps(self.maps, self.executable, self.receipt)
        self.maps.unlink()
        original = self.directory / "original"
        self.executable.rename(original)
        self.executable.symlink_to(original)
        self.maps.write_text(maps_line(self.executable))
        with self.assertRaises(OSError):
            runner.validate_maps(self.maps, self.executable, self.receipt)


class FakeRunnerTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.source = self.directory / "reviewed"
        self.source.mkdir()
        for name in runner.SOURCE_NAMES:
            # These are inert snapshot bytes; fake subprocesses do not compile them.
            parent = (self.source.parent if name in runner.CANONICAL_SOURCE_NAMES
                      else self.source)
            (parent / name).write_bytes(f"reviewed {name} evidence\n".encode())
        self.controller = self.directory / "controller.py"
        self.controller.write_bytes(b"reviewed controller snapshot evidence\n")
        self.compiler = self.directory / "g++"
        self.compiler.write_bytes(b"fake compiler identity\n")
        self.compiler.chmod(0o700)
        self.executions = []
        self.mutate = None
        for name, value in (
            ("ROOT", self.directory), ("SOURCE", self.source), ("CONTROLLER", self.controller),
        ):
            patch = mock.patch.object(runner, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(runner.shutil, "which", return_value=str(self.compiler))
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(runner, "run_command", side_effect=self.execute)
        patch.start()
        self.addCleanup(patch.stop)

    def execute(self, command, cwd, directory, phase, deadline, environment, affinity):
        self.executions.append((command, phase, environment, affinity))
        if phase == "compile":
            executable = cwd / "bridge_cpu_mock"
            executable.write_bytes(b"fake binary evidence, never executed\n")
            executable.chmod(0o700)
            stdout = b""
            name = "compile"
        else:
            name = command[1]
            _, calls, fallbacks = next(row for row in EXPECTED if row[0] == name)
            stdout = json.dumps(case_result(name, calls, fallbacks)).encode() + b"\n"
            Path(environment["CARLA_BRIDGE_MOCK_MAPS"]).write_text(maps_line(Path(command[0])))
        record = {
            "command": command, "cwd": str(cwd), "stdout": str(directory / "stdout"),
            "stderr": str(directory / "stderr"), "exit": str(directory / "exit"),
            "returncode": 0, "timed_out": False,
        }
        runner.write_json(directory / "command.json", {"argv": command, "cwd": str(cwd)})
        runner.write_new(directory / "stdout", stdout)
        runner.write_new(directory / "stderr", b"")
        runner.write_new(directory / "exit", b"0\n")
        runner.write_json(directory / "process.json", record)
        if self.mutate:
            self.mutate(name, directory, record)
        return record

    def assert_retained_failure(self, report, expected_passes=0):
        self.assertEqual("BRIDGE_CPU_MOCK_FAIL", report["status"])
        run = Path(report["run_dir"])
        self.assertTrue((run / "result.json").is_file())
        retained = json.loads((run / "result.json").read_bytes())
        self.assertEqual(report, retained)
        self.assertIn("failed_stage", report)
        passed = [case for case in report["cases"] if case["status"] == "BRIDGE_CPU_MOCK_CASE_PASS"]
        self.assertEqual(expected_passes, len(passed))
        for key in ("engine_integration", "gpu_runtime_tested", "carla_runtime_accepted", "fault_reproduced"):
            self.assertIs(False, report[key])
        self.assertEqual("NOT_RUN", report["thread_sanitizer"]["status"])
        return run

    def test_default_fixed_command_and_seventeen_fresh_sequential_processes(self):
        with mock.patch.object(runner.os, "sched_setaffinity") as affinity_set:
            report = runner.run_probe()
        affinity_set.assert_not_called()
        self.assertEqual("BRIDGE_CPU_MOCK_PASS", report["status"])
        self.assertEqual("PASS", report["native_integration"])
        self.assertEqual([row[0] for row in EXPECTED], [case["scenario"] for case in report["cases"]])
        self.assertEqual(18, len(self.executions))
        self.assertEqual(
            [str(self.compiler), "-std=c++17", "-O2", "-g", "-DNDEBUG", "-Wall",
             "-Wextra", "-Werror", "-pthread", "bridge.cpp", "probe.cpp", "-o", "bridge_cpu_mock"],
            self.executions[0][0],
        )
        self.assertEqual(set(runner.SOURCE_NAMES), set(report["source_sha256"]))
        self.assertEqual({"bridge_cpu_mock"}, set(report["binary_sha256"]))
        self.assertEqual({"run_bridge_cpu_mock.py"}, set(report["controller_source_sha256"]))
        for _, phase, environment, affinity in self.executions:
            self.assertLessEqual(len(affinity), 2)
            self.assertEqual(
                {"PATH", "LANG", "LC_ALL", "TMPDIR", "CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES"}
                | ({"CARLA_BRIDGE_MOCK_MAPS"} if phase == "runtime" else set()),
                set(environment),
            )
        again = runner.run_probe()
        self.assertNotEqual(report["run_dir"], again["run_dir"])

    def test_fake_pass_rejected_for_nonzero_signal_stderr_wrong_exit_and_timeout(self):
        for mode in ("nonzero", "signal", "stderr", "exit-bool", "exit-drift", "timeout", "spawn"):
            def mutation(name, directory, record):
                if name != "snapshot-move":
                    return
                if mode == "stderr":
                    (directory / "stderr").write_bytes(b"failure despite PASS\n")
                elif mode == "exit-bool":
                    (directory / "exit").write_text("false\n")
                elif mode == "exit-drift":
                    (directory / "exit").write_text("2\n")
                elif mode in ("nonzero", "signal"):
                    record["returncode"] = 2 if mode == "nonzero" else -signal.SIGABRT
                    (directory / "exit").write_text(json.dumps(record["returncode"]))
                elif mode == "timeout":
                    record.update(timed_out=True, error="wall-time exceeded")
                else:
                    record.update(returncode=None, error="spawn failed")
                    (directory / "exit").write_text("null\n")
            self.mutate = mutation
            with self.subTest(mode=mode):
                report = runner.run_probe()
                run = self.assert_retained_failure(report)
                self.assertEqual("case:snapshot-move:process", report["failed_stage"])
                self.assertTrue((run / "cases/snapshot-move/stdout").read_bytes())

    def test_bad_json_and_maps_preserve_previous_success_and_failing_case(self):
        for mode in ("json", "missing", "malformed", "gpu", "symlink", "wrong-inode", "deleted"):
            def mutation(name, directory, record):
                if name != "unsupported-inputs":
                    return
                maps = directory / "maps"
                if mode == "json":
                    (directory / "stdout").write_bytes(b'{"status": "BRIDGE_CPU_MOCK_CASE_PASS"}')
                elif mode == "missing":
                    maps.unlink()
                elif mode == "malformed":
                    maps.write_text("malformed\n")
                elif mode == "gpu":
                    maps.write_text(maps.read_text() + "3000-4000 r-xp 0 00:00 12 /tmp/libvulkan.so\n")
                elif mode == "symlink":
                    maps.unlink()
                    maps.symlink_to(directory / "stdout")
                elif mode == "wrong-inode":
                    maps.write_text(maps_line(Path(record["command"][0]), inode=1))
                else:
                    maps.write_text(maps.read_text().rstrip("\n") + " (deleted)\n")
            self.mutate = mutation
            with self.subTest(mode=mode):
                report = runner.run_probe()
                run = self.assert_retained_failure(report, 1)
                self.assertEqual(2, len(report["cases"]))
                self.assertEqual("FAIL", report["cases"][-1]["status"])
                self.assertTrue((run / "cases/unsupported-inputs/exit").is_file())

    def test_map_resolution_and_device_overflow_finish_failure_report_and_cli_exit(self):
        for mode in ("major-overflow", "minor-overflow", "symlink-loop"):
            def mutation(name, directory, record):
                if name != "snapshot-move":
                    return
                executable = Path(record["command"][0])
                if mode == "symlink-loop":
                    loop = directory / "mapped-loop"
                    loop.symlink_to(loop.name)
                    text = maps_line(executable).replace(str(executable), str(loop))
                else:
                    major = "f" * 64 if mode == "major-overflow" else "00"
                    minor = "f" * 64 if mode == "minor-overflow" else "00"
                    text = (
                        f"1000-2000 r-xp 00000000 {major}:{minor} "
                        f"{executable.stat().st_ino} {executable}\n"
                    )
                (directory / "maps").write_text(text)
            self.mutate = mutation
            for entrypoint in ("run_probe", "main"):
                with self.subTest(mode=mode, entrypoint=entrypoint):
                    if entrypoint == "run_probe":
                        report = runner.run_probe()
                    else:
                        with mock.patch("sys.stdout", new_callable=io.StringIO) as output:
                            exit_code = runner.main([])
                        self.assertEqual(2, exit_code)
                        report = json.loads(output.getvalue())
                    run = self.assert_retained_failure(report)
                    self.assertEqual("FAIL", report["native_integration"])
                    self.assertEqual("case:snapshot-move:maps", report["failed_stage"])
                    self.assertTrue(report["errors"])
                    self.assertEqual(1, len(report["cases"]))
                    case = report["cases"][0]
                    self.assertEqual("FAIL", case["status"])
                    self.assertEqual(report["failed_stage"], case["failed_stage"])
                    self.assertEqual(0, case["process"]["returncode"])
                    self.assertNotIn("RUNNING", json.dumps(report))
                    self.assertNotIn("BRIDGE_CPU_MOCK_PASS", json.dumps(report))
                    for name in ("command.json", "stdout", "stderr", "exit", "process.json", "maps"):
                        self.assertTrue((run / "cases/snapshot-move" / name).is_file())

    def test_each_source_header_controller_binary_and_snapshot_drift_fail(self):
        for name in (*runner.SOURCE_NAMES, "controller", "binary", "snapshot", "old-stdout"):
            def mutation(scenario, directory, record):
                if scenario != "snapshot-move":
                    return
                if name in runner.SOURCE_NAMES:
                    path = runner.source_path(name)
                elif name == "controller":
                    path = self.controller
                elif name == "binary":
                    path = Path(record["command"][0])
                elif name == "snapshot":
                    path = Path(record["command"][0]).parent / "bridge.h"
                else:
                    path = directory.parent.parent / "compile/stdout"
                path.write_bytes(path.read_bytes() + b"drift\n")
            self.mutate = mutation
            with self.subTest(name=name):
                report = runner.run_probe()
                self.assert_retained_failure(report, 0 if name == "binary" else 1)
                self.assertTrue(any("drift" in error["error"] for error in report["errors"]))

    def test_source_symlink_missing_source_and_missing_compiler_keep_failure_report(self):
        source = self.source / "bridge.h"
        original = source.read_bytes()
        source.unlink()
        with self.subTest(mode="absent"):
            report = runner.run_probe()
            self.assert_retained_failure(report)
            self.assertEqual("NOT_RUN", report["native_integration"])
        target = self.source / "real-header"
        target.write_bytes(original)
        source.symlink_to(target)
        with self.subTest(mode="symlink"):
            self.assert_retained_failure(runner.run_probe())
        source.unlink()
        source.write_bytes(original)
        with mock.patch.object(runner.shutil, "which", return_value=None):
            report = runner.run_probe()
        self.assert_retained_failure(report)
        self.assertEqual("tools", report["failed_stage"])
        self.assertIn("no install", report["error"])

    def test_build_failure_and_unexpected_build_outputs_are_retained(self):
        for mode in ("exit", "no-binary", "unexpected-binary", "binary-symlink"):
            def mutation(name, directory, record):
                if name != "compile":
                    return
                executable = Path(record["cwd"]) / "bridge_cpu_mock"
                if mode == "exit":
                    record["returncode"] = 2
                    (directory / "exit").write_text("2\n")
                    (directory / "stderr").write_bytes(b"compiler error\n")
                elif mode == "no-binary":
                    executable.unlink()
                elif mode == "unexpected-binary":
                    executable.with_name("unexpected.so").write_bytes(b"unexpected")
                else:
                    executable.unlink()
                    executable.symlink_to(self.compiler)
            self.mutate = mutation
            with self.subTest(mode=mode):
                report = runner.run_probe()
                run = self.assert_retained_failure(report)
                self.assertTrue((run / "compile/command.json").is_file())
                self.assertTrue((run / "compile/stderr").is_file())

    def test_each_required_canonical_header_is_snapshotted_and_missing_or_symlink_fails(self):
        for name in runner.CANONICAL_SOURCE_NAMES:
            path = runner.source_path(name)
            original = path.read_bytes()
            path.unlink()
            with self.subTest(name=name, mode="missing"):
                report = runner.run_probe()
                self.assert_retained_failure(report)
                self.assertEqual("snapshot", report["failed_stage"])
            path.symlink_to(self.controller)
            with self.subTest(name=name, mode="symlink"):
                report = runner.run_probe()
                self.assert_retained_failure(report)
                self.assertEqual("snapshot", report["failed_stage"])
            path.unlink()
            path.write_bytes(original)
        report = runner.run_probe()
        self.assertEqual("BRIDGE_CPU_MOCK_PASS", report["status"])
        build = Path(report["run_dir"]) / "build"
        for name in runner.CANONICAL_SOURCE_NAMES:
            self.assertEqual(runner.source_path(name).read_bytes(), (build / name).read_bytes())
            self.assertIn(name, report["source_sha256"])
            self.assertIn(f"build/{name}", report["artifact_receipts"])

    def test_case_set_rejects_duplicate_missing_reordered_and_altered_case_evidence(self):
        report = runner.run_probe()
        executable = Path(report["binary"]["path"])
        receipt = {key: value for key, value in report["binary"].items() if key != "path"}
        runner.validate_cases(report["cases"], executable, receipt)
        variants = [
            report["cases"][:-1], report["cases"] + [report["cases"][0]],
            report["cases"][1:] + report["cases"][:1],
            [report["cases"][0]] * 17,
        ]
        for cases in variants:
            with self.assertRaises(ValueError):
                runner.validate_cases(cases, executable, receipt)
        for mutate in (
            lambda cases: cases[0]["result"].update(driver_calls=True),
            lambda cases: cases[0]["result"].update(scenario="spurious-wakeup"),
            lambda cases: cases[0]["process"].update(command=["/bin/true"]),
            lambda cases: cases[0].update(status="PASS"),
            lambda cases: cases[0].update(dependencies={}),
            lambda cases: cases[0]["process"].update(stdout=cases[1]["process"]["stdout"]),
        ):
            cases = copy.deepcopy(report["cases"])
            mutate(cases)
            with self.assertRaises(ValueError):
                runner.validate_cases(cases, executable, receipt)

    def test_artifact_parent_symlink_cannot_redirect_a_run(self):
        (self.directory / "artifacts").symlink_to(self.source, target_is_directory=True)
        with self.assertRaises(OSError):
            runner.run_probe()
        self.assertEqual(set(runner.SOURCE_NAMES) - set(runner.CANONICAL_SOURCE_NAMES),
                         {path.name for path in self.source.iterdir()})

    def test_maps_output_must_be_absent_before_spawn_even_for_dangling_symlinks(self):
        real_mkdir = Path.mkdir
        for mode in ("regular", "symlink", "dangling"):
            def mkdir(path, *args, **kwargs):
                real_mkdir(path, *args, **kwargs)
                if path.name == "snapshot-move":
                    maps = path / "maps"
                    if mode == "regular":
                        maps.write_bytes(b"must not overwrite\n")
                    else:
                        maps.symlink_to(self.controller if mode == "symlink" else path / "absent")
            with mock.patch.object(Path, "mkdir", mkdir), self.subTest(mode=mode):
                before = len(self.executions)
                report = runner.run_probe()
                run = self.assert_retained_failure(report)
                self.assertEqual(before + 1, len(self.executions))
                self.assertEqual("case:snapshot-move:prepare", report["failed_stage"])
                if mode == "regular":
                    self.assertEqual(
                        b"must not overwrite\n", (run / "cases/snapshot-move/maps").read_bytes()
                    )


class ResourceAndProcessTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.affinity = sorted(os.sched_getaffinity(0))[:2]

    def execute(self, code, phase="runtime", seconds=5):
        directory = self.directory / f"process-{len(list(self.directory.iterdir()))}"
        directory.mkdir()
        record = runner.run_command(
            [sys.executable, "-I", "-B", "-S", "-c", code], self.directory, directory,
            phase, time.monotonic() + seconds, runner.clean_environment(self.directory),
            self.affinity,
        )
        return record, directory

    def test_compile_runtime_and_tighter_hard_limits_and_no_nproc(self):
        for phase, size, cpu in (
            ("compile", 64 * 1024**2, 60), ("runtime", 4 * 1024**2, 10),
        ):
            for inherited in (resource.RLIM_INFINITY, 512):
                with mock.patch.object(runner.resource, "getrlimit", return_value=(128, inherited)), \
                        mock.patch.object(runner.resource, "setrlimit") as limits, \
                        mock.patch.object(runner.os, "sched_setaffinity") as affinity:
                    runner.child_limits(phase, self.affinity)
                ceilings = [1024**3, cpu, size, 0]
                kinds = [resource.RLIMIT_AS, resource.RLIMIT_CPU,
                         resource.RLIMIT_FSIZE, resource.RLIMIT_CORE]
                expected = [
                    mock.call(kind, (bound, bound))
                    for kind, ceiling in zip(kinds, ceilings)
                    for bound in [ceiling if inherited == resource.RLIM_INFINITY else min(ceiling, inherited)]
                ]
                self.assertEqual(expected, limits.call_args_list)
                self.assertNotIn(resource.RLIMIT_NPROC, [call.args[0] for call in limits.call_args_list])
                affinity.assert_called_once_with(0, self.affinity)
        for phase, affinity in (("unknown", self.affinity), ("runtime", []), ("runtime", [0, 1, 2])):
            with self.assertRaises(ValueError):
                runner.child_limits(phase, affinity)

    def test_environment_drops_loader_compiler_python_and_user_injections(self):
        injected = {
            "LD_PRELOAD": "evil", "LD_LIBRARY_PATH": "evil", "LD_AUDIT": "evil",
            "CXX": "evil", "GCC_EXEC_PREFIX": "evil", "COMPILER_PATH": "evil",
            "CPATH": "evil", "LIBRARY_PATH": "evil", "CFLAGS": "evil",
            "PYTHONPATH": "evil", "HOME": "evil", "USER": "evil", "SECRET": "evil",
        }
        with mock.patch.dict(os.environ, injected):
            environment = runner.clean_environment(self.directory, self.directory / "maps")
        self.assertFalse(set(injected) & set(environment))
        self.assertEqual("/usr/bin:/bin", environment["PATH"])
        self.assertEqual(str(self.directory / "maps"), environment["CARLA_BRIDGE_MOCK_MAPS"])

    def test_actual_children_are_limited_without_changing_parent(self):
        before = {kind: resource.getrlimit(kind) for kind in (
            resource.RLIMIT_AS, resource.RLIMIT_CPU, resource.RLIMIT_FSIZE,
            resource.RLIMIT_CORE, resource.RLIMIT_NPROC,
        )}
        affinity = os.sched_getaffinity(0)
        code = (
            "import json,os,resource; "
            "print(json.dumps({'affinity':sorted(os.sched_getaffinity(0)), "
            "'as':resource.getrlimit(resource.RLIMIT_AS), "
            "'cpu':resource.getrlimit(resource.RLIMIT_CPU), "
            "'file':resource.getrlimit(resource.RLIMIT_FSIZE), "
            "'core':resource.getrlimit(resource.RLIMIT_CORE)}))"
        )
        for phase, size in (("compile", 64 * 1024**2), ("runtime", 4 * 1024**2)):
            record, _ = self.execute(code, phase)
            actual = json.loads(runner.validate_process(record))
            self.assertEqual(self.affinity, actual["affinity"])
            for key, kind, maximum in (
                ("as", resource.RLIMIT_AS, 1024**3),
                ("file", resource.RLIMIT_FSIZE, size),
                ("cpu", resource.RLIMIT_CPU, 60 if phase == "compile" else 10),
                ("core", resource.RLIMIT_CORE, 0),
            ):
                inherited = before[kind][1]
                expected = maximum if inherited == resource.RLIM_INFINITY else min(maximum, inherited)
                self.assertEqual([expected, expected], actual[key])
        self.assertEqual(before, {kind: resource.getrlimit(kind) for kind in before})
        self.assertEqual(affinity, os.sched_getaffinity(0))

    def test_timeout_kills_and_reaps_child_and_keeps_raw_artifacts(self):
        real_popen, processes = subprocess.Popen, []

        def tracked(*args, **kwargs):
            process = real_popen(*args, **kwargs)
            processes.append(process)
            return process

        with mock.patch.object(runner.subprocess, "Popen", side_effect=tracked):
            record, directory = self.execute(
                "import time; print('started',flush=True); time.sleep(60)", seconds=0.2
            )
        self.assertTrue(record["timed_out"])
        self.assertEqual(-signal.SIGKILL, record["returncode"])
        self.assertIsNotNone(processes[0].poll())
        self.assertFalse(Path(f"/proc/{processes[0].pid}").exists())
        self.assertEqual(b"started\n", (directory / "stdout").read_bytes())
        self.assertTrue((directory / "exit").exists())
        with self.assertRaises(ValueError):
            runner.validate_process(record)

    def test_logs_are_bounded_even_when_compile_file_ceiling_is_larger(self):
        for phase in ("compile", "runtime"):
            for descriptor in (1, 2):
                with mock.patch.object(runner, "MAX_LOG_BYTES", 128):
                    record, directory = self.execute(
                        f"import os; os.write({descriptor},b'x'*4096)", phase
                    )
                self.assertIn("log byte limit", record["error"])
                self.assertLessEqual((directory / "stdout").stat().st_size, 128)
                self.assertLessEqual((directory / "stderr").stat().st_size, 128)
                self.assertTrue((directory / "process.json").exists())

    def test_parent_interrupt_kills_and_reaps_child_and_retains_failure(self):
        with mock.patch.object(
            runner.selectors.DefaultSelector, "select", side_effect=KeyboardInterrupt
        ):
            record, directory = self.execute("import time; time.sleep(60)")
        self.assertEqual(-signal.SIGKILL, record["returncode"])
        self.assertEqual("runner interrupted", record["error"])
        self.assertTrue((directory / "exit").is_file())
        self.assertTrue((directory / "process.json").is_file())

    def test_runtime_file_limit_failure_retains_exit_and_stderr(self):
        record, directory = self.execute(
            "from pathlib import Path; Path('too-large').write_bytes(b'x'*(4*1024**2+1))"
        )
        self.assertNotEqual(0, record["returncode"])
        self.assertLessEqual((self.directory / "too-large").stat().st_size, 4 * 1024**2)
        self.assertTrue((directory / "stderr").read_bytes())
        with self.assertRaises(ValueError):
            runner.validate_process(record)

    def test_spawn_failure_and_expired_deadline_retain_logs_exit_and_command(self):
        for mode in ("spawn", "deadline"):
            with mock.patch.object(
                runner.subprocess, "Popen", side_effect=FileNotFoundError("missing tool")
            ) as popen:
                record, directory = self.execute("pass", seconds=5 if mode == "spawn" else -1)
            if mode == "spawn":
                popen.assert_called_once()
            else:
                popen.assert_not_called()
                self.assertTrue(record["timed_out"])
            self.assertIsNone(record["returncode"])
            self.assertEqual(b"null\n", (directory / "exit").read_bytes())
            for name in ("stdout", "stderr", "command.json", "process.json"):
                self.assertTrue((directory / name).exists())
            with self.assertRaises(ValueError):
                runner.validate_process(record)


class RequiredSourcePolicyTest(unittest.TestCase):
    def assert_missing_header_fails_before_any_build(self, missing):
        with tempfile.TemporaryDirectory(prefix="carla-required-source-") as temporary:
            source = Path(temporary)
            for name in runner.SOURCE_NAMES:
                if name != missing:
                    (source / name).write_text("inert source policy fixture\n")
            result = unittest.TestResult()
            case = NativeIntegrationTest(
                "test_real_reviewed_native_sources_build_and_run_all_seventeen")
            with mock.patch.object(runner, "source_path", side_effect=lambda name: source / name), \
                    mock.patch.object(runner, "run_probe") as probe, \
                    mock.patch.object(shutil, "which") as compiler:
                case.run(result)
            self.assertEqual(1, result.testsRun)
            self.assertEqual([], result.skipped, "missing implementation must fail, not skip")
            self.assertEqual([], result.errors)
            self.assertEqual(1, len(result.failures))
            self.assertIn("missing required native sources: " + missing, result.failures[0][1])
            self.assertNotIn("BRIDGE_CPU_MOCK_PASS", result.failures[0][1])
            probe.assert_not_called()
            compiler.assert_not_called()

    def test_missing_canonical_compute_header_fails_instead_of_skipping(self):
        self.assert_missing_header_fails_before_any_build("carla_compute_worker.h")

    def test_missing_canonical_owner_header_fails_instead_of_skipping(self):
        self.assert_missing_header_fails_before_any_build("carla_owner_admission.h")


class NativeIntegrationTest(unittest.TestCase):
    def test_real_reviewed_native_sources_build_and_run_all_seventeen(self):
        absent = [name for name in runner.SOURCE_NAMES if not runner.source_path(name).is_file()]
        if absent:
            self.fail("missing required native sources: " + ", ".join(absent))
        if not shutil.which("g++", path="/usr/bin:/bin"):
            self.skipTest("NOT_RUN: existing g++ unavailable; no install or substitute")
        if not Path("/proc/self/maps").is_file():
            self.skipTest("NOT_RUN: Linux /proc unavailable")
        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(runner, "ROOT", Path(temporary)):
            report = runner.run_probe()
            self.assertEqual("BRIDGE_CPU_MOCK_PASS", report["status"], report)
            self.assertEqual(17, len(report["cases"]))
            self.assertEqual(23, sum(case["result"]["driver_calls"] for case in report["cases"]))
            self.assertEqual(5, sum(case["result"]["fallback_calls"] for case in report["cases"]))
            self.assertEqual("NOT_RUN", report["thread_sanitizer"]["status"])


if __name__ == "__main__":
    unittest.main()
