"""Focused T7 review regressions; only bounded Python protocols and temporary Git."""

from contextlib import contextmanager
import copy
import io
import json
import os
from pathlib import Path
import resource
import select
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from tests import test_carla_private_link_ubt as protocol


private, task, runner = protocol.private, protocol.task, protocol.runner
ROOT, build, link_fixture = protocol.ROOT, protocol.build, protocol.fixture


class SDKAndToolGateTests(unittest.TestCase):
    setUp = protocol.PrivateLinkTests.setUp
    put = protocol.PrivateLinkTests.put
    project = protocol.PrivateLinkTests.project
    synthetic_source = protocol.PrivateLinkTests.synthetic_source
    bootstrap = protocol.PrivateLinkTests.bootstrap

    def test_all_project_sdk_forms_fail_before_bootstrap_subprocess(self):
        forms = (
            '<Project Sdk="Unreviewed.Custom.Sdk">', '<Project Sdk="Microsoft.NET.Sdk">',
            '<Project Sdk="Microsoft.NET.Sdk/8.0.425">', '<Project Sdk="$(UnknownSdk)">',
            '<Project><Sdk Name="Microsoft.NET.Sdk" Version="8.0.425"/>',
            '<Project><Sdk Name="Unreviewed.Custom.Sdk"/>',
            '<Project><PropertyGroup><MSBuildSDKsPath>/outside</MSBuildSDKsPath></PropertyGroup>',
            '<Project><Import Project="Sdk.props" Sdk="Microsoft.NET.Sdk"/>',
            '<Project><Import Project="Sdk.targets" Version="8.0" Sdk="Unknown"/>',
        )
        with self.bootstrap() as (run, _, _, children), mock.patch.object(private.subprocess, "Popen") as process:
            project = self.root / private.PROJECT
            original = project.read_bytes()
            for opening in forms:
                with self.subTest(opening=opening):
                    build.put(project, original.replace(b"<Project>", opening.encode(), 1))
                    with self.assertRaisesRegex(ValueError, "SDK"):
                        run()
                    process.assert_not_called()
                    self.assertFalse(children)

    def test_sdk_gate_covers_child_explicit_import_and_both_generated_documents(self):
        with self.bootstrap() as (run, _, _, children), mock.patch.object(private.subprocess, "Popen") as process:
            parent = self.root / private.PROJECT
            original = parent.read_bytes()
            child = self.root / "Engine/Source/Programs/Shared/EpicGames.Build/Build.csproj"
            original_child = child.read_bytes()
            imported = self.root / "Engine/Source/Programs/Shared/Probe.props"
            generated = [parent.parent / "obj" / (parent.name + suffix)
                         for suffix in (".nuget.g.props", ".nuget.g.targets")]
            for location in ("child", "import", "generated-props", "generated-targets"):
                for xml in (b'<Project Sdk="Unknown"/>', b'<Project><Sdk Name="Microsoft.NET.Sdk"/></Project>'):
                    with self.subTest(location=location, xml=xml):
                        build.put(parent, original)
                        build.put(child, original_child)
                        for path in generated:
                            build.put(path, b"<Project/>")
                        if location == "child":
                            build.put(child, xml)
                        elif location == "import":
                            build.put(imported, xml)
                            build.put(parent, original.replace(b"<Project>", b'<Project><Import Project="../Shared/Probe.props"/>'))
                        else:
                            build.put(generated[location == "generated-targets"], xml)
                        with self.assertRaisesRegex(ValueError, "SDK"):
                            run()
                        process.assert_not_called()
                        self.assertFalse(children)

    def test_resealed_dotnet_field_cannot_forge_exact_authoritative_identity(self):
        with self.bootstrap() as (run, validate, area, children):
            descriptor = run()
            self.assertEqual(validate(descriptor)["status"], "PRIVATE_UBT_BUILT")
            path = area / "private-ubt.json"
            original = path.read_bytes()
            good = json.loads(original)
            for field in (
                {"bytes": True, "sha256": "not-a-tool-hash"},
                {"bytes": float(good["dotnet"]["bytes"]), "sha256": good["dotnet"]["sha256"]},
                {**good["dotnet"], "sha256": "A" * 64}, {**good["dotnet"], "sha256": "b" * 64},
                {**good["dotnet"], "bytes": good["dotnet"]["bytes"] + 1},
                {**good["dotnet"], "path": "/tmp/tool"}, None,
            ):
                with self.subTest(field=field):
                    build.put(path, json.dumps({**good, "dotnet": field}).encode())
                    resealed = {"path": descriptor["path"], **task.file_identity(path)}
                    with self.assertRaisesRegex(ValueError, "dotnet"):
                        validate(resealed)
            build.put(path, original)
            expected = copy.deepcopy(self.expected_dotnet)
            self.expected_dotnet["sha256"] = "c" * 64
            with self.assertRaisesRegex(ValueError, "dotnet"):
                validate(descriptor)
            self.expected_dotnet.update(expected)
            self.assertEqual(len(children), 1)

    def test_malformed_missing_or_wrong_image_tool_authority_never_starts_child(self):
        with self.bootstrap() as (run, _, _, children), mock.patch.object(private.subprocess, "Popen") as process:
            good = copy.deepcopy(self.expected_dotnet)
            for change in ({"bytes": True}, {"bytes": 3.0}, {"sha256": "A" * 64},
                           {"image_id": "sha256:" + "a" * 64}, {"path": "/usr/bin/dotnet"},
                           {"resolved_path": "/usr/../tmp/dotnet"}, {"extra": "unknown"},
                           {"sha256": "b" * 64}):
                with self.subTest(change=change):
                    self.expected_dotnet.clear()
                    self.expected_dotnet.update({**good, **change})
                    with self.assertRaisesRegex(ValueError, "dotnet"):
                        run()
                    process.assert_not_called()
                    self.assertFalse(children)
            with self.assertRaisesRegex(ValueError, "dotnet"):
                private.expected_dotnet_identity(None)

    def test_bootstrap_and_link_pid_mocks_never_signal_or_fabricate_raw_exits(self):
        with self.bootstrap() as (run, _, area, children), \
                mock.patch.object(private.subprocess, "Popen") as process, \
                mock.patch.object(task.os, "killpg") as kill:
            with self.assertRaisesRegex(ValueError, "unsafe dedicated process group PID"):
                run()
            kill.assert_not_called()
            self.assertFalse(children)
            self.assertIsNone(json.loads((area / "build-exit.json").read_bytes())["exit"])
            self.assertFalse((area / "private-ubt.json").exists())
            process.return_value.pid.__index__.assert_not_called()
        output = self.base / "link-pid-mock"
        (output / "link").mkdir(parents=True, mode=0o700)
        context = SimpleNamespace(api=task.evidence_api(), output=output,
                                  roots={"ue": self.root}, deadline=time.monotonic()+5,
                                  parser=protocol.fixture.link.adjacent_evidence())
        with mock.patch.object(protocol.fixture.link.subprocess, "Popen") as process, \
                mock.patch.object(task.os, "killpg") as kill:
            with self.assertRaisesRegex(ValueError, "unsafe dedicated process group PID"):
                protocol.fixture.link.run_link(context, ["synthetic-never-executed"])
            kill.assert_not_called()
            self.assertIsNone(json.loads((output / "link/exit.json").read_bytes())["exit"])
            process.return_value.pid.__index__.assert_not_called()


class PrimaryProcessGroupTests(unittest.TestCase):
    setUp = protocol.PrivateLinkTests.setUp

    def test_child_resource_envelope_survives_parent_task_limit_mock(self):
        program = (
            "import json,os,resource;"
            "print(json.dumps([len(os.sched_getaffinity(0)),*[resource.getrlimit(v) for v in "
            "(resource.RLIMIT_AS,resource.RLIMIT_CPU,resource.RLIMIT_CORE,resource.RLIMIT_FSIZE)]]))")
        with mock.patch.object(resource, "setrlimit"):
            result = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", program],
                                    capture_output=True, timeout=5, preexec_fn=link_fixture.child_limits)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [
            2, [1024**3, 1024**3], [3, 3], [0, 0], [16*1024**2, 16*1024**2]])

    def run_primary(self, program, *, timeout=5, log_limit=None):
        (self.root / "Engine/Source").mkdir(parents=True, exist_ok=True)
        popen, parents = subprocess.Popen, []
        def launch(args, **kwargs):
            parent = popen(args, preexec_fn=link_fixture.child_limits, **kwargs)
            parents.append(parent)
            return parent
        with mock.patch.object(task, "ROOTS", {"ue": self.root}), \
                mock.patch.object(task.shutil, "disk_usage", return_value=build.FREE_SPACE), \
                mock.patch.object(task, "fixed_command", return_value=[
                    sys.executable, "-I", "-B", "-S", "-c", program]), \
                mock.patch.object(task.subprocess, "Popen", side_effect=launch), \
                mock.patch.object(task, "MAX_LOG", log_limit or task.MAX_LOG):
            state = {}
            try:
                result = task.run_build(self.output, profile=task.COMPILE_LINK_PROFILE,
                                        deadline=time.monotonic() + timeout,
                                        initial_free=build.FREE_SPACE.free, group_state=state)
                return result, state, parents
            except task.BuildFailure as error:
                return error, state, parents

    def test_leader_exit_with_live_same_group_descendant_cannot_authorize_retention(self):
        pid_file = self.base / "descendant.pid"
        child = ("import os,sys;os.write(int(sys.argv[3]),b'r');"
                 "os.close(int(sys.argv[3]));os.read(int(sys.argv[1]),1)")
        program = (
            "import os,pathlib,subprocess,sys;r,w=os.pipe();rr,rw=os.pipe();"
            "p=subprocess.Popen([sys.executable,'-I','-B','-S','-c'," + repr(child)
            + ",str(r),str(w),str(rw)],pass_fds=(r,w,rw),stdin=subprocess.DEVNULL,"
            "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);os.close(rw);"
            "assert os.read(rr,1)==b'r';pathlib.Path(" + repr(str(pid_file))
            + ").write_text(str(p.pid));sys.exit(7)")
        parents = []
        try:
            outcome, state, parents = self.run_primary(program)
            raw = outcome.raw_returncode if isinstance(outcome, task.BuildFailure) else outcome
            self.assertEqual(raw, 7)
            self.assertEqual(parents[0].returncode, 7)
            descendant = int(pid_file.read_text())
            try:
                fd = os.pidfd_open(descendant)
            except ProcessLookupError:
                pass
            else:
                try:
                    self.assertTrue(select.select([fd], [], [], 2)[0], "killed descendant did not exit")
                finally:
                    os.close(fd)
            if isinstance(outcome, task.BuildFailure):
                self.assertEqual(state["status"], "INCOMPLETE")
                self.assertIn("BUILD_GROUP_INCOMPLETE", str(outcome))
            else:
                self.assertEqual(state["status"], "ABSENT")
                with self.assertRaises(ProcessLookupError):
                    os.killpg(parents[0].pid, 0)
        finally:
            if parents:
                try:
                    os.killpg(parents[0].pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def test_no_descendant_error_timeout_and_leader_exit_keep_real_returncode(self):
        for name, program, timeout, limit in (
            ("exit", "import sys;sys.exit(7)", 5, None),
            ("timeout", "import os; r,w=os.pipe();os.read(r,1)", 0.05, None),
            ("log", "import sys;sys.stdout.write('x'*4096);sys.stdout.flush()", 5, 128),
        ):
            with self.subTest(name=name):
                self.output = self.base / ("output-" + name)
                self.output.mkdir(mode=0o700)
                value, state, parents = self.run_primary(program, timeout=timeout, log_limit=limit)
                raw = value.raw_returncode if isinstance(value, task.BuildFailure) else value
                self.assertEqual(raw, parents[0].returncode)
                self.assertIn(state["status"], ("ABSENT", "INCOMPLETE"))
                if name == "exit":
                    self.assertEqual(raw, 7)
                    self.assertEqual(state["status"], "ABSENT")
                else:
                    self.assertIsInstance(value, task.BuildFailure)
                if state["status"] == "ABSENT":
                    with self.assertRaises(ProcessLookupError):
                        os.killpg(parents[0].pid, 0)

    def test_pid_mock_and_owned_group_guards_prevent_unsafe_signals(self):
        for pid in (0, 1, -1, True, 3.0, mock.Mock(), os.getpid(), os.getpgrp(), os.getsid(0)):
            with self.subTest(pid=pid), mock.patch.object(task.os, "killpg") as kill:
                with self.assertRaises(ValueError):
                    task.capture_process_group(SimpleNamespace(pid=pid))
                with self.assertRaises(ValueError):
                    task.finish_process_group(SimpleNamespace(pid=pid), {}, deadline=time.monotonic()+1)
                kill.assert_not_called()
        process = mock.Mock(pid=123456789)
        with mock.patch.object(task.os, "getpgid", return_value=42), \
                mock.patch.object(task.os, "getsid", return_value=42), \
                mock.patch.object(task.os, "killpg") as kill, self.assertRaises(ValueError):
            task.capture_process_group(process)
        kill.assert_not_called()

    def test_group_signal_or_presence_uncertainty_is_never_absence(self):
        pid = 123456789
        for mode in ("present", "signal-error", "wait-error", "wait-oserror", "check-error"):
            group = {"pid": pid, "pgid": pid, "sid": pid, "uid": os.geteuid(), "status": "UNCONFIRMED"}
            process = mock.Mock(pid=pid, returncode=7)
            if mode == "wait-error":
                process.wait.side_effect = subprocess.TimeoutExpired("synthetic", 0)
            elif mode == "wait-oserror":
                process.wait.side_effect = OSError("leader wait failed")
            effects = [PermissionError("cannot signal") if mode == "signal-error" else None,
                       PermissionError("cannot inspect") if mode == "check-error" else
                       ProcessLookupError() if mode in ("wait-error", "wait-oserror") else None]
            with self.subTest(mode=mode), mock.patch.object(task.os, "killpg", side_effect=effects) as kill:
                value = task.finish_process_group(process, group, deadline=time.monotonic()+1)
                self.assertEqual(value["status"], "INCOMPLETE")
                self.assertEqual(kill.call_args_list, [mock.call(pid, signal.SIGKILL), mock.call(pid, 0)])
        with mock.patch.object(task.os, "killpg", side_effect=ProcessLookupError()):
            self.assertEqual(task.finish_process_group(mock.Mock(pid=pid), group,
                             deadline=time.monotonic()+1)["status"], "ABSENT")


class OriginRecordTests(unittest.TestCase):
    setUp = build.IsolatedBuildTests.setUp
    compile_case = build.CompileOnlyRunnerTests.compile_case
    case = link_fixture.FinalLinkTests.case
    run_fixture = build.IsolatedBuildTests.run_fixture
    fresh_fixture = build.IsolatedBuildTests.fresh_fixture

    @contextmanager
    def origin_case(self):
        with self.case() as fixture:
            name, identifier = "carla-isolated-origin", "b" * 64
            attempt = fixture.run / "output" / name
            attempt.mkdir(mode=0o700)
            (attempt / "input").mkdir(mode=0o700)
            (attempt / "output").mkdir(mode=0o700)
            docker = build.FakeDocker(fixture, attempt)
            docker.create(runner.create_arguments(fixture.run, attempt, name, task.COMPILE_LINK_PROFILE))
            task.write_json(attempt / "container-start-boundary.json", docker.inspect(identifier))
            build.put(attempt / "input/isolated_build_task.py", (ROOT / "scripts/carla/isolated_build_task.py").read_bytes())
            expected = {"image_id": task.IMAGE_ID, **build.fake_tools()["dotnet"]}
            def encode(value):
                return task.DOTNET_ORIGIN_PREFIX + json.dumps(value, sort_keys=True, separators=(",", ":")).encode() + b"\n"
            raw = b"host-retained attach preamble\n" + encode(expected) + b"retained tail\n"
            path = attempt / "container.stdout"
            build.put(path, raw)
            path.chmod(0o600)
            api = task.shared_proof_api(time.monotonic()+10)
            def validate(**kwargs):
                return runner.validate_dotnet_origin(
                    attempt, fixture.run, kwargs.pop("identifier", identifier), kwargs.pop("name", name),
                    api=api, deadline=time.monotonic()+5, **kwargs)
            yield SimpleNamespace(fixture=fixture, attempt=attempt, path=path, expected=expected,
                                  encode=encode, raw=raw, validate=validate, identifier=identifier, api=api)

    def test_original_attach_stream_supplies_exact_bounded_authority_and_detects_change(self):
        with self.origin_case() as case:
            value = case.validate()
            self.assertEqual(value["expected_dotnet"], case.expected)
            self.assertEqual(value["record_offset"], len(b"host-retained attach preamble\n"))
            expected_stream = {key: value["stream"][key] for key in ("bytes", "sha256")}
            self.assertEqual(case.validate(expected_stream=expected_stream), value)
            inspection = case.attempt / "container-start-boundary.json"
            original = inspection.read_bytes()
            build.put(inspection, json.dumps({**task.strict_json(original), "UnboundExtra": "changed"}).encode())
            with self.assertRaisesRegex(ValueError, "binding changed"):
                case.validate(expected_origin=value)
            build.put(inspection, original)
            build.put(case.path, case.raw + b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                case.validate(expected_stream=expected_stream)

    def test_duplicate_partial_noncanonical_and_bad_schema_records_reject(self):
        with self.origin_case() as case:
            prefix, record = task.DOTNET_ORIGIN_PREFIX, case.encode(case.expected)
            samples = [
                b"", record + record, record[:-1], record[:10],
                prefix + json.dumps(case.expected, indent=2).encode() + b"\n",
                prefix + b'{"bytes":1,"bytes":1}\n',
                case.encode({**case.expected, "bytes": True}), case.encode({**case.expected, "bytes": 7.0}),
                case.encode({**case.expected, "extra": "unknown"}),
                case.encode({**case.expected, "sha256": "A"*64}),
                case.encode({**case.expected, "resolved_path": "/usr/../outside"}),
                case.encode({**case.expected, "image_id": "sha256:" + "a"*64}),
            ]
            for data in samples:
                with self.subTest(data=data[:80]):
                    build.put(case.path, data)
                    with self.assertRaises(ValueError):
                        case.validate()

    def test_origin_boundary_and_size_rules(self):
        with self.origin_case() as case:
            for size in (4096, 4097):
                value = copy.deepcopy(case.expected)
                value["resolved_path"] = "/usr/" + "a" * (size - len(case.encode(value)) + len(value["resolved_path"]) - 5)
                raw = case.encode(value)
                self.assertEqual(len(raw), size)
                build.put(case.path, raw)
                if size == 4096:
                    self.assertEqual(case.validate()["record_bytes"], 4096)
                else:
                    with self.assertRaisesRegex(ValueError, "oversized"):
                        case.validate()

    def test_container_attempt_task_and_substituted_output_associations_reject(self):
        with self.origin_case() as case:
            with self.assertRaises(ValueError):
                case.validate(identifier="c"*64)
            with self.assertRaises(ValueError):
                case.validate(name="another-attempt")
            inspection = case.attempt / "container-start-boundary.json"
            original_inspection = inspection.read_bytes()
            build.put(inspection, json.dumps({**task.strict_json(original_inspection),
                                              "Image": "sha256:" + "c"*64}).encode())
            with self.assertRaises(ValueError):
                case.validate()
            build.put(inspection, original_inspection)
            copied = case.attempt / "input/isolated_build_task.py"
            original = copied.read_bytes()
            build.put(copied, b"changed sealed task")
            with self.assertRaisesRegex(ValueError, "task identity"):
                case.validate()
            build.put(copied, original)
            output = case.attempt / "output/task-substituted.stdout"
            build.put(output, case.raw)
            case.path.unlink()
            case.path.symlink_to(output)
            with self.assertRaises(ValueError):
                case.validate()

    def test_matching_forged_result_and_private_tool_cannot_replace_attach_origin(self):
        with self.origin_case() as case:
            origin = case.validate()
            forged = {**case.expected, "sha256": "e"*64}
            task.write_json(case.attempt / "output/task-result.json", {
                "dotnet_origin": forged, "tools": {"dotnet": {key: forged[key]
                    for key in ("path", "resolved_path", "bytes", "sha256")}},
                "private_ubt": {"dotnet": {"bytes": forged["bytes"], "sha256": forged["sha256"]}}})
            with self.assertRaisesRegex(ValueError, "disagrees with original attach"):
                runner.validate_task_result(case.attempt / "output", case.fixture.run, 0,
                    task.COMPILE_LINK_PROFILE, dotnet_origin=origin, deadline=time.monotonic()+5, proof_api=case.api)
            origin["expected_dotnet"] = forged
            with self.assertRaisesRegex(ValueError, "binding changed"):
                runner.validate_task_result(case.attempt / "output", case.fixture.run, 0,
                    task.COMPILE_LINK_PROFILE, dotnet_origin=origin, deadline=time.monotonic()+5, proof_api=case.api)

    def test_actual_adjacent_e3_receives_link_gate_and_only_removed_host_mutates_failed_products(self):
        with self.case() as fixture:
            build.put(fixture.support / task.COMPILE_HELPERS[1],
                      (ROOT / "scripts/carla/ue_compile_evidence.py").read_bytes())
            original_support = task.compile_support
            observed = []
            def support():
                profile, evidence, catalog, identities = original_support()
                evidence.Context = lambda roots, output, before, after, api, catalog, **kwargs: SimpleNamespace(
                    output=output, api=api, disk=lambda: None)
                def failed(context):
                    observed.append(context.api.allow_partial_mutation())
                    build.put(context.output / "selected/compile-evidence.json", b"old success-name bytes")
                    build.put(context.output / "selected/action-00-compile-exit.json",
                              b'{"kind":"compile","exit":7}\n')
                    build.put(context.output / "selected/bulk.o", bytes(8192))
                    raise ValueError("ORIGINAL_ADJACENT_E3_COLLECTION_FAILURE")
                evidence._collect = failed
                return profile, evidence, catalog, identities
            def before_host(value, docker):
                selected = docker.attempt / "output/selected"
                self.assertEqual((selected / "compile-evidence.json").read_bytes(), b"old success-name bytes")
                self.assertEqual((selected / "bulk.o").stat().st_size, 8192)
                self.assertFalse((selected / "compile-incomplete.json").exists())
                self.assertFalse(docker.removed)
            with mock.patch.object(task, "compile_support", side_effect=support):
                result = self.run_fixture(profile=task.COMPILE_LINK_PROFILE, mode="noop", result_mutation=before_host)
            self.assertEqual(observed, [False])
            self.assertEqual(result["status"], "BUILD_TASK_FAILED", result["errors"])
            self.assertTrue(any("SELECTED_FAILURE_PARTIAL_MUTATION_DEFERRED" in value["error"]
                                and "ORIGINAL_ADJACENT_E3_COLLECTION_FAILURE" in value["error"]
                                for value in result["task_result"]["errors"]))
            self.assertTrue(result["cleanup"]["stopped"] and result["cleanup"]["removed"])
            self.assertEqual(result["host_failure_retention"]["status"], "BOUNDED_HOST_FAILURE_PRODUCTS")
            selected = Path(result["attempt_dir"]) / "output/selected"
            self.assertFalse((selected / "compile-evidence.json").exists())
            self.assertEqual((selected / "action-00-compile-exit.json").read_bytes(),
                             b'{"kind":"compile","exit":7}\n')

    def test_unknown_primary_group_defers_task_retention_without_touching_bulk(self):
        with self.case() as fixture:
            def failed(output, mode):
                fixture.build_options["group_state"].update(status="INCOMPLETE", error="fixture remaining writer")
                build.put(output / "private-ubt/unknown-writer.bin", bytes(8192))
                raise task.BuildFailure("ORIGINAL_PRIMARY_LEADER_EXIT", 7,
                                        process_group=fixture.build_options["group_state"])
            def before_host(value, docker):
                self.assertEqual((docker.attempt / "output/private-ubt/unknown-writer.bin").stat().st_size, 8192)
                self.assertEqual(value["ubt_exit"], 7)
                self.assertEqual(value["derived_failure_retention"]["status"], "INCOMPLETE")
            with mock.patch.object(fixture, "build", side_effect=failed):
                result = self.run_fixture(profile=task.COMPILE_LINK_PROFILE, mode="noop", result_mutation=before_host)
            self.assertEqual(result["task_result"]["ubt_exit"], 7)
            self.assertTrue(any("ORIGINAL_PRIMARY_LEADER_EXIT" in error["error"]
                                for error in result["task_result"]["errors"] if "error" in error))
            self.assertEqual(result["host_failure_retention"]["status"], "BOUNDED_HOST_FAILURE_PRODUCTS")

    def test_fallback_binds_retained_origin_and_missing_origin_remains_unverified(self):
        for present in (True, False):
            with self.subTest(origin_present=present), self.origin_case() as case:
                authority = case.validate()
                output = case.attempt / "output"
                source = "Engine/Source/Programs/UnrealBuildTool/Frozen.cs"
                private.mkdir_private(output / "private-ubt/source" / Path(source).parent, case.api)
                build.put(output / "private-ubt/source" / source, b"frozen")
                value = {
                    "schema_version": 1, "profile": private.PROFILE, "source_commit": private.SOURCE_COMMIT,
                    "status": "PRIVATE_UBT_BUILT", "source_inputs": {"files": {source: private.identity(b"frozen")}},
                    "outputs": {"UnrealBuildTool.dll": private.identity(b"unbuilt")},
                    "command": private.fixed_command(), "cwd": str(private.PRIVATE / "source"),
                    "environment": case.api.build_environment(), "exit": 0,
                    "catalog": private.identity(json.dumps({}, sort_keys=True).encode()),
                    "patch": private.identity(b""), "snapshot_version": private.identity(b"version"),
                    "dotnet": {"bytes": case.expected["bytes"], "sha256": "e"*64},
                }
                original = json.dumps(value, sort_keys=True).encode()
                task.write_new(output / "private-ubt/private-ubt.json", original)
                inspection = task.strict_json(task.read_bytes(case.attempt / "container-start-boundary.json"))
                cleanup = {"stopped": True, "removed": True, "stopped_inspect": inspection,
                           "remove_response": case.identifier}
                with runner.BindPins([case.fixture.run, case.attempt, output]) as pins, \
                        mock.patch.object(runner, "check_private_support", return_value=(private, {}, b"")):
                    record = runner.retain_host_failure(
                        runner.AttemptDirectory(case.attempt, pins), pins, case.fixture.run,
                        case.identifier, case.attempt.name, cleanup, {}, api=case.api,
                        deadline=time.monotonic()+5,
                        expected_dotnet=authority["expected_dotnet"] if present else None)
                self.assertEqual(record["status"], "BOUNDED_HOST_FAILURE_PRODUCTS", record)
                self.assertEqual(record["verification"], "INCOMPLETE")
                self.assertIn("dotnet", record["private_verification_error"])
                self.assertEqual((output / "private-ubt/failed-private-ubt-provenance.json").read_bytes(), original)
                self.assertFalse((output / "private-ubt/private-ubt.json").exists())

    def test_task_origin_emit_is_complete_flushes_and_rechecks_actual_image_identity(self):
        expected = {"image_id": private.IMAGE_ID, **build.fake_tools()["dotnet"]}
        tool = {key: value for key, value in expected.items() if key != "image_id"}
        binary = io.BytesIO()
        with mock.patch.object(task.sys, "stdout", SimpleNamespace(buffer=binary)), \
                mock.patch.object(task, "file_identity", return_value={
                    key: expected[key] for key in ("bytes", "sha256")}):
            self.assertEqual(task.emit_dotnet_origin(private, tool, deadline=time.monotonic()+5), expected)
        self.assertEqual(binary.getvalue(), task.DOTNET_ORIGIN_PREFIX
                         + json.dumps(expected, sort_keys=True, separators=(",", ":")).encode() + b"\n")
        for mode in ("drift", "partial"):
            stream = mock.Mock()
            stream.write.return_value = 1
            with self.subTest(mode=mode), \
                    mock.patch.object(task.sys, "stdout", SimpleNamespace(buffer=stream)), \
                    mock.patch.object(task, "file_identity", return_value={
                        "bytes": expected["bytes"], "sha256": "e"*64} if mode == "drift" else {
                            key: expected[key] for key in ("bytes", "sha256")}), \
                    self.assertRaisesRegex(ValueError, "drift|partial"):
                task.emit_dotnet_origin(private, tool, deadline=time.monotonic()+5)
            stream.flush.assert_not_called()
            if mode == "drift":
                stream.write.assert_not_called()

    def test_old_profiles_do_not_emit_or_require_new_origin_record(self):
        for profile in (task.CONTROL, task.DOTNET_FSIZE_PROFILE):
            with self.subTest(profile=profile), self.fresh_fixture(), \
                    mock.patch.object(task, "emit_dotnet_origin",
                                      side_effect=AssertionError("old profile emitted link-only origin")) as emit:
                result = self.run_fixture(profile=profile)
                self.assertEqual(result["status"], "BUILD_OUTPUT_PARTIAL", result["errors"])
                self.assertNotIn(task.DOTNET_ORIGIN_PREFIX,
                                 (Path(result["attempt_dir"]) / "container.stdout").read_bytes())
                emit.assert_not_called()
        with self.compile_case(), mock.patch.object(task, "emit_dotnet_origin",
                side_effect=AssertionError("NoLink emitted link-only origin")) as emit:
            result = self.run_fixture(profile=task.COMPILE_ONLY_PROFILE, mode="noop")
            self.assertEqual(result["status"], "COMPILE_ONLY_PASS_PARTIAL", result["errors"])
            emit.assert_not_called()


class PatchArtifactTests(unittest.TestCase):
    def test_standard_git_patch_applies_three_frozen_sources_with_default_flags(self):
        engine = Path("/home/my/workspace/autodrive/my-ad/third_party/unreal-engine")
        catalog = private.catalog_input(ROOT / "config/carla" / private.CATALOG_NAME, task.evidence_api())
        def git(*args, cwd=engine):
            return subprocess.check_output(
                ["git", *args], cwd=cwd, stderr=subprocess.PIPE, timeout=5, preexec_fn=link_fixture.child_limits)
        base = {path: git("show", private.SOURCE_COMMIT + ":" + path) for path in private.PATHS[:2]}
        base[private.ROOT_SOURCE] = task.read_bytes(engine / private.ROOT_SOURCE)
        treated = private.proposed_sources(base)
        patch = ROOT / "scripts/carla/patches" / private.PATCH_NAME
        data = patch.read_bytes()
        self.assertEqual(private.source_patch(base, treated), data)
        self.assertEqual(private.identity(data), catalog["patch"])
        self.assertEqual(data.count(b"GIT binary patch\n"), 3)
        self.assertNotIn(b"literal ", data)
        for row in catalog["changes"]:
            self.assertEqual(private.identity(base[row["path"]]), row["base"])
            self.assertEqual(private.identity(treated[row["path"]]), row["treated"])
        with tempfile.TemporaryDirectory(prefix="t7-default-git-apply-") as temporary:
            target = Path(temporary)
            git("init", "-q", cwd=target)
            for path, contents in base.items():
                build.put(target / path, contents)
            git("apply", "--check", str(patch), cwd=target)
            git("apply", str(patch), cwd=target)
            for path in private.PATHS:
                self.assertEqual((target / path).read_bytes(), treated[path])


if __name__ == "__main__":
    unittest.main()
