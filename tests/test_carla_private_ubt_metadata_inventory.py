"""Synthetic stopped-image protocols only; no Docker, socket or .NET execution."""

from contextlib import contextmanager
import copy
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
        with self.assertRaisesRegex(ValueError, "original copy stream changed"):
            entry.validate_copy_records(attempt, result["extraction"]["copies"], self.identifier)
        (attempt / "control-0.stdout").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "original control stream changed"):
            entry.validate_control_records(SimpleNamespace(path=attempt), result["commands"], self.identifier,
                                           result["name"], build.FakeDocker(None, None).image_inspect())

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
