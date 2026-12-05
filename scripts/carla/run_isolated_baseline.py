#!/usr/bin/env python3
"""Plan or run the fixed, offline, isolated CarlaUnreal compile baseline."""

from __future__ import annotations

import argparse
from collections import deque
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import re
import selectors
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import time
import uuid


HERE = Path(__file__).resolve().parent
PROJECT_ROOT = Path("/home/my/workspace/autodrive/my-ad")
OUTPUT_ROOT = PROJECT_ROOT / "artifacts/carla-isolated-baseline"
SOURCE_ROOTS = {
    "carla": PROJECT_ROOT / "third_party/carla",
    "ue": PROJECT_ROOT / "third_party/unreal-engine",
    "cmake_cache": PROJECT_ROOT / "artifacts/carla/cmake-ue-arm64",
}
IMAGE_ID = "sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064"
LABEL = "com.carla.isolated-baseline"
DOCKER_PATH = "/usr/bin:/usr/local/bin:/bin"
DOCKER_ENDPOINT = "unix:///var/run/docker.sock"
MEMORY = 32 * 1024**3
DISK_RESERVE = 256 * 1024**3
DISK_GROWTH = 64 * 1024**3
MONITOR_INTERVAL = 1.0
MONITOR_MAX_GAP = 5.0
MONITOR_SAMPLES = 64
TMPFS = {
    "/tmp": "rw,nosuid,nodev,size=1073741824,uid=1000,gid=1000,mode=0700",
    "/home/build": "rw,nosuid,nodev,size=268435456,uid=1000,gid=1000,mode=0700",
}
ZERO_TIME = "0001-01-01T00:00:00Z"
PREPARATION_MAX_ENTRIES = 2_000_000
PREPARATION_MAX_MANIFEST = 1024**3
PREPARATION_FIELDS = {
    "schema_version", "status", "run_dir", "source_roots", "snapshot_roots",
    "image_id", "scope", "snapshot_manifest", "source_identity", "cache_policy",
    "limits", "selection", "verification", "errors",
}
COMPILE_PREPARATION_FIELDS = {"profile", "compile_input_manifest", "compile_overlay"}
BUILTIN_MAX_STREAM = 160 * 1024**2
BUILTIN_MAX_METADATA = 16 * 1024**2
BUILTIN_MAX_PAX = 64 * 1024


def load_module(path: Path, name: str):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"required reviewed helper is missing: {path.name}")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load reviewed helper: {path.name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


task = load_module(HERE / "isolated_build_task.py", "isolated_build_task")
TASK_SOURCE_IDENTITY = task.file_identity(HERE / "isolated_build_task.py", task.MAX_JSON)


def preparation_module():
    module = load_module(HERE / "prepare_isolated_baseline.py", "prepare_isolated_baseline")
    for name in ("validate_prepared_snapshot", "validate_original_sources"):
        if not callable(getattr(module, name, None)):
            raise ValueError(f"preparation helper lacks required {name}")
    return module


def require_run_path(path: Path) -> None:
    if not path.is_absolute() or ".." in path.parts or path.parent != OUTPUT_ROOT \
            or not re.fullmatch(r"baseline-[A-Za-z0-9_-]+", path.name):
        raise ValueError("preparation directory must be a canonical fixed baseline output path")
    if any(character in str(path) for character in (",", "\n", "\r", "\0")):
        raise ValueError("preparation path contains unsupported mount characters")
    with task.directory_fd(path) as fd:
        metadata = os.fstat(fd)
        if metadata.st_uid != os.geteuid() or metadata.st_mode & 0o022:
            raise ValueError("preparation directory must be user-owned and private")


def validate_receipt(path: Path, receipt: object, profile: str = task.CONTROL) -> dict:
    task.process_fsize(profile)
    require_run_path(path)
    if not isinstance(receipt, dict) or not PREPARATION_FIELDS.issubset(receipt):
        raise ValueError("preparation receipt schema is incomplete")
    compile_only = profile in task.TREATMENT_PROFILES
    execution_fields = {"execution_profile"} if profile == task.COMPILE_LINK_PROFILE else set()
    if compile_only and (set(receipt) != PREPARATION_FIELDS | COMPILE_PREPARATION_FIELDS | execution_fields
                         or receipt.get("profile") != task.treatment_profile(profile)
                         or execution_fields and receipt.get("execution_profile") != profile) \
            or not compile_only and COMPILE_PREPARATION_FIELDS & set(receipt):
        raise ValueError("explicit build profile differs from preparation schema/profile")
    expected_schema = 3 if profile == task.COMPILE_LINK_PROFILE else 2 if compile_only else 1
    if type(receipt["schema_version"]) is not int or receipt["schema_version"] != expected_schema \
            or receipt["status"] != "ISOLATED_BASELINE_PREPARED" \
            or receipt["run_dir"] != str(path) or receipt["image_id"] != IMAGE_ID:
        raise ValueError("preparation identity/status differs")
    if receipt["source_roots"] != {key: str(value) for key, value in SOURCE_ROOTS.items()}:
        raise ValueError("preparation original source roots differ")
    snapshots = {
        "carla": str(path / "snapshot/carla"),
        "ue": str(path / "snapshot/unreal-engine"),
        "cmake_cache": str(path / "snapshot/cmake-cache"),
    }
    if receipt["snapshot_roots"] != snapshots:
        raise ValueError("preparation snapshot roots differ")
    if receipt["scope"] != task.SCOPE or any(value is not False for value in receipt["scope"].values()):
        raise ValueError("preparation scope must keep all runtime gates false")
    if receipt.get("source_to_binary", "UNKNOWN") != "UNKNOWN":
        raise ValueError("preparation cannot claim source-to-binary proof")
    if receipt["errors"] != []:
        raise ValueError("preparation contains errors")
    manifest = receipt["snapshot_manifest"]
    if not isinstance(manifest, dict) or manifest.get("path") != "snapshot-manifest.jsonl" \
            or type(manifest.get("entries")) is not int \
            or not 0 < manifest["entries"] <= PREPARATION_MAX_ENTRIES:
        raise ValueError("preparation manifest identity differs")
    if not isinstance(receipt["limits"], dict) \
            or receipt["limits"].get("build_growth_bytes") != 64 * task.GIB:
        raise ValueError("preparation must reserve the fixed 64 GiB build growth budget")
    if not isinstance(receipt["source_identity"], dict) \
            or set(receipt["source_identity"]) != set(SOURCE_ROOTS):
        raise ValueError("original source identity roots differ")
    if compile_only:
        for field, filename, entries in (
            ("compile_input_manifest", "compile-input-manifest.jsonl", True),
            ("compile_overlay", "compile-overlay.json", False),
        ):
            descriptor = receipt[field]
            fields = {"path", "bytes", "sha256"} | ({"entries"} if entries else set())
            if type(descriptor) is not dict or set(descriptor) != fields \
                    or descriptor["path"] != filename \
                    or type(descriptor["bytes"]) is not int \
                    or not 0 < descriptor["bytes"] <= (PREPARATION_MAX_MANIFEST if entries else task.MAX_JSON) \
                    or not re.fullmatch(r"[0-9a-f]{64}", str(descriptor["sha256"])) \
                    or entries and (type(descriptor["entries"]) is not int
                                    or not 0 < descriptor["entries"] <= PREPARATION_MAX_ENTRIES):
                raise ValueError("fixed compile preparation descriptor differs")
    return receipt


def seal_preparation(path: Path, receipt: dict, profile: str = task.CONTROL) -> dict:
    task.process_fsize(profile)
    seals = {"preparation.json": task.file_identity(path / "preparation.json", task.MAX_JSON)}
    identities = [receipt["snapshot_manifest"]]
    if profile in task.TREATMENT_PROFILES:
        identities.extend(receipt[field] for field in ("compile_input_manifest", "compile_overlay"))
    for root in SOURCE_ROOTS:
        identity = receipt["source_identity"][root]
        if not isinstance(identity, dict):
            raise ValueError("original source identity is malformed")
        identities.extend(identity.get(key) for key in ("tracked_patch", "bounded_identity"))
    for identity in identities:
        if not isinstance(identity, dict):
            raise ValueError("missing sealed preparation identity")
        relative = task.relative_path(identity.get("path"))
        limit = task.MAX_JSON if relative == "compile-overlay.json" else PREPARATION_MAX_MANIFEST
        observed = task.file_identity(path / relative, limit)
        if observed != {key: identity.get(key) for key in ("bytes", "sha256")}:
            raise ValueError(f"sealed preparation content changed: {relative}")
        if relative in seals:
            raise ValueError("duplicate sealed preparation path")
        seals[relative] = observed
    disk = task.strict_json(task.read_bytes(path / "preparation.json"))
    if disk != receipt:
        raise ValueError("preparation validator returned a different receipt")
    return seals


def compile_support_paths() -> dict[str, Path]:
    return {
        **{name: HERE / name for name in task.COMPILE_HELPERS},
        task.COMPILE_CATALOG: HERE.parent.parent / "config/carla" / task.COMPILE_CATALOG,
    }


def private_support_paths():
    return {
        task.PRIVATE_HELPER: HERE / task.PRIVATE_HELPER,
        task.PRIVATE_CATALOG: HERE.parent.parent / "config/carla" / task.PRIVATE_CATALOG,
        task.PRIVATE_PATCH: HERE / "patches" / task.PRIVATE_PATCH,
    }


def compile_support():
    paths = compile_support_paths()
    helper, profile_identity = task.load_fixed_module(paths[task.COMPILE_HELPERS[0]], "ue_compile_profile")
    if getattr(helper, "PROFILE", None) != task.COMPILE_ONLY_PROFILE \
            or getattr(helper, "CATALOG_NAME", None) != task.COMPILE_CATALOG \
            or getattr(helper, "EFFECTIVE_MANIFEST_PATH", None) != "compile-input-manifest.jsonl" \
            or getattr(helper, "OVERLAY_PATH", None) != "compile-overlay.json" \
            or not all(callable(getattr(helper, name, None)) for name in (
                "load_catalog", "effective_identities", "vulkan_identities")):
        raise ValueError("fixed compile helper identity differs")
    evidence, evidence_identity = task.load_fixed_module(paths[task.COMPILE_HELPERS[1]], "ue_compile_evidence")
    if not all(callable(getattr(evidence, name, None)) for name in (
            "collect_selected_evidence", "validate_selected_evidence")):
        raise ValueError("fixed compile evidence helper API differs")
    catalog = helper.load_catalog(paths[task.COMPILE_CATALOG])
    identities = {
        task.COMPILE_HELPERS[0]: profile_identity,
        task.COMPILE_HELPERS[1]: evidence_identity,
        task.COMPILE_CATALOG: task.file_identity(paths[task.COMPILE_CATALOG], task.MAX_JSON),
    }
    task.fixed_compile_identities(helper, catalog)
    return helper, evidence, catalog, identities


def check_compile_support(input_dir: Path, identities: dict, *, builtin_package=False,
                          profile=task.CONTROL) -> None:
    paths = compile_support_paths()
    names = {path.name for path in input_dir.iterdir()}
    expected = set(paths) | {"isolated_build_task.py"}
    if profile == task.COMPILE_LINK_PROFILE:
        expected.add(task.LINK_HELPER)
        expected.update(private_support_paths())
    extra = {task.IMAGE_BUILTIN_COPY, task.IMAGE_BUILTIN_MANIFEST} if builtin_package else set()
    if builtin_package and profile == task.COMPILE_LINK_PROFILE:
        extra.update((task.IMAGE_LINK_COPY, task.IMAGE_LINK_MANIFEST))
        extra.update(("private-ubt-package-metadata", "private-ubt-package-metadata.json",
                      "private-ubt-package-parents.json"))
    if set(identities) != set(paths) \
            or not expected <= names or names - expected - extra:
        raise ValueError("fixed compile task package file set differs")
    for name, source in paths.items():
        if task.file_identity(source, task.MAX_JSON) != identities[name] \
                or task.file_identity(input_dir / name, task.MAX_JSON) != identities[name]:
            raise ValueError("fixed compile helper/catalog source or copy changed")


def check_link_support(input_dir: Path, expected: dict):
    module, identity = task.load_fixed_module(HERE / task.LINK_HELPER, "ue_final_link_evidence")
    if identity != expected or task.file_identity(input_dir / task.LINK_HELPER, task.MAX_JSON) != expected:
        raise ValueError("fixed final-link helper source or copy changed")
    return module


def check_private_support(input_dir: Path, expected: dict):
    paths = private_support_paths()
    if type(expected) is not dict or set(expected) != set(paths):
        raise ValueError("private UBT helper/catalog/patch identities incomplete")
    for name, source in paths.items():
        if task.file_identity(source) != expected[name] or task.file_identity(input_dir / name) != expected[name]:
            raise ValueError("private UBT helper/catalog/patch source or copy drift")
    module, _ = task.load_fixed_module(paths[task.PRIVATE_HELPER], "ue_private_link_ubt")
    catalog = module.catalog_input(paths[task.PRIVATE_CATALOG], task.evidence_api())
    return module, catalog, task.read_bytes(paths[task.PRIVATE_PATCH])


def validate_private_tool(output, roots, descriptor, sources, *, deadline=None, task_api=None, expected_dotnet=None):
    module, catalog, patch = check_private_support(output.parent / "input", sources)
    return module.validate_private_ubt(output, roots, descriptor, task_api=task_api or task.evidence_api(),
                                       catalog=catalog, patch=patch, deadline=deadline, expected_dotnet=expected_dotnet)


def validate_dotnet_origin(attempt, preparation, identifier, name, *, api, deadline, expected_stream=None,
                            expected_origin=None):
    """Only the original host-created attach stream supplies host tool authority."""
    if attempt.parent != preparation / "output" or attempt.name != name:
        raise ValueError("dotnet attach origin attempt association differs")
    module, _ = task.load_fixed_module(HERE / task.PRIVATE_HELPER, "ue_private_link_ubt")
    inspection_path = attempt / "container-start-boundary.json"
    inspection = task.strict_json(task.read_bytes(inspection_path))
    validate_container(inspection, identifier, name, preparation, attempt, task.COMPILE_LINK_PROFILE)
    if task.file_identity(attempt / "input/isolated_build_task.py", task.MAX_JSON) != TASK_SOURCE_IDENTITY:
        raise ValueError("dotnet attach origin sealed task identity changed")
    path = attempt / "container.stdout"
    if any(path.is_relative_to(source) for source, readonly in mount_table(preparation, attempt).values()
           if not readonly):
        raise ValueError("dotnet attach origin file overlaps container writable bind")
    initial = api.file_identity(path, task.MAX_LOG, deadline=deadline)
    if expected_stream is not None and not module.same(initial, expected_stream):
        raise ValueError("original dotnet attach stream changed")
    found, offset, prefix = [], 0, task.DOTNET_ORIGIN_PREFIX
    with api.regular_file(path, task.MAX_LOG) as (stream, metadata):
        if metadata.st_mode & 0o022 or metadata.st_uid != os.geteuid() or metadata.st_nlink != 1:
            raise ValueError("original dotnet attach stream is not private and exclusively owned")
        start_of_line = True
        while block := stream.readline(4097):
            if time.monotonic() >= deadline:
                raise ValueError("dotnet attach origin shared deadline")
            if start_of_line and block.startswith(prefix.rstrip()):
                if len(block) > 4096 or not block.startswith(prefix) or not block.endswith(b"\n"):
                    raise ValueError("partial/oversized dotnet attach origin record")
                data = block[len(prefix):-1]
                value = task.strict_json(data)
                module.expected_dotnet_identity(value)
                if data != json.dumps(value, sort_keys=True, separators=(",", ":")).encode():
                    raise ValueError("dotnet attach origin record is not canonical strict JSON")
                found.append((value, offset, len(block)))
                if len(found) > 1:
                    raise ValueError("duplicate dotnet attach origin record")
            start_of_line = block.endswith(b"\n")
            offset += len(block)
    if len(found) != 1 or not module.same(api.file_identity(path, task.MAX_LOG, deadline=deadline), initial):
        raise ValueError("missing or changed original dotnet attach origin stream")
    value, offset, size = found[0]
    authority = {"expected_dotnet": value, "stream": {"path": "container.stdout", **initial},
                 "record_offset": offset, "record_bytes": size, "container_id": identifier,
                 "image_id": IMAGE_ID, "task_source": TASK_SOURCE_IDENTITY,
                 "prestart_inspection": {"path": "container-start-boundary.json",
                                        **api.file_identity(inspection_path, task.MAX_JSON, deadline=deadline)}}
    if expected_origin is not None and not module.same(authority, expected_origin):
        raise ValueError("original dotnet attach origin binding changed")
    return authority


class BindPins:
    """Pin and compare every directory component, including preserved-leaf moves."""

    def __init__(self, sources: list[Path]):
        self.sources = sources
        self.stack = ExitStack()
        self.pins = {}

    @staticmethod
    def identity(metadata):
        return (metadata.st_dev, metadata.st_ino, metadata.st_mode,
                metadata.st_uid, metadata.st_gid)

    def _remember(self, path: Path, fd: int) -> int:
        metadata = os.fstat(fd)
        expected = self.identity(metadata)
        if path in self.pins:
            previous, saved = self.pins[path]
            os.close(fd)
            if expected != saved or self.identity(os.fstat(previous)) != saved:
                raise ValueError(f"pinned ancestor directory changed: {path}")
            return previous
        self.stack.callback(os.close, fd)
        self.pins[path] = (fd, expected)
        return fd

    def private_fd(self, path: Path) -> int:
        fd, expected = self.pins[path]
        metadata = os.fstat(fd)
        if self.identity(metadata) != expected or metadata.st_uid != os.geteuid() \
                or metadata.st_mode & 0o022:
            raise ValueError("pinned directory is no longer owned and private")
        return fd

    def add(self, source: Path) -> None:
        if not source.is_absolute() or ".." in source.parts \
                or any(character in str(source) for character in (",", "\n", "\r")):
            raise ValueError("unsafe bind source path")
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        current = Path("/")
        fd = self._remember(current, os.open("/", flags))
        for part in source.parts[1:]:
            current = current / part
            fd = self._remember(current, os.open(part, flags, dir_fd=fd))
        self.private_fd(source)

    def mkdir(self, parent: Path, name: str) -> Path:
        if task.relative_path(name) != name or "/" in name:
            raise ValueError("new pinned directory name must be one component")
        self.check()
        parent_fd = self.private_fd(parent)
        os.mkdir(name, mode=0o700, dir_fd=parent_fd)
        child = parent / name
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
        self._remember(child, fd)
        self.private_fd(child)
        return child

    def __enter__(self):
        try:
            for source in self.sources:
                self.add(source)
            return self
        except BaseException:
            self.stack.close()
            raise

    def check(self):
        for source, (fd, expected) in self.pins.items():
            with task.directory_fd(source) as current:
                metadata = os.fstat(current)
                if self.identity(metadata) != expected or self.identity(os.fstat(fd)) != expected:
                    raise ValueError(f"pinned ancestor directory changed: {source}")

    def __exit__(self, *args):
        return self.stack.__exit__(*args)


class AttemptDirectory:
    """Write only through held parent FDs, even after the namespace moves."""

    def __init__(self, path: Path, pins: BindPins):
        self.path, self.pins = path, pins
        self.pins.private_fd(path)

    def mkdir(self, name: str) -> Path:
        return self.pins.mkdir(self.path, name)

    def directory_fd(self, name: str = "") -> int:
        relative = task.relative_path(name) if name else ""
        return self.pins.private_fd(self.path / relative)

    @contextmanager
    def open_new(self, relative: str, detached: bool = False):
        relative = task.relative_path(relative)
        if not detached:
            self.pins.check()
        parent_path = self.path / Path(relative).parent
        parent = self.pins.private_fd(parent_path)
        fd = os.open(Path(relative).name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=parent)
        with os.fdopen(fd, "wb") as stream:
            initial = os.fstat(stream.fileno())
            try:
                yield stream
            finally:
                stream.flush()
                current = os.stat(Path(relative).name, dir_fd=parent, follow_symlinks=False)
                opened = os.fstat(stream.fileno())
                if not stat.S_ISREG(current.st_mode) or current.st_nlink != 1 \
                        or current.st_uid != os.geteuid() \
                        or current.st_mode & 0o022 \
                        or BindPins.identity(current) != BindPins.identity(initial) \
                        or BindPins.identity(opened) != BindPins.identity(initial):
                    raise ValueError("attempt output inode changed while writing")
                self.pins.private_fd(parent_path)
                if not detached:
                    self.pins.check()

    def write_new(self, relative: str, data: bytes, detached: bool = False) -> None:
        with self.open_new(relative, detached) as stream:
            stream.write(data)

    def write_json(self, relative: str, value: dict) -> None:
        self.write_new(relative, (json.dumps(value, indent=2, sort_keys=True) + "\n").encode())

    def replace_result(self, value: dict, detached: bool = False) -> None:
        temporary = f"runner-result-{uuid.uuid4().hex}.tmp"
        self.write_new(temporary, (json.dumps(value, indent=2, sort_keys=True) + "\n").encode(),
                       detached=detached)
        parent = self.directory_fd()
        os.replace(temporary, "runner-result.json", src_dir_fd=parent, dst_dir_fd=parent)
        if not detached:
            self.pins.check()


def parse_builtin_pax(data: bytes) -> dict:
    allowed = {"path", "mtime", "atime", "ctime", "uid", "gid", "uname", "gname"}
    fields, offset = {}, 0
    while offset < len(data):
        space = data.find(b" ", offset, min(len(data), offset + 21))
        prefix = data[offset:space] if space != -1 else b""
        if not prefix or not prefix.isdigit() or prefix.startswith(b"0"):
            raise ValueError("invalid image builtin PAX record length")
        length = int(prefix)
        if length <= space - offset + 3 or offset + length > len(data) \
                or data[offset + length - 1] != 10:
            raise ValueError("truncated image builtin PAX record")
        record = data[space + 1:offset + length - 1]
        key, equal, value = record.partition(b"=")
        try:
            key, value = key.decode("ascii"), value.decode("utf-8", "strict")
        except UnicodeError as error:
            raise ValueError("invalid image builtin PAX text") from error
        limit = 4096 if key == "path" else 64 if key in ("uid", "gid", "mtime", "atime", "ctime") else 256
        if not equal or key not in allowed or key in fields or len(value.encode()) > limit \
                or any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise ValueError("INCOMPLETE: unsupported or duplicate image builtin PAX field")
        if key in ("uid", "gid") and (not re.fullmatch(r"[0-9]{1,20}", value)
                                     or int(value) > 2**63 - 1) \
                or key in ("mtime", "atime", "ctime") \
                and not re.fullmatch(r"-?[0-9]{1,20}(?:\.[0-9]{1,9})?", value):
            raise ValueError("invalid image builtin PAX numeric field")
        fields[key] = value
        offset += length
    return fields


def extract_builtin_tar(stream, artifacts: AttemptDirectory, *, deadline, watcher, state=None,
                        image_archive=None, budget=None, metadata_index=None, verify_only=False) -> dict:
    """Read plain tar headers; never let an archive choose filesystem operations."""
    if type(verify_only) is not bool or verify_only and (
            type(metadata_index) is not int or not 0 <= metadata_index < 14 or image_archive is not None):
        raise ValueError("verify-only tar mode requires one exact indexed package metadata file")
    if verify_only and time.monotonic() >= deadline:
        raise ValueError("image metadata verification timeout")
    package = source = destination_relative = None
    if metadata_index is not None:
        package, _ = task.load_fixed_module(HERE / task.PRIVATE_HELPER, "ue_private_link_ubt")
        if type(metadata_index) is not int or not 0 <= metadata_index < len(package.metadata_paths()) \
                or image_archive is not None:
            raise ValueError("unknown fixed package metadata index/mode")
        source = package.metadata_paths()[metadata_index]
        destination_relative = package.PACKAGE_METADATA_FILES[metadata_index]
        copy_root = None if verify_only else artifacts.path / "input" / package.PACKAGE_METADATA_COPY
        if not verify_only:
            artifacts.pins.private_fd(copy_root)
    elif image_archive is not None:
        if image_archive not in task.IMAGE_LINK_INPUTS:
            raise ValueError("unknown fixed image archive")
        copy_root = artifacts.path / "input" / task.IMAGE_LINK_COPY
        artifacts.pins.private_fd(copy_root)
    else:
        copy_root = artifacts.pins.mkdir(artifacts.path / "input", task.IMAGE_BUILTIN_COPY)
    single_file = source or image_archive
    root_name = Path(single_file).name if single_file is not None else "include"
    seen, directories, files, total, stream_bytes = set(), set(), {}, 0, 0
    metadata_bytes, headers, pax = 0, 0, None
    state = state if state is not None else {}
    budget = budget if budget is not None else {}

    def read(size):
        nonlocal stream_bytes
        if time.monotonic() >= deadline:
            raise ValueError("image builtin extraction timeout")
        watcher.sample()
        block = stream.read(min(size, BUILTIN_MAX_STREAM - budget.get("stream_bytes", 0) + 1))
        if verify_only and time.monotonic() >= deadline:
            raise ValueError("image metadata verification timeout")
        if not isinstance(block, bytes) or len(block) > size:
            raise ValueError("invalid bounded image builtin stream read")
        stream_bytes += len(block)
        budget["stream_bytes"] = budget.get("stream_bytes", 0) + len(block)
        if budget["stream_bytes"] > BUILTIN_MAX_STREAM:
            raise ValueError("image builtin tar stream byte bound exceeded")
        return block

    def exact(size):
        data = bytearray()
        while len(data) < size:
            block = read(min(65536, size - len(data)))
            if not block:
                raise ValueError("truncated image builtin tar stream")
            data.extend(block)
        return bytes(data)

    def metadata(size):
        nonlocal metadata_bytes
        if size > BUILTIN_MAX_METADATA - budget.get("metadata_bytes", 0):
            raise ValueError("image builtin tar metadata/padding byte bound exceeded")
        metadata_bytes += size
        budget["metadata_bytes"] = budget.get("metadata_bytes", 0) + size
        state["metadata_bytes"] = metadata_bytes
        return exact(size)

    while True:
        header = metadata(512)
        if header == bytes(512):
            if pax is not None or metadata(512) != bytes(512):
                raise ValueError("invalid image builtin tar terminator")
            while block := read(min(65536, BUILTIN_MAX_METADATA - budget.get("metadata_bytes", 0) + 1)):
                if len(block) > BUILTIN_MAX_METADATA - budget.get("metadata_bytes", 0):
                    raise ValueError("image builtin tar trailing metadata byte bound exceeded")
                metadata_bytes += len(block)
                budget["metadata_bytes"] = budget.get("metadata_bytes", 0) + len(block)
                state["metadata_bytes"] = metadata_bytes
                if any(block):
                    raise ValueError("unsupported trailing image builtin tar content")
            break
        headers += 1
        budget["physical_headers"] = budget.get("physical_headers", 0) + 1
        state["physical_headers"] = headers
        if budget["physical_headers"] > task.BUILTIN_MAX_ENTRIES:
            raise ValueError("image builtin physical tar header bound exceeded")
        if header[257:265] != b"ustar\x0000":
            raise ValueError("INCOMPLETE: image builtin tar requires plain POSIX ustar/PAX headers")
        for start, length in ((100, 8), (108, 8), (116, 8), (124, 12), (136, 12),
                              (148, 8), (329, 8), (337, 8)):
            numeric = header[start:start + length].strip(b"\0 ")
            if any(value not in b"01234567" for value in numeric):
                raise ValueError("unsupported image builtin tar numeric encoding")
        try:
            member = tarfile.TarInfo.frombuf(header, "utf-8", "strict")
        except (tarfile.HeaderError, UnicodeError) as error:
            raise ValueError("invalid image builtin tar header") from error
        if member.type == tarfile.XHDTYPE:
            if pax is not None or member.linkname or not 0 < member.size <= BUILTIN_MAX_PAX:
                raise ValueError("image builtin PAX metadata size/sequence differs")
            pax = parse_builtin_pax(metadata(member.size))
            padding = (-member.size) % 512
            if padding and any(metadata(padding)):
                raise ValueError("nonzero image builtin PAX padding")
            continue
        if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE) \
                or member.linkname or member.sparse is not None \
                or b"//" in header[:100].split(b"\0", 1)[0] \
                or b"//" in header[345:500].split(b"\0", 1)[0]:
            raise ValueError("INCOMPLETE: unsupported image builtin tar member")
        name = pax.get("path", member.name) if pax is not None else member.name
        pax = None
        if member.isdir() and name.endswith("/"):
            name = name[:-1]
        name = task.relative_path(name)
        valid_path = name == root_name if single_file is not None \
            else name == "include" or name.startswith("include/")
        if "\\" in name or "\n" in name or "\r" in name or not valid_path \
                or name in seen or budget.get("logical_entries", 0) >= task.BUILTIN_MAX_ENTRIES:
            raise ValueError("image builtin tar path/duplicate/count differs")
        if not seen and single_file is None and (name != "include" or not member.isdir()):
            raise ValueError("image builtin tar must start with its single include directory")
        seen.add(name)
        budget["logical_entries"] = budget.get("logical_entries", 0) + 1
        state["logical_entries"] = len(seen)
        if member.isdir():
            if single_file is not None:
                raise ValueError("image archive tar must contain only its regular basename member")
            if member.size != 0:
                raise ValueError("image builtin tar directory has content")
            if name != "include":
                if Path(name).parent.as_posix() not in directories:
                    raise ValueError("image builtin tar parent directory is absent")
                path = copy_root / name[len("include/"):]
                with task.directory_fd(path.parent) as parent:
                    os.mkdir(path.name, mode=0o700, dir_fd=parent)
            directories.add(name)
            continue
        file_limit = package.PACKAGE_METADATA_MAX_FILE if package else task.MAX_FILE \
            if image_archive is not None else task.BUILTIN_MAX_FILE
        if single_file is None and (name == "include" or Path(name).parent.as_posix() not in directories) \
                or type(member.size) is not int \
                or not 0 <= member.size <= file_limit:
            raise ValueError("image builtin tar file size/parent differs")
        total += member.size
        budget["payload_bytes"] = budget.get("payload_bytes", 0) + member.size
        state["payload_bytes"] = total
        if budget["payload_bytes"] > task.BUILTIN_MAX_BYTES:
            raise ValueError("image builtin tar total file bytes exceeded")
        if package:
            budget["package_metadata_payload"] = budget.get("package_metadata_payload", 0) + member.size
            budget["package_metadata_members"] = budget.get("package_metadata_members", 0) + 1
            if budget["package_metadata_payload"] > package.PACKAGE_METADATA_MAX_BYTES \
                    or budget["package_metadata_members"] > len(package.metadata_paths()):
                raise ValueError("package metadata incremental byte/member bound exceeded")
        relative = destination_relative if package else name if image_archive is not None else name[len("include/"):]
        destination = None if verify_only else copy_root / relative
        digest, remaining = hashlib.sha256(), member.size

        @contextmanager
        def output_file():
            if verify_only:
                yield None
                return
            with task.directory_fd(destination.parent) as parent:
                fd = os.open(destination.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=parent)
                with os.fdopen(fd, "wb") as target:
                    initial = os.fstat(target.fileno())
                    yield target
                    target.flush()
                    current = os.stat(destination.name, dir_fd=parent, follow_symlinks=False)
                    if BindPins.identity(current) != BindPins.identity(initial) \
                            or current.st_nlink != 1 or current.st_size != member.size \
                            or current.st_uid != os.geteuid():
                        raise ValueError("image builtin output inode changed")

        with output_file() as target:
            while remaining:
                data = exact(min(65536, remaining))
                if target is not None:
                    target.write(data)
                digest.update(data)
                remaining -= len(data)
        padding = (-member.size) % 512
        if padding and any(metadata(padding)):
            raise ValueError("nonzero image builtin tar file padding")
        files[single_file if single_file is not None else str(task.IMAGE_BUILTIN_ROOT / relative)] = {
            "bytes": member.size, "sha256": digest.hexdigest(),
        }
    if not files:
        raise ValueError("image builtin tar has no headers")
    if single_file is not None:
        if set(files) != {single_file}:
            raise ValueError("image archive tar file set differs")
        if verify_only and time.monotonic() >= deadline:
            raise ValueError("image metadata verification timeout")
        return files
    data = b"".join((json.dumps({"path": path, **identity}, sort_keys=True) + "\n").encode()
                    for path, identity in sorted(files.items()))
    if len(data) > task.BUILTIN_MAX_MANIFEST:
        raise ValueError("image builtin manifest byte bound exceeded")
    artifacts.write_new("input/" + task.IMAGE_BUILTIN_MANIFEST, data)
    watcher.sample()
    return task.image_builtin_inputs(
        artifacts.path / "input" / task.IMAGE_BUILTIN_MANIFEST, copy_root, owned=True, deadline=deadline)


def check_builtin_seals(input_dir: Path, expected: dict, *, deadline=None) -> dict:
    observed = task.image_builtin_inputs(
        input_dir / task.IMAGE_BUILTIN_MANIFEST, input_dir / task.IMAGE_BUILTIN_COPY,
        owned=True, deadline=deadline)
    if task.image_builtin_identity(observed) != task.image_builtin_identity(expected):
        raise ValueError("independently retained image builtin input seals changed")
    return observed


def check_image_link_seals(input_dir: Path, expected: dict, *, deadline=None) -> dict:
    observed = task.image_link_seal(input_dir / task.IMAGE_LINK_MANIFEST,
                                   input_dir / task.IMAGE_LINK_COPY, deadline=deadline)
    if json.dumps(task.portable_image_links(observed), sort_keys=True) != json.dumps(
            task.portable_image_links(expected), sort_keys=True):
        raise ValueError("independent image archive seals changed")
    return observed


def check_metadata_deadline(deadline):
    if type(deadline) not in (int, float) or not math.isfinite(deadline) or time.monotonic() >= deadline:
        raise ValueError("metadata-only operation requires the original unexpired deadline")


def read_metadata_bytes(path, deadline):
    check_metadata_deadline(deadline)
    data = task.read_bytes(path)
    check_metadata_deadline(deadline)
    return data


def check_package_metadata(attempt, expected, identifier, name, preparation, *, deadline=None,
                           metadata_only=False):
    metadata_mode(metadata_only, preparation, task.COMPILE_LINK_PROFILE)
    if metadata_only:
        check_metadata_deadline(deadline)
    module, _ = task.load_fixed_module(HERE / task.PRIVATE_HELPER, "ue_private_link_ubt")
    observed = module.load_copied_metadata(
        attempt / "input", task.evidence_api(),
        deadline=deadline if metadata_only else deadline or time.monotonic() + 120)
    if metadata_only:
        check_metadata_deadline(deadline)
    if not module.same(observed, expected) or observed["portable"]["container_id"] != identifier:
        raise ValueError("independent package metadata copy/manifest seals changed")
    for phase in ("before", "after"):
        path = attempt / ("package-metadata-" + phase + ".json")
        data = read_metadata_bytes(path, deadline) if metadata_only else task.read_bytes(path)
        if not module.same(module.identity(data), observed["portable"]["inspections"][phase]):
            raise ValueError("package metadata full container inspection bytes changed")
        inspection = task.strict_json(data)
        validate_container(inspection, identifier, name, preparation, attempt, task.COMPILE_LINK_PROFILE,
                           metadata_only=metadata_only)
        for mount in inspection["Mounts"]:
            destination = Path(mount["Destination"])
            if any(Path(source).is_relative_to(destination) or destination.is_relative_to(Path(source))
                   for source in module.metadata_parent_paths()):
                raise ValueError("package metadata source has an overlapping mount")
    if metadata_only:
        check_metadata_deadline(deadline)
    return observed


def collect_package_metadata(artifacts, docker, identifier, name, preparation, *,
                             deadline, watcher, budget, state, metadata_only=False):
    metadata_mode(metadata_only, preparation, task.COMPILE_LINK_PROFILE)
    if metadata_only:
        check_metadata_deadline(deadline)
    module, _ = task.load_fixed_module(HERE / task.PRIVATE_HELPER, "ue_private_link_ubt")
    cohort_path = HERE.parent.parent / "config/carla" / module.ASSET_UNION_NAME
    module.metadata_cohort(read_metadata_bytes(cohort_path, deadline)
                           if metadata_only else task.read_bytes(cohort_path))
    if metadata_only:
        check_metadata_deadline(deadline)
    root = artifacts.pins.mkdir(artifacts.path / "input", module.PACKAGE_METADATA_COPY)
    directories = {parent for relative in module.PACKAGE_METADATA_FILES
                   for parent in Path(relative).parents if str(parent) != "."}
    for relative in sorted(directories, key=lambda path: (len(path.parts), str(path))):
        artifacts.pins.mkdir(root / relative.parent, relative.name)
    inspections, parent_sets, files = {}, {}, {}
    state.update(copies=[], parents={})
    for phase in ("before", "after"):
        if phase == "after":
            for index, source in enumerate(module.metadata_paths()):
                copy_state = {}
                state["copies"].append(copy_state)
                with artifacts.open_new(f"package-metadata-{index}.stderr") as stderr:
                    files.update(docker.copy_package_metadata(
                        identifier, index, lambda stream, index=index, copy_state=copy_state: extract_builtin_tar(
                            stream, artifacts, deadline=deadline, watcher=watcher,
                            state=copy_state, budget=budget, metadata_index=index),
                        deadline=deadline, watcher=watcher, stderr=stderr, state=copy_state, budget=budget))
        inspection = docker.inspect(identifier)
        validate_container(inspection, identifier, name, preparation, artifacts.path, task.COMPILE_LINK_PROFILE,
                           metadata_only=metadata_only)
        inspection_path = artifacts.path / ("package-metadata-" + phase + ".json")
        if metadata_only:
            check_metadata_deadline(deadline)
            inspection_data = (json.dumps(inspection, indent=2, sort_keys=True) + "\n").encode()
            if len(inspection_data) > task.MAX_JSON:
                raise ValueError("metadata-only serialized inspection exceeds JSON bound")
            check_metadata_deadline(deadline)
            artifacts.write_new(inspection_path.name, inspection_data)
            check_metadata_deadline(deadline)
            inspections[phase] = task.file_identity(inspection_path, task.MAX_JSON, deadline=deadline)
            check_metadata_deadline(deadline)
        else:
            artifacts.write_json(inspection_path.name, inspection)
            inspections[phase] = task.file_identity(inspection_path)
        parent_state = []
        state["parents"][phase] = parent_state
        try:
            parent_sets[phase] = docker.inspect_package_parents(
                identifier, deadline=deadline, watcher=watcher, state=parent_state, budget=budget)
        finally:
            artifacts.write_json("package-parent-" + phase + ".json", parent_state)
    parent_value = {"schema_version": 1, "profile": task.COMPILE_LINK_PROFILE, "image_id": IMAGE_ID,
                    "container_id": identifier, "source_root": str(module.PACKAGE_METADATA_ROOT), **parent_sets}
    parent_data = (json.dumps(parent_value, indent=2, sort_keys=True) + "\n").encode()
    module.validate_parent_evidence(parent_data, identifier)
    artifacts.write_new("input/" + module.PACKAGE_PARENT_MANIFEST, parent_data)
    value = {
        "schema_version": 1, "profile": task.COMPILE_LINK_PROFILE, "status": "METADATA_COPIED_UNEVALUATED",
        "declaration": module.ASSET_UNION_IDENTITY, "image_id": IMAGE_ID, "container_id": identifier,
        "source_root": str(module.PACKAGE_METADATA_ROOT), "inspections": inspections,
        "parent_evidence": {"path": module.PACKAGE_PARENT_MANIFEST, **module.identity(parent_data)},
        "files": [{"source_path": source, "relative_path": module.PACKAGE_METADATA_FILES[index], **files[source]}
                  for index, source in enumerate(module.metadata_paths())],
    }
    module.validate_metadata_manifest(json.dumps(value).encode(), files)
    artifacts.write_json("input/" + module.PACKAGE_METADATA_MANIFEST, value)
    observed = module.load_copied_metadata(artifacts.path / "input", task.evidence_api(), deadline=deadline)
    if metadata_only:
        check_metadata_deadline(deadline)
    return check_package_metadata(artifacts.path, observed, identifier, name, preparation, deadline=deadline,
                                  metadata_only=metadata_only)


def available_bytes(fd: int) -> int:
    metadata = os.fstatvfs(fd)
    return metadata.f_bavail * metadata.f_frsize


def disk_monitor_policy() -> dict:
    return {"interval_seconds": MONITOR_INTERVAL, "max_gap_seconds": MONITOR_MAX_GAP,
            "sample_limit": MONITOR_SAMPLES, "reserve_bytes": DISK_RESERVE,
            "growth_bytes": DISK_GROWTH, "report_allocation_bytes": 2 * task.MAX_JSON}


def builtin_policy() -> dict:
    return {
        "root": str(task.IMAGE_BUILTIN_ROOT), "seconds": task.BUILTIN_MAX_SECONDS,
        "stream_bytes": BUILTIN_MAX_STREAM, "metadata_bytes": BUILTIN_MAX_METADATA,
        "pax_bytes_each": BUILTIN_MAX_PAX, "physical_headers": task.BUILTIN_MAX_ENTRIES,
        "logical_entries": task.BUILTIN_MAX_ENTRIES, "file_bytes": task.BUILTIN_MAX_FILE,
        "payload_bytes": task.BUILTIN_MAX_BYTES, "manifest_bytes": task.BUILTIN_MAX_MANIFEST,
    }


class DiskMonitor:
    """Observe only the pinned run filesystem; no source enumeration or background thread."""

    def __init__(self, path: Path, pins: BindPins, *, baseline_free=None):
        self.path, self.pins = path, pins
        self.fd = os.dup(pins.private_fd(path))
        self.errors, self.samples = [], deque(maxlen=MONITOR_SAMPLES)
        self.active = self.finished = self.closed = self.close_failed = False
        self.count, self.max_loss, self.max_gap, self.last = 0, 0, 0.0, None
        try:
            self.identity = BindPins.identity(os.fstat(self.fd))
            observed = available_bytes(self.fd)
            self.baseline = observed if baseline_free is None else baseline_free
            if type(observed) is not int or observed < DISK_RESERVE + DISK_GROWTH \
                    or type(self.baseline) is not int or self.baseline < DISK_RESERVE + DISK_GROWTH:
                raise ValueError("host disk monitor requires reserve plus growth before start")
            self.min_free = min(self.baseline, observed)
            self.max_loss = max(0, self.baseline - observed)
        except BaseException:
            os.close(self.fd)
            self.fd = None
            raise

    def sample(self, force=False):
        now = time.monotonic()
        if not force and self.last is not None and now - self.last < MONITOR_INTERVAL:
            return
        try:
            self.pins.check()
            if BindPins.identity(os.fstat(self.fd)) != self.identity:
                raise ValueError("host disk monitor run FD identity changed")
            free = available_bytes(self.fd)
            if type(free) is not int or free < 0:
                raise ValueError("host disk monitor free space is not a nonnegative integer")
            self.pins.check()
            ended = time.monotonic()
            gap = max(0.0, ended - self.last) if self.active and self.last is not None else 0.0
            loss = max(0, self.baseline - free)
            self.last = ended
            self.count += 1
            self.min_free, self.max_loss = min(self.min_free, free), max(self.max_loss, loss)
            self.max_gap = max(self.max_gap, gap)
            self.samples.append({"sequence": self.count, "phase": "attached" if self.active else "final",
                                 "at_seconds": ended, "gap_seconds": gap,
                                 "free_bytes": free, "free_loss_bytes": loss})
            violations = [name for name, failed in (
                ("gap", gap > MONITOR_MAX_GAP), ("free-reserve", free < DISK_RESERVE),
                ("filesystem-growth", loss > DISK_GROWTH),
            ) if failed]
            if violations:
                raise ValueError("host disk monitor threshold exceeded: " + ", ".join(violations))
        except Exception as error:
            self.errors.append(str(error)[:1024])
            raise ValueError("host disk monitor failed: " + str(error)) from error

    def start(self):
        self.active = True
        self.last = time.monotonic()
        self.sample(force=True)

    def finish(self):
        try:
            self.sample(force=True)
        finally:
            self.active, self.finished = False, True

    def close(self):
        if self.fd is not None:
            fd, self.fd = self.fd, None
            try:
                os.close(fd)
            except OSError as error:
                self.close_failed = True
                self.errors.append("host disk monitor FD close: " + str(error)[:1024])
        self.closed = not self.close_failed

    def report(self):
        return {"schema_version": 1, "driver": "ATTACHED_LOOP", "root": str(self.path),
                "root_identity": list(self.identity), "policy": disk_monitor_policy(),
                "baseline_free_bytes": self.baseline, "min_free_bytes": self.min_free,
                "max_free_loss_bytes": self.max_loss, "max_gap_seconds": self.max_gap,
                "sample_count": self.count, "samples": list(self.samples), "errors": list(self.errors),
                "active": self.active, "finished": self.finished, "closed": self.closed}


def validate_disk_monitor(value: dict, path: Path, identity: tuple) -> None:
    if type(value) is not dict or type(value.get("schema_version")) is not int or value["schema_version"] != 1 \
            or value.get("driver") != "ATTACHED_LOOP" or value.get("root") != str(path) \
            or value.get("root_identity") != list(identity) \
            or type(value.get("root_identity")) is not list \
            or any(type(item) is not int for item in value["root_identity"]) \
            or value.get("errors") != [] or any(value.get(key) is not expected for key, expected in (
                ("active", False), ("finished", True), ("closed", True))) \
            or json.dumps(value.get("policy"), sort_keys=True) != json.dumps(disk_monitor_policy(), sort_keys=True):
        raise ValueError("host disk monitor identity/policy/incomplete evidence differs")
    for key in ("baseline_free_bytes", "min_free_bytes", "max_free_loss_bytes", "sample_count"):
        if type(value.get(key)) is not int or value[key] < 0:
            raise ValueError("host disk monitor integer evidence missing")
    gap = value.get("max_gap_seconds")
    if type(gap) not in (int, float) or not math.isfinite(gap) or not 0 <= gap <= MONITOR_MAX_GAP \
            or value["baseline_free_bytes"] < DISK_RESERVE + DISK_GROWTH \
            or value["min_free_bytes"] < DISK_RESERVE or value["max_free_loss_bytes"] > DISK_GROWTH \
            or value["sample_count"] < 2:
        raise ValueError("host disk monitor observed threshold/gap violation")
    samples = value.get("samples")
    if type(samples) is not list or len(samples) != min(value["sample_count"], MONITOR_SAMPLES):
        raise ValueError("host disk monitor bounded samples missing")
    previous, final_seen = None, False
    for sequence, sample in enumerate(samples, value["sample_count"] - len(samples) + 1):
        if type(sample) is not dict or type(sample.get("sequence")) is not int or sample["sequence"] != sequence \
                or sample.get("phase") not in ("attached", "final") \
                or final_seen and sample["phase"] != "final":
            raise ValueError("host disk monitor sample sequence/phase differs")
        final_seen = final_seen or sample["phase"] == "final"
        for key in ("at_seconds", "gap_seconds"):
            if type(sample.get(key)) not in (int, float) or not math.isfinite(sample[key]) or sample[key] < 0:
                raise ValueError("host disk monitor finite time evidence missing")
        if previous is not None and (sample["at_seconds"] < previous or sample["phase"] == "attached"
                                    and sample["gap_seconds"] != sample["at_seconds"] - previous):
            raise ValueError("host disk monitor sampling interval differs")
        previous = sample["at_seconds"]
        if type(sample.get("free_bytes")) is not int or sample["free_bytes"] < value["min_free_bytes"] \
                or type(sample.get("free_loss_bytes")) is not int \
                or sample["free_loss_bytes"] != max(0, value["baseline_free_bytes"] - sample["free_bytes"]) \
                or sample["free_loss_bytes"] > value["max_free_loss_bytes"] or sample["gap_seconds"] > gap:
            raise ValueError("host disk monitor extrema differ from samples")
    if not any(sample["phase"] == "attached" for sample in samples):
        raise ValueError("host disk monitor has no attached observations")


def validate_report_headroom(value: dict) -> None:
    allocation = 2 * task.MAX_JSON
    violations = [name for name, failed in (
        ("free-reserve", value["min_free_bytes"] - allocation < DISK_RESERVE),
        ("filesystem-growth", value["max_free_loss_bytes"] + allocation > DISK_GROWTH),
    ) if failed]
    if violations:
        raise ValueError("host disk monitor final report headroom insufficient: " + ", ".join(violations))


def planned_command(profile: str = task.CONTROL) -> list[str]:
    task.process_fsize(profile)
    environment = [f"{key}={value}" for key, value in task.build_environment().items()]
    argv = [
        "/usr/bin/env", "-i", *environment,
        "/usr/bin/python3", "-I", "-B", "-S", "/task/isolated_build_task.py",
    ]
    return argv + (["--profile", profile] if profile != task.CONTROL else [])


def mount_table(path: Path, attempt: Path) -> dict[str, tuple[Path, bool]]:
    return {
        "/workspace/carla": (path / "snapshot/carla", False),
        "/workspace/unreal-engine": (path / "snapshot/unreal-engine", False),
        "/workspace/cmake-cache": (path / "snapshot/cmake-cache", True),
        "/artifacts/carla/cmake-ue-arm64": (path / "snapshot/cmake-cache", True),
        "/task": (attempt / "input", True),
        "/output": (attempt / "output", False),
    }


def labels(name: str) -> dict[str, str]:
    return {LABEL: "compile-only", f"{LABEL}.run": name,
            f"{LABEL}.owner": "1000", f"{LABEL}.image": IMAGE_ID}


def metadata_mode(value, preparation, profile):
    if type(value) is not bool or (value and (
            profile != task.COMPILE_LINK_PROFILE or preparation is not None)) \
            or (not value and preparation is None):
        raise ValueError("invalid fixed metadata-only mode/preparation/profile")


def create_arguments(path: Path, attempt: Path, name: str, profile: str = task.CONTROL, *,
                     metadata_only=False) -> list[str]:
    metadata_mode(metadata_only, path, profile)
    fsize = task.process_fsize(profile)
    args = [
        "container", "create", "--pull=never", "--platform=linux/arm64", "--name", name,
        "--runtime", "runc", "--user", "1000:1000", "--workdir", "/" if metadata_only else "/output",
        "--read-only", "--network", "none", "--ipc", "none", "--cgroupns", "private",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true",
        "--restart", "no", "--no-healthcheck", "--log-driver", "none",
        "--pids-limit", "512", "--memory", str(MEMORY), "--memory-swap", str(MEMORY),
        "--cpus", "2.0", "--ulimit", "core=0:0",
        "--ulimit", f"fsize={fsize}:{fsize}",
    ]
    for key, value in labels(name).items():
        args.extend(("--label", f"{key}={value}"))
    for destination, options in ({} if metadata_only else TMPFS).items():
        args.extend(("--tmpfs", f"{destination}:{options}"))
    for destination, (source, readonly) in ({} if metadata_only else mount_table(path, attempt)).items():
        args.extend(("--mount", f"type=bind,src={source},dst={destination},bind-propagation=rprivate"
                     + (",readonly" if readonly else "")))
    command = ["/usr/bin/env", "-i", "/usr/bin/true"] if metadata_only else (
        planned_command() if profile == task.CONTROL else planned_command(profile))
    return [*args, "--entrypoint", "/usr/bin/env", IMAGE_ID, *command[1:]]


def json_inspect(data: bytes) -> dict:
    if len(data) > task.MAX_JSON:
        raise ValueError("Docker inspect exceeds bound")
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("duplicate Docker inspect field")
            value[key] = item
        return value
    parsed = json.loads(data, object_pairs_hook=unique)
    if not isinstance(parsed, list) or len(parsed) != 1 or not isinstance(parsed[0], dict):
        raise ValueError("Docker inspect must contain exactly one object")
    return parsed[0]


def safe_loader_environment(config: dict) -> None:
    environment = config.get("Env")
    if not isinstance(environment, list) or any(not isinstance(value, str) for value in environment):
        raise ValueError("image/container environment is unavailable")
    for value in environment:
        name = value.split("=", 1)[0]
        if name.startswith("LD_") or name in (
            "GLIBC_TUNABLES", "GCONV_PATH", "LOCPATH", "NLSPATH",
        ):
            raise ValueError("unsafe initial loader environment")


def validate_image(image: dict) -> None:
    if image.get("Id") != IMAGE_ID or image.get("Os") != "linux" \
            or image.get("Architecture") != "arm64":
        raise ValueError("cached image is not the pinned Linux/arm64 image")
    config = image.get("Config")
    if not isinstance(config, dict):
        raise ValueError("image config is missing")
    safe_loader_environment(config)
    for field in ("Volumes", "OnBuild", "Healthcheck"):
        if config.get(field):
            raise ValueError(f"image declares unexpected {field}")
    if config.get("Entrypoint") not in (None, []) or config.get("Cmd") != ["bash"] \
            or config.get("WorkingDir") != "/workspace":
        raise ValueError("image defaults differ from the reviewed cached toolchain")
    rootfs = image.get("RootFS", {})
    layers = rootfs.get("Layers")
    if rootfs.get("Type") != "layers" or not isinstance(layers, list) or not 0 < len(layers) <= 256 \
            or any(not re.fullmatch(r"sha256:[0-9a-f]{64}", str(layer)) for layer in layers):
        raise ValueError("image layer identity is missing")


def require_owned_container(value: dict, identifier: str, name: str) -> None:
    config = value.get("Config")
    if not re.fullmatch(r"[0-9a-f]{64}", identifier) \
            or value.get("Id") != identifier or value.get("Name") != "/" + name \
            or value.get("Image") != IMAGE_ID or not isinstance(config, dict) \
            or config.get("Image") != IMAGE_ID:
        raise ValueError("container full identity differs")
    observed = config.get("Labels")
    if not isinstance(observed, dict) or any(observed.get(key) != wanted
                                           for key, wanted in labels(name).items()):
        raise ValueError("container ownership labels differ")


def validate_container(value: dict, identifier: str, name: str, path: Path, attempt: Path,
                       profile: str = task.CONTROL, *, metadata_only=False) -> None:
    metadata_mode(metadata_only, path, profile)
    fsize = task.process_fsize(profile)
    command = ["/usr/bin/env", "-i", "/usr/bin/true"] if metadata_only else (
        planned_command() if profile == task.CONTROL else planned_command(profile))
    require_owned_container(value, identifier, name)
    config, host, state = (value.get(key) for key in ("Config", "HostConfig", "State"))
    if not isinstance(host, dict) or not isinstance(state, dict):
        raise ValueError("effective container configuration is unavailable")
    safe_loader_environment(config)
    expected_config = {
        "User": "1000:1000", "WorkingDir": "/" if metadata_only else "/output", "Entrypoint": ["/usr/bin/env"],
        "Cmd": command[1:],
    }
    for key, wanted in expected_config.items():
        if config.get(key) != wanted:
            raise ValueError(f"effective container config differs: {key}")
    if value.get("Path") != "/usr/bin/env" or value.get("Args") != command[1:] \
            or config.get("Volumes") not in (None, {}) \
            or config.get("Healthcheck") not in (None, {"Test": ["NONE"]}):
        raise ValueError("effective command/volumes/healthcheck differ")
    expected_host = {
        "Runtime": "runc", "NetworkMode": "none", "IpcMode": "none", "PidMode": "",
        "UTSMode": "", "UsernsMode": "", "CgroupnsMode": "private",
        "Privileged": False, "ReadonlyRootfs": True, "AutoRemove": False,
        "PidsLimit": 512, "Memory": MEMORY, "MemorySwap": MEMORY,
        "NanoCpus": 2_000_000_000, "PublishAllPorts": False,
        "RestartPolicy": {"Name": "no", "MaximumRetryCount": 0},
        "LogConfig": {"Type": "none", "Config": {}},
        "Tmpfs": {} if metadata_only else TMPFS,
    }
    for key, wanted in expected_host.items():
        if metadata_only and key == "Tmpfs" and host.get(key) in (None, {}):
            continue
        if host.get(key) != wanted or type(host.get(key)) is not type(wanted):
            raise ValueError(f"effective isolation differs: {key}")
    if host.get("CapAdd") or host.get("CapDrop") != ["ALL"] \
            or host.get("SecurityOpt") not in (["no-new-privileges=true"], ["no-new-privileges"]):
        raise ValueError("capability/privilege policy differs")
    for key in (
        "Devices", "DeviceRequests", "DeviceCgroupRules", "Links", "VolumesFrom",
        "PortBindings", "GroupAdd", "ExtraHosts", "LxcConf", "Binds", "StorageOpt",
        "Sysctls", "CgroupParent", "Annotations", "ContainerIDFile", "Init",
        "CpuPeriod", "CpuQuota", "CpusetCpus", "CpusetMems", "OomKillDisable",
    ):
        if host.get(key):
            raise ValueError(f"unexpected effective host setting: {key}")
    limits = host.get("Ulimits")
    expected_limits = [
        {"Name": "core", "Soft": 0, "Hard": 0},
        {"Name": "fsize", "Soft": fsize, "Hard": fsize},
    ]
    if not isinstance(limits, list) or any(not isinstance(item, dict) for item in limits) \
            or sorted(limits, key=lambda item: item.get("Name", "")) != expected_limits:
        raise ValueError("effective build ulimits differ; no UID-wide nproc allowed")
    if any(type(item.get(key)) is not int for item in limits for key in ("Soft", "Hard")):
        raise ValueError("effective build ulimits must be integer values")
    expected_mounts = {} if metadata_only else mount_table(path, attempt)
    mounts = value.get("Mounts")
    declarations = host.get("Mounts")
    if metadata_only and declarations is None:
        declarations = []
    if not isinstance(mounts, list) or not isinstance(declarations, list):
        raise ValueError("effective mounts unavailable")
    binds = [mount for mount in mounts if mount.get("Type") == "bind"]
    tmpfs = [mount for mount in mounts if mount.get("Type") == "tmpfs"]
    if len(binds) != len(expected_mounts) or len(binds) + len(tmpfs) != len(mounts) \
            or len(declarations) != len(expected_mounts):
        raise ValueError("unexpected effective mount count/type")
    if metadata_only and mounts:
        raise ValueError("metadata-only container must have no mounts")
    if tmpfs and (len(tmpfs) != len(TMPFS)
                  or {item.get("Destination") for item in tmpfs} != set(TMPFS)
                  or any(item.get("RW") is not True for item in tmpfs)):
        raise ValueError("unexpected tmpfs mounts")
    for destination, (source, readonly) in expected_mounts.items():
        candidates = [mount for mount in binds if mount.get("Destination") == destination]
        declared = [mount for mount in declarations if mount.get("Target") == destination]
        if len(candidates) != 1 or len(declared) != 1:
            raise ValueError("missing or duplicated bind mount")
        mount, declaration = candidates[0], declared[0]
        if mount.get("Source") != str(source) or mount.get("RW") is not (not readonly) \
                or mount.get("Propagation") != "rprivate":
            raise ValueError("effective bind source/mode/propagation differs")
        if declaration.get("Type") != "bind" or declaration.get("Source") != str(source) \
                or declaration.get("ReadOnly", False) is not readonly \
                or declaration.get("VolumeOptions") or declaration.get("TmpfsOptions") \
                or (declaration.get("BindOptions") or {}).get("Propagation") != "rprivate":
            raise ValueError("effective bind declaration differs")
    expected_state = {
        "Status": "created", "Running": False, "Paused": False, "Restarting": False,
        "Dead": False, "Pid": 0, "OOMKilled": False, "Error": "", "ExitCode": 0,
        "StartedAt": ZERO_TIME, "FinishedAt": ZERO_TIME,
    }
    if any(state.get(key) != wanted or type(state.get(key)) is not type(wanted)
           for key, wanted in expected_state.items()) or type(value.get("RestartCount")) is not int \
            or value["RestartCount"] != 0:
        raise ValueError("container is not fresh and never-started")


class BuiltinCopyStream:
    """Drain both Docker pipes while exposing only bounded tar reads."""

    def __init__(self, process, stderr, *, deadline, watcher, state, budget=None, raw_stdout=None):
        if raw_stdout is not None and (isinstance(raw_stdout, io.TextIOBase)
                                       or not callable(getattr(raw_stdout, "write", None))
                                       or not callable(getattr(raw_stdout, "flush", None))):
            raise ValueError("raw image copy sink is not writable/flushable")
        self.process, self.stderr = process, stderr
        self.deadline, self.watcher, self.state = deadline, watcher, state
        self.budget = budget if budget is not None else {}
        self.buffer = bytearray()
        self.selector = selectors.DefaultSelector()
        self.selector.register(process.stdout, selectors.EVENT_READ, 0)
        self.selector.register(process.stderr, selectors.EVENT_READ, 1)
        self.stdout_open = True
        self.raw_stdout = raw_stdout
        if raw_stdout is not None:
            self.state.update(raw_stdout_observed_bytes=0, raw_stdout_retained_bytes=0,
                              raw_stdout_complete=False)

    def pump(self):
        if time.monotonic() >= self.deadline:
            raise ValueError("image builtin copy timeout")
        self.watcher.sample()
        for key, _ in self.selector.select(0.25):
            remaining = BUILTIN_MAX_STREAM - self.budget.get("transport_bytes", 0) if key.data == 0 \
                else task.MAX_JSON - self.state["stderr_bytes"]
            if self.raw_stdout is not None and key.data == 1:
                remaining = min(remaining, BUILTIN_MAX_STREAM - self.budget.get("transport_bytes", 0),
                                BUILTIN_MAX_METADATA - self.budget.get("metadata_bytes", 0))
            block = os.read(key.fileobj.fileno(), min(65536, remaining + 1))
            if not block:
                self.selector.unregister(key.fileobj)
                if key.data == 0:
                    self.stdout_open = False
                continue
            if key.data == 0:
                self.state["stream_bytes"] += len(block)
                if self.raw_stdout is not None:
                    self.state["raw_stdout_observed_bytes"] += len(block)
                self.budget["transport_bytes"] = self.budget.get("transport_bytes", 0) + len(block)
                if self.budget["transport_bytes"] > BUILTIN_MAX_STREAM:
                    raise ValueError("image builtin copy stream byte bound exceeded")
                if self.raw_stdout is not None:
                    written = self.raw_stdout.write(block)
                    if type(written) is not int or not 0 <= written <= len(block):
                        raise ValueError("invalid raw image copy sink write result")
                    self.state["raw_stdout_retained_bytes"] += written
                    if written != len(block):
                        raise ValueError("short raw image copy sink write")
                    self.raw_stdout.flush()
                self.buffer.extend(block)
            else:
                self.state["stderr_bytes"] += len(block)
                if self.state["stderr_bytes"] > task.MAX_JSON:
                    raise ValueError("image builtin copy stderr byte bound exceeded")
                self.stderr.write(block)
                self.stderr.flush()

    def read(self, size):
        if type(size) is not int or not 0 < size <= 65536:
            raise ValueError("image builtin copy requires a bounded read")
        while not self.buffer and self.stdout_open:
            self.pump()
        data = bytes(self.buffer[:size])
        del self.buffer[:size]
        return data

    def finish(self):
        while self.selector.get_map() or self.process.poll() is None:
            self.pump()
            if self.buffer:
                raise ValueError("image builtin parser left unread tar bytes")
        self.process.wait(timeout=max(0.001, self.deadline - time.monotonic()))
        if self.raw_stdout is not None:
            self.state["raw_stdout_complete"] = True


class DockerCLI:
    """Local-only transport; authoritative attached streams have independent bounds."""

    def __init__(self, attempt: Path, artifacts: AttemptDirectory):
        if artifacts.path != attempt:
            raise ValueError("Docker client config must use this attempt's pinned directory")
        binary = shutil.which("docker", path=DOCKER_PATH)
        if not binary:
            raise ValueError("Docker CLI missing; no installation permitted")
        artifacts.mkdir("docker-config")
        config_fd = artifacts.directory_fd("docker-config")
        self.client_fds = (config_fd,)
        self.prefix = [
            binary, "--host", DOCKER_ENDPOINT, "--config", f"/proc/self/fd/{config_fd}",
        ]

    def call(self, args: list[str], timeout: int = 30, sinks=None, check: bool = True, watcher=None,
             state=None):
        if state is not None:
            if type(state) is not dict or state.get("raw_returncode") is not None \
                    or any(key in state for key in ("stdout_bytes", "stderr_bytes")) \
                    or state.get("argv", args) != args \
                    or any(key in state and (type(state[key]) is not str
                                             or task.relative_path(state[key]) != state[key])
                           for key in ("stdout", "stderr")):
                raise ValueError("invalid Docker transport state")
            if sinks is None or type(sinks) not in (tuple, list) or len(sinks) != 2 \
                    or any(not callable(getattr(sink, "write", None))
                           or not callable(getattr(sink, "flush", None))
                           or isinstance(sink, io.TextIOBase) for sink in sinks):
                raise ValueError("Docker transport state requires bounded writable sinks")
            state.update(raw_returncode=None, stdout_bytes=0, stderr_bytes=0, capture_complete=False)
        if tuple(args[:2]) not in {
            ("image", "inspect"), ("container", "create"), ("container", "inspect"),
            ("container", "start"), ("container", "stop"), ("container", "kill"), ("container", "rm"),
        }:
            raise ValueError("Docker operation outside fixed launcher scope")
        if watcher is not None and (tuple(args[:3]) != ("container", "start", "--attach") or not sinks):
            name, identifier = getattr(self, "name", ""), getattr(self, "identifier", None)
            metadata_call = getattr(self, "metadata_only", False) is True and state is not None and (
                args == ["image", "inspect", IMAGE_ID] or (
                    type(name) is str and re.fullmatch(
                        r"carla-private-ubt-metadata-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}", name)
                    and args == create_arguments(None, Path("/"), name, task.COMPILE_LINK_PROFILE,
                                                  metadata_only=True)) or (
                    type(identifier) is str and re.fullmatch(r"[0-9a-f]{64}", identifier)
                    and args in (["container", "inspect", identifier], ["container", "rm", identifier])))
            if not metadata_call or not sinks:
                raise ValueError("host disk monitor requires attached start or fixed metadata transport")
        deadline = time.monotonic() + timeout
        if state is not None and getattr(self, "metadata_only", False) is True:
            fixed_deadline = getattr(self, "deadline", None)
            if type(fixed_deadline) not in (int, float) or not math.isfinite(fixed_deadline):
                raise ValueError("metadata transport requires its original fixed deadline")
            deadline = min(deadline, fixed_deadline)
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(args, timeout)
        captures, sizes = [bytearray(), bytearray()], [0, 0]
        limit = task.MAX_JSON if state is not None else task.MAX_LOG if sinks else task.MAX_JSON
        with subprocess.Popen(
            [*self.prefix, *args], env={"PATH": DOCKER_PATH, "LANG": "C", "LC_ALL": "C"},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            pass_fds=getattr(self, "client_fds", ()),
        ) as process:
            primary_error = None
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ, 0)
                    selector.register(process.stderr, selectors.EVENT_READ, 1)
                    while selector.get_map() or watcher is not None and process.poll() is None:
                        if time.monotonic() >= deadline:
                            raise subprocess.TimeoutExpired(args, timeout)
                        if watcher is not None:
                            watcher.sample()
                        for key, _ in selector.select(0.25):
                            read_size = 65536
                            if state is not None:
                                remaining = limit - sizes[key.data]
                                budget = getattr(self, "budget", None)
                                if getattr(self, "metadata_only", False) is True and type(budget) is dict:
                                    remaining = min(remaining, BUILTIN_MAX_STREAM - budget.get("transport_bytes", 0),
                                                    BUILTIN_MAX_METADATA - budget.get("metadata_bytes", 0))
                                read_size = min(read_size, max(0, remaining) + 1)
                            block = os.read(key.fileobj.fileno(), read_size)
                            if not block:
                                selector.unregister(key.fileobj)
                                continue
                            index = key.data
                            sizes[index] += len(block)
                            if state is not None:
                                state[("stdout_bytes", "stderr_bytes")[index]] = sizes[index]
                            if sizes[index] > limit:
                                raise ValueError("Docker stream exceeds byte bound")
                            if sinks:
                                written = sinks[index].write(block)
                                if state is not None and (type(written) is not int or written != len(block)):
                                    raise ValueError("short Docker transport sink write")
                                sinks[index].flush()
                            else:
                                captures[index].extend(block)
                process.wait(timeout=max(0.1, deadline - time.monotonic()))
                if state is not None:
                    state["capture_complete"] = True
                if check and process.returncode:
                    raise ValueError(f"Docker {' '.join(args[:2])} exited {process.returncode}")
            except BaseException as error:
                primary_error = error
                if state is not None:
                    state["error"] = str(error)[:4096]
                raise
            finally:
                try:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=10)
                except (OSError, subprocess.SubprocessError) as error:
                    if state is not None:
                        state["cleanup_error"] = str(error)[:4096]
                    if state is None or primary_error is None:
                        raise
                finally:
                    if state is not None:
                        state["raw_returncode"] = process.poll()
        return subprocess.CompletedProcess(args, process.returncode, *map(bytes, captures))

    def image_inspect(self):
        return json_inspect(self.call(["image", "inspect", IMAGE_ID]).stdout)

    def create(self, arguments):
        value = self.call(arguments).stdout.decode("ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{64}", value):
            raise ValueError("Docker create returned an invalid full ID")
        return value

    def inspect(self, identifier):
        return json_inspect(self.call(["container", "inspect", identifier]).stdout)

    def copy_image_builtins(self, identifier, consume, *, deadline, watcher, stderr, state, budget=None):
        return self._copy_image_file(identifier, task.IMAGE_BUILTIN_ROOT, consume, deadline=deadline,
                                     watcher=watcher, stderr=stderr, state=state, budget=budget)

    def copy_image_link_input(self, identifier, index, consume, *, deadline, watcher, stderr, state, budget):
        if type(index) is not int or index not in (0, 1):
            raise ValueError("unknown fixed image link input index")
        return self._copy_image_file(identifier, Path(task.IMAGE_LINK_INPUTS[index]), consume,
                                     deadline=deadline, watcher=watcher, stderr=stderr, state=state, budget=budget)

    def copy_package_metadata(self, identifier, index, consume, *, deadline, watcher, stderr, state, budget,
                              raw_stdout=None):
        module, _ = task.load_fixed_module(HERE / task.PRIVATE_HELPER, "ue_private_link_ubt")
        if type(index) is not int or not 0 <= index < len(module.metadata_paths()):
            raise ValueError("unknown fixed package metadata index")
        options = {"raw_stdout": raw_stdout} if raw_stdout is not None else {}
        return self._copy_image_file(identifier, Path(module.metadata_paths()[index]), consume,
                                     deadline=deadline, watcher=watcher, stderr=stderr, state=state,
                                     budget=budget, **options)

    def inspect_package_parents(self, identifier, *, deadline, watcher, state, budget):
        module, _ = task.load_fixed_module(HERE / task.PRIVATE_HELPER, "ue_private_link_ubt")
        rows = []
        for index, _ in enumerate(module.metadata_parent_paths()):
            record = {}
            state.append(record)
            rows.append(self._package_parent_head(
                identifier, index, module, deadline=deadline, watcher=watcher, state=record, budget=budget))
        return rows

    def _package_parent_head(self, identifier, index, module, *, deadline, watcher, state, budget):
        if DOCKER_ENDPOINT != "unix:///var/run/docker.sock":
            raise ValueError("package parent inspection requires the fixed local Docker socket")
        request = module.parent_head_request(identifier, index)
        state.update(path=module.metadata_parent_paths()[index],
                     request=module.base64.b64encode(request).decode("ascii"), response="")
        budget["parent_head_requests"] = budget.get("parent_head_requests", 0) + 1
        if budget["parent_head_requests"] > 2 * len(module.metadata_parent_paths()):
            raise ValueError("package parent HEAD request count bound")
        for key in ("physical_headers", "logical_entries"):
            budget[key] = budget.get(key, 0) + 1
            if budget[key] > task.BUILTIN_MAX_ENTRIES:
                raise ValueError("package parent HEAD shared entry bound")
        def charge(size):
            for key, limit in (("stream_bytes", BUILTIN_MAX_STREAM), ("transport_bytes", BUILTIN_MAX_STREAM),
                               ("metadata_bytes", BUILTIN_MAX_METADATA)):
                budget[key] = budget.get(key, 0) + size
                if budget[key] > limit:
                    raise ValueError("package parent HEAD shared raw/metadata byte bound")
        received = bytearray()
        try:
            charge(len(request))
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ValueError("package parent HEAD timeout")
                connection.settimeout(min(0.25, remaining))
                watcher.sample()
                connection.connect("/var/run/docker.sock")
                connection.sendall(request)
                while not received.endswith(b"\r\n\r\n"):
                    if time.monotonic() >= deadline:
                        raise ValueError("package parent HEAD timeout")
                    watcher.sample()
                    connection.settimeout(min(0.25, max(0.001, deadline - time.monotonic())))
                    try:
                        block = connection.recv(min(2048, module.PARENT_RAW_MAX - len(received) + 1))
                    except socket.timeout:
                        continue
                    if not block:
                        raise ValueError("package parent HEAD truncated headers")
                    received.extend(block)
                    charge(len(block))
                    if len(received) > module.PARENT_RAW_MAX or b"\r\n\r\n" in received[:-4]:
                        raise ValueError("package parent HEAD header/body byte bound")
            record = module.parse_parent_head(identifier, index, request, bytes(received))
            charge(len(json.dumps(record["stat"], indent=2, sort_keys=True).encode()))
            state.update(record)
            return record
        except (OSError, ValueError) as error:
            state["error"] = str(error)[:4096]
            raise
        finally:
            state["response"] = module.base64.b64encode(received).decode("ascii")

    def _copy_image_file(self, identifier, source, consume, *, deadline, watcher, stderr, state, budget,
                         raw_stdout=None):
        if raw_stdout is not None and (isinstance(raw_stdout, io.TextIOBase)
                                       or not callable(getattr(raw_stdout, "write", None))
                                       or not callable(getattr(raw_stdout, "flush", None))):
            raise ValueError("raw image copy sink is not writable/flushable")
        if raw_stdout is not None and (type(deadline) not in (int, float) or not math.isfinite(deadline)
                                       or time.monotonic() >= deadline):
            raise ValueError("raw image copy requires the original unexpired deadline")
        if not re.fullmatch(r"[0-9a-f]{64}", identifier):
            raise ValueError("image builtin copy requires the full controlled container ID")
        allowed = (task.IMAGE_BUILTIN_ROOT, *(Path(path) for path in task.IMAGE_LINK_INPUTS))
        if source not in allowed:
            module, _ = task.load_fixed_module(HERE / task.PRIVATE_HELPER, "ue_private_link_ubt")
            allowed += tuple(Path(path) for path in module.metadata_paths())
        if source not in allowed:
            raise ValueError("image copy path outside the exact allowlist")
        args = ["container", "cp", f"{identifier}:{source}", "-"]
        state.update(command=args, stream_bytes=0, stderr_bytes=0, raw_returncode=None)
        reader = None
        with subprocess.Popen(
            [*self.prefix, *args], env={"PATH": DOCKER_PATH, "LANG": "C", "LC_ALL": "C"},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            pass_fds=getattr(self, "client_fds", ()),
        ) as process:
            try:
                reader = BuiltinCopyStream(process, stderr, deadline=deadline, watcher=watcher,
                                           state=state, budget=budget, raw_stdout=raw_stdout)
                value = consume(reader)
                reader.finish()
                if process.returncode != 0:
                    raise ValueError(f"image builtin Docker copy exited {process.returncode}")
                return value
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                state["error"] = str(error)
                raise
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)
                state["raw_returncode"] = process.returncode
                if reader is not None:
                    reader.selector.close()

    def start_attached(self, identifier, stdout, stderr, watcher=None, *, deadline=None):
        timeout = task.MAX_SECONDS if deadline is None else min(task.MAX_SECONDS, deadline - time.monotonic())
        if timeout <= 0:
            raise ValueError("BUILD_TIMEOUT: total host deadline exhausted before start")
        if watcher is not None:
            return self.call(["container", "start", "--attach", identifier],
                             timeout, (stdout, stderr), False, watcher=watcher).returncode
        return self.call(["container", "start", "--attach", identifier],
                         timeout, (stdout, stderr), False).returncode

    def stop(self, identifier):
        self.call(["container", "stop", "--time", "5", identifier], timeout=20)

    def kill(self, identifier):
        self.call(["container", "kill", identifier], timeout=20)

    def remove(self, identifier):
        return self.call(["container", "rm", identifier]).stdout.decode("ascii").strip()


def cleanup_container(docker, identifier: str, name: str, *, record_removal=False) -> dict:
    result = {"attempted": True, "stopped": False, "removed": False}
    try:
        value = docker.inspect(identifier)
        require_owned_container(value, identifier, name)
        if value.get("State", {}).get("Running") is True:
            try:
                docker.stop(identifier)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                result["stop_error"] = str(error)
            value = docker.inspect(identifier)
            require_owned_container(value, identifier, name)
            if value.get("State", {}).get("Running") is True:
                docker.kill(identifier)
                result["kill_used"] = True
        value = docker.inspect(identifier)
        require_owned_container(value, identifier, name)
        state = value.get("State", {})
        if state.get("Running") is not False or state.get("Pid") != 0 \
                or state.get("Status") not in ("created", "exited", "dead") \
                or state.get("Restarting") is not False or state.get("Paused") is not False:
            raise ValueError("container is not proven stopped")
        result["stopped"] = True
        result["stopped_inspect"] = value
        removed = docker.remove(identifier)
        if record_removal:
            result["remove_response"] = removed
        if removed != identifier:
            raise ValueError("Docker rm did not confirm the full owned ID")
        result["removed"] = True
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    return result


def retain_host_failure(artifacts, pins, preparation, identifier, name, cleanup, private_sources, *,
                        api, deadline, support=None, image_builtins=None, completed_retention=None,
                        initial_free=None, expected_dotnet=None):
    """One bounded fallback after exact owned container removal; no tool execution."""
    record = {"status": "INCOMPLETE", "verification": "INCOMPLETE", "actual_bytes": None,
              "missing_child_exit": "UNKNOWN"}
    module = None
    try:
        pins.check()
        attempt, output = artifacts.path, artifacts.path / "output"
        if type(cleanup) is not dict or attempt.parent != preparation / "output" or attempt.name != name \
                or not re.fullmatch(r"[0-9a-f]{64}", identifier) \
                or cleanup.get("stopped") is not True or cleanup.get("removed") is not True \
                or cleanup.get("remove_response") != identifier:
            raise ValueError("derived retention requires the exact pinned stopped/removed attempt")
        pins.private_fd(attempt)
        pins.private_fd(output)
        stopped = cleanup.get("stopped_inspect")
        if type(stopped) is not dict or type(stopped.get("State")) is not dict:
            raise ValueError("derived retention has no full stopped container inspection")
        require_owned_container(stopped, identifier, name)
        stopped_state = stopped["State"]
        if stopped_state.get("Running") is not False or type(stopped_state.get("Pid")) is not int \
                or stopped_state["Pid"] != 0 or stopped_state.get("Restarting") is not False \
                or stopped_state.get("Paused") is not False:
            raise ValueError("derived retention has no stopped container proof")
        if time.monotonic() >= deadline or api.hash_budget["bytes"] >= api.MAX_HASH_BYTES:
            raise ValueError("no remaining shared host retention time/hash allowance")
        if not hasattr(api, "cleanup_entry_remaining"):
            api.cleanup_entry_remaining = api.MAX_ENTRIES
        if api.cleanup_entry_remaining <= 0:
            raise ValueError("no remaining shared host cleanup traversal allowance")
        module, catalog, patch = check_private_support(attempt / "input", private_sources)
        if type(completed_retention) is dict and completed_retention.get("status") == "BOUNDED_FAILURE_PRODUCTS":
            actual = module.derived_budget(output, api, deadline, reserve_json=False)
            if not module.same(actual, completed_retention.get("bytes")) \
                    or not module.same(completed_retention.get("limit_bytes"), module.MAX_DERIVED):
                raise ValueError("completed retention read-only recount mismatch")
            pins.check()
            record.update(status="READ_ONLY_RECOUNT", actual_bytes=actual, verification="RESOURCE_BOUND_VERIFIED")
            return record
        private_proof, preserve_private, preserve_selected = None, False, False
        manifest = output / "private-ubt/private-ubt.json"
        backup = output / "private-ubt" / module.FAILED_PRIVATE_PROVENANCE
        if os.path.lexists(backup):
            raise ValueError("existing private provenance backup forbids another cleanup episode")
        if os.path.lexists(manifest):
            data = api.read_bytes(manifest, api.MAX_JSON)
            identity = api.file_identity(manifest, api.MAX_JSON, deadline=deadline)
            if not module.same(module.identity(data), identity):
                raise ValueError("private provenance changed while measuring backup")
            descriptor = {"path": "private-ubt/private-ubt.json", **identity}
            record["private_original_descriptor"] = descriptor
            preserve_private = True
            try:
                raw = module.strict_json(data)
                private_proof = module.failure_private_map(raw)
                verified = module.validate_private_ubt(
                    output, {key: Path(value) for key, value in value_roots(preparation).items()},
                    descriptor, task_api=api, catalog=catalog, patch=patch, deadline=deadline,
                    expected_dotnet=expected_dotnet)
                private_proof = verified
                record["verification"] = "PRIVATE_PROVENANCE_VERIFIED"
            except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
                record["private_verification_error"] = str(error)[:4096]
                # Even malformed maps preserve the entire fixed private tree;
                # they cannot select arbitrary paths or silently lose prior bytes.
                pins.check()
                if api.cleanup_entry_remaining <= 0:
                    raise ValueError("no remaining shared backup traversal allowance")
                api.check_disk_budget(output, initial_free if initial_free is not None
                                      else shutil.disk_usage(output).free, len(data))
                api.write_new(backup, data)
                if not module.same(api.file_identity(backup, api.MAX_JSON, deadline=deadline), identity) \
                        or not module.same(api.file_identity(manifest, api.MAX_JSON, deadline=deadline), identity):
                    raise ValueError("private provenance backup/source identity changed")
                pins.check()
                with task.directory_fd(manifest.parent) as directory:
                    os.unlink(manifest.name, dir_fd=directory)
                record["private_failure_backup"] = {
                    "path": "private-ubt/" + module.FAILED_PRIVATE_PROVENANCE, **identity}
        selected = output / "selected/compile-evidence.json"
        if os.path.lexists(selected) and support is not None and image_builtins is not None:
            try:
                _, evidence, selected_catalog, _ = support
                roots = {key: Path(value) for key, value in value_roots(preparation).items()}
                descriptor = {"path": "selected/compile-evidence.json",
                              **api.file_identity(selected, api.MAX_JSON, deadline=deadline)}
                before = read_inventory(output / "artifacts-before.jsonl", deadline=deadline)
                after = read_inventory(output / "artifacts-after.jsonl", roots, deadline=deadline)
                evidence.validate_selected_evidence(
                    output, roots, descriptor, before, after, task_api=api,
                    catalog=selected_catalog, image_builtins=image_builtins)
                preserve_selected = True
            except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
                record["selected_verification_error"] = str(error)[:4096]
        pins.check()
        retained = module.retain_failed_products(
            output, api, sealed_private=preserve_private, sealed_selected=preserve_selected,
            private_proof=private_proof, deadline=deadline)
        actual = module.derived_budget(output, api, deadline, reserve_json=False)
        if not module.same(actual, retained["bytes"]):
            raise ValueError("post-cleanup retained file recount mismatch")
        pins.check()
        retained["prior_private_bytes_preserved"] = preserve_private
        retained["sealed_private_preserved"] = record["verification"] == "PRIVATE_PROVENANCE_VERIFIED"
        record.update(status="BOUNDED_HOST_FAILURE_PRODUCTS", actual_bytes=actual, retention=retained)
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        record["error"] = str(error)[:4096]
        if module is not None and time.monotonic() < deadline:
            try:
                pins.check()
                record["actual_bytes"] = module.derived_budget(
                    artifacts.path / "output", api, deadline, reserve_json=False, enforce=False)
            except (OSError, ValueError) as scan_error:
                record["actual_bytes_error"] = str(scan_error)[:4096]
    return record


def read_inventory(path: Path, roots: dict[str, Path] | None = None, *, deadline=None) -> dict:
    records, total = {}, 0
    deadline = deadline if deadline is not None else time.monotonic() + task.SCAN_SECONDS
    with task.regular_file(path, task.MAX_INVENTORY) as (stream, _):
        while line := stream.readline(65536):
            if len(line) >= 65536 or len(records) >= task.MAX_ENTRIES:
                raise ValueError("artifact inventory exceeds line/count bound")
            row = task.strict_json(line)
            root, relative = row.get("root"), task.relative_path(row.get("path"))
            key = (root, relative)
            if root not in SOURCE_ROOTS or key in records:
                raise ValueError("artifact inventory has an unknown/duplicate path")
            identity = {field: row.get(field) for field in ("bytes", "sha256")}
            if type(identity["bytes"]) is not int or not 0 <= identity["bytes"] <= task.MAX_FILE \
                    or not re.fullmatch(r"[0-9a-f]{64}", str(identity["sha256"])):
                raise ValueError("artifact inventory identity is malformed")
            total += identity["bytes"]
            if total > task.MAX_HASH_BYTES:
                raise ValueError("artifact inventory hash byte bound exceeded")
            if time.monotonic() > deadline:
                raise ValueError("artifact validation time bound exceeded")
            if roots is not None and task.file_identity(roots[root] / relative, deadline=deadline) != identity:
                raise ValueError("host artifact hash differs from container evidence")
            records[key] = identity
    return records


def prepared_inventory(path: Path, profile: str = task.CONTROL) -> dict:
    """Bind the before-inventory to sealed host preparation, not task self-report."""
    task.process_fsize(profile)
    expected = {}
    manifest = "compile-input-manifest.jsonl" if profile in task.TREATMENT_PROFILES \
        else "snapshot-manifest.jsonl"
    with task.regular_file(path / manifest, PREPARATION_MAX_MANIFEST) as (stream, _):
        count = 0
        while line := stream.readline(65536):
            count += 1
            if count > PREPARATION_MAX_ENTRIES or len(line) >= 65536:
                raise ValueError("preparation manifest exceeds evidence bounds")
            row = task.strict_json(line)
            root, relative = row.get("root"), task.relative_path(row.get("path"))
            if root not in task.EVIDENCE_DIRS:
                raise ValueError("unknown prepared artifact root")
            if row.get("type") != "file":
                continue
            selected = task.selected_evidence(root, relative, profile) \
                if profile in task.TREATMENT_PROFILES else task.selected_evidence(root, relative)
            if selected:
                if len(expected) >= task.MAX_ENTRIES:
                    raise ValueError("selected prepared artifacts exceed task evidence count bound")
                if (root, relative) in expected:
                    raise ValueError("duplicate selected prepared artifact")
                expected[(root, relative)] = {key: row.get(key) for key in ("bytes", "sha256")}
    return expected


def validate_task_result(output: Path, path: Path, observed_exit: int,
                         profile: str = task.CONTROL, *, image_builtins=None, deadline=None,
                         image_link_inputs=None, package_metadata=None, proof_api=None, dotnet_origin=None) -> dict:
    fsize = task.process_fsize(profile)
    value = task.strict_json(task.read_bytes(output / "task-result.json"))
    if profile == task.COMPILE_LINK_PROFILE:
        if dotnet_origin is None:
            raise ValueError("no independent fixed-image dotnet attach origin authority")
        dotnet_origin = validate_dotnet_origin(
            output.parent, path, dotnet_origin["container_id"], output.parent.name,
            api=proof_api or task.shared_proof_api(deadline), deadline=deadline or time.monotonic() + 120,
            expected_stream={key: dotnet_origin["stream"][key] for key in ("bytes", "sha256")},
            expected_origin=dotnet_origin)
        authoritative = dotnet_origin["expected_dotnet"]
        reported_tools = value.get("tools")
        if type(reported_tools) is not dict or json.dumps(value.get("dotnet_origin"), sort_keys=True) != json.dumps(
                authoritative, sort_keys=True) or json.dumps(reported_tools.get("dotnet"), sort_keys=True) != json.dumps({
                key: authoritative[key] for key in ("path", "resolved_path", "bytes", "sha256")}, sort_keys=True):
            raise ValueError("task dotnet identity disagrees with original attach origin")
    expected_command = task.fixed_command(profile) if profile in task.TREATMENT_PROFILES else task.fixed_command()
    if profile == task.COMPILE_LINK_PROFILE and value.get("private_ubt") is not None \
            and value.get("command") == task.fixed_command(profile, private_ubt=True):
        expected_command = task.fixed_command(profile, private_ubt=True)
    if type(value.get("schema_version")) is not int or value["schema_version"] != 1 \
            or type(value.get("task_exit")) is not int or value.get("scope") != task.SCOPE \
            or any(flag is not False for flag in value["scope"].values()) \
            or value.get("bridge") != "NOT_IMPLEMENTED" \
            or value.get("command") != expected_command \
            or value.get("cwd") != "/workspace/unreal-engine/Engine/Source" \
            or value.get("environment") != task.build_environment() \
            or value.get("task_exit") != observed_exit:
        raise ValueError("fixed build task identity, scope, or exit differs")
    if type(value.get("profile")) is not str or value["profile"] != profile \
            or type(value.get("expected_fsize_bytes")) is not int or value["expected_fsize_bytes"] != fsize \
            or json.dumps(value.get("limits"), sort_keys=True) != json.dumps(task.task_limits(profile), sort_keys=True):
        raise ValueError("fixed build task profile/process/evidence limits differ")
    effective = value.get("effective_fsize")
    if effective is not None and (
            type(effective) is not list or effective != [fsize, fsize]
            or any(type(item) is not int for item in effective)):
        raise ValueError("fixed build task effective process fsize differs")
    if value.get("source_to_binary") not in ("PARTIAL", "UNKNOWN") \
            or value.get("full_action_binding", False) is not False:
        raise ValueError("task fabricates full source-to-binary binding")
    support = None
    final_link = None
    if profile in task.TREATMENT_PROFILES:
        support = compile_support()
        if image_builtins is None:
            raise ValueError("compile-only task has no independently retained image builtin seal")
        image_builtins = check_builtin_seals(output.parent / "input", image_builtins, deadline=deadline)
        expected_linkage = "RESOLVED_FINAL_LINK" if profile == task.COMPILE_LINK_PROFILE \
            and value.get("status") == "LINK_PASS_PARTIAL" else "UNPROVEN"
        if value.get("source_to_binary") != "UNKNOWN" \
                or value.get("thread_start_linkage") != expected_linkage \
                or value.get("full_action_binding") is not False \
                or "stage" in value or os.path.lexists(output / "stage") \
                or value.get("compile_support") != support[3] \
                or json.dumps(value.get("image_builtins"), sort_keys=True) != json.dumps(
                    task.image_builtin_identity(image_builtins), sort_keys=True):
            raise ValueError("compile-only task support, scope, or no-stage evidence differs")
        if profile == task.COMPILE_LINK_PROFILE:
            final_link = check_link_support(output.parent / "input", value.get("link_helper_source"))
            private_helper, _, _ = check_private_support(
                output.parent / "input", value.get("private_support_sources"))
            if image_link_inputs is None:
                raise ValueError("no independent image archive input seals")
            image_link_inputs = check_image_link_seals(
                output.parent / "input", image_link_inputs, deadline=deadline)
            if json.dumps(value.get("image_link_seals"), sort_keys=True) != json.dumps(
                    task.portable_image_links(image_link_inputs), sort_keys=True):
                raise ValueError("task image archive seals differ from host authority")
            if package_metadata is None:
                raise ValueError("no independently retained package metadata input seals")
            inspection = task.strict_json(task.read_bytes(output.parent / "package-metadata-before.json"))
            observed_metadata = check_package_metadata(
                output.parent, package_metadata, package_metadata["portable"]["container_id"],
                inspection["Name"].removeprefix("/"), path, deadline=deadline)
            if json.dumps(value.get("package_metadata_inputs"), sort_keys=True) != json.dumps(
                    observed_metadata, sort_keys=True):
                raise ValueError("task package metadata seals differ from host authority")
    task.validate_process_errors(value.get("ubt_exit"), value.get("errors"))
    if value.get("status") in ("MISSING_DEPENDENCY", "BUILD_TASK_FAILED"):
        if observed_exit == 0 or not value.get("errors") \
                or value["source_to_binary"] != "UNKNOWN":
            raise ValueError("failed task has no real failure/exit evidence")
        if profile == task.COMPILE_LINK_PROFILE:
            retention = value.get("derived_failure_retention")
            if type(retention) is not dict or retention.get("status") not in ("BOUNDED_FAILURE_PRODUCTS", "INCOMPLETE"):
                raise ValueError("final-link failure has no explicit combined retention result")
            if retention["status"] == "BOUNDED_FAILURE_PRODUCTS":
                actual = private_helper.derived_budget(output, task.evidence_api(), deadline, reserve_json=False)
                if not private_helper.same(actual, retention.get("bytes")) \
                        or not private_helper.same(retention.get("limit_bytes"), private_helper.MAX_DERIVED):
                    raise ValueError("combined retained failure byte claim differs from actual files")
        return value
    if effective is None:
        raise ValueError("fixed build task effective process fsize missing")
    tools = value.get("tools")
    if not isinstance(tools, dict) or set(tools) != set(task.tool_paths(task.ROOTS)):
        raise ValueError("build tool identities are incomplete")
    for name, requested in task.tool_paths(task.ROOTS).items():
        identity = tools[name]
        relative = requested.relative_to(task.ROOTS["ue"]).as_posix() \
            if requested.is_relative_to(task.ROOTS["ue"]) else None
        expected_target = task.IMAGE_TOOL_LINKS.get(relative)
        allowed = Path("/usr") if expected_target is not None or relative is None else task.ROOTS["ue"]
        if not isinstance(identity, dict) or identity.get("path") != str(requested) \
                or type(identity.get("bytes")) is not int or not 0 < identity["bytes"] <= task.MAX_FILE \
                or not re.fullmatch(r"[0-9a-f]{64}", str(identity.get("sha256"))) \
                or not isinstance(identity.get("resolved_path"), str) \
                or not Path(identity["resolved_path"]).is_absolute() \
                or ".." in Path(identity["resolved_path"]).parts \
                or not Path(identity["resolved_path"]).is_relative_to(allowed) \
                or expected_target is not None and identity.get("link_target") != expected_target:
            raise ValueError("build tool executable identity differs")
    image_inputs = value.get("image_link_inputs")
    if not isinstance(image_inputs, dict) or set(image_inputs) != set(task.IMAGE_LINK_INPUTS):
        raise ValueError("selected image link input identities are missing")
    for identity in image_inputs.values():
        if not isinstance(identity, dict) or type(identity.get("bytes")) is not int \
                or not 0 < identity["bytes"] <= task.MAX_FILE \
                or not re.fullmatch(r"[0-9a-f]{64}", str(identity.get("sha256"))) \
                or not isinstance(identity.get("resolved_path"), str) \
                or not Path(identity["resolved_path"]).is_relative_to("/usr"):
            raise ValueError("selected image link input identity differs")
    roots = {key: Path(source) for key, source in value_roots(path).items()}
    before = read_inventory(output / "artifacts-before.jsonl")
    prepared = prepared_inventory(path, profile) if profile in task.TREATMENT_PROFILES else prepared_inventory(path)
    if before != prepared:
        raise ValueError("pre-build inventory differs from sealed preparation manifest")
    after = read_inventory(output / "artifacts-after.jsonl", roots)
    selected = task.evidence_paths(roots, profile) if profile in task.TREATMENT_PROFILES else task.evidence_paths(roots)
    if set(after) != set(selected):
        raise ValueError("post-build artifact inventory omits or adds selected evidence")
    for name, requested in task.tool_paths(task.ROOTS).items():
        if requested.is_relative_to(task.ROOTS["ue"]) \
                and requested.relative_to(task.ROOTS["ue"]).as_posix() not in task.IMAGE_TOOL_LINKS:
            key = ("ue", requested.relative_to(task.ROOTS["ue"]).as_posix())
            identity = {field: tools[name][field] for field in ("bytes", "sha256")}
            if before.get(key) != identity or after.get(key) != identity:
                raise ValueError("snapshot build tool hash differs from sealed and retained evidence")
    for name in ("artifacts-before.jsonl", "artifacts-after.jsonl"):
        if task.file_identity(output / name, task.MAX_INVENTORY) != value.get("inventory", {}).get(name):
            raise ValueError("task artifact inventory hash differs")
    actions = task.log_actions(output / "ubt.stdout")
    if value.get("observed_actions") != actions:
        raise ValueError("task action labels disagree with retained logs")
    ubt_exit = value.get("ubt_exit")
    if type(ubt_exit) is not int:
        raise ValueError("missing UBT real exit")
    proof = None
    proof_api = proof_api or (
        task.shared_proof_api(deadline) if profile == task.COMPILE_LINK_PROFILE else task.evidence_api())
    if support is not None:
        helper, evidence, catalog, _ = support
        task.validate_compile_inputs(before, after, helper, catalog)
        if value.get("compile_evidence") is not None:
            proof = evidence.validate_selected_evidence(
                output, roots, value["compile_evidence"], before, after,
                task_api=proof_api, catalog=catalog, image_builtins=image_builtins)
    linked = None
    if final_link is not None:
        if any(("carla", relative) in before for relative in (task.BINARY, task.RECEIPT)):
            raise ValueError("final-link input contained cached final products")
        if value.get("link_evidence") is not None:
            private_proof = validate_private_tool(
                output, roots, value.get("private_ubt"), value["private_support_sources"],
                deadline=deadline, task_api=proof_api, expected_dotnet=dotnet_origin["expected_dotnet"])
            if value.get("command") != task.fixed_command(profile, private_ubt=True):
                raise ValueError("final link did not use the verified private UBT")
            if final_link.link_preflight(roots, task_api=proof_api,
                                         deadline=deadline or time.monotonic() + 1800,
                                         private_ubt=private_proof) != value.get("link_preflight"):
                raise ValueError("final-link preflight audit changed")
            linked = final_link.validate_final_link_evidence(
                output, roots, value["link_evidence"], before, after,
                task_api=proof_api, compile_evidence=proof, tools=tools,
                image_link_inputs=image_link_inputs, deadline=deadline)
    classification = task.classify(before, after, actions, ubt_exit,
                                   profile=profile, compile_evidence=proof, link_evidence=linked) if support is not None \
        else task.classify(before, after, actions, ubt_exit)
    if any(value.get(key) != wanted for key, wanted in classification.items()):
        raise ValueError("task output classification differs from host evidence")
    if value["status"] == "LINK_PASS_PARTIAL":
        if profile != task.COMPILE_LINK_PROFILE or observed_exit != 0 or ubt_exit != 0 or linked is None:
            raise ValueError("final link claim with failing UBT/container exit or missing proof")
    elif value["status"] == "COMPILE_ONLY_PASS_PARTIAL":
        if profile != task.COMPILE_ONLY_PROFILE or observed_exit != 0 or ubt_exit != 0 or proof is None:
            raise ValueError("compile proof claim with failing UBT/container exit")
    elif value["status"] == "BUILD_OUTPUT_PARTIAL":
        if observed_exit != 0 or ubt_exit != 0:
            raise ValueError("new output claim with failing UBT/container exit")
        task.validate_target_receipt(roots["carla"] / task.RECEIPT)
        task.require_arm64_elf(roots["carla"] / task.BINARY)
        for name, relative in (("CarlaUnreal", task.BINARY), ("CarlaUnreal.target", task.RECEIPT)):
            identity = task.file_identity(output / "stage" / name)
            if identity != value.get("stage", {}).get(name) \
                    or identity != task.file_identity(roots["carla"] / relative):
                raise ValueError("host stage/source output identity differs")
    elif observed_exit == 0:
        raise ValueError("no-output or failed UBT task cannot exit successfully")
    for name in ("ubt.stdout", "ubt.stderr", "ubt.log"):
        if (output / name).exists():
            task.file_identity(output / name, task.MAX_LOG)
    return value


def value_roots(path: Path) -> dict[str, str]:
    return {
        "carla": str(path / "snapshot/carla"),
        "ue": str(path / "snapshot/unreal-engine"),
        "cmake_cache": str(path / "snapshot/cmake-cache"),
    }


def plan(path: Path, profile: str = task.CONTROL) -> dict:
    fsize = task.process_fsize(profile)
    if not path.is_absolute() or ".." in path.parts or path.parent != OUTPUT_ROOT \
            or not re.fullmatch(r"baseline-[A-Za-z0-9_-]+", path.name):
        raise ValueError("plan requires a canonical fixed preparation directory")
    return {
        "schema_version": 1, "status": "PLAN_ONLY", "preparation_dir": str(path),
        "profile": profile, "expected_fsize_bytes": fsize,
        "image_id": IMAGE_ID, "scope": task.SCOPE.copy(), "bridge": "NOT_IMPLEMENTED",
        "source_to_binary": "UNKNOWN",
        "command": task.fixed_command(profile) if profile in task.TREATMENT_PROFILES else task.fixed_command(),
        **({"full_action_binding": False, "thread_start_linkage": "UNPROVEN",
            "image_builtin_policy": builtin_policy()}
           if profile in task.TREATMENT_PROFILES else {}),
        **({"preparation_schema": 3, "treatment_profile": task.COMPILE_ONLY_PROFILE,
            "derived_commands_max": 38, "derived_bytes": 16 * task.GIB}
           if profile == task.COMPILE_LINK_PROFILE else {}),
        "snapshot_roots": value_roots(path),
        "limits": {"cpus": 2, "jobs": 2, "memory": MEMORY, "memory_swap": MEMORY,
                   "pids": 512, "wall_seconds": task.MAX_SECONDS,
                   "log_bytes_each": task.MAX_LOG, "file_bytes": task.MAX_FILE,
                   "process_fsize_bytes": fsize},
        "host_disk_monitor_policy": disk_monitor_policy() if task.monitored_profile(profile) else None,
    }


def execute(path: Path, docker_factory=DockerCLI, profile: str = task.CONTROL) -> dict:
    host_deadline = time.monotonic() + task.MAX_SECONDS if profile in task.TREATMENT_PROFILES else None
    task.process_fsize(profile)
    require_run_path(path)
    if (os.geteuid(), os.getegid()) != (1000, 1000):
        raise ValueError("isolated build requires invoking uid:gid 1000:1000")
    output_root = path / "output"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = f"carla-isolated-{stamp}-{uuid.uuid4().hex}"
    attempt = output_root / name
    result = {
        **plan(path, profile), "status": "ISOLATED_BUILD_FAILED", "attempt_dir": str(attempt),
        "failure_stage": "preparation", "errors": [], "cleaned": False,
        "container_started": False, "source_to_binary": "UNKNOWN",
        "report_persisted": False, "report_retained_via_fd": False,
    }
    docker = identifier = prep = receipt = seals = None
    artifacts = monitor = support = builtin_monitor = image_builtins = link_identity = image_links = None
    package_metadata = None
    origin_authority = None
    host_proof_api = task.shared_proof_api(host_deadline) if profile == task.COMPILE_LINK_PROFILE else None
    private_sources = None
    builtin_attempted = False

    def fail(stage, error):
        result["status"] = "ISOLATED_BUILD_FAILED"
        result["source_to_binary"] = "UNKNOWN"
        result["failure_stage"] = stage
        result["errors"].append({"stage": stage, "error": str(error)})

    def check_deadline():
        if host_deadline is not None and time.monotonic() >= host_deadline:
            raise ValueError("BUILD_TIMEOUT: total host deadline exhausted")

    with BindPins([path, output_root]) as pins:
        try:
            if profile == task.COMPILE_LINK_PROFILE and any(output_root.iterdir()):
                raise ValueError("final-link execution requires a fresh preparation with no prior attempt")
            pins.mkdir(output_root, name)
            artifacts = AttemptDirectory(attempt, pins)
            pins.check()
            prep = preparation_module()
            receipt = validate_receipt(path, prep.validate_prepared_snapshot(path), profile)
            seals = seal_preparation(path, receipt, profile)
            check_deadline()
            pins.check()
            result["preparation_seals"] = seals
            result["source_identity"] = receipt["source_identity"]
            result["cache_policy"] = receipt["cache_policy"]
            result["selection"] = receipt["selection"]
            result["launcher_source"] = task.file_identity(Path(__file__).resolve(), task.MAX_JSON)
            result["failure_stage"] = "build-reserve"
            if shutil.disk_usage(path).free < 320 * task.GIB:
                raise ValueError("build requires 256 GiB reserve plus 64 GiB growth budget")
            for child in ("input", "output"):
                artifacts.mkdir(child)
            if profile in task.TREATMENT_PROFILES:
                result["failure_stage"] = "compile-support"
                support = compile_support()
                for filename, source in compile_support_paths().items():
                    artifacts.write_new("input/" + filename, task.read_bytes(source, task.MAX_JSON))
                result["compile_support_seals"] = {"sources": support[3], "copies": support[3].copy()}
                if profile == task.COMPILE_LINK_PROFILE:
                    _, link_identity = task.load_fixed_module(HERE / task.LINK_HELPER, "ue_final_link_evidence")
                    artifacts.write_new("input/" + task.LINK_HELPER, task.read_bytes(HERE / task.LINK_HELPER))
                    result["link_helper_source"] = link_identity
                    private_sources = {}
                    for filename, source in private_support_paths().items():
                        private_sources[filename] = task.file_identity(source)
                        artifacts.write_new("input/" + filename, task.read_bytes(source))
                    result["private_support_sources"] = private_sources
            data = task.read_bytes(HERE / "isolated_build_task.py", task.MAX_JSON)
            if task.file_identity(HERE / "isolated_build_task.py", task.MAX_JSON) != TASK_SOURCE_IDENTITY:
                raise ValueError("reviewed task source changed since launcher import")
            artifacts.write_new("input/isolated_build_task.py", data)
            task_hash = task.file_identity(attempt / "input/isolated_build_task.py", task.MAX_JSON)
            if task_hash != TASK_SOURCE_IDENTITY:
                raise ValueError("copied task source differs from reviewed source")
            result["task_source"] = task_hash
            if support is not None:
                check_compile_support(attempt / "input", support[3], profile=profile)
                if link_identity is not None:
                    check_link_support(attempt / "input", link_identity)
                    check_private_support(attempt / "input", private_sources)
            for source, _ in mount_table(path, attempt).values():
                pins.add(source)
            pins.check()
            result["failure_stage"] = "image"
            docker = docker_factory(attempt, artifacts)
            image = docker.image_inspect()
            validate_image(image)
            artifacts.write_json("image-inspect.json", image)
            pins.check()
            result["failure_stage"] = "container-create"
            identifier = docker.create(create_arguments(path, attempt, name, profile))
            result["container_id"] = identifier
            result["failure_stage"] = "container-prestart"
            observed = docker.inspect(identifier)
            artifacts.write_json("container-prestart.json", observed)
            validate_container(observed, identifier, name, path, attempt, profile)
            if profile in task.TREATMENT_PROFILES:
                result["failure_stage"] = "image-builtin-extraction"
                check_deadline()
                copy_deadline = min(host_deadline, time.monotonic() + task.BUILTIN_MAX_SECONDS)
                result["image_builtin_extraction"] = {}
                extraction_budget = {} if profile == task.COMPILE_LINK_PROFILE else None
                builtin_attempted = True
                builtin_monitor = DiskMonitor(path, pins)
                try:
                    builtin_monitor.start()
                    with artifacts.open_new("image-builtins.stderr") as stderr:
                        image_builtins = docker.copy_image_builtins(
                            identifier, lambda stream: extract_builtin_tar(
                                stream, artifacts, deadline=copy_deadline, watcher=builtin_monitor,
                                state=result["image_builtin_extraction"], budget=extraction_budget),
                            deadline=copy_deadline, watcher=builtin_monitor, stderr=stderr,
                            state=result["image_builtin_extraction"],
                            **({"budget": extraction_budget} if extraction_budget is not None else {}))
                    result["image_builtin_seals"] = task.image_builtin_identity(image_builtins)
                    if profile == task.COMPILE_LINK_PROFILE:
                        artifacts.pins.mkdir(attempt / "input", task.IMAGE_LINK_COPY)
                        result["image_link_extraction"], extracted = [], {}
                        for index, source in enumerate(task.IMAGE_LINK_INPUTS):
                            state = {}
                            result["image_link_extraction"].append(state)
                            with artifacts.open_new(f"image-link-{index}.stderr") as stderr:
                                extracted.update(docker.copy_image_link_input(
                                    identifier, index, lambda stream, source=source, state=state: extract_builtin_tar(
                                        stream, artifacts, deadline=copy_deadline, watcher=builtin_monitor,
                                        state=state, budget=extraction_budget, image_archive=source),
                                    deadline=copy_deadline, watcher=builtin_monitor, stderr=stderr,
                                    state=state, budget=extraction_budget))
                        artifacts.write_new("input/" + task.IMAGE_LINK_MANIFEST, b"".join(
                            (json.dumps({"path": source, **identity}, sort_keys=True) + "\n").encode()
                            for source, identity in sorted(extracted.items())))
                        image_links = task.image_link_seal(
                            attempt / "input" / task.IMAGE_LINK_MANIFEST, attempt / "input" / task.IMAGE_LINK_COPY,
                            deadline=copy_deadline)
                        result["image_link_seals"] = task.portable_image_links(image_links)
                        result["failure_stage"] = "image-package-metadata-extraction"
                        result["package_metadata_extraction"] = {}
                        package_metadata = collect_package_metadata(
                            artifacts, docker, identifier, name, path, deadline=copy_deadline,
                            watcher=builtin_monitor, budget=extraction_budget,
                            state=result["package_metadata_extraction"])
                        result["package_metadata_inputs"] = package_metadata
                        result["image_extraction_budget"] = extraction_budget.copy()
                finally:
                    try:
                        if builtin_monitor.active:
                            builtin_monitor.finish()
                    finally:
                        builtin_monitor.close()
                        result["image_builtin_disk_monitor"] = builtin_monitor.report()
                validate_disk_monitor(result["image_builtin_disk_monitor"], path,
                                      BindPins.identity(os.fstat(pins.private_fd(path))))
                check_deadline()
                result["failure_stage"] = "container-prestart"
            # Full source/snapshot sealing is only valid before tools modify the copy.
            current = validate_receipt(path, prep.validate_prepared_snapshot(path), profile)
            if current != receipt or seal_preparation(path, current, profile) != seals:
                raise ValueError("preparation changed between validation and start")
            if task.file_identity(attempt / "input/isolated_build_task.py", task.MAX_JSON) != task_hash:
                raise ValueError("fixed task source changed before start")
            if support is not None:
                check_compile_support(attempt / "input", support[3], builtin_package=builtin_attempted, profile=profile)
                if link_identity is not None:
                    check_link_support(attempt / "input", link_identity)
                    check_private_support(attempt / "input", private_sources)
                image_builtins = check_builtin_seals(
                    attempt / "input", image_builtins, deadline=host_deadline)
                if image_links is not None:
                    image_links = check_image_link_seals(attempt / "input", image_links, deadline=host_deadline)
                if package_metadata is not None:
                    check_package_metadata(attempt, package_metadata, identifier, name, path, deadline=host_deadline)
            pins.check()
            # Full hashing can take time; inspect effective settings again at the start boundary.
            observed = docker.inspect(identifier)
            validate_container(observed, identifier, name, path, attempt, profile)
            artifacts.write_json("container-start-boundary.json", observed)
            if support is not None:
                check_compile_support(attempt / "input", support[3], builtin_package=builtin_attempted, profile=profile)
                if link_identity is not None:
                    check_link_support(attempt / "input", link_identity)
                    check_private_support(attempt / "input", private_sources)
                image_builtins = check_builtin_seals(
                    attempt / "input", image_builtins, deadline=host_deadline)
                if image_links is not None:
                    image_links = check_image_link_seals(attempt / "input", image_links, deadline=host_deadline)
                if package_metadata is not None:
                    check_package_metadata(attempt, package_metadata, identifier, name, path, deadline=host_deadline)
                if task.file_identity(attempt / "input/isolated_build_task.py", task.MAX_JSON) != task_hash:
                    raise ValueError("fixed task source changed at start boundary")
            pins.check()
            result["failure_stage"] = "build"
            check_deadline()
            if task.monitored_profile(profile):
                monitor = DiskMonitor(path, pins, baseline_free=builtin_monitor.baseline) \
                    if builtin_monitor is not None else DiskMonitor(path, pins)
            with artifacts.open_new("container.stdout") as stdout, \
                    artifacts.open_new("container.stderr") as stderr:
                pins.check()
                try:
                    if monitor is not None:
                        monitor.start()
                        result["container_started"] = True
                        attached_exit = docker.start_attached(
                            identifier, stdout, stderr, watcher=monitor, deadline=host_deadline) \
                            if host_deadline is not None else docker.start_attached(
                                identifier, stdout, stderr, watcher=monitor)
                    else:
                        result["container_started"] = True
                        attached_exit = docker.start_attached(identifier, stdout, stderr)
                finally:
                    if monitor is not None and monitor.active:
                        monitor.finish()
            if profile == task.COMPILE_LINK_PROFILE:
                origin_authority = validate_dotnet_origin(
                    attempt, path, identifier, name, api=host_proof_api, deadline=host_deadline)
                result["dotnet_origin_authority"] = origin_authority
            ended = docker.inspect(identifier)
            artifacts.write_json("container-postbuild.json", ended)
            require_owned_container(ended, identifier, name)
            state = ended.get("State", {})
            result["container_exit"] = state.get("ExitCode")
            if profile in task.TREATMENT_PROFILES:
                result["container_postbuild_state"] = state
            if state.get("Status") != "exited" or state.get("Running") is not False \
                    or state.get("Pid") != 0 or state.get("OOMKilled") is not False \
                    or state.get("Restarting") is not False or state.get("Paused") is not False \
                    or state.get("Dead") is not False or state.get("Error") != "" \
                    or type(ended.get("RestartCount")) is not int or ended["RestartCount"] != 0 \
                    or type(state.get("ExitCode")) is not int \
                    or state["ExitCode"] != attached_exit \
                    or state.get("StartedAt") in (None, ZERO_TIME) \
                    or state.get("FinishedAt") in (None, ZERO_TIME):
                raise ValueError("container exit/OOM/restart evidence differs")
            result["failure_stage"] = "original-preservation"
            preserved = validate_receipt(path, prep.validate_original_sources(path), profile)
            if preserved != receipt or seal_preparation(path, preserved, profile) != seals:
                raise ValueError("sealed original input identities changed")
            pins.check()
            result["original_sources_preserved"] = True
            result["failure_stage"] = "output-validation"
            check_deadline()
            built = validate_task_result(
                attempt / "output", path, state["ExitCode"], profile,
                image_builtins=image_builtins, deadline=host_deadline,
                image_link_inputs=image_links, package_metadata=package_metadata,
                proof_api=host_proof_api, dotnet_origin=origin_authority) if image_builtins is not None \
                else validate_task_result(attempt / "output", path, state["ExitCode"], profile)
            check_deadline()
            pins.check()
            result["task_result"] = built
            result["status"] = built["status"]
            result["source_to_binary"] = built["source_to_binary"]
            result["failure_stage"] = built["failure_stage"]
        except (OSError, ValueError, KeyError, TypeError, RecursionError,
                subprocess.SubprocessError) as error:
            fail(result["failure_stage"], error)
        finally:
            if monitor is not None and monitor.active:
                try:
                    monitor.finish()
                except (OSError, ValueError) as error:
                    fail("host-disk-monitor", error)
            namespace_valid = True
            try:
                pins.check()
            except (OSError, ValueError) as error:
                namespace_valid = False
                result["original_sources_preserved"] = False
                fail("filesystem-ancestry", error)
            result["filesystem_ancestry_preserved"] = namespace_valid
            if docker is not None and identifier is not None:
                result["cleanup"] = cleanup_container(
                    docker, identifier, name, **({"record_removal": True} if profile == task.COMPILE_LINK_PROFILE else {}))
                result["cleaned"] = result["cleanup"]["removed"] is True
                if not result["cleaned"]:
                    fail("cleanup", "owned container cleanup not confirmed")
                if profile == task.COMPILE_LINK_PROFILE and result["status"] != "LINK_PASS_PARTIAL":
                    try:
                        if namespace_valid:
                            origin_authority = validate_dotnet_origin(
                                attempt, path, identifier, name, api=host_proof_api, deadline=host_deadline,
                                expected_stream=({key: origin_authority["stream"][key] for key in ("bytes", "sha256")}
                                                 if origin_authority is not None else None),
                                expected_origin=origin_authority)
                            result["dotnet_origin_authority"] = origin_authority
                    except (OSError, ValueError, KeyError, TypeError) as origin_error:
                        origin_authority = None
                        result["dotnet_origin_incomplete"] = str(origin_error)[:4096]
                    retained = retain_host_failure(
                        artifacts, pins, path, identifier, name, result["cleanup"], private_sources,
                        api=host_proof_api, deadline=host_deadline, support=support, image_builtins=image_builtins,
                        completed_retention=(result.get("task_result") or {}).get("derived_failure_retention"),
                        initial_free=monitor.baseline if monitor is not None else None,
                        expected_dotnet=origin_authority["expected_dotnet"] if origin_authority is not None else None)
                    result["host_failure_retention"] = retained
                    if retained["status"] == "INCOMPLETE":
                        fail("derived-failure-retention", retained.get("error", "shared failure retention incomplete"))
            if namespace_valid and result["container_started"] \
                    and not result.get("original_sources_preserved") \
                    and prep is not None and receipt is not None:
                try:
                    preserved = validate_receipt(path, prep.validate_original_sources(path), profile)
                    if preserved != receipt or seal_preparation(path, preserved, profile) != seals:
                        raise ValueError("sealed original input identities changed")
                    pins.check()
                    result["original_sources_preserved"] = True
                except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
                    result["original_sources_preserved"] = False
                    fail("original-preservation", error)
            if support is not None:
                try:
                    check_compile_support(attempt / "input", support[3], builtin_package=builtin_attempted, profile=profile)
                    if link_identity is not None:
                        check_link_support(attempt / "input", link_identity)
                        check_private_support(attempt / "input", private_sources)
                    if image_builtins is not None:
                        check_builtin_seals(attempt / "input", image_builtins)
                    if image_links is not None:
                        check_image_link_seals(attempt / "input", image_links)
                    if package_metadata is not None:
                        check_package_metadata(attempt, package_metadata, identifier, name, path)
                except (OSError, ValueError) as error:
                    fail("compile-support", error)
            if builtin_monitor is not None:
                try:
                    validate_disk_monitor(result["image_builtin_disk_monitor"], path,
                                          BindPins.identity(os.fstat(pins.private_fd(path))))
                except (OSError, ValueError, KeyError) as error:
                    fail("image-builtin-monitor", error)
            if monitor is not None:
                try:
                    monitor.sample(force=True)
                except (OSError, ValueError) as error:
                    fail("host-disk-monitor", error)
                finally:
                    monitor.close()
                    result["host_disk_monitor"] = monitor.report()
                try:
                    identity = BindPins.identity(os.fstat(pins.private_fd(path)))
                    validate_disk_monitor(result["host_disk_monitor"], path, identity)
                    validate_report_headroom(result["host_disk_monitor"])
                except (OSError, ValueError) as error:
                    fail("host-disk-monitor", error)
            if artifacts is not None:
                try:
                    result["report_persisted"] = True
                    if task.monitored_profile(profile) and len(
                            (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()) > task.MAX_JSON:
                        raise ValueError("bounded build report exceeds JSON limit")
                    artifacts.replace_result(result)
                except (OSError, ValueError) as error:
                    result["report_persisted"] = False
                    result["original_sources_preserved"] = False
                    fail("output-persistence", error)
                    try:
                        pins.check()
                    except (OSError, ValueError):
                        result["filesystem_ancestry_preserved"] = False
                    try:
                        result["retained_attempt_path"] = os.readlink(
                            f"/proc/self/fd/{artifacts.directory_fd()}"
                        )
                        result["report_retained_via_fd"] = True
                        result["report_persisted"] = True
                        artifacts.replace_result(result, detached=True)
                    except (OSError, ValueError) as fallback_error:
                        result["report_persisted"] = False
                        result["report_retained_via_fd"] = False
                        fail("output-persistence", fallback_error)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--preparation-dir", required=True, type=Path)
    parser.add_argument("--profile", choices=task.PROFILES, default=task.CONTROL)
    args = parser.parse_args(argv)
    try:
        result = execute(args.preparation_dir, profile=args.profile) if args.execute \
            else plan(args.preparation_dir, args.profile)
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "ISOLATED_BUILD_FAILED", "error": str(error),
                          "scope": task.SCOPE, "source_to_binary": "UNKNOWN"}))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] in ("PLAN_ONLY", "BUILD_OUTPUT_PARTIAL", "COMPILE_ONLY_PASS_PARTIAL", "LINK_PASS_PARTIAL") else 1


if __name__ == "__main__":
    raise SystemExit(main())
