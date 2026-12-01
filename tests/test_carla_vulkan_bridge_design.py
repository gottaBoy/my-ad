"""Static insertion-point assumptions only; no engine, driver or bridge execution."""

import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PRIVATE = Path("Engine/Source/Runtime/VulkanRHI/Private")
SIGNATURE = (
    "FVulkanComputePipeline* "
    "FVulkanPipelineStateCacheManager::CreateComputePipelineFromShader("
)


def code_only(source):
    # Keep offsets stable while excluding anchors inside comments and literals.
    return re.sub(
        r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
        lambda match: " " * len(match[0]), source, flags=re.S,
    )


def close_brace(code, opening):
    depth = 0
    for offset in range(opening, len(code)):
        if code[offset] == "{":
            depth += 1
        elif code[offset] == "}":
            depth -= 1
            if depth == 0:
                return offset
    raise ValueError("unclosed source scope")


def function_body(source, signature):
    code = code_only(source)
    if code.count(signature) != 1:
        raise ValueError("missing or ambiguous compute function")
    opening = code.index("{", code.index(signature) + len(signature))
    return code[opening:close_brace(code, opening) + 1]


def require(code, pattern, label):
    matches = list(re.finditer(pattern, code))
    if len(matches) != 1:
        raise ValueError(f"missing or ambiguous {label}")
    return matches[0]


def covering_scope(code, declaration, use):
    stack = []
    for offset, token in enumerate(code[:declaration]):
        if token == "{":
            stack.append(offset)
        elif token == "}":
            stack.pop()
    if not stack or use >= close_brace(code, stack[-1]):
        raise ValueError("owner scope ends before driver wrapper call")


def check_compute_call(source):
    """Guard the reviewed existing caller shape, not a future implementation."""
    code = function_body(source, SIGNATURE)
    call = require(code, (
        r"Result\s*=\s*CarlaPipelineHistory::CreateComputePipeline\(\s*"
        r"Device->GetInstanceHandle\(\),\s*PipelineCacheShared.Get\(\),\s*"
        r"PipelineInfo,\s*&Pipeline->Pipeline\s*\);"
    ), "same device/cache/input/output call")
    owners = (
        (r"TRefCountPtr<FVulkanShaderModule>\s+ShaderModule\s*=\s*"
         r"Shader->GetOrCreateHandle\(", "module reference"),
        (r"ANSICHAR\s+EntryPoint\[24\];", "entry-point storage"),
        (r"VkPipelineShaderStageRequiredSubgroupSizeCreateInfo\s+"
         r"RequiredSubgroupSizeCreateInfo;", "subgroup storage"),
        (r"FScopedPipelineCache\s+PipelineCacheShared\s*=\s*"
         r"GlobalPSOCache.Get\(EPipelineCacheAccess::Shared\);", "cache guard"),
    )
    for pattern, label in owners:
        owner = require(code, pattern, label)
        if owner.start() >= call.start():
            raise ValueError(f"{label} acquired after call")
        covering_scope(code, owner.start(), call.start())
    inputs = (
        r"ZeroVulkanStruct\(PipelineInfo,\s*"
        r"VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO\);",
        r"PipelineInfo.stage.module\s*=\s*ShaderModule->GetVkShaderModule\(\);",
        r"PipelineInfo.stage.pName\s*=\s*EntryPoint;",
        r"PipelineInfo.layout\s*=\s*Layout->GetPipelineLayout\(\);",
        r"ZeroVulkanStruct\(RequiredSubgroupSizeCreateInfo,\s*"
        r"VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_REQUIRED_SUBGROUP_SIZE_CREATE_INFO\);",
        r"RequiredSubgroupSizeCreateInfo.requiredSubgroupSize\s*=\s*CSHeader.WaveSize;",
        r"PipelineInfo.stage.pNext\s*=\s*&RequiredSubgroupSizeCreateInfo;",
    )
    for pattern in inputs:
        if require(code, pattern, "create input").start() >= call.start():
            raise ValueError("input initialized after call")
    result = require(code, (
        r"CarlaPipelineHistory::Record\(PipelineCacheShared.Get\(\),\s*"
        r"PipelineInfo,\s*true,\s*HistoryCall,\s*Result\);"
    ), "real result record")
    cache = require(code, owners[-1][0], "cache guard")
    covering_scope(code, cache.start(), result.start())
    invalid = require(code, r"Pipeline->SetValid\(false\);", "failure validity")
    returned = require(code, r"return Pipeline;", "pipeline return")
    if not call.start() < result.start() < invalid.start() < returned.start():
        raise ValueError("result handling order changed")
    if not re.search(r"if\s*\(Result\s*!=\s*VK_SUCCESS\)\s*\{[^{}]*"
                     r"Pipeline->SetValid\(false\);", code):
        raise ValueError("non-success must invalidate pipeline")


def check_wrapper(source):
    code = code_only(source)
    signatures = list(re.finditer(r"\bVkResult\s+CreateComputePipeline\(", code))
    if len(signatures) != 2:
        raise ValueError("expected diagnostic and shipping compute wrappers")
    bodies = []
    for match in signatures:
        opening = code.index("{", match.end())
        bodies.append(code[opening:close_brace(code, opening) + 1])
    direct = (
        r"return VulkanRHI::vkCreateComputePipelines\(\s*Device,\s*Cache,\s*"
        r"1,\s*&Info,\s*VULKAN_CPU_ALLOCATOR,\s*Pipeline\);"
    )
    for body in bodies:
        require(body, direct, "unaltered direct device/cache/allocator call")
    diagnostic = bodies[0]
    lock = require(diagnostic, r"FScopeLock\s+Scope\(&GraphicsCreateLock\);",
                   "diagnostic lock")
    cache = require(diagnostic, r"const VkPipelineCache DriverCache\s*=\s*"
                    r"SubmittedCache\(Cache\);", "submitted cache selection")
    allocator = require(diagnostic, r"const VkAllocationCallbacks\* DriverAllocator"
                        r"\s*=\s*VULKAN_CPU_ALLOCATOR;", "original allocator")
    driver = require(diagnostic, (
        r"const VkResult Result\s*=\s*VulkanRHI::vkCreateComputePipelines\(\s*"
        r"Device,\s*DriverCache,\s*1,\s*&Info,\s*DriverAllocator,\s*Pipeline\);"
    ), "real diagnostic driver call")
    returned = require(diagnostic, r"return Result;", "unmodified VkResult")
    if not lock.start() < cache.start() < allocator.start() < driver.start() < returned.start():
        raise ValueError("diagnostic lock/input/result order changed")
    covering_scope(diagnostic, lock.start(), driver.start())


# Minimal synthetic source-shape fixture: not compiled, not bridge code or evidence.
FIXTURE = """\
FVulkanComputePipeline* FVulkanPipelineStateCacheManager::CreateComputePipelineFromShader(FVulkanComputeShader* Shader)
{
    TRefCountPtr<FVulkanShaderModule> ShaderModule = Shader->GetOrCreateHandle(Layout, 0);
    VkComputePipelineCreateInfo PipelineInfo;
    ZeroVulkanStruct(PipelineInfo, VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO);
    PipelineInfo.stage.module = ShaderModule->GetVkShaderModule();
    ANSICHAR EntryPoint[24];
    PipelineInfo.stage.pName = EntryPoint;
    PipelineInfo.layout = Layout->GetPipelineLayout();
    VkPipelineShaderStageRequiredSubgroupSizeCreateInfo RequiredSubgroupSizeCreateInfo;
    if (WaveSize)
    {
        ZeroVulkanStruct(RequiredSubgroupSizeCreateInfo, VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_REQUIRED_SUBGROUP_SIZE_CREATE_INFO);
        RequiredSubgroupSizeCreateInfo.requiredSubgroupSize = CSHeader.WaveSize;
        PipelineInfo.stage.pNext = &RequiredSubgroupSizeCreateInfo;
    }
    {
        FScopedPipelineCache PipelineCacheShared = GlobalPSOCache.Get(EPipelineCacheAccess::Shared);
        Result = CarlaPipelineHistory::CreateComputePipeline(
            Device->GetInstanceHandle(), PipelineCacheShared.Get(), PipelineInfo, &Pipeline->Pipeline);
        CarlaPipelineHistory::Record(PipelineCacheShared.Get(), PipelineInfo, true, HistoryCall, Result);
    }
    if (Result != VK_SUCCESS) { Pipeline->SetValid(false); }
    return Pipeline;
}
"""


class ComputeSourceGuardTest(unittest.TestCase):
    def test_synthetic_shape_is_not_runtime_evidence(self):
        check_compute_call(FIXTURE)

    def test_shortened_lifetimes_are_rejected(self):
        for declaration in (
            "TRefCountPtr<FVulkanShaderModule> ShaderModule = Shader->GetOrCreateHandle(Layout, 0);",
            "ANSICHAR EntryPoint[24];",
            "VkPipelineShaderStageRequiredSubgroupSizeCreateInfo RequiredSubgroupSizeCreateInfo;",
            "FScopedPipelineCache PipelineCacheShared = GlobalPSOCache.Get(EPipelineCacheAccess::Shared);",
        ):
            with self.subTest(declaration=declaration):
                with self.assertRaisesRegex(ValueError, "owner scope"):
                    check_compute_call(FIXTURE.replace(declaration, "{ " + declaration + " }"))

    def test_changed_device_cache_and_output_are_rejected(self):
        for original, changed in (
            ("Device->GetInstanceHandle(), PipelineCacheShared.Get()", "OtherDevice, PipelineCacheShared.Get()"),
            ("Device->GetInstanceHandle(), PipelineCacheShared.Get()", "Device->GetInstanceHandle(), VK_NULL_HANDLE"),
            ("PipelineInfo, &Pipeline->Pipeline);", "OtherInfo, &Pipeline->Pipeline);"),
            ("PipelineInfo, &Pipeline->Pipeline);", "PipelineInfo, &Temporary);"),
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                check_compute_call(FIXTURE.replace(original, changed))

    def test_missing_initialization_subgroup_and_result_handling_are_rejected(self):
        for original, changed in (
            ("ZeroVulkanStruct(PipelineInfo,", "SkipInitialize(PipelineInfo,"),
            ("ZeroVulkanStruct(RequiredSubgroupSizeCreateInfo,", "SkipInitialize(RequiredSubgroupSizeCreateInfo,"),
            ("PipelineInfo.stage.pName = EntryPoint;", "PipelineInfo.stage.pName = OtherEntry;"),
            ("PipelineInfo.stage.pNext = &RequiredSubgroupSizeCreateInfo;", "PipelineInfo.stage.pNext = nullptr;"),
            ("Result != VK_SUCCESS", "Result == VK_SUCCESS"),
            ("true, HistoryCall, Result", "true, HistoryCall, VK_SUCCESS"),
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                check_compute_call(FIXTURE.replace(original, changed))

    def test_comments_or_literals_cannot_satisfy_a_removed_anchor(self):
        anchor = "PipelineInfo.stage.pName = EntryPoint;"
        for replacement in ("// " + anchor, '"' + anchor + '";', "/* " + anchor + " */"):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                check_compute_call(FIXTURE.replace(anchor, replacement))

    def test_explicit_missing_engine_is_an_error_not_a_source_skip(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"CARLA_UE_ROOT": directory}):
                with self.assertRaisesRegex(ValueError, "explicit CARLA_UE_ROOT"):
                    LiveComputeSourceTest.setUpClass()


class LiveComputeSourceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        explicit = os.environ.get("CARLA_UE_ROOT")
        ue_root = Path(explicit) if explicit is not None else ROOT / "third_party/unreal-engine"
        source_path = ue_root / PRIVATE / "VulkanPipeline.cpp"
        if not source_path.is_file():
            if explicit is not None:
                raise ValueError(f"explicit CARLA_UE_ROOT lacks {PRIVATE}/VulkanPipeline.cpp")
            raise unittest.SkipTest("no UE checkout; set CARLA_UE_ROOT for source acceptance")
        cls.source = source_path.read_text(encoding="utf-8")
        cls.header = (ue_root / PRIVATE / "VulkanPipeline.h").read_text(encoding="utf-8")

    def test_original_module_stack_cache_and_result_scopes_are_retained(self):
        check_compute_call(self.source)

    def test_both_wrapper_build_paths_preserve_device_cache_allocator_and_result(self):
        check_wrapper(self.source)

    def test_wrapper_guard_detects_changed_allocator_cache_and_return(self):
        for original, changed in (
            ("VULKAN_CPU_ALLOCATOR, Pipeline", "nullptr, Pipeline"),
            ("Device, Cache, 1, &Info", "Device, VK_NULL_HANDLE, 1, &Info"),
            ("return Result;", "return VK_SUCCESS;"),
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                check_wrapper(self.source.replace(original, changed))

    def test_cache_guard_is_scoped_shared_access_not_exclusive_serialization(self):
        header = code_only(self.header)
        for pattern in (
            r"using\s+FScopedPipelineCache\s*=\s*FScopedRWAccessor<VkPipelineCache>;",
            r"~FScopedRWAccessor\(\)\s*\{\s*bWriteAccess\s*\?\s*"
            r"RWLock.WriteUnlock\(\)\s*:\s*RWLock.ReadUnlock\(\);",
            r"PipelineAccessType\s*==\s*EPipelineCacheAccess::Exclusive",
        ):
            with self.subTest(pattern=pattern):
                self.assertRegex(header, pattern)


class BridgeDesignBoundaryTest(unittest.TestCase):
    def test_plan_requires_owner_sync_failure_and_later_runtime_gates(self):
        text = (ROOT / "docs/carla-vulkan-bridge-design.md").read_text(encoding="utf-8")
        for token in (
            "DESIGN ONLY; no bridge implemented or run",
            "**Source:**", "**CPU ownership:**", "**CPU synchronization:**",
            "**Failure/rollback:**", "**Runtime authorization:**", "**Runtime evidence:**",
        ):
            with self.subTest(token=token):
                self.assertIn(token, text)
        self.assertIn("retain the original `PipelineCacheShared`", text)
        self.assertIn("same-process", text)
        self.assertIn("No process/IPC handle transfer", text)


if __name__ == "__main__":
    unittest.main()
