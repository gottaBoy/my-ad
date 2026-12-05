"""Package a fixed source-only replay probe; never patch or execute UE."""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile

ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = Path("/home/my/workspace/autodrive/my-ad/third_party/unreal-engine")
SPEC = importlib.util.spec_from_file_location(
    "replay_entry_helpers", ROOT / "scripts/carla/check_compute_entry_patch.py")
E = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(E)
L = E.L
H = E.H
RHI = "Engine/Source/Runtime/RHI/"
VK = "Engine/Source/Runtime/VulkanRHI/Private/"
PUBLIC = RHI + "Public/RHIContext.h"
HEADER = RHI + "Public/RHICommandList.h"
COMMAND = RHI + "Private/RHICommandList.cpp"
VULKAN = VK + "VulkanRHI.cpp"
DEVICE = VK + "VulkanDevice.h"
CONTEXT = VK + "VulkanContext.h"
NATIVE = VK + "VulkanCommands.cpp"
IDENTITIES = {
    PUBLIC: (34123, "16ea11b69cb8bd3b5ed12a6a5b347877735a1a260c7b92e9f1694929b9cd3d56"),
    HEADER: (197847, "0d739a0c89bf79f114b2a162d8c631fb7e8df525b1b8b8b9bce7c6f7bd142d06"),
    COMMAND: (79966, "8573b96b8f4a9c80b20722d0c2c07581717368f5fd72b914cb748c6baf6c2a99"),
    VULKAN: (88265, "4f8725d209b81d479d8d8e60e2655710f3e6afb6f7ca840c414bac8f9a5474fd"),
    DEVICE: (17895, "5583d145d9d677d98b3b244f88cc03d019afd81dccb9f1594dd0c9ed5eff7bc1"),
    CONTEXT: (15355, "4885b50ff1226fa96965266dc05d2105b10d08339af65fc797cbb23fe796ca26"),
    NATIVE: (40780, "d38daac1209e78bc287735be538d22906e807a1e09865a04dc3e56e11525af64"),
}
SOURCE_SET_BYTES = 474231
SHOULD_EMIT_PIN = (
    137, "e4af36bfd45cd8f9f55965d1f4daaa11968ee67c7f305f67181f284160322c61")
CLAIMS = {
    "status": "SOURCE_NATIVE_PARTIAL",
    "ue_compiled": False,
    "ue_linked": False,
    "driver_executed": False,
    "gpu_runtime_tested": False,
    "bootstrap_factory_proved": False,
    "uaf_confirmed": False,
}


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_sources():
    """Only the seven fixed paths; reject size drift before reading a body."""
    sources, metadata = {}, {}
    for relative, (size, sha) in IDENTITIES.items():
        path = ORIGINAL / relative
        descriptor = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for part in path.parts[1:-1]:
                child = os.open(
                    part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=descriptor)
                os.close(descriptor)
                descriptor = child
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=descriptor)
            try:
                before = os.fstat(fd)
                require(stat.S_ISREG(before.st_mode) and before.st_size == size,
                        "fixed source type/size differs: " + relative)
                remaining, chunks = size + 1, []
                while remaining:
                    block = os.read(fd, min(65536, remaining))
                    if not block:
                        break
                    remaining -= len(block)
                    chunks.append(block)
                raw = b"".join(chunks)
                identity = H.metadata(before)
                require(identity == H.metadata(os.fstat(fd)),
                        "fixed source changed while read: " + relative)
            finally:
                os.close(fd)
        finally:
            os.close(descriptor)
        require((len(raw), digest(raw)) == (size, sha),
                "fixed source hash differs: " + relative)
        sources[relative], metadata[relative] = raw.decode(), identity
    require(sum(size for size, _ in IDENTITIES.values()) == SOURCE_SET_BYTES,
            "fixed source-set accounting differs")
    return sources, metadata


def selected(sources):
    """Pure extraction using the existing balanced source helper."""
    require(set(sources) == set(IDENTITIES), "selected source set differs")
    for name, expected in IDENTITIES.items():
        raw = sources[name].encode()
        require((len(raw), digest(raw)) == expected, "buffer identity differs: " + name)
    output, pins = {}, {}

    def put(group, label, path, signature, *, class_body=False, text=None):
        source = sources[path] if text is None else text
        body = (E.raw_class(source, signature) if class_body
                else E.raw_method(source, signature)) + "\n"
        start = sources[path].index(body.rstrip("\n"))
        line = sources[path].count("\n", 0, start) + 1
        raw = body.encode()
        pins[label] = {"path": path, "line": line,
                       "bytes": len(raw), "sha256": digest(raw)}
        output.setdefault(group, "")
        output[group] += body
        return body

    field = "class FRHICommandListBase* ExecutingCmdList = nullptr;"
    require(sources[PUBLIC].count(field) == 1, "executing field differs")
    output["replay_context_field.inc"] = "\t" + field + "\n"
    for label, signature in (
        ("context_pipeline", "\tvirtual ERHIPipeline GetPipeline() const"),
        ("mask", "\tvirtual void RHISetGPUMask("),
        ("reader", "\tFRHICommandListBase& GetExecutingCommandList() const"),
        ("setter", "\tvirtual void SetExecutingCommandList("),
    ):
        put("replay_context_methods.inc", label, PUBLIC, signature)
    command_context = sources[PUBLIC][sources[PUBLIC].index(
        "class IRHICommandContext : public IRHIComputeContext"):]
    put("replay_graphics_pipeline.inc", "graphics_pipeline", PUBLIC,
        "\tvirtual ERHIPipeline GetPipeline() const override", text=command_context)
    should = put("replay_should_emit.inc", "should_emit", HEADER,
                 "inline bool IRHIComputeContext::ShouldEmitBreadcrumbs() const")
    require((len(should.encode()), digest(should.encode())) == SHOULD_EMIT_PIN,
            "independently reviewed ShouldEmitBreadcrumbs pin differs")
    put("replay_command_types.inc", "command_base", HEADER,
        "struct FRHICommandBase", class_body=True)
    put("replay_command_types.inc", "lambda_command", HEADER,
        "template <typename RHICmdListType, typename LAMBDA>\n"
        "struct TRHILambdaCommand final :", class_body=True)
    macro = "#define ALLOC_COMMAND(...) new ( AllocCommand(sizeof(__VA_ARGS__), alignof(__VA_ARGS__)) ) __VA_ARGS__"
    require(sources[HEADER].count(macro) == 1, "command allocation macro differs")
    output["replay_command_types.inc"] += macro + "\n"
    for label, signature in (
        ("parallel", "\tbool AllowParallelTranslate() const"),
        ("allocate", "\tFORCEINLINE_DEBUGGABLE void* AllocCommand(int32 AllocSize, int32 Alignment)"),
        ("allocate_typed", "\ttemplate <typename TCmd>\n\tFORCEINLINE void* AllocCommand()"),
        ("enqueue_named", "\ttemplate <typename LAMBDA>\n\tFORCEINLINE_DEBUGGABLE void EnqueueLambda(const TCHAR* LambdaName, LAMBDA&& Lambda)"),
        ("enqueue", "\ttemplate <typename LAMBDA>\n\tFORCEINLINE_DEBUGGABLE void EnqueueLambda(LAMBDA&& Lambda)"),
        ("is_executing", "\tFORCEINLINE bool IsExecuting() const"),
        ("bottom", "\tFORCEINLINE bool IsBottomOfPipe() const"),
        ("top", "\tFORCEINLINE bool IsTopOfPipe() const"),
        ("breadcrumb_begin", "\tFORCEINLINE_DEBUGGABLE void BeginBreadcrumbGPU("),
        ("breadcrumb_end", "\tFORCEINLINE_DEBUGGABLE void EndBreadcrumbGPU("),
    ):
        put("replay_command_methods.inc", label, HEADER, signature)
    compute = sources[HEADER][sources[HEADER].index(
        "class FRHIComputeCommandList : public FRHICommandListBase"):]
    put("replay_command_methods.inc", "compute_view", HEADER,
        "\tstatic inline FRHIComputeCommandList& Get(FRHICommandListBase& RHICmdList)",
        text=compute)
    put("replay_pipeline_command.inc", "pipeline_command", HEADER,
        "\tstruct FActivatePipelineCommand", class_body=True)

    # The iterator implementation is outside this source whitelist. Its typed
    # leaf walks the real Root/Next links; Execute and command destruction stay real.

    for label, signature in (
        ("context_immediate", "\tinline bool IsImmediate() const"),
        ("command_buffer_manager", "\tinline FVulkanCommandBufferManager* GetCommandBufferManager()"),
        ("safe_point", "\tinline bool SafePointSubmit()"),
    ):
        put("replay_vulkan_context_methods.inc", label, CONTEXT, signature)
    put("replay_device_methods.inc", "immediate_context", DEVICE,
        "\tFVulkanCommandListContextImmediate& GetImmediateContext()")
    put("replay_platform_type.inc", "platform_command", NATIVE,
        "struct FVulkanPlatformCommandList :", class_body=True)
    put("replay_platform_type.inc", "platform_traits", NATIVE,
        "template<>\nstruct TVulkanResourceTraits<IRHIPlatformCommandList>",
        class_body=True)
    for label, path, signature in (
        ("switch", COMMAND, "ERHIPipeline FRHICommandListBase::SwitchPipeline("),
        ("activate", COMMAND, "void FRHICommandListBase::ActivatePipelines("),
        ("execute", COMMAND, "void FRHICommandListBase::Execute("),
        ("translate", COMMAND, "void FRHICommandListExecutor::FTranslateState::Translate("),
        ("enqueue_translate", COMMAND, "FRHICommandListExecutor::FTaskPipe* FRHICommandListExecutor::FTranslateState::EnqueueTranslateTask("),
        ("finalize", COMMAND, "FGraphEventRef FRHICommandListExecutor::FTranslateState::Finalize("),
        ("submit", COMMAND, "void FRHICommandListExecutor::FSubmitState::Submit("),
        ("default_context", VULKAN, "IRHICommandContext* FVulkanDynamicRHI::RHIGetDefaultContext("),
        ("native_begin", VULKAN, "\tvoid FVulkanCommandListContext::RHIBeginBreadcrumbGPU("),
        ("native_end", VULKAN, "\tvoid FVulkanCommandListContext::RHIEndBreadcrumbGPU("),
        ("get_context", NATIVE, "IRHIComputeContext* FVulkanDynamicRHI::RHIGetCommandContext("),
        ("native_finalize", NATIVE, "void FVulkanDynamicRHI::RHIFinalizeContext("),
        ("native_submit", NATIVE, "void FVulkanDynamicRHI::RHISubmitCommandLists("),
    ):
        put("replay_bodies.inc", label, path, signature)
    require("delete CmdList;" in output["replay_bodies.inc"] and
            "delete PlatformCmdList;" in output["replay_bodies.inc"] and
            "delete this;" in output["replay_bodies.inc"],
            "selected owning/deletion tail differs")
    return output, pins


def validate_fragments(sources, fragments):
    expected, _ = selected(sources)
    require(fragments == expected, "complete selected fragment bytes differ")


def prepare(directory, sources, metadata):
    """Only a caller-owned temporary directory receives generated copies."""
    fragments, pins = selected(sources)
    canonical = L.read_canonical()
    for name, body in sources.items():
        path = directory / "sources" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    for name, body in fragments.items():
        (directory / name).write_text(body)
    for name, body in canonical.items():
        (directory / name).write_bytes(body)
    manifest = {
        "schema_version": 1, **CLAIMS, "native_executed": False,
        "source_set_bytes": SOURCE_SET_BYTES,
        "source_inputs": {name: {"bytes": size, "sha256": sha,
                                "metadata": metadata[name]}
                          for name, (size, sha) in IDENTITIES.items()},
        "function_pins": pins,
        "fragment_pins": {name: {"bytes": len(body.encode()),
                                 "sha256": digest(body.encode())}
                          for name, body in fragments.items()},
        "canonical_inputs": {name: {"bytes": len(body), "sha256": digest(body)}
                             for name, body in canonical.items()},
        "canonical_shared_marker_mode": 1,
        "source_mutated": False,
    }
    (directory / "source-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n")
    return manifest


def verify_package(directory):
    """Verify generated copies, without another ORIGINAL read."""
    sources = {}
    for name, expected in IDENTITIES.items():
        raw = (directory / "sources" / name).read_bytes()
        require((len(raw), digest(raw)) == expected, "package source differs")
        sources[name] = raw.decode()
    expected, _ = selected(sources)
    actual = {name: (directory / name).read_text() for name in expected}
    validate_fragments(sources, actual)
    for name, expected in L.CANONICAL_INPUTS.items():
        raw = (directory / name).read_bytes()
        require((len(raw), digest(raw)) == expected, "package canonical differs")
    return json.loads((directory / "source-manifest.json").read_text())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    sources, metadata = read_sources()
    directory = Path(tempfile.mkdtemp(prefix="carla-context-replay-package-"))
    manifest = prepare(directory, sources, metadata)
    after, after_metadata = read_sources()
    require(after == sources and after_metadata == metadata, "ORIGINAL drift")
    manifest.update({
        "status": "SOURCE_PACKAGE_ONLY", "directory": str(directory),
        "original_preserved": True,
        "original_body_bytes_this_invocation": 2 * SOURCE_SET_BYTES,
        "task_wide_io_counter": "external execution report; not reset here",
    })
    (directory / "package-result.json").write_text(
        json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
