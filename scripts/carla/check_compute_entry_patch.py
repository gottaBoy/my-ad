"""Fixed entry readiness overlay and selected shader-producer evidence."""

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "entry_lifecycle", ROOT / "scripts/carla/check_initgpu_lifecycle_patch.py")
L = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(L)
R, H, G = L.R, L.H, L.R.G
MACRO = "CARLA_COMPUTE_ENTRY_AUTHORITY"
PATCH = ROOT / "scripts/carla/patches/ue-compute-entry-authorization-default-off.patch"
TRAILER = b"# End of selected CARLA compute entry authorization proposal.\n"
PATCH_IDENTITY = (835, "a7b66ab09c1914eb8fea640395a5a6dec3445371dc658e8964dadfb5ce5b8c95")
RC = L.RC
PROOF_IDENTITIES = {
    "Engine/Source/Runtime/RenderCore/Private/RenderResource.cpp":
        (18988, "c7db3d363a50962e35d9db0f80df35b8be1c3f5c133f40213ae7d040b1f6dc14"),
    "Engine/Source/Runtime/RenderCore/Public/RenderResource.h":
        (19743, "ded6ee1b7d7f46f5e0c1dada098f3812fcab2f7a7508f247d7c1bc9bd1919728"),
    "Engine/Source/Runtime/RenderCore/Public/Shader.h":
        (102106, "8fc0057fadbfc77f01e3e2fd8b55a5d4c11d08998bb390dbbd0ab7efc303da8e"),
    "Engine/Source/Runtime/RenderCore/Private/ShaderResource.cpp":
        (25882, "d2e0d46f0e708df511ac6f751d4662860b80897947817bed6b9ebae07f7966ed"),
    "Engine/Source/Runtime/RenderCore/Private/ShaderCodeLibrary.cpp":
        (161471, "82a14725417252e6de86566ac8d6314b4df32be5c04153db8be597f08daaf8d7"),
}
BASE_ARTIFACTS = (*L.PATCH_INPUTS, (L.PATCH, *L.PATCH_IDENTITY))
require = H.require


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_inputs():
    sources, metadata = {}, {}
    for name, expected in {**R.IDENTITIES, **PROOF_IDENTITIES}.items():
        data, identity = H.read_source(H.ORIGINAL / name)
        require((len(data), digest(data)) == expected, "entry original differs: " + name)
        sources[name], metadata[name] = data.decode(), identity
    return sources, metadata


def raw_class(text, signature):
    start = text.index(signature)
    opening = text.index("{", start)
    depth = 0
    for match in re.finditer(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]',
                             text[opening:], re.S):
        if match.group() == "{":
            depth += 1
        elif match.group() == "}":
            depth -= 1
            if not depth:
                return text[start:opening + match.end()] + ";"
    raise H.CheckError("entry selected class not closed")


def raw_method(text, signature):
    # Class methods may open with an indented brace; keep exact source bytes.
    return raw_class(text, signature)[:-1]


def apply_base(directory, original):
    for name, source in original.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source)
    for index, (patch, size, sha) in enumerate(BASE_ARTIFACTS):
        data, _ = H.read_source(patch)
        require((len(data), digest(data)) == (size, sha), "entry base artifact differs")
        snapshot = directory / f"entry-base-{index}.patch"
        snapshot.write_bytes(data)
        H.git(directory, "apply", "--check", str(snapshot))
        H.git(directory, "apply", str(snapshot))
    return {name: (directory / name).read_text() for name in original}


def propose(base):
    result = dict(base)
    signature = "FVulkanDevice* FVulkanDynamicRHI::GetCarlaComputeDevice("
    definition = (
        f"#ifndef {MACRO}\n#define {MACRO} 0\n#endif\n"
        f"#if {MACRO}\n"
        "#error CARLA compute entry is unapplied: producer, ABI, DSO and final cohort remain unproved\n"
        "#if !CARLA_VULKAN_INIT_LIFECYCLE || !CARLA_COMPUTE_RESOURCE_LIFETIME\n"
        "#error CARLA compute entry requires the reviewed lifecycle and resource inputs\n"
        "#endif\n#endif\n")
    require(result[RC].count(signature) == 1, "entry getter signature differs")
    result[RC] = result[RC].replace(signature, definition + signature, 1)
    anchor = "\tif (Lease.access() != this) { std::abort(); }\n\treturn Device;"
    require(result[RC].count(anchor) == 1, "entry getter body differs")
    result[RC] = result[RC].replace(anchor,
        "\tif (Lease.access() != this) { std::abort(); }\n"
        f"#if {MACRO}\n"
        "\t// A lifetime pin alone does not initialize the Device or its managers.\n"
        "\tif (!Device || Device->CarlaGpuState != FVulkanDevice::ECarlaGpuState::Ready) { std::abort(); }\n"
        "#endif\n\treturn Device;", 1)
    return result


def check(base, treated):
    require(set(base) == set(treated), "entry selected file set differs")
    expected = propose(base)
    for name in base:
        require(G.tokens(H.adapter_branch(treated[name], False, MACRO)) == G.tokens(base[name]),
                "entry default-disabled differs: " + name)
        require(G.tokens(treated[name]) == G.tokens(expected[name]),
                "entry hook differs: " + name)
    G.check_first_include(treated[RC], "VulkanRHIPrivate.h")


def apply_entry(directory):
    data, _ = H.read_source(PATCH)
    require(len(data) <= 16 * 1024 and data.endswith(b"\n\n" + TRAILER),
            "entry artifact framing differs")
    text = data.decode("ascii")
    require(re.findall(r"^diff --git a/(\S+) b/(\S+)$", text, re.M) == [(RC, RC)] and
            text.count("GIT binary patch\n") == 1 and
            "literal " not in text, "entry artifact target/form differs")
    require((len(data), digest(data)) == PATCH_IDENTITY, "entry artifact identity differs")
    snapshot = directory / "entry-overlay.patch"
    snapshot.write_bytes(data)
    H.git(directory, "apply", "--check", str(snapshot))
    H.git(directory, "apply", str(snapshot))
    return {"bytes": len(data), "sha256": digest(data)}


def producer_evidence(source):
    prefix = "Engine/Source/Runtime/RenderCore/"
    resource_header = source[prefix + "Public/RenderResource.h"]
    shader_header = source[prefix + "Public/Shader.h"]
    shader_source = source[prefix + "Private/ShaderResource.cpp"]
    library_source = source[prefix + "Private/ShaderCodeLibrary.cpp"]
    resource_source = source[prefix + "Private/RenderResource.cpp"]
    base_init = re.search(r"virtual void InitRHI\(FRHICommandListBase& RHICmdList\) \{\}", resource_header)
    require(base_init is not None, "base InitRHI is no longer the selected empty implementation")
    for signature in ("class FShaderMapResource : public FRenderResource",
                      "class FShaderMapResource_InlineCode : public FShaderMapResource"):
        body = raw_class(shader_header, signature)
        require("InitRHI" not in G.tokens(body), "selected shader class overrides InitRHI")
    shared = raw_class(library_source, "class FShaderMapResource_SharedCode final : public FShaderMapResource")
    require("InitRHI" not in G.tokens(shared), "selected SharedCode class overrides InitRHI")
    definitions = {
        "InitPreRHIResources": L.raw_function(resource_source, "void FRenderResource::InitPreRHIResources("),
        "InitResource": L.raw_function(resource_source, "void FRenderResource::InitResource("),
        "BeginCreateAllShaders": L.raw_function(shader_source, "void FShaderMapResource::BeginCreateAllShaders("),
        "GetShader": raw_method(shader_header, "\tinline FRHIShader* GetShader("),
        "CreateShaderOrCrash": L.raw_function(shader_source, "FRHIShader* FShaderMapResource::CreateShaderOrCrash("),
        "InlineCreate": L.raw_function(shader_source, "FRHIShader* FShaderMapResource_InlineCode::CreateRHIShaderOrCrash("),
        "SharedCreate": L.raw_function(library_source, "FRHIShader* FShaderMapResource_SharedCode::CreateRHIShaderOrCrash("),
        "LibraryGetOrCreate": raw_method(library_source, "\tTRefCountPtr<FRHIShader> GetOrCreateShader("),
        "PreloadPackageMap": raw_method(library_source, "\tvoid PreloadPackageShaderMap("),
    }
    for name, needle in (
        ("InitPreRHIResources", "Resource->InitRHI(RHICmdList);"),
        ("InitResource", "FRenderResourceList::Get(InitPhase).Allocate(this);"),
        ("BeginCreateAllShaders", "Resource->GetShader(ShaderIndex, true /*bRequired*/);"),
        ("GetShader", "Shader = CreateShaderOrCrash(ShaderIndex, bRequired);"),
        ("CreateShaderOrCrash", "CreateRHIShaderOrCrash(ShaderIndex, bRequired)"),
        ("InlineCreate", "case SF_Compute: RHIShader = RHICreateComputeShader(ShaderCodeView, ShaderHash); break;"),
        ("SharedCreate", "LibraryInstance->GetOrCreateShader(LibraryShaderIndex, bRequired)"),
        ("LibraryGetOrCreate", "RHIShader = Library->CreateShader(ShaderIndex, bRequired);"),
        ("PreloadPackageMap", "BeginInitResource(Resource);"),
    ):
        require(needle in definitions[name], "selected producer edge differs: " + name)
    return {"candidate_inherited_InitRHI": "EMPTY_BASE_BODY",
            "SharedCode_inherited_InitRHI": "EMPTY_BASE_BODY",
            "actual_compute_producer": "InlineCode::CreateRHIShaderOrCrash/SF_Compute",
            "prepublication_caller": "UNPROVED",
            "eager_command_resource_lifetime": "CALLER_OWNERSHIP_NOT_CLOSED",
            "SharedCode_library_factory_subclass": "UNPROVED",
            "registry_subclasses_closed": False,
            "function_sha256": {name: digest(text.encode()) for name, text in definitions.items()}}


def verify():
    original, before = read_inputs()
    canonical = L.read_canonical()
    with tempfile.TemporaryDirectory(prefix="carla-entry-selected-") as folder:
        directory = Path(folder)
        base = apply_base(directory, original)
        artifact = apply_entry(directory)
        treated = {name: (directory / name).read_text() for name in original}
        check(base, treated)
        outputs = {name: {"bytes": len(text.encode()), "sha256": digest(text.encode())}
                   for name, text in treated.items() if name == RC}
        producer = producer_evidence(original)
    after, observed = read_inputs()
    require(before == observed and original == after, "entry ORIGINAL drift")
    require(canonical == L.read_canonical(), "entry canonical drift")
    return {"status": "COMPUTE_ENTRY_PATCH_CHECK_PASS", "artifact": artifact,
            "treated": outputs, "producer": producer,
            "original": {name: {"bytes": len(text.encode()), "sha256": digest(text.encode())}
                         for name, text in original.items()},
            "canonical": {name: {"bytes": len(data), "sha256": digest(data)}
                          for name, data in canonical.items()},
            "raw_legacy_getters_covered": False, "bootstrap_supported": False,
            "proposal": "UNAPPLIED", "ue_build": "UNBUILT", "profile_enabled": False,
            "gpu_runtime_tested": False, "engine_runtime_tested": False,
            "carla_runtime_accepted": False}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
