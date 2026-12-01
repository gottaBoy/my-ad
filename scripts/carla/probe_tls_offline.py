#!/usr/bin/env python3
"""Build and run a bounded, self-built AArch64 TLS fixture. No driver or GPU."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).resolve().parent / "tls_probe"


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
    if result != expected:
        raise ValueError("incomplete or inconsistent native fixture result")


def run_probe(repetitions=3, threads=4, iterations=1000):
    if not 1 <= repetitions <= 5 or not 1 <= threads <= 4 or not 1 <= iterations <= 10000:
        raise ValueError("probe resource limits exceeded")
    if platform.system() != "Linux" or platform.machine() not in ("aarch64", "arm64"):
        raise ValueError("the offline probe requires Linux AArch64")
    for name in ("cmake", "g++", "readelf"):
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

    def execute(command, name, module=None):
        completed = subprocess.run(
            command, env=clean_environment(module), capture_output=True,
            text=True, timeout=120,
        )
        (run / f"{name}.log").write_text(completed.stdout + completed.stderr)
        if completed.returncode:
            raise ValueError(f"{name} failed with exit {completed.returncode}; see {run}")
        return completed.stdout

    try:
        snapshot = run / "source"
        snapshot.mkdir()
        for name in ("CMakeLists.txt", "module.cpp", "probe.cpp"):
            source = SOURCE / name
            if source.is_symlink():
                raise ValueError("fixture source must be a regular local file")
            shutil.copy2(source, snapshot / name)
        report["source_sha256"] = {path.name: digest(path) for path in snapshot.iterdir()}
        report["glibc"] = execute(["getconf", "GNU_LIBC_VERSION"], "glibc").strip()
        report["compiler"] = execute(["g++", "--version"], "compiler").splitlines()[0]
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
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        report.update(status="FAIL", error=str(error))
    finally:
        for name, expected in report.get("source_sha256", {}).items():
            if digest(run / "source" / name) != expected:
                report.update(status="FAIL", error="fixture source changed during probe")
        (run / "result.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
    return 0 if report["status"] == "FIXTURE_PASS" else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, choices=range(1, 6), default=3)
    args = parser.parse_args()
    try:
        return run_probe(repetitions=args.repetitions)
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "FAIL", "error": str(error)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
