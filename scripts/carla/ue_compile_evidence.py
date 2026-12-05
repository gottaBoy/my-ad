"""Selected UE compile replay evidence. No CLI, import-time I/O, or UE imports."""

from __future__ import annotations

from contextlib import ExitStack
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import selectors
import shlex
import signal
import stat
import subprocess
import time


GIB = 1024**3
DERIVED_BYTES = 16 * GIB
TEXT_BYTES = 4 * 1024**2
MAX_RESPONSES = 20_000
MAX_ARGUMENTS = 20_000
MAX_PROCESSES = 36
MAX_LINE = 1024**2
MAX_EXIT_BYTES = 256
ROOT_KEYS = {"ue", "carla", "cmake_cache"}
TARGET_DIRS = {
    "ue": "Engine/Intermediate/Build/LinuxArm64/",
    "carla": "Unreal/CarlaUnreal/Intermediate/Build/LinuxArm64/",
}
SDK = ("Engine/Extras/ThirdPartyNotUE/SDKs/HostLinux/Linux_x64/"
       "v23_clang-18.1.0-rockylinux8/aarch64-unknown-linux-gnueabi")
LIBCXX = "Engine/Source/ThirdParty/Unix/LibCxx/include"
VULKAN = "Engine/Source/ThirdParty/Vulkan/Include/"
BUILTIN_ROOT = Path("/usr/lib/llvm-18/lib/clang/18/include")
IMAGE_ID = "sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064"
SYSROOT_DEPENDENCY_PREFIX = (
    "../Extras/ThirdPartyNotUE/SDKs/HostLinux/Linux_x64/v23_clang-18.1.0-rockylinux8/"
)
SAFE_FLAGS = frozenset((
    "-c", "-pipe", "-Wall", "-Werror", "-fdiagnostics-absolute-paths",
    "-fdiagnostics-color", "-fno-color-diagnostics", "-ffp-contract=off",
    "-fno-delete-null-pointer-checks", "-fno-exceptions", "-fexceptions",
    "-g", "-g0", "-gdwarf-4", "-gdwarf-5", "-ggnu-pubnames",
    "-fvisibility-ms-compat", "-fvisibility-inlines-hidden", "-fvisibility=hidden",
    "--driver-mode=g++", "-gz=zlib", "-nostdinc++", "-fbinutils-version=2.36",
    "-funwind-tables", "-fsigned-char", "-fno-math-errno", "-frtti", "-fno-rtti",
    "-ffunction-sections", "-fdata-sections", "-fno-PIE", "-fPIC", "-fpic",
    "-fpch-validate-input-files-content", "-fpch-instantiate-templates",
    "-stdlib=libc++",
))
WARNING = re.compile(r"-W(?:no-)?(?:error=)?[A-Za-z0-9][A-Za-z0-9-]*\Z")
MACRO = re.compile(r"([A-Za-z_][A-Za-z_0-9]*)(?:=(.*))?\Z")
IDENTITY_KEYS = {"bytes", "sha256"}
TOP_KEYS = {
    "schema_version", "profile", "status", "tus", "actions", "macro_scan", "files",
    "execution_roots", "execution_output", "environment", "limits",
    "source_to_binary", "full_action_binding", "thread_start_linkage",
    "pch_actions", "image_builtins", "ubt_pch_provenance", "selected_replay_pch_provenance",
}
ACTION_KEYS = {
    "id", "response", "source", "members", "tool", "cwd", "pch", "configuration",
    "runs", "macros", "include_order", "dependencies", "vulkan_context",
    "original_argv", "effective_include_order", "effective_dependencies",
}
PCH_ACTION_KEYS = ACTION_KEYS | {"original_pch", "original_dependency", "derived_pch"}
RUN_KEYS = {"kind", "argv", "response", "stdout", "stderr", "product",
            "dependency", "exit_record", "exit", "tool_before", "tool_after"}
FILE_KEYS = {"id", "scope", "root", "path", "role", "retained", "bytes", "sha256"}
FILE_ROLES = {
    "fixed-input", "response", "shared-response", "definitions", "pch", "source",
    "unity", "unity-member", "compiler", "dependency", "include", "pch-wrapper",
    "stdout", "stderr", "product", "exit_record",
}
SCAN_KEYS = {"response", "kind", "source", "shared", "forced", "pch", "macros",
             "configuration", "original_dependency", "dependencies"}
LIMITS = {
    "derived_bytes": DERIVED_BYTES, "processes": MAX_PROCESSES,
    "responses": MAX_RESPONSES, "response_bytes": TEXT_BYTES,
    "response_arguments": MAX_ARGUMENTS, "replays": 6,
    "pch_producers": 6,
    "file_bytes": 8 * GIB, "log_bytes_each": 128 * 1024**2,
}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _keys(value, keys, label):
    _require(type(value) is dict and set(value) == keys, label + " fields differ")


def _same(one, two):
    if type(one) is not type(two):
        return False
    if type(one) is dict:
        return set(one) == set(two) and all(_same(one[key], two[key]) for key in one)
    if type(one) is list:
        return len(one) == len(two) and all(_same(a, b) for a, b in zip(one, two))
    return one == two


def _profile():
    # Explicit adjacent loading works with python -I -B -S; catalog I/O is explicit.
    path = Path(__file__).with_name("ue_compile_profile.py")
    spec = importlib.util.spec_from_file_location("_carla_selected_profile", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _identity(value):
    _keys(value, IDENTITY_KEYS, "identity")
    _require(type(value["bytes"]) is int and 0 <= value["bytes"] <= 8 * GIB
             and type(value["sha256"]) is str
             and re.fullmatch("[a-f0-9]{64}", value["sha256"]), "invalid identity")
    return value


def _relative(value):
    _require(type(value) is str and value and "\0" not in value
             and "\\" not in value, "invalid relative path")
    path = PurePosixPath(value)
    _require(not path.is_absolute() and path.as_posix() == value
             and all(part not in ("", ".", "..") for part in value.split("/")),
             "path traversal or noncanonical path")
    return value


def _json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            _require(key not in result, "duplicate JSON key")
            result[key] = value
        return result
    try:
        return json.loads(data, object_pairs_hook=pairs,
                          parse_constant=lambda value: _require(False, "nonfinite JSON"))
    except (UnicodeError, RecursionError) as error:
        raise ValueError("invalid evidence JSON") from error


def _tokens(data):
    _require(len(data) <= TEXT_BYTES, "response text bound")
    try:
        text = data.decode("utf-8")
        _require(not any(ord(char) < 32 and char not in "\t\n\r" for char in text)
                 and not any(char in text for char in ("$", "`", "\0")),
                 "response expansion/control syntax is unsupported")
        # Restrict escapes to the GNU/POSIX intersection. In particular shlex
        # and LLVM disagree on some backslashes inside quotes.
        quote, position = None, 0
        while position < len(text):
            character = text[position]
            if character == "\\":
                _require(position + 1 < len(text), "unterminated response escape")
                following = text[position + 1]
                _require(quote != "'" and following in (
                    ('\\', '"') if quote == '"' else ('\\', '"', "'", " ", "\t")),
                    "unsupported GNU response escape")
                position += 2
                continue
            if quote:
                if character == quote:
                    quote = None
            elif character in ('"', "'"):
                quote = character
            position += 1
        result = shlex.split(text, comments=False, posix=True)
    except (UnicodeError, ValueError) as error:
        raise ValueError("invalid GNU response quoting: " + str(error)) from error
    _require(len(result) <= MAX_ARGUMENTS and all(result)
             and all(len(item) <= MAX_LINE and "\n" not in item and "\r" not in item
                     for item in result), "response argument bound/control character")
    return result


def _quote(tokens):
    # LLVM's GNU response reader understands double quotes and backslash escapes.
    return ("\n".join('"' + arg.replace("\\", "\\\\").replace('"', '\\"') + '"'
                      for arg in tokens) + "\n").encode()


class Context:
    def __init__(self, roots, output, before, after, api, catalog, *, deadline=None,
                 initial_free=None, execution_roots=None, execution_output=None,
                 image_builtins=None, collecting=False):
        _require(type(roots) is dict and set(roots) == ROOT_KEYS, "fixed roots differ")
        self.roots = {key: Path(path) for key, path in roots.items()}
        self.output, self.api = Path(output), api
        for path in (*self.roots.values(), self.output):
            _require(path.is_absolute() and ".." not in path.parts, "unsafe root")
            with api.directory_fd(path):
                pass
        values = tuple(self.roots.values())
        _require(all(not one.is_relative_to(two) and not two.is_relative_to(one)
                     for index, one in enumerate(values) for two in values[index + 1:]),
                 "overlapping roots")
        _require(all(not self.output.is_relative_to(path)
                     and not path.is_relative_to(self.output) for path in values),
                 "output overlaps inputs")
        self.execution_roots = {key: str(path) for key, path in
                                (execution_roots or api.ROOTS).items()}
        _require(set(self.execution_roots) == ROOT_KEYS, "execution roots differ")
        self.execution_output = str(execution_output or output)
        self.deadline = deadline
        self.initial_free = initial_free
        self.catalog = catalog
        self.profile = _profile()
        self.expected = self.profile.EXPECTED_MACROS
        self.pins = {**self.profile.effective_identities(catalog),
                     **self.profile.vulkan_identities(catalog)}
        _require(len(self.profile.SELECTED_TUS) == 6 and len(self.pins) == 28,
                 "fixed profile identities differ")
        self.before, self.after = self.inventory(before), self.inventory(after)
        self.files, self.file_cache = [], {}
        self.hash_bytes, self.derived = 0, 0
        self.processes = 0
        self.parsed = {}
        self.macro_scanned = set()
        self.image = self.image_seal(image_builtins, collecting)

    def image_seal(self, value, collecting):
        if value is None:
            return None
        _keys(value, {"image_id", "root", "manifest", "files", "files_root"}, "image builtin seal")
        _require(value["image_id"] == IMAGE_ID and value["root"] == str(BUILTIN_ROOT),
                 "image builtin identity/root differs")
        _identity(value["manifest"])
        _require(value["manifest"]["bytes"] <= self.api.MAX_JSON
                 and type(value["files"]) is dict and 0 < len(value["files"]) <= 16384,
                 "image builtin manifest bound")
        _require(isinstance(value["files_root"], (str, Path)), "invalid builtin files_root")
        local = Path(value["files_root"])
        is_task = self.roots == {key: Path(path) for key, path in self.api.ROOTS.items()}
        expected = BUILTIN_ROOT if collecting or is_task else (
            self.output.parent / "input/image-builtins")
        _require(local == expected and local.is_absolute(), "image builtin local root differs")
        total = 0
        for name, identity in value["files"].items():
            _require(type(name) is str and PurePosixPath(name).is_relative_to(BUILTIN_ROOT)
                     and name != str(BUILTIN_ROOT), "external builtin manifest path")
            relative = _relative(PurePosixPath(name).relative_to(BUILTIN_ROOT).as_posix())
            _require(str(BUILTIN_ROOT / relative) == name, "noncanonical builtin path")
            _identity(identity)
            _require(identity["bytes"] <= 8 * 1024**2, "image builtin file bound")
            total += identity["bytes"]
        _require(total <= 128 * 1024**2, "image builtin cumulative bound")
        with self.api.directory_fd(local):
            pass
        return {**value, "files_root": local}

    def portable_image(self):
        return None if self.image is None else {
            key: self.image[key] for key in ("image_id", "root", "manifest", "files")}

    def inventory(self, value):
        _require(type(value) is dict and len(value) <= self.api.MAX_ENTRIES,
                 "inventory shape/count")
        for key, identity in value.items():
            _require(type(key) is tuple and len(key) == 2 and key[0] in ROOT_KEYS,
                     "inventory key")
            _relative(key[1])
            _identity(identity)
        return value

    def tick(self):
        if self.deadline is not None:
            _require(time.monotonic() < self.deadline, "SELECTED_TIMEOUT")

    def disk(self):
        self.tick()
        if self.initial_free is not None:
            self.api.check_disk_budget(self.output, self.initial_free)

    def address(self, value, *, sysroot=False, dependency=False):
        _require(type(value) is str and value and "\\" not in value
                 and "\0" not in value, "invalid command path")
        if sysroot and value == "../" + SDK.removeprefix("Engine/"):
            return "ue", SDK
        if dependency and value.startswith(SYSROOT_DEPENDENCY_PREFIX):
            return "ue", "Engine/" + _relative(
                value[3:])
        path = PurePosixPath(value)
        if not path.is_absolute():
            return "ue", "Engine/Source/" + _relative(value)
        _require(str(path) == value and ".." not in path.parts
                 and "//" not in value, "command path traversal")
        if path.is_relative_to(BUILTIN_ROOT) and path != PurePosixPath(BUILTIN_ROOT):
            _require(self.image is not None and value in self.image["files"],
                     "unsealed image builtin dependency")
            return "image", _relative(path.relative_to(BUILTIN_ROOT).as_posix())
        matches = [(key, path.relative_to(root).as_posix())
                   for key, root in self.execution_roots.items()
                   if path.is_relative_to(root) and path != PurePosixPath(root)]
        _require(len(matches) == 1, "external command/header/source path")
        root, relative = matches[0]
        return root, _relative(relative)

    def command_path(self, key):
        return str(PurePosixPath(self.execution_roots[key[0]]) / key[1])

    def local(self, key):
        if key[0] == "image":
            _require(self.image is not None, "missing image builtin seal")
            return self.image["files_root"] / key[1]
        if key[0] == "selected":
            return self.output / key[1]
        return self.roots[key[0]] / key[1]

    def directory(self, value, *, sysroot=False):
        key = self.address(value, sysroot=sysroot)
        _require(key[0] in ROOT_KEYS, "external explicit include directory")
        with self.api.directory_fd(self.local(key)):
            pass
        return key

    def hash(self, path, limit=None, *, owned=True):
        self.tick()
        value = self.api.file_identity(path, limit or self.api.MAX_FILE,
                                       owned=owned, deadline=self.deadline)
        self.hash_bytes += value["bytes"]
        _require(self.hash_bytes <= self.api.MAX_HASH_BYTES, "selected hash byte bound")
        return value

    def input(self, key, role, *, inventoried=False, text=False):
        _require(key[0] in ROOT_KEYS or key[0] in ("image", "selected"), "input root")
        _relative(key[1])
        if key[0] == "selected":
            for record in self.files:
                if record["scope"] == "output" and record["path"] == key[1]:
                    _require(self.hash(self.output / key[1]) ==
                             {name: record[name] for name in IDENTITY_KEYS},
                             "derived PCH identity changed")
                    return record["id"]
            raise ValueError("unsealed derived PCH dependency")
        if inventoried:
            _require(key in self.after, "input absent from after inventory")
        current = self.hash(self.local(key), TEXT_BYTES if text else None,
                            owned=not (key[0] == "image" and
                                       self.image["files_root"] == BUILTIN_ROOT))
        if key[0] == "image":
            _require(current == self.image["files"][str(BUILTIN_ROOT / key[1])],
                     "image builtin dependency identity changed")
        if key in self.after:
            _require(current == self.after[key], "after input identity changed")
        if key in self.pins:
            _require(current == self.pins[key], "fixed input identity differs")
        if key in self.file_cache:
            index = self.file_cache[key]
            _require(current == {name: self.files[index][name] for name in IDENTITY_KEYS},
                     "input changed between evidence operations")
            _require(not text or self.files[index]["retained"] ==
                     f"selected/input-{index:06d}.txt", "unretained actual text input")
            return index
        _require(len(self.files) < self.api.MAX_ENTRIES, "selected input count bound")
        index = len(self.files)
        retained = None
        if text:
            retained = f"selected/input-{index:06d}.txt"
            data = self.api.read_bytes(self.local(key), TEXT_BYTES)
            _require({"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                     == current, "input changed during retained read")
            self.write(retained, data)
        self.files.append({"id": index, "scope": "image" if key[0] == "image" else "snapshot",
                           "root": key[0],
                           "path": key[1], "role": role, "retained": retained, **current})
        self.file_cache[key] = index
        return index

    def write(self, relative, data):
        self.disk()
        _require(not relative.endswith(".rsp") or len(data) <= TEXT_BYTES,
                 "derived response byte bound")
        _require(self.derived + len(data) <= DERIVED_BYTES, "SELECTED_DERIVED_LIMIT")
        self.api.write_new(self.output / _relative(relative), data)
        self.derived += len(data)

    def output_file(self, relative, role, limit=None):
        _relative(relative)
        identity = self.hash(self.output / relative, limit)
        _require(identity["bytes"] <= self.api.MAX_FILE, "selected file bound")
        index = len(self.files)
        self.files.append({"id": index, "scope": "output", "root": None,
                           "path": relative, "role": role, "retained": None, **identity})
        return index

    def read_input(self, key, role="response"):
        self.input(key, role, inventoried=True, text=True)
        return self.api.read_bytes(self.local(key), TEXT_BYTES)


def _target(key):
    return key[0] in TARGET_DIRS and key[1].startswith(TARGET_DIRS[key[0]])


def _output_path(context, value, suffix):
    key = context.address(value)
    _require(_target(key) and key[1].endswith(suffix), "non-target original output")
    return key


def _expand(context, key):
    tokens = _tokens(context.read_input(key))
    result, shared = [], []
    for token in tokens:
        if not token.startswith("@"):
            result.append(token)
            continue
        reference = context.address(token[1:])
        _require(not shared and _target(reference)
                 and reference[1].endswith(".Shared.rsp"), "unknown/duplicate response nesting")
        nested = _tokens(context.read_input(reference, "shared-response"))
        _require(not any(item.startswith("@") for item in nested),
                 "nested response escape/recursive response")
        shared.append(reference)
        result.extend(nested)
    _require(len(result) <= MAX_ARGUMENTS, "expanded response argument bound")
    return result, shared


def _parse(context, key):
    if key in context.parsed:
        return context.parsed[key]
    tokens, shared = _expand(context, key)
    kept, source, original_output, dependency = [], None, None, None
    forced, pch, includes, definitions = [], [], [], {}
    standards, targets, languages, sysroots = [], [], [], []
    has_compile, has_md = False, False
    abi_defines = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if token == "-c":
            has_compile = True
            continue
        if token == "-MD":
            _require(not has_md, "duplicate dependency action")
            has_md = True
            continue
        if token in ("-o", "-MF") or token.startswith("-MF"):
            option = "-MF" if token.startswith("-MF") else token
            if token == option:
                _require(index < len(tokens), "missing output argument")
                value = tokens[index]
                index += 1
            else:
                value = token[len(option):]
            if option == "-o":
                _require(original_output is None, "duplicate object output")
                original_output = _output_path(context, value, (".o", ".gch", ".pch"))
            else:
                _require(dependency is None, "duplicate dependency output")
                dependency = _output_path(context, value, ".d")
            continue
        option = next((name for name in ("-include-pch", "-include", "-isystem",
                                          "-iquote", "-idirafter", "-I", "-D", "-U")
                       if token == name or token.startswith(name) and
                       name in ("-I", "-D", "-U", "-isystem", "-iquote", "-idirafter")), None)
        if option is not None:
            if token == option:
                _require(index < len(tokens), "missing compiler argument")
                value = tokens[index]
                index += 1
                pair = [token, value]
            else:
                value, pair = token[len(option):], [token]
            _require(value, "empty compiler argument")
            if option in ("-D", "-U"):
                match = MACRO.fullmatch(value)
                _require(match is not None and (option != "-U" or match[2] is None),
                         "unsupported macro syntax")
                if match[1] in context.expected:
                    _require(option == "-D" and match[2] == "1",
                             "conflicting target macro command definition")
                    _require(match[1] not in definitions, "duplicate target macro")
                    definitions[match[1]] = match[2]
                if match[1].startswith(("_LIBCPP", "_GLIBCXX")):
                    abi_defines.append({"option": option, "value": value})
            elif option in ("-include", "-include-pch"):
                address = context.address(value)
                _require(_target(address), "forced input outside target outputs")
                context.input(address, "pch" if option == "-include-pch" else "definitions",
                              inventoried=True, text=option == "-include")
                (pch if option == "-include-pch" else forced).append(address)
            else:
                includes.append(context.directory(value))
            kept.extend(pair)
            continue
        if token in ("-target", "-x"):
            _require(index < len(tokens), "missing target/language")
            value = tokens[index]
            index += 1
            (targets if token == "-target" else languages).append(value)
            kept.extend([token, value])
            continue
        if token.startswith("--sysroot="):
            value = token.split("=", 1)[1]
            sysroots.append(context.directory(value, sysroot=True))
            kept.append(token)
            continue
        if token.startswith("-std="):
            standards.append(token[5:])
            kept.append(token)
            continue
        if token in SAFE_FLAGS or WARNING.fullmatch(token) or re.fullmatch("-O[0123sgz]", token):
            kept.append(token)
            continue
        if token.startswith("-") or token.startswith("@"):
            raise ValueError("unsupported compiler option/action: " + token)
        _require(source is None, "duplicate source/unknown response operand")
        source = context.address(token)
        _require(source[0] in ROOT_KEYS and source[1].endswith((".cpp", ".c", ".h")),
                 "unknown/external source form")
        context.input(source, "source", inventoried=source not in context.profile.SELECTED_TUS,
                      text=_target(source))
        kept.append(token)
    _require(has_compile and has_md and source and original_output and dependency,
             "NO_ACTION: incomplete compile/dependency response")
    _require(standards == ["c++20"] and targets and set(targets) == {
        "aarch64-unknown-linux-gnueabi"} and len(languages) == 1
        and languages[0] in ("c++", "c++-header"), "unsupported standard/target/language")
    _require(sysroots and set(sysroots) == {("ue", SDK)}, "unsupported sysroot")
    _require("-nostdinc++" in kept and ("ue", LIBCXX) in includes
             and ("ue", LIBCXX + "/c++/v1") in includes, "missing snapshot libc++ inputs")
    _require(len(pch) <= 1 and len(set(forced)) == len(forced), "duplicate PCH/forced header")
    kind = "pch" if languages[0] == "c++-header" else "compile"
    _require((original_output[1].endswith((".gch", ".pch"))) == (kind == "pch"),
             "source/output action mismatch")
    _require(source[1].endswith(".h" if kind == "pch" else (".cpp", ".c")),
             "source/language action mismatch")
    configuration = {
        "standard": "c++20", "target": "aarch64-unknown-linux-gnueabi",
        "exceptions_flag": _last_flag(kept, ("-fexceptions", "-fno-exceptions")),
        "rtti_flag": _last_flag(kept, ("-frtti", "-fno-rtti")),
        "libcxx_includes": [context.command_path(item) for item in includes
                           if item[0] == "ue" and item[1].startswith(LIBCXX)],
        "abi_defines": abi_defines,
    }
    _require(configuration["exceptions_flag"] and configuration["rtti_flag"],
             "implicit exceptions/RTTI configuration unsupported")
    value = {"key": key, "tokens": tokens, "kept": kept, "source": source,
             "output": original_output, "dependency": dependency, "shared": shared,
             "forced": forced, "pch": pch, "definitions": definitions,
             "kind": kind, "configuration": configuration}
    context.parsed[key] = value
    return value


def _last_flag(tokens, options):
    return next((token for token in reversed(tokens) if token in options), None)


def _definitions(context, keys, values):
    visited = set()
    pending = list(reversed(keys))
    while pending:
        key = pending.pop()
        if key in visited:
            continue
        visited.add(key)
        _require(len(visited) <= 256 and _target(key)
                 and re.fullmatch(r"(?:Shared)?Definitions\.[^/]+\.h",
                                  PurePosixPath(key[1]).name),
                 "unsupported forced Definitions structure")
        text = context.read_input(key, "definitions").decode("utf-8")
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith("//") or line == "#pragma once":
                continue
            include = re.fullmatch(r'\s*#\s*include\s+"([^"]+)"\s*', line)
            if include:
                pending.append(context.address(include[1]))
                continue
            directive = re.fullmatch(r"\s*#\s*(define|undef)\s+(\w+)(?:\s+(.*))?", line)
            if directive:
                name = directive[2]
                if name in context.expected:
                    _require(directive[1] == "define" and directive[3] == "1",
                             "conflicting target macro in forced Definitions")
                    _require(name not in values or values[name] == "1",
                             "conflicting propagated target macro")
                    values[name] = "1"
                continue
            # Conditional definitions require actual preprocessing rather than guessing.
            raise ValueError("unsupported conditional/computed forced Definitions")
    _require(values == context.expected, "missing/disabled target macros in compile/PCH context")
    return sorted(visited)


def _wrapper_definitions(context, parsed):
    _require(parsed["kind"] == "pch" and not parsed["pch"],
             "PCH_PROVENANCE_INCOMPLETE: recursive PCH producer")
    key = parsed["source"]
    text = context.read_input(key, "pch-wrapper").decode("utf-8")
    headers = []
    lines = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        lines.append(line)
    _require(len(lines) >= 2, "PCH_PROVENANCE_INCOMPLETE: unknown wrapper structure")
    for line in lines[:2]:
        match = re.fullmatch(r'#include "([^"]+)"', line)
        _require(match is not None, "PCH_PROVENANCE_INCOMPLETE: unknown wrapper include order")
        headers.append(context.address(match[1]))
    _require(_target(headers[0]) and PurePosixPath(headers[0][1]).name.startswith(
        "SharedDefinitions.") and headers[1][0] == "ue"
        and headers[1][1].startswith("Engine/Source/")
        and headers[1][1].endswith("SharedPCH.h"), "PCH_PROVENANCE_INCOMPLETE: unknown wrapper")
    tail = ["#ifdef __ISPC_ALIGN__",
            "#error ISPC-generated headers are not allowed in precompiled headers "
            "(this is a build-time optimization to reduce action dependencies)", "#endif"]
    _require(lines[2:] in ([], tail), "PCH_PROVENANCE_INCOMPLETE: unknown wrapper directives")
    return headers


def _condition(expression, expected):
    expression = expression.strip()
    match = re.fullmatch(r"(!?)defined\s*(?:\((\w+)\)|(\w+))", expression)
    if match and (match[2] or match[3]) in expected:
        return not bool(match[1])
    match = re.fullmatch(r"(!?)(\w+)(?:\s*(==|!=)\s*([01]))?", expression)
    if match and match[2] in expected:
        value = expected[match[2]]
        answer = value == match[4] if match[3] == "==" else (
            value != match[4] if match[3] == "!=" else value != "0")
        return not answer if match[1] else answer
    return None


def _directive_lines(context, record):
    """Apply bounded line splicing before comments; mask literal token contents."""
    pending, pending_bytes, physical_count, spliced = [], 0, 0, False
    block_comment, raw_end = False, None
    comment_prefix = ""
    for physical in _lines(context, record):
        physical_count += 1
        _require(physical_count <= context.api.MAX_ENTRIES,
                 "MACRO_SCAN_INCOMPLETE: physical line count bound")
        physical = physical.removesuffix("\r\n") + "\n" if physical.endswith(
            "\r\n") else physical
        if physical_count == 1:
            physical = physical.removeprefix("\ufeff")
        _require("\r" not in physical, "MACRO_SCAN_INCOMPLETE: bare CR")
        _require(not re.search(r"\\[ \t]+\n$", physical),
                 "MACRO_SCAN_INCOMPLETE: unsupported spaced continuation")
        splice = physical.endswith("\\\n")
        part = physical[:-2] if splice else physical
        pending_bytes += len(part.encode("utf-8"))
        _require(pending_bytes <= MAX_LINE, "MACRO_SCAN_INCOMPLETE: logical line bound")
        pending.append(part)
        if splice:
            spliced = True
            continue
        line = "".join(pending)
        pending, pending_bytes = [], 0
        logical_spliced, spliced = spliced, False
        result, position = [comment_prefix], 0
        while position < len(line):
            if position % 4096 == 0:
                context.tick()
            if block_comment:
                end = line.find("*/", position)
                if end < 0:
                    break
                block_comment, position = False, end + 2
                continue
            if raw_end is not None:
                _require(not logical_spliced,
                         "MACRO_SCAN_INCOMPLETE: unsupported spliced raw literal")
                # A raw literal remains a token on each line it spans.
                result.append("x")
                end = line.find(raw_end, position)
                if end < 0:
                    break
                position, raw_end = end + len(raw_end), None
                continue
            if line.startswith("/*", position):
                result.append(" ")
                block_comment, position = True, position + 2
                continue
            if line.startswith("//", position):
                break
            raw = next((prefix for prefix in ("u8R\"", "uR\"", "UR\"", "LR\"", "R\"")
                        if line.startswith(prefix, position)), None)
            if raw is not None:
                _require(not logical_spliced,
                         "MACRO_SCAN_INCOMPLETE: unsupported spliced raw literal")
                start = position + len(raw)
                end = line.find("(", start, start + 17)
                _require(end >= 0 and all(33 <= ord(char) <= 126 and char not in "()\\"
                                         for char in line[start:end]),
                         "MACRO_SCAN_INCOMPLETE: unsupported raw literal")
                result.append("x")
                raw_end, position = ")" + line[start:end] + '"', end + 1
                continue
            character = line[position]
            if character in ('"', "'"):
                prefix = position > 0 and line[position - 1] in "uUL" and (
                    position == 1 or not (line[position - 2].isalnum()
                                         or line[position - 2] == "_"))
                prefix = prefix or line[max(0, position - 2):position] == "u8" and (
                    position == 2 or not (line[position - 3].isalnum()
                                         or line[position - 3] == "_"))
                separator = character == "'" and not prefix and 0 < position < len(line) - 1 \
                    and line[position - 1].isalnum() and line[position + 1].isalnum()
                if separator:
                    result.append(character)
                    position += 1
                    continue
                quote, position = character, position + 1
                result.append("x")
                while position < len(line) and line[position] != quote:
                    _require(line[position] != "\n",
                             "MACRO_SCAN_INCOMPLETE: unterminated literal")
                    position += 2 if line[position] == "\\" else 1
                _require(position < len(line), "MACRO_SCAN_INCOMPLETE: unterminated literal")
                position += 1
                continue
            result.append(character)
            position += 1
        normalized = "".join(result)
        _require(len(normalized.encode("utf-8")) <= MAX_LINE,
                 "MACRO_SCAN_INCOMPLETE: logical line bound")
        # A block comment's internal newlines do not end a preprocessing directive.
        comment_prefix = normalized if block_comment else ""
        if not block_comment:
            yield normalized
    _require(not pending and not block_comment and raw_end is None,
             "MACRO_SCAN_INCOMPLETE: unterminated continuation/comment/raw literal")


def _scan_dependency_macros(context, key):
    if key in context.macro_scanned or key[1].endswith((".gch", ".pch")):
        return
    context.macro_scanned.add(key)
    record = context.input(key, "dependency")
    stack = []
    for line in _directive_lines(context, record):
        directive = re.match(r"^\s*(?:#|%:)\s*"
                             r"(if|ifdef|ifndef|elif|elifdef|elifndef|else|endif|define|undef)"
                             r"\b(.*)", line)
        if directive is None:
            continue
        name, tail = directive[1], directive[2].strip()
        if name in ("elifdef", "elifndef"):
            tail = ("" if name == "elifdef" else "!") + f"defined({tail})"
            name = "elif"
        if name in ("if", "ifdef", "ifndef"):
            condition = _condition(tail, context.expected) if name == "if" else (
                (name == "ifdef") if tail in context.expected else None)
            _require(len(stack) < 256, "MACRO_SCAN_INCOMPLETE: conditional depth bound")
            stack.append([condition, condition])
        elif name in ("else", "elif"):
            _require(stack, "MACRO_SCAN_INCOMPLETE: unbalanced conditional")
            prior = stack[-1][1]
            condition = True if name == "else" else _condition(tail, context.expected)
            branch = False if prior is True else (None if prior is None else condition)
            stack[-1] = [branch, True if prior is True or branch is True else (
                None if prior is None or branch is None else False)]
        elif name == "endif":
            _require(stack, "MACRO_SCAN_INCOMPLETE: unbalanced endif")
            stack.pop()
        else:
            match = re.match(r"(\w+)(?:\s+(.*))?", tail)
            if match and match[1] in context.expected and not any(
                    state[0] is False for state in stack):
                _require(name == "define" and (match[2] or "").strip() == "1",
                         "conflicting/conditional target macro in actual dependency")
    _require(not stack, "MACRO_SCAN_INCOMPLETE: unterminated conditional")


def _members(context, parsed):
    source = parsed["source"]
    if source in context.profile.SELECTED_TUS:
        return [source]
    if not _target(source) or not re.fullmatch(r"Module\.[A-Za-z0-9_.]+\.cpp",
                                              PurePosixPath(source[1]).name):
        return []
    data = context.read_input(source, "unity").decode("utf-8")
    result = []
    for line in data.splitlines():
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        match = re.fullmatch(r'\s*#include\s+"([^"]+)"\s*', line)
        _require(match is not None, "unknown unity source structure")
        member = context.address(match[1])
        _require(member not in result and member[1].endswith(".cpp"),
                 "duplicate/unknown unity member")
        context.input(member, "unity-member", inventoried=member in context.profile.SELECTED_TUS)
        result.append(member)
    _require(result, "empty unity source")
    return result


def _scan(context):
    candidates = sorted(key for key in context.after
                        if _target(key) and key[1].endswith((".rsp", ".response"))
                        and not key[1].endswith(".Shared.rsp"))
    _require(candidates and len(candidates) <= MAX_RESPONSES, "NO_ACTION: response count")
    rows, selected, shared_inputs, producers, by_key = [], {}, set(), {}, {}
    for key in candidates:
        context.disk()
        # A target's linker response is data, never a replay candidate.
        if PurePosixPath(key[1]).name == "CarlaUnreal.rsp":
            continue
        _require(key[1].endswith((".o.rsp", ".gch.rsp", ".pch.rsp")),
                 "unknown target response structure")
        parsed = _parse(context, key)
        by_key[key] = parsed
        shared_inputs.update(parsed["shared"])
        if parsed["kind"] == "pch":
            _require(parsed["output"] not in producers,
                     "PCH_PROVENANCE_INCOMPLETE: ambiguous producer output")
            producers[parsed["output"]] = parsed
    _require(by_key, "NO_ACTION: no compile/PCH responses")
    selected_producers = {}
    for key, parsed in by_key.items():
        propagated, forced_keys = parsed["definitions"].copy(), list(parsed["forced"])
        if parsed["kind"] == "pch":
            wrapper = _wrapper_definitions(context, parsed)
            forced_keys.extend(wrapper[:1])
        elif parsed["pch"]:
            original = parsed["pch"][0]
            producer = producers.get(original)
            _require(producer is not None,
                     "PCH_PROVENANCE_INCOMPLETE: producer missing or output mismatch")
            wrapper = _wrapper_definitions(context, producer)
            producer_values = producer["definitions"].copy()
            _definitions(context, [*producer["forced"], wrapper[0]], producer_values)
            propagated.update(producer_values)
        forced = _definitions(context, forced_keys, propagated)
        original_dependency = context.input(
            parsed["dependency"], "dependency", inventoried=True, text=True)
        dependencies = _dependencies(context, original_dependency,
                                     context.command_path(parsed["output"]))
        _require(parsed["source"] in dependencies and set(parsed["forced"]).issubset(dependencies),
                 "original response dependency inputs mismatch")
        if parsed["kind"] == "pch":
            _require(set(_wrapper_definitions(context, parsed)).issubset(dependencies),
                     "PCH_PROVENANCE_INCOMPLETE: producer input dependency mismatch")
        dependency_ids = [context.input(item, "dependency") for item in dependencies]
        for dependency_key in dependencies:
            _scan_dependency_macros(context, dependency_key)
        row = {
            "response": context.input(key, "response", inventoried=True, text=True),
            "kind": parsed["kind"], "source": context.input(parsed["source"], "source"),
            "shared": [context.input(item, "shared-response") for item in parsed["shared"]],
            "forced": [context.input(item, "definitions") for item in forced],
            "pch": [context.input(item, "pch") for item in parsed["pch"]],
            "macros": context.expected.copy(), "configuration": parsed["configuration"],
            "original_dependency": original_dependency, "dependencies": dependency_ids,
        }
        rows.append(row)
        if parsed["kind"] == "pch":
            continue
        members = _members(context, parsed)
        for member in members:
            if member in context.profile.SELECTED_TUS:
                _require(member not in selected, "duplicate selected TU response")
                selected[member] = (parsed, members)
                if parsed["pch"]:
                    original = parsed["pch"][0]
                    selected_producers[original] = producers[original]
    _require(set(selected) == set(context.profile.SELECTED_TUS), "missing selected TU response")
    _require({key for key in context.after if _target(key) and
              key[1].endswith(".Shared.rsp")} == shared_inputs,
             "unreferenced/unknown shared response")
    actions = []
    seen = set()
    for member in context.profile.SELECTED_TUS:
        parsed, members = selected[member]
        if parsed["key"] not in seen:
            seen.add(parsed["key"])
            actions.append((parsed, members))
    _require(1 <= len(actions) <= 6, "selected replay count")
    _require(len(selected_producers) <= 6, "PCH producer count bound")
    return rows, actions, [selected_producers[key] for key in sorted(selected_producers)]


def _product_names(index, kind, *, producer=False):
    stem = f"selected/{'producer' if producer else 'action'}-{index:02d}-{kind}"
    return {"response": stem + ".rsp", "stdout": stem + ".stdout",
            "stderr": stem + ".stderr", "product": stem + {
                "compile": ".gch" if producer else ".o",
                "macros": ".macros", "includes": ".ii"}[kind],
            "dependency": stem + ".d" if kind == "compile" else None,
            "exit_record": stem + "-exit.json"}


def _derived_tokens(parsed, output, names, kind, *, substitution=None):
    result = list(parsed["kept"])
    if substitution:
        position = result.index("-include-pch") + 1
        _require(result[position] == substitution["original_path"], "PCH substitution input differs")
        result[position] = substitution["derived_path"]
    if kind == "compile":
        result = ["-c", *result, "-MD", "-MF", str(PurePosixPath(output) / names["dependency"])]
    else:
        result = ["-E", "-dM" if kind == "macros" else "-H", *result]
    return [*result, "-o", str(PurePosixPath(output) / names["product"])]


def _selected_sizes(context):
    total = 0
    with context.api.directory_fd(context.output / "selected") as directory:
        with os.scandir(directory) as entries:
            count = 0
            for entry in entries:
                context.tick()
                count += 1
                _require(count <= context.api.MAX_ENTRIES, "selected output count")
                metadata = entry.stat(follow_symlinks=False)
                _require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1
                         and metadata.st_uid == os.geteuid(), "unsafe derived output")
                _require(metadata.st_size <= context.api.MAX_FILE, "SELECTED_FILE_LIMIT")
                if entry.name.endswith((".stdout", ".stderr", ".macros")):
                    _require(metadata.st_size <= context.api.MAX_LOG, "SELECTED_LOG_LIMIT")
                total += metadata.st_size
                _require(total <= DERIVED_BYTES, "SELECTED_DERIVED_LIMIT")
    context.derived = total
    return total


def _sealed_output_set(context, records):
    names = {"compile-evidence.json"}
    for record in records:
        if record["scope"] == "output":
            names.add(PurePosixPath(record["path"]).name)
        if record["retained"] is not None:
            names.add(PurePosixPath(record["retained"]).name)
    with context.api.directory_fd(context.output / "selected") as directory:
        actual = set()
        with os.scandir(directory) as iterator:
            for entry in iterator:
                context.tick()
                _require(len(actual) < context.api.MAX_ENTRIES, "selected directory count")
                actual.add(entry.name)
    _require(actual == names, "unsealed/unknown selected output")
    _selected_sizes(context)


def _kill_group(process):
    # Also kill descendants that outlive a successfully exited parent.
    pid = process.pid
    # killpg(1, ...) becomes kill(-1, ...); mocks can coerce to 1.
    _require(type(pid) is int and pid > 1, "refusing unsafe process group PID")
    _require(pid not in (os.getpid(), os.getpgrp(), os.getsid(0)),
             "refusing to signal the caller's process group or session")
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _bound_partial(context, *, reserve=None):
    """Keep bounded metadata intact before truncating owned bulk products."""
    reserve = context.api.MAX_JSON if reserve is None else reserve
    _require(type(reserve) is int and reserve >= 0, "invalid partial metadata reserve")
    with context.api.directory_fd(context.output / "selected") as directory:
        with os.scandir(directory) as iterator:
            entries, mandatory = [], {}
            for entry in iterator:
                _require(len(entries) < context.api.MAX_ENTRIES, "selected cleanup count")
                metadata = entry.stat(follow_symlinks=False)
                _require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1
                         and metadata.st_uid == os.geteuid(), "unsafe partial output")
                entries.append((entry.name, metadata.st_size))
                if entry.name.endswith("-exit.json"):
                    match = re.fullmatch(
                        r"(?:action|producer)-\d{2}-(compile|macros|includes)-exit\.json",
                        entry.name)
                    _require(match is not None, "SELECTED_METADATA_INVALID: exit filename")
                    data = context.api.read_bytes(context.output / "selected" / entry.name,
                                                  min(MAX_EXIT_BYTES, context.api.MAX_JSON))
                    value = _json(data)
                    _keys(value, {"kind", "exit"}, "partial raw exit")
                    _require(value["kind"] == match[1] and (
                        value["exit"] is None or type(value["exit"]) is int),
                        "SELECTED_METADATA_INVALID: raw exit")
                    mandatory[entry.name] = metadata.st_size
                elif entry.name == "compile-incomplete.json":
                    _require(metadata.st_size <= context.api.MAX_JSON,
                             "SELECTED_METADATA_LIMIT: incomplete record")
                    mandatory[entry.name] = metadata.st_size
        required = sum(mandatory.values()) + reserve
        remaining = max(0, DERIVED_BYTES - required)
        bulk = [(name, size) for name, size in entries if name not in mandatory]
        # After immutable failure records, keep diagnostics before larger products.
        for name, size in sorted(bulk, key=lambda item: (
                not item[0].endswith((".stdout", ".stderr")), item[0])):
            fd = os.open(name, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            try:
                metadata = os.fstat(fd)
                _require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1
                         and metadata.st_uid == os.geteuid() and metadata.st_size == size,
                         "unsafe/changed partial output")
                limit = min(remaining, context.api.MAX_LOG if name.endswith(
                    (".stdout", ".stderr", ".macros")) else context.api.MAX_FILE)
                if metadata.st_size > limit:
                    os.ftruncate(fd, limit)
                remaining -= min(metadata.st_size, limit)
            finally:
                os.close(fd)
        _require(required <= DERIVED_BYTES,
                 "SELECTED_METADATA_LIMIT: mandatory records/reserve exceed derived budget; "
                 "raw exits preserved and bulk truncated")
        context.derived = DERIVED_BYTES - reserve - remaining


def _failure_bytes(context, error):
    record = {
        "schema_version": 1, "profile": context.profile.PROFILE,
        "status": "SELECTED_COMPILE_INCOMPLETE", "reason": str(error)[:4096],
        "started_processes": context.processes,
        "retained_file_records": len(context.files),
    }
    while True:
        data = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
        if len(data) <= context.api.MAX_JSON:
            return data
        _require(record["reason"], "SELECTED_METADATA_LIMIT: minimal incomplete record cannot fit")
        record["reason"] = record["reason"][:len(record["reason"]) // 2]


def _run(context, tool, index, parsed, kind, *, substitution=None):
    _failure_bytes(context, "")
    _require(DERIVED_BYTES >= context.api.MAX_JSON + MAX_PROCESSES * MAX_EXIT_BYTES,
             "SELECTED_METADATA_LIMIT: insufficient guaranteed failure-record capacity")
    context.processes += 1
    _require(context.processes <= MAX_PROCESSES, "selected subprocess bound")
    names = _product_names(index, kind, producer=parsed["kind"] == "pch")
    tokens = _derived_tokens(parsed, context.execution_output, names, kind,
                            substitution=substitution)
    context.write(names["response"], _quote(tokens))
    argv = [context.command_path(tool), "@" + str(
        PurePosixPath(context.execution_output) / names["response"])]
    tool_before = context.hash(context.local(tool))
    if substitution:
        context.input(("selected", substitution["derived_relative"]), "pch")
    stdout_path, stderr_path = (context.output / names[name] for name in ("stdout", "stderr"))
    returncode = None
    try:
        with ExitStack() as stack:
            logs = []
            for path in (stdout_path, stderr_path):
                with context.api.directory_fd(path.parent) as directory:
                    descriptor = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                                         os.O_NOFOLLOW, 0o600, dir_fd=directory)
                logs.append(stack.enter_context(os.fdopen(descriptor, "wb", buffering=0)))
            context.disk()
            process = subprocess.Popen(
                argv, cwd=context.local(("ue", "Engine/Source")),
                env=context.api.build_environment(), stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
            )
            try:
                sizes = [0, 0]
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ, 0)
                    selector.register(process.stderr, selectors.EVENT_READ, 1)
                    while selector.get_map() or process.poll() is None:
                        context.disk()
                        _selected_sizes(context)
                        for key, _ in selector.select(0.05):
                            block = os.read(key.fileobj.fileno(), 65536)
                            if not block:
                                selector.unregister(key.fileobj)
                                continue
                            channel = key.data
                            remaining = context.api.MAX_LOG - sizes[channel]
                            logs[channel].write(block[:max(0, remaining)])
                            sizes[channel] += len(block)
                            _require(sizes[channel] <= context.api.MAX_LOG, "SELECTED_LOG_LIMIT")
                context.tick()
                returncode = process.wait(timeout=max(0.01, context.deadline - time.monotonic()))
            finally:
                _kill_group(process)
                process.wait(timeout=5)
                if returncode is None:
                    returncode = process.returncode
                process.stdout.close()
                process.stderr.close()
    finally:
        # Keep bounded partial logs and raw exits even when no success seal is possible.
        context.api.write_json(context.output / names["exit_record"],
                               {"kind": kind, "exit": returncode})
    _selected_sizes(context)
    tool_after = context.hash(context.local(tool))
    if substitution:
        context.input(("selected", substitution["derived_relative"]), "pch")
    _require(tool_before == tool_after, "compiler tool mutated during replay")
    _require(returncode == 0, f"SELECTED_PROCESS_EXIT: {kind}: {returncode}")
    return {
        "kind": kind, "argv": argv,
        **{name: context.output_file(value, name, context.api.MAX_LOG if
                                     name in ("stdout", "stderr") else None)
           if value else None for name, value in names.items()},
        "exit": returncode, "tool_before": tool_before, "tool_after": tool_after,
    }


def _lines(context, file_id, *, limit=None):
    record = context.files[file_id]
    path = context.output / record["path"] if record["scope"] == "output" else (
        context.local((record["root"], record["path"])))
    with context.api.regular_file(
            path, limit or context.api.MAX_FILE, owned=not (
                record["scope"] == "image" and context.image["files_root"] == BUILTIN_ROOT)
    ) as (stream, _):
        while line := stream.readline(MAX_LINE + 1):
            context.tick()
            _require(len(line) <= MAX_LINE, "selected evidence line bound")
            try:
                yield line.decode("utf-8")
            except UnicodeError as error:
                raise ValueError("non-text preprocessing evidence") from error


def _macros(context, file_id, configuration):
    result = {}
    for line in _lines(context, file_id, limit=context.api.MAX_LOG):
        match = re.fullmatch(r"#define ([A-Za-z_]\w*)(\([^()\n]*\))?(?: (.*))?\n?", line)
        _require(match is not None, "unknown macro dump structure")
        _require(match[1] not in result, "duplicate effective macro")
        _require(len(result) < context.api.MAX_ENTRIES, "effective macro count bound")
        _require(match[2] is None or match[1] not in context.expected,
                 "function-like target macro")
        result[match[1]] = match[3] or ""
    _require(all(result.get(key) == value for key, value in context.expected.items()),
             "effective target macros missing/disabled/conflicting")
    _require(result.get("__cplusplus") == "202002L"
             and re.fullmatch(r"\d+", result.get("_LIBCPP_VERSION", "")),
             "effective C++20/libc++ context missing")
    exceptions = {key: result.get(key) for key in ("__cpp_exceptions", "__EXCEPTIONS")}
    rtti = result.get("__GXX_RTTI")
    _require((all(value is None for value in exceptions.values())) ==
             (configuration["exceptions_flag"] == "-fno-exceptions"),
             "effective exception flags differ")
    _require((rtti is None) == (configuration["rtti_flag"] == "-fno-rtti"),
             "effective RTTI flags differ")
    _require(rtti is None or rtti == "1", "unknown effective RTTI macro")
    _require(result.get("_LIBCPP_ABI_VERSION", "").isdigit(),
             "effective libc++ ABI version missing")
    return {"target": {key: result[key] for key in context.expected},
            "__cplusplus": result["__cplusplus"], "exceptions": exceptions,
            "__GXX_RTTI": rtti, "libcxx": {key: value for key, value in result.items()
                                           if key.startswith("_LIBCPP")},
            "VK_NO_PROTOTYPES": result.get("VK_NO_PROTOTYPES")}


def _dependencies(context, file_id, expected_target, *, substitution=None):
    text = "".join(_lines(context, file_id, limit=TEXT_BYTES)).replace("\\\n", "")
    _require(len(text) <= TEXT_BYTES and "$" not in text and "`" not in text,
             "dependency structure/byte bound")
    # GNU make dependency escaping: backslash quotes whitespace, #, and backslash.
    words, word, escaped = [], "", False
    for character in text:
        if escaped:
            _require(character in " \t#\\", "unsupported dependency escape")
            word += character
            escaped = False
        elif character == "\\":
            escaped = True
        elif character.isspace():
            if word:
                words.append(word)
                word = ""
        else:
            word += character
    if word:
        words.append(word)
    _require(not escaped and words and words[0] == expected_target + ":"
             and len(words) <= context.api.MAX_ENTRIES
             and all(":" not in word for word in words[1:]), "dependency target mismatch")
    result = []
    for value in words[1:]:
        if substitution and value == substitution["derived_path"]:
            key = "selected", substitution["derived_relative"]
        else:
            key = context.address(value, dependency=True)
        if key not in result:
            result.append(key)
    _require(result, "empty actual dependency closure")
    return result


def _include_order(context, trace, preprocessed, *, allow_empty=False):
    result, markers, marker_bytes = [], set(), 0
    for line in _lines(context, trace, limit=context.api.MAX_LOG):
        match = re.fullmatch(r"\.+ (.+)\n?", line.rstrip("\n"))
        if match:
            key = context.address(match[1])
            _require(len(result) < context.api.MAX_ENTRIES, "include trace count bound")
            result.append(key)
    _require(result or allow_empty, "missing actual -H include provenance")
    for line in _lines(context, preprocessed):
        match = re.match(r'^# \d+ "((?:[^"\\]|\\.)*)"(?: \d+)*\s*$', line)
        if match:
            value = match[1]
            if value in ("<built-in>", "<command line>", "<scratch space>"):
                continue
            _require("\\" not in value, "escaped line marker unsupported")
            key = context.address(value)
            if key not in markers:
                marker_bytes += len(value)
                _require(len(markers) < context.api.MAX_ENTRIES
                         and marker_bytes <= context.api.MAX_LOG, "line marker count/byte bound")
                markers.add(key)
    _require(all(key in markers for key in result), "include trace lacks actual line provenance")
    canonical = {key for key in context.pins if key[0] == "ue"
                 and key[1].startswith("Engine/Source/carla_")}
    names = {PurePosixPath(key[1]).name: key for key in canonical}
    vulkan_names = {PurePosixPath(key[1]).name: key for key in context.pins
                    if key[1].startswith(VULKAN)}
    for key in result:
        name = PurePosixPath(key[1]).name
        _require(name not in names or key == names[name], "canonical header shadowed")
        if name in vulkan_names or key[1].startswith(VULKAN):
            _require(key in context.pins and key[1].startswith(VULKAN),
                     "Vulkan header outside pinned snapshot declarations")
    return result


def _record_key(context, index):
    row = context.files[index]
    return ("selected", row["path"]) if row["scope"] == "output" else (
        row["root"], row["path"])


def _semantics(context, parsed, runs, *, producer_action=None, substitution=None):
    compile_run, macro_run, include_run = runs
    product = context.output / context.files[compile_run["product"]]["path"]
    with context.api.regular_file(product) as (stream, _):
        header = stream.read(64)
    if parsed["kind"] == "pch":
        _require(header[:4] == b"CPCH" and len(header) > 4,
                 "PCH_PROVENANCE_INCOMPLETE: unknown derived clang PCH format")
    else:
        _require(len(header) == 64 and header[:6] == b"\x7fELF\x02\x01"
                 and int.from_bytes(header[16:18], "little") == 1
                 and int.from_bytes(header[18:20], "little") == 183,
                 "selected compile output is not an AArch64 ELF relocatable")
    macros = _macros(context, macro_run["product"], parsed["configuration"])
    order = _include_order(context, include_run["stderr"], include_run["product"],
                           allow_empty=producer_action is not None)
    target = str(PurePosixPath(context.execution_output) /
                 context.files[compile_run["product"]]["path"])
    dependencies = _dependencies(context, compile_run["dependency"], target,
                                 substitution=substitution)
    _require(parsed["source"] in dependencies and set(order).issubset(dependencies)
             and set(parsed["forced"]).issubset(dependencies),
             "source/include/forced input absent from actual compile dependency closure")
    dependency_ids = [context.input(key, "dependency") for key in dependencies]
    include_ids = [context.input(key, "include") for key in order]
    if producer_action is not None:
        _require(parsed["pch"][0] not in dependencies,
                 "original PCH appears in derived consumer dependencies")
    effective_dependencies = list(dict.fromkeys(
        ([] if producer_action is None else producer_action["effective_dependencies"]) +
        dependency_ids))
    effective_order = ([] if producer_action is None else
                       producer_action["effective_include_order"]) + include_ids
    for key in dependencies:
        if key[0] != "selected":
            _scan_dependency_macros(context, key)
    effective_keys = {_record_key(context, index) for index in effective_order}
    vulkan = None
    if any(key[1].startswith(VULKAN) for key in effective_keys):
        _require(macros["VK_NO_PROTOTYPES"] is not None,
                 "VK_NO_PROTOTYPES actual context unproved")
        _require({key for key in context.pins if key[1].startswith(VULKAN)}
                 .issubset(effective_keys), "incomplete pinned Vulkan declaration include closure")
        proof = "ACTUAL_PCH_COMPILED" if parsed["kind"] == "pch" else "ACTUAL_TU_COMPILED"
        vulkan = {"VK_NO_PROTOTYPES": macros["VK_NO_PROTOTYPES"],
                  "declarations": proof, "namespace_dispatch": proof}
    return macros, include_ids, dependency_ids, effective_order, effective_dependencies, vulkan


def _pin_inputs(context):
    for key in sorted(context.pins):
        _require(key in context.before and key in context.after
                 and context.before[key] == context.after[key] == context.pins[key],
                 "fixed effective before/after input identity differs")
        context.input(key, "fixed-input", inventoried=True)


def _substitution(context, parsed, producers):
    if not parsed["pch"]:
        return None, None
    original = parsed["pch"][0]
    matches = [row for row in producers if
               _record_key(context, row["original_pch"]) == original]
    _require(len(matches) == 1, "PCH_PROVENANCE_INCOMPLETE: no unique executed producer")
    producer = matches[0]
    derived = producer["derived_pch"]
    relative = context.files[derived]["path"]
    return {
        "original": context.file_cache[original], "derived": derived, "producer": producer["id"],
        "original_path": context.command_path(original),
        "derived_path": str(PurePosixPath(context.execution_output) / relative),
        "derived_relative": relative,
    }, producer


def _action(context, index, parsed, members, tool_id, runs, semantics, *, substitution=None):
    macros, order, dependencies, effective_order, effective_dependencies, vulkan = semantics
    tool = context.files[tool_id]
    return {
        "id": index, "response": context.input(parsed["key"], "response"),
        "source": context.input(parsed["source"], "source"),
        "members": [context.input(key, "unity-member") for key in members],
        "tool": tool_id, "cwd": context.command_path(("ue", "Engine/Source")),
        "pch": [substitution] if substitution else [], "configuration": parsed["configuration"],
        "runs": runs, "macros": macros, "include_order": order, "dependencies": dependencies,
        "effective_include_order": effective_order, "effective_dependencies": effective_dependencies,
        "vulkan_context": vulkan,
        "original_argv": [context.command_path((tool["root"], tool["path"])), *parsed["tokens"]],
    }


def collect_selected_evidence(roots, output, before, after, *, deadline, initial_free,
                              task_api, catalog, image_builtins=None):
    """Execute at most six fixed compile replays, seal only complete supported proof."""
    _require(type(deadline) in (int, float) and math.isfinite(deadline)
             and type(initial_free) is int and initial_free >= 0, "invalid shared budget")
    _require({key: Path(value) for key, value in roots.items()} == task_api.ROOTS,
             "collection requires fixed task roots")
    _require(str(task_api.ROOTS["ue"]) != "/workspace/unreal-engine"
             or Path(output) == Path("/output"), "collection requires fixed /output")
    context = Context(roots, output, before, after, task_api, catalog,
                      deadline=deadline, initial_free=initial_free,
                      image_builtins=image_builtins, collecting=True)
    context.disk()
    with task_api.directory_fd(context.output) as directory:
        os.mkdir("selected", mode=0o700, dir_fd=directory)
    try:
        return _collect(context)
    except (OSError, ValueError) as error:
        try:
            if hasattr(task_api, "allow_partial_mutation"):
                gate = task_api.allow_partial_mutation
                _require(callable(gate), "partial mutation gate is not callable")
                permitted = gate()
                _require(type(permitted) is bool and permitted, "partial mutation permission is not exact True")
        except BaseException as gate_error:
            raise ValueError(
                f"{error}; SELECTED_FAILURE_PARTIAL_MUTATION_DEFERRED: retention-INCOMPLETE: {gate_error}"
            ) from error
        # No success seal survives a failed independent validation. Leave small
        # failure metadata even when replay failed before producing an object.
        try:
            with task_api.directory_fd(context.output / "selected") as directory:
                try:
                    os.unlink("compile-evidence.json", dir_fd=directory)
                except FileNotFoundError:
                    pass
            data = _failure_bytes(context, error)
            _bound_partial(context, reserve=len(data))
            task_api.write_new(context.output / "selected/compile-incomplete.json", data)
            context.derived += len(data)
            _require(context.derived <= DERIVED_BYTES, "SELECTED_DERIVED_LIMIT after cleanup")
        except (OSError, ValueError) as retention_error:
            raise ValueError(f"{error}; SELECTED_FAILURE_RETENTION_INCOMPLETE: "
                             f"{retention_error}") from error
        raise


def _collect(context):
    task_api, roots, output = context.api, context.roots, context.output
    _pin_inputs(context)
    rows, selected, producers = _scan(context)
    tool_path = task_api.tool_paths(roots)["sdk_clang"]
    tool = context.address(str(tool_path))
    _require(tool == ("ue", SDK + "/bin/clang++"), "unexpected replay compiler")
    _require(os.access(context.local(tool), os.X_OK), "compiler is not executable")
    tool_id = context.input(tool, "compiler", inventoried=True)
    actions, pch_actions, tus = [], [], []
    for index, parsed in enumerate(producers):
        runs = [_run(context, tool, index, parsed, kind)
                for kind in ("compile", "macros", "includes")]
        semantics = _semantics(context, parsed, runs)
        action = _action(context, index, parsed, [parsed["source"]], tool_id, runs, semantics)
        action.update(
            original_pch=context.input(parsed["output"], "pch", inventoried=True),
            original_dependency=context.input(parsed["dependency"], "dependency",
                                              inventoried=True, text=True),
            derived_pch=runs[0]["product"],
        )
        pch_actions.append(action)
    for index, (parsed, members) in enumerate(selected):
        context.disk()
        substitution, producer_action = _substitution(context, parsed, pch_actions)
        runs = [_run(context, tool, index, parsed, kind, substitution=substitution)
                for kind in ("compile", "macros", "includes")]
        semantics = _semantics(context, parsed, runs, producer_action=producer_action,
                               substitution=substitution)
        actions.append(_action(context, index, parsed, members, tool_id, runs, semantics,
                               substitution=substitution))
        tus.extend({"root": key[0], "path": key[1], "action": index}
                   for key in members if key in context.profile.SELECTED_TUS)
    required_headers = {key for key in context.pins
                        if key[1].startswith(("Engine/Source/carla_", VULKAN))}
    observed = {(context.files[index]["root"], context.files[index]["path"])
                for action in actions for index in action["effective_include_order"]}
    _require(required_headers.issubset(observed), "missing canonical/Vulkan actual include provenance")
    _selected_sizes(context)
    value = {
        "schema_version": 1, "profile": context.profile.PROFILE,
        "status": "SELECTED_COMPILE_PASS_PARTIAL",
        "tus": sorted(tus, key=lambda row: (row["root"], row["path"])),
        "actions": actions, "macro_scan": rows, "files": context.files,
        "pch_actions": pch_actions, "image_builtins": context.portable_image(),
        "ubt_pch_provenance": "UNKNOWN",
        "selected_replay_pch_provenance": "EXECUTED_PRODUCER" if pch_actions else "NOT_USED",
        "execution_roots": context.execution_roots, "execution_output": str(output),
        "environment": task_api.build_environment(), "limits": LIMITS.copy(),
        "source_to_binary": "UNKNOWN", "full_action_binding": False,
        "thread_start_linkage": "UNPROVEN",
    }
    path = context.output / "selected/compile-evidence.json"
    encoded = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    _require(len(encoded) <= task_api.MAX_JSON, "selected JSON bound")
    context.write("selected/compile-evidence.json", encoded)
    descriptor = {"path": "selected/compile-evidence.json",
                  **context.hash(path, task_api.MAX_JSON)}
    # Exercise the same independent parser and file checks used on the host.
    _validate_selected_evidence(output, roots, descriptor, context.before, context.after,
                                task_api=task_api, catalog=context.catalog,
                                deadline=context.deadline, image_builtins=context.image,
                                hash_bytes=context.hash_bytes)
    return descriptor


def _validate_selected_evidence(output, roots, descriptor, before, after, *, task_api, catalog,
                                deadline, image_builtins=None, hash_bytes=0):
    _keys(descriptor, {"path", "bytes", "sha256"}, "selected descriptor")
    _require(descriptor["path"] == "selected/compile-evidence.json", "selected descriptor path")
    _identity({key: descriptor[key] for key in IDENTITY_KEYS})
    path = Path(output) / descriptor["path"]
    _require(task_api.file_identity(path, task_api.MAX_JSON) ==
             {key: descriptor[key] for key in IDENTITY_KEYS}, "selected descriptor identity changed")
    value = _json(task_api.read_bytes(path, task_api.MAX_JSON))
    _keys(value, TOP_KEYS, "selected evidence")
    _require(type(value["schema_version"]) is int and value["schema_version"] == 1
             and value["status"] == "SELECTED_COMPILE_PASS_PARTIAL"
             and value["source_to_binary"] == "UNKNOWN"
             and value["full_action_binding"] is False
             and value["thread_start_linkage"] == "UNPROVEN", "selected scope/status differs")
    _require(value["ubt_pch_provenance"] == "UNKNOWN", "UBT PCH provenance overclaimed")
    _require(value["execution_roots"] == {key: str(path) for key, path in task_api.ROOTS.items()},
             "execution root mapping differs")
    # Fixture APIs use private temporary roots; production has exactly /output.
    wanted_output = "/output" if str(task_api.ROOTS["ue"]) == (
        "/workspace/unreal-engine") else str(output)
    _require(value["execution_output"] == wanted_output, "execution output differs")
    context = Context(roots, output, before, after, task_api, catalog,
                      execution_roots=value["execution_roots"],
                      execution_output=value["execution_output"],
                      deadline=deadline, image_builtins=image_builtins)
    context.hash_bytes = hash_bytes + descriptor["bytes"]
    _require(context.hash_bytes <= task_api.MAX_HASH_BYTES, "selected hash byte bound")
    _require(value["profile"] == context.profile.PROFILE
             and _same(value["environment"], task_api.build_environment())
             and _same(value["limits"], LIMITS), "selected profile/environment/limits differ")
    _require(_same(value["image_builtins"], context.portable_image()),
             "independent image builtin seal differs")
    records = value["files"]
    _require(type(records) is list and len(records) <= task_api.MAX_ENTRIES,
             "selected files bound")
    seen, total_output = set(), 0
    for index, record in enumerate(records):
        _keys(record, FILE_KEYS, "selected file")
        _require(type(record["id"]) is int and record["id"] == index
                 and type(record["role"]) is str and record["role"] in FILE_ROLES
                 and type(record["scope"]) is str
                 and (record["root"] is None or type(record["root"]) is str),
                 "selected file id/role/scope/root")
        _identity({key: record[key] for key in IDENTITY_KEYS})
        relative = _relative(record["path"])
        key = record["root"], relative
        _require((record["scope"], *key) not in seen, "duplicate selected file")
        seen.add((record["scope"], *key))
        if record["scope"] in ("snapshot", "image"):
            _require(record["root"] in ROOT_KEYS if record["scope"] == "snapshot" else
                     record["root"] == "image" and context.image is not None
                     and record["retained"] is None, "selected snapshot/image root")
            actual = context.hash(context.local(key), owned=not (
                key[0] == "image" and context.image["files_root"] == BUILTIN_ROOT))
            if key[0] == "image":
                _require(actual == context.image["files"].get(str(BUILTIN_ROOT / key[1])),
                         "independent image builtin dependency differs")
            if key in context.after:
                _require(actual == context.after[key], "after input identity changed")
            if key in context.pins:
                _require(actual == context.pins[key], "fixed source identity changed")
            if record["retained"] is not None:
                retained = _relative(record["retained"])
                _require(retained == f"selected/input-{index:06d}.txt",
                         "retained response path differs")
                _require(context.hash(context.output / retained, TEXT_BYTES) == actual,
                         "retained response identity differs")
                total_output += actual["bytes"]
            context.file_cache[key] = index
        else:
            _require(record["scope"] == "output" and record["root"] is None
                     and record["retained"] is None and relative.startswith("selected/"),
                     "selected output shape")
            actual = context.hash(context.output / relative)
            if relative.endswith((".stdout", ".stderr", ".macros")):
                _require(actual["bytes"] <= task_api.MAX_LOG, "selected log bound")
            total_output += actual["bytes"]
        _require(actual == {key: record[key] for key in IDENTITY_KEYS},
                 "selected retained/input/output identity changed")
    _require(total_output <= DERIVED_BYTES, "selected cumulative output bound")
    context.files = records.copy()
    _sealed_output_set(context, records)
    # Parsing uses only inventoried snapshot inputs already independently hashed above.
    # Prevent the collector's retaining/writing path during host validation.
    context.write = lambda *args: _require(False, "host validator attempted evidence write")
    _pin_inputs(context)
    rows, selected, producers = _scan(context)
    _require(_same(value["macro_scan"], rows), "all-target macro scan differs")
    _require(type(value["macro_scan"]) is list and all(
        type(row) is dict and set(row) == SCAN_KEYS for row in value["macro_scan"]),
        "macro scan fields differ")
    actions = value["actions"]
    _require(type(actions) is list and len(actions) == len(selected), "selected actions differ")
    pch_actions = value["pch_actions"]
    _require(type(pch_actions) is list and len(pch_actions) == len(producers),
             "executed PCH producer count differs")
    _require(value["selected_replay_pch_provenance"] ==
             ("EXECUTED_PRODUCER" if producers else "NOT_USED"),
             "selected PCH provenance differs")
    expected_tus, observed = [], set()
    tool = ("ue", SDK + "/bin/clang++")
    _require(tool in context.file_cache, "unsealed compiler tool identity")
    _require(records[context.file_cache[tool]]["role"] == "compiler",
             "selected compiler role differs")
    _require(task_api.tool_paths(task_api.ROOTS)["sdk_clang"] ==
             Path(context.command_path(tool)), "fixed compiler path differs")
    for index, (action, parsed) in enumerate(zip(pch_actions, producers)):
        _validate_action(context, records, action, index, parsed, [parsed["source"]], tool,
                         producer_actions=[])
    for index, (action, (parsed, members)) in enumerate(zip(actions, selected)):
        _validate_action(context, records, action, index, parsed, members, tool,
                         producer_actions=pch_actions)
        observed.update(_record_key(context, file_id) for file_id in
                        action["effective_include_order"])
        expected_tus.extend({"root": key[0], "path": key[1], "action": index}
                            for key in members if key in context.profile.SELECTED_TUS)
    _require(len(context.files) == len(records), "unsealed actual input dependency")
    _require(_same(value["tus"], sorted(expected_tus,
                                      key=lambda row: (row["root"], row["path"])))
             and len(expected_tus) == 6 and all(type(row) is dict and
             set(row) == {"root", "path", "action"} for row in value["tus"]),
             "fixed six TU mapping differs")
    required = {key for key in context.pins
                if key[1].startswith(("Engine/Source/carla_", VULKAN))}
    _require(required.issubset(observed), "missing canonical/Vulkan actual include provenance")
    return value


def _validate_action(context, records, action, index, parsed, members, tool, *, producer_actions):
    producer = parsed["kind"] == "pch"
    _keys(action, PCH_ACTION_KEYS if producer else ACTION_KEYS, "selected action")
    _require(type(action["runs"]) is list and len(action["runs"]) == 3,
             "selected derived run count")
    for run in action["runs"]:
        _keys(run, RUN_KEYS, "selected run")
    substitution, producer_action = _substitution(context, parsed, producer_actions)
    expected = {
        "id": index, "response": context.file_cache[parsed["key"]],
        "source": context.file_cache[parsed["source"]],
        "members": [context.file_cache[key] for key in members],
        "tool": context.file_cache.get(tool), "pch": [substitution] if substitution else [],
        "cwd": context.command_path(("ue", "Engine/Source")),
        "configuration": parsed["configuration"],
        "original_argv": [context.command_path(tool), *parsed["tokens"]],
    }
    if producer:
        expected.update(original_pch=context.file_cache[parsed["output"]],
                        original_dependency=context.file_cache[parsed["dependency"]],
                        derived_pch=action["runs"][0]["product"])
    _require(all(_same(action[key], item) for key, item in expected.items()),
             "selected action input/configuration differs")
    for kind, run in zip(("compile", "macros", "includes"), action["runs"]):
        names = _product_names(index, kind, producer=producer)
        argv = [context.command_path(tool), "@" + str(
            PurePosixPath(context.execution_output) / names["response"])]
        _require(run["kind"] == kind and type(run["exit"]) is int and run["exit"] == 0
                 and run["argv"] == argv, "derived command/exit differs")
        tool_identity = context.hash(context.local(tool))
        _require(_same(run["tool_before"], tool_identity) and
                 _same(run["tool_after"], tool_identity), "selected compiler identity differs")
        for name, relative in names.items():
            file_id = run[name]
            if relative is None:
                _require(file_id is None, "unexpected derived dependency")
                continue
            _require(type(file_id) is int and 0 <= file_id < len(records)
                     and records[file_id]["scope"] == "output"
                     and records[file_id]["path"] == relative
                     and records[file_id]["role"] == name, "derived output mapping differs")
        expected_rsp = _quote(_derived_tokens(parsed, context.execution_output, names, kind,
                                               substitution=substitution))
        _require(context.api.read_bytes(context.output / names["response"], TEXT_BYTES)
                 == expected_rsp, "derived response/configuration changed")
        exit_record = _json(context.api.read_bytes(context.output / names["exit_record"],
                                                   context.api.MAX_JSON))
        _require(_same(exit_record, {"kind": kind, "exit": 0}), "derived raw exit differs")
    macros, order, dependencies, effective_order, effective_dependencies, vulkan = _semantics(
        context, parsed, action["runs"], producer_action=producer_action,
        substitution=substitution)
    _require(_same(action["macros"], macros) and _same(action["include_order"], order)
             and _same(action["dependencies"], dependencies)
             and _same(action["effective_include_order"], effective_order)
             and _same(action["effective_dependencies"], effective_dependencies)
             and _same(action["vulkan_context"], vulkan), "actual compiler evidence differs")


def validate_selected_evidence(output, roots, descriptor, before, after, *, task_api, catalog,
                               image_builtins=None):
    """Hash and parse retained evidence on the host; never execute a compiler."""
    return _validate_selected_evidence(
        output, roots, descriptor, before, after, task_api=task_api, catalog=catalog,
        deadline=time.monotonic() + 1800, image_builtins=image_builtins)
