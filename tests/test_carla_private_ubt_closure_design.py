"""Declarative seed and synthetic relocation tests; no build or package content."""

from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "private_closure_design", ROOT / "scripts/carla/private_ubt_closure_design.py")
design = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(design)
private, task = design.private, design.task


class ClosureDesignTests(unittest.TestCase):
    def test_actual_frozen_union_yields_exact_declared_seeds_without_source_or_image_reads(self):
        path = design.inventory.SOURCE_PATHS[private.ASSET_UNION_NAME]
        declaration = task.read_bytes(path)
        def read(requested):
            self.assertEqual(requested, path)
            return declaration
        with mock.patch.object(task, "read_bytes", side_effect=read), \
                mock.patch.object(task, "regular_file", side_effect=AssertionError("no source/image read")):
            value = design.package_seed_proposal()
        self.assertEqual(value["status"], "DECLARED_PACKAGE_MEMBER_SEEDS_ONLY")
        self.assertFalse(value["build_authorized"])
        self.assertFalse(value["copy_authorized"])
        self.assertEqual(value["package_versions"], 123)
        self.assertEqual(value["listed_package_paths"], 4094)
        self.assertEqual(value["used_role_records"], 1139)
        self.assertEqual(value["member_role_records"], 1084)
        self.assertEqual(value["placeholder_role_records"], 55)
        self.assertEqual(value["unique_members"], 246)
        self.assertEqual(value["relative_path_list"], {
            "bytes": 21016, "sha256": "7a5d2aeefd946dd79afcdd0537305460c8821ccb5ff89bc53fd3e72cfd5d127a"})
        paths = [row["relative_path"] for row in value["members"]]
        self.assertEqual(paths, sorted(set(paths)))
        self.assertTrue(set(private.PACKAGE_METADATA_FILES) <= set(paths))
        self.assertTrue(all(row["bytes"] is None and row["sha256"] is None
                            and row["availability"] == "UNMEASURED" for row in value["members"]))
        self.assertEqual(value["future_request_inventory"]["all_HEAD_requests"],
                         2 * (len(value["ancestor_paths"]) + 246))
        self.assertEqual(value["ancestor_paths"], sorted(set(value["ancestor_paths"])))
        self.assertEqual(len(value["ancestor_paths"]), 726)
        artifact = ROOT / "docs/carla-private-ubt-package-seeds-20261205.json"
        self.assertEqual(artifact.read_bytes(), (json.dumps(value, indent=2, sort_keys=True) + "\n").encode())

    @contextmanager
    def synthetic(self, mode="valid"):
        with tempfile.TemporaryDirectory(prefix="closure-design-synthetic-") as directory:
            base = Path(directory)
            project = private.PROJECT
            relative = Path(project)
            assets_path = str(relative.parent / "obj/project.assets.json")
            props = str(relative.parent / "obj" / (relative.name + ".nuget.g.props"))
            targets = str(relative.parent / "obj" / (relative.name + ".nuget.g.targets"))
            original = "/workspace/unreal-engine/" + project
            asset = {
                "project": {"restore": {"projectPath": original, "projectUniqueName": original,
                                       "outputPath": "/workspace/unreal-engine/" + str(relative.parent / "obj"),
                                       "configFilePaths": ["/root/.nuget/NuGet/NuGet.Config"],
                                       "frameworks": {"net8.0": {"projectReferences": {
                                           original: {"projectPath": original}}}}}},
                "packageFolders": {"/root/.nuget/packages/": {}},
            }
            source_bytes = {
                project: b'<Project Sdk="Microsoft.NET.Sdk"><Import Project="../Fixed.props"/></Project>',
                assets_path: json.dumps(asset).encode(),
                props: (b'<Project><PropertyGroup><NuGetPackageRoot>/root/.nuget/packages/</NuGetPackageRoot>'
                        b'<PkgFixed>/root/.nuget/packages/fixed/1</PkgFixed></PropertyGroup>'
                        b'<ItemGroup><SourceRoot Include="/root/.nuget/packages/"/></ItemGroup></Project>'),
                targets: b"<Project/>",
            }
            if mode == "entity":
                source_bytes[project] = b'<!DOCTYPE Project [<!ENTITY e "x">]><Project>&e;</Project>'
            union = {
                "sources": {name: private.identity(data) for name, data in source_bytes.items()},
                "projects": {project: {}}, "parent_edges": [], "framework_graphs": list(design.SDK_SEEDS[2:]),
                "diagnostics": [], "source_items": [
                    {"source": project, "operand": "../Shared/MetaData.cs", "role": "Compile", "attributes": {}},
                    {"source": project, "operand": "**/*.cs", "role": "Compile", "attributes": {}},
                ],
                "packages": [{
                    "path": "fixed/1", "files": ["lib/a.dll"], "used_assets": [
                        {"path": "lib/a.dll", "role": role, "source_assets": assets_path,
                         "metadata": {}, "target": "net8.0"} for role in ("compile", "runtime")
                    ],
                }],
            }
            for name, data in source_bytes.items():
                path = base / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            declaration = base / "union.json"
            declaration.write_text(json.dumps(union))
            if mode == "drift":
                (base / project).write_bytes(b"drift")
            if mode == "escape":
                union["sources"]["../escape"] = private.identity(b"")
                declaration.write_text(json.dumps(union))
            with mock.patch.object(design, "SOURCE_ROOT", base), \
                    mock.patch.dict(design.inventory.SOURCE_PATHS, {private.ASSET_UNION_NAME: declaration}), \
                    mock.patch.object(private, "metadata_cohort") as cohort, \
                    mock.patch.object(design.inventory.runner.subprocess, "Popen") as popen:
                try:
                    yield design.proposal, cohort
                finally:
                    popen.assert_not_called()

    def test_synthetic_structured_assets_keys_values_and_generated_xml_mapping(self):
        with self.synthetic() as (generate, cohort):
            value = generate()
        cohort.assert_called_once()
        self.assertFalse(value["build_authorized"])
        self.assertEqual(value["research"]["files"], 4)
        self.assertLess(value["research"]["bytes_including_declaration_and_revalidation"], 4*1024**2)
        self.assertEqual(value["sdk_declarations"][0]["value"], "Microsoft.NET.Sdk")
        self.assertEqual(value["sdk_declarations"][0]["status"], "IMPLICIT_CLOSURE_UNFROZEN")
        row = value["assets_relocations"][0]
        self.assertTrue(any(item["kind"] == "key" for item in row["exact_path_fields"]))
        self.assertTrue(all(item["private"].startswith(("/output/private-ubt/source",
                                                       "/task/private-ubt-packages"))
                            for item in row["exact_path_fields"]))
        self.assertEqual(row["config_file_paths"], ["/root/.nuget/NuGet/NuGet.Config"])
        self.assertFalse(value["unresolved_nuget_configuration"]["content_read_authorized"])
        self.assertEqual(len(value["generated_xml_relocations"]), 3)
        self.assertEqual(value["source_items"][0]["mapping"], "LITERAL_CANDIDATE_UNMEASURED")
        self.assertEqual(value["source_items"][1]["mapping"], "UNEVALUATED")
        self.assertEqual(value["package_member_proposal"]["unique_used_members"], 1)
        self.assertEqual(len(value["package_member_proposal"]["members"][0]["roles"]), 2)
        self.assertFalse(value["future_evaluator"]["authorized"])
        self.assertFalse(value["future_evaluator"]["currently_can_prove_closure"])
        self.assertFalse(value["sdk_seed_copy_proposal"]["copy_authorized"])

    def test_synthetic_metadata_drift_path_escape_and_entities_refuse_without_process(self):
        for mode in ("drift", "escape", "entity"):
            with self.subTest(mode=mode), self.synthetic(mode) as (generate, _), self.assertRaises(ValueError):
                generate()

    def test_unlisted_sdk_and_configuration_paths_are_proposals_only(self):
        self.assertEqual(design.SDK_SEEDS, (
            "/usr/share/dotnet/sdk/8.0.425/Sdks/Microsoft.NET.Sdk/Sdk/Sdk.props",
            "/usr/share/dotnet/sdk/8.0.425/Sdks/Microsoft.NET.Sdk/Sdk/Sdk.targets",
            "/usr/share/dotnet/sdk/8.0.425/PortableRuntimeIdentifierGraph.json",
        ))
        self.assertTrue(set(design.SDK_SEEDS).isdisjoint(private.metadata_paths()))
        self.assertNotIn("/root/.nuget/NuGet/NuGet.Config", private.metadata_paths())


if __name__ == "__main__":
    unittest.main()
