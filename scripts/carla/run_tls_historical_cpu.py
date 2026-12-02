#!/usr/bin/env python3
"""Plan or execute the reviewed historical CPU-only TLS fixture comparison.

The default operation is plan-only.  ``--execute`` is intentionally required to
create or start a container; no image, command, network, device, or host
library overrides are accepted from the command line.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import stat
import subprocess
import tarfile
import time
import uuid


ROOT = Path(__file__).resolve().parents[2]
TLS_SOURCE = Path(__file__).resolve().parent / "tls_probe"
RUNNER = TLS_SOURCE / "container_task.py"
IMAGE_ID = "sha256:6dd61c0cc7b860865e1b2ef14a54af1a097d7f6e5fed4a0bb9407a6cec79a064"
CONTAINER_LABEL = "com.carla.tls-historical.cpu"
CONTAINER_VALUE = "fixture"
DOCKER_ENDPOINT = "unix:///var/run/docker.sock"
DOCKER_PATH = "/usr/bin:/usr/local/bin:/bin"
MAX_SECONDS = 180
MAX_PIDS = 64
MAX_MEMORY = 1024 * 1024 * 1024
TMPFS_SIZE = 256 * 1024 * 1024
SOURCE_NAMES = ("CMakeLists.txt", "module.cpp", "probe.cpp", "container_task.py")
POOL_SOURCE_NAMES = ("pool_module.cpp", "pool_probe.cpp", "container_task.py")
PROFILES = ("loader-order", "module-pool")
POOL_MODES = ("pool-reuse", "pool-reload", "thread-recreate")
REQUIRED_RECEIPT_FIELDS = (
    "schema_version", "status", "image_id", "os", "architecture", "image_layers",
    "snapshot", "libraries", "source_container_started", "source_container_removed",
    "historical_container_runtime_tested", "carla_runtime_accepted",
)
HISTORICAL_LIBRARIES = {
    "ld-linux-aarch64.so.1": {
        "path": "libraries/ld-linux-aarch64.so.1",
        "bytes": 187776,
        "sha256": "1f4fe51e11324b5bcc01ef1fd3859b5dd344ec16a8674d74ce618ef65016fbaf",
    },
    "libc.so.6": {
        "path": "libraries/libc.so.6",
        "bytes": 1661968,
        "sha256": "79fd4ecae5fb5fab4e17ec4f145d2b79026559dce52f01a478b0a04fef3dff06",
    },
}
ZERO_TIME = "0001-01-01T00:00:00Z"
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_LOG_BYTES = 16 * 1024 * 1024


def source_names(profile: str) -> tuple[str, ...]:
    if profile not in PROFILES:
        raise ValueError("unknown TLS fixture profile")
    return POOL_SOURCE_NAMES if profile == "module-pool" else SOURCE_NAMES


def pass_status(profile: str) -> str:
    source_names(profile)
    return ("HISTORICAL_CPU_POOL_FIXTURE_PASS" if profile == "module-pool"
            else "HISTORICAL_CPU_FIXTURE_PASS")


def current_identity() -> tuple[int, int, str]:
    uid, gid = os.geteuid(), os.getegid()
    if uid == 0 or gid == 0:
        raise ValueError("historical fixture requires a non-root invoking user")
    cpus = sorted(os.sched_getaffinity(0))
    if not cpus:
        raise ValueError("invoking process has no CPU affinity")
    selected = cpus[:2]
    return uid, gid, ",".join(str(cpu) for cpu in selected)


def digest(path: Path, limit: int = MAX_FILE_BYTES) -> str:
    return hashlib.sha256(regular_bytes(path, limit)).hexdigest()


def require_user_owned(path: Path, label: str, private: bool = False) -> None:
    try:
        stat = path.lstat()
    except OSError as error:
        raise ValueError(f"{label} cannot be inspected: {error}") from error
    if stat.st_uid != os.getuid():
        raise ValueError(f"{label} must be owned by the invoking user")
    if private and stat.st_mode & 0o022:
        raise ValueError(f"{label} must not be writable by group or other users")


def ensure_private_directory(path: Path, label: str) -> Path:
    absolute = path
    if not absolute.is_absolute() or ".." in absolute.parts:
        raise ValueError(f"{label} must be absolute without traversal")
    if absolute == Path(absolute.anchor):
        raise ValueError(f"{label} cannot be filesystem root")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        fd = os.open("/", flags)
        stack.callback(os.close, fd)
        for part in absolute.parts[1:]:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if os.fstat(fd).st_uid != os.geteuid():
                    raise ValueError(f"{label} cannot create in an unowned parent")
                os.mkdir(part, mode=0o700, dir_fd=fd)
                child = os.open(part, flags, dir_fd=fd)
            fd = child
            stack.callback(os.close, fd)
        metadata = os.fstat(fd)
        if metadata.st_uid != os.geteuid() or metadata.st_mode & 0o022:
            raise ValueError(f"{label} must be user-owned and private")
    return absolute


@contextmanager
def directory_fd(path: Path):
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("input path must be absolute without traversal")
    with ExitStack() as stack:
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open("/", flags)
        stack.callback(os.close, fd)
        for part in path.parts[1:]:
            fd = os.open(part, flags, dir_fd=fd)
            stack.callback(os.close, fd)
        yield fd


def regular_bytes(path: Path, limit: int, owned: bool = True, with_metadata: bool = False):
    """Pin a bounded regular inode without opening a swapped device or symlink."""
    with directory_fd(path.parent) as parent, ExitStack() as stack:
        pin = os.open(path.name, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent)
        stack.callback(os.close, pin)
        before = os.fstat(pin)
        if (
            not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or not 0 <= before.st_size <= limit
            or owned and before.st_uid != os.geteuid()
        ):
            raise ValueError(f"not a bounded owned regular input: {path.name}")
        fd = os.open(f"/proc/self/fd/{pin}", os.O_RDONLY | os.O_NONBLOCK)
        stack.callback(os.close, fd)
        chunks = bytearray()
        while len(chunks) <= limit:
            block = os.read(fd, min(65536, limit + 1 - len(chunks)))
            if not block:
                break
            chunks.extend(block)
        after = os.fstat(fd)
        current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        fields = ("st_dev", "st_ino", "st_size", "st_mode", "st_mtime_ns", "st_ctime_ns")
        if len(chunks) != before.st_size or any(
            getattr(before, field) != getattr(after, field)
            or getattr(before, field) != getattr(current, field) for field in fields
        ):
            raise ValueError(f"input changed during read: {path.name}")
        return (bytes(chunks), before) if with_metadata else bytes(chunks)


def write_new(path: Path, data: bytes, mode: int = 0o600) -> None:
    with directory_fd(path.parent) as parent:
        fd = os.open(
            path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            mode, dir_fd=parent,
        )
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)


def json_object(value: str, label: str, allow_object_list: bool = True) -> object:
    def unique(pairs):
        result = {}
        for key, item in pairs:
            if key in result:
                raise ValueError(f"{label} has a duplicate JSON field")
            result[key] = item
        return result

    if len(value.encode("utf-8")) > MAX_JSON_BYTES:
        raise ValueError(f"{label} exceeds JSON bound")
    try:
        parsed = json.loads(value, object_pairs_hook=unique)
    except (json.JSONDecodeError, RecursionError) as error:
        raise ValueError(f"{label} did not return JSON: {error}") from error
    if isinstance(parsed, list):
        if not allow_object_list or len(parsed) != 1:
            raise ValueError(f"{label} returned an unexpected object list")
        parsed = parsed[0]
    if not isinstance(parsed, dict):
        raise ValueError(f"{label} did not return an object")
    pending, visited = [(parsed, 0)], 0
    while pending:
        item, depth = pending.pop()
        visited += 1
        if depth > 32 or visited + len(pending) > 100000:
            raise ValueError(f"{label} JSON structure exceeds bound")
        children = item.values() if isinstance(item, dict) else item if isinstance(item, list) else ()
        pending.extend((child, depth + 1) for child in children)
    return parsed


LOADER_ENVIRONMENT_FORMAT = (
    '{{ $safe := true }}{{range (index .Config "Env")}}'
    '{{ $name := index (split . "=") 0 }}'
    '{{if or (and (ge (len $name) 3) (eq (slice $name 0 3) "LD_"))'
    ' (eq $name "GLIBC_TUNABLES") (eq $name "GCONV_PATH")'
    ' (eq $name "LOCPATH") (eq $name "NLSPATH")}}'
    '{{$safe = false}}{{end}}{{end}}{{json $safe}}'
)
IMAGE_FORMAT = (
    '{"Id":{{json .Id}},"Os":{{json .Os}},"Architecture":{{json .Architecture}},'
    '"Size":{{json .Size}},"RootFS":{{json .RootFS}},"Config":{'
    '"LoaderEnvironmentSafe":' + LOADER_ENVIRONMENT_FORMAT + ','
    '"User":{{json (index .Config "User")}},"WorkingDir":{{json .Config.WorkingDir}},'
    '"Entrypoint":{{json (index .Config "Entrypoint")}},"Cmd":{{json .Config.Cmd}},'
    '"Volumes":{{json (index .Config "Volumes")}},'
    '"Healthcheck":{{json (index .Config "Healthcheck")}},'
    '"OnBuild":{{json (index .Config "OnBuild")}}}}'
)
CONTAINER_FORMAT = (
    '{"Id":{{json .Id}},"Name":{{json .Name}},"Image":{{json .Image}},'
    '"Path":{{json .Path}},"Args":{{json .Args}},"State":{{json .State}},'
    '"RestartCount":{{json .RestartCount}},"Mounts":{{json .Mounts}},'
    '"HostConfig":{{json .HostConfig}},"Config":{'
    '"LoaderEnvironmentSafe":' + LOADER_ENVIRONMENT_FORMAT + ','
    '"Image":{{json .Config.Image}},"User":{{json .Config.User}},'
    '"WorkingDir":{{json .Config.WorkingDir}},'
    '"Entrypoint":{{json .Config.Entrypoint}},"Cmd":{{json .Config.Cmd}},'
    '"Volumes":{{json (index .Config "Volumes")}},'
    '"Healthcheck":{{json (index .Config "Healthcheck")}},'
    '"Labels":{{json .Config.Labels}}}}'
)


class DockerCLI:
    """Bounded Docker transport with an empty per-run config and no host env."""

    def __init__(self, run_dir: Path, binary: str | None = None):
        self.binary = binary or shutil.which("docker", path=DOCKER_PATH)
        if not self.binary:
            raise ValueError("Docker CLI is required for --execute; no auto-install")
        self.config_dir = run_dir / "docker-config"
        self.config_dir.mkdir(mode=0o700)
        self.prefix = [
            self.binary, "--host", DOCKER_ENDPOINT, "--config", str(self.config_dir)
        ]

    def call(
        self, arguments: list[str], timeout: int = 30, limit: int = MAX_JSON_BYTES,
        sinks=None, check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        allowed = {
            ("image", "inspect"), ("container", "create"), ("container", "inspect"),
            ("container", "start"), ("container", "stop"), ("container", "kill"),
            ("container", "rm"),
        }
        if tuple(arguments[:2]) not in allowed:
            raise ValueError("Docker operation is outside the reviewed launcher scope")
        deadline = time.monotonic() + timeout
        output = bytearray()
        errors = bytearray()
        with subprocess.Popen(
            [*self.prefix, *arguments],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={"PATH": DOCKER_PATH, "LC_ALL": "C", "LANG": "C"},
            close_fds=True,
        ) as process:
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ, output)
                    selector.register(process.stderr, selectors.EVENT_READ, errors)
                    while selector.get_map():
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired(arguments, timeout)
                        for key, _ in selector.select(min(0.25, remaining)):
                            block = os.read(key.fileobj.fileno(), 65536)
                            if not block:
                                selector.unregister(key.fileobj)
                                continue
                            target = key.data
                            target.extend(block)
                            if sinks is not None:
                                sink = sinks[0] if target is output else sinks[1]
                                sink.write(block.decode("utf-8", "replace"))
                                sink.flush()
                            if target is output and len(output) > limit:
                                raise ValueError("Docker output exceeds bound")
                            if target is errors and len(errors) > 65536:
                                raise ValueError("Docker diagnostics exceed bound")
                if process.wait(timeout=max(0.1, deadline - time.monotonic())) != 0 and check:
                    raise ValueError(
                        f"Docker {' '.join(arguments[:2])} failed with exit "
                        f"{process.returncode}; raw diagnostics withheld"
                    )
            except BaseException:
                process.kill()
                process.wait(timeout=5)
                raise
        return subprocess.CompletedProcess(
            [*self.prefix, *arguments], process.returncode,
            output.decode("utf-8", "strict"), errors.decode("utf-8", "replace"),
        )

    def image_inspect(self) -> dict[str, object]:
        return json_object(
            self.call(["image", "inspect", "--format", IMAGE_FORMAT, IMAGE_ID]).stdout,
            "docker image inspect",
        )  # type: ignore[return-value]

    def create(self, arguments: list[str]) -> str:
        result = self.call(arguments, timeout=30, limit=256)
        container_id = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
        if not re.fullmatch(r"[0-9a-f]{64}", container_id):
            raise ValueError("docker create did not return a valid container identity")
        return container_id

    def inspect(self, identifier: str) -> dict[str, object]:
        return json_object(
            self.call(
                ["container", "inspect", "--format", CONTAINER_FORMAT, identifier]
            ).stdout,
            "docker container inspect",
        )  # type: ignore[return-value]

    def start_attached(self, identifier: str, stdout, stderr) -> int:
        completed = self.call(
            ["container", "start", "--attach", identifier], timeout=MAX_SECONDS,
            limit=MAX_LOG_BYTES, sinks=(stdout, stderr), check=False,
        )
        return completed.returncode

    def stop(self, identifier: str) -> None:
        self.call(["container", "stop", "--time", "5", identifier], timeout=20)

    def kill(self, identifier: str) -> None:
        self.call(["container", "kill", identifier], timeout=20)

    def remove(self, identifier: str) -> str:
        return self.call(["container", "rm", identifier], timeout=20, limit=256).stdout.strip()


def preparation_module():
    path = Path(__file__).with_name("prepare_tls_runtime.py")
    if not path.is_file() or path.is_symlink():
        raise ValueError(
            "validated preparation dependency is missing; "
            "prepare_tls_runtime.validate_prepared_snapshot is required"
        )
    spec = importlib.util.spec_from_file_location("prepare_tls_runtime", path)
    if spec is None or spec.loader is None:
        raise ValueError("cannot load the validated preparation dependency")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _preparation_validator():
    validator = getattr(preparation_module(), "validate_prepared_snapshot", None)
    if not callable(validator):
        raise ValueError("preparation dependency has no callable validate_prepared_snapshot")
    return validator


def runner_helpers():
    path = RUNNER
    spec = importlib.util.spec_from_file_location("tls_reviewed_runner", path)
    if spec is None or spec.loader is None:
        raise ValueError("reviewed dependency verifier is missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_preparation_receipt(preparation_dir: Path) -> dict[str, object]:
    if not preparation_dir.is_absolute() or ".." in preparation_dir.parts:
        raise ValueError("preparation directory must be absolute without traversal")
    if not preparation_dir.is_dir():
        raise ValueError(f"preparation directory is missing: {preparation_dir}")
    try:
        receipt = _preparation_validator()(preparation_dir)
    except (OSError, ValueError, KeyError, TypeError, IndexError, UnicodeError,
            tarfile.TarError, subprocess.SubprocessError) as error:
        raise ValueError(f"preparation receipt validation failed: {error}") from error
    if not isinstance(receipt, dict):
        raise ValueError("preparation validator did not return a receipt object")
    missing = [field for field in REQUIRED_RECEIPT_FIELDS if field not in receipt]
    if missing:
        raise ValueError("preparation receipt is missing: " + ", ".join(missing))
    if receipt["schema_version"] != 1 or receipt["status"] != "RUNTIME_SNAPSHOT_VERIFIED":
        raise ValueError("preparation receipt is not RUNTIME_SNAPSHOT_VERIFIED")
    if receipt["image_id"] != IMAGE_ID:
        raise ValueError("preparation receipt image does not match the pinned image")
    if receipt["os"] != "linux" or receipt["architecture"] != "arm64":
        raise ValueError("preparation receipt is not a Linux arm64 snapshot")
    if not isinstance(receipt["image_layers"], list) or not receipt["image_layers"]:
        raise ValueError("preparation receipt has no image layer provenance")
    if receipt["source_container_started"] is not False:
        raise ValueError("preparation receipt permits source-container execution")
    if receipt["source_container_removed"] is not True:
        raise ValueError("preparation receipt does not prove source-container removal")
    if receipt["historical_container_runtime_tested"] is not False:
        raise ValueError("preparation receipt already claims historical execution")
    if receipt["carla_runtime_accepted"] is not False:
        raise ValueError("preparation receipt claims CARLA runtime acceptance")
    snapshot = receipt["snapshot"]
    if not isinstance(snapshot, dict) or snapshot.get("path") != "rootfs.tar":
        raise ValueError("preparation receipt has an unexpected snapshot path")
    snapshot_path = preparation_dir / "rootfs.tar"
    if not snapshot_path.is_file() or snapshot_path.is_symlink():
        raise ValueError("validated rootfs snapshot is missing")
    if snapshot.get("bytes") != snapshot_path.stat().st_size:
        raise ValueError("validated rootfs snapshot size changed")
    if not isinstance(snapshot.get("sha256"), str):
        raise ValueError("validated rootfs snapshot hash is missing")
    libraries = receipt["libraries"]
    if not isinstance(libraries, dict):
        raise ValueError("preparation receipt libraries are malformed")
    for name, expected in HISTORICAL_LIBRARIES.items():
        observed = libraries.get(name)
        if observed != expected:
            raise ValueError(f"preparation receipt {name} identity is not pinned")
    return receipt


def validate_limits(repetitions: int, threads: int, iterations: int) -> None:
    if repetitions != 3 or threads != 4 or iterations != 1000:
        raise ValueError("historical comparison counts are fixed at repetitions=3, threads=4, iterations=1000")


def copy_snapshot(
    source_dir: Path, run_dir: Path, profile: str = "loader-order"
) -> tuple[Path, dict[str, str]]:
    names = source_names(profile)
    if not source_dir.is_absolute() or ".." in source_dir.parts:
        raise ValueError("fixture source must be absolute without traversal")
    if not source_dir.is_dir():
        raise ValueError(f"fixture source directory is missing: {source_dir}")
    require_user_owned(source_dir, "fixture source directory")
    ensure_private_directory(run_dir, "snapshot run directory")
    input_dir = run_dir / "input"
    with directory_fd(run_dir) as parent:
        os.mkdir("input", mode=0o700, dir_fd=parent)
    require_user_owned(input_dir, "input snapshot", private=True)
    hashes: dict[str, str] = {}
    for name in names:
        source = source_dir / name
        data = regular_bytes(source, MAX_FILE_BYTES)
        source_hash = hashlib.sha256(data).hexdigest()
        target = input_dir / name
        write_new(target, data, mode=0o644)
        if digest(target) != source_hash:
            raise ValueError(f"fixture source changed while copying: {source}")
        hashes[name] = source_hash
    manifest = input_dir / "manifest.json"
    manifest_value = {"schema_version": 1, "files": hashes}
    if profile == "module-pool":
        manifest_value["profile"] = profile
    write_new(manifest, (json.dumps(manifest_value, indent=2) + "\n").encode())
    return input_dir, hashes


def verify_snapshot_hashes(
    input_dir: Path, expected: dict[str, str], profile: str = "loader-order"
) -> None:
    if set(expected) != set(source_names(profile)):
        raise ValueError("reviewed source snapshot has an unexpected profile file set")
    for name, value in expected.items():
        path = input_dir / name
        if digest(path) != value:
            raise ValueError(f"reviewed source snapshot changed during execution: {name}")
    manifest = json_object(
        regular_bytes(input_dir / "manifest.json", MAX_FILE_BYTES).decode(),
        "source manifest", allow_object_list=profile == "loader-order",
    )
    wanted = {"schema_version": 1, "files": expected}
    if profile == "module-pool":
        wanted["profile"] = profile
    if manifest != wanted or type(manifest.get("schema_version")) is not int:
        raise ValueError("reviewed source manifest changed during execution")


def planned_command(
    input_dir: Path, output_dir: Path, profile: str = "loader-order"
) -> list[str]:
    source_names(profile)
    command = [
        "/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "LANG=C", "LC_ALL=C",
        "CUDA_VISIBLE_DEVICES=-1", "NVIDIA_VISIBLE_DEVICES=void",
        "/usr/bin/python3", "-I", "-B", "-S", "/input/container_task.py",
        "--input", "/input",
        "--output", "/output", "--repetitions", "3", "--threads", "4",
        "--iterations", "1000", "--uid", str(os.geteuid()), "--gid", str(os.getegid()),
    ]
    if profile == "module-pool":
        command.extend(("--profile", profile))
    return command


def create_arguments(
    name: str, input_dir: Path, output_dir: Path, uid: int | None = None,
    gid: int | None = None, cpuset: str | None = None,
    profile: str = "loader-order",
) -> list[str]:
    if uid is None or gid is None or cpuset is None:
        uid, gid, cpuset = current_identity()
    command = planned_command(input_dir, output_dir, profile)
    return [
        "container", "create", "--pull=never",
        "--name", name,
        "--label", f"{CONTAINER_LABEL}={CONTAINER_VALUE}",
        "--label", f"{CONTAINER_LABEL}.image={IMAGE_ID}",
        "--label", f"{CONTAINER_LABEL}.run={name}",
        "--label", f"{CONTAINER_LABEL}.owner={uid}",
        "--runtime", "runc",
        "--user", f"{uid}:{gid}",
        "--workdir", "/output",
        "--read-only",
        "--network", "none",
        "--ipc", "none",
        "--cgroupns", "private",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges=true",
        "--restart", "no",
        "--no-healthcheck",
        "--pids-limit", str(MAX_PIDS),
        "--memory", str(MAX_MEMORY),
        "--memory-swap", str(MAX_MEMORY),
        "--cpus", "2.0",
        "--cpuset-cpus", cpuset,
        "--tmpfs", f"/tmp:rw,nosuid,nodev,noexec,size={TMPFS_SIZE}",
        "--mount", f"type=bind,src={input_dir},dst=/input,readonly",
        "--mount", f"type=bind,src={output_dir},dst=/output",
        "--entrypoint", "/usr/bin/env",
        IMAGE_ID,
        *command[1:],
    ]


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _mount_destination(mount: dict[str, object]) -> str:
    return str(mount.get("Destination", mount.get("Target", "")))


def validate_container_inspect(
    observed: dict[str, object],
    name: str,
    container_id: str,
    input_dir: Path,
    output_dir: Path,
    uid: int | None = None,
    gid: int | None = None,
    cpuset: str | None = None,
    profile: str = "loader-order",
) -> None:
    if uid is None or gid is None or cpuset is None:
        uid, gid, cpuset = current_identity()
    config = observed.get("Config")
    host = observed.get("HostConfig")
    state = observed.get("State")
    if not isinstance(config, dict) or not isinstance(host, dict) or not isinstance(state, dict):
        raise ValueError("container inspect is missing effective configuration sections")
    if observed.get("Id") != container_id:
        raise ValueError("container identity changed before start")
    if observed.get("Name") not in ("/" + name, name):
        raise ValueError("container name does not match the fresh identity")
    labels = config.get("Labels")
    if not isinstance(labels, dict) or labels.get(CONTAINER_LABEL) != CONTAINER_VALUE:
        raise ValueError("container ownership label is missing")
    if labels.get(f"{CONTAINER_LABEL}.image") != IMAGE_ID:
        raise ValueError("container image ownership label is missing")
    if labels.get(f"{CONTAINER_LABEL}.run") != name:
        raise ValueError("container run ownership label is missing")
    if labels.get(f"{CONTAINER_LABEL}.owner") != str(uid):
        raise ValueError("container owner label is missing")
    if observed.get("Image") != IMAGE_ID:
        raise ValueError("container resolved image differs from the pinned digest")
    if config.get("Image") != IMAGE_ID:
        raise ValueError("container requested an unexpected image")
    if config.get("Entrypoint") != ["/usr/bin/env"]:
        raise ValueError("container entrypoint is not /usr/bin/env")
    if config.get("LoaderEnvironmentSafe") is not True:
        raise ValueError("container initial loader environment is unsafe")
    expected_command = planned_command(input_dir, output_dir, profile)[1:]
    if config.get("Cmd") != expected_command:
        raise ValueError("container command differs from the reviewed runner command")
    expected_args = expected_command
    if config.get("User") != f"{uid}:{gid}":
        raise ValueError("container user differs from invoking user")
    if config.get("WorkingDir") != "/output":
        raise ValueError("container working directory differs")
    if config.get("Volumes") not in (None, {}):
        raise ValueError("container declares unexpected volumes")
    if config.get("Healthcheck") not in (None, {"Test": ["NONE"]}):
        raise ValueError("container healthcheck is not disabled")
    if observed.get("Path") != "/usr/bin/env" or observed.get("Args") != expected_args:
        raise ValueError("container effective path/args differ")
    if host.get("Runtime") != "runc":
        raise ValueError("container runtime is not explicit runc")
    if host.get("NetworkMode") != "none":
        raise ValueError("container network is not disabled")
    if host.get("IpcMode") != "none":
        raise ValueError("container IPC namespace is not isolated")
    if host.get("PidMode") != "":
        raise ValueError("container PID namespace is not private")
    if host.get("UTSMode") != "":
        raise ValueError("container UTS namespace is not private")
    if host.get("CgroupnsMode") != "private" or host.get("UsernsMode") != "":
        raise ValueError("container cgroup namespace is not private")
    if host.get("Privileged") is not False:
        raise ValueError("privileged mode is enabled")
    if host.get("ReadonlyRootfs") is not True:
        raise ValueError("container rootfs is writable")
    if host.get("CapAdd") not in (None, []):
        raise ValueError("container adds capabilities")
    if set(_as_list(host.get("CapDrop"))) != {"ALL"}:
        raise ValueError("container does not drop all capabilities")
    security = set(str(item) for item in _as_list(host.get("SecurityOpt")))
    if security not in ({"no-new-privileges=true"}, {"no-new-privileges"}):
        raise ValueError("no-new-privileges is not enabled")
    if (
        host.get("Devices") not in (None, [])
        or host.get("DeviceRequests") not in (None, [])
        or host.get("DeviceCgroupRules") not in (None, [])
        or host.get("Links") not in (None, [])
        or host.get("VolumesFrom") not in (None, [])
        or host.get("PortBindings") not in (None, {})
    ):
        raise ValueError("container has device mappings or requests")
    if host.get("AutoRemove") is not False:
        raise ValueError("container AutoRemove must be disabled")
    restart = host.get("RestartPolicy")
    if not isinstance(restart, dict) or restart.get("Name") != "no":
        raise ValueError("container restart policy differs")
    if restart.get("MaximumRetryCount") != 0:
        raise ValueError("container restart retry count differs")
    for key in (
        "GroupAdd", "ExtraHosts", "LxcConf", "Binds", "StorageOpt", "Sysctls",
        "CgroupParent", "Annotations", "ContainerIDFile", "Ulimits",
    ):
        if host.get(key):
            raise ValueError(f"unexpected effective host option: {key}")
    if host.get("PublishAllPorts") is not False or host.get("Init"):
        raise ValueError("unexpected port publishing/init process")
    for key, value in (
        ("PidsLimit", MAX_PIDS), ("Memory", MAX_MEMORY),
        ("MemorySwap", MAX_MEMORY), ("NanoCpus", 2_000_000_000),
    ):
        if type(host.get(key)) is not int or host[key] != value:
            raise ValueError(f"container resource limit differs: {key}")
    if str(host.get("CpusetCpus", "")) != cpuset:
        raise ValueError("container CPU affinity differs")
    mounts = observed.get("Mounts")
    if not isinstance(mounts, list):
        raise ValueError("container mounts are unavailable")
    binds: dict[str, dict[str, object]] = {}
    tmpfs: list[str] = []
    for mount in mounts:
        if not isinstance(mount, dict):
            raise ValueError("malformed container mount")
        destination = _mount_destination(mount)
        kind = mount.get("Type")
        if kind == "bind":
            if destination in binds:
                raise ValueError("duplicate container bind destination")
            binds[destination] = mount
        elif kind == "tmpfs":
            if mount.get("RW") is not True:
                raise ValueError("compiler tmpfs is not writable")
            tmpfs.append(destination)
        else:
            raise ValueError("unexpected container mount type")
    if len(binds) != 2 or set(binds) != {"/input", "/output"} or tmpfs not in ([], ["/tmp"]):
        raise ValueError("container mounts differ from the two reviewed binds and /tmp")
    input_mount = binds["/input"]
    output_mount = binds["/output"]
    if input_mount.get("RW") is not False or output_mount.get("RW") is not True:
        raise ValueError("container bind modes are not input readonly/output writable")
    if any(mount.get("Propagation") != "rprivate" for mount in (input_mount, output_mount)):
        raise ValueError("container bind mount propagation is not private")
    if input_mount.get("Source") != str(input_dir):
        raise ValueError("container input source changed")
    if output_mount.get("Source") != str(output_dir):
        raise ValueError("container output source changed")
    declared = host.get("Mounts")
    if not isinstance(declared, list) or len(declared) != 2 \
            or any(not isinstance(item, dict) for item in declared):
        raise ValueError("effective bind declarations differ")
    for mount, target, source, readonly in (
        (next((item for item in declared if item.get("Target") == "/input"), {}),
         "/input", input_dir, True),
        (next((item for item in declared if item.get("Target") == "/output"), {}),
         "/output", output_dir, False),
    ):
        if mount.get("Type") != "bind" or mount.get("Source") != str(source) \
                or mount.get("Target") != target or mount.get("ReadOnly", False) is not readonly:
            raise ValueError("effective bind declaration source/mode differs")
        if mount.get("VolumeOptions") or mount.get("TmpfsOptions"):
            raise ValueError("unexpected non-bind mount options")
        options = mount.get("BindOptions") or {}
        if not isinstance(options, dict) or options.get("Propagation", "") not in ("", "rprivate"):
            raise ValueError("bind propagation is not private")
    tmpfs_options = host.get("Tmpfs")
    if not isinstance(tmpfs_options, dict) or set(tmpfs_options) != {"/tmp"} \
            or set(str(tmpfs_options["/tmp"]).split(",")) != {
                "rw", "nosuid", "nodev", "noexec", f"size={TMPFS_SIZE}"
            }:
        raise ValueError("compiler tmpfs options/size differ")
    if (
        state.get("Status") != "created" or state.get("Running") is not False
        or state.get("Paused") is not False or state.get("Restarting") is not False
        or state.get("Dead") is not False or state.get("Pid") != 0
        or state.get("OOMKilled") is not False or state.get("Error") != ""
        or state.get("StartedAt") != ZERO_TIME or state.get("FinishedAt") != ZERO_TIME
        or state.get("ExitCode") != 0 or observed.get("RestartCount") != 0
    ):
        raise ValueError("container is not fresh and never-started")


def validate_image(
    image: dict[str, object], expected_layers: list[object] | None = None
) -> list[str]:
    if image.get("Id") != IMAGE_ID:
        raise ValueError("cached image ID does not match the pinned digest")
    if image.get("Os") != "linux" or image.get("Architecture") != "arm64":
        raise ValueError("cached image is not Linux arm64")
    if type(image.get("Size")) is not int or not 0 < image["Size"] <= 16 * 1024**3:
        raise ValueError("cached image size is missing or unbounded")
    config = image.get("Config") or {}
    if not isinstance(config, dict):
        raise ValueError("cached image config is malformed")
    if config.get("LoaderEnvironmentSafe") is not True:
        raise ValueError("cached image initial loader environment is unsafe")
    if config.get("User") not in ("", None):
        raise ValueError("cached image has an unexpected default user")
    if config.get("WorkingDir") != "/workspace":
        raise ValueError("cached image working directory differs")
    if config.get("Entrypoint") not in (None, []):
        raise ValueError("cached image has a default entrypoint")
    if config.get("Cmd") != ["bash"]:
        raise ValueError("cached image default command differs")
    if config.get("Volumes") not in (None, {}):
        raise ValueError("cached image declares volumes")
    if config.get("Healthcheck") not in (None, {}):
        raise ValueError("cached image declares a healthcheck")
    if config.get("OnBuild") not in (None, []):
        raise ValueError("cached image declares on-build hooks")
    rootfs = image.get("RootFS")
    if not isinstance(rootfs, dict) or rootfs.get("Type") != "layers":
        raise ValueError("cached image RootFS metadata is malformed")
    layers = rootfs.get("Layers")
    if (
        not isinstance(layers, list) or not 0 < len(layers) <= 256
        or any(not isinstance(layer, str) or
               not re.fullmatch(r"sha256:[0-9a-f]{64}", layer) for layer in layers)
    ):
        raise ValueError("cached image RootFS layers are malformed")
    if expected_layers is not None and layers != expected_layers:
        raise ValueError("cached image RootFS layers differ from the preparation receipt")
    return layers


def cleanup_container(
    docker: DockerCLI, container_id: str, name: str, uid: int
) -> dict[str, object]:
    outcome: dict[str, object] = {"attempted": True, "stopped": False, "removed": False}
    def require_owned(observed):
        config = observed.get("Config", {})
        if not isinstance(config, dict):
            raise ValueError("cleanup config is malformed")
        labels = config.get("Labels", {}) if isinstance(config, dict) else {}
        if (
            observed.get("Id") != container_id
            or not re.fullmatch(r"[0-9a-f]{64}", container_id)
            or observed.get("Name") not in ("/" + name, name)
            or observed.get("Image") != IMAGE_ID
            or config.get("Image") != IMAGE_ID
            or not isinstance(labels, dict)
            or labels.get(CONTAINER_LABEL) != CONTAINER_VALUE
            or labels.get(f"{CONTAINER_LABEL}.image") != IMAGE_ID
            or labels.get(f"{CONTAINER_LABEL}.run") != name
            or labels.get(f"{CONTAINER_LABEL}.owner") != str(uid)
        ):
            raise ValueError("cleanup identity/ownership recheck failed")
    try:
        observed = docker.inspect(container_id)
        require_owned(observed)
        state = observed.get("State", {})
        if not isinstance(state, dict):
            raise ValueError("cleanup state is malformed")
        if state.get("Running"):
            try:
                docker.stop(container_id)
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                outcome["stop_error"] = str(error)
            after_stop = docker.inspect(container_id)
            require_owned(after_stop)
            if after_stop.get("State", {}).get("Running"):
                docker.kill(container_id)
                outcome["kill_used"] = True
        stopped = docker.inspect(container_id)
        require_owned(stopped)
        stopped_state = stopped.get("State", {})
        if (
            stopped.get("Id") != container_id
            or not isinstance(stopped_state, dict)
            or stopped_state.get("Running") is not False
            or stopped_state.get("Status") not in ("created", "exited", "dead")
            or stopped_state.get("Pid") != 0
            or stopped_state.get("Restarting") is not False
            or stopped_state.get("Paused") is not False
        ):
            raise ValueError("container was not proven stopped")
        outcome["stopped"] = True
        outcome["stopped_identity"] = {
            "id": stopped["Id"], "name": stopped["Name"], "image": stopped["Image"],
            "labels": stopped["Config"]["Labels"], "state": stopped_state,
        }
        removed = docker.remove(container_id)
        if removed != container_id:
            raise ValueError("Docker removal identity differs")
        outcome["removed"] = True
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        outcome["error"] = str(error)
    return outcome


def verify_snapshot_dependencies(
    preparation_dir: Path, dependencies: dict[str, dict[str, object]]
) -> None:
    """Independently hash every mapped image file from the verified rootfs tar."""
    prep = preparation_module()
    expected = {
        path.lstrip("/"): identity for path, identity in dependencies.items()
        if not path.startswith("/output/build/")
    }
    if not expected:
        raise ValueError("no image dependency identities to verify")
    deadline = time.monotonic() + MAX_SECONDS
    with prep.identity.ReadOnlyTree(preparation_dir, owned=True) as tree:
        with prep.regular_file(tree, "rootfs.tar", prep.MAX_EXPORT) as (stream, metadata):
            class BoundedTar(tarfile.TarFile):
                validation_deadline = deadline
                snapshot_bytes = metadata.st_size

            found: set[str] = set()
            with BoundedTar.open(
                fileobj=stream, mode="r:", tarinfo=prep.GuardedTarInfo
            ) as archive:
                for member in archive:
                    prep.deadline_check(deadline)
                    name = member.name.removeprefix("./")
                    if name in expected:
                        identity = expected[name]
                        if name in found or not member.isreg() or member.issparse() \
                                or member.size != identity["bytes"]:
                            raise ValueError("mapped dependency snapshot member differs")
                        source = archive.extractfile(member)
                        if source is None or member.size > 128 * 1024 * 1024:
                            raise ValueError("mapped dependency snapshot is unbounded")
                        data = source.read(member.size + 1)
                        if len(data) != member.size or hashlib.sha256(data).hexdigest() != identity["sha256"]:
                            raise ValueError("mapped dependency snapshot hash differs: " + name)
                        found.add(name)
                    archive.members.clear()
            if found != set(expected):
                raise ValueError("mapped dependency is absent from the historical snapshot")


def validate_dependency_identity(path, identity, mapped):
    if (
        not isinstance(identity, dict) or identity.get("resolved_path") != path
        or any(identity.get(field) != mapped[field] for field in ("inode", "device"))
        or any(type(identity.get(field)) is not int for field in ("inode", "device"))
        or type(identity.get("bytes")) is not int
        or not 0 < identity["bytes"] <= 128 * 1024 * 1024
        or not re.fullmatch(r"[0-9a-f]{64}", str(identity.get("sha256", "")))
    ):
        raise ValueError("historical runner mapped file path/inode/hash identity differs")


def validate_runner_result(
    result: object, output_dir: Path, source_hashes: dict[str, str],
    preparation_dir: Path,
    profile: str = "loader-order",
) -> dict[str, object]:
    names = source_names(profile)
    if not isinstance(result, dict):
        raise ValueError("historical runner result is not an object")
    if result.get("status") != pass_status(profile):
        raise ValueError("historical runner did not report a fixture pass")
    if result.get("profile", "loader-order") != profile:
        raise ValueError("historical runner profile differs from the requested profile")
    if profile == "module-pool" and (
        set(source_hashes) != set(names)
        or type(result.get("rounds")) is not int or result["rounds"] != 20
        or result.get("scope") != "Historical CPU-only synthetic TLS fixture; no CARLA/NVIDIA execution"
    ):
        raise ValueError("historical module-pool source/rounds/scope evidence differs")
    if type(result.get("schema_version")) is not int or result["schema_version"] != 1 \
            or result.get("historical_container_runtime_tested") is not True:
        raise ValueError("historical runner execution evidence is incomplete")
    if result.get("carla_runtime_accepted") is not False or result.get("fault_reproduced") is not False:
        raise ValueError("historical runner promoted the CPU fixture result")
    if result.get("source_sha256") != source_hashes:
        raise ValueError("historical runner source hashes differ")
    if result.get("input") != "/input" or result.get("output") != "/output" \
            or type(result.get("compile_parallel")) is not int \
            or result["compile_parallel"] != 1:
        raise ValueError("historical runner paths/compile bound evidence differs")
    sandbox = result.get("process_sandbox")
    if (
        not isinstance(sandbox, dict)
        or sandbox.get("gpu_devices") != []
        or sandbox.get("uid") != os.geteuid()
        or sandbox.get("gid") != os.getegid()
        or sandbox.get("no_new_privs") != "1"
        or sandbox.get("cpu_affinity") != [
            int(cpu) for cpu in current_identity()[2].split(",")
        ]
        or any(sandbox.get(field) not in ("0000000000000000", "0")
               for field in ("cap_eff", "cap_prm", "cap_bnd"))
    ):
        raise ValueError("historical runner sandbox evidence is incomplete")
    cases = result.get("cases")
    if not isinstance(cases, list) or len(cases) != 9:
        raise ValueError("historical runner did not produce all nine cases")
    modes = POOL_MODES if profile == "module-pool" else ("early", "late", "preload")
    expected_modes = {(repeat, mode) for repeat in range(1, 4) for mode in modes}
    helpers = runner_helpers()
    binary_hashes = result.get("binary_sha256")
    if profile == "module-pool":
        expected_binary_hashes = {
            name: digest(output_dir / "build" / name)
            for name in ("libtls_pool_1.so", "libtls_pool_2.so", "tls_pool_probe")
        }
    else:
        expected_binary_hashes = {
            "module": digest(output_dir / "build/libtls_fixture.so"),
            "probe": digest(output_dir / "build/tls_probe"),
        }
    required_binaries = (
        {f"/output/build/{name}" for name in expected_binary_hashes}
        if profile == "module-pool"
        else {"/output/build/tls_probe", "/output/build/libtls_fixture.so"}
    )
    if binary_hashes != expected_binary_hashes:
        raise ValueError("retained fixture binary hashes differ")
    if result.get("tlsdesc_relocation_verified") is not True:
        raise ValueError("historical runner did not verify TLSDESC relocation")
    initial = result.get("initial_dependencies")
    initial_maps = helpers.parse_maps(regular_bytes(output_dir / "initial.maps", 4 * 1024 * 1024))
    if not isinstance(initial, dict) or set(initial) != set(initial_maps):
        raise ValueError("historical runner initial process maps are incomplete")
    for path, identity in initial.items():
        validate_dependency_identity(path, identity, initial_maps[path])
    dependencies_all = dict(initial)
    seen: set[tuple[object, object]] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("historical runner case is malformed")
        key = (case.get("repeat"), case.get("mode"))
        if type(case.get("repeat")) is not int or not isinstance(case.get("mode"), str) \
                or key in seen or key not in expected_modes:
            raise ValueError("historical runner case set is incomplete or duplicated")
        seen.add(key)
        if type(case.get("exit")) is not int or case["exit"] != 0:
            raise ValueError("historical runner case exit is not zero")
        parsed = case.get("result")
        mode = case.get("mode")
        expected_result = {
            "status": "FIXTURE_PASS", "mode": mode, "threads": 4,
            "iterations": 1000, "unique_tls_addresses": 4,
            "gpu_libraries_mapped": False, "carla_runtime_accepted": False,
        }
        if profile == "module-pool":
            helpers.validate_pool_result(parsed, mode)
        elif parsed != expected_result or any(type(parsed[key]) is not type(value)
                                             for key, value in expected_result.items()):
            raise ValueError("historical runner case result is incomplete")
        maps = case.get("maps")
        case_name = f"{key[0]}-{key[1]}"
        expected_command = [
            "/output/build/tls_probe", key[1], "/output/build/libtls_fixture.so",
            "4", "1000", f"/output/maps/{case_name}.maps",
        ]
        if profile == "module-pool":
            expected_command = [
                "/output/build/tls_pool_probe", mode, "/output/build", "4", "20", "1000",
                f"/output/maps/{case_name}.maps", f"/output/traces/{case_name}.jsonl",
            ]
        if case.get("command") != expected_command:
            raise ValueError("historical runner fixture command differs")
        if maps != f"maps/{case_name}.maps":
            raise ValueError("historical runner case maps are missing")
        maps_data = regular_bytes(output_dir / maps, 4 * 1024 * 1024)
        parsed_maps = helpers.parse_maps(maps_data)
        stdout_path, stderr_path = f"processes/{case_name}.stdout", f"processes/{case_name}.stderr"
        if case.get("stdout") != stdout_path or case.get("stderr") != stderr_path:
            raise ValueError("historical runner case process logs are missing")
        stdout_data = regular_bytes(output_dir / stdout_path, MAX_LOG_BYTES)
        raw_result = (helpers.strict_json(stdout_data) if profile == "module-pool"
                      else json_object(stdout_data.decode(), "probe stdout"))
        if profile == "module-pool":
            helpers.validate_pool_result(raw_result, mode)
        if raw_result != parsed:
            raise ValueError("historical runner stdout disagrees with the recorded result")
        if regular_bytes(output_dir / stderr_path, MAX_LOG_BYTES):
            raise ValueError("successful fixture process emitted unexpected stderr")
        if profile == "module-pool":
            if regular_bytes(output_dir / f"processes/{case_name}.exit", 32) != b"0\n":
                raise ValueError("module-pool process exit evidence differs")
            trace_path = f"traces/{case_name}.jsonl"
            if case.get("trace") != trace_path:
                raise ValueError("module-pool trace path differs")
            summary = helpers.validate_pool_trace(
                regular_bytes(output_dir / trace_path, helpers.MAX_TRACE_BYTES), mode
            )
            if case.get("trace_summary") != summary or any(
                type(case["trace_summary"][key]) is not int for key in summary
            ):
                raise ValueError("module-pool trace summary differs")
        dependencies = case.get("dependencies")
        if not isinstance(dependencies, dict) or set(dependencies) != set(parsed_maps):
            raise ValueError("historical runner dependency identities are missing")
        required = required_binaries | {helpers.EXPECTED_LOADER["path"], helpers.EXPECTED_LIBC["path"]}
        if not required <= set(dependencies):
            raise ValueError("historical runner is missing required fixture/runtime mappings")
        for path, identity in dependencies.items():
            validate_dependency_identity(path, identity, parsed_maps[path])
            if path in dependencies_all and dependencies_all[path] != identity:
                raise ValueError("historical dependencies changed between processes")
            if path.startswith("/output/"):
                if path not in required_binaries:
                    raise ValueError("unexpected mapped output artifact")
                local = output_dir / path.removeprefix("/output/")
                data, metadata = regular_bytes(
                    local, 128 * 1024 * 1024, with_metadata=True
                )
                if hashlib.sha256(data).hexdigest() != identity["sha256"] \
                        or metadata.st_size != identity["bytes"]:
                    raise ValueError("mapped output artifact hash/size differs")
                if profile == "module-pool" and (
                    metadata.st_dev != identity["device"] or metadata.st_ino != identity["inode"]
                ):
                    raise ValueError("mapped output artifact device/inode differs")
            dependencies_all[path] = identity
        for label, expected in (("loader", HISTORICAL_LIBRARIES["ld-linux-aarch64.so.1"]),
                                ("libc", HISTORICAL_LIBRARIES["libc.so.6"])):
            identity = case.get(label)
            mapped_path = f"/usr/lib/aarch64-linux-gnu/{Path(expected['path']).name}"
            if not isinstance(identity, dict) or identity.get("bytes") != expected["bytes"] \
                    or identity.get("sha256") != expected["sha256"] \
                    or identity != {**dependencies.get(mapped_path, {}), "mapped_path": mapped_path}:
                raise ValueError(f"historical runner {label} identity is not pinned")
    if seen != expected_modes:
        raise ValueError("historical runner mode/repetition set is incomplete")
    build_steps = ("compile-module", "compile-probe", "readelf-relocations")
    relocation_steps = ("readelf-relocations",)
    if profile == "module-pool":
        build_steps = ("compile-module-1", "compile-module-2", "compile-probe",
                       "readelf-relocations-1", "readelf-relocations-2")
        relocation_steps = ("readelf-relocations-1", "readelf-relocations-2")
        validate_pool_build_commands(output_dir)
    for name in build_steps:
        if regular_bytes(output_dir / f"build-logs/{name}.exit", 32) != b"0\n":
            raise ValueError("historical fixture build/relocation exit evidence is missing")
        regular_bytes(output_dir / f"build-logs/{name}.stderr", MAX_LOG_BYTES)
        regular_bytes(output_dir / f"build-logs/{name}.stdout", MAX_LOG_BYTES)
    for name in relocation_steps:
        relocations = regular_bytes(output_dir / f"build-logs/{name}.stdout", MAX_LOG_BYTES)
        if b"R_AARCH64_TLSDESC" not in relocations:
            raise ValueError("historical fixture relocation evidence is missing")
    verify_snapshot_dependencies(preparation_dir, dependencies_all)
    return result


def validate_pool_build_commands(output_dir: Path) -> None:
    expected = {}
    for number in (1, 2):
        module = f"/output/build/libtls_pool_{number}.so"
        expected[f"compile-module-{number}"] = [
            "/usr/bin/g++", "-std=c++17", "-O2", "-g", "-DNDEBUG", "-fPIC", "-shared",
            "-Wall", "-Wextra", "-Werror", "-fvisibility=hidden",
            "-ftls-model=global-dynamic", "-mtls-dialect=desc", f"-DTLS_POOL_ID={number}",
            "/input/pool_module.cpp", "-o", module,
        ]
        expected[f"readelf-relocations-{number}"] = ["/usr/bin/readelf", "-rW", module]
    expected["compile-probe"] = [
        "/usr/bin/g++", "-std=c++17", "-O2", "-g", "-DNDEBUG", "-Wall", "-Wextra", "-Werror",
        "/input/pool_probe.cpp", "-pthread", "-ldl", "-o", "/output/build/tls_pool_probe",
    ]
    for name, command in expected.items():
        data = regular_bytes(output_dir / f"build-logs/{name}.command.json", MAX_FILE_BYTES)
        try:
            recorded = json.loads(data)
        except (ValueError, RecursionError) as error:
            raise ValueError(f"module-pool build command is malformed: {error}") from error
        if recorded != command:
            raise ValueError("module-pool build command differs from reviewed command")


def plan(
    receipt: dict[str, object], source_dir: Path, output_dir: Path,
    profile: str = "loader-order",
) -> dict[str, object]:
    names = source_names(profile)
    uid, gid, cpuset = current_identity()
    if not source_dir.is_absolute() or not output_dir.is_absolute() \
            or ".." in source_dir.parts or ".." in output_dir.parts:
        raise ValueError("plan source/output paths must be absolute without traversal")
    source_hashes = {name: digest(source_dir / name) for name in names}
    if any(source_hashes[name] != digest(TLS_SOURCE / name) for name in names):
        raise ValueError("plan source differs from the reviewed fixture")
    result = {
        "schema_version": 1,
        "status": "PLAN_ONLY",
        "historical_container_runtime_tested": False,
        "container_start_attempted": False,
        "execute_required": True,
        "image_id": IMAGE_ID,
        "receipt_status": receipt["status"],
        "source_dir": str(source_dir),
        "output_dir": str(output_dir),
        "source_sha256": source_hashes,
        "image_layers": receipt["image_layers"],
        "runtime": "runc",
        "user": f"{uid}:{gid}",
        "cpuset_cpus": cpuset,
        "network": "none",
        "read_only_rootfs": True,
        "cap_drop": ["ALL"],
        "no_new_privileges": True,
        "cpu_limit": 2,
        "memory_bytes": MAX_MEMORY,
        "memory_swap_bytes": MAX_MEMORY,
        "pids_limit": MAX_PIDS,
        "wall_time_seconds": MAX_SECONDS,
        "tmpfs": f"/tmp:rw,nosuid,nodev,noexec,size={TMPFS_SIZE}",
        "binds": [{"target": "/input", "readonly": True},
                  {"target": "/output", "readonly": False}],
        "command": planned_command(source_dir, output_dir, profile),
        "source_files": list(names),
        "modes": list(POOL_MODES) if profile == "module-pool" else ["early", "late", "preload"],
        "repetitions": 3,
        "threads": 4,
        "iterations": 1000,
        "carla_runtime_accepted": False,
        "fault_reproduced": False,
    }
    if profile == "module-pool":
        result.update(profile=profile, rounds=20)
    return result


def execute(
    receipt: dict[str, object], source_dir: Path, output_root: Path,
    preparation_dir: Path,
    profile: str = "loader-order",
) -> dict[str, object]:
    names = source_names(profile)
    uid, gid, cpuset = current_identity()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_root = ensure_private_directory(output_root, "output root")
    run_dir = output_root / f"tls-historical-cpu-{stamp}-{uuid.uuid4().hex}"
    with directory_fd(output_root) as parent:
        os.mkdir(run_dir.name, mode=0o700, dir_fd=parent)
    require_user_owned(run_dir, "run directory", private=True)
    output_dir = run_dir / "output"
    with directory_fd(run_dir) as parent:
        os.mkdir("output", mode=0o700, dir_fd=parent)
    require_user_owned(output_dir, "output directory", private=True)
    name = run_dir.name
    container_id = ""
    start_attempted = False
    create_attempted = False
    source_hashes: dict[str, str] = {}
    report: dict[str, object] = {
        "schema_version": 1,
        "status": "RUNNING",
        "scope": "Historical CPU-only synthetic TLS fixture; no CARLA or GPU execution",
        "image_id": IMAGE_ID,
        "container_name": name,
        "run_dir": str(run_dir),
        "output_dir": str(output_dir),
        "source_sha256": {},
        "carla_runtime_accepted": False,
        "fault_reproduced": False,
        "historical_container_runtime_tested": False,
        "container_start_attempted": False,
        "receipt": receipt,
    }
    if profile == "module-pool":
        report.update(profile=profile, rounds=20)
    docker: DockerCLI | None = None
    try:
        input_dir, source_hashes = copy_snapshot(source_dir, run_dir, profile)
        report["source_sha256"] = source_hashes
        if any(source_hashes[name] != digest(TLS_SOURCE / name) for name in names):
            raise ValueError("source override differs from the reviewed fixture source")
        docker = DockerCLI(run_dir)
        image = docker.image_inspect()
        (run_dir / "image-inspect.json").write_text(json.dumps(image, indent=2) + "\n")
        image_layers = validate_image(image, receipt["image_layers"])
        report["image_layers"] = image_layers
        create_attempted = True
        container_id = docker.create(create_arguments(name, input_dir, output_dir, profile=profile))
        report["container_id"] = container_id
        pre = docker.inspect(container_id)
        (run_dir / "container-inspect-pre.json").write_text(json.dumps(pre, indent=2) + "\n")
        validate_container_inspect(
            pre, name, container_id, input_dir, output_dir, uid, gid, cpuset, profile
        )
        with (run_dir / "container.stdout").open("w", encoding="utf-8") as stdout, (
            run_dir / "container.stderr"
        ).open("w", encoding="utf-8") as stderr:
            start_attempted = True
            report["container_start_attempted"] = True
            exit_code = docker.start_attached(container_id, stdout, stderr)
        for log_name in ("container.stdout", "container.stderr"):
            if (run_dir / log_name).stat().st_size > MAX_LOG_BYTES:
                raise ValueError(f"{log_name} exceeds output bound")
        post = docker.inspect(container_id)
        (run_dir / "container-inspect-post.json").write_text(json.dumps(post, indent=2) + "\n")
        verify_snapshot_hashes(input_dir, source_hashes, profile)
        report["historical_container_runtime_tested"] = start_attempted
        report["container_exit"] = exit_code
        result_path = output_dir / "result.json"
        if not result_path.is_file():
            raise ValueError("historical runner did not produce result.json")
        result = json_object(
            regular_bytes(result_path, MAX_JSON_BYTES).decode(), "runner result",
            allow_object_list=profile == "loader-order",
        )
        report["runner_result"] = result
        validate_runner_result(result, output_dir, source_hashes, preparation_dir, profile)
        if validate_preparation_receipt(preparation_dir) != receipt:
            raise ValueError("preparation receipt changed during the comparison")
        if exit_code != 0:
            raise ValueError(f"historical container exited with {exit_code}")
        post_state = post.get("State", {})
        if not isinstance(post_state, dict) or post_state.get("ExitCode") != 0 \
                or post_state.get("OOMKilled") is not False or post_state.get("Dead") is not False \
                or post_state.get("Running") is not False or post_state.get("Status") != "exited" \
                or post_state.get("Pid") != 0 or post_state.get("Error") != "" \
                or post_state.get("Paused") is not False or post_state.get("Restarting") is not False \
                or post_state.get("StartedAt") in (None, ZERO_TIME) \
                or post_state.get("FinishedAt") in (None, ZERO_TIME) \
                or post.get("RestartCount") != 0:
            raise ValueError("historical container exit state is not a clean zero exit")
        report["status"] = pass_status(profile)
    except (OSError, ValueError, subprocess.SubprocessError, KeyError, TypeError,
            IndexError, UnicodeError, tarfile.TarError) as error:
        report.update(
            status="HISTORICAL_CPU_FIXTURE_FAIL",
            error=str(error),
            historical_container_runtime_tested=start_attempted,
        )
    finally:
        cleanup = {"attempted": False, "stopped": False, "removed": False}
        if create_attempted and not container_id and docker is not None:
            try:
                candidate = docker.inspect(name)
                candidate_id = candidate.get("Id")
                if not isinstance(candidate_id, str) or not re.fullmatch(r"[0-9a-f]{64}", candidate_id):
                    raise ValueError("cannot recover a valid fresh container identity")
                validate_container_inspect(
                    candidate, name, candidate_id, input_dir, output_dir, uid, gid, cpuset, profile
                )
                container_id = candidate_id
                report["container_id"] = container_id
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                cleanup = {
                    "attempted": True, "stopped": False, "removed": False,
                    "error": f"create outcome could not be recovered: {error}",
                }
        if container_id and docker is not None:
            try:
                final_observation = docker.inspect(container_id)
                (run_dir / "container-inspect-final.json").write_text(
                    json.dumps(final_observation, indent=2) + "\n"
                )
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                report["final_inspect_error"] = str(error)
            cleanup = cleanup_container(docker, container_id, name, uid)
        report["cleanup"] = cleanup
        report["container_cleaned"] = bool(cleanup.get("removed"))
        if report["status"] == pass_status(profile) and not cleanup.get("removed"):
            report["status"] = "HISTORICAL_CPU_FIXTURE_FAIL"
            report["error"] = "container cleanup did not complete"
        (run_dir / "launcher-result.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="create and start the reviewed CPU fixture")
    parser.add_argument(
        "--preparation-dir",
        type=Path,
        default=ROOT / "artifacts/carla-tls-preparation",
    )
    parser.add_argument("--source-dir", type=Path, default=TLS_SOURCE)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts/carla-tls-historical-cpu")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--iterations", type=int, default=1000)
    parser.add_argument("--profile", choices=PROFILES, default="loader-order")
    args = parser.parse_args(argv)
    try:
        validate_limits(args.repetitions, args.threads, args.iterations)
        receipt = validate_preparation_receipt(args.preparation_dir)
        if not args.execute:
            print(json.dumps(plan(receipt, args.source_dir, args.output_dir, args.profile), indent=2))
            return 0
        result = execute(receipt, args.source_dir, args.output_dir, args.preparation_dir, args.profile)
        print(json.dumps(result, indent=2))
        return 0 if result["status"] == pass_status(args.profile) else 2
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(json.dumps({
            "schema_version": 1, "status": "BLOCKED", "error": str(error),
            "historical_container_runtime_tested": False,
            "carla_runtime_accepted": False, "fault_reproduced": False,
        }))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
