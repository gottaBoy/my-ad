"""Real small copies and hostile receipt/tree mutations; no Docker or UE execution."""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "isolated_preparation_tests", ROOT / "scripts/carla/prepare_isolated_baseline.py")
prepare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare)


def put(path, data=b"fixture\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def sha(data):
    return hashlib.sha256(data).hexdigest()


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.sources = {
            "carla": self.base / "original/carla",
            "ue": self.base / "original/unreal-engine",
            "cmake_cache": self.base / "original/cache",
        }
        self.artifacts = self.base / "runs"
        self.limits = {
            **prepare.LIMITS, "scan_seconds": 30, "prepare_seconds": 30,
            "validate_seconds": 30, "max_entries": 10_000, "max_directory_entries": 1000,
            "max_logical_bytes": 4 * 1024**2, "min_free_bytes": 1024,
            "build_growth_bytes": 512, "max_manifest_bytes": 4 * 1024**2,
            "max_patch_bytes": 1024**2,
        }
        self.car_file = put(self.sources["carla"] / "LibCarla/source/Test.cpp", b"tracked before\n")
        self.engine_file = put(self.sources["ue"] / "Engine/Source/Pipeline.cpp", b"tracked before\n")
        for root in ("carla", "ue"):
            source = self.sources[root]
            subprocess.run(["git", "init", "-q", str(source)], check=True)
            subprocess.run(["git", "-C", str(source), "add", "."], check=True)
            subprocess.run(["git", "-C", str(source), "-c", "user.name=Fixture",
                            "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture"],
                           check=True)
        self.engine_file.write_bytes(b"dirty pipeline preserved\n")
        self.cached = put(self.sources["ue"] / "Engine/Intermediate/Cached.o", b"old cached object\n")
        put(self.sources["ue"] / "Engine/Intermediate/Cached.pch", b"old cached PCH\n")
        for relative in prepare.ARCHIVES:
            put(self.sources["cmake_cache"] / relative, b"static archive " + relative.encode())
        put(self.sources["cmake_cache"] / "_deps/include/header.h")
        put(self.sources["cmake_cache"] / "_deps/include/nested/child.h")
        put(self.sources["cmake_cache"] / "unselected/huge-tree-marker")
        self.defs = {
            "Definitions": 'RECASTBUILDER_PATH="/artifacts/carla/cmake-ue-arm64/not-selected-tool"',
            "Includes": (";/workspace/carla/LibCarla/source;"
                         "/artifacts/carla/cmake-ue-arm64/_deps/include;"
                         "/artifacts/carla/cmake-ue-arm64/_deps/include/nested;"
                         "/artifacts/carla/cmake-ue-arm64/_deps/include;;"),
            "Libraries": ";".join("/artifacts/carla/cmake-ue-arm64/" + item
                                  for item in (*prepare.ARCHIVES, prepare.ARCHIVES[0])),
            "Options": ";;",
        }
        for name, text in self.defs.items():
            put(self.sources["cmake_cache"] / f"Unreal/{name}.def", text.encode())
            for prefix in prepare.PLUGIN_PATHS:
                link = self.sources["carla"] / prefix / f"{name}.def"
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to("/artifacts/carla/cmake-ue-arm64/Unreal/" + name + ".def")
        for relative, target in prepare.IMAGE_LINKS.items():
            link = self.sources["ue"] / relative
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target)

    def prepare(self, **kwargs):
        return prepare.prepare_baseline(self.sources, self.artifacts, limits=self.limits, **kwargs)

    def completed(self):
        report = self.prepare(execute=True)
        self.assertEqual(report["status"], "ISOLATED_BASELINE_PREPARED", report["errors"])
        return report, Path(report["run_dir"])

    def validate(self, run, snapshot=True):
        return prepare._validate_prepared_snapshot(
            run, self.sources, self.artifacts, self.limits, snapshot)

    def original_state(self):
        result = {}
        for root, source in self.sources.items():
            for path in [source, *source.rglob("*")]:
                metadata = path.lstat()
                kind = ("link" if path.is_symlink() else "dir" if path.is_dir() else "file")
                data = os.readlink(path) if kind == "link" else path.read_bytes() if kind == "file" else None
                result[(root, str(path.relative_to(source)))] = (prepare.identity(metadata), data)
        return result

    def reseal(self, report, descriptor, data, run):
        path = run / descriptor["path"]
        path.write_bytes(data)
        descriptor.update(bytes=len(data), sha256=sha(data))
        self.write_report(report, run)

    def write_report(self, report, run):
        (run / "preparation.json").write_bytes(prepare.json_bytes(report))

    def test_plan_is_read_only_and_bounded_metadata_only(self):
        before = self.original_state()
        with mock.patch.object(prepare, "copy_record", side_effect=AssertionError("copy in plan")):
            report = self.prepare()
        self.assertEqual(report["status"], "PLAN_ONLY", report["errors"])
        self.assertFalse(self.artifacts.exists())
        self.assertGreater(report["selection"]["entries"], 0)
        self.assertGreater(report["selection"]["logical_bytes"], 0)
        self.assertEqual(self.original_state(), before)
        self.assertFalse(any(report["verification"].values()))

    def test_independent_copy_preserves_dirty_patch_caches_and_originals(self):
        self.cached.chmod(0o444)
        before = self.original_state()
        report, run = self.completed()
        self.assertEqual(self.original_state(), before)
        self.assertEqual(self.validate(run), report)
        snapshot = run / "snapshot/unreal-engine/Engine/Source/Pipeline.cpp"
        self.assertEqual(snapshot.read_bytes(), self.engine_file.read_bytes())
        self.assertNotEqual(snapshot.stat().st_ino, self.engine_file.stat().st_ino)
        cached = run / "snapshot/unreal-engine/Engine/Intermediate/Cached.o"
        self.assertTrue(cached.stat().st_mode & stat.S_IWUSR)
        self.assertEqual(cached.stat().st_uid, os.getuid())
        patch = run / report["source_identity"]["ue"]["tracked_patch"]["path"]
        self.assertIn(b"dirty pipeline preserved", patch.read_bytes())
        self.assertEqual(report["cache_policy"]["source_to_binary"], "UNKNOWN")
        self.assertIn("unproved", " ".join(report["cache_policy"]["unknowns"]))
        self.assertFalse(any(report["scope"].values()))
        self.assertFalse(report["verification"]["atomic_source_snapshot"])
        self.assertFalse((run / "snapshot/cmake-cache/unselected").exists())
        paths = report["selection"]["cache_paths"]
        self.assertIn("_deps/include", paths)
        self.assertNotIn("_deps/include/nested", paths)
        for prefix in prepare.PLUGIN_PATHS:
            for name in prepare.DEF_NAMES:
                original = self.sources["carla"] / prefix / f"{name}.def"
                copied = run / "snapshot/carla" / prefix / f"{name}.def"
                cache_original = self.sources["cmake_cache"] / "Unreal" / f"{name}.def"
                cache_copy = run / "snapshot/cmake-cache/Unreal" / f"{name}.def"
                self.assertTrue(original.is_symlink())
                self.assertFalse(original.exists())
                self.assertEqual(os.readlink(original), prepare.PLUGIN_LINKS[prefix + name + ".def"])
                self.assertFalse(os.readlink(copied).startswith("/"))
                self.assertEqual(copied.read_bytes(), cache_original.read_bytes())
                self.assertEqual(copied.stat().st_ino, cache_copy.stat().st_ino)
                self.assertNotEqual(copied.stat().st_ino, cache_original.stat().st_ino)
        rows = [json.loads(line) for line in (run / prepare.MANIFEST_PATH).read_bytes().splitlines()]
        plugin_links = [row for row in rows if row["root"] == "carla"
                        and row["path"] in prepare.PLUGIN_LINKS]
        self.assertEqual(len(plugin_links), 8)
        self.assertTrue(all(row["target_scope"] == "snapshot" for row in plugin_links))
        image_links = [row for row in rows if row.get("target_scope") == "image"]
        self.assertEqual(len(image_links), 11)
        for row in image_links:
            self.assertEqual(os.readlink(run / "snapshot/unreal-engine" / row["path"]), row["target"])

    def test_public_validators_and_post_build_changes(self):
        report, run = self.completed()
        with mock.patch.object(prepare, "SOURCE_ROOTS", self.sources), \
                mock.patch.object(prepare, "ARTIFACT_ROOT", self.artifacts), \
                mock.patch.object(prepare, "LIMITS", self.limits):
            self.assertEqual(prepare.validate_prepared_snapshot(run), report)
            copied = run / "snapshot/unreal-engine/Engine/Intermediate/Cached.o"
            copied.write_bytes(b"new build output")
            put(run / "snapshot/carla/new-build-file", b"build output")
            self.assertEqual(prepare.validate_original_sources(run), report)
            with self.assertRaises(ValueError):
                prepare.validate_prepared_snapshot(run)

    def test_internal_and_cross_root_symlinks_are_rewritten_and_checked(self):
        source = self.sources["carla"] / "engine-source"
        source.symlink_to(self.engine_file)
        local = self.sources["carla"] / "local-source"
        local.symlink_to("LibCarla/source/Test.cpp")
        _, run = self.completed()
        self.assertEqual((run / "snapshot/carla/engine-source").read_bytes(), self.engine_file.read_bytes())
        self.assertEqual((run / "snapshot/carla/local-source").read_bytes(), self.car_file.read_bytes())
        self.validate(run)

    def test_generated_plugin_links_reject_unknown_plugin_basename_and_wrong_target(self):
        tools = "Unreal/CarlaUnreal/Plugins/CarlaTools/"
        canonical = "/artifacts/carla/cmake-ue-arm64/Unreal/Definitions.def"
        variants = (
            ("Unreal/CarlaUnreal/Plugins/CarlaToolsExtra/Definitions.def", canonical),
            (tools + "Definition.def", canonical),
            (tools + "Definitions.def", canonical.replace("Definitions.def", "Includes.def")),
        )
        for relative, target in variants:
            with self.subTest(relative=relative, target=target):
                path = self.sources["carla"] / relative
                existing = prepare.PLUGIN_LINKS.get(relative)
                if existing is not None:
                    path.unlink()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.symlink_to(target)
                before = self.original_state()
                failure = self.prepare(execute=True)
                self.assertEqual(failure["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
                self.assertEqual(failure["errors"][0]["stage"], "selected-scan")
                self.assertEqual(self.original_state(), before)
                path.unlink()
                if existing is not None:
                    path.symlink_to(existing)

    def test_escape_chain_and_cyclic_links_fail_without_touching_external_files(self):
        external = put(self.base / "outside", b"do not change")
        for target in (str(external), "../../outside", "cyclic"):
            with self.subTest(target=target):
                link = self.sources["carla"] / "cyclic"
                link.symlink_to(target)
                report = self.prepare(execute=True)
                self.assertEqual(report["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
                self.assertEqual(external.read_bytes(), b"do not change")
                link.unlink()
        directory_link = self.sources["carla"] / "escape"
        directory_link.symlink_to(self.base)
        (self.sources["carla"] / "through-chain").symlink_to("escape/outside")
        self.assertEqual(self.prepare(execute=True)["status"], "ISOLATED_BASELINE_PREPARE_FAILED")

    def test_image_exception_requires_exact_path_basename_and_target(self):
        relative = next(iter(prepare.IMAGE_LINKS))
        approved = self.sources["ue"] / relative
        target = prepare.IMAGE_LINKS[relative]
        variants = (
            (relative + "-extra", target),
            (relative.replace("v23_clang", "v99_clang"), target),
            (relative, target + "-extra"),
        )
        for path, text in variants:
            with self.subTest(path=path, target=text):
                candidate = self.sources["ue"] / path
                if candidate == approved:
                    approved.unlink()
                candidate.parent.mkdir(parents=True, exist_ok=True)
                candidate.symlink_to(text)
                self.assertEqual(self.prepare(execute=True)["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
                candidate.unlink()
                if candidate == approved:
                    approved.symlink_to(target)

    def test_ubt_image_aliases_require_exact_directory_basename_and_target(self):
        aliases = {
            "Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-ar": "/usr/bin/llvm-ar-18",
            "Engine/Binaries/DotNET/UnrealBuildTool/llvm/llvm-objcopy": "/usr/bin/llvm-objcopy-18",
        }
        for relative, target in aliases.items():
            self.assertEqual(prepare.IMAGE_LINKS[relative], target)
            approved = self.sources["ue"] / relative
            variants = (
                (relative.replace("/llvm/", "/other/"), target),
                (relative + "-extra", target),
                (relative, target + "-extra"),
            )
            for path, text in variants:
                with self.subTest(path=path, target=text):
                    candidate = self.sources["ue"] / path
                    if candidate == approved:
                        approved.unlink()
                    candidate.parent.mkdir(parents=True, exist_ok=True)
                    candidate.symlink_to(text)
                    failure = self.prepare(execute=True)
                    self.assertEqual(failure["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
                    candidate.unlink()
                    if candidate == approved:
                        approved.symlink_to(target)

    def test_host_image_tools_are_never_opened_or_statted(self):
        original_open = prepare.os.open
        original_stat = prepare.lstat_safe

        def opening(path, *args, **kwargs):
            self.assertNotIn(str(path), prepare.IMAGE_LINKS.values())
            self.assertFalse(str(path).startswith("/usr/lib/llvm-18/"))
            return original_open(path, *args, **kwargs)

        def metadata(path, *args, **kwargs):
            self.assertNotIn(str(path), prepare.IMAGE_LINKS.values())
            self.assertFalse(str(path).startswith("/usr/lib/llvm-18/"))
            return original_stat(path, *args, **kwargs)

        with mock.patch.object(prepare.os, "open", side_effect=opening), \
                mock.patch.object(prepare, "lstat_safe", side_effect=metadata):
            _, run = self.completed()
            self.validate(run)

    def reject_git_filter(self, driver, included=False):
        marker = self.sources["carla"] / "filter-executed"
        command = "/usr/bin/touch " + shlex.quote(str(marker))
        arguments = ["/usr/bin/git", "-C", str(self.sources["carla"]), "config"]
        if included:
            config = self.sources["carla"] / ".git/included-filter-config"
            subprocess.run([*arguments, "include.path", str(config)], check=True)
            arguments.extend(("--file", str(config)))
        subprocess.run([*arguments, f"filter.review.{driver}", command], check=True)
        put(self.sources["carla"] / ".gitattributes", b"*.cpp filter=review\n")
        self.car_file.write_bytes(b"dirty tracked text requiring conversion\n")
        before = self.original_state()
        for execute in (False, True):
            with self.subTest(driver=driver, execute=execute):
                failure = self.prepare(execute=execute)
                self.assertEqual(failure["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
                self.assertIn("configured Git clean/process filters", failure["errors"][0]["message"])
                self.assertFalse(marker.exists())
                self.assertEqual(self.original_state(), before)

    def test_configured_clean_filter_cannot_execute_or_write_originals(self):
        self.reject_git_filter("clean")

    def test_configured_process_filter_cannot_execute_or_write_originals(self):
        self.reject_git_filter("process")

    def test_included_process_filter_is_rejected_without_execution(self):
        self.reject_git_filter("process", included=True)

    def test_git_executable_and_helper_environment_are_fixed(self):
        original_popen = prepare.subprocess.Popen
        calls = []

        def popen(command, **kwargs):
            calls.append((command, kwargs["env"]))
            self.assertEqual(command[0], "/usr/bin/git")
            self.assertEqual(kwargs["env"]["PATH"], "/usr/bin:/bin")
            self.assertEqual(kwargs["env"]["GIT_ALLOW_PROTOCOL"], "")
            for name in ("LD_PRELOAD", "BASH_ENV", "SHELLOPTS", "GIT_EXEC_PATH",
                         "GIT_CONFIG_COUNT", "GIT_EXTERNAL_DIFF", "HOME"):
                self.assertNotIn(name, kwargs["env"])
            return original_popen(command, **kwargs)

        with mock.patch.dict(os.environ, {
            "PATH": "/not-a-git-location", "LD_PRELOAD": "/not-a-real-library",
            "BASH_ENV": "/not-an-approved-shell-helper", "SHELLOPTS": "xtrace",
            "GIT_EXEC_PATH": "/not-approved-git-helpers", "GIT_CONFIG_COUNT": "999",
            "GIT_EXTERNAL_DIFF": "/not-approved-diff", "HOME": "/not-approved-home",
        }), mock.patch.object(prepare.subprocess, "Popen", side_effect=popen):
            head, patch = prepare.git_identity(self.sources["carla"], prepare.Budget(self.limits, 30))
        self.assertEqual(len(head), 40)
        self.assertEqual(patch, b"")
        self.assertEqual(len(calls), 3)

    def test_special_file_and_missing_or_unknown_dependency_rejected(self):
        fifo = self.sources["carla"] / "fifo"
        os.mkfifo(fifo)
        self.assertEqual(self.prepare(execute=True)["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
        fifo.unlink()
        archive = self.sources["cmake_cache"] / prepare.ARCHIVES[0]
        archive.unlink()
        failure = self.prepare(execute=True)
        self.assertEqual(failure["errors"][0]["stage"], "selected-scan")
        put(archive)
        includes = self.sources["cmake_cache"] / "Unreal/Includes.def"
        includes.write_text("/unknown/generated/include")
        failure = self.prepare(execute=True)
        self.assertIn("unknown generated path prefix", failure["errors"][0]["message"])

    def test_snapshot_data_mutation_fails_and_validator_never_repairs(self):
        _, run = self.completed()
        copied = run / "snapshot/unreal-engine/Engine/Intermediate/Cached.o"
        copied.write_bytes(b"X" * copied.stat().st_size)
        before = copied.read_bytes()
        with self.assertRaisesRegex(ValueError, "snapshot data hash"):
            self.validate(run)
        self.assertEqual(copied.read_bytes(), before)

    def test_original_data_hash_is_checked_even_after_metadata_receipts_are_resealed(self):
        report, run = self.completed()
        self.cached.write_bytes(b"X" * self.cached.stat().st_size)
        current = prepare.identity(self.cached.lstat())
        descriptor = report["source_identity"]["ue"]["bounded_identity"]
        records = [json.loads(line) for line in (run / descriptor["path"]).read_bytes().splitlines()]
        for record in records:
            if record["path"] == "Engine/Intermediate/Cached.o":
                record["identity"] = current
        self.reseal(report, descriptor, b"".join(prepare.json_bytes(item) for item in records), run)
        descriptor = report["snapshot_manifest"]
        records = [json.loads(line) for line in (run / descriptor["path"]).read_bytes().splitlines()]
        for record in records:
            if record["root"] == "ue" and record["path"] == "Engine/Intermediate/Cached.o":
                record["source_identity"] = current
        self.reseal(report, descriptor, b"".join(prepare.json_bytes(item) for item in records), run)
        with self.assertRaisesRegex(ValueError, "original data hash"):
            self.validate(run, snapshot=False)

    def test_external_hardlink_and_original_alias_are_rejected(self):
        _, run = self.completed()
        copied = run / "snapshot/unreal-engine/Engine/Intermediate/Cached.o"
        alias = self.base / "external-writable-alias"
        os.link(copied, alias)
        with self.assertRaises(ValueError):
            self.validate(run)
        alias.unlink()
        copied.unlink()
        os.link(self.cached, copied)
        with self.assertRaises(ValueError):
            self.validate(run)

    def test_source_hardlinked_files_are_copied_to_independent_inodes(self):
        os.link(self.cached, self.sources["ue"] / "Engine/Intermediate/Alias.o")
        _, run = self.completed()
        first = run / "snapshot/unreal-engine/Engine/Intermediate/Cached.o"
        second = run / "snapshot/unreal-engine/Engine/Intermediate/Alias.o"
        self.assertNotEqual(first.stat().st_ino, second.stat().st_ino)
        self.assertNotEqual(first.stat().st_ino, self.cached.stat().st_ino)
        self.assertEqual(first.stat().st_nlink, 1)

    def test_extra_missing_and_omitted_snapshot_names_are_rejected(self):
        for relative, directory in (
            ("extra-file", False), ("extra-empty-directory", True),
            ("Engine/Saved/Logs/extra", False), ("Engine/DerivedDataCache/extra", False),
        ):
            with self.subTest(relative=relative):
                _, run = self.completed()
                path = run / "snapshot/unreal-engine" / relative
                if directory:
                    path.mkdir()
                else:
                    put(path)
                with self.assertRaises(ValueError):
                    self.validate(run)
        _, run = self.completed()
        (run / "snapshot/unreal-engine/Engine/Intermediate/Cached.o").unlink()
        with self.assertRaises((OSError, ValueError)):
            self.validate(run)
        _, run = self.completed()
        put(run / "snapshot/cmake-cache/unselected/extra")
        with self.assertRaises(ValueError):
            self.validate(run)

    def test_omissions_are_explicit_and_only_runtime_paths_are_skipped(self):
        omitted = put(self.sources["ue"] / "Engine/DerivedDataCache/runtime.bin", b"runtime")
        asset = put(self.sources["ue"] / "Engine/Content/compile-may-use.uasset", b"asset")
        report, run = self.completed()
        self.assertFalse((run / "snapshot/unreal-engine/Engine/DerivedDataCache").exists())
        self.assertEqual((run / "snapshot/unreal-engine/Engine/Content/compile-may-use.uasset").read_bytes(),
                         asset.read_bytes())
        self.assertTrue(any(item["path"] == "Engine/DerivedDataCache"
                            for item in report["selection"]["omissions"]))
        self.assertEqual(omitted.read_bytes(), b"runtime")

    def test_receipt_manifest_and_patch_tampering_rejected(self):
        for target in ("receipt", "manifest", "patch", "identity"):
            with self.subTest(target=target):
                report, run = self.completed()
                if target == "receipt":
                    report["scope"]["profile_enabled"] = True
                    self.write_report(report, run)
                else:
                    descriptor = (report["snapshot_manifest"] if target == "manifest"
                                  else report["source_identity"]["ue"][
                                      "tracked_patch" if target == "patch" else "bounded_identity"])
                    with (run / descriptor["path"]).open("ab") as stream:
                        stream.write(b"changed")
                with self.assertRaises(ValueError):
                    self.validate(run, snapshot=False)

    def test_receipt_container_types_and_duplicate_json_keys_fail_closed(self):
        for key in ("source_identity", "selection", "verification", "snapshot_manifest"):
            for wrong in (None, [], "wrong", False):
                with self.subTest(key=key, wrong=wrong):
                    report, run = self.completed()
                    report[key] = wrong
                    self.write_report(report, run)
                    with self.assertRaises(ValueError):
                        self.validate(run)
        _, run = self.completed()
        receipt = run / "preparation.json"
        data = receipt.read_bytes()
        receipt.write_bytes(b'{"schema_version":1,' + data[1:])
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            self.validate(run)

    def test_manifest_traversal_duplicate_and_oversized_lines_rejected(self):
        for mutation in ("traversal", "duplicate", "line"):
            with self.subTest(mutation=mutation):
                report, run = self.completed()
                descriptor = report["snapshot_manifest"]
                records = [json.loads(line) for line in (run / descriptor["path"]).read_bytes().splitlines()]
                if mutation == "traversal":
                    records[0]["path"] = "../../original/carla"
                elif mutation == "duplicate":
                    records.insert(1, records[0])
                    descriptor["entries"] += 1
                data = (b"x" * (prepare.MAX_LINE_BYTES + 1) + b"\n" if mutation == "line"
                        else b"".join(prepare.json_bytes(item) for item in records))
                self.reseal(report, descriptor, data, run)
                with self.assertRaises(ValueError):
                    self.validate(run)

    def test_no_follow_receipt_leaf_snapshot_ancestor_and_source_ancestor(self):
        report, run = self.completed()
        receipt = run / "preparation.json"
        external = put(self.base / "outside-receipt", receipt.read_bytes())
        receipt.unlink()
        receipt.symlink_to(external)
        with self.assertRaises((OSError, ValueError)):
            self.validate(run)
        receipt.unlink()
        receipt.write_bytes(external.read_bytes())
        original = run / "snapshot/unreal-engine/Engine"
        shutil.rmtree(original)
        original.symlink_to(self.sources["ue"] / "Engine")
        with self.assertRaises((OSError, ValueError)):
            self.validate(run)
        moved = self.base / "moved-originals"
        self.sources["ue"].parent.rename(moved)
        self.sources["ue"].parent.symlink_to(moved)
        with self.assertRaises((OSError, ValueError)):
            self.validate(run, snapshot=False)

    def test_limits_and_insufficient_disk_keep_failure_receipt_and_log(self):
        for field, value in (("max_entries", 1), ("max_logical_bytes", 1),
                             ("max_directory_entries", 1)):
            with self.subTest(field=field):
                with mock.patch.dict(self.limits, {field: value}):
                    report = self.prepare(execute=True)
                run = Path(report["run_dir"])
                self.assertEqual(report["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
                self.assertEqual(json.loads((run / "preparation.json").read_bytes())["errors"], report["errors"])
                self.assertTrue((run / "preparation-log.jsonl").stat().st_size)
        with mock.patch.object(prepare.shutil, "disk_usage", return_value=SimpleNamespace(free=1)):
            report = self.prepare(execute=True)
        self.assertEqual(report["errors"][0]["stage"], "space-preflight")
        self.assertIn("allocation + growth + reserve", report["errors"][0]["message"])
        with mock.patch.object(prepare.Budget, "check", side_effect=prepare.PreparationError("deadline exceeded")):
            report = self.prepare(execute=True)
        self.assertEqual(report["errors"][0]["stage"], "selected-scan")

    def test_failed_scan_reports_incomplete_progress_without_final_totals(self):
        link = self.sources["carla"] / "zz-escaping-link"
        link.symlink_to("/outside-unapproved-input")
        for execute in (False, True):
            with self.subTest(execute=execute):
                failure = self.prepare(execute=execute)
                self.assertEqual(failure["errors"][0]["stage"], "selected-scan")
                self.assertIn('"complete": false', failure["errors"][0]["message"])
                self.assertEqual(failure["selection"]["entries"], 0)
                self.assertEqual(failure["selection"]["logical_bytes"], 0)
                self.assertEqual(failure["selection"]["allocation_bytes"], 0)
                if execute:
                    run = Path(failure["run_dir"])
                    events = [json.loads(line) for line in
                              (run / "preparation-log.jsonl").read_bytes().splitlines()]
                    progress = events[-1]["partial_scan"]
                    self.assertIs(progress["complete"], False)
                    self.assertGreater(progress["entries_observed"], 0)
                    self.assertGreater(progress["logical_bytes_observed"], 0)
                    self.assertGreater(progress["allocation_bytes_observed"], 0)
                    saved = json.loads((run / "preparation.json").read_bytes())
                    self.assertEqual(saved.keys(), failure.keys())
                    self.assertNotIn("partial_scan", saved)

    def test_allocation_growth_reserve_math_and_during_copy_disk_check(self):
        with mock.patch.object(prepare.shutil, "disk_usage", return_value=SimpleNamespace(free=2047)):
            with self.assertRaises(ValueError):
                prepare.check_space(self.base, 512, self.limits)
        with mock.patch.object(prepare.shutil, "disk_usage", return_value=SimpleNamespace(free=2048)):
            prepare.check_space(self.base, 512, self.limits)
        before = self.original_state()
        calls = 0

        def space(_path):
            nonlocal calls
            calls += 1
            return SimpleNamespace(free=10**12 if calls <= 3 else 0)

        with mock.patch.object(prepare.shutil, "disk_usage", side_effect=space):
            report = self.prepare(execute=True)
        self.assertEqual(report["errors"][0]["stage"], "copy")
        self.assertEqual(before, self.original_state())
        self.assertTrue(list((Path(report["run_dir"]) / "snapshot").rglob("*")))

    def test_drift_during_copy_is_failed_not_retried_or_repaired(self):
        original_copy = prepare.copy_record
        changed = False

        def copy_then_drift(record, *args, **kwargs):
            nonlocal changed
            result = original_copy(record, *args, **kwargs)
            if record["type"] == "file" and not changed:
                changed = True
                self.cached.write_bytes(b"concurrent mutation")
            return result

        with mock.patch.object(prepare, "copy_record", side_effect=copy_then_drift):
            report = self.prepare(execute=True)
        self.assertEqual(report["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
        self.assertIn("drift", report["errors"][0]["message"])
        self.assertEqual(self.cached.read_bytes(), b"concurrent mutation")

    def test_copy_deadline_and_incomplete_receipt_before_full_verification(self):
        original_hash = prepare.hash_fd
        before = self.original_state()

        def expire_copy(fd, budget, destination=None, checkpoint=None, **kwargs):
            if destination is not None:
                budget.deadline = 0
            return original_hash(fd, budget, destination, checkpoint, **kwargs)

        with mock.patch.object(prepare, "hash_fd", side_effect=expire_copy):
            report = self.prepare(execute=True)
        self.assertEqual(report["errors"][0]["stage"], "copy")
        self.assertIn("deadline", report["errors"][0]["message"])
        self.assertEqual(before, self.original_state())

        def refuse_verification(run, *args, **kwargs):
            pending = json.loads((run / "preparation.json").read_bytes())
            self.assertEqual(pending["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
            self.assertFalse(pending["verification"]["full_snapshot_hashes"])
            raise prepare.PreparationError("verification fixture failure")

        with mock.patch.object(prepare, "_validate_prepared_snapshot", side_effect=refuse_verification):
            report = self.prepare(execute=True)
        self.assertEqual(report["errors"][0]["stage"], "full-verification")
        self.assertFalse(report["verification"]["full_snapshot_hashes"])
        saved = json.loads((Path(report["run_dir"]) / "preparation.json").read_bytes())
        self.assertEqual(saved["status"], "ISOLATED_BASELINE_PREPARE_FAILED")

    def test_growing_source_reads_one_probe_and_never_copies_beyond_sealed_size(self):
        original_hash = prepare.hash_fd
        original_read = prepare.os.read
        sealed_size = self.cached.stat().st_size
        sealed_content = self.cached.read_bytes()
        before = self.original_state()
        reads = []
        appended = False

        def hash_with_growth(fd, budget, destination=None, checkpoint=None, **kwargs):
            nonlocal appended
            if destination is not None and not appended \
                    and os.fstat(fd).st_ino == self.cached.stat().st_ino:
                appended = True
                with self.cached.open("ab") as stream:
                    stream.write(b"g" * (6 * 1024**2))

                def counted_read(current, count):
                    block = original_read(current, count)
                    if current == fd:
                        reads.append(len(block))
                    return block

                with mock.patch.object(prepare.os, "read", side_effect=counted_read):
                    return original_hash(fd, budget, destination, checkpoint, **kwargs)
            return original_hash(fd, budget, destination, checkpoint, **kwargs)

        with mock.patch.object(prepare, "hash_fd", side_effect=hash_with_growth):
            failure = self.prepare(execute=True)
        self.assertTrue(appended)
        self.assertEqual(failure["errors"][0]["stage"], "copy")
        self.assertIn("grew beyond sealed size", failure["errors"][0]["message"])
        self.assertEqual(sum(reads), sealed_size + 1)
        run = Path(failure["run_dir"])
        destination = run / "snapshot/unreal-engine/Engine/Intermediate/Cached.o"
        self.assertEqual(destination.read_bytes(), sealed_content)
        retained_bytes = sum(path.stat().st_size for path in (run / "snapshot").rglob("*")
                             if not path.is_symlink() and path.is_file())
        self.assertLessEqual(retained_bytes, self.limits["max_logical_bytes"])
        self.assertEqual(self.cached.stat().st_size, sealed_size + 6 * 1024**2)
        cached_key = ("ue", "Engine/Intermediate/Cached.o")
        after = self.original_state()
        before.pop(cached_key)
        after.pop(cached_key)
        self.assertEqual(before, after)
        self.assertEqual(json.loads((run / "preparation.json").read_bytes())["status"],
                         "ISOLATED_BASELINE_PREPARE_FAILED")
        self.assertIn(b"grew beyond sealed size", (run / "preparation-log.jsonl").read_bytes())

    def test_actual_copy_bytes_share_one_aggregate_limit(self):
        first = put(self.sources["carla"] / "first-copy", b"a" * 10)
        second = put(self.sources["carla"] / "second-copy", b"b" * 10)
        snapshots = {key: self.base / "small-copy" / key for key in self.sources}
        for path in snapshots.values():
            path.mkdir(parents=True, mode=0o700)
        budget = prepare.Budget({**self.limits, "max_logical_bytes": 15}, 30)
        with mock.patch.object(prepare, "CHUNK_BYTES", 4):
            for path in (first, second):
                record = {"root": "carla", "path": path.name, "type": "file",
                          "identity": prepare.identity(path.lstat())}
                if path == first:
                    prepare.copy_record(record, self.sources, snapshots, budget)
                else:
                    with self.assertRaisesRegex(ValueError, "actual copy logical bytes"):
                        prepare.copy_record(record, self.sources, snapshots, budget)
        self.assertEqual(budget.copied_bytes, 14)
        self.assertEqual(sum(path.stat().st_size for path in snapshots["carla"].iterdir()), 14)
        self.assertEqual(first.read_bytes(), b"a" * 10)
        self.assertEqual(second.read_bytes(), b"b" * 10)

    def test_non_symlink_ancestor_replacement_is_pinned_during_copy(self):
        original_copy = prepare.copy_record
        replaced = False

        def copy_then_replace(record, *args, **kwargs):
            nonlocal replaced
            result = original_copy(record, *args, **kwargs)
            if record["type"] == "file" and not replaced:
                replaced = True
                parent = self.sources["carla"].parent
                moved = self.base / "moved-sources"
                parent.rename(moved)
                shutil.copytree(moved, parent, symlinks=True)
            return result

        with mock.patch.object(prepare, "copy_record", side_effect=copy_then_replace):
            report = self.prepare(execute=True)
        self.assertEqual(report["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
        self.assertIn("pinned ancestor directory drift", report["errors"][0]["message"])

    def test_post_build_validator_checks_cache_originals_and_sealed_files(self):
        _, run = self.completed()
        put(run / "snapshot/cmake-cache/changed-by-build", b"independent copy changed")
        self.validate(run, snapshot=False)
        archive = self.sources["cmake_cache"] / prepare.ARCHIVES[0]
        archive.write_bytes(b"changed original cached library")
        with self.assertRaises(ValueError):
            self.validate(run, snapshot=False)

    def test_snapshot_permissions_and_bind_source_output_path_are_checked(self):
        _, run = self.completed()
        copied = run / "snapshot/unreal-engine/Engine/Intermediate/Cached.o"
        copied.chmod(0o666)
        with self.assertRaises(ValueError):
            self.validate(run)
        copied.chmod(0o600)
        (run / "output").rmdir()
        (run / "output").symlink_to(self.sources["carla"])
        with self.assertRaises((OSError, ValueError)):
            self.validate(run)

    def test_fresh_runs_and_collision_never_overwrite_existing_run(self):
        _, first = self.completed()
        _, second = self.completed()
        self.assertNotEqual(first, second)
        original_mkdir = prepare.ensure_directory
        sentinel = None

        def collision(path, *args, **kwargs):
            nonlocal sentinel
            if path.name.startswith("baseline-"):
                path.mkdir()
                sentinel = put(path / "preparation.json", b"existing data")
                raise FileExistsError("fixture collision")
            return original_mkdir(path, *args, **kwargs)

        with mock.patch.object(prepare, "ensure_directory", side_effect=collision):
            report = self.prepare(execute=True)
        self.assertEqual(report["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
        self.assertEqual(sentinel.read_bytes(), b"existing data")

    def test_unsafe_artifact_leaf_source_roots_and_receipt_paths_refused(self):
        self.artifacts.symlink_to(self.sources["carla"], target_is_directory=True)
        before = self.original_state()
        report = self.prepare(execute=True)
        self.assertEqual(report["status"], "ISOLATED_BASELINE_PREPARE_FAILED")
        self.assertEqual(before, self.original_state())
        self.artifacts.unlink()
        report, run = self.completed()
        report["source_identity"]["ue"]["tracked_patch"]["path"] = "../outside"
        self.write_report(report, run)
        with self.assertRaises(ValueError):
            self.validate(run)
        for path in ("/tmp/../unsafe", "relative", "/tmp/back\\slash", "//tmp/unsafe"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                prepare.absolute_path(path)
        with self.assertRaises(ValueError):
            prepare.prepare_baseline(self.sources, self.sources["ue"] / "output", limits=self.limits)

    def test_cli_has_no_source_resource_or_command_override(self):
        for flag in ("--source-root", "--jobs", "--image", "--memory", "--command", "--output"):
            with self.subTest(flag=flag), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit):
                prepare.main([flag, "value"])
        with mock.patch.object(prepare, "prepare_baseline", return_value={"status": "PLAN_ONLY"}) as action, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(prepare.main([]), 0)
        action.assert_called_once_with(prepare.SOURCE_ROOTS, prepare.ARTIFACT_ROOT, execute=False)


if __name__ == "__main__":
    unittest.main()
