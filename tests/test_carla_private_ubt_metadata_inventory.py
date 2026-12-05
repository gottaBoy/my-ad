"""Synthetic stopped-image protocols only; no Docker, socket or .NET execution."""

from contextlib import contextmanager
import copy
import errno
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


entry = load("metadata_inventory", ROOT / "scripts/carla/inventory_private_ubt_metadata.py")
runner, task, private = entry.runner, entry.task, entry.private
fixtures = load("metadata_inventory_fixtures", ROOT / "tests/test_carla_final_link.py")
build = fixtures.build


class MetadataInventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="metadata-inventory-synthetic-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "artifacts/carla-private-ubt-metadata"
        self.root.parent.mkdir(mode=0o700)
        self.identifier = "b" * 64
        self.calls, self.copies, self.heads = [], [], []
        self.mode = "valid"
        self.clock = 0.0

    def inspection(self, docker):
        fake = build.FakeDocker(SimpleNamespace(run=self.base), docker.artifacts.path)
        fake.name, fake.profile = docker.name, task.COMPILE_LINK_PROFILE
        value = fake.inspect(self.identifier)
        value["Config"].update(WorkingDir="/", Cmd=["-i", "/usr/bin/true"])
        value["Args"] = ["-i", "/usr/bin/true"]
        value["HostConfig"].update(Mounts=[], Tmpfs={})
        value["Mounts"] = []
        if self.mode == "started" or self.mode == "cleanup-started" and len(self.calls) >= 6:
            value["State"].update(StartedAt="2026-12-05T00:00:00Z", Status="exited")
        if self.mode == "running":
            value["State"].update(Running=True, Pid=123, Status="running")
        if self.mode == "wrong-image":
            value["Image"] = "sha256:" + "a" * 64
        return value

    def control(self, docker, args, timeout=30, sinks=None, check=True, watcher=None, state=None):
        self.calls.append(args)
        watcher.sample(force=True)
        state["raw_returncode"] = 7 if self.mode == "raw-exit" and len(self.calls) == 1 else 0
        if args[:2] == ["image", "inspect"]:
            data = json.dumps([build.FakeDocker(None, None).image_inspect()]).encode()
        elif args[:2] in (["container", "create"], ["container", "rm"]):
            data = (self.identifier + "\n").encode()
        elif args[:2] == ["container", "inspect"]:
            data = json.dumps([self.inspection(docker)]).encode()
        else:
            self.fail("unexpected real transport operation")
        sinks[0].write(data)
        sinks[0].flush()
        sinks[1].write(b"synthetic diagnostic\n")
        sinks[1].flush()
        state.update(stdout_bytes=len(data), stderr_bytes=len(b"synthetic diagnostic\n"), capture_complete=True)
        if self.mode == "remove-exit" and args[:2] == ["container", "rm"]:
            state["raw_returncode"] = 9
        return subprocess.CompletedProcess(args, state["raw_returncode"], b"", b"")

    def raw_copy(self, docker, identifier, source, consume, *, deadline, watcher, stderr, state,
                 budget, raw_stdout=None):
        self.copies.append(source)
        self.assertEqual(identifier, self.identifier)
        self.assertIsNotNone(raw_stdout)
        content = b'<Project><Target Name="Unsafe"/></Project>' if self.mode == "xml" else b"<Project/>"
        data = build.builtin_tar([(Path(source).name, build.tarfile.REGTYPE, content, "")])
        state.update(command=["container", "cp", identifier + ":" + str(source), "-"],
                     stream_bytes=len(data), stderr_bytes=0, raw_returncode=0,
                     raw_stdout_observed_bytes=len(data), raw_stdout_retained_bytes=len(data),
                     raw_stdout_complete=True)
        raw_stdout.write(data)
        raw_stdout.flush()
        budget["transport_bytes"] = budget.get("transport_bytes", 0) + len(data)
        if self.mode == "deadline":
            self.clock = deadline + 0.01
        if self.mode == "copy-exit":
            stderr.write(b"synthetic missing package\n")
            state["raw_returncode"] = 1
            raise ValueError("synthetic Docker cp exited 1")
        return consume(io.BytesIO(data))

    def socket(self, *args):
        fixture = self
        class Socket:
            def __enter__(inner):
                return inner
            def __exit__(inner, *unused):
                pass
            def settimeout(inner, value):
                fixture.assertGreater(value, 0)
            def connect(inner, path):
                fixture.assertEqual(path, "/var/run/docker.sock")
            def sendall(inner, request):
                fixture.heads.append(request)
                path = request.split(b"?path=")[1].split(b" ")[0].decode()
                stat = {"name": Path(path).name, "size": 0, "mode": (1 << 31) | 0o700,
                        "mtime": "2026-12-05T00:00:00Z", "linkTarget": ""}
                server = b"Docker/unknown" if fixture.mode == "unknown-daemon" else b"Docker/27.5.1 (linux)"
                if fixture.mode == "symlink":
                    stat.update(mode=(1 << 27) | 0o777, linkTarget="/elsewhere")
                inner.data = (b"HTTP/1.1 200 OK\r\nServer: " + server + b"\r\nApi-Version: 1.47\r\n"
                              b"X-Docker-Container-Path-Stat: "
                              + private.base64.b64encode(json.dumps(stat).encode()) + b"\r\n\r\n")
            def recv(inner, size):
                result, inner.data = inner.data[:size], inner.data[size:]
                return result
        return Socket()

    @contextmanager
    def protocol(self):
        fixture = self
        def control(docker, *args, **kwargs):
            return fixture.control(docker, *args, **kwargs)
        def copy_file(docker, *args, **kwargs):
            return fixture.raw_copy(docker, *args, **kwargs)
        with mock.patch.object(entry, "OUTPUT_ROOT", self.root), \
                mock.patch.object(runner.shutil, "which", return_value="synthetic-docker"), \
                mock.patch.object(runner, "available_bytes", return_value=1024 * task.GIB), \
                mock.patch.object(runner.DockerCLI, "call", control), \
                mock.patch.object(runner.DockerCLI, "_copy_image_file", copy_file), \
                mock.patch.object(runner.socket, "socket", side_effect=self.socket):
            yield

    def verify_result(self, result):
        attempt = Path(result["attempt_dir"])
        evidence = entry.EvidenceIO(result["local_evidence_io"]["deadline"])
        controls = entry.validate_control_records(
            SimpleNamespace(path=attempt), result["commands"], self.identifier, result["name"],
            build.FakeDocker(None, None).image_inspect(), evidence=evidence)
        return entry.validate_copy_records(
            attempt, result["extraction"]["copies"], self.identifier, evidence=evidence,
            control_budget=controls, capture_budget=result["shared_budget"])

    def test_default_plan_has_no_transport_snapshot_or_filesystem_side_effect(self):
        with mock.patch.object(entry, "OUTPUT_ROOT", self.root), \
                mock.patch.object(runner.subprocess, "Popen", side_effect=AssertionError("no child")), \
                mock.patch.object(runner.socket, "socket", side_effect=AssertionError("no socket")):
            value = entry.plan()
        self.assertEqual(value["status"], "PLAN_ONLY")
        self.assertFalse(value["build_authorized"])
        self.assertFalse(value["snapshot_required"])
        self.assertFalse(self.root.exists())
        self.assertEqual(len(value["source_paths"]), 14)
        self.assertEqual(len(value["parent_paths"]), 41)
        self.assertNotIn("--mount", value["create_argv"])
        self.assertNotIn("--tmpfs", value["create_argv"])
        self.assertEqual(value["create_argv"][-3:], [runner.IMAGE_ID, "-i", "/usr/bin/true"])

    def test_no_argument_entrypoint_prints_plan_without_capture(self):
        output = io.StringIO()
        with mock.patch.object(entry.sys, "stdout", output), \
                mock.patch.object(entry, "execute", side_effect=AssertionError("capture must be explicit")):
            self.assertEqual(entry.main([]), 0)
        value = json.loads(output.getvalue())
        self.assertEqual(value["status"], "PLAN_ONLY")
        self.assertFalse(value["build_authorized"])

    def test_capture_reuses_real_collectors_and_seals_original_streams_without_start(self):
        with self.protocol():
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_CAPTURED_UNEVALUATED", result["errors"])
        self.assertEqual(len(self.calls), 7)
        self.assertEqual(len(self.heads), 82)
        self.assertEqual(len(self.copies), 14)
        self.assertFalse(result["container_started"])
        self.assertTrue(result["cleaned"])
        self.assertEqual(result["shared_budget"]["parent_head_requests"], 82)
        self.assertEqual(result["shared_budget"]["package_metadata_members"], 14)
        self.assertEqual(result["verified_original_input_budget"], result["shared_budget"])
        self.assertLessEqual(result["local_evidence_io"]["completed_read_bytes"],
                             result["local_evidence_io"]["reserved_read_bytes"])
        self.assertEqual(result["metadata"]["portable"]["container_id"], self.identifier)
        attempt = Path(result["attempt_dir"])
        self.assertEqual(json.loads((attempt / "inventory-result.json").read_bytes()), result)
        for index, row in enumerate(result["extraction"]["copies"]):
            self.assertEqual(row["raw_returncode"], 0)
            self.assertEqual((attempt / f"package-metadata-{index}.tar").stat().st_size, row["stream_bytes"])
        self.assertEqual(result["cleanup"]["stopped_inspect"]["State"]["StartedAt"], runner.ZERO_TIME)
        self.assertFalse(any(args[:2] in (["container", "start"], ["container", "stop"], ["container", "kill"])
                             for args in self.calls))

    def test_unknown_daemon_and_symlink_preserve_raw_head_and_remain_incomplete(self):
        for mode in ("unknown-daemon", "symlink"):
            with self.subTest(mode=mode), self.protocol():
                self.mode = mode
                result = entry.execute()
            self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
            self.assertTrue(result["cleaned"])
            row = result["extraction"]["parents"]["before"][0]
            raw = private.base64.b64decode(row["response"])
            self.assertIn(b"Docker/unknown" if mode == "unknown-daemon" else b"X-Docker-Container-Path-Stat", raw)
            self.assertIn("error", row)
            self.assertTrue(any("Server: Docker/" in header
                                for headers in result["observed_daemon_headers_untrusted"] for header in headers))
            self.assertFalse(self.copies)
            self.calls, self.heads = [], []

    def test_missing_copy_retains_raw_exit_stderr_tar_and_partial_outputs(self):
        with self.protocol():
            self.mode = "copy-exit"
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(result["cleaned"])
        row = result["extraction"]["copies"][0]
        self.assertEqual(row["raw_returncode"], 1)
        attempt = Path(result["attempt_dir"])
        self.assertEqual((attempt / row["raw_stderr"]["path"]).read_bytes(), b"synthetic missing package\n")
        self.assertGreater((attempt / row["raw_stdout"]["path"]).stat().st_size, 0)
        self.assertFalse((attempt / "input" / private.PACKAGE_METADATA_MANIFEST).exists())

    def test_previously_started_running_and_identity_drift_never_remove(self):
        for mode in ("started", "running", "wrong-image", "cleanup-started"):
            with self.subTest(mode=mode), self.protocol():
                self.mode = mode
                result = entry.execute()
            self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
            self.assertFalse(result["cleaned"])
            self.assertFalse(any(args[:2] == ["container", "rm"] for args in self.calls))
            self.calls, self.heads, self.copies = [], [], []

    def test_executable_xml_is_retained_as_unevaluated_availability_never_build_authority(self):
        with self.protocol():
            self.mode = "xml"
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_CAPTURED_UNEVALUATED", result["errors"])
        self.assertFalse(result["build_authorized"])
        self.assertTrue(all(row["status"] == "INCOMPLETE" and "executable" in row["error"]
                            for row in result["documents"]))

    def test_nonzero_control_exit_retains_actual_exit_and_original_logs(self):
        with self.protocol():
            self.mode = "raw-exit"
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertEqual(result["commands"][0]["raw_returncode"], 7)
        self.assertFalse(self.copies)

    def test_single_deadline_cannot_be_renewed_for_copy_or_cleanup(self):
        with self.protocol(), mock.patch.object(entry.time, "monotonic", side_effect=lambda: self.clock):
            self.mode = "deadline"
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertFalse(result["cleaned"])
        self.assertIn("shared capture deadline", result["cleanup"]["error"])
        self.assertFalse(any(args[:2] == ["container", "rm"] for args in self.calls))
        row = result["extraction"]["copies"][0]
        self.assertEqual(row["raw_stdout"]["verification"], "INCOMPLETE")
        self.assertTrue((Path(result["attempt_dir"]) / row["raw_stdout"]["path"]).exists())

    def test_removal_failure_retains_raw_exit_and_does_not_claim_cleaned(self):
        with self.protocol():
            self.mode = "remove-exit"
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertFalse(result["cleaned"])
        self.assertTrue(result["cleanup"]["stopped"])
        self.assertEqual(result["commands"][-1]["raw_returncode"], 9)

    def test_symlink_artifact_root_is_rejected_before_any_transport(self):
        other = self.base / "other"
        other.mkdir()
        self.root.symlink_to(other, target_is_directory=True)
        with self.protocol(), self.assertRaises(OSError):
            entry.execute()
        self.assertFalse(self.calls)

    def test_mode_is_exact_link_only_and_old_configuration_preserved(self):
        attempt, preparation = self.base / "attempt", self.base / "snapshot"
        for mode, path, profile in (
            (1, None, task.COMPILE_LINK_PROFILE), (None, None, task.COMPILE_LINK_PROFILE),
            (True, preparation, task.COMPILE_LINK_PROFILE), (True, None, task.CONTROL),
            (True, None, task.COMPILE_ONLY_PROFILE), (False, None, task.CONTROL),
        ):
            with self.subTest(mode=mode, profile=profile), self.assertRaises(ValueError):
                runner.create_arguments(path, attempt, "fixed", profile, metadata_only=mode)
        for profile in (task.CONTROL, task.COMPILE_ONLY_PROFILE, task.COMPILE_LINK_PROFILE):
            default = runner.create_arguments(preparation, attempt, "fixed", profile)
            self.assertEqual(default, runner.create_arguments(
                preparation, attempt, "fixed", profile, metadata_only=False))
            self.assertEqual(default.count("--mount"), 6)
            self.assertEqual(default.count("--tmpfs"), 2)
            self.assertIn("/output", default)

    def test_fixed_container_config_rejects_extra_mount_command_workdir_and_mode(self):
        docker = SimpleNamespace(name="fixed", artifacts=SimpleNamespace(path=self.base))
        original = self.inspection(docker)
        for mutate in (
            lambda value: value["Mounts"].append({"Type": "volume", "Destination": "/root"}),
            lambda value: value["HostConfig"].update(Tmpfs={"/tmp": "rw"}),
            lambda value: value["HostConfig"].update(Mounts=[{"Type": "bind"}]),
            lambda value: value["Config"].update(WorkingDir="/output"),
            lambda value: value["Config"].update(Cmd=["anything"]),
            lambda value: value.update(Args=["anything"]),
        ):
            value = copy.deepcopy(original)
            mutate(value)
            with self.assertRaises(ValueError):
                runner.validate_container(value, self.identifier, "fixed", None, self.base,
                                          task.COMPILE_LINK_PROFILE, metadata_only=True)
        original["HostConfig"].update(Tmpfs=None, Mounts=None)
        runner.validate_container(original, self.identifier, "fixed", None, self.base,
                                  task.COMPILE_LINK_PROFILE, metadata_only=True)

    def test_raw_stream_drift_is_detected_after_copy(self):
        with self.protocol():
            result = entry.execute()
        attempt = Path(result["attempt_dir"])
        (attempt / "package-metadata-0.tar").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.verify_result(result)
        (attempt / "control-0.stdout").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "original control stream changed"):
            entry.validate_control_records(SimpleNamespace(path=attempt), result["commands"], self.identifier,
                                           result["name"], build.FakeDocker(None, None).image_inspect(),
                                           evidence=entry.EvidenceIO(result["local_evidence_io"]["deadline"]))

    def test_shared_sink_bounds_and_transport_operations_cannot_expand(self):
        budget = {"metadata_bytes": runner.BUILTIN_MAX_METADATA}
        with self.assertRaisesRegex(ValueError, "shared"):
            entry.CaptureSink(io.BytesIO(), budget).write(b"x")
        docker = object.__new__(entry.InventoryDocker)
        docker.identifier, docker.name = self.identifier, "fixed"
        docker.artifacts = SimpleNamespace(path=self.base)
        for args in (["container", "cp", self.identifier + ":/root", "-"],
                     ["container", "start", self.identifier], ["container", "stop", self.identifier],
                     ["container", "kill", self.identifier], ["container", "rm", "c" * 64],
                     ["image", "inspect", "other"]):
            with self.subTest(args=args), self.assertRaises(ValueError):
                docker.call(args)
        with self.assertRaises(ValueError):
            docker.copy_image_link_input(None)
        with self.assertRaises(ValueError):
            docker.copy_image_builtins(None)
        with self.assertRaises(ValueError):
            docker.copy_package_metadata(self.identifier, True, None, deadline=1, watcher=None,
                                         stderr=None, state={}, budget={})

    def test_adjacent_and_copied_plan_load_under_bounded_isolated_python(self):
        packet = self.base / "packet"
        packet.mkdir(mode=0o700)
        for name, path in entry.SOURCE_PATHS.items():
            if name.endswith(".py"):
                build.put(packet / name, path.read_bytes())
        program = (
            "import importlib.util,pathlib,sys;"
            "p=pathlib.Path(sys.argv[1]);"
            "s=importlib.util.spec_from_file_location('m',p/'inventory_private_ubt_metadata.py');"
            "m=importlib.util.module_from_spec(s);s.loader.exec_module(m);"
            "v=m.plan();assert v['status']=='PLAN_ONLY';assert not v['snapshot_required'];"
            "assert v['create_argv'][-2:]==['-i','/usr/bin/true']"
        )
        for directory in (ROOT / "scripts/carla", packet):
            with self.subTest(directory=directory):
                completed = subprocess.run(
                    [sys.executable, "-I", "-B", "-S", "-c", program, str(directory)],
                    capture_output=True, timeout=5, preexec_fn=fixtures.child_limits)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                self.assertFalse((packet / "__pycache__").exists())


class MetadataReviewRegressionTests(unittest.TestCase):
    setUp = MetadataInventoryTests.setUp
    inspection = MetadataInventoryTests.inspection
    control = MetadataInventoryTests.control
    raw_copy = MetadataInventoryTests.raw_copy
    socket = MetadataInventoryTests.socket
    protocol = MetadataInventoryTests.protocol
    verify_result = MetadataInventoryTests.verify_result

    def capture(self):
        with self.protocol():
            value = entry.execute()
        self.assertEqual(value["status"], "METADATA_INVENTORY_CAPTURED_UNEVALUATED", value["errors"])
        return value

    def reseal_raw(self, result, data):
        row = result["extraction"]["copies"][0]
        path = Path(result["attempt_dir"]) / row["raw_stdout"]["path"]
        path.write_bytes(data)
        row["raw_stdout"].update(private.identity(data))
        row.update(raw_stdout_observed_bytes=len(data), raw_stdout_retained_bytes=len(data))

    def tar(self, content=b"<Project/>", name=None, kind=build.tarfile.REGTYPE):
        return build.builtin_tar([(name or Path(private.metadata_paths()[0]).name, kind, content, "")])

    @contextmanager
    def no_writes(self):
        original_open = os.open
        def readonly(path, flags, *args, **kwargs):
            self.assertFalse(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
            return original_open(path, flags, *args, **kwargs)
        with mock.patch.object(os, "open", side_effect=readonly), \
                mock.patch.object(os, "mkdir", side_effect=AssertionError("validation mkdir")), \
                mock.patch.object(os, "unlink", side_effect=AssertionError("validation unlink")), \
                mock.patch.object(os, "rename", side_effect=AssertionError("validation rename")):
            yield

    def test_resealed_different_raw_payload_is_rejected_by_actual_helper(self):
        result = self.capture()
        self.reseal_raw(result, self.tar(b"<Different/>"))
        with self.no_writes(), self.assertRaisesRegex(ValueError, "raw payload differs"):
            self.verify_result(result)
        copied = Path(result["attempt_dir"]) / "input" / private.PACKAGE_METADATA_COPY
        self.assertEqual((copied / private.PACKAGE_METADATA_FILES[0]).read_bytes(), b"<Project/>")

    def test_retained_and_parser_split_fails_complete_entry_after_cleanup(self):
        actual = self.raw_copy
        def split(docker, identifier, source, consume, **kwargs):
            def different(stream):
                stream.read()
                other = build.builtin_tar([(Path(source).name, build.tarfile.REGTYPE, b"<Different/>", "")])
                return consume(io.BytesIO(other))
            return actual(docker, identifier, source, different, **kwargs)
        with mock.patch.object(self, "raw_copy", side_effect=split), self.protocol():
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(result["cleaned"])
        self.assertTrue(any("raw payload differs" in error for error in result["errors"]))
        self.assertTrue(all(row["raw_returncode"] == 0 for row in result["extraction"]["copies"]))
        self.assertEqual(len(self.copies), 14)

    def test_write_free_verification_preserves_files_and_original_capture_counters(self):
        result = self.capture()
        attempt = Path(result["attempt_dir"])
        def snapshot():
            return {path.relative_to(attempt).as_posix(): (path.read_bytes(), path.stat().st_ino,
                    path.stat().st_mtime_ns, path.stat().st_ctime_ns)
                    for path in attempt.rglob("*") if path.is_file()}
        before, counters = snapshot(), copy.deepcopy(result["shared_budget"])
        with self.no_writes():
            observed = self.verify_result(result)
        self.assertEqual(observed, counters)
        self.assertEqual(result["shared_budget"], counters)
        self.assertEqual(snapshot(), before)
        self.assertEqual(len(self.copies), 14)

    def test_malformed_extra_link_pax_padding_and_trailer_reject_after_descriptor_reseal(self):
        result = self.capture()
        regular, basename = self.tar(), Path(private.metadata_paths()[0]).name
        padding = bytearray(regular)
        padding[512 + len(b"<Project/>")] = 1
        trailer = bytearray(regular)
        trailer[2048] = 1
        cases = {
            "truncated-header": regular[:511],
            "duplicate": build.builtin_tar([(basename, build.tarfile.REGTYPE, b"<Project/>", ""),
                                            (basename, build.tarfile.REGTYPE, b"<Project/>", "")]),
            "extra-member": build.builtin_tar([(basename, build.tarfile.REGTYPE, b"<Project/>", ""),
                                               ("extra", build.tarfile.REGTYPE, b"x", "")]),
            "wrong-basename": self.tar(name="Other.props"),
            "symlink": self.tar(kind=build.tarfile.SYMTYPE),
            "sparse": self.tar(kind=build.tarfile.GNUTYPE_SPARSE),
            "directory": self.tar(content=b"", kind=build.tarfile.DIRTYPE),
            "global-pax": build.builtin_tar([("pax", build.tarfile.XGLTYPE, b"11 mtime=0\n", ""),
                                             (basename, build.tarfile.REGTYPE, b"<Project/>", "")]),
            "unsupported-pax": build.builtin_tar([("pax", build.tarfile.XHDTYPE, b"10 size=0\n", ""),
                                                  (basename, build.tarfile.REGTYPE, b"<Project/>", "")]),
            "payload-over-member-bound": self.tar(bytes(private.PACKAGE_METADATA_MAX_FILE + 1)),
            "padding": bytes(padding), "trailer": bytes(trailer), "missing-end-block": regular[:1536],
        }
        for name, data in cases.items():
            with self.subTest(name=name):
                self.reseal_raw(result, data)
                with self.no_writes(), self.assertRaises(ValueError):
                    self.verify_result(result)

    def test_verify_only_exact_modes_and_valid_bounded_pax_never_access_artifacts(self):
        class NoArtifacts:
            def __getattribute__(self, name):
                raise AssertionError("verify-only artifact access: " + name)
        evidence = entry.EvidenceIO(time.monotonic() + 10)
        for options in (
            {"verify_only": True}, {"verify_only": True, "metadata_index": True},
            {"verify_only": True, "metadata_index": 14},
            {"verify_only": True, "metadata_index": 0, "image_archive": task.IMAGE_LINK_INPUTS[0]},
            {"verify_only": 1, "metadata_index": 0}, {"verify_only": None, "metadata_index": 0},
        ):
            with self.subTest(options=options), self.no_writes(), self.assertRaises(ValueError):
                runner.extract_builtin_tar(io.BytesIO(self.tar()), NoArtifacts(), deadline=evidence.deadline,
                                           watcher=evidence, **options)
        pax = build.builtin_tar([("pax", build.tarfile.XHDTYPE, b"11 mtime=0\n", ""),
                                 (Path(private.metadata_paths()[0]).name, build.tarfile.REGTYPE, b"<Project/>", "")])
        with self.no_writes():
            value = runner.extract_builtin_tar(
                io.BytesIO(pax), NoArtifacts(), deadline=evidence.deadline, watcher=evidence,
                metadata_index=0, verify_only=True)
        self.assertEqual(value, {private.metadata_paths()[0]: private.identity(b"<Project/>")})

    def test_recomputed_original_counter_mismatch_cannot_override_or_renew_failed_budget(self):
        result = self.capture()
        for key, value in (("transport_bytes", runner.BUILTIN_MAX_STREAM + 1),
                           ("package_metadata_members", 28), ("physical_headers", True),
                           ("metadata_bytes", result["shared_budget"]["metadata_bytes"] - 1)):
            mutated = copy.deepcopy(result)
            mutated["shared_budget"][key] = value
            before = copy.deepcopy(mutated["shared_budget"])
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "aggregate"):
                self.verify_result(mutated)
            self.assertEqual(mutated["shared_budget"], before)

    def test_original_deadline_expires_during_final_source_seals_after_successful_cleanup(self):
        original, calls = entry.source_seals, []
        def delayed(**kwargs):
            calls.append(kwargs["deadline"])
            if len(calls) == 2:
                self.clock = 121.0
            return original(**kwargs)
        with self.protocol(), mock.patch.object(entry.time, "monotonic", side_effect=lambda: self.clock), \
                mock.patch.object(entry, "source_seals", side_effect=delayed):
            result = entry.execute()
        self.assertEqual(calls, [120.0, 120.0])
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(result["cleaned"])
        self.assertTrue(any("original deadline" in error for error in result["errors"]))
        self.assertEqual(len(self.calls), 7)
        self.assertEqual(json.loads((Path(result["attempt_dir"]) / "inventory-result.json").read_bytes()), result)

    def test_original_deadline_expires_during_final_raw_reparse(self):
        actual = runner.extract_builtin_tar
        def delayed(*args, **kwargs):
            if kwargs.get("verify_only") is True and kwargs["metadata_index"] == 13:
                reader, read = args[0], args[0].read
                def eof(size):
                    data = read(size)
                    if not data:
                        self.clock = 121.0
                    return data
                with mock.patch.object(reader, "read", side_effect=eof):
                    return actual(*args, **kwargs)
            return actual(*args, **kwargs)
        with self.protocol(), mock.patch.object(entry.time, "monotonic", side_effect=lambda: self.clock), \
                mock.patch.object(runner, "extract_builtin_tar", side_effect=delayed):
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(result["cleaned"])
        self.assertTrue(any("verification timeout" in error for error in result["errors"]))
        self.assertEqual(len(self.copies), 14)
        self.assertEqual(result["shared_budget"]["package_metadata_members"], 14)

    def test_control_read_and_source_copy_expiry_preserve_failed_status(self):
        actual_read, actual_write = task.read_bytes, runner.AttemptDirectory.write_new
        for phase in ("control", "source"):
            self.clock = 0.0
            def delayed_read(path, *args, **kwargs):
                value = actual_read(path, *args, **kwargs)
                if phase == "control" and Path(path).name == "control-0.stdout":
                    self.clock = 121.0
                return value
            def delayed_write(artifacts, relative, data, *args, **kwargs):
                value = actual_write(artifacts, relative, data, *args, **kwargs)
                if phase == "source" and relative.startswith("sources/"):
                    self.clock = 121.0
                return value
            with self.subTest(phase=phase), self.protocol(), \
                    mock.patch.object(entry.time, "monotonic", side_effect=lambda: self.clock), \
                    mock.patch.object(task, "read_bytes", side_effect=delayed_read), \
                    mock.patch.object(runner.AttemptDirectory, "write_new", delayed_write):
                result = entry.execute()
            self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
            self.assertEqual(result["cleaned"], phase == "control")
            self.assertEqual(len(self.calls), 7 if phase == "control" else 0)
            self.calls, self.copies, self.heads = [], [], []

    def test_zero_byte_hash_and_eof_read_cannot_finish_after_original_deadline(self):
        path = self.base / "empty"
        path.write_bytes(b"")
        evidence = entry.EvidenceIO(120.0)
        original = task.file_identity
        def delayed(*args, **kwargs):
            self.assertEqual(kwargs["deadline"], 120.0)
            value = original(*args, **kwargs)
            self.clock = 121.0
            return value
        with mock.patch.object(entry.time, "monotonic", side_effect=lambda: self.clock), \
                mock.patch.object(task, "file_identity", side_effect=delayed), \
                self.assertRaisesRegex(ValueError, "original deadline"):
            evidence.file_identity(path, task.MAX_JSON)
        self.clock = 0.0
        class DelayedEOF(io.BytesIO):
            def read(inner, size):
                data = super().read(size)
                if not data:
                    self.clock = 121.0
                return data
        with mock.patch.object(entry.time, "monotonic", side_effect=lambda: self.clock), \
                self.assertRaisesRegex(ValueError, "verification timeout"):
            runner.extract_builtin_tar(DelayedEOF(self.tar()), None, deadline=120.0, watcher=evidence,
                                       metadata_index=0, verify_only=True)

    def test_expiry_after_candidate_write_never_publishes_success(self):
        actual = entry._result_candidate
        @contextmanager
        def delayed(*args, **kwargs):
            with actual(*args, **kwargs) as candidate:
                self.clock = 121.0
                yield candidate
        with self.protocol(), mock.patch.object(entry.time, "monotonic", side_effect=lambda: self.clock), \
                mock.patch.object(entry, "_result_candidate", delayed):
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(result["cleaned"])
        attempt = Path(result["attempt_dir"])
        self.assertFalse((attempt / "inventory-result.pending").exists())
        self.assertEqual(json.loads((attempt / "inventory-result.json").read_bytes())["status"],
                         "METADATA_INVENTORY_INCOMPLETE")


class MetadataPublicationTests(unittest.TestCase):
    setUp = MetadataInventoryTests.setUp
    inspection = MetadataInventoryTests.inspection
    control = MetadataInventoryTests.control
    raw_copy = MetadataInventoryTests.raw_copy
    socket = MetadataInventoryTests.socket
    protocol = MetadataInventoryTests.protocol

    def after_candidate_close(self, mode):
        opening, closing, state = os.open, os.close, {}
        marker = b"late publication failure facts\n"
        if mode in ("regular", "symlink"):
            foreign = self.base / "foreign-close-tail.json"
            foreign_data = b'{"status":"FOREIGN_UNVERIFIED"}\n'
            foreign.write_bytes(foreign_data)
            state.update(foreign=foreign, foreign_data=foreign_data,
                         foreign_state=entry._candidate_state(foreign.stat()))
        def open_file(path, flags, *args, **kwargs):
            fd = opening(path, flags, *args, **kwargs)
            if flags & os.O_TMPFILE == os.O_TMPFILE:
                state.update(fd=fd, parent=kwargs["dir_fd"])
            return fd
        def close_file(fd):
            if fd == state.get("fd") and not state.get("injected"):
                closing(fd)
                state["injected"] = True
                if mode == "marker":
                    output = opening("inventory-result.failure.json",
                                     os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                     0o600, dir_fd=state["parent"])
                    try:
                        self.assertEqual(os.write(output, marker), len(marker))
                        state["marker_inode"] = os.fstat(output).st_ino
                    finally:
                        closing(output)
                elif mode == "regular":
                    os.replace(foreign, "inventory-result.json", dst_dir_fd=state["parent"])
                    state["leaf_state"] = entry._candidate_state(os.stat(
                        "inventory-result.json", dir_fd=state["parent"], follow_symlinks=False))
                elif mode == "symlink":
                    os.unlink("inventory-result.json", dir_fd=state["parent"])
                    os.symlink(foreign, "inventory-result.json", dir_fd=state["parent"])
                    state["leaf_state"] = entry._candidate_state(os.stat(
                        "inventory-result.json", dir_fd=state["parent"], follow_symlinks=False))
                else:
                    self.clock = 121.0
                return
            closing(fd)
        with self.protocol(), mock.patch.object(entry.time, "monotonic", side_effect=lambda: self.clock), \
                mock.patch.object(os, "open", new=open_file), mock.patch.object(os, "close", new=close_file):
            result = entry.execute()
        self.assertTrue(state.get("injected"))
        self.assertEqual(result["local_evidence_io"]["deadline"], 120.0)
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(result["cleaned"])
        self.assertTrue(all(row["raw_returncode"] == 0 for row in result["extraction"]["copies"]))
        self.assertEqual(len(self.copies), 14)
        return result, state, marker

    def test_normal_candidate_close_tail_marker_invalidates_success_without_overwrite(self):
        result, state, data = self.after_candidate_close("marker")
        attempt = Path(result["attempt_dir"])
        marker = attempt / "inventory-result.failure.json"
        self.assertEqual((marker.read_bytes(), marker.stat().st_ino), (data, state["marker_inode"]))
        self.assertIsNone(result["publication_failure_path"])
        self.assertTrue(any("publication conflict" in error for error in result["errors"]))
        self.assertEqual(json.loads((attempt / "inventory-result.json").read_bytes())["status"],
                         "METADATA_INVENTORY_CAPTURED_UNEVALUATED")
        self.assertEqual(len(list(attempt.glob("inventory-result*"))), 2)

    def test_normal_candidate_close_tail_deadline_retains_failed_outcome_and_cleanup(self):
        result, _, _ = self.after_candidate_close("deadline")
        attempt = Path(result["attempt_dir"])
        marker = attempt / "inventory-result.failure.json"
        self.assertEqual(self.clock, 121.0)
        self.assertEqual(result["publication_failure_path"], marker.name)
        self.assertTrue(any("original deadline" in error for error in result["errors"]))
        self.assertEqual(json.loads(marker.read_bytes()), result)
        self.assertEqual(json.loads((attempt / "inventory-result.json").read_bytes())["status"],
                         "METADATA_INVENTORY_CAPTURED_UNEVALUATED")
        self.assertEqual(len(list(attempt.glob("inventory-result*"))), 2)

    def test_normal_candidate_close_tail_regular_final_replacement_refuses_success(self):
        result, state, _ = self.after_candidate_close("regular")
        attempt = Path(result["attempt_dir"])
        final = attempt / "inventory-result.json"
        marker = attempt / "inventory-result.failure.json"
        self.assertFalse(final.is_symlink())
        self.assertEqual(final.read_bytes(), state["foreign_data"])
        self.assertEqual(entry._candidate_state(final.lstat()), state["leaf_state"])
        self.assertEqual(final.stat().st_ino, state["foreign_state"][1])
        self.assertEqual(result["publication_failure_path"], marker.name)
        self.assertTrue(any("changed after candidate close" in error for error in result["errors"]))
        self.assertEqual(json.loads(marker.read_bytes()), result)
        self.assertEqual(len(list(attempt.glob("inventory-result*"))), 2)

    def test_normal_candidate_close_tail_symlink_final_replacement_refuses_success(self):
        result, state, _ = self.after_candidate_close("symlink")
        attempt = Path(result["attempt_dir"])
        final = attempt / "inventory-result.json"
        marker = attempt / "inventory-result.failure.json"
        self.assertTrue(final.is_symlink())
        self.assertEqual(entry._candidate_state(final.lstat()), state["leaf_state"])
        self.assertEqual(state["foreign"].read_bytes(), state["foreign_data"])
        self.assertEqual(entry._candidate_state(state["foreign"].stat()), state["foreign_state"])
        self.assertEqual(result["publication_failure_path"], marker.name)
        self.assertTrue(any("changed after candidate close" in error for error in result["errors"]))
        self.assertEqual(json.loads(marker.read_bytes()), result)
        self.assertEqual(len(list(attempt.glob("inventory-result*"))), 2)

    def test_final_collision_in_publication_gap_preserves_sentinel(self):
        actual = os.link
        sentinel, observed = b"existing evidence must survive\n", {}
        def collide(source, destination, **kwargs):
            fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=kwargs["dst_dir_fd"])
            with os.fdopen(fd, "wb") as stream:
                stream.write(sentinel)
                observed["inode"] = os.fstat(stream.fileno()).st_ino
            return actual(source, destination, **kwargs)
        with self.protocol(), mock.patch.object(os, "link", side_effect=collide):
            result = entry.execute()
        final = Path(result["attempt_dir"]) / "inventory-result.json"
        self.assertEqual(final.read_bytes(), sentinel)
        self.assertEqual(final.stat().st_ino, observed["inode"])
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(result["cleaned"])

    def test_replaced_pending_symlink_never_publishes_foreign_target(self):
        actual = entry._result_candidate
        target = self.base / "foreign.json"
        data = b'{"status":"FOREIGN_UNVERIFIED"}\n'
        target.write_bytes(data)
        inode = target.stat().st_ino
        @contextmanager
        def replace(artifacts, *args, **kwargs):
            with actual(artifacts, *args, **kwargs) as candidate:
                pending = artifacts.path / "inventory-result.pending"
                pending.symlink_to(target)
                yield candidate
        with self.protocol(), mock.patch.object(entry, "_result_candidate", replace):
            result = entry.execute()
        final = Path(result["attempt_dir"]) / "inventory-result.json"
        self.assertFalse(final.is_symlink())
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertEqual(target.read_bytes(), data)
        self.assertEqual(target.stat().st_ino, inode)
        self.assertTrue(result["cleaned"])
        self.assertTrue((Path(result["attempt_dir"]) / "inventory-result.pending").is_symlink())

    def test_regular_pending_conflict_keeps_foreign_inode_and_refuses_success(self):
        actual, seen = entry._result_candidate, {}
        content = b"foreign regular pending\n"
        @contextmanager
        def replace(artifacts, *args, **kwargs):
            with actual(artifacts, *args, **kwargs) as candidate:
                pending = artifacts.path / "inventory-result.pending"
                pending.write_bytes(content)
                seen["inode"] = pending.stat().st_ino
                yield candidate
        with self.protocol(), mock.patch.object(entry, "_result_candidate", replace):
            result = entry.execute()
        pending = Path(result["attempt_dir"]) / "inventory-result.pending"
        self.assertEqual(pending.read_bytes(), content)
        self.assertEqual(pending.stat().st_ino, seen["inode"])
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(result["cleaned"])

    def test_actual_publication_has_verified_candidate_inode_bytes_and_single_link(self):
        actual, pinned = os.link, {}
        candidate, read = entry._result_candidate, os.read
        active, counts = {}, {0: 0, 1: 0}
        @contextmanager
        def track(artifacts, data, evidence):
            with candidate(artifacts, data, evidence) as value:
                active.update(fd=value[0], size=len(data))
                try:
                    yield value
                finally:
                    active.clear()
        def bounded(fd, size):
            if fd == active.get("fd"):
                links = os.fstat(fd).st_nlink
                self.assertIn(links, (0, 1))
                self.assertGreater(size, 0)
                self.assertLessEqual(size, active["size"] - counts[links])
                data = read(fd, size)
                counts[links] += len(data)
                return data
            return read(fd, size)
        def link(source, destination, **kwargs):
            self.assertTrue(source.startswith("/proc/self/fd/"))
            fd = int(source.rsplit("/", 1)[1])
            value = os.fstat(fd)
            self.assertEqual(value.st_nlink, 0)
            pinned.update(inode=value.st_ino, device=value.st_dev,
                          data=os.pread(fd, task.MAX_JSON + 1, 0))
            response = actual(source, destination, **kwargs)
            self.assertEqual(os.fstat(fd).st_nlink, 1)
            return response
        with self.protocol(), mock.patch.object(os, "link", side_effect=link), \
                mock.patch.object(entry, "_result_candidate", track), \
                mock.patch.object(os, "read", side_effect=bounded):
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_CAPTURED_UNEVALUATED", result["errors"])
        final = Path(result["attempt_dir"]) / "inventory-result.json"
        value = final.stat()
        self.assertFalse(final.is_symlink())
        self.assertEqual((value.st_dev, value.st_ino, value.st_nlink),
                         (pinned["device"], pinned["inode"], 1))
        self.assertEqual(final.read_bytes(), pinned["data"])
        self.assertEqual(counts, {0: len(pinned["data"]), 1: len(pinned["data"])})
        self.assertEqual(json.loads(final.read_bytes()), result)
        self.assertFalse((final.parent / "inventory-result.pending").exists())
        self.assertFalse((final.parent / "inventory-result.failure.json").exists())

    def test_final_symlink_collision_uses_real_no_replace_and_never_follows_target(self):
        actual, seen = os.link, {}
        target = self.base / "untouched.json"
        target.write_bytes(b"foreign target\n")
        original = target.stat().st_ino
        def collide(source, destination, **kwargs):
            os.symlink(target, destination, dir_fd=kwargs["dst_dir_fd"])
            seen["inode"] = os.stat(destination, dir_fd=kwargs["dst_dir_fd"], follow_symlinks=False).st_ino
            return actual(source, destination, **kwargs)
        with self.protocol(), mock.patch.object(os, "link", side_effect=collide):
            result = entry.execute()
        final = Path(result["attempt_dir"]) / "inventory-result.json"
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(final.is_symlink())
        self.assertEqual(final.lstat().st_ino, seen["inode"])
        self.assertEqual(target.read_bytes(), b"foreign target\n")
        self.assertEqual(target.stat().st_ino, original)
        self.assertEqual(result["publication_failure_path"], "inventory-result.failure.json")
        self.assertEqual(json.loads((final.parent / result["publication_failure_path"]).read_bytes()), result)

    def test_candidate_regular_inode_or_byte_substitution_never_publishes_success(self):
        actual = entry._result_candidate
        foreign = self.base / "other-inode"
        fd = os.open(foreign, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(b"foreign inode\n")
        original = foreign.stat().st_ino
        for mode in ("inode", "bytes"):
            @contextmanager
            def replace(artifacts, *args, **kwargs):
                with actual(artifacts, *args, **kwargs) as candidate:
                    candidate_fd, _ = candidate
                    if mode == "inode":
                        other = os.open(foreign, os.O_RDWR | os.O_NOFOLLOW)
                        try:
                            os.dup2(other, candidate_fd)
                        finally:
                            os.close(other)
                    else:
                        os.pwrite(candidate_fd, b"X", 0)
                    yield candidate
            with self.subTest(mode=mode), self.protocol(), mock.patch.object(entry, "_result_candidate", replace):
                result = entry.execute()
            self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
            self.assertTrue(result["cleaned"])
            self.assertEqual(foreign.read_bytes(), b"foreign inode\n")
            self.assertEqual(foreign.stat().st_ino, original)
            final = Path(result["attempt_dir"]) / "inventory-result.json"
            self.assertEqual(json.loads(final.read_bytes())["status"], "METADATA_INVENTORY_INCOMPLETE")
            self.calls, self.copies, self.heads = [], [], []

    def test_post_link_error_or_deadline_creates_failure_marker_and_preserves_cleanup(self):
        actual = entry._candidate_bytes
        for mode in ("error", "deadline"):
            self.clock = 0.0
            def fail(*args, **kwargs):
                if args[-1] == 1:
                    if mode == "deadline":
                        self.clock = 121.0
                    else:
                        raise ValueError("synthetic post-link verification failure")
                return actual(*args, **kwargs)
            with self.subTest(mode=mode), self.protocol(), \
                    mock.patch.object(entry.time, "monotonic", side_effect=lambda: self.clock), \
                    mock.patch.object(entry, "_candidate_bytes", side_effect=fail):
                result = entry.execute()
            final = Path(result["attempt_dir"]) / "inventory-result.json"
            marker = final.parent / "inventory-result.failure.json"
            self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
            self.assertTrue(result["cleaned"])
            self.assertEqual(result["publication_failure_path"], marker.name)
            self.assertEqual(json.loads(marker.read_bytes()), result)
            self.assertEqual(json.loads(final.read_bytes())["status"],
                             "METADATA_INVENTORY_CAPTURED_UNEVALUATED")
            self.assertTrue(all(row["raw_returncode"] == 0 for row in result["extraction"]["copies"]))
            self.calls, self.copies, self.heads = [], [], []

    def test_existing_failure_marker_and_repeated_publication_never_overwrite_evidence(self):
        with self.protocol():
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_CAPTURED_UNEVALUATED", result["errors"])
        attempt = Path(result["attempt_dir"])
        final = attempt / "inventory-result.json"
        original, inode = final.read_bytes(), final.stat().st_ino
        with runner.BindPins([attempt]) as pins:
            artifacts = runner.AttemptDirectory(attempt, pins)
            evidence = entry.EvidenceIO(result["local_evidence_io"]["deadline"])
            entry.persist_result(artifacts, result, evidence)
            self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
            self.assertEqual(result["publication_failure_path"], "inventory-result.failure.json")
            marker = attempt / "inventory-result.failure.json"
            saved, marker_inode = marker.read_bytes(), marker.stat().st_ino
            result["status"] = "METADATA_INVENTORY_CAPTURED_UNEVALUATED"
            entry.persist_result(artifacts, result, evidence)
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertIsNone(result["publication_failure_path"])
        self.assertEqual((final.read_bytes(), final.stat().st_ino), (original, inode))
        self.assertEqual((marker.read_bytes(), marker.stat().st_ino), (saved, marker_inode))

    def test_failure_marker_symlink_introduced_during_publication_invalidates_success(self):
        actual, seen = os.link, {}
        target = self.base / "foreign-failure-target"
        target.write_bytes(b"foreign failure evidence\n")
        inode = target.stat().st_ino
        def mark(source, destination, **kwargs):
            value = actual(source, destination, **kwargs)
            os.symlink(target, "inventory-result.failure.json", dir_fd=kwargs["dst_dir_fd"])
            seen["inode"] = os.stat("inventory-result.failure.json", dir_fd=kwargs["dst_dir_fd"],
                                    follow_symlinks=False).st_ino
            return value
        with self.protocol(), mock.patch.object(os, "link", side_effect=mark):
            result = entry.execute()
        marker = Path(result["attempt_dir"]) / "inventory-result.failure.json"
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(result["cleaned"])
        self.assertIsNone(result["publication_failure_path"])
        self.assertTrue(marker.is_symlink())
        self.assertEqual(marker.lstat().st_ino, seen["inode"])
        self.assertEqual((target.read_bytes(), target.stat().st_ino), (b"foreign failure evidence\n", inode))

    def test_unsupported_unnamed_open_or_link_fails_without_named_fallback(self):
        actual = os.open
        for mode in ("open", "link"):
            def unsupported(path, flags, *args, **kwargs):
                if flags & os.O_TMPFILE == os.O_TMPFILE:
                    raise OSError(errno.EOPNOTSUPP, "synthetic unsupported unnamed filesystem")
                return actual(path, flags, *args, **kwargs)
            with self.subTest(mode=mode), self.protocol(), \
                    mock.patch.object(os, "open", side_effect=unsupported if mode == "open" else actual), \
                    mock.patch.object(os, "link", side_effect=OSError(errno.EOPNOTSUPP,
                                      "synthetic unsupported descriptor publication")):
                result = entry.execute()
            self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
            self.assertTrue(result["cleaned"])
            self.assertFalse((Path(result["attempt_dir"]) / "inventory-result.pending").exists())
            self.calls, self.copies, self.heads = [], [], []

    def test_actual_metadata_only_inspection_hashes_use_explicit_json_limit(self):
        actual, calls = task.file_identity, []
        def measured(path, limit=task.MAX_FILE, owned=True, deadline=None):
            if Path(path).name in ("package-metadata-before.json", "package-metadata-after.json"):
                calls.append((Path(path).name, limit, deadline, Path(path).stat().st_size))
            return actual(path, limit, owned=owned, deadline=deadline)
        with self.protocol(), mock.patch.object(task, "file_identity", new=measured):
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_CAPTURED_UNEVALUATED", result["errors"])
        self.assertEqual(len(calls), 2)
        self.assertEqual({name for name, _, _, _ in calls},
                         {"package-metadata-before.json", "package-metadata-after.json"})
        for _, limit, deadline, size in calls:
            self.assertEqual(limit, task.MAX_JSON)
            self.assertEqual(deadline, result["local_evidence_io"]["deadline"])
            self.assertLessEqual(size, limit)

    def test_oversized_inspection_serialization_is_rejected_before_write_or_hash(self):
        actual, hashed = entry.InventoryDocker.inspect, []
        identity = task.file_identity
        def inspect(docker, identifier):
            value = actual(docker, identifier)
            if len(self.calls) == 4:
                value["SyntheticPadding"] = "x" * task.MAX_JSON
            return value
        def measured(path, *args, **kwargs):
            if Path(path).name.startswith("package-metadata-") and Path(path).suffix == ".json":
                hashed.append(str(path))
            return identity(path, *args, **kwargs)
        with self.protocol(), mock.patch.object(entry.InventoryDocker, "inspect", inspect), \
                mock.patch.object(task, "file_identity", new=measured):
            result = entry.execute()
        self.assertEqual(result["status"], "METADATA_INVENTORY_INCOMPLETE")
        self.assertTrue(result["cleaned"])
        self.assertTrue(any("serialized inspection exceeds JSON bound" in error for error in result["errors"]))
        self.assertFalse((Path(result["attempt_dir"]) / "package-metadata-before.json").exists())
        self.assertFalse(hashed)


class MetadataTransportTests(unittest.TestCase):
    def setUp(self):
        self.docker = object.__new__(runner.DockerCLI)
        self.docker.prefix, self.docker.client_fds = ["synthetic-docker"], ()
        self.docker.metadata_only = True
        self.docker.name = entry.plan()["name"]
        self.docker.identifier = "b" * 64
        self.docker.deadline = time.monotonic() + 10
        self.children = []

    @contextmanager
    def child(self, program):
        actual = subprocess.Popen
        def popen(args, **kwargs):
            self.assertEqual(args[0], "synthetic-docker")
            process = actual([sys.executable, "-I", "-B", "-S", "-c", program],
                             preexec_fn=fixtures.child_limits, **kwargs)
            self.children.append(process)
            return process
        with mock.patch.object(runner.subprocess, "Popen", side_effect=popen):
            yield
        self.assertTrue(all(process.poll() is not None for process in self.children))

    def test_optional_state_and_legacy_calls_preserve_actual_nonzero_and_killed_exits(self):
        for mode in ("legacy", "success", "exit", "timeout"):
            program = "import sys,time;print('stdout',flush=True);print('stderr',file=sys.stderr,flush=True);"
            program += "time.sleep(3)" if mode == "timeout" else "sys.exit(7)" if mode == "exit" else "sys.exit(0)"
            state, stdout, stderr = {}, io.BytesIO(), io.BytesIO()
            with self.subTest(mode=mode), self.child(program):
                if mode == "legacy":
                    result = self.docker.call(["image", "inspect", runner.IMAGE_ID], check=False)
                    self.assertEqual(result.stdout, b"stdout\n")
                    self.assertEqual(result.stderr, b"stderr\n")
                elif mode == "timeout":
                    with self.assertRaises(subprocess.TimeoutExpired):
                        self.docker.call(["image", "inspect", runner.IMAGE_ID], timeout=0.15,
                                         sinks=(stdout, stderr), state=state)
                    self.assertEqual(state["raw_returncode"], -9)
                    self.assertFalse(state["capture_complete"])
                else:
                    result = self.docker.call(["image", "inspect", runner.IMAGE_ID], check=False,
                                              sinks=(stdout, stderr), state=state)
                    self.assertEqual(state["raw_returncode"], 7 if mode == "exit" else 0)
                    self.assertEqual(result.returncode, state["raw_returncode"])
                    self.assertEqual(state["stdout_bytes"], len(stdout.getvalue()))
                    self.assertEqual(state["stderr_bytes"], len(stderr.getvalue()))
                    self.assertTrue(state["capture_complete"])

    def test_malformed_optional_state_and_sinks_are_rejected_before_child(self):
        for state, sinks in (
            ([], (io.BytesIO(), io.BytesIO())), ({"raw_returncode": True}, (io.BytesIO(), io.BytesIO())),
            ({"stdout_bytes": False}, (io.BytesIO(), io.BytesIO())),
            ({"stdout": "../escape"}, (io.BytesIO(), io.BytesIO())), ({}, None), ({}, (object(), object())),
            ({}, (io.StringIO(), io.BytesIO())),
        ):
            with self.subTest(state=state), mock.patch.object(runner.subprocess, "Popen") as popen, \
                    self.assertRaises(ValueError):
                self.docker.call(["image", "inspect", runner.IMAGE_ID], state=state, sinks=sinks)
            popen.assert_not_called()
        with mock.patch.object(runner.subprocess, "Popen") as popen, self.assertRaises(ValueError):
            self.docker._copy_image_file(
                self.docker.identifier, Path(private.metadata_paths()[0]), None, deadline=time.monotonic()+2,
                watcher=mock.Mock(), stderr=io.BytesIO(), state={}, budget={}, raw_stdout=object())
        popen.assert_not_called()
        with mock.patch.object(runner.subprocess, "Popen") as popen, self.assertRaises(ValueError):
            self.docker.copy_package_metadata(
                self.docker.identifier, 0, None, deadline=time.monotonic()+2,
                watcher=mock.Mock(), stderr=io.BytesIO(), state={}, budget={}, raw_stdout=io.StringIO())
        popen.assert_not_called()

    def test_control_short_write_observer_error_and_json_bound_preserve_original_error_and_exit(self):
        class Short(io.BytesIO):
            def write(self, data):
                return super().write(data[:-1])
        for mode in ("short", "observer", "bytes"):
            state, watcher = {}, mock.Mock()
            if mode == "observer":
                watcher.sample.side_effect = ValueError("synthetic observer failure")
            program = "import sys,time;sys.stdout.write('x'*64);sys.stdout.flush();time.sleep(3)"
            with self.subTest(mode=mode), self.child(program), \
                    mock.patch.object(task, "MAX_JSON", 32 if mode == "bytes" else 128), \
                    self.assertRaisesRegex(ValueError, "observer" if mode == "observer" else
                                           "stream exceeds" if mode == "bytes" else "short"):
                self.docker.call(
                    ["image", "inspect", runner.IMAGE_ID], sinks=(Short() if mode == "short" else io.BytesIO(),
                                                               io.BytesIO()),
                    state=state, watcher=watcher if mode == "observer" else None)
            self.assertEqual(state["raw_returncode"], -9)
            self.assertFalse(state["capture_complete"])

    def test_raw_copy_preserves_observed_prefix_before_parser_failure_short_write_flush_and_overflow(self):
        class Short(io.BytesIO):
            def write(self, data):
                return super().write(data[:-1])
        class Flush(io.BytesIO):
            def flush(self):
                raise ValueError("synthetic raw flush failure")
        data = build.builtin_tar([(Path(private.metadata_paths()[0]).name,
                                  build.tarfile.REGTYPE, b"<Project/>", "")])
        for mode in ("parser", "short", "flush", "bound", "success"):
            raw = Short() if mode == "short" else Flush() if mode == "flush" else io.BytesIO()
            state, budget = {}, {}
            program = "import sys,time;sys.stdout.buffer.write(" + repr(data) + ");sys.stdout.flush();"
            if mode != "success":
                program += "time.sleep(3)"
            def consume(stream):
                if mode == "success":
                    while stream.read(4096):
                        pass
                    return "synthetic"
                stream.read(512)
                raise ValueError("synthetic parser refusal")
            with self.subTest(mode=mode), self.child(program), \
                    mock.patch.object(runner, "BUILTIN_MAX_STREAM", 1024 if mode == "bound" else 160*1024**2):
                def copy_file():
                    return self.docker.copy_package_metadata(
                        self.docker.identifier, 0, consume, deadline=time.monotonic()+2, watcher=mock.Mock(),
                        stderr=io.BytesIO(), state=state, budget=budget, raw_stdout=raw)
                if mode == "success":
                    self.assertEqual(copy_file(), "synthetic")
                    self.assertTrue(state["raw_stdout_complete"])
                    self.assertEqual(state["raw_returncode"], 0)
                    self.assertEqual(raw.getvalue(), data)
                else:
                    with self.assertRaises(ValueError):
                        copy_file()
                    self.assertEqual(state["raw_returncode"], -9)
                    self.assertFalse(state["raw_stdout_complete"])
                    self.assertEqual(state["raw_stdout_retained_bytes"], len(raw.getvalue()))
                    self.assertLessEqual(len(raw.getvalue()), state["raw_stdout_observed_bytes"])
                    if mode == "bound":
                        self.assertEqual(raw.getvalue(), b"")
                        self.assertEqual(state["raw_stdout_observed_bytes"], 1025)
                    else:
                        self.assertGreater(len(raw.getvalue()), 0)


if __name__ == "__main__":
    unittest.main()
