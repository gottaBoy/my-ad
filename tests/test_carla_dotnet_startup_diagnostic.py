"""Small fixture execution only: no Docker daemon, .NET, GDB or source trees."""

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
    def __init__(self, version=0, gdb="captured", evidence=None):
        self.version, self.gdb, self.calls = version, gdb, []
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
                mock.patch.object(task.resource, "setrlimit"):
            return task.execute_task(output)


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
        return self.identifier

    def inspect(self, identifier):
        binds = launcher.mount_table(self.attempt, self.attempt)
        value = {
            "Id": self.identifier, "Name": "/" + self.name, "Image": helpers.IMAGE_ID,
            "Path": "/usr/bin/env", "Args": launcher.planned_command()[1:], "RestartCount": 0,
            "Config": {
                "Image": helpers.IMAGE_ID, "Labels": helpers.labels(self.name),
                "Env": ["PATH=/usr/bin"], "User": "1000:1000", "WorkingDir": "/output",
                "Entrypoint": ["/usr/bin/env"], "Cmd": launcher.planned_command()[1:],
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
                            {"Name": "fsize", "Soft": task.FILE_LIMIT, "Hard": task.FILE_LIMIT}],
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

    def start_attached(self, identifier, stdout, stderr):
        self.calls.append("start")
        self.started = True
        if self.timeout:
            self.running = True
            raise subprocess.TimeoutExpired("fake diagnostic", task.MAX_SECONDS)
        _, self.exit = self.fake.execute(self.attempt / "output")
        if self.drift:
            put(self.attempt / "output/version.stdout", b"drift")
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
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.docker = None

    def run_fixture(self, fake=None, **kwargs):
        fake = fake or FakeTask()
        def factory(attempt, artifacts):
            self.docker = FakeDocker(attempt, artifacts, fake, **kwargs)
            return self.docker
        return launcher.execute(factory)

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
