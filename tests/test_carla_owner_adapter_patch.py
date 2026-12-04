"""Selected ORIGINAL source identities, real patch application, and hook mutations."""

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import NATIVE, native_command


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/carla/check_owner_adapter_patch.py"
SPEC = importlib.util.spec_from_file_location("owner_adapter_patch_check", SCRIPT)
patch_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(patch_check)
PREFIX = patch_check.PREFIX
PUBLIC = PREFIX + "Public/VulkanDynamicRHI.h"
DEVICE = PREFIX + "Private/VulkanDevice.cpp"
DEVICE_HEADER = PREFIX + "Private/VulkanDevice.h"
PIPELINE = PREFIX + "Private/VulkanPipeline.cpp"
RHI = PREFIX + "Private/VulkanRHI.cpp"


@unittest.skipUnless(
    NATIVE and patch_check.ORIGINAL.is_dir(),
    "reviewed ORIGINAL UE checkout and bounded Linux subprocess support required",
)
class OwnerAdapterPatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original, cls.identities = patch_check.read_sources(patch_check.ORIGINAL)
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-owner-patch-tests-")
        cls.addClassCleanup(cls.temp.cleanup)
        selected = Path(cls.temp.name)
        for name, text in cls.original.items():
            path = selected / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        patch_check.git(patch_check.ORIGINAL, "apply", "--check", str(patch_check.PATCH))
        patch_check.git(selected, "apply", str(patch_check.PATCH))
        cls.wired = {
            name: (selected / name).read_text(encoding="utf-8") for name in cls.original
        }
        cls.patched = {name: patch_check.adapter_branch(text, False, patch_check.WORKER_MACRO)
                       for name, text in cls.wired.items()}

    @classmethod
    def tearDownClass(cls):
        final, identities = patch_check.read_sources(patch_check.ORIGINAL)
        if cls.original != final or cls.identities != identities:
            raise AssertionError("ORIGINAL sources changed during patch tests")

    def test_actual_reviewed_functions_and_default_off_token_equivalence(self):
        patch_check.check_hooks(self.original, self.wired)
        self.assertEqual(6, len(self.original))
        self.assertEqual(357351, sum(value[0] for value in patch_check.IDENTITIES.values()))
        for name in self.original:
            with self.subTest(name=name):
                self.assertNotIn("CarlaOwnerGate", self.original[name])
                self.assertEqual(
                    patch_check.tokens(self.original[name]),
                    patch_check.tokens(patch_check.adapter_branch(self.patched[name], False)),
                )

    def test_check_only_cli_records_truthful_boundaries_and_is_read_only(self):
        result = native_command([sys.executable, "-I", "-B", "-S", str(SCRIPT)])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stderr)
        self.assertEqual({
            "status": "OWNER_ADAPTER_PATCH_CHECK_PASS",
            "source_files": 6, "source_bytes": 357351,
            "ue_head": "5502950e1644fc3863fbd7274150d36c7ff3523c",
            "patch_applied_to_original": False, "full_ue_build": "UNBUILT",
            "bridge": "NOT_IMPLEMENTED", "profile_enabled": False,
            "engine_runtime_tested": False, "gpu_runtime_tested": False,
            "carla_runtime_accepted": False, "fault_reproduced": False,
        }, json.loads(result.stdout))

    def test_remove_move_split_or_weaken_hooks_is_rejected(self):
        mutations = (
            ("remove-enter", PIPELINE,
             "auto CarlaToken = CarlaOwnerGate.enter(CarlaOwnerGate.key(), CarlaComputeProducer);",
             "carla_owner::Token CarlaToken;"),
            ("remove-first-access", PIPELINE,
             "if (!CarlaToken || !CarlaToken.first_access()) { std::abort(); }", ""),
            ("owner-use-before-permission", PIPELINE,
             "auto CarlaToken = CarlaOwnerGate.enter(CarlaOwnerGate.key(), CarlaComputeProducer);",
             "Device->GetPipelineStateCache();\n"
             "\tauto CarlaToken = CarlaOwnerGate.enter(CarlaOwnerGate.key(), CarlaComputeProducer);"),
            ("move-first-access-after-owner-use", PIPELINE,
             "if (!CarlaToken || !CarlaToken.first_access()) { std::abort(); }\n"
             "\tFComputePipelineStateRHIRef CarlaPipeline =\n"
             "\t\tDevice->PipelineStateCache->RHICreateComputePipelineState(ComputeShader, CarlaToken);",
             "FComputePipelineStateRHIRef CarlaPipeline =\n"
             "\t\tDevice->PipelineStateCache->RHICreateComputePipelineState(ComputeShader, CarlaToken);\n"
             "\tif (!CarlaToken || !CarlaToken.first_access()) { std::abort(); }"),
            ("early-finish", PIPELINE,
             "FComputePipelineStateRHIRef CarlaPipeline =\n"
             "\t\tDevice->PipelineStateCache->RHICreateComputePipelineState(ComputeShader, CarlaToken);\n"
             "\tCarlaToken.finish();",
             "CarlaToken.finish();\n\tFComputePipelineStateRHIRef CarlaPipeline =\n"
             "\t\tDevice->PipelineStateCache->RHICreateComputePipelineState(ComputeShader, CarlaToken);"),
            ("remove-direct-close", DEVICE,
             "auto CarlaRetirement = CarlaOwnerGate.retire();", ""),
            ("mutation-before-direct-close", DEVICE,
             "auto CarlaRetirement = CarlaOwnerGate.retire();",
             "ImmediateContext->ReleasePendingState();\n"
             "\tauto CarlaRetirement = CarlaOwnerGate.retire();"),
            ("remove-shutdown-close", RHI,
             "auto CarlaRetirement = CarlaOwnerGate.retire();", ""),
            ("split-device-gate", DEVICE,
             "CarlaOwnerGate(InRHI->GetCarlaOwnerGate()),", "CarlaOwnerGate(1),"),
            ("split-member-gate", DEVICE_HEADER,
             "const carla_owner::Gate CarlaOwnerGate;", "const carla_owner::Gate CarlaOwnerGate{1};"),
            ("remove-serialized-token", PIPELINE,
             "SerializedPipeline = CreateComputePipelineFromShader(ComputeShader, CarlaToken);",
             "SerializedPipeline = CreateComputePipelineFromShader(ComputeShader);"),
            ("remove-ordinary-token", PIPELINE,
             "ComputePipeline = CreateComputePipelineFromShader(ComputeShader, CarlaToken);",
             "ComputePipeline = CreateComputePipelineFromShader(ComputeShader);"),
            ("remove-commit", PIPELINE,
             "if (!CarlaToken.commit_backend()) { std::abort(); }", ""),
            ("remove-poison", PIPELINE,
             "if (Result == VK_ERROR_DEVICE_LOST) { CarlaToken.poison(); }", ""),
            ("remove-manager-assertion", PIPELINE,
             "if (!Device->GetCarlaOwnerGate().owns_device_destruction()) { std::abort(); }", ""),
            ("remove-destruction-completion", DEVICE,
             "CarlaRetirement.end_device_destruction();", ""),
            ("erase-direct-first-failure-recording", DEVICE,
             "const auto CarlaDeviceStep = CarlaRetirement.begin_device_destruction();",
             "const auto CarlaDeviceStep = carla_owner::CleanupStep::Done;"),
            ("remove-nonenablable-stop", PUBLIC,
             "#error CARLA owner adapter cannot be enabled:", "// prerequisite status:"),
            ("default-on", PUBLIC, "#define CARLA_VULKAN_OWNER_ADAPTER 0",
             "#define CARLA_VULKAN_OWNER_ADAPTER 1"),
        )
        for name, relative, old, new in mutations:
            with self.subTest(mutation=name):
                self.assertEqual(1, self.patched[relative].count(old), name)
                changed = dict(self.patched)
                changed[relative] = changed[relative].replace(old, new, 1)
                with self.assertRaises(patch_check.CheckError):
                    patch_check.check_owner_hooks(self.original, changed)

    def test_moved_shutdown_hook_and_early_destruction_hook_are_rejected(self):
        changed = dict(self.patched)
        close = "auto CarlaRetirement = CarlaOwnerGate.retire();"
        changed[RHI] = changed[RHI].replace(close, "", 1).replace(
            "SavePipelineCache();", "SavePipelineCache();\n#if CARLA_VULKAN_OWNER_ADAPTER\n"
            f"\t{close}\n#endif", 1)
        with self.assertRaises(patch_check.CheckError):
            patch_check.check_owner_hooks(self.original, changed)
        changed = dict(self.patched)
        done = "CarlaRetirement.end_device_destruction();"
        changed[DEVICE] = changed[DEVICE].replace(done, "", 1).replace(
            "\tVulkanRHI::vkDestroyDevice(Device, VULKAN_CPU_ALLOCATOR);",
            f"#if CARLA_VULKAN_OWNER_ADAPTER\n\t{done}\n#endif\n"
            "\tVulkanRHI::vkDestroyDevice(Device, VULKAN_CPU_ALLOCATOR);", 1)
        with self.assertRaises(patch_check.CheckError):
            patch_check.check_owner_hooks(self.original, changed)

    def test_cleanup_stages_raw_access_duplication_and_failure_mutations_are_rejected(self):
        mutations = (
            ("pre-completed-before-resource-release", RHI,
             "FRenderResource::ReleaseRHIForAllResources();",
             "#if CARLA_VULKAN_OWNER_ADAPTER\n"
             "\t\tCarlaRetirement.end_rhi_device_cleanup();\n#endif\n"
             "\t\tFRenderResource::ReleaseRHIForAllResources();"),
            ("tail-before-device-body", RHI,
             "\tDevice->Destroy();",
             "#if CARLA_VULKAN_OWNER_ADAPTER\n"
             "\tCarlaRetirement.begin_rhi_tail();\n#endif\n\tDevice->Destroy();"),
            ("finish-before-instance-tail", RHI,
             "\tdelete Device;",
             "#if CARLA_VULKAN_OWNER_ADAPTER\n"
             "\tCarlaRetirement.finish();\n#endif\n\tdelete Device;"),
            ("raw-device-after-retired-body", DEVICE,
             "CarlaRetirement.end_device_destruction();",
             "CarlaRetirement.end_device_destruction();\n"
             "\tImmediateContext->ReleasePendingState();"),
            ("raw-device-after-rhi-body", RHI,
             "if (CarlaRetirement.begin_rhi_tail() != carla_owner::CleanupStep::Run) { std::abort(); }",
             "if (CarlaRetirement.begin_rhi_tail() != carla_owner::CleanupStep::Run) { std::abort(); }\n"
             "\tDevice->PrepareForDestroy();"),
            ("duplicate-render-resource-release", RHI,
             "CarlaRetirement.end_rhi_device_cleanup();",
             "FRenderResource::ReleaseRHIForAllResources();\n"
             "\tCarlaRetirement.end_rhi_device_cleanup();"),
            ("duplicate-sampler-cleanup", RHI,
             "CarlaRetirement.end_rhi_device_cleanup();",
             "Device->SamplerMap.Empty();\n\tCarlaRetirement.end_rhi_device_cleanup();"),
            ("duplicate-context-cleanup", DEVICE,
             "CarlaRetirement.end_device_destruction();",
             "ImmediateContext->ReleasePendingState();\n"
             "\tCarlaRetirement.end_device_destruction();"),
            ("duplicate-instance-tail", RHI,
             "CarlaRetirement.end_rhi_tail();",
             "VulkanRHI::vkDestroyInstance(Instance, VULKAN_CPU_ALLOCATOR);\n"
             "\tCarlaRetirement.end_rhi_tail();"),
            ("conceal-failure-reason", DEVICE,
             "CarlaOwnerGate.snapshot().cleanup_failure",
             "carla_owner::CleanupFailure::None"),
            ("discard-failed-finish", RHI,
             "if (!CarlaRetirement.finish()) { std::abort(); }",
             "CarlaRetirement.finish();"),
            ("remove-pre-completion", RHI, "CarlaRetirement.end_rhi_device_cleanup();", ""),
            ("remove-tail-completion", RHI, "CarlaRetirement.end_rhi_tail();", ""),
            ("remove-precondition", RHI,
             "if (CarlaRetirement.begin_rhi_device_cleanup() != carla_owner::CleanupStep::Run)",
             "if (false)"),
            ("accept-rejected-direct-first", DEVICE,
             "if (CarlaDeviceStep == carla_owner::CleanupStep::Rejected)",
             "if (false)"),
        )
        for name, relative, old, new in mutations:
            with self.subTest(mutation=name):
                self.assertEqual(1, self.patched[relative].count(old), name)
                changed = dict(self.patched)
                changed[relative] = changed[relative].replace(old, new, 1)
                with self.assertRaises(patch_check.CheckError):
                    patch_check.check_owner_hooks(self.original, changed)

    def test_changed_identity_and_symlink_are_not_reviewed_sources(self):
        with tempfile.TemporaryDirectory(prefix="carla-owner-source-negatives-") as directory:
            root = Path(directory)
            for name, text in self.original.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            path = root / DEVICE
            path.write_text(self.original[DEVICE] + "\n", encoding="utf-8")
            with self.assertRaisesRegex(patch_check.CheckError, "identity differs"):
                patch_check.read_sources(root)
            path.unlink()
            path.symlink_to(patch_check.ORIGINAL / DEVICE)
            with self.assertRaises(OSError):
                patch_check.read_source(path)
            self.assertTrue(path.is_symlink())

    def test_no_copied_gate_implementation_and_only_selected_patch_targets(self):
        patch = patch_check.PATCH.read_text(encoding="utf-8")
        self.assertNotIn("class Gate", patch)
        self.assertNotIn("struct State", patch)
        self.assertNotIn("bridge_mock", patch)
        self.assertIn('#include "carla_owner_admission.h"', patch)
        with self.assertRaisesRegex(patch_check.CheckError, "only the reviewed ORIGINAL"):
            patch_check.verify(Path(self.temp.name))


if __name__ == "__main__":
    unittest.main()
