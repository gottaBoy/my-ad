"""Fixed selected lifecycle overlay; never modifies ORIGINAL or builds UE."""

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "initgpu_resource", ROOT / "scripts/carla/check_compute_resource_patch.py")
R = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(R)
H = R.H
V = R.V
D = V + "Private/VulkanDevice.cpp"
DH = V + "Private/VulkanDevice.h"
RH = V + "Public/VulkanDynamicRHI.h"
RC = V + "Private/VulkanRHI.cpp"
GH = R.G.HEADER
GC = R.G.DYNAMIC
MACRO = "CARLA_VULKAN_INIT_LIFECYCLE"
PATCH = ROOT / "scripts/carla/patches/ue-initgpu-lifecycle-default-off.patch"
PATCH_IDENTITY = (9132, "e8fe4b4f30afda70d387b015a28f9aaa4ddee93dff728d4ca9581616fc4ffe89")
PATCH_TRAILER = b"# End of selected CARLA InitGPU lifecycle proposal.\n"
IDENTITIES = {name: R.IDENTITIES[name] for name in (D, DH, RH, RC, GH, GC)}
PATCH_INPUTS = (
    (R.G.PATCH, 9388, "2673940f291f5622f31dd0809b7fa315c5cd5721c5228cb71c52acf738c7c737"),
    (H.PATCH, 10304, "34717bac9dcc0849f057c7d925321410e67c67b08daa7e5e389e856757eb1e2e"),
    (R.PATCH, 12636, "18395bd6e48a6366fea41c9b18b1858d27090df4792206856dce2ac6593b28e3"),
)
CANONICAL_INPUTS = {
    "carla_parent_admission.h": (26481, "0f82d7589003c9fe8546a5ee4d27d1aec1ec96deee644abe09bf3b2b0b2c9717"),
    "carla_compute_worker.h": (21699, "8a7dad2dc6b06675e5041a1430ff335f238c4d9c3347b5d5658728b1e9463933"),
    "carla_compute_backend_marker.cpp": (464, "ef8d2c38646120e1b368bba54632d3e32f1c15c00cd124657163049f8186349e"),
    "carla_owner_admission.h": (19128, "f4be7561c08f8a911852e7900f2bcb8f5cee8e24a70eb9f1c13cfa7b644bad72"),
    "carla_ue_compute_context.h": (7051, "86a99e40c201eb67a1a147250a63fc14b4969c14b1a8a6cdd0f12a1c9b4b0023"),
}
PIPELINE = R.PIPELINE
PIPELINE_TREATED = (149189, "a69fee5be4fbec7535cc213401d57732b00338ec9f8177931e46f3e80a42ef31")
PIPELINE_DESTRUCTION_GUARD = (
    "if (!Device->GetCarlaOwnerGate().owns_device_destruction()) { std::abort(); }")
require = H.require
CAP = "carla_parent::Construction<FDynamicRHI>"
ARGS = CAP + "& Construction, FVulkanDynamicRHI& Owner"


def guard(text):
    return f"#if {MACRO}\n{text}\n#endif\n"


def choose(new, old):
    return f"#if {MACRO}\n{new}\n#else\n{old}\n#endif"


def raw_function(text, signature):
    start = text.index(signature)
    opening = text.index("\n{", start) + 1
    depth = 0
    for match in re.finditer(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]',
                             text[opening:], re.S):
        if match.group() == "{":
            depth += 1
        elif match.group() == "}":
            depth -= 1
            if not depth:
                return text[start:opening + match.end()]
    raise H.CheckError("selected function not closed: " + signature)


STEPS = (
    "Probe", "Device", "Platform", "Formats", "DeviceMemory", "Memory", "Fence",
    "Staging", "Crash", "RenderPass", "DescriptorCache", "DescriptorPools",
    "Bindless", "Pipeline", "Immediate", "Compute", "WorkerContexts", "Validation",
    "Chunked", "PipelineLoad", "Sampler", "Texture", "RayTracing", "Post",
)
REQUIRED = (
    "Probe", "Device", "Platform", "Formats", "DeviceMemory", "Memory", "Fence",
    "Staging", "RenderPass", "DescriptorPools", "Bindless", "Pipeline",
    "Immediate", "Chunked", "PipelineLoad", "Sampler", "Texture", "Post",
)
PREREQUISITES = {
    "Device": "Probe", "Platform": "Device", "Formats": "Platform",
    "DeviceMemory": "Formats", "Memory": "DeviceMemory", "Fence": "Memory",
    "Staging": "Fence", "Crash": "Staging", "RenderPass": "Staging",
    "DescriptorCache": "RenderPass", "DescriptorPools": "RenderPass",
    "Bindless": "DescriptorPools", "Pipeline": "Bindless", "Immediate": "Pipeline",
    "Compute": "Immediate", "WorkerContexts": "Immediate", "Validation": "Immediate",
    "Chunked": "Immediate", "PipelineLoad": "Chunked", "Sampler": "PipelineLoad",
    "Texture": "Sampler", "RayTracing": "Texture", "Post": "Texture",
}
DEVICE_FIELDS = f"""
	enum class ECarlaGpuState {{ Fresh, Initializing, Ready, RollingBack, RolledBack, Failed, Destroyed }};
	enum class ECarlaGpuStep {{ None, {", ".join(STEPS)} }};
	ECarlaGpuState CarlaGpuState = ECarlaGpuState::Fresh;
	ECarlaGpuStep CarlaGpuActive = ECarlaGpuStep::None;
	uint64 CarlaGpuCompleted = 0;
	carla_parent::Key CarlaConstructionKey{{}};
	static uint64 CarlaGpuBit(ECarlaGpuStep Step) {{ return uint64(1) << uint32(Step); }}
	bool CarlaGpuHas(ECarlaGpuStep Step) const {{ return (CarlaGpuCompleted & CarlaGpuBit(Step)) != 0; }}
	bool CarlaGpuAuthorized({ARGS}) const;
	bool CarlaGpuBegin(ECarlaGpuStep Step, {ARGS});
	bool CarlaGpuComplete(ECarlaGpuStep Step, {ARGS});
	bool CarlaTryInitGPU({ARGS});
	bool CarlaCreateDevice(TArray<const ANSICHAR*>& DeviceLayers, FVulkanDeviceExtensionArray& UEExtensions, {ARGS});
	bool CarlaRollbackInitGPU({ARGS});
	bool CarlaInitGPUComplete({ARGS}) const;
"""


def device_helpers():
    cases = "\n".join(
        f"\tcase ECarlaGpuStep::{step}: Prerequisite = ECarlaGpuStep::{prior}; break;"
        for step, prior in PREREQUISITES.items())
    ready = " |\n\t\t".join(f"CarlaGpuBit(ECarlaGpuStep::{x})" for x in REQUIRED)
    return f"""
bool FVulkanDevice::CarlaGpuAuthorized({ARGS}) const
{{
	if (Construction.access() != &Owner) {{ return false; }}
	if (Owner.CarlaConstructionDevice(Construction) != this) {{ return false; }}
	const auto Key = Construction.key();
	return Key.controller == CarlaConstructionKey.controller && Key.generation == CarlaConstructionKey.generation;
}}
bool FVulkanDevice::CarlaGpuBegin(ECarlaGpuStep Step, {ARGS})
{{
	if (!CarlaGpuAuthorized(Construction, Owner)) {{ return false; }}
	ECarlaGpuStep Prerequisite = ECarlaGpuStep::None;
	switch (Step)
	{{
{cases}
	default: CarlaGpuState = ECarlaGpuState::Failed; return false;
	}}
	if (CarlaGpuState != ECarlaGpuState::Initializing || CarlaGpuActive != ECarlaGpuStep::None ||
		!CarlaGpuHas(Prerequisite) || CarlaGpuHas(Step))
	{{ CarlaGpuState = ECarlaGpuState::Failed; return false; }}
	CarlaGpuActive = Step;
	return true;
}}
bool FVulkanDevice::CarlaGpuComplete(ECarlaGpuStep Step, {ARGS})
{{
	if (!CarlaGpuAuthorized(Construction, Owner)) {{ return false; }}
	if (CarlaGpuState != ECarlaGpuState::Initializing || CarlaGpuActive != Step)
	{{ CarlaGpuState = ECarlaGpuState::Failed; return false; }}
	CarlaGpuCompleted |= CarlaGpuBit(Step);
	CarlaGpuActive = ECarlaGpuStep::None;
	return true;
}}
bool FVulkanDevice::CarlaInitGPUComplete({ARGS}) const
{{
	if (!CarlaGpuAuthorized(Construction, Owner)) {{ return false; }}
	const uint64 Required =
		{ready};
	return CarlaGpuState == ECarlaGpuState::Ready && CarlaGpuActive == ECarlaGpuStep::None &&
		(CarlaGpuCompleted & Required) == Required && Device != VK_NULL_HANDLE &&
		GfxQueue && ComputeQueue && TransferQueue && RenderPassManager && DescriptorPoolsManager &&
		BindlessDescriptorManager && PipelineStateCache && ImmediateContext && ComputeContext && DefaultSampler && DefaultTexture;
}}
bool FVulkanDevice::CarlaRollbackInitGPU({ARGS})
{{
	if (!CarlaGpuAuthorized(Construction, Owner)) {{ return false; }}
	const auto State = Construction.snapshot();
	if (!State) {{ return false; }}
	if (CarlaGpuState == ECarlaGpuState::RolledBack)
	{{ return !State->parents && !State->schedulers && !State->resources && Device == VK_NULL_HANDLE; }}
	if (State->parents || State->schedulers || State->resources ||
		CarlaGpuState != ECarlaGpuState::Initializing || CarlaGpuActive != ECarlaGpuStep::None ||
		PipelineStateCache != nullptr || CarlaGpuHas(ECarlaGpuStep::Pipeline) ||
		CarlaGpuHas(ECarlaGpuStep::Immediate))
	{{
		// Construction does not grant the existing pipeline destructor's inner
		// owner retirement authority. Opaque calls/submitted work also retain.
		CarlaGpuState = ECarlaGpuState::Failed;
		return false;
	}}
	CarlaGpuState = ECarlaGpuState::RollingBack;
	// No pipeline manager exists and no command context was entered.
	if (BindlessDescriptorManager)
	{{
		if (CarlaGpuHas(ECarlaGpuStep::Bindless)) {{ BindlessDescriptorManager->Deinit(); }}
		delete BindlessDescriptorManager; BindlessDescriptorManager = nullptr;
	}}
	delete DescriptorPoolsManager; DescriptorPoolsManager = nullptr;
	delete DescriptorSetCache; DescriptorSetCache = nullptr;
	delete RenderPassManager; RenderPassManager = nullptr;
#if VULKAN_SUPPORTS_GPU_CRASH_DUMPS
	if (CarlaGpuHas(ECarlaGpuStep::Crash))
	{{
		if (CrashMarker.Buffer != VK_NULL_HANDLE) {{ VulkanRHI::vkDestroyBuffer(Device, CrashMarker.Buffer, VULKAN_CPU_ALLOCATOR); CrashMarker.Buffer = VK_NULL_HANDLE; }}
		if (CrashMarker.Allocation) {{ CrashMarker.Allocation->Unmap(); DeviceMemoryManager.Free(CrashMarker.Allocation); CrashMarker.Allocation = nullptr; }}
	}}
#endif
	if (CarlaGpuHas(ECarlaGpuStep::Staging)) {{ StagingManager.Deinit(); }}
	DeferredDeletionQueue.Clear();
	if (CarlaGpuHas(ECarlaGpuStep::Fence)) {{ FenceManager.Deinit(); }}
	if (CarlaGpuHas(ECarlaGpuStep::Memory)) {{ MemoryManager.Deinit(); }}
	if (CarlaGpuHas(ECarlaGpuStep::DeviceMemory)) {{ DeviceMemoryManager.Deinit(); }}
	delete TransferQueue; TransferQueue = nullptr;
	delete ComputeQueue; ComputeQueue = nullptr;
	delete GfxQueue; GfxQueue = nullptr;
	PresentQueue = nullptr;
	if (Device != VK_NULL_HANDLE) {{ VulkanRHI::vkDestroyDevice(Device, VULKAN_CPU_ALLOCATOR); Device = VK_NULL_HANDLE; }}
	CarlaGpuState = ECarlaGpuState::RolledBack;
	return true;
}}
"""


def instrument_init(original):
    body = original.replace("void FVulkanDevice::InitGPU()", f"bool FVulkanDevice::CarlaTryInitGPU({ARGS})", 1)
    prefix = f"""
	if (Construction.access() != &Owner || Owner.CarlaConstructionDevice(Construction) != this) {{ return false; }}
	if (CarlaGpuState != ECarlaGpuState::Fresh || Device != VK_NULL_HANDLE) {{ return false; }}
	CarlaConstructionKey = Construction.key();
	CarlaGpuState = ECarlaGpuState::Initializing;
	CarlaGpuActive = ECarlaGpuStep::Probe;
	struct FCarlaInitScope
	{{
		FVulkanDevice& Device; {CAP}& Construction; FVulkanDynamicRHI& Owner;
		~FCarlaInitScope() {{ if (Device.CarlaGpuState == ECarlaGpuState::Initializing) {{ Device.CarlaRollbackInitGPU(Construction, Owner); }} }}
	}} CarlaScope{{*this, Construction, Owner}};
"""
    body = body.replace("\n{\n", "\n{\n" + prefix, 1)

    def wrap(old, step, pointer=None):
        nonlocal body
        require(body.count(old) == 1, "InitGPU stage anchor differs: " + old)
        before = f"\tif (!CarlaGpuBegin(ECarlaGpuStep::{step}, Construction, Owner)) {{ return false; }}\n"
        after = ""
        if pointer:
            after += f"\n\tif (!{pointer}) {{ CarlaGpuActive = ECarlaGpuStep::None; return false; }}"
        after += f"\n\tif (!CarlaGpuComplete(ECarlaGpuStep::{step}, Construction, Owner)) {{ return false; }}"
        body = body.replace(old, before + old + after)

    create = "\tCreateDevice(DeviceLayers, UEExtensions);"
    body = body.replace(create,
        "\tif (!CarlaGpuComplete(ECarlaGpuStep::Probe, Construction, Owner)) { return false; }\n" +
        "\tif (!CarlaGpuBegin(ECarlaGpuStep::Device, Construction, Owner)) { return false; }\n" +
        "\tif (!CarlaCreateDevice(DeviceLayers, UEExtensions, Construction, Owner)) { return false; }\n" +
        "\tif (!CarlaGpuComplete(ECarlaGpuStep::Device, Construction, Owner)) { return false; }")
    for old, step in (
        ("\tFVulkanPlatform::InitDevice(this);", "Platform"), ("\tSetupFormats();", "Formats"),
        ("\tDeviceMemoryManager.Init(this);", "DeviceMemory"), ("\tMemoryManager.Init();", "Memory"),
        ("\tFenceManager.Init(this);", "Fence"), ("\tStagingManager.Init(this);", "Staging"),
        ("\tFVulkanChunkedPipelineCacheManager::Init();", "Chunked"),
        ("\tPipelineStateCache->InitAndLoad(CacheFilenames);", "PipelineLoad"),
        ("\tFVulkanPlatform::PostInitGPU(*this);", "Post"),
    ):
        wrap(old, step)
    for old, step, pointer in (
        ("\tRenderPassManager = new FVulkanRenderPassManager(this);", "RenderPass", "RenderPassManager"),
        ("\t\tDescriptorSetCache = new FVulkanDescriptorSetCache(this);", "DescriptorCache", "DescriptorSetCache"),
        ("\tDescriptorPoolsManager = new FVulkanDescriptorPoolsManager();\n\tDescriptorPoolsManager->Init(this);", "DescriptorPools", "DescriptorPoolsManager"),
        ("\tBindlessDescriptorManager = new FVulkanBindlessDescriptorManager(this);\n\tBindlessDescriptorManager->Init();", "Bindless", "BindlessDescriptorManager"),
        ("\tPipelineStateCache = new FVulkanPipelineStateCacheManager(this);", "Pipeline", "PipelineStateCache"),
        ("\tImmediateContext = new FVulkanCommandListContextImmediate(GVulkanRHI, this, GfxQueue);", "Immediate", "ImmediateContext"),
        ("\t\tComputeContext = new FVulkanCommandListContextImmediate(GVulkanRHI, this, ComputeQueue);", "Compute", "ComputeContext"),
        ("\t\tDefaultSampler = ResourceCast(RHICreateSamplerState(Default).GetReference());", "Sampler", "DefaultSampler"),
        ("\t\tDefaultTexture = new FVulkanTexture(*this, Desc, nullptr);", "Texture", "DefaultTexture"),
        ("\t\tRayTracingCompactionRequestHandler = new FVulkanRayTracingCompactionRequestHandler(this);", "RayTracing", "RayTracingCompactionRequestHandler"),
    ):
        # Pointer validity precedes any subsequent Init dereference.
        if "\n" in old:
            first, second = old.split("\n", 1)
            guarded = first + f"\n\tif (!{pointer}) {{ CarlaGpuActive = ECarlaGpuStep::None; return false; }}\n" + second
            body = body.replace(old, guarded)
            wrap(guarded, step)
        else:
            wrap(old, step, pointer)
    worker = "\t\tfor (int32 Index = 0; Index < Num; Index++)"
    body = body.replace(worker,
        "\t\tif (!CarlaGpuBegin(ECarlaGpuStep::WorkerContexts, Construction, Owner)) { return false; }\n" + worker)
    body = body.replace("\t\t\tCommandContexts.Add(CmdContext);",
        "\t\t\tif (!CmdContext) { CarlaGpuActive = ECarlaGpuStep::None; return false; }\n\t\t\tCommandContexts.Add(CmdContext);")
    body = body.replace("\t\t\tCommandContexts.Add(CmdContext);\n\t\t}", "\t\t\tCommandContexts.Add(CmdContext);\n\t\t}\n"
        "\t\tif (!CarlaGpuComplete(ECarlaGpuStep::WorkerContexts, Construction, Owner)) { return false; }")
    wrap("\t\tLoadValidationCache(Device, ValidationCache);", "Validation")
    crash_start = "\t\tVkBufferCreateInfo CreateInfo;"
    body = body.replace(crash_start,
        "\t\tif (!CarlaGpuBegin(ECarlaGpuStep::Crash, Construction, Owner)) { return false; }\n" + crash_start)
    crash_end = "\t\tVERIFYVULKANRESULT(VulkanRHI::vkBindBufferMemory(Device, CrashMarker.Buffer, CrashMarker.Allocation->GetHandle(), 0));"
    body = body.replace(crash_end, crash_end +
        "\n\t\tif (!CarlaGpuComplete(ECarlaGpuStep::Crash, Construction, Owner)) { return false; }")
    return body[:-1] + "\tCarlaGpuState = ECarlaGpuState::Ready;\n\treturn CarlaInitGPUComplete(Construction, Owner);\n}"


def propose(base):
    require(set(base) == set(IDENTITIES), "lifecycle selected paths differ")
    result = dict(base)

    def replace(name, old, new):
        require(result[name].count(old) == 1, f"lifecycle seam differs: {name}: {old[:90]}")
        result[name] = result[name].replace(old, new)

    replace(GH, "#pragma once\n", "#pragma once\n\n" +
            f"#ifndef {MACRO}\n#define {MACRO} 0\n#endif\n" + guard(
                "#error CARLA InitGPU lifecycle is unapplied: bootstrap callbacks, ABI and final cohort remain unproved\n"
                "#if !CARLA_COMPUTE_RESOURCE_LIFETIME || !CARLA_RHI_PARENT_ADMISSION || !CARLA_VULKAN_COMPUTE_SERVICE || UE_BUILD_SHIPPING\n"
                "#error CARLA InitGPU lifecycle requires the reviewed resource, parent and service inputs\n#endif"))
    replace(GH, "\tvirtual void Shutdown() = 0;", "\tvirtual void Shutdown() = 0;\n" +
            guard(f"\tvirtual void CarlaInitializeConstruction({CAP}&) {{ std::abort(); }}"))
    adopt = f"""
				std::unique_ptr<FDynamicRHI> CarlaConstructionOwner(GDynamicRHI);
				auto CarlaConstruction = GCarlaRHIParents.adopt_for_construction(CarlaConstructionOwner);
				if (!CarlaConstruction) {{ std::abort(); }}
"""
    replace(GC, "\t\t\tif (GDynamicRHI)\n\t\t\t{\n", "\t\t\tif (GDynamicRHI)\n\t\t\t{\n" + guard(adopt))
    replace(GC, "\t\t\t\tGDynamicRHI->Init();", choose(
        "\t\t\t\tGDynamicRHI->CarlaInitializeConstruction(*CarlaConstruction);",
        "\t\t\t\tGDynamicRHI->Init();"))
    publish = "\t\t\t\tstd::unique_ptr<FDynamicRHI> CarlaRhiOwnership(GDynamicRHI);\n\t\t\t\tif (!GCarlaRHIParents.publish(CarlaRhiOwnership)) { std::abort(); }"
    replace(GC, publish, choose("\t\t\t\tif (!CarlaConstruction->publish()) { std::abort(); }", publish))
    replace(RH, "\tvirtual void Shutdown() final override;",
            "\tvirtual void Shutdown() final override;\n" +
            guard(f"\tvirtual void CarlaInitializeConstruction({CAP}&) final override;"))
    replace(RH, "\tFVulkanDevice* Device;", guard(
        "private:\n\tenum class ECarlaRhiInit { Fresh, Initializing, Ready, Failed };\n"
        "\tECarlaRhiInit CarlaRhiInit = ECarlaRhiInit::Fresh;\n"
        f"\tvoid CarlaInit({CAP}& Construction);\n"
        f"\tvoid CarlaInitInstance({CAP}& Construction);\n"
        f"\tFVulkanDevice* CarlaConstructionDevice({CAP}& Construction) const;\n"
        "\tfriend class FVulkanDevice;\nprotected:") + "\tFVulkanDevice* Device;")
    replace(DH, "\tVkDevice Device;", guard(DEVICE_FIELDS) + "\tVkDevice Device;")
    replace(DH, "\tFVulkanRenderPassManager* RenderPassManager;", choose(
        "\tFVulkanRenderPassManager* RenderPassManager = nullptr;",
        "\tFVulkanRenderPassManager* RenderPassManager;"))

    init = raw_function(result[RC], "void FVulkanDynamicRHI::Init()")
    init_helper = init.replace("void FVulkanDynamicRHI::Init()", f"void FVulkanDynamicRHI::CarlaInit({CAP}& Construction)", 1)
    init_helper = init_helper.replace("\tInitInstance();", "\tCarlaInitInstance(Construction);")
    instance = raw_function(result[RC], "void FVulkanDynamicRHI::InitInstance()")
    instance_helper = instance.replace("void FVulkanDynamicRHI::InitInstance()", f"void FVulkanDynamicRHI::CarlaInitInstance({CAP}& Construction)", 1)
    instance_helper = instance_helper.replace("\t\tDevice->InitGPU();",
        "\t\tif (!Device || !Device->CarlaTryInitGPU(Construction, *this)) { Construction.fail(); std::abort(); }")
    entry_check = "\n{\n\tif (Construction.access() != this || CarlaRhiInit != ECarlaRhiInit::Initializing) { std::abort(); }\n"
    init_helper = init_helper.replace("\n{\n", entry_check, 1)
    instance_helper = instance_helper.replace("\n{\n", entry_check, 1)
    initialize = f"""
FVulkanDevice* FVulkanDynamicRHI::CarlaConstructionDevice({CAP}& Construction) const
{{
	if (Construction.access() != this) {{ std::abort(); }}
	return Device;
}}
void FVulkanDynamicRHI::CarlaInitializeConstruction({CAP}& Construction)
{{
	if (Construction.access() != this) {{ std::abort(); }}
	if (CarlaRhiInit != ECarlaRhiInit::Fresh) {{ Construction.fail(); std::abort(); }}
	CarlaRhiInit = ECarlaRhiInit::Initializing;
	struct FCarlaConstructionScope
	{{
		{CAP}& Construction; ECarlaRhiInit& State;
		~FCarlaConstructionScope() {{ if (State != ECarlaRhiInit::Ready) {{ State = ECarlaRhiInit::Failed; Construction.fail(); }} }}
	}} CarlaScope{{Construction, CarlaRhiInit}};
	CarlaInit(Construction);
	if (!GIsRHIInitialized || !Device || !Device->CarlaInitGPUComplete(Construction, *this))
	{{ Construction.fail(); std::abort(); }}
	CarlaRhiInit = ECarlaRhiInit::Ready;
}}
"""
    replace(RC, init, guard(initialize + init_helper) + "\n" + choose(
        "void FVulkanDynamicRHI::Init()\n{\n\tstd::abort(); // Explicit construction authority is mandatory.\n}", init))
    replace(RC, instance, guard(instance_helper) + "\n" + choose(
        "void FVulkanDynamicRHI::InitInstance()\n{\n\tstd::abort(); // No per-object/TLS construction lookup.\n}", instance))

    create = raw_function(result[D], "void FVulkanDevice::CreateDevice(")
    create_helper = create.replace(
        "void FVulkanDevice::CreateDevice(TArray<const ANSICHAR*>& DeviceLayers, FVulkanDeviceExtensionArray& UEExtensions)",
        f"bool FVulkanDevice::CarlaCreateDevice(TArray<const ANSICHAR*>& DeviceLayers, FVulkanDeviceExtensionArray& UEExtensions, {ARGS})", 1)
    create_helper = create_helper.replace("\n{\n", "\n{\n\tif (!CarlaGpuAuthorized(Construction, Owner) || CarlaGpuActive != ECarlaGpuStep::Device) { return false; }\n", 1)
    create_helper = create_helper.replace("\tVERIFYVULKANRESULT_EXPANDED(Result);",
        "\tVERIFYVULKANRESULT_EXPANDED(Result);\n"
        "\tif (Device == VK_NULL_HANDLE) { CarlaGpuState = ECarlaGpuState::Failed; return false; }")
    for pointer in ("GfxQueue", "ComputeQueue", "TransferQueue"):
        pattern = re.compile(rf"(\t{pointer} = new FVulkanQueue\([^\n]+\);)")
        create_helper, count = pattern.subn(r"\1" + f"\n\tif (!{pointer}) {{ CarlaGpuActive = ECarlaGpuStep::None; return false; }}", create_helper)
        require(count == 1, "queue constructor differs")
    create_helper = create_helper[:-1] + "\treturn true;\n}"
    replace(D, create, guard(create_helper) + "\n" + choose(
        "void FVulkanDevice::CreateDevice(TArray<const ANSICHAR*>&, FVulkanDeviceExtensionArray&)\n{\n\tstd::abort();\n}", create))
    gpu = raw_function(result[D], "void FVulkanDevice::InitGPU()")
    replace(D, gpu, guard(device_helpers() + instrument_init(gpu)) + "\n" + choose(
        "void FVulkanDevice::InitGPU()\n{\n\tstd::abort(); // The actual InitInstance chain must supply Construction.\n}", gpu))
    replace(D, "void FVulkanDevice::Destroy()\n{",
        "void FVulkanDevice::Destroy()\n{\n" + guard(
        "\tif (CarlaGpuState != ECarlaGpuState::Ready)\n\t{\n"
        "\t\tif ((CarlaGpuState == ECarlaGpuState::Fresh || CarlaGpuState == ECarlaGpuState::RolledBack || CarlaGpuState == ECarlaGpuState::Destroyed) && Device == VK_NULL_HANDLE) { return; }\n"
        "\t\tCarlaGpuState = ECarlaGpuState::Failed;\n\t\tstd::abort(); // No partial member traversal or implicit construction retirement.\n\t}"))
    replace(D, "\tDevice = VK_NULL_HANDLE;\n#if CARLA_VULKAN_OWNER_ADAPTER",
        "\tDevice = VK_NULL_HANDLE;\n" + guard("\tCarlaGpuState = ECarlaGpuState::Destroyed;") +
        "#if CARLA_VULKAN_OWNER_ADAPTER")
    return result


def check(base, treated):
    expected = propose(base)
    require(set(treated) == set(base), "lifecycle treated file set differs")
    for name in base:
        require(R.G.tokens(H.adapter_branch(treated[name], False, MACRO)) == R.G.tokens(base[name]),
                "lifecycle disabled branch differs: " + name)
        require(R.G.tokens(treated[name]) == R.G.tokens(expected[name]), "lifecycle hook differs: " + name)
    require("#error CARLA InitGPU lifecycle is unapplied:" in treated[GH], "lifecycle compile stop missing")
    for name, primary in ((D, "VulkanRHIPrivate.h"), (RC, "VulkanRHIPrivate.h"), (GC, "DynamicRHI.h")):
        R.G.check_first_include(treated[name], primary)


def read_sources():
    source, identities = {}, {}
    for name, expected in IDENTITIES.items():
        data, identity = H.read_source(H.ORIGINAL / name)
        require((len(data), hashlib.sha256(data).hexdigest()) == expected, "lifecycle original differs: " + name)
        source[name] = data.decode()
        identities[name] = identity
    return source, identities


def read_canonical():
    result = {}
    for name, expected in CANONICAL_INPUTS.items():
        data, _ = H.read_source(ROOT / "scripts/carla" / name)
        require((len(data), hashlib.sha256(data).hexdigest()) == expected,
                "lifecycle canonical dependency differs: " + name)
        result[name] = data
    return result


def read_pipeline_source():
    data, identity = H.read_source(H.ORIGINAL / PIPELINE)
    require((len(data), hashlib.sha256(data).hexdigest()) == H.IDENTITIES[PIPELINE],
            "pipeline destructor source differs")
    return data, identity


def pipeline_destructor_guard(destructor):
    require(destructor.count(PIPELINE_DESTRUCTION_GUARD) == 1,
            "pipeline destructor guard differs")
    opening = destructor.index("\n{") + 2
    start = destructor.index(PIPELINE_DESTRUCTION_GUARD)
    guard_tokens = R.G.tokens(PIPELINE_DESTRUCTION_GUARD)
    require(not R.G.tokens(destructor[opening:start]) and
            R.G.tokens(destructor[opening:])[:len(guard_tokens)] == guard_tokens and
            start < destructor.index("DestroyCache();"),
            "pipeline destructor guard is not first")
    return destructor[start:start + len(PIPELINE_DESTRUCTION_GUARD)] + "\n"


def pipeline_destruction_proof(directory, original):
    require((len(original), hashlib.sha256(original).hexdigest()) == H.IDENTITIES[PIPELINE],
            "pipeline destructor source differs")
    path = directory / PIPELINE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(original)
    for index, (patch, size, digest) in enumerate(PATCH_INPUTS[1:]):
        data, _ = H.read_source(patch)
        require((len(data), hashlib.sha256(data).hexdigest()) == (size, digest),
                "pipeline destructor patch differs")
        snapshot = directory / f"pipeline-proof-{index}.patch"
        snapshot.write_bytes(data)
        H.git(directory, "apply", "--check", "--include=" + PIPELINE, str(snapshot))
        H.git(directory, "apply", "--include=" + PIPELINE, str(snapshot))
    treated = path.read_bytes()
    require((len(treated), hashlib.sha256(treated).hexdigest()) == PIPELINE_TREATED,
            "pipeline destructor treated source differs")
    enabled = treated.decode()
    for macro in (R.MACRO, H.WORKER_MACRO, H.MACRO, R.G.MACRO):
        enabled = H.adapter_branch(enabled, True, macro)
    signature = "FVulkanPipelineStateCacheManager::~FVulkanPipelineStateCacheManager("
    destructor = raw_function(enabled, signature)
    guard = pipeline_destructor_guard(destructor)
    return {"path": PIPELINE,
            "original": {"bytes": len(original), "sha256": H.IDENTITIES[PIPELINE][1]},
            "original_destructor_line": original.decode().split(signature, 1)[0].count("\n") + 1,
            "treated": {"bytes": len(treated), "sha256": PIPELINE_TREATED[1]},
            "destructor": destructor, "guard": guard,
            "guard_sha256": hashlib.sha256(guard.encode()).hexdigest(),
            "canonical_owner_sha256": CANONICAL_INPUTS["carla_owner_admission.h"][1]}


def apply_base(directory, source):
    for name, text in source.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    includes = ["--include=" + name for name in IDENTITIES]
    for patch, size, digest in PATCH_INPUTS:
        data, _ = H.read_source(patch)
        require((len(data), hashlib.sha256(data).hexdigest()) == (size, digest), "input patch differs")
        H.git(directory, "apply", "--check", *includes, str(patch))
        H.git(directory, "apply", *includes, str(patch))
    return {name: (directory / name).read_text() for name in source}


def validate_patch(data):
    require(len(data) <= 64 * 1024, "lifecycle artifact exceeds fixed bound")
    require(data.endswith(b"\n\n" + PATCH_TRAILER) and data.count(PATCH_TRAILER) == 1,
            "lifecycle artifact separator/trailer differs")
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError as error:
        raise H.CheckError("lifecycle artifact is not ASCII") from error
    headers = re.findall(r"^diff --git a/(\S+) b/(\S+)$", text, re.M)
    require(len(headers) == len(IDENTITIES) and
            {left for left, right in headers if left == right} == set(IDENTITIES),
            "lifecycle artifact targets differ")
    require(text.count("diff --git ") == len(IDENTITIES) and
            text.count("GIT binary patch\n") == len(IDENTITIES),
            "lifecycle artifact section differs")
    deltas = re.findall(r"^delta ([0-9]+)$", text, re.M)
    require(len(deltas) == 2 * len(IDENTITIES) and
            all(0 < int(size) <= 128 * 1024 for size in deltas) and
            "literal " not in text and
            not re.search(r"^(?:---|\+\+\+|@@|new file|deleted file|rename|copy) ", text, re.M),
            "lifecycle artifact must contain bounded binary deltas only")


def apply_lifecycle(directory):
    data, _ = H.read_source(PATCH)
    validate_patch(data)
    identity = (len(data), hashlib.sha256(data).hexdigest())
    require(identity == PATCH_IDENTITY, "lifecycle artifact identity differs")
    snapshot = directory / "lifecycle-overlay.patch"
    snapshot.write_bytes(data)
    H.git(directory, "apply", "--check", str(snapshot))
    H.git(directory, "apply", str(snapshot))
    return {"bytes": identity[0], "sha256": identity[1]}


def verify():
    source, identities = read_sources()
    canonical = read_canonical()
    pipeline_original, pipeline_identity = read_pipeline_source()
    with tempfile.TemporaryDirectory(prefix="carla-initgpu-selected-") as folder:
        directory = Path(folder)
        base = apply_base(directory, source)
        artifact = apply_lifecycle(directory)
        pipeline_proof = pipeline_destruction_proof(directory, pipeline_original)
        treated = {name: (directory / name).read_text() for name in source}
        check(base, treated)
        output = {name: {"bytes": len(text.encode()), "sha256": hashlib.sha256(text.encode()).hexdigest()}
                  for name, text in treated.items()}
    after, observed = read_sources()
    require(source == after and identities == observed, "lifecycle ORIGINAL drift")
    require(canonical == read_canonical(), "lifecycle canonical drift")
    require(read_pipeline_source() == (pipeline_original, pipeline_identity),
            "pipeline destructor ORIGINAL drift")
    return {"status": "INITGPU_LIFECYCLE_PATCH_CHECK_PASS", "selected_paths": list(IDENTITIES),
            "pipeline_destructor_proof": pipeline_proof,
            "canonical": {name: {"bytes": identity[0], "sha256": identity[1]}
                          for name, identity in CANONICAL_INPUTS.items()},
            "artifact": artifact, "treated": output, "proposal": "UNAPPLIED", "ue_build": "UNBUILT",
            "bootstrap_factory_supported": False, "bridge": "NOT_IMPLEMENTED",
            "profile_enabled": False, "engine_runtime_tested": False,
            "gpu_runtime_tested": False, "carla_runtime_accepted": False}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
