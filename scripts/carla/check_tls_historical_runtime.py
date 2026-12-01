#!/usr/bin/env python3
"""Compare historical loader/libc bytes without executing them or a container."""

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import struct


ROOT = Path(__file__).resolve().parents[2]
HISTORICAL_IMAGE = (
    "sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064"
)
# Pinned from fault-run/fault-tls.json and the 2026-11-07 bridge REA.
LIBRARIES = {
    "ld-linux-aarch64.so.1": {
        "path": "/usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1",
        "sha256": "1f4fe51e11324b5bcc01ef1fd3859b5dd344ec16a8674d74ce618ef65016fbaf",
        "bytes": 187776,
    },
    "libc.so.6": {
        "path": "/usr/lib/aarch64-linux-gnu/libc.so.6",
        "sha256": "79fd4ecae5fb5fab4e17ec4f145d2b79026559dce52f01a478b0a04fef3dff06",
        "bytes": 1661968,
    },
}
MAX_JSON = 1024 * 1024
MAX_LIBRARY = 16 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


class ReadOnlyTree:
    """Open each component with no symlink following, retaining directory FDs."""

    def __init__(self, path, owned=False):
        self.path = Path(path)
        self.owned = owned

    def __enter__(self):
        self.stack = ExitStack()
        try:
            require(self.path.is_absolute() and ".." not in self.path.parts,
                    "input root must be an absolute path without '..'")
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            self.fd = os.open("/", flags)
            self.stack.callback(os.close, self.fd)
            for part in self.path.parts[1:]:
                self.fd = os.open(part, flags, dir_fd=self.fd)
                self.stack.callback(os.close, self.fd)
            if self.owned:
                self.check_owner(os.fstat(self.fd))
            return self
        except BaseException:
            self.stack.close()
            raise

    def __exit__(self, *args):
        self.stack.close()

    @staticmethod
    def check_owner(metadata):
        require(metadata.st_uid != 0 and metadata.st_uid == os.geteuid(),
                "runtime rootfs or library path is root-owned/not owned by this user")

    def read(self, relative, limit):
        relative = PurePosixPath(relative)
        require(not relative.is_absolute() and relative.parts
                and ".." not in relative.parts, "unsafe relative input path")
        with ExitStack() as stack:
            fd = self.fd
            for part in relative.parts[:-1]:
                fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                             dir_fd=fd)
                stack.callback(os.close, fd)
                if self.owned:
                    self.check_owner(os.fstat(fd))
            fd = os.open(relative.name, os.O_PATH | os.O_NOFOLLOW, dir_fd=fd)
            stack.callback(os.close, fd)
            before = os.fstat(fd)
            require(stat.S_ISREG(before.st_mode), f"not a regular file: {relative}")
            require(0 < before.st_size <= limit, f"missing or unbounded file: {relative}")
            if self.owned:
                self.check_owner(before)
            # Reopen the pinned regular inode, never a device node or a swapped pathname.
            fd = os.open(f"/proc/self/fd/{fd}", os.O_RDONLY | os.O_NONBLOCK)
            stack.callback(os.close, fd)
            opened = os.fstat(fd)
            require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino),
                    f"file identity changed during open: {relative}")
            data = bytearray()
            while len(data) <= limit:
                chunk = os.read(fd, min(1024 * 1024, limit + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            after = os.fstat(fd)
            fields = ("st_dev", "st_ino", "st_mode", "st_uid", "st_size",
                      "st_mtime_ns", "st_ctime_ns")
            require(len(data) == before.st_size
                    and all(getattr(before, key) == getattr(after, key) for key in fields),
                    f"file changed during read: {relative}")
            return bytes(data)


def elf_identity(data):
    require(len(data) >= 64 and data[:7] == b"\x7fELF\x02\x01\x01",
            "expected ELF64 little-endian version 1")
    header = struct.unpack_from("<HHIQQQIHHHHHH", data, 16)
    kind, machine, version = header[:3]
    require(kind == 3 and machine == 183 and version == 1 and header[7] == 64,
            "expected AArch64 ET_DYN ELF with a 64-byte header")
    return "ELF64_LE_AARCH64_ET_DYN"


def inspect_library(data, expected):
    architecture = elf_identity(data)
    digest = hashlib.sha256(data).hexdigest()
    require(len(data) == expected["bytes"] and digest == expected["sha256"],
            f"historical library size/hash mismatch: {expected['path']}")
    return {"path": expected["path"], "sha256": digest, "bytes": len(data),
            "architecture": architecture}


def check_checker_process():
    require(os.uname().sysname == "Linux", "static gate requires Linux")
    require(os.geteuid() != 0, "do not run this gate as root or through sudo")
    require(not any(key.startswith("LD_") and value
                    for key, value in os.environ.items()),
            "nonempty LD_* environment is not allowed for the static checker")
    with open("/proc/self/maps", "rb") as stream:
        maps = stream.read(4 * 1024 * 1024 + 1)
    require(0 < len(maps) <= 4 * 1024 * 1024, "cannot bound checker library maps")
    require(not any(name in maps.lower()
                    for name in (b"libnvidia", b"libvulkan", b"libcuda", b"libcudart")),
            "GPU library is already mapped in the checker process")


def analyze(evidence_dir, runtime_rootfs=None):
    report = {
        "schema_version": 1,
        "status": "BLOCKED",
        "scope": "Static loader/libc file identities only; no target code execution",
        "evidence_dir": str(evidence_dir),
        "historical_image_reference": HISTORICAL_IMAGE,
        "historical_image_identity_verified": False,
        "archive_identity_status": "NOT_CHECKED",
        "runtime_rootfs_identity_status": "UNAVAILABLE",
        "runtime_execution_gate": "CLOSED",
        "historical_container_runtime_tested": False,
        "gpu_execution_performed": False,
        "container_started": False,
        "carla_runtime_accepted": False,
        "stage": "checker_process",
    }
    try:
        check_checker_process()
        report["checker_gpu_libraries_mapped"] = False
        report["stage"] = "archive"
        with ReadOnlyTree(evidence_dir) as archive:
            capture_bytes = archive.read("fault-run/fault-tls.json", MAX_JSON)
            capture = json.loads(capture_bytes)
            require(capture["x6_mapping"]["path"] == LIBRARIES["ld-linux-aarch64.so.1"]["path"],
                    "captured resolver mapping path differs from pinned loader path")
            loaded = capture["loaded_files"]
            report["capture_sha256"] = hashlib.sha256(capture_bytes).hexdigest()
            report["archive_libraries"] = []
            for name, expected in LIBRARIES.items():
                matches = [item for item in loaded if item["path"] == expected["path"]]
                require(len(matches) == 1, f"missing/duplicate captured path: {name}")
                require(all(matches[0][key] == expected[key] for key in ("sha256", "bytes")),
                        f"capture differs from pinned historical identity: {name}")
                report["archive_libraries"].append(
                    inspect_library(archive.read(name, MAX_LIBRARY), expected))
        report["archive_identity_status"] = "VERIFIED"
        report["stage"] = "runtime_rootfs"
        require(runtime_rootfs is not None,
                "historical rootfs was not supplied; no container discovery or launch is allowed")
        report["runtime_rootfs_identity_status"] = "NOT_VERIFIED"
        report["runtime_rootfs"] = str(runtime_rootfs)
        with ReadOnlyTree(runtime_rootfs, owned=True) as runtime:
            report["runtime_libraries"] = [
                inspect_library(runtime.read(expected["path"].lstrip("/"), MAX_LIBRARY),
                                expected)
                for expected in LIBRARIES.values()
            ]
        report.update(
            status="STATIC_IDENTITIES_MATCH", runtime_rootfs_identity_status="VERIFIED",
            stage="complete",
            limitation="Two matching files do not bind the rootfs to the historical image "
                       "or authorize any CPU/container execution",
        )
    except (OSError, ValueError, KeyError, TypeError, IndexError, struct.error) as error:
        report["error"] = str(error)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path,
                        default=ROOT / "artifacts/rea-bridge-20261107")
    parser.add_argument("--runtime-rootfs", type=Path,
                        help="existing user-owned rootfs; never extracted or executed here")
    args = parser.parse_args(argv)
    report = analyze(args.evidence_dir, args.runtime_rootfs)
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "STATIC_IDENTITIES_MATCH" else 2


if __name__ == "__main__":
    raise SystemExit(main())
