#!/usr/bin/env python3
"""Validate a constrained, analysis-only Craft Anything task manifest.

The validator uses only the Python standard library. Without ``--root`` it
checks the declaration, path policy, and SHA-256 syntax; with ``--root`` it
also verifies every selected input file and declared output path locally. It
never executes commands and the manifest format requires an empty command and
environment list.

CLI exit codes: 0 = valid declaration or verified evidence, 1 = rejected,
2 = invalid CLI input.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
from typing import Any


SCHEMA_VERSION = 1
KIND = "craft_restricted_task"
MAX_READ_PATHS = 32
MAX_WRITE_PATHS = 16
MAX_EVIDENCE_FILES = 32
MAX_EVIDENCE_FILE_BYTES = 4 * 1024 * 1024
MAX_EVIDENCE_TOTAL_BYTES = 16 * 1024 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
TASK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
FORBIDDEN_SECRET_RE = re.compile(
    r"(?:^|/)(?:\.env(?:\..*)?|.*\.(?:pem|key|p12|pfx)|"
    r"id_(?:rsa|ecdsa|ed25519)|private|secrets?)(?:/|$)",
    re.IGNORECASE,
)
FORBIDDEN_TREE_RE = re.compile(
    r"(?:^|/)(?:artifacts?|third_party/unreal-engine|\.git)(?:/|$)",
    re.IGNORECASE,
)
FORBIDDEN_SYSTEM_RE = re.compile(
    r"(?:^|/)(?:system|etc|usr|var|driver|drivers|modprobe|nvidia|"
    r"ld\.so|ld-linux|sysctl)(?:/|$)",
    re.IGNORECASE,
)
FORBIDDEN_BROAD_RE = re.compile(
    r"^(?:\.{1,2}|/\s*|\*+|all|everything|repository|repo|workspace|"
    r"whole[-_ ]repo)$",
    re.IGNORECASE,
)
KNOWN_DIRECTORY_NAME_RE = re.compile(
    r"^(?:artifacts?|carla|config|docs|repo|scripts|src|"
    r"third_party|tls_probe|unreal-engine|workspace)$",
    re.IGNORECASE,
)

CONTROL_VALUES = {
    "analysis_only": True,
    "execute_craft_anything": False,
    "execute_carla": False,
    "execute_unreal": False,
    "execute_vulkan": False,
    "use_gpu": False,
    "global_ld_preload": False,
    "change_driver": False,
    "install_dependencies": False,
    "network_access": False,
    "modify_system_loader": False,
    "modify_third_party": False,
}


class ManifestError(ValueError):
    """Raised when a manifest violates the restricted-task policy."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _path_error(path: Any, *, field: str, write: bool = False) -> str | None:
    if not _is_text(path):
        return f"{field} must contain nonempty relative file paths"
    raw = str(path)
    candidate = Path(raw)
    if candidate.is_absolute() or "\\" in raw:
        return f"{field} must use repository-relative POSIX paths: {path!r}"
    if raw in {".", "..", "/", ""} or any(part in {".", ".."} for part in candidate.parts):
        return f"{field} contains a broad or parent-traversing path: {path!r}"
    if raw.endswith("/") or any(character in raw for character in "*?[]"):
        return f"{field} must name one regular file without a glob: {path!r}"
    if FORBIDDEN_BROAD_RE.fullmatch(raw.strip("/")):
        return f"{field} is broad or unrestricted: {path!r}"
    if KNOWN_DIRECTORY_NAME_RE.fullmatch(candidate.name):
        return f"{field} must name one regular file, not a directory: {path!r}"
    if FORBIDDEN_SECRET_RE.search(raw):
        return f"{field} contains a private or secret path: {path!r}"
    if FORBIDDEN_TREE_RE.search(raw):
        return f"{field} contains an excluded tree: {path!r}"
    if write:
        if not raw.startswith("docs/"):
            return f"{field} must stay in the docs report scope: {path!r}"
        if FORBIDDEN_SYSTEM_RE.search(raw):
            return f"{field} contains a system or driver path: {path!r}"
    return None


def _validate_path_list(
    paths: Any,
    *,
    field: str,
    minimum: int,
    maximum: int,
    write: bool = False,
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    valid: list[str] = []
    if not isinstance(paths, list):
        return [], [f"{field} must be a JSON list of individual file paths"]
    if len(paths) < minimum:
        errors.append(f"{field} must contain at least {minimum} path")
    if len(paths) > maximum:
        errors.append(f"{field} may contain at most {maximum} paths")
    for index, path in enumerate(paths):
        path_error = _path_error(path, field=f"{field}[{index}]", write=write)
        if path_error:
            errors.append(path_error)
        elif isinstance(path, str):
            valid.append(path)
    if len(valid) != len(set(valid)):
        errors.append(f"{field} contains duplicate paths")
    return valid, errors


def _validate_shape(manifest: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(manifest, dict):
        return ["manifest must be a JSON object"]

    required = {
        "schema_version",
        "kind",
        "task_id",
        "request",
        "scope",
        "controls",
        "commands",
        "environment",
        "evidence",
    }
    missing = sorted(required - set(manifest))
    if missing:
        errors.append(f"missing required fields: {', '.join(missing)}")
    unknown = sorted(set(manifest) - required)
    if unknown:
        errors.append(f"unknown top-level fields: {', '.join(unknown)}")

    if type(manifest.get("schema_version")) is not int or manifest.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be integer {SCHEMA_VERSION}")
    if manifest.get("kind") != KIND:
        errors.append(f"kind must be {KIND!r}")
    if not isinstance(manifest.get("task_id"), str) or not TASK_ID_RE.fullmatch(
        manifest.get("task_id", "")
    ):
        errors.append("task_id must match the constrained lowercase identifier pattern")

    request = manifest.get("request")
    if not isinstance(request, dict):
        errors.append("request must be an object")
    else:
        if not _is_text(request.get("objective")):
            errors.append("request.objective must be nonempty")
        if set(request) - {"objective", "outputs"}:
            errors.append("request contains unknown fields")
        outputs = request.get("outputs", [])
        if not isinstance(outputs, list) or not all(_is_text(value) for value in outputs):
            errors.append("request.outputs must be a list of nonempty strings")

    scope = manifest.get("scope")
    read_paths: list[str] = []
    write_paths: list[str] = []
    if not isinstance(scope, dict):
        errors.append("scope must be an object")
    else:
        if set(scope) - {"mode", "read_paths", "write_paths", "rewrite"}:
            errors.append("scope contains unknown fields")
        if scope.get("mode") != "narrow_analysis":
            errors.append("scope.mode must be 'narrow_analysis'")
        if scope.get("rewrite") is not False:
            errors.append("scope.rewrite must be false")
        read_paths, read_errors = _validate_path_list(
            scope.get("read_paths"),
            field="scope.read_paths",
            minimum=1,
            maximum=MAX_READ_PATHS,
        )
        write_paths, write_errors = _validate_path_list(
            scope.get("write_paths"),
            field="scope.write_paths",
            minimum=1,
            maximum=MAX_WRITE_PATHS,
            write=True,
        )
        errors.extend(read_errors)
        errors.extend(write_errors)

    controls = manifest.get("controls")
    if not isinstance(controls, dict):
        errors.append("controls must be an object")
    else:
        missing_controls = sorted(set(CONTROL_VALUES) - set(controls))
        if missing_controls:
            errors.append(f"missing controls: {', '.join(missing_controls)}")
        unknown_controls = sorted(set(controls) - set(CONTROL_VALUES))
        if unknown_controls:
            errors.append(f"unknown controls: {', '.join(unknown_controls)}")
        for name, expected in CONTROL_VALUES.items():
            if controls.get(name) is not expected:
                errors.append(f"controls.{name} must be {str(expected).lower()}")

    if manifest.get("commands") != []:
        errors.append("commands must be an empty list for declaration-only analysis")
    if manifest.get("environment") != {}:
        errors.append("environment must be an empty object for declaration-only analysis")

    evidence = manifest.get("evidence")
    evidence_paths: list[str] = []
    if not isinstance(evidence, list):
        errors.append("evidence must be a JSON list")
    else:
        if not evidence:
            errors.append("evidence must be a nonempty list")
        if len(evidence) > MAX_EVIDENCE_FILES:
            errors.append(f"evidence may contain at most {MAX_EVIDENCE_FILES} files")
        for index, record in enumerate(evidence):
            label = f"evidence[{index}]"
            if not isinstance(record, dict):
                errors.append(f"{label} must be an object")
                continue
            if set(record) != {"path", "sha256"}:
                errors.append(f"{label} must contain only path and sha256")
            path = record.get("path")
            path_error = _path_error(path, field=f"{label}.path")
            if path_error:
                errors.append(path_error)
            elif isinstance(path, str):
                evidence_paths.append(path)
            checksum = record.get("sha256")
            if not isinstance(checksum, str) or not SHA256_RE.fullmatch(checksum):
                errors.append(f"{label}.sha256 must be a lowercase 64-character SHA-256")
        if len(evidence_paths) != len(set(evidence_paths)):
            errors.append("evidence contains duplicate paths")

    if read_paths and evidence_paths and set(read_paths) != set(evidence_paths):
        missing_hashes = sorted(set(read_paths) - set(evidence_paths))
        extra_evidence = sorted(set(evidence_paths) - set(read_paths))
        if missing_hashes:
            errors.append(f"read_paths missing evidence hashes: {', '.join(missing_hashes)}")
        if extra_evidence:
            errors.append(
                f"evidence contains paths not declared in read_paths: {', '.join(extra_evidence)}"
            )
    return errors


def _reject_symlink_chain(path: Path, *, require_final: bool) -> str | None:
    """Reject symlinks in an existing path chain without resolving them."""

    absolute = path.absolute()
    current = Path(absolute.anchor)
    parts = absolute.parts[1:]
    for index, part in enumerate(parts):
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            if require_final or index < len(parts) - 1:
                return f"path does not exist: {path}"
            return None
        except OSError as error:
            return f"cannot inspect path {path}: {error}"
        if stat.S_ISLNK(info.st_mode):
            return f"symlink traversal is forbidden: {path}"
        if index < len(parts) - 1 and not stat.S_ISDIR(info.st_mode):
            return f"path ancestor is not a directory: {path}"
    return None


def _local_regular_file(
    root: Path,
    relative: str,
    label: str,
) -> tuple[Path | None, Any | None, str | None]:
    candidate = root.joinpath(*Path(relative).parts)
    try:
        candidate.relative_to(root)
    except ValueError:
        return None, None, f"{label} escapes validation root: {relative!r}"
    symlink_error = _reject_symlink_chain(candidate, require_final=True)
    if symlink_error:
        return None, None, f"{label}: {symlink_error}"
    try:
        info = candidate.lstat()
    except OSError as error:
        return None, None, f"{label} cannot be inspected: {error}"
    if not stat.S_ISREG(info.st_mode):
        return None, None, f"{label} is not a regular file: {relative!r}"
    return candidate, info, None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _verify_evidence(manifest: dict[str, Any], root: Path) -> list[str]:
    errors: list[str] = []
    root = Path(root).absolute()
    root_error = _reject_symlink_chain(root, require_final=True)
    if root_error:
        return [f"validation root: {root_error}"]
    try:
        root_info = root.lstat()
    except OSError as error:
        return [f"validation root cannot be inspected: {error}"]
    if not stat.S_ISDIR(root_info.st_mode):
        return [f"validation root is not a directory: {root}"]

    records: list[tuple[Path, str, str]] = []
    total_size = 0
    for index, record in enumerate(manifest["evidence"]):
        path, info, error = _local_regular_file(root, record["path"], f"evidence[{index}]")
        if error:
            errors.append(error)
            continue
        assert path is not None and info is not None
        if info.st_size > MAX_EVIDENCE_FILE_BYTES:
            errors.append(
                f"evidence[{index}] exceeds {MAX_EVIDENCE_FILE_BYTES} byte file limit: "
                f"{record['path']!r}"
            )
        total_size += info.st_size
        if total_size > MAX_EVIDENCE_TOTAL_BYTES:
            errors.append(f"evidence exceeds {MAX_EVIDENCE_TOTAL_BYTES} byte total limit")
        records.append((path, record["path"], record["sha256"]))
    if errors:
        return errors

    for path, relative, expected in records:
        try:
            actual = _sha256(path)
        except OSError as error:
            errors.append(f"evidence cannot be hashed {relative!r}: {error}")
            continue
        if actual != expected:
            errors.append(f"evidence SHA-256 mismatch: {relative!r}")
    return errors


def _verify_write_paths(manifest: dict[str, Any], root: Path) -> list[str]:
    errors: list[str] = []
    root = Path(root).absolute()
    for index, relative in enumerate(manifest["scope"]["write_paths"]):
        candidate = root.joinpath(*Path(relative).parts)
        try:
            candidate.relative_to(root)
        except ValueError:
            errors.append(f"scope.write_paths[{index}] escapes validation root: {relative!r}")
            continue
        symlink_error = _reject_symlink_chain(candidate, require_final=False)
        if symlink_error:
            errors.append(f"scope.write_paths[{index}]: {symlink_error}")
            continue
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        except OSError as error:
            errors.append(f"scope.write_paths[{index}] cannot be inspected: {error}")
            continue
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            errors.append(
                f"scope.write_paths[{index}] must be a regular file or a new file: {relative!r}"
            )
    return errors


def validate_manifest(manifest: Any, *, root: Path | None = None) -> dict[str, Any]:
    """Validate a decoded manifest and optionally verify local files."""

    errors = _validate_shape(manifest)
    if not errors and root is not None:
        errors.extend(_verify_evidence(manifest, Path(root)))
        errors.extend(_verify_write_paths(manifest, Path(root)))
    if errors:
        raise ManifestError(errors)
    return manifest


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_manifest(path: Path, *, root: Path | None = None) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
        manifest = json.loads(
            raw,
            object_pairs_hook=_unique_object,
            parse_constant=lambda value: (_ for _ in ()).throw(
                ValueError(f"invalid JSON constant: {value}")
            ),
        )
    except (OSError, UnicodeError, ValueError) as error:
        raise ManifestError([f"cannot read manifest {path}: {error}"]) from error
    validate_manifest(manifest, root=root)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--root",
        type=Path,
        help="verify selected evidence and output paths relative to this local root",
    )
    args = parser.parse_args(argv)
    try:
        load_manifest(args.manifest, root=args.root)
    except ManifestError as error:
        print("REJECTED")
        for detail in error.errors:
            print(f"- {detail}")
        return 1
    if args.root is None:
        print("DECLARATION_VALID: hashes were checked for syntax; file bytes were not verified")
    else:
        print("VERIFIED: selected evidence hashes and local path bounds were checked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
