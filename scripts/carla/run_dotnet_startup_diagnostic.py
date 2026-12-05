#!/usr/bin/env python3
"""Plan or run a fixed .NET startup diagnostic; never retry UBT or a build."""

from __future__ import annotations

from datetime import datetime, timezone
import argparse
from collections import deque
import copy
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import selectors
import shutil
import stat
import subprocess
import sys
import time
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
    "b033190": {
        "run_isolated_baseline.py": "95d324f6387ca16a68a17182752e980f894a811e25d73b34a7390eb76a2bfa45",
        "isolated_build_task.py": "ec45f713bdfd18f3f6b937449d3ea48f2f9fb5c1bfb74b8843c87469af95b51b",
    },
    "9238b6b": {
        "run_isolated_baseline.py": "95d324f6387ca16a68a17182752e980f894a811e25d73b34a7390eb76a2bfa45",
        "isolated_build_task.py": "46e54880e3dc939f8fa626b58a83c10b6dbfa94c424883c9e07dbd771b6f4251",
    },
    "0db625b": {
        "run_isolated_baseline.py": "e8b6570bbb967347b7fdcf1470d432dd7b0dbf6930edf28ba51ac6c480871b34",
        "isolated_build_task.py": "e658afbfb433da5941a4ff238c46037da74ebfde9d368e5200f5dbdd8fc87807",
    },
    "3cf2d2f": {
        "run_isolated_baseline.py": "bd58fd0371a19d04bc7c2dc2d86d3c55bd3d0e6e3a04258b59f51d635b73a0d3",
        "isolated_build_task.py": "bdb148cf39b51e6ddd82f66d1bf9a9a498e44fe3287867ebbf993c7391ea315d",
    },
    "a264108": {
        "run_isolated_baseline.py": "bd58fd0371a19d04bc7c2dc2d86d3c55bd3d0e6e3a04258b59f51d635b73a0d3",
        "isolated_build_task.py": "7826724c5d7ffab4c1d5aa9b037048a0b62fef67807062681dd515f6f99ea334",
    },
    "881e7cf": {
        "run_isolated_baseline.py": "716e71155028ebb2b9c34cdbe2d645834d54c67a0b115ade15d752ca5cd70748",
        "isolated_build_task.py": "c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451",
    },
    "6c3c2ed": {
        "run_isolated_baseline.py": "f961901eeed4cfd2066931451cbb64563ecab98ffdc51061898fb18b2d35b883",
        "isolated_build_task.py": "c7b6c9cc6f0727a4d592cea5f151caf234f320407c7c76e47559233ee9c96451",
    },
}
MAX_ARTIFACTS = 64 * 1024**2
HOST_STREAM = 8 * 1024**2
MAX_INSPECT = 128 * 1024
WATCH_INTERVAL = 0.1
WATCH_MAX_GAP = 1.0
WATCH_SAMPLES = 64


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
for filename in HELPER_REVISIONS["b033190"]:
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


def planned_command(profile: str = task.CONTROL) -> list[str]:
    task.process_fsize(profile)
    argv = [
        "/usr/bin/env", "-i",
        *(f"{key}={value}" for key, value in task.build_environment().items()),
        "/usr/bin/python3", "-I", "-B", "-S", "/task/dotnet_startup_diagnostic_task.py",
    ]
    return argv + (["--profile", profile] if profile == task.TREATMENT else [])


def mount_table(_unused: Path, attempt: Path) -> dict[str, tuple[Path, bool]]:
    return {"/task": (attempt / "input", True), "/output": (attempt / "output", False)}


# A private imported helper module supplies the same strict inspector/cleanup.
# Its expected command, ownership namespace and exact binds are diagnostic-specific.
helpers.LABEL = "com.carla.dotnet-startup"
helpers.planned_command = planned_command
helpers.mount_table = mount_table


def create_arguments(attempt: Path, name: str, profile: str) -> list[str]:
    fsize = task.process_fsize(profile)
    args = helpers.create_arguments(attempt, attempt, name)
    old = f"fsize={task.FILE_LIMIT}:{task.FILE_LIMIT}"
    if args.count(old) != 1:
        raise ValueError("reviewed control fsize declaration changed")
    args[args.index(old)] = f"fsize={fsize}:{fsize}"
    return args + (["--profile", profile] if profile == task.TREATMENT else [])


def validate_container(value: dict, identifier: str, name: str, attempt: Path, profile: str) -> None:
    fsize = task.process_fsize(profile)
    if profile == task.TREATMENT:
        host, config = value.get("HostConfig"), value.get("Config")
        if type(host) is not dict or type(config) is not dict:
            raise ValueError("effective treatment configuration missing")
        expected = [{"Name": "core", "Soft": 0, "Hard": 0},
                    {"Name": "fsize", "Soft": fsize, "Hard": fsize}]
        limits = host.get("Ulimits")
        if type(limits) is not list or any(type(item) is not dict for item in limits) \
                or sorted(limits, key=lambda item: str(item.get("Name"))) != expected \
                or any(type(item.get(key)) is not int for item in limits for key in ("Soft", "Hard")):
            raise ValueError("effective treatment fsize differs")
        if value.get("Args") != planned_command(profile)[1:] \
                or config.get("Cmd") != planned_command(profile)[1:]:
            raise ValueError("effective treatment profile/command differs")
        # Normalize only the two explicitly reviewed differences for the pinned inspector.
        value = copy.deepcopy(value)
        value["HostConfig"]["Ulimits"] = [
            {"Name": "core", "Soft": 0, "Hard": 0},
            {"Name": "fsize", "Soft": task.FILE_LIMIT, "Hard": task.FILE_LIMIT},
        ]
        value["Args"] = value["Config"]["Cmd"] = planned_command()[1:]
    helpers.validate_container(value, identifier, name, attempt, attempt)


def artifact_layout(profile=task.CONTROL):
    task.process_fsize(profile)
    return {
        "": {"input", "output", "docker-config", "image-inspect.json",
             "container-prestart.json", "container-start-boundary.json",
             "container-postdiagnostic.json", "container.stdout", "container.stderr",
             "runner-result.json"},
        "input": {"dotnet_startup_diagnostic_task.py"},
        "output": ({"version.stdout", "version.stderr", "task-result.json"}
                   if profile == task.TREATMENT else task.OUTPUT_NAMES),
        "docker-config": set(),
    }


def available_bytes(fd: int) -> int:
    value = os.fstatvfs(fd)
    return value.f_bavail * value.f_frsize


def watchdog_policy() -> dict:
    return {"interval_seconds": WATCH_INTERVAL, "max_gap_seconds": WATCH_MAX_GAP,
            "sample_limit": WATCH_SAMPLES, "regular_file_abort_bytes": task.FILE_LIMIT,
            "aggregate_abort_bytes": MAX_ARTIFACTS, "reserve_bytes": task.RESERVE,
            "free_loss_abort_bytes": MAX_ARTIFACTS}


class Watchdog:
    """Synchronous attached-loop observations; no background worker or Docker calls."""

    def __init__(self, artifacts):
        self.artifacts, self.pins = artifacts, artifacts.pins
        self.files, self.samples, self.errors = {}, deque(maxlen=WATCH_SAMPLES), []
        self.active = self.finished = self.closed = False
        self.last = None
        self.baseline = available_bytes(artifacts.directory_fd())
        if type(self.baseline) is not int or self.baseline < task.RESERVE + MAX_ARTIFACTS:
            raise ValueError("watchdog fresh-attempt reserve plus output budget unavailable")
        self.count = self.max_file = self.max_logical = self.max_allocated = self.max_loss = 0
        self.min_free, self.max_gap = self.baseline, 0.0

    def sample(self, force=False):
        now = time.monotonic()
        if not force and self.last is not None and now - self.last < WATCH_INTERVAL:
            return
        try:
            self.pins.check()
            seen, logical, allocated, maximum = set(), 0, 0, 0
            for relative, names in artifact_layout(task.TREATMENT).items():
                if self.artifacts.path / relative not in self.pins.pins:
                    if relative == "docker-config":
                        continue
                    raise ValueError("watchdog directory was not pinned")
                parent = self.artifacts.directory_fd(relative)
                allocated += os.fstat(parent).st_blocks * 512
                with os.scandir(parent) as entries:
                    for entry in entries:
                        if entry.name not in names or len(seen) >= 32:
                            raise ValueError("watchdog unknown/count-bounded entry")
                        metadata = entry.stat(follow_symlinks=False)
                        key = str(Path(relative) / entry.name)
                        if relative == "" and entry.name in ("input", "output", "docker-config"):
                            fd = self.artifacts.directory_fd(entry.name)
                            if helpers.BindPins.identity(metadata) != helpers.BindPins.identity(os.fstat(fd)):
                                raise ValueError("watchdog directory replaced")
                            continue
                        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
                                or metadata.st_uid != os.geteuid() or metadata.st_mode & 0o022:
                            raise ValueError("watchdog unsafe/special entry")
                        identity = helpers.BindPins.identity(metadata)
                        if key not in self.files:
                            fd = os.open(entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                            self.files[key] = (fd, identity)
                        fd, expected = self.files[key]
                        if identity != expected or helpers.BindPins.identity(os.fstat(fd)) != expected:
                            raise ValueError("watchdog file replaced")
                        seen.add(key)
                        logical += metadata.st_size
                        allocated += metadata.st_blocks * 512
                        maximum = max(maximum, metadata.st_size)
            if set(self.files) != seen:
                raise ValueError("watchdog previously observed file missing")
            free = available_bytes(self.artifacts.directory_fd())
            self.pins.check()
            ended = time.monotonic()
            gap = max(0.0, ended - self.last) if self.active and self.last is not None else 0.0
            self.last = ended
            self.count += 1
            loss = max(0, self.baseline - free)
            self.max_gap, self.min_free = max(self.max_gap, gap), min(self.min_free, free)
            self.max_file, self.max_logical = max(self.max_file, maximum), max(self.max_logical, logical)
            self.max_allocated, self.max_loss = max(self.max_allocated, allocated), max(self.max_loss, loss)
            self.samples.append({"sequence": self.count, "phase": "attached" if self.active else "final",
                                 "at_seconds": ended, "gap_seconds": gap,
                                 "file_bytes": maximum, "logical_bytes": logical,
                                 "allocated_bytes": allocated, "free_bytes": free, "free_loss_bytes": loss})
            violations = [name for name, failed in (
                ("gap", gap > WATCH_MAX_GAP), ("regular-file-logical", maximum > task.FILE_LIMIT),
                ("aggregate-logical", logical > MAX_ARTIFACTS), ("aggregate-allocation", allocated > MAX_ARTIFACTS),
                ("free-reserve", free < task.RESERVE), ("filesystem-free-loss", loss > MAX_ARTIFACTS),
            ) if failed]
            if violations:
                raise ValueError("watchdog sampled threshold/gap exceeded: " + ", ".join(violations))
        except Exception as error:
            self.errors.append(str(error)[:1024])
            raise ValueError("host watchdog failed: " + str(error)) from error

    def start(self):
        self.active = True
        self.last = time.monotonic()
        self.sample(force=True)

    def finish(self):
        try:
            self.sample(force=True)
        finally:
            self.active, self.finished = False, True

    def close(self):
        self.closed = not any(error.startswith("watchdog FD close:") for error in self.errors)
        for fd, _ in self.files.values():
            try:
                os.close(fd)
            except OSError as error:
                self.closed = False
                self.errors.append("watchdog FD close: " + str(error)[:1024])
        self.files.clear()

    def report(self):
        return {"schema_version": 1, "driver": "ATTACHED_LOOP", "policy": watchdog_policy(),
                "baseline_free_bytes": self.baseline, "sample_count": self.count,
                "max_gap_seconds": self.max_gap, "max_file_bytes": self.max_file,
                "max_logical_bytes": self.max_logical, "max_allocated_bytes": self.max_allocated,
                "min_free_bytes": self.min_free, "max_free_loss_bytes": self.max_loss,
                "samples": list(self.samples), "errors": list(self.errors),
                "active": self.active, "finished": self.finished, "closed": self.closed}


def validate_watchdog(value: dict) -> None:
    if type(value) is not dict or type(value.get("schema_version")) is not int or value["schema_version"] != 1 \
            or value.get("driver") != "ATTACHED_LOOP" or value.get("errors") != [] \
            or any(value.get(key) is not expected for key, expected in (
                ("active", False), ("finished", True), ("closed", True))) \
            or json.dumps(value.get("policy"), sort_keys=True) != json.dumps(watchdog_policy(), sort_keys=True):
        raise ValueError("host watchdog incomplete/failed or policy drift")
    for key in ("baseline_free_bytes", "sample_count", "max_file_bytes", "max_logical_bytes",
                "max_allocated_bytes", "min_free_bytes", "max_free_loss_bytes"):
        if type(value.get(key)) is not int or value[key] < 0:
            raise ValueError("host watchdog integer evidence missing")
    gap = value.get("max_gap_seconds")
    if type(gap) not in (int, float) or not math.isfinite(gap) or not 0 <= gap <= WATCH_MAX_GAP \
            or value["sample_count"] < 2 or value["min_free_bytes"] < task.RESERVE \
            or value["max_file_bytes"] > task.FILE_LIMIT \
            or max(value["max_logical_bytes"], value["max_allocated_bytes"],
                   value["max_free_loss_bytes"]) > MAX_ARTIFACTS:
        raise ValueError("host watchdog observed threshold/gap violation")
    samples = value.get("samples")
    if type(samples) is not list or len(samples) != min(value["sample_count"], WATCH_SAMPLES):
        raise ValueError("host watchdog sample evidence missing")
    previous = None
    final_seen = False
    for index, sample in enumerate(samples, value["sample_count"] - len(samples) + 1):
        if type(sample) is not dict or type(sample.get("sequence")) is not int or sample["sequence"] != index:
            raise ValueError("host watchdog sample sequence differs")
        if sample.get("phase") not in ("attached", "final") \
                or final_seen and sample["phase"] != "final":
            raise ValueError("host watchdog observation phase differs")
        final_seen = final_seen or sample["phase"] == "final"
        for key in ("at_seconds", "gap_seconds"):
            if type(sample.get(key)) not in (int, float) or not math.isfinite(sample[key]) or sample[key] < 0:
                raise ValueError("host watchdog time evidence differs")
        if previous is not None and sample["at_seconds"] < previous:
            raise ValueError("host watchdog time went backwards")
        if previous is not None and sample["phase"] == "attached" \
                and sample["gap_seconds"] != sample["at_seconds"] - previous:
            raise ValueError("host watchdog sampling interval differs")
        previous = sample["at_seconds"]
        for key, summary in (("file_bytes", "max_file_bytes"), ("logical_bytes", "max_logical_bytes"),
                             ("allocated_bytes", "max_allocated_bytes"), ("free_loss_bytes", "max_free_loss_bytes")):
            if type(sample.get(key)) is not int or not 0 <= sample[key] <= value[summary]:
                raise ValueError("host watchdog sample exceeds summary")
        if type(sample.get("free_bytes")) is not int or sample["free_bytes"] < value["min_free_bytes"] \
                or sample["free_loss_bytes"] != max(0, value["baseline_free_bytes"] - sample["free_bytes"]) \
                or sample["gap_seconds"] > gap:
            raise ValueError("host watchdog free/gap evidence differs")
    if not any(sample["phase"] == "attached" for sample in samples):
        raise ValueError("host watchdog has no attached observations")


def validate_report_headroom(observed: dict) -> None:
    allocation = 2 * task.MAX_JSON
    violations = [name for name, failed in (
        ("aggregate-logical", observed["max_logical_bytes"] + task.MAX_JSON > MAX_ARTIFACTS),
        ("aggregate-allocation", observed["max_allocated_bytes"] + allocation > MAX_ARTIFACTS),
        ("free-reserve", observed["min_free_bytes"] - allocation < task.RESERVE),
        ("filesystem-free-loss", observed["max_free_loss_bytes"] + allocation > MAX_ARTIFACTS),
    ) if failed]
    if violations:
        raise ValueError("watchdog final report headroom insufficient: " + ", ".join(violations))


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

    def start_attached(self, identifier, stdout, stderr, watcher=None):
        if watcher is not None:
            return self._watched_attach(identifier, stdout, stderr, watcher)
        return self.call(["container", "start", "--attach", identifier],
                         timeout=task.MAX_SECONDS, sinks=(stdout, stderr), check=False).returncode

    def _watched_attach(self, identifier, stdout, stderr, watcher):
        argv = [*self.prefix, "container", "start", "--attach", identifier]
        deadline = time.monotonic() + task.MAX_SECONDS
        sinks = (LimitedSink(stdout), LimitedSink(stderr))
        with subprocess.Popen(
            argv, env={"PATH": helpers.DOCKER_PATH, "LANG": "C", "LC_ALL": "C"},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            pass_fds=getattr(self, "client_fds", ()),
        ) as process:
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ, 0)
                    selector.register(process.stderr, selectors.EVENT_READ, 1)
                    while selector.get_map() or process.poll() is None:
                        if time.monotonic() >= deadline:
                            raise subprocess.TimeoutExpired(argv, task.MAX_SECONDS)
                        watcher.sample()
                        for key, _ in selector.select(WATCH_INTERVAL):
                            block = os.read(key.fileobj.fileno(), 65536)
                            if not block:
                                selector.unregister(key.fileobj)
                                continue
                            sinks[key.data].write(block)
                            sinks[key.data].flush()
                return process.wait(timeout=5)
            finally:
                # Kill only the attached client here; serial owned-container cleanup follows.
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)


def plan(profile: str = task.CONTROL) -> dict:
    fsize = task.process_fsize(profile)
    return {
        "schema_version": 1, "status": "PLAN_ONLY", "image_id": helpers.IMAGE_ID,
        "profile": profile, "expected_fsize_bytes": fsize,
        "output_root": str(OUTPUT_ROOT), "scope": task.SCOPE.copy(),
        "bridge": "NOT_IMPLEMENTED", "source_to_binary": "UNKNOWN",
        "historical_build_status": "BUILD_FAILED", "cause_status": "UNRESOLVED",
        "cause_confirmed": False, "source_mounts": [], "helper_revision": HELPER_REVISION,
        "commands": {name: task.command(name) for name in (
            ("version",) if profile == task.TREATMENT else ("list-runtimes", "list-sdks", "version", "gdb"))},
        "gdb_condition": (None if profile == task.TREATMENT else
                          "Only when the initial fixed dotnet --version returns -SIGXFSZ."),
        "expected_sdk_version": task.EXPECTED_SDK if profile == task.TREATMENT else None,
        "watchdog_policy": watchdog_policy() if profile == task.TREATMENT else None,
        "environment": task.build_environment(),
        "limits": {
            "cpus": 2, "memory": helpers.MEMORY, "memory_swap": helpers.MEMORY, "pids": 512,
            "container_seconds": task.MAX_SECONDS, "command_seconds": task.COMMAND_SECONDS,
            "gdb_seconds": task.GDB_SECONDS, "command_stream_bytes": task.MAX_STREAM,
            "attached_stream_bytes": HOST_STREAM, "artifact_bytes": MAX_ARTIFACTS,
            "task_output_bytes": task.MAX_OUTPUT, "file_bytes": fsize,
            "core_bytes": 0, "final_reserve_bytes": task.RESERVE,
        },
    }


def artifact_usage(attempt: Path, profile: str = task.CONTROL) -> int:
    allowed = artifact_layout(profile)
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


def file_manifest(output: Path, profile: str = task.CONTROL) -> dict:
    names = artifact_layout(profile)["output"]
    result = {}
    with helpers.task.directory_fd(output) as parent, os.scandir(parent) as entries:
        for count, entry in enumerate(entries):
            if count >= len(names) or entry.name not in names:
                raise ValueError("unexpected task output")
            maximum = task.MAX_STREAM if entry.name.endswith((".stdout", ".stderr")) else task.MAX_JSON
            result[entry.name] = helpers.task.file_identity(output / entry.name, maximum)
    return result


def validate_result(output: Path, observed_exit: int, profile: str = task.CONTROL) -> tuple[dict, dict]:
    fsize = task.process_fsize(profile)
    value = helpers.task.strict_json(helpers.task.read_bytes(output / "task-result.json", task.MAX_JSON))
    for key, expected in (
        ("schema_version", 1), ("task_exit", observed_exit), ("scope", task.SCOPE),
        ("bridge", "NOT_IMPLEMENTED"), ("source_to_binary", "UNKNOWN"),
        ("historical_build_status", "BUILD_FAILED"), ("cause_status", "UNRESOLVED"),
        ("cause_confirmed", False),
        ("profile", profile), ("expected_fsize_bytes", fsize),
    ):
        if value.get(key) != expected or type(value.get(key)) is not type(expected):
            raise ValueError(f"diagnostic task identity differs: {key}")
    if any(flag is not False for flag in value["scope"].values()):
        raise ValueError("diagnostic cannot promote runtime scope")
    if json.dumps(value.get("limits"), sort_keys=True) != json.dumps(task.task_limits(profile), sort_keys=True):
        raise ValueError("diagnostic task limits differ")
    files = file_manifest(output, profile)
    if sum(identity["bytes"] for identity in files.values()) > task.MAX_OUTPUT:
        raise ValueError("diagnostic task aggregate exceeds bound")
    if value.get("status") == "DOTNET_DIAGNOSTIC_FAILED":
        if observed_exit == 0 or not value.get("errors"):
            raise ValueError("failed diagnostic has no failure evidence")
        return value, files
    effective = value.get("effective_fsize")
    if type(effective) is not list or effective != [fsize, fsize] \
            or any(type(item) is not int for item in effective):
        raise ValueError("diagnostic effective task fsize differs")
    commands = value.get("commands")
    if not isinstance(commands, dict) or (
        set(commands) != {"version"} if profile == task.TREATMENT else
        not {"list-runtimes", "list-sdks", "version"}.issubset(commands)
        or bool(set(commands) - {"list-runtimes", "list-sdks", "version", "gdb"})
    ):
        raise ValueError("diagnostic command set differs")
    for name, record in commands.items():
        if not isinstance(record, dict) \
                or record.get("argv") != task.command(name) or record.get("environment") != task.build_environment() \
                or record.get("cwd") != "/output" \
                or record.get("timeout_seconds") != (task.GDB_SECONDS if name == "gdb" else task.COMMAND_SECONDS) \
                or type(record.get("timeout_seconds")) is not int \
                or type(record.get("timed_out")) is not bool \
                or record.get("capture_error") is not None and type(record["capture_error"]) is not str \
                or type(record.get("returncode")) is not int:
            raise ValueError("diagnostic actual command/environment/exit differs")
        expected_signal = signal_name(record["returncode"])
        if record.get("signal") != expected_signal:
            raise ValueError("diagnostic signal differs from real returncode")
        for suffix in ("stdout", "stderr"):
            if json.dumps(record.get("logs", {}).get(suffix), sort_keys=True) \
                    != json.dumps(files.get(f"{name}.{suffix}"), sort_keys=True):
                raise ValueError("diagnostic retained log hash differs")
    if profile == task.TREATMENT:
        stdout = helpers.task.read_bytes(output / "version.stdout", task.MAX_STREAM)
        matches = stdout == (task.EXPECTED_SDK + "\n").encode()
        expected = task.treatment_status(commands, stdout)
        if value.get("status") != expected or value.get("version_output_matches") is not matches \
                or value.get("expected_sdk_version") != task.EXPECTED_SDK \
                or value.get("selected_runtime") != {"status": "UNKNOWN"} \
                or any(key.startswith(("gdb", "sdk_", "inventory")) for key in value) \
                or observed_exit != (0 if expected == "DOTNET_FSIZE_TREATMENT_PASSED" else 1) \
                or type(value.get("errors")) is not list \
                or bool(value["errors"]) != (expected == "DOTNET_FSIZE_TREATMENT_FAILED"):
            raise ValueError("treatment outcome differs from retained fixed version/profile")
        validate_tools(value, treatment=True)
        return value, files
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
    validate_tools(value)
    return value, files


def validate_tools(value, treatment=False):
    tools = value.get("tools")
    if not isinstance(tools, dict):
        raise ValueError("diagnostic image tool identities missing")
    if treatment and set(tools) != {"dotnet"}:
        raise ValueError("treatment cannot run additional tools")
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


def execute(docker_factory=DockerCLI, profile: str = task.CONTROL) -> dict:
    task.process_fsize(profile)
    if (os.geteuid(), os.getegid()) != (1000, 1000):
        raise ValueError("diagnostic requires invoking user 1000:1000")
    result = {
        **plan(profile), "status": "DOTNET_DIAGNOSTIC_FAILED", "failure_stage": "initialization",
        "container_started": False, "cleaned": False, "errors": [], "report_persisted": False,
    }
    docker = identifier = artifacts = watcher = None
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
            if profile == task.TREATMENT:
                watcher = Watchdog(artifacts)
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
            identifier = docker.create(create_arguments(attempt, name, profile))
            result["container_id"] = identifier
            for filename in ("container-prestart.json", "container-start-boundary.json"):
                result["failure_stage"] = "container-prestart"
                observed = docker.inspect(identifier)
                validate_container(observed, identifier, name, attempt, profile)
                artifacts.write_json(filename, observed)
                pins.check()
                verify_task_source(attempt)
            artifact_usage(attempt, profile)
            result["failure_stage"] = "diagnostic"
            with artifacts.open_new("container.stdout") as stdout, artifacts.open_new("container.stderr") as stderr:
                pins.check()
                try:
                    if watcher is not None:
                        watcher.start()
                        result["container_started"] = True
                        attached_exit = docker.start_attached(identifier, stdout, stderr, watcher=watcher)
                    else:
                        result["container_started"] = True
                        attached_exit = docker.start_attached(identifier, stdout, stderr)
                finally:
                    if watcher is not None and watcher.active:
                        watcher.finish()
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
            built, files = validate_result(attempt / "output", state["ExitCode"], profile)
            verify_task_source(attempt)
            result["task_source_preserved"] = True
            pins.check()
            result["task_result"], result["output_files"] = built, files
            result["status"], result["failure_stage"] = built["status"], built["failure_stage"]
            result["artifact_bytes_before_report"] = artifact_usage(attempt, profile)
            if shutil.disk_usage(OUTPUT_ROOT).free < task.RESERVE:
                raise ValueError("diagnostic final disk reserve exhausted")
        except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.SubprocessError) as error:
            fail(result["failure_stage"], error)
        finally:
            if watcher is not None and watcher.active:
                try:
                    watcher.finish()
                except (OSError, ValueError) as error:
                    fail("host-watchdog", error)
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
            if watcher is not None:
                try:
                    watcher.sample(force=True)
                except (OSError, ValueError) as error:
                    fail("host-watchdog", error)
                finally:
                    watcher.close()
                    result["watchdog"] = watcher.report()
                try:
                    validate_watchdog(result["watchdog"])
                    # Budget the bounded report, block rounding and directory finalization.
                    validate_report_headroom(result["watchdog"])
                except (OSError, ValueError) as error:
                    fail("host-watchdog", error)
            if artifacts is not None:
                try:
                    result["report_persisted"] = True
                    if profile == task.TREATMENT and len(
                            (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()) > task.MAX_JSON:
                        raise ValueError("bounded treatment report exceeds JSON limit")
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
    parser.add_argument("--profile", choices=task.PROFILES, default=task.CONTROL)
    args = parser.parse_args(argv)
    try:
        result = execute(profile=args.profile) if args.execute else plan(args.profile)
    except (OSError, ValueError) as error:
        result = {**plan(args.profile), "status": "DOTNET_DIAGNOSTIC_FAILED", "errors": [str(error)]}
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(result["status"] in (
        "DOTNET_DIAGNOSTIC_FAILED", "DOTNET_STARTUP_OTHER_FAILURE", "DOTNET_FSIZE_TREATMENT_FAILED",
    ))


if __name__ == "__main__":
    raise SystemExit(main())
