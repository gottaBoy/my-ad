"""Inert synthetic receipt mutations, never engine or concurrency acceptance."""

import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "bridge_source_audit_tests", ROOT / "scripts/carla/check_bridge_source_audit.py"
)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)
SOURCE_PATH = "Engine/Source/Runtime/VulkanRHI/Private/Synthetic.cpp"
SOURCE_BYTES = b"// synthetic receipt text only\r\nint inert = 1;\n// nonterminal tail \xff"
EXPECTED_BOUNDARIES = {
    "revision_checked": False, "engine_integration": False,
    "gpu_runtime_tested": False, "carla_runtime_accepted": False,
    "fault_reproduced": False,
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def receipt_report(kind="owner-lifecycle", path=SOURCE_PATH, data=SOURCE_BYTES):
    lines = data.splitlines(keepends=True)
    evidence = {
        "path": path, "line_start": 1, "line_end": 1, "sha256": sha(lines[0]),
    }
    return {
        "schema_version": 1, "audit_kind": kind,
        "scope": {
            "read_only": True, "engine_integration": False,
            "gpu_runtime_tested": False, "carla_runtime_accepted": False,
            "fault_reproduced": False,
        },
        "source_files": [{"path": path, "bytes": len(data), "sha256": sha(data)}],
        "findings": [{
            "id": "synthetic-finding", "summary": "Inert text fixture; no engine proof.",
            "evidence": [evidence],
        }],
        "unknowns": [{
            "id": "synthetic-unknown", "summary": "Real safety is untested.",
            "required_evidence": "Independent real engine review remains required.",
        }],
        "proposals": [{
            "id": "synthetic-proposal", "summary": "Synthetic unimplemented candidate.",
            "status": "NOT_IMPLEMENTED", "evidence": [copy.deepcopy(evidence)],
        }],
        "conclusion": "STATIC_REVIEW_ONLY",
    }


def at(value, path):
    for part in path:
        value = value[part]
    return value


def replace(value, path, replacement):
    result = copy.deepcopy(value)
    if not path:
        return replacement
    at(result, path[:-1])[path[-1]] = replacement
    return result


def nodes(value, path=()):
    yield path, value
    if type(value) is dict:
        for key, item in value.items():
            yield from nodes(item, (*path, key))
    elif type(value) is list:
        for index, item in enumerate(value):
            yield from nodes(item, (*path, index))


def duplicate_json(value, target, key, path=()):
    if type(value) is dict:
        pairs = [
            json.dumps(name) + ": " + duplicate_json(item, target, key, (*path, name))
            for name, item in value.items()
        ]
        if path == target:
            pairs.append(json.dumps(key) + ": " + json.dumps(value[key]))
        return "{" + ", ".join(pairs) + "}"
    if type(value) is list:
        return "[" + ", ".join(
            duplicate_json(item, target, key, (*path, index))
            for index, item in enumerate(value)
        ) + "]"
    return json.dumps(value)


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.report = receipt_report()

    def assert_invalid(self, value):
        with self.assertRaises(ValueError):
            audit.validate_report(json.dumps(value))

    def test_every_field_and_container_rejects_wrong_json_types(self):
        wrong_types = (None, True, False, 0, 1, 0.0, 1.0, "", "wrong", [], {})
        for path, original in nodes(self.report):
            for wrong in wrong_types:
                if type(wrong) is type(original):
                    continue
                with self.subTest(path=path, wrong=wrong):
                    self.assert_invalid(replace(self.report, path, wrong))

    def test_every_object_field_rejects_missing_extra_and_duplicate(self):
        for path, value in nodes(self.report):
            if type(value) is not dict:
                continue
            for key in value:
                changed = copy.deepcopy(self.report)
                del at(changed, path)[key]
                with self.subTest(path=path, missing=key):
                    self.assert_invalid(changed)
                with self.subTest(path=path, duplicate=key), self.assertRaises(ValueError):
                    audit.validate_report(duplicate_json(self.report, path, key))
            changed = copy.deepcopy(self.report)
            at(changed, path)["unexpected"] = False
            with self.subTest(path=path, extra=True):
                self.assert_invalid(changed)

    def test_wrong_fixed_values_and_promoted_boundaries(self):
        changes = [
            (("schema_version",), 0), (("schema_version",), 2),
            (("audit_kind",), "other"), (("audit_kind",), "OWNER-LIFECYCLE"),
            (("conclusion",), "PASS"), (("conclusion",), "ENGINE_SAFE"),
            (("proposals", 0, "status"), "IMPLEMENTED"),
            (("proposals", 0, "status"), "PASS"), (("scope", "read_only"), False),
        ]
        changes.extend((("scope", field), True) for field in EXPECTED_BOUNDARIES
                       if field != "revision_checked")
        for path, wrong in changes:
            with self.subTest(path=path, wrong=wrong):
                self.assert_invalid(replace(self.report, path, wrong))
        for extra in ("revision_checked", "engine_integration", "status", "command"):
            with self.subTest(extra=extra):
                self.assert_invalid({**self.report, extra: True})

    def test_both_audit_kinds_are_valid_only_with_static_conclusions(self):
        for kind in ("owner-lifecycle", "cache-callbacks"):
            report = receipt_report(kind)
            self.assertEqual(report, audit.validate_report(json.dumps(report)))

    def test_malformed_nonfinite_overflow_and_nonobject_json(self):
        encoded = json.dumps(self.report)
        for raw in (
            "", "{", encoded[:-1], encoded + encoded, "PASS\n" + encoded,
            "null", "[]", '"PASS"', "1", "NaN", "Infinity", "-Infinity",
            '{"value": NaN}', '{"value": Infinity}', '{"value": -Infinity}',
            '{"value": 1e9999}', b"\xff", b'{"x": "\xff"}',
            "[" * 2000 + "0" + "]" * 2000,
        ):
            with self.subTest(raw=str(raw)[:80]), self.assertRaises(ValueError):
                audit.validate_report(raw)
        for token in ("NaN", "Infinity", "-Infinity", "1e9999"):
            with self.subTest(token=token), self.assertRaises(ValueError):
                audit.validate_report(encoded.replace('"schema_version": 1',
                                                     '"schema_version": ' + token))

    def test_all_collection_limits_including_per_entry_evidence(self):
        for field, minimum, maximum in (
            ("source_files", 1, 24), ("findings", 1, 64),
            ("unknowns", 1, 32), ("proposals", 0, 12),
        ):
            entries = []
            for index in range(maximum + 1):
                entry = copy.deepcopy(self.report[field][0])
                if field == "source_files":
                    entry["path"] = f"Engine/Source/Runtime/RHI/Synthetic{index}.h"
                else:
                    entry["id"] = f"{field}-{index}"
                entries.append(entry)
            value = copy.deepcopy(self.report)
            value[field] = entries[:maximum]
            if field == "source_files":
                for group in ("findings", "proposals"):
                    value[group][0]["evidence"][0]["path"] = entries[0]["path"]
            audit.validate_report(json.dumps(value))
            value[field] = entries
            with self.subTest(field=field, count=maximum + 1):
                self.assert_invalid(value)
            value = copy.deepcopy(self.report)
            value[field] = []
            if minimum:
                with self.subTest(field=field, count=0):
                    self.assert_invalid(value)
            else:
                audit.validate_report(json.dumps(value))
        for field in ("findings", "proposals"):
            path = (field, 0, "evidence")
            entry = at(self.report, path)[0]
            audit.validate_report(json.dumps(replace(self.report, path, [entry] * 16)))
            for count in (0, 17):
                with self.subTest(field=field, count=count):
                    self.assert_invalid(replace(self.report, path, [entry] * count))

    def test_summary_and_required_evidence_character_bounds(self):
        paths = [(field, 0, "summary") for field in ("findings", "unknowns", "proposals")]
        paths.append(("unknowns", 0, "required_evidence"))
        for path in paths:
            for valid in ("a", "\u4e2d" * 2000):
                audit.validate_report(json.dumps(replace(self.report, path, valid)))
            for invalid in ("", "a" * 2001, "\u4e2d" * 2001):
                with self.subTest(path=path, length=len(invalid)):
                    self.assert_invalid(replace(self.report, path, invalid))

    def test_ids_are_nonempty_and_unique_across_all_three_collections(self):
        for field in ("findings", "unknowns", "proposals"):
            self.assert_invalid(replace(self.report, (field, 0, "id"), ""))
            value = copy.deepcopy(self.report)
            value[field].append(copy.deepcopy(value[field][0]))
            self.assert_invalid(value)
        for left, right in (("findings", "unknowns"), ("unknowns", "proposals"),
                            ("proposals", "findings")):
            self.assert_invalid(replace(self.report, (left, 0, "id"),
                                        self.report[right][0]["id"]))

    def test_source_sizes_sha256_and_ranges_are_exact(self):
        for size in (-1, audit.MAX_SOURCE_BYTES + 1):
            self.assert_invalid(replace(self.report, ("source_files", 0, "bytes"), size))
        for size in (0, audit.MAX_SOURCE_BYTES):
            audit.validate_report(json.dumps(replace(
                self.report, ("source_files", 0, "bytes"), size)))
        for path in (("source_files", 0, "sha256"),
                     ("findings", 0, "evidence", 0, "sha256"),
                     ("proposals", 0, "evidence", 0, "sha256")):
            for wrong in ("", "a" * 63, "a" * 65, "A" * 64, "g" * 64,
                          " " + "a" * 64, "a" * 64 + "\n"):
                with self.subTest(path=path, wrong=wrong):
                    self.assert_invalid(replace(self.report, path, wrong))
        for start, end in ((0, 1), (-1, 1), (2, 1), (1, 121)):
            value = copy.deepcopy(self.report)
            value["findings"][0]["evidence"][0].update(line_start=start, line_end=end)
            self.assert_invalid(value)
        value = copy.deepcopy(self.report)
        value["findings"][0]["evidence"][0].update(line_start=10, line_end=129)
        audit.validate_report(json.dumps(value))

    def test_paths_reject_traversal_empty_dot_absolute_backslash_and_lookalikes(self):
        paths = (
            "", "/" + SOURCE_PATH, "./" + SOURCE_PATH, SOURCE_PATH + "/",
            SOURCE_PATH.replace("/Private/", "//Private/"),
            SOURCE_PATH.replace("/Private/", "/./Private/"),
            SOURCE_PATH.replace("/Private/", "/../Private/"),
            SOURCE_PATH.replace("/", "\\"),
            SOURCE_PATH.replace("VulkanRHI/", "VulkanRHI-extra/"),
            SOURCE_PATH.replace("Runtime/", "RuntimeFake/"),
            SOURCE_PATH.replace("Engine/", "engine/"),
            SOURCE_PATH.replace(".cpp", ".CPP"),
            SOURCE_PATH.replace(".cpp", ".txt"),
            SOURCE_PATH + ".so", SOURCE_PATH + "\0", "C:/" + SOURCE_PATH,
            "Engine/Source/Runtime/VulkanRHI.cpp",
        )
        targets = (("source_files", 0, "path"), ("findings", 0, "evidence", 0, "path"),
                   ("proposals", 0, "evidence", 0, "path"))
        for path in paths:
            for target in targets:
                with self.subTest(path=path, target=target):
                    self.assert_invalid(replace(self.report, target, path))
        value = copy.deepcopy(self.report)
        value["source_files"].append(copy.deepcopy(value["source_files"][0]))
        self.assert_invalid(value)
        undeclared = "Engine/Source/Runtime/RenderCore/Undeclared.h"
        self.assert_invalid(replace(self.report, targets[1], undeclared))

    def test_each_of_three_source_prefixes_and_four_extensions_is_allowed(self):
        for directory in ("VulkanRHI", "RHI", "RenderCore"):
            for extension in (".cpp", ".h", ".inl", ".cs"):
                path = f"Engine/Source/Runtime/{directory}/Private/Synthetic{extension}"
                value = receipt_report(path=path)
                with self.subTest(path=path):
                    self.assertEqual(value, audit.validate_report(json.dumps(value)))


class FileFixtureTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.ue_root = self.directory / "ue"
        self.source = self.ue_root / SOURCE_PATH
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(SOURCE_BYTES)
        self.report_paths = tuple(self.directory / f"audit-{index}.json" for index in (1, 2))
        self.reports = [receipt_report(kind) for kind in ("owner-lifecycle", "cache-callbacks")]
        self.save_reports()

    def save_reports(self):
        for path, report in zip(self.report_paths, self.reports):
            path.write_text(json.dumps(report), encoding="utf-8")

    def verify(self):
        return audit.verify_audits(self.ue_root, self.report_paths)

    def assert_fails(self, pattern=None):
        with self.assertRaises((ValueError, OSError)) as raised:
            self.verify()
        if pattern:
            self.assertRegex(str(raised.exception), pattern)

    def test_success_exact_fields_deduplicates_paths_counts_range_occurrences(self):
        self.reports[1]["findings"][0]["evidence"] *= 3
        self.save_reports()
        self.assertEqual({
            "status": "SOURCE_AUDIT_VERIFIED", "verified_reports": 2,
            "verified_files": 1, "verified_ranges": 6, **EXPECTED_BOUNDARIES,
        }, self.verify())

    def test_distinct_files_are_counted_once_across_reports(self):
        other = "Engine/Source/Runtime/RenderCore/Private/Other.inl"
        path = self.ue_root / other
        path.parent.mkdir(parents=True)
        path.write_bytes(b"// another synthetic file\n")
        for report in self.reports:
            report["source_files"].append({
                "path": other, "bytes": path.stat().st_size, "sha256": sha(path.read_bytes()),
            })
        self.save_reports()
        self.assertEqual(2, self.verify()["verified_files"])

    def test_exact_two_reports_and_kind_set(self):
        for count in (0, 1, 3):
            with self.subTest(count=count), self.assertRaises(ValueError):
                audit.verify_audits(self.ue_root, (self.report_paths * 2)[:count])
        self.reports[1]["audit_kind"] = self.reports[0]["audit_kind"]
        self.save_reports()
        self.assert_fails("audit kinds")
        self.reports.reverse()
        self.reports[0]["audit_kind"] = "cache-callbacks"
        self.save_reports()
        self.assertEqual(2, self.verify()["verified_reports"])

    def test_missing_checkout_report_or_declared_source_fails(self):
        with self.assertRaises(OSError):
            audit.verify_audits(self.directory / "absent", self.report_paths)
        for path in (*self.report_paths, self.source):
            original = path.read_bytes()
            path.unlink()
            with self.subTest(path=path):
                self.assert_fails()
            path.write_bytes(original)

    def test_source_size_hash_same_size_corruption_and_inconsistent_second_receipt(self):
        for change in (SOURCE_BYTES + b"\n", SOURCE_BYTES.replace(b"inert", b"other")):
            self.source.write_bytes(change)
            with self.subTest(change=change):
                self.assert_fails("size/SHA256")
        self.source.write_bytes(SOURCE_BYTES)
        for field, wrong in (("bytes", len(SOURCE_BYTES) - 1), ("sha256", "0" * 64)):
            saved = copy.deepcopy(self.reports)
            self.reports[1]["source_files"][0][field] = wrong
            self.save_reports()
            with self.subTest(field=field):
                self.assert_fails("size/SHA256")
            self.reports = saved

    def test_ranges_use_inclusive_byte_lines_crlf_and_nonterminal_newline(self):
        for data in (b"one\r\ntwo\r\nthree", b"one\ntwo\nthree\n",
                     b"one\rtwo\rthree", b"one\x0btwo\x0c\nthree\x85end\nlast",
                     b"one\r\n\xff\nlast"):
            self.source.write_bytes(data)
            self.reports = [receipt_report(kind, data=data)
                            for kind in ("owner-lifecycle", "cache-callbacks")]
            for report in self.reports:
                report["findings"][0]["evidence"][0].update(
                    line_start=2, line_end=3,
                    sha256=sha(b"".join(data.splitlines(keepends=True)[1:3])),
                )
                last_line = len(data.splitlines(keepends=True))
                report["proposals"][0]["evidence"][0].update(
                    line_start=last_line, line_end=last_line,
                    sha256=sha(data.splitlines(keepends=True)[-1]),
                )
            self.save_reports()
            with self.subTest(data=data):
                self.assertEqual(4, self.verify()["verified_ranges"])

    def test_wrong_offsets_out_of_bounds_hash_or_newline_normalization_fails(self):
        original = copy.deepcopy(self.reports)
        for update in (
            {"line_start": 2, "line_end": 2},
            {"line_start": 1, "line_end": 2},
            {"line_start": 4, "line_end": 4, "sha256": sha(b"")},
            {"sha256": sha(SOURCE_BYTES.splitlines(keepends=True)[0].replace(b"\r\n", b"\n"))},
            {"sha256": "0" * 64},
        ):
            self.reports = copy.deepcopy(original)
            self.reports[0]["findings"][0]["evidence"][0].update(update)
            self.save_reports()
            with self.subTest(update=update):
                self.assert_fails("range")
        self.reports = copy.deepcopy(original)
        self.reports[0]["proposals"][0]["evidence"][0].update(
            line_start=3, line_end=3, sha256=sha(SOURCE_BYTES.splitlines(keepends=True)[2] + b"\n"),
        )
        self.save_reports()
        self.assert_fails("range")

    def test_empty_source_can_be_declared_but_cannot_supply_a_line(self):
        empty_path = "Engine/Source/Runtime/RHI/Empty.h"
        empty = self.ue_root / empty_path
        empty.parent.mkdir(parents=True)
        empty.write_bytes(b"")
        for report in self.reports:
            report["source_files"].append({"path": empty_path, "bytes": 0, "sha256": sha(b"")})
        self.save_reports()
        self.assertEqual(2, self.verify()["verified_files"])
        self.reports[0]["findings"][0]["evidence"][0].update(
            path=empty_path, line_start=1, line_end=1, sha256=sha(b""),
        )
        self.save_reports()
        self.assert_fails("beyond source")

    def test_120_line_inclusive_limit_is_enforced(self):
        data = b"// synthetic\n" * 121
        self.source.write_bytes(data)
        self.reports = [receipt_report(kind, data=data)
                        for kind in ("owner-lifecycle", "cache-callbacks")]
        self.reports[0]["findings"][0]["evidence"][0].update(
            line_start=2, line_end=121, sha256=sha(b"// synthetic\n" * 120),
        )
        self.save_reports()
        self.assertEqual(4, self.verify()["verified_ranges"])
        self.reports[0]["findings"][0]["evidence"][0]["line_start"] = 1
        self.save_reports()
        self.assert_fails("at most 120")

    def test_report_and_source_exact_read_limits_and_overflow(self):
        raw = self.report_paths[0].read_bytes()
        self.report_paths[0].write_bytes(raw + b" " * (audit.MAX_REPORT_BYTES - len(raw)))
        self.assertEqual(2, self.verify()["verified_reports"])
        self.report_paths[0].write_bytes(self.report_paths[0].read_bytes() + b" ")
        self.assert_fails("bounded regular")
        self.save_reports()
        data = b"// synthetic\n" + b"x" * (audit.MAX_SOURCE_BYTES - len(b"// synthetic\n"))
        self.source.write_bytes(data)
        self.reports = [receipt_report(kind, data=data)
                        for kind in ("owner-lifecycle", "cache-callbacks")]
        self.save_reports()
        self.assertEqual(1, self.verify()["verified_files"])
        self.source.write_bytes(data + b"x")
        self.assert_fails("bounded regular")

    def test_file_growth_past_bound_during_read_never_reads_unbounded_data(self):
        reader = audit.ReadOnlyInputs()
        actual_read = os.read
        observed = []

        def grow(fd, count):
            data = actual_read(fd, count)
            observed.append(len(data))
            if len(observed) == 1:
                with self.source.open("ab") as stream:
                    stream.write(b"x" * 200)
            return data

        with mock.patch.object(audit.os, "read", side_effect=grow), \
                self.assertRaises(ValueError):
            reader.read(self.source, 100)
        self.assertLessEqual(sum(observed), 101)

    def test_short_read_without_matching_metadata_is_rejected(self):
        actual_read = os.read
        called = False

        def truncate_read(fd, count):
            nonlocal called
            if called:
                return b""
            called = True
            return actual_read(fd, 1)

        with mock.patch.object(audit.os, "read", side_effect=truncate_read), \
                self.assertRaisesRegex(ValueError, "changed during read"):
            audit.ReadOnlyInputs().read(self.source, audit.MAX_SOURCE_BYTES)

    def test_source_root_parent_and_leaf_symlinks_including_loops_fail(self):
        for original in (self.ue_root, self.source.parent, self.source):
            backup = original.with_name(original.name + "-real")
            original.rename(backup)
            for target in (backup, original):
                original.symlink_to(target, target_is_directory=backup.is_dir())
                with self.subTest(original=original, target=target):
                    self.assert_fails()
                original.unlink()
            backup.rename(original)
        alias = self.directory / "alias"
        alias.symlink_to(self.directory, target_is_directory=True)
        with self.assertRaises(OSError):
            audit.verify_audits(alias / "ue", self.report_paths)
        alias.unlink()
        alias.symlink_to(alias)
        with self.assertRaises(OSError):
            audit.verify_audits(alias / "ue", self.report_paths)

    def test_report_parent_and_leaf_symlinks_and_loops_fail(self):
        parent = self.directory / "reports"
        parent.mkdir()
        saved_paths = self.report_paths
        relocated = tuple(parent / path.name for path in saved_paths)
        for old, new in zip(saved_paths, relocated):
            old.rename(new)
        self.report_paths = relocated
        for original in (parent, relocated[0]):
            backup = original.with_name(original.name + "-real")
            original.rename(backup)
            for target in (backup, original):
                original.symlink_to(target, target_is_directory=backup.is_dir())
                with self.subTest(original=original, target=target):
                    self.assert_fails()
                original.unlink()
            backup.rename(original)

    def test_fifo_and_directory_rejected_before_data_open_or_read(self):
        for path in (self.source, self.report_paths[0]):
            original = path.read_bytes()
            path.unlink()
            for kind in ("fifo", "directory"):
                if kind == "fifo":
                    os.mkfifo(path)
                else:
                    path.mkdir()
                actual_open = os.open
                data_opens = []

                def tracked_open(name, flags, *args, **kwargs):
                    if str(name).startswith("/proc/self/fd/"):
                        data_opens.append(name)
                    return actual_open(name, flags, *args, **kwargs)

                with self.subTest(path=path, kind=kind), \
                        mock.patch.object(audit.os, "open", side_effect=tracked_open), \
                        mock.patch.object(audit.os, "read") as read, \
                        self.assertRaisesRegex(ValueError, "bounded regular"):
                    audit.ReadOnlyInputs().read(path, audit.MAX_SOURCE_BYTES)
                self.assertEqual([], data_opens)
                read.assert_not_called()
                path.rmdir() if kind == "directory" else path.unlink()
            path.write_bytes(original)

    def test_device_metadata_is_rejected_without_device_io(self):
        actual_fstat = os.fstat
        actual_open = os.open
        data_opens = []

        def device_metadata(fd):
            value = actual_fstat(fd)
            if stat.S_ISREG(value.st_mode):
                return SimpleNamespace(**{
                    name: stat.S_IFCHR if name == "st_mode" else getattr(value, name)
                    for name in audit.FILE_FIELDS
                })
            return value

        def tracked_open(name, flags, *args, **kwargs):
            if str(name).startswith("/proc/self/fd/"):
                data_opens.append(name)
            return actual_open(name, flags, *args, **kwargs)

        with mock.patch.object(audit.os, "fstat", side_effect=device_metadata), \
                mock.patch.object(audit.os, "open", side_effect=tracked_open), \
                mock.patch.object(audit.os, "read") as read, \
                self.assertRaisesRegex(ValueError, "bounded regular"):
            audit.ReadOnlyInputs().read(self.source, audit.MAX_SOURCE_BYTES)
        self.assertEqual([], data_opens)
        read.assert_not_called()

    def test_relative_or_traversing_ue_root_is_rejected(self):
        for root in (Path("ue"), self.ue_root / ".." / "ue"):
            with self.subTest(root=root), self.assertRaises(ValueError):
                audit.verify_audits(root, self.report_paths)

    def test_source_and_report_corruption_during_read_is_rejected(self):
        for target in (self.source, self.report_paths[0]):
            original = target.read_bytes()
            actual_read = os.read
            mutated = False

            def mutate(fd, count):
                nonlocal mutated
                data = actual_read(fd, count)
                metadata = os.fstat(fd)
                if not mutated and metadata.st_ino == target.stat().st_ino:
                    mutated = True
                    target.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
                return data

            with self.subTest(target=target), \
                    mock.patch.object(audit.os, "read", side_effect=mutate):
                self.assert_fails("changed during read")
            self.assertTrue(mutated)
            target.write_bytes(original)

    def test_path_replacement_between_pin_and_data_open_is_rejected(self):
        actual_open = os.open
        replaced = False
        replacement = self.directory / "replacement"
        replacement.write_bytes(SOURCE_BYTES)

        def swap(name, flags, *args, **kwargs):
            nonlocal replaced
            if str(name).startswith("/proc/self/fd/") and not replaced:
                replaced = True
                replacement.replace(self.source)
            return actual_open(name, flags, *args, **kwargs)

        with mock.patch.object(audit.os, "open", side_effect=swap), \
                self.assertRaisesRegex(ValueError, "input changed"):
            audit.ReadOnlyInputs().read(self.source, audit.MAX_SOURCE_BYTES)

    def test_every_pinned_file_metadata_field_is_checked_after_read(self):
        for field in ("st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns", "st_ctime_ns"):
            actual_fstat = os.fstat
            regular_calls = 0

            def changed_metadata(fd):
                nonlocal regular_calls
                value = actual_fstat(fd)
                if stat.S_ISREG(value.st_mode):
                    regular_calls += 1
                    if regular_calls >= 3:
                        return SimpleNamespace(**{
                            name: getattr(value, name) + (1 if name == field else 0)
                            for name in audit.FILE_FIELDS
                        })
                return value

            with self.subTest(field=field), \
                    mock.patch.object(audit.os, "fstat", side_effect=changed_metadata), \
                    self.assertRaisesRegex(ValueError, "changed during read"):
                audit.ReadOnlyInputs().read(self.source, audit.MAX_SOURCE_BYTES)

    def test_source_drift_between_reports_is_rejected_even_when_source_is_cached(self):
        original_read = audit.ReadOnlyInputs.read
        source_reads = 0

        def drift(reader, path, maximum):
            nonlocal source_reads
            data = original_read(reader, path, maximum)
            if Path(path) == self.source:
                source_reads += 1
            if Path(path) == self.report_paths[1]:
                before = self.source.stat()
                self.source.write_bytes(SOURCE_BYTES.replace(b"inert", b"other"))
                os.utime(self.source, ns=(before.st_atime_ns, before.st_mtime_ns))
            return data

        with mock.patch.object(audit.ReadOnlyInputs, "read", new=drift):
            self.assert_fails("final recheck")
        self.assertEqual(1, source_reads)

    def test_report_drift_after_its_read_is_rejected(self):
        original_read = audit.ReadOnlyInputs.read

        def drift(reader, path, maximum):
            data = original_read(reader, path, maximum)
            if Path(path) == self.source:
                raw = self.report_paths[0].read_bytes()
                self.report_paths[0].write_bytes(raw.replace(b"Inert text", b"Other text"))
            return data

        with mock.patch.object(audit.ReadOnlyInputs, "read", new=drift):
            self.assert_fails("final recheck")

    def test_replacement_at_final_recheck_rejects_identical_bytes_and_mtime(self):
        original_recheck = audit.ReadOnlyInputs.recheck
        for target in (self.source, self.report_paths[0]):
            def replace_at_recheck(reader):
                metadata = target.stat()
                replacement = self.directory / "new-inode"
                replacement.write_bytes(target.read_bytes())
                os.utime(replacement, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
                replacement.replace(target)
                return original_recheck(reader)

            with self.subTest(target=target), \
                    mock.patch.object(audit.ReadOnlyInputs, "recheck", new=replace_at_recheck):
                self.assert_fails("final recheck")

    def test_parent_replacement_or_new_symlink_at_final_recheck_is_rejected(self):
        original_recheck = audit.ReadOnlyInputs.recheck
        for target in (self.ue_root, self.source.parent):
            backup = target.with_name(target.name + "-old")

            def replace_parent(reader):
                target.rename(backup)
                target.mkdir()
                return original_recheck(reader)

            with self.subTest(target=target), \
                    mock.patch.object(audit.ReadOnlyInputs, "recheck", new=replace_parent):
                self.assert_fails("directory identity changed")
            target.rmdir()
            backup.rename(target)

            def symlink_parent(reader):
                target.rename(backup)
                target.symlink_to(backup, target_is_directory=True)
                return original_recheck(reader)

            with self.subTest(target=target), \
                    mock.patch.object(audit.ReadOnlyInputs, "recheck", new=symlink_parent):
                self.assert_fails()
            target.unlink()
            backup.rename(target)

    def test_thread_mutation_during_read_and_final_recheck_is_deterministic(self):
        for phase in ("read", "final recheck"):
            ready = threading.Event()
            finished = threading.Event()
            failures = []
            self.source.write_bytes(SOURCE_BYTES)

            def writer():
                try:
                    if not ready.wait(5):
                        raise RuntimeError("mutation handshake timed out")
                    self.source.write_bytes(SOURCE_BYTES.replace(b"inert", b"other"))
                except BaseException as error:
                    failures.append(error)
                finally:
                    finished.set()

            thread = threading.Thread(target=writer, daemon=True)
            thread.start()
            actual_read = os.read
            original_recheck = audit.ReadOnlyInputs.recheck
            triggered = False

            def concurrent_read(fd, count):
                nonlocal triggered
                data = actual_read(fd, count)
                if not triggered and os.fstat(fd).st_ino == self.source.stat().st_ino:
                    triggered = True
                    ready.set()
                    self.assertTrue(finished.wait(5))
                return data

            def concurrent_recheck(reader):
                actual_open = os.open

                def during_walk(name, flags, *args, **kwargs):
                    fd = actual_open(name, flags, *args, **kwargs)
                    if name == self.source.name and flags & os.O_PATH:
                        ready.set()
                        self.assertTrue(finished.wait(5))
                    return fd

                with mock.patch.object(audit.os, "open", side_effect=during_walk):
                    return original_recheck(reader)

            patch = (mock.patch.object(audit.os, "read", side_effect=concurrent_read)
                     if phase == "read" else mock.patch.object(
                         audit.ReadOnlyInputs, "recheck", new=concurrent_recheck))
            try:
                with self.subTest(phase=phase), patch:
                    self.assert_fails("changed")
            finally:
                ready.set()
                thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertEqual([], failures)

    def test_cli_success_and_failure_exact_boundary_fields(self):
        for valid in (True, False):
            if not valid:
                self.source.unlink()
            stdout = io.StringIO()
            with mock.patch.object(audit, "REPORT_PATHS", self.report_paths), \
                    mock.patch("sys.stdout", stdout):
                code = audit.main(["--ue-root", str(self.ue_root)])
            result = json.loads(stdout.getvalue())
            self.assertEqual(0 if valid else 2, code)
            self.assertEqual("SOURCE_AUDIT_VERIFIED" if valid else "SOURCE_AUDIT_FAILED",
                             result["status"])
            for field, expected in EXPECTED_BOUNDARIES.items():
                self.assertIs(expected, result[field])
            self.assertEqual(
                {"status", "verified_reports", "verified_files", "verified_ranges",
                 *EXPECTED_BOUNDARIES} if valid else {"status", "error", *EXPECTED_BOUNDARIES},
                set(result),
            )
            if not valid:
                self.assertTrue(result["error"])

    def test_default_reports_root_and_cli_have_no_execution_or_skip_overrides(self):
        self.assertEqual(ROOT / "third_party/unreal-engine", audit.DEFAULT_UE_ROOT)
        self.assertEqual((
            ROOT / "config/carla/bridge-owner-audit-20261202.json",
            ROOT / "config/carla/bridge-cache-audit-20261202.json",
        ), audit.REPORT_PATHS)
        with mock.patch.object(audit, "verify_audits", return_value={}) as verify, \
                mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(0, audit.main([]))
        verify.assert_called_once_with(audit.DEFAULT_UE_ROOT)
        for arguments in (
            ["--command", "/bin/true"], ["--report", str(self.report_paths[0])],
            ["--source", str(self.source)], ["--skip"], ["--allow-missing"],
            ["--engine-integration"], ["--revision", "anything"],
            ["--ue", str(self.ue_root)], ["--ue-root"], ["positional"],
        ):
            stdout = io.StringIO()
            with self.subTest(arguments=arguments), mock.patch("sys.stdout", stdout):
                self.assertEqual(2, audit.main(arguments))
            result = json.loads(stdout.getvalue())
            self.assertEqual("SOURCE_AUDIT_FAILED", result["status"])
            self.assertTrue(result["error"])
            for field in EXPECTED_BOUNDARIES:
                self.assertIs(False, result[field])

    def test_cli_missing_checkout_or_report_does_not_skip(self):
        for root, paths in (
            (self.directory / "missing-ue", self.report_paths),
            (self.ue_root, (self.directory / "missing-report", self.report_paths[1])),
        ):
            stdout = io.StringIO()
            with self.subTest(root=root, paths=paths), \
                    mock.patch.object(audit, "REPORT_PATHS", paths), \
                    mock.patch("sys.stdout", stdout):
                self.assertEqual(2, audit.main(["--ue-root", str(root)]))
            self.assertEqual("SOURCE_AUDIT_FAILED", json.loads(stdout.getvalue())["status"])

    def test_cli_handles_expected_input_errors_as_structured_failures(self):
        for error in (ValueError("bad receipt"), OSError("missing file"),
                      TypeError("bad type"), OverflowError("large integer"),
                      RecursionError("deep JSON")):
            stdout = io.StringIO()
            with self.subTest(error=error), \
                    mock.patch.object(audit, "verify_audits", side_effect=error), \
                    mock.patch("sys.stdout", stdout):
                self.assertEqual(2, audit.main([]))
            self.assertEqual({
                "status": "SOURCE_AUDIT_FAILED", "error": str(error), **EXPECTED_BOUNDARIES,
            }, json.loads(stdout.getvalue()))


if __name__ == "__main__":
    unittest.main()
