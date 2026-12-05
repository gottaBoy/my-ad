#!/usr/bin/env python3
"""T9.1 preparation and bounded recorded evidence checks; runtime is PAUSED.

Importing this module and the default CLI only construct a plan in memory.
The private fixture runner exercises the actual API call sequence with an
explicitly supplied fake; it cannot produce runtime or GPU acceptance.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import queue
import re
import struct
import sys
import time


SCHEMA = 1
PROFILE = "carla-t9-acceptance-preparation-v1"
ORDER = (("A1", "control"), ("B", "treatment"), ("A2", "control"))
T8_ITEMS = tuple("T8." + str(index) for index in range(1, 9))
STEP = 0.05
WARMUP, MEASURED = 2, 4
WIDTH, HEIGHT = 320, 240
RPC_SECONDS, LEG_SECONDS, TOTAL_SECONDS = 1.0, 8.0, 30.0
MAX_JSON, MAX_PAYLOAD, MAX_FILES = 1024**2, 8 * 1024**2, 24
MAX_LIDAR = 64 * 1024
SETTINGS = ("synchronous_mode", "fixed_delta_seconds", "no_rendering_mode",
            "substepping", "max_substep_delta_time", "max_substeps", "max_culling_distance",
            "deterministic_ragdolls", "tile_stream_distance", "actor_active_distance", "spectator_as_ego")
API_SOURCE_AUDIT = {
    "commit": "f6cbc59bc678e441ee5e48c549ac210d2707d969",
    "root": "PythonAPI/carla/src",
    "scope": "source signatures/defaults only; compiled wheel/server version and ABI unverified",
    "files": {
        "Client.cpp": {"bytes": 10865, "sha256": "f08b5f0ff42cc2d9adc441eeda3a3d400f8e3c02f3f5602f69122fc122416aa0"},
        "World.cpp": {"bytes": 19808, "sha256": "f36ad56877f999dd7475c2a5232f8245385005c43d4ec59540b274da907f2453"},
        "Actor.cpp": {"bytes": 14125, "sha256": "db491e3081ed76769be8e6f6eed40238f97cb5a237c8c646e1e1af0d3453aa05"},
        "Sensor.cpp": {"bytes": 2158, "sha256": "1cbc3d51117b3a7ce5155c811c199b4f10033e889339978c619ff85e7398d5c4"},
        "SensorData.cpp": {"bytes": 21997, "sha256": "e20e42673625010d985029435a953c5ec932bd14fa4856735c506ea83b6c6240"},
        "Control.cpp": {"bytes": 22513, "sha256": "3cb3195acd7adb113fde8ea39b4aaaa3fc7eb37b26fce14410dff68a9eb61c94"},
        "Geometry.cpp": {"bytes": 15077, "sha256": "09dafa4465544ad5179af028ed43e32c56babb9b069daf14ffe10d9ed8f19ec3"},
    },
}
ATTRIBUTES = {
    "camera": {"image_size_x": "320", "image_size_y": "240", "fov": "90",
               "sensor_tick": "0", "enable_postprocess_effects": "false"},
    "lidar": {"channels": "16", "range": "50", "points_per_second": "32000",
              "rotation_frequency": "20", "upper_fov": "10", "lower_fov": "-30",
              "sensor_tick": "0", "noise_stddev": "0", "dropoff_general_rate": "0"},
}
CONTROL = {"throttle": 0.25, "steer": 0.0, "brake": 0.0,
           "hand_brake": False, "reverse": False, "manual_gear_shift": False, "gear": 0}
OPEN_BINDINGS = (
    "Reviewed current source/patch/tool/private-UBT/ELF control and treatment cohort",
    "T7 final-link host revalidation; current FINAL_LINK_PASS_PARTIAL is insufficient",
    "T7 full-action and source-to-binary binding, currently UNKNOWN/false",
    "T8.2 bootstrap eager caller, raw getters and library subclass lifetime",
    "T8.3 external references and full target resource closure",
    "T8.4 complete initialization/replacement and failure policies",
    "T8.5 transitive callback/log/allocator wait graph and effective macros",
    "T8.8 corrected DSO marker, unique UE provider, actual ABI/export/dependencies",
    "Private-UBT metadata normal-close leaf replacement repair and independent review",
    "Exact CARLA client/server API version and reviewed API source identities",
    "Unread Map/Blueprint/WorldSnapshot bindings, raw wire layout, sensor attributes and coordinate semantics",
    "Exact map/OpenDRIVE/assets, vehicle blueprint and spawn transform",
    "Runtime libraries, data, effective macro/ABI identities for both variants",
    "Exclusive world ownership and reviewed finite server start/stop supervisor",
    "Separate concrete server/GPU resource budget and explicit user runtime resumption",
    "Full T9.2 traffic/weather/pedestrian/collision/depth/semantic/instance/other sensors",
)
# Only a future reviewed source change may install exact recorded evidence pins.
# JSON, environment values and fixture parameters cannot populate this binding.
RECORDED_REVIEW = None


def require(condition, reason):
    if not condition:
        raise ValueError("T9_INCOMPLETE: " + reason)


def same(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return set(left) == set(right) and all(same(left[key], right[key]) for key in left)
    if type(left) is list:
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
    return left == right


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def identity(data):
    require(type(data) is bytes, "identity requires bytes")
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key " + key)
        result[key] = value
    return result


def _constant(value):
    raise ValueError("T9_INCOMPLETE: nonfinite JSON " + value)


def decode(data):
    require(type(data) is bytes and 0 < len(data) <= MAX_JSON, "JSON byte bound")
    value = json.loads(data, object_pairs_hook=_pairs, parse_constant=_constant)
    # Also rejects exponent overflow (1e999), not just NaN/Infinity tokens.
    encoded(value)
    return value


def _fields(value, names, label):
    require(type(value) is dict and set(value) == set(names), label + " fields")


def _number(value, label, minimum=None):
    require(type(value) in (float, int) and math.isfinite(value), label + " finite number")
    require(minimum is None or value >= minimum, label + " minimum")
    return value


def _integer(value, label, minimum=0):
    require(type(value) is int and value >= minimum, label + " integer")
    return value


def _identity(value, *, allow_empty=False):
    _fields(value, ("bytes", "sha256"), "identity")
    _integer(value["bytes"], "identity bytes", 0 if allow_empty else 1)
    require(type(value["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", value["sha256"]),
            "identity SHA256")


def plan():
    """No files, environment, platform probes, imports or endpoint access."""
    return {
        "schema_version": SCHEMA, "profile": PROFILE, "status": "PLAN_ONLY",
        "runtime_state": "PAUSED", "runtime_acceptance": False, "gpu_proof": False,
        "api_source_audit": copy.deepcopy(API_SOURCE_AUDIT),
        "schedule": [{"leg": leg, "variant": variant} for leg, variant in ORDER],
        "scenario": {
            "map": None, "opendrive": None, "vehicle": None, "spawn": None,
            "api_version": None, "api_sources": None, "cohort": None,
            "endpoint": {"host": "127.0.0.1", "port": 2000, "worker_threads": 1},
            "exclusive_world": None, "load_map": False, "weather_mutation": False,
            "warmup_ticks": WARMUP, "measured_ticks": MEASURED, "fixed_delta_seconds": STEP,
            "control": copy.deepcopy(CONTROL), "sensor_attributes": copy.deepcopy(ATTRIBUTES),
            "sensor_mount": {"x": 0.0, "y": 0.0, "z": 2.5,
                             "pitch": 0.0, "yaw": 0.0, "roll": 0.0},
            "coordinates": "CARLA left-handed x-forward y-right z-up; sensor-local XYZI",
        },
        "limits": {
            "cpu_fixture": {"affinity_cpus": 2, "address_space_bytes": 1024**3,
                            "core_bytes": 0, "cpu_seconds": 20, "wall_seconds": 45,
                            "file_bytes": 16 * 1024**2, "preserve_tighter_inheritance": True},
            "orchestrator_total_seconds": TOTAL_SECONDS, "leg_seconds": LEG_SECONDS,
            "rpc_and_sensor_seconds": RPC_SECONDS, "cleanup_seconds": 2.0,
            "payload_bytes": MAX_PAYLOAD, "payload_files": MAX_FILES, "result_bytes": MAX_JSON,
            "actual_server_budget": None,
        },
        "cleanup": ["stop every owned sensor", "destroy owned actors in reverse creation order",
                    "restore exact captured world settings and verify",
                    "stop owned server and retain original start/stop/server/client exits",
                    "record remaining actors and cleanup failures; never upgrade a failed leg"],
        "supervisor": {"actual_server_binding": None, "actual_process_tree_watchdog": None,
                       "cpu_fixture_only": "fixed isolated Python child; no arbitrary command/path",
                       "readiness_seconds": 0.75, "graceful_stop_seconds": 0.15,
                       "stop_seconds": 0.75, "stdout_bytes": 8192, "stderr_bytes": 8192,
                       "child_cpu_seconds": 5, "child_file_bytes": 4 * 1024**2},
        "comparisons": ["same frozen scenario/source/tool/client/ABI/data across A/B/A",
                        "A1 and A2 identical control ELF/macros; B reviewed treatment ELF/macros",
                        "strict tick/frame/time alignment and raw sensor/pose/control evidence",
                        "metrics are observations; no performance/equivalence claim from four ticks"],
        "unresolved_bindings": list(OPEN_BINDINGS),
    }


def execution_refusal():
    raise ValueError("T9_RUNTIME_PAUSED: every execution request is refused; "
                     "configuration, environment, serialized READY and fixtures grant no authority")


def assess_prerequisites(t7=None, t8=None, reviewed=None):
    """Inspect recorded declarations without treating them as host revalidation.

    `reviewed` is an externally pinned in-memory review record, never CLI input.
    Even a matching record does not lift PAUSED or the current T7 partial scope.
    """
    blockers = ["RUNTIME_PAUSED"]
    if reviewed is None:
        blockers.append("NO_REVIEWED_FIXED_COHORT")
    else:
        require(type(reviewed) is dict and set(reviewed) == {"t7", "t8", "cohort"},
                "review record shape")
        for name, value in (("t7", t7), ("t8", t8)):
            require(value is not None and same(identity(encoded(value)), reviewed[name]),
                    name + " external review identity mismatch")
        cohort = reviewed["cohort"]
        _validate_cohort(cohort)
    if type(t7) is not dict:
        blockers.append("MISSING_T7_LINK_EVIDENCE")
    else:
        require(type(t7.get("schema_version")) is int and t7["schema_version"] == 1
                and t7.get("profile") == "ue-gbh-compile-link-20261205",
                "T7 schema/profile")
        require(t7.get("status") == "FINAL_LINK_PASS_PARTIAL"
                and type(t7.get("exit")) is int and t7["exit"] == 0
                and t7.get("thread_start_linkage") == "RESOLVED_FINAL_LINK",
                "T7 status/raw exit/thread linkage")
        require(type(t7.get("elf")) is dict and type(t7["elf"].get("machine")) is int
                and t7["elf"]["machine"] == 183, "T7 AArch64 ELF")
        require(t7.get("source_to_binary") == "UNKNOWN"
                and t7.get("full_action_binding") is False, "T7 partial scope was forged")
        for key in ("compile_proof", "private_tool"):
            _identity(t7.get(key))
        require(type(t7.get("products")) is dict and set(t7["products"]) == {
            "final.rsp", "final.map", "final.elf", "final.stdout", "final.stderr", "exit.json"},
            "T7 fixed products")
        for name, value in t7["products"].items():
            _identity(value, allow_empty=name in ("final.stdout", "final.stderr"))
        blockers += ["T7_SOURCE_TO_BINARY_UNKNOWN", "T7_FULL_ACTION_UNBOUND",
                     "T7_REQUIRES_EXISTING_HOST_REVALIDATOR"]
    # T8 currently has reviewed prose reports, not a canonical READY JSON schema.
    # A user-supplied mapping cannot turn those reports into machine authority.
    blockers += ["T8_REVIEWED_SAME_COHORT_BINDING_REQUIRED:" + item for item in T8_ITEMS]
    if t8 is not None:
        require(type(t8) is dict and set(t8) == set(T8_ITEMS), "T8 fixed item set")
        for item in T8_ITEMS:
            _identity(t8[item])
    return {"status": "BLOCKED", "ready": False, "blockers": blockers}


def _validate_cohort(value):
    _fields(value, ("source", "tool", "client", "api_sources", "abi", "dso", "data",
                    "control", "treatment"), "cohort")
    for name in ("source", "tool", "client", "api_sources", "abi", "dso", "data"):
        _identity(value[name])
    for name in ("control", "treatment"):
        _fields(value[name], ("elf", "machine", "macros"), name)
        _identity(value[name]["elf"])
        _identity(value[name]["macros"])
        require(type(value[name]["machine"]) is int and value[name]["machine"] == 183,
                name + " AArch64")
    require(value["control"] != value["treatment"], "treatment must have a distinct reviewed identity")


def _bound_fixture_plan(value):
    base = plan()
    expected = copy.deepcopy(base)
    for key in ("map", "opendrive", "vehicle", "spawn", "api_version", "api_sources",
                "cohort", "exclusive_world"):
        expected["scenario"][key] = value["scenario"][key]
    require(same(value, expected), "only fixed unresolved scenario bindings may be supplied internally")
    scenario = value["scenario"]
    require(scenario["exclusive_world"] is True, "exclusive tick owner")
    for name in ("map", "vehicle", "api_version"):
        require(type(scenario[name]) is str and 0 < len(scenario[name]) <= 256,
                name + " exact binding")
    _identity(scenario["opendrive"])
    _identity(scenario["api_sources"])
    _validate_cohort(scenario["cohort"])
    require(same(scenario["api_sources"], scenario["cohort"]["api_sources"]),
            "API source/cohort mismatch")
    _pose(scenario["spawn"])


def _pose(value):
    _fields(value, ("x", "y", "z", "pitch", "yaw", "roll"), "pose")
    for name, number in value.items():
        _number(number, "pose " + name)
    return value


def _transform(value):
    return _pose({name: float(getattr(value.location, name)) for name in ("x", "y", "z")} |
                 {name: float(getattr(value.rotation, name)) for name in ("pitch", "yaw", "roll")})


def _api_transform(api, value):
    return api.Transform(api.Location(**{key: value[key] for key in ("x", "y", "z")}),
                         api.Rotation(**{key: value[key] for key in ("pitch", "yaw", "roll")}))


def _settings(value):
    return _settings_map({name: getattr(value, name) for name in SETTINGS})


def _settings_map(result):
    _fields(result, SETTINGS, "settings")
    for name in ("synchronous_mode", "no_rendering_mode", "substepping",
                 "deterministic_ragdolls", "spectator_as_ego"):
        require(type(result[name]) is bool, "settings " + name)
    for name in ("fixed_delta_seconds", "max_substep_delta_time", "max_culling_distance",
                 "tile_stream_distance", "actor_active_distance"):
        if name != "fixed_delta_seconds" or result[name] is not None:
            _number(result[name], "settings " + name, 0)
    _integer(result["max_substeps"], "max_substeps", 1)
    delta = result["fixed_delta_seconds"]
    if delta is not None:
        require(delta > 0, "fixed_delta_seconds must be positive or None")
        require(not result["substepping"]
                or result["max_substep_delta_time"] * result["max_substeps"] >= delta,
                "settings physics substep capacity")
    return result


def _snapshot(value, previous=None, tick=None):
    result = {"frame": value.frame, "timestamp_frame": value.timestamp.frame,
              "elapsed": value.timestamp.elapsed_seconds, "delta": value.timestamp.delta_seconds}
    return _validate_snapshot(result, previous, tick)


def _validate_snapshot(value, previous=None, tick=None):
    _fields(value, ("frame", "timestamp_frame", "elapsed", "delta"), "snapshot")
    _integer(value["frame"], "world frame")
    require(type(value["timestamp_frame"]) is int and value["timestamp_frame"] == value["frame"],
            "timestamp frame")
    _number(value["elapsed"], "world elapsed", 0)
    _number(value["delta"], "world delta", 0)
    if tick is not None:
        require(type(tick) is int and tick == value["frame"], "returned tick frame")
    if previous is not None:
        require(value["frame"] == previous["frame"] + 1, "nonconsecutive input/result frames")
        require(value["elapsed"] > previous["elapsed"]
                and abs(value["elapsed"] - previous["elapsed"] - STEP) < 1e-6
                and abs(value["delta"] - STEP) < 1e-6, "nonmonotonic/fixed world time")
    return value


class _Stream:
    """Bound callbacks by count; reject stale, duplicate and future packets."""

    def __init__(self):
        self.queue = queue.Queue(maxsize=WARMUP + MEASURED)
        self.failure = None
        self.last_frame = None
        self.closed = False

    def __call__(self, packet):
        if self.closed:
            return
        try:
            _integer(packet.frame, "callback frame")
            require(self.last_frame is None or packet.frame > self.last_frame,
                    "nonmonotonic sensor input")
            require(len(packet.raw_data) <= WIDTH * HEIGHT * 4, "callback raw byte bound")
            self.last_frame = packet.frame
            self.queue.put_nowait(packet)
        except Exception as error:
            self.failure = error

    def take(self, frame, seconds):
        if self.failure is not None:
            raise self.failure
        try:
            packet = self.queue.get(timeout=seconds)
        except queue.Empty as error:
            raise TimeoutError("sensor timeout at frame " + str(frame)) from error
        if self.failure is not None:
            raise self.failure
        require(packet.frame == frame, "sensor/world frame mismatch")
        return packet


def _sensor_metrics(name, raw, sample):
    require(type(raw) is bytes, "raw sensor bytes")
    if name == "camera":
        require(sample["width"] == WIDTH and sample["height"] == HEIGHT
                and type(sample["width"]) is int and type(sample["height"]) is int,
                "camera shape")
        require(len(raw) == WIDTH * HEIGHT * 4, "truncated BGRA")
        require(any(min(raw[channel::4]) != max(raw[channel::4]) for channel in range(3)),
                "spatially constant RGB")
        return {"bytes": len(raw), "points": None}
    require(0 < len(raw) <= MAX_LIDAR and len(raw) % 16 == 0, "truncated/empty XYZI")
    radius = 0.0
    for point in struct.iter_unpack("<ffff", raw):
        require(all(math.isfinite(value) for value in point), "nonfinite LiDAR XYZI")
        require(0 <= point[3] <= 1, "LiDAR intensity range")
        radius = max(radius, math.sqrt(sum(value * value for value in point[:3])))
    require(0 < radius <= 50.01, "LiDAR range")
    return {"bytes": len(raw), "points": len(raw) // 16}


class _CarlaAPIAdapter:
    """CARLA call sequence, never imported or connected by the public entry.

    Exact target API source/version remains a mandatory plan binding. The API
    object is supplied only by the private CPU fixture wrapper in this revision.
    No Traffic Manager, map loading or unsupported sensor capability is assumed.
    """

    def __init__(self, api, scenario, leg, payloads, clock, deadline):
        self.api, self.scenario, self.leg, self.payloads = api, scenario, leg, payloads
        self.clock, self.deadline = clock, deadline
        self.client = self.world = self.original = None
        self.owned, self.streams = [], {}
        self.settings_attempted = False

    def remaining(self):
        remaining = self.deadline - self.clock()
        require(remaining > 0, "leg deadline")
        return min(RPC_SECONDS, remaining)

    def run(self, record):
        scenario = self.scenario
        self.client = self.api.Client("127.0.0.1", 2000, worker_threads=1)
        self.client.set_timeout(self.remaining())
        versions = {"client": self.client.get_client_version(),
                    "server": self.client.get_server_version()}
        record["versions"] = versions
        require(versions["client"] == versions["server"] == scenario["api_version"],
                "frozen client/server API version")
        self.world = self.client.get_world()
        actual_map = self.world.get_map()
        record["map"] = actual_map.name
        require(record["map"] == scenario["map"], "frozen map identity")
        record["opendrive"] = identity(actual_map.to_opendrive().encode())
        require(same(record["opendrive"], scenario["opendrive"]), "OpenDRIVE/data identity")
        self.original = self.world.get_settings()
        desired = self.world.get_settings()
        require(desired is not self.original, "independent settings snapshots")
        record["original_settings"] = _settings(self.original)
        require(not desired.substepping
                or desired.max_substep_delta_time * desired.max_substeps >= STEP,
                "physics substep capacity")
        desired.synchronous_mode, desired.fixed_delta_seconds = True, STEP
        desired.no_rendering_mode = False
        record["applied_settings"] = _settings(desired)
        self.settings_attempted = True
        self.world.apply_settings(desired, self.remaining())
        require(same(_settings(self.world.get_settings()), record["applied_settings"]),
                "settings not applied")
        library = self.world.get_blueprint_library()
        vehicle = self.world.spawn_actor(library.find(scenario["vehicle"]),
                                         _api_transform(self.api, scenario["spawn"]))
        require(vehicle is not None, "vehicle spawn failed")
        self.owned.append(vehicle)
        record["owned_ids"].append(vehicle.id)
        for name, type_id in (("camera", "sensor.camera.rgb"), ("lidar", "sensor.lidar.ray_cast")):
            blueprint = library.find(type_id)
            require(blueprint.id == type_id, "exact sensor blueprint")
            for attribute, value in ATTRIBUTES[name].items():
                require(blueprint.has_attribute(attribute), "unsupported sensor attribute " + attribute)
                blueprint.set_attribute(attribute, value)
            sensor = self.world.spawn_actor(blueprint, _api_transform(self.api, scenario["sensor_mount"]),
                                           attach_to=vehicle)
            require(sensor is not None, "sensor spawn failed")
            self.owned.append(sensor)
            record["owned_ids"].append(sensor.id)
            stream = self.streams[name] = _Stream()
            sensor.listen(stream)
        previous = record["baseline"] = _snapshot(self.world.get_snapshot())
        record["initial_pose"] = _transform(vehicle.get_transform())
        for index in range(WARMUP + MEASURED):
            control = copy.deepcopy(CONTROL)
            entry = {"input_frame": previous["frame"], "control": control}
            record["inputs"].append(entry)
            vehicle.apply_control(self.api.VehicleControl(**control))
            frame = self.world.tick(self.remaining())
            current = _snapshot(self.world.get_snapshot(), previous, frame)
            record["frames"].append(current)
            previous = current
            pose = _transform(vehicle.get_transform())
            record["poses"].append({"frame": frame, "pose": pose})
            for name, stream in self.streams.items():
                packet = stream.take(frame, self.remaining())
                require(abs(_number(packet.timestamp, "sensor timestamp") - current["elapsed"]) < 1e-6,
                        "sensor/world time mismatch")
                sensor_pose = _transform(packet.transform)
                require(all(abs(sensor_pose[key] - pose[key]) < 1e-4
                            for key in ("pitch", "yaw", "roll")), "sensor/vehicle rotation mismatch")
                # This adapter only checks zero rotations; an actual map/pose
                # remains unbound and needs a reviewed coordinate transform.
                require(all(abs(pose[key]) < 1e-6 for key in ("pitch", "yaw", "roll")),
                        "nonzero vehicle rotation outside fixed scenario")
                require(all(abs(sensor_pose[key] - pose[key] - scenario["sensor_mount"][key]) < 1e-4
                            for key in ("x", "y", "z")), "sensor/vehicle coordinates")
                raw = bytes(packet.raw_data)
                shape = {"width": packet.width, "height": packet.height} if name == "camera" else {
                    "width": None, "height": None}
                _sensor_metrics(name, raw, shape)
                if index < WARMUP:
                    continue
                key = self.leg + "." + name + "." + str(index - WARMUP)
                require(key not in self.payloads and len(self.payloads) < MAX_FILES, "payload count")
                require(sum(map(len, self.payloads.values())) + len(raw) <= MAX_PAYLOAD, "payload byte bound")
                self.payloads[key] = raw
                record["samples"].append({
                    "sensor": name, "key": key, "frame": frame, "timestamp": packet.timestamp,
                    "identity": identity(raw), "pose": sensor_pose, **shape,
                })
        final = record["poses"][-1]["pose"]
        require(math.dist([record["initial_pose"][key] for key in ("x", "y", "z")],
                          [final[key] for key in ("x", "y", "z")]) > 0.001,
                "controlled vehicle did not move")

    def cleanup(self, record, deadline):
        # Each call is attempted independently, including after a prior failure.
        for stream in self.streams.values():
            stream.closed = True
        if self.client is not None:
            try:
                self.client.set_timeout(max(0.001, min(RPC_SECONDS, deadline - self.clock())))
            except (Exception, KeyboardInterrupt) as error:
                record["errors"].append(_error("cleanup-timeout", error))
        for actor in reversed(self.owned):
            if actor in self.owned[1:]:
                _cleanup_call(record, "stop", actor.id, actor.stop)
            _cleanup_call(record, "destroy", actor.id, lambda actor=actor: actor.destroy(), truth=True)
        if self.world is not None and self.settings_attempted:
            _cleanup_call(record, "restore-settings", None,
                          lambda: self.world.apply_settings(self.original, RPC_SECONDS))
            try:
                record["restored_settings"] = _settings(self.world.get_settings())
                require(same(record["restored_settings"], record["original_settings"]), "restore mismatch")
            except (Exception, KeyboardInterrupt) as error:
                record["errors"].append(_error("restore-verify", error))
        if self.world is not None:
            try:
                record["remaining_owned_ids"] = [
                    actor.id for actor in self.world.get_actors()
                    if actor.id in record["owned_ids"]]
                require(not record["remaining_owned_ids"], "owned actors remain")
            except (Exception, KeyboardInterrupt) as error:
                record["errors"].append(_error("cleanup-actors", error))
        if self.clock() > deadline:
            record["errors"].append(_error("cleanup-deadline", TimeoutError("cleanup deadline")))


def _error(stage, error):
    return {"stage": stage, "type": type(error).__name__, "message": str(error)[:2048]}


def _cleanup_call(record, action, actor_id, function, truth=False):
    event = {"action": action, "actor_id": actor_id, "ok": False, "error": None}
    record["cleanup"].append(event)
    try:
        value = function()
        require(not truth or value is True, action + " did not confirm success")
        event["ok"] = True
    except (Exception, KeyboardInterrupt) as error:
        event["error"] = _error(action, error)
        record["errors"].append(event["error"])


def _leg_record(leg, variant):
    return {
        "leg": leg, "variant": variant, "status": "NOT_RUN",
        "exits": {"start": None, "server": None, "stop": None, "client": None},
        "server_identity": None, "versions": None, "map": None, "opendrive": None,
        "supervision": None,
        "original_settings": None, "applied_settings": None, "restored_settings": None,
        "baseline": None, "initial_pose": None, "inputs": [], "frames": [], "poses": [],
        "samples": [], "owned_ids": [], "remaining_owned_ids": None,
        "cleanup": [], "errors": [], "wall_seconds": None,
    }


def _comparison(records):
    rows = []
    for record in records:
        distance = None
        if record["initial_pose"] is not None and record["poses"]:
            distance = math.dist([record["initial_pose"][key] for key in ("x", "y", "z")],
                                 [record["poses"][-1]["pose"][key] for key in ("x", "y", "z")])
        rows.append({"leg": record["leg"], "variant": record["variant"], "status": record["status"],
                     "frames": len(record["frames"]), "samples": len(record["samples"]),
                     "travelled_meters": distance, "wall_seconds": record["wall_seconds"]})
    return {"scope": "observations only; no performance or GPU conclusion", "rows": rows}


def _run_fixture_aba(api, server, bound_plan, *, clock=time.monotonic):
    """Finite CPU-only kernel. `server` is a faithful fixture, never a command.

    No public entry calls this function. Its origin and acceptance flags are
    unconditional and cannot be changed by the injected objects or bound plan.
    """
    _bound_fixture_plan(bound_plan)
    payloads, records = {}, []
    start, cpu_start, failed = clock(), time.process_time(), False
    for leg, variant in ORDER:
        record = _leg_record(leg, variant)
        records.append(record)
        if failed:
            continue
        begun = clock()
        deadline = min(start + TOTAL_SECONDS, begun + LEG_SECONDS)
        adapter = _CarlaAPIAdapter(api, bound_plan["scenario"], leg, payloads, clock, deadline)
        start_attempted = False
        try:
            require(clock() < deadline, "total deadline")
            start_attempted = True
            record["exits"]["start"] = server.start(variant, deadline)
            require(type(record["exits"]["start"]) is int and record["exits"]["start"] == 0,
                    "server start exit")
            server.wait_ready(deadline)
            record["server_identity"] = server.identity()
            require(same(record["server_identity"], bound_plan["scenario"]["cohort"][variant]),
                    "server ELF/macro identity mismatch")
            adapter.run(record)
            record["exits"]["client"] = 0
        except (Exception, KeyboardInterrupt) as error:
            record["exits"]["client"] = 130 if isinstance(error, KeyboardInterrupt) else 1
            record["errors"].append(_error("client-or-start", error))
        finally:
            try:
                adapter.cleanup(record, min(start + TOTAL_SECONDS, clock() + 2.0))
            except (Exception, KeyboardInterrupt) as error:
                record["errors"].append(_error("client-cleanup", error))
            if start_attempted:
                try:
                    record["exits"]["stop"] = server.stop(min(start + TOTAL_SECONDS, clock() + 2.0))
                except (Exception, KeyboardInterrupt) as error:
                    record["errors"].append(_error("server-stop", error))
                try:
                    record["exits"]["server"] = server.raw_exit()
                except (Exception, KeyboardInterrupt) as error:
                    record["errors"].append(_error("server-raw-exit", error))
                try:
                    record["supervision"] = server.evidence()
                    for error in record["supervision"].get("errors", []):
                        record["errors"].append(error)
                except (Exception, KeyboardInterrupt) as error:
                    record["errors"].append(_error("server-supervision", error))
            for name, value in record["exits"].items():
                if type(value) is not int or value != 0:
                    record["errors"].append(_error("exit-" + name, ValueError("raw exit " + repr(value))))
            record["wall_seconds"] = clock() - begun
            if record["wall_seconds"] > LEG_SECONDS:
                record["errors"].append(_error("leg-deadline", TimeoutError("leg wall budget")))
            record["status"] = "FAIL" if record["errors"] else "HARNESS_PASS"
            failed = bool(record["errors"])
    result = {
        "schema_version": SCHEMA, "profile": PROFILE, "origin": "CPU_FIXTURE",
        "plan_identity": identity(encoded(bound_plan)),
        "cohort": copy.deepcopy(bound_plan["scenario"]["cohort"]),
        "status": "HARNESS_FAIL" if failed else "HARNESS_PASS",
        "runtime_acceptance": False, "gpu_proof": False,
        "legs": records, "wall_seconds": clock() - start,
        "cpu_seconds": time.process_time() - cpu_start, "comparison": _comparison(records),
    }
    require(len(encoded(result)) <= MAX_JSON, "result byte bound")
    return result, payloads


def validate_result(data, payloads, bound_plan, expected_identity, *, expected_origin="CPU_FIXTURE"):
    """Validate an independently pinned recording, never grant execution.

    The caller must retain `expected_identity` outside the recording. A digest
    stored beside attacker-edited JSON is not a trusted expected identity.
    """
    _identity(expected_identity)
    require(same(identity(data), expected_identity), "external result hash mismatch")
    result = decode(data)
    _bound_fixture_plan(bound_plan)
    _fields(result, ("schema_version", "profile", "origin", "plan_identity", "cohort", "status",
                     "runtime_acceptance", "gpu_proof", "legs", "wall_seconds", "cpu_seconds", "comparison"),
            "result")
    require(type(result["schema_version"]) is int and result["schema_version"] == SCHEMA
            and result["profile"] == PROFILE, "result schema/profile")
    require(expected_origin in ("CPU_FIXTURE", "CARLA_RECORDED")
            and result["origin"] == expected_origin and result["runtime_acceptance"] is False
            and result["gpu_proof"] is False, "synthetic evidence cannot become GPU results")
    require(same(result["plan_identity"], identity(encoded(bound_plan))), "stale/changed plan identity")
    require(same(result["cohort"], bound_plan["scenario"]["cohort"]), "source/tool/ABI/DSO/data cohort mismatch")
    require(type(payloads) is dict and len(payloads) <= MAX_FILES, "payload set")
    require(all(type(value) is bytes for value in payloads.values())
            and sum(map(len, payloads.values())) <= MAX_PAYLOAD, "payload byte bound")
    require(type(result["legs"]) is list and len(result["legs"]) == 3, "finite A/B/A result")
    used, failed = set(), False
    for (leg, variant), record in zip(ORDER, result["legs"]):
        _fields(record, _leg_record(leg, variant), "leg")
        require(record["leg"] == leg and record["variant"] == variant, "A/B/A order")
        require(type(record["errors"]) is list and type(record["cleanup"]) is list, "failure facts")
        if failed:
            require(same(record, _leg_record(leg, variant)), "failed leg must stop later legs")
            continue
        require(record["status"] in ("HARNESS_PASS", "FAIL"), "executed leg status")
        for name, value in record["exits"].items():
            require(name in ("start", "server", "stop", "client")
                    and (value is None or type(value) is int), "raw exit type")
        _fields(record["exits"], ("start", "server", "stop", "client"), "raw exits")
        for error in record["errors"]:
            _fields(error, ("stage", "type", "message"), "error")
            require(all(type(value) is str and len(value) <= 2048 for value in error.values()), "error facts")
        for event in record["cleanup"]:
            _fields(event, ("action", "actor_id", "ok", "error"), "cleanup event")
            require(type(event["ok"]) is bool, "cleanup confirmation")
        _number(record["wall_seconds"], "leg wall", 0)
        require(record["wall_seconds"] <= TOTAL_SECONDS, "leg outer wall")
        _validate_supervision(record, expected_origin)
        for name in ("original_settings", "applied_settings", "restored_settings"):
            if record[name] is not None:
                _settings_map(record[name])
        # Partial failures retain and validate every frame/payload actually present.
        _validate_frames(record, bound_plan["scenario"], payloads, used)
        all_zero = all(type(value) is int and value == 0 for value in record["exits"].values())
        if record["status"] == "FAIL":
            require(record["errors"] and result["status"] == "HARNESS_FAIL", "failure facts cannot be removed")
            failed = True
            continue
        require(not record["errors"] and all_zero and record["wall_seconds"] <= LEG_SECONDS,
                "fake pass after failure/timeout/raw exit")
        require(same(record["server_identity"], result["cohort"][variant]), "server identity mismatch")
        require(record["versions"] == {"client": bound_plan["scenario"]["api_version"],
                                       "server": bound_plan["scenario"]["api_version"]}, "version binding")
        require(record["map"] == bound_plan["scenario"]["map"]
                and same(record["opendrive"], bound_plan["scenario"]["opendrive"]), "map/data binding")
        require(len(record["frames"]) == WARMUP + MEASURED
                and len(record["samples"]) == MEASURED * 2, "missing/truncated successful frames")
        require(type(record["owned_ids"]) is list and len(record["owned_ids"]) == 3
                and len(set(record["owned_ids"])) == 3
                and all(type(value) is int and value > 0 for value in record["owned_ids"]), "owned actors")
        require(record["remaining_owned_ids"] == [], "cleanup left actors")
        expected_cleanup = [("stop", record["owned_ids"][2]), ("destroy", record["owned_ids"][2]),
                            ("stop", record["owned_ids"][1]), ("destroy", record["owned_ids"][1]),
                            ("destroy", record["owned_ids"][0]), ("restore-settings", None)]
        require([(event["action"], event["actor_id"]) for event in record["cleanup"]] == expected_cleanup
                and all(event["ok"] is True and event["error"] is None for event in record["cleanup"]),
                "cleanup order/confirmation")
        require(same(record["restored_settings"], record["original_settings"]), "settings restoration")
        desired = copy.deepcopy(_settings_map(record["original_settings"]))
        _settings_map(record["applied_settings"])
        _settings_map(record["restored_settings"])
        desired.update(synchronous_mode=True, fixed_delta_seconds=STEP, no_rendering_mode=False)
        require(same(desired, record["applied_settings"]), "fixed synchronous settings")
        _pose(record["initial_pose"])
        require(math.dist([record["initial_pose"][key] for key in ("x", "y", "z")],
                          [record["poses"][-1]["pose"][key] for key in ("x", "y", "z")]) > 0.001,
                "missing controlled motion")
    require(set(payloads) == used, "missing or unreferenced payload")
    require(result["status"] == ("HARNESS_FAIL" if failed else "HARNESS_PASS"), "result status")
    _number(result["wall_seconds"], "total wall", 0)
    require(result["wall_seconds"] <= TOTAL_SECONDS, "total wall budget")
    require(result["wall_seconds"] + 1e-6 >= sum(record["wall_seconds"] or 0 for record in result["legs"]),
            "total wall inconsistent with legs")
    _number(result["cpu_seconds"], "fixture CPU seconds", 0)
    require(result["cpu_seconds"] <= bound_plan["limits"]["cpu_fixture"]["cpu_seconds"],
            "CPU evidence budget")
    require(same(result["comparison"], _comparison(result["legs"])), "derived A/B/A metrics mismatch")
    return {"status": "RECORDED_" + expected_origin + "_VALID", "observed_outcome": result["status"],
            "runtime_acceptance": False, "gpu_proof": False, "ready": False,
            "raw_exits": [record["exits"] for record in result["legs"]],
            "errors": [error for record in result["legs"] for error in record["errors"]]}


def _validate_supervision(record, origin):
    value = record["supervision"]
    failed_stages = {error["stage"] for error in record["errors"]} if record["status"] == "FAIL" else set()
    if value is None:
        require(origin == "CPU_FIXTURE" and "server-supervision" in failed_stages,
                "missing process supervision facts")
        return
    require(type(value) is dict, "missing process supervision facts")
    if value.get("kind") == "IN_MEMORY_CPU_FIXTURE":
        _fields(value, ("kind", "server_exit"), "in-memory fixture supervision")
        require(origin == "CPU_FIXTURE" and (same(value["server_exit"], record["exits"]["server"])
                or record["exits"]["server"] is None and "server-raw-exit" in failed_stages),
                "in-memory fixtures cannot become real process evidence")
        return
    _fields(value, ("schema_version", "kind", "mode", "pid", "process_group", "descendants",
                    "start_exit", "stop_exit", "server_exit", "ready", "timed_out", "forced_kill",
                    "reaped", "group_absent", "wait_ownership_lost", "stdout_hex", "stderr_hex", "stdout_truncated",
                    "stderr_truncated", "observed_limits", "limits", "errors", "events", "wall_seconds"),
            "process supervision")
    require(origin == "CPU_FIXTURE" and type(value["schema_version"]) is int
            and value["schema_version"] == 1 and value["kind"] == "CPU_PROCESS_FIXTURE",
            "CPU process evidence origin/schema")
    require(value["mode"] in ("normal", "no-ready", "bad-ready", "exit7", "crash",
                              "ignore-term", "log-overflow", "descendant"), "fixed CPU process mode")
    for name in ("start", "stop", "server"):
        stage = {"start": "client-or-start", "stop": "server-stop", "server": "server-raw-exit"}[name]
        require(same(value[name + "_exit"], record["exits"][name])
                or record["exits"][name] is None and stage in failed_stages, "supervisor raw exit mismatch")
    if value["pid"] is not None:
        _integer(value["pid"], "owned process PID", 1)
        require(type(value["process_group"]) is int and value["process_group"] == value["pid"],
                "owned process session/group")
    require(type(value["descendants"]) is list and len(value["descendants"]) <= 1
            and all(type(pid) is int and pid > 0 and pid != value["pid"] for pid in value["descendants"]),
            "bounded owned descendant set")
    for name in ("ready", "timed_out", "forced_kill", "reaped", "group_absent",
                 "wait_ownership_lost", "stdout_truncated", "stderr_truncated"):
        require(type(value[name]) is bool, "supervision " + name)
    logs = {}
    for name in ("stdout", "stderr"):
        raw = value[name + "_hex"]
        require(type(raw) is str and len(raw) <= 16384, "raw process log bound")
        logs[name] = bytes.fromhex(raw)
        require(logs[name].hex() == raw, "raw process log encoding")
    limits = {"affinity_cpus": 2, "address_space_bytes": 1024**3, "core_bytes": 0,
              "cpu_seconds": 5, "file_bytes": 4 * 1024**2}
    require(same(value["limits"], limits), "fixed CPU process limits")
    observed = value["observed_limits"]
    if observed is not None:
        _fields(observed, limits, "observed CPU process limits")
        require(all(type(observed[name]) is int and 0 <= observed[name] <= maximum
                    for name, maximum in limits.items()) and observed["affinity_cpus"] >= 1,
                "preserve tighter inherited process limits")
    require(type(value["events"]) is list and len(value["events"]) <= 16
            and all(event in ("spawn", "ready", "term", "kill", "reaped", "reap-unconfirmed",
                              "group-absent", "group-unconfirmed") for event in value["events"]),
            "process event bound")
    require(type(value["errors"]) is list and len(value["errors"]) <= 16, "supervisor failure facts")
    for error in value["errors"]:
        require(error in record["errors"], "supervisor failure facts were removed")
    require(not value["reaped"] or type(value["server_exit"]) is int, "own reap needs raw wait status")
    if value["wait_ownership_lost"]:
        require(not value["reaped"] and value["stop_exit"] != 0 and value["errors"],
                "lost wait ownership cannot certify reap or stop")
    if value["ready"]:
        line = logs["stdout"].split(b"\n", 1)
        require(len(line) == 2 and 0 < len(line[0]) <= 1024, "raw readiness line missing/truncated")
        ready = decode(line[0])
        _fields(ready, ("kind", "version", "pid", "child", "limits"), "raw readiness")
        require(ready["kind"] == "T9_CPU_FIXTURE_READY" and type(ready["version"]) is int
                and ready["version"] == 1 and type(ready["pid"]) is int
                and ready["pid"] == value["pid"] and same(ready["limits"], observed),
                "raw readiness identity/limits mismatch")
        require(value["descendants"] == ([] if ready["child"] is None else [ready["child"]])
                and (ready["child"] is None or value["mode"] == "descendant"), "raw descendant identity")
    if value["forced_kill"]:
        require(value["timed_out"] and "kill" in value["events"] and value["errors"],
                "forced kill facts")
    if value["stop_exit"] == 0:
        require(value["reaped"] and value["group_absent"] and not value["forced_kill"]
                and not value["wait_ownership_lost"]
                and not any(error["stage"].startswith("stop-") for error in value["errors"]),
                "successful stop cleanup facts")
    if value["wall_seconds"] is not None:
        _number(value["wall_seconds"], "process wall", 0)
    if record["status"] == "HARNESS_PASS":
        require(value["ready"] and value["reaped"] and value["group_absent"]
                and not any(value[name] for name in ("timed_out", "forced_kill",
                                                   "stdout_truncated", "stderr_truncated"))
                and not value["errors"] and observed is not None
                and value["wall_seconds"] is not None and value["wall_seconds"] <= LEG_SECONDS,
                "fake pass after process failure")


def _read_recording(directory, reviewed):
    """Read only a fixed externally pinned result/payload set, without a walk.

    There is no command-line root or serialized authority. The internal directory
    argument exists for temporary CPU tests of the bounded no-follow reader.
    """
    import os
    from pathlib import Path
    import stat

    _fields(reviewed, ("plan", "result_identity", "payload_identities", "origin"), "recorded review")
    _bound_fixture_plan(reviewed["plan"])
    _identity(reviewed["result_identity"])
    require(reviewed["result_identity"]["bytes"] <= MAX_JSON, "recorded result bound")
    require(reviewed["origin"] in ("CPU_FIXTURE", "CARLA_RECORDED"), "reviewed evidence origin")
    rows = reviewed["payload_identities"]
    require(type(rows) is dict and len(rows) <= MAX_FILES, "reviewed payload count")
    total = 0
    for key, descriptor in rows.items():
        require(type(key) is str and re.fullmatch(r"(A1|B|A2)\.(camera|lidar)\.[0-3]", key),
                "fixed recorded payload name")
        _identity(descriptor)
        total += descriptor["bytes"]
        require(total <= MAX_PAYLOAD, "reviewed combined payload bound")
    path = Path(directory)
    require(path.is_absolute() and ".." not in path.parts, "fixed absolute recording root")
    descriptors = []
    metadata = {}
    try:
        parent = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
        descriptors.append(parent)
        for part in path.parts[1:]:
            parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            descriptors.append(parent)
        root = parent

        def stamp(value):
            return (value.st_dev, value.st_ino, value.st_mode, value.st_uid, value.st_nlink,
                    value.st_size, value.st_mtime_ns, value.st_ctime_ns)

        def read(name, expected):
            descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
            try:
                before = os.fstat(descriptor)
                require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                        and before.st_uid == os.geteuid() and before.st_size == expected["bytes"],
                        "recorded regular owned single-link file/size")
                raw = bytearray()
                while len(raw) <= expected["bytes"]:
                    block = os.read(descriptor, min(64 * 1024, expected["bytes"] + 1 - len(raw)))
                    if not block:
                        break
                    raw.extend(block)
                require(stamp(before) == stamp(os.fstat(descriptor)), "recorded file changed during read")
                data = bytes(raw)
                require(same(identity(data), expected), "recorded file hash mismatch")
                metadata[name] = stamp(before)
                return data
            finally:
                os.close(descriptor)

        data = read("result.json", reviewed["result_identity"])
        payloads = {key: read(key + ".raw", expected) for key, expected in sorted(rows.items())}
        verified = validate_result(data, payloads, reviewed["plan"], reviewed["result_identity"],
                                   expected_origin=reviewed["origin"])
        for name, before in metadata.items():
            require(stamp(os.stat(name, dir_fd=root, follow_symlinks=False)) == before,
                    "recorded leaf changed after validation")
        for index, (descriptor, component) in enumerate(zip(descriptors, path.parts[1:])):
            child = os.stat(component, dir_fd=descriptor, follow_symlinks=False)
            next_descriptor = descriptors[index + 1]
            require(stamp(child) == stamp(os.fstat(next_descriptor)), "recorded parent replaced")
        return verified
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _validate_frames(record, scenario, payloads, used):
    require(type(record["frames"]) is list and len(record["frames"]) <= WARMUP + MEASURED,
            "bounded frame list")
    require(type(record["inputs"]) is list and type(record["poses"]) is list
            and len(record["frames"]) <= len(record["inputs"]) <= len(record["frames"]) + 1
            and len(record["poses"]) <= len(record["frames"]), "input/frame/pose counts")
    previous = record["baseline"]
    if previous is not None:
        _validate_snapshot(previous)
    frames, poses = {}, {}
    for index, current in enumerate(record["frames"]):
        require(previous is not None, "missing baseline")
        _fields(record["inputs"][index], ("input_frame", "control"), "input")
        require(type(record["inputs"][index]["input_frame"]) is int
                and record["inputs"][index]["input_frame"] == previous["frame"]
                and same(record["inputs"][index]["control"], CONTROL), "input control/frame mismatch")
        _validate_snapshot(current, previous)
        frames[current["frame"]] = current
        previous = current
    if len(record["inputs"]) > len(record["frames"]):
        pending = record["inputs"][-1]
        require(previous is not None and same(pending, {"input_frame": previous["frame"],
                                                       "control": CONTROL}), "failed pending input")
    for index, entry in enumerate(record["poses"]):
        _fields(entry, ("frame", "pose"), "actor pose")
        require(type(entry["frame"]) is int and entry["frame"] == record["frames"][index]["frame"],
                "actor pose frame")
        poses[entry["frame"]] = _pose(entry["pose"])
    require(type(record["samples"]) is list and len(record["samples"]) <= MEASURED * 2, "sample count")
    seen = set()
    for sample in record["samples"]:
        _fields(sample, ("sensor", "key", "frame", "timestamp", "identity", "pose", "width", "height"),
                "sensor sample")
        name, frame, key = sample["sensor"], sample["frame"], sample["key"]
        require(name in ("camera", "lidar") and type(frame) is int and frame in frames and frame in poses,
                "sensor frame binding")
        index = frame - record["baseline"]["frame"] - WARMUP - 1
        require(0 <= index < MEASURED and key == record["leg"] + "." + name + "." + str(index),
                "fixed payload name/frame")
        require((name, frame) not in seen and key not in used and key in payloads, "duplicate/missing sample")
        seen.add((name, frame))
        used.add(key)
        _number(sample["timestamp"], "recorded sensor time", 0)
        require(abs(sample["timestamp"] - frames[frame]["elapsed"]) < 1e-6, "recorded sensor timestamp")
        _identity(sample["identity"])
        require(same(sample["identity"], identity(payloads[key])), "raw sensor hash mismatch")
        _sensor_metrics(name, payloads[key], sample)
        sensor_pose, actor_pose = _pose(sample["pose"]), poses[frame]
        require(all(abs(actor_pose[key]) < 1e-6 for key in ("pitch", "yaw", "roll")),
                "unsupported rotated scenario")
        require(all(abs(sensor_pose[key] - actor_pose[key] - scenario["sensor_mount"][key]) < 1e-4
                    for key in ("x", "y", "z"))
                and all(abs(sensor_pose[key] - actor_pose[key]) < 1e-4
                        for key in ("pitch", "yaw", "roll")), "recorded sensor coordinates")
        if name == "lidar":
            require(sample["width"] is None and sample["height"] is None, "LiDAR shape fields")
    if record["status"] == "HARNESS_PASS":
        require(len(record["inputs"]) == len(record["frames"]) == len(record["poses"]),
                "successful input/pose coverage")
        expected = {(name, frame["frame"]) for frame in record["frames"][WARMUP:]
                    for name in ("camera", "lidar")}
        require(seen == expected, "successful sensor coverage")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--execute", action="store_true")
    actions.add_argument("--validate-recorded", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.execute:
            execution_refusal()
        if args.validate_recorded:
            require(RECORDED_REVIEW is not None,
                    "no reviewed fixed recorded cohort/pins; no files opened and readiness remains BLOCKED")
            from pathlib import Path
            directory = Path(__file__).resolve().parents[2] / "artifacts/carla/runtime-acceptance-t9/recorded"
            print(encoded(_read_recording(directory, RECORDED_REVIEW)).decode(), end="")
            return 0
        print(encoded(plan()).decode(), end="")
        return 0
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
