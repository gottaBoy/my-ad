"""Small schema-2 copies and frozen-catalog negatives; no UE tools or full preparation."""

import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from tests import test_carla_isolated_preparation as fixtures


prepare = fixtures.prepare
profile = prepare.compile_profile
ROOT = fixtures.ROOT
CATALOG = ROOT / "config/carla" / profile.CATALOG_NAME
PINNED_INPUTS = prepare.pinned_compile_inputs


class CatalogTests(unittest.TestCase):
    def test_frozen_catalog_and_contract_paths(self):
        catalog = profile.load_catalog(CATALOG)
        self.assertEqual(len(profile.effective_identities(catalog)), 17)
        self.assertEqual(len(profile.vulkan_identities(catalog)), 11)
        self.assertEqual(len(profile.SELECTED_TUS), 6)
        self.assertEqual(len(profile.FIXED_EVIDENCE_PATHS), 28)
        self.assertEqual(profile.identity(CATALOG.read_bytes()),
                         {"bytes": profile.CATALOG_BYTES, "sha256": profile.CATALOG_SHA256})
        self.assertEqual(profile.identity(profile.TARGET_INSERTION), {
            "bytes": 352, "sha256": "8c2d1580ca11452e5b93bf5c1798d6b205cd9d7b27e5c6dcf79bece2c32a2b7b"})
        pipeline = next(row for row in catalog["changes"]
                        if row["path"].endswith("/VulkanPipeline.cpp"))
        self.assertEqual(pipeline["base"], {
            "bytes": 139283, "sha256": "63500c0b2c096ba808cce1de0ca527cb4510b5e81b962b87762bcc58b0570952"})
        self.assertTrue(all(row["source"]["commit"] == profile.SOURCE_COMMIT
                            for row in catalog["patches"]))

    def test_malformed_unknown_and_changed_catalogs_fail_as_value_error(self):
        original = profile.load_catalog(CATALOG)
        mutations = []
        for key, value in (
                ("schema_version", 99), ("schema_version", True), ("profile", "unknown"),
                ("source_commit", "0" * 40), ("changes", None), ("changes", [None]),
                ("vulkan_headers", [{}]), ("patches", [])):
            altered = copy.deepcopy(original)
            altered[key] = value
            mutations.append(prepare.json_bytes(altered))
        altered = copy.deepcopy(original)
        altered["changes"][1]["effective"]["sha256"] = "0" * 64
        mutations.append(prepare.json_bytes(altered))
        mutations.extend((b"[]\n", b"null\n", b'{"schema_version":1,"schema_version":1}\n',
                          b" " * (profile.MAX_CATALOG_BYTES + 1), CATALOG.read_bytes() + b" "))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / profile.CATALOG_NAME
            for data in mutations:
                with self.subTest(data=data[:80]):
                    path.write_bytes(data)
                    with self.assertRaises(ValueError):
                        profile.load_catalog(path)
        altered = copy.deepcopy(original)
        altered["changes"][0]["path"] = "extra"
        with self.assertRaises(ValueError):
            profile.effective_identities(altered)

    def test_catalog_leaf_and_ancestor_symlinks_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "leaf").symlink_to(CATALOG)
            (root / "parent").symlink_to(CATALOG.parent, target_is_directory=True)
            for path in (root / "leaf", root / "parent" / CATALOG.name):
                with self.subTest(path=path), self.assertRaises((OSError, ValueError)):
                    profile.load_catalog(path)

    def test_isolated_python_import_has_no_host_read(self):
        script = ROOT / "scripts/carla/ue_compile_profile.py"
        command = (
            "import importlib.util; from pathlib import Path; "
            f"s=importlib.util.spec_from_file_location('p',{str(script)!r}); "
            "p=importlib.util.module_from_spec(s); s.loader.exec_module(p); "
            "assert len(p.FIXED_EVIDENCE_PATHS)==28"
        )
        subprocess.run(["/usr/bin/python3", "-I", "-B", "-S", "-c", command], check=True,
                       cwd="/", env={"PATH": "/usr/bin:/bin"})

    def test_pinned_input_commit_blob_and_content_mismatch_rejected(self):
        original = profile.load_catalog(CATALOG)
        for mutation in ("commit", "blob", "content"):
            catalog = copy.deepcopy(original)
            row = catalog["patches"][0]
            if mutation == "commit":
                row["source"]["commit"] = "0" * 40
            replies = [b"0" * 40 + b"\n"] if mutation == "blob" else [
                row["source"]["blob"].encode() + b"\n", b"wrong canonical input"]
            with mock.patch.object(prepare, "git_bytes", side_effect=replies), \
                    self.subTest(mutation=mutation), self.assertRaises(ValueError):
                PINNED_INPUTS(catalog, prepare.Budget(prepare.LIMITS, 30))


class CompilePreparationTests(unittest.TestCase):
    def setUp(self):
        fixtures.PreparationTests.setUp(self)
        self.limits.update(max_logical_bytes=32 * 1024**2, max_manifest_bytes=1024**2)
        self.catalog = copy.deepcopy(profile.load_catalog(CATALOG))
        self.base_inputs = {}
        proposed = {}
        guards = {}
        for path, text in profile.GUARDS:
            guards.setdefault(path, []).append(text.encode("ascii"))
        self.pinned = {}
        groups = [[], [], []]
        for root, path in profile.SOURCE_PATHS:
            data = (b"class Target {\n" + profile.TARGET_ANCHOR + b"}\n" if root == "carla"
                    else ("// fixture " + path + "\n").encode())
            self.base_inputs[(root, path)] = data
            fixtures.put(self.sources[root] / path, data)
            addition = b"".join(guards.get(path, [b"// fixed proposal\n"]))
            proposed[(root, path)] = data if root == "carla" else data + addition
            if root == "ue":
                index = (0 if "/RHI/" in path else 1 if path.endswith("/VulkanDebug.cpp") else 2)
                groups[index].append(
                    f"--- a/{path}\n+++ b/{path}\n@@ -1 +1,{1+len(addition.splitlines())} @@\n".encode()
                    + b" " + data + b"".join(b"+" + line for line in addition.splitlines(keepends=True)))
        effective = profile.treat_proposals(proposed)
        heads = {root: subprocess.check_output(
            ["/usr/bin/git", "-C", str(self.sources[root]), "rev-parse", "HEAD"]).decode().strip()
                 for root in ("carla", "ue")}
        for row in self.catalog["changes"]:
            key = (row["root"], row["path"])
            if row["kind"] == "PINNED_HEADER":
                data = ("// header " + row["path"] + "\n").encode()
                self.pinned[row["source"]["path"]] = data
                row["effective"] = profile.identity(data)
            else:
                row["base"] = profile.identity(self.base_inputs[key])
                row["proposal"] = profile.identity(proposed[key])
                row["effective"] = profile.identity(effective[key])
                row["source"]["commit"] = heads[row["root"]]
        for index, row in enumerate(self.catalog["patches"]):
            data = b"".join(groups[index])
            self.pinned[row["source"]["path"]] = data
            row["identity"] = profile.identity(data)
        for row in self.catalog["vulkan_headers"]:
            data = ("// declaration " + row["path"] + "\n").encode()
            fixtures.put(self.sources[row["root"]] / row["path"], data)
            row["identity"] = profile.identity(data)
        content_hash = hashlib.sha256(profile._canonical(self.catalog)).hexdigest()
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(profile, "CATALOG_CONTENT_SHA256", content_hash).start()
        mock.patch.object(prepare, "load_compile_catalog", return_value=self.catalog).start()
        mock.patch.object(prepare, "pinned_compile_inputs", return_value=self.pinned).start()

    def prepare(self, **kwargs):
        return prepare.prepare_baseline(self.sources, self.artifacts, limits=self.limits,
                                        profile=profile.PROFILE, **kwargs)

    completed = fixtures.PreparationTests.completed
    validate = fixtures.PreparationTests.validate
    write_report = fixtures.PreparationTests.write_report
    reseal = fixtures.PreparationTests.reseal

    def rows(self, report, run, field):
        return [json.loads(line) for line in (run / report[field]["path"]).read_bytes().splitlines()]

    def replace_rows(self, report, run, field, rows):
        descriptor = report[field]
        descriptor["entries"] = len(rows)
        self.reseal(report, descriptor, b"".join(prepare.json_bytes(row) for row in rows), run)

    def test_schema2_keeps_original_base_and_seals_effective_origins(self):
        report, run = self.completed()
        self.assertEqual(self.validate(run), report)
        self.assertEqual(report["schema_version"], 2)
        self.assertEqual(report["profile"], profile.PROFILE)
        base = self.rows(report, run, "snapshot_manifest")
        effective = self.rows(report, run, "compile_input_manifest")
        self.assertEqual(len(effective), len(base) + 6)
        self.assertEqual(sum(row.get("origin") == "FIXED_TREATMENT" for row in effective), 11)
        self.assertEqual(sum(row.get("origin") == "PINNED_HEADER" for row in effective), 6)
        for row in effective:
            if row["type"] == "file":
                self.assertEqual(set(row), {"root", "path", "type", "bytes", "sha256", "origin"})
        for key, data in self.base_inputs.items():
            self.assertEqual((self.sources[key[0]] / key[1]).read_bytes(), data)
            self.assertTrue(any((row["root"], row["path"]) == key
                                and row["sha256"] == profile.identity(data)["sha256"] for row in base))
        overlay = json.loads((run / report["compile_overlay"]["path"]).read_bytes())
        self.assertEqual(overlay, prepare.overlay_document(report, self.catalog))
        self.assertTrue(all(row["source"] is None for row in overlay["changes"]
                            if row["kind"] != "PINNED_HEADER"))
        for row in overlay["changes"]:
            if row["kind"] == "PINNED_HEADER":
                self.assertEqual(set(row["source"]), {"commit", "path", "blob"})
        self.assertFalse(any(report["scope"].values()))

    def test_target_cache_omission_precedes_scan_and_keeps_other_tools(self):
        omitted = []
        for row in profile.OMISSIONS:
            directory = self.sources[row["root"]] / row["path"]
            directory.mkdir(parents=True)
            os.mkfifo(directory / "never-open-or-stat")
            omitted.append(directory)
        original_stat = prepare.lstat_safe

        def stat_checked(path):
            self.assertFalse(any(Path(path).is_relative_to(root) for root in omitted))
            return original_stat(path)

        with mock.patch.object(prepare, "lstat_safe", side_effect=stat_checked):
            report, run = self.completed()
            self.validate(run)
        for row in profile.OMISSIONS:
            self.assertFalse((Path(report["snapshot_roots"][row["root"]]) / row["path"]).exists())
            self.assertIn(row, report["selection"]["omissions"])
        self.assertTrue((run / "snapshot/unreal-engine/Engine/Intermediate/Cached.o").exists())

    def test_unknown_profile_unknown_schema_and_profile_mismatch(self):
        with self.assertRaises(ValueError):
            prepare.prepare_baseline(self.sources, self.artifacts, profile="generic-overlay")
        for schema, name in ((3, profile.PROFILE), (True, profile.PROFILE), (2, "control"), (1, profile.PROFILE)):
            report, run = self.completed()
            report.update(schema_version=schema, profile=name)
            self.write_report(report, run)
            with self.subTest(schema=schema, name=name), self.assertRaises(ValueError):
                self.validate(run)

    def test_effective_manifest_tampered_origin_hash_missing_extra_and_base_replacement(self):
        for mutation in ("origin", "hash", "missing", "extra", "base"):
            report, run = self.completed()
            rows = self.rows(report, run, "compile_input_manifest")
            index = next(i for i, row in enumerate(rows) if row.get("origin") == "FIXED_TREATMENT")
            if mutation == "origin":
                rows[index]["origin"] = "ORIGINAL_COPY"
            elif mutation == "hash":
                rows[index]["sha256"] = "0" * 64
            elif mutation == "missing":
                rows.pop(index)
            elif mutation == "extra":
                rows.append({**rows[index], "path": "extra.h"})
            else:
                rows = self.rows(report, run, "snapshot_manifest")
            self.replace_rows(report, run, "compile_input_manifest", rows)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.validate(run, snapshot=False)

    def test_forged_original_manifest_and_extra_overlay_paths_rejected(self):
        for mutation in ("forged-base", "overlay-extra", "overlay-source"):
            report, run = self.completed()
            if mutation == "forged-base":
                rows = self.rows(report, run, "snapshot_manifest")
                index = next(i for i, row in enumerate(rows)
                             if (row["root"], row["path"]) in self.base_inputs)
                rows[index]["sha256"] = "0" * 64
                self.replace_rows(report, run, "snapshot_manifest", rows)
            else:
                descriptor = report["compile_overlay"]
                overlay = json.loads((run / descriptor["path"]).read_bytes())
                if mutation == "overlay-extra":
                    overlay["changes"].append({**overlay["changes"][0], "path": "extra.h"})
                else:
                    overlay["changes"][0]["source"] = self.catalog["changes"][0]["source"]
                self.reseal(report, descriptor, prepare.json_bytes(overlay), run)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                self.validate(run, snapshot=False)

    def test_overlay_boolean_schema_rejected_after_descriptor_update(self):
        report, run = self.completed()
        descriptor = report["compile_overlay"]
        overlay = json.loads((run / descriptor["path"]).read_bytes())
        overlay["schema_version"] = True
        self.reseal(report, descriptor, prepare.json_bytes(overlay), run)
        with self.assertRaisesRegex(ValueError, "fixed overlay receipt differs"):
            self.validate(run)

    def test_effective_float_bytes_rejected_after_both_descriptor_updates(self):
        report, run = self.completed()
        rows = self.rows(report, run, "compile_input_manifest")
        row = next(row for row in rows if row.get("origin") == "FIXED_TREATMENT")
        row["bytes"] = float(row["bytes"])
        self.replace_rows(report, run, "compile_input_manifest", rows)
        descriptor = report["compile_overlay"]
        overlay = json.loads((run / descriptor["path"]).read_bytes())
        overlay["effective_manifest"] = dict(report["compile_input_manifest"])
        self.reseal(report, descriptor, prepare.json_bytes(overlay), run)
        with self.assertRaisesRegex(ValueError, "effective manifest identity/origin differs"):
            self.validate(run)

    def test_overlay_nested_numeric_types_rejected_after_descriptor_update(self):
        for path in (("schema_version",), ("catalog", "bytes"),
                     ("base_manifest", "entries"), ("effective_manifest", "bytes"),
                     ("changes", 0, "base", "bytes")):
            with self.subTest(path=path):
                report, run = self.completed()
                descriptor = report["compile_overlay"]
                overlay = json.loads((run / descriptor["path"]).read_bytes())
                parent = overlay
                for key in path[:-1]:
                    parent = parent[key]
                parent[path[-1]] = float(parent[path[-1]])
                self.reseal(report, descriptor, prepare.json_bytes(overlay), run)
                with self.assertRaisesRegex(ValueError, "fixed overlay receipt differs"):
                    self.validate(run)

    def test_schema2_descriptor_numeric_types_are_exact(self):
        report, run = self.completed()
        for path in (
                ("compile_input_manifest", "bytes"), ("compile_input_manifest", "entries"),
                ("compile_overlay", "bytes"), ("snapshot_manifest", "bytes"),
                ("snapshot_manifest", "entries"),
                ("source_identity", "ue", "bounded_identity", "entries"),
                ("source_identity", "ue", "tracked_patch", "bytes")):
            for convert in (float, bool):
                with self.subTest(path=path, convert=convert):
                    altered = copy.deepcopy(report)
                    parent = altered
                    for key in path[:-1]:
                        parent = parent[key]
                    parent[path[-1]] = convert(parent[path[-1]])
                    self.write_report(altered, run)
                    with self.assertRaisesRegex(ValueError, "invalid strict file receipt"):
                        self.validate(run)

    def test_schema2_limits_and_selection_reject_equal_float_values(self):
        report, run = self.completed()
        for field, key, message in (
                ("limits", "scan_seconds", "preparation limits differs"),
                ("limits", "max_entries", "preparation limits differs"),
                ("selection", "entries", "selection totals/omissions differ"),
                ("selection", "logical_bytes", "selection totals/omissions differ"),
                ("selection", "allocation_bytes", "selection totals/omissions differ")):
            with self.subTest(field=field, key=key):
                altered = copy.deepcopy(report)
                altered[field][key] = float(altered[field][key])
                self.write_report(altered, run)
                with self.assertRaisesRegex(ValueError, message):
                    self.validate(run)

    def test_schema2_original_identity_float_rejected_after_descriptor_update(self):
        report, run = self.completed()
        descriptor = report["source_identity"]["ue"]["bounded_identity"]
        path = run / descriptor["path"]
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        row = next(row for row in rows if row["type"] == "file")
        row["identity"][3] = float(row["identity"][3])
        self.reseal(report, descriptor, b"".join(prepare.json_bytes(row) for row in rows), run)
        with self.assertRaisesRegex(ValueError, "original selected set/metadata drift"):
            self.validate(run)

    def test_header_missing_symlink_hash_and_extra_snapshot_file_rejected(self):
        for mutation in ("missing", "symlink", "hash", "extra"):
            report, run = self.completed()
            path = run / "snapshot/unreal-engine" / profile.HEADER_PATHS[0][1]
            if mutation == "missing":
                path.unlink()
            elif mutation == "symlink":
                path.unlink()
                path.symlink_to(self.engine_file)
            elif mutation == "hash":
                path.write_bytes(b"X" * path.stat().st_size)
            else:
                fixtures.put(run / "snapshot/unreal-engine/Engine/Source/extra-overlay.h")
            with self.subTest(mutation=mutation), self.assertRaises((OSError, ValueError)):
                self.validate(run)

    def test_base_source_drift_and_selected_symlink_fail(self):
        key = profile.SOURCE_PATHS[1]
        path = self.sources[key[0]] / key[1]
        data = path.read_bytes()
        path.write_bytes(b"X" * len(data))
        report = self.prepare(execute=True)
        self.assertEqual(report["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
        self.assertIn("catalog original/base", report["errors"][0]["message"])
        path.unlink()
        path.symlink_to(self.engine_file)
        report = self.prepare(execute=True)
        self.assertEqual(report["status"], "ISOLATED_BASELINE_PREPARE_FAILED")

    def test_post_build_checks_seals_and_originals_without_requiring_pristine_snapshot(self):
        report, run = self.completed()
        target = run / "snapshot/carla" / profile.TARGET_PATH
        target.write_bytes(b"modified by build\n")
        fixtures.put(run / "snapshot/unreal-engine/new-object.o")
        self.assertEqual(self.validate(run, snapshot=False), report)
        with self.assertRaises(ValueError):
            self.validate(run)
        original = self.sources["carla"] / profile.TARGET_PATH
        original.write_bytes(b"changed original\n")
        with self.assertRaises(ValueError):
            self.validate(run, snapshot=False)

    def test_guard_and_target_conflicts_fail_exact_transforms(self):
        proposed = {}
        for key, data in self.base_inputs.items():
            row = next(row for row in self.catalog["changes"] if (row["root"], row["path"]) == key)
            proposed[key] = data
            if row["kind"] == "SOURCE_TREATMENT":
                additions = [text.encode() for path, text in profile.GUARDS if path == key[1]]
                proposed[key] += b"".join(additions) if additions else b"// fixed proposal\n"
        for path, text in profile.GUARDS:
            for replacement in (b"", text.encode() * 2):
                altered = dict(proposed)
                altered[("ue", path)] = altered[("ue", path)].replace(text.encode(), replacement)
                with self.assertRaisesRegex(ValueError, "guard"):
                    profile.treat_proposals(altered)
        for prefix in (b"GlobalDefinitions\n", b"BuildEnvironment\n",
                       b"CARLA_RHI_PARENT_ADMISSION=0\n", profile.TARGET_ANCHOR):
            altered = dict(proposed)
            key = ("carla", profile.TARGET_PATH)
            altered[key] = prefix + altered[key]
            with self.assertRaisesRegex(ValueError, "target"):
                profile.treat_proposals(altered)

    def test_added_input_logical_and_entry_budget_checked_before_copy(self):
        for limits in ({"max_logical_bytes": 1024**2}, {"max_entries": 250}):
            with mock.patch.dict(self.limits, limits), \
                    mock.patch.object(prepare, "copy_record", side_effect=AssertionError("copy")):
                report = self.prepare(execute=True)
            self.assertEqual(report["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
            self.assertIn("added compile inputs/metadata", report["errors"][0]["message"])

    def test_two_patch_orders_use_default_git_apply_and_are_identical(self):
        report, run = self.completed()
        budget = prepare.Budget(self.limits, 30)
        calls = []
        original_git = prepare.git_bytes

        def git(root, args, *positional, **kwargs):
            calls.append(args)
            self.assertFalse(any("whitespace" in arg for arg in args))
            return original_git(root, args, *positional, **kwargs)

        with mock.patch.object(prepare, "git_bytes", side_effect=git):
            proposals = prepare.fixed_proposals(
                self.base_inputs, self.pinned, self.catalog, budget, run)
        self.assertEqual(len(calls), 12)
        for row in self.catalog["changes"]:
            if row["proposal"] is not None:
                self.assertEqual(profile.identity(proposals[(row["root"], row["path"])]), row["proposal"])

    def test_overlay_shares_copy_deadline_and_original_drift_is_rechecked(self):
        original_apply = prepare.apply_compile_overlay

        def expire(*args):
            args[-1].deadline = 0
            return original_apply(*args)

        with mock.patch.object(prepare, "apply_compile_overlay", side_effect=expire):
            report = self.prepare(execute=True)
        self.assertEqual(report["errors"][0]["stage"], "fixed-compile-overlay")
        self.assertIn("deadline", report["errors"][0]["message"])
        original = self.sources["ue"] / profile.SOURCE_PATHS[1][1]

        def drift(*args):
            original_apply(*args)
            original.write_bytes(b"concurrent original mutation\n")

        with mock.patch.object(prepare, "apply_compile_overlay", side_effect=drift):
            report = self.prepare(execute=True)
        self.assertEqual(report["errors"][0]["stage"], "effective-verification")
        self.assertIn("drift", report["errors"][0]["message"])
        self.assertEqual(original.read_bytes(), b"concurrent original mutation\n")

    def test_selected_patch_fixture_cannot_discover_enclosing_repository(self):
        self.artifacts.mkdir(mode=0o700)
        subprocess.run(["/usr/bin/git", "init", "-q", str(self.artifacts)], check=True)
        sentinel = fixtures.put(self.artifacts / profile.SOURCE_PATHS[1][1], b"enclosing repository\n")
        report, run = self.completed()
        self.assertEqual(sentinel.read_bytes(), b"enclosing repository\n")
        self.assertEqual(self.validate(run), report)


if __name__ == "__main__":
    unittest.main()
