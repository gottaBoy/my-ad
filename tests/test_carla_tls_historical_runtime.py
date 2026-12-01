import ast
from contextlib import redirect_stdout
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/carla/check_tls_historical_runtime.py"
spec = importlib.util.spec_from_file_location("historical_runtime", SCRIPT)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def elf_bytes(payload=b"fixture"):
    return (b"\x7fELF\x02\x01\x01" + bytes(9)
            + struct.pack("<HHIQQQIHHHHHH", 3, 183, 1, 0, 0, 0, 0, 64, 0, 0, 0, 0, 0)
            + payload)


class HistoricalRuntimeGateTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="tls-static-test-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.archive = self.root / "archive"
        self.runtime = self.root / "runtime"
        (self.archive / "fault-run").mkdir(parents=True)
        self.runtime.mkdir()
        self.identities = copy.deepcopy(gate.LIBRARIES)
        for name, expected in self.identities.items():
            data = elf_bytes(name.encode("ascii"))
            expected.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
            (self.archive / name).write_bytes(data)
            candidate = self.runtime / expected["path"].lstrip("/")
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_bytes(data)
        self.capture = {
            "x6_mapping": {"path": self.identities["ld-linux-aarch64.so.1"]["path"]},
            "loaded_files": list(copy.deepcopy(self.identities).values()),
        }
        self.write_capture()
        self.addCleanup(patch.stopall)
        patch.object(gate, "LIBRARIES", self.identities).start()
        patch.dict(os.environ, {}, clear=True).start()

    def write_capture(self):
        (self.archive / "fault-run/fault-tls.json").write_text(json.dumps(self.capture))

    def check(self, runtime=True):
        return gate.analyze(self.archive, self.runtime if runtime else None)

    def assert_closed(self, result, status="BLOCKED"):
        self.assertEqual(status, result["status"])
        self.assertEqual("CLOSED", result["runtime_execution_gate"])
        for key in ("historical_container_runtime_tested", "historical_image_identity_verified",
                    "gpu_execution_performed", "container_started", "carla_runtime_accepted"):
            self.assertFalse(result[key], key)

    def test_matching_files_are_not_a_runtime_pass_or_image_binding(self):
        result = self.check()
        self.assert_closed(result, "STATIC_IDENTITIES_MATCH")
        self.assertEqual("VERIFIED", result["archive_identity_status"])
        self.assertEqual("VERIFIED", result["runtime_rootfs_identity_status"])
        self.assertEqual(result["archive_libraries"], result["runtime_libraries"])
        self.assertIn("do not bind", result["limitation"])

    def test_unsupplied_rootfs_blocks_after_validating_archive(self):
        result = self.check(runtime=False)
        self.assert_closed(result)
        self.assertEqual("VERIFIED", result["archive_identity_status"])
        self.assertEqual("UNAVAILABLE", result["runtime_rootfs_identity_status"])
        self.assertIn("no container discovery", result["error"])

    def test_missing_rootfs_does_not_fall_back_to_host_libraries(self):
        result = gate.analyze(self.archive, self.root / "missing")
        self.assert_closed(result)
        self.assertEqual("runtime_rootfs", result["stage"])
        self.assertNotIn("runtime_libraries", result)

    def test_root_owned_rootfs_is_rejected_before_library_reads(self):
        result = gate.analyze(self.archive, Path("/"))
        self.assert_closed(result)
        self.assertIn("root-owned", result["error"])
        self.assertNotIn("runtime_libraries", result)

    def test_root_owned_or_other_user_components_are_rejected(self):
        for owner in (0, os.geteuid() + 1):
            with self.subTest(owner=owner), self.assertRaisesRegex(ValueError, "root-owned"):
                gate.ReadOnlyTree.check_owner(SimpleNamespace(st_uid=owner))

    def test_root_checker_is_rejected(self):
        with patch.object(gate.os, "geteuid", return_value=0):
            result = self.check()
        self.assert_closed(result)
        self.assertEqual("checker_process", result["stage"])
        self.assertIn("sudo", result["error"])

    def test_missing_archive_is_not_skipped(self):
        result = gate.analyze(self.root / "absent", self.runtime)
        self.assert_closed(result)
        self.assertEqual("NOT_CHECKED", result["archive_identity_status"])

    def test_capture_path_hash_size_and_duplicate_mutations_are_rejected(self):
        original = copy.deepcopy(self.capture)
        for key, value in (("path", "/host/libc.so.6"), ("bytes", 1), ("sha256", "0" * 64)):
            with self.subTest(key=key):
                self.capture = copy.deepcopy(original)
                self.capture["loaded_files"][1][key] = value
                self.write_capture()
                self.assert_closed(self.check())
        self.capture = copy.deepcopy(original)
        self.capture["loaded_files"].append(self.capture["loaded_files"][0])
        self.write_capture()
        self.assertIn("duplicate", self.check()["error"])

    def test_changed_loader_mapping_is_rejected(self):
        self.capture["x6_mapping"]["path"] = "/unexpected/ld-linux-aarch64.so.1"
        self.write_capture()
        self.assertIn("mapping path", self.check()["error"])

    def test_archive_and_runtime_hash_mismatches_are_rejected(self):
        for root in (self.archive, self.runtime / "usr/lib/aarch64-linux-gnu"):
            with self.subTest(root=root):
                path = root / "libc.so.6"
                original = path.read_bytes()
                path.write_bytes(original[:-1] + b"!")
                result = self.check()
                self.assert_closed(result)
                self.assertIn("size/hash mismatch", result["error"])
                path.write_bytes(original)

    def test_wrong_architecture_blocks_even_with_matching_test_hash(self):
        name = "libc.so.6"
        data = bytearray((self.archive / name).read_bytes())
        struct.pack_into("<H", data, 18, 62)  # EM_X86_64.
        self.identities[name].update(sha256=hashlib.sha256(data).hexdigest())
        self.capture["loaded_files"][1] = copy.deepcopy(self.identities[name])
        self.write_capture()
        (self.archive / name).write_bytes(data)
        self.assertIn("AArch64", self.check()["error"])

    def test_elf_class_byte_order_type_and_header_are_checked(self):
        for offset, value in ((4, 1), (5, 2), (6, 0), (16, 2), (18, 62), (52, 63)):
            with self.subTest(offset=offset):
                data = bytearray(elf_bytes())
                data[offset] = value
                with self.assertRaises(ValueError):
                    gate.elf_identity(data)
        with self.assertRaises(ValueError):
            gate.elf_identity(b"\x7fELF")

    def test_root_and_intermediate_symlinks_are_rejected(self):
        linked = self.root / "linked-runtime"
        linked.symlink_to(self.runtime, target_is_directory=True)
        self.assert_closed(gate.analyze(self.archive, linked))
        library_directory = self.runtime / "usr/lib"
        moved = self.runtime / "usr/real-lib"
        library_directory.rename(moved)
        library_directory.symlink_to(moved, target_is_directory=True)
        self.assert_closed(self.check())

    def test_archive_and_runtime_leaf_symlinks_are_rejected(self):
        for directory in (self.archive, self.runtime / "usr/lib/aarch64-linux-gnu"):
            with self.subTest(directory=directory):
                path = directory / "libc.so.6"
                original = path.read_bytes()
                target = directory / "real-libc"
                target.write_bytes(original)
                path.unlink()
                path.symlink_to(target)
                self.assert_closed(self.check())
                path.unlink()
                path.write_bytes(original)

    def test_relative_and_traversing_roots_are_rejected(self):
        for path in (Path("relative"), self.runtime / ".." / "runtime"):
            with self.subTest(path=path):
                self.assert_closed(gate.analyze(self.archive, path))

    def test_fifo_and_unbounded_files_fail_without_blocking(self):
        path = self.archive / "libc.so.6"
        path.unlink()
        os.mkfifo(path)
        self.assertIn("regular file", self.check()["error"])
        path.unlink()
        path.write_bytes(b"x" * (gate.MAX_JSON + 1))
        with gate.ReadOnlyTree(self.archive) as tree:
            with self.assertRaisesRegex(ValueError, "unbounded"):
                tree.read("libc.so.6", gate.MAX_JSON)
            with self.assertRaisesRegex(ValueError, "unsafe"):
                tree.read("../outside", gate.MAX_JSON)

    def test_device_node_is_only_inspected_with_o_path_never_opened_for_io(self):
        real_open = os.open
        with patch.object(gate.os, "open", wraps=real_open) as opened:
            with gate.ReadOnlyTree(Path("/dev")) as tree:
                with self.assertRaisesRegex(ValueError, "regular file"):
                    tree.read("null", gate.MAX_LIBRARY)
        leaf_calls = [call for call in opened.call_args_list if call.args[0] == "null"]
        self.assertEqual(1, len(leaf_calls))
        self.assertTrue(leaf_calls[0].args[1] & os.O_PATH)
        self.assertFalse(any(str(call.args[0]).startswith("/proc/self/fd/")
                             for call in opened.call_args_list))

    def test_file_changes_during_read_are_rejected(self):
        real_read = os.read
        changed = False
        path = self.archive / "fault-run/fault-tls.json"

        def change_after_read(fd, count):
            nonlocal changed
            data = real_read(fd, count)
            if not changed:
                changed = True
                path.write_bytes(path.read_bytes() + b" ")
            return data

        with patch.object(gate.os, "read", side_effect=change_after_read):
            result = self.check()
        self.assert_closed(result)
        self.assertIn("changed during read", result["error"])

    def test_malformed_capture_returns_structured_failure(self):
        for value in (b"not-json", b"null", b"[]", b"{}"):
            with self.subTest(value=value):
                (self.archive / "fault-run/fault-tls.json").write_bytes(value)
                self.assert_closed(self.check())

    def test_loader_environment_is_rejected_not_inherited(self):
        for key in ("LD_PRELOAD", "LD_AUDIT", "LD_LIBRARY_PATH", "LD_DEBUG"):
            with self.subTest(key=key), patch.dict(os.environ, {key: "unexpected"}):
                result = self.check()
                self.assert_closed(result)
                self.assertIn("LD_*", result["error"])

    def test_mapped_gpu_library_or_missing_maps_blocks(self):
        for name in (b"/usr/lib/libnvidia-glvkspirv.so", b"/usr/lib/libvulkan.so",
                     b"/usr/lib/libcuda.so", b"/usr/lib/libcudart.so"):
            with self.subTest(name=name), patch("builtins.open") as opened:
                opened.return_value.__enter__.return_value.read.return_value = name
                result = self.check()
                self.assert_closed(result)
                self.assertIn("already mapped", result["error"])
        with patch("builtins.open", side_effect=PermissionError("maps unavailable")):
            self.assert_closed(self.check())

    def test_cli_exit_codes_and_failure_json_are_distinct_from_runtime_acceptance(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = gate.main(["--evidence-dir", str(self.archive)])
        self.assertEqual(2, code)
        self.assert_closed(json.loads(output.getvalue()))
        output = io.StringIO()
        with redirect_stdout(output):
            code = gate.main(["--evidence-dir", str(self.archive),
                              "--runtime-rootfs", str(self.runtime)])
        self.assertEqual(0, code)
        self.assert_closed(json.loads(output.getvalue()), "STATIC_IDENTITIES_MATCH")


class StaticImplementationContractTest(unittest.TestCase):
    def test_pinned_identity_matches_documented_historical_values(self):
        self.assertEqual(187776, gate.LIBRARIES["ld-linux-aarch64.so.1"]["bytes"])
        self.assertEqual(1661968, gate.LIBRARIES["libc.so.6"]["bytes"])
        self.assertEqual("1f4fe51e11324b5bcc01ef1fd3859b5dd344ec16a8674d74ce618ef65016fbaf",
                         gate.LIBRARIES["ld-linux-aarch64.so.1"]["sha256"])
        self.assertEqual("79fd4ecae5fb5fab4e17ec4f145d2b79026559dce52f01a478b0a04fef3dff06",
                         gate.LIBRARIES["libc.so.6"]["sha256"])

    def test_checker_has_no_process_loader_or_mutation_api(self):
        tree = ast.parse(SCRIPT.read_text())
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.add(node.module)
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute):
                    self.assertNotIn(node.func.attr, {
                        "system", "popen", "fork", "forkpty", "execv", "execve",
                        "spawnv", "spawnve", "write", "write_bytes", "write_text",
                        "mkdir", "unlink", "rename", "chmod", "chown", "CDLL",
                    })
                elif isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, {"exec", "eval", "__import__"})
        self.assertEqual({"argparse", "contextlib", "hashlib", "json", "os",
                          "pathlib", "stat", "struct"}, imports)
        self.assertNotIn("O_WRONLY", SCRIPT.read_text())
        self.assertNotIn("O_RDWR", SCRIPT.read_text())


if __name__ == "__main__":
    unittest.main()
