"""Compile the exact setup insertion using only the pinned supported API shim."""

import hashlib
from pathlib import Path
import tempfile
import unittest

from scripts.carla import check_callback_state_patch as check
from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/carla_callback_setup_fixture.cpp"
OLD_COMMIT = "f89e6b35386dec3d04bb34625f10df0463ff70b2"
OLD_LINE = "FTCHARToANSI CarlaPatternAnsi(*CarlaStackTracePattern);"
NEW_LINE = "auto CarlaPatternAnsi = StringCast<ANSICHAR>(*CarlaStackTracePattern);"


class CallbackSetupSourceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE:
            raise AssertionError("bounded Linux GCC required")
        cls.temporary = tempfile.TemporaryDirectory(prefix="carla-callback-setup-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        with check.reviewed_copy() as (cls.original, cls.patched):
            cls.block = check.standalone_setup(cls.patched)
        # Independently apply the committed pre-fix artifact to the same bytes.
        result = native_command([
            "git", "-C", str(ROOT), "show", OLD_COMMIT + ":" +
            str(check.PATCH.relative_to(ROOT)),
        ])
        if result.returncode:
            raise AssertionError(result.stderr)
        old_artifact = result.stdout
        old_root = cls.directory / "old"
        old_source = old_root / check.RELATIVE
        old_source.parent.mkdir(parents=True)
        old_source.write_text(cls.original, encoding="utf-8")
        result = native_command(["git", "-C", str(old_root), "apply", "--check", "-"],
                                input=old_artifact)
        if result.returncode:
            raise AssertionError(result.stderr)
        result = native_command(["git", "-C", str(old_root), "apply", "-"], input=old_artifact)
        if result.returncode:
            raise AssertionError(result.stderr)
        cls.old_patched = old_source.read_text(encoding="utf-8")
        cls.old_block = check.standalone_setup(cls.old_patched)
        cls.modes = []
        for name, extra in (("normal", []), ("noexceptions", ["-fno-exceptions", "-fno-rtti"])):
            directory = cls.directory / name
            directory.mkdir()
            (directory / "carla_callback_setup_extracted.inc").write_text(cls.block)
            binary = directory / "fixture"
            cls.modes.append((directory, binary, extra))
            result = cls.compile(directory, binary, extra)
            if result.returncode or result.stdout or result.stderr:
                raise AssertionError("supported setup compile failed:\n" + result.stdout + result.stderr)

    @staticmethod
    def compile(directory, binary, extra):
        return native_command([
            GXX, *BUILD_FLAGS, "-fno-elide-constructors", *extra,
            "-I", str(ROOT / "scripts/carla"), "-I", str(directory),
            str(FIXTURE), "-o", str(binary),
        ], compile=True)

    def test_old_exact_setup_rejected_at_missing_type_in_both_modes(self):
        for directory, _, extra in self.modes:
            with self.subTest(mode=directory.name):
                old_directory = directory / "old"
                old_directory.mkdir()
                (old_directory / "carla_callback_setup_extracted.inc").write_text(self.old_block)
                result = self.compile(old_directory, old_directory / "fixture", extra)
                self.assertNotEqual(0, result.returncode)
                self.assertIn("FTCHARToANSI", result.stderr)
                self.assertIn("was not declared", result.stderr)
                self.assertFalse((old_directory / "fixture").exists())

    def test_actual_setup_byte_boundaries_publication_and_lifetime(self):
        for _, binary, _ in self.modes:
            for case in ("empty", "normal", "limit", "overlimit", "repeat"):
                with self.subTest(mode=binary.parent.name, case=case):
                    result = native_command([str(binary), case])
                    self.assertEqual(0, result.returncode, result.stderr)
                    self.assertEqual("CALLBACK_SETUP_CPU_PASS\n", result.stdout)
                    self.assertEqual("", result.stderr)

    def test_fixed_api_and_full_output_changes_only_the_conversion_line(self):
        source, _ = check.read_selected(check.CONVERSION_RELATIVE)
        self.assertEqual((check.CONVERSION_SIZE, check.CONVERSION_SHA256),
                         (len(source), hashlib.sha256(source).hexdigest()))
        check.check_conversion_api(source.decode())
        self.assertEqual(1, self.old_patched.count(OLD_LINE))
        self.assertEqual(self.old_patched.replace(OLD_LINE, NEW_LINE), self.patched)
        self.assertEqual(self.old_block.replace(OLD_LINE, NEW_LINE), self.block)
        self.assertEqual(check.tokens(self.original),
                         check.tokens(check.select(self.patched, False)))
        with self.assertRaisesRegex(check.CheckError, "only fixed"):
            check.read_selected("Engine/Source/Runtime/Core/Public/Other.h")
        with self.assertRaisesRegex(check.CheckError, "declaration differs"):
            check.check_conversion_api(source.decode().replace(
                "FORCEINLINE auto StringCast(const From* Str)", "removed declaration", 1))

    def test_bad_cli_does_not_run_setup(self):
        for _, binary, _ in self.modes:
            for arguments in ([], ["unknown"], ["--help"], ["normal", "extra"]):
                with self.subTest(mode=binary.parent.name, arguments=arguments):
                    result = native_command([str(binary), *arguments])
                    self.assertEqual(2, result.returncode, result.stderr)
                    self.assertEqual("", result.stdout + result.stderr)
