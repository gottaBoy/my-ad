"""Bounded CPU validation of the canonical leaf and exact patched callback."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from scripts.carla import check_callback_state_patch as patch
from tests.test_carla_bridge_cpu_native import (
    BUILD_FLAGS, GXX, NATIVE, native_command, unique_object,
)


ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / "scripts/carla/carla_vulkan_debug_callback_state.h"
FIXTURE = ROOT / "tests/carla_callback_state_fixture.cpp"
HELPER_CASES = (
    "unique-race", "toggle", "buckets", "saturation", "patterns",
    "pattern-concurrency", "parse-reentry",
)
CALLBACK_CASES = {
    # callback calls, ordinary+diagnostic logs, debug chunks, ensures, stack calls
    "concurrent-first-message": (2, 1, 0, 0, 0),
    "duplicate-toggle": (6, 4, 0, 0, 0),
    "callback-buckets": (16, 9, 0, 2, 0),
    "callback-patterns": (3, 4, 0, 0, 2),
    "reentrant-sink": (2, 3, 0, 0, 2),
    "exclusions": (10, 1, 0, 1, 0),
    "debug-output": (2, 1, 2, 0, 0),
    "unresolved-option": (2, 2, 0, 0, 1),
}


class CallbackStateFixture:
    @classmethod
    def build(cls, name, *, extracted=False, header=None, flags=()):
        include = cls.directory / name
        include.mkdir()
        (include / HEADER.name).write_text(
            HEADER.read_text() if header is None else header, encoding="utf-8")
        if extracted:
            with patch.reviewed_copy() as (_, proposed):
                snippet = patch.standalone_callback(proposed)
            (include / "carla_callback_extracted.inc").write_text(snippet, encoding="utf-8")
        binary = include / "fixture"
        result = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti",
            *(["-DCARLA_CALLBACK_EXTRACTED"] if extracted else []), *flags,
            "-I", str(include), str(FIXTURE), "-o", str(binary),
        ], compile=True)
        if result.returncode:
            raise AssertionError(f"standalone fixture build failed:\n{result.stderr}")
        if result.stdout or result.stderr:
            raise AssertionError(f"unexpected compiler output:\n{result.stdout}{result.stderr}")
        return binary

    def assert_case(self, binary, scenario, counts=(0, 0, 0, 0, 0)):
        result = native_command([str(binary), scenario])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stderr)
        self.assertEqual(1, len(result.stdout.splitlines()))
        payload = json.loads(result.stdout, object_pairs_hook=unique_object)
        numeric = dict(zip(("callback_calls", "log_lines", "debug_chunks",
                            "ensure_failures", "stack_calls"), counts))
        self.assertEqual({
            "status": "CALLBACK_STATE_CPU_PASS", "scenario": scenario, **numeric,
            "engine_integration": False, "bridge": "NOT_IMPLEMENTED",
            "profile_enabled": False, "gpu_runtime_tested": False,
            "carla_runtime_accepted": False, "fault_reproduced": False,
        }, payload)
        for key in numeric:
            self.assertIs(type(payload[key]), int)


@unittest.skipUnless(NATIVE, "callback state fixture requires existing Linux GCC")
class CallbackStateNativeTest(CallbackStateFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="carla-callback-native-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        cls.helper = cls.build("helper")

    def test_seven_canonical_state_cases(self):
        for scenario in HELPER_CASES:
            with self.subTest(scenario=scenario):
                self.assert_case(self.helper, scenario)

    def test_ndebug_does_not_disable_fixture_assertions(self):
        binary = self.build("always_on", flags=["-DCARLA_CALLBACK_FORCE_FAILURE"])
        result = native_command([str(binary), "toggle"])
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("forced always-on assertion failure", result.stderr)

    def test_cli_rejects_missing_extra_unknown_and_option(self):
        for arguments in ([], ["toggle", "extra"], ["unknown"], ["--help"]):
            with self.subTest(arguments=arguments):
                result = native_command([str(self.helper), *arguments])
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertNotIn("PASS", result.stderr)

    def test_removed_atomic_claim_is_caught_by_concurrent_case(self):
        text = HEADER.read_text()
        needle = """entry.compare_exchange_strong(observed, key,
                                          std::memory_order_relaxed,
                                          std::memory_order_relaxed)"""
        self.assertEqual(1, text.count(needle))
        # Keep all variables used; remove only the actual atomic claim.
        mutant = text.replace(needle, "(observed == 0 && key != 0)")
        binary = self.build("no_claim", header=mutant)
        result = native_command([str(binary), "unique-race"])
        self.assertEqual(2, result.returncode)
        self.assertIn("exactly one claim", result.stderr)
        self.assertEqual("", result.stdout)

    def test_removed_bucket_bound_is_caught(self):
        text = HEADER.read_text()
        mutant = text.replace("!unique || bucket >= bucket_count", "!unique")
        self.assertNotEqual(text, mutant)
        binary = self.build("no_bound", header=mutant)
        result = native_command([str(binary), "buckets"])
        self.assertNotEqual(0, result.returncode)
        self.assertEqual("", result.stdout)

    def test_removed_ready_publication_is_caught(self):
        text = HEADER.read_text()
        mutant = text.replace(
            "pattern_status_.store(PatternStatus::Ready, std::memory_order_release);",
            "pattern_status_.store(PatternStatus::Unresolved, std::memory_order_release);")
        self.assertNotEqual(text, mutant)
        binary = self.build("no_ready", header=mutant)
        # The normal scenario checks pattern() before dereferencing it below.
        result = native_command([str(binary), "patterns"])
        self.assertNotEqual(0, result.returncode)
        self.assertEqual("", result.stdout)

    def test_pattern_reinitialization_is_caught(self):
        text = HEADER.read_text()
        needle = """!pattern_status_.compare_exchange_strong(
            expected, PatternStatus::Publishing, std::memory_order_acquire,
            std::memory_order_acquire)"""
        self.assertEqual(1, text.count(needle))
        # A bypassed initialization reservation permits a later write.
        mutant = text.replace(needle, "expected != PatternStatus::Unresolved")
        binary = self.build("repeat_init", header=mutant)
        result = native_command([str(binary), "patterns"])
        self.assertEqual(2, result.returncode)
        self.assertIn("pattern rewritten", result.stderr)
        self.assertEqual("", result.stdout)

    def test_no_lazy_initializer_guard_or_gpu_engine_dependencies(self):
        nm, readelf = shutil.which("nm"), shutil.which("readelf")
        if not nm or not readelf:
            self.skipTest("nm/readelf are not installed")
        symbols = native_command([nm, "-C", str(self.helper)])
        self.assertEqual(0, symbols.returncode, symbols.stderr)
        self.assertNotIn("__cxa_guard_", symbols.stdout)
        dependencies = native_command([readelf, "-d", str(self.helper)])
        self.assertEqual(0, dependencies.returncode, dependencies.stderr)
        self.assertFalse(any(name in dependencies.stdout.lower() for name in (
            "vulkan", "nvidia", "cuda", "carla", "libue")))


@unittest.skipUnless(NATIVE and (patch.ORIGINAL / patch.RELATIVE).is_file(),
                     "exact callback fixture requires reviewed local ORIGINAL source")
class ExtractedCallbackNativeTest(CallbackStateFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="carla-real-callback-native-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        cls.extracted = cls.build("extracted", extracted=True)

    def test_exact_patched_callback_eight_cases(self):
        for scenario, counts in CALLBACK_CASES.items():
            with self.subTest(scenario=scenario):
                self.assert_case(self.extracted, scenario, counts)


if __name__ == "__main__":
    unittest.main()
