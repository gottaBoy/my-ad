#!/usr/bin/env python3
"""Run the historical CPU-only TLS fixture inside the reviewed image.

This file is deliberately self-contained.  The launcher binds this file and the
three small fixture sources read-only at ``/input`` and gives this process only a
user-owned ``/output`` directory for reports.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import time


EXPECTED_LOADER = {
    "path": "/usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1",
    "bytes": 187776,
    "sha256": "1f4fe51e11324b5bcc01ef1fd3859b5dd344ec16a8674d74ce618ef65016fbaf",
}
EXPECTED_LIBC = {
    "path": "/usr/lib/aarch64-linux-gnu/libc.so.6",
    "bytes": 1661968,
    "sha256": "79fd4ecae5fb5fab4e17ec4f145d2b79026559dce52f01a478b0a04fef3dff06",
}
SOURCE_NAMES = ("CMakeLists.txt", "module.cpp", "probe.cpp")
GPU_WORDS = (
    "nvidia", "vulkan", "cuda", "libdrm", "opencl", "libegl", "libglx",
    "libgldispatch", "libgl.so", "libopengl", "libgles", "/dri/", "gallium",
)
MAX_WALL_SECONDS = 180
MAX_MAPS_BYTES = 4 * 1024 * 1024
MAX_MAPPED_FILE_BYTES = 128 * 1024 * 1024
MAX_INPUT_BYTES = 8 * 1024 * 1024
MAX_LOG_BYTES = 4 * 1024 * 1024


def bounded_read(path: Path, limit: int, with_metadata: bool = False):
    if not path.is_absolute() or ".." in path.parts:
        fail("file path must be absolute without traversal")
    with ExitStack() as stack:
        directory = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
        stack.callback(os.close, directory)
        for part in path.parts[1:-1]:
            directory = os.open(
                part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory
            )
            stack.callback(os.close, directory)
        pin = os.open(path.name, os.O_PATH | os.O_NOFOLLOW, dir_fd=directory)
        stack.callback(os.close, pin)
        before = os.fstat(pin)
        if not stat.S_ISREG(before.st_mode) or not 0 <= before.st_size <= limit:
            fail(f"not a bounded regular file: {path}")
        fd = os.open(f"/proc/self/fd/{pin}", os.O_RDONLY | os.O_NONBLOCK)
        stack.callback(os.close, fd)
        data = bytearray()
        while len(data) <= limit:
            block = os.read(fd, min(65536, limit + 1 - len(data)))
            if not block:
                break
            data.extend(block)
        if len(data) > limit:
            fail(f"file exceeds read bound: {path}")
        after = os.fstat(fd)
        current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        fields = ("st_dev", "st_ino", "st_size", "st_mode", "st_mtime_ns", "st_ctime_ns")
        if any(getattr(before, field) != getattr(after, field)
               or getattr(before, field) != getattr(current, field) for field in fields):
            fail(f"file changed during read: {path}")
        return (bytes(data), before) if with_metadata else bytes(data)


def digest(path: Path) -> str:
    return hashlib.sha256(bounded_read(path, MAX_MAPPED_FILE_BYTES)).hexdigest()


def fail(message: str) -> None:
    raise ValueError(message)


def output_text(value: str | bytes | None) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value or ""


class FixtureFailure(ValueError):
    def __init__(self, message: str, cases: list[dict[str, object]]):
        super().__init__(message)
        self.cases = cases


def read_status() -> dict[str, str]:
    status: dict[str, str] = {}
    data = bounded_read(Path("/proc/self/status").resolve(strict=True), 65536)
    for line in data.decode("ascii").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            status[key] = value.strip()
    return status


def validate_process_sandbox(uid: int, gid: int) -> dict[str, object]:
    if uid <= 0 or gid <= 0 or os.getuid() != uid or os.getgid() != gid:
        fail("fixture process must run as a non-root user")
    status = read_status()
    uid_fields = status.get("Uid", "").split()
    gid_fields = status.get("Gid", "").split()
    if len(uid_fields) != 4 or any(value != str(uid) for value in uid_fields):
        fail("fixture process uid changed inside the container")
    if len(gid_fields) != 4 or any(value != str(gid) for value in gid_fields):
        fail("fixture process gid changed inside the container")
    for field in ("CapEff", "CapPrm", "CapBnd"):
        if status.get(field, "").split()[0:1] != ["0000000000000000"]:
            fail(f"fixture process has {field} capabilities")
    if status.get("NoNewPrivs") != "1":
        fail("fixture process does not have no-new-privileges")
    present = []
    for pattern in ("/dev/nvidia*", "/dev/dri", "/dev/dri/*", "/dev/kfd", "/dev/kfd/*"):
        present.extend(str(path) for path in Path("/").glob(pattern.lstrip("/")))
    if present:
        fail("GPU device is visible: " + ", ".join(present))
    maps = bounded_read(Path("/proc/self/maps").resolve(strict=True), MAX_MAPS_BYTES)
    if not maps or len(os.sched_getaffinity(0)) > 2:
        fail("process maps or CPU affinity are not bounded")
    return {
        "uid": os.getuid(),
        "gid": os.getgid(),
        "cap_eff": status.get("CapEff", ""),
        "cap_prm": status.get("CapPrm", ""),
        "cap_bnd": status.get("CapBnd", ""),
        "no_new_privs": status.get("NoNewPrivs"),
        "gpu_devices": present,
        "maps_bytes": len(maps),
        "cpu_affinity": sorted(os.sched_getaffinity(0)),
    }


def clean_environment(module: Path | None = None) -> dict[str, str]:
    environment = {
        "PATH": "/usr/bin:/bin",
        "LANG": "C",
        "LC_ALL": "C",
        "CUDA_VISIBLE_DEVICES": "-1",
        "NVIDIA_VISIBLE_DEVICES": "void",
    }
    if module is not None:
        environment["LD_PRELOAD"] = str(module)
    return environment


def run_logged(command, environment, name: str, log_dir: Path, timeout):
    stdout_path, stderr_path = log_dir / f"{name}.stdout", log_dir / f"{name}.stderr"
    with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
        try:
            completed = subprocess.run(
                command, env=environment, stdout=stdout, stderr=stderr,
                timeout=timeout, check=False,
            )
        except subprocess.TimeoutExpired as error:
            if error.stdout:
                stdout.write(output_text(error.stdout).encode("utf-8"))
            if error.stderr:
                stderr.write(output_text(error.stderr).encode("utf-8"))
            (log_dir / f"{name}.exit").write_text("TIMEOUT\n", encoding="ascii")
            raise
        except OSError:
            (log_dir / f"{name}.exit").write_text("NOT_STARTED\n", encoding="ascii")
            raise
    (log_dir / f"{name}.exit").write_text(str(completed.returncode) + "\n", encoding="ascii")
    return subprocess.CompletedProcess(
        command, completed.returncode,
        bounded_read(stdout_path, MAX_LOG_BYTES).decode("utf-8", "replace"),
        bounded_read(stderr_path, MAX_LOG_BYTES).decode("utf-8", "replace"),
    )


def run_command(
    command: list[str], name: str, log_dir: Path, deadline: float, timeout: int = 30
) -> str:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        fail("historical fixture wall-time limit exceeded")
    (log_dir / f"{name}.command.json").write_text(json.dumps(command) + "\n")
    try:
        completed = run_logged(
            command, clean_environment(), name, log_dir, min(timeout, remaining)
        )
    except subprocess.TimeoutExpired:
        (log_dir / f"{name}.exit").write_text("TIMEOUT\n", encoding="ascii")
        raise
    (log_dir / f"{name}.exit").write_text(str(completed.returncode) + "\n", encoding="ascii")
    if completed.returncode:
        fail(f"{name} failed with exit {completed.returncode}")
    return completed.stdout


def validate_input(input_dir: Path) -> dict[str, str]:
    manifest_path = input_dir / "manifest.json"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        fail("reviewed source manifest is missing")
    try:
        manifest = json.loads(bounded_read(manifest_path, MAX_INPUT_BYTES))
        expected = manifest["files"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        fail(f"invalid reviewed source manifest: {error}")
    if not isinstance(expected, dict) or set(expected) != set(SOURCE_NAMES) | {"container_task.py"}:
        fail("reviewed source manifest has an unexpected file set")
    observed: dict[str, str] = {}
    for name in expected:
        path = input_dir / name
        if path.is_symlink() or not path.is_file():
            fail(f"reviewed input is not a regular file: {name}")
        observed[name] = hashlib.sha256(bounded_read(path, MAX_INPUT_BYTES)).hexdigest()
        if observed[name] != expected[name]:
            fail(f"reviewed source changed before execution: {name}")
    return observed


def parse_maps(data: bytes) -> dict[str, dict[str, object]]:
    if not 0 < len(data) <= MAX_MAPS_BYTES:
        fail("maps are missing or exceed bound")
    paths: dict[str, dict[str, object]] = {}
    for line in data.decode("utf-8", "strict").splitlines():
        fields = line.split(maxsplit=5)
        if len(fields) < 5 or not re.fullmatch(r"[0-9a-f]{1,16}-[0-9a-f]{1,16}", fields[0]) \
                or not re.fullmatch(r"[r-][w-][x-][ps]", fields[1]) \
                or not re.fullmatch(r"[0-9a-f]{1,16}", fields[2]) \
                or not re.fullmatch(r"[0-9a-f]{1,8}:[0-9a-f]{1,8}", fields[3]) \
                or not re.fullmatch(r"[0-9]{1,20}", fields[4]):
            fail("malformed process map")
        if len(fields) == 5:
            continue
        mapped = fields[5].strip()
        if mapped.startswith("[") and mapped.endswith("]"):
            continue
        if not mapped.startswith("/") or ".." in Path(mapped).parts or "\\" in mapped \
                or str(Path(mapped)) != mapped:
            fail(f"unexpected dependency mapping: {mapped}")
        if " (deleted)" in mapped or any(ord(char) < 32 for char in mapped):
            fail(f"deleted or noncanonical dependency mapping: {mapped}")
        if any(word in mapped.lower() for word in GPU_WORDS):
            fail(f"GPU/driver dependency mapped: {mapped}")
        try:
            major, minor = (int(part, 16) for part in fields[3].split(":"))
            inode = int(fields[4])
        except (ValueError, TypeError) as error:
            fail(f"malformed mapping identity: {error}")
        if not 0 < inode < 2**64:
            fail("file-backed mapping has no inode")
        identity = {"device": os.makedev(major, minor), "inode": inode}
        if mapped in paths and paths[mapped] != identity:
            fail("mapping path has conflicting inode identities")
        paths[mapped] = identity
    if not paths or len(paths) > 128:
        fail("mapped dependency count is missing or unbounded")
    return paths


def mapped_dependencies(maps_path: Path) -> dict[str, dict[str, object]]:
    if str(maps_path) == "/proc/self/maps":
        maps_path = maps_path.resolve(strict=True)
    paths = parse_maps(bounded_read(maps_path, MAX_MAPS_BYTES))
    identities: dict[str, dict[str, object]] = {}
    for mapped, observed in paths.items():
        path = Path(mapped)
        data, metadata = bounded_read(path, MAX_MAPPED_FILE_BYTES, with_metadata=True)
        if metadata.st_dev != observed["device"] or metadata.st_ino != observed["inode"]:
            fail(f"mapped path/inode identity mismatch: {mapped}")
        identities[mapped] = {
            "resolved_path": mapped,
            "device": metadata.st_dev,
            "inode": metadata.st_ino,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    return identities


def check_expected_identity(
    identities: dict[str, dict[str, object]], expected: dict[str, object], label: str
) -> dict[str, object]:
    matches = [
        dict(identity, mapped_path=path)
        for path, identity in identities.items()
        if path == expected["path"] and identity["resolved_path"] == expected["path"]
    ]
    if len(matches) != 1:
        fail(f"expected historical {label} mapping was not unique")
    identity = matches[0]
    if identity["bytes"] != expected["bytes"] or identity["sha256"] != expected["sha256"]:
        fail(f"historical {label} identity mismatch")
    return identity


def validate_required_mappings(
    identities: dict[str, dict[str, object]], executable: Path, module: Path
) -> None:
    required = {
        str(executable), str(module), EXPECTED_LOADER["path"], EXPECTED_LIBC["path"],
    }
    missing = sorted(required - set(identities))
    if missing:
        fail("required process mappings are missing: " + ", ".join(missing))
    for binary in (executable, module):
        if identities[str(binary)]["sha256"] != digest(binary):
            fail(f"mapped fixture binary identity differs: {binary}")


def validate_initial_maps(output_dir: Path) -> dict[str, dict[str, object]]:
    maps = output_dir / "initial.maps"
    maps.write_bytes(bounded_read(Path("/proc/self/maps").resolve(strict=True), MAX_MAPS_BYTES))
    identities = mapped_dependencies(maps)
    check_expected_identity(identities, EXPECTED_LOADER, "initial loader")
    check_expected_identity(identities, EXPECTED_LIBC, "initial libc")
    return identities


def validate_probe_result(result: object, mode: str, threads: int, iterations: int) -> None:
    expected = {
        "status": "FIXTURE_PASS",
        "mode": mode,
        "threads": threads,
        "iterations": iterations,
        "unique_tls_addresses": threads,
        "gpu_libraries_mapped": False,
        "carla_runtime_accepted": False,
    }
    if result != expected or any(type(result[key]) is not type(value)
                                 for key, value in expected.items()):
        fail("incomplete or inconsistent native fixture result")


def compile_fixture(
    input_dir: Path, build_dir: Path, logs: Path, deadline: float
) -> tuple[Path, Path, dict[str, str]]:
    gxx = shutil.which("g++")
    readelf = shutil.which("readelf")
    if not gxx or not readelf:
        fail("historical image must provide g++ and readelf")
    module = build_dir / "libtls_fixture.so"
    executable = build_dir / "tls_probe"
    run_command(
        [
            gxx, "-std=c++17", "-O2", "-g", "-DNDEBUG", "-fPIC", "-shared",
            "-Wall", "-Wextra", "-Werror",
            "-ftls-model=global-dynamic", "-mtls-dialect=desc",
            str(input_dir / "module.cpp"), "-o", str(module),
        ],
        "compile-module",
        logs,
        deadline,
    )
    run_command(
        [
            gxx, "-std=c++17", "-O2", "-g", "-DNDEBUG", "-Wall", "-Wextra",
            "-Werror", str(input_dir / "probe.cpp"),
            "-pthread", "-ldl", "-o", str(executable),
        ],
        "compile-probe",
        logs,
        deadline,
    )
    relocations = run_command(
        [readelf, "-rW", str(module)], "readelf-relocations", logs, deadline
    )
    if "R_AARCH64_TLSDESC" not in relocations:
        fail("fixture does not exercise the required TLSDESC relocation")
    return module, executable, {
        "module": digest(module),
        "probe": digest(executable),
    }


def run_fixture(
    executable: Path,
    module: Path,
    output_dir: Path,
    repetitions: int,
    threads: int,
    iterations: int,
    deadline: float,
    cases: list[dict[str, object]] | None = None,
) -> list[dict[str, object]]:
    if cases is None:
        cases = []
    maps_dir = output_dir / "maps"
    logs_dir = output_dir / "processes"
    maps_dir.mkdir()
    logs_dir.mkdir()
    for repeat in range(1, repetitions + 1):
        for mode in ("early", "late", "preload"):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                fail("historical fixture wall-time limit exceeded")
            name = f"{repeat}-{mode}"
            maps_path = maps_dir / f"{name}.maps"
            command = [str(executable), mode, str(module), str(threads), str(iterations), str(maps_path)]
            started = time.monotonic()
            record: dict[str, object] = {
                "repeat": repeat,
                "mode": mode,
                "command": command,
                "exit": None,
                "elapsed_seconds": round(time.monotonic() - started, 6),
                "stdout": f"processes/{name}.stdout",
                "stderr": f"processes/{name}.stderr",
                "maps": f"maps/{name}.maps",
            }
            cases.append(record)
            (output_dir / "cases.json").write_text(json.dumps(cases, indent=2) + "\n")
            try:
                completed = run_logged(
                    command, clean_environment(module if mode == "preload" else None),
                    name, logs_dir, min(30, remaining),
                )
                record["exit"] = completed.returncode
                if completed.returncode:
                    raise ValueError(f"{name} failed with exit {completed.returncode}")
                parsed = json.loads(completed.stdout)
                record["elapsed_seconds"] = round(time.monotonic() - started, 6)
            except subprocess.TimeoutExpired as error:
                record["exit"] = None
                record["timeout"] = True
                record["error"] = str(error)
                raise FixtureFailure(f"{name} timed out", cases) from error
            except (OSError, ValueError) as error:
                record["error"] = str(error)
                raise FixtureFailure(f"{name} failed: {error}", cases) from error
            try:
                validate_probe_result(parsed, mode, threads, iterations)
                deps = mapped_dependencies(maps_path)
                validate_required_mappings(deps, executable, module)
                record["result"] = parsed
                record["dependencies"] = deps
                record["loader"] = check_expected_identity(deps, EXPECTED_LOADER, "loader")
                record["libc"] = check_expected_identity(deps, EXPECTED_LIBC, "libc")
            except ValueError as error:
                record["error"] = str(error)
                raise FixtureFailure(f"{name} maps failed: {error}", cases) from error
            (output_dir / "cases.json").write_text(json.dumps(cases, indent=2) + "\n")
    return cases


def run(
    input_dir: Path = Path("/input"),
    output_dir: Path = Path("/output"),
    repetitions: int = 3,
    threads: int = 4,
    iterations: int = 1000,
    uid: int | None = None,
    gid: int | None = None,
) -> int:
    report: dict[str, object] = {
        "schema_version": 1,
        "status": "RUNNING",
        "scope": "Historical CPU-only synthetic TLS fixture; no CARLA/NVIDIA execution",
        "carla_runtime_accepted": False,
        "fault_reproduced": False,
        "historical_container_runtime_tested": True,
        "process_sandbox": {},
        "input": str(input_dir),
        "output": str(output_dir),
        "cases": [],
        "compile_parallel": 1,
    }
    try:
        if repetitions != 3 or threads != 4 or iterations != 1000:
            fail("historical fixture counts are fixed at repetitions=3, threads=4, iterations=1000")
        if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
            fail("runner requires isolated Python with -I -B -S")
        if uid is None or gid is None:
            fail("runner requires explicit invoking uid/gid")
        deadline = time.monotonic() + MAX_WALL_SECONDS
        report["process_sandbox"] = validate_process_sandbox(uid, gid)
        report["initial_dependencies"] = validate_initial_maps(output_dir)
        report["source_sha256"] = validate_input(input_dir)
        build_dir = output_dir / "build"
        build_dir.mkdir()
        logs_dir = output_dir / "build-logs"
        logs_dir.mkdir()
        module, executable, binaries = compile_fixture(
            input_dir, build_dir, logs_dir, deadline
        )
        report["binary_sha256"] = binaries
        report["tlsdesc_relocation_verified"] = True
        report["cases"] = run_fixture(
            executable, module, output_dir, repetitions, threads, iterations,
            deadline, report["cases"],
        )
        report["status"] = "HISTORICAL_CPU_FIXTURE_PASS"
        (output_dir / "result.json").write_text(json.dumps(report, indent=2) + "\n")
        return 0
    except FixtureFailure as error:
        report.update(status="HISTORICAL_CPU_FIXTURE_FAIL", error=str(error), cases=error.cases)
        (output_dir / "result.json").write_text(json.dumps(report, indent=2) + "\n")
        return 2
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        report.update(status="HISTORICAL_CPU_FIXTURE_FAIL", error=str(error))
        (output_dir / "result.json").write_text(json.dumps(report, indent=2) + "\n")
        return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--output", type=Path, default=Path("/output"))
    parser.add_argument("--repetitions", type=int, choices=(3,), default=3)
    parser.add_argument("--threads", type=int, choices=(4,), default=4)
    parser.add_argument("--iterations", type=int, choices=(1000,), default=1000)
    parser.add_argument("--uid", type=int, required=True)
    parser.add_argument("--gid", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        return run(args.input, args.output, args.repetitions, args.threads,
                   args.iterations, args.uid, args.gid)
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "HISTORICAL_CPU_FIXTURE_FAIL", "error": str(error)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
