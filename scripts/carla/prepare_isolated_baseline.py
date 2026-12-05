#!/usr/bin/env python3
"""Prepare independent, bounded local inputs for the compile-only baseline."""

import argparse
from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from datetime import datetime, timezone
import errno
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import stat
import subprocess
import time
import uuid


PROJECT_ROOT = Path("/home/my/workspace/autodrive/my-ad")
SOURCE_ROOTS = {
    "carla": PROJECT_ROOT / "third_party/carla",
    "ue": PROJECT_ROOT / "third_party/unreal-engine",
    "cmake_cache": PROJECT_ROOT / "artifacts/carla/cmake-ue-arm64",
}
ARTIFACT_ROOT = PROJECT_ROOT / "artifacts/carla-isolated-baseline"
IMAGE_ID = "sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064"
SNAPSHOT_NAMES = {"carla": "carla", "ue": "unreal-engine", "cmake_cache": "cmake-cache"}
SCOPE = dict.fromkeys((
    "engine_runtime_tested", "gpu_runtime_tested", "carla_runtime_accepted",
    "fault_reproduced", "profile_enabled",
), False)
LIMITS = {
    "scan_seconds": 120, "prepare_seconds": 7200, "validate_seconds": 7200,
    "max_entries": 2_000_000, "max_directory_entries": 50_000,
    "max_logical_bytes": 600 * 1024**3, "min_free_bytes": 256 * 1024**3,
    "build_growth_bytes": 64 * 1024**3, "max_manifest_bytes": 1024**3,
    "max_patch_bytes": 64 * 1024**2,
}
MAX_RECEIPT_BYTES = 1024**2
MAX_LINE_BYTES = 32 * 1024
MAX_DEF_BYTES = 1024**2
MAX_CACHE_PATHS = 512
CHUNK_BYTES = 1024**2
MANIFEST_PATH = "snapshot-manifest.jsonl"
LINK_PROFILE = "ue-gbh-compile-link-20261205"
LINK_OMISSIONS = tuple({
    "root": "carla", "path": "Unreal/CarlaUnreal/Binaries/LinuxArm64/" + name,
    "reason": "fixed final-link execution requires a newly produced executable and target receipt",
} for name in ("CarlaUnreal", "CarlaUnreal.target"))
DEF_NAMES = ("Definitions", "Includes", "Libraries", "Options")
ARCHIVES = (
    "liblibsqlite3.a", "LibCarla/libcarla-server.a", "_deps/zlib-build/libz.a",
    "_deps/libpng-build/libpng16.a", "_deps/rpclib-build/librpc.a",
)
CONTAINER_ROOTS = {
    "/workspace/carla": "carla", "/workspace/unreal-engine": "ue",
    "/artifacts/carla/cmake-ue-arm64": "cmake_cache",
}
PLUGIN_PATHS = (
    "Unreal/CarlaUnreal/Plugins/Carla/",
    "Unreal/CarlaUnreal/Plugins/CarlaTools/",
)
PLUGIN_LINKS = {
    prefix + name + ".def": "/artifacts/carla/cmake-ue-arm64/Unreal/" + name + ".def"
    for prefix in PLUGIN_PATHS for name in DEF_NAMES
}
SDK_BIN = ("Engine/Extras/ThirdPartyNotUE/SDKs/HostLinux/Linux_x64/"
           "v23_clang-18.1.0-rockylinux8/aarch64-unknown-linux-gnueabi/bin/")
IMAGE_LINKS = {
    SDK_BIN + name: "/usr/lib/llvm-18/bin/" + name for name in (
        "llvm-ar", "llvm-nm", "llvm-objcopy", "llvm-objdump", "llvm-ranlib",
        "llvm-readelf", "llvm-strip", "lld", "ld.lld",
    )
}
IMAGE_LINKS.update({
    "Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-ar": "/usr/bin/llvm-ar-18",
    "Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-objcopy": "/usr/bin/llvm-objcopy-18",
})
OMISSIONS = {
    "carla": {
        "Unreal/CarlaUnreal/DerivedDataCache": "runtime derived data; direct UBT only",
        "Unreal/CarlaUnreal/Saved/Logs": "historical runtime logs; not compile input",
    },
    "ue": {
        "Engine/DerivedDataCache": "runtime derived data; direct UBT only",
        "Engine/Saved/Logs": "historical runtime logs; not compile input",
    },
    "cmake_cache": {},
}
IDENTITY_FIELDS = ("st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns", "st_ctime_ns")
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
DIRECTORY_PINS = ContextVar("isolated_preparation_directory_pins", default=None)

# Explicit adjacent loading also works in isolated Python (-I -B -S).
_PROFILE_SPEC = importlib.util.spec_from_file_location(
    "carla_preparation_compile_profile", Path(__file__).with_name("ue_compile_profile.py"))
compile_profile = importlib.util.module_from_spec(_PROFILE_SPEC)
_PROFILE_SPEC.loader.exec_module(compile_profile)


class PreparationError(ValueError):
    """An unsafe, changed, incomplete, or over-budget preparation."""


def require(condition, message):
    if not condition:
        raise PreparationError(message)


def identity(metadata):
    return [getattr(metadata, name) for name in IDENTITY_FIELDS]


def relative_path(value, allow_root=False):
    require(type(value) is str and len(os.fsencode(value)) <= 4096,
            "relative path must be bounded text")
    if allow_root and value == "":
        return value
    require(value and not value.startswith("/") and "\\" not in value
            and "\0" not in value and all(p not in ("", ".", "..") for p in value.split("/")),
            f"unsafe relative path: {value!r}")
    return value


def absolute_path(value):
    path = Path(value)
    require(path.is_absolute() and path.anchor == "/" and ".." not in path.parts
            and "\\" not in str(path) and "\0" not in str(path),
            f"unsafe absolute path: {path}")
    require(str(path) == str(value), "absolute path must be canonical")
    return path


@contextmanager
def directory_fd(path):
    """Walk every ancestor without following links, including the leaf."""
    path = absolute_path(path)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open("/", flags)
    try:
        current = Path("/")
        for part in path.parts[1:]:
            following = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = following
            current = current / part
            pins = DIRECTORY_PINS.get()
            if pins is not None and current in pins[0]:
                metadata = os.fstat(fd)
                value = (metadata.st_dev, metadata.st_ino, metadata.st_mode)
                require(value == pins[1].setdefault(current, value),
                        f"pinned ancestor directory drift: {current}")
        yield fd
    finally:
        os.close(fd)


def pin_directories(paths):
    selected = {ancestor for path in paths for ancestor in (path, *path.parents)}
    return DIRECTORY_PINS.set((selected, {}))


def lstat_safe(path):
    path = absolute_path(path)
    if path == Path("/"):
        return path.lstat()
    with directory_fd(path.parent) as parent:
        return os.stat(path.name, dir_fd=parent, follow_symlinks=False)


@contextmanager
def regular_fd(path, expected=None, maximum=None, private=False):
    path = absolute_path(path)
    with directory_fd(path.parent) as parent, ExitStack() as stack:
        pinned = os.open(path.name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent)
        stack.callback(os.close, pinned)
        before = os.fstat(pinned)
        require(stat.S_ISREG(before.st_mode), f"not a regular file: {path}")
        require(maximum is None or before.st_size <= maximum, f"file exceeds bound: {path}")
        require(expected is None or identity(before) == expected, f"input drift: {path}")
        if private:
            require(before.st_uid == os.getuid() and before.st_nlink == 1
                    and not before.st_mode & 0o022, f"unsafe private file: {path}")
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC
        try:
            fd = os.open(f"/proc/self/fd/{pinned}", flags | os.O_NOATIME)
        except OSError as error:
            if error.errno != errno.EPERM:
                raise
            fd = os.open(f"/proc/self/fd/{pinned}", flags)
        stack.callback(os.close, fd)
        require(identity(os.fstat(fd)) == identity(before), f"input drift opening: {path}")
        yield fd, before
        require(identity(os.fstat(fd)) == identity(before)
                and identity(os.stat(path.name, dir_fd=parent, follow_symlinks=False))
                == identity(before)
                and identity(lstat_safe(path)) == identity(before),
                f"input drift reading: {path}")


class Budget:
    def __init__(self, limits, seconds):
        self.limits = limits
        self.deadline = time.monotonic() + seconds
        self.entries = 0
        self.logical_bytes = 0
        self.allocation_bytes = 0
        self.copied_bytes = 0
        self.copy_limit = limits["max_logical_bytes"]

    def check(self):
        require(time.monotonic() < self.deadline, "deadline exceeded")

    def add(self, record):
        self.check()
        self.entries += 1
        require(self.entries <= self.limits["max_entries"], "selected entry count exceeded")
        if record["type"] == "file":
            size = record["identity"][3]
            self.logical_bytes += size
            # Copies are dense. Budget block rounding and directory/receipt overhead.
            self.allocation_bytes += ((size + 4095) // 4096) * 4096
        else:
            self.allocation_bytes += 4096
        require(self.logical_bytes <= self.limits["max_logical_bytes"],
                "selected logical bytes exceeded")

    def consume_copy(self, count):
        self.check()
        require(self.copied_bytes + count <= min(self.copy_limit, self.limits["max_logical_bytes"]),
                "actual copy logical bytes exceeded")
        self.copied_bytes += count


def strict_json(data):
    def pairs(values):
        result = {}
        for key, value in values:
            require(key not in result, f"duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        return json.loads(data, object_pairs_hook=pairs,
                          parse_constant=lambda value: require(False, "nonfinite JSON"))
    except (ValueError, UnicodeError, RecursionError) as error:
        raise PreparationError(f"invalid JSON: {error}") from error


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
            + "\n").encode("ascii")


def json_equal(actual, expected):
    """Compare JSON values without Python's bool/int/float equality coercions."""
    return json_bytes(actual) == json_bytes(expected)


def hash_fd(fd, budget, destination=None, checkpoint=None, *, sealed_bytes):
    require(type(sealed_bytes) is int and sealed_bytes >= 0, "invalid sealed file size")
    digest = hashlib.sha256()
    size = 0
    while size < sealed_bytes:
        budget.check()
        block = os.read(fd, min(CHUNK_BYTES, sealed_bytes-size))
        require(block, "input shrank below sealed size")
        size += len(block)
        digest.update(block)
        if destination is not None:
            budget.consume_copy(len(block))
            destination.write(block)
        if checkpoint is not None:
            checkpoint(size)
    budget.check()
    require(not os.read(fd, 1), "input grew beyond sealed size")
    return size, digest.hexdigest()


def file_receipt(path, run_dir, maximum, budget, entries=None):
    with regular_fd(path, maximum=maximum, private=True) as (fd, metadata):
        size, digest = hash_fd(fd, budget, sealed_bytes=metadata.st_size)
    result = {"path": str(path.relative_to(run_dir)), "bytes": size, "sha256": digest}
    if entries is not None:
        result["entries"] = entries
    return result


def read_small(path, maximum, budget, private=False):
    with regular_fd(path, maximum=maximum, private=private) as (fd, _):
        budget.check()
        data = bytearray()
        while True:
            budget.check()
            block = os.read(fd, min(CHUNK_BYTES, maximum + 1 - len(data)))
            if not block:
                break
            data.extend(block)
            require(len(data) <= maximum, "bounded read exceeded")
        return bytes(data)


def write_new(path, data):
    with directory_fd(path.parent) as parent:
        fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                     | os.O_CLOEXEC, 0o600, dir_fd=parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)


class JsonlWriter:
    def __init__(self, path, maximum):
        self.path = path
        self.maximum = maximum
        self.size = 0
        self.entries = 0
        with directory_fd(path.parent) as parent:
            fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                         | os.O_CLOEXEC, 0o600, dir_fd=parent)
        self.stream = os.fdopen(fd, "wb")

    def append(self, value):
        line = json_bytes(value)
        require(len(line) <= MAX_LINE_BYTES, "manifest line bound exceeded")
        require(self.size + len(line) <= self.maximum, "manifest byte bound exceeded")
        self.stream.write(line)
        self.size += len(line)
        self.entries += 1

    def close(self):
        self.stream.close()


def jsonl_records(path, descriptor, budget):
    require(type(descriptor) is dict and type(descriptor.get("entries")) is int
            and 0 <= descriptor["entries"] <= budget.limits["max_entries"],
            "invalid JSONL entry bound")
    with regular_fd(path, maximum=budget.limits["max_manifest_bytes"], private=True) as (fd, _):
        digest = hashlib.sha256()
        count = size = 0
        with os.fdopen(os.dup(fd), "rb") as stream:
            while True:
                budget.check()
                line = stream.readline(MAX_LINE_BYTES + 1)
                if not line:
                    break
                require(len(line) <= MAX_LINE_BYTES and line.endswith(b"\n"),
                        "invalid/oversized JSONL line")
                size += len(line)
                count += 1
                require(count <= descriptor["entries"], "extra manifest entries")
                digest.update(line)
                yield strict_json(line)
        require(count == descriptor["entries"] and size == descriptor["bytes"]
                and digest.hexdigest() == descriptor["sha256"], "manifest receipt mismatch")


def readlink_safe(path, expected=None):
    with directory_fd(path.parent) as parent:
        before = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        require(stat.S_ISLNK(before.st_mode)
                and (expected is None or identity(before) == expected),
                f"symlink identity drift: {path}")
        target = os.readlink(path.name, dir_fd=parent)
        require(identity(os.stat(path.name, dir_fd=parent, follow_symlinks=False))
                == identity(before), f"symlink drift: {path}")
    return target


def mapped_container_path(token, roots):
    require(type(token) is str and token.startswith("/"), "generated path must be absolute")
    for prefix, key in CONTAINER_ROOTS.items():
        if token.startswith(prefix + "/"):
            relative = relative_path(token[len(prefix) + 1:])
            return key, relative, roots[key] / relative
    raise PreparationError(f"unknown generated path prefix: {token}")


def collapse_paths(paths):
    selected = []
    for path in sorted(set(paths)):
        if not any(path == parent or path.startswith(parent + "/") for parent in selected):
            selected.append(path)
    return selected


def cache_selection(roots, budget):
    contents = {}
    for name in DEF_NAMES:
        contents[name] = read_small(roots["cmake_cache"] / f"Unreal/{name}.def",
                                    MAX_DEF_BYTES, budget).decode("utf-8")
    includes = set()
    for token in contents["Includes"].strip().split(";"):
        if not token:
            continue
        key, relative, path = mapped_container_path(token, roots)
        require(stat.S_ISDIR(lstat_safe(path).st_mode), f"include directory missing: {token}")
        with directory_fd(path):
            pass
        if key == "cmake_cache":
            includes.add(relative)
            require(len(includes) <= MAX_CACHE_PATHS, "generated include path count exceeded")
    libraries = set()
    for token in contents["Libraries"].strip().split(";"):
        if not token:
            continue
        key, relative, path = mapped_container_path(token, roots)
        require(key == "cmake_cache" and relative in ARCHIVES,
                f"unexpected generated archive: {token}")
        require(stat.S_ISREG(lstat_safe(path).st_mode), f"archive missing: {token}")
        libraries.add(relative)
    require(libraries == set(ARCHIVES), "missing expected generated archive")
    # Definitions/options may contain quoted absolute path values, not just path tokens.
    for name in ("Definitions", "Options"):
        for token in re.findall(r"/[^\s;\"']+", contents[name]):
            mapped_container_path(token, roots)
    selected = collapse_paths([*(f"Unreal/{name}.def" for name in DEF_NAMES),
                               *ARCHIVES, *includes])
    require(sum(len(os.fsencode(path)) for path in selected) <= 64 * 1024,
            "generated selection path bytes exceeded")
    return selected


def link_mapping(root, relative, original_target, roots, snapshots):
    if root == "ue" and relative in IMAGE_LINKS:
        require(original_target == IMAGE_LINKS[relative], "wrong image-tool link target")
        return original_target, "image"
    if root == "carla" and relative in PLUGIN_LINKS:
        name = Path(relative).name
        require(original_target == PLUGIN_LINKS[relative],
                "unexpected generated plugin symlink")
        target = snapshots["cmake_cache"] / "Unreal" / name
    else:
        require(original_target and "\\" not in original_target and "\0" not in original_target,
                "invalid symlink target")
        original = Path(os.path.normpath(
            original_target if original_target.startswith("/")
            else str((roots[root] / relative).parent / original_target)))
        target = None
        for key, source in roots.items():
            if original.is_relative_to(source):
                target = snapshots[key] / original.relative_to(source)
                break
        require(target is not None, f"escaping symlink: {root}/{relative} -> {original_target}")
    return os.path.relpath(target, (snapshots[root] / relative).parent), "snapshot"


def walk_selected(root, source, prefixes, budget, apply_omissions=True, profile="control"):
    """Stream deterministic metadata using bounded directory listings and depth."""
    def visit(relative, depth=0, descend=True):
        budget.check()
        require(depth <= 128, "directory depth bound exceeded")
        path = source / relative
        metadata = lstat_safe(path)
        kind = ("file" if stat.S_ISREG(metadata.st_mode) else
                "directory" if stat.S_ISDIR(metadata.st_mode) else
                "symlink" if stat.S_ISLNK(metadata.st_mode) else "special")
        require(kind != "special", f"special selected input: {path}")
        record = {"root": root, "path": relative, "type": kind, "identity": identity(metadata)}
        if kind == "symlink":
            record["original_target"] = readlink_safe(path, record["identity"])
        budget.add(record)
        yield record
        if kind == "directory" and descend:
            with directory_fd(path) as fd:
                require(identity(os.fstat(fd)) == record["identity"], f"directory drift: {path}")
                names = []
                with os.scandir(fd) as iterator:
                    for entry in iterator:
                        budget.check()
                        names.append(entry.name)
                        require(len(names) <= budget.limits["max_directory_entries"],
                                "per-directory entry bound exceeded")
                for name in sorted(names):
                    child = name if not relative else relative + "/" + name
                    relative_path(child)
                    omitted = child in OMISSIONS[root] or (
                        profile in (compile_profile.PROFILE, LINK_PROFILE) and any(
                            item["root"] == root and item["path"] == child
                            for item in compile_profile.OMISSIONS)) or (
                        profile == LINK_PROFILE and any(
                            item["root"] == root and item["path"] == child for item in LINK_OMISSIONS))
                    if not apply_omissions or not omitted:
                        yield from visit(child, depth + 1)
                require(identity(os.fstat(fd)) == record["identity"]
                        and identity(lstat_safe(path)) == record["identity"],
                        f"directory drift during scan: {path}")
    if "" not in prefixes:
        yield from visit("", descend=False)
    for prefix in prefixes:
        relative_path(prefix, allow_root=True)
        yield from visit(prefix)


def git_bytes(root, args, maximum, budget, allowed_returncodes=(0,)):
    """Use fixed Git and a minimal environment; configured filters are checked separately."""
    with directory_fd(root / ".git"):
        pass
    env = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C",
           "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1",
           "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_ALLOW_PROTOCOL": "",
           "GIT_CEILING_DIRECTORIES": str(root.parent)}
    command = ["/usr/bin/git", "--no-pager", "--no-optional-locks",
               "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
               "-c", "protocol.allow=never", "-C", str(root), *args]
    result = bytearray()
    errors = bytearray()
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env=env, start_new_session=True, umask=0o077) as process:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ, result)
                selector.register(process.stderr, selectors.EVENT_READ, errors)
                while selector.get_map():
                    budget.check()
                    for key, _ in selector.select(min(0.1, max(0, budget.deadline-time.monotonic()))):
                        block = os.read(key.fileobj.fileno(), 65536)
                        if not block:
                            selector.unregister(key.fileobj)
                            continue
                        key.data.extend(block)
                        require(len(result) <= maximum and len(errors) <= 65536,
                                "git output bound exceeded")
            process.wait(timeout=max(0.001, budget.deadline-time.monotonic()))
            require(process.returncode in allowed_returncodes, "git identity command failed: "
                    + errors.decode("utf-8", "replace")[:2000])
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
    return bytes(result)


def git_identity(root, budget):
    filters = git_bytes(root, ["config", "--includes", "--null", "--name-only",
                              "--get-regexp", r"^filter\..*\.(clean|process)$"],
                        65536, budget, allowed_returncodes=(0, 1))
    require(not filters, "configured Git clean/process filters are forbidden")
    head = git_bytes(root, ["rev-parse", "--verify", "HEAD"], 256, budget).decode().strip()
    require(re.fullmatch(r"[0-9a-f]{40,64}", head) is not None, "invalid git HEAD")
    patch = git_bytes(root, ["diff", "--no-ext-diff", "--no-textconv", "--binary",
                            "HEAD", "--", "."], budget.limits["max_patch_bytes"], budget)
    return head, patch


def check_space(path, remaining_allocation, limits):
    free = shutil.disk_usage(path).free
    require(free >= remaining_allocation + limits["min_free_bytes"]
            + limits["build_growth_bytes"], "insufficient free space for allocation + growth + reserve")
    return free


def ensure_directory(path, mode=0o700):
    with directory_fd(path.parent) as parent:
        os.mkdir(path.name, mode, dir_fd=parent)
    with directory_fd(path):
        pass


def private_directory(path):
    with directory_fd(path) as fd:
        metadata = os.fstat(fd)
        require(metadata.st_uid == os.getuid() and not metadata.st_mode & 0o022,
                f"unsafe private directory ownership/permissions: {path}")


def snapshot_parent(path, root):
    require(path.is_relative_to(root), "copy outside snapshot")
    relative = path.parent.relative_to(root)
    current = root
    for part in relative.parts:
        current = current / part
        try:
            ensure_directory(current)
        except FileExistsError:
            private_directory(current)


def copy_record(record, sources, snapshots, budget, checkpoint=None):
    root, relative = record["root"], record["path"]
    source = sources[root] / relative
    destination = snapshots[root] / relative
    expected = record["identity"]
    require(identity(lstat_safe(source)) == expected, f"source drift before copy: {source}")
    if record["type"] == "directory":
        if relative:
            snapshot_parent(destination, snapshots[root])
            try:
                ensure_directory(destination)
            except FileExistsError:
                private_directory(destination)
        return None
    snapshot_parent(destination, snapshots[root])
    manifest = {"root": root, "path": relative, "type": record["type"],
                "source_identity": expected}
    if record["type"] == "symlink":
        original = readlink_safe(source, expected)
        require(original == record["original_target"], "source link drift")
        target, scope = link_mapping(root, relative, original, sources, snapshots)
        with directory_fd(destination.parent) as parent:
            os.symlink(target, destination.name, dir_fd=parent)
        manifest.update(original_target=original, target=target, target_scope=scope)
    else:
        with regular_fd(source, expected=expected) as (fd, _):
            with directory_fd(destination.parent) as parent:
                out = os.open(destination.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                              | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=parent)
            with os.fdopen(out, "wb") as stream:
                size, digest = hash_fd(fd, budget, stream, checkpoint, sealed_bytes=expected[3])
                # Preserve executability, give the user write access, strip special bits.
                os.fchmod(stream.fileno(), 0o700 if expected[2] & 0o111 else 0o600)
            require(size == expected[3], "source size changed during copy")
        manifest.update(bytes=size, sha256=digest)
    return manifest


def base_receipt(sources, run_dir, limits, profile="control"):
    require(type(profile) is str and profile in ("control", compile_profile.PROFILE, LINK_PROFILE),
            "unknown preparation profile")
    snapshots = {key: run_dir / "snapshot" / name for key, name in SNAPSHOT_NAMES.items()}
    report = {
        "schema_version": 1, "status": "PLAN_ONLY", "run_dir": str(run_dir),
        "source_roots": {key: str(path) for key, path in sources.items()},
        "snapshot_roots": {key: str(path) for key, path in snapshots.items()},
        "image_id": IMAGE_ID, "scope": dict(SCOPE),
        "snapshot_manifest": {"path": MANIFEST_PATH, "bytes": 0, "sha256": EMPTY_SHA256,
                              "entries": 0},
        "source_identity": {},
        "cache_policy": {
            "copied_categories": [
                "selected local source and build inputs, including existing PCH/objects/libraries",
                "fixed generated CMake definitions, five archives and selected include directories",
            ],
            "omitted_categories": [
                {"root": key, "path": path, "reason": reason}
                for key in sources for path, reason in OMISSIONS[key].items()
            ] + [{"root": "cmake_cache", "path": "unselected paths",
                  "reason": "only generated definitions, fixed archives and include trees selected"}],
            "unknowns": [
                "cached PCH/object/library source provenance and reuse are unproved",
                "transitive build dependency closure is unknown",
                "original snapshot is not atomic; concurrent change away and back is not excluded",
                "runtime assets and RECASTBUILDER_PATH executable use are not accepted by compile-only preparation",
            ],
            "source_to_binary": "UNKNOWN",
        },
        "limits": dict(limits),
        "selection": {"logical_bytes": 0, "allocation_bytes": 0, "entries": 0,
                      "cache_paths": [], "omissions": []},
        "verification": {"originals_unchanged": False, "independent_inodes": False,
                         "full_snapshot_hashes": False, "atomic_source_snapshot": False},
        "errors": [],
    }
    if profile in (compile_profile.PROFILE, LINK_PROFILE):
        report.update(
            schema_version=2, profile=compile_profile.PROFILE,
            compile_input_manifest={"path": compile_profile.EFFECTIVE_MANIFEST_PATH,
                                    "bytes": 0, "sha256": EMPTY_SHA256, "entries": 0},
            compile_overlay={"path": compile_profile.OVERLAY_PATH,
                             "bytes": 0, "sha256": EMPTY_SHA256})
        report["cache_policy"]["omitted_categories"].extend(
            dict(item) for item in compile_profile.OMISSIONS)
        report["cache_policy"]["copied_categories"][0] = (
            "selected local source and build inputs, excluding fixed target LinuxArm64 C++ caches")
        if profile == LINK_PROFILE:
            report.update(schema_version=3, execution_profile=LINK_PROFILE)
            report["cache_policy"]["omitted_categories"].extend(dict(item) for item in LINK_OMISSIONS)
    return report


def load_compile_catalog():
    return compile_profile.load_catalog(
        Path(__file__).absolute().parents[2] / "config/carla" / compile_profile.CATALOG_NAME)


def compile_cost(catalog, limits):
    """Bound all extra writes, two selected patch fixtures, and sealed metadata."""
    changes = catalog["changes"]
    # Include rewrites by git apply and the two fixture base copies, conservatively.
    treatment = sum(row["effective"]["bytes"] for row in changes)
    selected = sum(row["base"]["bytes"] for row in changes if row["base"] is not None)
    patches = sum(row["identity"]["bytes"] for row in catalog["patches"])
    metadata = limits["max_manifest_bytes"] + 2 * MAX_RECEIPT_BYTES
    logical = 8 * (selected + treatment) + 2 * patches + metadata
    entries = 8 * len(changes) + 2 * len(catalog["patches"]) + 20
    return {"logical_bytes": logical, "entries": entries,
            "allocation_bytes": logical + entries * 4096}


def check_compile_budget(budget, cost):
    budget.check()
    require(budget.logical_bytes + cost["logical_bytes"] <= budget.limits["max_logical_bytes"],
            "added compile inputs/metadata logical bytes exceeded")
    require(budget.entries + cost["entries"] <= budget.limits["max_entries"],
            "added compile inputs/metadata entry count exceeded")


def pinned_compile_inputs(catalog, budget):
    """Read only the fixed canonical Git objects, never author working-tree files."""
    result = {}
    rows = [*catalog["patches"],
            *({"source": row["source"], "identity": row["effective"]}
              for row in catalog["changes"] if row["kind"] == "PINNED_HEADER")]
    for row in rows:
        source = row["source"]
        require(source["commit"] == compile_profile.SOURCE_COMMIT, "pinned commit differs")
        name = source["commit"] + ":" + source["path"]
        blob = git_bytes(PROJECT_ROOT, ["rev-parse", "--verify", name], 128, budget).decode().strip()
        require(blob == source["blob"], "pinned Git blob differs")
        data = git_bytes(PROJECT_ROOT, ["show", name], row["identity"]["bytes"], budget)
        require(compile_profile.identity(data) == row["identity"], "pinned Git bytes differ")
        result[source["path"]] = data
    return result


@contextmanager
def compile_fixture(parent):
    name = "compile-fixture-" + uuid.uuid4().hex
    path = parent / name
    ensure_directory(path)
    try:
        yield path
    finally:
        with directory_fd(parent) as fd:
            shutil.rmtree(name, dir_fd=fd)


def fixed_proposals(base, pinned, catalog, budget, fixture_parent):
    """Run only fixed default-whitespace git apply in two disposable selected fixtures."""
    require(set(base) == set(compile_profile.SOURCE_PATHS), "selected base paths differ")
    outputs = []
    with compile_fixture(fixture_parent) as temporary:
        for label, order in (("gbh", (0, 1, 2)), ("hbg", (2, 1, 0))):
            check_space(fixture_parent, compile_cost(catalog, budget.limits)["allocation_bytes"],
                        budget.limits)
            root = temporary / label
            ensure_directory(root)
            # git apply is intentionally used without --index or any whitespace exemptions.
            ensure_directory(root / ".git")
            for (key, path), data in base.items():
                destination = root / path if key == "ue" else root / "carla" / path
                snapshot_parent(destination, root)
                budget.consume_copy(len(data))
                write_new(destination, data)
            for index in order:
                budget.check()
                check_space(fixture_parent, compile_cost(catalog, budget.limits)["allocation_bytes"],
                            budget.limits)
                row = catalog["patches"][index]
                patch = root / ("fixed-" + str(index) + ".patch")
                data = pinned[row["source"]["path"]]
                budget.consume_copy(len(data))
                write_new(patch, data)
                git_bytes(root, ["apply", "--check", str(patch)], 65536, budget)
                git_bytes(root, ["apply", str(patch)], 65536, budget)
                budget.consume_copy(sum(row["effective"]["bytes"]
                                        for row in catalog["changes"]
                                        if row["kind"] == "SOURCE_TREATMENT"))
            outputs.append({
                key: read_small(root / path if key[0] == "ue" else root / "carla" / path,
                                2 * 1024**2, budget, private=True)
                for key in base for path in (key[1],)})
    require(outputs[0] == outputs[1], "fixed patch orders disagree")
    for row in catalog["changes"]:
        if row["proposal"] is not None:
            require(compile_profile.identity(outputs[0][(row["root"], row["path"])])
                    == row["proposal"], "fixed proposal identity differs")
    return outputs[0]


def effective_records(base_records, catalog):
    """Merge the six headers into the existing deterministic depth-first manifest order."""
    changes = {(row["root"], row["path"]): row for row in catalog["changes"]}
    pending = sorted((key for key, row in changes.items() if row["kind"] == "PINNED_HEADER"),
                     key=lambda key: tuple(key[1].split("/")))

    def header(key):
        return {"root": key[0], "path": key[1], "type": "file",
                **changes[key]["effective"], "origin": "PINNED_HEADER"}

    last_root = None
    for row in base_records:
        key = (row["root"], row["path"])
        if last_root is not None and key[0] != last_root:
            while pending and pending[0][0] == last_root:
                yield header(pending.pop(0))
        last_root = key[0]
        while pending and key[0] == pending[0][0] and (
                tuple(pending[0][1].split("/")) < tuple(key[1].split("/"))):
            yield header(pending.pop(0))
        require(key not in pending, "pinned header already exists in base")
        if row["type"] == "symlink":
            require(key not in changes, "overlay selected symlink")
            yield row
        else:
            change = changes.get(key)
            if change is not None:
                require(change["base"] == {"bytes": row["bytes"], "sha256": row["sha256"]},
                        "catalog base manifest mismatch")
            yield {"root": row["root"], "path": row["path"], "type": "file",
                   **(change["effective"] if change is not None else
                      {"bytes": row["bytes"], "sha256": row["sha256"]}),
                   "origin": "FIXED_TREATMENT" if change else "ORIGINAL_COPY"}
    for key in pending:
        yield header(key)


def overlay_document(report, catalog):
    return {
        "schema_version": 1, "profile": compile_profile.PROFILE,
        "source_commit": compile_profile.SOURCE_COMMIT,
        "catalog": {"bytes": compile_profile.CATALOG_BYTES,
                    "sha256": compile_profile.CATALOG_SHA256},
        "base_manifest": report["snapshot_manifest"],
        "effective_manifest": report["compile_input_manifest"],
        "omissions": [dict(item) for item in compile_profile.OMISSIONS],
        "changes": [
            {**{key: row[key] for key in (
                "root", "path", "kind", "base", "proposal", "effective")},
             "source": row["source"] if row["kind"] == "PINNED_HEADER" else None}
            for row in catalog["changes"]],
    }


def apply_compile_overlay(run_dir, snapshots, report, catalog, budget):
    base = {}
    for row in catalog["changes"]:
        if row["base"] is not None:
            key = (row["root"], row["path"])
            data = read_small(snapshots[key[0]] / key[1], row["base"]["bytes"],
                              budget, private=True)
            require(compile_profile.identity(data) == row["base"], "fixed base input differs")
            base[key] = data
    pinned = pinned_compile_inputs(catalog, budget)
    proposals = fixed_proposals(base, pinned, catalog, budget, run_dir)
    effective = compile_profile.treat_proposals(proposals)
    for row in catalog["changes"]:
        key = (row["root"], row["path"])
        data = (pinned[row["source"]["path"]] if row["kind"] == "PINNED_HEADER"
                else effective[key])
        require(compile_profile.identity(data) == row["effective"], "fixed treatment bytes differ")
        destination = snapshots[key[0]] / key[1]
        check_space(run_dir, compile_cost(catalog, budget.limits)["allocation_bytes"], budget.limits)
        budget.consume_copy(len(data))
        if row["kind"] == "PINNED_HEADER":
            snapshot_parent(destination, snapshots[key[0]])
            write_new(destination, data)
        else:
            with regular_fd(destination, private=True) as (_, metadata):
                previous = identity(metadata)
            temporary = destination.with_name(destination.name + "-compile-" + uuid.uuid4().hex)
            write_new(temporary, data)
            with directory_fd(destination.parent) as parent:
                require(identity(os.stat(destination.name, dir_fd=parent, follow_symlinks=False))
                        == previous, "snapshot drift before fixed replacement")
                os.replace(temporary.name, destination.name, src_dir_fd=parent, dst_dir_fd=parent)
    writer = JsonlWriter(run_dir / compile_profile.EFFECTIVE_MANIFEST_PATH,
                         budget.limits["max_manifest_bytes"])
    try:
        records = jsonl_records(run_dir / MANIFEST_PATH, report["snapshot_manifest"], budget)
        for row in effective_records(records, catalog):
            writer.append(row)
    finally:
        writer.close()
    report["compile_input_manifest"] = file_receipt(
        writer.path, run_dir, budget.limits["max_manifest_bytes"], budget, writer.entries)
    data = json_bytes(overlay_document(report, catalog))
    require(len(data) <= MAX_RECEIPT_BYTES, "overlay receipt too large")
    write_new(run_dir / compile_profile.OVERLAY_PATH, data)
    report["compile_overlay"] = file_receipt(
        run_dir / compile_profile.OVERLAY_PATH, run_dir, MAX_RECEIPT_BYTES, budget)


def write_report(run_dir, report):
    data = json_bytes(report)
    require(len(data) <= MAX_RECEIPT_BYTES, "preparation receipt bound exceeded")
    temp = run_dir / ("preparation-" + uuid.uuid4().hex + ".tmp")
    write_new(temp, data)
    with directory_fd(run_dir) as parent:
        os.replace(temp.name, "preparation.json", src_dir_fd=parent, dst_dir_fd=parent)


def prepare_baseline(sources, artifact_root, execute=False, limits=None, *, profile="control"):
    """Parameterized local fixture API; CLI always supplies the fixed roots/limits."""
    limits = dict(LIMITS if limits is None else limits)
    sources = {key: absolute_path(value) for key, value in sources.items()}
    require(sources.keys() == SOURCE_ROOTS.keys(), "exactly three input roots required")
    artifact_root = absolute_path(artifact_root)
    for key, path in sources.items():
        for other, candidate in sources.items():
            require(key == other or not path.is_relative_to(candidate), "overlapping source roots")
        require(not artifact_root.is_relative_to(path) and not path.is_relative_to(artifact_root),
                "artifact and source roots overlap")
    run_name = "baseline-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex
    run_dir = artifact_root / run_name
    report = base_receipt(sources, run_dir, limits, profile)
    snapshots = {key: Path(path) for key, path in report["snapshot_roots"].items()}
    stage = "initialization"
    writers = []
    log = None
    created_run = False
    scan_budget = None
    catalog = None
    compile_reserve = {"logical_bytes": 0, "allocation_bytes": 0, "entries": 0}
    metadata_budget = (4 * limits["max_manifest_bytes"] + 2 * limits["max_patch_bytes"]
                       + 2 * MAX_RECEIPT_BYTES)
    pin_token = pin_directories([run_dir, *sources.values()])
    try:
        if profile in (compile_profile.PROFILE, LINK_PROFILE):
            catalog = load_compile_catalog()
            compile_reserve = compile_cost(catalog, limits)
            metadata_budget += compile_reserve["allocation_bytes"]
        if execute:
            try:
                ensure_directory(artifact_root)
            except FileExistsError:
                private_directory(artifact_root)
            ensure_directory(run_dir)
            created_run = True
            for path in (run_dir / "snapshot", run_dir / "output", run_dir / "source-identity"):
                ensure_directory(path)
            for path in snapshots.values():
                ensure_directory(path)
            report["status"] = "ISOLATED_BASELINE_PREPARE_FAILED"
            report["errors"] = [{"stage": stage, "code": "incomplete", "message": "not completed"}]
            write_report(run_dir, report)
            log = JsonlWriter(run_dir / "preparation-log.jsonl", MAX_RECEIPT_BYTES)
        for path in sources.values():
            with directory_fd(path):
                pass
        if execute:
            stage = "space-preflight"
            check_space(run_dir, metadata_budget, limits)
        stage = "selected-scan"
        budget = Budget(limits, limits["scan_seconds"])
        scan_budget = budget
        cache_paths = cache_selection(sources, budget)
        report["selection"]["cache_paths"] = cache_paths
        identities = {}
        for root, source in sources.items():
            head, patch = (None, b"") if root == "cmake_cache" else git_identity(source, budget)
            if execute:
                patch_path = run_dir / f"source-identity/{root}-tracked.patch"
                write_new(patch_path, patch)
                identities[root] = JsonlWriter(run_dir / f"source-identity/{root}-bounded.jsonl",
                                               limits["max_manifest_bytes"])
                writers.append(identities[root])
                report["source_identity"][root] = {
                    "head": head,
                    "tracked_patch": file_receipt(patch_path, run_dir, limits["max_patch_bytes"], budget),
                }
            else:
                report["source_identity"][root] = {
                    "head": head,
                    "tracked_patch": {"path": f"source-identity/{root}-tracked.patch",
                                      "bytes": len(patch), "sha256": hashlib.sha256(patch).hexdigest()},
                    "bounded_identity": {"path": f"source-identity/{root}-bounded.jsonl",
                                         "bytes": 0, "sha256": EMPTY_SHA256, "entries": 0},
                }
            prefixes = cache_paths if root == "cmake_cache" else [""]
            for record in walk_selected(root, source, prefixes, budget, profile=profile):
                if record["type"] == "symlink":
                    link_mapping(root, record["path"], record["original_target"], sources, snapshots)
                if execute:
                    identities[root].append(record)
                    if budget.entries % 4096 == 0:
                        check_space(run_dir, metadata_budget, limits)
            if execute:
                identities[root].close()
                report["source_identity"][root]["bounded_identity"] = file_receipt(
                    identities[root].path, run_dir, limits["max_manifest_bytes"], budget,
                    entries=identities[root].entries)
        report["selection"].update(logical_bytes=budget.logical_bytes, entries=budget.entries,
                                   allocation_bytes=budget.allocation_bytes)
        report["selection"]["omissions"] = [
            entry for entry in report["cache_policy"]["omitted_categories"]
        ]
        if catalog is not None:
            check_compile_budget(budget, compile_reserve)
        stage = "space-preflight"
        # Plan mode finds an existing ancestor and does not create any directory.
        space_root = artifact_root
        while not space_root.exists():
            space_root = space_root.parent
        with directory_fd(space_root):
            pass
        check_space(space_root, budget.allocation_bytes + metadata_budget, limits)
        if not execute:
            return report
        log.append({"stage": stage, "selection": report["selection"]})
        stage = "copy"
        copy_budget = Budget(limits, limits["prepare_seconds"])
        copy_budget.copy_limit = budget.logical_bytes + compile_reserve["logical_bytes"]
        manifest = JsonlWriter(run_dir / MANIFEST_PATH, limits["max_manifest_bytes"])
        writers.append(manifest)
        remaining = budget.allocation_bytes + metadata_budget
        for root in sources:
            descriptor = report["source_identity"][root]["bounded_identity"]
            for record in jsonl_records(run_dir / descriptor["path"], descriptor, copy_budget):
                check_space(run_dir, remaining, limits)
                entry = copy_record(record, sources, snapshots, copy_budget, checkpoint=lambda size:
                                    check_space(run_dir, max(0, remaining-size), limits))
                if entry is not None:
                    manifest.append(entry)
                remaining -= (((record["identity"][3] + 4095) // 4096) * 4096
                              if record["type"] == "file" else 4096)
        require(copy_budget.copied_bytes == report["selection"]["logical_bytes"],
                "actual copy byte count differs from sealed selection")
        manifest.close()
        report["snapshot_manifest"] = file_receipt(
            manifest.path, run_dir, limits["max_manifest_bytes"], copy_budget, manifest.entries)
        report["status"] = "ISOLATED_BASELINE_PREPARED"
        report["errors"] = []
        report["verification"].update(originals_unchanged=True, independent_inodes=True,
                                      full_snapshot_hashes=True)
        stage = "full-verification"
        _validate_prepared_snapshot(run_dir, sources, artifact_root, limits,
                                    check_snapshot=True, candidate_report=report,
                                    base_only=catalog is not None)
        if catalog is not None:
            stage = "fixed-compile-overlay"
            check_space(run_dir, compile_reserve["allocation_bytes"], limits)
            apply_compile_overlay(run_dir, snapshots, report, catalog, copy_budget)
            stage = "effective-verification"
            _validate_prepared_snapshot(run_dir, sources, artifact_root, limits,
                                        check_snapshot=True, candidate_report=report)
        log.append({"stage": stage, "status": report["status"]})
        write_report(run_dir, report)
        return report
    except (OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        report["status"] = "ISOLATED_BASELINE_PREPARE_FAILED"
        report["verification"].update(originals_unchanged=False, independent_inodes=False,
                                      full_snapshot_hashes=False)
        report["errors"] = [{"stage": stage, "code": type(error).__name__,
                             "message": str(error)[:4000]}]
        partial_scan = None
        if stage == "selected-scan" and scan_budget is not None:
            partial_scan = {
                "complete": False, "entries_observed": scan_budget.entries,
                "logical_bytes_observed": scan_budget.logical_bytes,
                "allocation_bytes_observed": scan_budget.allocation_bytes,
            }
            report["errors"][0]["message"] += (
                "; incomplete selected scan progress: " + json.dumps(partial_scan, sort_keys=True))
        if created_run:
            if log is not None:
                event = {"stage": stage, "error": report["errors"][0]}
                if partial_scan is not None:
                    event["partial_scan"] = partial_scan
                log.append(event)
            write_report(run_dir, report)
        return report
    finally:
        for writer in writers:
            writer.close()
        if log is not None:
            log.close()
        DIRECTORY_PINS.reset(pin_token)


def descriptor_path(run_dir, descriptor, expected):
    require(type(descriptor) is dict and descriptor.get("path") == expected,
            "unexpected identity/manifest receipt path")
    relative_path(descriptor["path"])
    require(type(descriptor.get("bytes")) is int and descriptor["bytes"] >= 0
            and type(descriptor.get("sha256")) is str
            and re.fullmatch(r"[0-9a-f]{64}", descriptor["sha256"]) is not None,
            "invalid file receipt")
    return run_dir / expected


def check_descriptor(run_dir, descriptor, expected, maximum, budget, entries=False, *, strict=False):
    if strict:
        require(type(descriptor) is dict
                and set(descriptor) == ({"path", "bytes", "sha256", "entries"} if entries else
                                        {"path", "bytes", "sha256"})
                and type(descriptor.get("bytes")) is int and 0 <= descriptor["bytes"] <= maximum
                and (not entries or (type(descriptor.get("entries")) is int
                     and 0 <= descriptor["entries"] <= budget.limits["max_entries"])),
                "invalid strict file receipt")
    path = descriptor_path(run_dir, descriptor, expected)
    actual = file_receipt(path, run_dir, maximum, budget,
                          descriptor.get("entries") if entries else None)
    require(actual == descriptor, f"identity receipt mismatch: {expected}")
    return path


def validate_link_target(snapshot_root, path, target, snapshots, budget):
    """Resolve link chains lexically, checking every actual component without escape."""
    require(not target.startswith("/"), "snapshot link must be relative")
    candidate = Path(os.path.normpath(str(path.parent / target)))
    snapshot_base = snapshot_root.parent
    require(any(candidate.is_relative_to(root) for root in snapshots.values()), "snapshot link escape")
    pending = list(candidate.relative_to(snapshot_base).parts)
    current = snapshot_base
    links = 0
    while pending:
        budget.check()
        current = current / pending.pop(0)
        metadata = lstat_safe(current)
        if stat.S_ISLNK(metadata.st_mode):
            links += 1
            require(links <= 40, "cyclic/overdeep symlink chain")
            next_target = readlink_safe(current)
            require(not next_target.startswith("/"), "external link in snapshot chain")
            candidate = Path(os.path.normpath(str(current.parent / next_target)))
            require(any(candidate.is_relative_to(root) for root in snapshots.values()),
                    "snapshot symlink chain escapes")
            pending = [*candidate.relative_to(snapshot_base).parts, *pending]
            current = snapshot_base
        else:
            require(stat.S_ISDIR(metadata.st_mode) if pending
                    else stat.S_ISDIR(metadata.st_mode) or stat.S_ISREG(metadata.st_mode),
                    "invalid symlink target type")


def validate_compile_metadata(run_dir, report, catalog, budget):
    effective_path = check_descriptor(
        run_dir, report["compile_input_manifest"], compile_profile.EFFECTIVE_MANIFEST_PATH,
        budget.limits["max_manifest_bytes"], budget, entries=True, strict=True)
    overlay_path = check_descriptor(
        run_dir, report["compile_overlay"], compile_profile.OVERLAY_PATH,
        MAX_RECEIPT_BYTES, budget, strict=True)
    overlay = strict_json(read_small(overlay_path, MAX_RECEIPT_BYTES, budget, private=True))
    require(json_equal(overlay, overlay_document(report, catalog)), "fixed overlay receipt differs")
    base = jsonl_records(run_dir / MANIFEST_PATH, report["snapshot_manifest"], budget)
    actual = jsonl_records(effective_path, report["compile_input_manifest"], budget)
    for expected in effective_records(base, catalog):
        require(json_equal(next(actual, None), expected), "effective manifest identity/origin differs")
    require(next(actual, None) is None, "extra effective manifest paths")


def with_header_names(records):
    """Merge six fixed new names with the original directory/name stream."""
    pending = sorted((path for _, path in compile_profile.HEADER_PATHS),
                     key=lambda path: tuple(path.split("/")))
    for row in records:
        while pending and tuple(pending[0].split("/")) < tuple(row["path"].split("/")):
            yield {"path": pending.pop(0), "type": "file"}
        yield row
    for path in pending:
        yield {"path": path, "type": "file"}


def _validate_prepared_snapshot(run_dir, sources, artifact_root, limits, check_snapshot,
                               candidate_report=None, *, base_only=False):
    """Internal fixture API. The two public wrappers always use the fixed roots."""
    run_dir = absolute_path(run_dir)
    require(run_dir.parent == artifact_root and re.fullmatch(
        r"baseline-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}", run_dir.name), "unexpected run directory")
    private_directory(run_dir)
    private_directory(artifact_root)
    for name in ("output", "source-identity"):
        private_directory(run_dir / name)
    if check_snapshot:
        private_directory(run_dir / "snapshot")
    budget = Budget(limits, limits["validate_seconds"])
    receipt_path = run_dir / "preparation.json"
    receipt_data = read_small(receipt_path, MAX_RECEIPT_BYTES, budget, private=True)
    report = strict_json(receipt_data) if candidate_report is None else candidate_report
    require(type(report) is dict and type(report.get("schema_version")) is int
            and report["schema_version"] in (1, 2, 3), "unknown preparation schema")
    profile = {1: "control", 2: compile_profile.PROFILE, 3: LINK_PROFILE}[report["schema_version"]]
    fields = {
        "schema_version", "status", "run_dir", "source_roots", "snapshot_roots", "image_id",
        "scope", "snapshot_manifest", "source_identity", "cache_policy", "limits",
        "selection", "verification", "errors",
    }
    if report["schema_version"] in (2, 3):
        fields.update(("profile", "compile_input_manifest", "compile_overlay"))
        require(report.get("profile") == compile_profile.PROFILE, "preparation profile differs")
        if report["schema_version"] == 3:
            fields.add("execution_profile")
            require(report.get("execution_profile") == LINK_PROFILE, "preparation execution profile differs")
    require(set(report) == fields, "preparation fields differ")
    catalog = load_compile_catalog() if profile in (compile_profile.PROFILE, LINK_PROFILE) else None
    same = json_equal if catalog is not None else lambda actual, expected: actual == expected
    changes = ({(row["root"], row["path"]): row for row in catalog["changes"]}
               if catalog is not None else {})
    fixed_base = {key: row["base"] for key, row in changes.items() if row["base"] is not None}
    if catalog is not None:
        fixed_base.update(compile_profile.vulkan_identities(catalog))
    fixed_seen = set()
    expected = base_receipt(sources, run_dir, limits, profile)
    for key in ("run_dir", "source_roots", "snapshot_roots", "image_id", "scope", "limits",
                "cache_policy"):
        require(same(report[key], expected[key]), f"preparation {key} differs")
    require(report["status"] == "ISOLATED_BASELINE_PREPARED" and report["errors"] == [],
            "preparation is not prepared")
    require(all(type(value) is bool and value is False for value in report["scope"].values()),
            "runtime scope must remain false")
    require(type(report["verification"]) is dict
            and all(type(value) is bool for value in report["verification"].values())
            and report["verification"] == {
        "originals_unchanged": True, "independent_inodes": True, "full_snapshot_hashes": True,
        "atomic_source_snapshot": False,
    }, "verification claims differ")
    require(type(report["source_identity"]) is dict
            and set(report["source_identity"]) == set(sources), "source identity roots differ")
    require(type(report["selection"]) is dict and set(report["selection"]) == {
        "logical_bytes", "allocation_bytes", "entries", "cache_paths", "omissions",
    }, "selection fields differ")
    snapshots = {key: Path(path) for key, path in report["snapshot_roots"].items()}
    selected_cache = cache_selection(sources, budget)
    require(report["selection"].get("cache_paths") == selected_cache, "selected cache paths drift")
    manifest_path = check_descriptor(run_dir, report["snapshot_manifest"], MANIFEST_PATH,
                                     limits["max_manifest_bytes"], budget, entries=True,
                                     strict=catalog is not None)
    streams = []
    for root, source in sources.items():
        source_identity = report["source_identity"][root]
        require(type(source_identity) is dict
                and set(source_identity) == {"head", "tracked_patch", "bounded_identity"},
                "source identity fields differ")
        check_descriptor(run_dir, source_identity["tracked_patch"],
                         f"source-identity/{root}-tracked.patch",
                         limits["max_patch_bytes"], budget, strict=catalog is not None)
        head, patch = (None, b"") if root == "cmake_cache" else git_identity(source, budget)
        require(head == source_identity["head"]
                and len(patch) == source_identity["tracked_patch"]["bytes"]
                and hashlib.sha256(patch).hexdigest() == source_identity["tracked_patch"]["sha256"],
                "git HEAD/tracked patch drift")
        if catalog is not None and root != "cmake_cache":
            commits = {row["source"]["commit"] for row in catalog["changes"]
                       if row["root"] == root and row["base"] is not None}
            require(commits == {head}, "fixed original Git HEAD differs")
        identity_path = check_descriptor(run_dir, source_identity["bounded_identity"],
                                         f"source-identity/{root}-bounded.jsonl",
                                         limits["max_manifest_bytes"], budget, entries=True,
                                         strict=catalog is not None)
        streams.append((root, identity_path, source_identity["bounded_identity"]))
    manifest = jsonl_records(manifest_path, report["snapshot_manifest"], budget)
    totals = Budget(limits, max(0, budget.deadline-time.monotonic()))
    for root, identity_path, descriptor in streams:
        prefixes = selected_cache if root == "cmake_cache" else [""]
        originals = walk_selected(root, sources[root], prefixes, totals, profile=profile)
        selected = jsonl_records(identity_path, descriptor, budget)
        for original in originals:
            sealed = next(selected, None)
            require(same(original, sealed),
                    f"original selected set/metadata drift: {root}/{original['path']}")
            if original["type"] == "directory":
                if check_snapshot:
                    destination = snapshots[root] / original["path"]
                    private_directory(destination)
                    copied = lstat_safe(destination)
                    require([copied.st_dev, copied.st_ino] != original["identity"][:2],
                            "snapshot directory aliases original")
                continue
            entry = next(manifest, None)
            require(type(entry) is dict and entry.get("root") == root
                    and entry.get("path") == original["path"]
                    and entry.get("type") == original["type"]
                    and same(entry.get("source_identity"), original["identity"]),
                    "manifest selected filename/identity mismatch")
            relative = relative_path(entry["path"])
            source = sources[root] / relative
            destination = snapshots[root] / relative
            if entry["type"] == "file":
                require(set(entry) == {"root", "path", "type", "source_identity", "bytes", "sha256"},
                        "file manifest fields differ")
                with regular_fd(source, expected=original["identity"]) as (fd, before):
                    size, digest = hash_fd(fd, budget, sealed_bytes=original["identity"][3])
                    require(type(entry["bytes"]) is int and size == entry["bytes"]
                            and digest == entry["sha256"], "original data hash mismatch")
                    key = (root, relative)
                    if key in fixed_base:
                        require(fixed_base[key] == {"bytes": size, "sha256": digest},
                                "catalog original/base identity differs")
                        fixed_seen.add(key)
                    if check_snapshot:
                        treated = changes.get(key) if not base_only else None
                        expected_data = (treated["effective"] if treated is not None else
                                         {"bytes": size, "sha256": digest})
                        with regular_fd(destination, private=True) as (copied, metadata):
                            require(metadata.st_size == expected_data["bytes"], "snapshot data size differs")
                            require((before.st_dev, before.st_ino) != (metadata.st_dev, metadata.st_ino),
                                    "snapshot aliases original inode")
                            require(bool(before.st_mode & 0o111) == bool(metadata.st_mode & 0o111),
                                    "snapshot executability differs")
                            copy_size, copy_hash = hash_fd(
                                copied, budget, sealed_bytes=expected_data["bytes"])
                            require({"bytes": copy_size, "sha256": copy_hash} == expected_data,
                                    "snapshot data hash mismatch")
            else:
                require(set(entry) == {"root", "path", "type", "source_identity", "original_target",
                                       "target", "target_scope"}, "symlink manifest fields differ")
                target, scope = link_mapping(root, relative, original["original_target"], sources, snapshots)
                require(entry["original_target"] == original["original_target"]
                        and entry["target"] == target and entry["target_scope"] == scope,
                        "symlink mapping differs")
                if check_snapshot:
                    require(readlink_safe(destination) == target, "snapshot symlink target differs")
                    metadata = lstat_safe(destination)
                    require(metadata.st_uid == os.getuid() and metadata.st_nlink == 1
                            and [metadata.st_dev, metadata.st_ino] != original["identity"][:2],
                            "snapshot symlink aliases original")
                    if scope == "snapshot":
                        validate_link_target(snapshots[root], destination, target, snapshots, budget)
        require(next(selected, None) is None, "extra sealed original entries")
    require(next(manifest, None) is None, "extra manifest filenames")
    require(fixed_seen == set(fixed_base), "missing fixed original/base paths")
    if catalog is not None:
        check_compile_budget(totals, compile_cost(catalog, limits))
        if not base_only:
            validate_compile_metadata(run_dir, report, catalog, budget)
            if check_snapshot:
                for row in catalog["changes"]:
                    if row["kind"] != "PINNED_HEADER":
                        continue
                    with regular_fd(snapshots[row["root"]] / row["path"], private=True) as (fd, metadata):
                        size, digest = hash_fd(fd, budget, sealed_bytes=metadata.st_size)
                        require({"bytes": size, "sha256": digest} == row["effective"],
                                "pinned header identity differs")
    selection = report["selection"]
    require(same(selection, {
        "logical_bytes": totals.logical_bytes, "allocation_bytes": totals.allocation_bytes,
        "entries": totals.entries, "cache_paths": selected_cache,
        "omissions": expected["cache_policy"]["omitted_categories"],
    }), "selection totals/omissions differ")
    if check_snapshot:
        # Compare ordered names, not only counts. Cache selection adds implicit parent
        # directories, whose bounded set is derived from the fixed selected prefixes.
        for root in sources:
            extra_budget = Budget(limits, max(0, budget.deadline-time.monotonic()))
            actual = walk_selected(root, snapshots[root], [""], extra_budget, apply_omissions=False)
            if root != "cmake_cache":
                descriptor = report["source_identity"][root]["bounded_identity"]
                sealed = jsonl_records(run_dir / descriptor["path"], descriptor, budget)
                if root == "ue" and catalog is not None and not base_only:
                    sealed = with_header_names(sealed)
                for item in actual:
                    if item["type"] == "directory":
                        private_directory(snapshots[root] / item["path"])
                    expected_item = next(sealed, None)
                    require(expected_item is not None and item["path"] == expected_item["path"]
                            and item["type"] == expected_item["type"], "snapshot extra/missing filename")
                require(next(sealed, None) is None, "snapshot missing filename")
            else:
                ancestors = {""}
                for prefix in selected_cache:
                    ancestors.update(str(parent) for parent in Path(prefix).parents
                                     if str(parent) != ".")
                counts = {"file": 0, "symlink": 0, "directory": 0}
                for item in actual:
                    relative = item["path"]
                    if item["type"] == "directory":
                        private_directory(snapshots[root] / relative)
                    require((item["type"] == "directory" and relative in ancestors)
                            or any(relative == prefix or relative.startswith(prefix + "/")
                                   for prefix in selected_cache),
                            f"extra snapshot filename: {root}/{relative}")
                    if relative not in ancestors:
                        counts[item["type"]] += 1
                expected_counts = {"file": 0, "symlink": 0, "directory": 0}
                descriptor = report["source_identity"][root]["bounded_identity"]
                for item in jsonl_records(run_dir / descriptor["path"], descriptor, budget):
                    if item["path"] not in ancestors:
                        expected_counts[item["type"]] += 1
                require(counts == expected_counts, "snapshot extra/missing cache filename")
        check_space(run_dir, 0, limits)
    require(read_small(receipt_path, MAX_RECEIPT_BYTES, budget, private=True) == receipt_data,
            "preparation receipt changed during validation")
    # Repeat metadata enumeration after data reads to catch directory/file drift.
    for root, identity_path, descriptor in streams:
        final_budget = Budget(limits, max(0, budget.deadline-time.monotonic()))
        prefixes = selected_cache if root == "cmake_cache" else [""]
        actual = walk_selected(root, sources[root], prefixes, final_budget, profile=profile)
        sealed = jsonl_records(identity_path, descriptor, budget)
        for record in actual:
            require(same(record, next(sealed, None)), "original drift at final metadata recheck")
        require(next(sealed, None) is None, "original missing at final metadata recheck")
    return report


def validate_prepared_snapshot(run_dir):
    """Read-only full PRE-BUILD validation; raises without repairing anything."""
    run_dir = Path(run_dir)
    pin_token = pin_directories([run_dir, *SOURCE_ROOTS.values()])
    try:
        return _validate_prepared_snapshot(run_dir, SOURCE_ROOTS, ARTIFACT_ROOT, LIMITS, True)
    except (OSError, subprocess.SubprocessError) as error:
        raise PreparationError(str(error)) from error
    finally:
        DIRECTORY_PINS.reset(pin_token)


def validate_original_sources(run_dir):
    """Read-only post-build source/sealed-input validation; copies may have changed."""
    run_dir = Path(run_dir)
    pin_token = pin_directories([run_dir, *SOURCE_ROOTS.values()])
    try:
        return _validate_prepared_snapshot(run_dir, SOURCE_ROOTS, ARTIFACT_ROOT, LIMITS, False)
    except (OSError, subprocess.SubprocessError) as error:
        raise PreparationError(str(error)) from error
    finally:
        DIRECTORY_PINS.reset(pin_token)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="create a fresh independent local snapshot")
    parser.add_argument("--profile", choices=("control", compile_profile.PROFILE, LINK_PROFILE), default="control")
    args = parser.parse_args(argv)
    kwargs = {} if args.profile == "control" else {"profile": args.profile}
    report = prepare_baseline(SOURCE_ROOTS, ARTIFACT_ROOT, execute=args.execute, **kwargs)
    print(json.dumps(report, sort_keys=True, indent=2))
    return 1 if report["status"] == "ISOLATED_BASELINE_PREPARE_FAILED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
