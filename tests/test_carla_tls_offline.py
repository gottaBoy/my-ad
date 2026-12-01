import copy
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts/carla"


def module(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


archive = module("validate_tls_archive")
probe = module("probe_tls_offline")


def capture_fixture():
    return {
        "signal": "SIGSEGV", "driver_pc_offset": "0x34d610", "driver_base": "0x400000",
        "siginfo": "{si_addr = 0x8}",
        "registers": {"pc": "0x74d610", "x0": hex((8 - 0x1000) & archive.MASK64),
                      "x3": "0x1000", "x6": "0x2142d8"},
        "candidate_descriptor": {
            "words": ["0x2142d8", "0x99"],
            "resolver_mapping": {"start": 0x200000, "end": 0x300000, "offset": 0},
        },
        "candidate_dynamic_argument": {"address": "0x99", "words": ["0xb", "0x8", "0x17"]},
        "candidate_tcb": {"address": "0x1000", "words": ["0x5000"]},
        "candidate_dtv_slot": {"address": "0x50b0", "words": ["0x0", "0x0"]},
        "thread": [89, 98, 0],
    }


class TlsArchiveTest(unittest.TestCase):
    def setUp(self):
        self.fault = capture_fixture()
        self.control = {
            "compute_enters": 4, "compute_returns": 3,
            "unreturned": [{"kind": "compute", "thread": 98, "entry": "recorded_entry"}],
        }

    def test_mechanical_validation_does_not_invent_root_cause(self):
        result = archive.validate_capture(self.fault, self.control)
        self.assertEqual("0x8", result["effective_address"])
        self.assertEqual(11, result["tls_module"])
        self.assertEqual(8, result["module_offset"])
        self.assertNotIn("root_cause", result)

    def test_register_descriptor_tcb_and_slot_mutations_are_rejected(self):
        cases = [
            ("registers", "x0", "0x8"),
            ("registers", "pc", "0x74d611"),
            ("candidate_dynamic_argument", "address", "0x98"),
            ("candidate_tcb", "address", "0x1001"),
            ("candidate_dtv_slot", "address", "0x50c0"),
            ("candidate_dtv_slot", "words", ["0x1000", "0x0"]),
            ("candidate_descriptor", "words", ["0x2142d9", "0x99"]),
        ]
        for group, key, value in cases:
            with self.subTest(group=group, key=key):
                changed = copy.deepcopy(self.fault)
                changed[group][key] = value
                with self.assertRaises(ValueError):
                    archive.validate_capture(changed, self.control)

    def test_signal_thread_and_counts_must_correlate(self):
        for signal, address in (("SIGABRT", "{si_addr = 0x8}"),
                                ("SIGSEGV", "{si_addr = 0x9}")):
            changed = copy.deepcopy(self.fault)
            changed.update(signal=signal, siginfo=address)
            with self.assertRaises(ValueError):
                archive.validate_capture(changed, self.control)
        for key, value in (("thread", 99), ("kind", "graphics")):
            changed = copy.deepcopy(self.control)
            changed["unreturned"][0][key] = value
            with self.assertRaises(ValueError):
                archive.validate_capture(self.fault, changed)

    def test_local_archive_is_only_historical_evidence(self):
        root = ROOT / "artifacts/rea-bridge-20261107"
        if not root.is_dir():
            self.skipTest(
                "archived evidence is unavailable; HISTORICAL_EVIDENCE_VALIDATED was not run"
            )
        result = archive.analyze(root)
        self.assertEqual("HISTORICAL_EVIDENCE_VALIDATED", result["status"])
        self.assertEqual("RECORDED_XID_109", result["host_impact"])
        self.assertFalse(result["causal_fix_proven"])
        self.assertFalse(result["carla_runtime_accepted"])
        self.assertFalse(result["current_host_driver_identity_checked"])
        self.assertTrue(all(len(item["sha256"]) == 64 for item in result["evidence"]))

    def test_missing_evidence_fails_instead_of_claiming_success(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                archive.analyze(directory)


class TlsProbeContractTest(unittest.TestCase):
    def test_preload_is_scoped_to_the_self_built_module(self):
        from unittest.mock import patch
        with patch.dict(os.environ, {"LD_PRELOAD": "untrusted.so", "LD_AUDIT": "audit.so",
                                     "CXXFLAGS": "-funexpected"}):
            clean = probe.clean_environment()
            selected = probe.clean_environment(Path("/fixture/libtls_fixture.so"))
        self.assertNotIn("LD_PRELOAD", clean)
        self.assertNotIn("LD_AUDIT", clean)
        self.assertNotIn("CXXFLAGS", clean)
        self.assertEqual("/fixture/libtls_fixture.so", selected["LD_PRELOAD"])

    def test_incomplete_or_promoted_native_result_is_rejected(self):
        expected = {
            "status": "FIXTURE_PASS", "mode": "late", "threads": 4,
            "iterations": 1000, "unique_tls_addresses": 4,
            "gpu_libraries_mapped": False, "carla_runtime_accepted": False,
        }
        probe.validate_result(expected, "late", 4, 1000)
        for key, value in (("status", "PASS"), ("carla_runtime_accepted", True),
                           ("unique_tls_addresses", 1), ("mode", "early")):
            with self.subTest(key=key):
                changed = {**expected, key: value}
                with self.assertRaises(ValueError):
                    probe.validate_result(changed, "late", 4, 1000)

    def test_limits_are_checked_before_any_build(self):
        for kwargs in ({"repetitions": 6}, {"threads": 5}, {"iterations": 10001}):
            with self.assertRaisesRegex(ValueError, "limits"):
                probe.run_probe(**kwargs)


@unittest.skipUnless(platform.system() == "Linux" and platform.machine() == "aarch64"
                     and all(shutil.which(name) for name in ("cmake", "g++", "readelf")),
                     "native TLSDESC fixture needs existing AArch64 Linux GCC tools")
class TlsNativeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-tls-test-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.build = Path(cls.temp.name) / "build"
        environment = probe.clean_environment()
        for command in (
            ["cmake", "-S", str(SCRIPTS / "tls_probe"), "-B", str(cls.build),
             "-DCMAKE_CXX_COMPILER=g++", "-DCMAKE_BUILD_TYPE=Release"],
            ["cmake", "--build", str(cls.build), "--parallel", "2"],
        ):
            result = subprocess.run(command, env=environment, capture_output=True,
                                    text=True, timeout=90)
            if result.returncode:
                raise AssertionError(result.stdout + result.stderr)
        cls.executable = cls.build / "tls_probe"
        cls.library = cls.build / "libtls_fixture.so"

    def invoke(self, mode, threads="4", preloaded=False, library=None):
        return subprocess.run(
            [str(self.executable), mode, str(library or self.library), threads, "1000"],
            env=probe.clean_environment(self.library if preloaded else None),
            capture_output=True, text=True, timeout=15,
        )

    def test_three_real_load_orders_preserve_per_thread_tls(self):
        for mode in ("early", "late", "preload"):
            with self.subTest(mode=mode):
                result = self.invoke(mode, preloaded=mode == "preload")
                self.assertEqual(0, result.returncode, result.stderr)
                probe.validate_result(json.loads(result.stdout), mode, 4, 1000)

    def test_preload_without_preload_is_not_silently_loaded(self):
        result = self.invoke("preload")
        self.assertEqual(2, result.returncode)
        self.assertNotIn("FIXTURE_PASS", result.stdout)

    def test_invalid_mode_threads_and_missing_module_fail(self):
        for mode, threads, library in (
            ("unknown", "4", None), ("early", "5", None),
            ("late", "4", self.build / "missing/libtls_fixture.so"),
        ):
            with self.subTest(mode=mode, threads=threads):
                result = self.invoke(mode, threads, library=library)
                self.assertEqual(2, result.returncode)

    def test_tlsdesc_relocation_and_no_gpu_dependency(self):
        relocations = subprocess.check_output(
            ["readelf", "-rW", str(self.library)], text=True, timeout=10)
        self.assertIn("R_AARCH64_TLSDESC", relocations)
        for binary in (self.executable, self.library):
            dynamic = subprocess.check_output(
                ["readelf", "-dW", str(binary)], text=True, timeout=10)
            for name in ("libnvidia", "libvulkan", "libcuda"):
                self.assertNotIn(name, dynamic)


if __name__ == "__main__":
    unittest.main()
