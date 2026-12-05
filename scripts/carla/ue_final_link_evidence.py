"""Fixed final-link replay and ELF evidence; no CLI or import-time file access."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import selectors
import signal
import stat
import struct
import subprocess
import time


PROFILE = "ue-gbh-compile-link-20261205"
TREATMENT = "ue-gbh-compile-only-20261205"
PROJECT = "Unreal/CarlaUnreal"
BINARY = PROJECT + "/Binaries/LinuxArm64/CarlaUnreal"
RECEIPT = BINARY + ".target"
SDK = ("Engine/Extras/ThirdPartyNotUE/SDKs/HostLinux/Linux_x64/"
       "v23_clang-18.1.0-rockylinux8/aarch64-unknown-linux-gnueabi")
CWD = "Engine/Source"
DERIVED_BYTES = 16 * 1024**3
MAX_RESPONSES = 20000
MAX_RESPONSE_BYTES = 64 * 1024**2
MAX_SECTIONS = 16384
MAX_SYMBOLS = 500000
TEXT = 4 * 1024**2
LINK_FILES = ("final.rsp", "final.map", "final.elf", "final.stdout", "final.stderr", "exit.json")
TOP = {
    "schema_version", "profile", "status", "source_to_binary", "full_action_binding",
    "thread_start_linkage", "execution_roots", "execution_output", "cwd", "environment",
    "command", "derived_command", "response", "inputs", "tools", "products",
    "elf", "resolution", "exit", "compile_proof", "limits", "image_link_inputs", "private_tool", "preflight",
}
LIMITS = {"derived_commands_max": 38, "link_replays": 1, "derived_bytes": DERIVED_BYTES}
IMAGE_ID = "sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064"
IMAGE_LINK_ROOT = Path("/usr/lib/llvm-18/lib")
IMAGE_LINK_PATHS = (str(IMAGE_LINK_ROOT / "libc++.a"), str(IMAGE_LINK_ROOT / "libc++abi.a"))
SAFE_DRIVER = {
    "-nodefaultlibs", "-nostdlib", "-nostartfiles", "-pthread", "-rdynamic", "-pie",
    "-no-pie", "-fuse-ld=lld", "-stdlib=libc++", "-Wl,--as-needed",
    "-Wl,--no-as-needed", "-Wl,--start-group", "-Wl,--end-group",
    "-Wl,--whole-archive", "-Wl,--no-whole-archive", "-Wl,--gc-sections",
    "-Wl,--hash-style=gnu", "-Wl,--build-id", "-Wl,--build-id=sha1",
    "-Wl,-z,defs", "-Wl,--no-undefined", "-Wl,-z,relro", "-Wl,-z,now",
    "-Wl,-z,origin", "-Wl,--unresolved-symbols=report-all",
}
THREAD = re.compile(r"(?:pthread_(?:create|join)|_ZNSt(?:3__1|6thread).*thread|_ZNSt6thread)")


def require(value, reason):
    if not value:
        raise ValueError("FINAL_LINK_INCOMPLETE: " + reason)


def same(a, b):
    return type(a) is type(b) and (
        set(a) == set(b) and all(same(a[key], b[key]) for key in a) if type(a) is dict else
        len(a) == len(b) and all(same(x, y) for x, y in zip(a, b)) if type(a) is list else a == b)


def adjacent_evidence():
    path = Path(__file__).with_name("ue_compile_evidence.py")
    spec = importlib.util.spec_from_file_location("_carla_final_compile_parser", path)
    module = importlib.util.module_from_spec(spec)
    # Avoid ambient import paths and bytecode caches in the sealed /task package.
    with open(path, "rb") as stream:
        data = stream.read(TEXT + 1)
    require(len(data) <= TEXT, "adjacent compile helper exceeds bound")
    exec(compile(data, str(path), "exec"), module.__dict__)
    return module


def step_audit(roots, api, deadline):
    parser = adjacent_evidence()
    result, count, total = {}, 0, 0
    project = roots["carla"] / PROJECT / "CarlaUnreal.uproject"
    pending_files = [project]
    pending_dirs = [roots["ue"] / "Engine/Plugins", roots["carla"] / PROJECT / "Plugins"]
    while pending_dirs or pending_files:
        require(time.monotonic() < deadline, "pre-build descriptor audit deadline")
        if pending_files:
            path = pending_files.pop()
            data = api.read_bytes(path, TEXT)
            total += len(data)
            require(total <= 16 * 1024**2, "pre-build descriptor byte bound")
            value = parser._json(data)
            require(type(value) is dict and all(not value.get(name) for name in (
                "InitSteps", "PreBuildSteps", "AdditionalPluginDirectories", "AdditionalRootDirectories")),
                "custom init/pre-build steps or external plugin roots are not supported")
            root = next(key for key, base in roots.items() if path.is_relative_to(base))
            result[root + ":" + path.relative_to(roots[root]).as_posix()] = {
                "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            continue
        directory = pending_dirs.pop()
        if not directory.exists():
            continue
        children, descriptors = [], []
        with api.directory_fd(directory) as fd:
            with os.scandir(fd) as entries:
                for entry in entries:
                    count += 1
                    require(count <= api.MAX_ENTRIES, "descriptor directory entry bound")
                    metadata = entry.stat(follow_symlinks=False)
                    if entry.name.endswith(".uplugin"):
                        require(stat.S_ISREG(metadata.st_mode), "plugin descriptor link/special input")
                        descriptors.append(directory / entry.name)
                    elif stat.S_ISDIR(metadata.st_mode):
                        children.append(directory / entry.name)
        pending_files.extend(descriptors)
        if not descriptors:
            pending_dirs.extend(children)
    return dict(sorted(result.items()))


def link_preflight(roots, *, task_api, deadline, private_ubt=None):
    """The frozen toolchain is known to enable an unapproved shell/link policy."""
    require(time.monotonic() < deadline, "total task timeout")
    if private_ubt is not None:
        require(type(private_ubt) is dict and private_ubt.get("status") == "PRIVATE_UBT_BUILT"
                and private_ubt.get("source_commit") == "5502950e1644fc3863fbd7274150d36c7ff3523c"
                and type(private_ubt.get("exit")) is int and private_ubt["exit"] == 0,
                "missing verified private UBT source/DLL provenance")
        return step_audit(roots, task_api, deadline)
    path = roots["ue"] / "Engine/Source/Programs/UnrealBuildTool/Platform/Linux/LinuxToolChain.cs"
    data = task_api.read_bytes(path, TEXT)
    observed = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    # No current-cohort success can bypass this known incompatible behavior.
    require(b"--unresolved-symbols=ignore-in-shared-libs" not in data,
            "frozen LinuxToolChain ignores unresolved shared symbols; source=" + json.dumps(observed))
    require(b"LinkAction.CommandPath = ShellBinary" not in data,
            "unaudited generated shell link action; source=" + json.dumps(observed))
    raise ValueError("FINAL_LINK_INCOMPLETE: post-build/UBT cohort lacks an approved execution audit")


class Context:
    def __init__(self, roots, output, api, *, deadline=None, initial_free=None, image_link_inputs=None):
        require(type(roots) is dict and set(roots) == {"carla", "ue", "cmake_cache"}, "fixed roots")
        self.roots = {key: Path(path) for key, path in roots.items()}
        self.execution = {key: Path(path) for key, path in api.ROOTS.items()}
        self.output, self.api, self.deadline, self.initial_free = Path(output), api, deadline, initial_free
        for path in (*self.roots.values(), self.output):
            require(path.is_absolute() and ".." not in path.parts, "unsafe root")
            with api.directory_fd(path):
                pass
        self.parser = adjacent_evidence()
        self.hashed = 0
        self.image = image_link_inputs
        if self.image is not None:
            require(type(self.image) is dict and set(self.image) == {
                "image_id", "root", "manifest", "files", "files_root"}
                and self.image["image_id"] == IMAGE_ID and self.image["root"] == str(IMAGE_LINK_ROOT)
                and set(self.image["files"]) == set(IMAGE_LINK_PATHS), "fixed image archive seal shape")
            local = Path(self.image["files_root"])
            require(local == self.output.parent / "input/image-link-inputs" or
                    self.roots == self.execution and local == IMAGE_LINK_ROOT, "image archive local root")
            self.image = {**self.image, "files_root": local}

    def tick(self):
        require(self.deadline is None or time.monotonic() < self.deadline, "total task timeout")

    def address(self, value):
        require(type(value) is str and "\\" not in value and "\0" not in value, "unsafe link path")
        path = PurePosixPath(value)
        require(path.is_absolute() and str(path) == value and ".." not in path.parts and "//" not in value,
                "link path must be absolute and canonical")
        if value in IMAGE_LINK_PATHS:
            require(self.image is not None, "unsealed fixed image archive")
            return "image", path.name
        matches = [(key, path.relative_to(root).as_posix()) for key, root in self.execution.items()
                   if path.is_relative_to(root) and path != PurePosixPath(root)]
        require(len(matches) == 1, "external/image link input requires separately approved independent seal")
        return matches[0]

    def local(self, key):
        if key[0] == "image":
            require(self.image is not None, "unsealed fixed image archive")
            return self.image["files_root"] / key[1]
        return self.roots[key[0]] / key[1]

    def command_path(self, key):
        if key[0] == "image":
            return str(IMAGE_LINK_ROOT / key[1])
        return str(self.execution[key[0]] / key[1])

    def hash(self, path, limit=None):
        self.tick()
        owned = not (self.image is not None and self.image["files_root"] == IMAGE_LINK_ROOT
                     and str(path) in IMAGE_LINK_PATHS)
        identity = self.api.file_identity(path, limit or self.api.MAX_FILE,
                                           owned=owned, deadline=self.deadline)
        self.hashed += identity["bytes"]
        require(self.hashed <= self.api.MAX_HASH_BYTES, "combined hash budget")
        return identity

    def portable_image(self):
        return None if self.image is None else {
            key: self.image[key] for key in ("image_id", "root", "manifest", "files")}

    def text(self, path, limit=TEXT):
        self.hash(path, limit)
        return self.api.read_bytes(path, limit)

    def budget(self):
        self.tick()
        if self.initial_free is not None:
            self.api.check_disk_budget(self.output, self.initial_free)
        total, count = 0, 0
        for name in ("selected", "link", "private-ubt"):
            path = self.output / name
            if not path.exists():
                continue
            pending = [path]
            while pending:
                current = pending.pop()
                with self.api.directory_fd(current) as directory, os.scandir(directory) as entries:
                    for entry in entries:
                        self.tick()
                        count += 1
                        require(count <= self.api.MAX_ENTRIES, "derived directory/file count bound")
                        metadata = entry.stat(follow_symlinks=False)
                        if stat.S_ISDIR(metadata.st_mode) and name == "private-ubt":
                            pending.append(current / entry.name)
                            continue
                        require(count <= self.api.MAX_ENTRIES and stat.S_ISREG(metadata.st_mode)
                                and metadata.st_nlink == 1 and metadata.st_uid == os.geteuid(),
                                "unsafe or excessive derived file set")
                        limit = self.api.MAX_LOG if entry.name.endswith((".stdout", ".stderr", ".map")) \
                            else self.api.MAX_JSON if entry.name.endswith(".json") else self.api.MAX_FILE
                        require(metadata.st_size <= limit, "derived file/log bound")
                        total += metadata.st_size
                        require(total + self.api.MAX_JSON <= DERIVED_BYTES, "combined 16 GiB derived budget")
        return total


def elf_evidence(path, api, *, require_threads=True):
    """Read bounded ELF64 section/symbol/version data without executing any tool."""
    with api.regular_file(path) as (stream, metadata):
        consumed = 0
        def read(offset, size, limit=128 * 1024**2):
            nonlocal consumed
            require(type(size) is int and 0 <= size <= limit and 0 <= offset
                    and offset + size <= metadata.st_size, "ELF table bound")
            consumed += size
            require(consumed <= 256 * 1024**2, "ELF cumulative parse byte bound")
            stream.seek(offset)
            data = stream.read(size)
            require(len(data) == size, "truncated ELF table")
            return data
        header = read(0, 64)
        require(header[:6] == b"\x7fELF\x02\x01", "ELF64 little-endian header")
        values = struct.unpack("<16sHHIQQQIHHHHHH", header)
        require(values[1] in (2, 3) and values[2] == 183 and values[3] == 1
                and values[8] == 64 and values[11] == 64
                and 0 < values[12] <= MAX_SECTIONS and values[13] < values[12],
                "ELF AArch64 executable/shared architecture or section form")
        table = read(values[6], values[12] * 64)
        sections = [struct.unpack_from("<IIQQQQIIQQ", table, index * 64)
                    for index in range(values[12])]
        strings = read(sections[values[13]][4], sections[values[13]][5], TEXT)
        def string(data, offset):
            require(0 <= offset < len(data), "ELF string offset")
            end = data.find(b"\0", offset)
            require(end != -1 and end - offset <= 16384, "ELF string bound")
            try:
                return data[offset:end].decode("ascii")
            except UnicodeError as error:
                raise ValueError("FINAL_LINK_INCOMPLETE: non-ASCII ELF symbol") from error
        named = {}
        for section in sections:
            name = string(strings, section[0])
            require(not name or name not in named, "duplicate ELF section")
            if name:
                named[name] = section
        needed, versions, indices, definitions, undefined = [], {}, [], {}, {}
        dynstr = b""
        if ".dynstr" in named:
            dynstr = read(named[".dynstr"][4], named[".dynstr"][5])
        if ".dynamic" in named:
            section = named[".dynamic"]
            require(section[5] % 16 == 0, "ELF dynamic entries")
            data = read(section[4], section[5])
            for index in range(0, len(data), 16):
                tag, value = struct.unpack_from("<qQ", data, index)
                if tag == 1:
                    needed.append(string(dynstr, value))
            require(len(needed) <= 256 and len(set(needed)) == len(needed), "ELF needed bound")
        if ".gnu.version_r" in named:
            section = named[".gnu.version_r"]
            data, offset, seen = read(section[4], section[5]), 0, set()
            while offset < len(data):
                require(offset not in seen and offset + 16 <= len(data), "ELF version need chain")
                seen.add(offset)
                version, count, provider, auxiliary, following = struct.unpack_from("<HHIII", data, offset)
                require(version == 1 and count <= 256, "ELF version need form")
                provider = string(dynstr, provider)
                require(provider in needed, "ELF version provider is not DT_NEEDED")
                position = offset + auxiliary
                for _ in range(count):
                    require(position + 16 <= len(data), "ELF version auxiliary")
                    _, _, number, name, next_aux = struct.unpack_from("<IHHII", data, position)
                    require(number > 1 and number not in versions, "ELF version index")
                    versions[number] = {"provider": provider, "version": string(dynstr, name)}
                    position += next_aux
                if following == 0:
                    break
                require(following >= 16, "ELF version chain progress")
                offset += following
        if ".gnu.version" in named:
            section = named[".gnu.version"]
            require(section[5] % 2 == 0, "ELF version index table")
            data = read(section[4], section[5])
            indices = list(struct.unpack("<" + "H" * (len(data) // 2), data))
        for label in (".dynsym", ".symtab"):
            if label not in named:
                continue
            section = named[label]
            require(section[9] == 24 and section[5] % 24 == 0
                    and section[5] // 24 <= MAX_SYMBOLS and section[6] < len(sections), "ELF symbol table")
            names = sections[section[6]]
            names = read(names[4], names[5])
            data = read(section[4], section[5])
            if label == ".dynsym" and indices:
                require(len(indices) == len(data) // 24, "ELF symbol version count")
            for index in range(len(data) // 24):
                name, info, _, defined, _, _ = struct.unpack_from("<IBBHQQ", data, index * 24)
                name = string(names, name)
                if not name or not THREAD.search(name):
                    continue
                require(len(definitions) + len(undefined) < 4096, "ELF thread symbol bound")
                if defined:
                    definitions[name] = {"binding": info >> 4, "section": defined}
                elif label == ".dynsym":
                    number = indices[index] & 0x7fff if indices else 0
                    undefined[name] = versions.get(number)
        if require_threads:
            require(definitions or undefined, "missing std::thread/pthread symbols")
            for name in ("pthread_create", "pthread_join"):
                require(name in definitions or name in undefined and undefined[name] is not None,
                        "unresolved or unversioned " + name)
            require(any(name.startswith("_ZNSt") for name in definitions), "missing C++ thread implementation")
        return {"machine": 183, "type": values[1], "needed": needed,
                "thread_definitions": definitions, "thread_dynamic_imports": undefined}


def input_architecture(path, api, *, owned=True):
    with api.regular_file(path, owned=owned) as (stream, metadata):
        magic = stream.read(8)
        if magic == b"!<arch>\n":
            offset, count = 8, 0
            while offset < metadata.st_size:
                count += 1
                require(count <= api.MAX_ENTRIES and offset + 60 <= metadata.st_size,
                        "archive member count/size")
                stream.seek(offset)
                header = stream.read(60)
                require(header[-2:] == b"`\n" and header[48:58].strip().isdigit(), "archive header")
                size = int(header[48:58])
                require(offset + 60 + size <= metadata.st_size, "archive member bound")
                if header[:16].strip() not in (b"/", b"//", b"/SYM64/"):
                    elf = stream.read(min(64, size))
                    require(len(elf) == 64 and elf[:6] == b"\x7fELF\x02\x01"
                            and struct.unpack_from("<HH", elf, 16) == (1, 183),
                            "archive object architecture/bitcode form")
                offset += 60 + size + size % 2
            require(offset == metadata.st_size, "archive padding")
        else:
            stream.seek(0)
            elf = stream.read(64)
            require(len(elf) == 64 and elf[:6] == b"\x7fELF\x02\x01"
                    and struct.unpack_from("<H", elf, 18)[0] == 183
                    and struct.unpack_from("<H", elf, 16)[0] in (1, 3),
                    "link object/library architecture")


def parse_response(context, key):
    inputs, responses, active, total = {}, [], set(), 0
    def expand(current):
        nonlocal total
        require(current not in active and len(responses) < 32, "cyclic/excess nested link response")
        active.add(current)
        data = context.text(context.local(current))
        total += len(data)
        require(total <= MAX_RESPONSE_BYTES, "link response cumulative text bound")
        responses.append({"root": current[0], "path": current[1],
                          "identity": context.hash(context.local(current), TEXT)})
        tokens = []
        for token in context.parser._tokens(data):
            tokens.extend(expand(context.address(token[1:]))) if token.startswith("@") else tokens.append(token)
        active.remove(current)
        require(len(tokens) <= 20000, "expanded link argument count")
        return tokens
    tokens, output, index = expand(key), None, 0
    while index < len(tokens):
        token = tokens[index]
        require(not any(word in token.lower() for word in (
            "ignore", "allow-shlib-undefined", "allow-multiple-definition", "warn-unresolved",
            "unresolved-symbols=ignore", "plugin", "config", "dynamic-linker", "script", "defsym")),
            "unsafe ignored-unresolved/plugin/script link flag")
        if token == "-o":
            require(output is None and index + 1 < len(tokens), "duplicate/missing final output")
            output = context.address(tokens[index + 1])
            index += 2
            continue
        if token in ("-target", "--target"):
            require(index + 1 < len(tokens) and tokens[index + 1] == "aarch64-unknown-linux-gnueabi",
                    "wrong final target")
            index += 2
            continue
        if token == "--sysroot=../" + SDK.removeprefix("Engine/") \
                or token == "--sysroot=" + context.command_path(("ue", SDK)):
            index += 1
            continue
        if token in SAFE_DRIVER:
            index += 1
            continue
        if not token.startswith("-"):
            address = context.address(token)
            require(address != ("carla", BINARY) and re.search(r"\.(?:o|obj|a|so(?:\.[0-9]+)*)$", token),
                    "unsupported link input or library script form")
            owned = address[0] != "image" or context.image["files_root"] != IMAGE_LINK_ROOT
            with context.api.regular_file(context.local(address), owned=owned) as (stream, _):
                magic = stream.read(8)
            require(magic.startswith(b"\x7fELF") or magic == b"!<arch>\n", "unsupported link input script")
            input_architecture(context.local(address), context.api, owned=owned)
            inputs[address] = context.hash(context.local(address))
            if address[0] == "image":
                require(same(inputs[address], context.image["files"][token]), "image archive input changed")
            index += 1
            continue
        raise ValueError("FINAL_LINK_INCOMPLETE: unsupported final-link argument " + token)
    require(output == ("carla", BINARY) and inputs, "response does not produce the fixed final executable")
    require(any(path.endswith((".o", ".obj")) for _, path in inputs), "no final object inputs")
    return tokens, responses, inputs


def final_response(context, before, after):
    require(all(("carla", name) not in before for name in (BINARY, RECEIPT)), "cached final input")
    require(all(("carla", name) in after for name in (BINARY, RECEIPT)), "missing new ELF/target receipt")
    candidates, size, count = [], 0, 0
    output = context.command_path(("carla", BINARY))
    for key, identity in after.items():
        if not key[1].endswith((".rsp", ".response")):
            continue
        count += 1
        size += identity["bytes"]
        require(count <= MAX_RESPONSES and size <= MAX_RESPONSE_BYTES, "response search bound")
        data = context.text(context.local(key))
        tokens = context.parser._tokens(data)
        if "-c" not in tokens and output in tokens:
            candidates.append(key)
    require(len(candidates) == 1, "missing/ambiguous actual final response")
    key = candidates[0]
    require(same(context.hash(context.local(key), TEXT), after[key]), "final response differs from after inventory")
    parsed = parse_response(context, key)
    for address, identity in parsed[2].items():
        require(address in after or address[1].endswith((".a", ".so")),
                "final object input absent from after inventory")
        if address in after:
            require(same(identity, after[address]), "final input differs from after inventory")
    tool = context.command_path(("ue", SDK + "/bin/clang++"))
    command = [tool, "@" + context.command_path(key)]
    matched = False
    with context.api.regular_file(context.output / "ubt.stdout", context.api.MAX_LOG) as (stream, _):
        while line := stream.readline(TEXT + 1):
            require(len(line) <= TEXT, "UBT invocation line bound")
            try:
                matched = matched or context.parser._tokens(line.strip()) == command
            except ValueError:
                pass
    require(matched, "UBT log lacks exact supported final clang++ invocation; scripts are unsupported")
    return key, command, parsed


def derived_command(context, tokens):
    result = list(tokens)
    result[result.index("-o") + 1] = str(context.output / "link/final.elf")
    return result + ["-Wl,--cref", "-Wl,--trace", "-Wl,-Map=" + str(context.output / "link/final.map")]


def require_compile_proof(proof):
    require(type(proof) is dict and type(proof.get("schema_version")) is int and proof["schema_version"] == 1
            and proof.get("status") == "SELECTED_COMPILE_PASS_PARTIAL"
            and proof.get("profile") == TREATMENT and len(proof.get("tus", [])) == 6
            and proof.get("full_action_binding") is False, "missing validated six-TU/PCH proof")


def check_receipt(context):
    value = context.api.read_bytes(context.local(("carla", RECEIPT)))
    value = context.parser._json(value)
    expected = {"TargetName": "CarlaUnreal", "Platform": "LinuxArm64", "Configuration": "Development",
                "TargetType": "Game", "Architecture": "arm64",
                "Launch": "$(ProjectDir)/Binaries/LinuxArm64/CarlaUnreal"}
    require(all(value.get(key) == item for key, item in expected.items()), "target receipt identity")
    require({"Path": expected["Launch"], "Type": "Executable"} in value.get("BuildProducts", []),
            "target executable receipt product")


def resolution(context, parsed, elf):
    inputs = parsed[2]
    map_data = context.text(context.output / "link/final.map", context.api.MAX_LOG).decode("utf-8")
    require("Cross Reference Table" in map_data, "missing linker cross-reference table")
    table = map_data.split("Cross Reference Table", 1)[1]
    providers = {}
    for line in table.splitlines():
        fields = line.strip().split()
        if len(fields) == 2 and THREAD.search(fields[0]):
            address = context.address(fields[1].split("(", 1)[0])
            require(address in inputs, "thread map provider is not a sealed link input")
            providers[fields[0]] = {"root": address[0], "path": address[1], "identity": inputs[address]}
    require("pthread_create" in providers and "pthread_join" in providers
            and any(name.startswith("_ZNSt") for name in providers), "missing thread providers in link map")
    for name, imported in elf["thread_dynamic_imports"].items():
        if imported is not None and name in providers:
            require(Path(providers[name]["path"]).name == imported["provider"],
                    "dynamic thread version provider differs from the link map")
            provider = providers[name]
            actual = elf_evidence(context.local((provider["root"], provider["path"])),
                                  context.api, require_threads=False)
            require(name in actual["thread_definitions"], "thread provider does not define the imported symbol")
    # Trace must contain only the parsed sealed inputs, including archive member traces.
    trace = context.text(context.output / "link/final.stdout", context.api.MAX_LOG).decode("utf-8")
    traced = set()
    for line in trace.splitlines():
        if line.strip():
            address = context.address(line.strip().split("(", 1)[0])
            require(address in inputs, "unsealed/implicit linker input in trace")
            traced.add(address)
    require(traced == set(inputs), "linker input trace is incomplete")
    return providers


def run_link(context, command):
    api, output = context.api, context.output
    api.write_new(output / "link/final.rsp", context.parser._quote(command[1:]))
    raw_exit, failure = None, None
    with context.api.directory_fd(output / "link") as directory:
        stdout_fd = os.open("final.stdout", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                            0o600, dir_fd=directory)
        try:
            stderr_fd = os.open("final.stderr", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                0o600, dir_fd=directory)
        except BaseException:
            os.close(stdout_fd)
            raise
    with os.fdopen(stdout_fd, "wb") as stdout, os.fdopen(stderr_fd, "wb") as stderr:
        process = subprocess.Popen(
            [command[0], "@" + str(output / "link/final.rsp")],
            cwd=context.roots["ue"] / CWD, env=api.build_environment(),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        group = None
        context.group_absent = False
        try:
            group = api.capture_process_group(process)
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ, stdout)
                selector.register(process.stderr, selectors.EVENT_READ, stderr)
                while selector.get_map() or process.poll() is None:
                    context.budget()
                    for key, _ in selector.select(0.25):
                        block = os.read(key.fileobj.fileno(), 65536)
                        if not block:
                            selector.unregister(key.fileobj)
                        else:
                            require(key.data.tell() + len(block) <= api.MAX_LOG, "link log bound")
                            key.data.write(block)
                            key.data.flush()
                raw_exit = process.wait(timeout=max(0.001, context.deadline - time.monotonic()))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            failure = error
        finally:
            if group is not None:
                api.finish_process_group(process, group, deadline=context.deadline)
                context.group_absent = group["status"] == "ABSENT"
            raw_exit = process.returncode if type(process.returncode) is int else None
            process.stdout.close()
            process.stderr.close()
            api.write_json(output / "link/exit.json", {"kind": "final-link", "exit": raw_exit})
            require(context.group_absent, str(failure or "") + "; link process group absence unproven; "
                    "no mutation before removed-container host fallback")
    if failure is not None:
        raise failure
    require(raw_exit == 0, "real final-link exit " + str(raw_exit))


def preserve_partial(context):
    """Keep raw exit metadata; truncate only the fixed owned bulk replay outputs."""
    protected, count = 0, 0
    for name in ("selected", "private-ubt"):
        pending = [context.output / name] if (context.output / name).exists() else []
        while pending:
            path = pending.pop()
            with context.api.directory_fd(path) as directory, os.scandir(directory) as entries:
                for entry in entries:
                    count += 1
                    require(count <= context.api.MAX_ENTRIES, "partial protected file/directory count")
                    metadata = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(metadata.st_mode) and name == "private-ubt":
                        pending.append(path / entry.name)
                        continue
                    require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1
                            and metadata.st_uid == os.geteuid(), "unsafe partial protected output")
                    protected += metadata.st_size
    remaining = max(0, DERIVED_BYTES - protected - 2 * context.api.MAX_JSON)
    with context.api.directory_fd(context.output / "link") as directory:
        for name in ("exit.json", "final.rsp", "final.stdout", "final.stderr", "final.map", "final.elf"):
            try:
                metadata = os.stat(name, dir_fd=directory, follow_symlinks=False)
            except FileNotFoundError:
                continue
            require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1
                    and metadata.st_uid == os.geteuid(), "unsafe partial link output")
            if name == "exit.json":
                require(metadata.st_size <= context.api.MAX_JSON, "raw link exit metadata bound")
                raw = context.parser._json(context.api.read_bytes(context.output / "link" / name))
                require(set(raw) == {"kind", "exit"} and raw["kind"] == "final-link"
                        and type(raw["exit"]) is int, "invalid raw link exit")
                continue
            limit = context.api.MAX_LOG if name.endswith((".stdout", ".stderr", ".map")) \
                else TEXT if name.endswith(".rsp") else context.api.MAX_FILE
            keep = min(metadata.st_size, limit, remaining)
            remaining -= keep
            if keep < metadata.st_size:
                fd = os.open(name, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                try:
                    require(os.fstat(fd).st_ino == metadata.st_ino, "partial link output replaced")
                    os.ftruncate(fd, keep)
                finally:
                    os.close(fd)
    require(protected + 2 * context.api.MAX_JSON <= DERIVED_BYTES,
            "mandatory protected provenance/failure reserve exceeds shared derived budget")


def collect_final_link_evidence(roots, output, before, after, *, deadline, initial_free,
                                task_api, compile_evidence, tools, image_link_inputs=None):
    context = Context(roots, output, task_api, deadline=deadline, initial_free=initial_free,
                      image_link_inputs=image_link_inputs)
    require(context.roots == context.execution, "collection requires fixed task roots")
    require_compile_proof(compile_evidence)
    require(same(context.parser._json(context.text(
        context.output / "selected/compile-evidence.json")), compile_evidence), "retained compile proof mismatch")
    context.budget()
    with task_api.directory_fd(context.output) as directory:
        os.mkdir("link", mode=0o700, dir_fd=directory)
    try:
        key, command, parsed = final_response(context, before, after)
        check_receipt(context)
        require(same(context.hash(context.local(("carla", RECEIPT))), after[("carla", RECEIPT)]),
                "new target receipt hash differs from after inventory")
        original_elf = elf_evidence(context.local(("carla", BINARY)), task_api)
        tool = context.hash(context.local(("ue", SDK + "/bin/clang++")))
        require(tool == {key: tools["sdk_clang"][key] for key in ("bytes", "sha256")}, "clang tool identity")
        # Every known input is hashed immediately before and after the one replay.
        derived = [command[0], *derived_command(context, parsed[0])]
        run_link(context, derived)
        require(context.hash(context.local(("ue", SDK + "/bin/clang++"))) == tool, "link tool drift")
        for address, identity in parsed[2].items():
            require(context.hash(context.local(address)) == identity, "link input drift")
        binary = context.hash(context.local(("carla", BINARY)))
        require(binary == after[("carla", BINARY)]
                and context.hash(context.output / "link/final.elf") == binary,
                "replayed final ELF differs from the newly produced UBT ELF")
        require(elf_evidence(context.output / "link/final.elf", task_api) == original_elf, "ELF evidence drift")
        providers = resolution(context, parsed, original_elf)
        context.budget()
        value = {
            "schema_version": 1, "profile": PROFILE, "status": "FINAL_LINK_PASS_PARTIAL",
            "source_to_binary": "UNKNOWN", "full_action_binding": False,
            "thread_start_linkage": "RESOLVED_FINAL_LINK", "execution_roots": {
                name: str(path) for name, path in context.execution.items()},
            "execution_output": str(context.output), "cwd": str(context.execution["ue"] / CWD),
            "environment": task_api.build_environment(), "command": command, "derived_command": derived,
            "response": parsed[1], "inputs": [
                {"root": address[0], "path": address[1], "identity": identity}
                for address, identity in sorted(parsed[2].items())],
            "tools": tools, "products": {name: context.hash(context.output / "link" / name)
                                        for name in LINK_FILES},
            "elf": original_elf, "resolution": providers, "exit": 0,
            "compile_proof": context.hash(context.output / "selected/compile-evidence.json", task_api.MAX_JSON),
            "limits": LIMITS.copy(),
            "image_link_inputs": context.portable_image(),
            "private_tool": context.hash(context.output / "private-ubt/private-ubt.json", task_api.MAX_JSON),
            "preflight": step_audit(roots, task_api, deadline),
        }
        task_api.write_json(context.output / "link/link-evidence.json", value)
        descriptor = {"path": "link/link-evidence.json",
                      **context.hash(context.output / "link/link-evidence.json", task_api.MAX_JSON)}
        validate_final_link_evidence(output, roots, descriptor, before, after, task_api=task_api,
                                     compile_evidence=compile_evidence, tools=tools, image_link_inputs=image_link_inputs,
                                     deadline=deadline)
        return descriptor
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        if getattr(context, "group_absent", True) is not True \
                or getattr(task_api, "unproven_selected_groups", False):
            task_api.write_json(context.output / "link/link-incomplete.json", {
                "status": "FINAL_LINK_INCOMPLETE", "reason": str(error)[:4096],
                "retention": "DEFERRED_TO_REMOVED_CONTAINER_HOST"})
            raise ValueError(str(error) + "; FINAL_LINK_FAILURE_RETENTION_INCOMPLETE: writer group unconfirmed") from error
        with task_api.directory_fd(context.output / "link") as directory:
            try:
                os.unlink("link-evidence.json", dir_fd=directory)
            except FileNotFoundError:
                pass
        try:
            preserve_partial(context)
        except (OSError, ValueError) as retention_error:
            raise ValueError(f"{error}; FINAL_LINK_FAILURE_RETENTION_INCOMPLETE: {retention_error}") from error
        task_api.write_json(context.output / "link/link-incomplete.json", {
            "status": "FINAL_LINK_INCOMPLETE", "reason": str(error)[:4096]})
        raise


def validate_final_link_evidence(output, roots, descriptor, before, after, *,
                                 task_api, compile_evidence, tools, image_link_inputs=None, deadline=None):
    context = Context(roots, output, task_api, image_link_inputs=image_link_inputs, deadline=deadline)
    require_compile_proof(compile_evidence)
    require(same(context.parser._json(context.text(
        context.output / "selected/compile-evidence.json")), compile_evidence), "retained compile proof mismatch")
    require(type(descriptor) is dict and set(descriptor) == {"path", "bytes", "sha256"}
            and descriptor["path"] == "link/link-evidence.json", "final link descriptor")
    require(same(context.hash(context.output / descriptor["path"], task_api.MAX_JSON),
                 {key: descriptor[key] for key in ("bytes", "sha256")}), "final link proof hash")
    value = context.parser._json(context.text(context.output / descriptor["path"], task_api.MAX_JSON))
    require(type(value) is dict and set(value) == TOP, "final link proof fields")
    require(same(value["private_tool"], context.hash(
        context.output / "private-ubt/private-ubt.json", task_api.MAX_JSON))
        and same(value["preflight"], step_audit(
            roots, task_api, deadline if deadline is not None else time.monotonic() + 1800)),
        "private tool or descriptor audit changed")
    require(same(value["image_link_inputs"], context.portable_image()), "independent image link archive binding")
    require(same({key: value[key] for key in ("schema_version", "profile", "status", "exit",
                                           "source_to_binary", "full_action_binding", "thread_start_linkage",
                                           "environment", "limits", "tools")}, {
        "schema_version": 1, "profile": PROFILE, "status": "FINAL_LINK_PASS_PARTIAL", "exit": 0,
        "source_to_binary": "UNKNOWN", "full_action_binding": False, "thread_start_linkage": "RESOLVED_FINAL_LINK",
        "environment": task_api.build_environment(), "limits": LIMITS.copy(), "tools": tools,
    }), "final link status/tool/environment identity")
    require(value["execution_roots"] == {key: str(path) for key, path in context.execution.items()}
            and value["cwd"] == str(context.execution["ue"] / CWD), "fixed final link execution roots/cwd")
    _, command, parsed = final_response(context, before, after)
    require(context.hash(context.local(("ue", SDK + "/bin/clang++"))) ==
            {key: tools["sdk_clang"][key] for key in ("bytes", "sha256")}, "host link tool identity changed")
    expected_output = Path("/output") if str(context.execution["ue"]) == "/workspace/unreal-engine" \
        else context.output
    require(value["execution_output"] == str(expected_output), "fixed final link execution output")
    derived = [command[0], *derived_command(context, parsed[0])]
    derived = [item.replace(str(context.output / "link"), str(expected_output / "link")) for item in derived]
    require(value["command"] == command and value["derived_command"] == derived
            and same(value["response"], parsed[1])
            and same(value["inputs"], [
                {"root": key[0], "path": key[1], "identity": identity}
                for key, identity in sorted(parsed[2].items())]), "final link argv/response/input binding")
    require(context.parser._tokens(context.text(context.output / "link/final.rsp")) == derived[1:],
            "derived final response differs from reconstructed argv")
    context.budget()
    require(set(value["products"]) == set(LINK_FILES), "final link products")
    with task_api.directory_fd(context.output / "link") as directory:
        require(set(os.listdir(directory)) == set(LINK_FILES) | {"link-evidence.json"}, "unsealed link output")
    for name, identity in value["products"].items():
        require(same(context.hash(context.output / "link" / name), identity), "retained link product changed")
    require(same(context.parser._json(context.text(context.output / "link/exit.json")),
                 {"kind": "final-link", "exit": 0}), "raw final link exit")
    check_receipt(context)
    require(same(context.hash(context.local(("carla", RECEIPT))), after[("carla", RECEIPT)]),
            "new target receipt hash differs from after inventory")
    require(context.hash(context.local(("carla", BINARY))) == after[("carla", BINARY)]
            == value["products"]["final.elf"], "new UBT/replay ELF binding")
    require(same(value["elf"], elf_evidence(context.local(("carla", BINARY)), task_api))
            and same(value["resolution"], resolution(context, parsed, value["elf"])), "ELF/symbol/provider proof")
    require(context.hash(context.output / "selected/compile-evidence.json", task_api.MAX_JSON) ==
            value["compile_proof"], "compile proof seal changed")
    return value
