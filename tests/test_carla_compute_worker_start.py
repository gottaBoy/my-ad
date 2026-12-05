"""Link-wrapped actual pthread startup, one canonical queue, bounded host only."""

from pathlib import Path
import signal
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command

ROOT = Path(__file__).resolve().parents[1]
INCLUDE = ROOT / "scripts/carla"
FIXTURE = ROOT / "tests/carla_compute_worker_start_fixture.cpp"


class ComputeWorkerStartTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE:
            raise AssertionError("existing bounded Linux GCC required")
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-native-start-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.binaries = []
        for name, flags in (
            ("exceptions", []),
            ("no_exceptions", ["-fno-exceptions", "-fno-rtti"]),
        ):
            binary = cls.directory / name
            legacy = [str(INCLUDE / "bridge_mock/bridge.cpp")] if name == "exceptions" else []
            compile_result = native_command([
                GXX, *BUILD_FLAGS, "-fno-elide-constructors", *flags,
                "-I", str(INCLUDE), str(FIXTURE),
                *legacy,
                "-Wl,--wrap=pthread_create", "-Wl,--wrap=pthread_join",
                "-o", str(binary),
            ], compile=True)
            if compile_result.returncode or compile_result.stdout or compile_result.stderr:
                raise AssertionError("native start compile failed:\n" +
                                     compile_result.stdout + compile_result.stderr)
            cls.binaries.append(binary)

    def run_case(self, case, exceptions_only=False):
        for binary in self.binaries:
            if exceptions_only and binary.name != "exceptions":
                continue
            with self.subTest(configuration=binary.name, case=case):
                run = native_command([str(binary), case])
                self.assertEqual(0, run.returncode, run.stderr)
                self.assertEqual("COMPUTE_NATIVE_START_CPU_PASS\n", run.stdout)
                self.assertEqual("", run.stderr)

    def test_real_api_errors_decline_no_commit_once_fallback_and_later_lifecycle(self):
        self.run_case("start-errors")

    def test_real_start_join_once_tls_recursion_cancel_and_accepted_drain(self):
        self.run_case("success")

    def test_legacy_facade_shares_real_start_error_and_join_behavior(self):
        self.run_case("legacy-error", exceptions_only=True)

    def test_join_api_error_never_claims_join_or_authorizes_cleanup(self):
        for binary in self.binaries:
            with self.subTest(configuration=binary.name):
                run = native_command([str(binary), "join-error"])
                self.assertEqual(0, run.returncode, run.stderr)
                self.assertEqual("COMPUTE_NATIVE_JOIN_ERROR_RETAINED\n", run.stdout)
                self.assertNotIn("PASS", run.stdout)
                self.assertEqual("", run.stderr)

    def test_join_api_error_shutdown_and_retire_fails_closed(self):
        for binary in self.binaries:
            with self.subTest(configuration=binary.name):
                run = native_command([str(binary), "join-error-retire"])
                self.assertEqual(-signal.SIGABRT, run.returncode, run.stderr)
                self.assertEqual("COMPUTE_NATIVE_JOIN_ERROR_BEFORE_RETIRE\n", run.stdout)
                self.assertNotIn("PASS", run.stdout)


if __name__ == "__main__":
    unittest.main()
