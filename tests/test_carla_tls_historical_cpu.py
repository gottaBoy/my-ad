import importlib.util
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import tarfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/carla/run_tls_historical_cpu.py"
spec = importlib.util.spec_from_file_location("run_tls_historical_cpu", SCRIPT)
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)
runner_spec = importlib.util.spec_from_file_location(
    "tls_container_task", ROOT / "scripts/carla/tls_probe/container_task.py"
)
runner = importlib.util.module_from_spec(runner_spec)
runner_spec.loader.exec_module(runner)
FAKE_LIBRARIES = {
    "/usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1": b"loader",
    "/usr/lib/aarch64-linux-gnu/libc.so.6": b"libc",
    "/usr/lib/aarch64-linux-gnu/libstdc++.so.6.0.30": b"libstdc",
    "/usr/lib/aarch64-linux-gnu/libm.so.6": b"libm",
    "/usr/lib/aarch64-linux-gnu/libgcc_s.so.1": b"libgcc",
}


def fake_dependencies():
    return {
        path: {
            "resolved_path": path, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "device": 1, "inode": index,
        }
        for index, (path, data) in enumerate(FAKE_LIBRARIES.items(), 10)
    }


def maps_text(dependencies):
    return "".join(
        f"1000-2000 r-xp 00000000 "
        f"{os.major(identity['device']):02x}:{os.minor(identity['device']):02x} "
        f"{identity['inode']} {path}\n"
        for path, identity in dependencies.items()
    )


class FakeDocker:
    def __init__(self, mutate=None, timeout=False):
        self.mutate = mutate
        self.timeout = timeout
        self.calls = []
        self.container_id = "b" * 64
        self.name = ""
        self.input_dir = None
        self.output_dir = None
        self.running = False
        self.started = False
        self.pre = None

    def image_inspect(self):
        self.calls.append(("image_inspect",))
        return {
            "Id": launcher.IMAGE_ID,
            "Os": "linux",
            "Architecture": "arm64",
            "Size": 1,
            "RootFS": {"Type": "layers", "Layers": ["sha256:" + "a" * 64]},
            "Config": {
                "LoaderEnvironmentSafe": True,
                "User": "", "WorkingDir": "/workspace", "Entrypoint": None,
                "Cmd": ["bash"], "Volumes": None, "Healthcheck": None, "OnBuild": None,
            },
        }

    def create(self, args):
        self.calls.append(("create", args))
        self.name = args[args.index("--name") + 1]
        mounts = [args[index + 1] for index, value in enumerate(args) if value == "--mount"]
        self.input_dir = Path(mounts[0].split(",")[1].split("=", 1)[1])
        self.output_dir = Path(mounts[1].split(",")[1].split("=", 1)[1])
        return self.container_id

    def _inspect(self):
        config = {
            "LoaderEnvironmentSafe": True,
            "Image": launcher.IMAGE_ID,
            "Entrypoint": ["/usr/bin/env"],
            "Cmd": launcher.planned_command(self.input_dir, self.output_dir)[1:],
            "User": f"{os.geteuid()}:{os.getegid()}",
            "WorkingDir": "/output",
            "Volumes": None,
            "Healthcheck": {"Test": ["NONE"]},
            "Labels": {
                launcher.CONTAINER_LABEL: launcher.CONTAINER_VALUE,
                f"{launcher.CONTAINER_LABEL}.image": launcher.IMAGE_ID,
                f"{launcher.CONTAINER_LABEL}.run": self.name,
                f"{launcher.CONTAINER_LABEL}.owner": str(os.geteuid()),
            },
        }
        host = {
            "Runtime": "runc",
            "NetworkMode": "none",
            "IpcMode": "none",
            "PidMode": "",
            "UTSMode": "",
            "UsernsMode": "",
            "CgroupnsMode": "private",
            "Privileged": False,
            "ReadonlyRootfs": True,
            "CapAdd": [],
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges=true"],
            "Devices": [],
            "DeviceRequests": [],
            "DeviceCgroupRules": [],
            "Links": [],
            "VolumesFrom": [],
            "PortBindings": {},
            "PublishAllPorts": False,
            "Mounts": [
                {"Type": "bind", "Source": str(self.input_dir), "Target": "/input", "ReadOnly": True},
                {"Type": "bind", "Source": str(self.output_dir), "Target": "/output", "ReadOnly": False},
            ],
            "AutoRemove": False,
            "RestartPolicy": {"Name": "no", "MaximumRetryCount": 0},
            "PidsLimit": 64,
            "Memory": launcher.MAX_MEMORY,
            "MemorySwap": launcher.MAX_MEMORY,
            "NanoCpus": 2_000_000_000,
            "CpusetCpus": launcher.current_identity()[2],
            "Tmpfs": {"/tmp": f"rw,nosuid,nodev,noexec,size={launcher.TMPFS_SIZE}"},
        }
        if self.mutate:
            self.mutate(host, config)
        return {
            "Id": self.container_id,
            "Name": "/" + self.name,
            "Image": launcher.IMAGE_ID,
            "Config": config,
            "HostConfig": host,
            "Mounts": [
                {"Type": "bind", "Source": str(self.input_dir), "Destination": "/input", "RW": False,
                 "Propagation": "rprivate"},
                {"Type": "bind", "Source": str(self.output_dir), "Destination": "/output", "RW": True,
                 "Propagation": "rprivate"},
                {"Type": "tmpfs", "Destination": "/tmp", "RW": True},
            ],
            "State": {
                "Status": "running" if self.running else ("exited" if self.started else "created"),
                "Running": self.running, "Paused": False, "Restarting": False,
                "Dead": False, "Pid": 123 if self.running else 0,
                "OOMKilled": False, "Error": "",
                "StartedAt": "2026-12-01T14:00:00Z" if self.started else launcher.ZERO_TIME,
                "FinishedAt": launcher.ZERO_TIME if not self.started else "2026-12-01T14:00:01Z",
                "ExitCode": 0,
            },
            "Path": "/usr/bin/env",
            "Args": launcher.planned_command(self.input_dir, self.output_dir)[1:],
            "RestartCount": 0,
        }

    def inspect(self, identifier):
        self.calls.append(("inspect", identifier))
        return self._inspect()

    def start_attached(self, identifier, stdout, stderr):
        self.calls.append(("start", identifier))
        self.started = True
        if self.timeout:
            self.running = True
            raise launcher.subprocess.TimeoutExpired(["docker", "start"], launcher.MAX_SECONDS)
        if self.mutate:
            self.mutate(None, None)
        output_dir = Path(stdout.name).parent / "output"
        output_dir.mkdir(exist_ok=True)
        maps = output_dir / "maps"
        maps.mkdir(exist_ok=True)
        processes = output_dir / "processes"
        processes.mkdir(exist_ok=True)
        build_logs = output_dir / "build-logs"
        build_logs.mkdir()
        for name in ("compile-module", "compile-probe", "readelf-relocations"):
            (build_logs / f"{name}.exit").write_text("0\n")
            (build_logs / f"{name}.stderr").write_text("")
            (build_logs / f"{name}.stdout").write_text("R_AARCH64_TLSDESC\n")
        build = output_dir / "build"
        build.mkdir()
        for name in ("libtls_fixture.so", "tls_probe"):
            (build / name).write_bytes(name.encode())
            (build / name).chmod(0o700)
        dependencies = fake_dependencies()
        initial_dependencies = copy.deepcopy(dependencies)
        (output_dir / "initial.maps").write_text(maps_text(initial_dependencies))
        for name in ("libtls_fixture.so", "tls_probe"):
            metadata = (build / name).stat()
            path = f"/output/build/{name}"
            dependencies[path] = {
                "resolved_path": path, "bytes": metadata.st_size,
                "sha256": launcher.digest(build / name),
                "device": metadata.st_dev, "inode": metadata.st_ino,
            }
        source_hashes = {
            name: launcher.digest(self.input_dir / name) for name in launcher.SOURCE_NAMES
        }
        cases = []
        for repeat in range(1, 4):
            for mode in ("early", "late", "preload"):
                map_name = f"maps/{repeat}-{mode}.maps"
                (output_dir / map_name).write_text(maps_text(dependencies))
                result = {
                    "status": "FIXTURE_PASS", "mode": mode, "threads": 4,
                    "iterations": 1000, "unique_tls_addresses": 4,
                    "gpu_libraries_mapped": False, "carla_runtime_accepted": False,
                }
                stdout_path = f"processes/{repeat}-{mode}.stdout"
                stderr_path = f"processes/{repeat}-{mode}.stderr"
                (output_dir / stdout_path).write_text(json.dumps(result))
                (output_dir / stderr_path).write_text("")
                loader_path = "/usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1"
                libc_path = "/usr/lib/aarch64-linux-gnu/libc.so.6"
                cases.append({
                    "repeat": repeat, "mode": mode, "exit": 0, "result": result,
                    "command": [
                        "/output/build/tls_probe", mode, "/output/build/libtls_fixture.so",
                        "4", "1000", f"/output/{map_name}",
                    ],
                    "stdout": stdout_path, "stderr": stderr_path,
                    "maps": map_name, "dependencies": dependencies,
                    "loader": {**dependencies[loader_path], "mapped_path": loader_path},
                    "libc": {**dependencies[libc_path], "mapped_path": libc_path},
                })
        (output_dir / "result.json").write_text(json.dumps({
            "schema_version": 1,
            "status": "HISTORICAL_CPU_FIXTURE_PASS",
            "input": "/input", "output": "/output", "compile_parallel": 1,
            "carla_runtime_accepted": False,
            "fault_reproduced": False,
            "source_sha256": source_hashes,
            "binary_sha256": {
                "module": launcher.digest(build / "libtls_fixture.so"),
                "probe": launcher.digest(build / "tls_probe"),
            },
            "historical_container_runtime_tested": True,
            "tlsdesc_relocation_verified": True,
            "initial_dependencies": initial_dependencies,
            "process_sandbox": {
                "uid": os.geteuid(), "gid": os.getegid(), "gpu_devices": [],
                "no_new_privs": "1",
                "cap_eff": "0000000000000000",
                "cap_prm": "0000000000000000",
                "cap_bnd": "0000000000000000",
                "cpu_affinity": [int(cpu) for cpu in launcher.current_identity()[2].split(",")],
            },
            "cases": cases,
        }))
        return 0

    def stop(self, identifier):
        self.calls.append(("stop", identifier))
        self.running = False

    def kill(self, identifier):
        self.calls.append(("kill", identifier))
        self.running = False

    def remove(self, identifier):
        self.calls.append(("remove", identifier))
        return identifier


def receipt_for(directory):
    rootfs = directory / "rootfs.tar"
    with tarfile.open(rootfs, "w") as archive:
        for path, data in FAKE_LIBRARIES.items():
            info = tarfile.TarInfo(path.lstrip("/"))
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    rootfs.chmod(0o600)
    return {
        "schema_version": 1,
        "status": "RUNTIME_SNAPSHOT_VERIFIED",
        "image_id": launcher.IMAGE_ID,
        "os": "linux",
        "architecture": "arm64",
        "image_layers": ["sha256:" + "a" * 64],
        "snapshot": {
            "path": "rootfs.tar",
            "bytes": rootfs.stat().st_size,
            "sha256": launcher.digest(rootfs),
        },
        "libraries": launcher.HISTORICAL_LIBRARIES,
        "source_container_started": False,
        "source_container_removed": True,
        "historical_container_runtime_tested": False,
        "carla_runtime_accepted": False,
    }


class HistoricalCpuLauncherTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="historical-cpu-test-")
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        for name in launcher.SOURCE_NAMES:
            (self.source / name).write_text("fixture\n")
        self.preparation = self.root / "preparation"
        self.preparation.mkdir()
        self.preparation.chmod(0o700)
        libraries = copy.deepcopy(launcher.HISTORICAL_LIBRARIES)
        for name, identity in libraries.items():
            data = FAKE_LIBRARIES[f"/usr/lib/aarch64-linux-gnu/{name}"]
            identity.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        for patcher in (
            mock.patch.object(launcher, "HISTORICAL_LIBRARIES", libraries),
            mock.patch.object(launcher, "TLS_SOURCE", self.source),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.receipt = receipt_for(self.preparation)
        self.validator = mock.patch.object(
            launcher, "_preparation_validator", return_value=lambda path: self.receipt
        )
        self.validator.start()
        self.addCleanup(self.validator.stop)
        self.addCleanup(self.temp.cleanup)

    def test_default_plan_never_creates_or_starts(self):
        with mock.patch.object(launcher, "DockerCLI", side_effect=AssertionError("docker")):
            with mock.patch("builtins.print"):
                code = launcher.main(["--preparation-dir", str(self.preparation),
                                      "--source-dir", str(self.source)])
        self.assertEqual(0, code)

    def test_create_configuration_contains_cpu_only_controls(self):
        args = launcher.create_arguments("name", self.root / "input", self.root / "output")
        self.assertIn("--runtime", args)
        self.assertEqual("runc", args[args.index("--runtime") + 1])
        self.assertIn("--read-only", args)
        self.assertIn("--network", args)
        self.assertEqual("none", args[args.index("--network") + 1])
        self.assertIn("--cap-drop", args)
        self.assertIn("ALL", args)
        self.assertNotIn("--device", args)
        self.assertNotIn("--privileged", args)
        self.assertIn("--pull=never", args)
        self.assertIn("--no-healthcheck", args)
        for invalid_private_mode in ("--pid", "--uts", "--userns"):
            self.assertNotIn(invalid_private_mode, args)
        self.assertEqual(
            ["/usr/bin/python3", "-I", "-B", "-S", "/input/container_task.py"],
            launcher.planned_command(self.root / "input", self.root / "output")[7:12],
        )
        self.assertNotIn("docker.sock", " ".join(args))

    def test_image_inspect_tolerates_omitted_optional_config_fields(self):
        launcher.validate_image({
            "Id": launcher.IMAGE_ID,
            "Os": "linux",
            "Architecture": "arm64",
            "Size": 1,
            "RootFS": {"Type": "layers", "Layers": ["sha256:" + "a" * 64]},
            "Config": {
                "LoaderEnvironmentSafe": True,
                "WorkingDir": "/workspace", "Cmd": ["bash"],
                "Entrypoint": None, "Volumes": None, "Healthcheck": None, "OnBuild": None,
            },
        })

    def test_image_defaults_and_layers_must_match_the_reviewed_cached_image(self):
        image = FakeDocker().image_inspect()
        launcher.validate_image(image, self.receipt["image_layers"])
        for field, value in (
            ("User", "root"), ("WorkingDir", "/tmp"), ("Cmd", ["sh"]),
            ("Entrypoint", ["/bin/sh"]), ("Volumes", {"/data": {}}),
            ("Healthcheck", {"Test": ["CMD", "true"]}), ("OnBuild", ["RUN true"]),
            ("LoaderEnvironmentSafe", False),
        ):
            changed = copy.deepcopy(image)
            changed["Config"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                launcher.validate_image(changed, self.receipt["image_layers"])
        with self.assertRaisesRegex(ValueError, "layers"):
            launcher.validate_image(image, ["sha256:" + "0" * 64])

    def test_create_timeout_recovers_only_the_named_owned_instance_for_cleanup(self):
        fake = FakeDocker()
        original_create = fake.create

        def timeout_create(arguments):
            original_create(arguments)
            raise subprocess.TimeoutExpired(["container", "create"], 30)

        with mock.patch.object(fake, "create", side_effect=timeout_create), \
                mock.patch.object(launcher, "DockerCLI", return_value=fake):
            result = launcher.execute(self.receipt, self.source, self.root / "runs", self.preparation)
        self.assertEqual("HISTORICAL_CPU_FIXTURE_FAIL", result["status"])
        self.assertTrue(result["cleanup"]["removed"])
        self.assertFalse(result["historical_container_runtime_tested"])
        self.assertFalse(any(call[0] == "start" for call in fake.calls))

    def test_create_timeout_does_not_adopt_an_already_running_instance(self):
        fake = FakeDocker()
        original_create = fake.create

        def ambiguous_create(arguments):
            original_create(arguments)
            fake.running, fake.started = True, True
            raise subprocess.TimeoutExpired(["container", "create"], 30)

        with mock.patch.object(fake, "create", side_effect=ambiguous_create), \
                mock.patch.object(launcher, "DockerCLI", return_value=fake):
            result = launcher.execute(self.receipt, self.source, self.root / "runs", self.preparation)
        self.assertFalse(result["cleanup"]["removed"])
        self.assertFalse(any(call[0] in ("start", "stop", "kill", "remove") for call in fake.calls))

    def test_mutated_configuration_is_rejected_before_start(self):
        fake = FakeDocker(
            mutate=lambda host, config: host.update(NetworkMode="bridge") if host is not None else None
        )
        with mock.patch.object(launcher, "DockerCLI", return_value=fake):
            result = launcher.execute(self.receipt, self.source, self.root / "runs", self.preparation)
        self.assertEqual("HISTORICAL_CPU_FIXTURE_FAIL", result["status"])
        self.assertFalse(any(call[0] == "start" for call in fake.calls))
        self.assertTrue(any(call[0] == "remove" for call in fake.calls))

    def test_unbounded_or_privileged_effective_settings_fail_before_start(self):
        mutations = (
            lambda host, config: host.update(PidsLimit=-1),
            lambda host, config: host.update(Memory=0),
            lambda host, config: host.update(NanoCpus=0),
            lambda host, config: host.update(CpusetCpus=""),
            lambda host, config: host.update(CapAdd=["SYS_ADMIN"]),
            lambda host, config: host.update(SecurityOpt=["no-new-privileges=true", "seccomp=unconfined"]),
            lambda host, config: host.update(SecurityOpt=["no-new-privileges=true", "apparmor=unconfined"]),
            lambda host, config: host.update(DeviceCgroupRules=["c 1:3 rwm"]),
            lambda host, config: host.update(GroupAdd=["video"]),
            lambda host, config: host.update(PidMode="host"),
            lambda host, config: host.update(UsernsMode="host"),
            lambda host, config: host.update(UTSMode="host"),
            lambda host, config: host.update(CgroupnsMode="host"),
            lambda host, config: host.update(Devices=[{"PathOnHost": "/dev/nvidia1"}]),
            lambda host, config: host.update(DeviceRequests=[{"Driver": "nvidia"}]),
            lambda host, config: host.update(PortBindings={"80/tcp": [{"HostPort": "80"}]}),
            lambda host, config: host.update(VolumesFrom=["other"]),
            lambda host, config: host.update(Links=["other"]),
            lambda host, config: host.update(AutoRemove=True),
            lambda host, config: host.update(RestartPolicy={"Name": "always"}),
            lambda host, config: host.update(Tmpfs={"/tmp": "rw,nosuid,nodev,noexec"}),
            lambda host, config: host.update(Tmpfs={"/tmp": "rw,nosuid,nodev,noexec,size=999999999"}),
            lambda host, config: config.update(WorkingDir="/workspace"),
            lambda host, config: config.update(LoaderEnvironmentSafe=False),
            lambda host, config: config.update(Healthcheck={"Test": ["CMD", "unexpected"]}),
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                fake = FakeDocker(mutate=lambda host, config, m=mutation:
                                  m(host, config) if host is not None else None)
                with mock.patch.object(launcher, "DockerCLI", return_value=fake):
                    result = launcher.execute(self.receipt, self.source, self.root / "runs", self.preparation)
                self.assertEqual("HISTORICAL_CPU_FIXTURE_FAIL", result["status"])
                self.assertFalse(any(call[0] == "start" for call in fake.calls))

    def test_path_args_fresh_state_and_duplicate_mount_mutations_are_rejected(self):
        fake = FakeDocker()
        fake.name = "owned"
        fake.input_dir = self.root / "input"
        fake.output_dir = self.root / "output"
        original = fake._inspect()
        mutations = (
            lambda value: value.update(Path="/bin/sh"),
            lambda value: value.update(Args=["-i", "python3"]),
            lambda value: value.update(RestartCount=1),
            lambda value: value["State"].update(Status="exited"),
            lambda value: value["State"].update(Pid=12),
            lambda value: value["State"].update(StartedAt="2026-12-01T00:00:00Z"),
            lambda value: value["State"].update(OOMKilled=True),
            lambda value: value["Mounts"].append(copy.deepcopy(value["Mounts"][0])),
            lambda value: value["Mounts"][0].update(Source="/usr/lib"),
            lambda value: value["HostConfig"]["Mounts"].append(
                {"Type": "bind", "Source": "/var/run/docker.sock", "Target": "/socket"}
            ),
        )
        for mutation in mutations:
            value = copy.deepcopy(original)
            mutation(value)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                launcher.validate_container_inspect(
                    value, fake.name, fake.container_id, fake.input_dir, fake.output_dir
                )

    def test_timeout_stops_and_removes_only_owned_container(self):
        fake = FakeDocker(timeout=True)
        with mock.patch.object(launcher, "DockerCLI", return_value=fake):
            result = launcher.execute(self.receipt, self.source, self.root / "runs", self.preparation)
        self.assertEqual("HISTORICAL_CPU_FIXTURE_FAIL", result["status"])
        self.assertIn(("stop", fake.container_id), fake.calls)
        self.assertIn(("remove", fake.container_id), fake.calls)

    def test_timeout_kill_fallback_rechecks_identity_and_records_stopped_proof(self):
        fake = FakeDocker(timeout=True)
        with mock.patch.object(fake, "stop", side_effect=ValueError("stop failed")), \
                mock.patch.object(launcher, "DockerCLI", return_value=fake):
            result = launcher.execute(self.receipt, self.source, self.root / "runs", self.preparation)
        self.assertIn(("kill", fake.container_id), fake.calls)
        self.assertTrue(result["cleanup"]["removed"])
        self.assertTrue(result["cleanup"]["kill_used"])
        self.assertEqual(0, result["cleanup"]["stopped_identity"]["state"]["Pid"])
        self.assertFalse(result["cleanup"]["stopped_identity"]["state"]["Running"])

    def test_snapshot_drift_fails_after_container_returns(self):
        def drift(_host, _config):
            if _host is None:
                (fake.input_dir / "probe.cpp").write_text("changed\n")

        fake = FakeDocker(mutate=drift)
        with mock.patch.object(launcher, "DockerCLI", return_value=fake):
            result = launcher.execute(self.receipt, self.source, self.root / "runs", self.preparation)
        self.assertEqual("HISTORICAL_CPU_FIXTURE_FAIL", result["status"])
        self.assertIn("changed during execution", result["error"])

    def test_missing_preparation_validator_fails_closed(self):
        with mock.patch.object(launcher, "_preparation_validator",
                               side_effect=ValueError("missing validator")):
            with self.assertRaisesRegex(ValueError, "missing validator"):
                launcher.validate_preparation_receipt(self.preparation)

    def test_receipt_validator_receives_original_absolute_alias_and_checked_errors(self):
        alias = self.root / "alias"
        alias.symlink_to(self.preparation, target_is_directory=True)
        checked = mock.Mock(side_effect=ValueError("alias denied"))
        with mock.patch.object(launcher, "_preparation_validator", return_value=checked):
            with self.assertRaisesRegex(ValueError, "alias denied"):
                launcher.validate_preparation_receipt(alias)
        checked.assert_called_once_with(alias)
        checked.side_effect = tarfile.ReadError("invalid tar")
        with mock.patch.object(launcher, "_preparation_validator", return_value=checked):
            with self.assertRaisesRegex(ValueError, "invalid tar"):
                launcher.validate_preparation_receipt(self.preparation)

    def test_source_alias_hardlink_and_drift_refuse_without_docker(self):
        alias = self.root / "source-alias"
        alias.symlink_to(self.source, target_is_directory=True)
        with self.assertRaises(OSError):
            launcher.copy_snapshot(alias, self.root / "snapshot-alias")
        linked = self.source / "module.cpp"
        os.link(linked, self.root / "linked-module")
        with self.assertRaises(ValueError):
            launcher.copy_snapshot(self.source, self.root / "snapshot-linked")
        (self.root / "linked-module").unlink()
        copied, hashes = launcher.copy_snapshot(self.source, self.root / "snapshot-correct")
        self.assertEqual(hashes["container_task.py"], launcher.digest(copied / "container_task.py"))
        (copied / "manifest.json").write_text("{}")
        with self.assertRaises(ValueError):
            launcher.verify_snapshot_hashes(copied, hashes)

    def test_cleanup_refuses_changed_run_identity_and_reports_removal_failure(self):
        fake = FakeDocker()
        fake.name, fake.input_dir, fake.output_dir = "owned", self.root / "input", self.root / "output"
        with mock.patch.object(fake, "inspect", return_value={
            **fake._inspect(), "Image": "sha256:" + "0" * 64
        }):
            outcome = launcher.cleanup_container(fake, fake.container_id, fake.name, os.geteuid())
        self.assertFalse(outcome["removed"])
        self.assertFalse(any(call[0] in ("stop", "kill", "remove") for call in fake.calls))
        fake = FakeDocker()
        with mock.patch.object(fake, "remove", side_effect=ValueError("remove refused")), \
                mock.patch.object(launcher, "DockerCLI", return_value=fake):
            result = launcher.execute(self.receipt, self.source, self.root / "runs", self.preparation)
        self.assertEqual("HISTORICAL_CPU_FIXTURE_FAIL", result["status"])
        self.assertFalse(result["cleanup"]["removed"])

    def test_runner_dependency_identity_uses_mapped_file_bytes_and_hash(self):
        with tempfile.TemporaryDirectory(prefix="mapped-deps-") as directory:
            root = Path(directory)
            loader = root / "ld-linux-aarch64.so.1"
            libc = root / "libc.so.6"
            loader.write_bytes(b"loader")
            libc.write_bytes(b"libc")
            maps = root / "maps"
            maps.write_text(maps_text({
                str(path): {"device": path.stat().st_dev, "inode": path.stat().st_ino}
                for path in (loader, libc)
            }))
            identities = runner.mapped_dependencies(maps)
            self.assertEqual(6, identities[str(loader)]["bytes"])
            self.assertEqual(launcher.digest(loader), identities[str(loader)]["sha256"])
            self.assertEqual(4, identities[str(libc)]["bytes"])

    def test_runner_requires_fixed_modes_counts(self):
        with self.assertRaises(ValueError):
            runner.validate_probe_result({
                "status": "FIXTURE_PASS",
                "mode": "early",
                "threads": 3,
                "iterations": 1000,
                "unique_tls_addresses": 3,
                "gpu_libraries_mapped": False,
                "carla_runtime_accepted": False,
            }, "early", 4, 1000)

    def test_runner_maps_reject_gpu_deleted_and_wrong_inode_dependencies(self):
        for path in ("/lib/libnvidia.so", "/usr/lib/libvulkan.so",
                     "/usr/lib/libcuda.so", "/usr/lib/libc.so.6 (deleted)"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                runner.parse_maps(f"1000-2000 r-xp 0 00:01 1 {path}\n".encode())
        dependency = self.root / "dependency"
        dependency.write_bytes(b"fixture")
        maps = self.root / "maps"
        maps.write_text(maps_text({
            str(dependency): {"device": dependency.stat().st_dev, "inode": dependency.stat().st_ino + 1}
        }))
        with self.assertRaisesRegex(ValueError, "inode"):
            runner.mapped_dependencies(maps)

    def test_actual_proc_status_and_maps_reads_are_bounded(self):
        status = runner.read_status()
        self.assertEqual(str(os.geteuid()), status["Uid"].split()[1])
        maps = runner.bounded_read(Path("/proc/self/maps").resolve(), runner.MAX_MAPS_BYTES)
        self.assertTrue(runner.parse_maps(maps))

    def test_runner_sandbox_checks_capability_sets_devices_and_retains_failure_report(self):
        status = {
            "Uid": "1000 1000 1000 1000", "Gid": "1000 1000 1000 1000",
            "CapEff": "0000000000000000", "CapPrm": "0000000000000000",
            "CapBnd": "0000000000000000", "NoNewPrivs": "1",
        }
        for field in ("CapEff", "CapPrm", "CapBnd", "NoNewPrivs"):
            with mock.patch.object(runner, "read_status", return_value={**status, field: "1"}), \
                    self.subTest(field=field), self.assertRaises(ValueError):
                if field == "NoNewPrivs":
                    runner.read_status.return_value[field] = "0"
                runner.validate_process_sandbox(1000, 1000)
        device = self.root / "nvidia2"
        device.touch()
        with mock.patch.object(runner, "read_status", return_value=status), \
                mock.patch.object(runner.Path, "glob", return_value=[device]), \
                self.assertRaisesRegex(ValueError, "GPU"):
            runner.validate_process_sandbox(1000, 1000)
        output = self.root / "runner-output"
        output.mkdir()
        with mock.patch.object(runner.sys, "flags", SimpleNamespace(isolated=1, no_site=1)), \
                mock.patch.object(runner.sys, "dont_write_bytecode", True), \
                mock.patch.object(runner, "validate_process_sandbox", side_effect=ValueError("sandbox denied")):
            self.assertEqual(2, runner.run(self.source, output, uid=1000, gid=1000))
        report = json.loads((output / "result.json").read_text())
        self.assertIn("sandbox denied", report["error"])
        self.assertEqual([], report["cases"])

    def test_runner_preserves_completed_and_failed_cases_and_timeout_logs(self):
        output = self.root / "process-output"
        output.mkdir()
        passed = {
            "status": "FIXTURE_PASS", "mode": "early", "threads": 4, "iterations": 1000,
            "unique_tls_addresses": 4, "gpu_libraries_mapped": False, "carla_runtime_accepted": False,
        }
        responses = [
            subprocess.CompletedProcess([], 0, json.dumps(passed), ""),
            subprocess.CompletedProcess([], 2, "", "late failed"),
        ]
        cases = []
        def complete(command, **kwargs):
            response = responses.pop(0)
            kwargs["stdout"].write(response.stdout.encode())
            kwargs["stderr"].write(response.stderr.encode())
            return response

        with mock.patch.object(runner.subprocess, "run", side_effect=complete), \
                mock.patch.object(runner, "mapped_dependencies", return_value={}), \
                mock.patch.object(runner, "validate_required_mappings"), \
                mock.patch.object(runner, "check_expected_identity", return_value={}):
            with self.assertRaises(runner.FixtureFailure):
                runner.run_fixture(Path("/output/build/tls_probe"),
                                   Path("/output/build/libtls_fixture.so"),
                                   output, 3, 4, 1000, time.monotonic() + 30, cases)
        self.assertEqual([0, 2], [case["exit"] for case in cases])
        self.assertEqual("late failed", (output / "processes/1-late.stderr").read_text())
        logs = self.root / "timeout-logs"
        logs.mkdir()
        with mock.patch.object(runner.subprocess, "run", side_effect=subprocess.TimeoutExpired(
            ["g++"], 30, output=b"partial", stderr=b"diagnostic"
        )), self.assertRaises(subprocess.TimeoutExpired):
            runner.run_command(["g++"], "compile", logs, time.monotonic() + 30)
        self.assertEqual("partial", (logs / "compile.stdout").read_text())
        self.assertEqual("TIMEOUT\n", (logs / "compile.exit").read_text())

    def test_result_verifier_rejects_omitted_case_and_altered_loader(self):
        fake = FakeDocker()
        runs = self.root / "runs"
        with mock.patch.object(launcher, "DockerCLI", return_value=fake):
            result = launcher.execute(self.receipt, self.source, runs, self.preparation)
        self.assertEqual("HISTORICAL_CPU_FIXTURE_PASS", result["status"])
        runner_result = result["runner_result"]
        output_dir = next(runs.glob("*/output"))
        altered = copy.deepcopy(runner_result)
        altered["cases"] = altered["cases"][:-1]
        with self.assertRaises(ValueError):
            launcher.validate_runner_result(altered, output_dir, result["source_sha256"], self.preparation)
        altered = copy.deepcopy(runner_result)
        altered["cases"][0]["dependencies"]["/usr/lib/aarch64-linux-gnu/libstdc++.so.6.0.30"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            launcher.validate_runner_result(altered, output_dir, result["source_sha256"], self.preparation)
        altered = copy.deepcopy(runner_result)
        path = "/usr/lib/aarch64-linux-gnu/libstdc++.so.6.0.30"
        altered["initial_dependencies"][path]["sha256"] = "0" * 64
        for case in altered["cases"]:
            case["dependencies"][path]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "snapshot hash differs"):
            launcher.validate_runner_result(altered, output_dir, result["source_sha256"], self.preparation)
        altered = copy.deepcopy(runner_result)
        altered["cases"][0]["loader"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            launcher.validate_runner_result(altered, output_dir, result["source_sha256"], self.preparation)
        for forged in ({"status": "HISTORICAL_CPU_FIXTURE_PASS"},
                       {**runner_result, "carla_runtime_accepted": True},
                       {**runner_result, "fault_reproduced": True}):
            with self.subTest(forged=forged.keys()), self.assertRaises(ValueError):
                launcher.validate_runner_result(forged, output_dir, result["source_sha256"], self.preparation)

    def test_fake_docker_transport_is_local_minimal_and_bounded(self):
        fake_binary = self.root / "fake-docker"
        fake_binary.write_text(
            "#!/usr/bin/python3\n"
            "import json, os, sys, time\n"
            "if sys.argv[-1] == 'oversize':\n"
            "    print('x' * 10000)\n"
            "elif sys.argv[-1] == 'timeout':\n"
            "    time.sleep(2)\n"
            "else:\n"
            "    print(json.dumps({'argv': sys.argv[1:], 'env': dict(os.environ)}))\n"
        )
        fake_binary.chmod(0o700)
        run_dir = self.root / "transport-run"
        run_dir.mkdir()
        transport = launcher.DockerCLI(run_dir, binary=str(fake_binary))
        self.assertEqual([], list(transport.config_dir.iterdir()))
        with mock.patch.dict(os.environ, {
            "DOCKER_HOST": "tcp://untrusted:2375", "DOCKER_CONTEXT": "untrusted",
            "DOCKER_API_VERSION": "1.1", "LD_PRELOAD": "/untrusted.so",
        }):
            response = json.loads(transport.call(["image", "inspect"]).stdout)
        self.assertEqual(
            ["--host", launcher.DOCKER_ENDPOINT, "--config", str(transport.config_dir)],
            response["argv"][:4],
        )
        self.assertEqual({"PATH": launcher.DOCKER_PATH, "LC_ALL": "C", "LANG": "C"},
                         response["env"])
        with self.assertRaisesRegex(ValueError, "bound"):
            transport.call(["image", "inspect", "oversize"], limit=64)
        with self.assertRaises(subprocess.TimeoutExpired):
            transport.call(["image", "inspect", "timeout"], timeout=0.03)
        self.assertNotIn(".Config.Env", launcher.IMAGE_FORMAT)
        self.assertNotIn(".Config.Env", launcher.CONTAINER_FORMAT)


@unittest.skipUnless(
    platform.machine() in ("aarch64", "arm64")
    and all(shutil.which(tool) for tool in ("g++", "readelf")),
    "focused native maps test requires existing AArch64 GCC tools",
)
class HistoricalNativeMapsTest(unittest.TestCase):
    def test_all_nine_optional_maps_snapshots_retain_the_fixture_dso(self):
        with tempfile.TemporaryDirectory(prefix="tls-maps-native-") as temporary:
            root = Path(temporary)
            build = root / "build"
            logs = root / "logs"
            build.mkdir()
            logs.mkdir()
            source = ROOT / "scripts/carla/tls_probe"
            module, executable, hashes = runner.compile_fixture(
                source, build, logs, time.monotonic() + 60
            )
            self.assertEqual(runner.digest(module), hashes["module"])
            for repeat in range(1, 4):
                for mode in ("early", "late", "preload"):
                    maps = root / f"{repeat}-{mode}.maps"
                    completed = subprocess.run(
                        [str(executable), mode, str(module), "4", "1000", str(maps)],
                        env=runner.clean_environment(module if mode == "preload" else None),
                        capture_output=True, text=True, timeout=15,
                    )
                    self.assertEqual(0, completed.returncode, completed.stderr)
                    runner.validate_probe_result(json.loads(completed.stdout), mode, 4, 1000)
                    dependencies = runner.mapped_dependencies(maps)
                    runner.validate_required_mappings(dependencies, executable, module)
                    self.assertEqual(hashes["module"], dependencies[str(module)]["sha256"])
                    self.assertEqual(module.stat().st_ino, dependencies[str(module)]["inode"])
if __name__ == "__main__":
    unittest.main()
