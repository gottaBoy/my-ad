"""Frozen compile-only input catalog; no CLI or import-time filesystem access."""

import hashlib
import json
import os
from pathlib import Path
import stat


PROFILE = "ue-gbh-compile-only-20261205"
SOURCE_COMMIT = "866f4c431ff3af6ef715850aa0c086093d5fed98"
CATALOG_NAME = "ue-compile-only-20261205.json"
EFFECTIVE_MANIFEST_PATH = "compile-input-manifest.jsonl"
OVERLAY_PATH = "compile-overlay.json"
CATALOG_BYTES = 18615
CATALOG_SHA256 = "5663a1a99c2dfde4add82b480fae6cec7e39fd38d2b2f97d7be0c6633427d4ba"
CATALOG_CONTENT_SHA256 = "fba0abea2fa7cdb24fff3dfde2f3dded7cf7c32815e66384367d9559576d12ec"
MAX_CATALOG_BYTES = 128 * 1024
EXPECTED_MACROS = {
    "CARLA_UE_COMPILE_ONLY_20261205": "1",
    "CARLA_RHI_PARENT_ADMISSION": "1",
    "CARLA_VULKAN_DEBUG_CALLBACK_STATE": "1",
    "CARLA_VULKAN_OWNER_ADAPTER": "1",
    "CARLA_VULKAN_COMPUTE_SERVICE": "1",
}
RHI = "Engine/Source/Runtime/RHI/"
VULKAN_RHI = "Engine/Source/Runtime/VulkanRHI/"
TARGET_PATH = "Unreal/CarlaUnreal/Source/CarlaUnreal.Target.cs"
SOURCE_PATHS = (
    ("carla", TARGET_PATH),
    *(("ue", RHI + path) for path in (
        "Private/DynamicRHI.cpp", "Private/PipelineStateCache.cpp", "Public/DynamicRHI.h")),
    *(("ue", VULKAN_RHI + path) for path in (
        "Private/VulkanDebug.cpp", "Private/VulkanDevice.cpp", "Private/VulkanDevice.h",
        "Private/VulkanPipeline.cpp", "Private/VulkanPipeline.h", "Private/VulkanRHI.cpp",
        "Public/VulkanDynamicRHI.h")),
)
HEADER_NAMES = (
    "carla_compute_worker.h", "carla_owner_admission.h", "carla_parent_admission.h",
    "carla_ue_compute_context.h", "carla_vulkan_compute_adapter.h",
    "carla_vulkan_debug_callback_state.h",
)
HEADER_PATHS = tuple(("ue", "Engine/Source/" + name) for name in HEADER_NAMES)
OVERLAY_PATHS = tuple(sorted((*SOURCE_PATHS, *HEADER_PATHS)))
SELECTED_TUS = tuple(("ue", path) for path in (
    RHI + "Private/DynamicRHI.cpp", RHI + "Private/PipelineStateCache.cpp",
    VULKAN_RHI + "Private/VulkanRHI.cpp", VULKAN_RHI + "Private/VulkanDevice.cpp",
    VULKAN_RHI + "Private/VulkanPipeline.cpp", VULKAN_RHI + "Private/VulkanDebug.cpp",
))
VULKAN_PREFIX = "Engine/Source/ThirdParty/Vulkan/Include/"
VULKAN_PATHS = tuple(sorted(("ue", VULKAN_PREFIX + name) for name in (
    "vulkan/vulkan_core.h", "vulkan/vk_platform.h",
    "vk_video/vulkan_video_codec_h264std.h", "vk_video/vulkan_video_codec_h264std_encode.h",
    "vk_video/vulkan_video_codec_h265std.h", "vk_video/vulkan_video_codec_h265std_encode.h",
    "vk_video/vulkan_video_codec_h264std_decode.h",
    "vk_video/vulkan_video_codec_h265std_decode.h", "vk_video/vulkan_video_codec_av1std.h",
    "vk_video/vulkan_video_codec_av1std_decode.h", "vk_video/vulkan_video_codecs_common.h",
)))
FIXED_EVIDENCE_PATHS = tuple(sorted((*OVERLAY_PATHS, *VULKAN_PATHS)))
OMISSIONS = (
    {"root": "carla", "path": "Unreal/CarlaUnreal/Intermediate/Build/LinuxArm64",
     "reason": "fixed compile-only target C++ object/PCH/action cache omission"},
    {"root": "ue", "path": "Engine/Intermediate/Build/LinuxArm64",
     "reason": "fixed compile-only target C++ object/PCH/action cache omission"},
)
PATCH_PATHS = (
    "scripts/carla/patches/ue-rhi-parent-admission-default-off.patch",
    "scripts/carla/patches/ue-vulkan-debug-callback-state.patch",
    "scripts/carla/patches/ue-vulkan-owner-admission-default-off.patch",
)
GUARDS = (
    (RHI + "Public/DynamicRHI.h",
     "#error CARLA parent admission cannot be enabled: producer coverage, partial init, owner cleanup, actual worker join, callback and build gates remain unproved\n"),
    (VULKAN_RHI + "Private/VulkanDebug.cpp",
     "#error CARLA callback state cannot be enabled: callback sinks, build/include and owner prerequisites are unproven\n"),
    (VULKAN_RHI + "Public/VulkanDynamicRHI.h",
     "#error CARLA owner adapter cannot be enabled: producer/RHI lifetime, callbacks, failure policy and build profile are unproven\n"),
    (VULKAN_RHI + "Public/VulkanDynamicRHI.h",
     "#error CARLA compute service cannot be enabled: includes, macros, callbacks, build and runtime gates unaccepted\n"),
)
GUARD_PREFIX = b"#if !defined(CARLA_UE_COMPILE_ONLY_20261205) || CARLA_UE_COMPILE_ONLY_20261205 != 1\n"
TARGET_ANCHOR = b'        ExtraModuleNames.Add("CarlaUnreal");\n'
TARGET_INSERTION = (
    b"        BuildEnvironment = TargetBuildEnvironment.Unique;\n"
    b"        GlobalDefinitions.AddRange(new string[] {\n"
    b'            "CARLA_UE_COMPILE_ONLY_20261205=1",\n'
    b'            "CARLA_RHI_PARENT_ADMISSION=1",\n'
    b'            "CARLA_VULKAN_DEBUG_CALLBACK_STATE=1",\n'
    b'            "CARLA_VULKAN_OWNER_ADAPTER=1",\n'
    b'            "CARLA_VULKAN_COMPUTE_SERVICE=1"\n'
    b"        });\n"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def identity(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
            + "\n").encode("ascii")


def _pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "duplicate catalog JSON key")
        result[key] = value
    return result


def _validate(catalog):
    require(type(catalog) is dict and set(catalog) == {
        "schema_version", "profile", "source_commit", "changes", "patches",
        "vulkan_headers", "omissions", "guards", "target_insertion",
    }, "catalog fields differ")
    require(type(catalog["schema_version"]) is int and catalog["schema_version"] == 1,
            "unknown catalog schema")
    require(catalog["profile"] == PROFILE and catalog["source_commit"] == SOURCE_COMMIT,
            "catalog profile/commit differs")
    try:
        digest = hashlib.sha256(_canonical(catalog)).hexdigest()
    except (TypeError, ValueError, RecursionError) as error:
        raise ValueError("invalid catalog content") from error
    require(digest == CATALOG_CONTENT_SHA256, "frozen catalog content differs")
    require(tuple((row["root"], row["path"]) for row in catalog["changes"]) == OVERLAY_PATHS,
            "catalog overlay paths differ")
    require(tuple((row["root"], row["path"]) for row in catalog["vulkan_headers"])
            == VULKAN_PATHS, "catalog Vulkan paths differ")
    return catalog


def load_catalog(path):
    """Bounded no-follow read, including every ancestor, of the one frozen catalog."""
    path = Path(path)
    require(path.is_absolute() and ".." not in path.parts, "catalog path must be absolute")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    parent = os.open("/", flags)
    try:
        for part in path.parts[1:-1]:
            following = os.open(part, flags, dir_fd=parent)
            os.close(parent)
            parent = following
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                     dir_fd=parent)
        try:
            before = os.fstat(fd)
            require(stat.S_ISREG(before.st_mode) and before.st_size <= MAX_CATALOG_BYTES,
                    "catalog is not a bounded regular file")
            data = bytearray()
            while len(data) <= MAX_CATALOG_BYTES:
                block = os.read(fd, min(65536, MAX_CATALOG_BYTES + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
            require(len(data) <= MAX_CATALOG_BYTES, "catalog read bound exceeded")
            def stable(metadata):
                return (metadata.st_dev, metadata.st_ino, metadata.st_mode, metadata.st_size,
                        metadata.st_mtime_ns, metadata.st_ctime_ns)
            require(stable(os.fstat(fd)) == stable(before)
                    and stable(os.stat(path.name, dir_fd=parent, follow_symlinks=False))
                    == stable(before),
                    "catalog drift")
        finally:
            os.close(fd)
    finally:
        os.close(parent)
    try:
        catalog = json.loads(data, object_pairs_hook=_pairs,
                             parse_constant=lambda value: require(False, "nonfinite catalog"))
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ValueError("invalid catalog JSON: " + str(error)) from error
    require(identity(data) == {"bytes": CATALOG_BYTES, "sha256": CATALOG_SHA256},
            "frozen catalog bytes differ")
    return _validate(catalog)


def effective_identities(catalog):
    return {(row["root"], row["path"]): dict(row["effective"])
            for row in _validate(catalog)["changes"]}


def vulkan_identities(catalog):
    return {(row["root"], row["path"]): dict(row["identity"])
            for row in _validate(catalog)["vulkan_headers"]}


def treat_proposals(proposals):
    """The exact four guard wrappers and one target insertion, on selected bytes only."""
    require(set(proposals) == set(SOURCE_PATHS), "selected proposal paths differ")
    result = dict(proposals)
    for path, text in GUARDS:
        key, line = ("ue", path), text.encode("ascii")
        require(result[key].count(line) == 1
                and line in result[key].splitlines(keepends=True), "guard missing/duplicate")
        result[key] = result[key].replace(line, GUARD_PREFIX + line + b"#endif\n", 1)
    key = ("carla", TARGET_PATH)
    data = result[key]
    require(data.count(TARGET_ANCHOR) == 1, "target anchor missing/duplicate")
    require(not any(name.encode("ascii") in data for name in EXPECTED_MACROS)
            and b"BuildEnvironment" not in data and b"GlobalDefinitions" not in data,
            "target definitions/build environment conflict")
    result[key] = data.replace(TARGET_ANCHOR, TARGET_INSERTION + TARGET_ANCHOR, 1)
    return result
