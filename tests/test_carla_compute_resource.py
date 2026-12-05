"""Actual G resource authority with the same W/owner core, bounded CPU only."""

from pathlib import Path
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command

ROOT = Path(__file__).resolve().parents[1]


class ComputeResourceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE:
            raise AssertionError("bounded Linux native support required")
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-resource-native-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.binaries = []
        for mode, flags in (("normal", []), ("noexceptions", ["-fno-exceptions", "-fno-rtti"])):
            binary = Path(cls.temp.name) / mode
            run = native_command([
                GXX, *BUILD_FLAGS, "-fno-elide-constructors", *flags,
                "-I", str(ROOT / "scripts/carla"),
                str(ROOT / "tests/carla_compute_resource_fixture.cpp"), "-o", str(binary),
            ], compile=True)
            if run.returncode or run.stdout or run.stderr:
                raise AssertionError(run.stdout + run.stderr)
            cls.binaries.append(binary)

    def run_case(self, case):
        for binary in self.binaries:
            with self.subTest(mode=binary.name, case=case):
                run = native_command([str(binary), case])
                self.assertEqual(0, run.returncode, run.stderr)
                self.assertEqual("COMPUTE_RESOURCE_CPU_PASS\n", run.stdout)

    def test_external_last_ref_and_concurrent_close(self):
        self.run_case("external")

    def test_release_between_flush_and_wait_cannot_lose_wake(self):
        self.run_case("lost-wake")

    def test_cache_only_refs_release_before_wait_without_cycle(self):
        self.run_case("cache-only")

    def test_capacity_generation_foreign_and_partial_construction(self):
        self.run_case("identity")

    def test_unsupported_flush_sticky_failure_never_deletes(self):
        self.run_case("unsupported")

    def test_ordinary_error_nonnull_handle_final_ref_exact_once(self):
        self.run_case("error")

    def test_epoch_overflow_is_sticky_without_wrap(self):
        self.run_case("epoch-overflow")
