"""The same reusable header used by the UNAPPLIED UE hook proposal."""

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
FIXTURE = ROOT / "tests/carla_owner_adapter_fixture.cpp"
HEADER_DIRECTORY = ROOT / "scripts/carla"
COUNTS = {
    # raw, backend, fallback, publication, destruction
    "close-before-access": (0, 0, 0, 0, 1),
    "access-before-close": (1, 1, 0, 1, 1),
    "synchronous-fallback": (1, 1, 1, 1, 1),
    "cache-hit-return": (2, 0, 0, 1, 1),
    "producer-close": (0, 0, 0, 0, 1),
    "stale-identity-generation": (0, 0, 0, 0, 1),
    "uncommitted-poison": (0, 1, 0, 1, 1),
    "precommitted-poison": (0, 1, 1, 1, 1),
    "shutdown-direct-destroy": (1, 1, 0, 1, 1),
    "direct-destroy-shutdown": (1, 1, 0, 1, 0),
    "abandoned-call": (0, 0, 0, 0, 0),
    "failed-retirement": (0, 0, 0, 0, 0),
}


@unittest.skipUnless(NATIVE, "owner adapter fixture requires existing Linux GCC")
class OwnerAdapterNativeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-owner-adapter-native-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.enabled = cls.build("owner_enabled", enabled=True)
        cls.disabled = cls.build("owner_disabled", enabled=False)

    @classmethod
    def build(cls, name, *, enabled, flags=()):
        output = cls.directory / name
        result = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti",
            "-fno-elide-constructors", f"-DCARLA_VULKAN_OWNER_ADAPTER={int(enabled)}",
            *flags, "-I", str(HEADER_DIRECTORY), str(FIXTURE), "-o", str(output),
        ], compile=True)
        if result.returncode:
            raise AssertionError(f"native owner build failed:\n{result.stderr}")
        if result.stdout or result.stderr:
            raise AssertionError(f"unexpected compiler output:\n{result.stdout}{result.stderr}")
        return output

    def assert_case(self, binary, scenario, counts, cleanup=None):
        result = native_command([str(binary), scenario])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stderr)
        self.assertEqual(1, len(result.stdout.splitlines()))
        payload = json.loads(result.stdout, object_pairs_hook=unique_object)
        expected = dict(zip(
            ("raw_accesses", "backend_calls", "fallback_calls",
             "publications", "owner_destructions"), counts))
        if cleanup is None:
            cleanup = (counts[-1], counts[-1])
        expected.update(zip(("rhi_device_cleanups", "rhi_tail_cleanups"), cleanup))
        self.assertEqual({
            "status": "OWNER_ADAPTER_CPU_PASS", "scenario": scenario, **expected,
            "engine_integration": False, "bridge": "NOT_IMPLEMENTED",
            "profile_enabled": False, "gpu_runtime_tested": False,
            "carla_runtime_accepted": False, "fault_reproduced": False,
        }, payload)
        for key in expected:
            self.assertIs(type(payload[key]), int)
        return payload

    def test_enabled_twelve_deterministic_native_cases(self):
        for scenario, counts in COUNTS.items():
            with self.subTest(scenario=scenario):
                self.assert_case(self.enabled, scenario, counts)

    def test_moved_from_retirement_predicate_is_false(self):
        self.assert_case(self.enabled, "retirement-moved-from", (0, 0, 0, 0, 1))
        self.assert_case(self.enabled, "move-running-cleanup", (0, 0, 0, 0, 1))

    def test_finished_retirement_predicate_is_false(self):
        self.assert_case(self.enabled, "retirement-finished", (0, 0, 0, 0, 1))

    def test_nested_abandonment_revokes_live_leader_permission(self):
        self.assert_case(self.enabled, "retirement-abandoned-nested", (0, 0, 0, 0, 0))

    def test_wrong_thread_retirement_predicates_are_false(self):
        self.assert_case(self.enabled, "retirement-wrong-thread", (0, 0, 0, 0, 1))

    def test_live_leader_and_nested_retirement_ignore_orthogonal_poison(self):
        self.assert_case(self.enabled, "retirement-live-nested-poison", (0, 0, 0, 0, 1))

    def test_device_body_completion_keeps_concurrent_callers_waiting_for_whole_rhi(self):
        self.assert_case(self.enabled, "device-body-not-whole-rhi", (0, 0, 0, 0, 1))

    def test_each_partial_failed_or_abandoned_stage_retains_progress_and_failure(self):
        for prefix in ("failed", "abandoned"):
            for stage, destroyed, cleanup in (
                ("pre-cleanup", 0, (0, 0)),
                ("device-body", 0, (1, 0)),
                ("rhi-tail", 1, (1, 0)),
            ):
                with self.subTest(prefix=prefix, stage=stage):
                    self.assert_case(self.enabled, f"{prefix}-{stage}",
                                     (0, 0, 0, 0, destroyed), cleanup)

    def test_reentrant_shutdown_and_invalid_completion_cannot_authorize_cleanup(self):
        for scenario, destroyed, cleanup in (
            ("reentrant-shutdown", 0, (0, 0)),
            ("unfinished-nested-finish", 0, (1, 0)),
            ("premature-rhi-tail", 0, (1, 0)),
            ("incomplete-rhi-finish", 1, (1, 0)),
        ):
            with self.subTest(scenario=scenario):
                self.assert_case(self.enabled, scenario, (0, 0, 0, 0, destroyed), cleanup)

    def test_stage_authorization_invariants_remain_active_under_ndebug(self):
        for scenario in ("invariant-moved-stage", "invariant-finished-stage",
                         "invariant-wrong-thread-stage"):
            with self.subTest(scenario=scenario):
                result = native_command([str(self.enabled), scenario])
                self.assertEqual(-signal.SIGABRT, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertNotIn("PASS", result.stderr)

    def test_default_disabled_cpu_configuration_uses_original_synchronous_branch(self):
        self.assert_case(self.disabled, "default-disabled", (1, 1, 0, 1, 0))

    def test_bad_cli_cannot_claim_pass(self):
        for arguments in ([], ["unknown"], ["--help"], ["cache-hit-return", "extra"]):
            with self.subTest(arguments=arguments):
                result = native_command([str(self.enabled), *arguments])
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertNotIn("PASS", result.stderr)

    def test_fixture_assertions_remain_active_under_ndebug(self):
        binary = self.build("forced_failure", enabled=True,
                            flags=["-DCARLA_OWNER_FORCE_FAILURE"])
        result = native_command([str(binary), "cache-hit-return"])
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("forced always-on assertion failure", result.stderr)

    def test_canonical_invariants_remain_active_under_ndebug(self):
        binary = self.build("invariant_failure", enabled=True,
                            flags=["-DCARLA_OWNER_INVARIANT_FAILURE"])
        result = native_command([str(binary), "cache-hit-return"])
        self.assertEqual(-signal.SIGABRT, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertNotIn("PASS", result.stderr)

    def test_no_gpu_engine_dependencies_in_native_elf(self):
        readelf = shutil.which("readelf")
        if readelf is None:
            self.skipTest("readelf is not installed")
        result = native_command([readelf, "-d", str(self.enabled)])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse(any(name in result.stdout.lower() for name in (
            "vulkan", "nvidia", "cuda", "carla", "libue")))


if __name__ == "__main__":
    unittest.main()
