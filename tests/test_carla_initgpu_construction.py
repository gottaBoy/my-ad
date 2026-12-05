"""Same G State construction admission; no engine or driver execution."""

from pathlib import Path
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command

ROOT = Path(__file__).resolve().parents[1]


class ConstructionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE:
            raise AssertionError("bounded Linux/GCC helper is required")
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-construction-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.binaries = []
        for name, extra in (("normal", []), ("noexceptions", ["-fno-exceptions", "-fno-rtti"])):
            binary = Path(cls.temp.name) / name
            result = native_command([
                GXX, *BUILD_FLAGS, "-fno-elide-constructors", *extra,
                "-I", str(ROOT / "scripts/carla"),
                str(ROOT / "tests/carla_initgpu_construction_fixture.cpp"), "-o", str(binary),
            ], compile=True)
            if result.returncode or result.stdout or result.stderr:
                raise AssertionError(result.stdout + result.stderr)
            cls.binaries.append(binary)

    def test_same_generation_publication_resources_thread_rejection_and_replacement(self):
        for binary in self.binaries:
            result = native_command([str(binary), "publication"])
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual("CONSTRUCTION_CPU_PASS\n", result.stdout)

    def test_abandon_failure_close_retire_and_capacity_retain_owner(self):
        for binary in self.binaries:
            for case in ("abandon", "fail", "close", "retire", "foreign-close", "capacity"):
                with self.subTest(binary=binary.name, case=case):
                    result = native_command([str(binary), case])
                    self.assertEqual(0, result.returncode, result.stderr)
                    self.assertEqual("CONSTRUCTION_CPU_PASS\n", result.stdout)

    def test_cli_is_fixed(self):
        for binary in self.binaries:
            for arguments in ([], ["unknown"], ["publication", "extra"], ["--help"]):
                result = native_command([str(binary), *arguments])
                self.assertEqual(2, result.returncode)
                self.assertNotIn("PASS", result.stdout)
