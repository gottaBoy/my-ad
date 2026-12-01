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
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/carla/prepare_tls_runtime.py"
spec = importlib.util.spec_from_file_location("tls_runtime_snapshot", SCRIPT)
snapshot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snapshot)
CONTAINER_ID = "a" * 64


def elf_bytes(payload=b"fixture"):
    return (b"\x7fELF\x02\x01\x01" + bytes(9)
            + struct.pack("<HHIQQQIHHHHHH", 3, 183, 1, 0, 0, 0, 0, 64, 0, 0, 0, 0, 0)
            + payload)


def image_config():
    return {
        "Id": snapshot.HISTORICAL_IMAGE, "Os": "linux", "Architecture": "arm64",
        "Size": 2867192239,
        "RootFS": {"Type": "layers", "Layers": ["sha256:" + "b" * 64]},
        "Config": {"User": "", "WorkingDir": "/workspace", "Entrypoint": None,
                   "Cmd": ["bash"], "Volumes": None, "Healthcheck": None, "OnBuild": None},
    }


def container_config(token):
    return {
        "Id": CONTAINER_ID, "Name": f"/carla-tls-snapshot-{token}",
        "Image": snapshot.HISTORICAL_IMAGE, "Path": "/usr/bin/false", "Args": [],
        "RestartCount": 0, "Mounts": [],
        "State": {"Status": "created", "Running": False, "Paused": False,
                  "Restarting": False, "Dead": False, "Pid": 0, "ExitCode": 0,
                  "OOMKilled": False, "Error": "",
                  "StartedAt": snapshot.ZERO_TIME, "FinishedAt": snapshot.ZERO_TIME},
        "Config": {
            "Image": snapshot.HISTORICAL_IMAGE, "User": f"{os.geteuid()}:{os.getegid()}",
            "WorkingDir": "/", "Entrypoint": ["/usr/bin/false"], "Cmd": None,
            "Volumes": None, "Healthcheck": {"Test": ["NONE"]},
            "Labels": {snapshot.LABEL: token, snapshot.OWNER_LABEL: str(os.geteuid())},
        },
        "HostConfig": {
            "Runtime": "runc", "ReadonlyRootfs": True, "Privileged": False,
            "NetworkMode": "none", "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges=true"],
            "PidMode": "", "IpcMode": "none", "UTSMode": "", "UsernsMode": "",
            "CgroupnsMode": "private", "AutoRemove": False, "PublishAllPorts": False,
            "RestartPolicy": {"Name": "no", "MaximumRetryCount": 0}, "PidsLimit": 32,
            "Memory": 256 * 1024**2, "MemorySwap": 256 * 1024**2, "NanoCpus": 10**9,
        },
    }


def make_tar(libraries, extras=(), mutate=None, prefix=""):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name, expected in libraries.items():
            data = elf_bytes(name.encode("ascii"))
            member = tarfile.TarInfo(prefix + expected["path"].lstrip("/"))
            member.size = len(data)
            if mutate:
                mutate(name, member)
            archive.addfile(member, io.BytesIO(data) if member.isreg() else None)
        for member, data in extras:
            archive.addfile(member, io.BytesIO(data))
    return output.getvalue()


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="tls-snapshot-test-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.identities = copy.deepcopy(snapshot.LIBRARIES)
        for name, expected in self.identities.items():
            data = elf_bytes(name.encode("ascii"))
            expected.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        self.addCleanup(patch.stopall)
        patch.object(snapshot, "LIBRARIES", self.identities).start()
        patch.object(snapshot, "OUTPUT_ROOT", self.root / "artifacts/carla-tls-runtime").start()
        patch.object(snapshot.identity, "check_checker_process").start()
        self.image = image_config()
        self.tar = make_tar(self.identities)
        self.commands = []
        self.inspections = []
        self.mutation = None
        self.fail_export = False
        self.fail_create = False
        self.fail_remove = False
        self.image_error = None
        self.remove_error = None
        test = self

        class FakeDocker:
            def __init__(self, run):
                self.run = run

            def call(self, args, timeout=30, output=None, limit=snapshot.MAX_JSON):
                test.commands.append(args)
                if args[0] == "info":
                    return b'{"DefaultRuntime":"runc","OSType":"linux"}'
                if args[:2] == ["image", "inspect"]:
                    if test.image_error is not None:
                        raise test.image_error
                    return json.dumps(test.image).encode()
                if args[:2] == ["container", "create"]:
                    if test.fail_create:
                        raise ValueError("mocked create failure")
                    self.token = args[args.index("--name") + 1].removeprefix(
                        "carla-tls-snapshot-")
                    return (CONTAINER_ID + "\n").encode()
                if args[:2] == ["container", "export"]:
                    if test.fail_export:
                        output.write(b"partial")
                        raise ValueError("mocked export timeout")
                    snapshot.require(len(test.tar) <= limit, "mocked export size bound")
                    output.write(test.tar)
                    return {"path": "rootfs.tar", "bytes": len(test.tar),
                            "sha256": hashlib.sha256(test.tar).hexdigest()}
                if args[:2] == ["container", "rm"]:
                    if test.remove_error is not None:
                        raise test.remove_error
                    if test.fail_remove:
                        raise ValueError("mocked remove failure")
                    return (CONTAINER_ID + "\n").encode()
                raise AssertionError(f"unexpected command: {args}")

            def inspect(self, container_id):
                test.commands.append(["container", "inspect", container_id])
                value = container_config(self.token)
                test.inspections.append(value)
                if test.mutation:
                    test.mutation(value, len(test.inspections))
                return value

        patch.object(snapshot, "Docker", FakeDocker).start()

    def prepare(self):
        return snapshot.prepare(max_export_bytes=2 * 1024**2, export_timeout=3)

    def run_path(self, receipt):
        return Path(receipt["run_directory"])

    def write_receipt(self, run, receipt):
        (run / "provenance.json").write_text(json.dumps(receipt))

    def assert_failed(self, receipt):
        self.assertEqual("RUNTIME_SNAPSHOT_FAILED", receipt["status"])
        self.assertFalse(receipt["historical_container_runtime_tested"])
        self.assertFalse(receipt["carla_runtime_accepted"])
        self.assertEqual(receipt, json.loads(
            (self.run_path(receipt) / "provenance.json").read_bytes()))

    def test_success_receipt_and_revalidation_have_full_tar_and_two_samples(self):
        result = self.prepare()
        self.assertEqual("RUNTIME_SNAPSHOT_VERIFIED", result["status"], result)
        self.assertFalse(result["source_container_started"])
        self.assertTrue(result["source_container_removed"])
        self.assertEqual(CONTAINER_ID, result["source_container_id"])
        self.assertEqual(self.image["RootFS"]["Layers"], result["image_layers"])
        run = self.run_path(result)
        self.assertEqual(self.tar, (run / "rootfs.tar").read_bytes())
        self.assertEqual(result, snapshot.validate_prepared_snapshot(run))
        self.assertEqual(set(self.identities), {item.name for item in (run / "libraries").iterdir()})
        self.assertEqual(3, len(self.inspections))
        self.assertEqual(0o700, run.stat().st_mode & 0o777)
        for file in (run / "rootfs.tar", run / "provenance.json", run / "libraries/libc.so.6"):
            self.assertEqual(os.geteuid(), file.stat().st_uid)
            self.assertEqual(0o600, file.stat().st_mode & 0o777)

    def test_create_is_pinned_stopped_and_no_docker_start_or_run_exists(self):
        self.prepare()
        create = next(args for args in self.commands if args[:2] == ["container", "create"])
        self.assertEqual(snapshot.HISTORICAL_IMAGE, create[-1])
        for option in ("--pull=never", "--runtime=runc", "--read-only", "--no-healthcheck"):
            self.assertIn(option, create)
        for flag, value in (("--entrypoint", "/usr/bin/false"), ("--cap-drop", "ALL"),
                            ("--network", "none"), ("--security-opt", "no-new-privileges=true"),
                            ("--user", f"{os.geteuid()}:{os.getegid()}")):
            self.assertEqual(value, create[create.index(flag) + 1])
        self.assertFalse(any("start" in args or "run" in args or "--force" in args
                             for args in self.commands))
        export_index = next(i for i, args in enumerate(self.commands)
                            if args[:2] == ["container", "export"])
        self.assertEqual("inspect", self.commands[export_index - 1][1])
        self.assertEqual(["container", "rm", CONTAINER_ID], self.commands[-1])

    def test_each_run_is_unique_without_reusing_or_chmodding_existing_artifacts(self):
        first = self.prepare()
        sentinel = snapshot.OUTPUT_ROOT / "untouched"
        sentinel.write_text("keep")
        before = sentinel.stat()
        second = self.prepare()
        self.assertNotEqual(first["run_directory"], second["run_directory"])
        self.assertEqual("keep", sentinel.read_text())
        self.assertEqual(before.st_mode, sentinel.stat().st_mode)

    def test_image_identity_and_surprises_fail_before_create(self):
        for keys, value in (
                (("Id",), "sha256:" + "0" * 64), (("Os",), "windows"),
                (("Architecture",), "amd64"), (("Size",), snapshot.MAX_EXPORT + 1),
                (("Config", "User"), "root"), (("Config", "WorkingDir"), "/changed"),
                (("Config", "Cmd"), ["sh"]), (("Config", "Volumes"), {"/data": {}}),
                (("Config", "Entrypoint"), ["sh"]), (("Config", "Healthcheck"), {"Test": ["CMD", "sh"]}),
                (("Config", "OnBuild"), ["RUN something"]), (("RootFS", "Layers"), [])):
            with self.subTest(keys=keys):
                self.image = image_config()
                target = self.image
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                self.commands.clear()
                self.assert_failed(self.prepare())
                self.assertFalse(any(args[:2] == ["container", "create"] for args in self.commands))

    def test_omitted_and_empty_optional_image_config_fields_are_accepted(self):
        optional = {"User": "", "Entrypoint": [], "Volumes": {},
                    "Healthcheck": {}, "OnBuild": []}
        for field, empty in optional.items():
            for form in ("omitted", "null", "empty"):
                with self.subTest(field=field, form=form):
                    self.image = image_config()
                    self.image["Config"].pop(field)
                    if form != "omitted":
                        self.image["Config"][field] = None if form == "null" else empty
                    result = self.prepare()
                    self.assertEqual("RUNTIME_SNAPSHOT_VERIFIED", result["status"], result)
        self.image = image_config()
        for field in optional:
            self.image["Config"].pop(field)
        result = self.prepare()
        self.assertEqual("RUNTIME_SNAPSHOT_VERIFIED", result["status"], result)

    def test_required_image_config_and_identity_fields_cannot_be_omitted(self):
        for section, field in ((None, "Id"), (None, "Os"), (None, "Architecture"),
                               (None, "RootFS"), ("Config", "WorkingDir"),
                               ("Config", "Cmd"), ("RootFS", "Layers")):
            with self.subTest(section=section, field=field):
                self.image = image_config()
                target = self.image if section is None else self.image[section]
                target.pop(field)
                self.commands.clear()
                self.assert_failed(self.prepare())
                self.assertFalse(any(args[:2] == ["container", "create"] for args in self.commands))

    def test_wrong_optional_image_config_types_are_rejected(self):
        for field, value in (("User", False), ("User", 0), ("Entrypoint", {}),
                             ("Volumes", []), ("Healthcheck", []), ("OnBuild", {})):
            with self.subTest(field=field, value=value):
                self.image = image_config()
                self.image["Config"][field] = value
                self.commands.clear()
                self.assert_failed(self.prepare())
                self.assertFalse(any(args[:2] == ["container", "create"] for args in self.commands))

    def test_optional_container_config_omission_and_empty_fields_are_accepted(self):
        for form in ("omitted", "null", "empty"):
            with self.subTest(form=form):
                def omit_optional(config, _):
                    for field in ("Volumes", "Healthcheck"):
                        config["Config"].pop(field)
                        if form != "omitted":
                            config["Config"][field] = None if form == "null" else {}
                self.mutation = omit_optional
                result = self.prepare()
                self.assertEqual("RUNTIME_SNAPSHOT_VERIFIED", result["status"], result)

    def test_required_container_config_isolation_and_state_cannot_be_omitted(self):
        fields = [("Config", key) for key in (
            "Image", "User", "WorkingDir", "Entrypoint", "Labels")]
        fields += [("HostConfig", key) for key in (
            "Runtime", "Privileged", "ReadonlyRootfs", "NetworkMode", "CapDrop",
            "SecurityOpt", "PidMode", "IpcMode", "UTSMode", "UsernsMode", "CgroupnsMode")]
        fields += [("State", key) for key in ("Status", "Running", "Pid", "StartedAt")]
        for section, field in fields:
            with self.subTest(section=section, field=field):
                self.commands.clear()
                self.mutation = lambda c, _, s=section, f=field: c[s].pop(f)
                result = self.prepare()
                self.assert_failed(result)
                self.assertFalse(result["source_container_removed"])
                self.assertFalse(any(args[1] in ("export", "rm") for args in self.commands
                                     if args[0] == "container"))

    def test_empty_or_omitted_container_command_and_args_are_accepted(self):
        for command_form in ("omitted", "null", "empty"):
            for args_form in ("omitted", "null", "empty"):
                with self.subTest(command=command_form, args=args_form):
                    def empty_process(config, _):
                        config["Config"].pop("Cmd")
                        config.pop("Args")
                        if command_form != "omitted":
                            config["Config"]["Cmd"] = None if command_form == "null" else []
                        if args_form != "omitted":
                            config["Args"] = None if args_form == "null" else []
                    self.mutation = empty_process
                    result = self.prepare()
                    self.assertEqual("RUNTIME_SNAPSHOT_VERIFIED", result["status"], result)

    def test_nonempty_or_wrong_type_container_command_and_args_block_export_and_cleanup(self):
        for field in ("Cmd", "Args"):
            for value in (["bash"], ["unexpected"], [""], "/usr/bin/false", "", {}, 0, False):
                with self.subTest(field=field, value=value):
                    self.commands.clear()
                    def unexpected_process(config, _):
                        target = config["Config"] if field == "Cmd" else config
                        target[field] = value
                    self.mutation = unexpected_process
                    result = self.prepare()
                    self.assert_failed(result)
                    self.assertIn("process config differs", result["error"])
                    self.assertFalse(result["source_container_removed"])
                    self.assertFalse(any(args[1] in ("export", "rm") for args in self.commands
                                         if args[0] == "container"))

    def test_nonzero_docker_diagnostics_are_retained_without_creating_container(self):
        self.image_error = snapshot.DockerCommandError(
            "image inspect", 64, "INSPECT_TEMPLATE_ERROR")
        result = self.prepare()
        self.assert_failed(result)
        self.assertEqual({"operation": "image inspect", "exit_code": 64,
                          "classification": "INSPECT_TEMPLATE_ERROR"}, result["docker_error"])
        self.assertIn("exit_code=64", result["error"])
        self.assertFalse(any(args[:2] == ["container", "create"] for args in self.commands))

    def test_cleanup_nonzero_docker_diagnostics_are_retained(self):
        self.remove_error = snapshot.DockerCommandError(
            "container rm", 1, "PERMISSION_DENIED")
        result = self.prepare()
        self.assert_failed(result)
        self.assertEqual({"operation": "container rm", "exit_code": 1,
                          "classification": "PERMISSION_DENIED"}, result["cleanup_docker_error"])
        self.assertFalse(result["source_container_removed"])

    def test_effective_isolation_mismatches_block_export_and_cleanup(self):
        changes = {
            "Runtime": "nvidia", "ReadonlyRootfs": False, "Privileged": True,
            "NetworkMode": "host", "CapDrop": [], "CapAdd": ["SYS_ADMIN"],
            "SecurityOpt": [], "Devices": [{"PathOnHost": "/dev/null"}],
            "DeviceRequests": [{"Driver": "nvidia"}], "DeviceCgroupRules": ["a *:* rwm"],
            "Binds": ["/tmp:/tmp"], "Mounts": [{"Type": "bind"}], "VolumesFrom": ["old"],
            "PidMode": "host", "IpcMode": "host", "UTSMode": "host", "UsernsMode": "host",
            "CgroupnsMode": "host", "AutoRemove": True, "PublishAllPorts": True,
            "RestartPolicy": {"Name": "always", "MaximumRetryCount": 0},
            "PidsLimit": -1, "Memory": 0, "MemorySwap": -1, "NanoCpus": 0,
            "Tmpfs": {"/tmp": ""}, "ExtraHosts": ["host"], "GroupAdd": ["0"],
        }
        for key, value in changes.items():
            with self.subTest(key=key):
                self.commands.clear()
                self.mutation = lambda config, _, k=key, v=value: config["HostConfig"].update({k: v})
                result = self.prepare()
                self.assert_failed(result)
                self.assertFalse(result["source_container_removed"])
                self.assertIn("cleanup_error", result)
                self.assertFalse(any(args[1] in ("export", "rm") for args in self.commands
                                     if args[0] == "container"))

    def test_identity_process_mount_and_ownership_mismatches_are_never_removed(self):
        mutations = [
            lambda c: c.update(Id="c" * 64),
            lambda c: c.update(Name="/another-container"),
            lambda c: c.update(Image="sha256:" + "c" * 64),
            lambda c: c["Config"]["Labels"].update({snapshot.LABEL: "other-run"}),
            lambda c: c["Config"]["Labels"].update({snapshot.OWNER_LABEL: "0"}),
            lambda c: c["Config"].update(Labels=None),
            lambda c: c["Config"].update(User="0:0"),
            lambda c: c["Config"].update(Entrypoint=["sh"]),
            lambda c: c["Config"].update(Cmd=["unexpected"]),
            lambda c: c["Config"].update(Volumes={"/data": {}}),
            lambda c: c["Config"].update(Healthcheck={"Test": ["CMD", "true"]}),
            lambda c: c.update(Mounts=[{"Destination": "/dev/nvidia0"}]),
            lambda c: c.update(Path="sh"),
        ]
        for change in mutations:
            with self.subTest(change=change):
                self.commands.clear()
                self.mutation = lambda config, _: change(config)
                result = self.prepare()
                self.assert_failed(result)
                self.assertFalse(any(args[:2] == ["container", "rm"] for args in self.commands))

    def test_running_previously_started_or_restarted_container_is_never_exported_or_removed(self):
        for key, value in (("Status", "exited"), ("Running", True), ("Paused", True),
                           ("Restarting", True), ("Dead", True), ("Pid", 1),
                           ("OOMKilled", True), ("Error", "unexpected start attempt"),
                           ("StartedAt", "2026-12-01T01:00:00Z"),
                           ("FinishedAt", "2026-12-01T01:00:00Z"), ("ExitCode", 1)):
            with self.subTest(key=key):
                self.commands.clear()
                self.mutation = lambda c, _, k=key, v=value: c["State"].update({k: v})
                self.assert_failed(self.prepare())
                self.assertFalse(any(args[1] in ("export", "rm") for args in self.commands
                                     if args[0] == "container"))

    def test_post_export_state_change_retains_container_and_failure_diagnostics(self):
        self.mutation = lambda c, count: c["State"].update(Running=True) if count > 1 else None
        result = self.prepare()
        self.assert_failed(result)
        self.assertEqual("export", result["stage"])
        self.assertTrue((self.run_path(result) / "rootfs.tar").is_file())
        self.assertFalse(result["source_container_removed"])

    def test_export_failure_retains_partial_tar_and_removes_only_proven_owned_container(self):
        self.fail_export = True
        result = self.prepare()
        self.assert_failed(result)
        self.assertTrue(result["source_container_removed"])
        self.assertEqual(b"partial", (self.run_path(result) / "rootfs.tar").read_bytes())
        self.assertNotIn("libraries", result)

    def test_create_failure_does_not_search_for_or_remove_other_containers(self):
        self.fail_create = True
        result = self.prepare()
        self.assert_failed(result)
        self.assertFalse(result["source_container_removed"])
        self.assertFalse(any(args[:2] == ["container", "inspect"] for args in self.commands))

    def test_cleanup_failure_prevents_verified_status(self):
        self.fail_remove = True
        result = self.prepare()
        self.assert_failed(result)
        self.assertIn("cleanup_error", result)
        self.assertEqual("cleanup", result["stage"])

    def test_insufficient_disk_blocks_create(self):
        with patch.object(snapshot.os, "fstatvfs",
                          return_value=SimpleNamespace(f_bavail=1, f_frsize=1)):
            result = self.prepare()
        self.assert_failed(result)
        self.assertEqual([], self.commands)

    def test_invalid_bounds_fail_before_creating_artifacts(self):
        for size, timeout in ((1, 1), (snapshot.MAX_EXPORT + 1, 1), (True, 1),
                              (2 * 1024**2, 0), (2 * 1024**2, snapshot.MAX_SECONDS + 1)):
            with self.subTest(size=size, timeout=timeout), self.assertRaises(ValueError):
                snapshot.prepare(size, timeout)
        self.assertFalse(snapshot.OUTPUT_ROOT.exists())

    def test_output_parent_symlink_is_not_followed(self):
        (self.root / "outside").mkdir()
        (self.root / "artifacts").symlink_to(self.root / "outside", target_is_directory=True)
        with self.assertRaises(OSError):
            self.prepare()
        self.assertEqual([], list((self.root / "outside").iterdir()))

    def test_harmless_nonselected_symlinks_devices_and_scripts_remain_only_in_tar(self):
        extras = []
        for name, kind, link in (("usr", tarfile.SYMTYPE, "/tmp/escape"),
                                 ("dev/test", tarfile.CHRTYPE, ""),
                                 ("other-hardlink", tarfile.LNKTYPE, "/etc/shadow"),
                                 ("run-me.sh", tarfile.REGTYPE, "")):
            member = tarfile.TarInfo(name)
            member.type, member.linkname = kind, link
            data = b"do not execute" if kind == tarfile.REGTYPE else b""
            member.size = len(data)
            extras.append((member, data))
        self.tar = make_tar(self.identities, extras=extras)
        result = self.prepare()
        self.assertEqual("RUNTIME_SNAPSHOT_VERIFIED", result["status"], result)
        self.assertFalse((self.run_path(result) / "usr").exists())
        self.assertFalse((self.run_path(result) / "run-me.sh").exists())

    def test_selected_symlinks_hardlinks_devices_and_fifos_are_rejected(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE,
                     tarfile.BLKTYPE, tarfile.FIFOTYPE, tarfile.DIRTYPE):
            with self.subTest(kind=kind):
                self.tar = make_tar(self.identities, mutate=lambda _, m: setattr(m, "type", kind))
                result = self.prepare()
                self.assert_failed(result)
                self.assertIn("bounded regular", result["error"])
                self.assertTrue(result["source_container_removed"])

    def test_duplicate_missing_wrong_hash_and_elf_members_fail(self):
        path = self.identities["libc.so.6"]["path"].lstrip("/")
        member = tarfile.TarInfo(path)
        member.size = 1
        cases = [make_tar(self.identities, extras=[(member, b"x")]),
                 make_tar({"libc.so.6": self.identities["libc.so.6"]}),
                 self.tar.replace(b"libc.so.6", b"libx.so.6"),
                 self.tar.replace(b"\x7fELF", b"\x7fBAD")]
        for data in cases:
            with self.subTest(data=data[:32]):
                self.tar = data
                self.assert_failed(self.prepare())

    def test_library_payload_hash_and_elf_architecture_are_checked(self):
        original = self.tar
        with tarfile.open(fileobj=io.BytesIO(original), mode="r:") as archive:
            offset = archive.getmember(
                self.identities["libc.so.6"]["path"].lstrip("/")).offset_data
        for index, value, message in ((64, ord("!"), "size/hash mismatch"),
                                      (18, 62, "AArch64")):
            data = bytearray(original)
            data[offset + index] = value
            self.tar = bytes(data)
            result = self.prepare()
            self.assert_failed(result)
            self.assertIn(message, result["error"])

    def test_bounded_pax_and_gnu_long_name_metadata_are_supported(self):
        member = tarfile.TarInfo("long/" + "x" * 180)
        member.pax_headers = {"comment": "bounded metadata"}
        member.size = 1
        self.tar = make_tar(self.identities, extras=[(member, b"x")])
        result = self.prepare()
        self.assertEqual("RUNTIME_SNAPSHOT_VERIFIED", result["status"], result)
        long_name = "long/" + "y" * 180
        header = tarfile.TarInfo("././@LongLink")
        header.type, header.size = tarfile.GNUTYPE_LONGNAME, len(long_name) + 1
        member = tarfile.TarInfo("short")
        member.size = 0
        self.tar = (header.tobuf() + (long_name.encode() + b"\x00").ljust(512, b"\x00")
                    + member.tobuf() + make_tar(self.identities))
        result = self.prepare()
        self.assertEqual("RUNTIME_SNAPSHOT_VERIFIED", result["status"], result)

    def test_unsafe_and_noncanonical_selected_paths_fail(self):
        for prefix in ("/", "../", "././"):
            with self.subTest(prefix=prefix):
                self.tar = make_tar(self.identities, prefix=prefix)
                self.assert_failed(self.prepare())
        self.tar = make_tar(self.identities, prefix="./")
        self.assertEqual("RUNTIME_SNAPSHOT_VERIFIED", self.prepare()["status"])

    def test_large_metadata_sparse_global_and_truncated_tar_fail_bounded(self):
        original = self.tar
        for kind, size in ((tarfile.XHDTYPE, snapshot.MAX_TAR_METADATA + 1),
                           (tarfile.GNUTYPE_LONGNAME, snapshot.MAX_TAR_METADATA + 1),
                           (tarfile.GNUTYPE_SPARSE, 0), (tarfile.XGLTYPE, 0)):
            member = tarfile.TarInfo("metadata")
            member.type, member.size = kind, size
            self.tar = member.tobuf() + b"x" * size + original
            self.assert_failed(self.prepare())
        for data in (original[:512], original[:-1024] + b"X" * 1024, original + b"garbage"):
            self.tar = data
            self.assert_failed(self.prepare())

    def test_member_count_and_validation_deadline_are_bounded(self):
        with patch.object(snapshot, "MAX_MEMBERS", 1):
            self.assert_failed(self.prepare())
        with self.assertRaisesRegex(ValueError, "timed out"):
            snapshot.read_samples(io.BytesIO(self.tar), len(self.tar), 0)

    def test_revalidation_rejects_mutated_snapshot_sample_and_receipt_paths(self):
        result = self.prepare()
        run = self.run_path(result)
        for relative in ("rootfs.tar", "libraries/libc.so.6"):
            with self.subTest(relative=relative):
                path = run / relative
                before = path.read_bytes()
                path.write_bytes(before[:-1] + b"x")
                with self.assertRaises(ValueError):
                    snapshot.validate_prepared_snapshot(run)
                path.write_bytes(before)
        for key, value in (("status", "FAILED"), ("image_id", "sha256:" + "0" * 64),
                           ("source_container_started", True), ("source_container_removed", False),
                           ("historical_container_runtime_tested", True),
                           ("carla_runtime_accepted", True), ("source_container_id", "short"),
                           ("image_layers", ["tag"]), ("schema_version", True)):
            mutated = copy.deepcopy(result)
            mutated[key] = value
            self.write_receipt(run, mutated)
            with self.subTest(key=key), self.assertRaises(ValueError):
                snapshot.validate_prepared_snapshot(run)
        for relative in ("/etc/passwd", "../escape", "libraries/other"):
            mutated = copy.deepcopy(result)
            mutated["libraries"]["libc.so.6"]["path"] = relative
            self.write_receipt(run, mutated)
            with self.assertRaises(ValueError):
                snapshot.validate_prepared_snapshot(run)
        mutated = copy.deepcopy(result)
        mutated["snapshot"]["path"] = "../rootfs.tar"
        self.write_receipt(run, mutated)
        with self.assertRaises(ValueError):
            snapshot.validate_prepared_snapshot(run)

    def test_revalidation_rejects_root_intermediate_leaf_symlinks_and_hardlinks(self):
        result = self.prepare()
        run = self.run_path(result)
        linked = self.root / "linked"
        linked.symlink_to(run, target_is_directory=True)
        with self.assertRaises(OSError):
            snapshot.validate_prepared_snapshot(linked)
        path = run / "libraries"
        path.rename(run / "moved")
        path.symlink_to(run / "moved", target_is_directory=True)
        with self.assertRaises(OSError):
            snapshot.validate_prepared_snapshot(run)
        path.unlink()
        (run / "moved").rename(path)
        path = run / "rootfs.tar"
        path.rename(run / "moved.tar")
        path.symlink_to(run / "moved.tar")
        with self.assertRaises(ValueError):
            snapshot.validate_prepared_snapshot(run)
        path.unlink()
        os.link(run / "moved.tar", path)
        with self.assertRaisesRegex(ValueError, "one link"):
            snapshot.validate_prepared_snapshot(run)

    def test_revalidation_rejects_fifo_device_unsafe_owner_and_relative_roots(self):
        result = self.prepare()
        run = self.run_path(result)
        path = run / "rootfs.tar"
        path.unlink()
        os.mkfifo(path)
        with self.assertRaisesRegex(ValueError, "regular file"):
            snapshot.validate_prepared_snapshot(run)
        for metadata in (SimpleNamespace(st_uid=0), SimpleNamespace(st_uid=os.geteuid() + 1)):
            with self.assertRaises(ValueError):
                snapshot.check_owned(metadata)
        with self.assertRaises(ValueError):
            snapshot.validate_prepared_snapshot(Path("relative"))
        with self.assertRaises(ValueError):
            snapshot.validate_prepared_snapshot(run / ".." / run.name)

    def test_changed_regular_inode_during_read_is_rejected(self):
        result = self.prepare()
        run = self.run_path(result)
        with snapshot.identity.ReadOnlyTree(run, owned=True) as tree:
            with self.assertRaisesRegex(ValueError, "changed"):
                with snapshot.regular_file(tree, "rootfs.tar", snapshot.MAX_EXPORT) as (stream, _):
                    stream.read(1)
                    (run / "rootfs.tar").write_bytes(b"changed")

    def test_library_directory_replacement_during_read_is_rejected(self):
        result = self.prepare()
        run = self.run_path(result)
        with snapshot.identity.ReadOnlyTree(run, owned=True) as tree:
            with self.assertRaisesRegex(ValueError, "changed"):
                with snapshot.regular_file(
                        tree, "libraries/libc.so.6", snapshot.identity.MAX_LIBRARY) as (stream, _):
                    stream.read(1)
                    (run / "libraries").rename(run / "old-libraries")
                    (run / "libraries").symlink_to(run / "old-libraries", target_is_directory=True)

    def test_modified_tar_after_its_read_is_rejected_before_validator_returns(self):
        result = self.prepare()
        run = self.run_path(result)
        actual = snapshot.identity.inspect_library
        changed = False

        def mutate_after_tar(data, expected):
            nonlocal changed
            validated = actual(data, expected)
            if not changed and expected == self.identities["ld-linux-aarch64.so.1"]:
                # The saved-sample check follows the two tar-member checks.
                mutate_after_tar.calls += 1
                if mutate_after_tar.calls == 2:
                    changed = True
                    path = run / "rootfs.tar"
                    path.write_bytes(path.read_bytes()[:-1] + b"x")
            return validated

        mutate_after_tar.calls = 0
        with patch.object(snapshot.identity, "inspect_library", side_effect=mutate_after_tar):
            with self.assertRaisesRegex(ValueError, "changed"):
                snapshot.validate_prepared_snapshot(run)
        self.assertTrue(changed)

    def test_duplicate_or_nonobject_json_fails(self):
        for data in ('{"status":"x","status":"y"}', "[]", "null",
                     '{"nested":' + "[" * 2000 + "0" + "]" * 2000 + "}"):
            with self.subTest(data_bytes=len(data)), self.assertRaises(ValueError):
                snapshot.json_object(data)

    def test_cli_validation_never_calls_docker_and_has_structured_failures(self):
        result = self.prepare()
        before = len(self.commands)
        output = io.StringIO()
        with redirect_stdout(output):
            code = snapshot.main(["--validate", result["run_directory"]])
        self.assertEqual(0, code)
        self.assertEqual("RUNTIME_SNAPSHOT_VERIFIED", json.loads(output.getvalue())["status"])
        self.assertEqual(before, len(self.commands))
        output = io.StringIO()
        with redirect_stdout(output):
            code = snapshot.main(["--validate", str(self.root / "absent")])
        self.assertEqual(2, code)
        self.assertEqual("RUNTIME_SNAPSHOT_FAILED", json.loads(output.getvalue())["status"])


class PipeProcess:
    def __init__(self, stdout=b"ok", stderr=b"", returncode=0):
        self.stdout = self.pipe(stdout)
        self.stderr = self.pipe(stderr)
        self.returncode = returncode
        self.killed = False

    @staticmethod
    def pipe(data):
        read, write = os.pipe()
        os.write(write, data)
        os.close(write)
        return os.fdopen(read, "rb")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stdout.close()
        self.stderr.close()

    def wait(self, timeout):
        return self.returncode

    def kill(self):
        self.killed = True


class DockerTransportTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.object(snapshot.shutil, "which", return_value="/usr/bin/docker").start()
        self.docker = snapshot.Docker(Path("/unused/run"))

    def test_transport_uses_local_socket_empty_config_and_minimal_environment(self):
        process = PipeProcess()
        with patch.object(snapshot.subprocess, "Popen", return_value=process) as popen:
            self.assertEqual(b"ok", self.docker.call(["info"]))
        args, kwargs = popen.call_args
        self.assertEqual(["/usr/bin/docker", "--host", "unix:///var/run/docker.sock",
                          "--config", "/unused/run/docker-config", "info"], args[0])
        self.assertEqual({"PATH": "/usr/bin:/usr/local/bin:/bin"}, kwargs["env"])
        self.assertEqual(snapshot.subprocess.DEVNULL, kwargs["stdin"])
        self.assertTrue(kwargs["close_fds"])
        self.assertNotIn("shell", kwargs)

    def test_transport_rejects_network_install_start_exec_and_cleanup_variants(self):
        for args in (["pull", "tag"], ["run", "image"], ["start", "id"],
                     ["container", "start", "id"], ["container", "exec", "id"],
                     ["system", "prune"], ["image", "rm", "image"]):
            with self.subTest(args=args), self.assertRaises(ValueError), \
                    patch.object(snapshot.subprocess, "Popen") as popen:
                self.docker.call(args)
                popen.assert_not_called()

    def test_transport_bounds_stdout_stderr_timeout_and_exit_status(self):
        cases = [(PipeProcess(stdout=b"large"), {"limit": 1}),
                 (PipeProcess(stderr=b"x" * 100), {}),
                 (PipeProcess(returncode=1), {})]
        for process, options in cases:
            with self.subTest(options=options), \
                    patch.object(snapshot.subprocess, "Popen", return_value=process):
                if process.stderr.peek(1):
                    # A small read budget triggers the stderr path without filling pipes.
                    with patch.object(snapshot.os, "read", return_value=b"x" * 65537):
                        with self.assertRaises(ValueError):
                            self.docker.call(["info"], **options)
                else:
                    with self.assertRaises(ValueError):
                        self.docker.call(["info"], **options)
                self.assertTrue(process.killed)
        process = PipeProcess()
        with patch.object(snapshot.subprocess, "Popen", return_value=process), \
                patch.object(snapshot.time, "monotonic", side_effect=[0, 2]), \
                self.assertRaisesRegex(ValueError, "timed out"):
            self.docker.call(["info"], timeout=1)
        self.assertTrue(process.killed)

    def test_nonzero_transport_errors_have_fixed_classification_and_no_raw_output(self):
        cases = [
            (["image", "inspect"], b'template parsing error: template: :1: executing ""',
             64, "INSPECT_TEMPLATE_ERROR"),
            (["container", "inspect"], b'template: :1: executing "" at <.Config.Volumes>',
             64, "INSPECT_TEMPLATE_ERROR"),
            (["info"], b"Cannot connect to the Docker daemon", 1, "DAEMON_UNAVAILABLE"),
            (["info"], b"permission denied", 1, "PERMISSION_DENIED"),
            (["image", "inspect"], b"No such image: private-reference", 1, "IMAGE_NOT_FOUND"),
            (["container", "inspect"], b"No such container: private-name",
             1, "CONTAINER_NOT_FOUND"),
            (["container", "create"], b"unknown flag: --private", 125, "UNSUPPORTED_OPTION"),
            (["container", "export"], b"arbitrary daemon error", 23, "DOCKER_COMMAND_FAILED"),
            (["container", "rm"], b"arbitrary signal error", -9, "PROCESS_SIGNAL"),
        ]
        private = b"\nConfig.Env=[PRIVATE_ENV=do-not-publish]\n"
        for args, stderr, code, category in cases:
            with self.subTest(operation=args, category=category):
                process = PipeProcess(stdout=b"PRIVATE_STDOUT", stderr=stderr + private,
                                      returncode=code)
                with patch.object(snapshot.subprocess, "Popen", return_value=process), \
                        self.assertRaises(snapshot.DockerCommandError) as raised:
                    self.docker.call(args)
                self.assertEqual({"operation": " ".join(args), "exit_code": code,
                                  "classification": category}, raised.exception.diagnostic)
                public = str(raised.exception) + json.dumps(raised.exception.diagnostic)
                for secret in ("PRIVATE_ENV", "PRIVATE_STDOUT", "private-reference",
                               "private-name", "--private", "arbitrary", "Config.Env"):
                    self.assertNotIn(secret, public)

    def test_optional_projection_fields_use_safe_index_and_required_fields_stay_required(self):
        for field in ("User", "Entrypoint", "Volumes", "Healthcheck", "OnBuild"):
            self.assertIn('{{json (index .Config "' + field + '")}}', snapshot.IMAGE_FORMAT)
            self.assertNotIn("{{json .Config." + field + "}}", snapshot.IMAGE_FORMAT)
        for field in ("Cmd", "Volumes", "Healthcheck"):
            self.assertIn('{{json (index .Config "' + field + '")}}', snapshot.CONTAINER_FORMAT)
            self.assertNotIn("{{json .Config." + field + "}}", snapshot.CONTAINER_FORMAT)
        self.assertIn('{{json (index . "Args")}}', snapshot.CONTAINER_FORMAT)
        self.assertNotIn("{{json .Args}}", snapshot.CONTAINER_FORMAT)
        for field in ("WorkingDir", "Cmd"):
            self.assertIn("{{json .Config." + field + "}}", snapshot.IMAGE_FORMAT)
        for field in ("Image", "User", "WorkingDir", "Entrypoint", "Labels"):
            self.assertIn("{{json .Config." + field + "}}", snapshot.CONTAINER_FORMAT)
        for template in (snapshot.IMAGE_FORMAT, snapshot.CONTAINER_FORMAT):
            self.assertNotIn("{{json .Config}}", template)
            self.assertNotIn("Config.Env", template)

    def test_export_transport_hashes_bounded_bytes_and_checks_disk_reserve(self):
        with tempfile.TemporaryFile() as output:
            process = PipeProcess(stdout=b"snapshot")
            with patch.object(snapshot.subprocess, "Popen", return_value=process):
                result = self.docker.call(["container", "export", CONTAINER_ID],
                                          output=output, limit=100)
            self.assertEqual({"path": "rootfs.tar", "bytes": 8,
                              "sha256": hashlib.sha256(b"snapshot").hexdigest()}, result)
            output.seek(0)
            self.assertEqual(b"snapshot", output.read())
            process = PipeProcess()
            with patch.object(snapshot.subprocess, "Popen", return_value=process), \
                    patch.object(snapshot.os, "fstatvfs",
                                 return_value=SimpleNamespace(f_bavail=1, f_frsize=1)), \
                    self.assertRaisesRegex(ValueError, "reserve"):
                self.docker.call(["container", "export", CONTAINER_ID], output=output)

    def test_pins_are_shared_with_static_checker_and_no_archive_execution_or_extractall(self):
        self.assertEqual(187776, snapshot.LIBRARIES["ld-linux-aarch64.so.1"]["bytes"])
        self.assertEqual(1661968, snapshot.LIBRARIES["libc.so.6"]["bytes"])
        self.assertNotIn("Config.Env", snapshot.IMAGE_FORMAT)
        self.assertNotIn("Config.Env", snapshot.CONTAINER_FORMAT)
        tree = ast.parse(SCRIPT.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", getattr(node.func, "id", ""))
                self.assertNotIn(name, {"extract", "extractall", "chmod", "chown",
                                        "system", "CDLL", "eval", "exec"})


if __name__ == "__main__":
    unittest.main()
