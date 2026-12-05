#!/usr/bin/env python3
"""Fixed compile-only UBT task and bounded evidence helpers; no runtime probes."""

from __future__ import annotations

from contextlib import contextmanager, ExitStack
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import resource
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import time
from types import SimpleNamespace


GIB = 1024**3
MAX_FILE = 8 * GIB
CONTROL = "control"
DOTNET_FSIZE_PROFILE = "dotnet-fsize-2tib"
COMPILE_ONLY_PROFILE = "ue-gbh-compile-only-20261205"
COMPILE_LINK_PROFILE = "ue-gbh-compile-link-20261205"
PROFILES = (CONTROL, DOTNET_FSIZE_PROFILE, COMPILE_ONLY_PROFILE, COMPILE_LINK_PROFILE)
TREATMENT_PROFILES = (COMPILE_ONLY_PROFILE, COMPILE_LINK_PROFILE)
LINK_HELPER = "ue_final_link_evidence.py"
PRIVATE_HELPER = "ue_private_link_ubt.py"
PRIVATE_CATALOG = "private-link-ubt-20261205.json"
PRIVATE_PATCH = "ue-private-link-ubt-20261205.patch"
DOTNET_ORIGIN_PREFIX = b"CARLA_FIXED_IMAGE_DOTNET_V1 "
COMPILE_HELPERS = ("ue_compile_profile.py", "ue_compile_evidence.py")
COMPILE_CATALOG = "ue-compile-only-20261205.json"
IMAGE_ID = "sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064"
IMAGE_BUILTIN_ROOT = Path("/usr/lib/llvm-18/lib/clang/18/include")
IMAGE_BUILTIN_MANIFEST = "image-builtin-manifest.jsonl"
IMAGE_BUILTIN_COPY = "image-builtins"
BUILTIN_MAX_ENTRIES = 16384
BUILTIN_MAX_FILE = 8 * 1024**2
BUILTIN_MAX_BYTES = 128 * 1024**2
BUILTIN_MAX_MANIFEST = 4 * 1024**2
BUILTIN_MAX_SECONDS = 120
HERE = Path(__file__).absolute().parent
_compile_profile = None
DOTNET_PROCESS_FSIZE = 2199023255552
MAX_LOG = 128 * 1024**2
MAX_JSON = 4 * 1024**2
MAX_ENTRIES = 500_000
MAX_INVENTORY = 256 * 1024**2
MAX_HASH_BYTES = 600 * GIB
MAX_SECONDS = 4 * 60 * 60
SCAN_SECONDS = 1800
SCOPE = dict.fromkeys((
    "engine_runtime_tested", "gpu_runtime_tested", "carla_runtime_accepted",
    "fault_reproduced", "profile_enabled",
), False)
ROOTS = {
    "carla": Path("/workspace/carla"),
    "ue": Path("/workspace/unreal-engine"),
    "cmake_cache": Path("/workspace/cmake-cache"),
}
PROJECT = "Unreal/CarlaUnreal"
BINARY = f"{PROJECT}/Binaries/LinuxArm64/CarlaUnreal"
RECEIPT = BINARY + ".target"
TARGET_INTERMEDIATE = f"{PROJECT}/Intermediate/Build/LinuxArm64"
UBT = "Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.dll"
DOTNET = Path("/usr/share/dotnet/dotnet")
SDK_BIN = (
    "Engine/Extras/ThirdPartyNotUE/SDKs/HostLinux/Linux_x64/"
    "v23_clang-18.1.0-rockylinux8/aarch64-unknown-linux-gnueabi/bin"
)
IMAGE_SDK_TOOLS = (
    "llvm-ar", "llvm-nm", "llvm-objcopy", "llvm-objdump", "llvm-ranlib",
    "llvm-readelf", "llvm-strip", "lld", "ld.lld",
)
UBT_IMAGE_ALIASES = {
    "Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-ar": "/usr/bin/llvm-ar-18",
    "Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-objcopy": "/usr/bin/llvm-objcopy-18",
}
IMAGE_TOOL_LINKS = {
    **{f"{SDK_BIN}/{name}": f"/usr/lib/llvm-18/bin/{name}" for name in IMAGE_SDK_TOOLS},
    **UBT_IMAGE_ALIASES,
}
IMAGE_LINK_INPUTS = (
    "/usr/lib/llvm-18/lib/libc++.a", "/usr/lib/llvm-18/lib/libc++abi.a",
)
IMAGE_LINK_ROOT = Path("/usr/lib/llvm-18/lib")
IMAGE_LINK_MANIFEST = "image-link-input-manifest.jsonl"
IMAGE_LINK_COPY = "image-link-inputs"
CACHE_LIBRARIES = (
    "liblibsqlite3.a", "LibCarla/libcarla-server.a",
    "_deps/zlib-build/libz.a", "_deps/libpng-build/libpng16.a",
    "_deps/rpclib-build/librpc.a",
)
DEFINITIONS = ("Definitions", "Includes", "Libraries", "Options")
EVIDENCE_DIRS = {
    "carla": (TARGET_INTERMEDIATE, f"{PROJECT}/Binaries/LinuxArm64",
              f"{PROJECT}/Plugins/Carla"),
    "ue": ("Engine/Intermediate/Build/LinuxArm64", "Engine/Binaries/DotNET/UnrealBuildTool",
           SDK_BIN),
    "cmake_cache": ("Unreal",),
}
EVIDENCE_SUFFIXES = {
    ".rsp", ".response", ".def", ".h", ".cpp", ".c", ".o", ".obj", ".a",
    ".gch", ".pch", ".d", ".json", ".target", ".modules", ".sh", ".txt", ".dll",
}


def process_fsize(profile: str = CONTROL) -> int:
    if type(profile) is not str or profile not in PROFILES:
        raise ValueError("unknown fixed build profile")
    return DOTNET_PROCESS_FSIZE if profile != CONTROL else MAX_FILE


def monitored_profile(profile: str) -> bool:
    process_fsize(profile)
    return profile != CONTROL


def treatment_profile(profile: str) -> str:
    process_fsize(profile)
    return {
        CONTROL: CONTROL, DOTNET_FSIZE_PROFILE: CONTROL,
        COMPILE_ONLY_PROFILE: COMPILE_ONLY_PROFILE, COMPILE_LINK_PROFILE: COMPILE_ONLY_PROFILE,
    }[profile]


def link_support():
    module, identity = load_fixed_module(HERE / LINK_HELPER, "ue_final_link_evidence")
    if getattr(module, "PROFILE", None) != COMPILE_LINK_PROFILE or not all(
        callable(getattr(module, name, None)) for name in (
            "collect_final_link_evidence", "validate_final_link_evidence", "link_preflight")):
        raise ValueError("fixed final-link helper API differs")
    return module, identity


def private_support():
    module, source = load_fixed_module(HERE / PRIVATE_HELPER, "ue_private_link_ubt")
    catalog = module.catalog_input(HERE / PRIVATE_CATALOG, evidence_api())
    patch = read_bytes(HERE / PRIVATE_PATCH)
    if file_identity(HERE / PRIVATE_PATCH) != catalog["patch"]:
        raise ValueError("fixed private UBT patch bytes differ")
    return module, catalog, patch, {
        PRIVATE_HELPER: source, PRIVATE_CATALOG: file_identity(HERE / PRIVATE_CATALOG),
        PRIVATE_PATCH: file_identity(HERE / PRIVATE_PATCH),
    }


def task_limits(profile: str = CONTROL) -> dict:
    return {"wall_seconds": MAX_SECONDS, "log_bytes_each": MAX_LOG,
            "file_bytes": MAX_FILE, "process_fsize_bytes": process_fsize(profile),
            "jobs": 2, "core_bytes": 0}


def relative_path(value: object) -> str:
    if not isinstance(value, str) or not value or "\0" in value:
        raise ValueError("invalid relative evidence path")
    path = PurePosixPath(value)
    if path.is_absolute() or value != path.as_posix() or any(
        part in ("", ".", "..") for part in value.split("/")
    ):
        raise ValueError("evidence path must be canonical and relative")
    return value


@contextmanager
def directory_fd(path: Path):
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("directory must be absolute without traversal")
    with ExitStack() as stack:
        fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, fd)
        for part in path.parts[1:]:
            fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            stack.callback(os.close, fd)
        yield fd


@contextmanager
def regular_file(path: Path, limit: int = MAX_FILE, owned: bool = True):
    """Open through no-follow ancestors and pin the inode before reading."""
    with directory_fd(path.parent) as parent, ExitStack() as stack:
        pin = os.open(path.name, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent)
        stack.callback(os.close, pin)
        before = os.fstat(pin)
        if not stat.S_ISREG(before.st_mode) or not 0 <= before.st_size <= limit \
                or owned and (before.st_uid != os.geteuid() or before.st_nlink != 1):
            raise ValueError(f"unbounded, shared, or unowned regular file: {path}")
        fd = os.open(f"/proc/self/fd/{pin}", os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            yield stream, before
            after = os.fstat(stream.fileno())
        current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        for key in ("st_dev", "st_ino", "st_size", "st_mode", "st_mtime_ns", "st_ctime_ns"):
            if getattr(before, key) != getattr(after, key) \
                    or getattr(before, key) != getattr(current, key):
                raise ValueError(f"file changed during read: {path}")


def file_identity(path: Path, limit: int = MAX_FILE, owned: bool = True,
                  deadline: float | None = None) -> dict:
    digest = hashlib.sha256()
    deadline = deadline if deadline is not None else time.monotonic() + SCAN_SECONDS
    with regular_file(path, limit, owned) as (stream, metadata):
        length = 0
        while block := stream.read(1024**2):
            if time.monotonic() > deadline:
                raise ValueError("file hash time bound exceeded")
            length += len(block)
            if length > limit:
                raise ValueError("file grew past hash bound")
            digest.update(block)
    if length != metadata.st_size:
        raise ValueError("file size changed during hash")
    return {"bytes": length, "sha256": digest.hexdigest()}


def read_bytes(path: Path, limit: int = MAX_JSON) -> bytes:
    with regular_file(path, limit) as (stream, _):
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("input exceeds byte bound")
    return data


def strict_json(data: bytes) -> dict:
    if len(data) > MAX_JSON:
        raise ValueError("JSON exceeds bound")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON field")
            result[key] = value
        return result
    value = json.loads(data, object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError("JSON must be an object")
    return value


def write_new(path: Path, data: bytes) -> None:
    with directory_fd(path.parent) as parent:
        fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)


def write_json(path: Path, value: dict) -> None:
    write_new(path, (json.dumps(value, indent=2, sort_keys=True) + "\n").encode())


def fixed_command(profile: str = CONTROL, *, private_ubt=False) -> list[str]:
    process_fsize(profile)
    if private_ubt and profile != COMPILE_LINK_PROFILE:
        raise ValueError("private UBT is only available to the fixed final-link execution")
    command = [
        str(DOTNET), str(ROOTS["ue"] / UBT),
        "CarlaUnreal", "LinuxArm64", "Development", "-architecture=arm64",
        f"-project={ROOTS['carla'] / PROJECT}/CarlaUnreal.uproject",
        "-game", "-NoDumpSyms", "-MaxParallelActions=2",
        "-NoUBA", "-NoUBALocal", "-NoXGE", "-NoFASTBuild", "-NoSNDBS",
        "-Verbose", "-Log=/output/ubt.log",
    ]
    if private_ubt:
        command[1] = "/output/private-ubt/bin/UnrealBuildTool.dll"
    return command + (["-NoLink"] if profile == COMPILE_ONLY_PROFILE else [])


def load_fixed_module(path: Path, name: str):
    """Use explicit reviewed neighbors, including under python -I -B -S."""
    identity = file_identity(path, MAX_JSON)
    data = read_bytes(path, MAX_JSON)
    if {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()} != identity:
        raise ValueError(f"fixed compile helper changed before loading: {path.name}")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load fixed compile helper: {path.name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    # Compile the sealed source bytes directly; do not read or write adjacent pyc files.
    try:
        exec(compile(data, str(path), "exec"), module.__dict__)
    except Exception as error:
        sys.modules.pop(name, None)
        raise ValueError(f"cannot load fixed compile helper {path.name}: {error}") from error
    if file_identity(path, MAX_JSON) != identity:
        raise ValueError(f"fixed compile helper changed while loading: {path.name}")
    return module, identity


def compile_profile():
    global _compile_profile
    if _compile_profile is None:
        _compile_profile, _ = load_fixed_module(HERE / COMPILE_HELPERS[0], "ue_compile_profile")
    if getattr(_compile_profile, "PROFILE", None) != COMPILE_ONLY_PROFILE:
        raise ValueError("fixed compile helper profile differs")
    return _compile_profile


def compile_support():
    global _compile_profile
    _compile_profile, profile_identity = load_fixed_module(
        HERE / COMPILE_HELPERS[0], "ue_compile_profile")
    helper = compile_profile()
    evidence, evidence_identity = load_fixed_module(
        HERE / COMPILE_HELPERS[1], "ue_compile_evidence")
    if getattr(helper, "CATALOG_NAME", None) != COMPILE_CATALOG \
            or not all(callable(getattr(helper, name, None)) for name in (
                "load_catalog", "effective_identities", "vulkan_identities")) \
            or not all(callable(getattr(evidence, name, None)) for name in (
                "collect_selected_evidence", "validate_selected_evidence")):
        raise ValueError("fixed compile catalog name differs")
    catalog = helper.load_catalog(HERE / COMPILE_CATALOG)
    return helper, evidence, catalog, {
        COMPILE_HELPERS[0]: profile_identity,
        COMPILE_HELPERS[1]: evidence_identity,
        COMPILE_CATALOG: file_identity(HERE / COMPILE_CATALOG, MAX_JSON),
    }


def fixed_compile_identities(helper, catalog) -> dict:
    effective, vulkan = helper.effective_identities(catalog), helper.vulkan_identities(catalog)
    paths = tuple(helper.FIXED_EVIDENCE_PATHS)
    if len(effective) != 17 or len(vulkan) != 11 or set(effective) & set(vulkan) \
            or len(paths) != 28 or len(set(paths)) != 28 \
            or set(paths) != set(effective) | set(vulkan):
        raise ValueError("fixed compile evidence path set differs")
    identities = {**effective, **vulkan}
    for (root, relative), identity in identities.items():
        if root not in ROOTS or relative_path(relative) != relative \
                or type(identity) is not dict or set(identity) != {"bytes", "sha256"} \
                or type(identity["bytes"]) is not int or not 0 < identity["bytes"] <= MAX_FILE \
                or not re.fullmatch(r"[0-9a-f]{64}", str(identity["sha256"])):
            raise ValueError("fixed compile evidence identity differs")
    return identities


def validate_compile_inputs(before: dict, after: dict, helper, catalog) -> None:
    for key, identity in fixed_compile_identities(helper, catalog).items():
        if before.get(key) != identity or after.get(key) != identity:
            raise ValueError("fixed compile input differs from catalog before/after")


def evidence_api():
    names = (
        "regular_file", "directory_fd", "file_identity", "read_bytes", "write_new",
        "write_json", "check_disk_budget", "build_environment", "tool_paths", "SCOPE",
        "ROOTS", "MAX_FILE", "MAX_JSON", "MAX_LOG", "MAX_HASH_BYTES", "MAX_ENTRIES",
    )
    api = SimpleNamespace(**{name: globals()[name] for name in names})
    api.process_groups = []
    def capture(process):
        try:
            group = capture_process_group(process)
        except (OSError, ValueError) as error:
            api.process_groups.append({"status": "INCOMPLETE", "error": str(error)})
            raise
        api.process_groups.append(group)
        return group
    api.capture_process_group, api.finish_process_group = capture, finish_process_group
    return api


def shared_proof_api(deadline=None):
    """One hash allowance for the private bootstrap and all derived proofs."""
    api = evidence_api()
    original, counter = api.file_identity, {"bytes": 0}
    def identify(path, limit=MAX_FILE, owned=True, deadline=None):
        deadlines = [value for value in (deadline, shared_deadline) if value is not None]
        effective_deadline = min(deadlines) if deadlines else None
        if effective_deadline is not None and time.monotonic() >= effective_deadline:
            raise ValueError("combined private/selected/link proof deadline")
        remaining = api.MAX_HASH_BYTES - counter["bytes"]
        identity = original(path, min(limit, remaining), owned, effective_deadline)
        counter["bytes"] += identity["bytes"]
        if counter["bytes"] > api.MAX_HASH_BYTES:
            raise ValueError("combined private/selected/link proof hash budget")
        return identity
    shared_deadline = deadline
    api.file_identity, api.hash_budget = identify, counter
    api.allow_partial_mutation = lambda: False
    return api


def builtin_relative(path: object) -> str:
    prefix = str(IMAGE_BUILTIN_ROOT) + "/"
    if type(path) is not str or not path.startswith(prefix) or any(
            value in path for value in ("\\", "\0", "\n", "\r")):
        raise ValueError("image builtin path differs from the fixed root")
    return relative_path(path[len(prefix):])


def read_builtin_manifest(path: Path, *, deadline=None) -> tuple[dict, dict]:
    data = read_bytes(path, BUILTIN_MAX_MANIFEST)
    files, previous, total = {}, None, 0
    for line in data.splitlines():
        if deadline is not None and time.monotonic() >= deadline:
            raise ValueError("image builtin manifest verification timeout")
        row = strict_json(line)
        if set(row) != {"path", "bytes", "sha256"}:
            raise ValueError("image builtin manifest row fields differ")
        builtin_relative(row["path"])
        if previous is not None and row["path"] <= previous \
                or len(files) >= BUILTIN_MAX_ENTRIES \
                or type(row["bytes"]) is not int or not 0 <= row["bytes"] <= BUILTIN_MAX_FILE \
                or not re.fullmatch(r"[0-9a-f]{64}", str(row["sha256"])):
            raise ValueError("image builtin manifest order/identity/bound differs")
        previous = row["path"]
        total += row["bytes"]
        if total > BUILTIN_MAX_BYTES:
            raise ValueError("image builtin manifest byte bound exceeded")
        files[row["path"]] = {key: row[key] for key in ("bytes", "sha256")}
    if not files:
        raise ValueError("image builtin manifest has no files")
    identity = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    if file_identity(path, BUILTIN_MAX_MANIFEST, deadline=deadline) != identity:
        raise ValueError("image builtin manifest changed while reading")
    return files, identity


def builtin_files(local_root: Path, *, owned: bool, deadline=None, image_link=False) -> dict:
    """Inventory only the approved builtin tree, without following any links."""
    if not local_root.is_absolute() or ".." in local_root.parts:
        raise ValueError("image builtin root must be absolute without traversal")
    files, count, total = {}, 1, 0
    deadline = deadline if deadline is not None else time.monotonic() + BUILTIN_MAX_SECONDS

    def tick():
        if time.monotonic() >= deadline:
            raise ValueError("image builtin inventory timeout")

    def identity(metadata):
        return tuple(getattr(metadata, name) for name in (
            "st_dev", "st_ino", "st_mode", "st_uid", "st_gid"))

    def change_identity(metadata):
        return identity(metadata) + tuple(getattr(metadata, name) for name in (
            "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns"))

    # Hold each directory once until the whole hash walk finishes. Ancestors
    # bind the namespace; tree directories also bind enumeration change metadata.
    with ExitStack() as stack:
        pins = []

        def pin(fd, parent, name, *, tree, expected=None):
            stack.callback(os.close, fd)
            metadata = os.fstat(fd)
            observed = change_identity(metadata) if tree else identity(metadata)
            if expected is not None and observed != expected:
                raise ValueError("image builtin queued directory changed")
            if tree and owned and (metadata.st_uid != os.geteuid() or metadata.st_mode & 0o022):
                raise ValueError("image builtin copy directory is not private")
            pins.append((fd, parent, name, tree, observed))
            return fd

        def check(record):
            tick()
            fd, parent, name, tree, expected = record
            observed = os.fstat(fd)
            linked = os.stat(name, dir_fd=parent, follow_symlinks=False) \
                if parent is not None else os.stat("/", follow_symlinks=False)
            describe = change_identity if tree else identity
            if describe(observed) != expected or describe(linked) != expected:
                raise ValueError("image builtin directory changed during inventory")

        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        parent = pin(os.open("/", flags), None, "/", tree=local_root == Path("/"))
        current = Path("/")
        for part in local_root.parts[1:]:
            tick()
            current /= part
            parent = pin(os.open(part, flags, dir_fd=parent), parent, part,
                         tree=current == local_root)
        pending = [(local_root, parent, pins[-1])]
        while pending:
            current, parent, record = pending.pop()
            check(record)
            entries = []
            with os.scandir(parent) as iterator:
                for entry in iterator:
                    count += 1
                    if count > BUILTIN_MAX_ENTRIES or time.monotonic() >= deadline:
                        raise ValueError("image builtin inventory count/time bound exceeded")
                    entries.append(entry)
            for entry in sorted(entries, key=lambda value: value.name):
                path = current / entry.name
                relative = path.relative_to(local_root).as_posix()
                image_path = str((IMAGE_LINK_ROOT if image_link else IMAGE_BUILTIN_ROOT) / relative)
                if image_link:
                    if image_path not in IMAGE_LINK_INPUTS:
                        raise ValueError("unlisted image link input")
                else:
                    builtin_relative(image_path)
                metadata = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(metadata.st_mode):
                    child = pin(os.open(entry.name, flags, dir_fd=parent), parent, entry.name,
                                tree=True, expected=change_identity(metadata))
                    pending.append((path, child, pins[-1]))
                elif stat.S_ISREG(metadata.st_mode):
                    total += metadata.st_size
                    if metadata.st_size > (MAX_FILE if image_link else BUILTIN_MAX_FILE) or total > BUILTIN_MAX_BYTES:
                        raise ValueError("image builtin inventory size bound exceeded")
                    if owned and metadata.st_mode & 0o022:
                        raise ValueError("image builtin copy file is not private")
                    files[image_path] = file_identity(
                        path, MAX_FILE if image_link else BUILTIN_MAX_FILE, owned, deadline)
                else:
                    raise ValueError("image builtin tree contains a link or unsupported member")
            check(record)
        # A previously visited directory can change while a later sibling hashes.
        # This is a bounded drift check, not an atomic filesystem snapshot.
        for record in pins:
            check(record)
    return dict(sorted(files.items()))


def image_builtin_identity(value: dict) -> dict:
    if type(value) is not dict or set(value) != {"image_id", "root", "manifest", "files", "files_root"} \
            or value["image_id"] != IMAGE_ID or value["root"] != str(IMAGE_BUILTIN_ROOT) \
            or not isinstance(value["files_root"], Path):
        raise ValueError("image builtin seal identity differs")
    manifest, files = value["manifest"], value["files"]
    if type(manifest) is not dict or set(manifest) != {"bytes", "sha256"} \
            or type(manifest["bytes"]) is not int or not 0 < manifest["bytes"] <= BUILTIN_MAX_MANIFEST \
            or not re.fullmatch(r"[0-9a-f]{64}", str(manifest["sha256"])) \
            or type(files) is not dict or not 0 < len(files) <= BUILTIN_MAX_ENTRIES \
            or not value["files_root"].is_absolute() or ".." in value["files_root"].parts:
        raise ValueError("image builtin seal manifest/file set differs")
    total = 0
    for path, identity in files.items():
        builtin_relative(path)
        if type(identity) is not dict or set(identity) != {"bytes", "sha256"} \
                or type(identity["bytes"]) is not int or not 0 <= identity["bytes"] <= BUILTIN_MAX_FILE \
                or not re.fullmatch(r"[0-9a-f]{64}", str(identity["sha256"])):
            raise ValueError("image builtin seal file identity differs")
        total += identity["bytes"]
    if total > BUILTIN_MAX_BYTES:
        raise ValueError("image builtin seal byte bound exceeded")
    return {key: value[key] for key in ("image_id", "root", "manifest", "files")}


def image_builtin_inputs(manifest: Path, files_root: Path, *, owned: bool, deadline=None) -> dict:
    if deadline is not None and time.monotonic() >= deadline:
        raise ValueError("image builtin verification timeout")
    files, identity = read_builtin_manifest(manifest, deadline=deadline)
    if builtin_files(files_root, owned=owned, deadline=deadline) != files:
        raise ValueError("image builtin manifest differs from the complete retained or image tree")
    return {
        "image_id": IMAGE_ID, "root": str(IMAGE_BUILTIN_ROOT),
        "manifest": identity, "files": files, "files_root": files_root,
    }


def load_image_builtins(*, deadline=None) -> dict:
    return image_builtin_inputs(HERE / IMAGE_BUILTIN_MANIFEST, IMAGE_BUILTIN_ROOT,
                                owned=False, deadline=deadline)


def image_link_seal(manifest: Path, files_root: Path, *, actual=False, deadline=None) -> dict:
    data = read_bytes(manifest, MAX_JSON)
    files, total, previous = {}, 0, None
    for line in data.splitlines():
        row = strict_json(line)
        if set(row) != {"path", "bytes", "sha256"} or row["path"] not in IMAGE_LINK_INPUTS \
                or previous is not None and row["path"] <= previous \
                or type(row["bytes"]) is not int or not 0 < row["bytes"] <= MAX_FILE \
                or not re.fullmatch(r"[0-9a-f]{64}", str(row["sha256"])):
            raise ValueError("fixed image link manifest differs")
        previous = row["path"]
        total += row["bytes"]
        files[row["path"]] = {key: row[key] for key in ("bytes", "sha256")}
    if set(files) != set(IMAGE_LINK_INPUTS) or total > BUILTIN_MAX_BYTES:
        raise ValueError("fixed image link input set/byte bound differs")
    identity = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    if file_identity(manifest, MAX_JSON, deadline=deadline) != identity:
        raise ValueError("image link manifest changed")
    if actual:
        if files_root != IMAGE_LINK_ROOT:
            raise ValueError("actual image link root differs")
        observed = {path: file_identity(Path(path), owned=False, deadline=deadline) for path in IMAGE_LINK_INPUTS}
    else:
        observed = builtin_files(files_root, owned=True, deadline=deadline, image_link=True)
    if observed != files:
        raise ValueError("actual or copied image link inputs changed")
    return {"image_id": IMAGE_ID, "root": str(IMAGE_LINK_ROOT), "manifest": identity,
            "files": files, "files_root": files_root}


def portable_image_links(value):
    if type(value) is not dict or set(value) != {"image_id", "root", "manifest", "files", "files_root"} \
            or value["image_id"] != IMAGE_ID or value["root"] != str(IMAGE_LINK_ROOT) \
            or set(value["files"]) != set(IMAGE_LINK_INPUTS):
        raise ValueError("fixed image link seal differs")
    return {key: value[key] for key in ("image_id", "root", "manifest", "files")}


def build_environment() -> dict[str, str]:
    return {
        "PATH": "/usr/lib/llvm-18/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
        "HOME": "/home/build", "TMPDIR": "/tmp",
        "DOTNET_ROOT": "/usr/share/dotnet",
        "DOTNET_CLI_HOME": "/home/build",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1",
        "DOTNET_NOLOGO": "1",
        "NVIDIA_VISIBLE_DEVICES": "void", "CUDA_VISIBLE_DEVICES": "-1",
    }


def tool_paths(roots: dict[str, Path]) -> dict[str, Path]:
    candidates = {
        "dotnet": DOTNET, "ubt": roots["ue"] / UBT,
        "system_clang": Path("/usr/lib/llvm-18/bin/clang"),
        "system_clang++": Path("/usr/lib/llvm-18/bin/clang++"),
        "system_linker": Path("/usr/lib/llvm-18/bin/ld.lld"),
        "sdk_clang_c": roots["ue"] / SDK_BIN / "clang",
        "sdk_clang": roots["ue"] / SDK_BIN / "clang++",
        "sdk_linker": roots["ue"] / SDK_BIN / "ld.lld",
        "sdk_objcopy": roots["ue"] / SDK_BIN / "llvm-objcopy",
    }
    candidates.update({f"sdk_{name}": roots["ue"] / SDK_BIN / name for name in IMAGE_SDK_TOOLS})
    candidates.update({f"ubt_{Path(relative).name}": roots["ue"] / relative
                       for relative in UBT_IMAGE_ALIASES})
    return candidates


def tool_identities(roots: dict[str, Path], *, deadline=None) -> dict:
    result = {}
    for name, path in tool_paths(roots).items():
        relative = path.relative_to(roots["ue"]).as_posix() if path.is_relative_to(roots["ue"]) else None
        expected_target = IMAGE_TOOL_LINKS.get(relative)
        if expected_target is not None:
            if not path.is_symlink() or os.readlink(path) != expected_target:
                raise ValueError("image tool link differs from exact allowlist")
        if not path.exists():
            raise ValueError(f"MISSING_DEPENDENCY: required build tool {path}")
        resolved = path.resolve(strict=True)
        allowed = Path("/usr") if expected_target is not None or relative is None else roots["ue"]
        if not resolved.is_relative_to(allowed):
            raise ValueError("tool symlink escapes its exact image or snapshot root")
        if name != "ubt" and not os.access(resolved, os.X_OK):
            raise ValueError(f"MISSING_DEPENDENCY: non-executable tool {path}")
        result[name] = {
            "path": str(path), "resolved_path": str(resolved),
            **file_identity(resolved, owned=resolved.is_relative_to(roots["ue"]),
                            **({"deadline": deadline} if deadline is not None else {})),
        }
        if expected_target is not None:
            result[name]["link_target"] = expected_target
    return result


def emit_dotnet_origin(private, tool, *, deadline):
    expected = {"image_id": IMAGE_ID, **tool}
    measured = private.expected_dotnet_identity(expected)
    if file_identity(Path(expected["resolved_path"]), owned=False, deadline=deadline) != measured:
        raise ValueError("fixed-image dotnet drift before origin emission")
    data = DOTNET_ORIGIN_PREFIX + json.dumps(expected, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    if len(data) > 4096:
        raise ValueError("fixed-image dotnet origin record exceeds 4096 bytes")
    written = sys.stdout.buffer.write(data)
    if type(written) is not int or written != len(data):
        raise ValueError("partial fixed-image dotnet origin emission")
    sys.stdout.buffer.flush()
    return expected


def image_link_input_identities(*, deadline=None) -> dict:
    result = {}
    for name in IMAGE_LINK_INPUTS:
        path = Path(name)
        try:
            resolved = path.resolve(strict=True)
            if not resolved.is_relative_to("/usr"):
                raise ValueError("image link input escapes /usr")
            result[name] = {"resolved_path": str(resolved),
                            **file_identity(resolved, owned=False,
                                            **({"deadline": deadline} if deadline is not None else {}))}
        except (OSError, ValueError) as error:
            raise ValueError(f"MISSING_DEPENDENCY: image link input {name}: {error}") from error
    return result


def require_dependencies(roots: dict[str, Path], *, deadline=None) -> None:
    for root, relative in (
        ("carla", f"{PROJECT}/CarlaUnreal.uproject"),
        ("ue", UBT.replace(".dll", ".runtimeconfig.json")),
        ("ue", UBT.replace(".dll", ".deps.json")),
        *(("cmake_cache", f"Unreal/{name}.def") for name in DEFINITIONS),
        *(("cmake_cache", name) for name in CACHE_LIBRARIES),
    ):
        try:
            file_identity(roots[root] / relative,
                          **({"deadline": deadline} if deadline is not None else {}))
        except (OSError, ValueError) as error:
            raise ValueError(f"MISSING_DEPENDENCY: {root}/{relative}: {error}") from error
    for name in DEFINITIONS:
        link = roots["carla"] / PROJECT / "Plugins/Carla" / f"{name}.def"
        expected = roots["cmake_cache"] / "Unreal" / f"{name}.def"
        if not link.is_symlink() or link.resolve(strict=True) != expected:
            raise ValueError(f"MISSING_DEPENDENCY: invalid isolated {name}.def link")


def selected_evidence(root: str, relative: str, profile: str = CONTROL) -> bool:
    process_fsize(profile)
    if profile in TREATMENT_PROFILES and (root, relative) in compile_profile().FIXED_EVIDENCE_PATHS:
        return True
    if root == "ue" and relative in IMAGE_TOOL_LINKS:
        return False
    fixed = (root == "carla" and relative in (BINARY, RECEIPT)) \
        or (root == "cmake_cache" and relative in CACHE_LIBRARIES) \
        or (root == "ue" and relative in (f"{SDK_BIN}/clang", f"{SDK_BIN}/clang++"))
    return fixed or any(relative.startswith(directory + "/")
                        for directory in EVIDENCE_DIRS[root]) \
        and Path(relative).suffix in EVIDENCE_SUFFIXES


def evidence_paths(roots: dict[str, Path], profile: str = CONTROL, *, deadline=None):
    process_fsize(profile)
    count, scan_deadline = 0, time.monotonic() + SCAN_SECONDS
    deadline = min(scan_deadline, deadline) if deadline is not None else scan_deadline
    compile_paths = compile_profile().FIXED_EVIDENCE_PATHS if profile in TREATMENT_PROFILES else ()
    cache_links = {
        f"{PROJECT}/Plugins/Carla/{name}.def": roots["cmake_cache"] / "Unreal" / f"{name}.def"
        for name in DEFINITIONS
    }
    for root, directories in EVIDENCE_DIRS.items():
        seen = set()
        fixed = [BINARY, RECEIPT] if root == "carla" else list(CACHE_LIBRARIES) \
            if root == "cmake_cache" else []
        fixed += [relative for key, relative in compile_paths if key == root]
        for relative in fixed:
            path = roots[root] / relative
            if time.monotonic() > deadline:
                raise ValueError("evidence enumeration time bound exceeded")
            try:
                with directory_fd(path.parent) as parent:
                    metadata = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                if (root, relative) in compile_paths:
                    raise ValueError("missing fixed compile evidence input")
                continue
            if not stat.S_ISREG(metadata.st_mode):
                raise ValueError("fixed evidence is not a regular file")
            seen.add(relative)
            yield root, relative
        for relative in directories:
            pending = [(relative, None)]
            while pending:
                current, expected = pending.pop()
                if time.monotonic() > deadline:
                    raise ValueError("evidence enumeration time bound exceeded")
                with ExitStack() as stack:
                    try:
                        parent = stack.enter_context(directory_fd(roots[root] / current))
                    except FileNotFoundError:
                        if expected is not None:
                            raise
                        continue
                    metadata = os.fstat(parent)
                    if expected is not None and expected != (metadata.st_dev, metadata.st_ino):
                        raise ValueError("evidence directory changed during traversal")
                    entries = []
                    with os.scandir(parent) as iterator:
                        for entry in iterator:
                            count += 1
                            if count > MAX_ENTRIES or time.monotonic() > deadline:
                                raise ValueError("evidence enumeration bound exceeded")
                            entries.append(entry)
                    children = []
                    for entry in sorted(entries, key=lambda item: item.name):
                        if time.monotonic() > deadline:
                            raise ValueError("evidence enumeration time bound exceeded")
                        key = f"{current}/{entry.name}"
                        # Identify exact aliases before any directory/file classification.
                        image_target = IMAGE_TOOL_LINKS.get(key) if root == "ue" else None
                        metadata = entry.stat(follow_symlinks=False)
                        if image_target is not None:
                            if not stat.S_ISLNK(metadata.st_mode) \
                                    or os.readlink(entry.name, dir_fd=parent) != image_target:
                                raise ValueError("image tool evidence link differs from exact allowlist")
                            continue
                        if stat.S_ISDIR(metadata.st_mode):
                            children.append((key, (metadata.st_dev, metadata.st_ino)))
                        elif stat.S_ISLNK(metadata.st_mode):
                            if root != "carla" or key not in cache_links \
                                    or os.readlink(entry.name, dir_fd=parent) != os.path.relpath(
                                        cache_links[key], (roots[root] / key).parent
                                    ):
                                raise ValueError("unexpected symlink in selected evidence")
                        elif not stat.S_ISREG(metadata.st_mode):
                            raise ValueError("special file in selected evidence")
                        elif key not in seen and (
                            selected_evidence(root, key, profile) if profile in TREATMENT_PROFILES
                            else selected_evidence(root, key)
                        ):
                            seen.add(key)
                            yield root, key
                    pending.extend(reversed(children))


def inventory(roots: dict[str, Path], destination: Path, profile: str = CONTROL, *, deadline=None) -> dict:
    result, total, written = {}, 0, 0
    process_fsize(profile)
    scan_deadline = time.monotonic() + SCAN_SECONDS
    deadline = min(scan_deadline, deadline) if deadline is not None else scan_deadline
    with directory_fd(destination.parent) as parent:
        fd = os.open(destination.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=parent)
        with os.fdopen(fd, "wb") as stream:
            paths = evidence_paths(roots, profile, deadline=deadline) \
                if profile in TREATMENT_PROFILES else evidence_paths(roots)
            for root, relative in paths:
                if time.monotonic() > deadline or len(result) >= MAX_ENTRIES:
                    raise ValueError("evidence hash time/count bound exceeded")
                identity = file_identity(roots[root] / relative, deadline=deadline)
                total += identity["bytes"]
                if total > MAX_HASH_BYTES:
                    raise ValueError("evidence hash byte bound exceeded")
                row = {"root": root, "path": relative, **identity}
                data = (json.dumps(row, sort_keys=True) + "\n").encode()
                written += len(data)
                if written > MAX_INVENTORY:
                    raise ValueError("evidence manifest exceeds byte bound")
                stream.write(data)
                result[(root, relative)] = identity
    return result


def log_actions(path: Path) -> dict[str, int]:
    counts = {"compile": 0, "link": 0, "other": 0}
    with regular_file(path, MAX_LOG) as (stream, _):
        while line := stream.readline(1024**2):
            if len(line) >= 1024**2:
                raise ValueError("UBT log line exceeds bound")
            match = re.search(rb"\[\d+/\d+\]\s+(Compile|Link|[A-Za-z]+)", line)
            if match:
                action = match.group(1).decode().lower()
                counts[action if action in counts else "other"] += 1
    return counts


class BuildFailure(ValueError):
    def __init__(self, message: str, raw_returncode: int | None, *, process_group=None):
        super().__init__(message)
        self.raw_returncode = raw_returncode
        self.process_group = process_group


def capture_process_group(process):
    pid = process.pid
    if type(pid) is not int or pid <= 1 or pid in (os.getpid(), os.getpgrp(), os.getsid(0)):
        raise ValueError("unsafe dedicated process group PID")
    if os.getpgid(pid) != pid or os.getsid(pid) != pid:
        raise ValueError("child is not the captured dedicated process group/session leader")
    return {"pid": pid, "pgid": pid, "sid": pid, "uid": os.geteuid(), "status": "UNCONFIRMED"}


def finish_process_group(process, group, *, deadline):
    """One signal/wait/absence check; no retry or claim that SIGKILL proves exit."""
    pid = process.pid
    if type(group) is not dict or type(pid) is not int or pid <= 1 \
            or any(type(group.get(key)) is not int or group[key] != pid for key in ("pid", "pgid", "sid")) \
            or type(group.get("uid")) is not int or group["uid"] != os.geteuid() \
            or pid in (os.getpid(), os.getpgrp(), os.getsid(0)):
        raise ValueError("unsafe or unowned dedicated process group identity")
    errors = []
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except OSError as error:
        errors.append(str(error))
    try:
        # Keep the existing bounded emergency reap wait after cancellation;
        # it starts no work and grants no new command/proof time allowance.
        process.wait(timeout=10)
    except (OSError, subprocess.SubprocessError) as error:
        errors.append(str(error))
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        group["status"] = "ABSENT" if not errors else "INCOMPLETE"
    except OSError as error:
        errors.append(str(error))
        group["status"] = "INCOMPLETE"
    else:
        group["status"] = "INCOMPLETE"
        errors.append("dedicated process group still exists after leader wait; remaining writers unproven")
    if errors:
        group["error"] = "; ".join(errors)[:4096]
    return group


def run_build(output: Path, *, profile: str = CONTROL, deadline=None, initial_free=None,
              private_ubt=False, group_state=None) -> int:
    process_fsize(profile)
    deadline = deadline if deadline is not None else time.monotonic() + MAX_SECONDS
    initial_free = initial_free if initial_free is not None else shutil.disk_usage(output).free
    if initial_free < 320 * GIB:
        raise ValueError("BUILD_RESERVE: 256 GiB reserve plus 64 GiB growth required")
    if time.monotonic() >= deadline:
        raise ValueError("BUILD_TIMEOUT")
    next_reserve_check = time.monotonic()
    sizes = [0, 0]
    with ExitStack() as stack:
        logs = []
        for name in ("ubt.stdout", "ubt.stderr"):
            fd = os.open(output / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600)
            logs.append(stack.enter_context(os.fdopen(fd, "wb")))
        process = subprocess.Popen(
            fixed_command(profile, private_ubt=private_ubt) if private_ubt
            else fixed_command(profile) if profile in TREATMENT_PROFILES else fixed_command(),
            cwd=ROOTS["ue"] / "Engine/Source",
            env=build_environment(), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        )
        group, failure, returncode = None, None, None
        try:
            if profile == COMPILE_LINK_PROFILE:
                group = capture_process_group(process)
                if group_state is not None:
                    group_state.update(group)
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ, 0)
                selector.register(process.stderr, selectors.EVENT_READ, 1)
                while selector.get_map():
                    if time.monotonic() >= deadline:
                        raise ValueError("BUILD_TIMEOUT")
                    if time.monotonic() >= next_reserve_check:
                        free = shutil.disk_usage(output).free
                        if free < 256 * GIB or initial_free - free > 64 * GIB:
                            raise ValueError("BUILD_RESERVE: free reserve or growth budget exhausted")
                        next_reserve_check = time.monotonic() + 5
                    ubt_log = output / "ubt.log"
                    if ubt_log.exists() and ubt_log.lstat().st_size > MAX_LOG:
                        raise ValueError("BUILD_LOG_LIMIT")
                    for key, _ in selector.select(0.25):
                        block = os.read(key.fileobj.fileno(), 65536)
                        if not block:
                            selector.unregister(key.fileobj)
                            continue
                        index = key.data
                        sizes[index] += len(block)
                        if sizes[index] > MAX_LOG:
                            raise ValueError("BUILD_LOG_LIMIT")
                        logs[index].write(block)
            returncode = process.wait(timeout=max(0.1, deadline - time.monotonic()))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            failure = error
        finally:
            if profile == COMPILE_LINK_PROFILE:
                if group is not None:
                    group = finish_process_group(process, group, deadline=deadline)
                else:
                    group = {"status": "INCOMPLETE", "error": "dedicated process group was not captured"}
                if group_state is not None:
                    group_state.update(group)
            else:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=10)
            returncode = process.returncode if type(process.returncode) is int else returncode
            process.stdout.close()
            process.stderr.close()
            ubt_log = output / "ubt.log"
            if ubt_log.exists() and ubt_log.lstat().st_size > MAX_LOG:
                if profile == COMPILE_LINK_PROFILE and group["status"] != "ABSENT":
                    failure = ValueError(str(failure or "") + "; BUILD_LOG_LIMIT: writer group unconfirmed; no truncation")
                else:
                    with directory_fd(output) as parent:
                        fd = os.open("ubt.log", os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                     dir_fd=parent)
                        try:
                            metadata = os.fstat(fd)
                            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
                                    or metadata.st_uid != os.geteuid():
                                raise ValueError("unsafe oversized UBT log")
                            os.ftruncate(fd, MAX_LOG)
                        finally:
                            os.close(fd)
                    failure = ValueError("BUILD_LOG_LIMIT: ubt.log truncated at 128 MiB")
        if profile == COMPILE_LINK_PROFILE and group["status"] != "ABSENT":
            failure = ValueError(str(failure or "") + "; BUILD_GROUP_INCOMPLETE: " + group.get("error", "unknown"))
        if failure is not None:
            if profile in TREATMENT_PROFILES:
                raise BuildFailure(str(failure), returncode, process_group=group) from failure
            raise failure
        return returncode


def validate_target_receipt(path: Path) -> None:
    value = strict_json(read_bytes(path))
    required = {
        "TargetName": "CarlaUnreal", "Platform": "LinuxArm64",
        "Configuration": "Development", "TargetType": "Game", "Architecture": "arm64",
        "Launch": "$(ProjectDir)/Binaries/LinuxArm64/CarlaUnreal",
    }
    if any(value.get(key) != wanted for key, wanted in required.items()):
        raise ValueError("fixed target receipt identity differs")
    if {"Path": required["Launch"], "Type": "Executable"} not in value.get("BuildProducts", []):
        raise ValueError("fixed executable absent from target receipt")


def require_arm64_elf(path: Path) -> None:
    with regular_file(path) as (stream, _):
        header = stream.read(64)
    if len(header) < 64 or header[:6] != b"\x7fELF\x02\x01" \
            or int.from_bytes(header[16:18], "little") not in (2, 3) \
            or int.from_bytes(header[18:20], "little") != 183:
        raise ValueError("target output is not an ELF64 little-endian AArch64 binary")


def process_errors(returncode: int) -> list[dict]:
    if type(returncode) is not int:
        raise ValueError("UBT process returncode must be an integer")
    if returncode == 0:
        return []
    failure = {"stage": "ubt", "raw_returncode": returncode}
    if returncode < 0:
        number = -returncode
        try:
            name = signal.Signals(number).name
        except ValueError:
            name = "UNKNOWN_SIGNAL"
        failure.update(code="PROCESS_SIGNAL", signal=number, signal_name=name)
    else:
        failure["code"] = "PROCESS_EXIT"
    return [failure]


def validate_process_errors(returncode: int | None, errors: object) -> None:
    if returncode is not None and type(returncode) is not int:
        raise ValueError("UBT process returncode must be an integer or null")
    if type(errors) is not list or any(type(error) is not dict for error in errors):
        raise ValueError("UBT process diagnostics require an error array")
    expected = process_errors(returncode) if returncode is not None else []
    records = [
        error for error in errors
        if error.get("code") in ("PROCESS_SIGNAL", "PROCESS_EXIT")
        or any(key in error for key in ("raw_returncode", "signal", "signal_name"))
    ]
    if len(records) != len(expected):
        raise ValueError("UBT process diagnostics differ from raw returncode")
    for record, canonical in zip(records, expected):
        if record.keys() != canonical.keys() or any(
            type(record[key]) is not type(value) or record[key] != value
            for key, value in canonical.items()
        ):
            raise ValueError("UBT process diagnostics differ from raw returncode")


def classify(before: dict, after: dict, actions: dict, exit_code: int, *,
             profile: str = CONTROL, compile_evidence=None, link_evidence=None) -> dict:
    process_fsize(profile)
    changed = [dict(root=root, path=path, identity=identity)
               for (root, path), identity in after.items() if before.get((root, path)) != identity]
    binary_new = any(row["root"] == "carla" and row["path"] == BINARY for row in changed)
    observed = "COMPILATION" if actions["compile"] else "RELINK" if actions["link"] else "NO_ACTION"
    status = "BUILD_FAILED" if exit_code else "BUILD_OUTPUT_PARTIAL" \
        if binary_new and actions["link"] else "BUILD_NO_NEW_OUTPUT"
    result = {
        "status": status, "action_kind": observed, "new_binary": binary_new,
        "receipt_origin": "NEW_CONTENT" if any(
            row["root"] == "carla" and row["path"] == RECEIPT for row in changed
        ) else "CACHED_UNCHANGED_OR_ABSENT",
        "source_to_binary": "PARTIAL" if status == "BUILD_OUTPUT_PARTIAL" else "UNKNOWN",
        "changed_artifacts": changed[:1000], "changed_artifact_count": len(changed),
        "changed_artifact_list_truncated": len(changed) > 1000,
        "cached_input_count": len(before),
        "cache_provenance": "CACHED_UNPROVED",
        "full_action_binding": False,
        "errors": process_errors(exit_code),
    }
    if profile in TREATMENT_PROFILES:
        proof = isinstance(compile_evidence, dict) and all(
            type(compile_evidence.get(key)) is type(wanted) and compile_evidence.get(key) == wanted
            for key, wanted in {
                "schema_version": 1, "profile": COMPILE_ONLY_PROFILE, "status": "SELECTED_COMPILE_PASS_PARTIAL",
                "source_to_binary": "UNKNOWN", "full_action_binding": False,
                "thread_start_linkage": "UNPROVEN",
            }.items())
        result.update(
            status="BUILD_FAILED" if exit_code else "COMPILE_ONLY_PASS_PARTIAL"
            if proof else "BUILD_NO_NEW_OUTPUT",
            source_to_binary="UNKNOWN", thread_start_linkage="UNPROVEN")
        if profile == COMPILE_LINK_PROFILE:
            linked = isinstance(link_evidence, dict) and all(
                type(link_evidence.get(key)) is type(wanted) and link_evidence.get(key) == wanted
                for key, wanted in {
                    "schema_version": 1, "profile": profile, "status": "FINAL_LINK_PASS_PARTIAL",
                    "full_action_binding": False, "source_to_binary": "UNKNOWN",
                    "thread_start_linkage": "RESOLVED_FINAL_LINK",
                }.items())
            result.update(
                status="BUILD_FAILED" if exit_code else "LINK_PASS_PARTIAL" if proof and linked
                and binary_new and all(("carla", name) not in before for name in (BINARY, RECEIPT))
                else "BUILD_NO_NEW_OUTPUT",
                thread_start_linkage="RESOLVED_FINAL_LINK" if proof and linked and not exit_code else "UNPROVEN")
    return result


def check_disk_budget(output: Path, initial_free: int, additional: int = 0) -> None:
    free = shutil.disk_usage(output).free
    if free - additional < 256 * GIB or initial_free - free + additional > 64 * GIB:
        raise ValueError("BUILD_RESERVE: free reserve or 64 GiB growth budget exhausted")


def copy_stage(source: Path, destination: Path, initial_free: int) -> dict:
    if shutil.disk_usage(destination.parent).free < 256 * GIB + source.lstat().st_size:
        raise ValueError("BUILD_RESERVE: stage copy would consume free reserve")
    check_disk_budget(destination.parent, initial_free, source.lstat().st_size)
    with regular_file(source) as (stream, _):
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as target:
            while block := stream.read(1024**2):
                target.write(block)
    identity = file_identity(destination)
    if identity != file_identity(source):
        raise ValueError("stage copy hash differs")
    return identity


def execute_task(output: Path = Path("/output"), profile: str = CONTROL) -> tuple[dict, int]:
    deadline = time.monotonic() + MAX_SECONDS if profile in TREATMENT_PROFILES else None
    fsize = process_fsize(profile)
    result = {
        "schema_version": 1, "status": "BUILD_TASK_FAILED", "failure_stage": "preflight",
        "profile": profile, "expected_fsize_bytes": fsize,
        "scope": SCOPE.copy(), "bridge": "NOT_IMPLEMENTED", "source_to_binary": "UNKNOWN",
        "command": fixed_command(profile) if profile in TREATMENT_PROFILES else fixed_command(),
        "cwd": "/workspace/unreal-engine/Engine/Source",
        "environment": build_environment(), "ubt_exit": None, "errors": [],
        "limits": task_limits(profile),
        "evidence_limitations": [
            "Cached objects/PCH/archives have no complete source provenance.",
            "Log action labels are observations, not a complete executed action graph.",
            "Selected evidence and changed hashes do not establish full source-to-binary binding.",
        ],
    }
    if monitored_profile(profile):
        result["evidence_limitations"].append(
            "UBT descendants inherit 2 TiB process fsize, including regular files; "
            "8 GiB remains evidence/hash/staging acceptance, not a native-child generation cap.")
    if profile in TREATMENT_PROFILES:
        result.update(thread_start_linkage="UNPROVEN", full_action_binding=False)
    code = 1
    helper = evidence = catalog = image_builtins = final_link = image_links = private = None
    private_catalog = private_patch = None
    proof_api = shared_proof_api(deadline) if profile == COMPILE_LINK_PROFILE else None
    sealed_private = sealed_selected = False
    private_proof = None
    primary_group, selected_groups_unproven = {}, False

    def check_deadline():
        if deadline is not None and time.monotonic() >= deadline:
            raise ValueError("BUILD_TIMEOUT: total task deadline exhausted")

    try:
        if os.geteuid() != 1000 or os.getegid() != 1000:
            raise ValueError("build task requires 1000:1000")
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize, fsize))
        result["effective_fsize"] = list(resource.getrlimit(resource.RLIMIT_FSIZE))
        if result["effective_fsize"] != [fsize, fsize] or any(
                type(value) is not int for value in result["effective_fsize"]):
            raise ValueError("effective task process fsize differs from fixed profile")
        if list(output.iterdir()):
            raise ValueError("build output directory must be empty")
        if profile in TREATMENT_PROFILES:
            helper, evidence, catalog, result["compile_support"] = compile_support()
            fixed_compile_identities(helper, catalog)
            result["failure_stage"] = "image-builtin-verification"
            image_builtins = load_image_builtins(deadline=deadline)
            result["image_builtins"] = image_builtin_identity(image_builtins)
            result["failure_stage"] = "preflight"
            if profile == COMPILE_LINK_PROFILE:
                final_link, result["link_helper_source"] = link_support()
                image_links = image_link_seal(HERE / IMAGE_LINK_MANIFEST, IMAGE_LINK_ROOT,
                                              actual=True, deadline=deadline)
                result["image_link_seals"] = portable_image_links(image_links)
                private, private_catalog, private_patch, result["private_support_sources"] = private_support()
                result["failure_stage"] = "private-package-metadata"
                result["package_metadata_inputs"] = private.load_copied_metadata(
                    HERE, proof_api, deadline=deadline)
                result["package_metadata_analysis"] = []
                for index, relative in enumerate(private.PACKAGE_METADATA_FILES):
                    result["package_metadata_analysis"].append(private.inspect_metadata_document(
                        read_bytes(HERE / private.PACKAGE_METADATA_COPY / relative,
                                   private.PACKAGE_METADATA_MAX_FILE), index))
        if deadline is not None:
            require_dependencies(ROOTS, deadline=deadline)
            result["tools"] = tool_identities(ROOTS, deadline=deadline)
            result["image_link_inputs"] = image_link_input_identities(deadline=deadline)
        else:
            require_dependencies(ROOTS)
            result["tools"] = tool_identities(ROOTS)
            result["image_link_inputs"] = image_link_input_identities()
        if profile == COMPILE_LINK_PROFILE:
            result["dotnet_origin"] = emit_dotnet_origin(private, result["tools"]["dotnet"], deadline=deadline)
        initial_free = shutil.disk_usage(output).free
        if initial_free < 320 * GIB:
            raise ValueError("BUILD_RESERVE: 256 GiB reserve plus 64 GiB growth required")
        result["disk_budget"] = {
            "initial_free": initial_free, "reserve_bytes": 256 * GIB,
            "build_growth_bytes": 64 * GIB,
        }
        check_deadline()
        result["failure_stage"] = "inventory-before"
        before = inventory(ROOTS, output / "artifacts-before.jsonl", profile, deadline=deadline) \
            if deadline is not None else inventory(ROOTS, output / "artifacts-before.jsonl")
        if helper is not None:
            validate_compile_inputs(before, before, helper, catalog)
        if profile == COMPILE_LINK_PROFILE and any(("carla", relative) in before for relative in (BINARY, RECEIPT)):
            raise ValueError("final-link execution requires fresh inputs without executable or target receipt")
        check_disk_budget(output, initial_free)
        check_deadline()
        if profile == COMPILE_LINK_PROFILE:
            result["failure_stage"] = "private-ubt-bootstrap"
            result["private_ubt"] = private.build_private_ubt(
                ROOTS, output, task_api=proof_api, deadline=deadline, initial_free=initial_free,
                catalog=private_catalog, patch=private_patch,
                expected_dotnet={"image_id": IMAGE_ID, **result["tools"]["dotnet"]})
            private_proof = private.validate_private_ubt(
                output, ROOTS, result["private_ubt"], task_api=proof_api,
                catalog=private_catalog, patch=private_patch, deadline=deadline,
                expected_dotnet={"image_id": IMAGE_ID, **result["tools"]["dotnet"]})
            sealed_private = True
            result["command"] = fixed_command(profile, private_ubt=True)
            result["failure_stage"] = "final-link-preflight"
            result["link_preflight"] = final_link.link_preflight(
                ROOTS, task_api=proof_api, deadline=deadline, private_ubt=private_proof)
            check_deadline()
        result["failure_stage"] = "ubt"
        if profile == COMPILE_LINK_PROFILE:
            result["primary_process_group"] = primary_group
        result["ubt_exit"] = run_build(output, profile=profile, deadline=deadline,
                                       initial_free=initial_free,
                                       **({"private_ubt": True, "group_state": primary_group}
                                          if profile == COMPILE_LINK_PROFILE else {})) \
            if deadline is not None else run_build(output)
        result["errors"].extend(process_errors(result["ubt_exit"]))
        result["failure_stage"] = "inventory-after"
        after = inventory(ROOTS, output / "artifacts-after.jsonl", profile, deadline=deadline) \
            if deadline is not None else inventory(ROOTS, output / "artifacts-after.jsonl")
        check_disk_budget(output, initial_free)
        check_deadline()
        actions = log_actions(output / "ubt.stdout")
        result["observed_actions"] = actions
        result["inventory"] = {
            name: file_identity(output / name, MAX_INVENTORY, deadline=deadline) if deadline is not None
            else file_identity(output / name, MAX_INVENTORY)
            for name in ("artifacts-before.jsonl", "artifacts-after.jsonl")
        }
        proof = linked = None
        if helper is not None:
            validate_compile_inputs(before, after, helper, catalog)
            if result["ubt_exit"] == 0:
                result["failure_stage"] = "selected-compile-evidence"
                selected_groups_unproven = profile == COMPILE_LINK_PROFILE
                compile_api = proof_api or evidence_api()
                if profile == COMPILE_LINK_PROFILE:
                    compile_api.unproven_selected_groups = True
                if private is not None:
                    check_free = compile_api.check_disk_budget
                    def check_shared(output, initial_free, additional=0):
                        check_free(output, initial_free, additional)
                        private.derived_budget(output, compile_api, deadline)
                    compile_api.check_disk_budget = check_shared
                result["compile_evidence"] = evidence.collect_selected_evidence(
                    ROOTS, output, before, after, deadline=deadline,
                    initial_free=initial_free, task_api=compile_api, catalog=catalog,
                    image_builtins=image_builtins)
                check_deadline()
                proof = evidence.validate_selected_evidence(
                    output, ROOTS, result["compile_evidence"], before, after,
                    task_api=proof_api or evidence_api(), catalog=catalog, image_builtins=image_builtins)
                sealed_selected = profile == COMPILE_LINK_PROFILE
                if image_builtin_identity(load_image_builtins(deadline=deadline)) != result["image_builtins"]:
                    raise ValueError("actual image builtin seal changed during selected evidence")
                check_disk_budget(output, initial_free)
                if private is not None:
                    private.derived_budget(output, compile_api, deadline)
                check_deadline()
                if final_link is not None:
                    result["failure_stage"] = "final-link-evidence"
                    result["link_evidence"] = final_link.collect_final_link_evidence(
                        ROOTS, output, before, after, deadline=deadline, initial_free=initial_free,
                        task_api=proof_api, compile_evidence=proof, tools=result["tools"],
                        image_link_inputs=image_links)
                    linked = final_link.validate_final_link_evidence(
                        output, ROOTS, result["link_evidence"], before, after,
                        task_api=proof_api, compile_evidence=proof, tools=result["tools"],
                        image_link_inputs=image_links, deadline=deadline)
                    check_deadline()
        classification = classify(before, after, actions, result["ubt_exit"],
                                  profile=profile, compile_evidence=proof, link_evidence=linked) if helper is not None \
            else classify(before, after, actions, result["ubt_exit"])
        result.update({key: value for key, value in classification.items() if key != "errors"})
        if result["status"] == "BUILD_OUTPUT_PARTIAL":
            result["failure_stage"] = "stage"
            validate_target_receipt(ROOTS["carla"] / RECEIPT)
            require_arm64_elf(ROOTS["carla"] / BINARY)
            stage = output / "stage"
            stage.mkdir(mode=0o700)
            result["stage"] = {
                name: copy_stage(ROOTS["carla"] / relative, stage / name, initial_free)
                for name, relative in (("CarlaUnreal", BINARY), ("CarlaUnreal.target", RECEIPT))
            }
        code = result["ubt_exit"] if result["ubt_exit"] else \
            0 if result["status"] in ("BUILD_OUTPUT_PARTIAL", "COMPILE_ONLY_PASS_PARTIAL", "LINK_PASS_PARTIAL") else 3
        result["failure_stage"] = "complete" if code == 0 else "ubt" \
            if result["ubt_exit"] else "new-output-proof"
    except (OSError, ValueError, subprocess.SubprocessError, RecursionError) as error:
        if isinstance(error, BuildFailure):
            result["ubt_exit"] = error.raw_returncode
            if error.raw_returncode is not None:
                result["errors"].extend(process_errors(error.raw_returncode))
        result["status"] = "MISSING_DEPENDENCY" if "MISSING_DEPENDENCY" in str(error) \
            else "BUILD_TASK_FAILED"
        result["errors"].append({"stage": result["failure_stage"], "error": str(error)})
        result["source_to_binary"] = "UNKNOWN"
    if profile == COMPILE_LINK_PROFILE and code != 0 and private is not None:
        try:
            groups = proof_api.process_groups
            if primary_group and primary_group.get("status") != "ABSENT" \
                    or any(group["status"] != "ABSENT" for group in groups) or selected_groups_unproven:
                raise ValueError("BUILD_GROUP_INCOMPLETE: no task-side mutation; "
                                 "defer retention to exact stopped-and-removed host fallback")
            result["derived_failure_retention"] = private.retain_failed_products(
                output, evidence_api(), sealed_private=sealed_private, sealed_selected=sealed_selected,
                private_proof=private_proof, deadline=deadline)
        except (OSError, ValueError) as retention_error:
            result["derived_failure_retention"] = {"status": "INCOMPLETE", "error": str(retention_error)}
            result["errors"].append({"stage": "derived-failure-retention", "error": str(retention_error)})
    code = code if 0 <= code <= 255 else 1
    result["task_exit"] = code
    write_json(output / "task-result.json", result)
    return result, code


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--profile", choices=PROFILES, default=CONTROL)
    _, code = execute_task(profile=parser.parse_args().profile)
    return code if 0 <= code <= 255 else 1


if __name__ == "__main__":
    raise SystemExit(main())
