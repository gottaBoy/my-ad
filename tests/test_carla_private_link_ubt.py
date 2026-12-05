"""Bounded synthetic bootstrap/archive protocols; no .NET, compiler or Docker runs."""

from contextlib import contextmanager
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fixture = load("private_link_fixtures", ROOT / "tests/test_carla_final_link.py")
build, task, runner = fixture.build, fixture.task, fixture.runner
private = load("private_link_helper", ROOT / "scripts/carla/ue_private_link_ubt.py")


def managed_pe():
    """A structural managed-PE fixture, never a claimed usable DLL."""
    data = bytearray(320)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    data[64:68] = b"PE\0\0"
    struct.pack_into("<HH", data, 68, 0x14c, 1)
    struct.pack_into("<H", data, 84, 224)
    struct.pack_into("<H", data, 88, 0x10b)
    struct.pack_into("<II", data, 64 + 24 + 96 + 14 * 8, 1, 72)
    return bytes(data)


class PrivateLinkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="t75-synthetic-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "engine"
        self.output = self.base / "output"
        self.output.mkdir(mode=0o700)
        self.api = task.evidence_api()
        self.api.check_disk_budget = mock.Mock()

    def put(self, relative, data):
        build.put(self.root / relative, data if isinstance(data, bytes) else data.encode())

    def project(self, name=private.PROJECT, body=""):
        self.put(name, '<Project Sdk="Microsoft.NET.Sdk">' + body + "</Project>")
        path = Path(name)
        assets = {"version": 3, "packageFolders": {}, "libraries": {}}
        self.put(str(path.parent / "obj/project.assets.json"), json.dumps(assets))
        for suffix in (".nuget.g.props", ".nuget.g.targets"):
            self.put(str(path.parent / "obj" / (path.name + suffix)), "<Project/>")
        self.put("Engine/Build/Build.version", '{"MajorVersion":5}')

    def closure(self):
        return private.offline_closure(self.root, self.api, deadline=time.monotonic() + 5)

    def synthetic_source(self):
        self.project(body='<ItemGroup><ProjectReference Include="../Shared/EpicGames.Build/Build.csproj"/>'
                          "</ItemGroup>")
        self.project("Engine/Source/Programs/Shared/EpicGames.Build/Build.csproj")
        base = {name: ("synthetic source " + name).encode() for name in private.PATHS}
        for name, data in base.items():
            self.put(name, data)
        treated = {name: data + b"\nsynthetic private proposal\n" for name, data in base.items()}
        patch = b"explicit synthetic patch fixture"
        catalog = {"changes": [{"path": name, "base": private.identity(base[name]),
                                "treated": private.identity(treated[name])} for name in private.PATHS],
                   "patch": private.identity(patch)}
        return treated, patch, catalog

    @contextmanager
    def bootstrap(self, mode="success"):
        treated, patch, catalog = self.synthetic_source()
        area = self.output / "private-ubt"
        actual_identity = self.api.file_identity
        def identity(path, *args, **kwargs):
            if str(path) == "/usr/share/dotnet/dotnet":
                return private.identity(b"synthetic dotnet identity")
            return actual_identity(path, *args, **kwargs)
        self.api.file_identity = identity
        self.api.ROOTS = {"ue": self.root}
        products = {
            "UnrealBuildTool.dll": managed_pe(), "EpicGames.Build.dll": managed_pe(),
            "UnrealBuildTool.runtimeconfig.json": json.dumps({"runtimeOptions": {
                "tfm": "net8.0", "framework": {"name": "Microsoft.NETCore.App", "version": "8.0.0"}}}).encode(),
            "UnrealBuildTool.deps.json": json.dumps({"targets": {".NETCoreApp,Version=v8.0": {
                "synthetic": {"runtime": {"UnrealBuildTool.dll": {}, "EpicGames.Build.dll": {}}}}}}).encode(),
        }
        program = (
            "import pathlib,sys,time; "
            + ("time.sleep(5); " if mode == "timeout" else "")
            + ("sys.stdout.write('x'*4096);sys.stdout.flush();time.sleep(1); " if mode == "log" else "")
            + ("sys.exit(7); " if mode == "exit" else "")
            + "p=pathlib.Path(" + repr(str(area / "source" / private.OUTPUT)) + "); "
            + "p.mkdir(parents=True); "
            + "; ".join("(p/" + repr(name) + ").write_bytes(" + repr(data) + ")"
                        for name, data in products.items())
        )
        actual_popen, children = subprocess.Popen, []
        def popen(args, **kwargs):
            self.assertEqual(args, private.fixed_command())
            self.assertEqual(kwargs["cwd"], area / "source")
            self.assertEqual(kwargs["env"], self.api.build_environment())
            process = actual_popen(
                [sys.executable, "-I", "-B", "-S", "-c", program],
                preexec_fn=fixture.child_limits, **kwargs)
            children.append(process)
            return process
        with mock.patch.object(private, "PRIVATE", area), \
                mock.patch.object(private, "EXECUTION_OUTPUT", self.output), \
                mock.patch.object(private, "proposed_sources", return_value=treated), \
                mock.patch.object(private, "source_patch", return_value=patch), \
                mock.patch.object(private.subprocess, "Popen", side_effect=popen):
            deadline = time.monotonic() + (0.05 if mode == "timeout" else 5)
            def run():
                return private.build_private_ubt(
                    self.api.ROOTS, self.output, task_api=self.api, deadline=deadline,
                    initial_free=0, catalog=catalog, patch=patch)
            def validate(descriptor):
                return private.validate_private_ubt(
                    self.output, self.api.ROOTS, descriptor, task_api=self.api,
                    catalog=catalog, patch=patch, deadline=deadline)
            yield run, validate, area, children

    def test_fixed_catalog_and_patch_are_exact_and_changed_bytes_reject(self):
        catalog_path = ROOT / "config/carla" / private.CATALOG_NAME
        value = private.catalog_input(catalog_path, self.api)
        patch = (ROOT / "scripts/carla/patches" / private.PATCH_NAME).read_bytes()
        self.assertEqual(private.identity(patch), value["patch"])
        self.assertEqual([row["path"] for row in value["changes"]], list(private.PATHS))
        changed = self.base / "changed.json"
        build.put(changed, catalog_path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "catalog bytes"):
            private.catalog_input(changed, self.api)

    def test_adjacent_sealed_helpers_load_under_isolated_python(self):
        packet = self.base / "packet"
        packet.mkdir(mode=0o700)
        for name in ("ue_private_link_ubt.py", "ue_final_link_evidence.py", "ue_compile_evidence.py"):
            build.put(packet / name, (ROOT / "scripts/carla" / name).read_bytes())
        program = (
            "import importlib.util,pathlib,sys; p=pathlib.Path(sys.argv[1]); "
            "s=importlib.util.spec_from_file_location('p',p/'ue_private_link_ubt.py'); "
            "m=importlib.util.module_from_spec(s);s.loader.exec_module(m);"
            "assert m.fixed_command()[2].startswith('/output/private-ubt/source/'); "
            "s=importlib.util.spec_from_file_location('l',p/'ue_final_link_evidence.py'); "
            "m=importlib.util.module_from_spec(s);s.loader.exec_module(m);"
            "assert m.adjacent_evidence().DERIVED_BYTES==16*1024**3"
        )
        result = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", program, str(packet)],
                                capture_output=True, timeout=5, preexec_fn=fixture.child_limits)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((packet / "__pycache__").exists())

    def test_recursive_reference_and_import_source_seals(self):
        self.project(body='<Import Project="../Shared/Fixed.props"/>'
                          '<ProjectReference Include="../Shared/Build/Build.csproj"/>')
        self.project("Engine/Source/Programs/Shared/Build/Build.csproj")
        self.put("Engine/Source/Programs/Shared/Fixed.props", "<Project/>")
        self.put("Engine/Source/Programs/Shared/Build/A.cs", "synthetic source")
        seal = self.closure()
        self.assertEqual(len(seal["projects"]), 2)
        self.assertIn("Engine/Source/Programs/Shared/Build/A.cs", seal["files"])
        self.put("Engine/Source/Programs/Shared/Build/A.cs", "changed")
        self.assertNotEqual(self.closure(), seal)

    def test_unknown_import_task_source_and_escaping_paths_reject(self):
        for body in (
            '<Import Project="../../../../outside.props"/>', '<Import Project="$(Ambient)/p.props"/>',
            '<ProjectReference Include="../*/Build.csproj"/>', "<Target/>", "<Exec/>", "<UsingTask/>",
            '<ItemGroup><Compile Include="/outside.cs"/></ItemGroup>',
            '<ItemGroup><Reference Include="x"><HintPath>outside.dll</HintPath></Reference></ItemGroup>',
        ):
            with self.subTest(body=body):
                self.project(body=body)
                with self.assertRaises(ValueError):
                    self.closure()

    def test_root_cache_duplicate_json_and_missing_assets_reject_before_process(self):
        self.project()
        path = self.root / Path(private.PROJECT).parent / "obj/project.assets.json"
        for data in (
            b'{"version":3,"version":3}', b'{"version":true}',
            b'{"version":3,"packageFolders":{"/root/.nuget/packages/":{}},"libraries":{}}',
            b'{"version":3,"packageFolders":{},"libraries":{"p/1":{"type":"package"}}}',
        ):
            with self.subTest(data=data):
                build.put(path, data)
                with self.assertRaises(ValueError), mock.patch.object(private.subprocess, "Popen") as process:
                    self.closure()
                process.assert_not_called()
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.closure()

    def test_source_link_ambient_target_and_deadline_reject(self):
        self.project()
        source = self.root / Path(private.PROJECT).parent / "escape.cs"
        source.symlink_to(self.base / "outside.cs")
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.closure()
        source.unlink()
        self.put("Directory.Build.targets", "<Project/>")
        with self.assertRaisesRegex(ValueError, "ambient"):
            self.closure()
        with self.assertRaisesRegex(ValueError, "time"):
            private.offline_closure(self.root, self.api, deadline=0)

    def test_bootstrap_success_is_synthetic_and_host_reconstructs_source_outputs(self):
        with self.bootstrap() as (run, validate, area, children):
            descriptor = run()
            proof = validate(descriptor)
            self.assertEqual(proof["status"], "PRIVATE_UBT_BUILT")
            self.assertEqual(proof["exit"], 0)
            self.assertEqual(children[0].returncode, 0)
            self.assertIn("--no-restore", proof["command"])
            self.assertEqual(set(proof["outputs"]), {
                "UnrealBuildTool.dll", "EpicGames.Build.dll",
                "UnrealBuildTool.runtimeconfig.json", "UnrealBuildTool.deps.json"})
            with self.assertRaises(FileExistsError):
                run()
            build.put(area / "bin/UnrealBuildTool.dll", b"forged")
            with self.assertRaises(ValueError):
                validate(descriptor)

    def test_real_protocol_raw_failure_timeout_and_log_bound_are_preserved(self):
        for mode in ("exit", "timeout", "log"):
            with self.subTest(mode=mode):
                # Each protocol invocation needs a completely fresh output tree.
                self.output = self.base / ("output-" + mode)
                self.output.mkdir(mode=0o700)
                with self.bootstrap(mode) as (run, _, area, children):
                    limit = mock.patch.object(self.api, "MAX_LOG", 128) if mode == "log" \
                        else mock.patch.object(self.api, "MAX_LOG", task.MAX_LOG)
                    with limit, self.assertRaises(ValueError):
                        run()
                    self.assertEqual(json.loads((area / "build-exit.json").read_bytes())["exit"],
                                     7 if mode == "exit" else -9)
                    self.assertIsNotNone(children[0].poll())
                    self.assertTrue((area / "build-incomplete.json").is_file())
                    self.assertFalse((area / "private-ubt.json").exists())

    def test_disk_and_source_seals_reject_before_bootstrap(self):
        with self.bootstrap() as (run, _, _, children):
            self.api.check_disk_budget.side_effect = ValueError("fixture disk limit")
            with self.assertRaisesRegex(ValueError, "disk limit"):
                run()
            self.assertFalse(children)
            self.api.check_disk_budget.side_effect = None
            self.put(private.LINUX, b"source drift")
            with self.assertRaisesRegex(ValueError, "source cohort"):
                run()
            self.assertFalse(children)

    def test_manifest_numeric_forgery_and_original_mutation_reject(self):
        with self.bootstrap() as (run, validate, area, _):
            descriptor = run()
            path = area / "private-ubt.json"
            original = path.read_bytes()
            value = json.loads(original)
            value["source_inputs"]["files"]["Engine/Build/Build.version"]["bytes"] = True
            build.put(path, json.dumps(value).encode())
            with self.assertRaises(ValueError):
                validate({"path": descriptor["path"], **task.file_identity(path)})
            build.put(path, original)
            self.put("Engine/Build/Build.version", "changed")
            with self.assertRaises(ValueError):
                validate(descriptor)

    def test_runtime_probing_missing_assemblies_and_native_outputs_reject(self):
        products = self.base / "products"
        products.mkdir(mode=0o700)
        for name in ("UnrealBuildTool.dll", "EpicGames.Build.dll"):
            build.put(products / name, managed_pe())
        runtime = {"runtimeOptions": {"tfm": "net8.0", "framework": {
            "name": "Microsoft.NETCore.App", "version": "8.0.0"}}}
        deps = {"targets": {"net8.0": {"fixture": {"runtime": {
            "UnrealBuildTool.dll": {}, "EpicGames.Build.dll": {}}}}}}
        build.put(products / "UnrealBuildTool.runtimeconfig.json", json.dumps(runtime).encode())
        build.put(products / "UnrealBuildTool.deps.json", json.dumps(deps).encode())
        private.generated_manifest(products, self.api)
        for mode in ("probe", "native", "missing", "extra", "unmanaged"):
            with self.subTest(mode=mode):
                r, d = copy.deepcopy(runtime), copy.deepcopy(deps)
                if mode == "probe":
                    r["runtimeOptions"]["additionalProbingPaths"] = ["/root/cache"]
                elif mode == "native":
                    d["targets"]["net8.0"]["fixture"]["runtimeTargets"] = {"bad.so": {}}
                elif mode == "missing":
                    d["targets"]["net8.0"]["fixture"]["runtime"]["missing.dll"] = {}
                elif mode == "extra":
                    build.put(products / "unknown.so", b"x")
                else:
                    build.put(products / "EpicGames.Build.dll", b"not managed")
                build.put(products / "UnrealBuildTool.runtimeconfig.json", json.dumps(r).encode())
                build.put(products / "UnrealBuildTool.deps.json", json.dumps(d).encode())
                with self.assertRaises(ValueError):
                    private.generated_manifest(products, self.api)
                (products / "unknown.so").unlink(missing_ok=True)
                build.put(products / "EpicGames.Build.dll", managed_pe())


class SharedImageStreamTests(unittest.TestCase):
    setUp = build.ImageBuiltinTarTests.setUp
    extraction_case = build.ImageBuiltinTarTests.extraction_case
    extract = build.ImageBuiltinTarTests.extract

    def archive(self, name, data=b"!<arch>\n", kind=None):
        return build.builtin_tar([(name, kind or build.tarfile.REGTYPE, data, "")])

    def test_three_streams_share_exact_mapping_seals_and_payload_budget(self):
        with self.extraction_case() as (artifacts, watcher):
            budget = {}
            self.extract(build.builtin_tar(), artifacts, watcher, budget=budget)
            artifacts.pins.mkdir(artifacts.path / "input", task.IMAGE_LINK_COPY)
            files = {}
            for source in task.IMAGE_LINK_INPUTS:
                files.update(self.extract(self.archive(Path(source).name), artifacts, watcher,
                                          image_archive=source, budget=budget))
            artifacts.write_new("input/" + task.IMAGE_LINK_MANIFEST, b"".join(
                (json.dumps({"path": name, **value}, sort_keys=True) + "\n").encode()
                for name, value in sorted(files.items())))
            seal = task.image_link_seal(artifacts.path / "input" / task.IMAGE_LINK_MANIFEST,
                                       artifacts.path / "input" / task.IMAGE_LINK_COPY)
            self.assertEqual(set(seal["files"]), set(task.IMAGE_LINK_INPUTS))
            self.assertEqual(budget["payload_bytes"], sum(map(len, build.BUILTIN_FIXTURE_FILES.values())) + 16)
            self.assertEqual(budget["logical_entries"], len(build.BUILTIN_FIXTURE_FILES) + 4)
            self.assertFalse((Path(seal["files_root"]) / "lib").exists())
            build.put(Path(seal["files_root"]) / "libc++.a", b"changed")
            with self.assertRaises(ValueError):
                runner.check_image_link_seals(artifacts.path / "input", seal)

    def test_second_stream_cannot_reset_raw_metadata_payload_or_count_limits(self):
        for owner, name, key, increment in (
            (runner, "BUILTIN_MAX_STREAM", "stream_bytes", 1024),
            (runner, "BUILTIN_MAX_METADATA", "metadata_bytes", 512),
            (task, "BUILTIN_MAX_BYTES", "payload_bytes", 7),
            (task, "BUILTIN_MAX_ENTRIES", "physical_headers", 0),
        ):
            with self.subTest(name=name), self.extraction_case() as (artifacts, watcher):
                budget = {}
                self.extract(build.builtin_tar(), artifacts, watcher, budget=budget)
                artifacts.pins.mkdir(artifacts.path / "input", task.IMAGE_LINK_COPY)
                with mock.patch.object(owner, name, budget[key] + increment), self.assertRaises(ValueError):
                    self.extract(self.archive("libc++.a"), artifacts, watcher,
                                 image_archive=task.IMAGE_LINK_INPUTS[0], budget=budget)

    def test_archives_reject_wrong_prefix_directory_link_and_shared_deadline(self):
        for name, kind in (("lib/libc++.a", build.tarfile.REGTYPE),
                           ("include/libc++.a", build.tarfile.REGTYPE),
                           ("libc++.a", build.tarfile.DIRTYPE),
                           ("libc++.a", build.tarfile.SYMTYPE)):
            with self.subTest(name=name, kind=kind), self.extraction_case() as (artifacts, watcher):
                artifacts.pins.mkdir(artifacts.path / "input", task.IMAGE_LINK_COPY)
                with self.assertRaises(ValueError):
                    self.extract(self.archive(name, b"", kind), artifacts, watcher,
                                 image_archive=task.IMAGE_LINK_INPUTS[0])
        with self.extraction_case() as (artifacts, watcher):
            artifacts.pins.mkdir(artifacts.path / "input", task.IMAGE_LINK_COPY)
            with self.assertRaisesRegex(ValueError, "timeout"):
                self.extract(self.archive("libc++.a"), artifacts, watcher,
                             image_archive=task.IMAGE_LINK_INPUTS[0], deadline=0)

    def test_archive_can_exceed_header_limit_but_remains_shared_payload_bounded(self):
        data = bytes(1025)
        with self.extraction_case() as (artifacts, watcher):
            artifacts.pins.mkdir(artifacts.path / "input", task.IMAGE_LINK_COPY)
            with mock.patch.object(task, "BUILTIN_MAX_FILE", 1024):
                result = self.extract(self.archive("libc++.a", data), artifacts, watcher,
                                      image_archive=task.IMAGE_LINK_INPUTS[0])
            self.assertEqual(result[task.IMAGE_LINK_INPUTS[0]]["bytes"], len(data))


class AssetUnionTests(unittest.TestCase):
    setUp = PrivateLinkTests.setUp
    put = PrivateLinkTests.put

    def project(self, relative=private.PROJECT, body="", *, children=()):
        self.put(relative, '<Project Sdk="Microsoft.NET.Sdk">' + body + "</Project>")
        path = Path(relative)
        assets_path = str(path.parent / "obj/project.assets.json")
        package = {
            "type": "package", "path": "synthetic.package/1.0.0", "sha512": "A" * 86 + "==",
            "files": ["build/Fixed.props", "lib/net8.0/Compile.dll", "runtimes/linux-arm64/native/x.so",
                      "tools/net8.0/tool.dll"],
        }
        libraries = {"Synthetic.Package/1.0.0": package}
        for child in children:
            operand = os.path.relpath(child, path.parent)
            libraries[Path(child).stem + "/1.0.0"] = {
                "type": "project", "path": operand, "msbuildProject": operand}
        assets = {
            "version": 3, "libraries": libraries,
            "targets": {"net8.0": {"Synthetic.Package/1.0.0": {
                "type": "package", "compile": {"lib/net8.0/Compile.dll": {}},
                "runtime": {"lib/net8.0/_._": {}},
                "runtimeTargets": {"runtimes/linux-arm64/native/x.so": {
                    "assetType": "native", "rid": "linux-arm64"}},
            }}},
            "packageFolders": {"/root/.nuget/packages/": {}},
            "project": {
                "restore": {
                    "projectUniqueName": "/workspace/unreal-engine/" + relative,
                    "projectPath": "/workspace/unreal-engine/" + relative,
                    "frameworks": {"net8.0": {"projectReferences": {
                        "/workspace/unreal-engine/" + child: {
                            "projectPath": "/workspace/unreal-engine/" + child}
                        for child in children}}},
                },
                "frameworks": {"net8.0": {"runtimeIdentifierGraphPath":
                    "/usr/share/dotnet/sdk/8.0.425/PortableRuntimeIdentifierGraph.json"}},
            },
        }
        self.put(assets_path, json.dumps(assets))
        for suffix in (".nuget.g.props", ".nuget.g.targets"):
            self.put(str(path.parent / "obj" / (path.name + suffix)), "<Project/>")
        return assets_path, assets

    def union(self):
        return private.asset_metadata_union(self.root, self.api, deadline=time.monotonic() + 5)

    def test_approved_declared_union_freeze_is_exact_and_not_execution_authority(self):
        path = ROOT / "config/carla/private-link-ubt-assets-20261205.json"
        data = path.read_bytes()
        self.assertEqual(private.identity(data), {
            "bytes": 824466, "sha256": "35ad8f17e6367c4c482382e0f7ddaeae1624ee811504345ad511de733ac7e082"})
        value = private.strict_json(data)
        self.assertEqual(len(value["projects"]), 11)
        self.assertEqual(len(value["packages"]), 123)
        self.assertEqual(sum(len(row["files"]) for row in value["packages"]), 4094)
        self.assertEqual(sum(len(row["used_assets"]) for row in value["packages"]), 1139)
        self.assertEqual(len(value["parent_edges"]), 75)
        self.assertIs(value["build_authorized"], False)
        self.assertEqual(value["status"], "DECLARED_ASSET_UNION_INCOMPLETE")
        imports = {row["value"] for row in value["diagnostics"] if row["kind"] == "UNREAD_PACKAGE_IMPORT"}
        self.assertEqual(len(imports), 14)
        self.assertEqual(sum(row["kind"] == "UNRESOLVED_RUNTIME_ASSET" for row in value["diagnostics"]), 139)

    def test_transitive_assets_edges_beyond_direct_references_are_frozen(self):
        direct = "Engine/Source/Programs/Shared/Direct/Direct.csproj"
        transitive = "Engine/Source/Programs/Shared/Transitive/Transitive.csproj"
        self.project(body='<ProjectReference Include="../Shared/Direct/Direct.csproj"/>')
        self.project(direct, children=[transitive])
        self.project(transitive)
        value = self.union()
        self.assertEqual(len(value["projects"]), 3)
        self.assertEqual(len(value["packages"]), 1)
        self.assertEqual(len(value["packages"][0]["source_assets"]), 3)
        self.assertIn("tools/net8.0/tool.dll", value["packages"][0]["files"])
        self.assertEqual(value["status"], "DECLARED_ASSET_UNION_INCOMPLETE")
        self.assertIs(value["build_authorized"], False)
        self.assertTrue(any(row["child"] == transitive and row["role"] == "assets-transitive-project"
                            for row in value["parent_edges"]))
        self.assertTrue(any(row["placeholder"] for row in value["packages"][0]["used_assets"]))

    def test_escaping_duplicate_and_unknown_package_assets_reject(self):
        path, original = self.project()
        for mode in ("escape", "absolute", "collision", "unknown-role", "missing-role-path",
                     "unresolved-rid", "bool-version", "library-field"):
            with self.subTest(mode=mode):
                assets = copy.deepcopy(original)
                library = assets["libraries"]["Synthetic.Package/1.0.0"]
                target = assets["targets"]["net8.0"]["Synthetic.Package/1.0.0"]
                if mode == "escape":
                    library["files"].append("../escape.dll")
                elif mode == "absolute":
                    library["path"] = "/root/.nuget/packages/escape"
                elif mode == "collision":
                    library["files"].append("LIB/net8.0/Compile.dll")
                elif mode == "unknown-role":
                    target["newRole"] = {}
                elif mode == "missing-role-path":
                    target["compile"]["not-listed.dll"] = {}
                elif mode == "unresolved-rid":
                    target["runtimeTargets"]["runtimes/linux-arm64/native/x.so"].pop("rid")
                elif mode == "bool-version":
                    assets["version"] = True
                else:
                    library["newField"] = "unknown"
                self.put(path, json.dumps(assets))
                with self.assertRaises(ValueError):
                    self.union()

    def test_outside_project_and_inconsistent_duplicate_package_reject(self):
        path, assets = self.project()
        assets["project"]["restore"]["frameworks"]["net8.0"]["projectReferences"] = {
            "/tmp/outside.csproj": {"projectPath": "/tmp/outside.csproj"}}
        self.put(path, json.dumps(assets))
        with self.assertRaisesRegex(ValueError, "outside absolute"):
            self.union()
        child = "Engine/Source/Programs/Shared/Child/Child.csproj"
        self.project(children=[child])
        path, assets = self.project(child)
        assets["libraries"]["Synthetic.Package/1.0.0"]["files"].append("changed.dll")
        self.put(path, json.dumps(assets))
        with self.assertRaisesRegex(ValueError, "duplicate collision"):
            self.union()

    def test_unknown_properties_imports_missing_projects_and_rid_stay_incomplete(self):
        missing = "Engine/Source/Programs/Shared/Missing/Missing.csproj"
        path, assets = self.project(body='<Import Project="$(Unknown)/Ambient.props"/>'
                                         '<PropertyGroup><Tool>$(Unknown)</Tool></PropertyGroup>',
                                    children=[missing])
        assets["runtimes"] = {"unknown-rid": {"#import": ["unknown-parent"]}}
        self.put(path, json.dumps(assets))
        value = self.union()
        kinds = {row["kind"] for row in value["diagnostics"]}
        self.assertTrue({"UNRESOLVED_IMPORT", "UNEVALUATED_PROPERTY", "MISSING_INPUT",
                         "UNRESOLVED_RID_GRAPH", "UNRESOLVED_RUNTIME_ASSET"} <= kinds)
        self.assertFalse(value["build_authorized"])

    def test_package_import_is_bound_to_exact_listed_file_without_reading_cache(self):
        self.project()
        path = Path(private.PROJECT)
        generated = str(path.parent / "obj" / (path.name + ".nuget.g.props"))
        self.put(generated, '<Project><Import Project="$(NuGetPackageRoot)'
                            'synthetic.package/1.0.0/build/Fixed.props"/></Project>')
        read = self.api.regular_file
        paths = []
        def track(path, *args, **kwargs):
            paths.append(path)
            return read(path, *args, **kwargs)
        self.api.regular_file = track
        value = self.union()
        self.assertTrue(all(path.is_relative_to(self.root) for path in paths))
        self.assertTrue(any(row["role"] == "msbuild-import"
                            for row in value["packages"][0]["used_assets"]))
        self.put(generated, '<Project><Import Project="$(NuGetPackageRoot)'
                            'synthetic.package/1.0.0/build/Unknown.props"/></Project>')
        with self.assertRaisesRegex(ValueError, "generated import lacks"):
            self.union()

    def test_first_call_metadata_mutation_during_final_hash_rejects(self):
        path, _ = self.project()
        identity = self.api.file_identity
        changed = [False]
        def mutate(path_, *args, **kwargs):
            if not changed[0]:
                changed[0] = True
                self.put(path, "{}")
            return identity(path_, *args, **kwargs)
        self.api.file_identity = mutate
        with self.assertRaisesRegex(ValueError, "changed during union"):
            self.union()

    def test_metadata_source_symlink_count_byte_and_deadline_bounds(self):
        self.project()
        for name, limit in (("ASSET_RESEARCH_FILES", 1), ("ASSET_RESEARCH_BYTES", 128)):
            with self.subTest(name=name), mock.patch.object(private, name, limit), self.assertRaises(ValueError):
                self.union()
        with self.assertRaisesRegex(ValueError, "time"):
            private.asset_metadata_union(self.root, self.api, deadline=0)
        path = self.root / private.PROJECT
        path.unlink()
        path.symlink_to("/etc/passwd")
        with self.assertRaises(ValueError):
            self.union()


if __name__ == "__main__":
    unittest.main()
