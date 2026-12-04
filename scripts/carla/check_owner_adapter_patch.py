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


def adapter_branch(text, enabled):
    """Select ONLY our named guard; preserve all other UE directives verbatim."""
    text = text.replace(
        f"#ifndef {MACRO}\n#define {MACRO} 0\n#endif\n", "")
    stack, output, active = [], [], True
    for line in text.splitlines(keepends=True):
        directive = re.match(r"\s*#\s*(if|ifdef|ifndef|else|elif|endif)\b(.*)", line)
        if directive:
            kind, argument = directive.groups()
            if kind in ("if", "ifdef", "ifndef"):
                ours = kind == "if" and argument.strip() == MACRO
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


def check_hooks(original, patched):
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
    targets = re.findall(r"^\+\+\+ b/(.+)$", patch, re.M)
    require(set(targets) == set(IDENTITIES) and len(targets) == len(IDENTITIES),
            "patch target set differs from reviewed selected files")
    require("carla_owner_admission.h" in patch and "class Gate" not in patch,
            "patch must reference the canonical header, not embed another implementation")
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
