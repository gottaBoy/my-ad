"""Pinned selected compute-resource proposal; no UE translation unit/build."""

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/carla" / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


H = load("resource_h_helpers", "check_owner_adapter_patch.py")
G = load("resource_g_helpers", "check_parent_admission_patch.py")
ORIGINAL = H.ORIGINAL
PATCH = ROOT / "scripts/carla/patches/ue-compute-resource-lifetime-default-off.patch"
BASE_PATCHES = (G.PATCH, H.PATCH)
MACRO = "CARLA_COMPUTE_RESOURCE_LIFETIME"
V = H.PREFIX
R = G.PREFIX
PIPELINE = V + "Private/VulkanPipeline.cpp"
PIPELINE_HEADER = V + "Private/VulkanPipeline.h"
SHADERS = V + "Private/VulkanShaders.cpp"
RESOURCES = V + "Private/VulkanResources.h"
RHI_RESOURCES = R + "Public/RHIResources.h"
IDENTITIES = {
    **H.IDENTITIES, **G.IDENTITIES,
    RESOURCES: (41105, "0656ea5a4a74717bd1f20996e540cc04aad56ab443d3ea3e193dbf88823c65d9"),
    SHADERS: (31490, "0f6b4c9e84775266a6a88768ee88936b37c13b674892465a308ec4d944a3fd01"),
    RHI_RESOURCES: (178441, "93f58630e86d71662ff7b55e7dde2785c83396a6e951a4a329d8695e62cfaf1a"),
}
PROOF_IDENTITIES = {
    R + "Private/RHIResources.cpp": (18036, "24f6705e6a75da141b35da12217d6753fd7da7e08a74959ec6fdc07e15e70079"),
    R + "Private/RHICommandList.cpp": (79966, "8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99"),
    "Engine/Source/Runtime/Core/Public/Templates/RefCounting.h": (
        11503, "7eb5eec09e0504c92374087e65ae116e0427f6b60310fab392ffb8cfd72c7cd0"),
}
require = H.require


def guard(text):
    return f"#if {MACRO}\n{text}\n#endif\n"


def choose(new, old):
    return f"#if {MACRO}\n{new}\n#else\n{old}\n#endif"


def propose(base):
    result = dict(base)

    def replace(name, old, new, count=1):
        require(result[name].count(old) == count, f"resource seam differs: {name}: {old[:80]}")
        result[name] = result[name].replace(old, new)

    # A live ref copies only a stable wake BEFORE decrement. No this/member/
    # virtual access follows MarkForDelete; deletion can run concurrently.
    replace(RHI_RESOURCES, "#pragma once", "#pragma once\n\n"
            f"#ifndef {MACRO}\n#define {MACRO} 0\n#endif\n" + guard(
                "#error CARLA compute resource lifetime is unapplied: target ABI, callbacks and final cohort remain unproved\n"
                "#if !CARLA_RHI_PARENT_ADMISSION || !CARLA_VULKAN_COMPUTE_SERVICE || UE_BUILD_SHIPPING\n"
                "#error CARLA resource profile requires parent, compute service and nonshipping inputs\n#endif\n"
                '#include "carla_parent_admission.h"\nclass FDynamicRHI;'))
    replace(RHI_RESOURCES, "class FRHIResource\n{\npublic:",
            "class FRHIResource\n{\n" + guard(
                "\t// First member survives the entire shader/base destructor tail.\n"
                "\tcarla_parent::ResourceLease<FDynamicRHI> CarlaResource;\n"
                "public:\n"
                "\tvirtual carla_parent::ResourceWake<FDynamicRHI> CarlaGetResourceWake() const { return CarlaResource.wake(); }\n"
                "\tvoid CarlaBindResource(carla_parent::ResourceLease<FDynamicRHI>&& Lease)\n"
                "\t{\n\t\tif (CarlaResource || !Lease) { std::abort(); }\n"
                "\t\tCarlaResource = MoveTemp(Lease);\n\t}\n"
                "\tconst carla_parent::ResourceLease<FDynamicRHI>& CarlaResourceAuthority() const { return CarlaResource; }") +
            "public:")
    replace(RHI_RESOURCES, "\t\tint32 NewValue = AtomicFlags.Release(std::memory_order_release);",
            guard("\t\tauto CarlaWake = CarlaGetResourceWake();") +
            "\t\tint32 NewValue = AtomicFlags.Release(std::memory_order_release);")
    replace(RHI_RESOURCES, "\t\t\tMarkForDelete();",
            "\t\t\tMarkForDelete();\n" + guard("\t\t\tCarlaWake.notify();"))

    # Explicit virtual calls carry G's accepted parent through the real boundary.
    dynamic = R + "Public/DynamicRHI.h"
    replace(dynamic, "\tvirtual void Shutdown() = 0;",
            "\tvirtual void Shutdown() = 0;\n" + guard(
                "\tvirtual FComputePipelineStateRHIRef CarlaCreateComputePipelineState(FRHIComputeShader*, carla_parent::Permit<FDynamicRHI>&) { std::abort(); }\n"
                "\tvirtual FComputeShaderRHIRef CarlaCreateComputeShader(TArrayView<const uint8>, const FSHAHash&, carla_parent::Permit<FDynamicRHI>&) { std::abort(); }\n"
                "\tvirtual void CarlaDrainComputeResourcesForShutdown(carla_parent::Retirement<FDynamicRHI>&) { std::abort(); }"))
    line = "\tFComputePipelineStateRHIRef Result = PublishedRHI->RHICreateComputePipelineState(ComputeShader);"
    replace(dynamic, line, choose(line.replace(
        "RHICreateComputePipelineState(ComputeShader)", "CarlaCreateComputePipelineState(ComputeShader, Parent)"), line))
    shader_wrapper = (
        "\tLLM_SCOPE(ELLMTag::Shaders);\n\treturn GDynamicRHI->RHICreateComputeShader(Code, Hash);")
    replace(dynamic, shader_wrapper, choose(
        "\tauto Parent = GCarlaRHIParents.enroll();\n\tif (!Parent) { std::abort(); }\n"
        "\tFDynamicRHI* Protected = Parent.access();\n"
        "\tif (Protected != GDynamicRHI) { std::abort(); }\n"
        "\tFComputeShaderRHIRef Result = Protected->CarlaCreateComputeShader(Code, Hash, Parent);\n"
        "\tParent.result_ready();\n\tParent.consume();\n\tParent.scheduling_complete();\n\treturn Result;",
        shader_wrapper))
    dynamic_cpp = R + "Private/DynamicRHI.cpp"
    replace(dynamic_cpp, "\t\tCarlaRetiringRHI->Shutdown();",
            guard(
                "\t\textern int32 GRHIResourceLifetimeRefCount;\n"
                "\t\tif (!IsInGameThread() || !IsInRenderingThread() || GRHIResourceLifetimeRefCount != 0)\n"
                "\t\t{\n\t\t\tCarlaRetirement.cleanup_complete(false);\n\t\t\tstd::abort();\n\t\t}\n"
                "\t\tCarlaRetiringRHI->CarlaDrainComputeResourcesForShutdown(CarlaRetirement);\n"
                "\t\tif (!CarlaRetirement.drain_resources([]()\n\t\t{\n"
                "\t\t\t// Extended lifetime holds have no resource-release wake: reject, never poll.\n"
                "\t\t\tif (!IsInGameThread() || !IsInRenderingThread() || GRHIResourceLifetimeRefCount != 0) { return false; }\n"
                "\t\t\tFRHICommandListExecutor::GetImmediateCommandList().ImmediateFlush(EImmediateFlushType::FlushRHIThreadFlushResources);\n"
                "\t\t\treturn GRHIResourceLifetimeRefCount == 0;\n"
                "\t\t})) { std::abort(); }") + "\t\tCarlaRetiringRHI->Shutdown();")
    public = V + "Public/VulkanDynamicRHI.h"
    replace(public, "\tvirtual void Shutdown() final override;",
            "\tvirtual void Shutdown() final override;\n" + guard(
                "\tvirtual FComputePipelineStateRHIRef CarlaCreateComputePipelineState(FRHIComputeShader*, carla_parent::Permit<FDynamicRHI>&) final override;\n"
                "\tvirtual FComputeShaderRHIRef CarlaCreateComputeShader(TArrayView<const uint8>, const FSHAHash&, carla_parent::Permit<FDynamicRHI>&) final override;\n"
                "\tvirtual void CarlaDrainComputeResourcesForShutdown(carla_parent::Retirement<FDynamicRHI>&) final override;\n"
                "\tFVulkanDevice* GetCarlaComputeDevice(const carla_parent::ResourceLease<FDynamicRHI>& Lease) const;"))
    rhi = V + "Private/VulkanRHI.cpp"
    replace(rhi, "void FVulkanDynamicRHI::Shutdown()\n{",
            guard(
                "FVulkanDevice* FVulkanDynamicRHI::GetCarlaComputeDevice(const carla_parent::ResourceLease<FDynamicRHI>& Lease) const\n"
                "{\n\tif (Lease.access() != this) { std::abort(); }\n\treturn Device;\n}\n"
                "void FVulkanDynamicRHI::CarlaDrainComputeResourcesForShutdown(carla_parent::Retirement<FDynamicRHI>& Retirement)\n"
                "{\n\tif (Retirement.owner() != this) { std::abort(); }\n"
                "\tif (!CarlaComputeContext->shutdown()) { std::abort(); }\n"
                "\tif (!Device || !GIsRHIInitialized) { Retirement.cleanup_complete(false); std::abort(); }\n"
                "\tDevice->PipelineStateCache->CarlaReleaseComputeCache();\n"
                "\tDevice->GetShaderFactory().CarlaReleaseComputeCache();\n}\n") +
            "void FVulkanDynamicRHI::Shutdown()\n{\n" + guard(
                "\tif (!GCarlaRHIParents.cleanup_ready(this)) { std::abort(); }"))

    # Pipeline base is first, and therefore dies LAST. Its first lease member
    # survives notify, the FRHI shader member release, and native enqueue.
    replace(PIPELINE_HEADER, "\tFVulkanDevice* Device;\n\tVkPipeline Pipeline;",
            guard("\tcarla_parent::ResourceLease<FDynamicRHI> CarlaOwnerResource;\n"
                  "\tFVulkanDevice* CarlaResourceDevice() const;") +
            "\tFVulkanDevice* Device;\n\tVkPipeline Pipeline;")
    header = result[PIPELINE_HEADER]
    start = header.index("class FVulkanPipeline\n")
    end = header.index("\nclass FVulkanRHIGraphicsPipelineState :", start)
    region = header[start:end]
    require(region.count("\t\treturn *Layout;") == 2, "compute layout getter count differs")
    region = region.replace("\t\treturn *Layout;",
                            guard("\t\tCarlaResourceDevice();") + "\t\treturn *Layout;")
    result[PIPELINE_HEADER] = header[:start] + region + header[end:]
    replace(PIPELINE_HEADER, "\t\treturn Pipeline;",
            guard("\t\tCarlaResourceDevice();") + "\t\treturn Pipeline;")
    replace(PIPELINE_HEADER, "\t\tVulkanRHI::vkCmdBindPipeline(CmdBuffer, VK_PIPELINE_BIND_POINT_COMPUTE, Pipeline);",
            guard("\t\tCarlaResourceDevice();") +
            "\t\tVulkanRHI::vkCmdBindPipeline(CmdBuffer, VK_PIPELINE_BIND_POINT_COMPUTE, Pipeline);")
    replace(PIPELINE_HEADER, "\tFVulkanPipeline(FVulkanDevice* InDevice);",
            choose("\tFVulkanPipeline(FVulkanDevice* InDevice, carla_parent::ResourceLease<FDynamicRHI>&& Lease);",
                   "\tFVulkanPipeline(FVulkanDevice* InDevice);"))
    replace(PIPELINE_HEADER,
            "\tFVulkanComputePipeline(FVulkanDevice* InDevice, FVulkanComputeShader* InShader);",
            choose("\tFVulkanComputePipeline(FVulkanDevice* InDevice, FVulkanComputeShader* InShader, carla_parent::ResourceLease<FDynamicRHI>&& Lease);\n"
                   "\tvirtual carla_parent::ResourceWake<FDynamicRHI> CarlaGetResourceWake() const final override { return CarlaOwnerResource.wake(); }",
                   "\tFVulkanComputePipeline(FVulkanDevice* InDevice, FVulkanComputeShader* InShader);"))
    replace(PIPELINE_HEADER, "\tTMap<uint64, FVulkanComputePipeline*> ComputePipelineEntries;",
            choose("\tTMap<uint64, TRefCountPtr<FVulkanComputePipeline>> ComputePipelineEntries;",
                   "\tTMap<uint64, FVulkanComputePipeline*> ComputePipelineEntries;"))
    replace(PIPELINE_HEADER, "\tvoid NotifyDeletedComputePipeline(FVulkanComputePipeline* Pipeline);",
            "\tvoid NotifyDeletedComputePipeline(FVulkanComputePipeline* Pipeline);\n" +
            guard("\tvoid CarlaReleaseComputeCache();"))
    replace(PIPELINE, "FVulkanPipeline::FVulkanPipeline(FVulkanDevice* InDevice)\n\t: Device(InDevice)",
            choose(
                "FVulkanPipeline::FVulkanPipeline(FVulkanDevice* InDevice, carla_parent::ResourceLease<FDynamicRHI>&& Lease)\n"
                "\t: CarlaOwnerResource(MoveTemp(Lease)), Device(InDevice)",
                "FVulkanPipeline::FVulkanPipeline(FVulkanDevice* InDevice)\n\t: Device(InDevice)"))
    replace(PIPELINE, "\t, Layout(nullptr)\n{",
            "\t, Layout(nullptr)\n{\n" + guard(
                "\tif (CarlaComputeResourceDevice(CarlaOwnerResource) != Device) { std::abort(); }"))
    replace(PIPELINE,
            "FVulkanComputePipeline::FVulkanComputePipeline(FVulkanDevice* InDevice, FVulkanComputeShader* InShader)\n\t: FVulkanPipeline(InDevice)",
            choose(
                "FVulkanComputePipeline::FVulkanComputePipeline(FVulkanDevice* InDevice, FVulkanComputeShader* InShader, carla_parent::ResourceLease<FDynamicRHI>&& Lease)\n"
                "\t: FVulkanPipeline(InDevice, MoveTemp(Lease))",
                "FVulkanComputePipeline::FVulkanComputePipeline(FVulkanDevice* InDevice, FVulkanComputeShader* InShader)\n\t: FVulkanPipeline(InDevice)"))
    replace(PIPELINE, "\tDevice->NotifyDeletedComputePipeline(this);",
            choose("\tCarlaResourceDevice()->NotifyDeletedComputePipeline(this);",
                   "\tDevice->NotifyDeletedComputePipeline(this);"))
    native_enqueue = "\t\tDevice->GetDeferredDeletionQueue().EnqueueResource(VulkanRHI::FDeferredDeletionQueue2::EType::Pipeline, Pipeline);"
    replace(PIPELINE, native_enqueue,
            choose(native_enqueue.replace("Device->", "CarlaResourceDevice()->"), native_enqueue))
    helpers = """
FVulkanDevice* FVulkanPipeline::CarlaResourceDevice() const
{
	FVulkanDevice* Protected = CarlaComputeResourceDevice(CarlaOwnerResource);
	if (Protected != Device) { std::abort(); }
	return Protected;
}
void FVulkanPipelineStateCacheManager::CarlaReleaseComputeCache()
{
	TMap<uint64, TRefCountPtr<FVulkanComputePipeline>> Owned;
	{
		FRWScopeLock Lock(ComputePipelineLock, SLT_Write);
		Swap(Owned, ComputePipelineEntries);
	}
	Owned.Empty(); // Release outside the map lock; final Release can wake shutdown.
}
static carla_parent::ResourceLease<FDynamicRHI> CarlaCheckComputeManager(
	carla_ue::ComputeContext::Call& Call, const FVulkanPipelineStateCacheManager* Expected)
{
	auto Lease = Call.borrow_resource();
	FVulkanDevice* Device = CarlaComputeResourceDevice(Lease);
	if (Device->GetCarlaComputePipelineCache(Lease) != Expected) { std::abort(); }
	return Lease;
}
static void CarlaCheckComputeShader(FRHIComputeShader* Shader,
	const carla_parent::ResourceLease<FDynamicRHI>& Lease)
{
	// The caller retains the input RHI ref; verify its owner before Vulkan fields.
	if (!Shader || !Lease || Shader->CarlaResourceAuthority().access(Lease.key()) != Lease.access()) { std::abort(); }
}
"""
    replace(PIPELINE, "FVulkanPipeline::~FVulkanPipeline()", guard(helpers) + "FVulkanPipeline::~FVulkanPipeline()")
    device_header = V + "Private/VulkanDevice.h"
    replace(device_header, "\tvoid NotifyDeletedComputePipeline(class FVulkanComputePipeline* Pipeline);",
            "\tvoid NotifyDeletedComputePipeline(class FVulkanComputePipeline* Pipeline);\n" +
            guard("\tFVulkanPipelineStateCacheManager* GetCarlaComputePipelineCache(const carla_parent::ResourceLease<FDynamicRHI>& Lease);"))
    replace(PIPELINE, "static carla_parent::ResourceLease<FDynamicRHI> CarlaCheckComputeManager(",
            "FVulkanPipelineStateCacheManager* FVulkanDevice::GetCarlaComputePipelineCache(const carla_parent::ResourceLease<FDynamicRHI>& Lease)\n"
            "{\n\tif (CarlaComputeResourceDevice(Lease) != this) { std::abort(); }\n\treturn PipelineStateCache;\n}\n"
            "static carla_parent::ResourceLease<FDynamicRHI> CarlaCheckComputeManager(")
    for name, shader in (
        ("RHICreateComputePipelineState(FRHIComputeShader* ComputeShaderRHI", "ComputeShaderRHI"),
        ("GetOrCreateComputePipeline(FVulkanComputeShader* ComputeShader", "ComputeShader"),
        ("CreateComputePipelineFromShader(FVulkanComputeShader* Shader", "Shader"),
    ):
        signature = "FVulkanPipelineStateCacheManager::" + name + ", carla_ue::ComputeContext::Call& CarlaCall)"
        start = result[PIPELINE].index(signature)
        opening = result[PIPELINE].index("\n{", start)
        result[PIPELINE] = result[PIPELINE][:opening + 2] + "\n" + guard(
            "\tauto CarlaAccess = CarlaCheckComputeManager(CarlaCall, this);\n"
            f"\tCarlaCheckComputeShader({shader}, CarlaAccess);") + result[PIPELINE][opening + 2:]
    forward = "\treturn Device->GetPipelineStateCache()->GetOrCreateComputePipeline(ComputeShader, CarlaCall);"
    replace(PIPELINE, forward, choose("\treturn GetOrCreateComputePipeline(ComputeShader, CarlaCall);", forward))
    # The legacy one-argument virtual is explicitly unsupported on this path.
    outer = "FComputePipelineStateRHIRef FVulkanDynamicRHI::RHICreateComputePipelineState(FRHIComputeShader* ComputeShader)"
    replace(PIPELINE, outer, choose(
        "FComputePipelineStateRHIRef FVulkanDynamicRHI::CarlaCreateComputePipelineState(FRHIComputeShader* ComputeShader, carla_parent::Permit<FDynamicRHI>& CarlaParent)",
        outer))
    replace(PIPELINE, "\tcarla_ue::ComputeContext::Call CarlaCall(*CarlaComputeContext, CarlaToken);",
            choose("\tcarla_ue::ComputeContext::Call CarlaCall(*CarlaComputeContext, CarlaToken, CarlaParent);",
                   "\tcarla_ue::ComputeContext::Call CarlaCall(*CarlaComputeContext, CarlaToken);"))
    token = "\tauto CarlaToken = CarlaOwnerGate.enter(CarlaOwnerGate.key(), CarlaComputeProducer);"
    # Only the service branch; the owner-only alternate also has this token.
    start = result[PIPELINE].index(outer.split(" FVulkanDynamicRHI")[0] + " FVulkanDynamicRHI::CarlaCreate")
    position = result[PIPELINE].index(token, start)
    result[PIPELINE] = result[PIPELINE][:position] + guard(
        "\tif (carla_compute::detail::in_backend()) { std::abort(); }\n"
        "\tauto CarlaExternal = CarlaParent.borrow_resource();\n"
        "\tif (CarlaExternal.access() != this) { std::abort(); }\n"
        "\tCarlaCheckComputeShader(ComputeShader, CarlaExternal);\n"
        "\tFVulkanDevice* CarlaProtectedDevice = GetCarlaComputeDevice(CarlaExternal);\n"
        "\tif (!CarlaProtectedDevice) { std::abort(); }") + result[PIPELINE][position:]
    replace(PIPELINE, "\t\tDevice->PipelineStateCache->RHICreateComputePipelineState(ComputeShader, CarlaCall);",
            choose("\t\tCarlaProtectedDevice->GetCarlaComputePipelineCache(CarlaExternal)->RHICreateComputePipelineState(ComputeShader, CarlaCall);",
                   "\t\tDevice->PipelineStateCache->RHICreateComputePipelineState(ComputeShader, CarlaCall);"))
    replace(PIPELINE, "\tFVulkanComputePipeline* Pipeline = new FVulkanComputePipeline(Device, Shader);",
            choose("\tFVulkanComputePipeline* Pipeline = new FVulkanComputePipeline(Device, Shader, CarlaCall.borrow_resource());",
                   "\tFVulkanComputePipeline* Pipeline = new FVulkanComputePipeline(Device, Shader);"))
    replace(PIPELINE,
            "\tTRefCountPtr<FVulkanShaderModule> ShaderModule = Shader->GetOrCreateHandle(Layout, Layout->GetDescriptorSetLayoutHash());",
            choose(
                "\tTRefCountPtr<FVulkanShaderModule> ShaderModule = Shader->CarlaGetOrCreateComputeHandle(Layout, Layout->GetDescriptorSetLayoutHash(), CarlaCall.parent());",
                "\tTRefCountPtr<FVulkanShaderModule> ShaderModule = Shader->GetOrCreateHandle(Layout, Layout->GetDescriptorSetLayoutHash());"))
    # Owning entries keep return pointers alive until the accepted parent drain.
    # Choose whole declarations, including the serialized if-initializer.
    for old in (
        "\t\tif (FVulkanComputePipeline** ComputePipelinePtr = ComputePipelineEntries.Find(Key))",
        "\t\tFVulkanComputePipeline** ComputePipelinePtr = ComputePipelineEntries.Find(Key);",
    ):
        replace(PIPELINE, old, choose(old.replace("FVulkanComputePipeline**", "TRefCountPtr<FVulkanComputePipeline>*"), old))
    replace(PIPELINE, "\t\tComputePipelineEntries.Remove(Key);",
            choose(
                "\t\tauto* Current = ComputePipelineEntries.Find(Key);\n"
                "\t\tif (Current && Current->GetReference() == Pipeline) { ComputePipelineEntries.Remove(Key); }",
                "\t\tComputePipelineEntries.Remove(Key);"))
    replace(PIPELINE, "void FVulkanPipelineStateCacheManager::RebuildCache()\n{",
            "void FVulkanPipelineStateCacheManager::RebuildCache()\n{\n" + guard(
                "\t// Runtime rebuild has no accepted-parent/cache ownership handoff.\n"
                "\tstd::abort();"))

    # Selected shader creation itself is protected, before the factory/Device.
    replace(SHADERS, "FVertexShaderRHIRef FVulkanDynamicRHI::RHICreateVertexShader",
            guard(
                "FComputePipelineStateRHIRef FVulkanDynamicRHI::RHICreateComputePipelineState(FRHIComputeShader*) { std::abort(); }\n"
                "FVulkanDevice* CarlaComputeResourceDevice(const carla_parent::ResourceLease<FDynamicRHI>& Lease)\n"
                "{\n\tFDynamicRHI* Owner = Lease.access();\n"
                "\tif (!Owner || Owner->GetInterfaceType() != ERHIInterfaceType::Vulkan) { std::abort(); }\n"
                "\treturn static_cast<FVulkanDynamicRHI*>(Owner)->GetCarlaComputeDevice(Lease);\n}\n"
                "FComputeShaderRHIRef FVulkanDynamicRHI::CarlaCreateComputeShader(TArrayView<const uint8> Code, const FSHAHash&, carla_parent::Permit<FDynamicRHI>& Parent)\n"
                "{\n\tif (carla_compute::detail::in_backend()) { std::abort(); }\n"
                "\tauto Lease = Parent.borrow_resource();\n"
                "\tif (Lease.access() != this) { std::abort(); }\n"
                "\tFVulkanDevice* Protected = GetCarlaComputeDevice(Lease);\n"
                "\tif (!Protected) { std::abort(); }\n"
                "\treturn Protected->GetShaderFactory().CreateShader<FVulkanComputeShader>(Code, Protected, MoveTemp(Lease));\n}\n") +
            "FVertexShaderRHIRef FVulkanDynamicRHI::RHICreateVertexShader")
    # The original shader virtual must not bypass parent authority.
    old_shader = "\treturn Device->GetShaderFactory().CreateShader<FVulkanComputeShader>(Code, Device);"
    replace(SHADERS, old_shader, choose("\tstd::abort();", old_shader))
    return shader_proposal(result, replace)


def shader_proposal(result, replace):
    """Actual factory/module instance ownership; raw indices are never Released."""
    replace(RESOURCES, "#pragma once", "#pragma once\n" + guard(
        '#include "carla_parent_admission.h"\nclass FDynamicRHI;'))
    replace(RESOURCES, "class FVulkanShaderModule : public FThreadSafeRefCountedObject",
            guard(
                "FVulkanDevice* CarlaComputeResourceDevice(const carla_parent::ResourceLease<FDynamicRHI>& Lease);") +
            choose(
                "class FVulkanShaderModule : private carla_parent::ResourceLease<FDynamicRHI>, public FThreadSafeRefCountedObject",
                "class FVulkanShaderModule : public FThreadSafeRefCountedObject"))
    replace(RESOURCES, "\tstatic FVulkanDevice* Device;\n\tVkShaderModule ActualShaderModule;",
            guard("\tusing FCarlaOwnerLease = carla_parent::ResourceLease<FDynamicRHI>;\n"
                  "\tconst FCarlaOwnerLease& CarlaOwner() const { return *this; }\n"
                  "\tFVulkanDevice* CarlaInstanceDevice = nullptr;") +
            "\tstatic FVulkanDevice* Device;\n\tVkShaderModule ActualShaderModule;")
    replace(RESOURCES, "\tvirtual ~FVulkanShaderModule();",
            guard(
                "\tFVulkanShaderModule(FVulkanDevice* DeviceIn, VkShaderModule Module, carla_parent::ResourceLease<FDynamicRHI>&& Lease)\n"
                "\t\t: FCarlaOwnerLease(MoveTemp(Lease)), CarlaInstanceDevice(DeviceIn), ActualShaderModule(Module)\n"
                "\t{\n\t\tif (CarlaComputeResourceDevice(CarlaOwner()) != DeviceIn) { std::abort(); }\n\t}\n"
                "\tbool CarlaMatchesOwner(const carla_parent::ResourceLease<FDynamicRHI>& Lease) const\n"
                "\t{\n\t\treturn CarlaOwner() && Lease && CarlaOwner().access(Lease.key()) != nullptr && CarlaOwner().access(Lease.key()) == Lease.access();\n\t}") +
            "\tvirtual ~FVulkanShaderModule();")
    replace(SHADERS,
            "\tDevice->GetDeferredDeletionQueue().EnqueueResource(VulkanRHI::FDeferredDeletionQueue2::EType::ShaderModule, ActualShaderModule);",
            choose(
                "\tif (CarlaOwner())\n\t{\n"
                "\t\tFVulkanDevice* Protected = CarlaComputeResourceDevice(CarlaOwner());\n"
                "\t\tif (Protected != CarlaInstanceDevice) { std::abort(); }\n"
                "\t\tProtected->GetDeferredDeletionQueue().EnqueueResource(VulkanRHI::FDeferredDeletionQueue2::EType::ShaderModule, ActualShaderModule);\n\t}\n"
                "\telse\n\t{\n"
                "\t\t// Unselected graphics/module graph retains the original path, not certified here.\n"
                "\t\tDevice->GetDeferredDeletionQueue().EnqueueResource(VulkanRHI::FDeferredDeletionQueue2::EType::ShaderModule, ActualShaderModule);\n\t}",
                "\tDevice->GetDeferredDeletionQueue().EnqueueResource(VulkanRHI::FDeferredDeletionQueue2::EType::ShaderModule, ActualShaderModule);"))
    replace(RESOURCES, "\tvirtual ~FVulkanShader();",
            "\tvirtual ~FVulkanShader();\n" + guard(
                "\tvoid CarlaBindShaderOwner(const carla_parent::ResourceLease<FDynamicRHI>& Lease)\n"
                "\t{\n\t\tif (CarlaComputeResourceDevice(Lease) != Device || CarlaAuthority) { std::abort(); }\n"
                "\t\tCarlaAuthority = &Lease;\n\t}\n"
                "\tTRefCountPtr<FVulkanShaderModule> CarlaGetOrCreateComputeHandle(const FVulkanLayout*, uint32, carla_parent::Permit<FDynamicRHI>&);\n"
                "\tvoid CarlaExtractModules(TArray<TRefCountPtr<FVulkanShaderModule>>& Out);\n"
                "\tFVulkanDevice* CarlaResourceDevice() const;\n"
                "private:\n"
                "\t// Points to this shader's stable FIRST FRHIResource-base member.\n"
                "\tconst carla_parent::ResourceLease<FDynamicRHI>* CarlaAuthority = nullptr;\n"
                "public:"))
    for signature in (
        "\tTRefCountPtr<FVulkanShaderModule> GetOrCreateHandle(const FVulkanLayout* Layout, uint32 LayoutHash)\n\t{",
        "\tTRefCountPtr<FVulkanShaderModule> GetOrCreateHandle(const FGfxPipelineDesc& Desc, const FVulkanLayout* Layout, uint32 LayoutHash)\n\t{",
    ):
        replace(RESOURCES, signature, signature + "\n" + guard(
            "\t\tif (Frequency == SF_Compute) { std::abort(); }"))
    replace(SHADERS, "TRefCountPtr<FVulkanShaderModule> FVulkanShader::GetOrCreateHandle()\n{",
            "TRefCountPtr<FVulkanShaderModule> FVulkanShader::GetOrCreateHandle()\n{\n" +
            guard("\tif (Frequency == SF_Compute) { std::abort(); }"))
    for signature in (
        "TRefCountPtr<FVulkanShaderModule> FVulkanShader::CreateHandle(const FVulkanLayout* Layout, uint32 LayoutHash)\n{",
        "TRefCountPtr<FVulkanShaderModule> FVulkanShader::CreateHandle(const FGfxPipelineDesc& Desc, const FVulkanLayout* Layout, uint32 LayoutHash)\n{",
    ):
        replace(SHADERS, signature, signature + "\n" + guard(
            "\tif (Frequency == SF_Compute) { std::abort(); }"))
    signature = "ShaderType* CreateShader(TArrayView<const uint8> Code, FVulkanDevice* Device)"
    replace(RESOURCES, signature + ";", choose(
        signature[:-1] + ", carla_parent::ResourceLease<FDynamicRHI> CarlaOwner = {});", signature + ";"))
    source_signature = "ShaderType* FVulkanShaderFactory::CreateShader(TArrayView<const uint8> Code, FVulkanDevice* Device)"
    replace(SHADERS, source_signature, choose(
        source_signature[:-1] + ", carla_parent::ResourceLease<FDynamicRHI> CarlaOwner)", source_signature))
    replace(SHADERS, "\tconst uint32 ShaderCodeLen = Code.Num();",
            guard(
                "\tif constexpr (ShaderType::StaticFrequency == SF_Compute)\n\t{\n"
                "\t\tif (CarlaComputeResourceDevice(CarlaOwner) != Device) { std::abort(); }\n\t}") +
            "\tconst uint32 ShaderCodeLen = Code.Num();", count=2)
    # Ray tracing's separate template has no ShaderType; remove that one insertion.
    ray = result[SHADERS].index("FVulkanRayTracingShader* FVulkanShaderFactory::CreateRayTracingShader")
    fragment = guard(
        "\tif constexpr (ShaderType::StaticFrequency == SF_Compute)\n\t{\n"
        "\t\tif (CarlaComputeResourceDevice(CarlaOwner) != Device) { std::abort(); }\n\t}")
    result[SHADERS] = result[SHADERS][:ray] + result[SHADERS][ray:].replace(fragment, "", 1)
    replace(SHADERS, "\t\t\t\tShaderMap[ShaderType::StaticFrequency].Add(ShaderKey, RetShader);",
            guard(
                "\t\t\t\tif constexpr (ShaderType::StaticFrequency == SF_Compute)\n\t\t\t\t{\n"
                "\t\t\t\t\tRetShader->CarlaBindResource(MoveTemp(CarlaOwner));\n"
                "\t\t\t\t\tRetShader->CarlaBindShaderOwner(RetShader->CarlaResourceAuthority());\n"
                "\t\t\t\t\tCarlaComputeOwners.Add(ShaderKey, RetShader);\n\t\t\t\t}") +
            "\t\t\t\tShaderMap[ShaderType::StaticFrequency].Add(ShaderKey, RetShader);")
    replace(RESOURCES, "\tvoid OnDeleteShader(const FVulkanShader& Shader);",
            "\tvoid OnDeleteShader(const FVulkanShader& Shader);\n" +
            guard("\tvoid CarlaReleaseComputeCache();"))
    replace(RESOURCES, "\tTMap<uint64, FVulkanShader*> ShaderMap[SF_NumFrequencies];",
            "\tTMap<uint64, FVulkanShader*> ShaderMap[SF_NumFrequencies];\n" +
            guard("\tTMap<uint64, TRefCountPtr<FRHIComputeShader>> CarlaComputeOwners;"))
    replace(SHADERS, "\tShaderMap[Shader.Frequency].Remove(ShaderKey);",
            choose(
                "\tauto* Current = ShaderMap[Shader.Frequency].Find(ShaderKey);\n"
                "\tif (Current && *Current == &Shader) { ShaderMap[Shader.Frequency].Remove(ShaderKey); }",
                "\tShaderMap[Shader.Frequency].Remove(ShaderKey);"))
    replace(SHADERS,
            "static TRefCountPtr<FVulkanShaderModule> CreateShaderModule(FVulkanDevice* Device, FVulkanShader::FSpirvCode& SpirvCode)",
            choose(
                "static TRefCountPtr<FVulkanShaderModule> CreateShaderModule(FVulkanDevice* Device, FVulkanShader::FSpirvCode& SpirvCode, carla_parent::ResourceLease<FDynamicRHI> CarlaOwner = {})",
                "static TRefCountPtr<FVulkanShaderModule> CreateShaderModule(FVulkanDevice* Device, FVulkanShader::FSpirvCode& SpirvCode)"))
    replace(SHADERS,
            "\tTRefCountPtr<FVulkanShaderModule> ReturnPtr = TRefCountPtr<FVulkanShaderModule>(new FVulkanShaderModule(Device, ShaderModule));",
            choose(
                "\tTRefCountPtr<FVulkanShaderModule> ReturnPtr = CarlaOwner\n"
                "\t\t? TRefCountPtr<FVulkanShaderModule>(new FVulkanShaderModule(Device, ShaderModule, MoveTemp(CarlaOwner)))\n"
                "\t\t: TRefCountPtr<FVulkanShaderModule>(new FVulkanShaderModule(Device, ShaderModule));",
                "\tTRefCountPtr<FVulkanShaderModule> ReturnPtr = TRefCountPtr<FVulkanShaderModule>(new FVulkanShaderModule(Device, ShaderModule));"))
    replace(SHADERS, "FVulkanShader::~FVulkanShader()\n{\n\tPurgeShaderModules();",
            "FVulkanShader::~FVulkanShader()\n{\n" + guard(
                "\tif (Frequency == SF_Compute) { CarlaResourceDevice(); }") + "\tPurgeShaderModules();")
    replace(SHADERS, "\tDevice->GetShaderFactory().OnDeleteShader(*this);",
            choose(
                "\t(Frequency == SF_Compute ? CarlaResourceDevice() : Device)->GetShaderFactory().OnDeleteShader(*this);",
                "\tDevice->GetShaderFactory().OnDeleteShader(*this);"))
    helper = """
FVulkanDevice* FVulkanShader::CarlaResourceDevice() const
{
	if (!CarlaAuthority) { std::abort(); }
	FVulkanDevice* Protected = CarlaComputeResourceDevice(*CarlaAuthority);
	if (Protected != Device) { std::abort(); }
	return Protected;
}
TRefCountPtr<FVulkanShaderModule> FVulkanShader::CarlaGetOrCreateComputeHandle(
	const FVulkanLayout*, uint32 LayoutHash, carla_parent::Permit<FDynamicRHI>& Parent)
{
	auto Lease = Parent.borrow_resource();
	if (!Lease || !CarlaAuthority || Lease.access() != CarlaAuthority->access(Lease.key())) { std::abort(); }
	FVulkanDevice* Protected = CarlaResourceDevice();
	FScopeLock Lock(&VulkanShaderModulesMapCS);
	if (auto* Found = ShaderModules.Find(LayoutHash))
	{
		if (!(*Found)->CarlaMatchesOwner(Lease)) { std::abort(); }
		return *Found;
	}
	FSpirvCode Spirv = GetSpirvCode();
	TRefCountPtr<FVulkanShaderModule> Module = CreateShaderModule(Protected, Spirv, MoveTemp(Lease));
	ShaderModules.Add(LayoutHash, Module);
	if (!CodeHeader.DebugName.IsEmpty())
	{
		VULKAN_SET_DEBUG_NAME((*Protected), VK_OBJECT_TYPE_SHADER_MODULE, Module->GetVkShaderModule(), TEXT("%s : (FVulkanShader*)0x%p"), *CodeHeader.DebugName, this);
	}
	return Module;
}
void FVulkanShader::CarlaExtractModules(TArray<TRefCountPtr<FVulkanShaderModule>>& Out)
{
	FScopeLock Lock(&VulkanShaderModulesMapCS);
	for (auto& Entry : ShaderModules) { Out.Add(MoveTemp(Entry.Value)); }
	ShaderModules.Reset();
}
void FVulkanShaderFactory::CarlaReleaseComputeCache()
{
	TMap<uint64, TRefCountPtr<FRHIComputeShader>> Owned;
	{
		FRWScopeLock Lock(RWLock[SF_Compute], SLT_Write);
		Swap(Owned, CarlaComputeOwners);
		ShaderMap[SF_Compute].Reset(); // Raw index: no Release or delete.
	}
	TArray<TRefCountPtr<FVulkanShaderModule>> Modules;
	for (auto& Entry : Owned)
	{
		static_cast<FVulkanComputeShader*>(Entry.Value.GetReference())->CarlaExtractModules(Modules);
	}
	Modules.Empty(); // No factory/module/map lock survives either release.
	Owned.Empty();
}
"""
    replace(SHADERS, "FVulkanShader::~FVulkanShader()", guard(helper) + "FVulkanShader::~FVulkanShader()")
    return result


def check(base, treated):
    expected = propose(base)
    require(set(base) == set(treated), "resource selected set differs")
    for name, primary in (
        (G.PSC, "PipelineStateCache.h"), (G.DYNAMIC, "DynamicRHI.h"),
        *((V + "Private/" + file, "VulkanRHIPrivate.h") for file in
          ("VulkanRHI.cpp", "VulkanDevice.cpp", "VulkanPipeline.cpp", "VulkanShaders.cpp")),
    ):
        try:
            G.check_first_include(treated[name], primary)
        except G.CheckError as error:
            raise H.CheckError(str(error)) from error
    for name in base:
        require(H.tokens(H.adapter_branch(treated[name], False, MACRO)) == H.tokens(base[name]),
                f"resource-disabled tokens differ: {name}")
        require(H.tokens(treated[name]) == H.tokens(expected[name]), f"resource hook differs: {name}")
    require("#error CARLA compute resource lifetime is unapplied:" in treated[RHI_RESOURCES],
            "resource unconditional compile stop missing")


def read_sources():
    sources, metadata = {}, {}
    for name, expected in IDENTITIES.items():
        data, identity = H.read_source(ORIGINAL / name)
        require((len(data), hashlib.sha256(data).hexdigest()) == expected,
                f"resource original identity differs: {name}")
        sources[name] = data.decode()
        metadata[name] = identity
    return sources, metadata


def apply_base(selected, original):
    for name, text in original.items():
        path = selected / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for patch in BASE_PATCHES:
        H.git(selected, "apply", "--check", str(patch))
        H.git(selected, "apply", str(patch))
    return {name: (selected / name).read_text() for name in original}


def verify():
    original, identities = read_sources()
    with tempfile.TemporaryDirectory(prefix="carla-resource-selected-") as folder:
        selected = Path(folder)
        base = apply_base(selected, original)
        artifact = PATCH.read_text()
        targets = re.findall(r"^diff --git a/(\S+) b/\S+$", artifact, re.M)
        expected = propose(base)
        require(set(targets) == {name for name in base if base[name] != expected[name]} and
                len(targets) == len(set(targets)), "resource artifact target set differs")
        require("literal " not in artifact and len(artifact.encode()) < 65536,
                "resource artifact must remain a compact delta, not engine literals")
        H.git(selected, "apply", "--check", str(PATCH))
        H.git(selected, "apply", str(PATCH))
        treated = {name: (selected / name).read_text() for name in original}
        check(base, treated)
        treated_identities = {
            name: (len(text.encode()), hashlib.sha256(text.encode()).hexdigest())
            for name, text in treated.items()
        }
    after, after_ids = read_sources()
    require(original == after and identities == after_ids, "resource original drift")
    return {"status": "COMPUTE_RESOURCE_PATCH_CHECK_PASS", "sources": len(original),
            "bytes": sum(size for size, _ in IDENTITIES.values()), "bridge": "NOT_IMPLEMENTED",
            "proposal": "UNAPPLIED", "ue_build": "UNBUILT", "profile_enabled": False,
            "engine_runtime_tested": False, "gpu_runtime_tested": False,
            "carla_runtime_accepted": False, "fault_reproduced": False,
            "full_producer_coverage": False, "treated_identities": treated_identities}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
