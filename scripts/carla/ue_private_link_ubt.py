"""Fixed private UBT source proposal and offline bootstrap; no CLI or import-time I/O."""

from __future__ import annotations

from contextlib import ExitStack
import base64
import difflib
import hashlib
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
import xml.etree.ElementTree as ET
import zlib


PROFILE = "ue-gbh-compile-link-20261205"
SOURCE_COMMIT = "5502950e1644fc3863fbd7274150d36c7ff3523c"
CATALOG_NAME = "private-link-ubt-20261205.json"
PATCH_NAME = "ue-private-link-ubt-20261205.patch"
PRIVATE = Path("/output/private-ubt")
EXECUTION_OUTPUT = Path("/output")
PRIVATE_DLL = PRIVATE / "bin/UnrealBuildTool.dll"
PROJECT = "Engine/Source/Programs/UnrealBuildTool/UnrealBuildTool.csproj"
LINUX = "Engine/Source/Programs/UnrealBuildTool/Platform/Linux/LinuxToolChain.cs"
TARGET = "Engine/Source/Programs/UnrealBuildTool/Configuration/UEBuildTarget.cs"
ROOT_SOURCE = "Engine/Source/Programs/Shared/EpicGames.Build/Unreal.cs"
PATHS = (LINUX, TARGET, ROOT_SOURCE)
PROGRAMS = Path("Engine/Source/Programs")
MAX_SOURCE = 128 * 1024**2
MAX_FILES = 20000
MAX_PROJECTS = 512
OUTPUT = "Engine/Binaries/DotNET/UnrealBuildTool"
MAX_DERIVED = 16 * 1024**3
CATALOG_IDENTITY = {"bytes": 1614, "sha256": "d4ee6d2da98ec2edd69c5ba80a151e09124de92f386207f683ce63a16128e0e1"}
ASSET_RESEARCH_BYTES = 4 * 1024**2
ASSET_RESEARCH_FILES = 256
ASSET_PACKAGE_FILES = 32768
ASSET_UNION_NAME = "private-link-ubt-assets-20261205.json"
ASSET_UNION_IDENTITY = {
    "bytes": 824466, "sha256": "35ad8f17e6367c4c482382e0f7ddaeae1624ee811504345ad511de733ac7e082"}
PACKAGE_METADATA_ROOT = PurePosixPath("/root/.nuget/packages")
PACKAGE_METADATA_FILES = (
    "grpc.tools/2.59.0/build/Grpc.Tools.props",
    "grpc.tools/2.59.0/build/Grpc.Tools.targets",
    "microsoft.build.locator/1.7.8/build/Microsoft.Build.Locator.props",
    "microsoft.build.locator/1.7.8/build/Microsoft.Build.Locator.targets",
    "microsoft.codeanalysis.analyzers/3.3.4/buildTransitive/Microsoft.CodeAnalysis.Analyzers.props",
    "microsoft.codeanalysis.analyzers/3.3.4/buildTransitive/Microsoft.CodeAnalysis.Analyzers.targets",
    "microsoft.extensions.configuration.binder/8.0.2/buildTransitive/netstandard2.0/"
    "Microsoft.Extensions.Configuration.Binder.targets",
    "microsoft.extensions.logging.abstractions/8.0.0/buildTransitive/net6.0/"
    "Microsoft.Extensions.Logging.Abstractions.targets",
    "microsoft.extensions.logging.abstractions/8.0.2/buildTransitive/net6.0/"
    "Microsoft.Extensions.Logging.Abstractions.targets",
    "microsoft.extensions.options/8.0.2/buildTransitive/net6.0/Microsoft.Extensions.Options.targets",
    "microsoft.visualstudio.setup.configuration.interop/3.11.2177/build/"
    "Microsoft.VisualStudio.Setup.Configuration.Interop.targets",
    "microsoft.visualstudio.threading.analyzers/17.11.20/build/"
    "Microsoft.VisualStudio.Threading.Analyzers.targets",
    "sqlitepclraw.lib.e_sqlite3/2.1.6/buildTransitive/net8.0/SQLitePCLRaw.lib.e_sqlite3.targets",
    "system.text.json/8.0.5/buildTransitive/net6.0/System.Text.Json.targets",
)
PACKAGE_METADATA_COPY = "private-ubt-package-metadata"
PACKAGE_METADATA_MANIFEST = "private-ubt-package-metadata.json"
PACKAGE_METADATA_MAX_FILE = 64 * 1024
PACKAGE_METADATA_MAX_BYTES = 1024**2
PACKAGE_PARENT_MANIFEST = "private-ubt-package-parents.json"
PARENT_RAW_MAX = 16 * 1024
PARENT_STAT_MAX = 8 * 1024
IMAGE_ID = "sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064"
FAILED_PRIVATE_PROVENANCE = "failed-private-ubt-provenance.json"


def require(condition, reason):
    if not condition:
        raise ValueError("PRIVATE_UBT_INCOMPLETE: " + reason)


def strict_json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate JSON field")
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=pairs,
                      parse_constant=lambda value: require(False, "nonfinite JSON value"))


def same(one, two):
    return type(one) is type(two) and (
        set(one) == set(two) and all(same(one[key], two[key]) for key in one) if type(one) is dict else
        len(one) == len(two) and all(same(a, b) for a, b in zip(one, two)) if type(one) is list else one == two)


def identity(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def metadata_paths():
    return tuple(str(PACKAGE_METADATA_ROOT / name) for name in PACKAGE_METADATA_FILES)


def metadata_parent_paths():
    return tuple(sorted({str(parent) for name in metadata_paths()
                         for parent in PurePosixPath(name).parents if str(parent) != "/"}))


def parent_head_request(identifier, index):
    require(type(identifier) is str and re.fullmatch(r"[0-9a-f]{64}", identifier),
            "parent HEAD controlled full container ID")
    require(type(index) is int and 0 <= index < len(metadata_parent_paths()), "parent HEAD fixed index")
    path = metadata_parent_paths()[index]
    # Every whitelist character is already an HTTP-safe ASCII path character.
    require(re.fullmatch(r"/[A-Za-z0-9_./-]+", path) and not path.endswith(("/", "/.")),
            "parent HEAD canonical path")
    return (f"HEAD /containers/{identifier}/archive?path={path} HTTP/1.1\r\n"
            "Host: docker\r\nConnection: close\r\n\r\n").encode("ascii")


def parse_parent_head(identifier, index, request, response):
    require(request == parent_head_request(identifier, index), "parent HEAD request injection/drift")
    require(type(response) is bytes and len(response) <= PARENT_RAW_MAX
            and response.endswith(b"\r\n\r\n"), "parent HEAD raw header/body bound")
    lines = response[:-4].split(b"\r\n")
    require(lines and lines[0] == b"HTTP/1.1 200 OK" and len(lines) <= 100,
            "parent HEAD requires direct HTTP 200")
    headers = {}
    for line in lines[1:]:
        name, separator, value = line.partition(b":")
        require(separator and re.fullmatch(rb"[A-Za-z0-9-]+", name)
                and name.lower() not in headers
                and all(character == 9 or 32 <= character < 127 for character in value),
                "parent HEAD duplicate/invalid header")
        headers[name.lower()] = value.strip()
    require(b"transfer-encoding" not in headers and headers.get(b"content-length", b"0") == b"0"
            and b"location" not in headers, "parent HEAD body/chunk/redirect unsupported")
    # This is a narrow reviewed semantic cohort, not trust in arbitrary Docker
    # server versions or an attestation against a privileged daemon adversary.
    require(headers.get(b"server") == b"Docker/27.5.1 (linux)"
            and headers.get(b"api-version") in (b"1.44", b"1.45", b"1.46", b"1.47"),
            "unknown daemon parent-Lstat semantics/server API cohort")
    encoded = headers.get(b"x-docker-container-path-stat", b"")
    require(len(encoded) <= 4 * ((PARENT_STAT_MAX + 2) // 3), "parent HEAD encoded stat byte bound")
    try:
        decoded = base64.b64decode(encoded, validate=True)
    except ValueError as error:
        raise ValueError("PRIVATE_UBT_INCOMPLETE: parent HEAD invalid stat base64") from error
    require(len(decoded) <= PARENT_STAT_MAX, "parent HEAD decoded stat byte bound")
    require(base64.b64encode(decoded) == encoded, "parent HEAD noncanonical stat base64")
    value = strict_json(decoded)
    require(type(value) is dict and set(value) == {"name", "size", "mode", "mtime", "linkTarget"},
            "parent HEAD stat fields")
    path = metadata_parent_paths()[index]
    require(value["name"] == PurePosixPath(path).name and type(value["size"]) is int
            and 0 <= value["size"] <= 2**63 - 1 and type(value["mode"]) is int
            and 0 <= value["mode"] < 2**32 and value["mode"] & (1 << 31) != 0
            and value["mode"] & ~((1 << 31) | 0o777) == 0
            and type(value["linkTarget"]) is str and value["linkTarget"] == ""
            and type(value["mtime"]) is str and len(value["mtime"]) <= 128
            and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+(?:Z|[+-][0-9]{2}:[0-9]{2})",
                             value["mtime"]), "parent HEAD is not a supported ordinary directory stat")
    return {"path": path, "request": base64.b64encode(request).decode("ascii"),
            "response": base64.b64encode(response).decode("ascii"), "stat": value,
            "daemon": {"server": headers[b"server"].decode("ascii"),
                       "api_version": headers[b"api-version"].decode("ascii")}}


def validate_parent_evidence(data, identifier):
    value = strict_json(data)
    require(type(value) is dict and set(value) == {
        "schema_version", "profile", "image_id", "container_id", "source_root", "before", "after"}
        and type(value["schema_version"]) is int and value["schema_version"] == 1
        and value["profile"] == PROFILE and value["image_id"] == IMAGE_ID
        and value["container_id"] == identifier and value["source_root"] == str(PACKAGE_METADATA_ROOT),
        "parent evidence identity/schema")
    for phase in ("before", "after"):
        rows = value[phase]
        require(type(rows) is list and len(rows) == len(metadata_parent_paths()), "parent HEAD complete set")
        for index, row in enumerate(rows):
            require(type(row) is dict and set(row) == {"path", "request", "response", "stat", "daemon"}
                    and type(row["request"]) is str and type(row["response"]) is str,
                    "parent HEAD retained record schema")
            require(len(row["request"]) <= 4096 and len(row["response"]) <= 4 * ((PARENT_RAW_MAX + 2) // 3),
                    "parent retained base64 bound")
            request = base64.b64decode(row["request"], validate=True)
            response = base64.b64decode(row["response"], validate=True)
            require(same(row, parse_parent_head(identifier, index, request, response)),
                    "parent retained raw bytes disagree with parsed record")
            if phase == "after":
                require(same(row["stat"], value["before"][index]["stat"])
                        and same(row["daemon"], value["before"][index]["daemon"]),
                        "parent directory metadata/daemon changed")
    return value


def metadata_cohort(data):
    require(same(identity(data), ASSET_UNION_IDENTITY), "declared metadata cohort/report bytes changed")
    union = strict_json(data)
    require(union.get("build_authorized") is False
            and union.get("status") == "DECLARED_ASSET_UNION_INCOMPLETE", "declaration is not execution authority")
    imports = {row["value"] for row in union["diagnostics"] if row["kind"] == "UNREAD_PACKAGE_IMPORT"}
    require(imports == set(PACKAGE_METADATA_FILES) and len(imports) == 14,
            "fixed fourteen metadata imports changed")
    return metadata_paths()


def inspect_metadata_document(data, index):
    """Inspect a copied XML declaration; never evaluate or return executable input."""
    require(type(index) is int and 0 <= index < len(PACKAGE_METADATA_FILES), "fixed metadata index")
    require(type(data) is bytes and len(data) <= PACKAGE_METADATA_MAX_FILE, "metadata XML byte bound")
    try:
        text = data.decode("utf-8-sig", "strict")
    except UnicodeError as error:
        raise ValueError("PRIVATE_UBT_INCOMPLETE: metadata XML requires UTF-8") from error
    require("<!DOCTYPE" not in text.upper() and "<!ENTITY" not in text.upper(),
            "metadata XML DTD/entity is forbidden")
    require(not re.search(r"\$\(\s*\[|::", text), "metadata XML property function is forbidden")
    value = ET.fromstring(text)
    require(value.tag.rsplit("}", 1)[-1] == "Project", "metadata XML Project root")
    source = PACKAGE_METADATA_ROOT / PACKAGE_METADATA_FILES[index]
    imports, nodes = [], 0
    containers = {"Project", "PropertyGroup", "ItemGroup", "ImportGroup", "Choose", "When", "Otherwise"}
    for node in value.iter():
        nodes += 1
        require(nodes <= 2048, "metadata XML node bound")
        tag = node.tag.rsplit("}", 1)[-1]
        require(tag not in ("Exec", "UsingTask", "Target", "CallTarget", "MSBuild"),
                "metadata XML executable task/target is forbidden")
        if tag == "Import":
            operand = node.attrib.get("Project", "")
            if operand.startswith("$(NuGetPackageRoot)"):
                operand = str(PACKAGE_METADATA_ROOT) + "/" + operand[len("$(NuGetPackageRoot)"):]
            else:
                require("$" not in operand and "%" not in operand and "*" not in operand
                        and ";" not in operand, "unknown metadata import property/glob")
                if not PurePosixPath(operand.replace("\\", "/")).is_absolute():
                    operand = os.path.normpath(str(source.parent / operand.replace("\\", "/")))
            require(operand in metadata_paths(), "metadata import requires a new reviewed cohort: " + operand)
            imports.append(operand)
        elif tag not in containers:
            # These values are retained for research, not interpreted as
            # MSBuild properties/items. Unknown evaluation remains incomplete.
            require(not list(node) and not node.attrib and "$" not in (node.text or "")
                    and "%" not in (node.text or ""), "unknown metadata property/item evaluation")
        require(all("$(" not in operand and "%(" not in operand
                    for key, operand in node.attrib.items()
                    if tag != "Import" or key != "Project"), "unknown metadata XML condition/property")
    return {"path": str(source), "identity": identity(data), "imports": sorted(set(imports)),
            "status": "DECLARATIVE_METADATA_ONLY", "build_authorized": False}


def metadata_file_seal(root, api, *, deadline):
    """Bound a private complete file map and detect observed namespace drift."""
    root = Path(root)
    require(root.is_absolute() and ".." not in root.parts, "metadata copy root")
    wanted = set(PACKAGE_METADATA_FILES)
    directories = {str(parent) for name in wanted for parent in PurePosixPath(name).parents
                   if str(parent) != "."}
    result, directory_records, file_records, count, total = {}, [], [], 0, 0
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC

    def tick():
        require(time.monotonic() < deadline, "metadata complete seal deadline")

    def describe(value, tree=True):
        return tuple(getattr(value, name) for name in (
            "st_dev", "st_ino", "st_mode", "st_uid", "st_gid")) + (
                tuple(getattr(value, name) for name in ("st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns"))
                if tree else ())

    with ExitStack() as stack:
        def pin(fd, parent, name, tree):
            stack.callback(os.close, fd)
            value = os.fstat(fd)
            require(not tree or value.st_uid == os.geteuid() and value.st_mode & 0o022 == 0,
                    "metadata copy directory is not private")
            directory_records.append((fd, parent, name, tree, describe(value, tree)))
            return fd
        parent = pin(os.open("/", flags), None, "/", False)
        path = Path("/")
        for name in root.parts[1:]:
            tick()
            path /= name
            parent = pin(os.open(name, flags, dir_fd=parent), parent, name, path == root)
        pending = [(root, parent)]
        while pending:
            current, directory = pending.pop()
            with os.scandir(directory) as entries:
                for entry in entries:
                    tick()
                    count += 1
                    require(count <= len(wanted) + len(directories), "metadata file/directory count bound")
                    relative = (current / entry.name).relative_to(root).as_posix()
                    value = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(value.st_mode):
                        require(relative in directories, "unlisted metadata directory")
                        child = pin(os.open(entry.name, flags, dir_fd=directory), directory, entry.name, True)
                        require(describe(os.fstat(child)) == describe(value), "metadata queued directory changed")
                        pending.append((current / entry.name, child))
                    else:
                        require(relative in wanted and stat.S_ISREG(value.st_mode)
                                and value.st_nlink == 1 and value.st_uid == os.geteuid()
                                and value.st_mode & 0o022 == 0, "unlisted/unsafe metadata file")
                        total += value.st_size
                        require(value.st_size <= PACKAGE_METADATA_MAX_FILE
                                and total <= PACKAGE_METADATA_MAX_BYTES, "metadata copied byte bound")
                        result[str(PACKAGE_METADATA_ROOT / relative)] = api.file_identity(
                            current / entry.name, PACKAGE_METADATA_MAX_FILE, deadline=deadline)
                        file_records.append((directory, entry.name, describe(value)))
        require(set(result) == set(metadata_paths()), "metadata copied file set incomplete")
        for directory, name, expected in file_records:
            tick()
            require(describe(os.stat(name, dir_fd=directory, follow_symlinks=False)) == expected,
                    "metadata file changed during other-file hashing")
        for fd, directory, name, tree, expected in directory_records:
            tick()
            linked = os.stat(name, dir_fd=directory, follow_symlinks=False) \
                if directory is not None else os.stat("/", follow_symlinks=False)
            require(describe(os.fstat(fd), tree) == expected and describe(linked, tree) == expected,
                    "metadata directory changed during complete seal")
    return dict(sorted(result.items()))


def validate_metadata_manifest(data, files):
    """Validate the portable copy receipt, without asserting image /root access."""
    value = strict_json(data)
    fields = {"schema_version", "profile", "status", "declaration", "image_id", "container_id",
              "source_root", "inspections", "files", "parent_evidence"}
    require(type(value) is dict and set(value) == fields and type(value["schema_version"]) is int
            and value["schema_version"] == 1 and value["profile"] == PROFILE
            and value["status"] == "METADATA_COPIED_UNEVALUATED"
            and same(value["declaration"], ASSET_UNION_IDENTITY)
            and value["image_id"] == IMAGE_ID
            and type(value["container_id"]) is str and re.fullmatch(r"[0-9a-f]{64}", value["container_id"])
            and value["source_root"] == str(PACKAGE_METADATA_ROOT), "metadata portable manifest identity")
    require(type(value["inspections"]) is dict and set(value["inspections"]) == {"before", "after"},
            "metadata inspection seals")
    require(type(value["parent_evidence"]) is dict
            and set(value["parent_evidence"]) == {"path", "bytes", "sha256"}
            and value["parent_evidence"]["path"] == PACKAGE_PARENT_MANIFEST, "parent evidence descriptor")
    for expected in [*value["inspections"].values(),
                     {key: value["parent_evidence"][key] for key in ("bytes", "sha256")}]:
        require(type(expected) is dict and set(expected) == {"bytes", "sha256"}
                and type(expected["bytes"]) is int and 0 < expected["bytes"] <= 4 * 1024**2
                and type(expected["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", expected["sha256"]),
                "metadata inspection identity types/bounds")
    require(same(value["files"], [
        {"source_path": source, "relative_path": source[len(str(PACKAGE_METADATA_ROOT)) + 1:],
         **files[source]} for source in sorted(files)]) and set(files) == set(metadata_paths()),
        "metadata manifest complete sorted file seals")
    return value


def load_copied_metadata(input_dir, api, *, deadline):
    data = api.read_bytes(input_dir / PACKAGE_METADATA_MANIFEST, api.MAX_JSON)
    files = metadata_file_seal(input_dir / PACKAGE_METADATA_COPY, api, deadline=deadline)
    value = validate_metadata_manifest(data, files)
    parent_data = api.read_bytes(input_dir / PACKAGE_PARENT_MANIFEST, api.MAX_JSON)
    require(same(identity(parent_data), {key: value["parent_evidence"][key] for key in ("bytes", "sha256")}),
            "metadata parent evidence source/copy bytes changed")
    validate_parent_evidence(parent_data, value["container_id"])
    # The task binds the host copy receipt only. The host separately validates
    # its retained container/source inspection bytes; the task never reads /root.
    return {"manifest": identity(data), "portable": value}


def splice(data, start, end, replacement):
    require(data.count(start) == 1 and data.count(end) == 1, "fixed source anchors missing/duplicate")
    first, last = data.index(start), data.index(end)
    require(first < last, "fixed source anchor order")
    return data[:first] + replacement + data[last:]


def proposed_sources(base):
    require(set(base) == set(PATHS), "fixed private source set")
    linux = base[LINUX]
    old = b"--unresolved-symbols=ignore-in-shared-libs"
    require(linux.count(old) == 2, "fixed unresolved-symbol guard count")
    linux = linux.replace(old, b"--unresolved-symbols=report-all")
    guard = b"\t\t\tDebug.Assert(!bBuildImportLibraryOnly);\n"
    require(linux.count(guard) == 1, "fixed LinkFiles guard")
    linux = linux.replace(guard, guard + (
        b"\t\t\tif (LinkEnvironment.bIsBuildingDLL || LinkEnvironment.bIsBuildingLibrary ||\n"
        b"\t\t\t\tbBuildImportLibraryOnly || LinkEnvironment.bIgnoreUnresolvedSymbols)\n"
        b"\t\t\t{\n"
        b'\t\t\t\tthrow new BuildException("Private final-link UBT accepts only strict executables.");\n'
        b"\t\t\t}\n"), 1)
    direct = (
        b"\t\t\tbool bUseCmdExe = false;\n"
        b"\t\t\tFileReference ShellBinary = BuildHostPlatform.Current.Shell;\n"
        b'\t\t\tstring ExecuteSwitch = "";\n'
        b'\t\t\tstring ClangPrefix = "\\\"" + Info.Clang + "\\\"";\n'
        b"\t\t\tif (!LinkCommandString.StartsWith(ClangPrefix, StringComparison.Ordinal))\n"
        b"\t\t\t{\n"
        b'\t\t\t\tthrow new BuildException("Private final linker prefix mismatch.");\n'
        b"\t\t\t}\n"
        b"\t\t\tstring[] DriverArguments = CommandLineArguments.Split(LinkCommandString.Substring(ClangPrefix.Length));\n"
        b'\t\t\tFileReference DriverResponse = new FileReference(ResponseFileName.FullName + ".driver.rsp");\n'
        b"\t\t\tFileItem DriverResponseItem = Graph.CreateIntermediateTextFile(DriverResponse,\n"
        b'\t\t\t\tDriverArguments.Select(Argument => "\\\"" + Argument.Replace("\\\\", "\\\\\\\\").Replace("\\\"", "\\\\\\\"") + "\\\""));\n'
        b"\t\t\tLinkAction.PrerequisiteItems.Add(DriverResponseItem);\n"
        b"\t\t\tLinkAction.CommandPath = Info.Clang;\n"
        b'\t\t\tLinkAction.CommandArguments = "@\\\"" + DriverResponse.FullName + "\\\"";\n\n')
    linux = splice(linux,
                   b"\n\t\t\tbool bUseCmdExe = BuildHostPlatform.Current.ShellType == ShellType.Cmd;\n",
                   b"\t\t\t// prepare a linker script\n", b"\n" + direct)
    target = splice(
        base[TARGET], b"\t\tprivate FileReference[] CreatePostBuildScripts()\n",
        b"\t\t/// <summary>\n\t\t/// Adds custom build steps from the given JSON object",
        b"\t\tprivate FileReference[] CreatePostBuildScripts()\n\t\t{\n"
        b"\t\t\treturn Array.Empty<FileReference>();\n\t\t}\n\n")
    fixed_root = (
        b"\t\tprivate static DirectoryReference FindRootDirectory()\n\t\t{\n"
        b'\t\t\tDirectoryReference Root = new DirectoryReference("/workspace/unreal-engine");\n'
        b'\t\t\tif (Environment.GetCommandLineArgs().Any(Argument => Argument.StartsWith("-rootdirectory=", StringComparison.OrdinalIgnoreCase)))\n'
        b"\t\t\t{\n"
        b'\t\t\t\tthrow new Exception("Private UBT does not accept root overrides.");\n'
        b"\t\t\t}\n"
        b'\t\t\tif (!FileReference.Exists(FileReference.Combine(Root, "Engine", "Build", "Build.version")))\n'
        b"\t\t\t{\n"
        b'\t\t\t\tthrow new Exception("Private UBT fixed snapshot Build.version is missing.");\n'
        b"\t\t\t}\n\t\t\treturn Root;\n\t\t}\n\n")
    root = splice(base[ROOT_SOURCE],
                  b"\t\tprivate static DirectoryReference FindRootDirectory()\n",
                  b"\t\tprivate static FileReference FindUnrealBuildToolDll()\n", fixed_root)
    root = splice(root, b"\t\tprivate static FileReference FindUnrealBuildToolDll()\n",
                  b'\t\tstatic private string DotnetVersionDirectory = "8.0.300";',
                  b"\t\tprivate static FileReference FindUnrealBuildToolDll()\n\t\t{\n"
                  b'\t\t\tFileReference Dll = new FileReference("/output/private-ubt/bin/UnrealBuildTool.dll");\n'
                  b"\t\t\tif (!FileReference.Exists(Dll))\n\t\t\t{\n"
                  b'\t\t\t\tthrow new Exception("Private UBT sealed DLL is missing.");\n'
                  b"\t\t\t}\n\t\t\treturn Dll;\n\t\t}\n\n")
    return {LINUX: linux, TARGET: target, ROOT_SOURCE: root}


def source_patch(base, treated):
    """Standard Git binary delta records; the artifact is directly git-applicable."""
    require(set(base) == set(treated) == set(PATHS), "fixed binary patch source set")
    def varint(value):
        data = bytearray()
        while value >= 128:
            data.append((value & 127) | 128)
            value >>= 7
        return bytes(data + bytes([value]))
    def delta(one, two):
        left, right = one.splitlines(keepends=True), two.splitlines(keepends=True)
        offsets = [0]
        for line in left:
            offsets.append(offsets[-1] + len(line))
        result = bytearray(varint(len(one)) + varint(len(two)))
        def insert(data):
            for start in range(0, len(data), 127):
                block = data[start:start + 127]
                result.append(len(block))
                result.extend(block)
        def copy(offset, size):
            while size:
                take = min(size, 0xffffff)
                command, operands = 128, bytearray()
                for index in range(4):
                    value = (offset >> (8 * index)) & 255
                    if value:
                        command |= 1 << index
                        operands.append(value)
                for index in range(3):
                    value = (take >> (8 * index)) & 255
                    if value:
                        command |= 1 << (4 + index)
                        operands.append(value)
                result.append(command)
                result.extend(operands)
                offset, size = offset + take, size - take
        # Operates only on the three already-pinned small source blobs.
        for tag, first, last, start, end in difflib.SequenceMatcher(
                None, left, right, autojunk=False).get_opcodes():
            if tag == "equal":
                copy(offsets[first], offsets[last] - offsets[first])
            elif tag in ("replace", "insert"):
                insert(b"".join(right[start:end]))
        compressed = zlib.compress(bytes(result))
        lines = []
        for start in range(0, len(compressed), 52):
            block = compressed[start:start + 52]
            marker = 64 + len(block) if len(block) <= 26 else 70 + len(block)
            lines.append(bytes([marker]) + base64.b85encode(block, pad=True) + b"\n")
        return b"delta " + str(len(result)).encode() + b"\n" + b"".join(lines) + b"\n"
    def blob(data):
        return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    return b"".join(
        (f"diff --git a/{path} b/{path}\nindex {blob(base[path])}..{blob(treated[path])} 100644\n"
         "GIT binary patch\n").encode() + delta(base[path], treated[path]) + delta(treated[path], base[path])
        for path in PATHS) + b"# Fixed private UBT source proposal; no runtime execution permission.\n"


def fixed_command():
    return [
        "/usr/share/dotnet/dotnet", "build", str(PRIVATE / "source" / PROJECT),
        "--no-restore", "--configuration", "Development", "--maxcpucount:2", "--nologo",
    ]


def catalog_input(path, api):
    data = api.read_bytes(path, api.MAX_JSON)
    require(same(identity(data), CATALOG_IDENTITY), "frozen private catalog bytes changed")
    value = strict_json(data)
    require(type(value) is dict and set(value) == {"schema_version", "profile", "source_commit", "changes", "patch"},
            "private catalog fields")
    require(type(value["schema_version"]) is int and value["schema_version"] == 1
            and value["profile"] == PROFILE and value["source_commit"] == SOURCE_COMMIT
            and [row["path"] for row in value["changes"]] == list(PATHS), "private catalog identity")
    return value


def mkdir_private(path, api):
    missing, current = [], path
    while not current.exists():
        missing.append(current)
        current = current.parent
    with api.directory_fd(current):
        pass
    for child in reversed(missing):
        with api.directory_fd(child.parent) as directory:
            os.mkdir(child.name, mode=0o700, dir_fd=directory)
    with api.directory_fd(path) as directory:
        metadata = os.fstat(directory)
        require(metadata.st_uid == os.geteuid() and metadata.st_mode & 0o022 == 0, "private directory mode")


def derived_budget(output, api, deadline=None, *, reserve_json=True, enforce=True):
    total, count = 0, 0
    for name in ("selected", "link", "private-ubt"):
        root = output / name
        if not root.exists():
            continue
        pending = [root]
        while pending:
            current = pending.pop()
            with api.directory_fd(current) as directory:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        count += 1
                        if hasattr(api, "cleanup_entry_remaining"):
                            api.cleanup_entry_remaining -= 1
                            require(api.cleanup_entry_remaining >= 0, "shared cleanup traversal allowance")
                        require(deadline is None or time.monotonic() < deadline, "shared total deadline")
                        require(count <= api.MAX_ENTRIES, "shared derived entry bound")
                        metadata = entry.stat(follow_symlinks=False)
                        if stat.S_ISDIR(metadata.st_mode):
                            pending.append(current / entry.name)
                        else:
                            require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1
                                    and metadata.st_uid == os.geteuid(), "unsafe derived output")
                            limit = api.MAX_LOG if entry.name.endswith((".stdout", ".stderr", ".map")) \
                                else api.MAX_JSON if entry.name.endswith((".json", ".rsp", ".response")) \
                                else api.MAX_FILE
                            require(not enforce or metadata.st_size <= limit, "derived file/log bound")
                            total += metadata.st_size
                            require(not enforce or total + (2 * api.MAX_JSON if reserve_json else 0) <= MAX_DERIVED,
                                    "shared 16 GiB derived bound")
    return total


def failure_private_map(value):
    """Validate only fixed layout membership; this does not verify prior success."""
    require(type(value) is dict and value.get("profile") == PROFILE and value.get("source_commit") == SOURCE_COMMIT
            and value.get("status") == "PRIVATE_UBT_BUILT" and type(value.get("schema_version")) is int
            and value["schema_version"] == 1 and type(value.get("source_inputs")) is dict
            and type(value["source_inputs"].get("files")) is dict and type(value.get("outputs")) is dict,
            "failed private provenance map schema")
    source_files, outputs = value["source_inputs"]["files"], value["outputs"]
    require(0 < len(source_files) <= MAX_FILES and 0 < len(outputs) <= 512, "failed private map count")
    for relative, expected in [*source_files.items(), *outputs.items()]:
        require(type(relative) is str and relative == str(PurePosixPath(relative))
                and not PurePosixPath(relative).is_absolute() and all(
                    part not in ("", ".", "..") for part in relative.split("/"))
                and "\\" not in relative and "\0" not in relative, "failed private map canonical path")
        require(type(expected) is dict and set(expected) == {"bytes", "sha256"}
                and type(expected["bytes"]) is int and 0 <= expected["bytes"] <= 8 * 1024**3
                and type(expected["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", expected["sha256"]),
                "failed private map content identity")
    require(all(PurePosixPath(name).is_relative_to(PurePosixPath(PROGRAMS))
                or name == "Engine/Build/Build.version" for name in source_files),
            "failed private map source outside fixed layout")
    require(all(PurePosixPath(name).name == name and name.endswith(
        (".dll", ".deps.json", ".runtimeconfig.json", ".pdb", ".xml")) for name in outputs),
        "failed private map output outside fixed bin/generated layout")
    require(sum(row["bytes"] for row in source_files.values()) <= MAX_SOURCE,
            "failed private map source byte bound")
    return value


def retain_failed_products(output, api, *, sealed_private=False, sealed_selected=False, private_proof=None,
                           deadline=None):
    """After group cleanup, bound all three trees while keeping stage provenance."""
    output = Path(output)
    deadline = min(time.monotonic() + 120, deadline) if deadline is not None else time.monotonic() + 120
    require(time.monotonic() < deadline, "no remaining failure retention time allowance")
    if not hasattr(api, "cleanup_entry_remaining"):
        api.cleanup_entry_remaining = api.MAX_ENTRIES
    require(api.cleanup_entry_remaining > 0, "no remaining shared cleanup traversal allowance")
    entries, directories, count = [], [], 0
    protected = {"private-ubt": sealed_private, "selected": sealed_selected, "link": False}
    seals = {"private-ubt": "private-ubt.json", "selected": "compile-evidence.json",
             "link": "link-evidence.json"}
    private_files = None
    if sealed_private and private_proof is not None and "source_inputs" in private_proof and "outputs" in private_proof:
        private_files = {"private-ubt.json", FAILED_PRIVATE_PROVENANCE, "build-exit.json", "build.stdout", "build.stderr"}
        private_files.update("source/" + relative for relative in private_proof["source_inputs"]["files"])
        private_files.update(prefix + name for name in private_proof["outputs"]
                             for prefix in ("bin/", "source/" + OUTPUT + "/"))
    def describe(metadata):
        return tuple(getattr(metadata, name) for name in (
            "st_dev", "st_ino", "st_mode", "st_uid", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns"))
    for name, preserve in protected.items():
        root = output / name
        if not root.exists():
            continue
        with api.directory_fd(root) as root_fd:
            root_metadata = os.fstat(root_fd)
            require(root_metadata.st_uid == os.geteuid() and root_metadata.st_mode & 0o022 == 0,
                    "failure cleanup root is not private")
        if not preserve:
            with api.directory_fd(root) as directory:
                try:
                    os.unlink(seals[name], dir_fd=directory)
                except FileNotFoundError:
                    pass
        pending = [root]
        while pending:
            directory_path = pending.pop()
            with api.directory_fd(directory_path) as directory, os.scandir(directory) as children:
                directories.append((directory_path, describe(os.fstat(directory))))
                for child in children:
                    count += 1
                    api.cleanup_entry_remaining -= 1
                    require(api.cleanup_entry_remaining >= 0, "shared cleanup traversal allowance")
                    require(count <= api.MAX_ENTRIES and time.monotonic() < deadline,
                            "failure cleanup entry/time bound")
                    metadata = child.stat(follow_symlinks=False)
                    path = directory_path / child.name
                    require(metadata.st_uid == os.geteuid(), "failure cleanup output is not owned")
                    if stat.S_ISDIR(metadata.st_mode):
                        pending.append(path)
                        continue
                    require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1,
                            "failure cleanup link/special output")
                    raw = child.name in ("exit.json", "build-exit.json") or bool(re.fullmatch(
                        r"(?:action|producer)-\d{2}-(?:compile|macros|includes)-exit\.json", child.name))
                    failure = child.name in ("build-incomplete.json", "compile-incomplete.json",
                                             "link-incomplete.json")
                    stage_protected = preserve and (private_files is None or name != "private-ubt"
                                                      or path.relative_to(root).as_posix() in private_files)
                    mandatory = stage_protected or raw or failure
                    if raw or failure:
                        require(metadata.st_size <= api.MAX_JSON, "mandatory failure record exceeds JSON bound")
                    limit = api.MAX_LOG if child.name.endswith(
                        (".stdout", ".stderr", ".map", ".macros")) else api.MAX_JSON \
                        if child.name.endswith((".json", ".rsp", ".response")) else api.MAX_FILE
                    entries.append((path, metadata, mandatory, limit))
    mandatory_bytes = sum(metadata.st_size for _, metadata, mandatory, _ in entries if mandatory)
    remaining = max(0, MAX_DERIVED - mandatory_bytes)
    truncated, kept, final_files = 0, mandatory_bytes, []
    # Keep failure diagnostics before larger unsealed source/object/output files.
    for path, before, mandatory, limit in sorted(entries, key=lambda row: (
            row[2], not row[0].name.endswith((".stdout", ".stderr")), str(row[0]))):
        require(time.monotonic() < deadline, "failure cleanup total deadline")
        if mandatory:
            final_files.append((path, describe(before)))
            continue
        keep = min(before.st_size, remaining, limit)
        with api.directory_fd(path.parent) as directory:
            fd = os.open(path.name, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            try:
                current = os.fstat(fd)
                require(all(getattr(current, key) == getattr(before, key) for key in (
                    "st_dev", "st_ino", "st_size", "st_mode", "st_mtime_ns", "st_ctime_ns"))
                    and current.st_nlink == 1, "failure bulk output changed before truncation")
                if keep < before.st_size:
                    os.ftruncate(fd, keep)
                    truncated += 1
                final_files.append((path, describe(os.fstat(fd))))
            finally:
                os.close(fd)
        kept += keep
        remaining -= keep
    for path, expected in final_files:
        api.cleanup_entry_remaining -= 1
        require(api.cleanup_entry_remaining >= 0, "shared cleanup final file allowance")
        require(time.monotonic() < deadline, "failure cleanup final file deadline")
        with api.directory_fd(path.parent) as directory:
            require(describe(os.stat(path.name, dir_fd=directory, follow_symlinks=False)) == expected,
                    "retained derived file changed during cleanup")
    for path, expected in directories:
        api.cleanup_entry_remaining -= 1
        require(api.cleanup_entry_remaining >= 0, "shared cleanup final directory allowance")
        require(time.monotonic() < deadline, "failure cleanup final directory deadline")
        with api.directory_fd(path) as directory:
            require(describe(os.fstat(directory)) == expected, "derived directory changed during failure cleanup")
    require(mandatory_bytes <= MAX_DERIVED,
            "DERIVED_FAILURE_RETENTION_IMPOSSIBLE: mandatory raw exits/sealed provenance exceed shared capacity; "
            "unsealed bulk truncated, mandatory bytes preserved")
    require(kept <= MAX_DERIVED, "combined retained derived bytes exceeded")
    return {"status": "BOUNDED_FAILURE_PRODUCTS", "bytes": kept, "mandatory_bytes": mandatory_bytes,
            "limit_bytes": MAX_DERIVED, "truncated_files": truncated,
            "sealed_private_preserved": sealed_private, "sealed_selected_preserved": sealed_selected}


def asset_metadata_union(root, api, *, deadline):
    """Freeze declared metadata only; never evaluate MSBuild or read packages.

    Traversal follows both source references and assets references. Unsupported
    evaluation/imports remain diagnostics, so a declared union cannot authorize
    the offline bootstrap.
    """
    root = Path(root)
    require(root.is_absolute() and ".." not in root.parts, "asset research root")
    sources, packages, projects, edges, diagnostics, items = {}, {}, {}, set(), set(), []
    pending, total, listed = {PROJECT}, 0, 0
    execution_root = PurePosixPath("/workspace/unreal-engine")
    package_roots, framework_graphs = set(), set()
    package_imports = []

    def diagnostic(kind, path, value=""):
        require(len(diagnostics) < 16384, "asset diagnostic count")
        diagnostics.add((kind, path, value[:4096]))

    def canonical(value):
        require(type(value) is str and 0 < len(value) <= 4096 and "\\" not in value
                and "\0" not in value and "\n" not in value and "\r" not in value, "unsafe asset path")
        path = PurePosixPath(value)
        require(not path.is_absolute() and str(path) == value and all(
            part not in ("", ".", "..") for part in value.split("/")), "escaping/noncanonical asset path")
        return value

    def reference(parent, operand):
        require(type(operand) is str and "$" not in operand and "*" not in operand
                and ";" not in operand and "\0" not in operand, "unresolved project/import operand")
        normalized = operand.replace("\\", "/")
        if normalized.startswith(str(execution_root) + "/"):
            normalized = normalized[len(str(execution_root)) + 1:]
        else:
            require(not PurePosixPath(normalized).is_absolute(), "outside absolute project/import operand")
            normalized = os.path.normpath(str(PurePosixPath(parent).parent / normalized))
        normalized = canonical(normalized)
        require(PurePosixPath(normalized).is_relative_to(PurePosixPath(PROGRAMS)),
                "project/import escapes fixed Programs tree")
        return normalized

    def read(relative):
        nonlocal total
        relative = canonical(relative)
        if relative in sources:
            return sources[relative][1]
        require(time.monotonic() < deadline and len(sources) < ASSET_RESEARCH_FILES,
                "asset metadata research time/file bound")
        try:
            limit = min(api.MAX_JSON, ASSET_RESEARCH_BYTES - total)
            # Dependency metadata may be root-owned but publicly readable.
            # Research does not grant it execution authority or change modes.
            with api.regular_file(root / relative, limit, owned=False) as (stream, metadata):
                if metadata.st_nlink != 1 or metadata.st_mode & 0o022 or metadata.st_uid != os.geteuid():
                    diagnostic("RESEARCH_INPUT_OWNERSHIP_MODE", relative,
                               f"uid={metadata.st_uid};mode={stat.S_IMODE(metadata.st_mode):o};"
                               f"links={metadata.st_nlink}")
                data = stream.read(limit + 1)
                require(len(data) <= limit, "asset metadata read byte bound")
        except FileNotFoundError:
            diagnostic("MISSING_INPUT", relative)
            return None
        total += len(data)
        require(total <= ASSET_RESEARCH_BYTES, "asset metadata research byte bound")
        sources[relative] = (identity(data), data)
        return data

    def xml(relative, *, generated=False, visited=None):
        visited = visited if visited is not None else set()
        if relative in visited:
            diagnostic("CYCLIC_IMPORT", relative)
            return []
        visited.add(relative)
        data = read(relative)
        if data is None:
            return []
        require(b"<!DOCTYPE" not in data and b"<!ENTITY" not in data, "XML entity in asset research")
        value = ET.fromstring(data)
        require(value.tag.rsplit("}", 1)[-1] == "Project", "asset MSBuild XML root")
        references = []
        sdk = value.attrib.get("Sdk")
        if sdk:
            require(sdk == "Microsoft.NET.Sdk", "unknown MSBuild SDK")
            diagnostic("UNSEALED_IMAGE_SDK_IMPORTS", relative, sdk)
        for node in value.iter():
            tag = node.tag.rsplit("}", 1)[-1]
            if tag in ("Exec", "UsingTask", "Target"):
                diagnostic("UNAUDITED_MSBUILD_TASK", relative, tag)
            if tag == "ProjectReference":
                child = reference(relative, node.attrib.get("Include"))
                edges.add((relative, child, "source-project-reference", ""))
                references.append(child)
                if node.attrib.get("Condition"):
                    diagnostic("UNEVALUATED_PROJECT_CONDITION", relative, node.attrib["Condition"])
            elif tag == "Import":
                operand = node.attrib.get("Project", "")
                if generated and operand.startswith("$(NuGetPackageRoot)"):
                    path = canonical(operand[len("$(NuGetPackageRoot)"):].replace("\\", "/"))
                    parts = path.split("/", 2)
                    require(len(parts) == 3, "package import path has no ID/version/file")
                    package_imports.append((relative, parts[0] + "/" + parts[1], parts[2]))
                    diagnostic("UNREAD_PACKAGE_IMPORT", relative, path)
                elif "$" in operand or "*" in operand:
                    diagnostic("UNRESOLVED_IMPORT", relative, operand)
                else:
                    child = reference(relative, operand)
                    edges.add((relative, child, "import", node.attrib.get("Condition", "")))
                    references.extend(xml(child, generated=generated, visited=visited))
            elif tag in ("Compile", "EmbeddedResource", "Content", "None", "HintPath",
                         "ApplicationManifest"):
                operand = node.attrib.get("Include", (node.text or "").strip())
                if operand:
                    items.append({"source": relative, "role": tag, "operand": operand,
                                  "attributes": dict(sorted(node.attrib.items()))})
                    # This is metadata research, not glob/property evaluation.
                    diagnostic("UNFROZEN_SOURCE_ITEM", relative, tag + ":" + operand)
            if node.text and ("$(" in node.text or "%(" in node.text):
                diagnostic("UNEVALUATED_PROPERTY", relative,
                           tag + ":" + node.text.strip())
        return references

    allowed_roles = {
        "compile", "runtime", "native", "resource", "runtimeTargets", "build", "buildTransitive",
        "buildMultiTargeting", "contentFiles", "analyzers", "tools", "frameworkAssemblies",
    }
    while pending:
        relative = min(pending)
        pending.remove(relative)
        if relative in projects:
            continue
        require(len(projects) < 64 and time.monotonic() < deadline, "asset project/time bound")
        projects[relative] = {"assets": None, "frameworks": [], "target_frameworks": []}
        pending.update(xml(relative))
        path = PurePosixPath(relative)
        asset_path = str(path.parent / "obj/project.assets.json")
        for suffix in (".nuget.g.props", ".nuget.g.targets"):
            pending.update(xml(str(path.parent / "obj" / (path.name + suffix)), generated=True))
        data = read(asset_path)
        if data is None:
            continue
        assets = strict_json(data)
        require(type(assets) is dict and type(assets.get("version")) is int and assets["version"] == 3,
                "assets exact schema")
        require(set(assets) <= {"version", "targets", "libraries", "projectFileDependencyGroups",
                               "packageFolders", "project", "runtimes", "logs"}, "unknown assets top field")
        require(type(assets.get("targets")) is dict and type(assets.get("libraries")) is dict
                and type(assets.get("packageFolders")) is dict, "assets target/library/root form")
        package_roots.update(assets["packageFolders"])
        for package_root in assets["packageFolders"]:
            diagnostic("UNSEALED_PACKAGE_ROOT", asset_path, package_root)
        restore = assets.get("project", {}).get("restore", {})
        require(restore.get("projectPath") == str(execution_root / relative)
                and restore.get("projectUniqueName") == str(execution_root / relative),
                "assets project identity differs from referenced source")
        restored = restore.get("frameworks", {})
        frameworks = assets.get("project", {}).get("frameworks", {})
        require(type(restored) is dict and type(frameworks) is dict and restored and frameworks,
                "missing resolved target frameworks")
        projects[relative] = {"assets": asset_path, "frameworks": sorted(restored),
                              "target_frameworks": sorted(assets["targets"])}
        for framework, details in restored.items():
            require(type(details) is dict, "restore framework metadata")
            for operand, ref in details.get("projectReferences", {}).items():
                require(type(ref) is dict and ref.get("projectPath") == operand,
                        "assets parent project edge identity")
                child = reference(relative, operand)
                edges.add((relative, child, "assets-project-reference", framework))
                pending.add(child)
        for framework, details in frameworks.items():
            graph = details.get("runtimeIdentifierGraphPath")
            if graph:
                require(type(graph) is str, "runtime graph metadata")
                framework_graphs.add(graph)
                diagnostic("UNSEALED_IMAGE_RUNTIME_GRAPH", asset_path, graph)
        if assets.get("runtimes"):
            diagnostic("UNRESOLVED_RID_GRAPH", asset_path, json.dumps(assets["runtimes"], sort_keys=True))
        library_keys = {}
        for key, library in assets["libraries"].items():
            require(type(key) is str and type(library) is dict and key.count("/") == 1, "asset library key")
            if library.get("type") == "project":
                child = reference(relative, library.get("path"))
                require(reference(relative, library.get("msbuildProject")) == child,
                        "assets project path disagreement")
                edges.add((relative, child, "assets-transitive-project", ""))
                pending.add(child)
                continue
            require(library.get("type") == "package", "unknown asset library type")
            require(set(library) <= {"type", "sha512", "path", "hasTools", "files"}
                    and type(library.get("hasTools", False)) is bool, "unknown package library metadata")
            name, version = key.split("/")
            require(re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", name)
                    and re.fullmatch(r"[A-Za-z0-9_.+-]{1,100}", version), "package ID/version")
            package_key = name.lower() + "/" + version.lower()
            package_path = canonical(library.get("path"))
            require(package_path == package_key and type(library.get("files")) is list,
                    "package path/listed files identity")
            files = [canonical(item) for item in library["files"]]
            require(len(files) == len(set(files)) == len({item.casefold() for item in files}),
                    "package duplicate/case-colliding paths")
            content_hash = library.get("sha512")
            require(type(content_hash) is str and re.fullmatch(r"[A-Za-z0-9+/=]{80,100}", content_hash),
                    "package content hash metadata")
            row = {"id": name, "version": version, "path": package_path,
                   "sha512": content_hash, "files": sorted(files)}
            if package_key in packages:
                require(same(packages[package_key]["identity"], row), "package duplicate collision")
            else:
                listed += len(files)
                require(listed <= ASSET_PACKAGE_FILES and len(packages) < 512, "package union count bound")
                packages[package_key] = {"identity": row, "assets": set(), "used": {}}
            packages[package_key]["assets"].add(asset_path)
            library_keys[key] = package_key
        for target, libraries in assets["targets"].items():
            require(type(target) is str and target and type(libraries) is dict
                    and len(target.split("/")) <= 2, "framework/RID target form")
            target_framework, _, rid = target.partition("/")
            require(target_framework in frameworks and (not rid or re.fullmatch(r"[A-Za-z0-9_.-]+", rid)),
                    "unresolved framework/RID target")
            if rid:
                diagnostic("UNRESOLVED_RID_TARGET", asset_path, target)
            for key, library in libraries.items():
                require(key in assets["libraries"] and type(library) is dict, "target lacks library identity")
                if library.get("type") == "project":
                    require(assets["libraries"][key].get("type") == "project", "target type collision")
                    continue
                require(library.get("type") == "package" and key in library_keys, "target package identity")
                row = packages[library_keys[key]]
                require(set(library) <= allowed_roles | {"type", "dependencies", "framework"},
                        "unknown package asset role")
                for role in allowed_roles & set(library):
                    paths = library[role]
                    require(type(paths) is dict, "package role path map")
                    if role == "frameworkAssemblies":
                        diagnostic("UNSEALED_FRAMEWORK_ASSEMBLY", asset_path, key)
                        continue
                    for operand, metadata in paths.items():
                        operand = canonical(operand)
                        placeholder = operand not in row["identity"]["files"] \
                            and PurePosixPath(operand).name == "_._"
                        require((operand in row["identity"]["files"] or placeholder) and type(metadata) is dict,
                                "used package asset absent from declared files: "
                                + asset_path + ":" + key + ":" + role + ":" + operand)
                        if role == "runtimeTargets":
                            require(metadata.get("assetType") in ("runtime", "native")
                                    and type(metadata.get("rid")) is str
                                    and re.fullmatch(r"[A-Za-z0-9_.-]+", metadata["rid"]),
                                    "unresolved runtime target RID")
                            diagnostic("UNRESOLVED_RUNTIME_ASSET", asset_path, key + ":" + operand)
                        used = {"source_assets": asset_path, "target": target, "role": role,
                                "path": operand, "metadata": metadata, "placeholder": placeholder}
                        row["used"][json.dumps(used, sort_keys=True)] = used
        require(time.monotonic() < deadline, "asset union deadline")
    for source, key, operand in package_imports:
        require(key in packages and operand in packages[key]["identity"]["files"],
                "generated import lacks matching declared package/file")
        used = {"source_assets": source, "target": "generated-import", "role": "msbuild-import",
                "path": operand, "metadata": {}}
        packages[key]["used"][json.dumps(used, sort_keys=True)] = used
    # One final read catches stable file drift; this is bounded verification,
    # not an atomic filesystem snapshot or an MSBuild dependency evaluation.
    for relative, (expected, _) in sorted(sources.items()):
        require(same(api.file_identity(root / relative, api.MAX_JSON, owned=False, deadline=deadline), expected),
                "assets/source metadata changed during union freeze")
    result = {
        "schema_version": 1, "profile": PROFILE, "source_commit": SOURCE_COMMIT,
        "status": "DECLARED_ASSET_UNION_INCOMPLETE", "build_authorized": False,
        "research": {"unique_files": len(sources), "read_bytes": total,
                     "verification_bytes": total, "max_read_bytes": ASSET_RESEARCH_BYTES,
                     "max_files": ASSET_RESEARCH_FILES, "max_projects": 64},
        "sources": {name: value[0] for name, value in sorted(sources.items())},
        "projects": dict(sorted(projects.items())),
        "parent_edges": [{"parent": a, "child": b, "role": c, "framework": d}
                         for a, b, c, d in sorted(edges)],
        "package_roots": sorted(package_roots), "framework_graphs": sorted(framework_graphs),
        "packages": [{**row["identity"], "source_assets": sorted(row["assets"]),
                      "used_assets": [row["used"][key] for key in sorted(row["used"])]}
                     for _, row in sorted(packages.items())],
        "source_items": sorted(items, key=lambda row: json.dumps(row, sort_keys=True)),
        "diagnostics": [{"kind": a, "source": b, "value": c} for a, b, c in sorted(diagnostics)],
    }
    require(len(json.dumps(result, sort_keys=True).encode()) <= api.MAX_JSON, "asset union JSON bound")
    return result


def offline_closure(root, api, *, deadline):
    """Reject unsealed external NuGet roots, executable targets and escaping source inputs."""
    projects, files, pending, total = [], {}, [root / PROJECT], 0
    def read(path):
        nonlocal total
        require(time.monotonic() < deadline and path.is_relative_to(root), "closure path/time bound")
        data = api.read_bytes(path, api.MAX_JSON)
        total += len(data)
        require(total <= MAX_SOURCE and len(files) < MAX_FILES, "closure source byte/count bound")
        files[path.relative_to(root).as_posix()] = identity(data)
        return data
    def relative(parent, operand):
        require(type(operand) is str and "$" not in operand and "*" not in operand
                and "\0" not in operand and not Path(operand.replace("\\", "/")).is_absolute(),
                "unsupported project/import wildcard or variable")
        path = Path(os.path.normpath(parent / operand.replace("\\", "/")))
        require(path.is_relative_to(root / PROGRAMS), "project/import escapes fixed Programs source")
        return path
    def document(data):
        require(b"<!DOCTYPE" not in data.upper() and b"<!ENTITY" not in data.upper(), "XML entity input")
        element = ET.fromstring(data)
        require(element.tag.rsplit("}", 1)[-1] == "Project", "MSBuild project root")
        for node in element.iter():
            tag = node.tag.rsplit("}", 1)[-1]
            require(tag.lower() != "sdk" and not any(
                key.rsplit("}", 1)[-1].lower() in ("sdk", "sdks", "sdkversion", "minimumversion")
                or "sdk" in key.rsplit("}", 1)[-1].lower() for key in node.attrib),
                "implicit/declared MSBuild SDK closure is not independently frozen")
            require("sdk" not in tag.lower(), "SDK property/element closure is not independently frozen")
            for text in [node.text or "", *node.attrib.values()]:
                require(not any(name in text.lower() for name in (
                    "msbuildsdk", "sdk.props", "sdk.targets", "sdkresolvers", "dotnet_msbuild_sdk_resolver")),
                    "implicit SDK import/property closure is not independently frozen")
        return element
    while pending:
        project = pending.pop()
        if project in projects:
            continue
        require(len(projects) < MAX_PROJECTS, "project closure count")
        projects.append(project)
        data = read(project)
        element = document(data)
        for node in element.iter():
            tag = node.tag.rsplit("}", 1)[-1]
            require(tag not in ("Exec", "UsingTask", "Target"), "unaudited MSBuild executable target/task")
            if tag == "ProjectReference":
                pending.append(relative(project.parent, node.attrib.get("Include")))
            elif tag in ("Compile", "EmbeddedResource", "Content", "None", "HintPath"):
                # The actual cohort needs its exact assets/item freeze before
                # MSBuild may consume external, conditional, or globbed items.
                require(not node.attrib and not (node.text or "").strip(),
                        "source/resource item requires independently frozen item resolution")
            elif tag == "Import":
                imported = relative(project.parent, node.attrib.get("Project"))
                imported_data = read(imported)
                imported_xml = document(imported_data)
                require(all(child.tag.rsplit("}", 1)[-1] not in ("Exec", "UsingTask", "Target", "Import")
                            for child in imported_xml.iter()), "unaudited nested MSBuild import/target")
        assets = project.parent / "obj/project.assets.json"
        assets_data = read(assets)
        value = strict_json(assets_data)
        require(type(value.get("version")) is int and value["version"] == 3, "assets schema")
        require(value.get("packageFolders") == {} and all(
            item.get("type") != "package" for item in value.get("libraries", {}).values()),
            "offline NuGet closure is not independently sealed; external /root cache is forbidden")
        for suffix in (".nuget.g.props", ".nuget.g.targets"):
            generated = project.parent / "obj" / (project.name + suffix)
            xml = document(read(generated))
            require(all(child.tag.rsplit("}", 1)[-1] not in ("Exec", "UsingTask", "Target", "Import")
                        for child in xml.iter()), "unaudited generated package import/target")
        # An assets manifest is not a source inventory. Enumerate only the declared
        # project subtree, exclude all generated outputs, and reject every link.
        dirs = [project.parent]
        while dirs:
            directory = dirs.pop()
            with api.directory_fd(directory) as fd:
                with os.scandir(fd) as iterator:
                    for entry in iterator:
                        require(time.monotonic() < deadline and len(files) < MAX_FILES, "source closure bound")
                        path = directory / entry.name
                        metadata = entry.stat(follow_symlinks=False)
                        require(not stat.S_ISLNK(metadata.st_mode), "source closure symlink")
                        if stat.S_ISDIR(metadata.st_mode):
                            if entry.name not in ("bin", "obj"):
                                dirs.append(path)
                        elif stat.S_ISREG(metadata.st_mode) and path.suffix in (
                                ".cs", ".csproj", ".props", ".targets", ".json", ".manifest", ".resx"):
                            if path.relative_to(root).as_posix() not in files:
                                read(path)
                        else:
                            require(stat.S_ISREG(metadata.st_mode), "source closure special file")
        # No ambient Directory.Build props/targets are accepted.
        directory = project.parent
        while directory.is_relative_to(root):
            for name in ("Directory.Build.props", "Directory.Build.targets"):
                candidate = directory / name
                require(not candidate.exists(), "unaudited ambient MSBuild " + name)
            if directory == root:
                break
            directory = directory.parent
    read(root / "Engine/Build/Build.version")
    return {"projects": sorted(path.relative_to(root).as_posix() for path in projects),
            "files": dict(sorted(files.items())), "bytes": total}


def managed_dll(path, api):
    with api.regular_file(path) as (stream, metadata):
        header = stream.read(64)
        require(len(header) == 64 and header[:2] == b"MZ", "private DLL is not a managed PE image")
        offset = struct.unpack_from("<I", header, 60)[0]
        require(64 <= offset <= min(metadata.st_size - 256, 1024**2), "private PE offset bound")
        stream.seek(offset)
        pe = stream.read(256)
        require(pe[:4] == b"PE\0\0", "private PE signature")
        machine, sections = struct.unpack_from("<HH", pe, 4)
        optional_size = struct.unpack_from("<H", pe, 20)[0]
        magic = struct.unpack_from("<H", pe, 24)[0]
        require(machine in (0x14c, 0xaa64, 0x8664) and 0 < sections <= 128
                and 0 < optional_size <= 4096 and magic in (0x10b, 0x20b), "private managed PE form")
        directory = 24 + (96 if magic == 0x10b else 112) + 14 * 8
        require(directory + 8 <= len(pe), "private CLR directory bounds")
        rva, size = struct.unpack_from("<II", pe, directory)
        require(rva > 0 and size >= 72, "private DLL has no CLR header")


def runtime_layout(path, products, api):
    runtime = strict_json(api.read_bytes(path / "UnrealBuildTool.runtimeconfig.json"))
    options = runtime.get("runtimeOptions", {})
    require(options.get("tfm") == "net8.0" and not options.get("additionalProbingPaths"),
            "private runtime config or external probing path")
    framework = options.get("framework", {})
    require(framework.get("name") == "Microsoft.NETCore.App"
            and str(framework.get("version", "")).startswith("8.0."), "private framework version")
    deps = strict_json(api.read_bytes(path / "UnrealBuildTool.deps.json"))
    names = set()
    for libraries in deps.get("targets", {}).values():
        require(type(libraries) is dict, "private deps targets")
        for library in libraries.values():
            require(not library.get("runtimeTargets"), "unaudited RID/native runtime dependency")
            for name in library.get("runtime", {}):
                require(type(name) is str and PurePosixPath(name).name == name and name.endswith(".dll"),
                        "external/private runtime assembly path")
                names.add(name)
    require(names == {name for name in products if name.endswith(".dll")}, "unsealed runtime assembly fallback")
    for name in names:
        managed_dll(path / name, api)


def generated_manifest(path, api):
    result, total = {}, 0
    with api.directory_fd(path) as directory:
        with os.scandir(directory) as iterator:
            for entry in iterator:
                metadata = entry.stat(follow_symlinks=False)
                require(len(result) < 512 and stat.S_ISREG(metadata.st_mode)
                        and entry.name.endswith((".dll", ".deps.json", ".runtimeconfig.json", ".pdb", ".xml")),
                        "private output layout contains unknown files")
                result[entry.name] = api.file_identity(path / entry.name)
                total += result[entry.name]["bytes"]
    require({"UnrealBuildTool.dll", "UnrealBuildTool.deps.json", "UnrealBuildTool.runtimeconfig.json",
             "EpicGames.Build.dll"} <= set(result), "private DLL/dependency layout incomplete")
    require(total <= MAX_DERIVED, "private output bytes")
    runtime_layout(path, result, api)
    return dict(sorted(result.items()))


def expected_dotnet_identity(value):
    require(type(value) is dict and set(value) == {"image_id", "path", "resolved_path", "bytes", "sha256"}
            and value["image_id"] == IMAGE_ID and value["path"] == "/usr/share/dotnet/dotnet"
            and type(value["resolved_path"]) is str and value["resolved_path"].startswith("/usr/")
            and value["resolved_path"] == str(PurePosixPath(value["resolved_path"]))
            and ".." not in PurePosixPath(value["resolved_path"]).parts
            and "\\" not in value["resolved_path"]
            and not any(ord(character) <= 32 or ord(character) == 127 for character in value["resolved_path"]),
            "missing/malformed authoritative fixed-image dotnet evidence")
    result = {key: value[key] for key in ("bytes", "sha256")}
    require(type(result["bytes"]) is int and 0 < result["bytes"] <= 8 * 1024**3
            and type(result["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", result["sha256"]),
            "authoritative dotnet evidence content identity types/bounds")
    return result


def build_private_ubt(roots, output, *, task_api, deadline, initial_free, catalog, patch, expected_dotnet=None):
    """Build only new private source and outputs; callers must keep the shared budget."""
    api, root = task_api, roots["ue"]
    require(Path(output) == EXECUTION_OUTPUT and roots == api.ROOTS, "fixed bootstrap execution roots")
    require(time.monotonic() < deadline, "bootstrap total deadline")
    dotnet = expected_dotnet_identity(expected_dotnet)
    require(same(api.file_identity(Path(expected_dotnet["resolved_path"]), owned=False, deadline=deadline), dotnet),
            "bootstrap tool differs from authoritative fixed-image dotnet identity")
    api.check_disk_budget(output, initial_free)
    base = {path: api.read_bytes(root / path, api.MAX_JSON) for path in PATHS}
    treated = proposed_sources(base)
    for row in catalog["changes"]:
        require(identity(base[row["path"]]) == row["base"]
                and identity(treated[row["path"]]) == row["treated"], "private source cohort drift")
    require(source_patch(base, treated) == patch and identity(patch) == catalog["patch"],
            "private fixed patch drift")
    closure = offline_closure(root, api, deadline=deadline)
    # This exact closure is deliberately strict. Current /root NuGet assets stop
    # above; no build invocation or DLL provenance is fabricated for those inputs.
    with api.directory_fd(output) as parent:
        os.mkdir("private-ubt", mode=0o700, dir_fd=parent)
    for name in ("source", "bin"):
        mkdir_private(PRIVATE / name, api)
    for relative, expected in closure["files"].items():
        source = root / relative
        require(api.file_identity(source) == expected, "offline source changed before copy")
        target = PRIVATE / "source" / relative
        mkdir_private(target.parent, api)
        data = treated.get(relative, api.read_bytes(source, api.MAX_JSON))
        api.write_new(target, data)
        derived_budget(output, api, deadline)
    for relative in PATHS:
        require((PRIVATE / "source" / relative).is_file(), "patched source outside audited closure")
    context = {
        "schema_version": 1, "profile": PROFILE, "source_commit": SOURCE_COMMIT,
        "catalog": identity(json.dumps(catalog, sort_keys=True).encode()), "patch": identity(patch),
        "source_inputs": closure, "command": fixed_command(), "cwd": str(PRIVATE / "source"),
        "environment": api.build_environment(), "exit": None, "outputs": {},
        "status": "PRIVATE_UBT_BUILD_INCOMPLETE",
        "dotnet": dotnet,
        "snapshot_version": api.file_identity(root / "Engine/Build/Build.version", deadline=deadline),
    }
    try:
        with (PRIVATE / "build.stdout").open("xb") as stdout, (PRIVATE / "build.stderr").open("xb") as stderr:
            process = subprocess.Popen(
                fixed_command(), cwd=PRIVATE / "source", env=api.build_environment(),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
            group, build_failure = None, None
            try:
                group = api.capture_process_group(process)
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ, stdout)
                    selector.register(process.stderr, selectors.EVENT_READ, stderr)
                    while selector.get_map() or process.poll() is None:
                        require(time.monotonic() < deadline, "bootstrap total timeout")
                        api.check_disk_budget(output, initial_free)
                        derived_budget(output, api, deadline)
                        for key, _ in selector.select(0.25):
                            block = os.read(key.fileobj.fileno(), 65536)
                            if not block:
                                selector.unregister(key.fileobj)
                            else:
                                require(key.data.tell() + len(block) <= api.MAX_LOG, "bootstrap log bound")
                                key.data.write(block)
                                key.data.flush()
                process.wait(timeout=max(0.001, deadline - time.monotonic()))
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                build_failure = error
                raise
            finally:
                if group is not None:
                    api.finish_process_group(process, group, deadline=deadline)
                context["exit"] = process.returncode if type(process.returncode) is int else None
                process.stdout.close()
                process.stderr.close()
                api.write_json(PRIVATE / "build-exit.json", {"exit": context["exit"]})
                require(group is not None and group["status"] == "ABSENT",
                        str(build_failure or "") + "; bootstrap process group absence unproven; "
                        "defer mutation to removed-container host")
        require(context["exit"] == 0, "real offline bootstrap failed")
        generated = PRIVATE / "source" / OUTPUT
        products = generated_manifest(generated, api)
        for name, expected in products.items():
            with api.regular_file(generated / name) as (stream, _), \
                    api.directory_fd(PRIVATE / "bin") as directory:
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
                with os.fdopen(fd, "wb") as target:
                    while block := stream.read(1024**2):
                        require(time.monotonic() < deadline, "private copy total timeout")
                        target.write(block)
            require(api.file_identity(PRIVATE / "bin" / name) == expected, "new private output changed")
            derived_budget(output, api, deadline)
        context["outputs"] = generated_manifest(PRIVATE / "bin", api)
        require(context["outputs"] == products, "private bin differs from real build output")
        for relative, expected in closure["files"].items():
            require(api.file_identity(root / relative) == expected, "snapshot build source changed")
        require(same(api.file_identity(Path(expected_dotnet["resolved_path"]), owned=False, deadline=deadline),
                     dotnet), "bootstrap dotnet tool changed")
        context["status"] = "PRIVATE_UBT_BUILT"
        require(len((json.dumps(context, indent=2, sort_keys=True) + "\n").encode()) <= api.MAX_JSON,
                "private manifest JSON bound")
        api.write_json(PRIVATE / "private-ubt.json", context)
        return {"path": "private-ubt/private-ubt.json", **api.file_identity(PRIVATE / "private-ubt.json")}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        api.write_json(PRIVATE / "build-incomplete.json", {"reason": str(error)[:4096], "exit": context["exit"]})
        raise


def validate_private_ubt(output, roots, descriptor, *, task_api, catalog, patch, deadline=None,
                         expected_dotnet=None):
    api, output = task_api, Path(output)
    deadline = deadline if deadline is not None else time.monotonic() + 1800
    require(time.monotonic() < deadline, "private validation total deadline")
    dotnet = expected_dotnet_identity(expected_dotnet)
    require(type(descriptor) is dict and set(descriptor) == {"path", "bytes", "sha256"}
            and descriptor["path"] == "private-ubt/private-ubt.json", "private tool descriptor")
    path = output / descriptor["path"]
    require(same(api.file_identity(path, api.MAX_JSON, deadline=deadline),
                 {key: descriptor[key] for key in ("bytes", "sha256")}), "private tool manifest hash")
    value = strict_json(api.read_bytes(path, api.MAX_JSON))
    expected_fields = {"schema_version", "profile", "source_commit", "catalog", "patch", "source_inputs",
                       "command", "cwd", "environment", "exit", "outputs", "status", "dotnet", "snapshot_version"}
    require(type(value) is dict and set(value) == expected_fields
            and type(value["schema_version"]) is int and value["schema_version"] == 1
            and value["profile"] == PROFILE and value["source_commit"] == SOURCE_COMMIT
            and value["command"] == fixed_command() and value["cwd"] == str(PRIVATE / "source")
            and value["environment"] == api.build_environment() and type(value["exit"]) is int
            and value["exit"] == 0 and value["status"] == "PRIVATE_UBT_BUILT", "private tool execution identity")
    require(same(value["dotnet"], dotnet), "private provenance dotnet differs from authoritative fixed image tool")
    require(same(value["catalog"], identity(json.dumps(catalog, sort_keys=True).encode()))
            and same(value["patch"], identity(patch)) and same(value["patch"], catalog["patch"]),
            "private tool source catalog/patch")
    closure = offline_closure(roots["ue"], api, deadline=deadline)
    require(same(value["source_inputs"], closure), "private tool source closure changed")
    base = {name: api.read_bytes(roots["ue"] / name, api.MAX_JSON) for name in PATHS}
    treated = proposed_sources(base)
    for row in catalog["changes"]:
        require(same(identity(base[row["path"]]), row["base"])
                and same(identity(treated[row["path"]]), row["treated"]), "private validation source cohort drift")
    require(source_patch(base, treated) == patch, "private proposal changed")
    for name, expected in closure["files"].items():
        local = output / "private-ubt/source" / name
        identity_expected = identity(treated[name]) if name in treated else expected
        require(same(api.file_identity(local, deadline=deadline), identity_expected), "private copied source changed")
    require(same(generated_manifest(output / "private-ubt/bin", api), value["outputs"])
            and same(value["outputs"], generated_manifest(output / "private-ubt/source" / OUTPUT, api)),
            "private binary/generated source output seal changed")
    raw_exit = strict_json(api.read_bytes(output / "private-ubt/build-exit.json"))
    require(type(raw_exit) is dict and set(raw_exit) == {"exit"}
            and type(raw_exit["exit"]) is int and raw_exit["exit"] == 0, "private raw build exit")
    require(same(api.file_identity(roots["ue"] / "Engine/Build/Build.version", deadline=deadline),
                 value["snapshot_version"]),
            "fixed real snapshot Build.version changed")
    derived_budget(output, api, deadline)
    return value
