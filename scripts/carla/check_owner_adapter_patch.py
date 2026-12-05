"""Read-only applicability and selected-function shape checks, never a UE build."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
PATCH = ROOT / "scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch"
ORIGINAL = Path("/home/my/workspace/autodrive/my-ad/third_party/unreal-engine")
PREFIX = "Engine/Source/Runtime/VulkanRHI/"
IDENTITIES = {
    PREFIX + "Public/VulkanDynamicRHI.h": (
        24591, "05628e683a745a39cd6910dd797ed87cb5c1f0a4687f8d73de114d01ec4bfde1"),
    PREFIX + "Private/VulkanDevice.h": (
        17895, "5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1"),
    PREFIX + "Private/VulkanPipeline.h": (
        22959, "b522f53f92ac8d858958f34f9a3fb3a52c4900a6a2a1a7629c072a83f184d593"),
    PREFIX + "Private/VulkanRHI.cpp": (
        88265, "4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd"),
    PREFIX + "Private/VulkanDevice.cpp": (
        64358, "1e5fd5522e7ba12eeeac6ad5ea7a13bbe25859756701927a0102e2e0a2eaf3b7"),
    PREFIX + "Private/VulkanPipeline.cpp": (
        139283, "63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952"),
}
MACRO = "CARLA_VULKAN_OWNER_ADAPTER"
WORKER_MACRO = "CARLA_VULKAN_COMPUTE_SERVICE"
ENV = {"PATH": os.defpath, "LANG": "C", "LC_ALL": "C", "TZ": "UTC"}


class CheckError(ValueError):
    pass


def require(value, message):
    if not value:
        raise CheckError(message)


def metadata(value):
    return (value.st_dev, value.st_ino, value.st_size,
            value.st_mtime_ns, value.st_ctime_ns)


def read_source(path):
    """No-follow open of every component; bounded ordinary file, stable fd."""
    require(path.is_absolute() and ".." not in path.parts, "absolute source required")
    descriptor = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        source = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=descriptor)
        try:
            before = os.fstat(source)
            require(stat.S_ISREG(before.st_mode) and before.st_size < 2 * 1024**2,
                    "source is not a bounded ordinary file")
            chunks = []
            remaining = before.st_size + 1
            while remaining:
                block = os.read(source, min(65536, remaining))
                if not block:
                    break
                chunks.append(block)
                remaining -= len(block)
            data = b"".join(chunks)
            require(len(data) == before.st_size and metadata(before) == metadata(os.fstat(source)),
                    "source changed while read")
            return data, metadata(before)
        finally:
            os.close(source)
    finally:
        os.close(descriptor)


def read_sources(root):
    result, identities = {}, {}
    for relative, (size, digest) in IDENTITIES.items():
        data, identity = read_source(root / relative)
        require(len(data) == size and hashlib.sha256(data).hexdigest() == digest,
                f"reviewed source identity differs: {relative}")
        result[relative] = data.decode("utf-8")
        identities[relative] = identity
    require(sum(value[0] for value in IDENTITIES.values()) < 32 * 1024**2,
            "source read budget exceeded")
    return result, identities


def adapter_branch(text, enabled, macro=MACRO):
    """Select ONLY our named guard; preserve all other UE directives verbatim."""
    text = text.replace(
        f"#ifndef {macro}\n#define {macro} 0\n#endif\n", "")
    stack, output, active = [], [], True
    for line in text.splitlines(keepends=True):
        directive = re.match(r"\s*#\s*(if|ifdef|ifndef|else|elif|endif)\b(.*)", line)
        if directive:
            kind, argument = directive.groups()
            if kind in ("if", "ifdef", "ifndef"):
                ours = kind == "if" and argument.strip() == macro
                stack.append((active, ours))
                if ours:
                    active = active and enabled
                    continue
            elif kind in ("else", "elif"):
                require(stack, "unbalanced conditional")
                parent, ours = stack[-1]
                if ours:
                    require(kind == "else", "unsupported adapter elif")
                    active = parent and not enabled
                    continue
            else:
                require(stack, "unbalanced endif")
                parent, ours = stack.pop()
                if ours:
                    active = parent
                    continue
        if active:
            output.append(line)
    require(not stack, "unclosed conditional")
    return "".join(output)


def tokens(text):
    # A limited lexer, not C++ semantic analysis or a substitute preprocessor.
    return re.findall(
        r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[A-Za-z_]\w*|'
        r"\d+|->|::|&&|\|\||!=|==|<=|>=|[^\s]",
        re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.S),
    )


def compact(text):
    return " ".join(tokens(text))


def function(text, signature):
    require(text.count(signature) == 1, f"function signature not unique: {signature}")
    start = text.index("{", text.index(signature))
    # Reviewed functions contain no raw strings/braces inside string literals.
    lexed = tokens(text[start:])
    depth, result = 0, []
    for token in lexed:
        result.append(token)
        depth += token == "{"
        depth -= token == "}"
        if depth == 0:
            return " ".join(result)
    raise CheckError(f"unterminated function: {signature}")


def ordered(text, *fragments):
    previous = -1
    for fragment in fragments:
        needle = compact(fragment)
        position = text.find(needle, previous + 1)
        require(position >= 0, f"missing or moved hook: {fragment}")
        previous = position


def wire_service(owner):
    """Narrow, reviewable H delta over the checked owner-only proposal."""
    result = dict(owner)

    def replace(name, old, new):
        path = PREFIX + name
        require(result[path].count(old) == 1, f"H seam not unique: {old[:90]}")
        result[path] = result[path].replace(old, new, 1)

    guard = "#if CARLA_VULKAN_COMPUTE_SERVICE\n"
    stop = (
        "#ifndef CARLA_VULKAN_COMPUTE_SERVICE\n#define CARLA_VULKAN_COMPUTE_SERVICE 0\n#endif\n"
        + guard +
        "#error CARLA compute service cannot be enabled: includes, macros, callbacks, build and runtime gates unaccepted\n"
        "#if !CARLA_VULKAN_OWNER_ADAPTER || UE_BUILD_SHIPPING\n"
        "#error CARLA compute service requires owner adapter and reviewed nonshipping wrapper\n"
        "#endif\nnamespace carla_ue { class ComputeContext; }\n#endif\n")
    replace("Public/VulkanDynamicRHI.h", "class FVulkanFramebuffer;",
            stop + "\nclass FVulkanFramebuffer;")
    replace("Public/VulkanDynamicRHI.h", "\tFVulkanDevice* Device;",
            guard + "\tTUniquePtr<carla_ue::ComputeContext> CarlaComputeContext;\n#endif\n"
            "\tFVulkanDevice* Device;")
    for name in ("Private/VulkanRHI.cpp", "Private/VulkanPipeline.cpp", "Private/VulkanPipeline.h"):
        text = result[PREFIX + name]
        end = text.index("\n", text.index('#include "'))
        result[PREFIX + name] = text[:end + 1] + guard + (
            '#include "carla_ue_compute_context.h"\n#endif\n') + text[end + 1:]
    replace("Private/VulkanRHI.cpp", "\t, Device(nullptr)",
            guard + "\t, CarlaComputeContext(MakeUnique<carla_ue::ComputeContext>())\n#endif\n"
            "\t, Device(nullptr)")
    replace("Private/VulkanRHI.cpp", "\tCreateInstance();\n\tSelectDevice();",
            "\tCreateInstance();\n" + guard +
            "\tif (Instance == VK_NULL_HANDLE) { std::abort(); }\n#endif\n"
            "\tSelectDevice();\n" + guard +
            "\tif (!Device) { std::abort(); }\n#endif")
    replace("Private/VulkanRHI.cpp", "\tauto CarlaRetirement = CarlaOwnerGate.retire();",
            guard + "\t// G external parents have drained before this Shutdown entry.\n"
            "\tauto CarlaRetirement = CarlaComputeContext->shutdown_and_retire(CarlaOwnerGate);\n"
            "#else\n\tauto CarlaRetirement = CarlaOwnerGate.retire();\n#endif")
    cleanup = "\tif (CarlaRetirement.begin_rhi_device_cleanup() != carla_owner::CleanupStep::Run)"
    replace("Private/VulkanRHI.cpp", cleanup,
            guard + "\tif (!Device || !GIsRHIInitialized)\n\t{\n"
            "\t\t// Retirement serializes this read; no partial cleanup is authorized.\n"
            "\t\tCarlaRetirement.fail_cleanup(carla_owner::CleanupFailure::IncompleteCleanup);\n"
            "\t\tstd::abort();\n\t}\n#endif\n" + cleanup)
    signatures = (
        "GetOrCreateComputePipeline(FVulkanComputeShader* ComputeShader",
        "RHICreateComputePipelineState(FRHIComputeShader* ComputeShaderRHI",
        "CreateComputePipelineFromShader(FVulkanComputeShader* Shader",
    )
    for signature in signatures:
        for name in ("Private/VulkanPipeline.h", "Private/VulkanPipeline.cpp"):
            path = PREFIX + name
            start = result[path].index("#if CARLA_VULKAN_OWNER_ADAPTER\n", result[path].index(
                signature) - len("FVulkanPipelineStateCacheManager::") - 90)
            end = result[path].index("#endif", start) + len("#endif")
            block = result[path][start:end]
            require(signature + ", carla_owner::Token& CarlaToken)" in block, "signature seam")
            worker = block[block.index("\n") + 1:block.index("#else")].replace(
                "carla_owner::Token& CarlaToken", "carla_ue::ComputeContext::Call& CarlaCall")
            result[path] = result[path][:start] + guard + worker + "#else\n" + block + (
                "\n#endif") + result[path][end:]
    for old in (
        "\treturn Device->GetPipelineStateCache()->GetOrCreateComputePipeline(ComputeShader, CarlaToken);",
        "\t\tFVulkanComputePipeline* SerializedPipeline = CreateComputePipelineFromShader(ComputeShader, CarlaToken);",
        "\tFVulkanComputePipeline* ComputePipeline = CreateComputePipelineFromShader(ComputeShader, CarlaToken);",
    ):
        replace("Private/VulkanPipeline.cpp", "#if CARLA_VULKAN_OWNER_ADAPTER\n" + old,
                guard + old.replace("CarlaToken", "CarlaCall") + "\n#else\n"
                "#if CARLA_VULKAN_OWNER_ADAPTER\n" + old)
        # Close the extra guard at the original call block, not a later function.
        path = PREFIX + "Private/VulkanPipeline.cpp"
        start = result[path].index(guard + old.replace("CarlaToken", "CarlaCall"))
        end = result[path].index("#endif", start) + len("#endif")
        result[path] = result[path][:end] + "\n#endif" + result[path][end:]
    outer = (
        "\tauto CarlaToken = CarlaOwnerGate.enter(CarlaOwnerGate.key(), CarlaComputeProducer);\n"
        "\t// No invented RHI ref, VkResult, or unprotected fallback on refusal.\n"
        "\tif (!CarlaToken || !CarlaToken.first_access()) { std::abort(); }\n")
    replace("Private/VulkanPipeline.cpp", "#if CARLA_VULKAN_OWNER_ADAPTER\n" + outer,
            guard + outer +
            "\tcarla_ue::ComputeContext::Call CarlaCall(*CarlaComputeContext, CarlaToken);\n"
            "\tFComputePipelineStateRHIRef CarlaPipeline =\n"
            "\t\tDevice->PipelineStateCache->RHICreateComputePipelineState(ComputeShader, CarlaCall);\n"
            "\treturn CarlaPipeline; // Call finishes after return/local cleanup; Token releases last.\n"
            "#else\n#if CARLA_VULKAN_OWNER_ADAPTER\n" + outer)
    replace("Private/VulkanPipeline.cpp",
            "\treturn Device->PipelineStateCache->RHICreateComputePipelineState(ComputeShader);\n#endif",
            "\treturn Device->PipelineStateCache->RHICreateComputePipelineState(ComputeShader);\n#endif\n#endif")
    replace("Private/VulkanPipeline.cpp", "\tVkResult CreateComputePipeline(\n",
            guard + "\tVkResult CreateComputePipelineBody(\n#else\n"
            "\tVkResult CreateComputePipeline(\n#endif\n")
    replace("Private/VulkanPipeline.cpp",
            "\t\tif (!SerializeMixedPipelines() && !CarlaDriverSerialization::Enabled())",
            guard + "\t\tif (!carla_ue::ComputeContext::enter_body(&CreateComputePipelineBody)) { std::abort(); }\n#endif\n"
            "\t\tif (!SerializeMixedPipelines() && !CarlaDriverSerialization::Enabled())")
    replace("Private/VulkanPipeline.cpp", "\n\tstruct FStage\n",
            "\n" + guard +
            "\tVkResult CreateComputePipeline(VkDevice Device, VkPipelineCache Cache,\n"
            "\t\tconst VkComputePipelineCreateInfo& Info, VkPipeline* Pipeline,\n"
            "\t\tcarla_ue::ComputeContext::Call& CarlaCall)\n\t{\n"
            "\t\tif (*Pipeline != VK_NULL_HANDLE) { std::abort(); }\n"
            "\t\tauto Report = CarlaCall.invoke(Device, Cache, Info, VULKAN_CPU_ALLOCATOR, &CreateComputePipelineBody);\n"
            "\t\tif (!Report.driver || (Report.outcome != carla_compute::Outcome::Completed &&\n"
            "\t\t\tReport.outcome != carla_compute::Outcome::Fatal)) { std::abort(); }\n"
            "\t\t*Pipeline = Report.driver->pipeline; // Preserve error/non-null ownership for caller.\n"
            "\t\treturn Report.driver->status;\n\t}\n#endif\n\n\tstruct FStage\n")
    call = (
        "\t\tResult = CarlaPipelineHistory::CreateComputePipeline(\n"
        "\t\t\tDevice->GetInstanceHandle(), PipelineCacheShared.Get(), PipelineInfo, &Pipeline->Pipeline);")
    pair = (
        "#if CARLA_VULKAN_OWNER_ADAPTER\n"
        "\t\tif (!CarlaToken.commit_backend()) { std::abort(); }\n#endif\n" + call +
        "\n#if CARLA_VULKAN_OWNER_ADAPTER\n"
        "\t\tCarlaToken.backend_returned();\n"
        "\t\tif (Result == VK_ERROR_DEVICE_LOST) { CarlaToken.poison(); }\n#endif")
    replace("Private/VulkanPipeline.cpp", pair,
            guard + call.replace("&Pipeline->Pipeline);", "&Pipeline->Pipeline, CarlaCall);")
            + "\n#else\n" + pair + "\n#endif")
    record = "\t\tCarlaPipelineHistory::Record(PipelineCacheShared.Get(), PipelineInfo, true, HistoryCall, Result);"
    path = PREFIX + "Private/VulkanPipeline.cpp"
    position = result[path].rfind(record)
    require(position > result[path].index(
        "FVulkanPipelineStateCacheManager::CreateComputePipelineFromShader("), "compute record seam")
    containment = record + "\n" + guard + (
            "\t\tif (Result == VK_ERROR_DEVICE_LOST || (Result == VK_SUCCESS && Pipeline->Pipeline == VK_NULL_HANDLE))\n"
            "\t\t{\n\t\t\tUE_LOG(LogVulkanRHI, Error, TEXT(\"CARLA compute result requires fatal containment\"));\n"
            "\t\t\tstd::abort(); // No publication, guessed ref, retry, or silent handle discard.\n\t\t}\n#endif")
    result[path] = result[path][:position] + containment + result[path][position + len(record):]
    return result


def check_hooks(original, patched):
    owner = {name: adapter_branch(text, False, WORKER_MACRO)
             for name, text in patched.items()}
    check_owner_hooks(original, owner)
    expected = wire_service(owner)
    for name in patched:
        require(tokens(patched[name]) == tokens(expected[name]),
                f"compute wiring shape differs: {name}")
    # The complete original body survives apart from the first authorization.
    source = adapter_branch(adapter_branch(
        patched[PREFIX + "Private/VulkanPipeline.cpp"], True), True, WORKER_MACRO)
    body = function(source, "VkResult CreateComputePipelineBody(")
    original_body = function(original[PREFIX + "Private/VulkanPipeline.cpp"],
                             "\n\tVkResult CreateComputePipeline(")
    entry = compact("if (!carla_ue::ComputeContext::enter_body(&CreateComputePipelineBody)) { std::abort(); }")
    require(body == "{ " + entry + " " + original_body[2:],
            "complete synchronous wrapper body changed")


def check_owner_hooks(original, patched):
    require(set(original) == set(patched) == set(IDENTITIES), "selected file set differs")
    for name in original:
        require(tokens(adapter_branch(patched[name], False)) == tokens(original[name]),
                f"default-disabled tokens changed: {name}")
    public = patched[PREFIX + "Public/VulkanDynamicRHI.h"]
    require(f"#define {MACRO} 0" in public, "adapter is not default off")
    require("#error CARLA owner adapter cannot be enabled:" in public,
            "unproven prerequisite compile stop missing")
    enabled = {key: adapter_branch(value, True) for key, value in patched.items()}
    rhi_header = compact(enabled[PREFIX + "Public/VulkanDynamicRHI.h"])
    ordered(rhi_header, "const carla_owner::Gate CarlaOwnerGate{1};",
            "const carla_owner::Producer CarlaComputeProducer = CarlaOwnerGate.register_producer();",
            "FVulkanDevice* Device;")
    device_header = compact(enabled[PREFIX + "Private/VulkanDevice.h"])
    ordered(device_header, "const carla_owner::Gate CarlaOwnerGate;", "VkDevice Device;")
    device = enabled[PREFIX + "Private/VulkanDevice.cpp"]
    require("CarlaOwnerGate ( InRHI -> GetCarlaOwnerGate ( ) )" in compact(device),
            "Device must capture the SAME shared gate during construction")
    require("Gate CarlaOwnerGate {" not in device_header, "Device created a split gate")
    pipeline = enabled[PREFIX + "Private/VulkanPipeline.cpp"]
    outer = function(pipeline, "FVulkanDynamicRHI::RHICreateComputePipelineState(")
    ordered(outer, "auto CarlaToken = CarlaOwnerGate.enter(CarlaOwnerGate.key(), CarlaComputeProducer);",
            "if (!CarlaToken || !CarlaToken.first_access()) { std::abort(); }",
            "FComputePipelineStateRHIRef CarlaPipeline = Device->PipelineStateCache->RHICreateComputePipelineState(ComputeShader, CarlaToken);",
            "CarlaToken.finish();", "return CarlaPipeline;")
    require(outer.index("Device ->") > outer.index(compact("CarlaToken.first_access()")),
            "raw Device use precedes first-access permission")
    require(outer.endswith(compact("CarlaToken.finish(); return CarlaPipeline; }")),
            "outer scope no longer retains token through its only return")
    require(outer.count("return") == 1 and "CarlaToken =" not in outer.replace(
        compact("auto CarlaToken ="), ""), "outer token released or alternate return inserted")
    manager = function(pipeline, "FVulkanPipelineStateCacheManager::RHICreateComputePipelineState(")
    require(compact("GetOrCreateComputePipeline(ComputeShader, CarlaToken)") in manager,
            "manager lost outer token")
    cache = function(pipeline, "FVulkanPipelineStateCacheManager::GetOrCreateComputePipeline(")
    ordered(cache, "FVulkanComputePipeline* SerializedPipeline = CreateComputePipelineFromShader(ComputeShader, CarlaToken);",
            "ComputePipelineEntries.FindOrAdd(Key) = SerializedPipeline;",
            "FVulkanComputePipeline* ComputePipeline = CreateComputePipelineFromShader(ComputeShader, CarlaToken);",
            "ComputePipelineEntries.FindOrAdd(Key) = ComputePipeline;")
    create = function(pipeline, "FVulkanPipelineStateCacheManager::CreateComputePipelineFromShader(")
    ordered(create, "if (!CarlaToken.commit_backend()) { std::abort(); }",
            "Result = CarlaPipelineHistory::CreateComputePipeline(",
            "CarlaToken.backend_returned();",
            "if (Result == VK_ERROR_DEVICE_LOST) { CarlaToken.poison(); }",
            "CarlaPipelineHistory::Record(", "Pipeline->Layout = Layout;", "return Pipeline;")
    require(compact(
        "if (!CarlaToken.commit_backend()) { std::abort(); } "
        "Result = CarlaPipelineHistory::CreateComputePipeline("
        "Device->GetInstanceHandle(), PipelineCacheShared.Get(), PipelineInfo, &Pipeline->Pipeline); "
        "CarlaToken.backend_returned();") in create,
        "backend commit/return no longer immediately brackets the actual synchronous call")
    manager_destroy = function(pipeline, "FVulkanPipelineStateCacheManager::~FVulkanPipelineStateCacheManager(")
    ordered(manager_destroy, "if (!Device->GetCarlaOwnerGate().owns_device_destruction()) { std::abort(); }",
            "DestroyCache();")
    require(". retire (" not in manager_destroy, "manager started an unsafe nested close")
    shutdown = function(enabled[PREFIX + "Private/VulkanRHI.cpp"], "FVulkanDynamicRHI::Shutdown(")
    ordered(shutdown, "auto CarlaRetirement = CarlaOwnerGate.retire();",
            "if (CarlaRetirement.kind() == carla_owner::RetirementKind::AlreadyClosed) { return; }",
            "if (!CarlaRetirement.may_teardown()) { std::abort(); }",
            "if (CarlaRetirement.begin_rhi_device_cleanup() != carla_owner::CleanupStep::Run)",
            "if (FParse::Param(", "SavePipelineCache();", "Device->PrepareForDestroy();",
            "FRenderResource::ReleaseRHIForAllResources();", "Device->SamplerMap.Empty();",
            "Device->CleanUpRayTracing();", "CarlaRetirement.end_rhi_device_cleanup();",
            "Device->Destroy();",
            "if (CarlaRetirement.begin_rhi_tail() != carla_owner::CleanupStep::Run) { std::abort(); }",
            "delete Device;", "Device = nullptr;", "RemoveDebugLayerCallback();",
            "VulkanRHI::vkDestroyInstance(", "FVulkanPlatform::FreeVulkanLibrary();",
            "VulkanRHI::FlushDebugWrapperLog();", "CarlaRetirement.end_rhi_tail();",
            "if (!CarlaRetirement.finish()) { std::abort(); }")
    require(shutdown.startswith(compact("{ auto CarlaRetirement = CarlaOwnerGate.retire();")),
            "shutdown must retire before any original statement")
    destroy = function(device, "FVulkanDevice::Destroy(")
    ordered(destroy, "auto CarlaRetirement = CarlaOwnerGate.retire();",
            "if (!CarlaRetirement.may_teardown()) { std::abort(); }",
            "const auto CarlaDeviceStep = CarlaRetirement.begin_device_destruction();",
            "if (CarlaDeviceStep == carla_owner::CleanupStep::Rejected)",
            "carla_owner::cleanup_failure_reason(CarlaOwnerGate.snapshot().cleanup_failure)",
            "std::abort();", "if (CarlaDeviceStep == carla_owner::CleanupStep::Done)",
            "if (!CarlaRetirement.finish()) { std::abort(); }", "return;",
            "ValidationCache", "ImmediateContext->ReleasePendingState();",
            "delete PipelineStateCache;", "VulkanRHI::vkDestroyDevice(",
            "Device = VK_NULL_HANDLE;", "CarlaRetirement.end_device_destruction();",
            "if (!CarlaRetirement.finish()) { std::abort(); }")
    require(destroy.startswith(compact("{ auto CarlaRetirement = CarlaOwnerGate.retire();")),
            "direct Destroy must retire before any original statement")
    require("RHI ->" not in destroy and "new carla_owner" not in destroy,
            "Destroy looked up admission through a retiring owner")
    # Exact selected-function token shape also rejects duplicate cleanup and raw
    # Device use inserted AFTER its completed body. This is still only lexical:
    # it does not prove UE types, effective macros, callees, or object lifetime.
    failure_log = (
        'UE_LOG(LogVulkanRHI, Error, TEXT("CARLA owner cleanup refused: %s"), '
        'ANSI_TO_TCHAR(carla_owner::cleanup_failure_reason('
        'CarlaOwnerGate.snapshot().cleanup_failure))); std::abort();'
    )
    shutdown_prefix = (
        "auto CarlaRetirement = CarlaOwnerGate.retire(); "
        "if (CarlaRetirement.kind() == carla_owner::RetirementKind::AlreadyClosed) { return; } "
        "if (!CarlaRetirement.may_teardown()) { std::abort(); } "
        "if (CarlaRetirement.begin_rhi_device_cleanup() != carla_owner::CleanupStep::Run) { "
        + failure_log + " }"
    )
    destroy_prefix = (
        "auto CarlaRetirement = CarlaOwnerGate.retire(); "
        "if (CarlaRetirement.kind() == carla_owner::RetirementKind::AlreadyClosed) { return; } "
        "if (!CarlaRetirement.may_teardown()) { std::abort(); } "
        "const auto CarlaDeviceStep = CarlaRetirement.begin_device_destruction(); "
        "if (CarlaDeviceStep == carla_owner::CleanupStep::Rejected) { " + failure_log + " } "
        "if (CarlaDeviceStep == carla_owner::CleanupStep::Done) { "
        "if (!CarlaRetirement.finish()) { std::abort(); } return; }"
    )
    expected_shutdown = function(original[PREFIX + "Private/VulkanRHI.cpp"],
                                 "FVulkanDynamicRHI::Shutdown(")
    expected_shutdown = "{ " + compact(shutdown_prefix) + " " + expected_shutdown[2:]
    body_call = compact("Device->Destroy();")
    expected_shutdown = expected_shutdown.replace(
        body_call, compact("CarlaRetirement.end_rhi_device_cleanup();") + " " + body_call
        + " " + compact(
            "if (CarlaRetirement.begin_rhi_tail() != carla_owner::CleanupStep::Run) { std::abort(); }"),
        1)
    expected_shutdown = expected_shutdown[:-1] + compact(
        "CarlaRetirement.end_rhi_tail(); if (!CarlaRetirement.finish()) { std::abort(); } }")
    require(shutdown == expected_shutdown, "enabled Shutdown cleanup stage shape differs")
    expected_destroy = function(original[PREFIX + "Private/VulkanDevice.cpp"], "FVulkanDevice::Destroy(")
    expected_destroy = "{ " + compact(destroy_prefix) + " " + expected_destroy[2:-1] + compact(
        "CarlaRetirement.end_device_destruction(); if (!CarlaRetirement.finish()) { std::abort(); } }")
    require(destroy == expected_destroy, "enabled Destroy cleanup stage shape differs")
    destructor = function(device, "FVulkanDevice::~FVulkanDevice(")
    ordered(destructor, "if (Device != VK_NULL_HANDLE)", "Destroy();")
    require("PrepareForDestroy" not in destructor, "direct destructor route changed")
    for name in ("GetOrCreateComputePipeline", "RHICreateComputePipelineState", "CreateComputePipelineFromShader"):
        declaration = enabled[PREFIX + "Private/VulkanPipeline.h"]
        require(re.search(rf"{name}\([^;\n]*carla_owner::Token& CarlaToken\);", declaration),
                f"token declaration missing: {name}")
    require(sum(value.count('#include "carla_owner_admission.h"') for value in patched.values()) == 3,
            "canonical include relationship changed")


def git(root, *arguments):
    result = subprocess.run(["git", "-C", str(root), *arguments], env=ENV,
                            capture_output=True, text=True, timeout=10)
    require(result.returncode == 0, result.stderr.strip() or "git check failed")
    return result.stdout.strip()


def verify(root=ORIGINAL):
    root = Path(root)
    require(root == ORIGINAL, "only the reviewed ORIGINAL UE root is authorized")
    original, before = read_sources(root)
    patch = PATCH.read_text(encoding="utf-8")
    targets = re.findall(r"^diff --git a/(\S+) b/\S+$", patch, re.M)
    require(set(targets) == set(IDENTITIES) and len(targets) == len(IDENTITIES),
            "patch target set differs from reviewed selected files")
    require("carla_owner_admission.h" in patch and "class Gate" not in patch,
            "patch must reference the canonical header, not embed another implementation")
    require("literal " not in patch and patch.count("GIT binary patch") == 3,
            "only three compact selected-source deltas permitted")
    head = git(root, "rev-parse", "HEAD")
    require(head == "5502950e1644fc3863fbd7274150d36c7ff3523c", "UE HEAD differs")
    git(root, "apply", "--check", str(PATCH))
    with tempfile.TemporaryDirectory(prefix="carla-owner-hook-check-") as directory:
        selected = Path(directory)
        for relative, text in original.items():
            path = selected / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        git(selected, "apply", "--check", str(PATCH))
        git(selected, "apply", str(PATCH))
        patched = {relative: (selected / relative).read_text(encoding="utf-8")
                   for relative in original}
        check_hooks(original, patched)
    after_text, after = read_sources(root)
    require(before == after and original == after_text, "ORIGINAL source drifted")
    require(git(root, "rev-parse", "HEAD") == head, "UE HEAD drifted")
    return {
        "status": "OWNER_ADAPTER_PATCH_CHECK_PASS",
        "source_files": len(original), "source_bytes": sum(x[0] for x in IDENTITIES.values()),
        "ue_head": head, "patch_applied_to_original": False,
        "full_ue_build": "UNBUILT", "bridge": "NOT_IMPLEMENTED",
        "profile_enabled": False, "engine_runtime_tested": False,
        "gpu_runtime_tested": False, "carla_runtime_accepted": False,
        "fault_reproduced": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        result = verify()
    except (CheckError, OSError, UnicodeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"owner_adapter_patch: {error}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
