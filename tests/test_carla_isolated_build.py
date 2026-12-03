"""No Docker daemon, source-tree copy, compiler, or runtime is used here."""

import copy
from contextlib import contextmanager
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "run_isolated_baseline", ROOT / "scripts/carla/run_isolated_baseline.py"
)
launcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launcher)
task = launcher.task
REAL_PREPARATION_MODULE = launcher.preparation_module
FIXED_COMMAND = task.fixed_command()
FIXED_TOOL_PATHS = task.tool_paths(task.ROOTS)
FIXED_UE_ROOT = task.ROOTS["ue"]
FREE_SPACE = SimpleNamespace(free=1024 * task.GIB)


def put(path, data=b"fixture"):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_bytes(data)


def elf(payload=b"old"):
    header = bytearray(64)
    header[:6] = b"\x7fELF\x02\x01"
    header[16:18] = (2).to_bytes(2, "little")
    header[18:20] = (183).to_bytes(2, "little")
    return bytes(header) + payload


def target_receipt():
    return {
        "TargetName": "CarlaUnreal", "Platform": "LinuxArm64",
        "Configuration": "Development", "TargetType": "Game", "Architecture": "arm64",
        "Launch": "$(ProjectDir)/Binaries/LinuxArm64/CarlaUnreal",
        "BuildProducts": [{"Path": "$(ProjectDir)/Binaries/LinuxArm64/CarlaUnreal",
                           "Type": "Executable"}],
    }


def fake_tools():
    result = {}
    for name, path in FIXED_TOOL_PATHS.items():
        relative = path.relative_to(FIXED_UE_ROOT).as_posix() \
            if path.is_relative_to(FIXED_UE_ROOT) else None
        target = task.IMAGE_TOOL_LINKS.get(relative)
        result[name] = {
            "path": str(path), "resolved_path": target or str(path),
            "bytes": 7, "sha256": hashlib.sha256(b"fixture").hexdigest(),
        }
        if target is not None:
            result[name]["link_target"] = target
    return result


@contextmanager
def simulated_image_tools(roots, resolved_targets=None):
    def resolve(path, strict=True):
        relative = path.relative_to(roots["ue"]).as_posix() \
            if path.is_relative_to(roots["ue"]) else None
        if relative in (resolved_targets or {}):
            return Path(resolved_targets[relative])
        return Path(os.readlink(path)) if relative is not None and path.is_symlink() else path
    with mock.patch.object(Path, "exists", return_value=True), \
            mock.patch.object(Path, "resolve", resolve), \
            mock.patch.object(task, "file_identity", return_value={
                "bytes": 7, "sha256": "a" * 64,
            }) as hashed, mock.patch.object(task.os, "access", return_value=True) as executable:
        yield hashed, executable


class Fixture:
    def __init__(self, base):
        self.base = base
        self.run = base / "baseline-fixture"
        self.run.mkdir(mode=0o700)
        (self.run / "output").mkdir(mode=0o700)
        self.roots = {key: Path(value) for key, value in launcher.value_roots(self.run).items()}
        for root in self.roots.values():
            root.mkdir(parents=True, mode=0o700)
        put(self.roots["carla"] / task.BINARY, elf())
        put(self.roots["carla"] / task.RECEIPT, json.dumps(target_receipt()).encode())
        put(self.roots["carla"] / task.PROJECT / "CarlaUnreal.uproject", b"{}")
        put(self.roots["carla"] / task.TARGET_INTERMEDIATE / "arm64/CarlaUnreal/Development/Old.o")
        put(self.roots["carla"] / task.TARGET_INTERMEDIATE / "arm64/CarlaUnreal/Development/Link.rsp")
        put(self.roots["ue"] / task.UBT)
        put(self.roots["ue"] / task.SDK_BIN / "clang")
        put(self.roots["ue"] / task.SDK_BIN / "clang++")
        for relative, target in task.IMAGE_TOOL_LINKS.items():
            link = self.roots["ue"] / relative
            link.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            link.symlink_to(target)
        put(self.roots["ue"] / "Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.runtimeconfig.json")
        put(self.roots["ue"] / "Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.deps.json")
        for name in task.DEFINITIONS:
            target = self.roots["cmake_cache"] / "Unreal" / f"{name}.def"
            put(target)
            link = self.roots["carla"] / task.PROJECT / "Plugins/Carla" / f"{name}.def"
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(os.path.relpath(target, link.parent))
        for name in task.CACHE_LIBRARIES:
            put(self.roots["cmake_cache"] / name)
        manifest = []
        for root, directory in self.roots.items():
            pending = [directory]
            while pending:
                current = pending.pop()
                with os.scandir(current) as iterator:
                    entries = sorted(iterator, key=lambda item: item.name)
                for entry in entries:
                    path = current / entry.name
                    metadata = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(metadata.st_mode):
                        pending.append(path)
                        continue
                    row = {"root": root, "path": path.relative_to(directory).as_posix()}
                    if stat.S_ISLNK(metadata.st_mode):
                        scope = "image" if root == "ue" and row["path"] in task.IMAGE_TOOL_LINKS \
                            else "snapshot"
                        row.update(type="symlink", target=os.readlink(path), target_scope=scope)
                    else:
                        row.update(type="file", **task.file_identity(path))
                    manifest.append(row)
        put(self.run / "snapshot-manifest.jsonl", b"".join(
            (json.dumps(row) + "\n").encode() for row in manifest
        ))
        identities = {}
        for root in self.roots:
            patch = f"source-identity/{root}-tracked.patch"
            bounded = f"source-identity/{root}-bounded.jsonl"
            put(self.run / patch, b"")
            put(self.run / bounded, b"{}\n")
            identities[root] = {
                "head": None if root == "cmake_cache" else "a" * 40,
                "tracked_patch": {"path": patch, **task.file_identity(self.run / patch)},
                "bounded_identity": {"path": bounded, "entries": 1,
                                     **task.file_identity(self.run / bounded)},
            }
        self.receipt = {
            "schema_version": 1, "status": "ISOLATED_BASELINE_PREPARED",
            "run_dir": str(self.run),
            "source_roots": {key: str(value) for key, value in launcher.SOURCE_ROOTS.items()},
            "snapshot_roots": {key: str(value) for key, value in self.roots.items()},
            "image_id": launcher.IMAGE_ID, "scope": task.SCOPE.copy(),
            "snapshot_manifest": {
                "path": "snapshot-manifest.jsonl", "entries": len(manifest),
                **task.file_identity(self.run / "snapshot-manifest.jsonl"),
            },
            "source_identity": identities,
            "cache_policy": {"unknowns": ["cached objects/archives unproved"]},
            "limits": {"build_growth_bytes": 64 * task.GIB},
            "selection": {"omitted": ["DerivedDataCache"]},
            "verification": {"full_snapshot": True}, "errors": [],
        }
        put(self.run / "preparation.json", json.dumps(self.receipt).encode())
        self.prep = SimpleNamespace(
            validate_prepared_snapshot=mock.Mock(side_effect=lambda path: copy.deepcopy(self.receipt)),
            validate_original_sources=mock.Mock(side_effect=lambda path: copy.deepcopy(self.receipt)),
        )

    def build(self, output, mode):
        logs = b"Target is up to date\n"
        if mode in ("compile", "relink", "compile-signal"):
            put(self.roots["carla"] / task.BINARY, elf(b"new"))
            updated = target_receipt()
            updated["Version"] = {"BuildId": "still-not-proof"}
            put(self.roots["carla"] / task.RECEIPT, json.dumps(updated).encode())
            logs = b"[1/2] Compile Module.Fixture.cpp\n" if mode != "relink" else b""
            logs += b"[2/2] Link (lld) CarlaUnreal\n"
            if mode != "relink":
                put(self.roots["carla"] / task.TARGET_INTERMEDIATE / "new.o", b"new object")
        if mode == "signal":
            logs = b""
        put(output / "ubt.stdout", logs)
        put(output / "ubt.stderr", b"")
        put(output / "ubt.log", logs)
        return -25 if mode in ("signal", "compile-signal") else 42 if mode == "failure" else 0

    def task_run(self, output, mode):
        with mock.patch.object(task, "ROOTS", self.roots), \
                mock.patch.object(task, "fixed_command", return_value=FIXED_COMMAND), \
                mock.patch.object(task, "tool_identities", return_value=fake_tools()), \
                mock.patch.object(task, "image_link_input_identities", return_value={
                    name: {"resolved_path": name, "bytes": 7, "sha256": "a" * 64}
                    for name in task.IMAGE_LINK_INPUTS
                }), \
                mock.patch.object(task, "run_build", side_effect=lambda out: self.build(out, mode)), \
                mock.patch.object(task.resource, "setrlimit"), \
                mock.patch.object(task.shutil, "disk_usage", return_value=FREE_SPACE):
            return task.execute_task(output)


class FakeDocker:
    def __init__(self, fixture, attempt, mode="compile", mutate=None, timeout=False,
                 cleanup_failure=False, result_mutation=None, original_drift=False):
        self.fixture, self.attempt, self.mode = fixture, attempt, mode
        self.mutate, self.timeout = mutate, timeout
        self.cleanup_failure, self.result_mutation = cleanup_failure, result_mutation
        self.original_drift = original_drift
        self.identifier = "b" * 64
        self.name = ""
        self.started = self.running = self.removed = False
        self.exit = 0
        self.calls = []

    def image_inspect(self):
        self.calls.append("image")
        return {
            "Id": launcher.IMAGE_ID, "Os": "linux", "Architecture": "arm64",
            "Config": {"Env": ["PATH=/usr/bin"], "WorkingDir": "/workspace", "Cmd": ["bash"]},
            "RootFS": {"Type": "layers", "Layers": ["sha256:" + "a" * 64]},
        }

    def create(self, arguments):
        self.calls.append("create")
        self.arguments = arguments
        self.name = arguments[arguments.index("--name") + 1]
        return self.identifier

    def inspect(self, identifier):
        self.calls.append("inspect")
        binds = launcher.mount_table(self.fixture.run, self.attempt)
        host = {
            "Runtime": "runc", "NetworkMode": "none", "IpcMode": "none", "PidMode": "",
            "UTSMode": "", "UsernsMode": "", "CgroupnsMode": "private",
            "Privileged": False, "ReadonlyRootfs": True, "AutoRemove": False,
            "PidsLimit": 512, "Memory": launcher.MEMORY, "MemorySwap": launcher.MEMORY,
            "NanoCpus": 2_000_000_000, "PublishAllPorts": False,
            "RestartPolicy": {"Name": "no", "MaximumRetryCount": 0},
            "LogConfig": {"Type": "none", "Config": {}}, "Tmpfs": launcher.TMPFS.copy(),
            "CapAdd": [], "CapDrop": ["ALL"], "SecurityOpt": ["no-new-privileges=true"],
            "Ulimits": [{"Name": "core", "Soft": 0, "Hard": 0},
                        {"Name": "fsize", "Soft": task.MAX_FILE, "Hard": task.MAX_FILE}],
            "Mounts": [{"Type": "bind", "Source": str(source), "Target": destination,
                        "ReadOnly": readonly, "BindOptions": {"Propagation": "rprivate"}}
                       for destination, (source, readonly) in binds.items()],
        }
        config = {
            "Image": launcher.IMAGE_ID, "Labels": launcher.labels(self.name),
            "Env": ["PATH=/usr/bin"], "User": "1000:1000", "WorkingDir": "/output",
            "Entrypoint": ["/usr/bin/env"], "Cmd": launcher.planned_command()[1:],
            "Volumes": None, "Healthcheck": {"Test": ["NONE"]},
        }
        state = {
            "Status": "running" if self.running else "exited" if self.started else "created",
            "Running": self.running, "Paused": False, "Restarting": False, "Dead": False,
            "Pid": 5 if self.running else 0, "OOMKilled": False, "Error": "",
            "ExitCode": self.exit,
            "StartedAt": "2026-12-03T01:00:00Z" if self.started else launcher.ZERO_TIME,
            "FinishedAt": "2026-12-03T01:01:00Z" if self.started else launcher.ZERO_TIME,
        }
        value = {
            "Id": self.identifier, "Name": "/" + self.name, "Image": launcher.IMAGE_ID,
            "Config": config, "HostConfig": host, "State": state, "RestartCount": 0,
            "Path": "/usr/bin/env", "Args": launcher.planned_command()[1:],
            "Mounts": [{"Type": "bind", "Source": str(source), "Destination": destination,
                        "RW": not readonly, "Propagation": "rprivate"}
                       for destination, (source, readonly) in binds.items()],
        }
        if self.mutate:
            self.mutate(value, self)
        return value

    def start_attached(self, identifier, stdout, stderr):
        self.calls.append("start")
        self.started = True
        if self.timeout:
            self.running = True
            raise subprocess.TimeoutExpired("fake attached build", task.MAX_SECONDS)
        result, self.exit = self.fixture.task_run(self.attempt / "output", self.mode)
        if self.result_mutation:
            self.result_mutation(result, self)
            (self.attempt / "output/task-result.json").write_text(json.dumps(result))
        if self.original_drift:
            self.fixture.prep.validate_original_sources.side_effect = ValueError("original source drift")
        return self.exit

    def stop(self, identifier):
        self.calls.append("stop")
        self.running = False

    def kill(self, identifier):
        self.calls.append("kill")
        self.running = False

    def remove(self, identifier):
        self.calls.append("remove")
        if self.cleanup_failure:
            raise ValueError("fake cleanup failure")
        self.removed = True
        return identifier


class IsolatedBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.fixture = Fixture(self.base)
        self.patchers = (
            mock.patch.object(launcher, "OUTPUT_ROOT", self.base),
            mock.patch.object(launcher, "preparation_module", return_value=self.fixture.prep),
            mock.patch.object(launcher.shutil, "disk_usage", return_value=FREE_SPACE),
        )
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        self.docker = None

    def run_fixture(self, **kwargs):
        def factory(attempt, artifacts):
            self.docker = FakeDocker(self.fixture, attempt, **kwargs)
            self.docker.artifacts = artifacts
            return self.docker
        return launcher.execute(self.fixture.run, factory)

    def test_plan_has_no_side_effects_or_preparation_or_docker(self):
        missing = self.base / "baseline-not-created"
        with mock.patch.object(launcher, "DockerCLI", side_effect=AssertionError("Docker called")):
            value = launcher.plan(missing)
        self.assertEqual(value["status"], "PLAN_ONLY")
        self.assertFalse(missing.exists())
        self.fixture.prep.validate_prepared_snapshot.assert_not_called()
        self.assertEqual(set(value["scope"].values()), {False})

    def test_cli_is_frozen_and_abbreviations_rejected(self):
        for option in ("--image", "--command", "--source-root", "--jobs", "--exec"):
            with self.subTest(option=option), self.assertRaises(SystemExit), \
                    mock.patch("sys.stderr", new=io.StringIO()):
                launcher.main(["--preparation-dir", str(self.fixture.run), option, "anything"])

    def test_strict_paths(self):
        for path in (Path("relative"), self.base / "../baseline-escape",
                     self.base / "arbitrary", Path("/tmp/baseline-unrelated")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                launcher.plan(path)
        link = self.base / "baseline-symlink"
        link.symlink_to(self.fixture.run, target_is_directory=True)
        with self.assertRaises(OSError):
            launcher.require_run_path(link)

    def test_receipt_identity_and_schema_mutations_rejected(self):
        for key, value in (
            ("status", "PASS"), ("schema_version", True), ("image_id", "sha256:" + "c" * 64),
            ("run_dir", "/tmp/elsewhere"), ("source_roots", {}), ("snapshot_roots", {}),
            ("scope", dict(task.SCOPE, gpu_runtime_tested=True)),
            ("limits", {"build_growth_bytes": 0}), ("source_identity", {}),
            ("source_to_binary", "FULL"), ("errors", [{"error": "failed"}]),
        ):
            with self.subTest(key=key):
                receipt = dict(self.fixture.receipt, **{key: value})
                with self.assertRaises(ValueError):
                    launcher.validate_receipt(self.fixture.run, receipt)
        receipt = self.fixture.receipt.copy()
        del receipt["verification"]
        with self.assertRaises(ValueError):
            launcher.validate_receipt(self.fixture.run, receipt)

    def test_seals_detect_content_and_identity_receipt_drift(self):
        for relative in ("snapshot-manifest.jsonl", "source-identity/carla-tracked.patch",
                         "preparation.json"):
            with self.subTest(relative=relative):
                path = self.fixture.run / relative
                original = path.read_bytes()
                seals = launcher.seal_preparation(self.fixture.run, self.fixture.receipt)
                path.write_bytes(original + b" ")
                if relative == "preparation.json":
                    self.assertNotEqual(
                        launcher.seal_preparation(self.fixture.run, self.fixture.receipt), seals
                    )
                else:
                    with self.assertRaises(ValueError):
                        launcher.seal_preparation(self.fixture.run, self.fixture.receipt)
                path.write_bytes(original)

    def test_missing_helper_fails_closed_before_docker(self):
        with mock.patch.object(launcher, "HERE", self.base), \
                mock.patch.object(launcher, "preparation_module",
                                  wraps=lambda: launcher.load_module(
                                      self.base / "prepare_isolated_baseline.py", "missing")):
            result = self.run_fixture()
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertIsNone(self.docker)
        self.assertEqual(result["failure_stage"], "preparation")

    def test_compilation_new_output_is_only_partial_and_host_verified(self):
        result = self.run_fixture()
        self.assertEqual(result["status"], "BUILD_OUTPUT_PARTIAL", result.get("errors"))
        self.assertEqual(result["source_to_binary"], "PARTIAL")
        self.assertTrue(result["original_sources_preserved"])
        self.assertTrue(result["cleaned"])
        self.assertEqual(self.fixture.prep.validate_prepared_snapshot.call_count, 2)
        self.assertEqual(result["task_result"]["action_kind"], "COMPILATION")
        self.assertEqual(result["task_result"]["cache_provenance"], "CACHED_UNPROVED")
        self.assertFalse(result["task_result"]["full_action_binding"])
        self.assertEqual(result["task_result"]["errors"], [])
        self.assertEqual(result["errors"], [])
        self.assertTrue((Path(result["attempt_dir"]) / "runner-result.json").is_file())

    def test_noop_and_relink_are_distinct(self):
        noop = self.run_fixture(mode="noop")
        self.assertEqual(noop["status"], "BUILD_NO_NEW_OUTPUT", noop.get("errors"))
        self.assertEqual(noop["task_result"]["ubt_exit"], 0)
        self.assertEqual(noop["container_exit"], 3)
        self.assertEqual(noop["source_to_binary"], "UNKNOWN")
        self.assertEqual(noop["task_result"]["errors"], [])
        relink = self.run_fixture(mode="relink")
        self.assertEqual(relink["status"], "BUILD_OUTPUT_PARTIAL", relink.get("errors"))
        self.assertEqual(relink["task_result"]["action_kind"], "RELINK")
        self.assertEqual(relink["source_to_binary"], "PARTIAL")

    def test_actual_build_failure_and_logs_preserved(self):
        result = self.run_fixture(mode="failure")
        self.assertEqual(result["status"], "BUILD_FAILED", result.get("errors"))
        self.assertEqual(result["task_result"]["ubt_exit"], 42)
        self.assertEqual(result["container_exit"], 42)
        self.assertEqual(result["failure_stage"], "ubt")
        self.assertTrue(result["cleaned"])
        self.assertTrue((Path(result["attempt_dir"]) / "output/ubt.stdout").is_file())

    def assert_process_failure(self, mode, diagnostic, container_exit):
        result = self.run_fixture(mode=mode)
        self.assertEqual(result["status"], "BUILD_FAILED", result.get("errors"))
        self.assertEqual(result["task_result"]["ubt_exit"], diagnostic["raw_returncode"])
        self.assertEqual(result["task_result"]["errors"], [diagnostic])
        self.assertEqual(result["container_exit"], container_exit)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["failure_stage"], "ubt")
        self.assertEqual(result["source_to_binary"], "UNKNOWN")
        self.assertFalse(result["task_result"]["new_binary"])
        self.assertEqual(result["task_result"]["action_kind"], "NO_ACTION")
        self.assertTrue(result["cleaned"])
        attempt = Path(result["attempt_dir"])
        saved_task = json.loads((attempt / "output/task-result.json").read_bytes())
        saved_runner = json.loads((attempt / "runner-result.json").read_bytes())
        self.assertEqual(saved_task["errors"], [diagnostic])
        self.assertEqual(saved_task["task_exit"], container_exit)
        self.assertEqual(saved_runner["task_result"]["errors"], [diagnostic])
        self.assertEqual(saved_runner["task_result"]["ubt_exit"], diagnostic["raw_returncode"])
        self.assertFalse((attempt / "output/stage").exists())
        stdout = io.StringIO()
        with mock.patch.object(launcher, "execute", return_value=result), \
                mock.patch("sys.stdout", stdout):
            self.assertEqual(launcher.main(["--execute", "--preparation-dir", str(self.fixture.run)]), 1)
        self.assertEqual(json.loads(stdout.getvalue())["task_result"]["errors"], [diagnostic])
        return result

    def test_negative_process_exit_records_signal_in_task_runner_and_cli(self):
        self.assert_process_failure("signal", {
            "stage": "ubt", "code": "PROCESS_SIGNAL", "raw_returncode": -25,
            "signal": 25, "signal_name": "SIGXFSZ",
        }, 1)

    def test_positive_process_exit_records_raw_exit_in_task_runner_and_cli(self):
        self.assert_process_failure("failure", {
            "stage": "ubt", "code": "PROCESS_EXIT", "raw_returncode": 42,
        }, 42)

    def test_unknown_process_signal_has_honest_fallback(self):
        self.assertEqual(task.process_errors(-9999), [{
            "stage": "ubt", "code": "PROCESS_SIGNAL", "raw_returncode": -9999,
            "signal": 9999, "signal_name": "UNKNOWN_SIGNAL",
        }])
        self.assertEqual(task.process_errors(0), [])

    def test_process_signal_after_changed_binary_cannot_promote_success_or_stage(self):
        result = self.run_fixture(mode="compile-signal")
        self.assertEqual(result["status"], "BUILD_FAILED", result.get("errors"))
        self.assertEqual(result["task_result"]["ubt_exit"], -25)
        self.assertEqual(result["task_result"]["errors"][0]["code"], "PROCESS_SIGNAL")
        self.assertEqual(result["task_result"]["action_kind"], "COMPILATION")
        self.assertTrue(result["task_result"]["new_binary"])
        self.assertEqual(result["source_to_binary"], "UNKNOWN")
        self.assertFalse((Path(result["attempt_dir"]) / "output/stage").exists())
        self.assertEqual(result["container_exit"], 1)

    def run_inventory_exception(self, mode="signal", result_mutation=None):
        original = task.inventory

        def inventory(roots, destination):
            if destination.name == "artifacts-after.jsonl":
                raise ValueError("fixture post-process inventory failure")
            return original(roots, destination)

        with mock.patch.object(task, "inventory", side_effect=inventory):
            return self.run_fixture(mode=mode, result_mutation=result_mutation)

    def test_process_failure_survives_later_inventory_exception(self):
        for mode, raw in (("signal", -25), ("failure", 42)):
            with self.subTest(mode=mode):
                result = self.run_inventory_exception(mode=mode)
                self.assertEqual(result["status"], "BUILD_TASK_FAILED", result.get("errors"))
                errors = result["task_result"]["errors"]
                self.assertEqual(errors[0], task.process_errors(raw)[0])
                self.assertEqual(errors[1]["stage"], "inventory-after")
                self.assertIn("fixture post-process inventory failure", errors[1]["error"])
                saved = json.loads((Path(result["attempt_dir"]) / "output/task-result.json").read_bytes())
                self.assertEqual(saved["errors"], errors)
                self.assertEqual(saved["ubt_exit"], raw)
                self.assertEqual(result["source_to_binary"], "UNKNOWN")
                self.assertFalse((Path(result["attempt_dir"]) / "output/stage").exists())
                self.assertNotIn("artifacts-after.jsonl", saved.get("inventory", {}))
                self.assertEqual(result["container_exit"], 1)
                self.assertTrue(result["cleaned"])

    def test_early_failure_rejects_forged_missing_duplicate_process_diagnostics(self):
        mutations = (
            lambda value: value["errors"][0].update(raw_returncode=-24),
            lambda value: value["errors"][0].update(signal=24),
            lambda value: value["errors"][0].update(signal_name="SIGXCPU"),
            lambda value: value["errors"][0].update(code="PROCESS_EXIT"),
            lambda value: value["errors"][0].update(stage="inventory-after"),
            lambda value: value["errors"][0].pop("signal_name"),
            lambda value: value["errors"].pop(0),
            lambda value: value["errors"].append(dict(value["errors"][0])),
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                result = self.run_inventory_exception(
                    result_mutation=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("UBT process diagnostics", result["errors"][0]["error"])
                self.assertTrue(result["cleaned"])
        for mutation in (
            lambda value: value["errors"][0].update(raw_returncode=43),
            lambda value: value["errors"][0].pop("raw_returncode"),
            lambda value: value["errors"].pop(0),
            lambda value: value["errors"].append(dict(value["errors"][0])),
        ):
            with self.subTest(positive_mutation=mutation):
                result = self.run_inventory_exception(
                    mode="failure", result_mutation=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("UBT process diagnostics", result["errors"][0]["error"])

    def test_process_diagnostics_reject_boolean_or_float_numbers_on_all_paths(self):
        for early in (False, True):
            for mutation in (
                lambda value: value["errors"][0].update(raw_returncode=-25.0),
                lambda value: value["errors"][0].update(raw_returncode=True),
                lambda value: value["errors"][0].update(signal=25.0),
                lambda value: value["errors"][0].update(signal=True),
                lambda value: value.update(ubt_exit=-25.0),
                lambda value: value.update(ubt_exit=True),
            ):
                with self.subTest(early=early, mutation=mutation):
                    options = {"result_mutation": lambda value, docker: mutation(value)}
                    result = self.run_inventory_exception(**options) if early \
                        else self.run_fixture(mode="signal", **options)
                    self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                    self.assertIn("UBT process", result["errors"][0]["error"])
                    self.assertTrue(result["cleaned"])
        for raw in (True, 1.0, -25.0):
            with self.subTest(helper_raw=raw), self.assertRaises(ValueError):
                task.process_errors(raw)
        for raw, field, invalid in (
            (42, "raw_returncode", 42.0),
            (1, "raw_returncode", True),
            (-1, "signal", True),
            (-1, "signal", 1.0),
        ):
            with self.subTest(raw=raw, field=field, invalid=invalid):
                def forge(value, docker):
                    value["ubt_exit"] = raw
                    value["errors"][0] = task.process_errors(raw)[0]
                    value["errors"][0][field] = invalid

                result = self.run_inventory_exception(result_mutation=forge)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("UBT process diagnostics", result["errors"][0]["error"])

    def test_none_and_zero_process_return_cannot_claim_signal_or_exit_failure(self):
        for raw in (None, 0):
            for process_record in (task.process_errors(-25)[0], task.process_errors(42)[0]):
                with self.subTest(raw=raw, record=process_record):
                    def forge(value, docker):
                        value["ubt_exit"] = raw
                        value["errors"][0] = process_record

                    result = self.run_inventory_exception(result_mutation=forge)
                    self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                    self.assertIn("UBT process diagnostics", result["errors"][0]["error"])
        zero = self.run_inventory_exception(mode="noop")
        self.assertEqual(zero["status"], "BUILD_TASK_FAILED", zero["errors"])
        self.assertEqual(zero["task_result"]["ubt_exit"], 0)
        self.assertEqual(len(zero["task_result"]["errors"]), 1)
        self.assertEqual(zero["task_result"]["errors"][0]["stage"], "inventory-after")

    def test_preflight_and_launch_exception_have_no_process_evidence(self):
        with mock.patch.object(task, "require_dependencies",
                               side_effect=ValueError("MISSING_DEPENDENCY: fixture")):
            missing = self.run_fixture()
        self.assertEqual(missing["status"], "MISSING_DEPENDENCY", missing["errors"])
        self.assertIsNone(missing["task_result"]["ubt_exit"])
        self.assertEqual(missing["task_result"]["errors"], [{
            "stage": "preflight", "error": "MISSING_DEPENDENCY: fixture",
        }])
        self.assertEqual(missing["source_to_binary"], "UNKNOWN")
        with mock.patch.object(self.fixture, "build", side_effect=OSError("fixture launch failure")):
            launch = self.run_fixture()
        self.assertEqual(launch["status"], "BUILD_TASK_FAILED", launch["errors"])
        self.assertIsNone(launch["task_result"]["ubt_exit"])
        self.assertEqual(launch["task_result"]["errors"], [{
            "stage": "ubt", "error": "fixture launch failure",
        }])
        self.assertEqual(launch["container_exit"], 1)
        self.assertFalse((Path(launch["attempt_dir"]) / "output/stage").exists())

    def test_early_failure_cannot_claim_partial_source_binding(self):
        result = self.run_inventory_exception(
            result_mutation=lambda value, docker: value.update(source_to_binary="PARTIAL"))
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertIn("failed task has no real failure/exit evidence", result["errors"][0]["error"])
        self.assertEqual(result["source_to_binary"], "UNKNOWN")

    def test_host_rejects_forged_or_missing_process_signal_diagnostics(self):
        mutations = (
            lambda value: value["errors"][0].update(raw_returncode=-24),
            lambda value: value["errors"][0].update(signal=24),
            lambda value: value["errors"][0].update(signal_name="SIGXCPU"),
            lambda value: value["errors"][0].update(code="PROCESS_EXIT"),
            lambda value: value["errors"][0].pop("signal_name"),
            lambda value: value.update(errors=[]),
            lambda value: value.pop("errors"),
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                result = self.run_fixture(
                    mode="signal", result_mutation=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("UBT process diagnostics", result["errors"][0]["error"])
                self.assertTrue(result["cleaned"])

    def test_host_rejects_forged_or_missing_positive_process_exit_diagnostics(self):
        for mutation in (
            lambda value: value["errors"][0].update(raw_returncode=43),
            lambda value: value["errors"][0].pop("raw_returncode"),
            lambda value: value["errors"][0].update(signal=25),
            lambda value: value.update(errors=[]),
        ):
            with self.subTest(mutation=mutation):
                result = self.run_fixture(
                    mode="failure", result_mutation=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("UBT process diagnostics", result["errors"][0]["error"])
                self.assertTrue(result["cleaned"])

    def test_timeout_cleanup_and_preservation_check(self):
        result = self.run_fixture(timeout=True)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertTrue(result["cleaned"])
        self.assertTrue(result["original_sources_preserved"])
        self.assertIn("stop", self.docker.calls)
        self.fixture.prep.validate_original_sources.assert_called_once()

    def test_cleanup_failure_cannot_pass(self):
        result = self.run_fixture(cleanup_failure=True)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(result["cleaned"])
        self.assertTrue(any(error["stage"] == "cleanup" for error in result["errors"]))

    def test_cleanup_refuses_changed_owner_and_never_prunes(self):
        def mutate(value, docker):
            if docker.started:
                value["Config"]["Labels"][launcher.LABEL + ".owner"] = "other"
        result = self.run_fixture(mutate=mutate)
        self.assertFalse(result["cleaned"])
        self.assertNotIn("remove", self.docker.calls)
        self.assertNotIn("stop", self.docker.calls)

    def test_effective_isolation_mutations_prevent_start(self):
        mutations = (
            lambda value: value["HostConfig"].update(NetworkMode="host"),
            lambda value: value["HostConfig"].update(Runtime="nvidia"),
            lambda value: value["HostConfig"].update(Privileged=True),
            lambda value: value["HostConfig"].update(ReadonlyRootfs=False),
            lambda value: value["HostConfig"].update(Memory=64 * task.GIB),
            lambda value: value["HostConfig"].update(PidsLimit=1024),
            lambda value: value["HostConfig"].update(NanoCpus=3_000_000_000),
            lambda value: value["HostConfig"].update(LogConfig={"Type": "json-file"}),
            lambda value: value["HostConfig"].update(DeviceRequests=[{"Count": -1}]),
            lambda value: value["HostConfig"].update(CapAdd=["SYS_ADMIN"]),
            lambda value: value["HostConfig"].update(SecurityOpt=[]),
            lambda value: value["HostConfig"]["Ulimits"].append({"Name": "nproc", "Soft": 512, "Hard": 512}),
            lambda value: value["Mounts"][2].update(RW=True),
            lambda value: value["Mounts"][0].update(Source=str(launcher.SOURCE_ROOTS["carla"])),
            lambda value: value["Config"]["Cmd"].append("/bin/bash"),
            lambda value: value["Config"].update(User="0:0"),
            lambda value: value["Config"]["Env"].append("LD_PRELOAD=untrusted"),
        )
        for index, mutation in enumerate(mutations):
            with self.subTest(index=index):
                result = self.run_fixture(mutate=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertNotIn("start", self.docker.calls)
                self.assertTrue(result["cleaned"])

    def test_postbuild_oom_restart_and_exit_mismatch_fail(self):
        for mutation in (
            lambda value: value["State"].update(OOMKilled=True),
            lambda value: value.update(RestartCount=1),
            lambda value: value["State"].update(ExitCode=97),
        ):
            with self.subTest(mutation=mutation):
                result = self.run_fixture(
                    mutate=lambda value, docker: mutation(value) if docker.started else None,
                    mode="noop",
                )
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertTrue(result["cleaned"])

    def test_output_drift_and_fabricated_full_binding_rejected(self):
        def drift(value, docker):
            put(docker.attempt / "output/stage/CarlaUnreal", elf(b"drift"))
        for mutate in (
            drift,
            lambda value, docker: value.update(source_to_binary="FULL", full_action_binding=True),
            lambda value, docker: value.update(command=["/bin/bash", "unreviewed.sh"]),
        ):
            # Each compilation must produce distinct bytes relative to its own preparation.
            put(self.fixture.roots["carla"] / task.BINARY, elf())
            put(self.fixture.roots["carla"] / task.RECEIPT, json.dumps(target_receipt()).encode())
            result = self.run_fixture(result_mutation=mutate)
            self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
            self.assertTrue(result["cleaned"])

    def test_original_drift_preserves_failure_report(self):
        result = self.run_fixture(original_drift=True)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(result["original_sources_preserved"])
        self.assertTrue(result["cleaned"])
        self.assertTrue((Path(result["attempt_dir"]) / "output/task-result.json").exists())

    def test_fixed_command_and_mounts(self):
        attempt = self.fixture.run / "output/fixed-attempt"
        args = launcher.create_arguments(self.fixture.run, attempt, "fixture")
        self.assertEqual(FIXED_COMMAND[0], "/usr/share/dotnet/dotnet")
        self.assertEqual(FIXED_COMMAND[2:5], ["CarlaUnreal", "LinuxArm64", "Development"])
        self.assertIn("-NoDumpSyms", FIXED_COMMAND)
        self.assertIn("-MaxParallelActions=2", FIXED_COMMAND)
        self.assertFalse(any("Build.sh" in arg or "buildscw" in arg.lower() for arg in FIXED_COMMAND))
        self.assertIn("--pull=never", args)
        self.assertNotIn("--gpus", args)
        self.assertFalse(any("nproc" in arg for arg in args))
        binds = launcher.mount_table(self.fixture.run, attempt)
        self.assertEqual(len(binds), 6)
        self.assertEqual(binds["/workspace/cmake-cache"], binds["/artifacts/carla/cmake-ue-arm64"])
        self.assertTrue(binds["/workspace/cmake-cache"][1])

    def test_missing_dependencies_fail_without_build_or_repair(self):
        (self.fixture.roots["cmake_cache"] / task.CACHE_LIBRARIES[0]).unlink()
        output = self.base / "task-output"
        output.mkdir()
        with mock.patch.object(task, "ROOTS", self.fixture.roots), \
                mock.patch.object(task.resource, "setrlimit"), \
                mock.patch.object(task, "run_build") as build:
            result, code = task.execute_task(output)
        self.assertEqual(result["status"], "MISSING_DEPENDENCY")
        self.assertEqual(code, 1)
        self.assertEqual(result["failure_stage"], "preflight")
        build.assert_not_called()
        self.assertFalse((self.fixture.roots["cmake_cache"] / task.CACHE_LIBRARIES[0]).exists())

    def test_no_hash_change_even_with_link_log_is_not_new_output(self):
        before = {("carla", task.BINARY): {"bytes": 3, "sha256": "a" * 64}}
        value = task.classify(before, before.copy(), {"compile": 0, "link": 1, "other": 0}, 0)
        self.assertEqual(value["status"], "BUILD_NO_NEW_OUTPUT")
        self.assertFalse(value["new_binary"])

    def test_regular_reads_refuse_symlink_hardlink_and_ancestry_swap(self):
        source = self.base / "file"
        put(source)
        link = self.base / "link"
        link.symlink_to(source)
        with self.assertRaises(ValueError):
            task.file_identity(link)
        hard = self.base / "hard"
        hard.hardlink_to(source)
        with self.assertRaises(ValueError):
            task.file_identity(source)
        directory = self.base / "bind"
        directory.mkdir(mode=0o700)
        with launcher.BindPins([directory]) as pins:
            directory.rename(self.base / "old-bind")
            directory.mkdir(mode=0o700)
            with self.assertRaises(ValueError):
                pins.check()

    def test_pins_reject_replaced_ancestor_when_exact_leaf_inode_is_preserved(self):
        ancestor = self.base / "ancestor"
        leaf = ancestor / "leaf"
        leaf.mkdir(parents=True, mode=0o700)
        saved = leaf.stat().st_ino
        with launcher.BindPins([leaf]) as pins:
            ancestor.rename(self.base / "old-ancestor")
            ancestor.mkdir(mode=0o700)
            (self.base / "old-ancestor/leaf").rename(leaf)
            self.assertEqual(leaf.stat().st_ino, saved)
            with self.assertRaisesRegex(ValueError, "ancestor directory changed"):
                pins.check()

    def test_preserved_attempt_leaf_with_replaced_output_ancestor_prevents_start(self):
        changed = False
        def mutate(value, docker):
            nonlocal changed
            if changed:
                return
            changed = True
            parent = docker.attempt.parent
            old = parent.with_name("original-output")
            parent.rename(old)
            parent.mkdir(mode=0o700)
            saved = (old / docker.attempt.name).stat().st_ino
            (old / docker.attempt.name).rename(docker.attempt)
            self.assertEqual(docker.attempt.stat().st_ino, saved)
        result = self.run_fixture(mutate=mutate)
        self.assertNotIn("start", self.docker.calls)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(result["filesystem_ancestry_preserved"])
        self.assertTrue(result["report_persisted"])
        self.assertTrue(result["report_retained_via_fd"])
        self.assertFalse(result["original_sources_preserved"])

    def test_attempt_creation_race_uses_original_output_parent_fd(self):
        original_mkdir = os.mkdir
        replaced = False
        old = self.fixture.run / "original-output"
        def mkdir(path, *args, **kwargs):
            nonlocal replaced
            if not replaced and isinstance(path, str) and path.startswith("carla-isolated-") \
                    and kwargs.get("dir_fd") is not None:
                replaced = True
                output = self.fixture.run / "output"
                output.rename(old)
                output.mkdir(mode=0o700)
            return original_mkdir(path, *args, **kwargs)
        with mock.patch.object(launcher.os, "mkdir", side_effect=mkdir):
            result = self.run_fixture()
        self.assertTrue(replaced)
        self.assertIsNone(self.docker)
        self.assertEqual(list((self.fixture.run / "output").iterdir()), [])
        retained = old / Path(result["attempt_dir"]).name / "runner-result.json"
        self.assertTrue(retained.is_file())
        self.assertEqual(json.loads(retained.read_text())["status"], "ISOLATED_BUILD_FAILED")

    def test_attempt_write_race_does_not_redirect_to_replacement_directory(self):
        ancestor = self.base / "write-ancestor"
        attempt = ancestor / "attempt"
        attempt.mkdir(parents=True, mode=0o700)
        old = self.base / "original-write-ancestor"
        original_open = os.open
        replaced = False
        with launcher.BindPins([attempt]) as pins:
            artifacts = launcher.AttemptDirectory(attempt, pins)
            parent_fd = artifacts.directory_fd()
            def open_race(path, flags, *args, **kwargs):
                nonlocal replaced
                if not replaced and flags & os.O_CREAT and kwargs.get("dir_fd") == parent_fd:
                    replaced = True
                    ancestor.rename(old)
                    ancestor.mkdir(mode=0o700)
                    attempt.mkdir(mode=0o700)
                return original_open(path, flags, *args, **kwargs)
            with mock.patch.object(launcher.os, "open", side_effect=open_race), \
                    self.assertRaisesRegex(ValueError, "ancestor directory changed"):
                artifacts.write_json("inspect.json", {"status": "unverified"})
        self.assertEqual(list(attempt.iterdir()), [])
        self.assertTrue((old / "attempt/inspect.json").is_file())

    def test_finally_after_ancestor_drift_retains_failure_in_original_owned_attempt(self):
        self.fixture.prep.validate_prepared_snapshot.side_effect = ValueError("fixture preparation failure")
        original_replace = launcher.AttemptDirectory.replace_result
        old = self.fixture.run / "original-output"
        replaced = False
        replacement = None
        def replace(artifacts, value, detached=False):
            nonlocal replaced, replacement
            if not detached and not replaced:
                replaced = True
                output = self.fixture.run / "output"
                output.rename(old)
                output.mkdir(mode=0o700)
                replacement = output / artifacts.path.name
                replacement.mkdir(mode=0o700)
            return original_replace(artifacts, value, detached=detached)
        with mock.patch.object(launcher.AttemptDirectory, "replace_result", replace):
            result = self.run_fixture()
        self.assertEqual(list(replacement.iterdir()), [])
        retained = old / Path(result["attempt_dir"]).name / "runner-result.json"
        saved = json.loads(retained.read_text())
        self.assertEqual(saved["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(saved["container_started"])
        self.assertFalse(saved["cleaned"])
        self.assertFalse(saved["original_sources_preserved"])
        self.assertFalse(saved["filesystem_ancestry_preserved"])
        self.assertTrue(saved["report_persisted"])
        self.assertTrue(saved["report_retained_via_fd"])
        self.assertEqual(saved["retained_attempt_path"], str(retained.parent))

    def test_unpersistable_final_report_cannot_claim_success(self):
        with mock.patch.object(launcher.AttemptDirectory, "replace_result",
                               side_effect=OSError("fixture persistence failure")):
            result = self.run_fixture()
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(result["report_persisted"])
        self.assertFalse(result["original_sources_preserved"])
        self.assertFalse(result["report_retained_via_fd"])
        self.assertTrue(any(error["stage"] == "output-persistence" for error in result["errors"]))

    def test_docker_client_config_fd_survives_ancestor_replacement(self):
        ancestor = self.base / "client-ancestor"
        attempt = ancestor / "attempt"
        attempt.mkdir(parents=True, mode=0o700)
        old = self.base / "original-client-ancestor"
        with launcher.BindPins([attempt]) as pins:
            artifacts = launcher.AttemptDirectory(attempt, pins)
            with mock.patch.object(launcher.shutil, "which", return_value=sys.executable):
                docker = launcher.DockerCLI(attempt, artifacts)
            config = docker.prefix[-1]
            self.assertEqual(config, f"/proc/self/fd/{docker.client_fds[0]}")
            ancestor.rename(old)
            ancestor.mkdir(mode=0o700)
            attempt.mkdir(mode=0o700)
            (attempt / "docker-config").mkdir(mode=0o700)
            docker.prefix = [
                sys.executable, "-c",
                "import pathlib,sys; (pathlib.Path(sys.argv[1])/'marker').write_text('owned')",
                config,
            ]
            docker.call(["image", "inspect"])
        self.assertFalse((attempt / "docker-config/marker").exists())
        self.assertEqual((old / "attempt/docker-config/marker").read_text(), "owned")

    def test_duplicate_json_and_inventory_traversal_rejected(self):
        with self.assertRaises(ValueError):
            launcher.json_inspect(b'[{"Id":"a","Id":"b"}]')
        path = self.base / "inventory"
        put(path, json.dumps({"root": "carla", "path": "../escape",
                              "bytes": 0, "sha256": "a" * 64}).encode())
        with self.assertRaises(ValueError):
            launcher.read_inventory(path)

    def test_transport_stream_bound_without_docker(self):
        docker = launcher.DockerCLI.__new__(launcher.DockerCLI)
        docker.prefix = [sys.executable, "-c", "import sys; sys.stdout.write('x'*1000)"]
        with mock.patch.object(task, "MAX_LOG", 32), self.assertRaises(ValueError):
            docker.call(["container", "start"], sinks=(io.BytesIO(), io.BytesIO()))

    def test_reserve_failure_prevents_container_creation(self):
        with mock.patch.object(launcher.shutil, "disk_usage",
                               return_value=SimpleNamespace(free=319 * task.GIB)):
            result = self.run_fixture()
        self.assertEqual(result["failure_stage"], "build-reserve")
        self.assertIsNone(self.docker)

    def test_preparation_revalidation_and_final_inspect_prevent_start(self):
        count = 0
        def changed(path):
            nonlocal count
            count += 1
            if count == 2:
                raise ValueError("snapshot changed before start")
            return self.fixture.receipt
        self.fixture.prep.validate_prepared_snapshot.side_effect = changed
        result = self.run_fixture()
        self.assertNotIn("start", self.docker.calls)
        self.assertTrue(result["cleaned"])
        self.fixture.prep.validate_prepared_snapshot.side_effect = lambda path: self.fixture.receipt
        inspections = 0
        def mutate(value, docker):
            nonlocal inspections
            inspections += 1
            if inspections == 2:
                value["HostConfig"]["NetworkMode"] = "host"
        result = self.run_fixture(mutate=mutate)
        self.assertNotIn("start", self.docker.calls)
        self.assertTrue(result["cleaned"])

    def test_before_inventory_is_bound_to_preparation_not_task_claim(self):
        def forged(value, docker):
            path = docker.attempt / "output/artifacts-before.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            rows[0]["sha256"] = "f" * 64
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            value["inventory"]["artifacts-before.jsonl"] = task.file_identity(path)
        result = self.run_fixture(result_mutation=forged)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertIn("sealed preparation", result["errors"][0]["error"])

    def test_sdk_tools_are_exactly_preflighted_in_container_only(self):
        roots = self.fixture.roots
        sdk = roots["ue"] / task.SDK_BIN
        sdk.mkdir(parents=True, exist_ok=True)
        put(sdk / "clang")
        put(sdk / "clang++")
        def resolve(path, strict=True):
            return Path(os.readlink(path)) \
                if path.is_relative_to(roots["ue"]) and path.is_symlink() else path
        with mock.patch.object(Path, "exists", return_value=True), \
                mock.patch.object(Path, "resolve", resolve), \
                mock.patch.object(task, "file_identity", return_value={
                    "bytes": 7, "sha256": "a" * 64,
                }), mock.patch.object(task.os, "access", return_value=True):
            tools = task.tool_identities(roots)
            for name in task.IMAGE_SDK_TOOLS:
                self.assertEqual(tools[f"sdk_{name}"]["resolved_path"],
                                 f"/usr/lib/llvm-18/bin/{name}")
            (sdk / "llvm-ar").unlink()
            (sdk / "llvm-ar").symlink_to("/usr/bin/llvm-ar")
            with self.assertRaisesRegex(ValueError, "exact allowlist"):
                task.tool_identities(roots)

    def test_both_ubt_image_aliases_are_resolved_hashed_and_recorded(self):
        resolved = {
            relative: f"/usr/lib/llvm-18/bin/{Path(relative).name}"
            for relative in task.UBT_IMAGE_ALIASES
        }
        with simulated_image_tools(self.fixture.roots, resolved) as (hashed, executable):
            tools = task.tool_identities(self.fixture.roots)
        self.assertEqual(len(task.IMAGE_TOOL_LINKS), 11)
        for relative, target in task.UBT_IMAGE_ALIASES.items():
            identity = tools[f"ubt_{Path(relative).name}"]
            self.assertEqual(identity["path"], str(self.fixture.roots["ue"] / relative))
            self.assertEqual(identity["link_target"], target)
            self.assertEqual(identity["resolved_path"], resolved[relative])
            self.assertEqual(identity["sha256"], "a" * 64)
            hashed.assert_any_call(Path(resolved[relative]), owned=False)
            executable.assert_any_call(Path(resolved[relative]), os.X_OK)

    def test_ubt_alias_wrong_target_basename_and_directory_are_rejected(self):
        for relative, expected in task.UBT_IMAGE_ALIASES.items():
            link = self.fixture.roots["ue"] / relative
            for target in (expected.replace("-18", "-17"),
                           f"/usr/lib/llvm-18/bin/{link.name}"):
                with self.subTest(relative=relative, target=target):
                    link.unlink()
                    link.symlink_to(target)
                    with simulated_image_tools(self.fixture.roots), \
                            self.assertRaisesRegex(ValueError, "exact allowlist"):
                        task.tool_identities(self.fixture.roots)
                    link.unlink()
                    link.symlink_to(expected)
            for candidate in (link.with_name(link.name + "-other"),
                              link.parent.with_name("other-llvm") / link.name):
                with self.subTest(candidate=candidate):
                    candidate.parent.mkdir(parents=True, exist_ok=True)
                    candidate.symlink_to(expected)
                    with simulated_image_tools(self.fixture.roots), \
                            mock.patch.object(task, "tool_paths", return_value={"alias": candidate}), \
                            self.assertRaisesRegex(ValueError, "exact image or snapshot root"):
                        task.tool_identities(self.fixture.roots)

    def test_ubt_alias_requires_executable_immutable_usr_target(self):
        for relative in task.UBT_IMAGE_ALIASES:
            with self.subTest(relative=relative):
                with simulated_image_tools(self.fixture.roots, {
                    relative: str(self.fixture.roots["ue"] / "writable-tool"),
                }), self.assertRaisesRegex(ValueError, "exact image or snapshot root"):
                    task.tool_identities(self.fixture.roots)
                with simulated_image_tools(self.fixture.roots) as (_, executable):
                    executable.side_effect = lambda path, mode: \
                        str(path) != task.UBT_IMAGE_ALIASES[relative]
                    with self.assertRaisesRegex(ValueError, "non-executable"):
                        task.tool_identities(self.fixture.roots)

    def test_host_never_follows_or_regular_hashes_image_aliases(self):
        aliases = {self.fixture.roots["ue"] / relative for relative in task.IMAGE_TOOL_LINKS}
        original_resolve, original_hash = Path.resolve, task.file_identity
        def resolve(path, *args, **kwargs):
            self.assertNotIn(path, aliases)
            self.assertFalse(path.is_relative_to("/usr"))
            return original_resolve(path, *args, **kwargs)
        def file_hash(path, *args, **kwargs):
            self.assertNotIn(path, aliases)
            self.assertFalse(path.is_relative_to("/usr"))
            return original_hash(path, *args, **kwargs)
        with mock.patch.object(Path, "resolve", resolve), \
                mock.patch.object(task, "file_identity", side_effect=file_hash):
            result = self.run_fixture()
        self.assertEqual(result["status"], "BUILD_OUTPUT_PARTIAL", result.get("errors"))
        selected = launcher.prepared_inventory(self.fixture.run)
        retained = launcher.read_inventory(Path(result["attempt_dir"]) / "output/artifacts-after.jsonl")
        for relative in task.IMAGE_TOOL_LINKS:
            self.assertNotIn(("ue", relative), selected)
            self.assertNotIn(("ue", relative), retained)

    def test_evidence_scan_direntries_never_follow_image_targets(self):
        aliases = {self.fixture.roots["ue"] / relative for relative in task.IMAGE_TOOL_LINKS}
        original_scandir = os.scandir
        checked = set()
        testcase = self
        class Entry:
            def __init__(self, entry, directory):
                self.entry, self.full = entry, directory / entry.name
            def __getattr__(self, name):
                return getattr(self.entry, name)
            def check(self, follow_symlinks):
                if self.full in aliases:
                    testcase.assertFalse(follow_symlinks, "image alias target classification attempted")
                    checked.add(self.full)
            def is_dir(self, *, follow_symlinks=True):
                self.check(follow_symlinks)
                return self.entry.is_dir(follow_symlinks=follow_symlinks)
            def is_file(self, *, follow_symlinks=True):
                self.check(follow_symlinks)
                return self.entry.is_file(follow_symlinks=follow_symlinks)
            def stat(self, *, follow_symlinks=True):
                self.check(follow_symlinks)
                return self.entry.stat(follow_symlinks=follow_symlinks)
        class Scan:
            def __init__(self, path="."):
                self.directory = Path(os.readlink(f"/proc/self/fd/{path}")) \
                    if isinstance(path, int) else Path(path)
                self.iterator = original_scandir(path)
            def __enter__(self):
                self.iterator.__enter__()
                return self
            def __exit__(self, *args):
                return self.iterator.__exit__(*args)
            def __iter__(self):
                return self
            def __next__(self):
                return Entry(next(self.iterator), self.directory)
        with mock.patch.object(task.os, "scandir", Scan):
            result = self.run_fixture()
        self.assertEqual(checked, aliases)
        self.assertEqual(result["status"], "BUILD_OUTPUT_PARTIAL", result.get("errors"))
        output = Path(result["attempt_dir"]) / "output"
        before = launcher.read_inventory(output / "artifacts-before.jsonl")
        after = launcher.read_inventory(output / "artifacts-after.jsonl")
        old_object = f"{task.TARGET_INTERMEDIATE}/arm64/CarlaUnreal/Development/Old.o"
        self.assertIn(("carla", old_object), before)
        self.assertIn(("ue", f"{task.SDK_BIN}/clang++"), after)
        self.assertIn(("cmake_cache", "Unreal/Includes.def"), after)
        self.assertNotIn(("carla", f"{task.PROJECT}/Plugins/Carla/Includes.def"), after)
        self.assertNotEqual(before[("carla", task.BINARY)], after[("carla", task.BINARY)])
        self.assertIn(("carla", f"{task.TARGET_INTERMEDIATE}/new.o"), after)

    def test_evidence_scan_rejects_unknown_symlinks_and_special_files(self):
        unknown = self.fixture.roots["ue"] / task.UBT
        unknown = unknown.parent / "unapproved"
        for target in (self.fixture.roots["cmake_cache"] / "Unreal",
                       Path("/usr/bin/llvm-ar-18")):
            with self.subTest(target=target):
                unknown.symlink_to(target)
                with self.assertRaisesRegex(ValueError, "unexpected symlink"):
                    list(task.evidence_paths(self.fixture.roots))
                unknown.unlink()
        os.mkfifo(unknown)
        with self.assertRaisesRegex(ValueError, "special file"):
            list(task.evidence_paths(self.fixture.roots))

    def test_evidence_scan_rejects_malformed_exact_image_aliases(self):
        relatives = [f"{task.SDK_BIN}/llvm-ar", *task.UBT_IMAGE_ALIASES]
        for relative in relatives:
            link = self.fixture.roots["ue"] / relative
            target = task.IMAGE_TOOL_LINKS[relative]
            with self.subTest(relative=relative):
                link.unlink()
                put(link, b"not a symlink")
                with self.assertRaisesRegex(ValueError, "image tool evidence link"):
                    list(task.evidence_paths(self.fixture.roots))
                link.unlink()
                link.symlink_to(target + "-wrong")
                with self.assertRaisesRegex(ValueError, "image tool evidence link"):
                    list(task.evidence_paths(self.fixture.roots))
                link.unlink()
                link.symlink_to(target)

    def test_missing_ordinary_evidence_still_fails_sealed_manifest_check(self):
        path = self.fixture.roots["carla"] / task.TARGET_INTERMEDIATE \
            / "arm64/CarlaUnreal/Development/Old.o"
        path.unlink()
        result = self.run_fixture(mode="noop")
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertIn("pre-build inventory differs", result["errors"][0]["error"])
        self.assertTrue(result["cleaned"])

    def test_evidence_scan_retains_count_and_time_bounds(self):
        with mock.patch.object(task, "MAX_ENTRIES", 1), \
                self.assertRaisesRegex(ValueError, "enumeration bound exceeded"):
            list(task.evidence_paths(self.fixture.roots))
        with mock.patch.object(task, "SCAN_SECONDS", 0), \
                self.assertRaisesRegex(ValueError, "enumeration time bound exceeded"):
            list(task.evidence_paths(self.fixture.roots))

    def test_host_rejects_forged_ubt_alias_target_and_writable_resolution(self):
        alias = "ubt_llvm-ar"
        for mutation in (
            lambda value: value["tools"][alias].update(link_target="/usr/bin/llvm-ar-17"),
            lambda value: value["tools"][alias].update(resolved_path="/workspace/unreal-engine/fake"),
        ):
            with self.subTest(mutation=mutation):
                result = self.run_fixture(
                    mode="noop", result_mutation=lambda value, docker: mutation(value),
                )
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("build tool executable identity", result["errors"][0]["error"])
                self.assertTrue(result["cleaned"])

    def test_missing_or_nonexecutable_image_tool_fails_without_running_it(self):
        with mock.patch.object(Path, "exists", return_value=False), \
                mock.patch.object(task.subprocess, "Popen") as process:
            with self.assertRaisesRegex(ValueError, "MISSING_DEPENDENCY"):
                task.tool_identities(self.fixture.roots)
            process.assert_not_called()
        with mock.patch.object(Path, "exists", return_value=True), \
                mock.patch.object(Path, "resolve", return_value=Path("/usr/share/dotnet/dotnet")), \
                mock.patch.object(task.os, "access", return_value=False), \
                mock.patch.object(task.subprocess, "Popen") as process:
            with self.assertRaisesRegex(ValueError, "non-executable"):
                task.tool_identities(self.fixture.roots)
            process.assert_not_called()

    def test_task_uses_build_limits_without_address_space_or_uid_nproc_limit(self):
        output = self.base / "limit-output"
        output.mkdir()
        with mock.patch.object(task, "ROOTS", self.fixture.roots), \
                mock.patch.object(task.resource, "setrlimit") as limits, \
                mock.patch.object(task, "require_dependencies", side_effect=ValueError("stop fixture")):
            task.execute_task(output)
        self.assertEqual(limits.call_args_list, [
            mock.call(task.resource.RLIMIT_CORE, (0, 0)),
            mock.call(task.resource.RLIMIT_FSIZE, (8 * task.GIB, 8 * task.GIB)),
        ])

    def test_helper_without_postbuild_validator_fails_closed(self):
        put(self.base / "prepare_isolated_baseline.py",
            b"def validate_prepared_snapshot(path):\n    return {}\n")
        with mock.patch.object(launcher, "HERE", self.base), \
                self.assertRaisesRegex(ValueError, "validate_original_sources"):
            REAL_PREPARATION_MODULE()

    def test_build_capture_bound_and_timeout_use_only_python_fixture(self):
        (self.fixture.roots["ue"] / "Engine/Source").mkdir()
        for name, command, patcher, expected in (
            ("overflow", "import sys; sys.stdout.write('x'*1000)",
             mock.patch.object(task, "MAX_LOG", 32), "BUILD_LOG_LIMIT"),
            ("timeout", "import time; time.sleep(2)",
             mock.patch.object(task, "MAX_SECONDS", 0.03), "BUILD_TIMEOUT"),
        ):
            output = self.base / name
            output.mkdir()
            with mock.patch.object(task, "ROOTS", self.fixture.roots), \
                    mock.patch.object(task, "fixed_command", return_value=[sys.executable, "-c", command]), \
                    patcher, self.assertRaisesRegex(ValueError, expected):
                task.run_build(output)
            self.assertLessEqual((output / "ubt.stdout").stat().st_size, task.MAX_LOG)

    def test_reserve_and_growth_are_checked_before_stage_copy(self):
        with mock.patch.object(task.shutil, "disk_usage",
                               return_value=SimpleNamespace(free=255 * task.GIB)):
            with self.assertRaisesRegex(ValueError, "BUILD_RESERVE"):
                task.check_disk_budget(self.base, 320 * task.GIB)
        with self.assertRaisesRegex(ValueError, "BUILD_RESERVE"):
            task.check_disk_budget(self.base, FREE_SPACE.free + 65 * task.GIB)

    def test_omitted_new_artifact_rejected_by_host_selection(self):
        def omit(value, docker):
            path = docker.attempt / "output/artifacts-after.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            rows = [row for row in rows if not row["path"].endswith("/new.o")]
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            value["inventory"]["artifacts-after.jsonl"] = task.file_identity(path)
        result = self.run_fixture(result_mutation=omit)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertIn("omits or adds", result["errors"][0]["error"])


if __name__ == "__main__":
    unittest.main()
