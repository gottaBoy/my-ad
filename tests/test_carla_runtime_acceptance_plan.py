"""CPU fixtures only: no CARLA extension, sockets, server process or GPU."""

import copy
import errno
import importlib.util
import inspect
import io
import itertools
import json
import math
import os
from pathlib import Path
import resource
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from types import SimpleNamespace as NS
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/carla/runtime_acceptance_plan.py"
SPEC = importlib.util.spec_from_file_location("t9_acceptance_fixture", SCRIPT)
t9 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(t9)
SUPERVISOR_SPEC = importlib.util.spec_from_file_location(
    "t9_supervisor_fixture", ROOT / "scripts/carla/runtime_acceptance_supervisor.py")
supervisor = importlib.util.module_from_spec(SUPERVISOR_SPEC)
SUPERVISOR_SPEC.loader.exec_module(supervisor)
REAL_POPEN = subprocess.Popen
IMAGE = bytes(range(256)) * (t9.WIDTH * t9.HEIGHT * 4 // 256)
LIDAR = struct.pack("<ffff", 1.0, 2.0, 3.0, 0.5)


def fixture_plan():
    value = t9.plan()
    cohort = {name: t9.identity(("SYNTHETIC ONLY:" + name).encode())
              for name in ("source", "tool", "client", "api_sources", "abi", "dso", "data")}
    for variant in ("control", "treatment"):
        cohort[variant] = {"elf": t9.identity(("SYNTHETIC ELF:" + variant).encode()), "machine": 183,
                           "macros": t9.identity(("SYNTHETIC MACROS:" + variant).encode())}
    value["scenario"].update({
        "map": "FixtureOnlyMap", "opendrive": t9.identity(b"fixture-only-opendrive"),
        "vehicle": "vehicle.fixture.only", "spawn": dict.fromkeys(("x", "y", "z", "pitch", "yaw", "roll"), 0.0),
        "api_version": "fixture-only-not-a-CARLA-version",
        "api_sources": copy.deepcopy(cohort["api_sources"]), "cohort": cohort, "exclusive_world": True,
    })
    return value


class Blueprint:
    def __init__(self, name):
        self.id, self.attributes = name, {}

    def has_attribute(self, name):
        return True

    def set_attribute(self, name, value):
        self.attributes[name] = value


def transform(location=None, rotation=None):
    return NS(location=location or NS(x=0.0, y=0.0, z=0.0),
              rotation=rotation or NS(pitch=0.0, yaw=0.0, roll=0.0))


class Actor:
    def __init__(self, world, blueprint, pose, actor_id, parent=None):
        self.world, self.blueprint, self.pose, self.id, self.parent = world, blueprint, pose, actor_id, parent
        self.callback, self.destroyed = None, False
        self.controls = []

    def apply_control(self, control):
        self.controls.append(copy.deepcopy(control))

    def get_transform(self):
        if self.parent:
            parent = self.parent.get_transform()
            return transform(NS(**{key: getattr(parent.location, key) + getattr(self.pose.location, key)
                                   for key in ("x", "y", "z")}), copy.deepcopy(parent.rotation))
        return copy.deepcopy(self.pose)

    def listen(self, callback):
        self.callback = callback
        if self.world.failure == "listen":
            raise RuntimeError("fixture listen failure")

    def stop(self):
        self.callback = None
        if self.world.failure == "sensor-stop":
            raise RuntimeError("fixture stop failure")

    def destroy(self):
        if self.world.failure == "destroy":
            return False
        self.destroyed = True
        return True

    def emit(self):
        if self.callback is None:
            return
        packet = NS(frame=self.world.frame, timestamp=self.world.elapsed, transform=self.get_transform())
        if self.blueprint.id == "sensor.camera.rgb":
            packet.width, packet.height, packet.raw_data = t9.WIDTH, t9.HEIGHT, IMAGE
        else:
            packet.raw_data = LIDAR
        if self.world.failure == "sensor-timeout":
            raise TimeoutError("fixture sensor disconnect")
        if self.world.failure == "sensor-frame":
            packet.frame -= 1
        if self.world.failure == "sensor-time":
            packet.timestamp += 1
        if self.world.failure == "coordinates":
            packet.transform.location.z += 1
        if self.world.failure == "truncated":
            packet.raw_data = packet.raw_data[:-1]
        if self.world.failure == "nan-lidar" and self.blueprint.id == "sensor.lidar.ray_cast":
            packet.raw_data = struct.pack("<ffff", math.nan, 2, 3, 0.5)
        if self.world.failure == "shape" and self.blueprint.id == "sensor.camera.rgb":
            packet.width = 1
        self.callback(packet)
        if self.world.failure == "duplicate":
            self.callback(packet)


class World:
    def __init__(self, failure=None):
        self.frame, self.elapsed, self.failure = 100, 5.0, failure
        self.actors, self.settings_applied = [], []
        self.settings = NS(synchronous_mode=False, fixed_delta_seconds=None, no_rendering_mode=True,
                           substepping=True, max_substep_delta_time=0.01, max_substeps=10,
                           max_culling_distance=0.0, deterministic_ragdolls=False,
                           tile_stream_distance=3000.0, actor_active_distance=2000.0, spectator_as_ego=True)
        self.original = copy.deepcopy(self.settings)

    def get_map(self):
        return NS(name="FixtureOnlyMap", to_opendrive=lambda: "fixture-only-opendrive")

    def get_settings(self):
        return copy.deepcopy(self.settings)

    def apply_settings(self, settings, timeout):
        self.settings_applied.append(copy.deepcopy(settings))
        self.settings = copy.deepcopy(settings)
        if len(self.settings_applied) == 1 and self.failure == "partial-settings":
            raise RuntimeError("fixture apply changed world then disconnected")
        if len(self.settings_applied) > 1 and self.failure == "restore":
            self.settings.synchronous_mode = True

    def get_blueprint_library(self):
        return NS(find=Blueprint)

    def spawn_actor(self, blueprint, pose, attach_to=None):
        actor = Actor(self, blueprint, copy.deepcopy(pose), 2000 + len(self.actors), attach_to)
        self.actors.append(actor)
        return actor

    def get_actors(self):
        return [actor for actor in self.actors if not actor.destroyed]

    def get_snapshot(self):
        return NS(frame=self.frame, timestamp=NS(frame=self.frame, elapsed_seconds=self.elapsed,
                                                delta_seconds=t9.STEP))

    def tick(self, seconds):
        if self.failure == "tick-timeout":
            raise TimeoutError("fixture tick timed out")
        if self.failure == "disconnect":
            raise ConnectionError("fixture RPC disconnected")
        if self.failure == "interrupt":
            raise KeyboardInterrupt("fixture interrupt")
        self.frame += 2 if self.failure == "tick-frame" else 1
        self.elapsed += -t9.STEP if self.failure == "tick-time" else t9.STEP
        for actor in self.actors:
            if not actor.parent and actor.controls and self.failure != "no-motion":
                actor.pose.location.x += actor.controls[-1].throttle * 0.1
        for actor in self.actors:
            actor.emit()
        return self.frame


class API:
    Location, Rotation, VehicleControl = staticmethod(lambda **kwargs: NS(**kwargs)), \
        staticmethod(lambda **kwargs: NS(**kwargs)), staticmethod(lambda **kwargs: NS(**kwargs))
    Transform = staticmethod(transform)

    def __init__(self, value, failure=None):
        self.plan, self.failure, self.world, self.connections = value, failure, None, []

    def Client(self, host, port, worker_threads):
        self.connections.append((host, port, worker_threads))
        return self

    def set_timeout(self, value):
        t9.require(0 < value <= t9.RPC_SECONDS, "fixture bounded RPC")

    def get_client_version(self):
        return self.plan["scenario"]["api_version"]

    def get_server_version(self):
        return "different-version" if self.failure == "version" else self.get_client_version()

    def get_world(self):
        return self.world


class Server:
    def __init__(self, api):
        self.api, self.events, self.worlds, self.variant = api, [], [], None

    def start(self, variant, deadline):
        self.variant = variant
        self.events.append(("start", variant))
        self.api.world = World(self.api.failure)
        self.worlds.append(self.api.world)
        return 7 if self.api.failure == "start" else 0

    def wait_ready(self, deadline):
        self.events.append(("ready", self.variant))
        if self.api.failure == "ready":
            raise TimeoutError("fixture server readiness timeout")

    def identity(self):
        value = copy.deepcopy(self.api.plan["scenario"]["cohort"][self.variant])
        if self.api.failure == "elf":
            value["elf"] = t9.identity(b"different fixture ELF")
        return value

    def stop(self, deadline):
        self.events.append(("stop", self.variant))
        return 9 if self.api.failure == "stop" else 0

    def raw_exit(self):
        return -11 if self.api.failure == "crash" else 0

    def evidence(self):
        return {"kind": "IN_MEMORY_CPU_FIXTURE", "server_exit": self.raw_exit()}


class ProcessServer(Server):
    def __init__(self, api, mode):
        super().__init__(api)
        self.mode, self.processes, self.current = mode, [], None

    def start(self, variant, deadline):
        super().start(variant, deadline)
        self.current = supervisor._CPUFixtureSupervisor(self.mode)
        self.processes.append(self.current)
        return self.current.start()

    def wait_ready(self, deadline):
        self.current.wait_ready(deadline)

    def stop(self, deadline):
        return self.current.stop(deadline)

    def raw_exit(self):
        return self.current.raw_exit()

    def evidence(self):
        return self.current.evidence()


def no_process_supervisor(mode="ignore-term"):
    value = supervisor._CPUFixtureSupervisor(mode)
    value.started = 0.0
    value.process = NS(pid=123456789, returncode=None, _waitpid_lock=threading.Lock(),
                       stdout=io.BytesIO(), stderr=io.BytesIO())
    value.selector = mock.Mock()
    value.selector.select.return_value = []
    value.selector.get_map.return_value = {}
    value.record["pid"] = value.record["process_group"] = value.process.pid
    value.record["start_exit"] = 0
    value._owned_session = (value.process.pid,) * 3
    return value


def echild_popen(pid):
    process = REAL_POPEN.__new__(REAL_POPEN)
    process._child_created = False
    process.pid, process.returncode, process.args = pid, None, ["CPU_NO_PROCESS"]
    process._waitpid_lock = threading.Lock()
    process.stdout, process.stderr = io.BytesIO(), io.BytesIO()

    def absent(*args):
        raise ChildProcessError(errno.ECHILD, "external reap fixture")

    parameters = inspect.signature(REAL_POPEN._internal_poll).parameters
    keywords = ({"_del_safe": NS(waitpid=absent, WNOHANG=os.WNOHANG, ECHILD=errno.ECHILD, OSError=OSError)}
                if "_del_safe" in parameters else
                {"_waitpid": absent, "_WNOHANG": os.WNOHANG, "_ECHILD": errno.ECHILD})
    process.poll = mock.Mock(side_effect=lambda: REAL_POPEN._internal_poll(
        process, **{key: value for key, value in keywords.items() if key in parameters}))
    return process


class RuntimeAcceptanceTest(unittest.TestCase):
    def run_fixture(self, failure=None):
        value = fixture_plan()
        api = API(value, failure)
        server = Server(api)
        result, payloads = t9._run_fixture_aba(api, server, value)
        return result, payloads, value, api, server

    def validate(self, result, payloads, value):
        data = t9.encoded(result)
        return t9.validate_result(data, payloads, value, t9.identity(data))

    def test_shared_loader_preserves_parent_resources(self):
        kinds = (resource.RLIMIT_AS, resource.RLIMIT_CPU, resource.RLIMIT_CORE, resource.RLIMIT_FSIZE)
        before_limits = {kind: resource.getrlimit(kind) for kind in kinds}
        before_affinity = os.sched_getaffinity(0)
        suite = unittest.TestLoader().loadTestsFromName(
            "RuntimeAcceptanceTest.test_plan_only_has_no_probe_import_or_execution",
            module=sys.modules[__name__])
        output = io.StringIO()
        with mock.patch.object(resource, "setrlimit", side_effect=AssertionError("shared parent limits")), \
                mock.patch.object(os, "sched_setaffinity", side_effect=AssertionError("shared parent affinity")), \
                mock.patch.object(subprocess, "Popen", side_effect=AssertionError("shared parent process")):
            result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
        self.assertEqual({kind: resource.getrlimit(kind) for kind in kinds}, before_limits)
        self.assertEqual(os.sched_getaffinity(0), before_affinity)
        self.assertTrue(result.wasSuccessful(), output.getvalue())
        self.assertEqual(result.testsRun, 1)
        self.assertEqual(result.skipped, [])

    def test_plan_only_has_no_probe_import_or_execution(self):
        with mock.patch("builtins.open", side_effect=AssertionError("file access")), \
                mock.patch("os.stat", side_effect=AssertionError("stat")), \
                mock.patch("subprocess.run", side_effect=AssertionError("process")), \
                mock.patch("os.environ", {}):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(t9.main([]), 0)
        value = t9.decode(output.getvalue().encode())
        self.assertEqual(value["status"], "PLAN_ONLY")
        self.assertEqual(value["runtime_state"], "PAUSED")
        self.assertFalse(value["runtime_acceptance"])
        self.assertNotIn("carla", sys.modules)
        self.assertIsNone(value["scenario"]["map"])
        self.assertIsNone(value["limits"]["actual_server_budget"])

    def test_paused_execute_refuses_before_any_work(self):
        for environment in ({}, {"CARLA_RUNTIME_READY": "true", "GPU_PAUSED": "false",
                                 "T9_ALLOW_EXECUTE": "1", "READY": "true"}):
            with self.subTest(environment=environment), \
                    mock.patch.dict(os.environ, environment, clear=True), \
                    mock.patch("builtins.open", side_effect=AssertionError("file")), \
                    mock.patch.object(t9, "plan", side_effect=AssertionError("plan")), \
                    mock.patch.object(t9, "_run_fixture_aba", side_effect=AssertionError("runner")):
                error = io.StringIO()
                with redirect_stderr(error):
                    self.assertEqual(t9.main(["--execute"]), 2)
                self.assertIn("T9_RUNTIME_PAUSED", error.getvalue())

    def test_public_cli_has_no_backend_command_path_or_permission_options(self):
        for flag in ("--command", "--backend", "--plugin", "--path", "--ready", "--config", "--host"):
            with self.subTest(flag=flag), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as failure:
                    t9.main([flag, "anything"])
                self.assertEqual(failure.exception.code, 2)

    def test_cli_default_and_execute_are_separate_processes(self):
        for arguments, code in (([], 0), (["--execute"], 2), (["--validate-recorded"], 2)):
            child = subprocess.run([sys.executable, "-B", str(SCRIPT), *arguments],
                                   capture_output=True, text=True, timeout=3, cwd=ROOT)
            self.assertEqual(child.returncode, code, child.stderr)
            if not arguments:
                self.assertEqual(json.loads(child.stdout)["profile"], t9.PROFILE)
            else:
                self.assertEqual(child.stdout, "")

    def test_missing_t7_t8_are_specific_open_gates(self):
        status = t9.assess_prerequisites()
        self.assertFalse(status["ready"])
        self.assertIn("MISSING_T7_LINK_EVIDENCE", status["blockers"])
        for item in t9.T8_ITEMS:
            self.assertIn("T8_REVIEWED_SAME_COHORT_BINDING_REQUIRED:" + item, status["blockers"])
        with self.assertRaises(ValueError):
            t9.assess_prerequisites({"status": "READY"})

    def test_exact_current_t7_partial_format_never_grants_readiness(self):
        proof = {"schema_version": 1, "profile": "ue-gbh-compile-link-20261205",
                 "status": "FINAL_LINK_PASS_PARTIAL", "exit": 0,
                 "thread_start_linkage": "RESOLVED_FINAL_LINK", "elf": {"machine": 183},
                 "source_to_binary": "UNKNOWN", "full_action_binding": False,
                 "compile_proof": t9.identity(b"fixture compile"), "private_tool": t9.identity(b"fixture ubt"),
                 "products": {key: t9.identity(("fixture " + key).encode()) for key in
                              ("final.rsp", "final.map", "final.elf", "final.stdout", "final.stderr", "exit.json")}}
        t8 = {item: t9.identity(("fixture " + item).encode()) for item in t9.T8_ITEMS}
        review = {"t7": t9.identity(t9.encoded(proof)), "t8": t9.identity(t9.encoded(t8)),
                  "cohort": fixture_plan()["scenario"]["cohort"]}
        checked = t9.assess_prerequisites(proof, t8, review)
        self.assertFalse(checked["ready"])
        self.assertIn("T7_FULL_ACTION_UNBOUND", checked["blockers"])
        for field, forged in (("exit", False), ("source_to_binary", "VERIFIED"), ("full_action_binding", True),
                              ("elf", {"machine": 62}), ("schema_version", True)):
            bad = copy.deepcopy(proof)
            bad[field] = forged
            with self.subTest(field=field), self.assertRaises(ValueError):
                t9.assess_prerequisites(bad, t8)
        with self.assertRaisesRegex(ValueError, "external review identity"):
            t9.assess_prerequisites(proof | {"exit": 7}, t8, review)

    def test_real_call_sequence_runs_exact_finite_aba_and_restores_each_world(self):
        result, payloads, value, api, server = self.run_fixture()
        checked = self.validate(result, payloads, value)
        self.assertEqual(checked["observed_outcome"], "HARNESS_PASS")
        self.assertFalse(checked["ready"])
        self.assertFalse(checked["gpu_proof"])
        self.assertEqual(api.connections, [("127.0.0.1", 2000, 1)] * 3)
        self.assertEqual(server.events, [(action, variant) for variant in ("control", "treatment", "control")
                                         for action in ("start", "ready", "stop")])
        self.assertEqual(len(payloads), 24)
        for record, world in zip(result["legs"], server.worlds):
            self.assertEqual(world.frame, 106)
            self.assertEqual(vars(world.settings), vars(world.original))
            self.assertEqual(world.get_actors(), [])
            self.assertEqual(len(record["frames"]), 6)
            self.assertEqual(len(record["inputs"]), 6)
            self.assertEqual(len(record["samples"]), 8)
            self.assertEqual(record["exits"], dict.fromkeys(("start", "server", "stop", "client"), 0))
            self.assertEqual(world.actors[1].blueprint.attributes, t9.ATTRIBUTES["camera"])
            self.assertEqual(world.actors[2].blueprint.attributes, t9.ATTRIBUTES["lidar"])

    def test_failures_preserve_raw_facts_stop_aba_and_cleanup(self):
        failures = ("version", "ready", "elf", "start", "tick-timeout", "disconnect", "interrupt",
                    "listen", "partial-settings", "tick-frame", "tick-time", "sensor-timeout",
                    "sensor-frame", "sensor-time", "coordinates", "truncated", "nan-lidar", "shape",
                    "duplicate", "no-motion", "sensor-stop", "destroy", "restore", "stop", "crash")
        for failure in failures:
            with self.subTest(failure=failure):
                result, payloads, value, api, server = self.run_fixture(failure)
                self.assertEqual(result["status"], "HARNESS_FAIL")
                self.assertEqual([leg["status"] for leg in result["legs"]], ["FAIL", "NOT_RUN", "NOT_RUN"])
                checked = self.validate(result, payloads, value)
                self.assertTrue(checked["errors"])
                self.assertEqual(server.events[-1], ("stop", "control"))
                if failure == "crash":
                    self.assertEqual(checked["raw_exits"][0]["server"], -11)
                if failure == "start":
                    self.assertEqual(checked["raw_exits"][0]["start"], 7)
                if failure == "stop":
                    self.assertEqual(checked["raw_exits"][0]["stop"], 9)
                if failure == "interrupt":
                    self.assertEqual(checked["raw_exits"][0]["client"], 130)
                if api.world.settings_applied and failure != "restore":
                    self.assertEqual(vars(api.world.settings), vars(api.world.original))

    def test_hash_pin_rejects_forged_result_even_with_coherent_fields(self):
        result, payloads, value, _, _ = self.run_fixture()
        original = t9.encoded(result)
        forged = copy.deepcopy(result)
        forged["wall_seconds"] += 0.01
        with self.assertRaisesRegex(ValueError, "external result hash"):
            t9.validate_result(t9.encoded(forged), payloads, value, t9.identity(original))

    def test_frame_time_input_and_pose_tampering_rejected_after_resealing(self):
        result, payloads, value, _, _ = self.run_fixture()
        mutations = (
            lambda row: row["frames"][1].update(frame=101),
            lambda row: row["frames"][1].update(timestamp_frame=101),
            lambda row: row["frames"][1].update(elapsed=5.0),
            lambda row: row["frames"][1].update(delta=0.1),
            lambda row: row["inputs"][1].update(input_frame=100),
            lambda row: row["inputs"][1]["control"].update(throttle=1.0),
            lambda row: row["poses"][1].update(frame=100),
            lambda row: row["poses"][1]["pose"].update(x=math.inf),
            lambda row: row["samples"][0].update(timestamp=1.0),
            lambda row: row["samples"][0].update(frame=102),
            lambda row: row["samples"][0]["pose"].update(z=99),
            lambda row: row["samples"].append(copy.deepcopy(row["samples"][0])),
            lambda row: row["samples"].pop(),
            lambda row: row["frames"].pop(),
        )
        for index, mutation in enumerate(mutations):
            forged = copy.deepcopy(result)
            mutation(forged["legs"][0])
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.validate(forged, payloads, value)

    def test_raw_shape_truncation_missing_hash_nonfinite_and_extra_rejected(self):
        result, payloads, value, _, _ = self.run_fixture()
        key = "A1.camera.0"
        for raw in (payloads[key][:-1], payloads[key][:-1] + b"x"):
            forged = dict(payloads)
            forged[key] = raw
            with self.subTest(bytes=len(raw)), self.assertRaises(ValueError):
                self.validate(result, forged, value)
        for change in ("missing", "extra"):
            forged = dict(payloads)
            if change == "missing":
                forged.pop(key)
            else:
                forged["../../outside"] = b"x"
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.validate(result, forged, value)
        forged = dict(payloads)
        forged["A1.lidar.0"] = struct.pack("<ffff", math.inf, 0, 1, 0.5)
        resealed = copy.deepcopy(result)
        resealed["legs"][0]["samples"][1]["identity"] = t9.identity(forged["A1.lidar.0"])
        with self.assertRaisesRegex(ValueError, "nonfinite LiDAR"):
            self.validate(resealed, forged, value)
        forged = copy.deepcopy(result)
        forged["legs"][0]["samples"][0]["width"] = True
        with self.assertRaises(ValueError):
            self.validate(forged, payloads, value)

    def test_source_tool_abi_dso_data_and_server_identity_mismatch_rejected(self):
        result, payloads, value, _, _ = self.run_fixture()
        for field in ("source", "tool", "client", "api_sources", "abi", "dso", "data"):
            forged = copy.deepcopy(result)
            forged["cohort"][field] = t9.identity(b"changed fixture cohort")
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "cohort mismatch"):
                self.validate(forged, payloads, value)
        forged = copy.deepcopy(result)
        forged["legs"][2]["server_identity"] = copy.deepcopy(forged["cohort"]["treatment"])
        with self.assertRaisesRegex(ValueError, "server identity"):
            self.validate(forged, payloads, value)
        altered_plan = copy.deepcopy(value)
        altered_plan["scenario"]["cohort"]["control"]["machine"] = 62
        with self.assertRaisesRegex(ValueError, "AArch64"):
            self.validate(result, payloads, altered_plan)
        stale = copy.deepcopy(value)
        stale["scenario"]["cohort"]["source"] = t9.identity(b"stale fixture source")
        with self.assertRaisesRegex(ValueError, "stale/changed plan"):
            self.validate(result, payloads, stale)

    def test_failed_or_incomplete_cleanup_cannot_be_relabelled_pass(self):
        result, payloads, value, _, _ = self.run_fixture("crash")
        for mutation in (
            lambda row: row.update(status="HARNESS_PASS"),
            lambda row: row.update(errors=[]),
            lambda row: row["exits"].update(server=False),
        ):
            forged = copy.deepcopy(result)
            mutation(forged["legs"][0])
            with self.assertRaises(ValueError):
                self.validate(forged, payloads, value)
        result, payloads, value, _, _ = self.run_fixture()
        for mutation in (
            lambda row: row["exits"].update(server=-9),
            lambda row: row["cleanup"].pop(),
            lambda row: row["cleanup"][0].update(ok=False),
            lambda row: row["restored_settings"].update(synchronous_mode=True),
            lambda row: row.update(remaining_owned_ids=[2000]),
            lambda row: row.update(wall_seconds=9.0),
        ):
            forged = copy.deepcopy(result)
            mutation(forged["legs"][0])
            with self.assertRaises(ValueError):
                self.validate(forged, payloads, value)

    def test_synthetic_result_never_promotes_to_runtime_or_gpu(self):
        result, payloads, value, _, _ = self.run_fixture()
        for field, new in (("origin", "CARLA_GPU"), ("runtime_acceptance", True),
                           ("gpu_proof", True), ("schema_version", True), ("status", "PASS")):
            forged = copy.deepcopy(result)
            forged[field] = new
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.validate(forged, payloads, value)

    def test_strict_json_duplicate_nonfinite_overflow_and_size(self):
        for data in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e999}',
                     b'{"x":', b"x" * (t9.MAX_JSON + 1)):
            with self.subTest(data=data[:30]), self.assertRaises(ValueError):
                t9.decode(data)

    def test_bounded_recorded_reader_roundtrip_and_external_pin(self):
        result, payloads, value, _, _ = self.run_fixture()
        data = t9.encoded(result)
        reviewed = {"plan": value, "result_identity": t9.identity(data),
                    "payload_identities": {key: t9.identity(raw) for key, raw in payloads.items()},
                    "origin": "CPU_FIXTURE"}
        with tempfile.TemporaryDirectory(prefix="carla-t9-recorded-") as temporary:
            directory = Path(temporary)
            (directory / "result.json").write_bytes(data)
            for key, raw in payloads.items():
                (directory / (key + ".raw")).write_bytes(raw)
            checked = t9._read_recording(directory, reviewed)
            self.assertEqual(checked["status"], "RECORDED_CPU_FIXTURE_VALID")
            self.assertFalse(checked["ready"])
            (directory / "A1.camera.0.raw").write_bytes(payloads["A1.camera.0"][:-1] + b"x")
            with self.assertRaisesRegex(ValueError, "recorded file hash"):
                t9._read_recording(directory, reviewed)

    def test_recorded_reader_rejects_links_special_names_and_late_replacement(self):
        result, payloads, value, _, _ = self.run_fixture("start")
        data = t9.encoded(result)
        reviewed = {"plan": value, "result_identity": t9.identity(data),
                    "payload_identities": {}, "origin": "CPU_FIXTURE"}
        with tempfile.TemporaryDirectory(prefix="carla-t9-recorded-") as temporary:
            directory = Path(temporary)
            leaf = directory / "result.json"
            leaf.write_bytes(data)
            alias = directory / "alias.json"
            alias.symlink_to(leaf)
            with self.assertRaises(OSError):
                t9._read_recording(alias, reviewed)
            os.link(leaf, directory / "hardlink")
            with self.assertRaisesRegex(ValueError, "single-link"):
                t9._read_recording(directory, reviewed)
            (directory / "hardlink").unlink()
            bad = copy.deepcopy(reviewed)
            bad["payload_identities"]["../../outside"] = t9.identity(b"x")
            with self.assertRaisesRegex(ValueError, "payload name"):
                t9._read_recording(directory, bad)
            validator = t9.validate_result

            def replace_after_validation(*args, **kwargs):
                checked = validator(*args, **kwargs)
                replacement = directory / "replacement"
                replacement.write_bytes(data)
                replacement.replace(leaf)
                return checked

            with mock.patch.object(t9, "validate_result", side_effect=replace_after_validation):
                with self.assertRaisesRegex(ValueError, "leaf changed"):
                    t9._read_recording(directory, reviewed)

    def test_stream_rejects_duplicate_future_and_timeout_inputs(self):
        stream = t9._Stream()
        packet = NS(frame=1, raw_data=b"x")
        stream(packet)
        stream(packet)
        with self.assertRaisesRegex(ValueError, "nonmonotonic"):
            stream.take(1, 0.001)
        stream = t9._Stream()
        stream(NS(frame=2, raw_data=b"x"))
        with self.assertRaisesRegex(ValueError, "frame mismatch"):
            stream.take(1, 0.001)
        with self.assertRaises(TimeoutError):
            t9._Stream().take(1, 0.001)

    def test_deadline_exhaustion_stops_before_starting_another_leg(self):
        value = fixture_plan()
        api = API(value)
        server = Server(api)
        calls = 0

        def clock():
            nonlocal calls
            calls += 1
            return 0.0 if calls < 5 else 31.0

        result, payloads = t9._run_fixture_aba(api, server, value, clock=clock)
        self.assertEqual(result["status"], "HARNESS_FAIL")
        self.assertEqual(len([event for event in server.events if event[0] == "start"]), 1)
        self.assertFalse(result["runtime_acceptance"])
        self.assertTrue(result["legs"][0]["errors"])

    def test_cpu_process_supervisor_full_aba_and_descendant_cleanup(self):
        for mode in ("normal", "descendant"):
            with self.subTest(mode=mode):
                value = fixture_plan()
                server = ProcessServer(API(value), mode)
                result, payloads = t9._run_fixture_aba(server.api, server, value)
                checked = self.validate(result, payloads, value)
                self.assertEqual(checked["observed_outcome"], "HARNESS_PASS", checked["errors"])
                self.assertEqual(len(server.processes), 3)
                for process, row in zip(server.processes, result["legs"]):
                    self.assertTrue(process.record["reaped"])
                    self.assertTrue(process.record["group_absent"])
                    self.assertFalse(process._alive())
                    self.assertEqual(process.process.returncode, 0)
                    self.assertEqual(row["exits"]["server"], 0)
                    self.assertEqual(len(process.record["descendants"]), int(mode == "descendant"))
                    self.assertLessEqual(process.record["observed_limits"]["affinity_cpus"], 2)
                    self.assertEqual(process.record["observed_limits"]["core_bytes"], 0)
                for mutation in (
                    lambda evidence: evidence.update(stdout_hex=""),
                    lambda evidence: evidence.update(group_absent=False),
                    lambda evidence: evidence.update(server_exit=7),
                    lambda evidence: evidence.update(reaped=False),
                    lambda evidence: evidence.update(wall_seconds=None),
                    lambda evidence: evidence["observed_limits"].update(cpu_seconds=6),
                ):
                    forged = copy.deepcopy(result)
                    mutation(forged["legs"][0]["supervision"])
                    with self.assertRaises(ValueError):
                        self.validate(forged, payloads, value)

    def test_cpu_process_timeouts_crash_logs_and_raw_exits_cannot_pass(self):
        for mode in ("no-ready", "bad-ready", "exit7", "crash", "ignore-term", "log-overflow"):
            with self.subTest(mode=mode):
                value = fixture_plan()
                server = ProcessServer(API(value), mode)
                result, payloads = t9._run_fixture_aba(server.api, server, value)
                checked = self.validate(result, payloads, value)
                self.assertEqual(checked["observed_outcome"], "HARNESS_FAIL")
                process = server.processes[0]
                self.assertTrue(process.record["reaped"])
                self.assertTrue(process.record["group_absent"])
                self.assertFalse(process._alive())
                self.assertEqual(len(server.processes), 1)
                if mode == "exit7":
                    self.assertEqual(result["legs"][0]["exits"]["server"], 7)
                    self.assertIn(b"exit 7", bytes.fromhex(process.record["stderr_hex"]))
                elif mode == "crash":
                    self.assertEqual(result["legs"][0]["exits"]["server"], -9)
                    self.assertFalse(process.record["forced_kill"])
                elif mode == "ignore-term":
                    self.assertEqual(result["legs"][0]["exits"]["server"], -9)
                    self.assertEqual(result["legs"][0]["exits"]["stop"], 124)
                    self.assertTrue(process.record["forced_kill"])
                elif mode == "no-ready":
                    self.assertTrue(process.record["timed_out"])
                elif mode == "log-overflow":
                    self.assertTrue(process.record["stdout_truncated"])
                    self.assertEqual(len(bytes.fromhex(process.record["stdout_hex"])), supervisor.LOG_BYTES)
                forged = copy.deepcopy(result)
                forged["legs"][0]["status"] = "HARNESS_PASS"
                with self.assertRaises(ValueError):
                    self.validate(forged, payloads, value)

    def test_cpu_process_supervisor_limits_preserve_tighter_inheritance(self):
        recorded = []
        with mock.patch.object(supervisor.os, "sched_getaffinity", return_value={7}), \
                mock.patch.object(supervisor.os, "sched_setaffinity") as affinity, \
                mock.patch.object(supervisor.resource, "getrlimit", return_value=(0, 0)), \
                mock.patch.object(supervisor.resource, "setrlimit",
                                  side_effect=lambda kind, limits: recorded.append((kind, limits))):
            supervisor._cpu_limits()
        affinity.assert_called_once_with(0, [7])
        self.assertEqual(len(recorded), 4)
        self.assertTrue(all(limits == (0, 0) for _, limits in recorded))
        with self.assertRaisesRegex(ValueError, "unsupported"):
            supervisor._CPUFixtureSupervisor("/bin/sh")

    def test_review_p2_cleanup_interrupts_preserve_all_independent_tails(self):
        stages = ("stop", "destroy", "timeout", "restore", "restore-verify", "actors",
                  "cleanup-tail", "server-stop", "raw-exit", "evidence")
        for stage in stages:
            with self.subTest(stage=stage), ExitStack() as stack:
                stack.enter_context(mock.patch.object(subprocess, "Popen", side_effect=AssertionError("no process")))
                value = fixture_plan()
                api, calls = API(value), []
                server = Server(api)

                def interrupt_after(function):
                    def call(*args, **kwargs):
                        result = function(*args, **kwargs)
                        calls.append(stage)
                        raise KeyboardInterrupt("review " + stage)
                    return call

                if stage == "stop":
                    stack.enter_context(mock.patch.object(Actor, "stop", side_effect=KeyboardInterrupt("review stop")))
                elif stage == "destroy":
                    stack.enter_context(mock.patch.object(Actor, "destroy", autospec=True,
                                                          side_effect=interrupt_after(Actor.destroy)))
                elif stage == "timeout":
                    original = api.set_timeout
                    count = 0

                    def timeout(seconds):
                        nonlocal count
                        count += 1
                        if count > 1:
                            raise KeyboardInterrupt("review timeout")
                        return original(seconds)
                    stack.enter_context(mock.patch.object(api, "set_timeout", side_effect=timeout))
                elif stage == "restore":
                    original = World.apply_settings

                    def restore(world, settings, seconds):
                        result = original(world, settings, seconds)
                        if len(world.settings_applied) > 1:
                            raise KeyboardInterrupt("review restore")
                        return result
                    stack.enter_context(mock.patch.object(World, "apply_settings", restore))
                elif stage == "restore-verify":
                    original = World.get_settings
                    count = 0

                    def settings(world):
                        nonlocal count
                        count += 1
                        if count == 4:
                            raise KeyboardInterrupt("review restore-verify")
                        return original(world)
                    stack.enter_context(mock.patch.object(World, "get_settings", settings))
                elif stage == "actors":
                    stack.enter_context(mock.patch.object(World, "get_actors",
                                                          side_effect=KeyboardInterrupt("review actors")))
                elif stage == "cleanup-tail":
                    stack.enter_context(mock.patch.object(t9._CarlaAPIAdapter, "cleanup", autospec=True,
                                                          side_effect=interrupt_after(t9._CarlaAPIAdapter.cleanup)))
                elif stage == "server-stop":
                    stack.enter_context(mock.patch.object(server, "stop", side_effect=interrupt_after(server.stop)))
                elif stage == "raw-exit":
                    stack.enter_context(mock.patch.object(server, "raw_exit", side_effect=[
                        KeyboardInterrupt("review raw-exit"), -11]))
                else:
                    stack.enter_context(mock.patch.object(server, "evidence",
                                                          side_effect=KeyboardInterrupt("review evidence")))
                raw = stack.enter_context(mock.patch.object(server, "raw_exit", wraps=server.raw_exit))
                evidence = stack.enter_context(mock.patch.object(server, "evidence", wraps=server.evidence))
                result, payloads = t9._run_fixture_aba(api, server, value)
                self.assertEqual([row["status"] for row in result["legs"]], ["FAIL", "NOT_RUN", "NOT_RUN"])
                self.assertIn(("stop", "control"), server.events)
                raw.assert_called()
                evidence.assert_called_once()
                self.assertEqual(vars(api.world.settings), vars(api.world.original))
                self.assertTrue(all(actor.destroyed for actor in api.world.actors))
                checked = self.validate(result, payloads, value)
                self.assertEqual(checked["observed_outcome"], "HARNESS_FAIL")
                self.assertTrue(any(error["type"] == "KeyboardInterrupt" for error in checked["errors"]))
                if stage == "server-stop":
                    self.assertIsNone(result["legs"][0]["exits"]["stop"])
                if stage == "raw-exit":
                    self.assertIsNone(result["legs"][0]["exits"]["server"])
                    self.assertEqual(result["legs"][0]["supervision"]["server_exit"], -11)
                if stage == "evidence":
                    self.assertIsNone(result["legs"][0]["supervision"])

    def test_review_p2_settings_semantic_reseal_and_legal_none(self):
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("no process")):
            result, payloads, value, _, _ = self.run_fixture()
        self.assertIsNone(result["legs"][0]["original_settings"]["fixed_delta_seconds"])
        self.assertIsNone(result["legs"][0]["restored_settings"]["fixed_delta_seconds"])
        self.assertEqual(self.validate(result, payloads, value)["observed_outcome"], "HARNESS_PASS")
        for field, invalid in (("max_substeps", True), ("substepping", "not-a-bool"),
                               ("max_substep_delta_time", None), ("max_culling_distance", True),
                               ("deterministic_ragdolls", 0), ("max_substeps", 0)):
            for names in (("original_settings", "applied_settings", "restored_settings"),
                          ("original_settings",), ("applied_settings",), ("restored_settings",)):
                with self.subTest(field=field, names=names):
                    changed = copy.deepcopy(result)
                    for name in names:
                        changed["legs"][0][name][field] = invalid
                    with self.assertRaises(ValueError):
                        self.validate(changed, payloads, value)
        original = result["legs"][0]["original_settings"]
        for field, invalid in (("max_substep_delta_time", math.nan), ("tile_stream_distance", math.inf),
                               ("fixed_delta_seconds", -0.1), ("max_substeps", 1.0)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                t9._settings_map(original | {field: invalid})
        for changed in (dict(original, unexpected=True),
                        {key: item for key, item in original.items() if key != "spectator_as_ego"}):
            with self.assertRaises(ValueError):
                t9._settings_map(changed)
        for name in ("original_settings", "applied_settings", "restored_settings"):
            changed = copy.deepcopy(result)
            changed["legs"][0][name]["fixed_delta_seconds"] = 1.0
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.validate(changed, payloads, value)

    def test_review_p2_exited_leader_group_cleanup_ownership_and_deadline(self):
        for owned, expired, exit_code in ((True, False, 7), (True, False, 0),
                                         (False, False, 7), (True, True, 7)):
            with self.subTest(owned=owned, expired=expired, exit_code=exit_code):
                process = supervisor._CPUFixtureSupervisor("descendant")
                process.started = 0.0
                process.process = NS(pid=123456789, returncode=None, _waitpid_lock=threading.Lock(),
                                     stdout=io.BytesIO(), stderr=io.BytesIO())
                process.selector = mock.Mock()
                process.selector.select.return_value = []
                process.selector.get_map.return_value = {}
                process.record["pid"] = process.record["process_group"] = process.process.pid
                process.record["descendants"] = [987654321]
                process._owned_session = (process.process.pid,) * 3 if owned else None
                alive, signals = True, []
                clock = iter(index / 100 for index in range(1000))

                def signal_group(pid, number):
                    nonlocal alive
                    signals.append((pid, number))
                    if number == supervisor.signal.SIGKILL:
                        alive = False

                with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("no process")), \
                        mock.patch.object(process, "_peek_exit", return_value=exit_code), \
                        mock.patch.object(process, "_alive", side_effect=lambda: alive), \
                        mock.patch.object(supervisor.os, "getpgid", return_value=process.process.pid), \
                        mock.patch.object(supervisor.os, "getsid", return_value=process.process.pid), \
                        mock.patch.object(supervisor.os, "waitpid",
                                          return_value=(process.process.pid, exit_code << 8)), \
                        mock.patch.object(supervisor.time, "monotonic", side_effect=lambda: next(clock)), \
                        mock.patch.object(supervisor.os, "killpg", side_effect=signal_group):
                    code = process.stop(0.0 if expired else 0.75)
                self.assertEqual(code, 124)
                self.assertEqual(process.record["server_exit"], exit_code)
                self.assertTrue(process.record["reaped"])
                if owned and not expired:
                    self.assertEqual(signals, [(process.process.pid, supervisor.signal.SIGTERM),
                                               (process.process.pid, supervisor.signal.SIGKILL)])
                    self.assertTrue(process.record["group_absent"])
                else:
                    self.assertEqual(signals, [])
                    self.assertFalse(process.record["group_absent"])

    def test_fixed_descendant_is_independently_bounded_and_parent_reaps_it(self):
        process = supervisor._CPUFixtureSupervisor("descendant")
        process.start()
        try:
            process.wait_ready(time.monotonic() + supervisor.READY_SECONDS)
            time.sleep(supervisor.DESCENDANT_SECONDS + 0.1)
        finally:
            process.stop(time.monotonic() + supervisor.STOP_SECONDS)
        self.assertEqual(process.raw_exit(), 0)
        self.assertTrue(process.record["reaped"])
        self.assertTrue(process.record["group_absent"])
        self.assertFalse(process._alive())
        lines = bytes.fromhex(process.record["stdout_hex"]).splitlines()
        reaped = [json.loads(line) for line in lines if b"T9_CPU_DESCENDANT_REAPED" in line]
        self.assertEqual(len(reaped), 1)
        self.assertEqual(reaped[0]["pid"], process.record["descendants"][0])
        self.assertEqual(reaped[0]["status"], 0)

    def test_supervisor_r1_internal_drain_and_signal_failures_preserve_tails(self):
        failures = ("drain", "signal", "wait", "final-wait", "reap", "group-final",
                    "stdout-log", "stdout-close", "stderr-close", "selector-close",
                    "kill-signal", "revoke-after-term", "late-drain")
        for failure in failures:
            with self.subTest(failure=failure):
                value = no_process_supervisor()
                value.logs["stdout"].extend(b"retained stdout\n")
                value.logs["stderr"].extend(b"retained stderr\n")
                state, signals = {"exit": None, "alive": True, "offset": 0.0,
                                  "peeks": 0, "after_kill": 0}, []
                clock = itertools.count(step=0.01)

                def send(pid, number):
                    signals.append((pid, number))
                    if failure in ("signal", "revoke-after-term") and number == supervisor.signal.SIGTERM:
                        if failure == "revoke-after-term":
                            value._owned_session = None
                        raise PermissionError(errno.EPERM, "inside stop TERM")
                    if number == supervisor.signal.SIGKILL:
                        if failure == "kill-signal":
                            raise PermissionError(errno.EPERM, "inside stop KILL")
                        state.update(exit=7 if failure == "wait" else -9, alive=False)

                def peek():
                    state["peeks"] += 1
                    if failure == "wait" and state["peeks"] == 2:
                        raise KeyboardInterrupt("inside stop wait")
                    if state["exit"] is not None:
                        state["after_kill"] += 1
                        if failure == "final-wait" and state["after_kill"] == 2:
                            raise KeyboardInterrupt("inside stop final wait")
                        value._observe_wait(state["exit"])
                    return state["exit"]

                def drain(seconds):
                    if failure in ("drain", "late-drain"):
                        if failure == "late-drain":
                            state["offset"] = 1.0
                        raise KeyboardInterrupt("inside stop drain")

                def waitpid(*args):
                    if failure == "reap":
                        raise PermissionError(errno.EPERM, "inside stop waitpid")
                    if state["exit"] is None:
                        return 0, 0
                    return value.process.pid, 9 if state["exit"] < 0 else state["exit"] << 8

                def alive():
                    if failure == "group-final" and value.record["reaped"]:
                        raise PermissionError(errno.EPERM, "inside stop final group probe")
                    return state["alive"]

                class FaultyStream(io.BytesIO):
                    def close(self):
                        raise KeyboardInterrupt("inside stop stream close")

                class FaultyLog:
                    def __bytes__(self):
                        raise KeyboardInterrupt("inside stop log snapshot")

                if failure in ("stdout-close", "stderr-close"):
                    setattr(value.process, failure.split("-")[0], FaultyStream())
                if failure == "stdout-log":
                    value.logs["stdout"] = FaultyLog()
                if failure == "selector-close":
                    value.selector.close.side_effect = KeyboardInterrupt("inside stop selector close")
                caught = None
                with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("no process")), \
                        mock.patch.object(value, "_peek_exit", side_effect=peek), \
                        mock.patch.object(value, "_alive", side_effect=alive) as group_probe, \
                        mock.patch.object(value, "_drain", side_effect=drain) as drain_call, \
                        mock.patch.object(supervisor.os, "getpgid", return_value=value.process.pid), \
                        mock.patch.object(supervisor.os, "getsid", return_value=value.process.pid), \
                        mock.patch.object(supervisor.os, "killpg", side_effect=send), \
                        mock.patch.object(supervisor.os, "waitpid", side_effect=waitpid) as reap_call, \
                        mock.patch.object(supervisor.time, "monotonic",
                                          side_effect=lambda: next(clock) + state["offset"]), \
                        mock.patch.object(supervisor.time, "sleep"):
                    try:
                        code = value.stop(0.75)
                    except (Exception, KeyboardInterrupt) as error:
                        caught = error
                self.assertIsNone(caught, repr(caught))
                self.assertEqual(code, 124)
                expected = [(value.process.pid, supervisor.signal.SIGTERM)]
                if failure not in ("revoke-after-term", "late-drain"):
                    expected.append((value.process.pid, supervisor.signal.SIGKILL))
                self.assertEqual(signals, expected)
                self.assertEqual(value.record["server_exit"], state["exit"])
                self.assertEqual(value.record["reaped"], state["exit"] is not None and failure != "reap")
                self.assertEqual(value.record["group_absent"], not state["alive"] and failure != "group-final")
                self.assertEqual(reap_call.call_count, 1)
                self.assertGreaterEqual(group_probe.call_count, 3)
                value.selector.close.assert_called_once()
                self.assertTrue(value.record["errors"])
                self.assertEqual(value.record["stderr_hex"], b"retained stderr\n".hex())
                if failure != "stdout-log":
                    self.assertEqual(value.record["stdout_hex"], b"retained stdout\n".hex())
                for name in ("stdout", "stderr"):
                    stream = getattr(value.process, name)
                    self.assertEqual(stream.closed, failure != name + "-close")
                    if not stream.closed:
                        io.BytesIO.close(stream)
                if failure in ("drain", "late-drain"):
                    self.assertEqual(drain_call.call_count, 1)
                if failure in ("kill-signal", "revoke-after-term", "late-drain"):
                    self.assertFalse(value.record["forced_kill"])

    def test_supervisor_r2_real_popen_echild_never_becomes_raw_zero(self):
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("no process")):
            probe = echild_popen(123456789)
            self.assertEqual(probe.poll(), 0)  # Actual stdlib ECHILD fallback, not a fake zero.
            for observed in (None, 7, -9):
                with self.subTest(observed=observed):
                    value = no_process_supervisor("normal")
                    value.process = echild_popen(value.process.pid)
                    clock = itertools.count(step=0.01)
                    if observed is not None:
                        status = NS(si_status=abs(observed), si_code=(
                            os.CLD_EXITED if observed >= 0 else os.CLD_KILLED))
                        with mock.patch.object(supervisor.os, "waitid", return_value=status):
                            self.assertEqual(value._peek_exit(), observed)
                    with mock.patch.object(supervisor.os, "waitid", side_effect=ChildProcessError(
                            errno.ECHILD, "external reap fixture")), \
                            mock.patch.object(value, "_alive", return_value=False), \
                            mock.patch.object(supervisor.os, "killpg") as send, \
                            mock.patch.object(supervisor.time, "monotonic", side_effect=lambda: next(clock)), \
                            mock.patch.object(supervisor.time, "sleep"):
                        code = value.stop(0.75)
                        self.assertEqual(value.raw_exit(), observed)
                    send.assert_not_called()
                    self.assertEqual(code, 124)
                    self.assertEqual(value.record["server_exit"], observed)
                    self.assertFalse(value.record["reaped"])
                    self.assertTrue(value.record["group_absent"])
                    self.assertTrue(value.record["wait_ownership_lost"])
                    value.process.poll.assert_not_called()
                    self.assertEqual(value.process.poll(), 0)
                    self.assertEqual(value.raw_exit(), observed)
                    self.assertEqual(value.record["server_exit"], observed)
                    result, payloads, plan, _, _ = self.run_fixture()
                    result["legs"][0].update(
                        status="FAIL", supervision=value.evidence(), errors=copy.deepcopy(value.record["errors"]),
                        exits={"start": 0, "stop": 124, "server": observed, "client": 0})
                    result["legs"][1:] = [t9._leg_record(*row) for row in t9.ORDER[1:]]
                    result["status"] = "HARNESS_FAIL"
                    result["comparison"] = t9._comparison(result["legs"])
                    payloads = {key: raw for key, raw in payloads.items() if key.startswith("A1.")}
                    self.assertEqual(self.validate(result, payloads, plan)["observed_outcome"], "HARNESS_FAIL")
                    for field, forged in (("reaped", True), ("stop_exit", 0)):
                        changed = copy.deepcopy(result)
                        changed["legs"][0]["supervision"][field] = forged
                        if field == "stop_exit":
                            changed["legs"][0]["exits"]["stop"] = 0
                        with self.assertRaises(ValueError):
                            self.validate(changed, payloads, plan)


if __name__ == "__main__":
    unittest.main()
