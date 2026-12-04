"""Small fixture execution only: no Docker daemon, .NET, GDB or source trees."""

import ast
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "run_dotnet_startup_diagnostic", ROOT / "scripts/carla/run_dotnet_startup_diagnostic.py",
)
launcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launcher)
task, helpers = launcher.task, launcher.helpers
SPACE = SimpleNamespace(free=1024 * 1024**3)
ARCHITECTURE = 'The target architecture is set to "auto" (currently "aarch64").\n'


def put(path, data=b""):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_bytes(data)
    path.chmod(0o600)


def captured():
    entry = {
        "sequence": 2, "syscall": "ftruncate", "syscall_number": 46, "catchpoint": 2,
        "phase": "ENTRY", "phase_basis": task.PHASE_BASIS, "thread_ptid": [123, 123, 0],
        "fd": 7, "requested_length": 2199023255552,
    }
    return {
        "schema_version": 1, "status": "SIGXFSZ_CAPTURED", "stop_signal": "SIGXFSZ",
        "cause_confirmed": False, "inferior_pid": 123, "inferior_cleanup_confirmed": True,
        "environment_matches": True, "limits_match": True, "signal_delivery_attempted": True,
        "inferior_kill_attempted": False, "normal_signal_termination_confirmed": True,
        "inferior_final_signal": 25, "registers": dict.fromkeys(("x0", "x1", "x8", "pc", "sp", "lr"), 0),
        "register_text": "fixture registers", "backtrace": "fixture backtrace",
        "disassembly": "fixture disassembly", "siginfo": "fixture siginfo",
        "descriptors": [{"fd": 7, "link_text": "/memfd:fixture (deleted)",
                         "identity": {"st_ino": 42}, "fdinfo": "pos: 0\n"}],
        "architecture_context": {
            "system": "Linux", "machine": "aarch64", "gdb_show_architecture": ARCHITECTURE,
            "linux_aarch64_confirmed": True,
        },
        "syscall_numbers": {"memfd_create": 279, "ftruncate": 46},
        "syscall_catchpoints": [
            {"catchpoint": 1, "syscall": "memfd_create", "syscall_number": 279},
            {"catchpoint": 2, "syscall": "ftruncate", "syscall_number": 46},
        ],
        "syscalls": [entry], "pending_syscalls": [copy.deepcopy(entry)],
        "loaded_runtime": [], "errors": [],
    }


class FakeTask:
    def __init__(self, version=0, gdb="captured", evidence=None, profile=task.CONTROL, stdout=None):
        self.version, self.gdb, self.calls = version, gdb, []
        self.profile, self.stdout = profile, stdout
        self.evidence = copy.deepcopy(evidence) if evidence is not None else captured()

    def tool(self, path, limit, image=False, executable=True):
        if image:
            if str(path) == task.GDB and self.gdb == "missing":
                raise FileNotFoundError("fixture gdb absent")
            return {"path": str(path), "resolved_path": str(path), "bytes": 7, "sha256": "a" * 64}
        return helpers.task.file_identity(path, limit)

    def run(self, name, output, deadline):
        self.calls.append(name)
        raw = {
            "list-runtimes": b"Microsoft.NETCore.App 8.0.31 [/usr/share/dotnet/shared/Microsoft.NETCore.App]\n",
            "list-sdks": b"8.0.425 [/usr/share/dotnet/sdk]\n",
            "version": b"8.0.425\n" if self.version == 0 else b"",
            "gdb": b"fixed fixture GDB output\n",
        }[name]
        if name == "version" and self.stdout is not None:
            raw = self.stdout
        code = self.version if name == "version" else 1 if name == "gdb" and self.gdb == "blocked" else 0
        put(output / f"{name}.stdout", raw)
        put(output / f"{name}.stderr", b"ptrace blocked\n" if name == "gdb" and self.gdb == "blocked" else b"")
        if name == "gdb" and self.gdb == "captured":
            put(output / "gdb-evidence.json", json.dumps(self.evidence).encode())
        return {
            "argv": task.command(name), "cwd": "/output", "environment": task.build_environment(),
            "timeout_seconds": task.GDB_SECONDS if name == "gdb" else task.COMMAND_SECONDS,
            "returncode": code, "signal": launcher.signal_name(code),
            "timed_out": False, "capture_error": None,
            "logs": {suffix: helpers.task.file_identity(output / f"{name}.{suffix}", task.MAX_STREAM)
                     for suffix in ("stdout", "stderr")},
        }

    def execute(self, output):
        with mock.patch.object(task, "identity", side_effect=self.tool), \
                mock.patch.object(task, "run_command", side_effect=self.run), \
                mock.patch.object(task.shutil, "disk_usage", return_value=SPACE), \
                mock.patch.object(task.resource, "setrlimit"), \
                mock.patch.object(task.resource, "getrlimit",
                                  return_value=(task.process_fsize(self.profile),) * 2):
            return task.execute_task(output, self.profile)


class FakeDocker:
    def __init__(self, attempt, artifacts, fake, mutate=None, timeout=False, cleanup_error=False, drift=False):
        self.attempt, self.artifacts, self.fake = attempt, artifacts, fake
        self.mutate, self.timeout, self.cleanup_error, self.drift = mutate, timeout, cleanup_error, drift
        self.identifier = "e" * 64
        self.started = self.running = False
        self.exit = 0
        self.calls = []

    def image_inspect(self):
        return {
            "Id": helpers.IMAGE_ID, "Os": "linux", "Architecture": "arm64",
            "Config": {"Env": ["PATH=/usr/bin"], "WorkingDir": "/workspace", "Cmd": ["bash"]},
            "RootFS": {"Type": "layers", "Layers": ["sha256:" + "a" * 64]},
        }

    def create(self, arguments):
        self.calls.append("create")
        self.arguments = arguments
        self.name = arguments[arguments.index("--name") + 1]
        self.profile = (arguments[arguments.index("--profile") + 1]
                        if "--profile" in arguments else task.CONTROL)
        return self.identifier

    def inspect(self, identifier):
        binds = launcher.mount_table(self.attempt, self.attempt)
        value = {
            "Id": self.identifier, "Name": "/" + self.name, "Image": helpers.IMAGE_ID,
            "Path": "/usr/bin/env", "Args": launcher.planned_command(self.profile)[1:], "RestartCount": 0,
            "Config": {
                "Image": helpers.IMAGE_ID, "Labels": helpers.labels(self.name),
                "Env": ["PATH=/usr/bin"], "User": "1000:1000", "WorkingDir": "/output",
                "Entrypoint": ["/usr/bin/env"], "Cmd": launcher.planned_command(self.profile)[1:],
                "Volumes": None, "Healthcheck": {"Test": ["NONE"]},
            },
            "HostConfig": {
                "Runtime": "runc", "NetworkMode": "none", "IpcMode": "none", "PidMode": "",
                "UTSMode": "", "UsernsMode": "", "CgroupnsMode": "private",
                "Privileged": False, "ReadonlyRootfs": True, "AutoRemove": False,
                "PidsLimit": 512, "Memory": helpers.MEMORY, "MemorySwap": helpers.MEMORY,
                "NanoCpus": 2_000_000_000, "PublishAllPorts": False,
                "RestartPolicy": {"Name": "no", "MaximumRetryCount": 0},
                "LogConfig": {"Type": "none", "Config": {}}, "Tmpfs": helpers.TMPFS.copy(),
                "CapAdd": [], "CapDrop": ["ALL"], "SecurityOpt": ["no-new-privileges=true"],
                "Ulimits": [{"Name": "core", "Soft": 0, "Hard": 0},
                            {"Name": "fsize", "Soft": task.process_fsize(self.profile),
                             "Hard": task.process_fsize(self.profile)}],
                "Mounts": [{"Type": "bind", "Source": str(source), "Target": destination,
                            "ReadOnly": readonly, "BindOptions": {"Propagation": "rprivate"}}
                           for destination, (source, readonly) in binds.items()],
            },
            "Mounts": [
                {"Type": "bind", "Source": str(source), "Destination": destination,
                 "RW": not readonly, "Propagation": "rprivate"}
                for destination, (source, readonly) in binds.items()
            ],
            "State": {
                "Status": "running" if self.running else "exited" if self.started else "created",
                "Running": self.running, "Paused": False, "Restarting": False, "Dead": False,
                "Pid": 123 if self.running else 0, "OOMKilled": False, "Error": "", "ExitCode": self.exit,
                "StartedAt": "2026-12-03T21:00:00Z" if self.started else helpers.ZERO_TIME,
                "FinishedAt": "2026-12-03T21:00:01Z" if self.started else helpers.ZERO_TIME,
            },
        }
        if self.mutate:
            self.mutate(value, self)
        return value

    def start_attached(self, identifier, stdout, stderr, watcher=None):
        self.calls.append("start")
        self.started = True
        self.running = True
        if self.timeout:
            self.running = True
            raise subprocess.TimeoutExpired("fake diagnostic", task.MAX_SECONDS)
        _, self.exit = self.fake.execute(self.attempt / "output")
        if self.drift:
            put(self.attempt / "output/version.stdout", b"drift")
        if watcher is not None:
            watcher.sample(force=True)
        self.running = False
        return self.exit

    def stop(self, identifier):
        self.calls.append("stop")
        self.running = False

    def kill(self, identifier):
        self.calls.append("kill")
        self.running = False

    def remove(self, identifier):
        self.calls.append("remove")
        if self.cleanup_error:
            raise ValueError("fixture cleanup failure")
        return identifier


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir(mode=0o700)
        self.output = self.artifacts / "carla-dotnet-startup"
        self.patchers = [
            mock.patch.object(launcher, "OUTPUT_ROOT", self.output),
            mock.patch.object(launcher.shutil, "disk_usage", return_value=SPACE),
            mock.patch.object(launcher, "available_bytes", return_value=SPACE.free),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.docker = None

    def run_fixture(self, fake=None, profile=task.CONTROL, **kwargs):
        fake = fake or FakeTask(profile=profile)
        def factory(attempt, artifacts):
            self.docker = FakeDocker(attempt, artifacts, fake, **kwargs)
            return self.docker
        return launcher.execute(factory, profile=profile)

    def watch_fixture(self):
        count = getattr(self, "watch_count", 0) + 1
        self.watch_count = count
        pins = helpers.BindPins([self.artifacts])
        pins.__enter__()
        self.addCleanup(pins.__exit__, None, None, None)
        path = pins.mkdir(self.artifacts, "watch-" + str(count))
        artifacts = helpers.AttemptDirectory(path, pins)
        for name in ("input", "output"):
            artifacts.mkdir(name)
        watcher = launcher.Watchdog(artifacts)
        self.addCleanup(watcher.close)
        return watcher, path

    def run_final_report_boundary(self, initial_free, sampled_free):
        current = SimpleNamespace(free=initial_free)
        fake = FakeTask(profile=task.TREATMENT)
        execute_task = fake.execute
        writes = []
        def executed(output):
            value, code = execute_task(output)
            current.free = sampled_free
            return value, code
        fake.execute = executed
        original = helpers.AttemptDirectory.replace_result
        def persisted(artifacts, value, detached=False):
            parent = artifacts.directory_fd()
            directory_before = os.fstat(parent).st_blocks * 512
            original(artifacts, value, detached=detached)
            metadata = os.stat("runner-result.json", dir_fd=parent, follow_symlinks=False)
            allocation = metadata.st_blocks * 512 + max(0, os.fstat(parent).st_blocks * 512 - directory_before)
            writes.append({"bytes": metadata.st_size, "allocated_bytes": allocation})
            current.free -= allocation
        with mock.patch.object(launcher, "available_bytes", side_effect=lambda fd: current.free), \
                mock.patch.object(launcher.shutil, "disk_usage",
                                  side_effect=lambda path: SimpleNamespace(free=current.free)), \
                mock.patch.object(helpers.AttemptDirectory, "replace_result", new=persisted):
            result = self.run_fixture(fake, profile=task.TREATMENT)
        self.assertEqual(len(writes), 1)
        self.assertTrue(result["cleaned"])
        self.assertTrue(result["report_persisted"])
        self.assertTrue(result["watchdog"]["closed"])
        self.assertEqual(result["watchdog"]["errors"], [])
        self.assertEqual(result["task_result"]["status"], "DOTNET_FSIZE_TREATMENT_PASSED")
        self.assertEqual(fake.calls, ["version"])
        report = Path(result["attempt_dir"]) / "runner-result.json"
        self.assertEqual(json.loads(report.read_bytes())["status"], result["status"])
        self.assertGreater(writes[0]["allocated_bytes"], 0)
        self.assertLessEqual(writes[0]["bytes"], task.MAX_JSON)
        self.assertLessEqual(writes[0]["allocated_bytes"], 2 * task.MAX_JSON)
        return result, current.free, writes[0]

    def test_final_report_exact_disk_boundary_fails_full_treatment(self):
        initial = task.RESERVE + launcher.MAX_ARTIFACTS
        result, after_free, written = self.run_final_report_boundary(initial, task.RESERVE)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED", result["errors"])
        self.assertEqual(result["failure_stage"], "host-watchdog")
        reason = result["errors"][-1]["error"]
        self.assertIn("free-reserve", reason)
        self.assertIn("filesystem-free-loss", reason)
        self.assertEqual(result["watchdog"]["min_free_bytes"], task.RESERVE)
        self.assertEqual(result["watchdog"]["max_free_loss_bytes"], launcher.MAX_ARTIFACTS)
        self.assertEqual(after_free, task.RESERVE - written["allocated_bytes"])
        self.assertGreater(initial - after_free, launcher.MAX_ARTIFACTS)

    def test_final_report_headroom_guards_each_metric_independently(self):
        allocation = 2 * task.MAX_JSON
        accepted = {
            "max_logical_bytes": launcher.MAX_ARTIFACTS - task.MAX_JSON,
            "max_allocated_bytes": launcher.MAX_ARTIFACTS - allocation,
            "min_free_bytes": task.RESERVE + allocation,
            "max_free_loss_bytes": launcher.MAX_ARTIFACTS - allocation,
        }
        launcher.validate_report_headroom(accepted)
        for key, value, reason in (
            ("max_logical_bytes", accepted["max_logical_bytes"] + 1, "aggregate-logical"),
            ("max_allocated_bytes", accepted["max_allocated_bytes"] + 1, "aggregate-allocation"),
            ("min_free_bytes", accepted["min_free_bytes"] - 1, "free-reserve"),
            ("max_free_loss_bytes", accepted["max_free_loss_bytes"] + 1, "filesystem-free-loss"),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, reason):
                launcher.validate_report_headroom(dict(accepted, **{key: value}))

    def test_final_report_free_loss_only_headroom_failure_through_host(self):
        allocation = 2 * task.MAX_JSON
        initial = task.RESERVE + launcher.MAX_ARTIFACTS + allocation
        sampled = task.RESERVE + 2 * allocation - 1
        result, _, _ = self.run_final_report_boundary(initial, sampled)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED", result["errors"])
        reason = result["errors"][-1]["error"]
        self.assertIn("filesystem-free-loss", reason)
        self.assertNotIn("free-reserve", reason)
        self.assertGreaterEqual(result["watchdog"]["min_free_bytes"] - allocation, task.RESERVE)
        self.assertEqual(result["watchdog"]["max_free_loss_bytes"] + allocation,
                         launcher.MAX_ARTIFACTS + 1)

    def test_final_report_just_enough_headroom_accepts_retained_bounded_report(self):
        allocation = 2 * task.MAX_JSON
        initial = task.RESERVE + launcher.MAX_ARTIFACTS
        sampled = task.RESERVE + allocation
        result, after_free, _ = self.run_final_report_boundary(initial, sampled)
        self.assertEqual(result["status"], "DOTNET_FSIZE_TREATMENT_PASSED", result["errors"])
        self.assertEqual(result["watchdog"]["min_free_bytes"] - allocation, task.RESERVE)
        self.assertEqual(result["watchdog"]["max_free_loss_bytes"] + allocation, launcher.MAX_ARTIFACTS)
        self.assertGreaterEqual(after_free, task.RESERVE)
        self.assertLessEqual(initial - after_free, launcher.MAX_ARTIFACTS)
        self.assertEqual(result["profile"], task.TREATMENT)
        self.assertEqual(result["expected_fsize_bytes"], 2199023255552)
        self.assertEqual(launcher.plan()["limits"]["file_bytes"], 8 * 1024**3)
        self.assertEqual(task.FILE_LIMIT, 8 * 1024**3)
        self.assertEqual(helpers.task.MAX_FILE, 8 * 1024**3)

    def test_treatment_plan_is_fixed_readonly_and_rejects_unlisted_or_untyped_profiles(self):
        with mock.patch.object(launcher, "execute", side_effect=AssertionError("execution")), \
                mock.patch("sys.stdout", new=io.StringIO()) as output:
            self.assertEqual(launcher.main(["--profile", task.TREATMENT]), 0)
        value = json.loads(output.getvalue())
        self.assertEqual(value["profile"], task.TREATMENT)
        self.assertEqual(value["commands"], {"version": [task.DOTNET, "--version"]})
        self.assertEqual(value["expected_fsize_bytes"], 2199023255552)
        self.assertEqual(value["limits"]["file_bytes"], 2199023255552)
        self.assertFalse(self.output.exists())
        for profile in (None, True, 1, 2199023255552, [], {}, "unlimited", "startup-fsize-2tib "):
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                launcher.plan(profile)
        with self.assertRaises(SystemExit), mock.patch("sys.stderr", new=io.StringIO()):
            launcher.main(["--profile", "unlisted"])
        self.assertEqual(launcher.plan()["profile"], "control")
        self.assertEqual(launcher.plan()["limits"]["file_bytes"], 8 * 1024**3)

    def test_treatment_cli_preserves_real_pass_failure_and_fixed_profile(self):
        for status, code in (("DOTNET_FSIZE_TREATMENT_PASSED", 0), ("DOTNET_FSIZE_TREATMENT_FAILED", 1)):
            with mock.patch.object(launcher, "execute", return_value={"status": status}) as execute, \
                    mock.patch("sys.stdout", new=io.StringIO()):
                self.assertEqual(launcher.main(["--profile", task.TREATMENT, "--execute"]), code)
                execute.assert_called_once_with(profile=task.TREATMENT)

    def test_treatment_runs_only_version_with_exact_limits_and_no_runtime_promotion(self):
        fake = FakeTask(profile=task.TREATMENT)
        result = self.run_fixture(fake, profile=task.TREATMENT)
        self.assertEqual(result["status"], "DOTNET_FSIZE_TREATMENT_PASSED", result["errors"])
        self.assertEqual(fake.calls, ["version"])
        self.assertEqual(set(result["output_files"]), {"version.stdout", "version.stderr", "task-result.json"})
        self.assertIn("fsize=2199023255552:2199023255552", self.docker.arguments)
        self.assertEqual(self.docker.arguments[-2:], ["--profile", task.TREATMENT])
        self.assertEqual(result["task_result"]["effective_fsize"], [2199023255552] * 2)
        self.assertEqual(result["task_result"]["selected_runtime"], {"status": "UNKNOWN"})
        self.assertEqual(set(result["task_result"]["tools"]), {"dotnet"})
        self.assertEqual(result["historical_build_status"], "BUILD_FAILED")
        self.assertFalse(result["cause_confirmed"])
        self.assertTrue(result["cleaned"])
        self.assertTrue(result["watchdog"]["closed"])
        self.assertFalse(result["watchdog"]["active"])
        launcher.validate_watchdog(result["watchdog"])
        self.assertEqual(helpers.task.MAX_FILE, 8 * 1024**3)
        self.assertEqual(task.FILE_LIMIT, 8 * 1024**3)

    def test_treatment_nonzero_signal_wrong_or_missing_sdk_never_passes_or_runs_gdb(self):
        for code, stdout in ((1, b""), (-25, b""), (-11, b""), (0, b""),
                             (0, b"8.0.424\n"), (0, b"8.0.425\nextra"), (0, b"8.0.425")):
            with self.subTest(code=code, stdout=stdout):
                fake = FakeTask(code, profile=task.TREATMENT, stdout=stdout)
                result = self.run_fixture(fake, profile=task.TREATMENT)
                self.assertEqual(result["status"], "DOTNET_FSIZE_TREATMENT_FAILED", result["errors"])
                self.assertEqual(result["task_result"]["task_exit"], 1)
                self.assertEqual(fake.calls, ["version"])
                self.assertEqual(result["failure_stage"], "version")
                self.assertTrue(result["cleaned"])
                launcher.validate_watchdog(result["watchdog"])

    def test_treatment_inspector_allows_only_the_two_explicit_profile_differences(self):
        for mutation in (
            lambda value: value["HostConfig"]["Ulimits"][1].update(Soft=2199023255551),
            lambda value: value["HostConfig"]["Ulimits"][1].update(Hard=2199023255552.0),
            lambda value: value["HostConfig"]["Ulimits"][0].update(Soft=False),
            lambda value: value["HostConfig"].update(NetworkMode="host"),
            lambda value: value["HostConfig"].update(CapAdd=["SYS_PTRACE"]),
            lambda value: value["HostConfig"].update(DeviceRequests=[{"Count": -1}]),
            lambda value: value["Config"]["Cmd"].append("--execute"),
            lambda value: value["Mounts"][0].update(RW=True),
        ):
            with self.subTest(mutation=mutation):
                result = self.run_fixture(
                    profile=task.TREATMENT, mutate=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
                self.assertNotIn("start", self.docker.calls)

    def test_task_effective_limit_mismatch_fails_before_tool_or_command(self):
        output = self.root / "wrong-task-limit"
        output.mkdir(mode=0o700)
        with mock.patch.object(task.resource, "setrlimit"), \
                mock.patch.object(task.resource, "getrlimit", return_value=(task.FILE_LIMIT,) * 2), \
                mock.patch.object(task, "identity", side_effect=AssertionError("tool execution")):
            value, code = task.execute_task(output, task.TREATMENT)
        self.assertEqual(code, 1)
        self.assertIn("effective task fsize", value["errors"][0]["error"])
        self.assertEqual(value["commands"], {})

    def test_host_recomputes_treatment_profile_version_and_effective_evidence(self):
        variants = (
            lambda value: value.update(profile=task.CONTROL),
            lambda value: value.update(profile=True),
            lambda value: value.update(expected_fsize_bytes=2199023255552.0),
            lambda value: value.update(effective_fsize=[2199023255552.0] * 2),
            lambda value: value.update(version_output_matches=False),
            lambda value: value.update(expected_sdk_version="8.0.424"),
            lambda value: value.update(selected_runtime={"status": "OBSERVED_CORECLR", "identities": []}),
            lambda value: value["tools"].update(gdb={"path": task.GDB}),
            lambda value: value["commands"]["version"].update(timeout_seconds=120.0),
            lambda value: value["commands"]["version"].update(timed_out=0),
            lambda value: value["commands"]["version"].update(capture_error=False),
            lambda value: value["commands"]["version"]["logs"]["stdout"].update(bytes=8.0),
        )
        for mutation in variants:
            with self.subTest(mutation=mutation):
                fake = FakeTask(profile=task.TREATMENT)
                execute_task = fake.execute
                def forged(output):
                    value, code = execute_task(output)
                    mutation(value)
                    (output / "task-result.json").write_text(json.dumps(value))
                    return value, code
                fake.execute = forged
                result = self.run_fixture(fake, profile=task.TREATMENT)
                self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
                self.assertTrue(result["cleaned"])

    def test_watchdog_sparse_file_and_exact_regular_threshold_are_observed(self):
        watcher, path = self.watch_fixture()
        target = path / "output/version.stdout"
        put(target, b"x" * 64)
        with mock.patch.object(task, "FILE_LIMIT", 64):
            watcher.start()
            target.write_bytes(b"x" * 65)
            with self.assertRaisesRegex(ValueError, "threshold"):
                watcher.sample(force=True)
        self.assertEqual(watcher.report()["max_file_bytes"], 65)
        self.assertTrue(watcher.report()["errors"])
        other, path = self.watch_fixture()
        target = path / "output/version.stdout"
        put(target)
        with target.open("r+b") as stream:
            stream.truncate(16384)
        with mock.patch.object(task, "FILE_LIMIT", 8192), self.assertRaisesRegex(ValueError, "threshold"):
            other.start()
        self.assertEqual(other.report()["max_file_bytes"], 16384)
        self.assertLess(target.stat().st_blocks * 512, target.stat().st_size)

    def test_watchdog_logical_and_allocated_aggregate_boundaries_are_independent(self):
        watcher, path = self.watch_fixture()
        for name in ("version.stdout", "version.stderr"):
            put(path / "output" / name)
            with (path / "output" / name).open("r+b") as stream:
                stream.truncate(32768)
        with mock.patch.object(launcher, "MAX_ARTIFACTS", 65536):
            watcher.start()
            with (path / "output/version.stderr").open("r+b") as stream:
                stream.truncate(32769)
            with self.assertRaisesRegex(ValueError, "threshold"):
                watcher.sample(force=True)
        self.assertEqual(watcher.report()["max_logical_bytes"], 65537)
        other, path = self.watch_fixture()
        target = path / "output/version.stdout"
        put(target, os.urandom(4097))
        other.start()
        self.assertGreater(other.max_allocated, other.max_logical)
        limit = (other.max_allocated + other.max_logical) // 2
        with mock.patch.object(launcher, "MAX_ARTIFACTS", limit), self.assertRaisesRegex(ValueError, "threshold"):
            other.sample(force=True)
        self.assertLess(other.max_logical, limit)
        self.assertGreater(other.max_allocated, limit)

    def test_watchdog_reserve_and_free_loss_record_real_observed_failures(self):
        for free in (task.RESERVE - 1, SPACE.free - launcher.MAX_ARTIFACTS - 1):
            with self.subTest(free=free):
                watcher, _ = self.watch_fixture()
                watcher.start()
                with mock.patch.object(launcher, "available_bytes", return_value=free), \
                        self.assertRaisesRegex(ValueError, "threshold"):
                    watcher.sample(force=True)
                self.assertEqual(watcher.min_free, free)
                self.assertEqual(watcher.max_loss, SPACE.free - free)
        watcher, _ = self.watch_fixture()
        watcher.start()
        with mock.patch.object(launcher, "available_bytes", return_value=SPACE.free - launcher.MAX_ARTIFACTS):
            watcher.sample(force=True)
        self.assertEqual(watcher.max_loss, launcher.MAX_ARTIFACTS)

    def test_watchdog_gap_boundary_and_exception_are_retained(self):
        clock = SimpleNamespace(now=10.0)
        clock.monotonic = lambda: clock.now
        watcher, _ = self.watch_fixture()
        with mock.patch.object(launcher, "time", clock):
            watcher.start()
            clock.now = 11.0
            watcher.sample(force=True)
            clock.now = 12.0001
            with self.assertRaisesRegex(ValueError, "threshold"):
                watcher.sample(force=True)
        self.assertGreater(watcher.max_gap, 1)
        other, _ = self.watch_fixture()
        with mock.patch.object(launcher, "available_bytes", side_effect=OSError("fixture statvfs failed")), \
                self.assertRaisesRegex(ValueError, "statvfs"):
            other.start()
        self.assertIn("fixture statvfs failed", other.errors[0])
        with mock.patch.object(launcher, "available_bytes", return_value=task.RESERVE), \
                self.assertRaisesRegex(ValueError, "fresh-attempt reserve"):
            self.watch_fixture()

    def test_watchdog_gap_or_exception_cannot_pass_through_full_host_path(self):
        for mode in ("gap", "exception"):
            with self.subTest(mode=mode):
                fake = FakeTask(profile=task.TREATMENT)
                clock = SimpleNamespace(now=0.0)
                clock.monotonic = lambda: clock.now
                original = fake.execute
                def observed(output):
                    value, code = original(output)
                    if mode == "gap":
                        clock.now = 1.0001
                    return value, code
                fake.execute = observed
                count = 0
                def available(fd):
                    nonlocal count
                    count += 1
                    if mode == "exception" and count == 3:
                        raise OSError("fixture external watcher failed")
                    return SPACE.free
                with mock.patch.object(launcher, "time", clock), \
                        mock.patch.object(launcher, "available_bytes", side_effect=available):
                    result = self.run_fixture(fake, profile=task.TREATMENT)
                self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
                self.assertTrue(result["watchdog"]["errors"])
                self.assertTrue(result["watchdog"]["closed"])
                self.assertFalse(result["watchdog"]["active"])
                self.assertTrue(result["cleaned"])
                self.assertIn("stop", self.docker.calls)
                if mode == "gap":
                    self.assertGreater(result["watchdog"]["max_gap_seconds"], 1)

    def test_watchdog_no_follow_unknown_special_missing_and_replaced_files(self):
        for kind in ("unknown", "symlink", "fifo", "replaced", "missing"):
            with self.subTest(kind=kind):
                watcher, path = self.watch_fixture()
                target = path / "output/version.stdout"
                put(target, b"x")
                watcher.start()
                if kind == "unknown":
                    put(path / "output/unknown", b"x")
                else:
                    target.unlink()
                    if kind == "symlink":
                        target.symlink_to("/dev/null")
                    elif kind == "fifo":
                        os.mkfifo(target)
                    elif kind == "replaced":
                        put(target, b"x")
                with self.assertRaises(ValueError):
                    watcher.sample(force=True)
                self.assertTrue(watcher.errors)

    def test_silent_transport_is_sampled_synchronously_and_leaves_no_watcher(self):
        watcher, _ = self.watch_fixture()
        docker = object.__new__(launcher.DockerCLI)
        docker.prefix = [sys.executable, "-c", "import time; time.sleep(0.25)"]
        docker.client_fds = ()
        watcher.start()
        self.assertEqual(docker.start_attached("e" * 64, io.BytesIO(), io.BytesIO(), watcher), 0)
        watcher.finish()
        watcher.close()
        self.assertGreaterEqual(watcher.count, 3)
        launcher.validate_watchdog(watcher.report())

    def test_silent_transport_watch_failure_reaps_attached_client(self):
        docker = object.__new__(launcher.DockerCLI)
        docker.prefix = [sys.executable, "-c", "import time; time.sleep(2)"]
        docker.client_fds = ()
        watcher = SimpleNamespace(sample=mock.Mock(side_effect=ValueError("fixture watcher exception")))
        original, processes = subprocess.Popen, []
        def opened(*args, **kwargs):
            process = original(*args, **kwargs)
            processes.append(process)
            return process
        with mock.patch.object(launcher.subprocess, "Popen", side_effect=opened), \
                self.assertRaisesRegex(ValueError, "watcher exception"):
            docker.start_attached("e" * 64, io.BytesIO(), io.BytesIO(), watcher)
        self.assertEqual(len(processes), 1)
        self.assertIsNotNone(processes[0].poll())

    def test_attached_stream_ceiling_checks_before_write_under_treatment(self):
        docker = object.__new__(launcher.DockerCLI)
        docker.prefix = [sys.executable, "-c", "import sys; sys.stdout.write('x'*1000)"]
        docker.client_fds = ()
        sink = io.BytesIO()
        watcher = SimpleNamespace(sample=lambda: None)
        with mock.patch.object(launcher, "HOST_STREAM", 32), self.assertRaisesRegex(ValueError, "exceeds bound"):
            docker.start_attached("e" * 64, sink, io.BytesIO(), watcher)
        self.assertEqual(len(sink.getvalue()), 0)
        with mock.patch.object(launcher, "HOST_STREAM", 32):
            bounded = launcher.LimitedSink(sink)
            bounded.write(b"x" * 32)
            with self.assertRaises(ValueError):
                bounded.write(b"x")
        self.assertEqual(len(sink.getvalue()), 32)

    def test_watch_failure_stops_only_owned_container_and_owner_drift_refuses_stop(self):
        for drift in (False, True):
            with self.subTest(drift=drift):
                fake = FakeTask(profile=task.TREATMENT)
                execute_task = fake.execute
                def unexpected(output):
                    value, code = execute_task(output)
                    put(output / "unknown", b"retained")
                    return value, code
                fake.execute = unexpected
                def mutation(value, docker):
                    if drift and docker.started:
                        value["Config"]["Labels"][helpers.LABEL + ".owner"] = "other"
                result = self.run_fixture(fake, profile=task.TREATMENT, mutate=mutation)
                self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
                self.assertTrue(result["watchdog"]["closed"])
                self.assertFalse(result["watchdog"]["active"])
                self.assertTrue(result["watchdog"]["errors"])
                self.assertEqual("stop" in self.docker.calls, not drift)
                self.assertEqual(result["cleaned"], not drift)
                self.assertTrue(result["report_persisted"])

    def test_treatment_ancestry_swap_retains_failure_and_never_writes_replacement(self):
        fake = FakeTask(profile=task.TREATMENT)
        execute_task = fake.execute
        old = self.output.with_name("original-treatment-root")
        def swapped(output):
            value, code = execute_task(output)
            self.output.rename(old)
            self.output.mkdir(mode=0o700)
            return value, code
        fake.execute = swapped
        result = self.run_fixture(fake, profile=task.TREATMENT)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertTrue(result["watchdog"]["closed"])
        self.assertFalse(result["filesystem_ancestry_preserved"])
        self.assertTrue(result["report_persisted"])
        self.assertTrue((old / Path(result["attempt_dir"]).name / "runner-result.json").exists())
        self.assertEqual(list(self.output.iterdir()), [])

    def test_host_rejects_forged_watchdog_success_and_report_failure_cannot_pass(self):
        result = self.run_fixture(profile=task.TREATMENT)
        self.assertEqual(result["status"], "DOTNET_FSIZE_TREATMENT_PASSED", result["errors"])
        for key, replacement in (("active", True), ("finished", False), ("closed", False),
                                 ("errors", ["failure"]), ("sample_count", True),
                                 ("schema_version", True),
                                 ("max_gap_seconds", 1.01), ("samples", []),
                                 ("max_free_loss_bytes", launcher.MAX_ARTIFACTS + 1)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                launcher.validate_watchdog(dict(result["watchdog"], **{key: replacement}))
        for phase in (None, True, "unwatched"):
            evidence = copy.deepcopy(result["watchdog"])
            evidence["samples"][0]["phase"] = phase
            with self.assertRaises(ValueError):
                launcher.validate_watchdog(evidence)
        evidence = copy.deepcopy(result["watchdog"])
        evidence["max_gap_seconds"] = 0.5
        evidence["samples"][1]["gap_seconds"] = 0.5
        with self.assertRaisesRegex(ValueError, "interval"):
            launcher.validate_watchdog(evidence)
        with mock.patch.object(helpers.AttemptDirectory, "replace_result", side_effect=OSError("fixture persistence")):
            failed = self.run_fixture(profile=task.TREATMENT)
        self.assertEqual(failed["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertTrue(failed["watchdog"]["closed"])
        self.assertTrue(failed["cleaned"])
        self.assertFalse(failed["report_persisted"])

    def test_watchdog_fd_close_failure_is_retained_and_never_claims_closed(self):
        watcher, path = self.watch_fixture()
        put(path / "output/version.stdout", b"x")
        watcher.start()
        watcher.finish()
        fd = next(iter(watcher.files.values()))[0]
        original = os.close
        def close(number):
            if number == fd:
                raise OSError("fixture FD close failed")
            original(number)
        with mock.patch.object(launcher.os, "close", side_effect=close):
            watcher.close()
        original(fd)
        evidence = watcher.report()
        self.assertFalse(evidence["closed"])
        self.assertIn("fixture FD close failed", evidence["errors"][0])
        with self.assertRaises(ValueError):
            launcher.validate_watchdog(evidence)

    def test_plan_only_is_read_only_and_cli_is_frozen(self):
        with mock.patch.object(launcher, "execute", side_effect=AssertionError("execute called")), \
                mock.patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(launcher.main([]), 0)
        self.assertFalse(self.output.exists())
        for option in ("--command", "--image", "--preparation-dir", "--execute-any", "--exec"):
            with self.subTest(option=option), self.assertRaises(SystemExit), \
                    mock.patch("sys.stderr", new=io.StringIO()):
                launcher.main([option, "unreviewed"])

    def test_command_and_environment_exactly_match_scope(self):
        self.assertEqual(task.build_environment(), helpers.task.build_environment())
        self.assertEqual(task.command("list-runtimes"), [task.DOTNET, "--list-runtimes"])
        self.assertEqual(task.command("list-sdks"), [task.DOTNET, "--list-sdks"])
        self.assertEqual(task.command("version"), [task.DOTNET, "--version"])
        with self.assertRaises(ValueError):
            task.command("ubt")
        gdb = task.command("gdb")
        for option in ("--nx", "--nh", "--batch", "set auto-load off",
                       "set debuginfod enabled off", "set startup-with-shell off",
                       "set disable-randomization off"):
            self.assertIn(option, gdb)
        self.assertEqual(gdb[-3:], ["--args", task.DOTNET, "--version"])
        self.assertNotIn("DOTNET_EnableWriteXorExecute", task.build_environment())
        self.assertEqual(set(launcher.plan()["scope"].values()), {False})

    def test_sdk_root_omission_matches_build_and_strips_inherited_host_value(self):
        self.assertEqual(task.build_environment(), helpers.task.build_environment())
        self.assertNotIn("UE_SDKS_ROOT", task.build_environment())
        program = "import json,os; print(json.dumps(dict(os.environ), sort_keys=True))"
        for profile in task.PROFILES:
            with self.subTest(profile=profile):
                output = self.root / ("sdk-environment-" + profile)
                output.mkdir(mode=0o700)
                planned = launcher.planned_command(profile)
                self.assertEqual(planned[:2], ["/usr/bin/env", "-i"])
                self.assertFalse(any(value.startswith("UE_SDKS_ROOT=") for value in planned))
                boundary = planned.index("/usr/bin/python3")
                with mock.patch.dict(os.environ, {"UE_SDKS_ROOT": "/host/sdk-sentinel"}), \
                        mock.patch.object(task, "command",
                                          return_value=[sys.executable, "-I", "-B", "-S", "-c", program]):
                    command = task.run_command("version", output, task.time.monotonic() + 5)
                    isolated = subprocess.run(
                        [*planned[:boundary], sys.executable, "-I", "-B", "-S", "-c", program],
                        check=True, capture_output=True, timeout=5,
                    )
                self.assertEqual(command["returncode"], 0)
                self.assertIsNone(command["capture_error"])
                observed = json.loads((output / "version.stdout").read_bytes())
                self.assertEqual(observed, task.build_environment())
                self.assertEqual(json.loads(isolated.stdout), observed)
                self.assertNotIn("UE_SDKS_ROOT", observed)
        self.assertNotIn("UE_SDKS_ROOT", task.gdb_script().decode())

    def test_host_rejects_reintroduced_sdk_root_in_diagnostic_environment(self):
        for profile in task.PROFILES:
            for root in ("", "/host/sdk-sentinel"):
                with self.subTest(profile=profile, root=root):
                    fake = FakeTask(profile=profile)
                    execute_task = fake.execute
                    def forged(output):
                        value, code = execute_task(output)
                        value["commands"]["version"]["environment"]["UE_SDKS_ROOT"] = root
                        (output / "task-result.json").write_text(json.dumps(value))
                        return value, code
                    fake.execute = forged
                    result = self.run_fixture(fake, profile=profile)
                    self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
                    self.assertIn("command/environment/exit", result["errors"][0]["error"])
                    self.assertTrue(result["cleaned"])

    def test_reviewed_helper_pair_with_empty_sdk_root_fails_environment_equality_guard(self):
        fixture = self.root / "old-environment-pair"
        fixture.mkdir(mode=0o700)
        scripts = ROOT / "scripts/carla"
        current = (scripts / "isolated_build_task.py").read_bytes()
        anchor = b'        "NVIDIA_VISIBLE_DEVICES": "void", "CUDA_VISIBLE_DEVICES": "-1",\n'
        self.assertEqual(current.count(anchor), 1)
        old = current.replace(anchor, anchor + b'        "UE_SDKS_ROOT": "",\n')
        # Pin the synthetic pair only in this fixture; historical hashes stay immutable.
        diagnostic_source = (scripts / "run_dotnet_startup_diagnostic.py").read_text()
        registry = next(
            node for node in ast.parse(diagnostic_source).body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "HELPER_REVISIONS"
                    for target in node.targets)
        )
        revisions = {
            **launcher.HELPER_REVISIONS,
            "fixture-empty-sdk-root": {
                "run_isolated_baseline.py": hashlib.sha256(
                    (scripts / "run_isolated_baseline.py").read_bytes()).hexdigest(),
                "isolated_build_task.py": hashlib.sha256(old).hexdigest(),
            },
        }
        self.assertNotIn("fixture-empty-sdk-root", launcher.HELPER_REVISIONS)
        lines = diagnostic_source.splitlines(keepends=True)
        fixture_source = ("".join(lines[:registry.lineno - 1])
                          + f"HELPER_REVISIONS = {revisions!r}\n"
                          + "".join(lines[registry.end_lineno:]))
        for name in ("run_isolated_baseline.py", "dotnet_startup_diagnostic_task.py"):
            put(fixture / name, (scripts / name).read_bytes())
        put(fixture / "run_dotnet_startup_diagnostic.py", fixture_source.encode())
        put(fixture / "isolated_build_task.py", old)
        observed = subprocess.run(
            [sys.executable, "-I", "-B", "-S", "-c",
             "import runpy,sys; runpy.run_path(sys.argv[1], run_name='environment_guard_fixture')",
             str(fixture / "run_dotnet_startup_diagnostic.py")],
            capture_output=True, timeout=5,
        )
        self.assertNotEqual(observed.returncode, 0)
        self.assertIn(b"diagnostic environment differs from fixed build_environment", observed.stderr)
        self.assertNotIn(b"isolation helpers do not match", observed.stderr)

    def test_no_source_mounts_and_build_limits_unchanged(self):
        result = self.run_fixture()
        self.assertEqual(result["status"], "DOTNET_STARTUP_NOT_REPRODUCED", result["errors"])
        args = self.docker.arguments
        self.assertEqual(args.count("--mount"), 2)
        self.assertIn(f"fsize={8 * 1024**3}:{8 * 1024**3}", args)
        self.assertNotIn("--gpus", args)
        self.assertFalse(any("nproc" in value or "workspace/carla" in value for value in args))
        self.assertTrue(result["cleaned"])
        self.assertTrue(result["report_persisted"])
        self.assertEqual(result["historical_build_status"], "BUILD_FAILED")

    def test_version_success_never_runs_gdb_or_claims_selected_runtime(self):
        fake = FakeTask()
        result = self.run_fixture(fake)
        self.assertEqual(fake.calls, ["list-runtimes", "list-sdks", "version"])
        self.assertEqual(result["task_result"]["selected_runtime"], {"status": "UNKNOWN"})
        self.assertEqual(result["source_to_binary"], "UNKNOWN")
        self.assertFalse(result["cause_confirmed"])
        self.assertNotIn("gdb", result["task_result"]["tools"])
        self.assertEqual(result["task_result"]["sdk_inventory"][0]["version"], "8.0.425")

    def test_sigxfsz_only_enables_fixed_gdb_and_retains_unresolved_cause(self):
        fake = FakeTask(-signal.SIGXFSZ)
        result = self.run_fixture(fake)
        self.assertEqual(result["status"], "DOTNET_SIGXFSZ_CAPTURED", result["errors"])
        self.assertEqual(fake.calls, ["list-runtimes", "list-sdks", "version", "gdb"])
        self.assertEqual(result["task_result"]["commands"]["version"]["signal"], "SIGXFSZ")
        self.assertEqual(result["cause_status"], "UNRESOLVED")
        self.assertFalse(result["cause_confirmed"])
        output = Path(result["attempt_dir"]) / "output"
        self.assertEqual((output / "gdb-capture.gdb").read_bytes(), task.gdb_script())

    def test_missing_or_blocked_gdb_is_unavailable_without_repair(self):
        for mode in ("missing", "blocked"):
            with self.subTest(mode=mode):
                fake = FakeTask(-25, mode)
                result = self.run_fixture(fake)
                self.assertEqual(result["status"], "DOTNET_SIGXFSZ_UNRESOLVED", result["errors"])
                self.assertIn("gdb_unavailable", result["task_result"])
                self.assertTrue(result["cleaned"])
                self.assertFalse(result["cause_confirmed"])

    def test_other_signal_does_not_enable_gdb(self):
        fake = FakeTask(-signal.SIGSEGV)
        result = self.run_fixture(fake)
        self.assertEqual(result["status"], "DOTNET_STARTUP_OTHER_FAILURE", result["errors"])
        self.assertNotIn("gdb", fake.calls)

    def test_effective_isolation_mutations_prevent_start(self):
        mutations = (
            lambda value: value["HostConfig"].update(NetworkMode="host"),
            lambda value: value["HostConfig"].update(Runtime="nvidia"),
            lambda value: value["HostConfig"].update(Privileged=True),
            lambda value: value["HostConfig"].update(ReadonlyRootfs=False),
            lambda value: value["HostConfig"].update(DeviceRequests=[{"Count": -1}]),
            lambda value: value["HostConfig"].update(CapAdd=["SYS_PTRACE"]),
            lambda value: value["HostConfig"].update(SecurityOpt=["seccomp=unconfined"]),
            lambda value: value["HostConfig"].update(Memory=64 * 1024**3),
            lambda value: value["HostConfig"].update(LogConfig={"Type": "json-file"}),
            lambda value: value["Mounts"][0].update(RW=True),
            lambda value: value["Config"]["Cmd"].append("unreviewed"),
            lambda value: value["Config"].update(User="0:0"),
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                result = self.run_fixture(mutate=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
                self.assertNotIn("start", self.docker.calls)

    def test_timeout_and_cleanup_failure_are_honest(self):
        result = self.run_fixture(timeout=True)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertIn("stop", self.docker.calls)
        self.assertTrue(result["cleaned"])
        result = self.run_fixture(cleanup_error=True)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertFalse(result["cleaned"])

    def test_postexit_oom_restart_or_wrong_real_exit_cannot_pass(self):
        for mutation in (
            lambda value: value["State"].update(OOMKilled=True),
            lambda value: value.update(RestartCount=1),
            lambda value: value["State"].update(ExitCode=99),
        ):
            with self.subTest(mutation=mutation):
                result = self.run_fixture(
                    mutate=lambda value, docker: mutation(value) if docker.started else None,
                )
                self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
                self.assertTrue(result["cleaned"])

    def test_cleanup_refuses_changed_owner_and_fixed_task_drift_prevents_start(self):
        result = self.run_fixture(mutate=lambda value, docker: value["Config"]["Labels"].update(
            {helpers.LABEL + ".owner": "other"}) if docker.started else None)
        self.assertFalse(result["cleaned"])
        self.assertNotIn("remove", self.docker.calls)
        changed = False
        def mutate(value, docker):
            nonlocal changed
            if not changed:
                changed = True
                put(docker.attempt / "input/dotnet_startup_diagnostic_task.py", b"drift")
        result = self.run_fixture(mutate=mutate)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertNotIn("start", self.docker.calls)
        self.assertTrue(result["cleaned"])

    def test_helper_hash_drift_and_preparation_helper_are_never_bypassed(self):
        with mock.patch.dict(launcher.HELPER_HASHES, {"isolated_build_task.py": "f" * 64}), \
                mock.patch.object(helpers, "preparation_module", side_effect=AssertionError("source validation")):
            result = self.run_fixture()
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertIsNone(self.docker)
        with mock.patch.object(helpers, "preparation_module", side_effect=AssertionError("source validation")):
            result = self.run_fixture()
        self.assertEqual(result["status"], "DOTNET_STARTUP_NOT_REPRODUCED", result["errors"])

    def test_host_rejects_unconditional_gdb_and_unobserved_runtime_promotion(self):
        for field in ("commands", "selected_runtime"):
            with self.subTest(field=field):
                output = self.root / ("forged-" + field)
                output.mkdir(mode=0o700)
                value, _ = FakeTask().execute(output)
                if field == "commands":
                    value["commands"]["gdb"] = copy.deepcopy(value["commands"]["version"])
                    value["commands"]["gdb"]["argv"] = task.command("gdb")
                    value["commands"]["gdb"]["timeout_seconds"] = task.GDB_SECONDS
                else:
                    value["selected_runtime"] = {"status": "OBSERVED_CORECLR", "identities": []}
                (output / "task-result.json").write_text(json.dumps(value))
                with self.assertRaises(ValueError):
                    launcher.validate_result(output, 0)

    def test_output_drift_and_forged_cause_rejected(self):
        result = self.run_fixture(drift=True)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertIn("log hash", result["errors"][0]["error"])
        output = self.root / "forged"
        output.mkdir(mode=0o700)
        FakeTask().execute(output)
        path = output / "task-result.json"
        value = json.loads(path.read_bytes())
        value["cause_confirmed"] = True
        path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "cause_confirmed"):
            launcher.validate_result(output, 0)

    def test_ancestry_drift_retains_failure_in_original_attempt(self):
        changed = False
        old = self.output.with_name("original-diagnostic-root")
        def mutate(value, docker):
            nonlocal changed
            if changed:
                return
            changed = True
            self.output.rename(old)
            self.output.mkdir(mode=0o700)
        result = self.run_fixture(mutate=mutate)
        self.assertNotIn("start", self.docker.calls)
        self.assertFalse(result["filesystem_ancestry_preserved"])
        self.assertTrue(result["report_persisted"])
        retained = old / Path(result["attempt_dir"]).name / "runner-result.json"
        self.assertEqual(json.loads(retained.read_bytes())["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertEqual(list(self.output.iterdir()), [])

    def test_final_reserve_checked_without_docker(self):
        with mock.patch.object(launcher.shutil, "disk_usage",
                               return_value=SimpleNamespace(free=task.RESERVE - 1)):
            result = self.run_fixture()
        self.assertIsNone(self.docker)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")

    def test_owned_0775_artifacts_parent_bootstraps_private_root_and_attempt(self):
        self.artifacts.chmod(0o775)
        result = self.run_fixture()
        self.assertEqual(result["status"], "DOTNET_STARTUP_NOT_REPRODUCED", result["errors"])
        self.assertEqual(stat.S_IMODE(self.artifacts.stat().st_mode), 0o775)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(Path(result["attempt_dir"]).stat().st_mode), 0o700)
        self.assertTrue(result["filesystem_ancestry_preserved"])
        self.assertTrue(result["report_persisted"])
        self.assertTrue(result["cleaned"])

    def test_bootstrap_rejects_root_replaced_between_stat_and_open(self):
        self.artifacts.chmod(0o775)
        real_open = os.open
        replaced = False
        old = self.artifacts / "original-root"
        def opened(path, flags, *args, **kwargs):
            nonlocal replaced
            if not replaced and path == self.output.name and kwargs.get("dir_fd") is not None \
                    and flags & os.O_DIRECTORY:
                replaced = True
                self.output.rename(old)
                self.output.mkdir(mode=0o700)
            return real_open(path, flags, *args, **kwargs)
        with mock.patch.object(launcher.os, "open", side_effect=opened):
            result = self.run_fixture()
        self.assertTrue(replaced)
        self.assertIsNone(self.docker)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertIn("root replaced during bootstrap", result["errors"][0]["error"])
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertEqual(list(old.iterdir()), [])

    def test_bootstrap_rejects_named_root_replaced_after_fd_open(self):
        self.artifacts.chmod(0o775)
        real_open = os.open
        old = self.artifacts / "opened-original-root"
        replaced = False
        def opened(path, flags, *args, **kwargs):
            nonlocal replaced
            fd = real_open(path, flags, *args, **kwargs)
            if not replaced and path == self.output.name and kwargs.get("dir_fd") is not None \
                    and flags & os.O_DIRECTORY:
                replaced = True
                self.output.rename(old)
                self.output.mkdir(mode=0o700)
            return fd
        with mock.patch.object(launcher.os, "open", side_effect=opened):
            result = self.run_fixture()
        self.assertTrue(replaced)
        self.assertIsNone(self.docker)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertIn("root replaced during bootstrap", result["errors"][0]["error"])
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertEqual(list(old.iterdir()), [])

    def test_bootstrap_creation_stays_in_pinned_parent_after_ancestor_swap(self):
        self.artifacts.chmod(0o775)
        real_mkdir = os.mkdir
        old = self.root / "original-artifacts"
        replaced = False
        def mkdir(path, *args, **kwargs):
            nonlocal replaced
            if not replaced and path == self.output.name and kwargs.get("dir_fd") is not None:
                replaced = True
                self.artifacts.rename(old)
                self.artifacts.mkdir(mode=0o775)
            return real_mkdir(path, *args, **kwargs)
        with mock.patch.object(launcher.os, "mkdir", side_effect=mkdir):
            result = self.run_fixture()
        self.assertTrue(replaced)
        self.assertIsNone(self.docker)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertFalse(result["filesystem_ancestry_preserved"])
        self.assertEqual(list(self.artifacts.iterdir()), [])
        self.assertEqual(list((old / self.output.name).iterdir()), [])

    def test_bootstrap_rejects_changed_ancestor_with_preserved_parent_leaf(self):
        ancestor = self.root / "ancestor"
        parent = ancestor / "artifacts"
        parent.mkdir(parents=True, mode=0o775)
        parent.chmod(0o775)
        root = parent / "carla-dotnet-startup"
        old = self.root / "old-ancestor"
        real_open = os.open
        replaced = False
        original_inode = parent.stat().st_ino
        def opened(path, flags, *args, **kwargs):
            nonlocal replaced
            if not replaced and path == root.name and kwargs.get("dir_fd") is not None:
                replaced = True
                ancestor.rename(old)
                ancestor.mkdir(mode=0o700)
                (old / "artifacts").rename(parent)
            return real_open(path, flags, *args, **kwargs)
        with mock.patch.object(launcher, "OUTPUT_ROOT", root), \
                mock.patch.object(launcher.os, "open", side_effect=opened):
            result = self.run_fixture()
        self.assertTrue(replaced)
        self.assertEqual(parent.stat().st_ino, original_inode)
        self.assertIsNone(self.docker)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertFalse(result["filesystem_ancestry_preserved"])
        self.assertEqual(list(root.iterdir()), [])

    def test_bootstrap_rejects_unsafe_roots_and_symlink_ancestry(self):
        self.artifacts.chmod(0o775)
        for kind in ("group-writable", "file", "symlink"):
            with self.subTest(kind=kind):
                if kind == "group-writable":
                    self.output.mkdir(mode=0o700)
                    self.output.chmod(0o775)
                elif kind == "file":
                    put(self.output, b"fixture")
                else:
                    target = self.root / "other-root"
                    target.mkdir(mode=0o700)
                    self.output.symlink_to(target, target_is_directory=True)
                result = self.run_fixture()
                self.assertIsNone(self.docker)
                self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
                if kind == "group-writable":
                    self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o775)
                    self.output.rmdir()
                else:
                    self.output.unlink()
        old = self.root / "original-artifacts"
        self.artifacts.rename(old)
        self.artifacts.symlink_to(old, target_is_directory=True)
        result = self.run_fixture()
        self.assertIsNone(self.docker)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertEqual(list(old.iterdir()), [])

    def test_bootstrap_requires_owned_root_and_non_world_writable_parent(self):
        self.output.mkdir(mode=0o700)
        real_stat = os.stat
        def metadata(path, *args, **kwargs):
            observed = real_stat(path, *args, **kwargs)
            if path == self.output.name and kwargs.get("dir_fd") is not None:
                return SimpleNamespace(st_mode=observed.st_mode, st_uid=os.geteuid() + 1)
            return observed
        with mock.patch.object(launcher.os, "stat", side_effect=metadata):
            result = self.run_fixture()
        self.assertIsNone(self.docker)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertEqual(list(self.output.iterdir()), [])
        self.artifacts.chmod(0o777)
        result = self.run_fixture()
        self.assertIsNone(self.docker)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertIn("not world writable", result["errors"][0]["error"])

    def test_captured_classification_requires_environment_and_cleanup(self):
        fake = FakeTask(-25)
        output = self.root / "capture"
        output.mkdir(mode=0o700)
        result, _ = fake.execute(output)
        evidence = captured()
        for key in ("environment_matches", "limits_match", "inferior_cleanup_confirmed"):
            value = dict(evidence, **{key: False})
            self.assertEqual(task.classify(result["commands"], value), "DOTNET_SIGXFSZ_UNRESOLVED")

    def test_incomplete_gdb_evidence_stays_unresolved_through_task_and_host(self):
        variants = [
            ("errors", lambda value: value.update(errors=["signal delivery failed"])),
            ("null-signal", lambda value: value.update(inferior_final_signal=None)),
            ("wrong-signal", lambda value: value.update(inferior_final_signal=11)),
            ("float-signal", lambda value: value.update(inferior_final_signal=25.0)),
            ("bool-signal", lambda value: value.update(inferior_final_signal=True)),
            ("forced-kill", lambda value: value.update(inferior_kill_attempted=True)),
            ("unconfirmed", lambda value: value.update(normal_signal_termination_confirmed=False)),
            ("truncated", lambda value: value.update(text_truncated=["info registers"])),
        ]
        variants.extend((f"missing-{key}", lambda value, key=key: value.pop(key)) for key in (
            "errors", "inferior_final_signal", "inferior_kill_attempted",
            "normal_signal_termination_confirmed", "signal_delivery_attempted", "backtrace",
        ))
        for name, mutation in variants:
            with self.subTest(name=name):
                evidence = captured()
                mutation(evidence)
                result = self.run_fixture(FakeTask(-25, evidence=evidence))
                self.assertEqual(result["status"], "DOTNET_SIGXFSZ_UNRESOLVED", result["errors"])
                self.assertEqual(result["task_result"]["task_exit"], 0)
                self.assertFalse(result["task_result"]["gdb_capture_complete"])
                self.assertEqual(result["task_result"]["gdb_capture_errors"], evidence.get("errors"))
                retained = Path(result["attempt_dir"]) / "output/gdb-evidence.json"
                self.assertEqual(json.loads(retained.read_bytes()), evidence)
                self.assertTrue(result["cleaned"])

    def test_host_rejects_capture_promotion_over_retained_gdb_errors(self):
        evidence = captured()
        evidence["errors"] = ["signal delivery failed"]
        fake = FakeTask(-25, evidence=evidence)
        execute_task = fake.execute
        def forged(output):
            value, code = execute_task(output)
            value["status"] = "DOTNET_SIGXFSZ_CAPTURED"
            value["gdb_capture_complete"] = True
            (output / "task-result.json").write_text(json.dumps(value))
            return value, code
        fake.execute = forged
        result = self.run_fixture(fake)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertIn("completeness/errors", result["errors"][0]["error"])
        retained = Path(result["attempt_dir"]) / "output/gdb-evidence.json"
        self.assertEqual(json.loads(retained.read_bytes())["errors"], evidence["errors"])
        self.assertTrue(result["cleaned"])

    def test_sdk_inventory_never_accepts_arbitrary_paths(self):
        for data in (b"8.0.1 [/tmp/sdk]\n", b"../../escape [/usr/share/dotnet/sdk]\n",
                     b"8.0.1 [/usr/share/dotnet/sdk]\n" * 17, b"x" * 16385):
            with self.subTest(data=data[:32]), self.assertRaises(ValueError):
                task.sdk_versions(data)

    def test_output_aggregate_and_special_entry_bounds(self):
        output = self.root / "bounded"
        output.mkdir(mode=0o700)
        put(output / "version.stdout", b"x" * 64)
        with mock.patch.object(task, "MAX_OUTPUT", 32), self.assertRaisesRegex(ValueError, "aggregate"):
            task.output_usage(output)
        (output / "version.stdout").unlink()
        (output / "version.stdout").symlink_to("/dev/null")
        with self.assertRaisesRegex(ValueError, "unsafe"):
            task.output_usage(output)

    def test_capture_timeout_and_stream_bounds_use_only_python_fixture(self):
        for name, program, patcher, error in (
            ("overflow", "import sys; sys.stdout.write('x'*1000)",
             mock.patch.object(task, "MAX_STREAM", 32), "byte bound"),
            ("timeout", "import time; time.sleep(2)",
             mock.patch.object(task, "COMMAND_SECONDS", 0.03), "timeout"),
        ):
            output = self.root / name
            output.mkdir(mode=0o700)
            with mock.patch.object(task, "command", return_value=[sys.executable, "-c", program]), \
                    mock.patch.object(task.shutil, "disk_usage", return_value=SPACE), patcher:
                value = task.run_command("version", output, task.time.monotonic() + 5)
            self.assertIn(error, value["capture_error"])
            self.assertIsNotNone(value["returncode"])
            self.assertLessEqual((output / "version.stdout").stat().st_size, task.MAX_STREAM)

    def test_fixed_file_and_core_caps_are_the_only_task_rlimits(self):
        output = self.root / "limits"
        output.mkdir(mode=0o700)
        with mock.patch.object(task.resource, "setrlimit") as limits, \
                mock.patch.object(task, "identity", side_effect=FileNotFoundError("fixture tool missing")), \
                mock.patch.object(task.shutil, "disk_usage", return_value=SPACE):
            result, code = task.execute_task(output)
        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
        self.assertEqual(limits.call_args_list, [
            mock.call(task.resource.RLIMIT_CORE, (0, 0)),
            mock.call(task.resource.RLIMIT_FSIZE, (8 * 1024**3, 8 * 1024**3)),
        ])

    def simulate_gdb(self, delivery="normal", *, architecture=ARCHITECTURE, system="Linux",
                     machine="aarch64", unsupported_numeric=None, signal_before_return=False,
                     interleaved=False, program=None):
        output = Path(tempfile.mkdtemp(prefix="simulated-gdb-", dir=self.root))
        source = (task.gdb_script() if program is None else program).decode()
        self.assertTrue(source.startswith("python\n") and source.endswith("\nend\n"))
        native = source[len("python\n"):-len("\nend\n")]
        inferior = SimpleNamespace(pid=0, read_memory=lambda address, size: b"doublemapper\0" + b"\0" * 51)
        callbacks, breaks, calls, catch_ids = {}, [], [], {}
        current = 0
        lengths = 2199023255552
        thread, other_thread = (123, 123, 0), (123, 124, 0)
        snapshots = [
            ("memfd_create", thread, {"x0": 4096, "x1": 0}),
            ("memfd_create", thread, {"x0": 7, "x1": 0}),
            ("ftruncate", thread, {"x0": 7, "x1": lengths}),
        ]
        if interleaved:
            snapshots.append(("ftruncate", other_thread, {"x0": 9, "x1": 4096}))
        if not signal_before_return:
            snapshots.append(("ftruncate", thread, {"x0": 2**64 - 27, "x1": lengths}))
            if interleaved:
                snapshots.append(("ftruncate", other_thread, {"x0": 0, "x1": 4096}))
        snapshots.append(("SIGXFSZ", thread, {
            "x0": 999 if signal_before_return else 2**64 - 27, "x1": lengths,
        }))
        def emit():
            syscall = snapshots[current][0]
            if syscall == "SIGXFSZ":
                callbacks["stop"](SimpleNamespace(stop_signal="SIGXFSZ"))
            else:
                number = catch_ids[task.SYSCALL_NUMBERS[syscall]]
                callbacks["stop"](SimpleNamespace(breakpoints=[SimpleNamespace(number=number)]))
        def execute(command, to_string=False):
            nonlocal current
            calls.append(command)
            if command == "show architecture":
                if architecture is None:
                    raise RuntimeError("fixture architecture query unavailable")
                return architecture
            if command.startswith("catch syscall "):
                token = command.removeprefix("catch syscall ")
                if token not in ("279", "46"):
                    raise RuntimeError("Unknown syscall name '%s'." % token)
                number = int(token)
                if number == unsupported_numeric:
                    raise RuntimeError("fixture numeric syscall catch unavailable: " + token)
                point = SimpleNamespace(number=11 + len(breaks) * 7)
                breaks.append(point)
                catch_ids[number] = point.number
            elif command == "catch signal SIGXFSZ":
                breaks.append(SimpleNamespace(number=11 + len(breaks) * 7))
            elif command == "run":
                inferior.pid = 123
                emit()
            elif command == "continue":
                current += 1
                emit()
            elif command == "signal SIGXFSZ":
                self.assertEqual(snapshots[current][0], "SIGXFSZ")
                if delivery == "error":
                    raise RuntimeError("fixture signal delivery failed")
                if delivery != "stays-alive":
                    inferior.pid = 0
                    callbacks["exited"](SimpleNamespace())
            elif command == "kill":
                self.assertNotEqual(delivery, "normal")
                self.assertEqual(inferior.pid, 123)
                inferior.pid = 0
            return "fixed fixture " + command
        def evaluate(expression):
            if expression == "$_exitsignal":
                if delivery in ("missing-signal", "stays-alive"):
                    raise ValueError("fixture final signal unavailable")
                return 11 if delivery == "wrong-signal" else 25
            return snapshots[current][2].get(expression[1:], 1234)
        gdb = SimpleNamespace(
            events=SimpleNamespace(
                stop=SimpleNamespace(connect=lambda callback: callbacks.update(stop=callback)),
                exited=SimpleNamespace(connect=lambda callback: callbacks.update(exited=callback))),
            execute=execute, parse_and_eval=evaluate, breakpoints=lambda: breaks,
            selected_inferior=lambda: inferior,
            selected_thread=lambda: SimpleNamespace(ptid=snapshots[current][1]),
        )
        runtime = "/usr/share/dotnet/shared/Microsoft.NETCore.App/8.0.21/libcoreclr.so"
        image = b"runtime-fixture"
        environment = b"\0".join(f"{key}={value}".encode() for key, value in task.build_environment().items()) + b"\0"
        proc = {
            "/proc/123/status": b"PPid:\t900\nUid:\t1000\t1000\t1000\t1000\n",
            "/proc/123/cmdline": b"/usr/share/dotnet/dotnet\0--version\0",
            "/proc/123/environ": environment,
            "/proc/123/limits": b"Max file size 8589934592 8589934592 bytes\nMax core file size 0 0 bytes\n",
            "/proc/123/maps": f"1000-2000 r-xp 00000000 00:01 42 {runtime}\n".encode(),
            "/proc/123/fdinfo/7": b"pos:\t0\nflags:\t0100002\nmnt_id:\t1\nino:\t42\n",
            "/proc/123/fdinfo/9": b"pos:\t0\nflags:\t0100002\nmnt_id:\t1\nino:\t43\n",
        }
        handles = {}
        real_open, real_read, real_close, real_stat = os.open, os.read, os.close, os.fstat
        def opened(path, flags, mode=0o777, *, dir_fd=None):
            if path == "/output":
                return real_open(output, flags)
            if path in proc or path == runtime:
                number = 10000 + len(handles)
                handles[number] = io.BytesIO(image if path == runtime else proc[path])
                return number
            if str(path).startswith("/proc/"):
                self.fail("unexpected inferior proc access: " + str(path))
            return real_open(path, flags, mode, dir_fd=dir_fd)
        metadata = SimpleNamespace(
            st_dev=1, st_ino=42, st_mode=0o100444, st_size=len(image),
            st_mtime_ns=1, st_ctime_ns=1, st_uid=1000, st_gid=1000,
        )
        def closed(number):
            if number in handles:
                del handles[number]
            else:
                real_close(number)
        fake_os = SimpleNamespace(**vars(os))
        fake_os.open, fake_os.close = opened, closed
        fake_os.read = lambda number, size: handles[number].read(size) if number in handles else real_read(number, size)
        fake_os.fstat = lambda number: metadata if number in handles else real_stat(number)
        fake_os.stat = lambda path: metadata if path in ("/proc/123/fd/7", "/proc/123/fd/9") \
            else self.fail("unexpected stat target")
        fake_os.readlink = lambda path: "/memfd:doublemapper (deleted)" \
            if path in ("/proc/123/fd/7", "/proc/123/fd/9") else self.fail("unexpected readlink target")
        fake_os.path = SimpleNamespace(realpath=lambda path: path)
        fake_os.getpid = lambda: 900
        fake_os.uname = lambda: SimpleNamespace(sysname=system, machine=machine)
        with mock.patch.dict(sys.modules, {"gdb": gdb, "os": fake_os}):
            exec(compile(native, "fixed-gdb-fixture", "exec"), {})
        evidence = json.loads((output / "gdb-evidence.json").read_bytes())
        self.assertEqual(handles, {})
        self.assertFalse(evidence["cause_confirmed"])
        if "run" not in calls:
            self.assertEqual(inferior.pid, 0)
            self.assertEqual(evidence["syscalls"], [])
            self.assertFalse(evidence["inferior_kill_attempted"])
            return evidence, calls
        entry = next(row for row in evidence["syscalls"]
                     if row["syscall"] == "ftruncate" and row["phase"] == "ENTRY")
        self.assertEqual(entry["fd"], 7)
        self.assertEqual(entry["requested_length"], lengths)
        self.assertEqual(entry["descriptor_at_entry"]["link_text"], "/memfd:doublemapper (deleted)")
        if signal_before_return:
            self.assertFalse(any(row["syscall"] == "ftruncate" and row["phase"] == "RETURN"
                                 for row in evidence["syscalls"]))
            self.assertEqual(evidence["registers"]["x0"], 999)
            self.assertIn(entry, evidence["pending_syscalls"])
        else:
            returned = next(row for row in evidence["syscalls"]
                            if row["syscall"] == "ftruncate" and row["phase"] == "RETURN")
            self.assertEqual(returned["signed_return"], -27)
            self.assertEqual(returned["fd"], entry["fd"])
            self.assertEqual(returned["requested_length"], entry["requested_length"])
            self.assertEqual(returned["entry_sequence"], entry["sequence"])
            self.assertEqual(evidence["registers"]["x0"], 2**64 - 27)
            self.assertEqual(evidence["pending_syscalls"], [])
        self.assertTrue(evidence["inferior_cleanup_confirmed"])
        self.assertTrue(evidence["environment_matches"])
        self.assertTrue(evidence["limits_match"])
        self.assertEqual(evidence["loaded_runtime"][0]["sha256"], hashlib.sha256(image).hexdigest())
        return evidence, calls

    def test_fixed_gdb_python_saves_entry_fd_before_return_and_passes_signal(self):
        evidence, calls = self.simulate_gdb()
        self.assertEqual([call for call in calls if call.startswith("catch syscall ")],
                         ["catch syscall 279", "catch syscall 46"])
        self.assertLess(calls.index("show architecture"), calls.index("catch syscall 279"))
        self.assertLess(calls.index("catch syscall 46"), calls.index("run"))
        self.assertEqual(evidence["syscall_numbers"], {"memfd_create": 279, "ftruncate": 46})
        self.assertEqual(evidence["syscall_catchpoints"], [
            {"catchpoint": 11, "syscall": "memfd_create", "syscall_number": 279},
            {"catchpoint": 18, "syscall": "ftruncate", "syscall_number": 46},
        ])
        self.assertEqual(evidence["inferior_final_signal"], 25)
        self.assertEqual(evidence["errors"], [])
        self.assertFalse(evidence["inferior_kill_attempted"])
        self.assertTrue(evidence["normal_signal_termination_confirmed"])
        self.assertTrue(task.capture_available(evidence))
        self.assertEqual(calls[-1], "signal SIGXFSZ")
        result = self.run_fixture(FakeTask(-25, evidence=evidence))
        self.assertEqual(result["status"], "DOTNET_SIGXFSZ_CAPTURED", result["errors"])
        observed = result["task_result"]
        self.assertEqual(observed["gdb_architecture_context"], evidence["architecture_context"])
        self.assertEqual(observed["gdb_syscall_numbers"], evidence["syscall_numbers"])
        self.assertEqual(observed["selected_runtime"]["identities"][0]["runtime_version"], "8.0.21")
        self.assertFalse(result["cause_confirmed"])

    def test_numeric_catches_reject_name_based_regression_before_inferior_launch(self):
        program = task.gdb_script()
        needle = b'gdb.execute("catch syscall " + str(number))'
        self.assertEqual(program.count(needle), 1)
        old_names = program.replace(needle, b'gdb.execute("catch syscall " + syscall)')
        evidence, calls = self.simulate_gdb(program=old_names)
        self.assertEqual(evidence["status"], "GDB_UNAVAILABLE")
        self.assertEqual(evidence["errors"], ["Unknown syscall name 'memfd_create'."])
        self.assertNotIn("run", calls)
        self.assertFalse(task.capture_available(evidence))
        result = self.run_fixture(FakeTask(-25, evidence=evidence))
        self.assertEqual(result["status"], "DOTNET_SIGXFSZ_UNRESOLVED", result["errors"])
        self.assertEqual(result["task_result"]["selected_runtime"], {"status": "UNKNOWN"})

    def test_explicit_aarch64_architecture_is_recorded_without_forcing_a_target(self):
        architecture = 'The target architecture is set to "aarch64".\n'
        evidence, calls = self.simulate_gdb(architecture=architecture)
        self.assertTrue(task.capture_available(evidence))
        self.assertEqual(evidence["architecture_context"]["gdb_show_architecture"], architecture)
        self.assertFalse(any(call.startswith("set architecture") for call in calls))
        result = self.run_fixture(FakeTask(-25, evidence=evidence))
        self.assertEqual(result["status"], "DOTNET_SIGXFSZ_CAPTURED", result["errors"])

    def test_unconfirmed_architecture_never_creates_catches_or_launches_inferior(self):
        variants = (
            {"architecture": 'The target architecture is set to "auto" (currently "i386:x86-64").\n'},
            {"architecture": "aarch64"},
            {"architecture": ARCHITECTURE + "unexpected architecture text"},
            {"architecture": "x" * 513},
            {"architecture": None},
            {"system": "Darwin"},
            {"machine": "x86_64"},
        )
        for parameters in variants:
            with self.subTest(parameters=parameters):
                evidence, calls = self.simulate_gdb(**parameters)
                self.assertEqual(evidence["status"], "GDB_UNAVAILABLE")
                self.assertTrue(evidence["errors"])
                self.assertFalse(evidence["architecture_context"]["linux_aarch64_confirmed"])
                self.assertFalse(any(call.startswith("catch ") for call in calls))
                self.assertNotIn("run", calls)
                self.assertFalse(task.capture_available(evidence))
                result = self.run_fixture(FakeTask(-25, evidence=evidence))
                self.assertEqual(result["status"], "DOTNET_SIGXFSZ_UNRESOLVED", result["errors"])
                self.assertEqual(result["task_result"]["gdb_capture_errors"], evidence["errors"])
                self.assertEqual(result["task_result"]["selected_runtime"], {"status": "UNKNOWN"})
                self.assertTrue(result["cleaned"])

    def test_unsupported_numeric_catch_retains_partial_setup_without_running(self):
        evidence, calls = self.simulate_gdb(unsupported_numeric=46)
        self.assertEqual(evidence["status"], "GDB_UNAVAILABLE")
        self.assertEqual(evidence["errors"], ["fixture numeric syscall catch unavailable: 46"])
        self.assertEqual(evidence["syscall_catchpoints"], [
            {"catchpoint": 11, "syscall": "memfd_create", "syscall_number": 279},
        ])
        self.assertNotIn("run", calls)
        self.assertFalse(task.capture_available(evidence))
        result = self.run_fixture(FakeTask(-25, evidence=evidence))
        self.assertEqual(result["status"], "DOTNET_SIGXFSZ_UNRESOLVED", result["errors"])
        self.assertEqual(result["task_result"]["selected_runtime"], {"status": "UNKNOWN"})
        self.assertTrue(result["cleaned"])

    def test_signal_before_matching_return_preserves_entry_without_inventing_return(self):
        evidence, calls = self.simulate_gdb(signal_before_return=True)
        self.assertEqual(len(evidence["pending_syscalls"]), 1)
        pending = evidence["pending_syscalls"][0]
        self.assertEqual(pending["phase"], "ENTRY")
        self.assertEqual(pending["fd"], 7)
        self.assertEqual(pending["requested_length"], 2199023255552)
        self.assertEqual(pending["thread_ptid"], [123, 123, 0])
        self.assertFalse({"signed_return", "raw_return", "entry_sequence"}.intersection(pending))
        self.assertTrue(task.capture_available(evidence))
        self.assertEqual(calls[-1], "signal SIGXFSZ")
        result = self.run_fixture(FakeTask(-25, evidence=evidence))
        self.assertEqual(result["status"], "DOTNET_SIGXFSZ_CAPTURED", result["errors"])
        retained = Path(result["attempt_dir"]) / "output/gdb-evidence.json"
        self.assertEqual(json.loads(retained.read_bytes())["pending_syscalls"], [pending])
        self.assertEqual(result["cause_status"], "UNRESOLVED")
        self.assertFalse(result["cause_confirmed"])

    def test_interleaved_thread_stops_pair_with_their_own_entry_arguments(self):
        evidence, _ = self.simulate_gdb(interleaved=True)
        records = [row for row in evidence["syscalls"] if row["syscall"] == "ftruncate"]
        self.assertEqual([row["phase"] for row in records], ["ENTRY", "ENTRY", "RETURN", "RETURN"])
        for entry, returned in zip(records[:2], records[2:]):
            self.assertEqual(returned["thread_ptid"], entry["thread_ptid"])
            self.assertEqual(returned["fd"], entry["fd"])
            self.assertEqual(returned["requested_length"], entry["requested_length"])
            self.assertEqual(returned["entry_sequence"], entry["sequence"])
        self.assertEqual([row["fd"] for row in records], [7, 9, 7, 9])
        self.assertTrue(task.capture_available(evidence))
        result = self.run_fixture(FakeTask(-25, evidence=evidence))
        self.assertEqual(result["status"], "DOTNET_SIGXFSZ_CAPTURED", result["errors"])

    def test_invalid_syscall_context_stays_unresolved_through_task_and_host(self):
        variants = [
            ("float-number", lambda value: value["syscall_numbers"].update(ftruncate=46.0)),
            ("wrong-number", lambda value: value["syscall_numbers"].update(ftruncate=47)),
            ("bool-catchpoint", lambda value: value["syscall_catchpoints"][0].update(catchpoint=True)),
            ("unhashable-name", lambda value: value["syscall_catchpoints"][0].update(syscall=[])),
            ("wrong-catch-number", lambda value: value["syscall_catchpoints"][0].update(syscall_number=46)),
            ("duplicate-catchpoint", lambda value: value["syscall_catchpoints"][1].update(catchpoint=1)),
            ("wrong-record-number", lambda value: value["syscalls"][0].update(syscall_number=279)),
            ("missing-phase-basis", lambda value: value["syscalls"][0].pop("phase_basis")),
            ("missing-thread", lambda value: value["syscalls"][0].pop("thread_ptid")),
            ("invented-pending-return", lambda value: value["pending_syscalls"][0].update(phase="RETURN")),
            ("invented-entry-result", lambda value: value["syscalls"][0].update(signed_return=-27)),
        ]
        variants.extend((f"missing-{key}", lambda value, key=key: value.pop(key)) for key in (
            "architecture_context", "syscall_numbers", "syscall_catchpoints", "pending_syscalls",
        ))
        for name, mutation in variants:
            with self.subTest(name=name):
                evidence = captured()
                mutation(evidence)
                self.assertFalse(task.capture_available(evidence))
                result = self.run_fixture(FakeTask(-25, evidence=evidence))
                self.assertEqual(result["status"], "DOTNET_SIGXFSZ_UNRESOLVED", result["errors"])
                self.assertFalse(result["task_result"]["gdb_capture_complete"])
                retained = Path(result["attempt_dir"]) / "output/gdb-evidence.json"
                self.assertEqual(json.loads(retained.read_bytes()), evidence)
                self.assertTrue(result["cleaned"])

    def test_host_rejects_architecture_or_number_summary_drift_from_retained_trace(self):
        context = captured()["architecture_context"]
        variants = (
            ("gdb_architecture_context", {}),
            ("gdb_architecture_context", dict(context, linux_aarch64_confirmed=1)),
            ("gdb_syscall_numbers", {}),
            ("gdb_syscall_numbers", {"memfd_create": 279, "ftruncate": 46.0}),
        )
        for key, replacement in variants:
            with self.subTest(key=key, replacement=replacement):
                fake = FakeTask(-25)
                execute_task = fake.execute
                def forged(output):
                    value, code = execute_task(output)
                    value[key] = replacement
                    (output / "task-result.json").write_text(json.dumps(value))
                    return value, code
                fake.execute = forged
                result = self.run_fixture(fake)
                self.assertEqual(result["status"], "DOTNET_DIAGNOSTIC_FAILED")
                self.assertIn("architecture/syscall context", result["errors"][0]["error"])
                self.assertTrue(result["cleaned"])

    def test_generated_gdb_partial_delivery_is_retained_unresolved_through_host(self):
        for delivery in ("error", "missing-signal", "wrong-signal", "stays-alive"):
            with self.subTest(delivery=delivery):
                evidence, calls = self.simulate_gdb(delivery)
                self.assertTrue(evidence["errors"])
                self.assertEqual(evidence["status"], "SIGXFSZ_PARTIAL")
                self.assertFalse(evidence["normal_signal_termination_confirmed"])
                self.assertFalse(task.capture_available(evidence))
                if delivery in ("error", "stays-alive"):
                    self.assertTrue(evidence["inferior_kill_attempted"])
                    self.assertEqual(calls[-1], "kill")
                result = self.run_fixture(FakeTask(-25, evidence=evidence))
                self.assertEqual(result["status"], "DOTNET_SIGXFSZ_UNRESOLVED", result["errors"])
                self.assertEqual(result["task_result"]["gdb_capture_errors"], evidence["errors"])
                self.assertFalse(result["task_result"]["gdb_capture_complete"])
                self.assertTrue(result["cleaned"])


if __name__ == "__main__":
    unittest.main()
