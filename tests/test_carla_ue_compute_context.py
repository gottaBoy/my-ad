"""Same canonical H/W/V/G code, bounded CPU native evidence, no driver."""

import importlib.util
import hashlib
from pathlib import Path
import re
import shlex
import shutil
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command
from tests.test_carla_vulkan_compute_adapter import (
    VULKAN_ROOT, VULKAN_HEADERS,
)

ROOT = Path(__file__).resolve().parents[1]
INCLUDE = ROOT / "scripts/carla"
FIXTURE = ROOT / "tests/carla_ue_compute_context_fixture.cpp"
SPEC = importlib.util.spec_from_file_location(
    "h_owner_check", INCLUDE / "check_owner_adapter_patch.py")
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)

def bounded_identity(path):
    data, _ = CHECK.read_source(path)
    return len(data), hashlib.sha256(data).hexdigest()

def snapshot_declarations(directory):
    """Read each fixed ORIGINAL declaration once; compilers use exact copies."""
    for name, identity in VULKAN_HEADERS.items():
        data, _ = CHECK.read_source(VULKAN_ROOT / name)
        if (len(data), hashlib.sha256(data).hexdigest()) != identity:
            raise AssertionError(f"local Vulkan declaration identity differs: {name}")
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


class UeComputeContextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE:
            raise AssertionError("bounded Linux GCC is required, never skip")
        cls.identities = {
            path: bounded_identity(path)
            for path in (INCLUDE / name for name in (
                "carla_ue_compute_context.h", "carla_compute_worker.h",
                "carla_vulkan_compute_adapter.h", "carla_owner_admission.h",
                "carla_parent_admission.h"))
        }
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-h-native-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.declarations = cls.directory / "declarations"
        snapshot_declarations(cls.declarations)
        cls.binary = cls.build("canonical", FIXTURE)

    @classmethod
    def build(cls, name, source, flags=(), include=INCLUDE):
        binary = cls.directory / name
        dep = cls.directory / (name + ".d")
        result = native_command([
            GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti",
            "-fno-elide-constructors", *flags, "-I", str(include),
            "-I", str(INCLUDE), "-I", str(cls.declarations),
            "-MMD", "-MF", str(dep), str(source), "-o", str(binary),
        ], compile=True)
        if result.returncode or result.stdout or result.stderr:
            raise AssertionError(f"bounded compile failed:\n{result.stdout}{result.stderr}")
        dependencies = {Path(word).resolve() for word in shlex.split(
            dep.read_text().replace("\\\n", " "))[1:]}
        expected_headers = {
            (include / path.name if (include / path.name).is_file() else path)
            for path in cls.identities
        }
        if not expected_headers.issubset(dependencies):
            raise AssertionError(f"declared canonical/mutation input absent: {expected_headers - dependencies}")
        engine_dependencies = {p for p in dependencies if cls.declarations in p.parents}
        if engine_dependencies != {cls.declarations / name for name in VULKAN_HEADERS}:
            raise AssertionError("unexpected Vulkan declaration closure")
        if any(VULKAN_ROOT in path.parents for path in dependencies):
            raise AssertionError("compiler bypassed the bounded declaration snapshot")
        for path, identity in cls.identities.items():
            if bounded_identity(path) != identity:
                raise AssertionError(f"canonical input drift: {path}")
        return binary

    def scenario(self, name, binary=None):
        result = native_command([str(binary or self.binary), name])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("UE_COMPUTE_CONTEXT_CPU_PASS\n", result.stdout)
        self.assertEqual("", result.stderr)

    def test_worker_fallback_capture_decline_preflight_and_scoped_authority(self):
        self.scenario("routes")

    def test_exact_error_nonnull_loss_and_success_null_ledger(self):
        self.scenario("results")

    def test_external_parents_and_consumed_scope_before_join_and_three_stages(self):
        self.scenario("shutdown-parent")

    def test_running_and_publication_scopes_prevent_early_retirement(self):
        self.scenario("shutdown-running")

    def test_actual_nothrow_allocation_null_uses_original_inputs_once(self):
        binary = self.build("allocation_null", FIXTURE, ["-DCARLA_UE_ACTUAL_ALLOCATION_NULL"])
        self.scenario("routes", binary)

    def test_unsafe_body_bypass_and_lost_original_input_mutations_fail_native(self):
        original = (INCLUDE / "carla_ue_compute_context.h").read_text()
        mutations = {
            "unsafe_bypass": (
                "if (!execution || execution->body != body || execution->entered ||",
                "if (!execution) return true;\n    if (execution->body != body || execution->entered ||"),
            "lost_original": (
                "const VkResult status = body(device, cache, info, &pipeline);",
                "const auto copied_info = info;\n"
                "      const VkResult status = body(device, cache, copied_info, &pipeline);"),
        }
        for name, (old, new) in mutations.items():
            with self.subTest(name=name):
                self.assertEqual(1, original.count(old))
                directory = self.directory / name
                directory.mkdir()
                (directory / "carla_ue_compute_context.h").write_text(original.replace(old, new))
                binary = self.build(name + "_fixture", FIXTURE, include=directory)
                run = native_command([str(binary), "routes"])
                self.assertNotEqual(0, run.returncode)
                self.assertNotIn("PASS", run.stdout)

    def test_bad_cli_and_no_loader_or_engine_dependency(self):
        for arguments in ([], ["unknown"], ["routes", "extra"]):
            run = native_command([str(self.binary), *arguments])
            self.assertEqual(2, run.returncode)
            self.assertNotIn("PASS", run.stdout)
        for tool, args in (("readelf", ["-d"]), ("nm", ["-u"])):
            executable = shutil.which(tool)
            self.assertIsNotNone(executable)
            run = native_command([executable, *args, str(self.binary)])
            self.assertEqual(0, run.returncode, run.stderr)
            self.assertNotRegex(run.stdout.lower(), r"lib(?:vulkan|cuda|nvidia|ue|carla)")
            self.assertIsNone(re.search(
                r"\b(?:vk[A-Z]\w*|cu[A-Z]\w*|cuda\w*|dlopen|dlsym|dlmopen)\b", run.stdout))

    def test_erased_or_duplicate_commit_fails_same_canonical_worker_execution(self):
        worker = (INCLUDE / "carla_compute_worker.h").read_text()
        old = "if (!permit.token_.commit_backend()) return {};"
        self.assertEqual(2, worker.count(old))
        for name, replacement in (("erased_commit", ""), ("duplicate_commit", old + "\n      " + old)):
            with self.subTest(name=name):
                directory = self.directory / name
                directory.mkdir()
                for header in ("carla_ue_compute_context.h", "carla_vulkan_compute_adapter.h"):
                    (directory / header).write_text((INCLUDE / header).read_text())
                (directory / "carla_compute_worker.h").write_text(worker.replace(old, replacement))
                binary = self.build(name + "_fixture", FIXTURE, include=directory)
                run = native_command([str(binary), "routes"])
                self.assertNotEqual(0, run.returncode)
                self.assertNotIn("PASS", run.stdout)


if __name__ == "__main__":
    unittest.main()
