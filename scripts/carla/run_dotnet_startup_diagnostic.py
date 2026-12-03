#!/usr/bin/env python3
"""Plan or run a fixed .NET startup diagnostic; never retry UBT or a build."""

from __future__ import annotations

from datetime import datetime, timezone
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import uuid


HERE = Path(__file__).resolve().parent
PROJECT_ROOT = Path("/home/my/workspace/autodrive/my-ad")
OUTPUT_ROOT = PROJECT_ROOT / "artifacts/carla-dotnet-startup"
HELPER_REVISIONS = {
    "613ffac": {
        "run_isolated_baseline.py": "1633ad7759dced049cc2f683084431314ea4dde7fe322cd365604c088c2cab1e",
        "isolated_build_task.py": "4011251ef954b68c3a9bf17ecfb55f4198d6183c6d5b1ae938d8ea1c9f522c04",
    },
    "d8483e0": {
        "run_isolated_baseline.py": "aa6ecca6c300ca5f802e5b5c58a21d81ca4f05103081b6ac297b1c6a9081bb65",
        "isolated_build_task.py": "252074e3873bf06419e3d3d7ad478523a168839d490a81f801fc2247188bbe53",
    },
}
MAX_ARTIFACTS = 64 * 1024**2
HOST_STREAM = 8 * 1024**2
MAX_INSPECT = 128 * 1024


def load(path: Path, name: str):
    if path.is_symlink() or not path.is_file():
        raise ValueError("reviewed diagnostic dependency is missing")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError("cannot load reviewed diagnostic dependency")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


observed_helpers = {}
for filename in HELPER_REVISIONS["d8483e0"]:
    candidate = HERE / filename
    if candidate.is_symlink() or not candidate.is_file():
        raise ValueError("reviewed isolation helper identity differs")
    observed_helpers[filename] = hashlib.sha256(candidate.read_bytes()).hexdigest()
HELPER_REVISION = next((revision for revision, hashes in HELPER_REVISIONS.items()
                        if hashes == observed_helpers), None)
if HELPER_REVISION is None:
    raise ValueError("isolation helpers do not match one reviewed revision pair")
HELPER_HASHES = HELPER_REVISIONS[HELPER_REVISION]
helpers = load(HERE / "run_isolated_baseline.py", "dotnet_diagnostic_isolation_helpers")
task = load(HERE / "dotnet_startup_diagnostic_task.py", "dotnet_startup_diagnostic_task")
TASK_IDENTITY = helpers.task.file_identity(HERE / "dotnet_startup_diagnostic_task.py", task.MAX_JSON)
if task.build_environment() != helpers.task.build_environment():
    raise ValueError("diagnostic environment differs from fixed build_environment")


def planned_command() -> list[str]:
    return [
        "/usr/bin/env", "-i",
        *(f"{key}={value}" for key, value in task.build_environment().items()),
        "/usr/bin/python3", "-I", "-B", "-S", "/task/dotnet_startup_diagnostic_task.py",
    ]


def mount_table(_unused: Path, attempt: Path) -> dict[str, tuple[Path, bool]]:
    return {"/task": (attempt / "input", True), "/output": (attempt / "output", False)}


# A private imported helper module supplies the same strict inspector/cleanup.
# Its expected command, ownership namespace and exact binds are diagnostic-specific.
helpers.LABEL = "com.carla.dotnet-startup"
helpers.planned_command = planned_command
helpers.mount_table = mount_table


class LimitedSink:
    def __init__(self, stream):
        self.stream, self.size = stream, 0

    def write(self, block):
        if self.size + len(block) > HOST_STREAM:
            raise ValueError("attached diagnostic stream exceeds bound")
        self.size += len(block)
        return self.stream.write(block)

    def flush(self):
        self.stream.flush()


class DockerCLI(helpers.DockerCLI):
    def call(self, args, timeout=30, sinks=None, check=True):
        result = super().call(
            args, timeout=min(timeout, task.MAX_SECONDS),
            sinks=tuple(LimitedSink(sink) for sink in sinks) if sinks else None, check=check,
        )
        if not sinks and (len(result.stdout) > MAX_INSPECT or len(result.stderr) > MAX_INSPECT):
            raise ValueError("diagnostic Docker response exceeds inspect bound")
        return result

    def start_attached(self, identifier, stdout, stderr):
        return self.call(["container", "start", "--attach", identifier],
                         timeout=task.MAX_SECONDS, sinks=(stdout, stderr), check=False).returncode


def plan() -> dict:
    return {
        "schema_version": 1, "status": "PLAN_ONLY", "image_id": helpers.IMAGE_ID,
        "output_root": str(OUTPUT_ROOT), "scope": task.SCOPE.copy(),
        "bridge": "NOT_IMPLEMENTED", "source_to_binary": "UNKNOWN",
        "historical_build_status": "BUILD_FAILED", "cause_status": "UNRESOLVED",
        "cause_confirmed": False, "source_mounts": [], "helper_revision": HELPER_REVISION,
        "commands": {name: task.command(name) for name in ("list-runtimes", "list-sdks", "version", "gdb")},
        "gdb_condition": "Only when the initial fixed dotnet --version returns -SIGXFSZ.",
        "environment": task.build_environment(),
        "limits": {
            "cpus": 2, "memory": helpers.MEMORY, "memory_swap": helpers.MEMORY, "pids": 512,
            "container_seconds": task.MAX_SECONDS, "command_seconds": task.COMMAND_SECONDS,
            "gdb_seconds": task.GDB_SECONDS, "command_stream_bytes": task.MAX_STREAM,
            "attached_stream_bytes": HOST_STREAM, "artifact_bytes": MAX_ARTIFACTS,
            "task_output_bytes": task.MAX_OUTPUT, "file_bytes": task.FILE_LIMIT,
            "core_bytes": 0, "final_reserve_bytes": task.RESERVE,
        },
    }


def artifact_usage(attempt: Path) -> int:
    allowed = {
        "": {"input", "output", "docker-config", "image-inspect.json",
             "container-prestart.json", "container-start-boundary.json",
             "container-postdiagnostic.json", "container.stdout", "container.stderr",
             "runner-result.json"},
        "input": {"dotnet_startup_diagnostic_task.py"},
        "output": task.OUTPUT_NAMES, "docker-config": set(),
    }
    total, count = 0, 0
    for relative, names in allowed.items():
        directory = attempt / relative
        try:
            with helpers.task.directory_fd(directory) as parent, os.scandir(parent) as entries:
                for entry in entries:
                    count += 1
                    if count > 32 or entry.name not in names:
                        raise ValueError("unexpected diagnostic attempt artifact")
                    metadata = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(metadata.st_mode) and relative == "" \
                            and entry.name in ("input", "output", "docker-config"):
                        continue
                    if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
                            or metadata.st_uid != os.geteuid():
                        raise ValueError("unsafe diagnostic attempt artifact")
                    total += metadata.st_size
        except FileNotFoundError:
            if relative == "":
                raise
    if total > MAX_ARTIFACTS:
        raise ValueError("diagnostic artifacts exceed 64 MiB")
    return total


def file_manifest(output: Path) -> dict:
    result = {}
    with helpers.task.directory_fd(output) as parent, os.scandir(parent) as entries:
        for count, entry in enumerate(entries):
            if count >= len(task.OUTPUT_NAMES) or entry.name not in task.OUTPUT_NAMES:
                raise ValueError("unexpected task output")
            maximum = task.MAX_STREAM if entry.name.endswith((".stdout", ".stderr")) else task.MAX_JSON
            result[entry.name] = helpers.task.file_identity(output / entry.name, maximum)
    return result


def validate_result(output: Path, observed_exit: int) -> tuple[dict, dict]:
    value = helpers.task.strict_json(helpers.task.read_bytes(output / "task-result.json", task.MAX_JSON))
    for key, expected in (
        ("schema_version", 1), ("task_exit", observed_exit), ("scope", task.SCOPE),
        ("bridge", "NOT_IMPLEMENTED"), ("source_to_binary", "UNKNOWN"),
        ("historical_build_status", "BUILD_FAILED"), ("cause_status", "UNRESOLVED"),
        ("cause_confirmed", False),
    ):
        if value.get(key) != expected or type(value.get(key)) is not type(expected):
            raise ValueError(f"diagnostic task identity differs: {key}")
    if any(flag is not False for flag in value["scope"].values()):
        raise ValueError("diagnostic cannot promote runtime scope")
    if value.get("limits") != {
        "container_seconds": task.MAX_SECONDS, "command_seconds": task.COMMAND_SECONDS,
        "gdb_seconds": task.GDB_SECONDS, "stream_bytes": task.MAX_STREAM,
        "output_bytes": task.MAX_OUTPUT, "file_bytes": task.FILE_LIMIT, "core_bytes": 0,
    }:
        raise ValueError("diagnostic task limits differ")
    files = file_manifest(output)
    if sum(identity["bytes"] for identity in files.values()) > task.MAX_OUTPUT:
        raise ValueError("diagnostic task aggregate exceeds bound")
    if value.get("status") == "DOTNET_DIAGNOSTIC_FAILED":
        if observed_exit == 0 or not value.get("errors"):
            raise ValueError("failed diagnostic has no failure evidence")
        return value, files
    commands = value.get("commands")
    if not isinstance(commands, dict) or not {"list-runtimes", "list-sdks", "version"}.issubset(commands) \
            or set(commands) - {"list-runtimes", "list-sdks", "version", "gdb"}:
        raise ValueError("diagnostic command set differs")
    for name, record in commands.items():
        if not isinstance(record, dict) \
                or record.get("argv") != task.command(name) or record.get("environment") != task.build_environment() \
                or record.get("cwd") != "/output" \
                or record.get("timeout_seconds") != (task.GDB_SECONDS if name == "gdb" else task.COMMAND_SECONDS) \
                or type(record.get("returncode")) is not int:
            raise ValueError("diagnostic actual command/environment/exit differs")
        expected_signal = signal_name(record["returncode"])
        if record.get("signal") != expected_signal:
            raise ValueError("diagnostic signal differs from real returncode")
        for suffix in ("stdout", "stderr"):
            if record.get("logs", {}).get(suffix) != files.get(f"{name}.{suffix}"):
                raise ValueError("diagnostic retained log hash differs")
    if value.get("inventory_status") != {
        name: "RECORDED" if commands[name]["returncode"] == 0 and not commands[name]["capture_error"]
        else "COMMAND_FAILED" for name in ("list-runtimes", "list-sdks")
    }:
        raise ValueError("inventory status differs from real command outcome")
    reproduced = commands["version"]["signal"] == "SIGXFSZ"
    if not reproduced and ("gdb" in commands or any(name.startswith("gdb") for name in files)):
        raise ValueError("GDB was run without the fixed SIGXFSZ condition")
    evidence = None
    if "gdb-capture.gdb" in files:
        if helpers.task.read_bytes(output / "gdb-capture.gdb", task.MAX_JSON) != task.gdb_script():
            raise ValueError("fixed GDB program changed")
    if "gdb-evidence.json" in files:
        evidence = helpers.task.strict_json(helpers.task.read_bytes(output / "gdb-evidence.json", task.MAX_JSON))
        if value.get("gdb_evidence") != files["gdb-evidence.json"] or evidence.get("cause_confirmed") is not False:
            raise ValueError("GDB evidence identity or cause claim differs")
        if value.get("gdb_capture_errors") != evidence.get("errors") \
                or value.get("gdb_capture_complete") is not task.capture_available(evidence):
            raise ValueError("GDB capture completeness/errors differ from retained trace")
        for key, trace_key in (("gdb_architecture_context", "architecture_context"),
                               ("gdb_syscall_numbers", "syscall_numbers")):
            if json.dumps(value.get(key), sort_keys=True) != json.dumps(evidence.get(trace_key), sort_keys=True):
                raise ValueError("GDB architecture/syscall context differs from retained trace")
    if value.get("status") != task.classify(commands, evidence):
        raise ValueError("diagnostic classification differs from retained observations")
    sdks = value.get("sdk_inventory")
    versions = task.sdk_versions(helpers.task.read_bytes(output / "list-sdks.stdout", 16384))
    if not isinstance(sdks, list) or any(not isinstance(item, dict) for item in sdks) \
            or [item.get("version") for item in sdks] != versions:
        raise ValueError("SDK metadata differs from retained inventory")
    for sdk in sdks:
        directory = f"/usr/share/dotnet/sdk/{sdk['version']}"
        if sdk.get("path") != directory or set(sdk.get("files", {})) != {".version", "dotnet.runtimeconfig.json"}:
            raise ValueError("SDK metadata path differs")
        for name, identity in sdk["files"].items():
            if not isinstance(identity, dict) or identity.get("path") != f"{directory}/{name}":
                raise ValueError("SDK metadata filename differs")
            if identity.get("status") == "MISSING":
                continue
            if type(identity.get("bytes")) is not int or not 0 < identity["bytes"] <= 65536 \
                    or not re.fullmatch(r"[0-9a-f]{64}", str(identity.get("sha256"))) \
                    or not str(identity.get("resolved_path", "")).startswith("/usr/"):
                raise ValueError("SDK metadata content identity differs")
    selected = {"status": "UNKNOWN"}
    if evidence is not None:
        coreclr = [item for item in evidence.get("loaded_runtime", []) if item.get("tool") == "libcoreclr"]
        if coreclr:
            selected = {"status": "OBSERVED_CORECLR", "identities": coreclr}
        for item in evidence.get("loaded_runtime", []):
            match = re.fullmatch(
                r"/usr/share/dotnet/shared/Microsoft[.]NETCore[.]App/"
                r"([0-9]+[.][0-9]+[.][0-9]+[A-Za-z0-9.+-]*)/(libcoreclr|libhostpolicy)[.]so",
                str(item.get("path")),
            )
            if match is None or item.get("runtime_version") != match.group(1) \
                    or item.get("tool") != match.group(2) \
                    or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256"))) \
                    or type(item.get("bytes")) is not int or not 0 < item["bytes"] <= 64 * 1024**2 \
                    or type(item.get("inode")) is not int or type(item.get("device")) is not int \
                    or not isinstance(item.get("resolved_path"), str) \
                    or ".." in Path(item["resolved_path"]).parts \
                    or not Path(item["resolved_path"]).is_relative_to("/usr"):
                raise ValueError("loaded runtime mapping evidence differs")
            mapping = str(item.get("maps_evidence", "")).split(None, 5)
            if len(mapping) != 6 or mapping[5] != item["path"] \
                    or mapping[4] != str(item["inode"]) \
                    or mapping[3] != f"{os.major(item['device']):02x}:{os.minor(item['device']):02x}":
                raise ValueError("loaded runtime maps/device/inode binding differs")
    if value.get("selected_runtime") != selected:
        raise ValueError("selected runtime promoted without observed CoreCLR")
    tools = value.get("tools")
    if not isinstance(tools, dict):
        raise ValueError("diagnostic image tool identities missing")
    for name, tool in tools.items():
        requested = task.DOTNET if name == "dotnet" else task.GDB if name == "gdb" else None
        if requested is None or not isinstance(tool, dict) or tool.get("path") != requested \
                or not re.fullmatch(r"[0-9a-f]{64}", str(tool.get("sha256"))) \
                or type(tool.get("bytes")) is not int or not 0 < tool["bytes"] <= 32 * 1024**2 \
                or not isinstance(tool.get("resolved_path"), str) \
                or ".." in Path(tool["resolved_path"]).parts \
                or not Path(tool["resolved_path"]).is_relative_to("/usr"):
            raise ValueError("diagnostic image tool identity differs")
    if "dotnet" not in value.get("tools", {}):
        raise ValueError("dotnet tool identity missing")
    return value, files


def signal_name(returncode: int) -> str | None:
    import signal
    return signal.Signals(-returncode).name if returncode < 0 else None


def verify_task_source(attempt: Path) -> None:
    if helpers.task.file_identity(
        attempt / "input/dotnet_startup_diagnostic_task.py", task.MAX_JSON,
    ) != TASK_IDENTITY:
        raise ValueError("fixed diagnostic input task changed")


def bootstrap_output_root(pins) -> None:
    """Permit the owned shared artifacts parent; keep the diagnostic root private."""
    parent = OUTPUT_ROOT.parent
    if not parent.is_absolute() or ".." in parent.parts \
            or any(character in str(OUTPUT_ROOT) for character in (",", "\n", "\r", "\0")):
        raise ValueError("unsafe diagnostic output root")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    current = Path("/")
    fd = pins._remember(current, os.open("/", flags))
    for part in parent.parts[1:]:
        current = current / part
        fd = pins._remember(current, os.open(part, flags, dir_fd=fd))
    metadata = os.fstat(fd)
    if metadata.st_uid != os.geteuid() or metadata.st_mode & 0o002:
        raise ValueError("diagnostic artifacts parent must be owned and not world writable")
    pins.check()
    try:
        expected = os.stat(OUTPUT_ROOT.name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        os.mkdir(OUTPUT_ROOT.name, mode=0o700, dir_fd=fd)
        expected = os.stat(OUTPUT_ROOT.name, dir_fd=fd, follow_symlinks=False)
    if not stat.S_ISDIR(expected.st_mode) or expected.st_uid != os.geteuid() \
            or expected.st_mode & 0o022:
        raise ValueError("diagnostic output root must be an owned private directory")
    root_fd = os.open(OUTPUT_ROOT.name, flags, dir_fd=fd)
    try:
        opened = os.fstat(root_fd)
        named = os.stat(OUTPUT_ROOT.name, dir_fd=fd, follow_symlinks=False)
        if helpers.BindPins.identity(expected) != helpers.BindPins.identity(opened) \
                or helpers.BindPins.identity(expected) != helpers.BindPins.identity(named):
            raise ValueError("diagnostic output root replaced during bootstrap")
        pins._remember(OUTPUT_ROOT, root_fd)
        root_fd = None
        pins.private_fd(OUTPUT_ROOT)
        pins.check()
    finally:
        if root_fd is not None:
            os.close(root_fd)


def execute(docker_factory=DockerCLI) -> dict:
    if (os.geteuid(), os.getegid()) != (1000, 1000):
        raise ValueError("diagnostic requires invoking user 1000:1000")
    result = {
        **plan(), "status": "DOTNET_DIAGNOSTIC_FAILED", "failure_stage": "initialization",
        "container_started": False, "cleaned": False, "errors": [], "report_persisted": False,
    }
    docker = identifier = artifacts = None
    name = "dotnet-startup-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex
    attempt = OUTPUT_ROOT / name
    result["attempt_dir"] = str(attempt)

    def fail(stage, error):
        result["status"], result["failure_stage"] = "DOTNET_DIAGNOSTIC_FAILED", stage
        result["errors"].append({"stage": stage, "error": str(error)})

    with helpers.BindPins([]) as pins:
        try:
            result["failure_stage"] = "output-root-bootstrap"
            bootstrap_output_root(pins)
            if shutil.disk_usage(OUTPUT_ROOT).free < task.RESERVE + MAX_ARTIFACTS:
                raise ValueError("diagnostic requires 256 GiB final reserve plus artifact budget")
            pins.mkdir(OUTPUT_ROOT, name)
            artifacts = helpers.AttemptDirectory(attempt, pins)
            for child in ("input", "output"):
                artifacts.mkdir(child)
            result["helper_sources"] = {
                filename: helpers.task.file_identity(HERE / filename, task.MAX_JSON)
                for filename in HELPER_HASHES
            }
            if any(result["helper_sources"][filename]["sha256"] != expected
                   for filename, expected in HELPER_HASHES.items()):
                raise ValueError("reviewed helper changed since import")
            data = helpers.task.read_bytes(HERE / "dotnet_startup_diagnostic_task.py", task.MAX_JSON)
            if helpers.task.file_identity(HERE / "dotnet_startup_diagnostic_task.py", task.MAX_JSON) != TASK_IDENTITY:
                raise ValueError("fixed diagnostic task source changed")
            artifacts.write_new("input/dotnet_startup_diagnostic_task.py", data)
            result["task_source"] = TASK_IDENTITY
            pins.check()
            result["failure_stage"] = "image"
            docker = docker_factory(attempt, artifacts)
            image = docker.image_inspect()
            helpers.validate_image(image)
            artifacts.write_json("image-inspect.json", image)
            result["failure_stage"] = "container-create"
            pins.check()
            identifier = docker.create(helpers.create_arguments(attempt, attempt, name))
            result["container_id"] = identifier
            for filename in ("container-prestart.json", "container-start-boundary.json"):
                result["failure_stage"] = "container-prestart"
                observed = docker.inspect(identifier)
                helpers.validate_container(observed, identifier, name, attempt, attempt)
                artifacts.write_json(filename, observed)
                pins.check()
                verify_task_source(attempt)
            artifact_usage(attempt)
            result["failure_stage"] = "diagnostic"
            with artifacts.open_new("container.stdout") as stdout, artifacts.open_new("container.stderr") as stderr:
                pins.check()
                result["container_started"] = True
                attached_exit = docker.start_attached(identifier, stdout, stderr)
            ended = docker.inspect(identifier)
            artifacts.write_json("container-postdiagnostic.json", ended)
            helpers.require_owned_container(ended, identifier, name)
            state = ended.get("State", {})
            if state.get("Status") != "exited" or state.get("Running") is not False \
                    or state.get("Pid") != 0 or state.get("OOMKilled") is not False \
                    or state.get("Restarting") is not False or state.get("Paused") is not False \
                    or state.get("Dead") is not False or state.get("Error") != "" \
                    or type(ended.get("RestartCount")) is not int or ended["RestartCount"] != 0 \
                    or type(state.get("ExitCode")) is not int or state["ExitCode"] != attached_exit \
                    or state.get("StartedAt") in (None, helpers.ZERO_TIME) \
                    or state.get("FinishedAt") in (None, helpers.ZERO_TIME):
                raise ValueError("diagnostic real exit/OOM/restart evidence differs")
            result["container_exit"] = state["ExitCode"]
            result["failure_stage"] = "output-validation"
            built, files = validate_result(attempt / "output", state["ExitCode"])
            verify_task_source(attempt)
            result["task_source_preserved"] = True
            pins.check()
            result["task_result"], result["output_files"] = built, files
            result["status"], result["failure_stage"] = built["status"], built["failure_stage"]
            result["artifact_bytes_before_report"] = artifact_usage(attempt)
            if shutil.disk_usage(OUTPUT_ROOT).free < task.RESERVE:
                raise ValueError("diagnostic final disk reserve exhausted")
        except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.SubprocessError) as error:
            fail(result["failure_stage"], error)
        finally:
            try:
                pins.check()
                result["filesystem_ancestry_preserved"] = True
            except (OSError, ValueError) as error:
                result["filesystem_ancestry_preserved"] = False
                fail("filesystem-ancestry", error)
            if docker is not None and identifier is not None:
                result["cleanup"] = helpers.cleanup_container(docker, identifier, name)
                result["cleaned"] = result["cleanup"]["removed"] is True
                if not result["cleaned"]:
                    fail("cleanup", "owned diagnostic container removal unconfirmed")
            if artifacts is not None:
                try:
                    result["report_persisted"] = True
                    artifacts.replace_result(result)
                except (OSError, ValueError) as error:
                    result["report_persisted"] = False
                    result["filesystem_ancestry_preserved"] = False
                    fail("output-persistence", error)
                    try:
                        result["retained_attempt_path"] = os.readlink(
                            f"/proc/self/fd/{artifacts.directory_fd()}")
                        result["report_retained_via_fd"] = True
                        result["report_persisted"] = True
                        artifacts.replace_result(result, detached=True)
                    except (OSError, ValueError) as fallback:
                        result["report_persisted"] = False
                        fail("output-persistence", fallback)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = execute() if args.execute else plan()
    except (OSError, ValueError) as error:
        result = {**plan(), "status": "DOTNET_DIAGNOSTIC_FAILED", "errors": [str(error)]}
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(result["status"] in ("DOTNET_DIAGNOSTIC_FAILED", "DOTNET_STARTUP_OTHER_FAILURE"))


if __name__ == "__main__":
    raise SystemExit(main())
