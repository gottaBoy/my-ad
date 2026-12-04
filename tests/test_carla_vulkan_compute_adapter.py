"""Compile the canonical adapter with existing local declarations and W service."""

import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import (
    BUILD_FLAGS, GXX, NATIVE, native_command, unique_object,
)


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/carla_vulkan_compute_adapter_fixture.cpp"
ADAPTER_DIRECTORY = ROOT / "scripts/carla"
VULKAN_ROOT = Path(
    "/home/my/workspace/autodrive/my-ad/third_party/unreal-engine/"
    "Engine/Source/ThirdParty/Vulkan/Include"
)
# No discovery, system-header substitution, download, or install.
VULKAN_HEADERS = {
    "vulkan/vulkan_core.h": (
        1007428, "24b258dbfc5f177206fbffcf35f3a87cf756ee6f883167b92ecaeab16a5aa005"),
    "vulkan/vk_platform.h": (
        2828, "c4cabbcf699c90cde344095ae54da9435d117951aad114ba3a540c5997d7906f"),
    "vk_video/vulkan_video_codec_h264std.h": (
        13853, "072ee6eac80e73d93bb4bfe0059f99e581fc8b55b1437236185bb4ff377914b1"),
    "vk_video/vulkan_video_codec_h264std_encode.h": (
        6878, "052a6e357be8d88bf4be0db1b3da5a9cc1a6011cf4b3533759ff588e1e26f9f1"),
    "vk_video/vulkan_video_codec_h265std.h": (
        23416, "0cbdfd6c45ee8ca902e9c961cd7e49a4d601d443ea0ef2a60a8496b127ed397c"),
    "vk_video/vulkan_video_codec_h265std_encode.h": (
        7462, "7239f9f4e811546639111e562a8be1ec73ad5bef1c23d5fad80889f35e125e9c"),
    "vk_video/vulkan_video_codec_h264std_decode.h": (
        2722, "e1708b3996a740eeedb79f51d0f0e379f9bcae13566538375acaf73301023b58"),
    "vk_video/vulkan_video_codec_h265std_decode.h": (
        2428, "800946aa19d83d305d504e2e4141bc938f989e0cf8872cef97480238eefef1ea"),
    "vk_video/vulkan_video_codec_av1std.h": (
        16507, "f3ab53dbfdeb36a349f674656d50bd507f2e4b3c883343da74aace0df4f02a02"),
    "vk_video/vulkan_video_codec_av1std_decode.h": (
        4250, "96f923dc01cd3e266c081d88fa020525a20d63ffe4ce09a4c807a04ef3aaf97e"),
    "vk_video/vulkan_video_codecs_common.h": (
        660, "78cf3c99d3d57afa7ab1782ec6018b4bcdbe273f2843d76e3375282db875b71e"),
}
COUNTS = {
    "snapshot-moves": (1, 1),
    "unsupported-shapes": (15, 15),
    "dispatch-identity": (2, 2),
    "exact-results": (6, 4),
    "synchronous-fallback": (2, 2),
    "admission-rejection": (0, 0),
    "queued-poison": (1, 1),
    "cancel-fallback": (2, 2),
    "unknown-result": (0, 0),
}


def bounded_identity(path):
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > 4 * 1024 * 1024:
            raise AssertionError(f"not a bounded ordinary header: {path}")
        data = stream.read(4 * 1024 * 1024 + 1)
        after = os.fstat(stream.fileno())
    if before != after or len(data) != before.st_size:
        raise AssertionError(f"header changed during read: {path}")
    return len(data), hashlib.sha256(data).hexdigest()


def verify_vulkan_headers(directory=VULKAN_ROOT):
    actual = {}
    for relative, expected in VULKAN_HEADERS.items():
        actual[relative] = bounded_identity(directory / relative)
        if actual[relative] != expected:
            raise AssertionError(f"local declaration identity mismatch: {relative}")
    return actual


class VulkanComputeAdapterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE:
            raise AssertionError("existing Linux GCC and resource limits are required")
        verify_vulkan_headers()
        cls.worker_directory = Path(os.environ.get(
            "CARLA_COMPUTE_WORKER_INCLUDE", str(ADAPTER_DIRECTORY))).resolve()
        cls.worker_paths = [
            cls.worker_directory / "carla_compute_worker.h",
            cls.worker_directory / "carla_owner_admission.h",
        ]
        # Missing W is an error, never a service shim or a silently skipped run.
        cls.worker_identities = {
            path: bounded_identity(path) for path in cls.worker_paths
        }
        if cls.worker_identities[cls.worker_paths[1]] != bounded_identity(
                ADAPTER_DIRECTORY / "carla_owner_admission.h"):
            raise AssertionError("W and adapter must use the same canonical owner bytes")
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-vulkan-adapter-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.binary = cls.build("vulkan_adapter")

    @classmethod
    def build(cls, name, flags=()):
        binary = cls.directory / name
        dependencies = cls.directory / f"{name}.d"
        result = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti",
            "-fno-elide-constructors", *flags,
            "-I", str(ADAPTER_DIRECTORY), "-I", str(cls.worker_directory),
            "-I", str(VULKAN_ROOT), "-MMD", "-MF", str(dependencies),
            str(FIXTURE), "-o", str(binary),
        ], compile=True)
        if result.returncode or result.stdout or result.stderr:
            raise AssertionError(
                f"bounded adapter build failed:\n{result.stdout}{result.stderr}")
        cls.assert_input_stability()
        words = shlex.split(dependencies.read_text().replace("\\\n", " "))
        parsed = {Path(word).resolve() for word in words[1:]}
        expected = {VULKAN_ROOT / name for name in VULKAN_HEADERS}
        engine_root = VULKAN_ROOT.parents[5]
        engine_dependencies = {
            path for path in parsed if engine_root in path.parents
        }
        if engine_dependencies != expected:
            raise AssertionError(f"unexpected engine declaration closure: {engine_dependencies}")
        if not set(cls.worker_paths).issubset(parsed):
            raise AssertionError("fixture did not compile the actual canonical W/owner headers")
        return binary

    @classmethod
    def assert_input_stability(cls):
        for path, expected in cls.worker_identities.items():
            if bounded_identity(path) != expected:
                raise AssertionError(f"mutable W input changed during integration build: {path}")

    def assert_scenario(self, scenario):
        result = native_command([str(self.binary), scenario])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stderr)
        self.assertEqual(1, len(result.stdout.splitlines()))
        calls, cleanups = COUNTS[scenario]
        self.assertEqual({
            "status": "VULKAN_ADAPTER_CPU_PASS", "scenario": scenario,
            "wrapper_calls": calls, "caller_cleanups": cleanups,
            "canonical_service": True, "all_workers_joined": True,
            "engine_integration": False, "profile_enabled": False,
            "gpu_runtime_tested": False, "carla_runtime_accepted": False,
            "fault_reproduced": False,
        }, json.loads(result.stdout, object_pairs_hook=unique_object))

    def test_snapshot_rebinds_through_all_moves_and_actual_queue(self):
        self.assert_scenario("snapshot-moves")

    def test_unsupported_graphs_decline_untouched_and_original_fallback_once(self):
        self.assert_scenario("unsupported-shapes")

    def test_real_dispatch_cache_flags_base_index_and_thread_identity(self):
        self.assert_scenario("dispatch-identity")

    def test_exact_status_handles_classifier_and_caller_cleanup(self):
        self.assert_scenario("exact-results")

    def test_canonical_preaccept_and_snapshot_fallback(self):
        self.assert_scenario("synchronous-fallback")

    def test_invalid_stale_closed_and_poison_owner_cannot_fallback(self):
        self.assert_scenario("admission-rejection")

    def test_real_service_queued_poison_retains_independent_owner_tokens(self):
        self.assert_scenario("queued-poison")

    def test_real_service_cancel_requires_consumption_before_fallback(self):
        self.assert_scenario("cancel-fallback")

    def test_unknown_result_is_optional_absence_without_guessed_vkresult(self):
        self.assert_scenario("unknown-result")

    def test_bad_cli_never_emits_pass(self):
        for arguments in ([], ["unknown"], ["--help"], ["snapshot-moves", "extra"]):
            with self.subTest(arguments=arguments):
                result = native_command([str(self.binary), *arguments])
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertNotIn("PASS", result.stderr)

    def test_always_on_checks_survive_ndebug(self):
        binary = self.build("forced_failure", ["-DCARLA_VULKAN_ADAPTER_FORCE_FAILURE"])
        result = native_command([str(binary), "snapshot-moves"])
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("forced always-on assertion failure", result.stderr)
        self.assertNotIn("PASS", result.stderr)

    def test_elf_has_no_gpu_engine_or_dynamic_resolver_dependency(self):
        for tool, arguments in (("readelf", ["-d"]), ("nm", ["-u"])):
            executable = shutil.which(tool)
            self.assertIsNotNone(executable, f"existing {tool} is required")
            result = native_command([executable, *arguments, str(self.binary)])
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertNotRegex(result.stdout.lower(),
                                r"lib(?:vulkan|cuda|nvidia|ue|carla)")
            self.assertIsNone(re.search(
                r"\b(?:vk[A-Z]\w*|cu[A-Z]\w*|cuda\w*|dlopen|dlsym|dlmopen)\b",
                result.stdout))

    def test_fixed_local_declaration_closure_and_identity(self):
        self.assertEqual(11, len(VULKAN_HEADERS))
        self.assertEqual(1088432, sum(size for size, _ in VULKAN_HEADERS.values()))
        self.assert_input_stability()

    def test_missing_local_headers_fail_without_substitution_or_install(self):
        with tempfile.TemporaryDirectory(prefix="missing-vulkan-declarations-") as directory:
            with self.assertRaises(FileNotFoundError):
                verify_vulkan_headers(Path(directory))


if __name__ == "__main__":
    unittest.main()
