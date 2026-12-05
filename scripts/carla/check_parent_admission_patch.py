"""Read-only selected RHI hook checks; not a UE compiler or a coverage proof."""

import argparse
import difflib
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
PATCH = ROOT / "scripts/carla/patches/ue-rhi-parent-admission-default-off.patch"
ORIGINAL = Path("/home/my/workspace/autodrive/my-ad/third_party/unreal-engine")
PREFIX = "Engine/Source/Runtime/RHI/"
HEADER = PREFIX + "Public/DynamicRHI.h"
DYNAMIC = PREFIX + "Private/DynamicRHI.cpp"
PSC = PREFIX + "Private/PipelineStateCache.cpp"
MACRO = "CARLA_RHI_PARENT_ADMISSION"
IDENTITIES = {
    HEADER: (67725, "9e47fb56ce09392c6de43059439f90396bd912f994fb7af342c0d95f7bf1d2a9"),
    DYNAMIC: (34272, "bbae01d79f0474b1eac43b7164b94b8c062e19b9492c1305263b59d1850a5b5f"),
    PSC: (149906, "c79572ec0223dfb780426217bb879a02783deec8b7b4578c16a8997e19a8e5a3"),
}
# Reuse bounded, no-follow source reads and the limited lexer, not owner hooks.
SPEC = importlib.util.spec_from_file_location(
    "carla_parent_source_helpers", ROOT / "scripts/carla/check_owner_adapter_patch.py")
HELPER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HELPER)
CheckError = HELPER.CheckError
require = HELPER.require
git = HELPER.git


def tokens(text):
    # Recognize strings before comments so URLs inside TEXT("...") survive.
    pattern = (
        r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*.*?\*/|'
        r"[A-Za-z_]\w*|\d+|->|::|&&|\|\||!=|==|<=|>=|[^\s]"
    )
    return [match.group() for match in re.finditer(pattern, text, re.S)
            if not match.group().startswith(("//", "/*"))]

def check_first_include(text, expected):
    # UBT's metadata check sees textual includes, including #if 0 branches.
    uncommented = re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.S)
    first = re.search(r'^\s*#\s*include\s*[<"]([^>"\n]+)[>"]', uncommented, re.M)
    require(first is not None and first.group(1) == expected,
            f"first textual include must be {expected}")


def read_sources(root):
    result, identities = {}, {}
    for relative, (size, digest) in IDENTITIES.items():
        data, identity = HELPER.read_source(root / relative)
        require(len(data) == size and hashlib.sha256(data).hexdigest() == digest,
                f"reviewed source identity differs: {relative}")
        result[relative] = data.decode("utf-8")
        identities[relative] = identity
    return result, identities


def guard(body):
    return f"#if {MACRO}\n{body}\n#endif\n"


def choose(enabled, disabled):
    return f"#if {MACRO}\n{enabled}\n#else\n{disabled}\n#endif"


def replace(text, old, new, count=1):
    require(text.count(old) == count, f"reviewed source anchor differs: {old[:100]}")
    return text.replace(old, new)


def add_parameter(text, signature, argument, *, default=False):
    require(text.count(signature) == 1, f"parameter anchor differs: {signature}")
    name = f"const FCarlaComputeParent& {argument}".rstrip()
    if default:
        name += " = {}"
    return text.replace(signature, signature[:-1] + "\n" + guard(", " + name) + ")")


def propose(original):
    """Exact reviewed insertions used to check the UNAPPLIED artifact's shape."""
    require(set(original) == set(IDENTITIES), "selected file set differs")
    result = dict(original)
    header = result[HEADER]
    header = replace(header, "#pragma once\n", "#pragma once\n\n"
        f"#ifndef {MACRO}\n#define {MACRO} 0\n#endif\n" + guard(
        "#error CARLA parent admission cannot be enabled: producer coverage, partial init, owner cleanup, actual worker join, callback and build gates remain unproved\n"
        '#include "carla_parent_admission.h"'))
    declaration = "extern RHI_API FDynamicRHI* GDynamicRHI;"
    header = replace(header, declaration, declaration + "\n\n" + guard(
        "extern RHI_API carla_parent::Controller<FDynamicRHI> GCarlaRHIParents;\n"
        "using FCarlaComputeParent = std::shared_ptr<carla_parent::Permit<FDynamicRHI>>;\n"
        "FORCEINLINE FCarlaComputeParent CarlaEnrollComputeParent()\n"
        "{\n"
        "\tif (GUsingNullRHI) { return {}; }\n"
        "\tauto Parent = std::make_shared<carla_parent::Permit<FDynamicRHI>>(GCarlaRHIParents.enroll());\n"
        "\tif (!*Parent) { std::abort(); }\n"
        "\treturn Parent;\n"
        "}"))
    signature = "FORCEINLINE FComputePipelineStateRHIRef RHICreateComputePipelineState(FRHIComputeShader* ComputeShader)"
    header = replace(header, signature, guard(
        "FORCEINLINE FComputePipelineStateRHIRef RHICreateComputePipelineState(FRHIComputeShader* ComputeShader, carla_parent::Permit<FDynamicRHI>& Parent)\n"
        "{\n"
        "\tFDynamicRHI* ProtectedRHI = Parent.access();\n"
        "\tFDynamicRHI* PublishedRHI = GDynamicRHI;\n"
        "\tif (PublishedRHI != ProtectedRHI) { std::abort(); }\n"
        "\tLLM_SCOPE(ELLMTag::Shaders);\n"
        "\tFComputePipelineStateRHIRef Result = PublishedRHI->RHICreateComputePipelineState(ComputeShader);\n"
        "\tParent.result_ready();\n"
        "\treturn Result;\n"
        "}") + "\n" + signature)
    old = signature + "\n{\n\tLLM_SCOPE(ELLMTag::Shaders);\n\treturn GDynamicRHI->RHICreateComputePipelineState(ComputeShader);\n}"
    new = signature + "\n{\n" + choose(
        "\t// NullRHI keeps its existing process lifetime and is not adopted here.\n"
        "\tif (GUsingNullRHI)\n\t{\n"
        "\t\tLLM_SCOPE(ELLMTag::Shaders);\n"
        "\t\treturn GDynamicRHI->RHICreateComputePipelineState(ComputeShader);\n\t}\n"
        "\tauto Parent = GCarlaRHIParents.enroll();\n"
        "\tif (!Parent) { std::abort(); }\n"
        "\tFComputePipelineStateRHIRef Result = RHICreateComputePipelineState(ComputeShader, Parent);\n"
        "\tParent.consume();\n"
        "\tParent.scheduling_complete();\n"
        "\treturn Result;",
        "\tLLM_SCOPE(ELLMTag::Shaders);\n\treturn GDynamicRHI->RHICreateComputePipelineState(ComputeShader);"
    ) + "\n}"
    result[HEADER] = replace(header, old, new)

    dynamic = result[DYNAMIC]
    dynamic = replace(dynamic, "FDynamicRHI* GDynamicRHI = NULL;",
        "FDynamicRHI* GDynamicRHI = NULL;\n" + guard(
        "carla_parent::Controller<FDynamicRHI> GCarlaRHIParents;"))
    dynamic = replace(dynamic, "\tGDynamicRHI = DynamicRHIModule->CreateRHI();",
        guard("\t// NullRHI is not physically deleted by RHIExit. Do not transfer its ownership.\n"
              "\tif (GCarlaRHIParents.snapshot().lifecycle != carla_parent::Lifecycle::Empty) { std::abort(); }")
        + "\tGDynamicRHI = DynamicRHIModule->CreateRHI();")
    dynamic = replace(dynamic, "\t\t\tGDynamicRHI = PlatformCreateDynamicRHI();",
        guard("\t\t\t// Serialized initialization only. Compute entry during Init is unsupported.\n"
              "\t\t\tconst auto CarlaPublicationState = GCarlaRHIParents.snapshot().lifecycle;\n"
              "\t\t\tif (CarlaPublicationState != carla_parent::Lifecycle::Empty && CarlaPublicationState != carla_parent::Lifecycle::Deleted) { std::abort(); }")
        + "\t\t\tGDynamicRHI = PlatformCreateDynamicRHI();")
    dynamic = replace(dynamic, "\t\t\t\tcheck(GIsRHIInitialized);",
        "\t\t\t\tcheck(GIsRHIInitialized);\n" + guard(
        "\t\t\t\tif (!GIsRHIInitialized) { std::abort(); }\n"
        "\t\t\t\tstd::unique_ptr<FDynamicRHI> CarlaRhiOwnership(GDynamicRHI);\n"
        "\t\t\t\tif (!GCarlaRHIParents.publish(CarlaRhiOwnership)) { std::abort(); }"))
    old = "void RHIExit()\n{\n\tif (!GUsingNullRHI && GDynamicRHI != NULL)"
    new = "void RHIExit()\n{\n" + guard(
        "\t// Close scheduling before any PSO drain; retained parents remain authorized.\n"
        "\tconst auto CarlaPublication = GCarlaRHIParents.key();\n"
        "\tauto CarlaRetirement = GCarlaRHIParents.retire(CarlaPublication);\n"
        "\tif (CarlaRetirement.kind() == carla_parent::RetirementKind::AlreadyDeleted) { return; }\n"
        "\tif (CarlaRetirement.kind() != carla_parent::RetirementKind::Leader && CarlaRetirement.kind() != carla_parent::RetirementKind::NotPublished) { std::abort(); }\n"
        "\tif (!GUsingNullRHI && CarlaRetirement.kind() == carla_parent::RetirementKind::NotPublished && GDynamicRHI != NULL) { std::abort(); }"
    ) + choose(
        "\tif (!GUsingNullRHI && CarlaRetirement.kind() == carla_parent::RetirementKind::Leader)",
        "\tif (!GUsingNullRHI && GDynamicRHI != NULL)")
    dynamic = replace(dynamic, old, new)
    dynamic = replace(dynamic, "\t\t// Clean up all cached pipelines",
        guard("\t\tif (!CarlaRetirement.drain_scheduling()) { std::abort(); }") +
        "\t\t// Clean up all cached pipelines")
    dynamic = replace(dynamic, "\t\tGDynamicRHI->Shutdown();\n\t\tdelete GDynamicRHI;",
        choose(
        "\t\t// PSO containers and existing flushes have returned before this wait.\n"
        "\t\tif (!CarlaRetirement.drain()) { std::abort(); }\n"
        "\t\tFDynamicRHI* CarlaRetiringRHI = CarlaRetirement.owner();\n"
        "\t\tif (GDynamicRHI != CarlaRetiringRHI) { std::abort(); }\n"
        "\t\t// Composition requires inner owner retirement and actual worker join here.\n"
        "\t\tCarlaRetiringRHI->Shutdown();\n"
        "\t\tif (!CarlaRetirement.cleanup_complete(true) || !CarlaRetirement.destroy()) { std::abort(); }",
        "\t\tGDynamicRHI->Shutdown();\n\t\tdelete GDynamicRHI;"))
    result[DYNAMIC] = dynamic

    psc = result[PSC]
    psc = replace(psc, '#include "PipelineStateCache.h"',
        '#include "PipelineStateCache.h"\n' +
        f"#ifndef {MACRO}\n#define {MACRO} 0\n#endif\n" +
        guard('#include "DynamicRHI.h"'))
    psc = add_parameter(psc,
        "FPSOPrecacheRequestResult TryAddNewState(const TPrecachedPSOInitializer& Initializer, const FString& PSOCompilationEventName, bool bDoAsyncCompile)",
        "CarlaParent", default=True)
    # Both early exits mean that this new parent scheduled no work.
    old = "\t\t\t\treturn Result;\n\t\t\t}\n"
    # Restrict the mutation to the reviewed template's function region.
    start = psc.index("\tFPSOPrecacheRequestResult TryAddNewState(")
    end = psc.index("\n\t\tTPrecachePipelineCacheDerived::OnNewPipelineStateCreated", start)
    region = psc[start:end]
    region = replace(region, old, guard("\t\t\t\tif (CarlaParent) { CarlaParent->not_scheduled(); }") + old, 2)
    psc = psc[:start] + region + psc[end:]
    old = "TPrecachePipelineCacheDerived::OnNewPipelineStateCreated(Initializer, NewPipelineState, PSOCompilationEventName, bDoAsyncCompile);"
    psc = replace(psc, old, old[:-2] + "\n" + guard(", CarlaParent") + ");")
    for signature in (
        "static void OnNewPipelineStateCreated(const FPrecacheComputeInitializer& ComputeInitializer, FComputePipelineState* NewComputePipelineState, const FString& PSOCompilationEventName, bool bDoAsyncCompile)",
        "static void OnNewPipelineStateCreated(const FGraphicsPipelineStateInitializer& Initializer, FGraphicsPipelineState* NewGraphicsPipelineState, const FString& PSOCompilationEventName, bool bDoAsyncCompile)",
    ):
        psc = add_parameter(psc, signature, "CarlaParent")
    psc = replace(psc, "class FCompilePipelineStateTask\n{\npublic:",
        "class FCompilePipelineStateTask\n{\npublic:\n" + guard(
        "\t// Declared first, released last, after initializer/shader scope cleanup.\n"
        "\tFCarlaComputeParent CarlaParent;"))
    psc = replace(psc,
        "\t\tconst FPSOCompilationDebugData& InPSOCompilationDebugData)",
        "\t\tconst FPSOCompilationDebugData& InPSOCompilationDebugData\n" +
        guard(", const FCarlaComputeParent& InCarlaParent = {}") + "\t\t)")
    constructor_tail = guard(", const FCarlaComputeParent& InCarlaParent = {}") + "\t\t)\n"
    psc = replace(psc, constructor_tail + "\t\t: Pipeline(InPipeline)",
        constructor_tail + choose(
            "\t\t: CarlaParent(InCarlaParent), Pipeline(InPipeline)", "\t\t: Pipeline(InPipeline)"))
    psc = replace(psc,
        "ComputePipeline->RHIPipeline = RHICreateComputePipelineState(ComputePipeline->ComputeShader);",
        choose(
        "\t\t\t\tif (CarlaParent) { ComputePipeline->RHIPipeline = RHICreateComputePipelineState(ComputePipeline->ComputeShader, *CarlaParent); }\n"
        "\t\t\t\telse if (GUsingNullRHI) { ComputePipeline->RHIPipeline = RHICreateComputePipelineState(ComputePipeline->ComputeShader); }\n"
        "\t\t\t\telse { std::abort(); }",
        "\t\t\t\tComputePipeline->RHIPipeline = RHICreateComputePipelineState(ComputePipeline->ComputeShader);"))
    psc = replace(psc, "\t\t// We kicked a task: the event really should be there",
        guard("\t\tif (CarlaParent) { CarlaParent->consume(); }") +
        "\t\t// We kicked a task: the event really should be there")
    internal = "static void InternalCreateComputePipelineState(FRHIComputeShader* ComputeShader, bool bDoAsyncCompile, bool bFromPSOFileCache, EPSOPrecacheResult PSOPrecacheResult, FComputePipelineState* CachedState, const FPSOCompilationDebugData& PSOCompilationDebugData, bool bInImmediateCmdList)"
    psc = add_parameter(psc, internal, "CarlaParent")
    psc = replace(psc,
        "ConstructAndDispatchWhenReady(CachedState, GraphicsPipelineStateInitializer, PSOPrecacheResult, bInImmediateCmdList, PSOCompilationDebugData);",
        "ConstructAndDispatchWhenReady(CachedState, GraphicsPipelineStateInitializer, PSOPrecacheResult, bInImmediateCmdList, PSOCompilationDebugData\n" +
        guard(", CarlaParent") + ");")
    psc = replace(psc, "\t\tCachedState->RHIPipeline = RHICreateComputePipelineState(ComputeShader);",
        choose("\t\tif (CarlaParent) { CachedState->RHIPipeline = RHICreateComputePipelineState(ComputeShader, *CarlaParent); }\n"
               "\t\telse if (GUsingNullRHI) { CachedState->RHIPipeline = RHICreateComputePipelineState(ComputeShader); }\n"
               "\t\telse { std::abort(); }",
               "\t\tCachedState->RHIPipeline = RHICreateComputePipelineState(ComputeShader);"))
    psc = replace(psc,
        "\t\t\tHandlePipelineCreationFailure(ComputeShader, bFromPSOFileCache);\n\t\t}\n",
        "\t\t\tHandlePipelineCreationFailure(ComputeShader, bFromPSOFileCache);\n\t\t}\n" +
        guard("\t\tif (CarlaParent) { CarlaParent->consume(); }"))
    signature = "FComputePipelineState* PipelineStateCache::GetAndOrCreateComputePipelineState(FRHIComputeCommandList& RHICmdList, FRHIComputeShader* ComputeShader, bool bFromFileCache)\n{"
    psc = replace(psc, signature, signature + "\n" + guard(
        "\tFCarlaComputeParent CarlaParent = CarlaEnrollComputeParent();"))
    psc = replace(psc,
        "InternalCreateComputePipelineState(ComputeShader, DoAsyncCompile, bFromFileCache, PSOPrecacheResult, OutCachedState, PSOCompilationDebugData, RHICmdList.IsImmediate());",
        "InternalCreateComputePipelineState(ComputeShader, DoAsyncCompile, bFromFileCache, PSOPrecacheResult, OutCachedState, PSOCompilationDebugData, RHICmdList.IsImmediate()\n" +
        guard(", CarlaParent") + ");")
    start = psc.index(signature)
    end = psc.index("\ninline void ValidateWorkGraphPipelineStateInitializer", start)
    region = psc[start:end]
    region = replace(region, "\t// return the state pointer",
        guard("\tif (CarlaParent)\n\t{\n"
              "\t\tif (bWasFound) { CarlaParent->not_scheduled(); }\n"
              "\t\tCarlaParent->scheduling_complete();\n\t}") +
        "\t// return the state pointer")
    psc = psc[:start] + region + psc[end:]
    psc = add_parameter(psc,
        "FPSOPrecacheRequestResult PrecacheComputePipelineState(FRHIComputeShader* ComputeShader, const TCHAR* Name, bool bForcePrecache)",
        "CarlaParent")
    member_signature = "FPSOPrecacheRequestResult FPrecacheComputePipelineCache::PrecacheComputePipelineState(FRHIComputeShader* ComputeShader, const TCHAR* Name, bool bForcePrecache)"
    psc = add_parameter(psc, member_signature, "CarlaParent")
    start = psc.index(member_signature[:-1])
    end = psc.index("\nvoid FPrecacheComputePipelineCache::OnNewPipelineStateCreated(", start)
    region = psc[start:end]
    region = replace(region, "\t\treturn Result;",
        guard("\t\tif (CarlaParent) { CarlaParent->not_scheduled(); }") +
        "\t\treturn Result;", 2)
    region = replace(region, "\treturn TryAddNewState(PrecacheComputeInitializer, Name, bDoAsyncCompile);",
        "\treturn TryAddNewState(PrecacheComputeInitializer, Name, bDoAsyncCompile\n" +
        guard(", CarlaParent") + ");")
    psc = psc[:start] + region + psc[end:]
    psc = replace(psc,
        "\treturn GPrecacheComputePipelineCache->PrecacheComputePipelineState(ComputeShader, Name, bForcePrecache);",
        choose(
        "\tFCarlaComputeParent CarlaParent = CarlaEnrollComputeParent();\n"
        "\tauto CarlaResult = GPrecacheComputePipelineCache->PrecacheComputePipelineState(ComputeShader, Name, bForcePrecache, CarlaParent);\n"
        "\tif (CarlaParent) { CarlaParent->scheduling_complete(); }\n"
        "\treturn CarlaResult;",
        "\treturn GPrecacheComputePipelineCache->PrecacheComputePipelineState(ComputeShader, Name, bForcePrecache);"))
    compute_signature = "void FPrecacheComputePipelineCache::OnNewPipelineStateCreated(const FPrecacheComputeInitializer& ComputeInitializer, FComputePipelineState* CachedState, const FString& PSOCompilationEventName, bool bDoAsyncCompile)"
    psc = add_parameter(psc, compute_signature, "CarlaParent")
    graphics_signature = "void FPrecacheGraphicsPipelineCache::OnNewPipelineStateCreated(const FGraphicsPipelineStateInitializer & Initializer, FGraphicsPipelineState * NewGraphicsPipelineState, const FString& PSOCompilationEventName, bool bDoAsyncCompile)"
    psc = add_parameter(psc, graphics_signature, "")  # Graphics remains uncovered.
    psc = replace(psc,
        "ConstructAndDispatchWhenReady(CachedState, GraphicsPipelineStateInitializer, EPSOPrecacheResult::Active, false, PSOCompilationDebugData);",
        "ConstructAndDispatchWhenReady(CachedState, GraphicsPipelineStateInitializer, EPSOPrecacheResult::Active, false, PSOCompilationDebugData\n" +
        guard(", CarlaParent") + ");")
    psc = replace(psc,
        "MakeUnique<FCompilePipelineStateTask>(CachedState, GraphicsPipelineStateInitializer, EPSOPrecacheResult::Active, false, PSOCompilationDebugData);",
        "MakeUnique<FCompilePipelineStateTask>(CachedState, GraphicsPipelineStateInitializer, EPSOPrecacheResult::Active, false, PSOCompilationDebugData\n" +
        guard(", CarlaParent") + ");")
    psc = replace(psc,
        "\t\tCachedState->RHIPipeline = RHICreateComputePipelineState(CachedState->ComputeShader);",
        choose("\t\tif (CarlaParent) { CachedState->RHIPipeline = RHICreateComputePipelineState(CachedState->ComputeShader, *CarlaParent); }\n"
               "\t\telse if (GUsingNullRHI) { CachedState->RHIPipeline = RHICreateComputePipelineState(CachedState->ComputeShader); }\n"
               "\t\telse { std::abort(); }",
               "\t\tCachedState->RHIPipeline = RHICreateComputePipelineState(CachedState->ComputeShader);"))
    psc = replace(psc,
        "\t\tGPrecacheComputePipelineCache->PrecacheFinished(ComputeInitializer, CachedState->RHIPipeline != nullptr);",
        "\t\tGPrecacheComputePipelineCache->PrecacheFinished(ComputeInitializer, CachedState->RHIPipeline != nullptr);\n" +
        guard("\t\tif (CarlaParent) { CarlaParent->consume(); }"))
    result[PSC] = psc
    return result


def branch(text, enabled):
    # Reuse the existing guard-only selector with this independent macro.
    return HELPER.adapter_branch(text.replace(MACRO, HELPER.MACRO), enabled)


def check_hooks(original, patched):
    require(set(original) == set(patched) == set(IDENTITIES), "patch file set differs")
    check_first_include(patched[PSC], "PipelineStateCache.h")
    check_first_include(patched[DYNAMIC], "DynamicRHI.h")
    expected = propose(original)
    for name in original:
        require(tokens(branch(patched[name], False)) == tokens(original[name]),
                f"default-disabled tokens changed: {name}")
        require(tokens(patched[name]) == tokens(expected[name]),
                f"selected hook shape differs: {name}")
    require(f"#define {MACRO} 0" in patched[HEADER], "default off missing")
    require("#error CARLA parent admission cannot be enabled:" in patched[HEADER],
            "unconditional enabled compile stop missing")
    require(sum(text.count('#include "carla_parent_admission.h"')
                for text in patched.values()) == 1, "canonical include differs")


def patch_text(original):
    proposed = propose(original)
    return "".join("".join(difflib.unified_diff(
        original[name].splitlines(keepends=True), proposed[name].splitlines(keepends=True),
        fromfile="a/" + name, tofile="b/" + name)) for name in IDENTITIES)


def verify(root=ORIGINAL):
    require(Path(root) == ORIGINAL, "only reviewed ORIGINAL is authorized")
    original, before = read_sources(ORIGINAL)
    text = PATCH.read_text(encoding="utf-8")
    targets = re.findall(r"^\+\+\+ b/(.+)$", text, re.M)
    require(len(targets) == len(IDENTITIES) and set(targets) == set(IDENTITIES),
            "patch targets differ")
    head = git(ORIGINAL, "rev-parse", "HEAD")
    require(head == "5502950e1644fc3863fbd7274150d36c7ff3523c", "UE HEAD differs")
    git(ORIGINAL, "apply", "--check", str(PATCH))
    with tempfile.TemporaryDirectory(prefix="carla-parent-selected-") as directory:
        selected = Path(directory)
        for name, source in original.items():
            target = selected / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source, encoding="utf-8")
        git(selected, "apply", str(PATCH))
        patched = {name: (selected / name).read_text(encoding="utf-8") for name in original}
        check_hooks(original, patched)
    after_source, after = read_sources(ORIGINAL)
    require(before == after and original == after_source, "ORIGINAL drifted")
    require(git(ORIGINAL, "rev-parse", "HEAD") == head, "UE HEAD drifted")
    return {
        "status": "PARENT_ADMISSION_PATCH_CHECK_PASS",
        "source_files": len(IDENTITIES), "source_bytes": sum(x[0] for x in IDENTITIES.values()),
        "coverage": "PARTIAL", "patch_applied_to_original": False,
        "full_ue_build": "UNBUILT", "bridge": "NOT_IMPLEMENTED",
        "profile_enabled": False, "engine_runtime_tested": False,
        "gpu_runtime_tested": False, "carla_runtime_accepted": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        result = verify()
    except (ValueError, OSError, UnicodeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"parent_admission_patch: {error}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
