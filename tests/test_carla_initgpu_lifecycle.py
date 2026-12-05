"""Real selected lifecycle bodies, typed fake leaves, fixed host-only bounds."""

import hashlib
import importlib.util
from pathlib import Path
import re
import signal
import tempfile
import unittest
from unittest import mock

from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "initgpu_check", ROOT / "scripts/carla/check_initgpu_lifecycle_patch.py")
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)


def enabled(text):
    for macro in (C.MACRO, C.R.MACRO, C.H.WORKER_MACRO, C.H.MACRO, C.R.G.MACRO):
        text = C.H.adapter_branch(text, True, macro)
    return text


def fragments(treated):
    text = {name: enabled(value) for name, value in treated.items()}
    device = text[C.D]
    rhi = text[C.RC]
    header = text[C.DH]
    first = header.index("\tenum class ECarlaGpuState")
    last = header.index("\tVkDevice Device;", first)
    renderpass = next(line for line in header.splitlines()
                      if "FVulkanRenderPassManager* RenderPassManager = nullptr;" in line)
    result = {"initgpu_fields.inc": header[first:last],
              "initgpu_renderpass_field.inc": renderpass + "\n"}
    rhi_header = text[C.RH]
    first = rhi_header.index("\tenum class ECarlaRhiInit")
    last = rhi_header.index("\tfriend class FVulkanDevice;", first)
    result["initgpu_rhi_fields.inc"] = rhi_header[first:last]
    signatures = (
        "FVulkanDevice::FVulkanDevice(", "FVulkanDevice::~FVulkanDevice(",
        "bool FVulkanDevice::CarlaCreateDevice(", "void FVulkanDevice::CreateDevice(",
        "bool FVulkanDevice::CarlaGpuAuthorized(", "bool FVulkanDevice::CarlaGpuBegin(",
        "bool FVulkanDevice::CarlaGpuComplete(", "bool FVulkanDevice::CarlaInitGPUComplete(",
        "bool FVulkanDevice::CarlaRollbackInitGPU(", "bool FVulkanDevice::CarlaTryInitGPU(",
        "void FVulkanDevice::InitGPU(", "void FVulkanDevice::Destroy(",
        "void FVulkanDevice::WaitUntilIdle(", "void FVulkanDevice::PrepareForDestroy(",
    )
    bodies = [C.raw_function(device, signature) for signature in signatures]
    for signature in (
        "FVulkanCommandListContext::FVulkanCommandListContext(",
        "FVulkanCommandListContext::~FVulkanCommandListContext(",
        "void FVulkanCommandListContext::ReleasePendingState(",
        "FVulkanCommandListContextImmediate::FVulkanCommandListContextImmediate(",
        "FVulkanDynamicRHI::FVulkanDynamicRHI(",
        "void FVulkanDynamicRHI::CarlaInitializeConstruction(",
        "FVulkanDevice* FVulkanDynamicRHI::CarlaConstructionDevice(",
        "void FVulkanDynamicRHI::CarlaInit(",
        "void FVulkanDynamicRHI::Init(",
        "void FVulkanDynamicRHI::InitInstance(",
        "void FVulkanDynamicRHI::CarlaDrainComputeResourcesForShutdown(",
        "void FVulkanDynamicRHI::Shutdown(",
    ):
        bodies.append(C.raw_function(rhi, signature))
    destructor = re.findall(r"^FVulkanDynamicRHI::~FVulkanDynamicRHI\(\) = default;$", rhi, re.M)
    if len(destructor) != 1:
        raise AssertionError("actual RHI destructor differs")
    bodies.append(destructor[0])
    # Queue's actual complete constructor/destructor prove ownership. These
    # two tiny bodies are pinned independently; other queue work is a fake leaf.
    proof = {
        "VulkanQueue.cpp": (6287, "7832062214a51569141d13d5d190fb8e1cd05dc07aae23461cca2a0ec3a5a3da"),
    }
    for name, identity in proof.items():
        raw, _ = C.H.read_source(C.H.ORIGINAL / C.V / "Private" / name)
        if (len(raw), hashlib.sha256(raw).hexdigest()) != identity:
            raise AssertionError("queue proof changed")
        for signature in ("FVulkanQueue::FVulkanQueue(", "FVulkanQueue::~FVulkanQueue("):
            bodies.insert(0, C.raw_function(raw.decode(), signature))
    result["initgpu_bodies.inc"] = "\n".join(bodies)
    instance = C.raw_function(rhi, "void FVulkanDynamicRHI::CarlaInitInstance(")
    cutoff = instance.index("#if VULKAN_HAS_DEBUGGING_ENABLED")
    prefix = instance[:cutoff]
    tail = instance[instance.index("\t\tFRenderResource::InitPreRHIResources();"):]
    result["initgpu_instance.inc"] = (
        prefix + '\n\t\tevent("Capabilities"); // explicit platform capability shim\n' + tail
    )
    return result


class InitGpuLifecycleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE:
            raise AssertionError("bounded Linux native support required")
        cls.original, cls.identities = C.read_sources()
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-initgpu-native-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.base = C.apply_base(cls.directory, cls.original)
        C.apply_lifecycle(cls.directory)
        cls.treated = {name: (cls.directory / name).read_text() for name in cls.original}
        C.check(cls.base, cls.treated)
        cls.pipeline_original, cls.pipeline_identity = C.read_pipeline_source()
        cls.pipeline_proof = C.pipeline_destruction_proof(cls.directory, cls.pipeline_original)
        (cls.directory / "initgpu_pipeline_destructor_guard.inc").write_text(cls.pipeline_proof["guard"])
        for name, content in fragments(cls.treated).items():
            (cls.directory / name).write_text(content)
        cls.canonical = {}
        for name, data in C.read_canonical().items():
            path = ROOT / "scripts/carla" / name
            cls.canonical[path] = data
            (cls.directory / name).write_bytes(data)
        cls.binaries = []
        for mode, flags in (("normal", []), ("noexceptions", ["-fno-exceptions", "-fno-rtti"])):
            binary = cls.directory / mode
            result = native_command([
                GXX, *BUILD_FLAGS, "-fno-elide-constructors",
                "-Wno-unused-parameter", "-Wno-unused-variable", "-Wno-sign-compare", *flags,
                "-I", str(cls.directory), str(ROOT / "tests/carla_initgpu_lifecycle_fixture.cpp"),
                str(ROOT / "tests/carla_initgpu_backend_fixture.cpp"),
                "-o", str(binary),
            ], compile=True)
            if result.returncode or result.stdout or result.stderr:
                raise AssertionError(result.stdout + result.stderr)
            cls.binaries.append(binary)

    @classmethod
    def tearDownClass(cls):
        observed, identities = C.read_sources()
        if observed != cls.original or identities != cls.identities:
            raise AssertionError("lifecycle ORIGINAL drift")
        if C.read_pipeline_source() != (cls.pipeline_original, cls.pipeline_identity):
            raise AssertionError("pipeline ORIGINAL drift")
        for path, expected in cls.canonical.items():
            if C.H.read_source(path)[0] != expected:
                raise AssertionError("canonical changed: " + str(path))

    def test_actual_complete_stage_sequence_alias_context_and_shutdown(self):
        for binary in self.binaries:
            for case in ("normal", "alias"):
                run = native_command([str(binary), case])
                self.assertEqual(0, run.returncode, run.stderr)
                self.assertEqual("SELECTED_INITGPU_CPU_PASS\n", run.stdout)

    def test_actual_null_allocation_rollback_or_submitted_work_retention(self):
        for binary in self.binaries:
            for stage in ("Queue1", "Queue2", "Queue3", "RenderPass", "DescriptorCache", "DescriptorPools",
                          "Bindless", "Pipeline", "Immediate1", "Immediate2", "Context1", "Context2",
                          "Sampler", "Texture", "RayTracing"):
                with self.subTest(mode=binary.name, stage=stage):
                    run = native_command([str(binary), "null-" + stage])
                    self.assertEqual(0, run.returncode, run.stderr)
                    self.assertEqual("SELECTED_INITGPU_CPU_PASS\n", run.stdout)

    def test_opaque_stage_unwind_retains_owner_and_noexception_is_fatal(self):
        for binary in self.binaries:
            for stage in ("Probe", "DrawMarkers", "CreateDevice", "QueueGet",
                          "Platform", "Formats", "DeviceMemory", "Memory", "Fence",
                          "Staging", "CrashBuffer", "CrashAllocation", "RenderPass",
                          "DescriptorCache", "DescriptorPools", "DescriptorPoolsInit",
                          "Bindless", "BindlessInit", "Pipeline", "CommandBuffers",
                          "Submit", "Pending", "TempAllocator", "CommandBuffers2",
                          "CommandBuffers3", "Validation", "Chunked", "PipelineLoad",
                          "Sampler", "Texture", "RayTracing", "Post"):
                with self.subTest(mode=binary.name, stage=stage):
                    run = native_command([str(binary), "opaque-" + stage])
                    self.assertEqual(0 if binary.name == "normal" else -signal.SIGABRT,
                                     run.returncode, run.stderr)
                    if binary.name == "normal":
                        self.assertEqual("SELECTED_INITGPU_CPU_PASS\n", run.stdout)
                    else:
                        self.assertNotIn("PASS", run.stdout)

    def test_rhi_opaque_callback_failure_and_backend_abandon_never_publish(self):
        for binary in self.binaries:
            for case in ("rhi-opaque-Capabilities", "rhi-opaque-PreResources", "backend-abandon"):
                run = native_command([str(binary), case])
                expected = (-signal.SIGABRT if binary.name == "noexceptions" and
                            case != "backend-abandon" else 0)
                self.assertEqual(expected, run.returncode, run.stderr)
                if not expected:
                    self.assertEqual("SELECTED_INITGPU_CPU_PASS\n", run.stdout)

    def test_actual_legacy_reentry_constructor_and_driver_fatal_stops(self):
        for binary in self.binaries:
            for case in ("legacy-init", "legacy-gpu", "reentry", "Instance", "SelectDevice", "driver"):
                run = native_command([str(binary), case])
                self.assertEqual(-signal.SIGABRT, run.returncode, run.stderr)
                self.assertNotIn("PASS", run.stdout)

    def test_same_owner_minimum_stage_and_live_resource_rollback_reject(self):
        for binary in self.binaries:
            for case in ("foreign-cap", "closed-cap", "resource-held", "backend", "null-handle"):
                run = native_command([str(binary), case])
                self.assertEqual(0, run.returncode, run.stderr)
                self.assertEqual("SELECTED_INITGPU_CPU_PASS\n", run.stdout)

    def test_artifact_rejects_extra_duplicate_literal_and_oversized_sections(self):
        data = C.PATCH.read_bytes()
        C.validate_patch(data)
        header = next(line for line in data.splitlines() if line.startswith(b"diff --git "))
        for changed in (
            data.replace(C.PATCH_TRAILER, header + b"\n\n" + C.PATCH_TRAILER, 1),
            data.replace(header, b"diff --git a/unselected b/unselected", 1),
            data.replace(b"delta ", b"literal ", 1),
            re.sub(rb"delta [0-9]+", b"delta 131073", data, count=1),
            b"x" * (64 * 1024) + data,
            data.removesuffix(C.PATCH_TRAILER),
            data.replace(b"\n\n" + C.PATCH_TRAILER, b"\n" + C.PATCH_TRAILER, 1),
            data.replace(C.PATCH_TRAILER, C.PATCH_TRAILER.replace(b"End", b"Changed"), 1),
            data + b"\n",
        ):
            with self.assertRaises(C.H.CheckError):
                C.validate_patch(changed)
        changed = data.replace(b"delta 19\n", b"delta 18\n", 1)
        self.assertNotEqual(data, changed)
        C.validate_patch(changed)
        with mock.patch.object(C.H, "read_source", return_value=(changed, ())):
            with mock.patch.object(C.H, "git") as git:
                with self.assertRaisesRegex(C.H.CheckError, "artifact identity differs"):
                    C.apply_lifecycle(self.directory)
                git.assert_not_called()

    def test_real_pipeline_destructor_guard_rejects_weaker_or_late_authority(self):
        destructor = self.pipeline_proof["destructor"]
        guard = C.PIPELINE_DESTRUCTION_GUARD
        self.assertEqual(self.pipeline_proof["guard"], C.pipeline_destructor_guard(destructor))
        for changed in (
            destructor.replace(guard, "", 1),
            destructor.replace(guard, "// " + guard, 1),
            destructor.replace("owns_device_destruction()", "owns_drained_retirement()", 1),
            destructor.replace("if (!Device", "if (false && !Device", 1),
            destructor.replace(guard, "", 1).replace("DestroyCache();", "DestroyCache();\n" + guard, 1),
        ):
            with self.assertRaises(C.H.CheckError):
                C.pipeline_destructor_guard(changed)

    def test_disabled_equivalence_guard_order_and_meaningful_source_negatives(self):
        C.check(self.base, self.treated)
        for name, needle in (
            (C.D, "CarlaGpuActive != ECarlaGpuStep::None"),
            (C.D, "State->resources"),
            (C.D, "CarlaGpuHas(ECarlaGpuStep::Immediate)"),
            (C.D, "PipelineStateCache != nullptr"),
            (C.D, "CarlaGpuHas(ECarlaGpuStep::Pipeline)"),
            (C.DH, "RenderPassManager = nullptr"),
            (C.RC, "CarlaInitInstance(Construction);"),
            (C.RC, "Construction.access() != this"),
            (C.GC, "adopt_for_construction(CarlaConstructionOwner)"),
        ):
            mutated = dict(self.treated)
            self.assertIn(needle, mutated[name])
            mutated[name] = mutated[name].replace(needle, "", 1)
            with self.assertRaises(C.H.CheckError):
                C.check(self.base, mutated)
        source = self.directory / "guard.cpp"
        header = self.treated[C.GH]
        start = header.index("#ifndef " + C.MACRO)
        end = header.index("#ifndef CARLA_RHI_PARENT_ADMISSION", start)
        source.write_text("#define " + C.MACRO + " 1\n" + header[start:end])
        result = native_command([GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti",
                                 "-c", str(source), "-o", str(self.directory / "guard.o")],
                                compile=True)
        self.assertNotEqual(0, result.returncode)
        self.assertIn("CARLA InitGPU lifecycle is unapplied:", result.stderr)
