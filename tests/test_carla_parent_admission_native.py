"""Bounded CPU use of the canonical external ownership controller."""

import json
from pathlib import Path
import shutil
import signal
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import (
    BUILD_FLAGS, GXX, NATIVE, native_command, unique_object,
)

ROOT = Path(__file__).resolve().parents[1]
COUNTS = {
    "close-before-enroll": (0, 0, 0, 0, 1, 1),
    "queued-after-close": (1, 1, 1, 2, 1, 1),
    "direct-sync": (1, 1, 1, 1, 1, 1),
    "multiple": (2, 2, 2, 2, 1, 1),
    "identities": (0, 0, 0, 0, 3, 3),
    "concurrent-close": (0, 0, 0, 0, 1, 1),
    "concurrent-delete": (0, 0, 0, 0, 1, 1),
    "reentrant": (1, 1, 1, 1, 1, 1),
    "capacity": (0, 0, 0, 0, 1, 1),
    "empty": (0, 0, 0, 0, 1, 1),
    "publication": (1, 1, 1, 1, 1, 1),
    "abandoned-parent": (0, 0, 0, 0, 0, 0),
    "abandoned-execution": (0, 0, 0, 0, 0, 0),
    "unconsumed-result": (1, 1, 0, 0, 0, 0),
    "explicit-failure": (0, 0, 0, 0, 0, 0),
    "abandoned-retirement": (0, 0, 0, 0, 0, 0),
    "cleanup-failed": (0, 0, 0, 0, 0, 0),
    "address-reuse": (1, 1, 1, 1, 2, 2),
    "failed-follower": (0, 0, 0, 0, 0, 0),
    "ticket-rules": (0, 0, 0, 0, 1, 1),
    "scheduling-barrier": (1, 1, 1, 2, 1, 1),
}


@unittest.skipUnless(NATIVE, "existing Linux GCC and native bounds required")
class ParentAdmissionNativeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-parent-native-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.binary = cls.build("parent")

    @classmethod
    def build(cls, name, extra=()):
        binary = cls.directory / name
        result = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti",
            "-fno-elide-constructors", *extra, "-I", str(ROOT / "scripts/carla"),
            str(ROOT / "tests/carla_parent_admission_fixture.cpp"), "-o", str(binary),
        ], compile=True)
        if result.returncode or result.stdout or result.stderr:
            raise AssertionError(f"native parent build failed:\n{result.stdout}{result.stderr}")
        return binary

    def test_deterministic_parent_and_exact_deletion_outcomes(self):
        for scenario, counts in COUNTS.items():
            with self.subTest(scenario=scenario):
                result = native_command([str(self.binary), scenario])
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual("", result.stderr)
                payload = json.loads(result.stdout, object_pairs_hook=unique_object)
                expected = dict(zip(
                    ("loads", "calls", "consumes", "tails", "cleanups", "deletes"), counts))
                self.assertEqual({
                    "status": "PARENT_ADMISSION_CPU_PASS", "scenario": scenario,
                    **expected, "engine_integration": False,
                    "profile_enabled": False, "gpu_runtime_tested": False,
                }, payload)
                for key in expected:
                    self.assertIs(type(payload[key]), int)

    def test_canonical_invariants_survive_ndebug(self):
        for scenario in ("invariant-access", "invariant-consume"):
            with self.subTest(scenario=scenario):
                result = native_command([str(self.binary), scenario])
                self.assertEqual(-signal.SIGABRT, result.returncode)
                self.assertEqual("", result.stdout)

    def test_fixture_assertions_survive_ndebug(self):
        binary = self.build("forced", ["-DCARLA_PARENT_FORCE_FAILURE"])
        result = native_command([str(binary), "empty"])
        self.assertEqual(2, result.returncode)
        self.assertIn("always-on assertion failed", result.stderr)
        self.assertEqual("", result.stdout)

    def test_cli_rejects_unknown_missing_and_extra(self):
        for arguments in ([], ["unknown"], ["--help"], ["empty", "extra"]):
            with self.subTest(arguments=arguments):
                result = native_command([str(self.binary), *arguments])
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)

    def test_host_elf_has_no_engine_or_gpu_dependency(self):
        readelf = shutil.which("readelf")
        if readelf is None:
            self.skipTest("readelf unavailable")
        result = native_command([readelf, "-d", str(self.binary)])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse(any(name in result.stdout.lower() for name in (
            "vulkan", "nvidia", "cuda", "libue", "libcarla")))


if __name__ == "__main__":
    unittest.main()
