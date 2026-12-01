"""Focused tests for the constrained Craft Anything task protocol."""

from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/carla/validate_craft_task.py"
MANIFEST_PATH = ROOT / "config/carla/craft-task-20261130.json"
SCHEMA_PATH = ROOT / "config/carla/craft-task.schema.json"

spec = importlib.util.spec_from_file_location("validate_craft_task", SCRIPT)
validator = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(validator)


class CarlaCraftTaskTest(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    def assert_rejected(self, manifest, *, root=None):
        with self.assertRaises(validator.ManifestError):
            validator.validate_manifest(manifest, root=root)

    @staticmethod
    def _write(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def _fixture_manifest(self, root):
        source = root / "docs/input.txt"
        self._write(source, b"selected evidence\n")
        manifest = deepcopy(self.manifest)
        manifest["scope"]["read_paths"] = ["docs/input.txt"]
        manifest["scope"]["write_paths"] = ["docs/report.md"]
        manifest["evidence"] = [{
            "path": "docs/input.txt",
            "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        }]
        return manifest

    def test_schema_and_example_manifest_are_machine_readable(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual("https://json-schema.org/draft/2020-12/schema", schema["$schema"])
        self.assertEqual("craft_restricted_task", schema["properties"]["kind"]["const"])
        self.assertEqual([], self.manifest["commands"])
        self.assertEqual({}, self.manifest["environment"])
        self.assertEqual(
            set(self.manifest["scope"]["read_paths"]),
            {record["path"] for record in self.manifest["evidence"]},
        )
        self.assertEqual(self.manifest, validator.validate_manifest(self.manifest))

    def test_read_scope_rejects_broad_sensitive_recursive_and_malformed_paths(self):
        for value in (".env", ".", "docs", "docs/", "docs/*.md", "scripts/carla/tls_probe",
                      "third_party/unreal-engine/file.cpp", {"path": "docs/input.txt"},
                      ["docs/input.txt"]):
            changed = deepcopy(self.manifest)
            changed["scope"]["read_paths"] = [value]
            self.assert_rejected(changed)

    def test_every_read_path_requires_exact_evidence_hash_record(self):
        changed = deepcopy(self.manifest)
        changed["evidence"] = changed["evidence"][1:]
        self.assert_rejected(changed)

        changed = deepcopy(self.manifest)
        changed["evidence"].append({
            "path": "docs/extra.txt",
            "sha256": "0" * 64,
        })
        self.assert_rejected(changed)

    def test_commands_and_environment_must_be_empty(self):
        changed = deepcopy(self.manifest)
        changed["commands"] = ["python3 -c 'open(\"bad\", \"w\").write(\"x\")'"]
        self.assert_rejected(changed)

        changed = deepcopy(self.manifest)
        changed["commands"] = ["sh -c 'echo arbitrary'"]
        self.assert_rejected(changed)

        changed = deepcopy(self.manifest)
        changed["environment"] = {"LD_PRELOAD": "/tmp/lib.so"}
        self.assert_rejected(changed)

    def test_write_scope_requires_explicit_docs_report_files(self):
        for value in (
            ".git/config",
            ".env",
            "system/driver.conf",
            "third_party/source.cpp",
            "artifacts/result.json",
            "docs/",
            "docs/*.md",
            "reports/result.md",
        ):
            changed = deepcopy(self.manifest)
            changed["scope"]["write_paths"] = [value]
            self.assert_rejected(changed)

    def test_controls_keep_execution_and_mutation_disabled(self):
        for control in (
            "execute_craft_anything",
            "execute_carla",
            "execute_unreal",
            "execute_vulkan",
            "use_gpu",
            "global_ld_preload",
            "change_driver",
            "modify_system_loader",
            "modify_third_party",
        ):
            changed = deepcopy(self.manifest)
            changed["controls"][control] = True
            self.assert_rejected(changed)

    def test_root_verification_rejects_symlinks_nonregular_and_bounds(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = self._fixture_manifest(root)
            validator.validate_manifest(manifest, root=root)

            (root / "docs/input.txt").unlink()
            (root / "docs/input.txt").symlink_to("/etc/hosts")
            self.assert_rejected(manifest, root=root)

            (root / "docs/input.txt").unlink()
            (root / "docs/input.txt").mkdir()
            self.assert_rejected(manifest, root=root)

            (root / "docs/input.txt").rmdir()
            self._write(root / "docs/input.txt", b"x" * 33)
            with mock.patch.object(validator, "MAX_EVIDENCE_FILE_BYTES", 32):
                self.assert_rejected(manifest, root=root)

    def test_root_verification_rejects_ancestor_and_output_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = self._fixture_manifest(root)
            outside = root.parent / f"{root.name}-outside"
            outside.mkdir()
            self.addCleanup(lambda: outside.rmdir())

            (root / "docs").rename(root / "docs-real")
            (root / "docs").symlink_to(outside, target_is_directory=True)
            self.assert_rejected(manifest, root=root)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = self._fixture_manifest(root)
            (root / "docs/report.md").symlink_to(root / "docs/input.txt")
            self.assert_rejected(manifest, root=root)

    def test_root_symlink_and_excessive_evidence_count_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            real_root = Path(temporary) / "real"
            real_root.mkdir()
            manifest = self._fixture_manifest(real_root)
            alias = Path(temporary) / "alias"
            alias.symlink_to(real_root, target_is_directory=True)
            self.assert_rejected(manifest, root=alias)

        changed = deepcopy(self.manifest)
        changed["scope"]["read_paths"] = [f"docs/input-{index}.txt" for index in range(33)]
        changed["evidence"] = [
            {"path": path, "sha256": "0" * 64}
            for path in changed["scope"]["read_paths"]
        ]
        self.assert_rejected(changed)

    def test_cli_distinguishes_declaration_from_verified_and_rejects_bad_json(self):
        declaration = subprocess.run(
            ["python3", str(SCRIPT), str(MANIFEST_PATH)],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(0, declaration.returncode)
        self.assertTrue(declaration.stdout.startswith("DECLARATION_VALID"))

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "bad.json"
            path.write_text('{"schema_version": 1, "schema_version": 1}', encoding="utf-8")
            rejected = subprocess.run(
                ["python3", str(SCRIPT), str(path)],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(1, rejected.returncode)
            self.assertIn("REJECTED", rejected.stdout)
            self.assertNotIn("Traceback", rejected.stderr)

            malformed = deepcopy(self.manifest)
            malformed["scope"]["read_paths"] = [{}]
            malformed_path = Path(temporary) / "malformed-path.json"
            malformed_path.write_text(json.dumps(malformed), encoding="utf-8")
            rejected = subprocess.run(
                ["python3", str(SCRIPT), str(malformed_path)],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(1, rejected.returncode)
            self.assertIn("REJECTED", rejected.stdout)
            self.assertNotIn("Traceback", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
