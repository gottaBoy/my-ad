"""Fixed private UBT source proposal and offline bootstrap; no CLI or import-time I/O."""

from __future__ import annotations

from contextlib import ExitStack
import difflib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import selectors
import signal
import stat
import struct
import subprocess
import time
import xml.etree.ElementTree as ET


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
CATALOG_IDENTITY = {"bytes": 1615, "sha256": "2968281bce4dd40c8b151596ba7adf8a0a129f233a799df5eab6004029848422"}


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
    return "".join("".join(difflib.unified_diff(
        base[path].decode("utf-8").splitlines(keepends=True),
        treated[path].decode("utf-8").splitlines(keepends=True),
        fromfile="a/" + path, tofile="b/" + path)) for path in PATHS).encode()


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


def derived_budget(output, api, deadline=None):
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
                        require(deadline is None or time.monotonic() < deadline, "shared total deadline")
                        require(count <= api.MAX_ENTRIES, "shared derived entry bound")
                        metadata = entry.stat(follow_symlinks=False)
                        if stat.S_ISDIR(metadata.st_mode):
                            pending.append(current / entry.name)
                        else:
                            require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1
                                    and metadata.st_uid == os.geteuid(), "unsafe derived output")
                            limit = api.MAX_LOG if entry.name.endswith((".stdout", ".stderr", ".map")) \
                                else api.MAX_FILE
                            require(metadata.st_size <= limit, "derived file/log bound")
                            total += metadata.st_size
                            require(total + 2 * api.MAX_JSON <= MAX_DERIVED, "shared 16 GiB derived bound")
    return total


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
    while pending:
        project = pending.pop()
        if project in projects:
            continue
        require(len(projects) < MAX_PROJECTS, "project closure count")
        projects.append(project)
        data = read(project)
        require(b"<!DOCTYPE" not in data and b"<!ENTITY" not in data, "XML entity input")
        element = ET.fromstring(data)
        require(element.tag.rsplit("}", 1)[-1] == "Project", "MSBuild project root")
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
                imported_xml = ET.fromstring(imported_data)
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
            xml = ET.fromstring(read(generated))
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


def build_private_ubt(roots, output, *, task_api, deadline, initial_free, catalog, patch):
    """Build only new private source and outputs; callers must keep the shared budget."""
    api, root = task_api, roots["ue"]
    require(Path(output) == EXECUTION_OUTPUT and roots == api.ROOTS, "fixed bootstrap execution roots")
    require(time.monotonic() < deadline, "bootstrap total deadline")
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
        "dotnet": api.file_identity(Path("/usr/share/dotnet/dotnet"), owned=False, deadline=deadline),
        "snapshot_version": api.file_identity(root / "Engine/Build/Build.version", deadline=deadline),
    }
    try:
        with (PRIVATE / "build.stdout").open("xb") as stdout, (PRIVATE / "build.stderr").open("xb") as stderr:
            process = subprocess.Popen(
                fixed_command(), cwd=PRIVATE / "source", env=api.build_environment(),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
            try:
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
            finally:
                require(type(process.pid) is int and process.pid > 1
                        and process.pid not in (os.getpid(), os.getpgrp(), os.getsid(0)), "unsafe bootstrap PID")
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=10)
                context["exit"] = process.returncode
                process.stdout.close()
                process.stderr.close()
                api.write_json(PRIVATE / "build-exit.json", {"exit": process.returncode})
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
        require(api.file_identity(Path("/usr/share/dotnet/dotnet"), owned=False, deadline=deadline) ==
                context["dotnet"], "bootstrap dotnet tool changed")
        context["status"] = "PRIVATE_UBT_BUILT"
        require(len((json.dumps(context, indent=2, sort_keys=True) + "\n").encode()) <= api.MAX_JSON,
                "private manifest JSON bound")
        api.write_json(PRIVATE / "private-ubt.json", context)
        return {"path": "private-ubt/private-ubt.json", **api.file_identity(PRIVATE / "private-ubt.json")}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        api.write_json(PRIVATE / "build-incomplete.json", {"reason": str(error)[:4096], "exit": context["exit"]})
        raise


def validate_private_ubt(output, roots, descriptor, *, task_api, catalog, patch, deadline=None):
    api, output = task_api, Path(output)
    deadline = deadline if deadline is not None else time.monotonic() + 1800
    require(time.monotonic() < deadline, "private validation total deadline")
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
    require(same(value["catalog"], identity(json.dumps(catalog, sort_keys=True).encode()))
            and same(value["patch"], identity(patch)) and same(value["patch"], catalog["patch"]),
            "private tool source catalog/patch")
    closure = offline_closure(roots["ue"], api, deadline=deadline)
    require(same(value["source_inputs"], closure), "private tool source closure changed")
    base = {name: api.read_bytes(roots["ue"] / name, api.MAX_JSON) for name in PATHS}
    treated = proposed_sources(base)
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
