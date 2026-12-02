#!/usr/bin/env python3
"""Verify static audit byte receipts against local UE text, without execution."""

import argparse
from contextlib import contextmanager, ExitStack
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat


ROOT = Path(__file__).absolute().parents[2]
DEFAULT_UE_ROOT = ROOT / "third_party/unreal-engine"
REPORT_PATHS = (
    ROOT / "config/carla/bridge-owner-audit-20261202.json",
    ROOT / "config/carla/bridge-cache-audit-20261202.json",
)
AUDIT_KINDS = {"owner-lifecycle", "cache-callbacks"}
BOUNDARIES = {
    "engine_integration": False,
    "gpu_runtime_tested": False,
    "carla_runtime_accepted": False,
    "fault_reproduced": False,
}
MAX_REPORT_BYTES = 1024**2
MAX_SOURCE_BYTES = 2 * 1024**2
SOURCE_PREFIXES = {
    ("Engine", "Source", "Runtime", name)
    for name in ("VulkanRHI", "RHI", "RenderCore")
}
SOURCE_EXTENSIONS = {".cpp", ".h", ".inl", ".cs"}
FILE_FIELDS = ("st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns", "st_ctime_ns")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact_keys(value, keys, context):
    require(type(value) is dict and value.keys() == set(keys),
            f"{context}: expected exact object fields")


def integer(value, minimum, maximum, context):
    require(type(value) is int and minimum <= value <= maximum,
            f"{context}: expected integer in {minimum}..{maximum}")


def text(value, context, maximum=None):
    require(type(value) is str and bool(value), f"{context}: expected nonempty string")
    require(maximum is None or len(value) <= maximum, f"{context}: string too long")


def digest(value, context):
    require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None,
            f"{context}: expected lowercase SHA256")


def source_path(value):
    text(value, "source path")
    parts = value.split("/")
    require(not value.startswith("/") and "\\" not in value and "\0" not in value
            and all(part not in ("", ".", "..") for part in parts),
            "source path must be canonical relative POSIX without traversal")
    require(len(parts) >= 5 and tuple(parts[:4]) in SOURCE_PREFIXES
            and PurePosixPath(value).suffix in SOURCE_EXTENSIONS,
            "source path is outside the permitted source directories/extensions")
    return value


def strict_json(data):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, f"duplicate JSON key: {key}")
            value[key] = item
        return value

    def nonfinite(value):
        raise ValueError(f"non-finite JSON number: {value}")

    def finite_float(value):
        number = float(value)
        require(math.isfinite(number), "non-finite JSON number")
        return number

    try:
        return json.loads(data, object_pairs_hook=unique, parse_constant=nonfinite,
                          parse_float=finite_float)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ValueError(f"invalid JSON: {error}") from error


def validate_report(data):
    """Check only the fixed schema; no report prose is interpreted as proof."""
    report = strict_json(data)
    exact_keys(report, (
        "schema_version", "audit_kind", "scope", "source_files", "findings",
        "unknowns", "proposals", "conclusion",
    ), "report")
    integer(report["schema_version"], 1, 1, "schema_version")
    require(type(report["audit_kind"]) is str and report["audit_kind"] in AUDIT_KINDS,
            "audit_kind must be owner-lifecycle or cache-callbacks")
    scope = report["scope"]
    expected_scope = {"read_only": True, **BOUNDARIES}
    exact_keys(scope, expected_scope, "scope")
    require(all(type(scope[key]) is bool and scope[key] is value
                for key, value in expected_scope.items()), "scope boundary differs")
    require(type(report["conclusion"]) is str
            and report["conclusion"] == "STATIC_REVIEW_ONLY",
            "conclusion must be STATIC_REVIEW_ONLY")

    for field, low, high in (
        ("source_files", 1, 24), ("findings", 1, 64),
        ("unknowns", 1, 32), ("proposals", 0, 12),
    ):
        require(type(report[field]) is list and low <= len(report[field]) <= high,
                f"{field}: expected {low}..{high} entries")

    paths = set()
    for receipt in report["source_files"]:
        exact_keys(receipt, ("path", "bytes", "sha256"), "source_files entry")
        path = source_path(receipt["path"])
        require(path not in paths, f"duplicate source path: {path}")
        paths.add(path)
        integer(receipt["bytes"], 0, MAX_SOURCE_BYTES, "source bytes")
        digest(receipt["sha256"], "source sha256")

    identifiers = set()
    for field in ("findings", "unknowns", "proposals"):
        for entry in report[field]:
            keys = {
                "findings": ("id", "summary", "evidence"),
                "unknowns": ("id", "summary", "required_evidence"),
                "proposals": ("id", "summary", "status", "evidence"),
            }[field]
            exact_keys(entry, keys, f"{field} entry")
            text(entry["id"], "id")
            require(entry["id"] not in identifiers, "duplicate entry id")
            identifiers.add(entry["id"])
            text(entry["summary"], "summary", 2000)
            if field == "unknowns":
                text(entry["required_evidence"], "required_evidence", 2000)
                continue
            if field == "proposals":
                require(type(entry["status"]) is str
                        and entry["status"] == "NOT_IMPLEMENTED",
                        "proposal status must be NOT_IMPLEMENTED")
            evidence = entry["evidence"]
            require(type(evidence) is list and 1 <= len(evidence) <= 16,
                    "evidence: expected 1..16 entries")
            for item in evidence:
                exact_keys(item, ("path", "line_start", "line_end", "sha256"),
                           "evidence entry")
                path = source_path(item["path"])
                require(path in paths, "evidence path is not declared in source_files")
                require(type(item["line_start"]) is int and item["line_start"] >= 1
                        and type(item["line_end"]) is int
                        and item["line_start"] <= item["line_end"]
                        and item["line_end"] - item["line_start"] + 1 <= 120,
                        "evidence range must be 1-based inclusive and at most 120 lines")
                digest(item["sha256"], "evidence sha256")
    return report


def file_identity(metadata):
    return tuple(getattr(metadata, name) for name in FILE_FIELDS)


class ReadOnlyInputs:
    """Pin regular inodes before opening for data, and retain input identities."""

    def __init__(self):
        self.files = {}
        self.directories = {}

    @contextmanager
    def directory_fd(self, path):
        path = Path(path)
        require(path.is_absolute() and ".." not in path.parts
                and "\\" not in str(path) and "\0" not in str(path),
                "input root/path must be absolute without traversal or backslashes")
        flags = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        current = os.open("/", flags)
        try:
            opened_path = Path("/")
            for part in (None, *path.parts[1:]):
                if part is not None:
                    following = os.open(part, flags, dir_fd=current)
                    os.close(current)
                    current = following
                    opened_path = opened_path / part
                metadata = os.fstat(current)
                identity = (metadata.st_dev, metadata.st_ino, metadata.st_mode)
                require(identity == self.directories.setdefault(opened_path, identity),
                        f"directory identity changed: {opened_path}")
            yield current
        finally:
            os.close(current)

    def read(self, path, maximum):
        path = Path(path)
        with self.directory_fd(path.parent) as parent, ExitStack() as stack:
            pinned = os.open(path.name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC,
                             dir_fd=parent)
            stack.callback(os.close, pinned)
            before = os.fstat(pinned)
            require(stat.S_ISREG(before.st_mode) and 0 <= before.st_size <= maximum,
                    f"not a bounded regular file: {path}")
            identity = file_identity(before)
            require(identity == self.files.get(path, identity), f"input changed: {path}")
            # O_PATH never opens a device/FIFO for I/O. Reopen this pinned regular inode.
            fd = os.open(f"/proc/self/fd/{pinned}", os.O_RDONLY | os.O_NONBLOCK
                         | os.O_CLOEXEC)
            stack.callback(os.close, fd)
            require(file_identity(os.fstat(fd)) == identity,
                    f"input changed while opening: {path}")
            data = bytearray()
            while len(data) <= maximum:
                block = os.read(fd, min(65536, maximum + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
            require(len(data) == before.st_size and len(data) <= maximum
                    and file_identity(os.fstat(pinned)) == identity
                    and file_identity(os.fstat(fd)) == identity
                    and file_identity(os.stat(path.name, dir_fd=parent,
                                              follow_symlinks=False)) == identity,
                    f"input changed during read: {path}")
            self.files[path] = identity
            return bytes(data)

    def recheck(self):
        """Rewalk all paths, including ancestors, after both reports were checked."""
        for path, expected in self.files.items():
            with self.directory_fd(path.parent) as parent:
                fd = os.open(path.name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC,
                             dir_fd=parent)
                try:
                    require(file_identity(os.fstat(fd)) == expected,
                            f"input changed at final recheck: {path}")
                finally:
                    os.close(fd)


def verify_audits(ue_root, report_paths=None):
    """Verify the two receipts as one read set; explicit paths support inert tests."""
    report_paths = REPORT_PATHS if report_paths is None else report_paths
    require(len(report_paths) == 2, "exactly two audit reports are required")
    inputs = ReadOnlyInputs()
    ue_root = Path(ue_root)
    with inputs.directory_fd(ue_root):
        pass
    kinds = set()
    sources = {}
    ranges = 0
    for report_path in report_paths:
        report = validate_report(inputs.read(report_path, MAX_REPORT_BYTES))
        kind = report["audit_kind"]
        require(kind not in kinds, "audit kinds must be exactly owner-lifecycle/cache-callbacks")
        kinds.add(kind)
        for receipt in report["source_files"]:
            path = receipt["path"]
            if path not in sources:
                sources[path] = inputs.read(ue_root / path, MAX_SOURCE_BYTES)
            source = sources[path]
            require(len(source) == receipt["bytes"]
                    and hashlib.sha256(source).hexdigest() == receipt["sha256"],
                    f"source size/SHA256 mismatch: {path}")
        for entry in report["findings"] + report["proposals"]:
            for evidence in entry["evidence"]:
                lines = sources[evidence["path"]].splitlines(keepends=True)
                require(evidence["line_end"] <= len(lines),
                        f"evidence range extends beyond source: {evidence['path']}")
                selected = b"".join(lines[evidence["line_start"] - 1:evidence["line_end"]])
                require(hashlib.sha256(selected).hexdigest() == evidence["sha256"],
                        f"evidence range SHA256 mismatch: {evidence['path']}")
                ranges += 1
    require(kinds == AUDIT_KINDS, "audit kinds must be exactly owner-lifecycle/cache-callbacks")
    inputs.recheck()
    return {
        "status": "SOURCE_AUDIT_VERIFIED",
        "verified_reports": 2,
        "verified_files": len(sources),
        "verified_ranges": ranges,
        "revision_checked": False,
        **BOUNDARIES,
    }


class AuditArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv=None):
    parser = AuditArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--ue-root", default=DEFAULT_UE_ROOT, type=Path)
    try:
        args = parser.parse_args(argv)
        result = verify_audits(args.ue_root)
    except (OSError, ValueError, TypeError, OverflowError, RecursionError) as error:
        result = {
            "status": "SOURCE_AUDIT_FAILED", "error": str(error),
            "revision_checked": False, **BOUNDARIES,
        }
        print(json.dumps(result, sort_keys=True, allow_nan=False))
        return 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
