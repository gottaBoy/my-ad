"""Actual shared queue + canonical owner integration, with no graphics runtime."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import (
    BUILD_FLAGS, GXX, NATIVE, native_command, unique_object,
)


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/carla_compute_worker_fixture.cpp"
INCLUDES = ROOT / "scripts/carla"
SCENARIOS = (
    "disabled", "shape-decline", "start-failure", "allocation-failure",
    "service-closed", "queue-fifo", "drain-queued", "visibility-join", "spurious-deadline",
    "queued-cancel", "poison-crossing", "closing-fallback", "exact-results",
    "unknown-result", "recursive", "abandoned-ticket", "joined-thread-id",
    "thread-exit-callback",
)


@unittest.skipUnless(NATIVE, "compute service fixture requires existing Linux GCC")
class ComputeWorkerNativeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-compute-worker-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.binary = cls.build("compute_worker")

    @classmethod
    def build(cls, name, flags=()):
        output = cls.directory / name
        result = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti",
            "-fno-elide-constructors", *flags, "-I", str(INCLUDES),
            str(FIXTURE), "-o", str(output),
        ], compile=True)
        if result.returncode or result.stdout or result.stderr:
            raise AssertionError(f"compute worker native build failed:\n{result.stdout}{result.stderr}")
        return output

    def test_eighteen_deterministic_canonical_owner_shared_queue_cases(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                result = native_command([str(self.binary), scenario])
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual("", result.stderr)
                self.assertEqual(1, len(result.stdout.splitlines()))
                payload = json.loads(result.stdout, object_pairs_hook=unique_object)
                self.assertEqual({
                    "status": "COMPUTE_WORKER_CPU_PASS", "scenario": scenario,
                    "engine_integration": False, "gpu_runtime_tested": False,
                    "carla_runtime_accepted": False, "thread_sanitizer": "NOT_RUN",
                }, payload)

    def test_missing_extra_and_unknown_cli_cannot_report_pass(self):
        for arguments in ([], ["unknown"], ["--help"], ["disabled", "extra"]):
            with self.subTest(arguments=arguments):
                result = native_command([str(self.binary), *arguments])
                self.assertEqual(2, result.returncode)
                self.assertNotIn("PASS", result.stdout)

    def test_fixture_assertions_remain_active_with_ndebug(self):
        binary = self.build("forced_failure", ["-DCARLA_COMPUTE_FORCE_FAILURE"])
        result = native_command([str(binary), "disabled"])
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("forced always-on fixture failure", result.stderr)

    def test_production_backend_cannot_silently_accept_throwing_signature(self):
        result = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti", "-I", str(INCLUDES),
            "-DCARLA_COMPUTE_THROWING_BACKEND", str(FIXTURE),
            "-o", str(self.directory / "throwing_backend"),
        ], compile=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("backend must be noexcept", result.stderr)

    def test_actual_nothrow_job_allocation_null_declines_before_any_worker(self):
        binary = self.build("allocation_null", ["-DCARLA_COMPUTE_ALLOCATOR_FAILURE"])
        result = native_command([str(binary), "allocation-null"])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual("COMPUTE_WORKER_CPU_PASS", payload["status"])
        self.assertEqual("allocation-null", payload["scenario"])

    def test_true_abandonment_blocks_scope_and_shutdown_without_discarding_handle(self):
        with self.assertRaises(subprocess.TimeoutExpired) as raised:
            native_command([str(self.binary), "abandoned-permit"])
        self.assertEqual(10, raised.exception.timeout)
        self.assertIn(raised.exception.stderr, (None, b""))
        payload = json.loads(raised.exception.stdout)
        self.assertEqual({
            "status": "COMPUTE_WORKER_ABANDONED_RETAINED", "active": 1,
            "native_worker_joined": True, "retained_handle": True, "cleanup_stages": 0,
        }, payload)
        self.assertNotIn(b"PASS", raised.exception.stdout)

    def test_elf_contains_only_host_runtime_dependencies(self):
        readelf = shutil.which("readelf")
        if readelf is None:
            self.skipTest("readelf unavailable")
        result = native_command([readelf, "-d", str(self.binary)])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse(any(name in result.stdout.lower() for name in (
            "vulkan", "nvidia", "cuda", "libue", "libcarla",
        )))


if __name__ == "__main__":
    unittest.main()
