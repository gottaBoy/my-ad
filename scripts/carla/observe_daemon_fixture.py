"""Fixed P/F preparation protocol. Only synthetic, in-memory transport runs.

There is deliberately no local process, filesystem, socket, environment discovery,
or live authorization implementation. A JSON receipt never grants that authority.
"""

from dataclasses import dataclass, replace
import datetime
import hashlib
import re

import daemon_semantics_fixture as fixture


_LIVE_REVIEW_PIN = None
ROOT = "/home/my/workspace/autodrive/my-ad/artifacts/carla-daemon-semantics"
A = "57dd6fd42950900d245ca908258f75488dcda1d777fdecb18c51bdeaa44290c8"
C = "7f6ad43dc488137cc4b3576d7156093395a86ad8a7a6ea3f4656158860efa630"
D = "659d92fecdcbfbf4524971ad00d77aa6efb4d488b12dc34ee5048c06497c9570"
IMAGE = "sha256:" + C
FILES = ("/usr/bin/dockerd", "/usr/bin/docker",
         "/var/lib/dpkg/info/docker-ce.md5sums",
         "/var/lib/dpkg/info/docker-ce-cli.md5sums")
FILE_CAPS = (128 << 20, 64 << 20, 1 << 20, 1 << 20)
NOT_ATTEMPTED = "CREATE_NOT_ATTEMPTED"
REJECTED = "CREATE_REJECTED_NO_EFFECT"
OWNED = "CREATE_OWNED_FULL_ID"
UNKNOWN = "CREATE_UNKNOWN"
P_SLOTS = ("P1", "P2", "P3", "P4", "P5")
F_SLOTS = tuple("F" + str(i) for i in range(1, 15))
REMOVED_ENV = ("DOCKER_CONFIG", "DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_TLS",
               "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH", "DOCKER_CUSTOM_HEADERS",
               "DOCKER_DEFAULT_PLATFORM")
FIXED_ENV = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C", "TZ": "UTC",
             "DOCKER_API_VERSION": "1.53"}
POLICY = {
    "HOME_home_CODEX_HOME": "PRESERVE_VALUE_AND_PRESENCE",
    "AS_soft_hard": "PRESERVE_ENTRY_NO_NEW_CAP",
    "CPU": "PER_PROCESS_NOT_AGGREGATE_OR_DAEMON",
    "affinity_max_cpus": 2, "core_bytes": 0, "file_bytes": 16 << 20,
    "daemon_limits": "UNCHANGED",
}
PERMISSIONS = {"live_authorized": False, "capture_authorized": False,
               "build_authorized": False, "production_authorized": False}
VERSION_FORMAT = "{{json .}}"
INFO_FORMAT = ('{"DockerRootDir":{{json .DockerRootDir}},'
               '"Driver":{{json .Driver}},"DriverStatus":{{json .DriverStatus}}}')
DPKG_FORMAT = "${Package}\t${Version}\t${Architecture}\t${Status}\n"


class PreparationError(ValueError):
    pass


class PausedError(RuntimeError):
    pass


def need(condition, message):
    if not condition:
        raise PreparationError(message)


def canonical(value):
    return fixture._json(value)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(raw, limit):
    try:
        return fixture._load_json(raw, limit)
    except fixture.FixtureError as exc:
        raise PreparationError(str(exc)) from exc


def integer(value, maximum=fixture.MAX_INT):
    need(type(value) is int and 0 <= value <= maximum, "integer")
    return value


def exact(actual, expected, label):
    need(canonical(actual) == canonical(expected), label)


def hex_digest(value, length=64):
    need(type(value) is str and re.fullmatch("[0-9a-f]{%d}" % length, value),
         "digest")
    return value


def _wire_structure(value, *, embedded_depth=0):
    """Bound Python structures before JSON; retain the frozen reader's domain."""
    nodes = chars = 0

    def visit(item, depth):
        nonlocal nodes, chars
        nodes += 1
        need(nodes <= 4096 and depth <= 20, "wire structure bound")
        if item is None or type(item) is bool:
            return
        if type(item) is int:
            need(-fixture.MAX_INT <= item <= fixture.MAX_INT, "wire integer range")
        elif type(item) is str:
            chars += len(item)
            need(chars <= 65536, "wire string bound")
        elif type(item) in (list, tuple):
            need(len(item) <= 128, "wire list bound")
            for child in item:
                visit(child, depth + 1)
        elif type(item) is dict:
            need(len(item) <= 128, "wire object bound")
            for key, child in item.items():
                need(type(key) is str and len(key) <= 128, "wire key")
                visit(key, depth + 1)
                visit(child, depth + 1)
        else:
            raise PreparationError("wire value type")
    visit(value, embedded_depth)


def _environment_size(mapping, max_entries=128):
    need(type(mapping) is dict and len(mapping) <= max_entries, "environment mapping")
    chars = 0
    encoded = 2 + max(0, len(mapping) - 1)
    for key, value in mapping.items():
        need(type(key) is str and type(value) is str, "environment strings")
        # No concatenation or serialization until both necessary bounds hold.
        need(len(key) <= 65536 and len(value) <= 65536, "environment string length")
        chars += len(key) + len(value)
        need(chars <= 65536, "environment total characters")
        encoded += 5  # Two quoted strings and one colon.
        for text in (key, value):
            for char in text:
                code = ord(char)
                need(code != 0, "environment NUL")
                encoded += (2 if char in '"\\\b\f\n\r\t' else
                            1 if 32 <= code < 127 else 6 if code <= 65535 else 12)
                need(encoded <= 65536, "environment encoded bound")
    return encoded


def environment(inherited):
    encoded = _environment_size(inherited)
    need(len(canonical(inherited)) == encoded, "environment encoding")
    result = {k: v for k, v in inherited.items()
              if k not in REMOVED_ENV and not k.startswith("LD_")}
    result.update(FIXED_ENV)
    encoded = _environment_size(result, 128 + len(FIXED_ENV))
    need(len(canonical(result)) == encoded, "filtered environment encoding")
    return result


def as_entry(value):
    need(type(value) in (tuple, list) and len(value) == 2, "entry AS pair")
    for item in value:
        need(item is None or type(item) is int and 0 <= item <= fixture.MAX_INT,
             "entry AS wire range")
    need(value[1] is None or value[0] is not None and value[0] <= value[1], "AS order")
    return list(value)


@dataclass(frozen=True)
class Context:
    run: str

    def __post_init__(self):
        need(type(self.run) is str and re.fullmatch(
            r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}", self.run), "fixed owned run")
        try:
            datetime.datetime(int(self.run[:4]), int(self.run[4:6]), int(self.run[6:8]),
                              int(self.run[9:11]), int(self.run[11:13]), int(self.run[13:15]))
        except ValueError as exc:
            raise PreparationError("run date") from exc

    def directory(self, phase):
        need(phase in ("P", "F"), "phase")
        return ROOT + ("/provenance-" if phase == "P" else "/fixture-") + self.run

    def config(self, phase):
        return self.directory(phase) + "/cli-config"

    @property
    def archive(self):
        return ROOT + "/offline-" + A + "/fixture.tar"

    @property
    def name(self):
        return "carla-daemon-semantics-" + self.run

    @property
    def labels(self):
        return {"com.carla.fixture.run": self.run, "com.carla.fixture.archive": A,
                "com.carla.fixture.image": IMAGE, "com.carla.fixture.owner": "1000"}


def command(context, phase, slot, container_id=None):
    """Only this fixed table creates argv; no caller command/path is accepted."""
    need(type(context) is Context, "Context")
    need(phase in ("P", "F"), "phase")
    need(slot in (P_SLOTS if phase == "P" else F_SLOTS), "slot/phase")
    if slot in ("P1", "P5", "F1", "F14"):
        return ["/usr/bin/systemctl", "show", "docker.service",
                "--property=MainPID", "--value"]
    if slot == "P4":
        return ["/usr/bin/dpkg-query", "--show", "--showformat=" + DPKG_FORMAT,
                "docker-ce", "docker-ce-cli"]
    base = ["/usr/bin/docker", "--config", context.config(phase),
            "--host=unix:///var/run/docker.sock"]
    if slot in ("P2", "F2"):
        return base + ["version", "--format", VERSION_FORMAT]
    if slot in ("P3", "F3"):
        return base + ["info", "--format", INFO_FORMAT]
    if slot in ("F4", "F6", "F12"):
        return base + ["image", "inspect", IMAGE]
    if slot == "F5":
        return base + ["image", "load", "--input", context.archive, "--quiet"]
    if slot == "F7":
        args = ["container", "create", "--pull=never", "--platform=linux/arm64",
                "--runtime=runc", "--user=1000:1000", "--workdir=/", "--read-only",
                "--network=none", "--ipc=none", "--cgroupns=private", "--cap-drop=ALL",
                "--security-opt=no-new-privileges", "--restart=no", "--no-healthcheck",
                "--log-driver=none", "--pids-limit=16", "--memory=67108864",
                "--memory-swap=67108864", "--cpus=2", "--ulimit=core=0:0",
                "--ulimit=fsize=16777216:16777216", "--name", context.name]
        for key, value in sorted(context.labels.items()):
            args.extend(["--label", key + "=" + value])
        return base + args + [IMAGE]
    if slot == "F13":
        return base + ["image", "rm", IMAGE]
    need(type(container_id) is str and re.fullmatch(r"[0-9a-f]{64}", container_id),
         "owned full ID")
    return base + ["container", "rm" if slot == "F11" else "inspect", container_id]


@dataclass(frozen=True)
class Result:
    stdout: bytes = b""
    stderr: bytes = b""
    returncode: object = None
    complete: bool = True
    timed_out: bool = False
    truncated: bool = False
    exception: object = None
    duration_ms: int = 1
    samples: tuple = ()
    observed_stdout: object = None
    observed_stderr: object = None


@dataclass(frozen=True)
class Event:
    key: str
    result: Result
    request: object = None


class SyntheticIO:
    """Finite in-memory fake transport/reader seam, never a local adapter."""

    def __init__(self, events):
        need(type(events) in (tuple, list) and len(events) <= 100, "event bound")
        self.events = {}
        self.calls = []
        self.pending = None
        for event in events:
            need(type(event) is Event, "Event")
            need(type(event.key) is str and event.key in _keys(), "fixed event key")
            need(event.key not in self.events, "duplicate event")
            need(type(event.result) is Result, "Result")
            _result_record(event.result, _cap(event.key))
            if event.request is not None:
                _wire_structure(event.request, embedded_depth=3)
            self.events[event.key] = event

    def admit_phase(self, phase, context, entry_as):
        """Reserve the whole finite script, including base64 and failure tails."""
        need(not self.calls, "fresh synthetic script")
        keys = _phase_keys(phase)
        need(set(self.events).issubset(keys), "script phase")
        wrapper = {"schema": "carla-daemon-synthetic-raw-v1", "origin": "SYNTHETIC",
                   "phase": phase, "run": context.run, "events": []}
        raw_bound = len(canonical(wrapper))
        observed_totals = {"stdout": 0, "stderr": 0}
        for key in sorted(keys):
            event = self.events.get(key, Event(key, Result(
                complete=False, exception="MissingEvidence", duration_ms=0)))
            record = _result_record(event.result, _cap(key))
            for stream in observed_totals:
                count = record[stream]["observed_bytes"]
                need(count <= fixture.MAX_INT - observed_totals[stream],
                     "phase " + stream + " observed counter before dispatch")
                observed_totals[stream] += count
            row = {
                "key": key, "request": _request_bound(context, phase, key),
                "start_ms": fixture.MAX_INT, "deadline_ms": fixture.MAX_INT,
                "end_ms": fixture.MAX_INT, "result": record,
                "environment_policy": POLICY, "entry_as": entry_as,
            }
            raw_bound += len(canonical(row)) + 1
        # Non-Info receipt fields have fixed schemas/widths and fit this reserve.
        # Large, possibly escaped DriverStatus is the only variable projection.
        info_event = self.events.get("C:P3")
        if info_event is not None:
            try:
                projection = _info(info_event.result.stdout[:65536])
            except PreparationError:
                projection = None
            if projection is not None:
                need(len(canonical(projection)) <= 32768, "receipt projection capacity")
        need(raw_bound + 65536 <= (4 << 20 if phase == "P" else 8 << 20),
             "phase capacity before dispatch")

    def exchange(self, key, request, deadline_ms, env, entry_as):
        need(key in _keys() and key not in self.calls, "duplicate/foreign operation")
        self.calls.append(key)
        event = self.events.get(key, Event(key, Result(
            complete=False, exception="MissingEvidence", duration_ms=0)))
        if event.request is not None:
            exact(request, event.request, "raw request/argv mismatch")
        self.pending = event.result
        if event.result.exception == "KeyboardInterrupt":
            raise KeyboardInterrupt
        if event.result.exception == "OSError":
            raise OSError("synthetic")
        return event.result


class PausedLocalAdapter:
    def exchange(self, *args, **kwargs):
        # No pin value, JSON, environment or CLI option enables this definition.
        raise PausedError("PAUSED: local transport/reader has no reviewed implementation")


def execute(*args, **kwargs):
    raise PausedError("PAUSED: live review pin is None; no live execution entry")


def _keys():
    return (set("C:" + slot for slot in P_SLOTS + F_SLOTS)
            | {"R:setup", "R:source_begin", "R:source_end",
               "R:packet_before", "R:packet_after", "R:manifest0", "R:manifest1"}
            | {"H:" + phase + ":" + str(i) for phase in ("before", "after")
               for i in range(13)})


def _readers(phase):
    shared = ("setup", "source_begin", "source_end", "manifest0", "manifest1")
    return shared + (("packet_before", "packet_after") if phase == "F" else ())


def _phase_keys(phase):
    return ({"C:" + slot for slot in (P_SLOTS if phase == "P" else F_SLOTS)}
            | {"R:" + name for name in _readers(phase)}
            | ({"H:" + part + ":" + str(i) for part in ("before", "after")
                for i in range(13)} if phase == "F" else set()))


def _reader_request(name, phase, context, pid=None):
    need(name in _readers(phase), "fixed reader name")
    request = {"reader": name, "phase": phase,
               "paths": list(FILES) if name.startswith("source") else [], "pid": pid}
    if name == "setup":
        request["output"], request["config"] = context.directory(phase), context.config(phase)
    if name.startswith("packet"):
        request["archive"] = context.archive
    if name in ("manifest0", "manifest1"):
        request["paths"] = [FILES[2 + int(name[-1])]]
    return request


def _request_bound(context, phase, key):
    if key.startswith("C:"):
        return {"argv": command(context, phase, key[2:], "f" * 64)}
    if key.startswith("R:"):
        return _reader_request(key[2:], phase, context,
                               (1 << 31) - 1 if key[2:].startswith("source") else None)
    index = int(key.rsplit(":", 1)[1])
    return {"request": fixture._record(fixture.request_head("f" * 64, index))}


@dataclass(frozen=True)
class Evidence:
    receipt: bytes
    raw: bytes


@dataclass(frozen=True)
class ProvenanceInput:
    evidence: Evidence
    pin: str
    context: Context
    inherited: dict
    entry_as: tuple


def _raw_record(data, cap, observed=None):
    need(type(data) is bytes, "raw bytes")
    count = len(data) if observed is None else integer(observed)
    need(count >= len(data), "observed bytes")
    kept = data[:cap]
    result = fixture._record(kept)
    result["observed_bytes"] = count
    return result


def _result_record(result, stdout_cap):
    need(type(result) is Result, "Result")
    need(result.returncode is None or type(result.returncode) is int
         and -255 <= result.returncode <= 255, "return code")
    for flag in (result.complete, result.timed_out, result.truncated):
        need(type(flag) is bool, "result flag")
    need(result.exception is None or type(result.exception) is str and result.exception in (
        "KeyboardInterrupt", "OSError", "TimeoutError", "MissingEvidence", "Cancelled"),
        "exception kind")
    integer(result.duration_ms, 600000)
    need(type(result.samples) in (tuple, list) and len(result.samples) <= 121, "samples")
    _wire_structure(result.samples, embedded_depth=4)
    stdout = _raw_record(result.stdout, stdout_cap, result.observed_stdout)
    stderr = _raw_record(result.stderr, 65536, result.observed_stderr)
    return {"stdout": stdout, "stderr": stderr, "returncode": result.returncode,
            "complete": result.complete, "timed_out": result.timed_out,
            "truncated": result.truncated or stdout["observed_bytes"] > stdout_cap
            or stderr["observed_bytes"] > 65536,
            "exception": result.exception, "duration_ms": result.duration_ms,
            "samples": list(result.samples)}


def _decode_result(value, cap):
    need(type(value) is dict and set(value) == {
        "stdout", "stderr", "returncode", "complete", "timed_out", "truncated",
        "exception", "duration_ms", "samples"}, "result fields")
    data = []
    for key, limit in (("stdout", cap), ("stderr", 65536)):
        record = value[key]
        need(type(record) is dict and set(record) == {
            "base64", "bytes", "sha256", "observed_bytes"}, "raw fields")
        try:
            raw = fixture._unb64(record["base64"], limit)
        except fixture.FixtureError as exc:
            raise PreparationError("base64") from exc
        exact(record, _raw_record(raw, limit, record["observed_bytes"]), "raw binding")
        data.append(raw)
    result = Result(data[0], data[1], value["returncode"], value["complete"],
                    value["timed_out"], value["truncated"], value["exception"],
                    value["duration_ms"], tuple(value["samples"]),
                    value["stdout"]["observed_bytes"], value["stderr"]["observed_bytes"])
    exact(value, _result_record(result, cap), "result reparse")
    return result


def _cap(key):
    if key.startswith("H:"):
        return 16384
    if key in ("R:manifest0", "R:manifest1"):
        return 1 << 20
    return 262144 if key in ("C:P2", "C:F2") else 65536


def _identity(value, maximum):
    need(type(value) is dict and set(value) == {
        "device", "inode", "mode", "uid", "gid", "size", "mtime_ns", "ctime_ns"},
        "file identity fields")
    for item in value.values():
        integer(item)
    need(value["inode"] > 0 and value["mode"] & 0o170000 == 0o100000,
         "ordinary file")
    need(value["mode"] <= 0o177777 and value["uid"] <= (1 << 32) - 1
         and value["gid"] <= (1 << 32) - 1, "file mode/owner bound")
    need(0 < value["size"] <= maximum, "file size")
    return value


def parse_sources(raw, pid, manifest_data):
    """Parse a SYNTHETIC reader descriptor, not a proof of actual host files."""
    value = load(raw, 65536)
    need(type(value) is dict and set(value) == {
        "origin", "pid", "proc_target", "proc_identity", "files", "manifests",
        "nofollow_components", "stable_fd_and_path"}, "source descriptor")
    need(value["origin"] == "SYNTHETIC" and type(value["pid"]) is int
         and value["pid"] == pid and value["proc_target"] == FILES[0], "proc association")
    need(value["nofollow_components"] is True and value["stable_fd_and_path"] is True,
         "reader identity unknown")
    files = value["files"]
    need(type(files) is list and len(files) == 4, "fixed four files")
    for i, entry in enumerate(files):
        need(type(entry) is dict and set(entry) == {
            "path", "identity", "sha256", "md5"}, "source file fields")
        need(entry["path"] == FILES[i], "source path")
        _identity(entry["identity"], FILE_CAPS[i])
        hex_digest(entry["sha256"])
        hex_digest(entry["md5"], 32)
    need(sum(entry["identity"]["size"] for entry in files) <= 200 << 20, "source budget")
    exact(value["proc_identity"], files[0]["identity"], "proc executing identity")
    manifests = value["manifests"]
    need(type(manifests) is list and len(manifests) == 2
         and len(manifest_data) == 2, "fixed manifest pair")
    total_lines = 0
    for i, record in enumerate(manifests):
        data = manifest_data[i]
        need(type(data) is bytes and len(data) <= 1 << 20, "manifest bytes")
        exact(record, {"bytes": len(data), "sha256": sha(data)}, "manifest raw binding")
        need(len(data) == files[i + 2]["identity"]["size"]
             and sha(data) == files[i + 2]["sha256"]
             and hashlib.md5(data).hexdigest() == files[i + 2]["md5"], "manifest hash")
        target = FILES[i].lstrip("/")
        found = []
        lines = data.splitlines()
        total_lines += len(lines)
        need(0 < len(lines) and total_lines <= 512, "shared manifest entry budget")
        for line in lines:
            match = re.fullmatch(rb"([0-9a-f]{32})  ([A-Za-z0-9_./+-]+)", line)
            need(match is not None, "manifest line")
            path = match[2].decode("ascii")
            need(not path.startswith("/") and all(p not in ("", ".", "..")
                                                  for p in path.split("/")), "manifest path")
            if path == target:
                found.append(match[1].decode("ascii"))
        need(found == [files[i]["md5"]], "installed binary MD5 association")
    return value


def _version(raw):
    value = load(raw, 262144)
    need(type(value) is dict and set(value).issubset({"Client", "Server"})
         and "Server" in value, "version object")
    need("Client" not in value or type(value["Client"]) is dict, "version Client")
    server = value["Server"]
    need(type(server) is dict, "version Server")
    required = {"Version": "29.2.1", "ApiVersion": "1.53", "Os": "linux",
                "Arch": "arm64", "GitCommit": fixture.UPSTREAM}
    for key, expected in required.items():
        need(server.get(key) == expected, "unmapped daemon version/commit")
    return {"Server": required}


def _info(raw):
    value = load(raw, 65536)
    need(type(value) is dict and set(value) == {"DockerRootDir", "Driver", "DriverStatus"},
         "info projection fields")
    need(value["DockerRootDir"] == "/var/lib/docker" and value["Driver"] == "overlay2",
         "unsupported data root/store")
    need(type(value["DriverStatus"]) is list and len(value["DriverStatus"]) <= 64,
         "DriverStatus")
    for row in value["DriverStatus"]:
        need(type(row) is list and len(row) == 2
             and all(type(s) is str and len(s) <= 1024 for s in row), "driver row")
    return value


def _packages(raw):
    need(type(raw) is bytes and len(raw) <= 65536, "package raw")
    rows = raw.splitlines()
    need(len(rows) == 2, "two packages")
    result = []
    for name, row in zip(("docker-ce", "docker-ce-cli"), rows):
        try:
            parts = row.decode("ascii").split("\t")
        except UnicodeError as exc:
            raise PreparationError("package ASCII") from exc
        need(len(parts) == 4 and parts[0] == name and parts[2:] == [
            "arm64", "install ok installed"], "package record")
        need(re.fullmatch(r"[A-Za-z0-9.+:~_-]{1,128}", parts[1]), "package version")
        result.append(parts)
    return result


def _pid(raw):
    need(type(raw) is bytes and re.fullmatch(rb"[1-9][0-9]{0,9}\n", raw), "PID raw")
    return integer(int(raw), (1 << 31) - 1)


def _image(raw):
    value = load(raw, 65536)
    need(type(value) is list and len(value) == 1 and type(value[0]) is dict,
         "single image")
    image = value[0]
    for key, expected in (("Id", IMAGE), ("Architecture", "arm64"), ("Os", "linux"),
                          ("RepoTags", []), ("RepoDigests", []),
                          ("RootFS", {"Type": "layers", "Layers": ["sha256:" + D]})):
        exact(image.get(key), expected, "image " + key)
    config = image.get("Config")
    need(type(config) is dict, "image config")
    for key, expected in fixture._config(D)["config"].items():
        exact(config.get(key), expected, "image config " + key)
    need(config.get("Volumes") is None and config.get("Healthcheck") is None,
         "image side effects")
    return [{"Id": IMAGE, "Architecture": "arm64", "Os": "linux",
             "RepoTags": [], "RepoDigests": [],
             "RootFS": {"Type": "layers", "Layers": ["sha256:" + D]},
             "Config": fixture._config(D)["config"]}]


def host_config():
    return {
        "ReadonlyRootfs": True, "Privileged": False, "NetworkMode": "none",
        "IpcMode": "none", "CgroupnsMode": "private", "Runtime": "runc",
        "CapDrop": ["ALL"], "CapAdd": None, "SecurityOpt": ["no-new-privileges"],
        "PidsLimit": 16, "Memory": 67108864, "MemorySwap": 67108864,
        "NanoCpus": 2000000000, "Binds": None, "Devices": [],
        "PortBindings": {}, "Tmpfs": {}, "DeviceRequests": None,
        "DeviceCgroupRules": None, "VolumesFrom": None, "AutoRemove": False,
        "PublishAllPorts": False, "Mounts": None, "GroupAdd": None,
        "PidMode": "", "UTSMode": "", "UsernsMode": "",
        "RestartPolicy": {"Name": "no", "MaximumRetryCount": 0},
        "LogConfig": {"Type": "none", "Config": {}},
        "Ulimits": [{"Name": "core", "Soft": 0, "Hard": 0},
                    {"Name": "fsize", "Soft": 16777216, "Hard": 16777216}],
    }


def _container(raw, context, container_id):
    value = load(raw, 65536)
    need(type(value) is list and len(value) == 1 and type(value[0]) is dict,
         "single container")
    obj = value[0]
    expected = {"Id": container_id, "Image": IMAGE, "Name": "/" + context.name,
                "Mounts": [], "RestartCount": 0, "Platform": "linux",
                "State": {"Status": "created", "Running": False, "Paused": False,
                          "Restarting": False, "OOMKilled": False, "Dead": False,
                          "Pid": 0, "ExitCode": 0, "Error": "",
                          "StartedAt": "0001-01-01T00:00:00Z",
                          "FinishedAt": "0001-01-01T00:00:00Z"}}
    for key, item in expected.items():
        exact(obj.get(key), item, "container " + key)
    config = obj.get("Config")
    need(type(config) is dict, "container Config")
    for key, item in fixture._config(D)["config"].items():
        if key == "Labels":
            item = dict(item, **context.labels)
        exact(config.get(key), item, "container config " + key)
    for key, item in (("Image", IMAGE), ("Tty", False), ("OpenStdin", False)):
        exact(config.get(key), item, "container config " + key)
    need(config.get("Volumes") is None and config.get("Healthcheck") is None,
         "container side effects")
    host = obj.get("HostConfig")
    need(type(host) is dict, "HostConfig")
    for key, item in host_config().items():
        exact(host.get(key), item, "HostConfig " + key)
    return value


class _Flow:
    def __init__(self, phase, io, context, inherited, entry_as):
        need(phase in ("P", "F") and type(io) is SyntheticIO and type(context) is Context,
             "synthetic-only fixed interfaces")
        self.phase, self.io, self.context = phase, io, context
        self.env, self.entry_as = environment(inherited), as_entry(entry_as)
        _wire_structure(POLICY, embedded_depth=3)
        io.admit_phase(phase, context, self.entry_as)
        self.now = 0
        self.total = 60000 if phase == "P" else 120000
        self.work = 60000 if phase == "P" else 90000
        self.rows, self.issues = [], []
        self.slots = {slot: {"slot": slot, "state": "NOT_EXECUTED",
                             "argv": None, "result": None}
                      for slot in (P_SLOTS if phase == "P" else F_SLOTS)}
        self.growth = 0
        self.disk_device = None
        self.logical_records = 0
        self.manifests = []

    def issue(self, message):
        if message not in self.issues:
            self.issues.append(message[:256])

    def _monitor(self, samples, duration):
        need(type(samples) is list and 1 <= len(samples) <= 121, "disk evidence missing")
        times = []
        for sample in samples:
            need(type(sample) is dict and set(sample) == {
                "at_ms", "device", "roots", "free_bytes", "growth_bytes"}, "disk sample")
            times.append(integer(sample["at_ms"], duration))
            device = integer(sample["device"])
            if self.disk_device is None:
                self.disk_device = device
            need(device == self.disk_device, "filesystem device drift")
            exact(sample["roots"], [ROOT, "/var/lib/docker"], "fixed deduplicated roots")
            need(integer(sample["free_bytes"]) >= 256 << 30, "disk reserve")
            growth = integer(sample["growth_bytes"])
            need(self.growth <= growth <= (8 << 20 if self.phase == "P" else 64 << 20),
                 "disk growth")
            self.growth = growth
        need(times[0] == 0 and times[-1] == duration
             and all(0 < b - a <= 1000 for a, b in zip(times, times[1:])),
             "disk sampling gap")

    def invoke(self, key, request, *, cleanup=False, final=False, effect=None):
        _wire_structure(request, embedded_depth=3)
        cap = 2000 if key.startswith("H:") else 30000 if key == "C:F5" else 10000
        end = self.total if final else self.total - 5000 if cleanup else self.work
        if cleanup or final:
            cap = min(cap, 5000)
        deadline = min(self.now + cap, end)
        if deadline <= self.now:
            self.issue("DEADLINE:" + key)
            raise PreparationError("deadline")
        start = self.now
        if effect is not None:
            data, kind = effect
            if kind == "load":
                need(key == "C:F5", "load dispatch")
                data["load_attempted"] = data["load_unknown"] = True
            else:
                need(kind == "create" and key == "C:F7", "create dispatch")
                data["create_state"] = UNKNOWN
        try:
            result = self.io.exchange(key, request, deadline, self.env, self.entry_as)
        except (KeyboardInterrupt, OSError) as exc:
            result = replace(self.io.pending, exception=type(exc).__name__,
                             complete=False)
        record = _result_record(result, _cap(key))
        self.now += result.duration_ms
        row = {"key": key, "request": request, "start_ms": start,
               "deadline_ms": deadline, "end_ms": self.now, "result": record,
               "environment_policy": POLICY, "entry_as": self.entry_as}
        self.rows.append(row)
        self.logical_records += 1 + len(record["samples"])
        if key.startswith("C:"):
            self.slots[key[2:]] = {"slot": key[2:], "state": "ATTEMPTED",
                                   "argv": request["argv"], "result": {
                                       "event_index": len(self.rows) - 1,
                                       "sha256": sha(canonical(record))}}
        # Retain raw/error/exit before rejecting any evidence.
        self._monitor(record["samples"], result.duration_ms)
        need(self.logical_records <= 512, "logical record budget")
        need(self.now <= deadline and record["complete"] is True
             and not record["timed_out"] and not record["truncated"]
             and record["exception"] is None, "incomplete/late transport:" + key)
        return result

    def call(self, slot, container_id=None, *, cleanup=False, effect=None):
        argv = command(self.context, self.phase, slot, container_id)
        return self.invoke("C:" + slot, {"argv": argv}, cleanup=cleanup, effect=effect)

    def read(self, name, pid=None, *, final=False):
        request = _reader_request(name, self.phase, self.context, pid)
        result = self.invoke("R:" + name, request, final=final)
        need(result.returncode is None, "reader has no process exit")
        return result.stdout

    def success(self, result):
        need(type(result.returncode) is int and result.returncode == 0, "command exit")
        return result.stdout

    def sources(self, pid, *, end=False):
        raw = self.read("source_end" if end else "source_begin", pid, final=end)
        if not end:
            self.manifests = [self.read("manifest0"), self.read("manifest1")]
        value = parse_sources(raw, pid, self.manifests)
        if not end:
            self.logical_records += 4 + sum(len(data.splitlines()) for data in self.manifests)
            need(self.logical_records <= 512, "shared source/event entry budget")
        return value

    def setup(self):
        value = load(self.read("setup"), 65536)
        exact(value, {
            "origin": "SYNTHETIC", "phase": self.phase, "run": self.context.run,
            "output": self.context.directory(self.phase),
            "config": self.context.config(self.phase), "owned": True, "uid": 1000,
            "mode": 0o700, "config_empty": True, "nofollow": True,
            "entry_as": self.entry_as, "exit_as": self.entry_as,
        }, "setup/config/AS evidence")

    def finish(self, derived):
        body = {"schema": "carla-daemon-synthetic-raw-v1", "origin": "SYNTHETIC",
                "phase": self.phase, "run": self.context.run, "events": self.rows}
        raw = canonical(body)
        need(len(raw) <= (4 << 20 if self.phase == "P" else 8 << 20), "raw output budget")
        summary = {
            "schema": "carla-daemon-preparation-receipt-v1", "phase": self.phase,
            "origin": "SYNTHETIC", "run": self.context.run,
            "status": "INCOMPLETE" if self.issues else "SYNTHETIC_UNREVIEWED",
            "provenance": "UNVERIFIED", "live_semantics": "UNVERIFIED",
            "raw_sha256": sha(raw), "raw_bytes": len(raw),
            "elapsed_ms": self.now, "absolute_deadline_ms": self.total,
            "work_deadline_ms": self.work, "issues": self.issues,
            "slots": list(self.slots.values()), "derived": derived,
            "counts": {"operations": len(self.rows), "logical": self.logical_records,
                       "commands_attempted": sum(row["key"].startswith("C:") for row in self.rows),
                       "head": sum(row["key"].startswith("H:") for row in self.rows),
                       "head_request_bytes": sum(
                           row["request"]["request"]["bytes"] for row in self.rows
                           if row["key"].startswith("H:")),
                       **{label + "_" + stream + "_bytes": sum(
                           row["result"][stream][field] for row in self.rows)
                          for label, field in (("retained", "bytes"),
                                               ("observed", "observed_bytes"))
                          for stream in ("stdout", "stderr")}},
            "policy": POLICY, **PERMISSIONS,
        }
        receipt = canonical(summary)
        need(len(receipt) <= 65536, "receipt budget")
        need(len(receipt) + len(raw) <= (4 << 20 if self.phase == "P" else 8 << 20),
             "phase total output budget")
        return Evidence(receipt, raw)


def _guard(flow, action):
    try:
        return action()
    except (PreparationError, fixture.FixtureError) as exc:
        flow.issue(str(exc))
        return None


def simulate_provenance(io, context, *, inherited, entry_as):
    flow = _Flow("P", io, context, inherited, entry_as)
    data = {}

    def work():
        flow.setup()
        data["pid"] = _pid(flow.success(flow.call("P1")))
        data["sources"] = flow.sources(data["pid"])
        data["version"] = _version(flow.success(flow.call("P2")))
        data["info"] = _info(flow.success(flow.call("P3")))
        data["packages"] = _packages(flow.success(flow.call("P4")))

    _guard(flow, work)
    if "pid" in data:
        def finish():
            need(_pid(flow.success(flow.call("P5"))) == data["pid"], "PID drift")
            ending = flow.sources(data["pid"], end=True)
            exact(ending, data.get("sources"), "source end drift")
        _guard(flow, finish)
    return flow.finish(data)


def _packet(packet):
    plan = fixture.validate_packet(packet)
    exact([plan["archive_sha256"], plan["config_sha256"], plan["layer_diff_id"]],
          [A, C, D], "frozen A/C/D")
    return plan


def _packet_reader(flow, name, packet):
    value = load(flow.read(name), 65536)
    need(type(value) is dict and set(value) == {
        "origin", "path", "sha256", "plan_sha256", "before", "after", "nofollow",
        "held_fd"}, "packet reader")
    need(value["origin"] == "SYNTHETIC" and value["path"] == flow.context.archive
         and value["sha256"] == A and value["plan_sha256"] == sha(packet.plan)
         and value["nofollow"] is True and value["held_fd"] is True, "sealed packet")
    _identity(value["before"], 32768)
    need(value["before"]["size"] == 20480, "archive size")
    exact(value["before"], value["after"], "packet inode drift")
    return value


def simulate_fixture(io, context, packet, provenance, *,
                     inherited, entry_as):
    """No chaining from P; explicit synthetic receipt and external SHA required."""
    flow = _Flow("F", io, context, inherited, entry_as)
    _packet(packet)
    need(type(provenance) is ProvenanceInput, "external synthetic provenance binding")
    hex_digest(provenance.pin)
    need(sha(provenance.evidence.receipt) == provenance.pin, "external P receipt pin")
    p = validate_evidence(provenance.evidence, provenance.context,
                          inherited=provenance.inherited, entry_as=provenance.entry_as)
    need(p["phase"] == "P" and p["status"] == "SYNTHETIC_UNREVIEWED",
         "P incomplete/unverified input")
    data = {"create_state": NOT_ATTEMPTED, "image_owned": False,
            "load_attempted": False, "load_unknown": False, "container_id": None,
            "container_removed": False, "image_removed": False,
            "provenance_pin": provenance.pin, "packet_sha256": A}
    pairs = []

    def work():
        flow.setup()
        data["pid"] = _pid(flow.success(flow.call("F1")))
        data["sources"] = flow.sources(data["pid"])
        p_sources = dict(p["derived"]["sources"], pid=data["pid"])
        exact(data["sources"], p_sources, "P/F source drift")
        exact(_version(flow.success(flow.call("F2"))), p["derived"]["version"], "version drift")
        exact(_info(flow.success(flow.call("F3"))), p["derived"]["info"], "store drift")
        absent = flow.call("F4")
        # Synthetic-only classifier: no guessed real CLI NotFound string.
        need(type(absent.returncode) is int and absent.returncode == 1, "preexisting/unknown image")
        need(absent.stdout == b"", "absence stdout")
        exact(load(absent.stderr, 65536),
              {"kind": "SYNTHETIC_IMAGE_NOT_FOUND", "image": IMAGE}, "unproved absence")
        before = _packet_reader(flow, "packet_before", packet)
        loaded = flow.success(flow.call("F5", effect=(data, "load")))
        need(loaded == ("Loaded image ID: " + IMAGE + "\n").encode(), "load response")
        after = _packet_reader(flow, "packet_after", packet)
        exact(before, after, "sealed packet replacement")
        data["image"] = _image(flow.success(flow.call("F6")))
        data["image_owned"], data["load_unknown"] = True, False
        created = flow.success(flow.call("F7", effect=(data, "create")))
        need(re.fullmatch(rb"[0-9a-f]{64}\n", created), "successful full create ID missing")
        data["container_id"] = created[:-1].decode("ascii")
        data["create_state"] = OWNED
        for slot, phase in (("F8", "before"), ("F9", "after")):
            _container(flow.success(flow.call(slot, data["container_id"])),
                       context, data["container_id"])
            for index in range(13):
                request = fixture.request_head(data["container_id"], index)
                response = flow.invoke("H:" + phase + ":" + str(index),
                                       {"request": fixture._record(request)})
                need(response.returncode is None, "HEAD has no process exit")
                fixture.parse_observation(data["container_id"], phase, index,
                                          request, response.stdout, origin="SYNTHETIC")
                pairs.append((request, response.stdout))
        envelope = fixture.build_observations(packet, data["container_id"], pairs,
                                              origin="SYNTHETIC")
        data["observations_sha256"] = sha(envelope)
        data["observations_bytes"] = len(envelope)

    _guard(flow, work)
    if data["create_state"] == OWNED:
        def remove_container():
            _container(flow.success(flow.call("F10", data["container_id"], cleanup=True)),
                       context, data["container_id"])
            removed = flow.success(flow.call("F11", data["container_id"], cleanup=True))
            need(removed == (data["container_id"] + "\n").encode(), "container rm unconfirmed")
            data["container_removed"] = True
        _guard(flow, remove_container)
    eligible = data["image_owned"] and (
        data["create_state"] in (NOT_ATTEMPTED, REJECTED)
        or data["create_state"] == OWNED and data["container_removed"])
    if eligible:
        def remove_image():
            image = _image(flow.success(flow.call("F12", cleanup=True)))
            exact(image, data.get("image"), "image cleanup identity drift")
            removed = flow.success(flow.call("F13", cleanup=True))
            need(removed == ("Deleted: " + IMAGE + "\n").encode(), "image rm unconfirmed")
            data["image_removed"] = True
        _guard(flow, remove_image)
    if "pid" in data:
        def final_source():
            need(_pid(flow.success(flow.call("F14", cleanup=True))) == data["pid"], "PID drift")
            source = flow.sources(data["pid"], end=True)
            exact(source, data.get("sources"), "source end drift")
        _guard(flow, final_source)
    data["cleanup_status"] = (
        "CONFIRMED_SYNTHETIC" if not flow.issues and data["image_removed"]
        and data["container_removed"] else "UNCONFIRMED")
    return flow.finish(data)


def validate_evidence(evidence, context, *, inherited, entry_as, packet=None,
                      provenance=None):
    """Rebuild the actual fixed protocol from bounded retained raw events."""
    need(type(evidence) is Evidence, "Evidence")
    receipt = load(evidence.receipt, 65536)
    raw = load(evidence.raw, 8 << 20)
    need(type(raw) is dict and set(raw) == {"schema", "origin", "phase", "run", "events"},
         "raw envelope")
    need(raw["schema"] == "carla-daemon-synthetic-raw-v1"
         and raw["origin"] == "SYNTHETIC" and raw["run"] == context.run
         and raw["phase"] in ("P", "F"), "raw identity")
    need(type(raw["events"]) is list and len(raw["events"]) <= 100, "event count")
    events = []
    for row in raw["events"]:
        need(type(row) is dict and row.get("key") in _keys(), "event row")
        events.append(Event(row["key"], _decode_result(row.get("result"), _cap(row["key"])),
                            row.get("request")))
    io = SyntheticIO(events)
    if raw["phase"] == "P":
        rebuilt = simulate_provenance(io, context, inherited=inherited, entry_as=entry_as)
    else:
        need(packet is not None and provenance is not None, "F replay external inputs")
        rebuilt = simulate_fixture(io, context, packet, provenance,
                                   inherited=inherited, entry_as=entry_as)
    need(evidence.raw == rebuilt.raw and evidence.receipt == rebuilt.receipt,
         "raw/receipt/accounting/state binding")
    need(evidence.receipt == canonical(receipt), "canonical receipt")
    return receipt


def plan_only():
    return {"mode": "PLAN_ONLY", "live_review_pin": None,
            "P_slots": list(P_SLOTS), "F_slots": list(F_SLOTS),
            "fixture_HEAD": 26, "policy": POLICY, **PERMISSIONS}


def main(argv=()):
    if list(argv) == []:
        print(canonical(plan_only()).decode("ascii"))
        return 0
    print(canonical({"mode": "PAUSED", **PERMISSIONS}).decode("ascii"))
    return 3


if __name__ == "__main__":
    import sys
    raise SystemExit(main(sys.argv[1:]))
