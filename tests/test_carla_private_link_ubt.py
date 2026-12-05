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
from types import SimpleNamespace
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
        self.put(name, "<Project>" + body + "</Project>")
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
        self.expected_dotnet = {"image_id": private.IMAGE_ID, "path": "/usr/share/dotnet/dotnet",
                                "resolved_path": "/usr/share/dotnet/dotnet",
                                **private.identity(b"synthetic dotnet identity")}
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
                    initial_free=0, catalog=catalog, patch=patch, expected_dotnet=self.expected_dotnet)
            def validate(descriptor):
                return private.validate_private_ubt(
                    self.output, self.api.ROOTS, descriptor, task_api=self.api,
                    catalog=catalog, patch=patch, deadline=deadline, expected_dotnet=self.expected_dotnet)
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

    def test_private_selected_and_link_api_share_hash_and_deadline_allowance(self):
        path = self.base / "hashed-file"
        build.put(path, b"12345678")
        with mock.patch.object(task, "MAX_HASH_BYTES", 20):
            api = task.shared_proof_api(time.monotonic() + 5)
            api.file_identity(path)
            api.file_identity(path)
            self.assertEqual(api.hash_budget["bytes"], 16)
            with self.assertRaises(ValueError):
                api.file_identity(path)
        with self.assertRaisesRegex(ValueError, "deadline"):
            task.shared_proof_api(0).file_identity(path)
        self.assertEqual(task.evidence_api().file_identity(path)["bytes"], 8)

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


class PackageMetadataTests(unittest.TestCase):
    setUp = PrivateLinkTests.setUp
    identifier = "b" * 64

    @staticmethod
    def response(index=0, *, stat=None, extra=b""):
        stat = stat if stat is not None else {
            "name": Path(private.metadata_parent_paths()[index]).name, "size": 0,
            "mode": (1 << 31) | 0o700, "mtime": "2026-12-05T00:00:00Z", "linkTarget": ""}
        return (b"HTTP/1.1 200 OK\r\nServer: Docker/27.5.1 (linux)\r\nApi-Version: 1.47\r\n"
                b"X-Docker-Container-Path-Stat: " + private.base64.b64encode(json.dumps(stat).encode())
                + b"\r\n" + extra + b"\r\n")

    def parents(self):
        return [private.parse_parent_head(self.identifier, index,
                                         private.parent_head_request(self.identifier, index),
                                         self.response(index))
                for index in range(len(private.metadata_parent_paths()))]

    def packet(self):
        input_dir = self.base / "input"
        for relative in private.PACKAGE_METADATA_FILES:
            private.mkdir_private((input_dir / private.PACKAGE_METADATA_COPY / relative).parent, self.api)
            build.put(input_dir / private.PACKAGE_METADATA_COPY / relative, b"<Project/>")
            (input_dir / private.PACKAGE_METADATA_COPY / relative).chmod(0o600)
        value = {"schema_version": 1, "profile": private.PROFILE, "image_id": private.IMAGE_ID,
                 "container_id": self.identifier, "source_root": str(private.PACKAGE_METADATA_ROOT),
                 "before": self.parents(), "after": self.parents()}
        parent_data = json.dumps(value).encode()
        build.put(input_dir / private.PACKAGE_PARENT_MANIFEST, parent_data)
        files = private.metadata_file_seal(
            input_dir / private.PACKAGE_METADATA_COPY, self.api, deadline=time.monotonic() + 5)
        manifest = {
            "schema_version": 1, "profile": private.PROFILE, "status": "METADATA_COPIED_UNEVALUATED",
            "declaration": private.ASSET_UNION_IDENTITY, "image_id": private.IMAGE_ID,
            "container_id": self.identifier, "source_root": str(private.PACKAGE_METADATA_ROOT),
            "inspections": {"before": private.identity(b"inspection"), "after": private.identity(b"inspection")},
            "parent_evidence": {"path": private.PACKAGE_PARENT_MANIFEST, **private.identity(parent_data)},
            "files": [{"source_path": source, "relative_path": relative, **files[source]}
                      for source, relative in zip(private.metadata_paths(), private.PACKAGE_METADATA_FILES)],
        }
        build.put(input_dir / private.PACKAGE_METADATA_MANIFEST, json.dumps(manifest).encode())
        return input_dir, manifest

    def test_exact_frozen_cohort_manifest_and_task_copy_only_loading(self):
        data = (ROOT / "config/carla" / private.ASSET_UNION_NAME).read_bytes()
        self.assertEqual(len(private.metadata_cohort(data)), 14)
        self.assertEqual(len(private.metadata_parent_paths()), 41)
        with self.assertRaises(ValueError):
            private.metadata_cohort(data + b" ")
        input_dir, manifest = self.packet()
        value = private.load_copied_metadata(input_dir, self.api, deadline=time.monotonic() + 5)
        self.assertEqual(value["portable"], manifest)
        self.assertEqual(value["portable"]["status"], "METADATA_COPIED_UNEVALUATED")
        self.assertNotIn("files_root", json.dumps(value))
        self.assertEqual(private.inspect_metadata_document(b"<Project/>", 0)["build_authorized"], False)

    def test_declarative_xml_never_evaluates_tasks_properties_or_new_imports(self):
        for data in (
            b'<!DOCTYPE Project [<!ENTITY x "x">]><Project>&x;</Project>',
            b'<Project><Target Name="Build"/></Project>', b'<Project><UsingTask/></Project>',
            b'<Project><Exec Command="anything"/></Project>',
            b'<Project><Property>$([System.IO.File]::ReadAllText("/etc/passwd"))</Property></Project>',
            b'<Project><Import Project="$(Unknown)/not-fixed.props"/></Project>',
            b'<Project><Import Project="/root/.nuget/packages/new/1/new.props"/></Project>',
            b'<Project><Property>$(Unknown)</Property></Project>',
            "<Project/>".encode("utf-16"), bytes(private.PACKAGE_METADATA_MAX_FILE + 1),
        ):
            with self.subTest(data=data[:100]), self.assertRaises((ValueError, private.ET.ParseError)):
                private.inspect_metadata_document(data, 0)
        approved = ('<Project><Import Project="$(NuGetPackageRoot)'
                    + private.PACKAGE_METADATA_FILES[1] + '"/></Project>').encode()
        self.assertEqual(private.inspect_metadata_document(approved, 0)["imports"],
                         [private.metadata_paths()[1]])

    def test_parent_stat_go_modes_exact_types_name_and_link_target(self):
        request = private.parent_head_request(self.identifier, 0)
        baseline = {"name": "root", "size": 0, "mode": (1 << 31) | 0o700,
                    "mtime": "2026-12-05T00:00:00Z", "linkTarget": ""}
        for key, value in (("mode", True), ("mode", float(1 << 31)), ("mode", 0o40700),
                           ("mode", (1 << 31) | (1 << 27)), ("linkTarget", "/elsewhere"),
                           ("size", False), ("size", -1), ("name", "wrong"), ("mtime", True)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                private.parse_parent_head(self.identifier, 0, request,
                                          self.response(stat={**baseline, key: value}))

    def test_parent_raw_http_size_duplicate_status_base64_and_unknown_daemon_reject(self):
        request, good = private.parent_head_request(self.identifier, 0), self.response()
        cases = [
            good.replace(b"200 OK", b"302 Found"), good + b"body", good + bytes(16384),
            self.response(extra=b"Content-Length: 5\r\n"),
            self.response(extra=b"Transfer-Encoding: chunked\r\n"),
            self.response(extra=b"Api-Version: 1.47\r\n"),
            good.replace(b"Docker/27.5.1", b"Docker/unknown"),
            good.replace(b"Api-Version: 1.47", b"Api-Version: 99.99"),
            good.replace(b"X-Docker-Container-Path-Stat: ", b"X-Docker-Container-Path-Stat: !"),
        ]
        for data in cases:
            with self.subTest(data=data[:100]), self.assertRaises(ValueError):
                private.parse_parent_head(self.identifier, 0, request, data)
        duplicate = b'{"name":"root","name":"root","size":0,"mode":2147484096,"mtime":"x","linkTarget":""}'
        prefix = good.split(b"X-Docker-Container-Path-Stat: ")[0] + b"X-Docker-Container-Path-Stat: "
        for data in (duplicate, b" " * (private.PARENT_STAT_MAX + 1)):
            with self.assertRaises(ValueError):
                private.parse_parent_head(self.identifier, 0, request,
                                          prefix + private.base64.b64encode(data) + b"\r\n\r\n")

    def test_parent_request_rejects_slash_coercion_and_container_path_injection(self):
        request = private.parent_head_request(self.identifier, 0)
        for raw in (request.replace(b"path=/root ", b"path=/root/ "),
                    request.replace(b"path=/root ", b"path=/root/. "),
                    request.replace(b"HEAD ", b"GET ")):
            with self.assertRaises(ValueError):
                private.parse_parent_head(self.identifier, 0, raw, self.response())
        for identifier, index in (("b" * 63 + "/", 0), ("b" * 64 + "\r\nX:x", 0),
                                   (self.identifier, True), (self.identifier, 41), (self.identifier, -1)):
            with self.assertRaises(ValueError):
                private.parent_head_request(identifier, index)

    def test_parent_complete_before_after_and_manifest_forgery_reject(self):
        input_dir, manifest = self.packet()
        path = input_dir / private.PACKAGE_PARENT_MANIFEST
        original = json.loads(path.read_bytes())
        for mode in ("missing", "changed", "forged", "wrong-cid"):
            value = copy.deepcopy(original)
            if mode == "missing":
                value["before"].pop()
            elif mode == "changed":
                record = self.parents()[0]
                record = private.parse_parent_head(self.identifier, 0,
                    private.parent_head_request(self.identifier, 0), self.response(stat={
                        "name": "root", "size": 4096, "mode": (1 << 31) | 0o700,
                        "mtime": "2026-12-05T00:00:00Z", "linkTarget": ""}))
                value["after"][0] = record
            elif mode == "forged":
                value["after"][0]["stat"]["size"] = 123
            else:
                value["container_id"] = "c" * 64
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                private.validate_parent_evidence(json.dumps(value).encode(), self.identifier)
        files = private.metadata_file_seal(input_dir / private.PACKAGE_METADATA_COPY, self.api,
                                           deadline=time.monotonic() + 5)
        for mode in ("bool", "wrong-source", "local-path", "unknown-field", "parent-path"):
            value = copy.deepcopy(manifest)
            if mode == "bool":
                value["files"][0]["bytes"] = True
            elif mode == "wrong-source":
                value["files"][0]["source_path"] = "/root/other"
            elif mode == "local-path":
                value["files_root"] = str(input_dir)
            elif mode == "parent-path":
                value["parent_evidence"]["path"] = "../outside"
            else:
                value["extra"] = "unknown"
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                private.validate_metadata_manifest(json.dumps(value).encode(), files)

    def test_private_tree_first_call_extra_and_late_file_mutation_reject(self):
        input_dir, _ = self.packet()
        root = input_dir / private.PACKAGE_METADATA_COPY
        identity = self.api.file_identity
        first = [None]
        def mutate(path, *args, **kwargs):
            if first[0] is None:
                first[0] = path
            elif path != first[0]:
                build.put(first[0], b"mutated after hashing")
            return identity(path, *args, **kwargs)
        self.api.file_identity = mutate
        with self.assertRaisesRegex(ValueError, "changed during other-file"):
            private.metadata_file_seal(root, self.api, deadline=time.monotonic() + 5)
        self.api.file_identity = identity
        triggered = [False]
        def add(path, *args, **kwargs):
            if not triggered[0]:
                triggered[0] = True
                build.put(root / "unlisted.xml", b"x")
            return identity(path, *args, **kwargs)
        self.api.file_identity = add
        with self.assertRaisesRegex(ValueError, "directory changed"):
            private.metadata_file_seal(root, self.api, deadline=time.monotonic() + 5)

    def test_fixed_socket_head_protocol_shared_bounds_timeout_and_cancel(self):
        class Socket:
            def __init__(inner, data):
                inner.data, inner.closed, inner.sent, inner.connected = data, False, None, None
            def __enter__(inner):
                return inner
            def __exit__(inner, *args):
                inner.closed = True
            def settimeout(inner, value):
                self.assertGreater(value, 0)
                self.assertLessEqual(value, 0.25)
            def connect(inner, path):
                inner.connected = path
            def sendall(inner, data):
                inner.sent = data
            def recv(inner, size):
                data, inner.data = inner.data[:size], inner.data[size:]
                return data
        docker = object.__new__(runner.DockerCLI)
        watcher = type("Watcher", (), {"sample": mock.Mock()})()
        for mode in ("success", "raw", "metadata", "count", "deadline", "socket", "endpoint"):
            channel, state, budget = Socket(self.response()), {}, {}
            if mode == "metadata":
                budget["metadata_bytes"] = runner.BUILTIN_MAX_METADATA
            if mode == "count":
                budget["parent_head_requests"] = 82
            if mode == "raw":
                channel.data += b"x" * private.PARENT_RAW_MAX
            with self.subTest(mode=mode), \
                    mock.patch.object(runner.socket, "socket", return_value=channel) as factory, \
                    mock.patch.object(runner, "DOCKER_ENDPOINT",
                                      "unix:///other" if mode == "endpoint" else "unix:///var/run/docker.sock"):
                if mode == "socket":
                    channel.connect = mock.Mock(side_effect=OSError("synthetic unavailable socket"))
                if mode == "success":
                    row = docker._package_parent_head(
                        self.identifier, 0, private, deadline=time.monotonic() + 2,
                        watcher=watcher, state=state, budget=budget)
                    self.assertEqual(row["path"], "/root")
                    self.assertEqual(channel.connected, "/var/run/docker.sock")
                    self.assertEqual(channel.sent, private.parent_head_request(self.identifier, 0))
                    self.assertGreater(budget["metadata_bytes"], len(self.response()))
                else:
                    with self.assertRaises((OSError, ValueError)):
                        docker._package_parent_head(
                            self.identifier, 0, private, deadline=0 if mode == "deadline" else time.monotonic() + 2,
                            watcher=watcher, state=state, budget=budget)
                if factory.called:
                    self.assertTrue(channel.closed)

    def test_metadata_parser_exact_basename_index_size_and_shared_budget(self):
        extractor = build.ImageBuiltinTarTests()
        extractor.base, extractor.scenario = self.base, 0
        for mode in ("valid", "path", "link", "size", "incremental", "aggregate"):
            with self.subTest(mode=mode), extractor.extraction_case() as (artifacts, watcher):
                copy_root = artifacts.pins.mkdir(artifacts.path / "input", private.PACKAGE_METADATA_COPY)
                relative = Path(private.PACKAGE_METADATA_FILES[0])
                for depth in range(1, len(relative.parts)):
                    current = Path(*relative.parts[:depth])
                    artifacts.pins.mkdir(copy_root / current.parent, current.name)
                name = relative.name if mode != "path" else "bad/" + relative.name
                data = b"<Project/>" if mode != "size" else bytes(private.PACKAGE_METADATA_MAX_FILE + 1)
                kind = build.tarfile.SYMTYPE if mode == "link" else build.tarfile.REGTYPE
                archive = build.builtin_tar([(name, kind, data, "")])
                budget = {"package_metadata_payload": private.PACKAGE_METADATA_MAX_BYTES} \
                    if mode == "incremental" else {"payload_bytes": task.BUILTIN_MAX_BYTES} \
                    if mode == "aggregate" else {}
                if mode == "valid":
                    files = runner.extract_builtin_tar(io.BytesIO(archive), artifacts, deadline=time.monotonic()+5,
                                                       watcher=watcher, metadata_index=0, budget=budget)
                    self.assertEqual(set(files), {private.metadata_paths()[0]})
                    self.assertEqual((copy_root / relative).read_bytes(), data)
                else:
                    with self.assertRaises(ValueError):
                        runner.extract_builtin_tar(io.BytesIO(archive), artifacts, deadline=time.monotonic()+5,
                                                   watcher=watcher, metadata_index=0, budget=budget)

    def test_fixed_metadata_copy_python_protocol_preserves_exit_and_exact_argv(self):
        actual_popen = subprocess.Popen
        extractor = build.ImageBuiltinTarTests()
        extractor.base, extractor.scenario = self.base, 0
        for mode in ("success", "exit", "timeout"):
            with self.subTest(mode=mode), extractor.extraction_case() as (artifacts, watcher):
                root = artifacts.pins.mkdir(artifacts.path / "input", private.PACKAGE_METADATA_COPY)
                relative = Path(private.PACKAGE_METADATA_FILES[0])
                for depth in range(1, len(relative.parts)):
                    child = Path(*relative.parts[:depth])
                    artifacts.pins.mkdir(root / child.parent, child.name)
                archive = build.builtin_tar([(relative.name, build.tarfile.REGTYPE, b"<Project/>", "")])
                program = (
                    "import sys,time;sys.stdout.buffer.write(" + repr(archive) + ");sys.stdout.flush();"
                    + ("time.sleep(5)" if mode == "timeout" else "sys.exit(7)" if mode == "exit" else "sys.exit(0)")
                )
                children, commands = [], []
                def popen(args, **kwargs):
                    commands.append(args)
                    process = actual_popen([sys.executable, "-I", "-B", "-S", "-c", program],
                                           preexec_fn=fixture.child_limits, **kwargs)
                    children.append(process)
                    return process
                docker = object.__new__(runner.DockerCLI)
                docker.prefix, docker.client_fds = ["synthetic-docker"], ()
                deadline = time.monotonic() + (0.05 if mode == "timeout" else 5)
                state, budget = {}, {}
                with mock.patch.object(runner.subprocess, "Popen", side_effect=popen):
                    def copy():
                        return docker.copy_package_metadata(
                            self.identifier, 0, lambda stream: runner.extract_builtin_tar(
                                stream, artifacts, deadline=deadline, watcher=watcher,
                                metadata_index=0, budget=budget),
                            deadline=deadline, watcher=watcher, stderr=io.BytesIO(), state=state, budget=budget)
                    if mode == "success":
                        copy()
                    else:
                        with self.assertRaises(ValueError):
                            copy()
                self.assertEqual(commands[0], ["synthetic-docker", "container", "cp",
                                             self.identifier + ":" + private.metadata_paths()[0], "-"])
                self.assertEqual(state["raw_returncode"], 0 if mode == "success" else 7 if mode == "exit" else -9)
                self.assertIsNotNone(children[0].poll())
                self.assertFalse((artifacts.path / "input" / private.PACKAGE_METADATA_MANIFEST).exists())

    def test_socket_read_timeout_uses_shared_deadline_and_closes(self):
        channel = mock.MagicMock()
        channel.__enter__.return_value = channel
        channel.recv.side_effect = runner.socket.timeout()
        clock = [100.0]
        def now():
            clock[0] += 0.02
            return clock[0]
        docker = object.__new__(runner.DockerCLI)
        state, budget = {}, {}
        with mock.patch.object(runner.socket, "socket", return_value=channel), \
                mock.patch.object(runner.time, "monotonic", side_effect=now), \
                self.assertRaisesRegex(ValueError, "timeout"):
            docker._package_parent_head(self.identifier, 0, private, deadline=100.15,
                                        watcher=mock.Mock(), state=state, budget=budget)
        channel.__exit__.assert_called_once()
        self.assertIn("error", state)


class SharedFailureRetentionTests(unittest.TestCase):
    setUp = PrivateLinkTests.setUp

    def put(self, name, data):
        path = self.output / name
        private.mkdir_private(path.parent, self.api)
        build.put(path, data if type(data) is bytes else bytes(data))
        path.chmod(0o600)
        return path

    def total(self):
        return sum(path.stat().st_size for root in ("private-ubt", "selected", "link")
                   if (self.output / root).exists()
                   for path in (self.output / root).rglob("*") if path.is_file())

    def api_limits(self):
        self.api.MAX_JSON, self.api.MAX_LOG, self.api.MAX_FILE, self.api.MAX_ENTRIES = 64, 128, 4096, 1000

    def test_root_p2_first_call_link_cleanup_counts_private_tree_and_raw_exit(self):
        self.put("selected/compile.o", 100)
        private_file = self.put("private-ubt/source/bin/generated.dll", 800)
        self.put("link/final.elf", 400)
        raw = b'{"kind":"final-link","exit":7}\n'
        self.put("link/exit.json", raw)
        self.api_limits()
        self.api.MAX_JSON = 32
        context = SimpleNamespace(output=self.output, api=self.api, parser=SimpleNamespace(_json=task.strict_json))
        with mock.patch.object(fixture.link, "DERIVED_BYTES", 1024):
            fixture.link.preserve_partial(context)
        self.assertEqual(self.total(), 991)
        self.assertEqual(private_file.stat().st_size, 800)
        self.assertEqual((self.output / "link/exit.json").read_bytes(), raw)
        self.assertLess((self.output / "link/final.elf").stat().st_size, 400)

    def test_combined_link_failure_preserves_complete_validated_stage_provenance(self):
        source = self.put("private-ubt/source/Frozen.cs", 800)
        selected = self.put("selected/replay.o", 100)
        self.put("link/final.elf", 400)
        self.put("link/link-evidence.json", b"invalid success seal")
        raw = b'{"kind":"final-link","exit":7}\n'
        self.put("link/exit.json", raw)
        self.api_limits()
        identities = (source.read_bytes(), selected.read_bytes())
        with mock.patch.object(private, "MAX_DERIVED", 1024):
            value = private.retain_failed_products(self.output, self.api, sealed_private=True, sealed_selected=True)
        self.assertLessEqual(self.total(), 1024)
        self.assertEqual((source.read_bytes(), selected.read_bytes()), identities)
        self.assertEqual((self.output / "link/exit.json").read_bytes(), raw)
        self.assertFalse((self.output / "link/link-evidence.json").exists())
        self.assertTrue(value["sealed_private_preserved"])
        self.assertGreater(value["truncated_files"], 0)

    def test_failed_bootstrap_generated_bulk_is_bounded_and_original_source_preserved(self):
        original = self.base / "original-source"
        build.put(original, b"unchanged original")
        self.put("private-ubt/source/generated.dll", 1600)
        self.put("private-ubt/private-ubt.json", b"invalid success seal")
        raw = b'{"exit":7}\n'
        self.put("private-ubt/build-exit.json", raw)
        self.put("private-ubt/build-incomplete.json", b'{"reason":"failed"}\n')
        self.api_limits()
        with mock.patch.object(private, "MAX_DERIVED", 1024):
            private.retain_failed_products(self.output, self.api)
        self.assertLessEqual(self.total(), 1024)
        self.assertEqual((self.output / "private-ubt/build-exit.json").read_bytes(), raw)
        self.assertFalse((self.output / "private-ubt/private-ubt.json").exists())
        self.assertEqual(original.read_bytes(), b"unchanged original")

    def test_selected_collection_failure_shares_private_allowance(self):
        frozen = self.put("private-ubt/source/frozen.dll", 800)
        self.put("selected/replay.o", 600)
        self.put("selected/compile-evidence.json", b"invalid success seal")
        raw = b'{"kind":"compile","exit":9}\n'
        self.put("selected/action-00-compile-exit.json", raw)
        self.put("selected/compile-incomplete.json", b'{"reason":"failed"}\n')
        self.api_limits()
        with mock.patch.object(private, "MAX_DERIVED", 1024):
            private.retain_failed_products(self.output, self.api, sealed_private=True)
        self.assertLessEqual(self.total(), 1024)
        self.assertEqual(frozen.stat().st_size, 800)
        self.assertEqual((self.output / "selected/action-00-compile-exit.json").read_bytes(), raw)
        self.assertFalse((self.output / "selected/compile-evidence.json").exists())

    def test_compound_unsealed_private_selected_link_failure_keeps_all_raw_exits(self):
        raws = {"private-ubt/build-exit.json": b'{"exit":7}\n',
                "selected/action-00-compile-exit.json": b'{"kind":"compile","exit":8}\n',
                "link/exit.json": b'{"kind":"final-link","exit":9}\n'}
        for name, data in raws.items():
            self.put(name, data)
        for name in ("private-ubt/source/generated.dll", "selected/replay.o", "link/final.elf"):
            self.put(name, 800)
        self.api_limits()
        with mock.patch.object(private, "MAX_DERIVED", 1024):
            value = private.retain_failed_products(self.output, self.api)
        self.assertLessEqual(self.total(), 1024)
        self.assertEqual(value["bytes"], self.total())
        for name, data in raws.items():
            self.assertEqual((self.output / name).read_bytes(), data)

    def test_impossible_mandatory_capacity_is_explicit_and_bulk_zeroed(self):
        frozen = self.put("private-ubt/source/frozen.dll", 1200)
        bulk = self.put("link/final.elf", 400)
        raw = b'{"kind":"final-link","exit":7}\n'
        self.put("link/exit.json", raw)
        self.api_limits()
        with mock.patch.object(private, "MAX_DERIVED", 1024), \
                self.assertRaisesRegex(ValueError, "DERIVED_FAILURE_RETENTION_IMPOSSIBLE"):
            private.retain_failed_products(self.output, self.api, sealed_private=True)
        self.assertEqual(bulk.stat().st_size, 0)
        self.assertEqual(frozen.stat().st_size, 1200)
        self.assertEqual((self.output / "link/exit.json").read_bytes(), raw)

    def test_sealed_private_provenance_does_not_protect_later_unsealed_bulk(self):
        source = self.put("private-ubt/source/Frozen.cs", 400)
        extra = self.put("private-ubt/source/obj/new-unsealed.bin", 1800)
        self.api_limits()
        proof = {"source_inputs": {"files": {"Frozen.cs": private.identity(source.read_bytes())}}, "outputs": {}}
        with mock.patch.object(private, "MAX_DERIVED", 1024):
            private.retain_failed_products(self.output, self.api, sealed_private=True, private_proof=proof)
        self.assertEqual(source.stat().st_size, 400)
        self.assertLess(extra.stat().st_size, 1800)
        self.assertLessEqual(self.total(), 1024)

    def test_cleanup_detects_first_call_directory_drift_while_truncating(self):
        self.put("link/final.elf", 1800)
        self.api_limits()
        truncate = os.ftruncate
        def drift(fd, size):
            truncate(fd, size)
            self.put("link/unlisted-late-file", 100)
        with mock.patch.object(private, "MAX_DERIVED", 1024), \
                mock.patch.object(private.os, "ftruncate", side_effect=drift), \
                self.assertRaisesRegex(ValueError, "directory changed"):
            private.retain_failed_products(self.output, self.api)

    def test_cleanup_rejects_symlink_without_mutating_external_bytes(self):
        original = self.base / "outside-derived"
        build.put(original, b"never truncate")
        private.mkdir_private(self.output / "link", self.api)
        (self.output / "link/final.elf").symlink_to(original)
        self.api_limits()
        with mock.patch.object(private, "MAX_DERIVED", 1), self.assertRaisesRegex(ValueError, "link/special"):
            private.retain_failed_products(self.output, self.api)
        self.assertEqual(original.read_bytes(), b"never truncate")


class HostFailureRetentionTests(unittest.TestCase):
    setUp = PrivateLinkTests.setUp
    identifier = "b" * 64

    @contextmanager
    def case(self):
        scenario = len(list(self.base.glob("baseline-*")))
        preparation = self.base / ("baseline-" + str(scenario))
        name = "carla-isolated-fixture"
        attempt = preparation / "output" / name
        attempt.mkdir(mode=0o700, parents=True)
        preparation.chmod(0o700)
        with runner.BindPins([preparation, attempt]) as pins:
            artifacts = runner.AttemptDirectory(attempt, pins)
            artifacts.mkdir("output")
            artifacts.mkdir("input")
            api = task.shared_proof_api(time.monotonic() + 5)
            api.check_disk_budget = mock.Mock()
            state = {"Running": False, "Pid": 0, "Restarting": False, "Paused": False,
                     "Status": "exited", "OOMKilled": True, "ExitCode": 137}
            inspection = {"Id": self.identifier, "Name": "/" + name, "Image": runner.IMAGE_ID,
                          "Config": {"Image": runner.IMAGE_ID, "Labels": runner.labels(name)}, "State": state}
            cleanup = {"stopped": True, "removed": True, "stopped_inspect": inspection,
                       "remove_response": self.identifier}
            def put(relative, data):
                path = attempt / "output" / relative
                private.mkdir_private(path.parent, api)
                build.put(path, data if type(data) is bytes else bytes(data))
                path.chmod(0o600)
                return path
            def run(**kwargs):
                return runner.retain_host_failure(
                    artifacts, pins, preparation, self.identifier, name, cleanup, {},
                    api=api, deadline=kwargs.pop("deadline", time.monotonic() + 5), **kwargs)
            value = SimpleNamespace(artifacts=artifacts, pins=pins, api=api, put=put, run=run,
                                    cleanup=cleanup, output=attempt / "output", preparation=preparation)
            with mock.patch.object(runner, "check_private_support", return_value=(private, {}, b"")), \
                    mock.patch.object(private, "MAX_DERIVED", 4096):
                yield value

    def prior_private(self, case, *, malformed=False):
        relative = "Engine/Source/Programs/UnrealBuildTool/Frozen.cs"
        case.put("private-ubt/source/" + relative, b"frozen private source")
        case.put("private-ubt/bin/UnrealBuildTool.dll", b"frozen output")
        case.put("private-ubt/source/" + private.OUTPUT + "/UnrealBuildTool.dll", b"frozen output")
        value = {"schema_version": 1, "profile": private.PROFILE, "source_commit": private.SOURCE_COMMIT,
                 "status": "PRIVATE_UBT_BUILT", "source_inputs": {"files": {
                     relative: private.identity(b"frozen private source")}},
                 "outputs": {"UnrealBuildTool.dll": private.identity(b"frozen output")}}
        if malformed:
            value["source_inputs"]["files"] = {"../../outside": private.identity(b"x")}
        data = json.dumps(value, sort_keys=True).encode()
        manifest = case.put("private-ubt/private-ubt.json", data)
        return manifest, data, value

    def test_oom_missing_task_result_and_monitor_kill_keep_container_exit_separate(self):
        for reason in ("OOM", "host-monitor-kill"):
            with self.subTest(reason=reason), self.case() as case:
                case.cleanup["stopped_inspect"]["State"]["OOMKilled"] = reason == "OOM"
                before = copy.deepcopy(case.cleanup)
                bulk = case.put("link/final.elf", 8000)
                value = case.run()
                self.assertEqual(value["status"], "BOUNDED_HOST_FAILURE_PRODUCTS")
                self.assertLessEqual(bulk.stat().st_size, 4096)
                self.assertEqual(value["missing_child_exit"], "UNKNOWN")
                self.assertFalse((case.output / "link/exit.json").exists())
                self.assertFalse((case.output / "task-result.json").exists())
                self.assertEqual(case.cleanup, before)

    def test_stop_remove_wrong_container_and_ancestry_uncertainty_never_mutate(self):
        for mode in ("stop", "remove", "container", "ancestry", "remove-response"):
            with self.subTest(mode=mode), self.case() as case:
                manifest, data, _ = self.prior_private(case)
                bulk = case.put("link/final.elf", 8000)
                if mode == "stop":
                    case.cleanup["stopped"] = False
                elif mode == "remove":
                    case.cleanup["removed"] = False
                elif mode == "container":
                    case.cleanup["stopped_inspect"]["Id"] = "c" * 64
                elif mode == "remove-response":
                    case.cleanup["remove_response"] = "c" * 64
                if mode == "ancestry":
                    with mock.patch.object(case.pins, "check", side_effect=ValueError("fixture ancestry drift")):
                        value = case.run()
                else:
                    value = case.run()
                self.assertEqual(value["status"], "INCOMPLETE")
                self.assertEqual(manifest.read_bytes(), data)
                self.assertEqual(bulk.stat().st_size, 8000)
                self.assertFalse((manifest.parent / private.FAILED_PRIVATE_PROVENANCE).exists())

    def test_source_drift_backup_is_exact_and_known_private_map_stays_mandatory(self):
        with self.case() as case:
            manifest, data, _ = self.prior_private(case)
            bulk = case.put("private-ubt/source/obj/unsealed.bin", 8000)
            with mock.patch.object(private, "validate_private_ubt", side_effect=ValueError("fixture source drift")):
                value = case.run()
            self.assertEqual(value["status"], "BOUNDED_HOST_FAILURE_PRODUCTS", value)
            self.assertEqual(value["verification"], "INCOMPLETE")
            backup = manifest.parent / private.FAILED_PRIVATE_PROVENANCE
            self.assertEqual(backup.read_bytes(), data)
            self.assertFalse(manifest.exists())
            self.assertEqual(value["private_failure_backup"]["sha256"], private.identity(data)["sha256"])
            self.assertEqual((case.output / "private-ubt/bin/UnrealBuildTool.dll").read_bytes(), b"frozen output")
            self.assertEqual((case.output / "private-ubt/source/" / private.ROOT_SOURCE).exists(), False)
            self.assertLess(bulk.stat().st_size, 8000)
            self.assertFalse(value["retention"]["sealed_private_preserved"])
            self.assertTrue(value["retention"]["prior_private_bytes_preserved"])

    def test_verified_private_provenance_stays_at_original_name(self):
        with self.case() as case:
            manifest, data, proof = self.prior_private(case)
            case.put("link/final.elf", 8000)
            with mock.patch.object(private, "validate_private_ubt", return_value=proof):
                value = case.run()
            self.assertEqual(value["status"], "BOUNDED_HOST_FAILURE_PRODUCTS")
            self.assertEqual(value["verification"], "PRIVATE_PROVENANCE_VERIFIED")
            self.assertEqual(manifest.read_bytes(), data)
            self.assertFalse((manifest.parent / private.FAILED_PRIVATE_PROVENANCE).exists())

    def test_backup_collision_or_symlink_does_not_overwrite_or_remove_success_name(self):
        for mode in ("collision", "symlink"):
            with self.subTest(mode=mode), self.case() as case:
                manifest, data, _ = self.prior_private(case)
                outside = self.base / ("untouched-" + mode)
                build.put(outside, b"never overwrite")
                backup = manifest.parent / private.FAILED_PRIVATE_PROVENANCE
                if mode == "collision":
                    build.put(backup, b"preexisting backup")
                else:
                    backup.symlink_to(outside)
                value = case.run()
                self.assertEqual(value["status"], "INCOMPLETE")
                self.assertEqual(manifest.read_bytes(), data)
                self.assertEqual(outside.read_bytes(), b"never overwrite")

    def test_malformed_map_preserves_whole_fixed_private_tree_and_reports_capacity(self):
        with self.case() as case:
            manifest, data, _ = self.prior_private(case, malformed=True)
            bulk = case.put("private-ubt/source/unknown-prior.bin", 8000)
            outside = self.base / "outside"
            build.put(outside, b"untouched")
            value = case.run()
            self.assertEqual(value["status"], "INCOMPLETE")
            self.assertIn("DERIVED_FAILURE_RETENTION_IMPOSSIBLE", value["error"])
            self.assertGreater(value["actual_bytes"], 4096)
            self.assertEqual(bulk.stat().st_size, 8000)
            self.assertEqual((manifest.parent / private.FAILED_PRIVATE_PROVENANCE).read_bytes(), data)
            self.assertEqual(outside.read_bytes(), b"untouched")

    def test_completed_task_retention_uses_only_validated_read_only_recount(self):
        with self.case() as case:
            manifest, data, _ = self.prior_private(case)
            actual = private.derived_budget(case.output, case.api, reserve_json=False)
            completed = {"status": "BOUNDED_FAILURE_PRODUCTS", "bytes": actual, "limit_bytes": 4096}
            with mock.patch.object(private, "validate_private_ubt") as validate, \
                    mock.patch.object(private, "retain_failed_products") as truncate:
                value = case.run(completed_retention=completed)
            self.assertEqual(value["status"], "READ_ONLY_RECOUNT")
            validate.assert_not_called()
            truncate.assert_not_called()
            self.assertEqual(manifest.read_bytes(), data)

    def test_completed_or_post_cleanup_recount_mismatch_never_claims_bounded(self):
        with self.case() as case:
            case.put("link/final.elf", 100)
            completed = {"status": "BOUNDED_FAILURE_PRODUCTS", "bytes": 1, "limit_bytes": 4096}
            value = case.run(completed_retention=completed)
            self.assertEqual(value["status"], "INCOMPLETE")
            self.assertIn("read-only recount mismatch", value["error"])
            self.assertEqual((case.output / "link/final.elf").stat().st_size, 100)
        with self.case() as case:
            case.put("link/final.elf", 8000)
            with mock.patch.object(private, "derived_budget", return_value=123):
                value = case.run()
            self.assertEqual(value["status"], "INCOMPLETE")
            self.assertIn("post-cleanup", value["error"])

    def test_selected_proof_is_preserved_only_after_independent_validation(self):
        for accepted in (True, False):
            with self.subTest(accepted=accepted), self.case() as case:
                selected = case.put("selected/compile-evidence.json", b"synthetic selected proof")
                replay = case.put("selected/replay.o", 400)
                case.put("artifacts-before.jsonl", b"")
                case.put("artifacts-after.jsonl", b"")
                case.put("link/final.elf", 8000)
                evidence = SimpleNamespace(validate_selected_evidence=mock.Mock(
                    side_effect=None if accepted else ValueError("synthetic proof drift")))
                value = case.run(support=(None, evidence, {}, {}), image_builtins={"synthetic": True})
                self.assertEqual(value["status"], "BOUNDED_HOST_FAILURE_PRODUCTS")
                self.assertEqual(selected.exists(), accepted)
                self.assertEqual(value["retention"]["sealed_selected_preserved"], accepted)
                if accepted:
                    self.assertEqual(replay.stat().st_size, 400)

    def test_expired_hash_or_disk_allowance_is_explicit_without_loss(self):
        for mode in ("hash", "disk", "time", "traversal"):
            with self.subTest(mode=mode), self.case() as case:
                manifest, data, _ = self.prior_private(case)
                if mode == "hash":
                    case.api.hash_budget["bytes"] = case.api.MAX_HASH_BYTES
                elif mode == "disk":
                    case.api.check_disk_budget.side_effect = ValueError("synthetic disk allowance")
                elif mode == "traversal":
                    case.api.cleanup_entry_remaining = 0
                with mock.patch.object(private, "validate_private_ubt", side_effect=ValueError("source drift")):
                    value = case.run(**({"deadline": 0} if mode == "time" else {}))
                self.assertEqual(value["status"], "INCOMPLETE")
                self.assertEqual(manifest.read_bytes(), data)
                self.assertFalse((manifest.parent / private.FAILED_PRIVATE_PROVENANCE).exists())


if __name__ == "__main__":
    unittest.main()
