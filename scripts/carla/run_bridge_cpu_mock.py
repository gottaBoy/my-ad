#!/usr/bin/env python3
"""Build reviewed local bridge mock sources and validate 17 bounded CPU cases."""

from contextlib import ExitStack
from datetime import datetime, timezone
from functools import partial
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import selectors
import shutil
import signal
import stat
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "scripts/carla/bridge_mock"
CONTROLLER = Path(__file__).resolve()
CANONICAL_SOURCE_NAMES = ("carla_compute_worker.h", "carla_owner_admission.h")
SOURCE_NAMES = ("bridge.h", "bridge.cpp", "probe.cpp", *CANONICAL_SOURCE_NAMES)
SCENARIOS = {
    "snapshot-move": (1, 0),
    "unsupported-inputs": (0, 0),
    "disabled-fallback": (1, 1),
    "startup-failure": (1, 1),
    "allocation-failure": (1, 1),
    "queue-full": (3, 1),
    "completion-visibility": (1, 0),
    "spurious-wakeup": (1, 0),
    "cancel-queued": (2, 1),
    "deadline-running": (1, 0),
    "recursive-submit": (1, 0),
    "owner-shutdown": (1, 0),
    "generation-poison": (1, 0),
    "result-propagation": (4, 0),
    "worker-exception": (1, 0),
    "consume-once": (1, 0),
    "joined-shutdown": (2, 0),
}
BOUNDARIES = {
    "engine_integration": False,
    "gpu_runtime_tested": False,
    "carla_runtime_accepted": False,
    "fault_reproduced": False,
}
COMPILE_ARGUMENTS = (
    "-std=c++17", "-O2", "-g", "-DNDEBUG", "-Wall", "-Wextra", "-Werror",
    "-pthread", "bridge.cpp", "probe.cpp", "-o", "bridge_cpu_mock",
)
MAX_SOURCE_BYTES = 4 * 1024**2
MAX_LOG_BYTES = 4 * 1024**2
MAX_MAPS_BYTES = 4 * 1024**2
COMPILER_FILE_BYTES = 64 * 1024**2
RUNTIME_FILE_BYTES = 4 * 1024**2
MAX_MAPPED_FILE_BYTES = 128 * 1024**2
MAX_MAP_ENTRIES = 4096
MAX_DEPENDENCIES = 16
MEMORY_BYTES = 1024**3
TOTAL_WALL_SECONDS = 180
COMPILE_WALL_SECONDS = 60
CASE_WALL_SECONDS = 10
GPU_WORDS = (
    "nvidia", "vulkan", "cuda", "libdrm", "opencl", "libegl", "libglx",
    "libgldispatch", "libgl.so", "libopengl", "libgles", "/dri/", "gallium",
    "libgbm", "libvdpau", "libva.so", "libamd", "libhip", "libhsa",
)
SYSTEM_LIBRARY = re.compile(
    r"(?:lib(?:c|m|pthread|dl|rt|stdc\+\+|gcc_s|atomic)\.so(?:\.[0-9]+)*"
    r"|lib(?:c|m|pthread|dl|rt)-[0-9.]+\.so"
    r"|ld-linux[^/]*\.so(?:\.[0-9]+)*|ld-[0-9.]+\.so)"
)
MAP_LINE = re.compile(
    r"([0-9a-f]+)-([0-9a-f]+) ([r-][w-][x-][ps]) ([0-9a-f]+) "
    r"([0-9a-f]+):([0-9a-f]+) +([0-9]+)(?: +(.*))?"
)


def source_path(name):
    return (SOURCE.parent if name in CANONICAL_SOURCE_NAMES else SOURCE) / name


def strict_json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError(f"non-finite JSON constant: {value}")

    try:
        value = json.loads(data, object_pairs_hook=unique, parse_constant=invalid_constant)
    except (UnicodeError, ValueError, RecursionError) as error:
        raise ValueError(f"invalid JSON: {error}") from error
    if type(value) is not dict:
        raise ValueError("native JSON must be an object")
    return value


def expected_result(scenario):
    if scenario not in SCENARIOS:
        raise ValueError("unknown bridge CPU scenario")
    calls, fallbacks = SCENARIOS[scenario]
    return {
        "schema_version": 1,
        "status": "BRIDGE_CPU_MOCK_CASE_PASS",
        "scenario": scenario,
        "driver_calls": calls,
        "fallback_calls": fallbacks,
        "all_workers_joined": True,
        **BOUNDARIES,
    }


def validate_result(data, scenario):
    result = strict_json(data)
    expected = expected_result(scenario)
    if result != expected or any(
        type(result[key]) is not type(value) for key, value in expected.items()
    ):
        raise ValueError("native JSON keys, types, values, or scenario counts differ")
    return result


def directory_fd(path):
    """Pin every directory component without following a symlink."""
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("path must be absolute without traversal")
    current = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            following = os.open(
                part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=current
            )
            os.close(current)
            current = following
        return current
    except BaseException:
        os.close(current)
        raise


def bounded_read(path, maximum):
    with ExitStack() as stack:
        parent = directory_fd(path.parent)
        stack.callback(os.close, parent)
        fd = os.open(
            path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent
        )
        stack.callback(os.close, fd)
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or not 0 <= before.st_size <= maximum:
            raise ValueError(f"not a bounded regular file: {path}")
        data = bytearray()
        while len(data) <= maximum:
            block = os.read(fd, min(65536, maximum + 1 - len(data)))
            if not block:
                break
            data.extend(block)
        after = os.fstat(fd)
        current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        fields = ("st_dev", "st_ino", "st_size", "st_mode", "st_mtime_ns", "st_ctime_ns")
        if len(data) > maximum or any(
            getattr(before, field) != getattr(after, field)
            or getattr(before, field) != getattr(current, field) for field in fields
        ):
            raise ValueError(f"file changed or exceeded read bound: {path}")
        receipt = {
            "device": before.st_dev, "inode": before.st_ino, "bytes": before.st_size,
            "mode": before.st_mode, "mtime_ns": before.st_mtime_ns,
            "ctime_ns": before.st_ctime_ns, "sha256": hashlib.sha256(data).hexdigest(),
        }
        return bytes(data), receipt


def new_file(path):
    parent = directory_fd(path.parent)
    try:
        return os.open(
            path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600, dir_fd=parent,
        )
    finally:
        os.close(parent)


def write_new(path, data):
    with os.fdopen(new_file(path), "wb") as stream:
        stream.write(data)


def write_json(path, value):
    write_new(path, (json.dumps(value, indent=2, allow_nan=False) + "\n").encode())


def verify_receipt(path, maximum, expected):
    _, actual = bounded_read(path, maximum)
    if actual != expected:
        raise ValueError(f"file drift or artifact overwrite: {path}")


def clean_environment(temporary, maps=None):
    environment = {
        "PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C",
        "CUDA_VISIBLE_DEVICES": "-1", "NVIDIA_VISIBLE_DEVICES": "void",
        "TMPDIR": str(temporary),
    }
    if maps is not None:
        environment["CARLA_BRIDGE_MOCK_MAPS"] = str(maps)
    return environment


def child_limits(phase, affinity):
    if phase not in ("compile", "runtime") or not 1 <= len(affinity) <= 2:
        raise ValueError("invalid fixed child policy")
    for kind, ceiling in (
        (resource.RLIMIT_AS, MEMORY_BYTES),
        (resource.RLIMIT_CPU, COMPILE_WALL_SECONDS if phase == "compile" else CASE_WALL_SECONDS),
        (resource.RLIMIT_FSIZE, COMPILER_FILE_BYTES if phase == "compile" else RUNTIME_FILE_BYTES),
        (resource.RLIMIT_CORE, 0),
    ):
        _, hard = resource.getrlimit(kind)
        bound = ceiling if hard == resource.RLIM_INFINITY else min(ceiling, hard)
        resource.setrlimit(kind, (bound, bound))
    os.sched_setaffinity(0, affinity)


def kill_process(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait(timeout=5)


def run_command(command, cwd, directory, phase, deadline, environment, affinity):
    """Drain pipes into bounded exclusive logs, including on timeout or spawn failure."""
    stdout_path, stderr_path = directory / "stdout", directory / "stderr"
    write_json(directory / "command.json", {"argv": command, "cwd": str(cwd)})
    record = {
        "command": command, "cwd": str(cwd), "stdout": str(stdout_path),
        "stderr": str(stderr_path), "exit": str(directory / "exit"),
        "returncode": None, "timed_out": False,
    }
    process = None
    wall_limit = COMPILE_WALL_SECONDS if phase == "compile" else CASE_WALL_SECONDS
    end = min(deadline, time.monotonic() + wall_limit)
    try:
        with ExitStack() as stack:
            logs = [stack.enter_context(os.fdopen(new_file(path), "wb"))
                    for path in (stdout_path, stderr_path)]
            if time.monotonic() >= end:
                record["timed_out"] = True
                raise ValueError("wall-time limit exceeded before process start")
            process = subprocess.Popen(
                command, cwd=cwd, env=environment, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                preexec_fn=partial(child_limits, phase, affinity),
            )
            selector = stack.enter_context(selectors.DefaultSelector())
            for pipe, log in zip((process.stdout, process.stderr), logs):
                stack.callback(pipe.close)
                selector.register(pipe, selectors.EVENT_READ, [log, 0])
            while selector.get_map():
                remaining = end - time.monotonic()
                if remaining <= 0:
                    record["timed_out"] = True
                    raise ValueError("process wall-time limit exceeded")
                for key, _ in selector.select(min(0.1, remaining)):
                    log, count = key.data
                    block = os.read(key.fd, min(65536, MAX_LOG_BYTES + 1 - count))
                    if not block:
                        selector.unregister(key.fileobj)
                        continue
                    log.write(block[:MAX_LOG_BYTES - count])
                    key.data[1] += len(block)
                    if key.data[1] > MAX_LOG_BYTES:
                        raise ValueError("process log byte limit exceeded")
            try:
                record["returncode"] = process.wait(timeout=max(0.001, end - time.monotonic()))
            except subprocess.TimeoutExpired as error:
                record["timed_out"] = True
                raise ValueError("process wall-time limit exceeded") from error
    except (OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        record["error"] = str(error) or "runner interrupted"
        if process is not None:
            kill_process(process)
            record["returncode"] = process.returncode
    write_new(directory / "exit", (json.dumps(record["returncode"]) + "\n").encode())
    write_json(directory / "process.json", record)
    return record


def validate_process(record):
    raw_exit, _ = bounded_read(Path(record["exit"]), 64)
    try:
        exit_code = json.loads(raw_exit)
    except (UnicodeError, ValueError) as error:
        raise ValueError("invalid raw process exit") from error
    if (type(exit_code) is not int or type(record["returncode"]) is not int
            or exit_code != record["returncode"] or exit_code != 0
            or record.get("error") or record["timed_out"] is not False):
        raise ValueError(f"process failed: {record.get('error', exit_code)}")
    stdout, _ = bounded_read(Path(record["stdout"]), MAX_LOG_BYTES)
    stderr, _ = bounded_read(Path(record["stderr"]), MAX_LOG_BYTES)
    if stderr:
        raise ValueError("process stderr is not empty")
    return stdout


def validate_maps(path, executable, binary_receipt):
    data, _ = bounded_read(path, MAX_MAPS_BYTES)
    if not data or not data.endswith(b"\n"):
        raise ValueError("missing or incomplete process maps")
    try:
        text = data.decode("utf-8", "strict")
    except UnicodeError as error:
        raise ValueError("invalid process maps encoding") from error
    dependencies, executable_seen = {}, False
    lines = text.splitlines()
    if len(lines) > MAX_MAP_ENTRIES:
        raise ValueError("too many process maps entries")
    for line in lines:
        match = MAP_LINE.fullmatch(line)
        if not match:
            raise ValueError("malformed process maps line")
        start, end, permissions, _, major, minor, inode, mapped = match.groups()
        if int(start, 16) >= int(end, 16):
            raise ValueError("invalid process maps address interval")
        mapped = mapped or ""
        if any(word in mapped.lower() for word in GPU_WORDS):
            raise ValueError(f"GPU/driver mapping is forbidden: {mapped}")
        if not mapped.startswith("/"):
            if int(inode) or (mapped and mapped not in (
                "[heap]", "[stack]", "[vdso]", "[vvar]", "[vvar_vclock]", "[vsyscall]",
            )):
                raise ValueError("unexpected anonymous or special mapping")
            if "x" in permissions and mapped not in ("[vdso]", "[vsyscall]"):
                raise ValueError("unexpected anonymous executable mapping")
            continue
        if mapped.endswith(" (deleted)") or "\\" in mapped:
            raise ValueError("deleted or escaped file mapping")
        candidate = Path(mapped)
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError) as error:
            raise ValueError(f"cannot resolve mapped path {mapped}: {error}") from error
        if candidate == executable:
            verify_receipt(executable, COMPILER_FILE_BYTES, binary_receipt)
        elif not (
            resolved.is_relative_to("/usr/lib") or resolved.is_relative_to("/lib")
            or resolved.is_relative_to("/lib64")
        ) or not SYSTEM_LIBRARY.fullmatch(resolved.name):
            raise ValueError(f"unexpected mapped binary: {mapped}")
        if mapped not in dependencies:
            if len(dependencies) >= MAX_DEPENDENCIES:
                raise ValueError("too many mapped dependencies")
            _, metadata = bounded_read(resolved, MAX_MAPPED_FILE_BYTES)
            dependencies[mapped] = {"resolved_path": str(resolved), **metadata}
        metadata = dependencies[mapped]
        try:
            mapped_device = os.makedev(int(major, 16), int(minor, 16))
        except (OverflowError, ValueError) as error:
            raise ValueError(
                f"invalid mapped device {major}:{minor} for {mapped}: {error}"
            ) from error
        if metadata["device"] != mapped_device or metadata["inode"] != int(inode):
            raise ValueError(f"mapped device/inode differs from actual file: {mapped}")
        if candidate == executable and "x" in permissions:
            if any(metadata[key] != binary_receipt[key]
                   for key in ("device", "inode", "bytes", "sha256")):
                raise ValueError("mapped executable identity differs")
            executable_seen = True
    if not executable_seen:
        raise ValueError("expected executable has no executable mapping")
    return dependencies


def validate_cases(cases, executable, binary_receipt):
    """Recheck the complete case set against retained raw evidence."""
    names = [case.get("scenario") for case in cases]
    if names != list(SCENARIOS):
        raise ValueError("case set is missing, duplicated, extra, or out of contract order")
    for case in cases:
        scenario = case["scenario"]
        process = case["process"]
        expected_command = [str(executable), scenario]
        if process["command"] != expected_command or process["cwd"] != str(executable.parent):
            raise ValueError("case command differs from fixed native command")
        directory = executable.parent.parent / "cases" / scenario
        if Path(case["maps"]).parent != directory:
            raise ValueError("case evidence directory differs")
        for name in ("stdout", "stderr", "exit"):
            if process[name] != str(directory / name):
                raise ValueError("case raw evidence path differs")
        if case["maps"] != str(directory / "maps"):
            raise ValueError("case maps path differs")
        command_data, _ = bounded_read(directory / "command.json", MAX_LOG_BYTES)
        if strict_json(command_data) != {"argv": expected_command, "cwd": str(executable.parent)}:
            raise ValueError("raw case command differs")
        process_data, _ = bounded_read(directory / "process.json", MAX_LOG_BYTES)
        if strict_json(process_data) != process:
            raise ValueError("raw process record differs")
        result = validate_result(validate_process(process), scenario)
        validate_result(json.dumps(case["result"]), scenario)
        if case["status"] != "BRIDGE_CPU_MOCK_CASE_PASS" or case["result"] != result:
            raise ValueError("case PASS record differs from raw evidence")
        actual_dependencies = validate_maps(Path(case["maps"]), executable, binary_receipt)
        if case["dependencies"] != actual_dependencies:
            raise ValueError("case mapped dependency evidence differs")


def fresh_run():
    parent = ROOT
    for name in ("artifacts", "carla-bridge-cpu"):
        fd = directory_fd(parent)
        try:
            try:
                os.mkdir(name, 0o700, dir_fd=fd)
            except FileExistsError:
                pass
        finally:
            os.close(fd)
        parent = parent / name
        fd = directory_fd(parent)
        os.close(fd)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path(tempfile.mkdtemp(prefix=f"bridge-cpu-{stamp}-", dir=parent))


def run_probe():
    run = fresh_run()
    report = {
        "schema_version": 1, "status": "RUNNING", "run_dir": str(run),
        "scope": "Local portable CPU mock; fake backend and handles only",
        **BOUNDARIES,
        "thread_sanitizer": {"status": "NOT_RUN", "reason": "not part of the bounded runner"},
        "native_integration": "NOT_RUN", "cases": [], "errors": [],
        "policy": {
            "memory_bytes": MEMORY_BYTES, "max_affinity_cpus": 2,
            "wall_time_seconds": TOTAL_WALL_SECONDS,
            "compile_wall_seconds": COMPILE_WALL_SECONDS,
            "case_wall_seconds": CASE_WALL_SECONDS,
            "compiler_file_limit_bytes": COMPILER_FILE_BYTES,
            "runtime_file_limit_bytes": RUNTIME_FILE_BYTES, "log_limit_bytes": MAX_LOG_BYTES,
            "core_bytes": 0, "processes": "one fresh process per fixed case, sequential",
            "host_nproc_limit_changed": False, "parent_limits_changed": False,
        },
    }
    deadline = time.monotonic() + TOTAL_WALL_SECONDS
    artifacts, inputs = {}, {}
    stage = "prerequisites"

    def remember(path, limit):
        _, receipt = bounded_read(path, limit)
        artifacts[path] = (limit, receipt)
        return receipt

    def retain_process(directory):
        for name in ("command.json", "stdout", "stderr", "exit", "process.json"):
            remember(directory / name, MAX_LOG_BYTES)

    def integrity():
        for path, (limit, receipt) in {**inputs, **artifacts}.items():
            verify_receipt(path, limit, receipt)
        if "binary" in report:
            expected = set(SOURCE_NAMES) | {"bridge_cpu_mock"}
            if {path.name for path in (run / "build").iterdir()} != expected:
                raise ValueError("unexpected build output binary or file")

    def failed(error, failed_stage):
        report["errors"].append({"stage": failed_stage, "error": str(error)})
        report.setdefault("failed_stage", failed_stage)
        report.setdefault("error", str(error))
        report["status"] = "BRIDGE_CPU_MOCK_FAIL"

    try:
        if os.name != "posix" or not Path("/proc/self/maps").is_file():
            raise ValueError("Linux /proc and POSIX resource limits are required")
        affinity = sorted(os.sched_getaffinity(0))[:2]
        if not affinity:
            raise ValueError("no allowed affinity CPU")
        report["cpu_affinity"] = affinity
        stage = "snapshot"
        build, temporary = run / "build", run / "tmp"
        build.mkdir(mode=0o700)
        temporary.mkdir(mode=0o700)
        report["source_sha256"] = {}
        controller, controller_receipt = bounded_read(CONTROLLER, MAX_SOURCE_BYTES)
        inputs[CONTROLLER] = (MAX_SOURCE_BYTES, controller_receipt)
        write_new(run / "run_bridge_cpu_mock.py", controller)
        remember(run / "run_bridge_cpu_mock.py", MAX_SOURCE_BYTES)
        report["controller_source_sha256"] = {
            "run_bridge_cpu_mock.py": controller_receipt["sha256"]
        }
        for name in SOURCE_NAMES:
            source = source_path(name)
            data, receipt = bounded_read(source, MAX_SOURCE_BYTES)
            inputs[source] = (MAX_SOURCE_BYTES, receipt)
            write_new(build / name, data)
            remember(build / name, MAX_SOURCE_BYTES)
            report["source_sha256"][name] = receipt["sha256"]
        stage = "tools"
        compiler = shutil.which("g++", path="/usr/bin:/bin")
        if not compiler:
            raise ValueError("existing g++ is required; no install or download")
        compiler_path = Path(compiler).resolve(strict=True)
        _, compiler_receipt = bounded_read(compiler_path, MAX_MAPPED_FILE_BYTES)
        report["compiler"] = {"path": compiler, "resolved_path": str(compiler_path),
                              **compiler_receipt}
        inputs[compiler_path] = (MAX_MAPPED_FILE_BYTES, compiler_receipt)
        command = [compiler, *COMPILE_ARGUMENTS]
        stage = "build"
        logs = run / "compile"
        logs.mkdir(mode=0o700)
        report["build"] = run_command(
            command, build, logs, "compile", deadline, clean_environment(temporary), affinity,
        )
        retain_process(logs)
        validate_process(report["build"])
        executable = build / "bridge_cpu_mock"
        binary_receipt = remember(executable, COMPILER_FILE_BYTES)
        if not binary_receipt["mode"] & 0o111:
            raise ValueError("compiled output is not executable")
        report["binary"] = {"path": str(executable), **binary_receipt}
        report["binary_sha256"] = {"bridge_cpu_mock": binary_receipt["sha256"]}
        integrity()
        (run / "cases").mkdir(mode=0o700)
        for scenario in SCENARIOS:
            stage = f"case:{scenario}:integrity"
            integrity()
            directory = run / "cases" / scenario
            maps = directory / "maps"
            case = {"scenario": scenario, "status": "RUNNING", "maps": str(maps)}
            report["cases"].append(case)
            stage = f"case:{scenario}:prepare"
            directory.mkdir(mode=0o700)
            if maps.exists() or maps.is_symlink():
                raise ValueError("maps output already exists")
            stage = f"case:{scenario}:process"
            case["process"] = run_command(
                [str(executable), scenario], build, directory, "runtime", deadline,
                clean_environment(temporary, maps), affinity,
            )
            retain_process(directory)
            # Keep maps as evidence even if the process or its JSON failed.
            if maps.exists() or maps.is_symlink():
                remember(maps, MAX_MAPS_BYTES)
            stdout = validate_process(case["process"])
            stage = f"case:{scenario}:json"
            case["result"] = validate_result(stdout, scenario)
            stage = f"case:{scenario}:maps"
            case["dependencies"] = validate_maps(maps, executable, binary_receipt)
            case["status"] = "BRIDGE_CPU_MOCK_CASE_PASS"
        stage = "final-integrity"
        integrity()
        validate_cases(report["cases"], executable, binary_receipt)
        report.update(status="BRIDGE_CPU_MOCK_PASS", native_integration="PASS")
    except (OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        failed(error, stage)
        if report["cases"] and report["cases"][-1]["status"] == "RUNNING":
            report["cases"][-1].update(status="FAIL", failed_stage=stage, error=str(error))
        if stage.startswith("case:") or stage == "final-integrity":
            report["native_integration"] = "FAIL"
    finally:
        try:
            integrity()
        except (OSError, ValueError) as error:
            failed(error, "final-integrity")
            if report["native_integration"] == "PASS":
                report["native_integration"] = "FAIL"
        report["artifact_receipts"] = {
            str(path.relative_to(run)): receipt for path, (_, receipt) in artifacts.items()
        }
        write_json(run / "result.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    try:
        report = run_probe()
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "BRIDGE_CPU_MOCK_FAIL", "error": str(error), **BOUNDARIES}))
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "BRIDGE_CPU_MOCK_PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
