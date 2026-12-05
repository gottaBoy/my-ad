"""Exact treated resource/base declarations, factories and destruction on CPU."""

import importlib.util
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command
from tests.test_carla_ue_compute_context import snapshot_declarations

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "compute_resource_source_check", ROOT / "scripts/carla/check_compute_resource_patch.py")
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)
FIXTURE = ROOT / "tests/carla_compute_resource_source_fixture.cpp"

def raw_function(text, signature):
    start = text.index(signature)
    opening = text.index("\n{", start) + 1
    depth = 0
    for match in re.finditer(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]', text[opening:], re.S):
        if match.group() == "{":
            depth += 1
        elif match.group() == "}":
            depth -= 1
            if not depth:
                return text[start:opening + match.end()]
    raise AssertionError("unclosed selected function: " + signature)


def raw_class(text, signature):
    start = text.index(signature)
    opening = text.index("{", start)
    depth = 0
    for match in re.finditer(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]', text[opening:], re.S):
        if match.group() == "{":
            depth += 1
        elif match.group() == "}":
            depth -= 1
            if not depth:
                return text[start:opening + match.end()] + ";"
    raise AssertionError(f"class not closed: {signature}")


def enabled(text):
    for macro in (C.MACRO, C.H.MACRO, C.H.WORKER_MACRO, C.G.MACRO):
        text = C.H.adapter_branch(text, True, macro)
    return text


def fragments(treated, proof):
    text = {name: enabled(value) for name, value in treated.items()}
    rh = text[C.RHI_RESOURCES]
    resources = text[C.RESOURCES]
    pipelines = text[C.PIPELINE]
    shaders = text[C.SHADERS]
    rhi = text[C.V + "Private/VulkanRHI.cpp"]
    original_rhi = proof[C.R + "Private/RHIResources.cpp"]
    commands = proof[C.R + "Private/RHICommandList.cpp"]
    counts = proof["Engine/Source/Runtime/Core/Public/Templates/RefCounting.h"]
    rhi_classes = "\n".join(raw_class(rh, signature) for signature in (
        "class FRHIResource\n", "class FRHIShaderData\n",
        "class FRHIShader :", "class FRHIComputeShader :", "class FRHIComputePipelineState :"))
    result = {
        "resource_rhi.inc": raw_class(counts, "class FThreadSafeRefCountedObject\n") + "\n" + rhi_classes,
        "resource_shader.inc": next(line for line in resources.splitlines()
                                   if line.startswith("FVulkanDevice* CarlaComputeResourceDevice(")) + "\n" +
            "\n".join(raw_class(resources, signature) for signature in (
            "class FVulkanShaderModule :", "class FVulkanShader :",
            "template<typename BaseResourceType, EShaderFrequency ShaderType>\nclass TVulkanBaseShader",
            "class FVulkanShaderFactory\n")).replace(
                "class FVulkanShaderFactory\n",
                "typedef TVulkanBaseShader<FRHIComputeShader, SF_Compute> FVulkanComputeShader;\nclass FVulkanShaderFactory\n"),
        "resource_pipeline.inc": "\n".join(raw_class(text[C.PIPELINE_HEADER], signature)
                                          for signature in ("class FVulkanPipeline\n", "class FVulkanComputePipeline :")),
    }
    bodies = [
        "thread_local FRHIResource const* FRHIResource::CurrentlyDeleting = nullptr;",
        *(raw_function(original_rhi, signature) for signature in (
            "FRHIResource::FRHIResource(", "FRHIResource::~FRHIResource(",
            "void FRHIResource::MarkForDelete(", "void FRHIResource::DeleteResources(",
            "void FRHIResource::GatherResourcesToDelete(")),
        raw_function(rhi, "FVulkanDevice* FVulkanDynamicRHI::GetCarlaComputeDevice("),
        raw_function(shaders, "FVulkanDevice* CarlaComputeResourceDevice("),
        "FVulkanDevice* FVulkanShaderModule::Device = nullptr;",
        "FCriticalSection FVulkanShader::VulkanShaderModulesMapCS;",
        # The constructor's parsing work is omitted; every actual member and
        # both real base declarations/destructors remain in the C++ class.
        """
FVulkanShader::FVulkanShader(FVulkanDevice* InDevice, EShaderFrequency InFrequency,
    FVulkanShaderHeader&& Header, FSpirvContainer&& Spirv, uint64 Key,
    TArray<FUniformBufferStaticSlot>& Slots)
    : StaticSlots(Slots), ShaderKey(Key), CodeHeader(MoveTemp(Header)),
      Frequency(InFrequency), SpirvContainer(MoveTemp(Spirv)), Device(InDevice) {
  check(GCarlaRHIParents.snapshot().parents > 0 && !device_deletes);
}
FVulkanShader::FSpirvCode FVulkanShader::GetSpirvCode(const FSpirvContainer&) {
  TArray<uint32> code{0x07230203}; return FSpirvCode(MoveTemp(code));
}
bool FVulkanShader::NeedsSpirvInputAttachmentPatching(const FGfxPipelineDesc&) const { return false; }
""",
        raw_function(shaders, "static TRefCountPtr<FVulkanShaderModule> CreateShaderModule("),
        raw_function(shaders, "FVulkanShaderModule::~FVulkanShaderModule("),
        raw_function(shaders, "FVulkanDevice* FVulkanShader::CarlaResourceDevice("),
        raw_function(shaders, "TRefCountPtr<FVulkanShaderModule> FVulkanShader::CarlaGetOrCreateComputeHandle("),
        raw_function(shaders, "void FVulkanShader::CarlaExtractModules("),
        raw_function(shaders, "void FVulkanShaderFactory::CarlaReleaseComputeCache("),
        raw_function(shaders, "void FVulkanShaderFactory::OnDeleteShader("),
        raw_function(shaders, "void FVulkanShader::PurgeShaderModules("),
        raw_function(shaders, "FVulkanShader::~FVulkanShader("),
        raw_function(shaders, "FVulkanShaderFactory::~FVulkanShaderFactory("),
        "template<typename ShaderType>\n" +
        raw_function(shaders, "ShaderType* FVulkanShaderFactory::CreateShader("),
        raw_function(shaders, "FComputeShaderRHIRef FVulkanDynamicRHI::CarlaCreateComputeShader("),
        raw_function(shaders, "FComputeShaderRHIRef FVulkanDynamicRHI::RHICreateComputeShader("),
        next(line for line in shaders.splitlines() if line.startswith(
            "FComputePipelineStateRHIRef FVulkanDynamicRHI::RHICreateComputePipelineState(")),
        raw_function(pipelines, "FVulkanDevice* FVulkanPipeline::CarlaResourceDevice("),
        raw_function(pipelines, "FVulkanPipeline::FVulkanPipeline("),
        raw_function(pipelines, "FVulkanPipeline::~FVulkanPipeline("),
        raw_function(pipelines, "FVulkanComputePipeline::FVulkanComputePipeline("),
        raw_function(pipelines, "FVulkanComputePipeline::~FVulkanComputePipeline("),
        raw_function(pipelines, "void FVulkanPipelineStateCacheManager::CarlaReleaseComputeCache("),
        raw_function(pipelines, "void FVulkanPipelineStateCacheManager::RebuildCache("),
        raw_function(pipelines, "void FVulkanPipelineStateCacheManager::NotifyDeletedComputePipeline("),
        raw_function(pipelines, "FVulkanPipelineStateCacheManager* FVulkanDevice::GetCarlaComputePipelineCache("),
        raw_function(pipelines, "static carla_parent::ResourceLease<FDynamicRHI> CarlaCheckComputeManager("),
        raw_function(pipelines, "static void CarlaCheckComputeShader("),
        raw_function(pipelines, "FVulkanComputePipeline* FVulkanPipelineStateCacheManager::RHICreateComputePipelineState("),
        raw_function(pipelines, "FVulkanComputePipeline* FVulkanPipelineStateCacheManager::GetOrCreateComputePipeline("),
        raw_function(pipelines, "FComputePipelineStateRHIRef FVulkanDynamicRHI::CarlaCreateComputePipelineState("),
        raw_function(rhi, "void FVulkanDynamicRHI::CarlaDrainComputeResourcesForShutdown("),
    ]
    create = raw_function(pipelines,
                          "FVulkanComputePipeline* FVulkanPipelineStateCacheManager::CreateComputePipelineFromShader(")
    prefix = create[:create.index("\tFVulkanDescriptorSetsLayoutInfo DescriptorSetLayoutInfo;")]
    bodies.append(prefix + """
  Pipeline->Layout = &stable_layout;
  auto module = Shader->CarlaGetOrCreateComputeHandle(&stable_layout, 1, CarlaCall.parent());
  VkComputePipelineCreateInfo info{};
  info.sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO;
  info.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
  info.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
  info.stage.module = module->GetVkShaderModule();
  info.stage.pName = "compute_main";
  info.layout = &vk_layout;
  auto report = CarlaCall.invoke(Device->GetInstanceHandle(), VK_NULL_HANDLE,
                                info, nullptr, &full_wrapper);
  check(report.driver && report.driver->status == pipeline_status);
  Pipeline->Pipeline = report.driver->pipeline;
  Pipeline->SetValid(report.driver->status == VK_SUCCESS);
  return Pipeline;
}
""".replace("  auto report = CarlaCall.invoke(", "  current_call = &CarlaCall;\n  auto report = CarlaCall.invoke("))
    result["resource_bodies.inc"] = "\n".join(bodies)
    exit_text = raw_function(text[C.G.DYNAMIC], "void RHIExit()")
    begin = exit_text.index("\t\textern int32 GRHIResourceLifetimeRefCount;")
    end = exit_text.index("\t\tCarlaRetiringRHI->Shutdown();", begin)
    result["resource_entry.inc"] = (
        raw_function(text[C.G.HEADER], "FORCEINLINE FComputeShaderRHIRef RHICreateComputeShader(") + "\n" +
        "void PerformResourceProgress(carla_parent::Retirement<FDynamicRHI>& CarlaRetirement, "
        "FDynamicRHI* CarlaRetiringRHI) {\n" + exit_text[begin:end] + "\n}\n")
    policy = "\t\tSubmitState->bIncludeExtendedLifetimeResources = GRHIResourceLifetimeRefCount == 0;"
    if commands.count(policy) != 1:
        raise AssertionError("actual extended lifetime policy differs")
    deletion = commands.index("\t\tSCOPED_NAMED_EVENT(DeleteRHIResources, FColor::Magenta);")
    deletion = raw_class(commands[deletion:], "\t\twhile (true)")[:-1]
    submit = raw_function(commands, "RHI_API void FRHICommandListExecutor::Submit(")
    if not submit.split("\n", 3)[2].strip() == "check(IsInRenderingThread());":
        raise AssertionError("actual submission affinity differs")
    result["resource_flush.inc"] = (
        "static bool ActualIncludesExtendedResources() {\n"
        "struct State { bool bIncludeExtendedLifetimeResources; } state{};\n"
        "auto* SubmitState = &state;\n" + policy + "\n"
        "return SubmitState->bIncludeExtendedLifetimeResources;\n}\n"
        "void FRHICommandListExecutor::ActualSubmitDeletion(ERHISubmitFlags SubmitFlags) {\n"
        + submit.split("\n", 3)[2] + "\n"
        "TArray<FRHIResource*> ResourcesToDelete;\n"
        "const bool bIncludeExtendedLifetimeResources = ActualIncludesExtendedResources();\n"
        + deletion + "\n}\n" +
        raw_function(commands, "RHI_API void FRHICommandListImmediate::ImmediateFlush(")
    )
    return result


class ComputeResourceSourceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE:
            raise AssertionError("bounded Linux native support required")
        cls.original, cls.identities = C.read_sources()
        cls.proof = {}
        for name, expected in C.PROOF_IDENTITIES.items():
            data, _ = C.H.read_source(C.ORIGINAL / name)
            if (len(data), hashlib.sha256(data).hexdigest()) != expected:
                raise AssertionError("proof source identity differs: " + name)
            cls.proof[name] = data.decode()
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-resource-source-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.canonical = {}
        for name in ("carla_compute_worker.h", "carla_owner_admission.h",
                     "carla_parent_admission.h", "carla_ue_compute_context.h",
                     "carla_vulkan_compute_adapter.h"):
            path = ROOT / "scripts/carla" / name
            cls.canonical[path] = C.H.read_source(path)[0]
        cls.base = C.apply_base(cls.directory, cls.original)
        C.H.git(cls.directory, "apply", "--check", str(C.PATCH))
        C.H.git(cls.directory, "apply", str(C.PATCH))
        cls.treated = {name: (cls.directory / name).read_text() for name in cls.original}
        C.check(cls.base, cls.treated)
        cls.declarations = cls.directory / "declarations"
        snapshot_declarations(cls.declarations)
        for name, text in fragments(cls.treated, cls.proof).items():
            (cls.directory / name).write_text(text)
        cls.binaries = []
        for mode, flags in (("normal", []), ("noexceptions", ["-fno-exceptions", "-fno-rtti"])):
            binary = cls.directory / mode
            run = native_command([
                GXX, *BUILD_FLAGS, "-fno-elide-constructors", "-Wno-sign-compare", "-Wno-enum-compare",
                "-Wno-unused-parameter", *flags,
                "-I", str(ROOT / "scripts/carla"), "-I", str(cls.declarations),
                "-I", str(cls.directory), str(FIXTURE), "-o", str(binary),
            ], compile=True)
            if run.returncode or run.stdout or run.stderr:
                raise AssertionError("selected resource build failed:\n" + run.stdout + run.stderr)
            for path, data in cls.canonical.items():
                if C.H.read_source(path)[0] != data:
                    raise AssertionError("canonical source changed during compile: " + str(path))
            cls.binaries.append(binary)

    @classmethod
    def tearDownClass(cls):
        text, identities = C.read_sources()
        if text != cls.original or identities != cls.identities:
            raise AssertionError("resource ORIGINAL drift")
        for name, expected in C.PROOF_IDENTITIES.items():
            data, _ = C.H.read_source(C.ORIGINAL / name)
            if (len(data), hashlib.sha256(data).hexdigest()) != expected:
                raise AssertionError("proof source drift: " + name)

    def test_actual_bases_factories_destructors_external_error_and_cache_only(self):
        for binary in self.binaries:
            for case in ("external", "cache-only", "lost-wake", "error", "fallback",
                         "serialized", "standard", "replacement"):
                with self.subTest(mode=binary.name, case=case):
                    run = native_command([str(binary), case])
                    self.assertEqual(0, run.returncode, run.stderr)
                    self.assertEqual("SELECTED_COMPUTE_RESOURCE_CPU_PASS\n", run.stdout)
            for arguments in ([], ["unknown"], ["--help"], ["external", "extra"]):
                run = native_command([str(binary), *arguments])
                self.assertEqual(2, run.returncode)
                self.assertNotIn("PASS", run.stdout)

    def test_actual_foreign_getter_unsupported_entry_and_extended_hold_reject(self):
        import signal
        for binary in self.binaries:
            for case in ("foreign-getter", "unprotected", "extended", "partial-global",
                         "rebuild", "consumed-parent", "affinity", "foreign-shader"):
                with self.subTest(mode=binary.name, case=case):
                    run = native_command([str(binary), case])
                    self.assertEqual(-signal.SIGABRT, run.returncode, run.stderr)
                    self.assertNotIn("PASS", run.stdout)

    def test_enabled_profile_guard_is_still_unconditional_error(self):
        header = self.treated[C.RHI_RESOURCES]
        start = header.index("#ifndef " + C.MACRO)
        end = next(match.start() for match in re.finditer(r'^#include "([^"]+)"', header, re.M)
                   if match.start() > start and match.group(1) != "carla_parent_admission.h")
        source = self.directory / "resource_stop.cpp"
        source.write_text("#define CARLA_COMPUTE_RESOURCE_LIFETIME 1\n" + header[start:end])
        run = native_command([GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti",
                              "-I", str(ROOT / "scripts/carla"), "-c", str(source),
                              "-o", str(self.directory / "resource_stop.o")], compile=True)
        self.assertNotEqual(0, run.returncode)
        self.assertIn("CARLA compute resource lifetime is unapplied:", run.stderr)

    def test_resource_overlay_disabled_equivalence_and_compile_stop(self):
        C.check(self.base, self.treated)
        text = self.treated[C.RHI_RESOURCES]
        self.assertIn("#error CARLA compute resource lifetime is unapplied:", text)
        for file, old in (
            (C.RHI_RESOURCES, "auto CarlaWake = CarlaGetResourceWake();"),
            (C.PIPELINE_HEADER, "carla_parent::ResourceLease<FDynamicRHI> CarlaOwnerResource;"),
            (C.SHADERS, "RetShader->CarlaBindResource(MoveTemp(CarlaOwner));"),
            (C.G.DYNAMIC, "CarlaRetirement.drain_resources("),
            (C.PIPELINE, "CarlaCheckComputeShader(ComputeShader, CarlaExternal);"),
            (C.RHI_RESOURCES, "CarlaWake.notify();"),
            (C.SHADERS, "Modules.Empty();"),
        ):
            changed = dict(self.treated)
            self.assertIn(old, changed[file])
            changed[file] = changed[file].replace(old, "", 1)
            with self.assertRaises(C.H.CheckError):
                C.check(self.base, changed)
        changed = dict(self.treated)
        changed[C.G.PSC] = '#if CARLA_COMPUTE_RESOURCE_LIFETIME\n#include "Foreign.h"\n#endif\n' + changed[C.G.PSC]
        with self.assertRaisesRegex(C.H.CheckError, "first textual include"):
            C.check(self.base, changed)
