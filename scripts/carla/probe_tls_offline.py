#!/usr/bin/env python3
"""Build and run a bounded, self-built AArch64 TLS fixture. No driver or GPU."""

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).resolve().parent / "tls_probe"
PROFILES = ("loader-order", "module-pool")


def pool_helpers():
    spec = importlib.util.spec_from_file_location("tls_host_helpers", SOURCE / "container_task.py")
    if spec is None or spec.loader is None:
        raise ValueError("reviewed pool runner helpers are missing")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean_environment(module=None):
    environment = os.environ.copy()
    for key in (
        "LD_PRELOAD", "LD_AUDIT", "LD_LIBRARY_PATH", "LD_DEBUG", "LD_DEBUG_OUTPUT",
        "CC", "CXX", "CFLAGS", "CXXFLAGS", "LDFLAGS", "CMAKE_TOOLCHAIN_FILE",
    ):
        environment.pop(key, None)
    environment.update(CUDA_VISIBLE_DEVICES="-1", NVIDIA_VISIBLE_DEVICES="void")
    if module is not None:
        environment["LD_PRELOAD"] = str(module)
    return environment


def validate_result(result, mode, threads, iterations):
    expected = {
        "status": "FIXTURE_PASS", "mode": mode, "threads": threads,
        "iterations": iterations, "unique_tls_addresses": threads,
        "gpu_libraries_mapped": False, "carla_runtime_accepted": False,
    }
    if result != expected or any(type(result[key]) is not type(value)
                                 for key, value in expected.items()):
        raise ValueError("incomplete or inconsistent native fixture result")


def run_probe(repetitions=3, threads=4, iterations=1000, profile="loader-order"):
    if profile not in PROFILES:
        raise ValueError("unknown TLS fixture profile")
    if not 1 <= repetitions <= 5 or not 1 <= threads <= 4 or not 1 <= iterations <= 10000:
        raise ValueError("probe resource limits exceeded")
    if profile == "module-pool" and (repetitions, threads, iterations) != (3, 4, 1000):
        raise ValueError("module-pool resource limits require repetitions=3, threads=4, iterations=1000")
    if platform.system() != "Linux" or platform.machine() not in ("aarch64", "arm64"):
        raise ValueError("the offline probe requires Linux AArch64")
    for name in (("g++", "readelf") if profile == "module-pool" else ("cmake", "g++", "readelf")):
        if not shutil.which(name):
            raise ValueError(f"existing tool is required: {name}; no auto-install")
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])
    output_root = ROOT / "artifacts/carla-tls-offline"
    output_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run = Path(tempfile.mkdtemp(prefix=f"tls-offline-{stamp}-", dir=output_root))
    report = {
        "schema_version": 1, "status": "RUNNING", "run_dir": str(run),
        "scope": "Synthetic TLS fixture only, not the CARLA/NVIDIA fault reproduction",
        "historical_container_runtime_tested": False,
        "carla_runtime_accepted": False, "craft_executed": False,
        "cpu_affinity": sorted(os.sched_getaffinity(0)), "cases": [],
    }
    deadline = time.monotonic() + 180
    helpers = pool_helpers() if profile == "module-pool" else None
    if helpers is not None:
        report.update(
            profile=profile, rounds=20, repetitions=3, threads=4, iterations=1000,
            fault_reproduced=False, wall_time_seconds=180,
            memory_bytes=1024 * 1024 * 1024, worker_threads=4,
            child_process_policy=(
                "fixed reviewed commands, sequential compilation; no host-wide NPROC quota"
            ),
            compiler_file_limit_bytes=helpers.MAX_COMPILER_FILE_BYTES,
            runtime_file_limit_bytes=helpers.MAX_RUNTIME_FILE_BYTES,
        )

    def source_digest(path):
        if helpers is not None:
            return hashlib.sha256(helpers.bounded_read(path, helpers.MAX_INPUT_BYTES)).hexdigest()
        return digest(path)

    def execute(command, name, module=None):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("host fixture wall-time limit exceeded")
        if helpers is not None:
            return helpers.run_command(
                command, name, run / "build-logs", deadline, host_limits=True
            )
        completed = subprocess.run(
            command, env=clean_environment(module), capture_output=True,
            text=True, timeout=min(120, remaining),
        )
        (run / f"{name}.log").write_text(completed.stdout + completed.stderr)
        if completed.returncode:
            raise ValueError(f"{name} failed with exit {completed.returncode}; see {run}")
        return completed.stdout

    try:
        if helpers is not None:
            report["controller_source_sha256"] = {
                "container_task.py": source_digest(Path(helpers.__file__))
            }
        snapshot = run / "source"
        snapshot.mkdir()
        names = (helpers.source_names(profile) if helpers is not None
                 else ("CMakeLists.txt", "module.cpp", "probe.cpp"))
        if helpers is not None:
            (run / "build-logs").mkdir()
        for name in names:
            source = SOURCE / name
            if source.is_symlink() or not source.is_file():
                raise ValueError("fixture source must be a regular local file")
            if helpers is not None:
                (snapshot / name).write_bytes(helpers.bounded_read(source, helpers.MAX_INPUT_BYTES))
            else:
                shutil.copy2(source, snapshot / name)
        report["source_sha256"] = {path.name: source_digest(path) for path in snapshot.iterdir()}
        report["glibc"] = execute(["getconf", "GNU_LIBC_VERSION"], "glibc").strip()
        report["compiler"] = execute(["g++", "--version"], "compiler").splitlines()[0]
        if helpers is not None:
            build = run / "build"
            build.mkdir()
            modules, executable, binaries = helpers.compile_pool_fixture(
                snapshot, build, run / "build-logs", deadline, host_limits=True
            )
            report["binary_sha256"] = binaries
            report["tlsdesc_relocation_verified"] = True
            helpers.run_fixture(
                executable, modules[0], run, repetitions, threads, iterations, deadline,
                report["cases"], profile=profile, historical=False, host_limits=True,
            )
            report["status"] = "POOL_HOST_FIXTURE_PASS"
        else:
            run_loader_order(execute, run, snapshot, report, repetitions, threads, iterations)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        report.update(status="FAIL", error=str(error))
    finally:
        for name, expected in report.get("source_sha256", {}).items():
            try:
                if source_digest(run / "source" / name) != expected or (
                    helpers is not None and source_digest(SOURCE / name) != expected
                ):
                    report.update(status="FAIL", error="fixture source changed during probe")
            except (OSError, ValueError) as error:
                report.update(status="FAIL", error=str(error))
        if helpers is not None and "controller_source_sha256" in report:
            try:
                expected_controller = report["controller_source_sha256"]["container_task.py"]
                if source_digest(Path(helpers.__file__)) != expected_controller:
                    report.update(status="FAIL", error="fixture controller source changed during probe")
            except (OSError, ValueError) as error:
                report.update(status="FAIL", error=str(error))
        (run / "result.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
    return 0 if report["status"] in ("FIXTURE_PASS", "POOL_HOST_FIXTURE_PASS") else 2


def run_loader_order(execute, run, snapshot, report, repetitions, threads, iterations):
    execute(["cmake", "-S", str(snapshot), "-B", str(run / "build"),
             "-DCMAKE_CXX_COMPILER=g++", "-DCMAKE_BUILD_TYPE=RelWithDebInfo"], "configure")
    execute(["cmake", "--build", str(run / "build"), "--parallel", "2"], "build")
    module = run / "build/libtls_fixture.so"
    executable = run / "build/tls_probe"
    relocations = execute(["readelf", "-rW", str(module)], "relocations")
    if "R_AARCH64_TLSDESC" not in relocations:
        raise ValueError("fixture does not exercise the required TLSDESC relocation")
    report["tlsdesc_relocation_verified"] = True
    report["binary_sha256"] = {
        path.name: digest(path) for path in (module, executable)
    }
    for repeat in range(repetitions):
        for mode in ("early", "late", "preload"):
            name = f"{repeat + 1}-{mode}"
            text = execute(
                [str(executable), mode, str(module), str(threads), str(iterations)],
                name, module if mode == "preload" else None,
            )
            result = json.loads(text)
            validate_result(result, mode, threads, iterations)
            report["cases"].append({"repeat": repeat + 1, **result})
    report["status"] = "FIXTURE_PASS"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--profile", choices=PROFILES, default="loader-order")
    args = parser.parse_args()
    try:
        return run_probe(repetitions=args.repetitions, profile=args.profile)
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "FAIL", "error": str(error)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
