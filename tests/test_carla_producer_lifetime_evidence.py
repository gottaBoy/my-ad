"""Pure temporary source fixtures; success never establishes engine safety."""

import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).absolute().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "producer_lifetime_check", ROOT / "scripts/carla/check_producer_lifetime_evidence.py")
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(report):
    return json.dumps(report).encode("utf-8")


class ProducerEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="carla-producer-receipts-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.engine = self.base / "synthetic-engine"
        self.report_path = self.base / "synthetic-evidence.json"
        self.report = json.loads(check.REPORT.read_bytes())
        self.sources = {}
        for item in self.report["source_files"]:
            path = item["path"]
            count = max((end for name, start, end in check.RECEIPTS.values()
                         if name == path), default=3)
            # Mixed endings and a non-UTF8 tail catch decoding/newline conversion.
            data = b"// synthetic, inert source\r\n" * count + b"// tail \xff"
            self.sources[path] = data
            target = self.engine / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            item.update(bytes=len(data), sha256=sha(data))
        for item in self.report["receipts"].values():
            lines = self.sources[item["path"]].splitlines(keepends=True)
            item["sha256"] = sha(b"".join(
                lines[item["line_start"] - 1:item["line_end"]]))
        self.save()

    def save(self, report=None):
        self.report_path.write_bytes(encoded(self.report if report is None else report))

    def verify(self):
        return check.verify_evidence(self.engine, self.report_path)

    def rejected_schema(self, mutate):
        report = copy.deepcopy(self.report)
        mutate(report)
        with self.assertRaises(ValueError):
            check.validate_report(encoded(report))

    def test_inert_receipts_verify_only_partial_coverage(self):
        result = self.verify()
        self.assertEqual("PRODUCER_LIFETIME_EVIDENCE_VERIFIED", result["status"])
        self.assertEqual("PARTIAL", result["coverage"])
        self.assertEqual("NOT_IMPLEMENTED", result["bridge"])
        self.assertEqual(len(check.SOURCES), result["verified_files"])
        self.assertEqual(len(check.RECEIPTS), result["verified_ranges"])
        self.assertEqual(len(check.PATHS), result["verified_paths"])
        self.assertEqual(len(check.LINKS), result["verified_closure_links"])
        for key, expected in check.BOUNDARIES.items():
            self.assertIs(expected, result[key])

    def test_every_boundary_rejects_promotion_and_nonboolean(self):
        for key, expected in check.BOUNDARIES.items():
            for bad in (not expected, int(expected), str(expected)):
                with self.subTest(key=key, bad=bad):
                    self.rejected_schema(
                        lambda r: r["scope"].__setitem__(key, bad))

    def test_full_coverage_or_implemented_bridge_rejected(self):
        for key, value in (("coverage", "FULL"), ("bridge", "IMPLEMENTED"),
                           ("conclusion", "SAFE"), ("audit_kind", "owner-lifecycle"),
                           ("schema_version", True)):
            with self.subTest(key=key):
                self.rejected_schema(lambda r: r.__setitem__(key, value))

    def test_every_path_rejects_overclaimed_status(self):
        for key in check.PATHS:
            with self.subTest(path=key):
                self.rejected_schema(
                    lambda r: r["paths"][key].__setitem__("status", "PROTECTED"))

    def test_required_paths_unknowns_and_receipts_cannot_be_removed(self):
        for field in ("paths", "unknowns", "receipts"):
            for key in self.report[field]:
                with self.subTest(field=field, key=key):
                    self.rejected_schema(lambda r: r[field].pop(key))

    def test_unknowns_cannot_be_cleared(self):
        for key in check.UNKNOWNS:
            with self.subTest(key=key):
                self.rejected_schema(
                    lambda r: r["unknowns"][key].__setitem__("status", "PROVED"))

    def test_every_closure_link_and_endpoint_is_required(self):
        for key in check.LINKS:
            for mutate in (
                lambda r: r["closure_links"].pop(key),
                lambda r: r["closure_links"][key].__setitem__("to", "removed_endpoint"),
                lambda r: r["closure_links"][key]["source_refs"].pop(),
            ):
                with self.subTest(link=key):
                    self.rejected_schema(mutate)

    def test_path_cannot_omit_parent_or_shutdown_links(self):
        for key in check.PATHS:
            for field in ("source_refs", "closure_links"):
                with self.subTest(path=key, field=field):
                    self.rejected_schema(lambda r: r["paths"][key][field].pop())

    def test_all_schema_objects_reject_extra_fields(self):
        for field in (None, "scope", "paths", "closure_links", "unknowns", "receipts"):
            with self.subTest(field=field):
                self.rejected_schema(
                    lambda r: (r if field is None else r[field]).__setitem__("extra", 0))
        self.rejected_schema(
            lambda r: r["source_files"][0].__setitem__("extra", 0))
        self.rejected_schema(
            lambda r: r["paths"]["normal_async"].__setitem__("extra", 0))

    def test_duplicate_nonfinite_or_wrong_type_json_rejected(self):
        raw = encoded(self.report)
        for data in (
            raw.replace(b'"coverage": "PARTIAL"', b'"coverage": "PARTIAL", "coverage": "FULL"'),
            raw.replace(b'"schema_version": 1', b'"schema_version": NaN'),
            raw.replace(b'"schema_version": 1', b'"schema_version": 1.0'),
            b"[]",
        ):
            with self.subTest(data=data[:35]):
                with self.assertRaises(ValueError):
                    check.validate_report(data)

    def test_exact_scope_rejects_paths_reorder_and_size_bounds(self):
        for bad in ("../escape.cpp", "/tmp/escape.cpp",
                    "Engine/Source/Runtime/Launch/Private/Other.cpp",
                    check.SOURCES[0].replace("/", "\\")):
            with self.subTest(path=bad):
                self.rejected_schema(
                    lambda r: r["source_files"][0].__setitem__("path", bad))
        for bad in (True, 0, 2 * 1024**2):
            with self.subTest(size=bad):
                self.rejected_schema(
                    lambda r: r["source_files"][0].__setitem__("bytes", bad))
        self.rejected_schema(lambda r: r["source_files"].reverse())
        self.rejected_schema(lambda r: r["source_files"].pop())
        self.rejected_schema(lambda r: [
            item.__setitem__("bytes", check.MAX_FILE_BYTES)
            for item in r["source_files"]])

    def test_ranges_cannot_move_expand_or_use_bool(self):
        for field, value in (("line_start", 1), ("line_start", True),
                             ("line_end", 5000), ("path", check.SOURCES[1])):
            with self.subTest(field=field, value=value):
                self.rejected_schema(
                    lambda r: r["receipts"]["compile_result"].__setitem__(field, value))

    def test_changed_source_identity_and_range_hash_rejected(self):
        path = self.engine / check.SOURCES[0]
        path.write_bytes(b"!" + self.sources[check.SOURCES[0]][1:])
        with self.assertRaisesRegex(ValueError, "source identity"):
            self.verify()
        path.write_bytes(self.sources[check.SOURCES[0]])
        self.report["receipts"]["compile_result"]["sha256"] = "0" * 64
        self.save()
        with self.assertRaisesRegex(ValueError, "range identity"):
            self.verify()

    def test_resealed_short_source_cannot_remove_required_ranges(self):
        path = check.SOURCES[0]
        data = b"// too short\n"
        (self.engine / path).write_bytes(data)
        self.report["source_files"][0].update(bytes=len(data), sha256=sha(data))
        self.save()
        with self.assertRaisesRegex(ValueError, "source range does not exist"):
            self.verify()

    def test_nofollow_source_leaf_directory_root_and_report(self):
        targets = (
            self.engine / check.SOURCES[0],
            self.engine / "Engine/Source/Runtime/RHI",
            self.engine,
            self.report_path,
        )
        for target in targets:
            with self.subTest(target=target):
                saved = target.with_name(target.name + ".saved")
                target.rename(saved)
                target.symlink_to(saved, target_is_directory=saved.is_dir())
                try:
                    with self.assertRaises((ValueError, OSError)):
                        self.verify()
                finally:
                    target.unlink()
                    saved.rename(target)

    def test_nonregular_source_rejected_without_io(self):
        target = self.engine / check.SOURCES[0]
        target.unlink()
        target.mkdir()
        with self.assertRaisesRegex(ValueError, "bounded regular"):
            self.verify()

    def test_changed_source_after_read_rejected_by_final_recheck(self):
        read = check.ReadOnlyInputs.read
        target = self.engine / check.SOURCES[-1]

        def mutate_after_read(inputs, path, maximum):
            data = read(inputs, path, maximum)
            if Path(path) == target:
                target.write_bytes(data + b"// drift")
            return data

        with mock.patch.object(check.ReadOnlyInputs, "read", mutate_after_read):
            with self.assertRaisesRegex(ValueError, "final recheck"):
                self.verify()

    def test_missing_source_and_oversized_report_fail(self):
        target = self.engine / check.SOURCES[-1]
        target.unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify()
        self.report_path.write_bytes(b" " * (check.MAX_REPORT_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "bounded regular"):
            self.verify()

    def test_cli_failure_retains_partial_false_boundaries(self):
        with mock.patch.object(sys, "argv", ["check_producer_lifetime_evidence.py"]), \
                mock.patch.object(check, "verify_evidence", side_effect=ValueError("fixture failure")), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as output:
            self.assertEqual(2, check.main())
        result = json.loads(output.getvalue())
        self.assertEqual("PARTIAL", result["coverage"])
        self.assertEqual("PRODUCER_LIFETIME_EVIDENCE_FAILED", result["status"])
        for key, expected in check.BOUNDARIES.items():
            self.assertIs(expected, result[key])

    def test_cli_has_no_arbitrary_root_or_report_option(self):
        with mock.patch.object(sys, "argv", ["check", "--ue-root", "/tmp"]), \
                mock.patch("sys.stderr", new_callable=io.StringIO):
            with self.assertRaises(SystemExit) as failure:
                check.main()
        self.assertEqual(2, failure.exception.code)


if __name__ == "__main__":
    unittest.main()
