#!/usr/bin/env python3
"""Prepare a bounded historical Docker filesystem snapshot without starting it."""

import argparse
from contextlib import contextmanager, ExitStack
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


_spec = importlib.util.spec_from_file_location(
    "tls_static_identity", Path(__file__).with_name("check_tls_historical_runtime.py"))
identity = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(identity)
require = identity.require
HISTORICAL_IMAGE = identity.HISTORICAL_IMAGE
LIBRARIES = identity.LIBRARIES
ROOT = Path(__file__).resolve().parents[2]
OUTPUT_ROOT = ROOT / "artifacts/carla-tls-runtime"
DOCKER_ENDPOINT = "unix:///var/run/docker.sock"
LABEL = "org.carla.tls-runtime-snapshot"
OWNER_LABEL = "org.carla.tls-runtime-owner"
MAX_JSON = 1024 * 1024
MAX_JSON_DEPTH = 32
MAX_JSON_NODES = 100_000
MAX_EXPORT = 16 * 1024**3
DEFAULT_EXPORT = 8 * 1024**3
MIN_FREE = 256 * 1024**2
MAX_SECONDS = 1800
MAX_MEMBERS = 1_000_000
MAX_TAR_METADATA = 65536
CHUNK = 1024 * 1024
ZERO_TIME = "0001-01-01T00:00:00Z"
FIELDS = ("st_dev", "st_ino", "st_mode", "st_uid", "st_gid", "st_size",
          "st_mtime_ns", "st_ctime_ns", "st_nlink")

# Explicit projections keep private Config.Env and daemon details out of output.
IMAGE_FORMAT = (
    '{"Id":{{json .Id}},"Os":{{json .Os}},"Architecture":{{json .Architecture}},'
    '"Size":{{json .Size}},"RootFS":{{json .RootFS}},"Config":{'
    '"User":{{json (index .Config "User")}},"WorkingDir":{{json .Config.WorkingDir}},'
    '"Entrypoint":{{json (index .Config "Entrypoint")}},"Cmd":{{json .Config.Cmd}},'
    '"Volumes":{{json (index .Config "Volumes")}},'
    '"Healthcheck":{{json (index .Config "Healthcheck")}},'
    '"OnBuild":{{json (index .Config "OnBuild")}}}}'
)
CONTAINER_FORMAT = (
    '{"Id":{{json .Id}},"Name":{{json .Name}},"Image":{{json .Image}},'
    '"Path":{{json .Path}},"Args":{{json (index . "Args")}},"State":{{json .State}},'
    '"RestartCount":{{json .RestartCount}},"Mounts":{{json .Mounts}},'
    '"HostConfig":{{json .HostConfig}},"Config":{'
    '"Image":{{json .Config.Image}},"User":{{json .Config.User}},'
    '"WorkingDir":{{json .Config.WorkingDir}},'
    '"Entrypoint":{{json .Config.Entrypoint}},"Cmd":{{json (index .Config "Cmd")}},'
    '"Volumes":{{json (index .Config "Volumes")}},'
    '"Healthcheck":{{json (index .Config "Healthcheck")}},'
    '"Labels":{{json .Config.Labels}}}}'
)


def stable(before, after):
    require(all(getattr(before, key) == getattr(after, key) for key in FIELDS),
            "input changed during validation")


def check_owned(metadata, regular=False):
    identity.ReadOnlyTree.check_owner(metadata)
    if regular:
        require(stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1,
                "snapshot input must be a regular file with one link")
    require(not metadata.st_mode & 0o022, "snapshot input is writable by another user")


@contextmanager
def regular_file(tree, relative, limit):
    """Pin regular inodes before opening them for I/O; never open a device."""
    require(relative in {"rootfs.tar", "provenance.json"}
            or relative in {f"libraries/{name}" for name in LIBRARIES},
            "unexpected snapshot path")
    with ExitStack() as stack:
        directory = tree.fd
        directories = []
        parts = relative.split("/")
        for part in parts[:-1]:
            parent = directory
            directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                dir_fd=parent)
            stack.callback(os.close, directory)
            metadata = os.fstat(directory)
            check_owned(metadata)
            directories.append((parent, part, directory, metadata))
        pin = os.open(parts[-1], os.O_PATH | os.O_NOFOLLOW, dir_fd=directory)
        stack.callback(os.close, pin)
        before = os.fstat(pin)
        check_owned(before, regular=True)
        require(0 < before.st_size <= limit, "snapshot file exceeds size bound")
        fd = os.open(f"/proc/self/fd/{pin}", os.O_RDONLY | os.O_NONBLOCK)
        stack.callback(os.close, fd)
        stable(before, os.fstat(fd))
        with os.fdopen(os.dup(fd), "rb") as stream:
            yield stream, before
            stable(before, os.fstat(fd))
            # A renamed/replaced pathname must not validate against the old inode.
            stable(before, os.stat(parts[-1], dir_fd=directory, follow_symlinks=False))
            for parent, part, component, metadata in directories:
                stable(metadata, os.fstat(component))
                stable(metadata, os.stat(part, dir_fd=parent, follow_symlinks=False))


def deadline_check(deadline):
    require(time.monotonic() <= deadline, "snapshot validation timed out")


def hash_stream(stream, limit, deadline):
    digest = hashlib.sha256()
    total = 0
    while True:
        deadline_check(deadline)
        block = stream.read(CHUNK)
        if not block:
            break
        total += len(block)
        require(total <= limit, "snapshot exceeds byte bound")
        digest.update(block)
    return {"path": "rootfs.tar", "bytes": total, "sha256": digest.hexdigest()}


class GuardedTarInfo(tarfile.TarInfo):
    """Bound metadata before tarfile processes extensions or sparse maps."""

    def _proc_member(self, archive):
        archive.header_count = getattr(archive, "header_count", 0) + 1
        deadline_check(archive.validation_deadline)
        require(archive.header_count <= MAX_MEMBERS, "too many tar headers")
        require(0 <= self.size <= archive.snapshot_bytes, "unbounded tar member")
        extended = self.type in (
            tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK,
            tarfile.XHDTYPE, tarfile.SOLARIS_XHDTYPE)
        require(self.type not in (tarfile.XGLTYPE, tarfile.GNUTYPE_SPARSE),
                "global/sparse tar metadata is not supported")
        archive.pending_headers = getattr(archive, "pending_headers", 0) + 1 if extended else 0
        require(archive.pending_headers <= 8, "nested tar metadata exceeds bound")
        require(not extended or self.size <= MAX_TAR_METADATA,
                "tar extended metadata exceeds bound")
        return super()._proc_member(archive)

    def _proc_gnusparse_00(self, *args):
        raise ValueError("sparse tar metadata is not supported")

    _proc_gnusparse_01 = _proc_gnusparse_00
    _proc_gnusparse_10 = _proc_gnusparse_00


def read_samples(stream, tar_bytes, deadline):
    """Read selected regular members only; do not apply any archive metadata."""
    selected = {value["path"].lstrip("/"): name for name, value in LIBRARIES.items()}
    samples = {}
    # TarFile reads the first header during construction; set guard attributes
    # before that read through a small, per-invocation subclass.
    class BoundedTar(tarfile.TarFile):
        validation_deadline = deadline
        snapshot_bytes = tar_bytes

    with BoundedTar.open(fileobj=stream, mode="r:", tarinfo=GuardedTarInfo) as archive:
        # Drop the index as we go. No member is extracted to a filesystem.
        for count, member in enumerate(archive, 1):
            deadline_check(deadline)
            require(count <= MAX_MEMBERS, "too many tar members")
            require(0 <= member.size <= tar_bytes
                    and member.offset_data + member.size <= tar_bytes,
                    "tar member extends outside snapshot")
            name = member.name
            canonical = name[2:] if name.startswith("./") else name
            require(not name.startswith("/") and "\x00" not in name
                    and ".." not in name.split("/"),
                    "unsafe tar member name")
            if canonical in selected:
                require(name in (canonical, "./" + canonical),
                        "noncanonical selected tar member")
                key = selected[canonical]
                require(key not in samples, "duplicate selected tar member")
                require(member.isreg() and not member.issparse()
                        and member.size == LIBRARIES[key]["bytes"],
                        "selected member must be a bounded regular library")
                source = archive.extractfile(member)
                require(source is not None, "missing selected tar contents")
                data = source.read(identity.MAX_LIBRARY + 1)
                require(len(data) == member.size, "truncated selected tar member")
                identity.inspect_library(data, LIBRARIES[key])
                samples[key] = data
            archive.members.clear()
        require(1024 <= tar_bytes - archive.offset <= 10240,
                "missing or excessive tar end padding")
        stream.seek(archive.offset)
        require(not any(stream.read(10241)), "nonzero data after tar end")
    require(set(samples) == set(LIBRARIES), "missing selected tar libraries")
    return samples


def json_object(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate JSON field")
            result[key] = value
        return result

    try:
        value = json.loads(data, object_pairs_hook=unique)
    except RecursionError as error:
        raise ValueError("JSON nesting exceeds parser bound") from error
    require(isinstance(value, dict), "expected a JSON object")
    pending, visited = [(value, 0)], 0
    while pending:
        item, depth = pending.pop()
        visited += 1
        require(depth <= MAX_JSON_DEPTH, "JSON nesting exceeds parser bound")
        children = item.values() if isinstance(item, dict) else item if isinstance(item, list) else ()
        require(visited + len(pending) + len(children) <= MAX_JSON_NODES,
                "JSON structure exceeds node bound")
        pending.extend((child, depth + 1) for child in children)
    return value


def validate_prepared_snapshot(path):
    """Rehash a user-owned receipt, complete tar and both samples; return receipt.

    This is a bounded point-in-time check, not a signature or a Docker launch.
    Callers must retain their own isolation checks and use the pinned image ID.
    """
    deadline = time.monotonic() + MAX_SECONDS
    with identity.ReadOnlyTree(Path(path), owned=True) as tree:
        root_metadata = os.fstat(tree.fd)
        check_owned(root_metadata)
        observed = []
        with regular_file(tree, "provenance.json", MAX_JSON) as (stream, metadata):
            receipt_bytes = stream.read(MAX_JSON + 1)
            receipt = json_object(receipt_bytes)
            observed.append(("provenance.json", metadata, MAX_JSON))
        require(type(receipt.get("schema_version")) is int
                and receipt["schema_version"] == 1
                and receipt.get("status") == "RUNTIME_SNAPSHOT_VERIFIED",
                "snapshot receipt is not verified")
        require(receipt.get("image_id") == HISTORICAL_IMAGE
                and receipt.get("os") == "linux"
                and receipt.get("architecture") == "arm64",
                "historical image identity differs")
        layers = receipt.get("image_layers")
        require(isinstance(layers, list) and 0 < len(layers) <= 256
                and all(isinstance(item, str)
                        and re.fullmatch(r"sha256:[0-9a-f]{64}", item) for item in layers),
                "invalid image layers")
        require(isinstance(receipt.get("source_container_id"), str)
                and re.fullmatch(r"[0-9a-f]{64}", receipt["source_container_id"]),
                "invalid source container ID")
        require(receipt.get("source_container_started") is False
                and receipt.get("source_container_removed") is True
                and receipt.get("historical_container_runtime_tested") is False
                and receipt.get("carla_runtime_accepted") is False,
                "receipt runtime/cleanup state differs")
        with regular_file(tree, "rootfs.tar", MAX_EXPORT) as (stream, metadata):
            observed.append(("rootfs.tar", metadata, MAX_EXPORT))
            snapshot = hash_stream(stream, MAX_EXPORT, deadline)
            require(receipt.get("snapshot") == snapshot, "snapshot hash/size/path mismatch")
            stream.seek(0)
            samples = read_samples(stream, metadata.st_size, deadline)
        libraries = receipt.get("libraries")
        require(isinstance(libraries, dict) and set(libraries) == set(LIBRARIES),
                "unexpected library receipt")
        for name, expected in LIBRARIES.items():
            relative = f"libraries/{name}"
            require(libraries[name] == {"path": relative, "bytes": expected["bytes"],
                                       "sha256": expected["sha256"]},
                    "library receipt identity/path mismatch")
            with regular_file(tree, relative, identity.MAX_LIBRARY) as (stream, metadata):
                observed.append((relative, metadata, identity.MAX_LIBRARY))
                data = stream.read(identity.MAX_LIBRARY + 1)
                identity.inspect_library(data, expected)
                require(data == samples[name], "sample differs from complete tar")
        # Detect concurrent receipt changes over the whole validation window.
        with regular_file(tree, "provenance.json", MAX_JSON) as (stream, _):
            require(stream.read(MAX_JSON + 1) == receipt_bytes,
                    "receipt changed during validation")
        for relative, metadata, limit in observed:
            with regular_file(tree, relative, limit) as (_, current_metadata):
                stable(metadata, current_metadata)
        stable(root_metadata, os.fstat(tree.fd))
        with identity.ReadOnlyTree(Path(path), owned=True) as current:
            require((os.fstat(current.fd).st_dev, os.fstat(current.fd).st_ino)
                    == (os.fstat(tree.fd).st_dev, os.fstat(tree.fd).st_ino),
                    "snapshot directory changed during validation")
    return receipt


class DockerCommandError(ValueError):
    """Only fixed operation/category labels and a numeric exit code are public."""

    def __init__(self, operation, exit_code, classification):
        self.diagnostic = {
            "operation": operation, "exit_code": exit_code,
            "classification": classification,
        }
        super().__init__(
            f"Docker {operation} failed: exit_code={exit_code}, "
            f"classification={classification} (raw diagnostics withheld)")


def classify_docker_error(operation, exit_code, stderr):
    """Classify bounded private stderr without returning any of its content."""
    message = bytes(stderr).lower()
    if operation in ("image inspect", "container inspect") and (
            b"template parsing error" in message
            or b"template:" in message and b"executing" in message):
        return "INSPECT_TEMPLATE_ERROR"
    if b"permission denied" in message:
        return "PERMISSION_DENIED"
    if (b"cannot connect to the docker daemon" in message
            or b"is the docker daemon running" in message
            or b"error during connect" in message):
        return "DAEMON_UNAVAILABLE"
    if operation == "image inspect" and b"no such image" in message:
        return "IMAGE_NOT_FOUND"
    if operation == "container inspect" and b"no such container" in message:
        return "CONTAINER_NOT_FOUND"
    if b"unknown flag:" in message or b"unknown shorthand flag:" in message:
        return "UNSUPPORTED_OPTION"
    return "PROCESS_SIGNAL" if exit_code < 0 else "DOCKER_COMMAND_FAILED"


class Docker:
    """Bounded, local-only Docker CLI transport; never invokes a shell."""

    def __init__(self, run):
        binary = shutil.which("docker", path="/usr/bin:/usr/local/bin:/bin")
        require(binary is not None, "Docker CLI is not available")
        self.run = run
        self.prefix = [binary, "--host", DOCKER_ENDPOINT,
                       "--config", str(run / "docker-config")]

    def call(self, args, timeout=30, output=None, limit=MAX_JSON):
        allowed = {("info",), ("image", "inspect"), ("container", "create"),
                   ("container", "inspect"), ("container", "export"), ("container", "rm")}
        require(tuple(args[:1]) in allowed or tuple(args[:2]) in allowed,
                "Docker operation is outside preparation scope")
        operation = " ".join(args[:1] if args[0] == "info" else args[:2])
        deadline = time.monotonic() + timeout
        result, stderr, total = bytearray(), bytearray(), 0
        digest = hashlib.sha256()
        with subprocess.Popen(
                self.prefix + args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, env={"PATH": "/usr/bin:/usr/local/bin:/bin"},
                close_fds=True) as process:
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ, "stdout")
                    selector.register(process.stderr, selectors.EVENT_READ, "stderr")
                    while selector.get_map():
                        deadline_check(deadline)
                        for key, _ in selector.select(min(0.25, max(0, deadline - time.monotonic()))):
                            block = os.read(key.fileobj.fileno(), CHUNK)
                            if not block:
                                selector.unregister(key.fileobj)
                                continue
                            if key.data == "stderr":
                                require(len(stderr) + len(block) <= 65536,
                                        "Docker diagnostics exceed bound")
                                stderr.extend(block)
                                continue
                            total += len(block)
                            require(total <= limit, "Docker output exceeds byte bound")
                            if output is None:
                                result.extend(block)
                            else:
                                available = os.fstatvfs(output.fileno())
                                require(available.f_bavail * available.f_frsize
                                        >= len(block) + MIN_FREE, "insufficient snapshot disk reserve")
                                output.write(block)
                                digest.update(block)
                remaining = max(0.001, deadline - time.monotonic())
                exit_code = process.wait(timeout=remaining)
                if exit_code != 0:
                    raise DockerCommandError(
                        operation, exit_code, classify_docker_error(operation, exit_code, stderr))
            except BaseException:
                process.kill()
                process.wait(timeout=5)
                raise
        if output is None:
            return bytes(result)
        return {"path": "rootfs.tar", "bytes": total, "sha256": digest.hexdigest()}

    def inspect(self, container):
        return json_object(self.call(
            ["container", "inspect", "--format", CONTAINER_FORMAT, container]))


def validate_image(image):
    require(image["Id"] == HISTORICAL_IMAGE and image["Os"] == "linux"
            and image["Architecture"] == "arm64", "image identity/OS/architecture differs")
    require(type(image["Size"]) is int and 0 < image["Size"] <= MAX_EXPORT,
            "image size exceeds preparation bound")
    config = image["Config"]
    require(isinstance(config, dict), "malformed image config")
    require(config.get("User") in (None, "") and config["WorkingDir"] == "/workspace"
            and config["Cmd"] == ["bash"], "historical image config differs")
    require(config.get("Entrypoint") in (None, [])
            and config.get("Volumes") in (None, {})
            and config.get("Healthcheck") in (None, {})
            and config.get("OnBuild") in (None, []),
            "image has entrypoint/volume/healthcheck/on-build surprises")
    layers = image["RootFS"]
    require(layers["Type"] == "layers" and isinstance(layers["Layers"], list)
            and 0 < len(layers["Layers"]) <= 256
            and all(isinstance(item, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", item)
                    for item in layers["Layers"]), "invalid image RootFS layers")
    return layers["Layers"]


def validate_container(container, container_id, token, uid, gid):
    require(container["Id"] == container_id
            and re.fullmatch(r"[0-9a-f]{64}", container_id)
            and container["Name"] == f"/carla-tls-snapshot-{token}"
            and container["Image"] == HISTORICAL_IMAGE, "container identity differs")
    config, host, state = container["Config"], container["HostConfig"], container["State"]
    require(isinstance(config, dict) and isinstance(host, dict) and isinstance(state, dict),
            "malformed effective container configuration")
    require(isinstance(config.get("Labels"), dict)
            and config["Labels"].get(LABEL) == token
            and config["Labels"].get(OWNER_LABEL) == str(uid),
            "container ownership labels differ")
    require(config["Image"] == HISTORICAL_IMAGE and config["User"] == f"{uid}:{gid}"
            and config["WorkingDir"] == "/"
            and config["Entrypoint"] == ["/usr/bin/false"]
            and config.get("Cmd") in (None, [])
            and container["Path"] == "/usr/bin/false"
            and container.get("Args") in (None, [])
            and config.get("Volumes") in (None, {})
            and config.get("Healthcheck") in (None, {}, {"Test": ["NONE"]}),
            "effective container process config differs")
    require(state["Status"] == "created" and state["Running"] is False
            and state["Paused"] is False and state["Restarting"] is False
            and state["Dead"] is False and state["Pid"] == 0
            and state["OOMKilled"] is False and state["Error"] == ""
            and state["StartedAt"] == ZERO_TIME and state["FinishedAt"] == ZERO_TIME
            and state["ExitCode"] == 0 and container["RestartCount"] == 0,
            "container is not proven fresh, stopped and never started")
    require(host["Runtime"] == "runc" and host["ReadonlyRootfs"] is True
            and host["Privileged"] is False and host["NetworkMode"] == "none"
            and host["CapDrop"] == ["ALL"]
            and host["SecurityOpt"] in (["no-new-privileges=true"], ["no-new-privileges"])
            and host["PidMode"] == "" and host["IpcMode"] == "none"
            and host["UTSMode"] == "" and host["UsernsMode"] == ""
            and host["CgroupnsMode"] == "private",
            "effective runtime/isolation differs")
    for key in ("CapAdd", "Devices", "DeviceRequests", "DeviceCgroupRules", "Binds",
                "Mounts", "VolumesFrom", "Links", "PortBindings", "ExtraHosts",
                "GroupAdd", "LxcConf", "Tmpfs", "StorageOpt", "Sysctls", "CgroupParent"):
        require(not host.get(key), f"unexpected effective host option: {key}")
    require(not container["Mounts"] and host["AutoRemove"] is False
            and host["PublishAllPorts"] is False and not host.get("Init")
            and host["RestartPolicy"] == {"Name": "no", "MaximumRetryCount": 0}
            and host["PidsLimit"] == 32 and host["Memory"] == 256 * 1024**2
            and host["MemorySwap"] == 256 * 1024**2 and host["NanoCpus"] == 10**9,
            "effective mounts/resource limits/cleanup policy differs")


def create_args(token, uid, gid):
    return [
        "container", "create", "--pull=never", "--runtime=runc",
        "--name", f"carla-tls-snapshot-{token}", "--label", f"{LABEL}={token}",
        "--label", f"{OWNER_LABEL}={uid}", "--entrypoint", "/usr/bin/false",
        "--user", f"{uid}:{gid}", "--workdir", "/", "--read-only",
        "--network", "none", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges=true", "--restart", "no",
        "--ipc", "none", "--cgroupns", "private", "--no-healthcheck",
        "--pids-limit", "32", "--memory", "256m", "--memory-swap", "256m",
        "--cpus", "1", HISTORICAL_IMAGE,
    ]


def make_run():
    require(OUTPUT_ROOT.is_absolute() and ".." not in OUTPUT_ROOT.parts,
            "output root must be absolute without traversal")
    with identity.ReadOnlyTree(OUTPUT_ROOT.parent.parent) as parent:
        fd = parent.fd
        with ExitStack() as stack:
            for part in OUTPUT_ROOT.parts[-2:]:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                stack.callback(os.close, fd)
                identity.ReadOnlyTree.check_owner(os.fstat(fd))
            token = uuid.uuid4().hex
            name = f"snapshot-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{token}"
            os.mkdir(name, mode=0o700, dir_fd=fd)
            run_fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
    return OUTPUT_ROOT / name, run_fd, token


@contextmanager
def new_file(directory, name):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600, dir_fd=directory)
    with os.fdopen(fd, "wb") as stream:
        yield stream
        stream.flush()
        os.fsync(stream.fileno())


def prepare(max_export_bytes=DEFAULT_EXPORT, export_timeout=600):
    require(type(max_export_bytes) is int and 2 * 1024**2 <= max_export_bytes <= MAX_EXPORT,
            "export byte limit must be between 2 MiB and 16 GiB")
    require(type(export_timeout) is int and 1 <= export_timeout <= MAX_SECONDS,
            "export timeout must be between 1 and 1800 seconds")
    identity.check_checker_process()
    run, fd, token = make_run()
    receipt = {
        "schema_version": 1, "status": "RUNTIME_SNAPSHOT_FAILED",
        "image_id": HISTORICAL_IMAGE, "os": "linux", "architecture": "arm64",
        "source_container_started": None, "source_container_removed": False,
        "historical_container_runtime_tested": False, "carla_runtime_accepted": False,
        "run_id": token, "stage": "preflight", "run_directory": str(run),
        "source_container_name": f"carla-tls-snapshot-{token}",
        "owner_uid": os.geteuid(), "owner_gid": os.getegid(),
        "container_observations": [],
        "snapshot_kind": "complete-rootfs-tar-not-expanded-rootfs",
    }
    docker, container_id = None, None

    def observe(phase):
        container = docker.inspect(container_id)
        validate_container(container, container_id, token, os.geteuid(), os.getegid())
        state = container["State"]
        receipt["container_observations"].append({
            "phase": phase, "id": container["Id"], "status": state["Status"],
            "running": state["Running"], "pid": state["Pid"],
            "started_at": state["StartedAt"], "finished_at": state["FinishedAt"],
            "restart_count": container["RestartCount"],
        })
        receipt["source_container_started"] = False

    try:
        available = os.fstatvfs(fd)
        require(available.f_bavail * available.f_frsize >= max_export_bytes + MIN_FREE,
                "insufficient disk space for bounded export and reserve")
        os.mkdir("docker-config", mode=0o700, dir_fd=fd)
        docker = Docker(run)
        info = json_object(docker.call([
            "info", "--format",
            '{"DefaultRuntime":{{json .DefaultRuntime}},"OSType":{{json .OSType}}}']))
        require(info == {"DefaultRuntime": "runc", "OSType": "linux"},
                "Docker is not the expected Linux/runc daemon")
        image = json_object(docker.call(
            ["image", "inspect", "--format", IMAGE_FORMAT, HISTORICAL_IMAGE]))
        receipt["image_layers"] = validate_image(image)
        receipt["stage"] = "create"
        raw_id = docker.call(create_args(token, os.geteuid(), os.getegid()), limit=256)
        candidate = raw_id.decode("ascii").strip()
        require(re.fullmatch(r"[0-9a-f]{64}", candidate), "invalid created container ID")
        container_id = candidate
        receipt["source_container_id"] = container_id
        receipt["stage"] = "effective_config"
        observe("before_export")
        receipt["effective_isolation_verified"] = True
        receipt["isolation"] = {
            "runtime": "runc", "network": "none", "read_only_rootfs": True,
            "cap_drop": ["ALL"], "no_new_privileges": True, "mounts": [],
            "devices": [], "device_requests": [], "entrypoint": ["/usr/bin/false"],
            "user": f"{os.geteuid()}:{os.getegid()}",
        }
        receipt["stage"] = "export"
        with new_file(fd, "rootfs.tar") as stream:
            receipt["snapshot"] = docker.call(
                ["container", "export", container_id], timeout=export_timeout,
                output=stream, limit=max_export_bytes)
        observe("after_export")
        receipt["stage"] = "samples"
        with identity.ReadOnlyTree(run, owned=True) as tree:
            with regular_file(tree, "rootfs.tar", max_export_bytes) as (stream, metadata):
                deadline = time.monotonic() + MAX_SECONDS
                require(hash_stream(stream, max_export_bytes, deadline) == receipt["snapshot"],
                        "export changed after capture")
                stream.seek(0)
                samples = read_samples(stream, metadata.st_size, deadline)
        os.mkdir("libraries", mode=0o700, dir_fd=fd)
        library_fd = os.open("libraries", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                             dir_fd=fd)
        try:
            receipt["libraries"] = {}
            for name, data in samples.items():
                with new_file(library_fd, name) as stream:
                    stream.write(data)
                receipt["libraries"][name] = {
                    "path": f"libraries/{name}", "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
        finally:
            os.close(library_fd)
        receipt["stage"] = "cleanup"
    except (OSError, ValueError, KeyError, TypeError, IndexError, UnicodeError,
            tarfile.TarError, subprocess.SubprocessError) as error:
        # Do not publish arbitrary Docker output, private config or archived data.
        receipt["error"] = str(error)[:1024]
        if isinstance(error, DockerCommandError):
            receipt["docker_error"] = error.diagnostic
    finally:
        if container_id is not None and docker is not None:
            try:
                # Revalidate the entire effective config immediately before removal.
                # Plain rm cannot remove a container concurrently started by others.
                observe("before_removal")
                removed = docker.call(["container", "rm", container_id], limit=256)
                require(removed.decode("ascii").strip() == container_id,
                        "Docker removal identity differs")
                receipt["source_container_removed"] = True
            except (OSError, ValueError, KeyError, TypeError, IndexError, UnicodeError,
                    subprocess.SubprocessError) as error:
                receipt["source_container_started"] = None
                receipt["cleanup_error"] = str(error)[:1024]
                if isinstance(error, DockerCommandError):
                    receipt["cleanup_docker_error"] = error.diagnostic
        try:
            with identity.ReadOnlyTree(run, owned=True) as current:
                require((os.fstat(current.fd).st_dev, os.fstat(current.fd).st_ino)
                        == (os.fstat(fd).st_dev, os.fstat(fd).st_ino),
                        "output directory changed during preparation")
        except (OSError, ValueError) as error:
            receipt["error"] = str(error)[:1024]
        if (receipt["stage"] == "cleanup" and receipt["source_container_removed"]
                and "error" not in receipt and "cleanup_error" not in receipt):
            receipt.update(status="RUNTIME_SNAPSHOT_VERIFIED", stage="complete")
        try:
            with new_file(fd, "provenance.json") as stream:
                stream.write((json.dumps(receipt, indent=2) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", type=Path, metavar="RUN",
                        help="only revalidate an existing absolute run directory; no Docker")
    parser.add_argument("--max-export-bytes", type=int, default=DEFAULT_EXPORT)
    parser.add_argument("--export-timeout", type=int, default=600)
    args = parser.parse_args(argv)
    try:
        report = (validate_prepared_snapshot(args.validate) if args.validate else
                  prepare(args.max_export_bytes, args.export_timeout))
    except (OSError, ValueError, KeyError, TypeError, IndexError, UnicodeError,
            tarfile.TarError, subprocess.SubprocessError) as error:
        report = {"schema_version": 1, "status": "RUNTIME_SNAPSHOT_FAILED",
                  "error": str(error)[:1024], "historical_container_runtime_tested": False,
                  "carla_runtime_accepted": False}
        if isinstance(error, DockerCommandError):
            report["docker_error"] = error.diagnostic
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "RUNTIME_SNAPSHOT_VERIFIED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
