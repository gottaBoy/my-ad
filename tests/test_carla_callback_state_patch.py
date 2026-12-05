"""Mutation checks at the actual selected-source hook, not a fake wait graph."""

import subprocess
import sys
import unittest

from scripts.carla import check_callback_state_patch as check


@unittest.skipUnless((check.ORIGINAL / check.RELATIVE).is_file(),
                     "patch checks require the reviewed local ORIGINAL source")
class CallbackStatePatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with check.reviewed_copy() as (original, patched):
            cls.original, cls.patched = original, patched

    def rejects(self, old, new, message):
        self.assertEqual(1, self.patched.count(old))
        with self.assertRaisesRegex(check.CheckError, message):
            check.check_hooks(self.original, self.patched.replace(old, new))

    def test_readonly_original_and_selected_copy_applicability(self):
        result = check.verify()
        self.assertEqual("CALLBACK_STATE_PATCH_CHECK_PASS", result["status"])
        self.assertEqual(169810, result["source_bytes"])
        self.assertFalse(result["patch_applied_to_original"])
        self.assertEqual("UNBUILT", result["full_ue_build"])

    def test_default_disabled_source_tokens_are_equal(self):
        self.assertEqual(check.tokens(self.original),
                         check.tokens(check.select(self.patched, False)))

    def test_remove_compile_stop_rejected(self):
        self.rejects(
            "#error CARLA callback state cannot be enabled: callback sinks, build/include and owner prerequisites are unproven",
            "// no stop", "compile stop")

    def test_compile_stop_hidden_in_inactive_guard_rejected(self):
        stop = "#error CARLA callback state cannot be enabled: callback sinks, build/include and owner prerequisites are unproven"
        self.rejects(stop, "#if 0\n" + stop + "\n#endif", "directly in the enabled guard")

    def test_remove_canonical_include_rejected(self):
        self.rejects('#include "carla_vulkan_debug_callback_state.h"', "",
                     "canonical header")

    def test_remove_claim_rejected(self):
        self.rejects(
            "CarlaDebugCallbackState.should_print((int32)MsgBucket, CRC, bUniqueMessages)",
            "true", "bounded claim")

    def test_move_claim_after_output_rejected(self):
        old = """\tconst bool bPrintMessage = CarlaDebugCallbackState.should_print((int32)MsgBucket, CRC, bUniqueMessages);
\tif (bPrintMessage)
\t{
\t\tVULKAN_REPORT_LOG(TEXT("*** [%s:%s(%s)] %s"), Severity, Type, ANSI_TO_TCHAR(CallbackData->pMessageIdName), ANSI_TO_TCHAR(CallbackData->pMessage));
\t}"""
        new = """\tVULKAN_REPORT_LOG(TEXT("*** [%s:%s(%s)] %s"), Severity, Type, ANSI_TO_TCHAR(CallbackData->pMessageIdName), ANSI_TO_TCHAR(CallbackData->pMessage));
\tconst bool bPrintMessage = CarlaDebugCallbackState.should_print((int32)MsgBucket, CRC, bUniqueMessages);"""
        self.rejects(old, new, "bounded claim")

    def test_lock_across_sink_rejected(self):
        self.rejects(
            "\tconst bool bUniqueMessages = GCVarUniqueValidationMessages->GetInt() != 0;",
            "\tLock();\n\tconst bool bUniqueMessages = GCVarUniqueValidationMessages->GetInt() != 0;",
            "bounded claim")

    def test_lazy_parse_reintroduced_in_callback_rejected(self):
        self.rejects(
            "const char* CarlaStackTracePattern = CarlaDebugCallbackState.pattern();",
            'FParse::Value(FCommandLine::Get(), TEXT("x"), Pattern);\n'
            "const char* CarlaStackTracePattern = CarlaDebugCallbackState.pattern();",
            "lazy state")

    def test_publication_after_registration_rejected(self):
        start = self.patched.index("#if " + check.MACRO, self.patched.index(check.SETUP))
        end = self.patched.index("\t\t\tVkDebugUtilsMessengerCreateInfoEXT CreateInfo;", start)
        preparation = self.patched[start:end]
        mutant = self.patched[:start] + self.patched[end:]
        mutant = mutant.replace("CreateInfo.pfnUserCallback = DebugUtilsCallback;",
                                "CreateInfo.pfnUserCallback = DebugUtilsCallback;\n" + preparation)
        with self.assertRaisesRegex(check.CheckError, "moved after registration"):
            check.check_hooks(self.original, mutant)

    def test_bad_setup_length_rejected(self):
        self.rejects("CarlaPatternAnsi.Get(), CarlaPatternAnsi.Length()",
                     "CarlaPatternAnsi.Get(), 0", "byte length")

    def test_unsupported_alias_or_borrowed_temporary_conversion_rejected(self):
        declaration = "auto CarlaPatternAnsi = StringCast<ANSICHAR>(*CarlaStackTracePattern);"
        for replacement in (
            "FTCHARToANSI CarlaPatternAnsi(*CarlaStackTracePattern);",
            "auto CarlaPatternAnsi = StringCast<ANSICHAR>(*CarlaStackTracePattern).Get();",
        ):
            with self.subTest(replacement=replacement):
                self.rejects(declaration, replacement, "byte length/conversion")

    def test_unknown_bucket_clamp_rejected(self):
        self.rejects(
            "CarlaDebugCallbackState.should_print((int32)MsgBucket, CRC, bUniqueMessages)",
            "CarlaDebugCallbackState.should_print(0, CRC, bUniqueMessages)", "bounded claim")

    def test_no_arbitrary_source_root_or_command_cli(self):
        for arguments in (["--ue-root", "/tmp"], ["--command", "true"], ["extra"]):
            with self.subTest(arguments=arguments):
                result = subprocess.run(
                    [sys.executable, "-I", "-B", "-S", str(check.ROOT /
                        "scripts/carla/check_callback_state_patch.py"), *arguments],
                    env=check.ENV, capture_output=True, text=True, timeout=10)
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertNotIn("PASS", result.stderr)


if __name__ == "__main__":
    unittest.main()
