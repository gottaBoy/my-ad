"""No Docker daemon, source-tree copy, compiler, or runtime is used here."""

import copy
from contextlib import contextmanager, nullcontext
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "run_isolated_baseline", ROOT / "scripts/carla/run_isolated_baseline.py"
)
launcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launcher)
task = launcher.task
REAL_PREPARATION_MODULE = launcher.preparation_module
FIXED_COMMAND = task.fixed_command()
FIXED_TOOL_PATHS = task.tool_paths(task.ROOTS)
FIXED_UE_ROOT = task.ROOTS["ue"]
FREE_SPACE = SimpleNamespace(free=1024 * task.GIB)


def put(path, data=b"fixture"):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_bytes(data)


BUILTIN_FIXTURE_FILES = {"stddef.h": b"fixture stddef\n", "nested/stdint.h": b"fixture stdint\n"}


def builtin_tar(members=None):
    stream = io.BytesIO()
    if members is None:
        members = [("include", tarfile.DIRTYPE, b"", "")]
        members += [("include/nested", tarfile.DIRTYPE, b"", "")]
        members += [("include/" + name, tarfile.REGTYPE, data, "")
                    for name, data in BUILTIN_FIXTURE_FILES.items()]
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, kind, data, link in members:
            member = tarfile.TarInfo(name)
            member.type, member.linkname = kind, link
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    return stream.getvalue()


def elf(payload=b"old"):
    header = bytearray(64)
    header[:6] = b"\x7fELF\x02\x01"
    header[16:18] = (2).to_bytes(2, "little")
    header[18:20] = (183).to_bytes(2, "little")
    return bytes(header) + payload


def target_receipt():
    return {
        "TargetName": "CarlaUnreal", "Platform": "LinuxArm64",
        "Configuration": "Development", "TargetType": "Game", "Architecture": "arm64",
        "Launch": "$(ProjectDir)/Binaries/LinuxArm64/CarlaUnreal",
        "BuildProducts": [{"Path": "$(ProjectDir)/Binaries/LinuxArm64/CarlaUnreal",
                           "Type": "Executable"}],
    }


def fake_tools():
    result = {}
    for name, path in FIXED_TOOL_PATHS.items():
        relative = path.relative_to(FIXED_UE_ROOT).as_posix() \
            if path.is_relative_to(FIXED_UE_ROOT) else None
        target = task.IMAGE_TOOL_LINKS.get(relative)
        result[name] = {
            "path": str(path), "resolved_path": target or str(path),
            "bytes": 7, "sha256": hashlib.sha256(b"fixture").hexdigest(),
        }
        if target is not None:
            result[name]["link_target"] = target
    return result


@contextmanager
def simulated_image_tools(roots, resolved_targets=None):
    def resolve(path, strict=True):
        relative = path.relative_to(roots["ue"]).as_posix() \
            if path.is_relative_to(roots["ue"]) else None
        if relative in (resolved_targets or {}):
            return Path(resolved_targets[relative])
        return Path(os.readlink(path)) if relative is not None and path.is_symlink() else path
    with mock.patch.object(Path, "exists", return_value=True), \
            mock.patch.object(Path, "resolve", resolve), \
            mock.patch.object(task, "file_identity", return_value={
                "bytes": 7, "sha256": "a" * 64,
            }) as hashed, mock.patch.object(task.os, "access", return_value=True) as executable:
        yield hashed, executable


class Fixture:
    def __init__(self, base):
        self.base = base
        self.run = base / "baseline-fixture"
        self.run.mkdir(mode=0o700)
        (self.run / "output").mkdir(mode=0o700)
        self.roots = {key: Path(value) for key, value in launcher.value_roots(self.run).items()}
        for root in self.roots.values():
            root.mkdir(parents=True, mode=0o700)
        put(self.roots["carla"] / task.BINARY, elf())
        put(self.roots["carla"] / task.RECEIPT, json.dumps(target_receipt()).encode())
        put(self.roots["carla"] / task.PROJECT / "CarlaUnreal.uproject", b"{}")
        put(self.roots["carla"] / task.TARGET_INTERMEDIATE / "arm64/CarlaUnreal/Development/Old.o")
        put(self.roots["carla"] / task.TARGET_INTERMEDIATE / "arm64/CarlaUnreal/Development/Link.rsp")
        put(self.roots["ue"] / task.UBT)
        put(self.roots["ue"] / task.SDK_BIN / "clang")
        put(self.roots["ue"] / task.SDK_BIN / "clang++")
        for relative, target in task.IMAGE_TOOL_LINKS.items():
            link = self.roots["ue"] / relative
            link.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            link.symlink_to(target)
        put(self.roots["ue"] / "Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.runtimeconfig.json")
        put(self.roots["ue"] / "Engine/Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.deps.json")
        for name in task.DEFINITIONS:
            target = self.roots["cmake_cache"] / "Unreal" / f"{name}.def"
            put(target)
            link = self.roots["carla"] / task.PROJECT / "Plugins/Carla" / f"{name}.def"
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(os.path.relpath(target, link.parent))
        for name in task.CACHE_LIBRARIES:
            put(self.roots["cmake_cache"] / name)
        manifest = []
        for root, directory in self.roots.items():
            pending = [directory]
            while pending:
                current = pending.pop()
                with os.scandir(current) as iterator:
                    entries = sorted(iterator, key=lambda item: item.name)
                for entry in entries:
                    path = current / entry.name
                    metadata = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(metadata.st_mode):
                        pending.append(path)
                        continue
                    row = {"root": root, "path": path.relative_to(directory).as_posix()}
                    if stat.S_ISLNK(metadata.st_mode):
                        scope = "image" if root == "ue" and row["path"] in task.IMAGE_TOOL_LINKS \
                            else "snapshot"
                        row.update(type="symlink", target=os.readlink(path), target_scope=scope)
                    else:
                        row.update(type="file", **task.file_identity(path))
                    manifest.append(row)
        put(self.run / "snapshot-manifest.jsonl", b"".join(
            (json.dumps(row) + "\n").encode() for row in manifest
        ))
        identities = {}
        for root in self.roots:
            patch = f"source-identity/{root}-tracked.patch"
            bounded = f"source-identity/{root}-bounded.jsonl"
            put(self.run / patch, b"")
            put(self.run / bounded, b"{}\n")
            identities[root] = {
                "head": None if root == "cmake_cache" else "a" * 40,
                "tracked_patch": {"path": patch, **task.file_identity(self.run / patch)},
                "bounded_identity": {"path": bounded, "entries": 1,
                                     **task.file_identity(self.run / bounded)},
            }
        self.receipt = {
            "schema_version": 1, "status": "ISOLATED_BASELINE_PREPARED",
            "run_dir": str(self.run),
            "source_roots": {key: str(value) for key, value in launcher.SOURCE_ROOTS.items()},
            "snapshot_roots": {key: str(value) for key, value in self.roots.items()},
            "image_id": launcher.IMAGE_ID, "scope": task.SCOPE.copy(),
            "snapshot_manifest": {
                "path": "snapshot-manifest.jsonl", "entries": len(manifest),
                **task.file_identity(self.run / "snapshot-manifest.jsonl"),
            },
            "source_identity": identities,
            "cache_policy": {"unknowns": ["cached objects/archives unproved"]},
            "limits": {"build_growth_bytes": 64 * task.GIB},
            "selection": {"omitted": ["DerivedDataCache"]},
            "verification": {"full_snapshot": True}, "errors": [],
        }
        put(self.run / "preparation.json", json.dumps(self.receipt).encode())
        self.prep = SimpleNamespace(
            validate_prepared_snapshot=mock.Mock(side_effect=lambda path: copy.deepcopy(self.receipt)),
            validate_original_sources=mock.Mock(side_effect=lambda path: copy.deepcopy(self.receipt)),
        )

    def build(self, output, mode):
        logs = b"Target is up to date\n"
        if mode in ("compile", "relink", "compile-signal"):
            put(self.roots["carla"] / task.BINARY, elf(b"new"))
            updated = target_receipt()
            updated["Version"] = {"BuildId": "still-not-proof"}
            put(self.roots["carla"] / task.RECEIPT, json.dumps(updated).encode())
            logs = b"[1/2] Compile Module.Fixture.cpp\n" if mode != "relink" else b""
            logs += b"[2/2] Link (lld) CarlaUnreal\n"
            if mode != "relink":
                put(self.roots["carla"] / task.TARGET_INTERMEDIATE / "new.o", b"new object")
        if mode == "signal":
            logs = b""
        put(output / "ubt.stdout", logs)
        put(output / "ubt.stderr", b"")
        put(output / "ubt.log", logs)
        return -25 if mode in ("signal", "compile-signal") else 42 if mode == "failure" else 0

    def task_run(self, output, mode, profile=task.CONTROL):
        command = FIXED_COMMAND + (["-NoLink"] if profile == task.COMPILE_ONLY_PROFILE else [])
        def fixed(*args, private_ubt=False):
            value = command.copy()
            if private_ubt:
                value[1] = "/output/private-ubt/bin/UnrealBuildTool.dll"
            return value
        def build(out, **kwargs):
            self.build_options = kwargs
            if "group_state" in kwargs:
                kwargs["group_state"].update(status="ABSENT", synthetic_fixture_only=True)
            return self.build(out, mode)
        real_identity = task.file_identity
        def identity(path, *args, **kwargs):
            if profile == task.COMPILE_LINK_PROFILE and path == task.DOTNET:
                return {key: fake_tools()["dotnet"][key] for key in ("bytes", "sha256")}
            return real_identity(path, *args, **kwargs)
        builtin_loader = mock.patch.object(
            task, "load_image_builtins",
            side_effect=lambda **kwargs: task.image_builtin_inputs(
                output.parent / "input" / task.IMAGE_BUILTIN_MANIFEST, self.image_root,
                owned=False, **kwargs),
        ) if profile in task.TREATMENT_PROFILES else nullcontext()
        original_image_links = task.image_link_seal
        def image_links(manifest, files_root, *, actual=False, **kwargs):
            value = original_image_links(
                manifest, self.image_link_root if actual else files_root, **kwargs)
            if actual:
                value["files_root"] = task.IMAGE_LINK_ROOT
            return value
        archive_loader = mock.patch.object(task, "image_link_seal", side_effect=image_links) \
            if profile == task.COMPILE_LINK_PROFILE else nullcontext()
        with mock.patch.object(task, "ROOTS", self.roots), \
                mock.patch.object(task, "fixed_command", side_effect=fixed), \
                mock.patch.object(task, "tool_identities", return_value=fake_tools()), \
                mock.patch.object(task, "image_link_input_identities", return_value={
                    name: {"resolved_path": name, "bytes": 7, "sha256": "a" * 64}
                    for name in task.IMAGE_LINK_INPUTS
                }), \
                mock.patch.object(task, "run_build", side_effect=build), \
                mock.patch.object(task, "HERE", output.parent / "input"), \
                builtin_loader, \
                archive_loader, \
                mock.patch.object(task, "file_identity", side_effect=identity), \
                mock.patch.object(task.resource, "setrlimit"), \
                mock.patch.object(task.resource, "getrlimit", return_value=(task.process_fsize(profile),) * 2), \
                mock.patch.object(task.shutil, "disk_usage", return_value=FREE_SPACE):
            return task.execute_task(output, profile)


class FakeDocker:
    def __init__(self, fixture, attempt, mode="compile", mutate=None, timeout=False,
                 cleanup_failure=False, result_mutation=None, original_drift=False, builtin_archive=None):
        self.fixture, self.attempt, self.mode = fixture, attempt, mode
        self.mutate, self.timeout = mutate, timeout
        self.cleanup_failure, self.result_mutation = cleanup_failure, result_mutation
        self.original_drift = original_drift
        self.builtin_archive = builtin_archive
        self.identifier = "b" * 64
        self.name = ""
        self.started = self.running = self.removed = False
        self.exit = 0
        self.calls = []

    def image_inspect(self):
        self.calls.append("image")
        return {
            "Id": launcher.IMAGE_ID, "Os": "linux", "Architecture": "arm64",
            "Config": {"Env": ["PATH=/usr/bin"], "WorkingDir": "/workspace", "Cmd": ["bash"]},
            "RootFS": {"Type": "layers", "Layers": ["sha256:" + "a" * 64]},
        }

    def create(self, arguments):
        self.calls.append("create")
        self.arguments = arguments
        self.name = arguments[arguments.index("--name") + 1]
        self.profile = arguments[arguments.index("--profile") + 1] \
            if "--profile" in arguments else task.CONTROL
        return self.identifier

    def inspect(self, identifier):
        self.calls.append("inspect")
        binds = launcher.mount_table(self.fixture.run, self.attempt)
        host = {
            "Runtime": "runc", "NetworkMode": "none", "IpcMode": "none", "PidMode": "",
            "UTSMode": "", "UsernsMode": "", "CgroupnsMode": "private",
            "Privileged": False, "ReadonlyRootfs": True, "AutoRemove": False,
            "PidsLimit": 512, "Memory": launcher.MEMORY, "MemorySwap": launcher.MEMORY,
            "NanoCpus": 2_000_000_000, "PublishAllPorts": False,
            "RestartPolicy": {"Name": "no", "MaximumRetryCount": 0},
            "LogConfig": {"Type": "none", "Config": {}}, "Tmpfs": launcher.TMPFS.copy(),
            "CapAdd": [], "CapDrop": ["ALL"], "SecurityOpt": ["no-new-privileges=true"],
            "Ulimits": [{"Name": "core", "Soft": 0, "Hard": 0},
                        {"Name": "fsize", "Soft": task.process_fsize(self.profile),
                         "Hard": task.process_fsize(self.profile)}],
            "Mounts": [{"Type": "bind", "Source": str(source), "Target": destination,
                        "ReadOnly": readonly, "BindOptions": {"Propagation": "rprivate"}}
                       for destination, (source, readonly) in binds.items()],
        }
        command = launcher.planned_command() if self.profile == task.CONTROL \
            else launcher.planned_command(self.profile)
        config = {
            "Image": launcher.IMAGE_ID, "Labels": launcher.labels(self.name),
            "Env": ["PATH=/usr/bin"], "User": "1000:1000", "WorkingDir": "/output",
            "Entrypoint": ["/usr/bin/env"], "Cmd": command[1:],
            "Volumes": None, "Healthcheck": {"Test": ["NONE"]},
        }
        state = {
            "Status": "running" if self.running else "exited" if self.started else "created",
            "Running": self.running, "Paused": False, "Restarting": False, "Dead": False,
            "Pid": 5 if self.running else 0, "OOMKilled": False, "Error": "",
            "ExitCode": self.exit,
            "StartedAt": "2026-12-03T01:00:00Z" if self.started else launcher.ZERO_TIME,
            "FinishedAt": "2026-12-03T01:01:00Z" if self.started else launcher.ZERO_TIME,
        }
        value = {
            "Id": self.identifier, "Name": "/" + self.name, "Image": launcher.IMAGE_ID,
            "Config": config, "HostConfig": host, "State": state, "RestartCount": 0,
            "Path": "/usr/bin/env", "Args": command[1:],
            "Mounts": [{"Type": "bind", "Source": str(source), "Destination": destination,
                        "RW": not readonly, "Propagation": "rprivate"}
                       for destination, (source, readonly) in binds.items()],
        }
        if self.mutate:
            self.mutate(value, self)
        return value

    def copy_image_builtins(self, identifier, consume, *, deadline, watcher, stderr, state, budget=None):
        self.calls.append("copy-builtins")
        self.copy_deadline = deadline
        if self.started or self.running:
            raise AssertionError("builtin extraction must precede container start")
        data = self.builtin_archive if self.builtin_archive is not None else builtin_tar()
        state.update(
            command=["container", "cp", f"{identifier}:{task.IMAGE_BUILTIN_ROOT}", "-"],
            stream_bytes=len(data), stderr_bytes=0, raw_returncode=0)
        watcher.sample(force=True)
        value = consume(io.BytesIO(data))
        watcher.sample(force=True)
        return value

    def copy_image_link_input(self, identifier, index, consume, *, deadline, watcher, stderr, state, budget):
        self.calls.append("copy-image-link-" + str(index))
        source = task.IMAGE_LINK_INPUTS[index]
        data = builtin_tar([(Path(source).name, tarfile.REGTYPE,
                             (self.fixture.image_link_root / Path(source).name).read_bytes(), "")])
        state.update(command=["container", "cp", f"{identifier}:{source}", "-"],
                     stream_bytes=len(data), stderr_bytes=0, raw_returncode=0)
        watcher.sample(force=True)
        value = consume(io.BytesIO(data))
        watcher.sample(force=True)
        return value

    def copy_package_metadata(self, identifier, index, consume, *, deadline, watcher, stderr, state, budget):
        module, _ = task.load_fixed_module(launcher.HERE / task.PRIVATE_HELPER, "ue_private_link_ubt")
        self.calls.append("copy-package-metadata-" + str(index))
        source = module.metadata_paths()[index]
        data = builtin_tar([(Path(source).name, tarfile.REGTYPE, b"<Project/>", "")])
        state.update(command=["container", "cp", f"{identifier}:{source}", "-"],
                     stream_bytes=len(data), stderr_bytes=0, raw_returncode=0)
        watcher.sample(force=True)
        return consume(io.BytesIO(data))

    def inspect_package_parents(self, identifier, *, deadline, watcher, state, budget):
        module, _ = task.load_fixed_module(launcher.HERE / task.PRIVATE_HELPER, "ue_private_link_ubt")
        rows = []
        for index, path in enumerate(module.metadata_parent_paths()):
            stat = {"name": Path(path).name, "size": 0, "mode": (1 << 31) | 0o700,
                    "mtime": "2026-12-05T00:00:00Z", "linkTarget": ""}
            raw = (b"HTTP/1.1 200 OK\r\nServer: Docker/27.5.1 (linux)\r\nApi-Version: 1.47\r\n"
                   b"X-Docker-Container-Path-Stat: "
                   + module.base64.b64encode(json.dumps(stat).encode()) + b"\r\n\r\n")
            rows.append(module.parse_parent_head(identifier, index, module.parent_head_request(identifier, index), raw))
        state.extend(rows)
        budget["parent_head_requests"] = budget.get("parent_head_requests", 0) + len(rows)
        watcher.sample(force=True)
        return rows

    def start_attached(self, identifier, stdout, stderr, watcher=None, *, deadline=None):
        self.calls.append("start")
        self.host_deadline = deadline
        self.started = True
        self.running = True
        if self.timeout:
            self.running = True
            raise subprocess.TimeoutExpired("fake attached build", task.MAX_SECONDS)
        if self.profile == task.COMPILE_LINK_PROFILE:
            with mock.patch.object(task.sys, "stdout", SimpleNamespace(buffer=stdout)):
                result, self.exit = self.fixture.task_run(self.attempt / "output", self.mode, self.profile)
        else:
            result, self.exit = self.fixture.task_run(self.attempt / "output", self.mode, self.profile)
        if self.result_mutation:
            self.result_mutation(result, self)
            (self.attempt / "output/task-result.json").write_text(json.dumps(result))
        if self.original_drift:
            self.fixture.prep.validate_original_sources.side_effect = ValueError("original source drift")
        if watcher is not None:
            watcher.sample(force=True)
        self.running = False
        return self.exit

    def stop(self, identifier):
        self.calls.append("stop")
        self.running = False

    def kill(self, identifier):
        self.calls.append("kill")
        self.running = False

    def remove(self, identifier):
        self.calls.append("remove")
        if self.cleanup_failure:
            raise ValueError("fake cleanup failure")
        self.removed = True
        return identifier


COMPILE_TUS = tuple(("ue", "Engine/Source/Runtime/" + path) for path in (
    "RHI/Private/DynamicRHI.cpp", "RHI/Private/PipelineStateCache.cpp",
    "VulkanRHI/Private/VulkanRHI.cpp", "VulkanRHI/Private/VulkanDevice.cpp",
    "VulkanRHI/Private/VulkanPipeline.cpp", "VulkanRHI/Private/VulkanDebug.cpp",
))
COMPILE_OVERLAY = tuple(sorted((
    ("carla", task.PROJECT + "/Source/CarlaUnreal.Target.cs"),
    *COMPILE_TUS,
    *(("ue", "Engine/Source/Runtime/" + path) for path in (
        "RHI/Public/DynamicRHI.h", "VulkanRHI/Public/VulkanDynamicRHI.h",
        "VulkanRHI/Private/VulkanDevice.h", "VulkanRHI/Private/VulkanPipeline.h",
    )),
    *(("ue", "Engine/Source/" + name) for name in (
        "carla_parent_admission.h", "carla_owner_admission.h", "carla_compute_worker.h",
        "carla_vulkan_compute_adapter.h", "carla_ue_compute_context.h",
        "carla_vulkan_debug_callback_state.h",
    )),
)))
COMPILE_VULKAN = tuple(("ue", "Engine/Source/ThirdParty/Vulkan/Include/" + name) for name in (
    "vulkan/vulkan_core.h", "vulkan/vk_platform.h",
    "vk_video/vulkan_video_codec_h264std.h", "vk_video/vulkan_video_codec_h264std_encode.h",
    "vk_video/vulkan_video_codec_h265std.h", "vk_video/vulkan_video_codec_h265std_encode.h",
    "vk_video/vulkan_video_codec_h264std_decode.h", "vk_video/vulkan_video_codec_h265std_decode.h",
    "vk_video/vulkan_video_codec_av1std.h", "vk_video/vulkan_video_codec_av1std_decode.h",
    "vk_video/vulkan_video_codecs_common.h",
))
COMPILE_MACROS = dict.fromkeys((
    "CARLA_UE_COMPILE_ONLY_20261205", "CARLA_RHI_PARENT_ADMISSION",
    "CARLA_VULKAN_DEBUG_CALLBACK_STATE", "CARLA_VULKAN_OWNER_ADAPTER",
    "CARLA_VULKAN_COMPUTE_SERVICE",
), "1")

# These explicit fixture APIs test E2 integration, never UE compilation or E3 proof logic.
FAKE_EVIDENCE_SOURCE = b'''
import json
from pathlib import Path
import time

def collect_selected_evidence(roots, output, before, after, *,
                              deadline, initial_free, task_api, catalog, image_builtins=None):
    if time.monotonic() >= deadline:
        raise ValueError("BUILD_TIMEOUT: fixture shared deadline")
    selected = output / "selected"
    selected.mkdir(mode=0o700)
    task_api.write_new(selected / "replay.log", b"explicit fake E3 fixture; no compiler\\n")
    if catalog["fixture_mode"] == "no-action":
        raise ValueError("fixture NO_ACTION: no eligible compile response")
    task_api.write_new(selected / "replay.o", b"explicit fake object fixture")
    proof = {
        "schema_version": 1, "profile": catalog["profile"],
        "status": "SELECTED_COMPILE_PASS_PARTIAL", "source_to_binary": "UNKNOWN",
        "full_action_binding": False, "thread_start_linkage": "UNPROVEN",
        "tus": catalog["tus"], "actions": [{"exit": 0}],
        "macro_scan": catalog["macros"].copy(),
        "files": {"selected/replay.o": task_api.file_identity(selected / "replay.o")},
        "fixture_deadline": deadline,
        "image_builtins": {key: image_builtins[key]
                           for key in ("image_id", "root", "manifest", "files")},
    }
    if catalog["fixture_mode"] == "macro0":
        proof["macro_scan"]["CARLA_UE_COMPILE_ONLY_20261205"] = "0"
    task_api.write_json(selected / "compile-evidence.json", proof)
    return {"path": "selected/compile-evidence.json",
            **task_api.file_identity(selected / "compile-evidence.json")}

def validate_selected_evidence(output, roots, descriptor, before, after, *,
                               task_api, catalog, image_builtins=None):
    if type(descriptor) is not dict or set(descriptor) != {"path", "bytes", "sha256"} \\
            or descriptor["path"] != "selected/compile-evidence.json":
        raise ValueError("fixture selected descriptor differs")
    path = output / descriptor["path"]
    if task_api.file_identity(path) != {key: descriptor[key] for key in ("bytes", "sha256")}:
        raise ValueError("fixture selected proof hash differs")
    value = json.loads(task_api.read_bytes(path))
    expected = {
        "schema_version": 1, "profile": catalog["profile"],
        "status": "SELECTED_COMPILE_PASS_PARTIAL", "source_to_binary": "UNKNOWN",
        "full_action_binding": False, "thread_start_linkage": "UNPROVEN",
        "tus": catalog["tus"], "actions": [{"exit": 0}], "macro_scan": catalog["macros"],
        "image_builtins": {key: image_builtins[key]
                           for key in ("image_id", "root", "manifest", "files")},
    }
    if any(type(value.get(key)) is not type(wanted) or value.get(key) != wanted
           for key, wanted in expected.items()):
        raise ValueError("fixture selected proof fields/macros/actions differ")
    if set(value.get("files", {})) != {"selected/replay.o"}:
        raise ValueError("fixture selected replay files missing")
    for relative, identity in value["files"].items():
        if task_api.file_identity(output / relative) != identity:
            raise ValueError("fixture selected replay output changed")
    for path, identity in image_builtins["files"].items():
        relative = Path(path).relative_to(image_builtins["root"])
        if task_api.file_identity(image_builtins["files_root"] / relative, owned=False) != identity:
            raise ValueError("fixture builtin dependency changed")
    return value
'''


class CompileFixture(Fixture):
    def __init__(self, base, proof_mode="valid", cached_binary=False):
        super().__init__(base)
        self.image_root = base / "fixture-image-builtins"
        for relative, data in BUILTIN_FIXTURE_FILES.items():
            put(self.image_root / relative, data)
        self.image_link_root = base / "fixture-image-link-inputs"
        for source in task.IMAGE_LINK_INPUTS:
            put(self.image_link_root / Path(source).name, b"!<arch>\n")
            (self.image_link_root / Path(source).name).chmod(0o600)
        original_rows = [
            json.loads(line) for line in (self.run / "snapshot-manifest.jsonl").read_bytes().splitlines()
        ]
        for root, relative in (("carla", task.TARGET_INTERMEDIATE),
                               ("ue", "Engine/Intermediate/Build/LinuxArm64")):
            path = self.roots[root] / relative
            if path.exists():
                shutil.rmtree(path)
            original_rows = [
                row for row in original_rows
                if not (row["root"] == root and row["path"].startswith(relative + "/"))
            ]
        if not cached_binary:
            for relative in (task.BINARY, task.RECEIPT):
                (self.roots["carla"] / relative).unlink()
            original_rows = [
                row for row in original_rows
                if (row["root"], row["path"]) not in {("carla", task.BINARY), ("carla", task.RECEIPT)}
            ]
        effective_rows = copy.deepcopy(original_rows)
        for key in (*COMPILE_OVERLAY, *COMPILE_VULKAN):
            root, relative = key
            data = ("effective fixture: " + relative).encode()
            put(self.roots[root] / relative, data)
            identity = task.file_identity(self.roots[root] / relative)
            is_header = relative.startswith("Engine/Source/carla_")
            effective_rows.append({
                "root": root, "path": relative, "type": "file", **identity,
                "origin": "PINNED_HEADER" if is_header else
                "FIXED_TREATMENT" if key in COMPILE_OVERLAY else "ORIGINAL_COPY",
            })
            if not is_header:
                original = b"base fixture" if key in COMPILE_OVERLAY else data
                original_rows.append({
                    "root": root, "path": relative, "type": "file",
                    "bytes": len(original), "sha256": hashlib.sha256(original).hexdigest(),
                })
        for row in effective_rows:
            if row["type"] == "file":
                row.setdefault("origin", "ORIGINAL_COPY")
        for filename, rows in (("snapshot-manifest.jsonl", original_rows),
                               ("compile-input-manifest.jsonl", effective_rows)):
            rows.sort(key=lambda row: (row["root"], row["path"]))
            put(self.run / filename, b"".join((json.dumps(row) + "\n").encode() for row in rows))
        self.receipt.update(
            schema_version=2, profile=task.COMPILE_ONLY_PROFILE,
            snapshot_manifest={
                "path": "snapshot-manifest.jsonl", "entries": len(original_rows),
                **task.file_identity(self.run / "snapshot-manifest.jsonl"),
            },
            compile_input_manifest={
                "path": "compile-input-manifest.jsonl", "entries": len(effective_rows),
                **task.file_identity(self.run / "compile-input-manifest.jsonl"),
            },
        )
        put(self.run / "compile-overlay.json", b'{"fixture":"sealed overlay metadata"}\n')
        self.receipt["compile_overlay"] = {
            "path": "compile-overlay.json", **task.file_identity(self.run / "compile-overlay.json"),
        }
        put(self.run / "preparation.json", json.dumps(self.receipt).encode())
        self.support = base / "fixture-support/scripts/carla"
        self.catalog_path = self.support.parent.parent / "config/carla" / task.COMPILE_CATALOG
        catalog = {
            "profile": task.COMPILE_ONLY_PROFILE, "fixture_mode": proof_mode,
            "tus": [{"root": root, "path": relative} for root, relative in COMPILE_TUS],
            "macros": COMPILE_MACROS,
            "effective": [{"root": root, "path": relative, **task.file_identity(self.roots[root] / relative)}
                          for root, relative in COMPILE_OVERLAY],
            "vulkan": [{"root": root, "path": relative, **task.file_identity(self.roots[root] / relative)}
                       for root, relative in COMPILE_VULKAN],
        }
        catalog_data = json.dumps(catalog, sort_keys=True).encode()
        put(self.catalog_path, catalog_data)
        profile_source = (
            "import hashlib, json\n"
            f"PROFILE = {task.COMPILE_ONLY_PROFILE!r}\n"
            f"CATALOG_NAME = {task.COMPILE_CATALOG!r}\n"
            "EFFECTIVE_MANIFEST_PATH = 'compile-input-manifest.jsonl'\n"
            "OVERLAY_PATH = 'compile-overlay.json'\n"
            f"SELECTED_TUS = {COMPILE_TUS!r}\n"
            f"FIXED_EVIDENCE_PATHS = {tuple(sorted((*COMPILE_OVERLAY, *COMPILE_VULKAN)))!r}\n"
            "def load_catalog(path):\n"
            "    data = path.read_bytes()\n"
            f"    if hashlib.sha256(data).hexdigest() != {hashlib.sha256(catalog_data).hexdigest()!r}:\n"
            "        raise ValueError('fixture pinned catalog changed')\n"
            "    return json.loads(data)\n"
            "def effective_identities(catalog):\n"
            "    return {(row['root'], row['path']): {key: row[key] for key in ('bytes', 'sha256')}\n"
            "            for row in catalog['effective']}\n"
            "def vulkan_identities(catalog):\n"
            "    return {(row['root'], row['path']): {key: row[key] for key in ('bytes', 'sha256')}\n"
            "            for row in catalog['vulkan']}\n"
        ).encode()
        put(self.support / task.COMPILE_HELPERS[0], profile_source)
        put(self.support / task.COMPILE_HELPERS[1], FAKE_EVIDENCE_SOURCE)
        put(self.support / "isolated_build_task.py", (ROOT / "scripts/carla/isolated_build_task.py").read_bytes())


class IsolatedBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.fixture = Fixture(self.base)
        self.patchers = (
            mock.patch.object(launcher, "OUTPUT_ROOT", self.base),
            mock.patch.object(launcher, "preparation_module", return_value=self.fixture.prep),
            mock.patch.object(launcher.shutil, "disk_usage", return_value=FREE_SPACE),
            mock.patch.object(launcher, "available_bytes", return_value=FREE_SPACE.free),
        )
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        self.docker = None

    def run_fixture(self, profile=task.CONTROL, **kwargs):
        def factory(attempt, artifacts):
            self.docker = FakeDocker(self.fixture, attempt, **kwargs)
            self.docker.artifacts = artifacts
            return self.docker
        return launcher.execute(self.fixture.run, factory, profile)

    def monitor_fixture(self, path=None):
        path = path or self.fixture.run
        pins = launcher.BindPins([path])
        pins.__enter__()
        self.addCleanup(pins.__exit__, None, None, None)
        monitor = launcher.DiskMonitor(path, pins)
        self.addCleanup(monitor.close)
        return monitor, pins

    @contextmanager
    def fresh_fixture(self):
        previous = self.fixture
        self.scenario = getattr(self, "scenario", 0) + 1
        base = self.base / ("scenario-" + str(self.scenario))
        base.mkdir(mode=0o700)
        self.fixture = Fixture(base)
        try:
            with mock.patch.object(launcher, "OUTPUT_ROOT", base), \
                    mock.patch.object(launcher, "preparation_module", return_value=self.fixture.prep):
                yield
        finally:
            self.fixture = previous

    def test_profile_plan_is_fixed_readonly_and_evidence_cap_stays_eight_gib(self):
        missing = self.base / "baseline-not-created"
        with mock.patch.object(launcher, "execute", side_effect=AssertionError("execution")), \
                mock.patch("sys.stdout", new=io.StringIO()) as output:
            self.assertEqual(launcher.main([
                "--preparation-dir", str(missing), "--profile", task.DOTNET_FSIZE_PROFILE]), 0)
        value = json.loads(output.getvalue())
        self.assertEqual(value["profile"], "dotnet-fsize-2tib")
        self.assertEqual(value["command"], FIXED_COMMAND)
        self.assertEqual(value["limits"]["process_fsize_bytes"], 2199023255552)
        self.assertEqual(value["limits"]["file_bytes"], 8 * task.GIB)
        self.assertEqual(task.MAX_FILE, 8 * task.GIB)
        self.assertEqual(launcher.plan(missing)["limits"]["process_fsize_bytes"], 8 * task.GIB)
        self.assertFalse(missing.exists())
        self.fixture.prep.validate_prepared_snapshot.assert_not_called()
        for profile in (True, None, 2199023255552, [], {}, "unlimited", "dotnet-fsize-2tib "):
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                launcher.plan(missing, profile)
        with self.assertRaises(SystemExit), mock.patch("sys.stderr", new=io.StringIO()):
            launcher.main(["--preparation-dir", str(missing), "--profile", "unlisted"])
        source = self.base / "bounded-evidence"
        put(source, b"small")
        metadata = source.stat()
        large = SimpleNamespace(st_mode=metadata.st_mode, st_size=8 * task.GIB + 1,
                                st_uid=metadata.st_uid, st_nlink=1)
        with mock.patch.object(task.os, "fstat", return_value=large), \
                self.assertRaisesRegex(ValueError, "unbounded"):
            task.file_identity(source)

    def test_profile_compile_remains_partial_with_fixed_command_and_preservation(self):
        result = self.run_fixture(profile=task.DOTNET_FSIZE_PROFILE)
        self.assertEqual(result["status"], "BUILD_OUTPUT_PARTIAL", result["errors"])
        self.assertEqual(result["source_to_binary"], "PARTIAL")
        self.assertEqual(result["task_result"]["command"], FIXED_COMMAND)
        self.assertEqual(result["task_result"]["environment"], task.build_environment())
        self.assertEqual(result["task_result"]["effective_fsize"], [2199023255552] * 2)
        self.assertEqual(result["task_result"]["limits"]["file_bytes"], 8 * task.GIB)
        self.assertIn("fsize=2199023255552:2199023255552", self.docker.arguments)
        self.assertEqual(self.docker.arguments[-2:], ["--profile", task.DOTNET_FSIZE_PROFILE])
        self.assertEqual(self.fixture.prep.validate_prepared_snapshot.call_count, 2)
        self.assertTrue(result["original_sources_preserved"])
        self.assertTrue(result["cleaned"])
        self.assertEqual(result["task_result"]["cache_provenance"], "CACHED_UNPROVED")
        self.assertFalse(result["task_result"]["full_action_binding"])
        monitor = result["host_disk_monitor"]
        launcher.validate_disk_monitor(monitor, self.fixture.run, launcher.BindPins.identity(self.fixture.run.stat()))
        self.assertFalse(monitor["active"])
        self.assertTrue(monitor["closed"])
        self.assertEqual(monitor["policy"]["interval_seconds"], 1.0)
        self.assertEqual(monitor["policy"]["max_gap_seconds"], 5.0)

    def test_profile_noop_relink_and_process_errors_are_not_promoted(self):
        for mode, status, code in (
            ("noop", "BUILD_NO_NEW_OUTPUT", 3), ("relink", "BUILD_OUTPUT_PARTIAL", 0),
            ("failure", "BUILD_FAILED", 42), ("signal", "BUILD_FAILED", 1),
            ("compile-signal", "BUILD_FAILED", 1),
        ):
            with self.subTest(mode=mode), self.fresh_fixture():
                result = self.run_fixture(profile=task.DOTNET_FSIZE_PROFILE, mode=mode)
                self.assertEqual(result["status"], status, result["errors"])
                self.assertEqual(result["container_exit"], code)
                self.assertTrue(result["cleaned"])
                if "signal" in mode:
                    self.assertEqual(result["task_result"]["errors"], task.process_errors(-25))
                    self.assertEqual(result["source_to_binary"], "UNKNOWN")
                    self.assertFalse((Path(result["attempt_dir"]) / "output/stage").exists())

    def test_profile_inspector_rejects_limit_type_command_and_security_drift(self):
        for mutation in (
            lambda value: value["HostConfig"]["Ulimits"][1].update(Soft=8 * task.GIB),
            lambda value: value["HostConfig"]["Ulimits"][1].update(Hard=2199023255552.0),
            lambda value: value["HostConfig"]["Ulimits"][0].update(Soft=False),
            lambda value: value["Args"].append("--unreviewed"),
            lambda value: value["HostConfig"].update(NetworkMode="host"),
            lambda value: value["HostConfig"].update(CapAdd=["SYS_PTRACE"]),
            lambda value: value["Mounts"][0].update(RW=False),
        ):
            with self.subTest(mutation=mutation):
                result = self.run_fixture(profile=task.DOTNET_FSIZE_PROFILE,
                                          mutate=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertNotIn("start", self.docker.calls)

    def test_profile_task_drift_rejected_including_failed_task_paths(self):
        for mode in ("compile", "failure"):
            for mutation in (
                lambda value: value.update(profile=task.CONTROL),
                lambda value: value.update(profile=True),
                lambda value: value.update(expected_fsize_bytes=2199023255552.0),
                lambda value: value.update(effective_fsize=[2199023255552.0] * 2),
                lambda value: value["limits"].update(file_bytes=2199023255552),
                lambda value: value["limits"].update(process_fsize_bytes=True),
            ):
                with self.subTest(mode=mode, mutation=mutation):
                    result = self.run_fixture(profile=task.DOTNET_FSIZE_PROFILE, mode=mode,
                                              result_mutation=lambda value, docker: mutation(value))
                    self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                    self.assertIn("fixed build task", result["errors"][0]["error"])
                    self.assertEqual(result["source_to_binary"], "UNKNOWN")
                    self.assertTrue(result["cleaned"])

    def test_profile_task_checks_effective_limit_before_dependencies(self):
        output = self.base / "wrong-fsize"
        output.mkdir()
        with mock.patch.object(task.resource, "setrlimit") as limits, \
                mock.patch.object(task.resource, "getrlimit", return_value=(task.MAX_FILE,) * 2), \
                mock.patch.object(task, "require_dependencies", side_effect=AssertionError("dependencies")):
            value, code = task.execute_task(output, task.DOTNET_FSIZE_PROFILE)
        self.assertEqual(code, 1)
        self.assertEqual(value["status"], "BUILD_TASK_FAILED")
        self.assertIn("effective task process fsize", value["errors"][0]["error"])
        self.assertEqual(limits.call_args_list, [
            mock.call(task.resource.RLIMIT_CORE, (0, 0)),
            mock.call(task.resource.RLIMIT_FSIZE, (2199023255552, 2199023255552)),
        ])

    def test_sdk_root_is_omitted_and_host_value_cannot_reach_build_child(self):
        self.assertNotIn("UE_SDKS_ROOT", task.build_environment())
        source = self.fixture.roots["ue"] / "Engine/Source"
        source.mkdir()
        program = "import json,os; print(json.dumps(dict(os.environ), sort_keys=True))"
        for profile in task.PROFILES:
            with self.subTest(profile=profile):
                output = self.base / ("environment-" + profile)
                output.mkdir(mode=0o700)
                planned = launcher.planned_command(profile)
                arguments = launcher.create_arguments(self.fixture.run, output, "env-fixture", profile)
                self.assertEqual(planned[:2], ["/usr/bin/env", "-i"])
                self.assertFalse(any(value.startswith("UE_SDKS_ROOT=") for value in planned + arguments))
                boundary = planned.index("/usr/bin/python3")
                with mock.patch.dict(os.environ, {"UE_SDKS_ROOT": "/host/sdk-sentinel"}), \
                        mock.patch.object(task, "ROOTS", self.fixture.roots), \
                        mock.patch.object(task, "fixed_command",
                                          return_value=[sys.executable, "-I", "-B", "-S", "-c", program]):
                    self.assertEqual(task.run_build(output), 0)
                    isolated = subprocess.run(
                        [*planned[:boundary], sys.executable, "-I", "-B", "-S", "-c", program],
                        check=True, capture_output=True, timeout=5,
                    )
                observed = json.loads((output / "ubt.stdout").read_bytes())
                self.assertEqual(observed, task.build_environment())
                self.assertEqual(json.loads(isolated.stdout), observed)
                self.assertNotIn("UE_SDKS_ROOT", observed)

    def test_host_rejects_reintroduced_sdk_root_in_build_environment(self):
        for profile in (task.CONTROL, task.DOTNET_FSIZE_PROFILE):
            for root in ("", "/host/sdk-sentinel"):
                with self.subTest(profile=profile, root=root), self.fresh_fixture():
                    result = self.run_fixture(
                        profile=profile,
                        result_mutation=lambda value, docker: value["environment"].update(UE_SDKS_ROOT=root),
                    )
                    self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                    self.assertIn("fixed build task identity", result["errors"][0]["error"])
                    self.assertEqual(result["source_to_binary"], "UNKNOWN")
                    self.assertTrue(result["cleaned"])

    def test_default_helper_api_supports_diagnostic_specialization_without_profile_arguments(self):
        attempt = self.fixture.run / "output/diagnostic-default"
        command = ["/usr/bin/env", "-i", "/usr/bin/python3", "-I", "-B", "-S", "/task/diagnostic.py"]
        mounts = {"/task": (attempt / "input", True), "/output": (attempt / "output", False)}
        with mock.patch.object(launcher, "planned_command", new=lambda: command), \
                mock.patch.object(launcher, "mount_table", new=lambda path, attempt: mounts), \
                mock.patch.object(launcher, "LABEL", "com.carla.diagnostic-fixture"):
            docker = FakeDocker(self.fixture, attempt)
            args = launcher.create_arguments(self.fixture.run, attempt, "diagnostic-fixture")
            docker.create(args)
            self.assertIn(f"fsize={8 * task.GIB}:{8 * task.GIB}", args)
            value = docker.inspect(docker.identifier)
            launcher.validate_container(value, docker.identifier, docker.name, self.fixture.run, attempt)
            value["HostConfig"]["Ulimits"][1].update(Soft=2199023255552, Hard=2199023255552)
            with self.assertRaises(ValueError):
                launcher.validate_container(value, docker.identifier, docker.name, self.fixture.run, attempt)
        class ExistingCaller(launcher.DockerCLI):
            def call(self, args, timeout=30, sinks=None, check=True):
                return SimpleNamespace(returncode=0)
        caller = object.__new__(ExistingCaller)
        self.assertEqual(caller.start_attached("b" * 64, io.BytesIO(), io.BytesIO()), 0)

    def test_host_monitor_does_not_enumerate_source_and_bounds_samples(self):
        monitor, pins = self.monitor_fixture()
        clock = SimpleNamespace(now=10.0)
        clock.monotonic = lambda: clock.now
        with mock.patch.object(launcher, "time", clock), \
                mock.patch.object(launcher.os, "scandir", side_effect=AssertionError("source scan")):
            monitor.start()
            for index in range(70):
                clock.now += 1.0
                monitor.sample()
            monitor.finish()
        monitor.close()
        evidence = monitor.report()
        self.assertEqual(len(evidence["samples"]), 64)
        self.assertEqual(evidence["sample_count"], 72)
        launcher.validate_disk_monitor(evidence, self.fixture.run,
                                       launcher.BindPins.identity(os.fstat(pins.private_fd(self.fixture.run))))

    def test_host_monitor_reserve_growth_gap_and_exception_boundaries(self):
        for sampled, reason in ((launcher.DISK_RESERVE - 1, "free-reserve"),
                                (FREE_SPACE.free - launcher.DISK_GROWTH - 1, "filesystem-growth")):
            with self.subTest(reason=reason):
                monitor, _ = self.monitor_fixture()
                monitor.start()
                with mock.patch.object(launcher, "available_bytes", return_value=sampled), \
                        self.assertRaisesRegex(ValueError, reason):
                    monitor.sample(force=True)
                self.assertEqual(monitor.min_free, sampled)
                self.assertTrue(monitor.errors)
        monitor, _ = self.monitor_fixture()
        clock = SimpleNamespace(now=10.0)
        clock.monotonic = lambda: clock.now
        with mock.patch.object(launcher, "time", clock):
            monitor.start()
            clock.now = 15.0
            monitor.sample(force=True)
            clock.now = 20.0001
            with self.assertRaisesRegex(ValueError, "gap"):
                monitor.sample(force=True)
        self.assertGreater(monitor.max_gap, 5)
        monitor, _ = self.monitor_fixture()
        with mock.patch.object(launcher, "available_bytes", side_effect=OSError("fixture statvfs failure")), \
                self.assertRaisesRegex(ValueError, "statvfs"):
            monitor.start()
        self.assertTrue(monitor.errors)

    def test_host_monitor_fd_and_preserved_leaf_ancestor_identity(self):
        monitor, _ = self.monitor_fixture()
        original = os.fstat
        def metadata(fd):
            value = original(fd)
            if fd == monitor.fd:
                return SimpleNamespace(st_dev=value.st_dev, st_ino=value.st_ino + 1,
                                       st_mode=value.st_mode, st_uid=value.st_uid, st_gid=value.st_gid)
            return value
        with mock.patch.object(launcher.os, "fstat", side_effect=metadata), \
                self.assertRaisesRegex(ValueError, "FD identity"):
            monitor.start()
        ancestor = self.base / "monitor-parent"
        leaf = ancestor / "run"
        leaf.mkdir(parents=True, mode=0o700)
        other, _ = self.monitor_fixture(leaf)
        other.start()
        old = ancestor.with_name("old-monitor-parent")
        saved = leaf.stat().st_ino
        ancestor.rename(old)
        ancestor.mkdir(mode=0o700)
        (old / "run").rename(leaf)
        self.assertEqual(leaf.stat().st_ino, saved)
        with self.assertRaisesRegex(ValueError, "ancestor"):
            other.sample(force=True)

    def test_silent_host_transport_samples_and_reaps_client_on_monitor_exception(self):
        for failure in (False, True):
            with self.subTest(failure=failure):
                monitor, _ = self.monitor_fixture()
                docker = object.__new__(launcher.DockerCLI)
                docker.prefix = [sys.executable, "-c", "import time; time.sleep(1.1)"]
                docker.client_fds = ()
                monitor.start()
                original, processes = subprocess.Popen, []
                def launched(*args, **kwargs):
                    process = original(*args, **kwargs)
                    processes.append(process)
                    return process
                with mock.patch.object(launcher.subprocess, "Popen", side_effect=launched):
                    if failure:
                        with mock.patch.object(monitor, "sample", side_effect=ValueError("fixture monitor error")), \
                                self.assertRaisesRegex(ValueError, "monitor error"):
                            docker.start_attached("b" * 64, io.BytesIO(), io.BytesIO(), watcher=monitor)
                    else:
                        self.assertEqual(docker.start_attached(
                            "b" * 64, io.BytesIO(), io.BytesIO(), watcher=monitor), 0)
                self.assertIsNotNone(processes[0].poll())
                monitor.finish()
                monitor.close()
                if not failure:
                    self.assertGreaterEqual(monitor.count, 3)

    def test_profile_attached_log_ceiling_rejects_chunk_before_writing(self):
        docker = object.__new__(launcher.DockerCLI)
        docker.prefix = [sys.executable, "-c", "import sys; sys.stdout.write('x'*1000)"]
        docker.client_fds = ()
        sink = io.BytesIO()
        watcher = SimpleNamespace(sample=lambda: None)
        with mock.patch.object(task, "MAX_LOG", 32), self.assertRaisesRegex(ValueError, "byte bound"):
            docker.start_attached("b" * 64, sink, io.BytesIO(), watcher=watcher)
        self.assertEqual(sink.getvalue(), b"")

    def test_profile_host_monitor_failure_prevents_partial_and_uses_serial_owned_cleanup(self):
        for owner_changed in (False, True):
            with self.subTest(owner_changed=owner_changed):
                def mutation(value, docker):
                    if owner_changed and docker.started:
                        value["Config"]["Labels"][launcher.LABEL + ".owner"] = "other"
                def completed(value, docker):
                    clock.now = 5.0001
                clock = SimpleNamespace(now=0.0)
                clock.monotonic = lambda: clock.now
                with mock.patch.object(launcher, "time", clock):
                    result = self.run_fixture(profile=task.DOTNET_FSIZE_PROFILE,
                                              result_mutation=completed, mutate=mutation)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertEqual(result["source_to_binary"], "UNKNOWN")
                self.assertTrue(result["host_disk_monitor"]["closed"])
                self.assertFalse(result["host_disk_monitor"]["active"])
                self.assertTrue(result["host_disk_monitor"]["errors"])
                self.assertEqual("stop" in self.docker.calls, not owner_changed)
                self.assertEqual(result["cleaned"], not owner_changed)
                self.assertTrue(result["report_persisted"])

    def test_profile_monitor_error_original_drift_cleanup_and_persistence_cannot_pass(self):
        for mode in ("monitor-error", "original", "cleanup", "persistence"):
            with self.subTest(mode=mode), self.fresh_fixture():
                calls = 0
                def available(fd):
                    nonlocal calls
                    calls += 1
                    if mode == "monitor-error" and calls == 3:
                        raise OSError("fixture host monitor failed")
                    return FREE_SPACE.free
                persistence = mock.patch.object(launcher.AttemptDirectory, "replace_result",
                                                side_effect=OSError("fixture persistence")) \
                    if mode == "persistence" else nullcontext()
                with mock.patch.object(launcher, "available_bytes", side_effect=available), \
                        persistence:
                    result = self.run_fixture(profile=task.DOTNET_FSIZE_PROFILE,
                                              original_drift=mode == "original",
                                              cleanup_failure=mode == "cleanup")
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertEqual(result["source_to_binary"], "UNKNOWN")
                self.assertTrue(result["host_disk_monitor"]["closed"])
                self.assertEqual(result["cleaned"], mode != "cleanup")
                if mode == "persistence":
                    self.assertFalse(result["report_persisted"])
                if mode == "original":
                    self.assertFalse(result["original_sources_preserved"])

    def test_profile_monitor_ancestry_failure_retains_original_attempt_report(self):
        old = self.fixture.run.with_name("original-profile-run")
        def replaced(value, docker):
            self.fixture.run.rename(old)
            self.fixture.run.mkdir(mode=0o700)
        result = self.run_fixture(profile=task.DOTNET_FSIZE_PROFILE, result_mutation=replaced)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertEqual(result["source_to_binary"], "UNKNOWN")
        self.assertTrue(result["host_disk_monitor"]["closed"])
        self.assertTrue(result["report_persisted"])
        self.assertTrue(result["report_retained_via_fd"])
        self.assertFalse(result["filesystem_ancestry_preserved"])
        self.assertFalse(result["original_sources_preserved"])
        retained = old / "output" / Path(result["attempt_dir"]).name / "runner-result.json"
        self.assertEqual(json.loads(retained.read_bytes())["status"], "ISOLATED_BUILD_FAILED")
        self.assertEqual(list(self.fixture.run.iterdir()), [])

    def test_host_monitor_fd_close_error_and_failed_initialization_do_not_leak(self):
        monitor, _ = self.monitor_fixture()
        monitor.start()
        monitor.finish()
        fd = monitor.fd
        original = os.close
        def closed(number):
            if number == fd:
                raise OSError("fixture close error")
            return original(number)
        with mock.patch.object(launcher.os, "close", side_effect=closed):
            monitor.close()
        original(fd)
        self.assertFalse(monitor.report()["closed"])
        self.assertIn("fixture close error", monitor.errors[0])
        duplicated = []
        duplicate = os.dup
        def opened(number):
            fd = duplicate(number)
            duplicated.append(fd)
            return fd
        with launcher.BindPins([self.fixture.run]) as pins, \
                mock.patch.object(launcher.os, "dup", side_effect=opened), \
                mock.patch.object(launcher, "available_bytes", side_effect=OSError("fixture initial statvfs")), \
                self.assertRaisesRegex(OSError, "initial statvfs"):
            launcher.DiskMonitor(self.fixture.run, pins)
        self.assertEqual(len(duplicated), 1)
        with self.assertRaises(OSError):
            os.fstat(duplicated[0])

    def test_profile_report_headroom_exact_failure_and_just_enough_acceptance(self):
        allocation = 2 * task.MAX_JSON
        for remaining, passed in ((0, False), (allocation, True)):
            with self.subTest(remaining=remaining), self.fresh_fixture():
                initial = launcher.DISK_RESERVE + launcher.DISK_GROWTH
                sampled = launcher.DISK_RESERVE + remaining
                current = SimpleNamespace(free=initial)
                writes = []
                original = launcher.AttemptDirectory.replace_result
                def persisted(artifacts, value, detached=False):
                    parent = artifacts.directory_fd()
                    before = os.fstat(parent).st_blocks * 512
                    original(artifacts, value, detached)
                    metadata = os.stat("runner-result.json", dir_fd=parent, follow_symlinks=False)
                    used = metadata.st_blocks * 512 + max(0, os.fstat(parent).st_blocks * 512 - before)
                    writes.append((metadata.st_size, used))
                    current.free -= used
                def completed(value, docker):
                    current.free = sampled
                with mock.patch.object(launcher, "available_bytes", side_effect=lambda fd: current.free), \
                        mock.patch.object(launcher.AttemptDirectory, "replace_result", new=persisted):
                    result = self.run_fixture(profile=task.DOTNET_FSIZE_PROFILE, result_mutation=completed)
                self.assertEqual(result["status"], "BUILD_OUTPUT_PARTIAL" if passed else "ISOLATED_BUILD_FAILED",
                                 result["errors"])
                self.assertEqual(result["task_result"]["ubt_exit"], 0)
                self.assertTrue(result["original_sources_preserved"])
                self.assertTrue(result["cleaned"])
                self.assertTrue(result["report_persisted"])
                self.assertEqual(len(writes), 1)
                self.assertLessEqual(writes[0][0], task.MAX_JSON)
                self.assertLessEqual(writes[0][1], allocation)
                if passed:
                    self.assertGreaterEqual(current.free, launcher.DISK_RESERVE)
                else:
                    self.assertIn("headroom", result["errors"][-1]["error"])
                    self.assertEqual(result["source_to_binary"], "UNKNOWN")

    def test_host_monitor_schema_and_final_headroom_reject_fabrication(self):
        result = self.run_fixture(profile=task.DOTNET_FSIZE_PROFILE)
        evidence = result["host_disk_monitor"]
        identity = launcher.BindPins.identity(self.fixture.run.stat())
        for key, invalid in (("active", True), ("closed", False), ("finished", False),
                             ("schema_version", True), ("sample_count", True),
                             ("max_gap_seconds", float("nan")), ("max_gap_seconds", 5.01),
                             ("root", "/tmp/unrelated"), ("root_identity", [float(item) for item in identity]),
                             ("samples", []), ("errors", ["failure"])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                launcher.validate_disk_monitor(dict(evidence, **{key: invalid}), self.fixture.run, identity)
        allocation = 2 * task.MAX_JSON
        for fields in ({"min_free_bytes": launcher.DISK_RESERVE + allocation - 1, "max_free_loss_bytes": 0},
                       {"min_free_bytes": FREE_SPACE.free, "max_free_loss_bytes": launcher.DISK_GROWTH - allocation + 1}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                launcher.validate_report_headroom(fields)

    def test_plan_has_no_side_effects_or_preparation_or_docker(self):
        missing = self.base / "baseline-not-created"
        with mock.patch.object(launcher, "DockerCLI", side_effect=AssertionError("Docker called")):
            value = launcher.plan(missing)
        self.assertEqual(value["status"], "PLAN_ONLY")
        self.assertFalse(missing.exists())
        self.fixture.prep.validate_prepared_snapshot.assert_not_called()
        self.assertEqual(set(value["scope"].values()), {False})

    def test_cli_is_frozen_and_abbreviations_rejected(self):
        for option in ("--image", "--command", "--source-root", "--jobs", "--exec"):
            with self.subTest(option=option), self.assertRaises(SystemExit), \
                    mock.patch("sys.stderr", new=io.StringIO()):
                launcher.main(["--preparation-dir", str(self.fixture.run), option, "anything"])

    def test_strict_paths(self):
        for path in (Path("relative"), self.base / "../baseline-escape",
                     self.base / "arbitrary", Path("/tmp/baseline-unrelated")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                launcher.plan(path)
        link = self.base / "baseline-symlink"
        link.symlink_to(self.fixture.run, target_is_directory=True)
        with self.assertRaises(OSError):
            launcher.require_run_path(link)

    def test_receipt_identity_and_schema_mutations_rejected(self):
        for key, value in (
            ("status", "PASS"), ("schema_version", True), ("image_id", "sha256:" + "c" * 64),
            ("run_dir", "/tmp/elsewhere"), ("source_roots", {}), ("snapshot_roots", {}),
            ("scope", dict(task.SCOPE, gpu_runtime_tested=True)),
            ("limits", {"build_growth_bytes": 0}), ("source_identity", {}),
            ("source_to_binary", "FULL"), ("errors", [{"error": "failed"}]),
        ):
            with self.subTest(key=key):
                receipt = dict(self.fixture.receipt, **{key: value})
                with self.assertRaises(ValueError):
                    launcher.validate_receipt(self.fixture.run, receipt)
        receipt = self.fixture.receipt.copy()
        del receipt["verification"]
        with self.assertRaises(ValueError):
            launcher.validate_receipt(self.fixture.run, receipt)

    def test_seals_detect_content_and_identity_receipt_drift(self):
        for relative in ("snapshot-manifest.jsonl", "source-identity/carla-tracked.patch",
                         "preparation.json"):
            with self.subTest(relative=relative):
                path = self.fixture.run / relative
                original = path.read_bytes()
                seals = launcher.seal_preparation(self.fixture.run, self.fixture.receipt)
                path.write_bytes(original + b" ")
                if relative == "preparation.json":
                    self.assertNotEqual(
                        launcher.seal_preparation(self.fixture.run, self.fixture.receipt), seals
                    )
                else:
                    with self.assertRaises(ValueError):
                        launcher.seal_preparation(self.fixture.run, self.fixture.receipt)
                path.write_bytes(original)

    def test_missing_helper_fails_closed_before_docker(self):
        with mock.patch.object(launcher, "HERE", self.base), \
                mock.patch.object(launcher, "preparation_module",
                                  wraps=lambda: launcher.load_module(
                                      self.base / "prepare_isolated_baseline.py", "missing")):
            result = self.run_fixture()
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertIsNone(self.docker)
        self.assertEqual(result["failure_stage"], "preparation")

    def test_compilation_new_output_is_only_partial_and_host_verified(self):
        result = self.run_fixture()
        self.assertEqual(result["status"], "BUILD_OUTPUT_PARTIAL", result.get("errors"))
        self.assertEqual(result["source_to_binary"], "PARTIAL")
        self.assertTrue(result["original_sources_preserved"])
        self.assertTrue(result["cleaned"])
        self.assertEqual(self.fixture.prep.validate_prepared_snapshot.call_count, 2)
        self.assertEqual(result["task_result"]["action_kind"], "COMPILATION")
        self.assertEqual(result["task_result"]["cache_provenance"], "CACHED_UNPROVED")
        self.assertFalse(result["task_result"]["full_action_binding"])
        self.assertEqual(result["task_result"]["errors"], [])
        self.assertEqual(result["errors"], [])
        self.assertTrue((Path(result["attempt_dir"]) / "runner-result.json").is_file())

    def test_noop_and_relink_are_distinct(self):
        noop = self.run_fixture(mode="noop")
        self.assertEqual(noop["status"], "BUILD_NO_NEW_OUTPUT", noop.get("errors"))
        self.assertEqual(noop["task_result"]["ubt_exit"], 0)
        self.assertEqual(noop["container_exit"], 3)
        self.assertEqual(noop["source_to_binary"], "UNKNOWN")
        self.assertEqual(noop["task_result"]["errors"], [])
        relink = self.run_fixture(mode="relink")
        self.assertEqual(relink["status"], "BUILD_OUTPUT_PARTIAL", relink.get("errors"))
        self.assertEqual(relink["task_result"]["action_kind"], "RELINK")
        self.assertEqual(relink["source_to_binary"], "PARTIAL")

    def test_actual_build_failure_and_logs_preserved(self):
        result = self.run_fixture(mode="failure")
        self.assertEqual(result["status"], "BUILD_FAILED", result.get("errors"))
        self.assertEqual(result["task_result"]["ubt_exit"], 42)
        self.assertEqual(result["container_exit"], 42)
        self.assertEqual(result["failure_stage"], "ubt")
        self.assertTrue(result["cleaned"])
        self.assertTrue((Path(result["attempt_dir"]) / "output/ubt.stdout").is_file())

    def assert_process_failure(self, mode, diagnostic, container_exit):
        result = self.run_fixture(mode=mode)
        self.assertEqual(result["status"], "BUILD_FAILED", result.get("errors"))
        self.assertEqual(result["task_result"]["ubt_exit"], diagnostic["raw_returncode"])
        self.assertEqual(result["task_result"]["errors"], [diagnostic])
        self.assertEqual(result["container_exit"], container_exit)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["failure_stage"], "ubt")
        self.assertEqual(result["source_to_binary"], "UNKNOWN")
        self.assertFalse(result["task_result"]["new_binary"])
        self.assertEqual(result["task_result"]["action_kind"], "NO_ACTION")
        self.assertTrue(result["cleaned"])
        attempt = Path(result["attempt_dir"])
        saved_task = json.loads((attempt / "output/task-result.json").read_bytes())
        saved_runner = json.loads((attempt / "runner-result.json").read_bytes())
        self.assertEqual(saved_task["errors"], [diagnostic])
        self.assertEqual(saved_task["task_exit"], container_exit)
        self.assertEqual(saved_runner["task_result"]["errors"], [diagnostic])
        self.assertEqual(saved_runner["task_result"]["ubt_exit"], diagnostic["raw_returncode"])
        self.assertFalse((attempt / "output/stage").exists())
        stdout = io.StringIO()
        with mock.patch.object(launcher, "execute", return_value=result), \
                mock.patch("sys.stdout", stdout):
            self.assertEqual(launcher.main(["--execute", "--preparation-dir", str(self.fixture.run)]), 1)
        self.assertEqual(json.loads(stdout.getvalue())["task_result"]["errors"], [diagnostic])
        return result

    def test_negative_process_exit_records_signal_in_task_runner_and_cli(self):
        self.assert_process_failure("signal", {
            "stage": "ubt", "code": "PROCESS_SIGNAL", "raw_returncode": -25,
            "signal": 25, "signal_name": "SIGXFSZ",
        }, 1)

    def test_positive_process_exit_records_raw_exit_in_task_runner_and_cli(self):
        self.assert_process_failure("failure", {
            "stage": "ubt", "code": "PROCESS_EXIT", "raw_returncode": 42,
        }, 42)

    def test_unknown_process_signal_has_honest_fallback(self):
        self.assertEqual(task.process_errors(-9999), [{
            "stage": "ubt", "code": "PROCESS_SIGNAL", "raw_returncode": -9999,
            "signal": 9999, "signal_name": "UNKNOWN_SIGNAL",
        }])
        self.assertEqual(task.process_errors(0), [])

    def test_process_signal_after_changed_binary_cannot_promote_success_or_stage(self):
        result = self.run_fixture(mode="compile-signal")
        self.assertEqual(result["status"], "BUILD_FAILED", result.get("errors"))
        self.assertEqual(result["task_result"]["ubt_exit"], -25)
        self.assertEqual(result["task_result"]["errors"][0]["code"], "PROCESS_SIGNAL")
        self.assertEqual(result["task_result"]["action_kind"], "COMPILATION")
        self.assertTrue(result["task_result"]["new_binary"])
        self.assertEqual(result["source_to_binary"], "UNKNOWN")
        self.assertFalse((Path(result["attempt_dir"]) / "output/stage").exists())
        self.assertEqual(result["container_exit"], 1)

    def run_inventory_exception(self, mode="signal", result_mutation=None):
        original = task.inventory

        def inventory(roots, destination):
            if destination.name == "artifacts-after.jsonl":
                raise ValueError("fixture post-process inventory failure")
            return original(roots, destination)

        with mock.patch.object(task, "inventory", side_effect=inventory):
            return self.run_fixture(mode=mode, result_mutation=result_mutation)

    def test_process_failure_survives_later_inventory_exception(self):
        for mode, raw in (("signal", -25), ("failure", 42)):
            with self.subTest(mode=mode):
                result = self.run_inventory_exception(mode=mode)
                self.assertEqual(result["status"], "BUILD_TASK_FAILED", result.get("errors"))
                errors = result["task_result"]["errors"]
                self.assertEqual(errors[0], task.process_errors(raw)[0])
                self.assertEqual(errors[1]["stage"], "inventory-after")
                self.assertIn("fixture post-process inventory failure", errors[1]["error"])
                saved = json.loads((Path(result["attempt_dir"]) / "output/task-result.json").read_bytes())
                self.assertEqual(saved["errors"], errors)
                self.assertEqual(saved["ubt_exit"], raw)
                self.assertEqual(result["source_to_binary"], "UNKNOWN")
                self.assertFalse((Path(result["attempt_dir"]) / "output/stage").exists())
                self.assertNotIn("artifacts-after.jsonl", saved.get("inventory", {}))
                self.assertEqual(result["container_exit"], 1)
                self.assertTrue(result["cleaned"])

    def test_early_failure_rejects_forged_missing_duplicate_process_diagnostics(self):
        mutations = (
            lambda value: value["errors"][0].update(raw_returncode=-24),
            lambda value: value["errors"][0].update(signal=24),
            lambda value: value["errors"][0].update(signal_name="SIGXCPU"),
            lambda value: value["errors"][0].update(code="PROCESS_EXIT"),
            lambda value: value["errors"][0].update(stage="inventory-after"),
            lambda value: value["errors"][0].pop("signal_name"),
            lambda value: value["errors"].pop(0),
            lambda value: value["errors"].append(dict(value["errors"][0])),
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                result = self.run_inventory_exception(
                    result_mutation=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("UBT process diagnostics", result["errors"][0]["error"])
                self.assertTrue(result["cleaned"])
        for mutation in (
            lambda value: value["errors"][0].update(raw_returncode=43),
            lambda value: value["errors"][0].pop("raw_returncode"),
            lambda value: value["errors"].pop(0),
            lambda value: value["errors"].append(dict(value["errors"][0])),
        ):
            with self.subTest(positive_mutation=mutation):
                result = self.run_inventory_exception(
                    mode="failure", result_mutation=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("UBT process diagnostics", result["errors"][0]["error"])

    def test_process_diagnostics_reject_boolean_or_float_numbers_on_all_paths(self):
        for early in (False, True):
            for mutation in (
                lambda value: value["errors"][0].update(raw_returncode=-25.0),
                lambda value: value["errors"][0].update(raw_returncode=True),
                lambda value: value["errors"][0].update(signal=25.0),
                lambda value: value["errors"][0].update(signal=True),
                lambda value: value.update(ubt_exit=-25.0),
                lambda value: value.update(ubt_exit=True),
            ):
                with self.subTest(early=early, mutation=mutation):
                    options = {"result_mutation": lambda value, docker: mutation(value)}
                    result = self.run_inventory_exception(**options) if early \
                        else self.run_fixture(mode="signal", **options)
                    self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                    self.assertIn("UBT process", result["errors"][0]["error"])
                    self.assertTrue(result["cleaned"])
        for raw in (True, 1.0, -25.0):
            with self.subTest(helper_raw=raw), self.assertRaises(ValueError):
                task.process_errors(raw)
        for raw, field, invalid in (
            (42, "raw_returncode", 42.0),
            (1, "raw_returncode", True),
            (-1, "signal", True),
            (-1, "signal", 1.0),
        ):
            with self.subTest(raw=raw, field=field, invalid=invalid):
                def forge(value, docker):
                    value["ubt_exit"] = raw
                    value["errors"][0] = task.process_errors(raw)[0]
                    value["errors"][0][field] = invalid

                result = self.run_inventory_exception(result_mutation=forge)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("UBT process diagnostics", result["errors"][0]["error"])

    def test_none_and_zero_process_return_cannot_claim_signal_or_exit_failure(self):
        for raw in (None, 0):
            for process_record in (task.process_errors(-25)[0], task.process_errors(42)[0]):
                with self.subTest(raw=raw, record=process_record):
                    def forge(value, docker):
                        value["ubt_exit"] = raw
                        value["errors"][0] = process_record

                    result = self.run_inventory_exception(result_mutation=forge)
                    self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                    self.assertIn("UBT process diagnostics", result["errors"][0]["error"])
        zero = self.run_inventory_exception(mode="noop")
        self.assertEqual(zero["status"], "BUILD_TASK_FAILED", zero["errors"])
        self.assertEqual(zero["task_result"]["ubt_exit"], 0)
        self.assertEqual(len(zero["task_result"]["errors"]), 1)
        self.assertEqual(zero["task_result"]["errors"][0]["stage"], "inventory-after")

    def test_preflight_and_launch_exception_have_no_process_evidence(self):
        with mock.patch.object(task, "require_dependencies",
                               side_effect=ValueError("MISSING_DEPENDENCY: fixture")):
            missing = self.run_fixture()
        self.assertEqual(missing["status"], "MISSING_DEPENDENCY", missing["errors"])
        self.assertIsNone(missing["task_result"]["ubt_exit"])
        self.assertEqual(missing["task_result"]["errors"], [{
            "stage": "preflight", "error": "MISSING_DEPENDENCY: fixture",
        }])
        self.assertEqual(missing["source_to_binary"], "UNKNOWN")
        with mock.patch.object(self.fixture, "build", side_effect=OSError("fixture launch failure")):
            launch = self.run_fixture()
        self.assertEqual(launch["status"], "BUILD_TASK_FAILED", launch["errors"])
        self.assertIsNone(launch["task_result"]["ubt_exit"])
        self.assertEqual(launch["task_result"]["errors"], [{
            "stage": "ubt", "error": "fixture launch failure",
        }])
        self.assertEqual(launch["container_exit"], 1)
        self.assertFalse((Path(launch["attempt_dir"]) / "output/stage").exists())

    def test_early_failure_cannot_claim_partial_source_binding(self):
        result = self.run_inventory_exception(
            result_mutation=lambda value, docker: value.update(source_to_binary="PARTIAL"))
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertIn("failed task has no real failure/exit evidence", result["errors"][0]["error"])
        self.assertEqual(result["source_to_binary"], "UNKNOWN")

    def test_host_rejects_forged_or_missing_process_signal_diagnostics(self):
        mutations = (
            lambda value: value["errors"][0].update(raw_returncode=-24),
            lambda value: value["errors"][0].update(signal=24),
            lambda value: value["errors"][0].update(signal_name="SIGXCPU"),
            lambda value: value["errors"][0].update(code="PROCESS_EXIT"),
            lambda value: value["errors"][0].pop("signal_name"),
            lambda value: value.update(errors=[]),
            lambda value: value.pop("errors"),
        )
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                result = self.run_fixture(
                    mode="signal", result_mutation=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("UBT process diagnostics", result["errors"][0]["error"])
                self.assertTrue(result["cleaned"])

    def test_host_rejects_forged_or_missing_positive_process_exit_diagnostics(self):
        for mutation in (
            lambda value: value["errors"][0].update(raw_returncode=43),
            lambda value: value["errors"][0].pop("raw_returncode"),
            lambda value: value["errors"][0].update(signal=25),
            lambda value: value.update(errors=[]),
        ):
            with self.subTest(mutation=mutation):
                result = self.run_fixture(
                    mode="failure", result_mutation=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("UBT process diagnostics", result["errors"][0]["error"])
                self.assertTrue(result["cleaned"])

    def test_timeout_cleanup_and_preservation_check(self):
        result = self.run_fixture(timeout=True)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertTrue(result["cleaned"])
        self.assertTrue(result["original_sources_preserved"])
        self.assertIn("stop", self.docker.calls)
        self.fixture.prep.validate_original_sources.assert_called_once()

    def test_cleanup_failure_cannot_pass(self):
        result = self.run_fixture(cleanup_failure=True)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(result["cleaned"])
        self.assertTrue(any(error["stage"] == "cleanup" for error in result["errors"]))

    def test_cleanup_refuses_changed_owner_and_never_prunes(self):
        def mutate(value, docker):
            if docker.started:
                value["Config"]["Labels"][launcher.LABEL + ".owner"] = "other"
        result = self.run_fixture(mutate=mutate)
        self.assertFalse(result["cleaned"])
        self.assertNotIn("remove", self.docker.calls)
        self.assertNotIn("stop", self.docker.calls)

    def test_effective_isolation_mutations_prevent_start(self):
        mutations = (
            lambda value: value["HostConfig"].update(NetworkMode="host"),
            lambda value: value["HostConfig"].update(Runtime="nvidia"),
            lambda value: value["HostConfig"].update(Privileged=True),
            lambda value: value["HostConfig"].update(ReadonlyRootfs=False),
            lambda value: value["HostConfig"].update(Memory=64 * task.GIB),
            lambda value: value["HostConfig"].update(PidsLimit=1024),
            lambda value: value["HostConfig"].update(NanoCpus=3_000_000_000),
            lambda value: value["HostConfig"].update(LogConfig={"Type": "json-file"}),
            lambda value: value["HostConfig"].update(DeviceRequests=[{"Count": -1}]),
            lambda value: value["HostConfig"].update(CapAdd=["SYS_ADMIN"]),
            lambda value: value["HostConfig"].update(SecurityOpt=[]),
            lambda value: value["HostConfig"]["Ulimits"].append({"Name": "nproc", "Soft": 512, "Hard": 512}),
            lambda value: value["Mounts"][2].update(RW=True),
            lambda value: value["Mounts"][0].update(Source=str(launcher.SOURCE_ROOTS["carla"])),
            lambda value: value["Config"]["Cmd"].append("/bin/bash"),
            lambda value: value["Config"].update(User="0:0"),
            lambda value: value["Config"]["Env"].append("LD_PRELOAD=untrusted"),
        )
        for index, mutation in enumerate(mutations):
            with self.subTest(index=index):
                result = self.run_fixture(mutate=lambda value, docker: mutation(value))
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertNotIn("start", self.docker.calls)
                self.assertTrue(result["cleaned"])

    def test_postbuild_oom_restart_and_exit_mismatch_fail(self):
        for mutation in (
            lambda value: value["State"].update(OOMKilled=True),
            lambda value: value.update(RestartCount=1),
            lambda value: value["State"].update(ExitCode=97),
        ):
            with self.subTest(mutation=mutation):
                result = self.run_fixture(
                    mutate=lambda value, docker: mutation(value) if docker.started else None,
                    mode="noop",
                )
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertTrue(result["cleaned"])

    def test_output_drift_and_fabricated_full_binding_rejected(self):
        def drift(value, docker):
            put(docker.attempt / "output/stage/CarlaUnreal", elf(b"drift"))
        for mutate in (
            drift,
            lambda value, docker: value.update(source_to_binary="FULL", full_action_binding=True),
            lambda value, docker: value.update(command=["/bin/bash", "unreviewed.sh"]),
        ):
            # Each compilation must produce distinct bytes relative to its own preparation.
            put(self.fixture.roots["carla"] / task.BINARY, elf())
            put(self.fixture.roots["carla"] / task.RECEIPT, json.dumps(target_receipt()).encode())
            result = self.run_fixture(result_mutation=mutate)
            self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
            self.assertTrue(result["cleaned"])

    def test_original_drift_preserves_failure_report(self):
        result = self.run_fixture(original_drift=True)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(result["original_sources_preserved"])
        self.assertTrue(result["cleaned"])
        self.assertTrue((Path(result["attempt_dir"]) / "output/task-result.json").exists())

    def test_fixed_command_and_mounts(self):
        attempt = self.fixture.run / "output/fixed-attempt"
        args = launcher.create_arguments(self.fixture.run, attempt, "fixture")
        self.assertEqual(FIXED_COMMAND[0], "/usr/share/dotnet/dotnet")
        self.assertEqual(FIXED_COMMAND[2:5], ["CarlaUnreal", "LinuxArm64", "Development"])
        self.assertIn("-NoDumpSyms", FIXED_COMMAND)
        self.assertIn("-MaxParallelActions=2", FIXED_COMMAND)
        self.assertFalse(any("Build.sh" in arg or "buildscw" in arg.lower() for arg in FIXED_COMMAND))
        self.assertIn("--pull=never", args)
        self.assertNotIn("--gpus", args)
        self.assertFalse(any("nproc" in arg for arg in args))
        binds = launcher.mount_table(self.fixture.run, attempt)
        self.assertEqual(len(binds), 6)
        self.assertEqual(binds["/workspace/cmake-cache"], binds["/artifacts/carla/cmake-ue-arm64"])
        self.assertTrue(binds["/workspace/cmake-cache"][1])

    def test_missing_dependencies_fail_without_build_or_repair(self):
        (self.fixture.roots["cmake_cache"] / task.CACHE_LIBRARIES[0]).unlink()
        output = self.base / "task-output"
        output.mkdir()
        with mock.patch.object(task, "ROOTS", self.fixture.roots), \
                mock.patch.object(task.resource, "setrlimit"), \
                mock.patch.object(task.resource, "getrlimit", return_value=(task.MAX_FILE,) * 2), \
                mock.patch.object(task, "run_build") as build:
            result, code = task.execute_task(output)
        self.assertEqual(result["status"], "MISSING_DEPENDENCY")
        self.assertEqual(code, 1)
        self.assertEqual(result["failure_stage"], "preflight")
        build.assert_not_called()
        self.assertFalse((self.fixture.roots["cmake_cache"] / task.CACHE_LIBRARIES[0]).exists())

    def test_no_hash_change_even_with_link_log_is_not_new_output(self):
        before = {("carla", task.BINARY): {"bytes": 3, "sha256": "a" * 64}}
        value = task.classify(before, before.copy(), {"compile": 0, "link": 1, "other": 0}, 0)
        self.assertEqual(value["status"], "BUILD_NO_NEW_OUTPUT")
        self.assertFalse(value["new_binary"])

    def test_regular_reads_refuse_symlink_hardlink_and_ancestry_swap(self):
        source = self.base / "file"
        put(source)
        link = self.base / "link"
        link.symlink_to(source)
        with self.assertRaises(ValueError):
            task.file_identity(link)
        hard = self.base / "hard"
        hard.hardlink_to(source)
        with self.assertRaises(ValueError):
            task.file_identity(source)
        directory = self.base / "bind"
        directory.mkdir(mode=0o700)
        with launcher.BindPins([directory]) as pins:
            directory.rename(self.base / "old-bind")
            directory.mkdir(mode=0o700)
            with self.assertRaises(ValueError):
                pins.check()

    def test_pins_reject_replaced_ancestor_when_exact_leaf_inode_is_preserved(self):
        ancestor = self.base / "ancestor"
        leaf = ancestor / "leaf"
        leaf.mkdir(parents=True, mode=0o700)
        saved = leaf.stat().st_ino
        with launcher.BindPins([leaf]) as pins:
            ancestor.rename(self.base / "old-ancestor")
            ancestor.mkdir(mode=0o700)
            (self.base / "old-ancestor/leaf").rename(leaf)
            self.assertEqual(leaf.stat().st_ino, saved)
            with self.assertRaisesRegex(ValueError, "ancestor directory changed"):
                pins.check()

    def test_preserved_attempt_leaf_with_replaced_output_ancestor_prevents_start(self):
        changed = False
        def mutate(value, docker):
            nonlocal changed
            if changed:
                return
            changed = True
            parent = docker.attempt.parent
            old = parent.with_name("original-output")
            parent.rename(old)
            parent.mkdir(mode=0o700)
            saved = (old / docker.attempt.name).stat().st_ino
            (old / docker.attempt.name).rename(docker.attempt)
            self.assertEqual(docker.attempt.stat().st_ino, saved)
        result = self.run_fixture(mutate=mutate)
        self.assertNotIn("start", self.docker.calls)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(result["filesystem_ancestry_preserved"])
        self.assertTrue(result["report_persisted"])
        self.assertTrue(result["report_retained_via_fd"])
        self.assertFalse(result["original_sources_preserved"])

    def test_attempt_creation_race_uses_original_output_parent_fd(self):
        original_mkdir = os.mkdir
        replaced = False
        old = self.fixture.run / "original-output"
        def mkdir(path, *args, **kwargs):
            nonlocal replaced
            if not replaced and isinstance(path, str) and path.startswith("carla-isolated-") \
                    and kwargs.get("dir_fd") is not None:
                replaced = True
                output = self.fixture.run / "output"
                output.rename(old)
                output.mkdir(mode=0o700)
            return original_mkdir(path, *args, **kwargs)
        with mock.patch.object(launcher.os, "mkdir", side_effect=mkdir):
            result = self.run_fixture()
        self.assertTrue(replaced)
        self.assertIsNone(self.docker)
        self.assertEqual(list((self.fixture.run / "output").iterdir()), [])
        retained = old / Path(result["attempt_dir"]).name / "runner-result.json"
        self.assertTrue(retained.is_file())
        self.assertEqual(json.loads(retained.read_text())["status"], "ISOLATED_BUILD_FAILED")

    def test_attempt_write_race_does_not_redirect_to_replacement_directory(self):
        ancestor = self.base / "write-ancestor"
        attempt = ancestor / "attempt"
        attempt.mkdir(parents=True, mode=0o700)
        old = self.base / "original-write-ancestor"
        original_open = os.open
        replaced = False
        with launcher.BindPins([attempt]) as pins:
            artifacts = launcher.AttemptDirectory(attempt, pins)
            parent_fd = artifacts.directory_fd()
            def open_race(path, flags, *args, **kwargs):
                nonlocal replaced
                if not replaced and flags & os.O_CREAT and kwargs.get("dir_fd") == parent_fd:
                    replaced = True
                    ancestor.rename(old)
                    ancestor.mkdir(mode=0o700)
                    attempt.mkdir(mode=0o700)
                return original_open(path, flags, *args, **kwargs)
            with mock.patch.object(launcher.os, "open", side_effect=open_race), \
                    self.assertRaisesRegex(ValueError, "ancestor directory changed"):
                artifacts.write_json("inspect.json", {"status": "unverified"})
        self.assertEqual(list(attempt.iterdir()), [])
        self.assertTrue((old / "attempt/inspect.json").is_file())

    def test_finally_after_ancestor_drift_retains_failure_in_original_owned_attempt(self):
        self.fixture.prep.validate_prepared_snapshot.side_effect = ValueError("fixture preparation failure")
        original_replace = launcher.AttemptDirectory.replace_result
        old = self.fixture.run / "original-output"
        replaced = False
        replacement = None
        def replace(artifacts, value, detached=False):
            nonlocal replaced, replacement
            if not detached and not replaced:
                replaced = True
                output = self.fixture.run / "output"
                output.rename(old)
                output.mkdir(mode=0o700)
                replacement = output / artifacts.path.name
                replacement.mkdir(mode=0o700)
            return original_replace(artifacts, value, detached=detached)
        with mock.patch.object(launcher.AttemptDirectory, "replace_result", replace):
            result = self.run_fixture()
        self.assertEqual(list(replacement.iterdir()), [])
        retained = old / Path(result["attempt_dir"]).name / "runner-result.json"
        saved = json.loads(retained.read_text())
        self.assertEqual(saved["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(saved["container_started"])
        self.assertFalse(saved["cleaned"])
        self.assertFalse(saved["original_sources_preserved"])
        self.assertFalse(saved["filesystem_ancestry_preserved"])
        self.assertTrue(saved["report_persisted"])
        self.assertTrue(saved["report_retained_via_fd"])
        self.assertEqual(saved["retained_attempt_path"], str(retained.parent))

    def test_unpersistable_final_report_cannot_claim_success(self):
        with mock.patch.object(launcher.AttemptDirectory, "replace_result",
                               side_effect=OSError("fixture persistence failure")):
            result = self.run_fixture()
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(result["report_persisted"])
        self.assertFalse(result["original_sources_preserved"])
        self.assertFalse(result["report_retained_via_fd"])
        self.assertTrue(any(error["stage"] == "output-persistence" for error in result["errors"]))

    def test_docker_client_config_fd_survives_ancestor_replacement(self):
        ancestor = self.base / "client-ancestor"
        attempt = ancestor / "attempt"
        attempt.mkdir(parents=True, mode=0o700)
        old = self.base / "original-client-ancestor"
        with launcher.BindPins([attempt]) as pins:
            artifacts = launcher.AttemptDirectory(attempt, pins)
            with mock.patch.object(launcher.shutil, "which", return_value=sys.executable):
                docker = launcher.DockerCLI(attempt, artifacts)
            config = docker.prefix[-1]
            self.assertEqual(config, f"/proc/self/fd/{docker.client_fds[0]}")
            ancestor.rename(old)
            ancestor.mkdir(mode=0o700)
            attempt.mkdir(mode=0o700)
            (attempt / "docker-config").mkdir(mode=0o700)
            docker.prefix = [
                sys.executable, "-c",
                "import pathlib,sys; (pathlib.Path(sys.argv[1])/'marker').write_text('owned')",
                config,
            ]
            docker.call(["image", "inspect"])
        self.assertFalse((attempt / "docker-config/marker").exists())
        self.assertEqual((old / "attempt/docker-config/marker").read_text(), "owned")

    def test_duplicate_json_and_inventory_traversal_rejected(self):
        with self.assertRaises(ValueError):
            launcher.json_inspect(b'[{"Id":"a","Id":"b"}]')
        path = self.base / "inventory"
        put(path, json.dumps({"root": "carla", "path": "../escape",
                              "bytes": 0, "sha256": "a" * 64}).encode())
        with self.assertRaises(ValueError):
            launcher.read_inventory(path)

    def test_transport_stream_bound_without_docker(self):
        docker = launcher.DockerCLI.__new__(launcher.DockerCLI)
        docker.prefix = [sys.executable, "-c", "import sys; sys.stdout.write('x'*1000)"]
        with mock.patch.object(task, "MAX_LOG", 32), self.assertRaises(ValueError):
            docker.call(["container", "start"], sinks=(io.BytesIO(), io.BytesIO()))

    def test_reserve_failure_prevents_container_creation(self):
        with mock.patch.object(launcher.shutil, "disk_usage",
                               return_value=SimpleNamespace(free=319 * task.GIB)):
            result = self.run_fixture()
        self.assertEqual(result["failure_stage"], "build-reserve")
        self.assertIsNone(self.docker)

    def test_preparation_revalidation_and_final_inspect_prevent_start(self):
        count = 0
        def changed(path):
            nonlocal count
            count += 1
            if count == 2:
                raise ValueError("snapshot changed before start")
            return self.fixture.receipt
        self.fixture.prep.validate_prepared_snapshot.side_effect = changed
        result = self.run_fixture()
        self.assertNotIn("start", self.docker.calls)
        self.assertTrue(result["cleaned"])
        self.fixture.prep.validate_prepared_snapshot.side_effect = lambda path: self.fixture.receipt
        inspections = 0
        def mutate(value, docker):
            nonlocal inspections
            inspections += 1
            if inspections == 2:
                value["HostConfig"]["NetworkMode"] = "host"
        result = self.run_fixture(mutate=mutate)
        self.assertNotIn("start", self.docker.calls)
        self.assertTrue(result["cleaned"])

    def test_before_inventory_is_bound_to_preparation_not_task_claim(self):
        def forged(value, docker):
            path = docker.attempt / "output/artifacts-before.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            rows[0]["sha256"] = "f" * 64
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            value["inventory"]["artifacts-before.jsonl"] = task.file_identity(path)
        result = self.run_fixture(result_mutation=forged)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertIn("sealed preparation", result["errors"][0]["error"])

    def test_sdk_tools_are_exactly_preflighted_in_container_only(self):
        roots = self.fixture.roots
        sdk = roots["ue"] / task.SDK_BIN
        sdk.mkdir(parents=True, exist_ok=True)
        put(sdk / "clang")
        put(sdk / "clang++")
        def resolve(path, strict=True):
            return Path(os.readlink(path)) \
                if path.is_relative_to(roots["ue"]) and path.is_symlink() else path
        with mock.patch.object(Path, "exists", return_value=True), \
                mock.patch.object(Path, "resolve", resolve), \
                mock.patch.object(task, "file_identity", return_value={
                    "bytes": 7, "sha256": "a" * 64,
                }), mock.patch.object(task.os, "access", return_value=True):
            tools = task.tool_identities(roots)
            for name in task.IMAGE_SDK_TOOLS:
                self.assertEqual(tools[f"sdk_{name}"]["resolved_path"],
                                 f"/usr/lib/llvm-18/bin/{name}")
            (sdk / "llvm-ar").unlink()
            (sdk / "llvm-ar").symlink_to("/usr/bin/llvm-ar")
            with self.assertRaisesRegex(ValueError, "exact allowlist"):
                task.tool_identities(roots)

    def test_both_ubt_image_aliases_are_resolved_hashed_and_recorded(self):
        resolved = {
            relative: f"/usr/lib/llvm-18/bin/{Path(relative).name}"
            for relative in task.UBT_IMAGE_ALIASES
        }
        with simulated_image_tools(self.fixture.roots, resolved) as (hashed, executable):
            tools = task.tool_identities(self.fixture.roots)
        self.assertEqual(len(task.IMAGE_TOOL_LINKS), 11)
        for relative, target in task.UBT_IMAGE_ALIASES.items():
            identity = tools[f"ubt_{Path(relative).name}"]
            self.assertEqual(identity["path"], str(self.fixture.roots["ue"] / relative))
            self.assertEqual(identity["link_target"], target)
            self.assertEqual(identity["resolved_path"], resolved[relative])
            self.assertEqual(identity["sha256"], "a" * 64)
            hashed.assert_any_call(Path(resolved[relative]), owned=False)
            executable.assert_any_call(Path(resolved[relative]), os.X_OK)

    def test_ubt_alias_wrong_target_basename_and_directory_are_rejected(self):
        for relative, expected in task.UBT_IMAGE_ALIASES.items():
            link = self.fixture.roots["ue"] / relative
            for target in (expected.replace("-18", "-17"),
                           f"/usr/lib/llvm-18/bin/{link.name}"):
                with self.subTest(relative=relative, target=target):
                    link.unlink()
                    link.symlink_to(target)
                    with simulated_image_tools(self.fixture.roots), \
                            self.assertRaisesRegex(ValueError, "exact allowlist"):
                        task.tool_identities(self.fixture.roots)
                    link.unlink()
                    link.symlink_to(expected)
            for candidate in (link.with_name(link.name + "-other"),
                              link.parent.with_name("other-llvm") / link.name):
                with self.subTest(candidate=candidate):
                    candidate.parent.mkdir(parents=True, exist_ok=True)
                    candidate.symlink_to(expected)
                    with simulated_image_tools(self.fixture.roots), \
                            mock.patch.object(task, "tool_paths", return_value={"alias": candidate}), \
                            self.assertRaisesRegex(ValueError, "exact image or snapshot root"):
                        task.tool_identities(self.fixture.roots)

    def test_ubt_alias_requires_executable_immutable_usr_target(self):
        for relative in task.UBT_IMAGE_ALIASES:
            with self.subTest(relative=relative):
                with simulated_image_tools(self.fixture.roots, {
                    relative: str(self.fixture.roots["ue"] / "writable-tool"),
                }), self.assertRaisesRegex(ValueError, "exact image or snapshot root"):
                    task.tool_identities(self.fixture.roots)
                with simulated_image_tools(self.fixture.roots) as (_, executable):
                    executable.side_effect = lambda path, mode: \
                        str(path) != task.UBT_IMAGE_ALIASES[relative]
                    with self.assertRaisesRegex(ValueError, "non-executable"):
                        task.tool_identities(self.fixture.roots)

    def test_host_never_follows_or_regular_hashes_image_aliases(self):
        aliases = {self.fixture.roots["ue"] / relative for relative in task.IMAGE_TOOL_LINKS}
        original_resolve, original_hash = Path.resolve, task.file_identity
        def resolve(path, *args, **kwargs):
            self.assertNotIn(path, aliases)
            self.assertFalse(path.is_relative_to("/usr"))
            return original_resolve(path, *args, **kwargs)
        def file_hash(path, *args, **kwargs):
            self.assertNotIn(path, aliases)
            self.assertFalse(path.is_relative_to("/usr"))
            return original_hash(path, *args, **kwargs)
        with mock.patch.object(Path, "resolve", resolve), \
                mock.patch.object(task, "file_identity", side_effect=file_hash):
            result = self.run_fixture()
        self.assertEqual(result["status"], "BUILD_OUTPUT_PARTIAL", result.get("errors"))
        selected = launcher.prepared_inventory(self.fixture.run)
        retained = launcher.read_inventory(Path(result["attempt_dir"]) / "output/artifacts-after.jsonl")
        for relative in task.IMAGE_TOOL_LINKS:
            self.assertNotIn(("ue", relative), selected)
            self.assertNotIn(("ue", relative), retained)

    def test_evidence_scan_direntries_never_follow_image_targets(self):
        aliases = {self.fixture.roots["ue"] / relative for relative in task.IMAGE_TOOL_LINKS}
        original_scandir = os.scandir
        checked = set()
        testcase = self
        class Entry:
            def __init__(self, entry, directory):
                self.entry, self.full = entry, directory / entry.name
            def __getattr__(self, name):
                return getattr(self.entry, name)
            def check(self, follow_symlinks):
                if self.full in aliases:
                    testcase.assertFalse(follow_symlinks, "image alias target classification attempted")
                    checked.add(self.full)
            def is_dir(self, *, follow_symlinks=True):
                self.check(follow_symlinks)
                return self.entry.is_dir(follow_symlinks=follow_symlinks)
            def is_file(self, *, follow_symlinks=True):
                self.check(follow_symlinks)
                return self.entry.is_file(follow_symlinks=follow_symlinks)
            def stat(self, *, follow_symlinks=True):
                self.check(follow_symlinks)
                return self.entry.stat(follow_symlinks=follow_symlinks)
        class Scan:
            def __init__(self, path="."):
                self.directory = Path(os.readlink(f"/proc/self/fd/{path}")) \
                    if isinstance(path, int) else Path(path)
                self.iterator = original_scandir(path)
            def __enter__(self):
                self.iterator.__enter__()
                return self
            def __exit__(self, *args):
                return self.iterator.__exit__(*args)
            def __iter__(self):
                return self
            def __next__(self):
                return Entry(next(self.iterator), self.directory)
        with mock.patch.object(task.os, "scandir", Scan):
            result = self.run_fixture()
        self.assertEqual(checked, aliases)
        self.assertEqual(result["status"], "BUILD_OUTPUT_PARTIAL", result.get("errors"))
        output = Path(result["attempt_dir"]) / "output"
        before = launcher.read_inventory(output / "artifacts-before.jsonl")
        after = launcher.read_inventory(output / "artifacts-after.jsonl")
        old_object = f"{task.TARGET_INTERMEDIATE}/arm64/CarlaUnreal/Development/Old.o"
        self.assertIn(("carla", old_object), before)
        self.assertIn(("ue", f"{task.SDK_BIN}/clang++"), after)
        self.assertIn(("cmake_cache", "Unreal/Includes.def"), after)
        self.assertNotIn(("carla", f"{task.PROJECT}/Plugins/Carla/Includes.def"), after)
        self.assertNotEqual(before[("carla", task.BINARY)], after[("carla", task.BINARY)])
        self.assertIn(("carla", f"{task.TARGET_INTERMEDIATE}/new.o"), after)

    def test_evidence_scan_rejects_unknown_symlinks_and_special_files(self):
        unknown = self.fixture.roots["ue"] / task.UBT
        unknown = unknown.parent / "unapproved"
        for target in (self.fixture.roots["cmake_cache"] / "Unreal",
                       Path("/usr/bin/llvm-ar-18")):
            with self.subTest(target=target):
                unknown.symlink_to(target)
                with self.assertRaisesRegex(ValueError, "unexpected symlink"):
                    list(task.evidence_paths(self.fixture.roots))
                unknown.unlink()
        os.mkfifo(unknown)
        with self.assertRaisesRegex(ValueError, "special file"):
            list(task.evidence_paths(self.fixture.roots))

    def test_evidence_scan_rejects_malformed_exact_image_aliases(self):
        relatives = [f"{task.SDK_BIN}/llvm-ar", *task.UBT_IMAGE_ALIASES]
        for relative in relatives:
            link = self.fixture.roots["ue"] / relative
            target = task.IMAGE_TOOL_LINKS[relative]
            with self.subTest(relative=relative):
                link.unlink()
                put(link, b"not a symlink")
                with self.assertRaisesRegex(ValueError, "image tool evidence link"):
                    list(task.evidence_paths(self.fixture.roots))
                link.unlink()
                link.symlink_to(target + "-wrong")
                with self.assertRaisesRegex(ValueError, "image tool evidence link"):
                    list(task.evidence_paths(self.fixture.roots))
                link.unlink()
                link.symlink_to(target)

    def test_missing_ordinary_evidence_still_fails_sealed_manifest_check(self):
        path = self.fixture.roots["carla"] / task.TARGET_INTERMEDIATE \
            / "arm64/CarlaUnreal/Development/Old.o"
        path.unlink()
        result = self.run_fixture(mode="noop")
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertIn("pre-build inventory differs", result["errors"][0]["error"])
        self.assertTrue(result["cleaned"])

    def test_evidence_scan_retains_count_and_time_bounds(self):
        with mock.patch.object(task, "MAX_ENTRIES", 1), \
                self.assertRaisesRegex(ValueError, "enumeration bound exceeded"):
            list(task.evidence_paths(self.fixture.roots))
        with mock.patch.object(task, "SCAN_SECONDS", 0), \
                self.assertRaisesRegex(ValueError, "enumeration time bound exceeded"):
            list(task.evidence_paths(self.fixture.roots))

    def test_host_rejects_forged_ubt_alias_target_and_writable_resolution(self):
        alias = "ubt_llvm-ar"
        for mutation in (
            lambda value: value["tools"][alias].update(link_target="/usr/bin/llvm-ar-17"),
            lambda value: value["tools"][alias].update(resolved_path="/workspace/unreal-engine/fake"),
        ):
            with self.subTest(mutation=mutation):
                result = self.run_fixture(
                    mode="noop", result_mutation=lambda value, docker: mutation(value),
                )
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertIn("build tool executable identity", result["errors"][0]["error"])
                self.assertTrue(result["cleaned"])

    def test_missing_or_nonexecutable_image_tool_fails_without_running_it(self):
        with mock.patch.object(Path, "exists", return_value=False), \
                mock.patch.object(task.subprocess, "Popen", side_effect=AssertionError(
                    "missing tool must not start a process")) as process:
            with self.assertRaisesRegex(ValueError, "MISSING_DEPENDENCY"):
                task.tool_identities(self.fixture.roots)
            process.assert_not_called()
        with mock.patch.object(Path, "exists", return_value=True), \
                mock.patch.object(Path, "resolve", return_value=Path("/usr/share/dotnet/dotnet")), \
                mock.patch.object(task.os, "access", return_value=False), \
                mock.patch.object(task.subprocess, "Popen", side_effect=AssertionError(
                    "non-executable tool must not start a process")) as process:
            with self.assertRaisesRegex(ValueError, "non-executable"):
                task.tool_identities(self.fixture.roots)
            process.assert_not_called()

    def test_task_uses_build_limits_without_address_space_or_uid_nproc_limit(self):
        output = self.base / "limit-output"
        output.mkdir()
        with mock.patch.object(task, "ROOTS", self.fixture.roots), \
                mock.patch.object(task.resource, "setrlimit") as limits, \
                mock.patch.object(task.resource, "getrlimit", return_value=(task.MAX_FILE,) * 2), \
                mock.patch.object(task, "require_dependencies", side_effect=ValueError("stop fixture")):
            task.execute_task(output)
        self.assertEqual(limits.call_args_list, [
            mock.call(task.resource.RLIMIT_CORE, (0, 0)),
            mock.call(task.resource.RLIMIT_FSIZE, (8 * task.GIB, 8 * task.GIB)),
        ])

    def test_helper_without_postbuild_validator_fails_closed(self):
        put(self.base / "prepare_isolated_baseline.py",
            b"def validate_prepared_snapshot(path):\n    return {}\n")
        with mock.patch.object(launcher, "HERE", self.base), \
                self.assertRaisesRegex(ValueError, "validate_original_sources"):
            REAL_PREPARATION_MODULE()

    def test_build_capture_bound_and_timeout_use_only_python_fixture(self):
        (self.fixture.roots["ue"] / "Engine/Source").mkdir()
        for name, command, patcher, expected in (
            ("overflow", "import sys; sys.stdout.write('x'*1000)",
             mock.patch.object(task, "MAX_LOG", 32), "BUILD_LOG_LIMIT"),
            ("timeout", "import time; time.sleep(2)",
             mock.patch.object(task, "MAX_SECONDS", 0.03), "BUILD_TIMEOUT"),
        ):
            output = self.base / name
            output.mkdir()
            with mock.patch.object(task, "ROOTS", self.fixture.roots), \
                    mock.patch.object(task, "fixed_command", return_value=[sys.executable, "-c", command]), \
                    patcher, self.assertRaisesRegex(ValueError, expected):
                task.run_build(output)
            self.assertLessEqual((output / "ubt.stdout").stat().st_size, task.MAX_LOG)

    def test_reserve_and_growth_are_checked_before_stage_copy(self):
        with mock.patch.object(task.shutil, "disk_usage",
                               return_value=SimpleNamespace(free=255 * task.GIB)):
            with self.assertRaisesRegex(ValueError, "BUILD_RESERVE"):
                task.check_disk_budget(self.base, 320 * task.GIB)
        with self.assertRaisesRegex(ValueError, "BUILD_RESERVE"):
            task.check_disk_budget(self.base, FREE_SPACE.free + 65 * task.GIB)

    def test_omitted_new_artifact_rejected_by_host_selection(self):
        def omit(value, docker):
            path = docker.attempt / "output/artifacts-after.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            rows = [row for row in rows if not row["path"].endswith("/new.o")]
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            value["inventory"]["artifacts-after.jsonl"] = task.file_identity(path)
        result = self.run_fixture(result_mutation=omit)
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertIn("omits or adds", result["errors"][0]["error"])


class CompileOnlyRunnerTests(unittest.TestCase):
    setUp = IsolatedBuildTests.setUp
    run_fixture = IsolatedBuildTests.run_fixture

    @contextmanager
    def compile_case(self, **kwargs):
        previous = self.fixture
        self.scenario = getattr(self, "scenario", 0) + 1
        base = self.base / ("compile-case-" + str(self.scenario))
        base.mkdir(mode=0o700)
        self.fixture = CompileFixture(base, **kwargs)
        try:
            with mock.patch.object(launcher, "OUTPUT_ROOT", base), \
                    mock.patch.object(launcher, "HERE", self.fixture.support), \
                    mock.patch.object(launcher, "preparation_module", return_value=self.fixture.prep), \
                    mock.patch.object(task, "_compile_profile", None):
                yield self.fixture
        finally:
            self.fixture = previous

    def run_compile(self, **kwargs):
        return self.run_fixture(profile=task.COMPILE_ONLY_PROFILE, **kwargs)

    def test_fixed_compile_profile_plan_and_no_argument_compatibility(self):
        missing = self.base / "baseline-plan-only"
        self.assertEqual(task.fixed_command(), FIXED_COMMAND)
        self.assertEqual(task.fixed_command(task.DOTNET_FSIZE_PROFILE), FIXED_COMMAND)
        self.assertEqual(task.fixed_command(task.COMPILE_ONLY_PROFILE), FIXED_COMMAND + ["-NoLink"])
        with mock.patch("sys.stdout", new=io.StringIO()) as stream:
            self.assertEqual(launcher.main([
                "--preparation-dir", str(missing), "--profile", task.COMPILE_ONLY_PROFILE,
            ]), 0)
        value = json.loads(stream.getvalue())
        self.assertEqual(value["command"], FIXED_COMMAND + ["-NoLink"])
        self.assertEqual(value["expected_fsize_bytes"], 2199023255552)
        self.assertEqual(value["host_disk_monitor_policy"], launcher.disk_monitor_policy())
        self.assertEqual(value["limits"]["memory"], 32 * task.GIB)
        self.assertEqual(value["limits"]["memory_swap"], 32 * task.GIB)
        self.assertEqual(value["limits"]["wall_seconds"], 4 * 60 * 60)
        self.assertEqual(value["image_builtin_policy"], launcher.builtin_policy())
        self.assertEqual(value["image_builtin_policy"]["stream_bytes"], 160 * 1024**2)
        self.assertEqual(value["image_builtin_policy"]["metadata_bytes"], 16 * 1024**2)
        self.assertEqual(value["image_builtin_policy"]["pax_bytes_each"], 64 * 1024)
        self.assertNotIn("image_builtin_policy", launcher.plan(missing))
        self.assertFalse(missing.exists())

    def test_profile_preparation_pairing_never_infers_or_downgrades(self):
        result = self.run_compile(mode="noop")
        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
        self.assertFalse(result["container_started"])
        self.assertIsNone(self.docker)
        with self.compile_case() as fixture:
            for profile in (task.CONTROL, task.DOTNET_FSIZE_PROFILE):
                with self.subTest(profile=profile), self.assertRaises(ValueError):
                    launcher.validate_receipt(fixture.run, fixture.receipt, profile)
            launcher.validate_receipt(fixture.run, fixture.receipt, task.COMPILE_ONLY_PROFILE)
            for change in (
                {"profile": task.CONTROL}, {"schema_version": 1}, {"extra": "unreviewed"},
                {"compile_input_manifest": dict(fixture.receipt["compile_input_manifest"], path="other.jsonl")},
                {"compile_overlay": dict(fixture.receipt["compile_overlay"], bytes=True)},
            ):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    launcher.validate_receipt(fixture.run, dict(fixture.receipt, **change),
                                              task.COMPILE_ONLY_PROFILE)

    def test_success_requires_proof_but_needs_no_binary_or_stage(self):
        with self.compile_case() as fixture, \
                mock.patch.object(task, "copy_stage", side_effect=AssertionError("NoLink stage copy")):
            original_base = (fixture.run / "snapshot-manifest.jsonl").read_bytes()
            original_source_identity = copy.deepcopy(fixture.receipt["source_identity"])
            result = self.run_compile(mode="noop")
            self.assertEqual(result["status"], "COMPILE_ONLY_PASS_PARTIAL", result["errors"])
            self.assertEqual(result["container_exit"], 0)
            built = result["task_result"]
            self.assertEqual(built["task_exit"], 0)
            self.assertEqual(built["ubt_exit"], 0)
            self.assertEqual(built["source_to_binary"], "UNKNOWN")
            self.assertFalse(built["full_action_binding"])
            self.assertEqual(built["thread_start_linkage"], "UNPROVEN")
            self.assertEqual(built["scope"], task.SCOPE)
            self.assertEqual(built["bridge"], "NOT_IMPLEMENTED")
            self.assertEqual(built["command"], FIXED_COMMAND + ["-NoLink"])
            self.assertEqual(built["observed_actions"]["compile"], 0)
            self.assertNotIn("stage", built)
            self.assertFalse((fixture.roots["carla"] / task.BINARY).exists())
            self.assertFalse((Path(result["attempt_dir"]) / "output/stage").exists())
            self.assertTrue(result["original_sources_preserved"])
            self.assertEqual(fixture.prep.validate_prepared_snapshot.call_count, 2)
            fixture.prep.validate_original_sources.assert_called_once_with(fixture.run)
            self.assertEqual((fixture.run / "snapshot-manifest.jsonl").read_bytes(), original_base)
            self.assertEqual(result["source_identity"], original_source_identity)
            self.assertTrue(result["cleaned"])
            self.assertEqual(built["effective_fsize"], [2199023255552] * 2)
            launcher.validate_disk_monitor(result["host_disk_monitor"], fixture.run,
                                           launcher.BindPins.identity(fixture.run.stat()))
            self.assertIn("fsize=2199023255552:2199023255552", self.docker.arguments)
            self.assertEqual(self.docker.arguments[-2:], ["--profile", task.COMPILE_ONLY_PROFILE])

    def test_fixed_inputs_are_bound_to_effective_manifest_and_host_hashes(self):
        with self.compile_case() as fixture:
            result = self.run_compile(mode="noop")
            self.assertEqual(result["status"], "COMPILE_ONLY_PASS_PARTIAL", result["errors"])
            output = Path(result["attempt_dir"]) / "output"
            before = launcher.read_inventory(output / "artifacts-before.jsonl")
            after = launcher.read_inventory(output / "artifacts-after.jsonl", fixture.roots)
            self.assertEqual(before, launcher.prepared_inventory(fixture.run, task.COMPILE_ONLY_PROFILE))
            self.assertNotEqual(before, launcher.prepared_inventory(fixture.run))
            self.assertEqual(len(COMPILE_OVERLAY), 17)
            self.assertEqual(len(COMPILE_VULKAN), 11)
            for key in (*COMPILE_OVERLAY, *COMPILE_VULKAN):
                self.assertEqual(before[key], after[key])
                self.assertTrue(task.selected_evidence(*key, task.COMPILE_ONLY_PROFILE))
                self.assertFalse(task.selected_evidence(*key))

    def test_fixed_task_package_records_source_and_copied_identities(self):
        with self.compile_case():
            result = self.run_compile(mode="noop")
            self.assertEqual(result["status"], "COMPILE_ONLY_PASS_PARTIAL", result["errors"])
            input_dir = Path(result["attempt_dir"]) / "input"
            expected_names = {*task.COMPILE_HELPERS, task.COMPILE_CATALOG}
            seals = result["compile_support_seals"]
            self.assertEqual(set(seals["sources"]), expected_names)
            self.assertEqual(seals["sources"], seals["copies"])
            self.assertEqual(seals["copies"], result["task_result"]["compile_support"])
            self.assertEqual({path.name for path in input_dir.iterdir()},
                             expected_names | {"isolated_build_task.py", task.IMAGE_BUILTIN_COPY,
                                               task.IMAGE_BUILTIN_MANIFEST})
            for name in expected_names:
                self.assertEqual(task.file_identity(input_dir / name), seals["copies"][name])
            mounts = launcher.mount_table(self.fixture.run, Path(result["attempt_dir"]))
            self.assertEqual(mounts["/task"], (input_dir, True))

    def test_explicit_adjacent_imports_work_with_isolated_python_and_poisoned_pythonpath(self):
        with self.compile_case() as fixture:
            result = self.run_compile(mode="noop")
            input_dir = Path(result["attempt_dir"]) / "input"
            program = (
                "import importlib.util,json,sys; "
                "s=importlib.util.spec_from_file_location('task_fixture',sys.argv[1]); "
                "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); "
                "h,e,c,ids=m.compile_support(); "
                "print(json.dumps({'profile':h.PROFILE,'files':sorted(ids)}))"
            )
            with mock.patch.dict(os.environ, {"PYTHONPATH": "/untrusted/site"}):
                process = subprocess.run(
                    [sys.executable, "-I", "-B", "-S", "-c", program,
                     str(input_dir / "isolated_build_task.py")],
                    check=True, capture_output=True, timeout=5,
                )
            self.assertEqual(json.loads(process.stdout)["profile"], task.COMPILE_ONLY_PROFILE)
            self.assertEqual(json.loads(process.stdout)["files"],
                             sorted((*task.COMPILE_HELPERS, task.COMPILE_CATALOG)))
            self.assertFalse(list(input_dir.glob("__pycache__")))

    def test_missing_helper_or_catalog_fails_before_container_creation(self):
        for filename in (*task.COMPILE_HELPERS, task.COMPILE_CATALOG):
            with self.subTest(filename=filename), self.compile_case() as fixture:
                source = fixture.catalog_path if filename == task.COMPILE_CATALOG else fixture.support / filename
                source.unlink()
                result = self.run_compile(mode="noop")
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertEqual(result["failure_stage"], "compile-support")
                self.assertFalse(result["container_started"])
                self.assertIsNone(self.docker)

    def test_changed_or_symlink_catalog_fails_before_container_creation(self):
        for mode in ("changed", "symlink"):
            with self.subTest(mode=mode), self.compile_case() as fixture:
                if mode == "changed":
                    put(fixture.catalog_path, b"{}")
                else:
                    other = fixture.catalog_path.with_name("other.json")
                    fixture.catalog_path.rename(other)
                    fixture.catalog_path.symlink_to(other)
                result = self.run_compile(mode="noop")
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertFalse(result["container_started"])

    def test_malformed_helper_or_missing_api_has_structured_failure(self):
        for source in (b"syntax error :\n", b"PROFILE = 'unreviewed'\n"):
            with self.subTest(source=source), self.compile_case() as fixture:
                put(fixture.support / task.COMPILE_HELPERS[0], source)
                result = self.run_compile(mode="noop")
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertEqual(result["failure_stage"], "compile-support")
                self.assertFalse(result["container_started"])
                self.assertTrue(result["report_persisted"])

    def test_effective_metadata_is_sealed_before_any_container_creation(self):
        for filename in ("compile-input-manifest.jsonl", "compile-overlay.json"):
            for mode in ("missing", "changed"):
                with self.subTest(filename=filename, mode=mode), self.compile_case() as fixture:
                    path = fixture.run / filename
                    if mode == "missing":
                        path.unlink()
                    else:
                        put(path, path.read_bytes() + b"\n")
                    result = self.run_compile(mode="noop")
                    self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                    self.assertFalse(result["container_started"])
                    self.assertIsNone(self.docker)

    def test_host_and_copied_helper_drift_at_start_are_rejected(self):
        for filename in (*task.COMPILE_HELPERS, task.COMPILE_CATALOG):
            for which in ("source", "copy"):
                for phase in (1, 2):
                    with self.subTest(filename=filename, which=which, phase=phase), self.compile_case():
                        def mutate(value, docker):
                            if docker.calls.count("inspect") == phase:
                                source = launcher.compile_support_paths()[filename] if which == "source" \
                                    else docker.attempt / "input" / filename
                                put(source, source.read_bytes() + b"\n")
                        result = self.run_compile(mode="noop", mutate=mutate)
                        self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                        self.assertFalse(result["container_started"])
                        self.assertNotIn("start", self.docker.calls)
                        self.assertTrue(result["cleaned"])

    def test_host_rechecks_helper_seals_after_container_completion(self):
        with self.compile_case():
            def mutate(value, docker):
                source = docker.attempt / "input" / task.COMPILE_HELPERS[1]
                put(source, source.read_bytes() + b"\n")
            result = self.run_compile(mode="noop", result_mutation=mutate)
            self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
            self.assertEqual(result["failure_stage"], "compile-support")
            self.assertTrue(result["cleaned"])
            self.assertTrue(result["original_sources_preserved"])

    def test_effective_manifest_missing_changed_or_resealed_after_start_cannot_pass(self):
        for mode in ("missing", "changed", "resealed"):
            with self.subTest(mode=mode), self.compile_case() as fixture:
                def mutate(value, docker):
                    path = fixture.run / "compile-input-manifest.jsonl"
                    if mode == "missing":
                        path.unlink()
                    else:
                        put(path, path.read_bytes() + b"\n")
                        if mode == "resealed":
                            fixture.receipt["compile_input_manifest"].update(task.file_identity(path))
                            put(fixture.run / "preparation.json", json.dumps(fixture.receipt).encode())
                result = self.run_compile(mode="noop", result_mutation=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertFalse(result["original_sources_preserved"])
                self.assertTrue(result["cleaned"])

    def test_fixed_input_drift_and_omitted_before_records_are_rejected(self):
        for mode in ("changed-input", "omitted-before"):
            with self.subTest(mode=mode), self.compile_case() as fixture:
                def mutate(value, docker):
                    root, relative = COMPILE_VULKAN[0]
                    if mode == "changed-input":
                        put(fixture.roots[root] / relative, b"changed Vulkan input")
                    else:
                        path = docker.attempt / "output/artifacts-before.jsonl"
                        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
                        rows = [row for row in rows if (row["root"], row["path"]) != (root, relative)]
                        put(path, b"".join((json.dumps(row) + "\n").encode() for row in rows))
                        value["inventory"]["artifacts-before.jsonl"] = task.file_identity(path)
                result = self.run_compile(mode="noop", result_mutation=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertEqual(result["failure_stage"], "output-validation")
                self.assertTrue(result["cleaned"])

    def test_forged_selected_proof_or_changed_replay_output_is_rejected_by_host(self):
        for mode in ("missing", "macro0", "output", "descriptor"):
            with self.subTest(mode=mode), self.compile_case():
                def mutate(value, docker):
                    output = docker.attempt / "output"
                    path = output / "selected/compile-evidence.json"
                    if mode == "missing":
                        path.unlink()
                    elif mode == "output":
                        put(output / "selected/replay.o", b"tampered replay")
                    elif mode == "descriptor":
                        value["compile_evidence"]["path"] = "../proof.json"
                    else:
                        proof = json.loads(path.read_bytes())
                        proof["macro_scan"]["CARLA_UE_COMPILE_ONLY_20261205"] = "0"
                        put(path, json.dumps(proof).encode())
                        value["compile_evidence"].update(task.file_identity(path))
                result = self.run_compile(mode="noop", result_mutation=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertEqual(result["failure_stage"], "output-validation")
                self.assertTrue(result["original_sources_preserved"])
                self.assertTrue(result["cleaned"])

    def test_cached_binary_compile_labels_and_macro_zero_cannot_replace_proof(self):
        for proof_mode in ("no-action", "macro0"):
            with self.subTest(proof_mode=proof_mode), \
                    self.compile_case(proof_mode=proof_mode, cached_binary=True):
                result = self.run_compile(mode="compile")
                self.assertEqual(result["status"], "BUILD_TASK_FAILED", result["errors"])
                built = result["task_result"]
                self.assertEqual(built["ubt_exit"], 0)
                self.assertEqual(built["task_exit"], 1)
                self.assertEqual(built["failure_stage"], "selected-compile-evidence")
                self.assertEqual(built["source_to_binary"], "UNKNOWN")
                output = Path(result["attempt_dir"]) / "output"
                self.assertTrue((output / "selected/replay.log").exists())
                self.assertTrue((output / "ubt.stdout").exists())
                self.assertFalse((output / "stage").exists())
                self.assertTrue(result["cleaned"])

    def test_classification_never_promotes_binary_or_log_observations_without_proof(self):
        before = {("carla", task.BINARY): {"bytes": 1, "sha256": "a" * 64}}
        after = {("carla", task.BINARY): {"bytes": 2, "sha256": "b" * 64}}
        for proof in (None, {}, {"status": "SELECTED_COMPILE_PASS_PARTIAL"}):
            value = task.classify(before, after, {"compile": 6, "link": 1, "other": 0}, 0,
                                  profile=task.COMPILE_ONLY_PROFILE, compile_evidence=proof)
            self.assertEqual(value["status"], "BUILD_NO_NEW_OUTPUT")
            self.assertEqual(value["source_to_binary"], "UNKNOWN")

    def test_real_failed_exit_and_signal_remain_raw_and_skip_selected_collection(self):
        for mode, raw, observed in (("failure", 42, 42), ("signal", -25, 1)):
            with self.subTest(mode=mode), self.compile_case():
                result = self.run_compile(mode=mode)
                self.assertEqual(result["status"], "BUILD_FAILED", result["errors"])
                built = result["task_result"]
                self.assertEqual(built["ubt_exit"], raw)
                self.assertEqual(result["container_exit"], observed)
                self.assertEqual(built["errors"], task.process_errors(raw))
                self.assertNotIn("compile_evidence", built)
                self.assertFalse((Path(result["attempt_dir"]) / "output/selected").exists())
                self.assertTrue(result["original_sources_preserved"])
                self.assertTrue(result["cleaned"])

    def test_timeout_oom_and_monitor_failures_cannot_promote_compile_evidence(self):
        for mode in ("timeout", "oom", "monitor"):
            with self.subTest(mode=mode), self.compile_case():
                def mutate(value, docker):
                    if mode == "oom" and docker.started and not docker.running:
                        value["State"]["OOMKilled"] = True
                patcher = mock.patch.object(launcher.DiskMonitor, "sample",
                                           side_effect=ValueError("fixture monitor failure")) \
                    if mode == "monitor" else nullcontext()
                with patcher:
                    result = self.run_compile(mode="noop", timeout=mode == "timeout", mutate=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertTrue(result["cleaned"])
                self.assertEqual(result["source_to_binary"], "UNKNOWN")
                if mode == "oom":
                    self.assertTrue(result["container_postbuild_state"]["OOMKilled"])
                    self.assertEqual(result["container_exit"], 0)
                if mode == "timeout":
                    self.assertIn("stop", self.docker.calls)

    def test_original_drift_and_stage_forgery_remain_failures(self):
        for mode in ("original", "stage", "scope", "sdk", "tracked-patch", "bounded-source", "base", "overlay"):
            with self.subTest(mode=mode), self.compile_case():
                def mutate(value, docker):
                    if mode == "stage":
                        (docker.attempt / "output/stage").mkdir()
                    elif mode == "scope":
                        value["scope"]["profile_enabled"] = True
                    elif mode == "sdk":
                        value["environment"]["UE_SDKS_ROOT"] = ""
                    elif mode in ("tracked-patch", "bounded-source", "base", "overlay"):
                        filename = {
                            "tracked-patch": "source-identity/ue-tracked.patch",
                            "bounded-source": "source-identity/ue-bounded.jsonl",
                            "base": "snapshot-manifest.jsonl", "overlay": "compile-overlay.json",
                        }[mode]
                        path = self.fixture.run / filename
                        put(path, path.read_bytes() + b"\n")
                result = self.run_compile(mode="noop", original_drift=mode == "original",
                                          result_mutation=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertTrue(result["cleaned"])
                if mode in ("original", "tracked-patch", "bounded-source", "base", "overlay"):
                    self.assertFalse(result["original_sources_preserved"])

    def test_total_deadline_is_shared_by_inventories_build_and_selected_actions(self):
        with self.compile_case() as fixture:
            seen = []
            original_inventory = task.inventory
            original_build = fixture.build
            def inventory(*args, **kwargs):
                seen.append(("inventory", kwargs["deadline"]))
                return original_inventory(*args, **kwargs)
            def build(output, mode):
                return original_build(output, mode)
            with mock.patch.object(task, "inventory", side_effect=inventory), \
                    mock.patch.object(fixture, "build", side_effect=build):
                result = self.run_compile(mode="noop")
            self.assertEqual(result["status"], "COMPILE_ONLY_PASS_PARTIAL", result["errors"])
            output = Path(result["attempt_dir"]) / "output"
            proof = json.loads((output / "selected/compile-evidence.json").read_bytes())
            self.assertEqual(len(seen), 2)
            self.assertEqual(seen[0][1], seen[1][1])
            self.assertEqual(seen[0][1], proof["fixture_deadline"])
            self.assertEqual(seen[0][1], fixture.build_options["deadline"])
            self.assertEqual(fixture.build_options["initial_free"], FREE_SPACE.free)
            empty_output = self.base / "expired-build"
            empty_output.mkdir()
            with mock.patch.object(task.subprocess, "Popen", side_effect=AssertionError(
                    "expired build must not start a process")) as process, \
                    self.assertRaisesRegex(ValueError, "BUILD_TIMEOUT"):
                task.run_build(empty_output, profile=task.COMPILE_ONLY_PROFILE,
                               deadline=0, initial_free=FREE_SPACE.free)
            process.assert_not_called()

    def test_task_deadline_starts_before_preflight_and_prevents_inventory(self):
        with self.compile_case() as fixture:
            output = self.base / "deadline-task"
            output.mkdir()
            clock = [100.0]
            def dependencies(roots, **kwargs):
                clock[0] += task.MAX_SECONDS + 1
            with mock.patch.object(task.time, "monotonic", side_effect=lambda: clock[0]), \
                    mock.patch.object(task, "compile_support", return_value=(None, None, None, {})), \
                    mock.patch.object(task, "load_image_builtins", return_value={
                        "image_id": task.IMAGE_ID, "root": str(task.IMAGE_BUILTIN_ROOT),
                        "manifest": {"bytes": 1, "sha256": "a" * 64},
                        "files": {str(task.IMAGE_BUILTIN_ROOT / "stddef.h"):
                                  task.file_identity(fixture.image_root / "stddef.h")},
                        "files_root": fixture.image_root,
                    }), \
                    mock.patch.object(task, "fixed_compile_identities"), \
                    mock.patch.object(task, "require_dependencies", side_effect=dependencies), \
                    mock.patch.object(task, "tool_identities", return_value={}), \
                    mock.patch.object(task, "image_link_input_identities", return_value={}), \
                    mock.patch.object(task.resource, "setrlimit"), \
                    mock.patch.object(task.resource, "getrlimit", return_value=(2199023255552,) * 2), \
                    mock.patch.object(task, "inventory") as inventory:
                value, code = task.execute_task(output, task.COMPILE_ONLY_PROFILE)
            self.assertEqual(code, 1)
            self.assertIn("total task deadline", value["errors"][0]["error"])
            inventory.assert_not_called()

    def test_real_python_child_timeout_retains_reaped_raw_exit(self):
        with self.compile_case() as fixture:
            output = self.base / "bounded-python-child"
            output.mkdir()
            command = [sys.executable, "-I", "-B", "-S", "-c", "import time; time.sleep(2)"]
            with mock.patch.object(task, "ROOTS", fixture.roots), \
                    mock.patch.object(task, "fixed_command", return_value=command), \
                    self.assertRaisesRegex(task.BuildFailure, "BUILD_TIMEOUT") as failure:
                task.run_build(output, profile=task.COMPILE_ONLY_PROFILE,
                               deadline=task.time.monotonic() + 0.03, initial_free=FREE_SPACE.free)
            self.assertEqual(failure.exception.raw_returncode, -9)
            self.assertTrue((output / "ubt.stdout").exists())
            self.assertTrue((output / "ubt.stderr").exists())

    def test_task_timeout_failure_retains_raw_signal_partial_logs_and_before_inventory(self):
        with self.compile_case() as fixture:
            original_build = fixture.build
            def timeout(output, mode):
                original_build(output, mode)
                raise task.BuildFailure("BUILD_TIMEOUT: bounded fixture child reaped", -9)
            with mock.patch.object(fixture, "build", side_effect=timeout):
                result = self.run_compile(mode="noop")
            self.assertEqual(result["status"], "BUILD_TASK_FAILED", result["errors"])
            built = result["task_result"]
            self.assertEqual(built["failure_stage"], "ubt")
            self.assertEqual(built["ubt_exit"], -9)
            self.assertEqual(built["task_exit"], 1)
            self.assertIn(task.process_errors(-9)[0], built["errors"])
            self.assertIn("BUILD_TIMEOUT", built["errors"][-1]["error"])
            output = Path(result["attempt_dir"]) / "output"
            self.assertTrue((output / "artifacts-before.jsonl").exists())
            self.assertTrue((output / "ubt.stdout").exists())
            self.assertNotIn("compile_evidence", built)
            self.assertTrue(result["original_sources_preserved"])
            self.assertTrue(result["cleaned"])

    def test_builtin_input_is_independent_fixed_and_sealed_before_start(self):
        with self.compile_case() as fixture:
            result = self.run_compile(mode="noop")
            self.assertEqual(result["status"], "COMPILE_ONLY_PASS_PARTIAL", result["errors"])
            input_dir = Path(result["attempt_dir"]) / "input"
            self.assertLess(self.docker.calls.index("copy-builtins"), self.docker.calls.index("start"))
            self.assertEqual(result["image_builtin_extraction"]["command"], [
                "container", "cp", f"{self.docker.identifier}:{task.IMAGE_BUILTIN_ROOT}", "-",
            ])
            self.assertEqual(result["image_builtin_extraction"]["raw_returncode"], 0)
            self.assertEqual(result["image_builtin_seals"], result["task_result"]["image_builtins"])
            self.assertEqual(result["image_builtin_seals"]["image_id"], launcher.IMAGE_ID)
            self.assertNotIn("files_root", result["image_builtin_seals"])
            rows = [json.loads(line) for line in (input_dir / task.IMAGE_BUILTIN_MANIFEST).read_bytes().splitlines()]
            self.assertEqual([row["path"] for row in rows], sorted(row["path"] for row in rows))
            self.assertTrue(all(set(row) == {"path", "bytes", "sha256"} for row in rows))
            for relative, data in BUILTIN_FIXTURE_FILES.items():
                copied = input_dir / task.IMAGE_BUILTIN_COPY / relative
                self.assertEqual(copied.read_bytes(), data)
                self.assertNotEqual(copied.stat().st_ino, (fixture.image_root / relative).stat().st_ino)
            self.assertFalse((input_dir / task.IMAGE_BUILTIN_COPY / "include").exists())
            self.assertFalse(any("/task/image-builtins" in value for value in result["command"]))
            launcher.validate_disk_monitor(result["image_builtin_disk_monitor"], fixture.run,
                                           launcher.BindPins.identity(fixture.run.stat()))

    def test_builtin_manifest_and_copy_drift_cannot_be_resealed_by_task(self):
        for mode in ("manifest", "file", "reseal", "image-id", "root", "reported-local-path", "numeric-type"):
            with self.subTest(mode=mode), self.compile_case():
                def mutate(value, docker):
                    input_dir = docker.attempt / "input"
                    manifest = input_dir / task.IMAGE_BUILTIN_MANIFEST
                    if mode in ("manifest", "reseal"):
                        if mode == "manifest":
                            put(manifest, manifest.read_bytes() + b"\n")
                        else:
                            header = input_dir / task.IMAGE_BUILTIN_COPY / "stddef.h"
                            put(header, b"forged image header")
                            rows = [json.loads(line) for line in manifest.read_bytes().splitlines()]
                            for row in rows:
                                if row["path"].endswith("/stddef.h"):
                                    row.update(task.file_identity(header))
                            put(manifest, b"".join((json.dumps(row, sort_keys=True) + "\n").encode() for row in rows))
                            value["image_builtins"] = task.image_builtin_identity(task.image_builtin_inputs(
                                manifest, input_dir / task.IMAGE_BUILTIN_COPY, owned=True))
                    elif mode == "file":
                        put(input_dir / task.IMAGE_BUILTIN_COPY / "stddef.h", b"modified retained header")
                    elif mode == "image-id":
                        value["image_builtins"]["image_id"] = "sha256:" + "0" * 64
                    elif mode == "root":
                        value["image_builtins"]["root"] = "/usr/include"
                    elif mode == "numeric-type":
                        identity = next(iter(value["image_builtins"]["files"].values()))
                        identity["bytes"] = float(identity["bytes"])
                    else:
                        value["image_builtins"]["files_root"] = "/usr/lib/llvm-18/lib/clang/18/include"
                result = self.run_compile(mode="noop", result_mutation=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertTrue(result["cleaned"])
                self.assertTrue(result["original_sources_preserved"])

    def test_actual_image_headers_must_match_the_complete_host_manifest(self):
        for mode in ("changed", "missing", "extra", "link"):
            with self.subTest(mode=mode), self.compile_case() as fixture:
                def mutate(value, docker):
                    if docker.calls.count("inspect") == 2:
                        path = fixture.image_root / "stddef.h"
                        if mode == "changed":
                            put(path, b"changed image header")
                        elif mode == "missing":
                            path.unlink()
                        elif mode == "extra":
                            put(fixture.image_root / "extra.h", b"not in the extracted image seal")
                        else:
                            path.unlink()
                            path.symlink_to(fixture.image_root / "nested/stdint.h")
                result = self.run_compile(mode="noop", mutate=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                raw = json.loads((Path(result["attempt_dir"]) / "output/task-result.json").read_bytes())
                self.assertEqual(raw["failure_stage"], "image-builtin-verification")
                self.assertEqual(raw["status"], "BUILD_TASK_FAILED")
                self.assertIsNone(raw["ubt_exit"])
                self.assertTrue(result["original_sources_preserved"])

    def test_builtin_copy_mutation_at_final_inspect_stops_before_start(self):
        for mode in ("manifest", "file", "extra"):
            with self.subTest(mode=mode), self.compile_case():
                def mutate(value, docker):
                    if docker.calls.count("inspect") == 2:
                        input_dir = docker.attempt / "input"
                        path = input_dir / task.IMAGE_BUILTIN_MANIFEST if mode == "manifest" \
                            else input_dir / task.IMAGE_BUILTIN_COPY / ("extra.h" if mode == "extra" else "stddef.h")
                        put(path, b"changed sealed input")
                result = self.run_compile(mode="noop", mutate=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertFalse(result["container_started"])
                self.assertTrue(result["cleaned"])

    def test_host_builtin_validation_never_reads_actual_image_or_host_usr(self):
        with self.compile_case() as fixture:
            original_hash = task.file_identity
            guard = None
            def mutate(value, docker):
                nonlocal guard
                def file_identity(path, *args, **kwargs):
                    if path.is_relative_to(fixture.image_root) or path.is_relative_to("/usr"):
                        raise AssertionError("host read an unsealed actual-image/host path")
                    return original_hash(path, *args, **kwargs)
                guard = mock.patch.object(task, "file_identity", side_effect=file_identity)
                guard.start()
            try:
                result = self.run_compile(mode="noop", result_mutation=mutate)
                self.assertEqual(result["status"], "COMPILE_ONLY_PASS_PARTIAL", result["errors"])
            finally:
                if guard is not None:
                    guard.stop()

    def test_extraction_and_attached_monitor_share_growth_baseline(self):
        with self.compile_case():
            free = [FREE_SPACE.free]
            original_copy = FakeDocker.copy_image_builtins
            def copy(docker, *args, **kwargs):
                value = original_copy(docker, *args, **kwargs)
                free[0] -= task.GIB
                return value
            with mock.patch.object(launcher, "available_bytes", side_effect=lambda fd: free[0]), \
                    mock.patch.object(FakeDocker, "copy_image_builtins", copy):
                result = self.run_compile(mode="noop")
            self.assertEqual(result["status"], "COMPILE_ONLY_PASS_PARTIAL", result["errors"])
            self.assertEqual(result["image_builtin_disk_monitor"]["baseline_free_bytes"],
                             result["host_disk_monitor"]["baseline_free_bytes"])
            self.assertGreaterEqual(result["host_disk_monitor"]["max_free_loss_bytes"], task.GIB)

    def test_copy_deadline_is_capped_and_consumes_the_total_host_budget(self):
        with self.compile_case():
            clock = [100.0]
            original_copy = FakeDocker.copy_image_builtins
            def copy(docker, *args, **kwargs):
                for _ in range(20):
                    clock[0] += 1
                    kwargs["watcher"].sample(force=True)
                return original_copy(docker, *args, **kwargs)
            with mock.patch.object(task.time, "monotonic", side_effect=lambda: clock[0]), \
                    mock.patch.object(FakeDocker, "copy_image_builtins", copy):
                result = self.run_compile(mode="noop")
            self.assertEqual(result["status"], "COMPILE_ONLY_PASS_PARTIAL", result["errors"])
            self.assertEqual(self.docker.copy_deadline, 220.0)
            self.assertEqual(self.docker.host_deadline, 100.0 + task.MAX_SECONDS)
            proof = json.loads((Path(result["attempt_dir"]) / "output/selected/compile-evidence.json").read_bytes())
            self.assertEqual(proof["fixture_deadline"] - self.docker.host_deadline, 20.0)

    def test_committed_e1_catalog_matches_e2_fixed_input_contract(self):
        helper, _ = task.load_fixed_module(
            ROOT / "scripts/carla/ue_compile_profile.py", "e2_real_profile_dependency_fixture")
        catalog = helper.load_catalog(ROOT / "config/carla" / task.COMPILE_CATALOG)
        identities = task.fixed_compile_identities(helper, catalog)
        self.assertEqual(len(identities), 28)
        self.assertEqual(set(identities), set(COMPILE_OVERLAY) | set(COMPILE_VULKAN))
        self.assertEqual(helper.PROFILE, task.COMPILE_ONLY_PROFILE)

    def test_builtin_extraction_requires_pinned_never_started_container(self):
        for field in ("image", "running", "started"):
            with self.subTest(field=field), self.compile_case():
                def mutate(value, docker):
                    if docker.calls.count("inspect") == 1:
                        if field == "image":
                            value["Image"] = "sha256:" + "0" * 64
                        elif field == "running":
                            value["State"]["Running"] = True
                        else:
                            value["State"]["StartedAt"] = "2026-12-05T00:00:00Z"
                result = self.run_compile(mode="noop", mutate=mutate)
                self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
                self.assertNotIn("copy-builtins", self.docker.calls)
                self.assertFalse(result["container_started"])

    def test_invalid_builtin_tar_preserves_source_seals_and_cleans_unstarted_container(self):
        with self.compile_case() as fixture:
            expected = launcher.seal_preparation(fixture.run, fixture.receipt, task.COMPILE_ONLY_PROFILE)
            archive = builtin_tar([
                ("include", tarfile.DIRTYPE, b"", ""),
                ("include/../escape.h", tarfile.REGTYPE, b"unsafe", ""),
            ])
            result = self.run_compile(mode="noop", builtin_archive=archive)
            self.assertEqual(result["status"], "ISOLATED_BUILD_FAILED")
            self.assertEqual(result["failure_stage"], "image-builtin-extraction")
            self.assertFalse(result["container_started"])
            self.assertTrue(result["cleaned"])
            self.assertEqual(launcher.seal_preparation(fixture.run, fixture.receipt, task.COMPILE_ONLY_PROFILE),
                             expected)
            self.assertFalse((Path(result["attempt_dir"]) / "input/escape.h").exists())
            self.assertTrue((Path(result["attempt_dir"]) / "image-builtins.stderr").exists())


class ImageBuiltinTarTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base, self.scenario = Path(self.tmp.name), 0

    @contextmanager
    def extraction_case(self):
        self.scenario += 1
        attempt = self.base / ("attempt-" + str(self.scenario))
        attempt.mkdir(mode=0o700)
        with launcher.BindPins([attempt]) as pins:
            artifacts = launcher.AttemptDirectory(attempt, pins)
            artifacts.mkdir("input")
            yield artifacts, SimpleNamespace(sample=mock.Mock())

    def extract(self, archive, artifacts, watcher, **kwargs):
        return launcher.extract_builtin_tar(
            io.BytesIO(archive), artifacts, watcher=watcher,
            deadline=kwargs.pop("deadline", task.time.monotonic() + 120), **kwargs)

    @staticmethod
    def header(name, *, size=0, kind=tarfile.REGTYPE):
        value = tarfile.TarInfo(name)
        value.size, value.type = size, kind
        return value.tobuf(format=tarfile.USTAR_FORMAT)

    @staticmethod
    def pax_record(key, value):
        body = (key + "=" + value + "\n").encode()
        length = len(body) + 2
        while len(str(length)) + 1 + len(body) != length:
            length = len(str(length)) + 1 + len(body)
        return str(length).encode() + b" " + body

    def test_plain_tar_has_exact_prefix_mapping_sorted_manifest_and_no_overwrite(self):
        with self.extraction_case() as (artifacts, watcher):
            value = self.extract(builtin_tar(), artifacts, watcher)
            self.assertEqual(value["image_id"], launcher.IMAGE_ID)
            self.assertEqual(value["root"], str(task.IMAGE_BUILTIN_ROOT))
            self.assertEqual(set(value), {"image_id", "root", "manifest", "files", "files_root"})
            for relative, data in BUILTIN_FIXTURE_FILES.items():
                self.assertEqual((value["files_root"] / relative).read_bytes(), data)
            self.assertFalse((value["files_root"] / "include").exists())
            with self.assertRaises(FileExistsError):
                self.extract(builtin_tar(), artifacts, watcher)

    def test_restricted_per_member_pax_is_parsed_without_hidden_extensions(self):
        pax = b"".join(self.pax_record(key, value) for key, value in (
            ("path", "include/actual.h"), ("mtime", "123.123456789"), ("atime", "-1"),
            ("ctime", "1"), ("uid", "0"), ("gid", "1000"), ("uname", "root"), ("gname", "build"),
        ))
        archive = builtin_tar([
            ("include", tarfile.DIRTYPE, b"", ""),
            ("PaxHeaders/header", tarfile.XHDTYPE, pax, ""),
            ("include/placeholder.h", tarfile.REGTYPE, b"actual data", ""),
        ])
        with self.extraction_case() as (artifacts, watcher):
            state = {}
            value = self.extract(archive, artifacts, watcher, state=state)
            self.assertEqual((value["files_root"] / "actual.h").read_bytes(), b"actual data")
            self.assertFalse((value["files_root"] / "placeholder.h").exists())
            self.assertEqual(state["physical_headers"], 3)
            self.assertEqual(state["logical_entries"], 2)
            self.assertEqual(state["payload_bytes"], len(b"actual data"))

    def test_paths_links_special_sparse_and_unknown_formats_are_rejected(self):
        root = ("include", tarfile.DIRTYPE, b"", "")
        cases = [
            [("/include/x.h", tarfile.REGTYPE, b"x", "")],
            [("other", tarfile.DIRTYPE, b"", "")],
            [("include", tarfile.REGTYPE, b"x", "")],
            [root, ("include/../x.h", tarfile.REGTYPE, b"x", "")],
            [root, ("include//x.h", tarfile.REGTYPE, b"x", "")],
            [root, ("include/./x.h", tarfile.REGTYPE, b"x", "")],
            [root, ("include/x\\y.h", tarfile.REGTYPE, b"x", "")],
            [root, root],
            [root, ("include/x.h", tarfile.REGTYPE, b"x", ""),
             ("include/x.h", tarfile.REGTYPE, b"y", "")],
            [root, ("include/sub", tarfile.DIRTYPE, b"x", "")],
            [root, ("include/missing/x.h", tarfile.REGTYPE, b"x", "")],
        ]
        cases += [[root, ("include/x.h", kind, b"", "outside" if kind in (
            tarfile.SYMTYPE, tarfile.LNKTYPE) else "")] for kind in (
                tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE, tarfile.BLKTYPE,
                tarfile.FIFOTYPE, tarfile.GNUTYPE_SPARSE, tarfile.GNUTYPE_LONGNAME,
                tarfile.GNUTYPE_LONGLINK, tarfile.XGLTYPE,
            )]
        for members in cases:
            with self.subTest(members=members), self.extraction_case() as (artifacts, watcher), \
                    self.assertRaises((OSError, ValueError)):
                self.extract(builtin_tar(members), artifacts, watcher)

    def test_pax_unknown_duplicate_numeric_and_escape_fields_are_rejected(self):
        cases = [(key, value) for key, value in (
            ("path", "../escape"), ("path", "/include/x"), ("path", "include/../x"),
            ("path", "include//x"), ("path", "include/./x"), ("path", "elsewhere/x"),
            ("path", "include/x\\y"), ("path", "include/" + "x" * 4096),
            ("size", "1000000"), ("linkpath", "elsewhere"), ("GNU.sparse.size", "1"),
            ("SCHILY.xattr.user.key", "value"), ("uid", "1.0"), ("gid", "-1"),
            ("mtime", "nan"), ("atime", "1e100"), ("ctime", "1." + "1" * 10),
            ("uname", "x" * 257), ("gname", "bad\0name"),
        )]
        payloads = [self.pax_record(key, value) for key, value in cases]
        payloads += [
            self.pax_record("path", "include/a") + self.pax_record("path", "include/b"),
            b"999999999999999999999999 path=include/a\n", b"12 path=include/a\n",
        ]
        for data in payloads:
            with self.subTest(data=data[:80]), self.extraction_case() as (artifacts, watcher), \
                    self.assertRaises(ValueError):
                self.extract(builtin_tar([
                    ("include", tarfile.DIRTYPE, b"", ""),
                    ("PaxHeader", tarfile.XHDTYPE, data, ""),
                    ("include/x.h", tarfile.REGTYPE, b"x", ""),
                ]), artifacts, watcher)

    def test_declared_payload_and_extension_bounds_are_checked_before_reading(self):
        for kind, size, expected in (
            (tarfile.REGTYPE, task.BUILTIN_MAX_FILE + 1, "size"),
            (tarfile.XHDTYPE, launcher.BUILTIN_MAX_PAX + 1, "metadata size"),
        ):
            archive = self.header("include", kind=tarfile.DIRTYPE) \
                + self.header("include/x.h", size=size, kind=kind)
            with self.subTest(kind=kind), self.extraction_case() as (artifacts, watcher), \
                    self.assertRaisesRegex(ValueError, expected):
                self.extract(archive, artifacts, watcher)

    def test_total_count_manifest_stream_and_metadata_bounds(self):
        small = builtin_tar([
            ("include", tarfile.DIRTYPE, b"", ""),
            ("include/a.h", tarfile.REGTYPE, b"abc", ""),
            ("include/b.h", tarfile.REGTYPE, b"def", ""),
        ])
        for owner, name, limit, expected in (
            (task, "BUILTIN_MAX_BYTES", 5, "total file bytes"),
            (task, "BUILTIN_MAX_ENTRIES", 2, "header bound"),
            (task, "BUILTIN_MAX_MANIFEST", 32, "manifest byte bound"),
            (launcher, "BUILTIN_MAX_STREAM", 1024, "stream byte bound"),
            (launcher, "BUILTIN_MAX_METADATA", 1024, "metadata/padding"),
        ):
            with self.subTest(name=name), self.extraction_case() as (artifacts, watcher), \
                    mock.patch.object(owner, name, limit), self.assertRaisesRegex(ValueError, expected):
                self.extract(small, artifacts, watcher)

    def test_end_blocks_padding_tail_checksum_and_physical_header_validation(self):
        plain = builtin_tar()
        corrupt = bytearray(plain)
        corrupt[0] ^= 1
        bad_padding = self.header("include", kind=tarfile.DIRTYPE) \
            + self.header("include/x.h", size=1) + b"xY" + bytes(510) + bytes(1024)
        bad_magic = bytearray(plain)
        bad_magic[257:265] = b"ustar  \0"
        for data in (plain[:700], plain[:512], bytes(corrupt), bad_padding,
                     plain + b"x", bytes(bad_magic)):
            with self.subTest(length=len(data)), self.extraction_case() as (artifacts, watcher), \
                    self.assertRaises(ValueError):
                self.extract(data, artifacts, watcher)
        with self.extraction_case() as (artifacts, watcher), \
                mock.patch.object(launcher, "BUILTIN_MAX_METADATA", 16384), \
                self.assertRaisesRegex(ValueError, "trailing metadata"):
            self.extract(plain + bytes(16384), artifacts, watcher)

    def test_pax_sequence_and_aggregate_metadata_are_bounded(self):
        pax = self.pax_record("path", "include/a.h")
        for members in (
            [("include", tarfile.DIRTYPE, b"", ""), ("Pax", tarfile.XHDTYPE, pax, "")],
            [("include", tarfile.DIRTYPE, b"", ""), ("Pax", tarfile.XHDTYPE, pax, ""),
             ("Pax", tarfile.XHDTYPE, pax, ""), ("include/a.h", tarfile.REGTYPE, b"x", "")],
        ):
            with self.extraction_case() as (artifacts, watcher), self.assertRaises(ValueError):
                self.extract(builtin_tar(members), artifacts, watcher)
        archive = self.header("include", kind=tarfile.DIRTYPE) \
            + self.header("Pax", kind=tarfile.XHDTYPE, size=2000)
        with self.extraction_case() as (artifacts, watcher), \
                mock.patch.object(launcher, "BUILTIN_MAX_METADATA", 2048), \
                self.assertRaisesRegex(ValueError, "metadata/padding"):
            self.extract(archive, artifacts, watcher)

    def test_expired_deadline_and_member_processing_timeout_leave_no_manifest(self):
        with self.extraction_case() as (artifacts, watcher), self.assertRaisesRegex(ValueError, "timeout"):
            self.extract(builtin_tar(), artifacts, watcher, deadline=0)
        with self.extraction_case() as (artifacts, watcher):
            clock = [100.0]
            stream = io.BytesIO(builtin_tar())
            class SlowStream:
                def read(self, size):
                    clock[0] += 25
                    return stream.read(size)
            with mock.patch.object(task.time, "monotonic", side_effect=lambda: clock[0]), \
                    self.assertRaisesRegex(ValueError, "timeout"):
                launcher.extract_builtin_tar(SlowStream(), artifacts, watcher=watcher, deadline=220)
            self.assertFalse((artifacts.path / "input" / task.IMAGE_BUILTIN_MANIFEST).exists())

    def test_manifest_schema_complete_tree_and_file_identity_reject_mutation(self):
        for mode in ("duplicate", "reverse", "field", "path", "bytes", "sha256", "extra", "link", "changed"):
            with self.subTest(mode=mode), self.extraction_case() as (artifacts, watcher):
                value = self.extract(builtin_tar(), artifacts, watcher)
                manifest = artifacts.path / "input" / task.IMAGE_BUILTIN_MANIFEST
                rows = [json.loads(line) for line in manifest.read_bytes().splitlines()]
                if mode == "duplicate":
                    rows.append(rows[-1])
                elif mode == "reverse":
                    rows.reverse()
                elif mode == "field":
                    rows[0]["source"] = "not allowed"
                elif mode == "path":
                    rows[0]["path"] = "/usr/include/x.h"
                elif mode == "bytes":
                    rows[0]["bytes"] = True
                elif mode == "sha256":
                    rows[0]["sha256"] = "wrong"
                elif mode == "extra":
                    put(value["files_root"] / "extra.h", b"extra")
                elif mode == "link":
                    (value["files_root"] / "link.h").symlink_to(value["files_root"] / "stddef.h")
                else:
                    put(value["files_root"] / "stddef.h", b"changed")
                put(manifest, b"".join((json.dumps(row) + "\n").encode() for row in rows))
                with self.assertRaises((OSError, ValueError)):
                    task.image_builtin_inputs(manifest, value["files_root"], owned=True)

    def test_fixed_copy_transport_uses_streams_and_preserves_real_python_child_exit(self):
        actual_popen = subprocess.Popen
        for mode in ("success", "exit", "timeout", "stdout-limit", "stderr-limit"):
            with self.subTest(mode=mode), self.extraction_case() as (artifacts, watcher):
                docker = object.__new__(launcher.DockerCLI)
                docker.prefix, docker.client_fds = ["fixture-docker"], ()
                data = builtin_tar()
                program = (
                    "import sys,time; sys.stderr.write('fixture copy stderr\\n'); sys.stderr.flush(); "
                    + ("sys.stdout.buffer.write(" + repr(data[:512]) + "); sys.stdout.flush(); time.sleep(2)"
                       if mode == "timeout" else
                       "sys.stdout.buffer.write(" + repr(data) + "); sys.stdout.flush(); "
                       + ("sys.stderr.write('x'*1000); sys.stderr.flush(); " if mode == "stderr-limit" else "")
                       + ("sys.exit(7)" if mode == "exit" else "sys.exit(0)"))
                )
                commands, children = [], []
                def popen(args, **kwargs):
                    commands.append(args)
                    process = actual_popen(
                        [sys.executable, "-I", "-B", "-S", "-c", program], **kwargs)
                    children.append(process)
                    return process
                state, stderr = {}, io.BytesIO()
                deadline = task.time.monotonic() + (0.03 if mode == "timeout" else 5)
                stream_bound = mock.patch.object(launcher, "BUILTIN_MAX_STREAM", 1024) \
                    if mode == "stdout-limit" else nullcontext()
                stderr_bound = mock.patch.object(task, "MAX_JSON", 128) \
                    if mode == "stderr-limit" else nullcontext()
                outcome = nullcontext() if mode == "success" else self.assertRaises(ValueError)
                with mock.patch.object(launcher.subprocess, "Popen", side_effect=popen), \
                        stream_bound, stderr_bound, outcome:
                    docker.copy_image_builtins(
                        "b" * 64, lambda stream: launcher.extract_builtin_tar(
                            stream, artifacts, deadline=deadline, watcher=watcher),
                        deadline=deadline, watcher=watcher, stderr=stderr, state=state)
                self.assertEqual(commands[0], [
                    "fixture-docker", "container", "cp",
                    "b" * 64 + ":" + str(task.IMAGE_BUILTIN_ROOT), "-",
                ])
                self.assertIsNotNone(children[0].poll())
                self.assertEqual(state["raw_returncode"], children[0].returncode)
                if mode == "timeout":
                    self.assertEqual(state["raw_returncode"], -9)
                if mode == "exit":
                    self.assertEqual(state["raw_returncode"], 7)
                if mode == "success":
                    self.assertIn(b"fixture copy stderr", stderr.getvalue())


class ImageBuiltinDirectoryDriftTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="e2-builtin-directory-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.scenario = 0

    def tree(self, files):
        self.scenario += 1
        base = self.base / str(self.scenario)
        input_dir = base / "parent/input"
        root = input_dir / task.IMAGE_BUILTIN_COPY
        root.mkdir(parents=True, mode=0o700)
        for relative, data in files.items():
            put(root / relative, data)
            (root / relative).chmod(0o600)
            for parent in (root / relative).parents:
                if parent == root:
                    break
                parent.chmod(0o700)
        rows = [
            {"path": str(task.IMAGE_BUILTIN_ROOT / relative),
             **task.file_identity(root / relative)}
            for relative in sorted(files)
        ]
        put(input_dir / task.IMAGE_BUILTIN_MANIFEST, b"".join(
            (json.dumps(row, sort_keys=True) + "\n").encode() for row in rows))
        seal = task.image_builtin_inputs(
            input_dir / task.IMAGE_BUILTIN_MANIFEST, root, owned=True)
        return base, input_dir, root, seal

    def reject_during_hash(self, input_dir, seal, trigger, mutate):
        original_hash = task.file_identity
        visited, fired = [], False
        def file_identity(path, *args, **kwargs):
            nonlocal fired
            visited.append(path)
            if path == trigger and not fired:
                fired = True
                mutate()
            return original_hash(path, *args, **kwargs)
        with mock.patch.object(task, "file_identity", side_effect=file_identity), \
                self.assertRaisesRegex(ValueError, "image builtin .*directory changed"):
            launcher.check_builtin_seals(input_dir, seal)
        self.assertTrue(fired)
        return visited

    def test_first_seal_call_rejects_unlisted_file_added_during_known_hash(self):
        _, input_dir, root, seal = self.tree({"nested/known.h": b"known header"})
        unlisted = root / "nested/unlisted.h"
        self.reject_during_hash(
            input_dir, seal, root / "nested/known.h", lambda: put(unlisted, b"late header"))
        self.assertTrue(unlisted.exists())
        self.assertNotIn(str(task.IMAGE_BUILTIN_ROOT / "nested/unlisted.h"), seal["files"])

    def test_final_sweep_rejects_addition_to_previously_enumerated_root(self):
        _, input_dir, root, seal = self.tree({"nested/known.h": b"known header"})
        self.reject_during_hash(
            input_dir, seal, root / "nested/known.h", lambda: put(root / "unlisted.h", b"late"))

    def test_directory_metadata_drift_rejects_a_restored_file_set(self):
        _, input_dir, root, seal = self.tree({"nested/known.h": b"known header"})
        directory = root / "nested"
        before = directory.stat()
        def mutate():
            unlisted = directory / "transient.h"
            put(unlisted, b"temporary header")
            unlisted.unlink()
            os.utime(directory, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000))
        self.reject_during_hash(input_dir, seal, root / "nested/known.h", mutate)
        self.assertEqual(task.builtin_files(root, owned=True), seal["files"])

    def test_final_sweep_rejects_late_mutation_of_completed_sibling(self):
        _, input_dir, root, seal = self.tree({
            "a/trigger.h": b"trigger", "z/known.h": b"already hashed",
        })
        visited = self.reject_during_hash(
            input_dir, seal, root / "a/trigger.h", lambda: put(root / "z/unlisted.h", b"late"))
        self.assertLess(visited.index(root / "z/known.h"), visited.index(root / "a/trigger.h"))

    def test_queued_child_replacement_is_rejected_before_visiting_new_inode(self):
        base, input_dir, root, seal = self.tree({
            "a/known.h": b"queued child", "z/trigger.h": b"trigger",
        })
        def replace_child():
            original = base / "old-child"
            (root / "a").rename(original)
            shutil.copytree(original, root / "a")
        visited = self.reject_during_hash(input_dir, seal, root / "z/trigger.h", replace_child)
        self.assertNotIn(root / "a/known.h", visited)

    def test_active_directory_replacement_cannot_hide_behind_identical_files(self):
        base, input_dir, root, seal = self.tree({"nested/known.h": b"same bytes"})
        def replace_active():
            original = base / "old-active"
            (root / "nested").rename(original)
            shutil.copytree(original, root / "nested")
        self.reject_during_hash(input_dir, seal, root / "nested/known.h", replace_active)

    def test_ancestor_replacement_with_preserved_root_inode_is_rejected(self):
        base, input_dir, root, seal = self.tree({"nested/known.h": b"same leaf"})
        original_root_inode = root.stat().st_ino
        def replace_ancestor():
            ancestor = input_dir.parent
            old = base / "old-parent"
            ancestor.rename(old)
            ancestor.mkdir(mode=0o700)
            (old / "input").rename(ancestor / "input")
        self.reject_during_hash(input_dir, seal, root / "nested/known.h", replace_ancestor)
        self.assertEqual(root.stat().st_ino, original_root_inode)

    def test_late_directory_permission_change_is_rejected(self):
        _, input_dir, root, seal = self.tree({
            "a/trigger.h": b"trigger", "z/known.h": b"already hashed",
        })
        self.reject_during_hash(
            input_dir, seal, root / "a/trigger.h", lambda: (root / "z").chmod(0o770))

    def test_valid_deep_tree_and_empty_directories_keep_exact_seal(self):
        deep = "/".join("level" + str(index) for index in range(12))
        _, input_dir, root, seal = self.tree({
            deep + "/known.h": b"deep header", "sibling.h": b"root header",
        })
        (root / deep / "empty").mkdir(mode=0o700)
        (root / "empty").mkdir(mode=0o700)
        checked = launcher.check_builtin_seals(input_dir, seal, deadline=task.time.monotonic() + 5)
        self.assertEqual(task.image_builtin_identity(checked), task.image_builtin_identity(seal))
        self.assertEqual(task.builtin_files(root, owned=False), seal["files"])

    def test_directory_walk_keeps_count_and_deadline_bounds(self):
        _, _, root, _ = self.tree({"nested/known.h": b"header"})
        with mock.patch.object(task, "BUILTIN_MAX_ENTRIES", 2), \
                self.assertRaisesRegex(ValueError, "count/time"):
            task.builtin_files(root, owned=True)
        with self.assertRaisesRegex(ValueError, "timeout"):
            task.builtin_files(root, owned=True, deadline=0)


class RealCompileHelperIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="e2-real-helper-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    @contextmanager
    def packet(self, base=None, archive=None):
        base = base or self.base
        with launcher.BindPins([base]) as pins:
            artifacts = launcher.AttemptDirectory(base, pins)
            artifacts.mkdir("input")
            if not (base / "output").exists():
                artifacts.mkdir("output")
            for filename, source in launcher.compile_support_paths().items():
                artifacts.write_new("input/" + filename, task.read_bytes(source))
            artifacts.write_new("input/isolated_build_task.py",
                                task.read_bytes(ROOT / "scripts/carla/isolated_build_task.py"))
            image_builtins = launcher.extract_builtin_tar(
                io.BytesIO(archive if archive is not None else builtin_tar()), artifacts,
                deadline=task.time.monotonic() + 120, watcher=SimpleNamespace(sample=mock.Mock()))
            yield artifacts, image_builtins

    def test_real_host_and_copied_helpers_load_under_isolated_python_with_seal_handoff(self):
        helper, evidence, catalog, sources = launcher.compile_support()
        self.assertEqual(len(task.fixed_compile_identities(helper, catalog)), 28)
        self.assertEqual(evidence.IMAGE_ID, launcher.IMAGE_ID)
        with self.packet() as (artifacts, image_builtins):
            input_dir = artifacts.path / "input"
            for root in ("carla", "ue", "cmake_cache"):
                (artifacts.path / root).mkdir(mode=0o700)
            identities = {name: task.file_identity(input_dir / name) for name in sources}
            self.assertEqual(identities, sources)
            for path in input_dir.rglob("*"):
                path.chmod(0o500 if path.is_dir() else 0o400)
            input_dir.chmod(0o500)
            program = (
                "import importlib.util,json,sys; from pathlib import Path; "
                "p=Path(sys.argv[1]); "
                "s=importlib.util.spec_from_file_location('copied_real_task',p/'input/isolated_build_task.py'); "
                "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); "
                "h,e,c,ids=m.compile_support(); "
                "seal=m.image_builtin_inputs(p/'input/image-builtin-manifest.jsonl',"
                "p/'input/image-builtins',owned=True); "
                "roots={k:p/k for k in ('carla','ue','cmake_cache')}; "
                "ctx=e.Context(roots,p/'output',{},{},m.evidence_api(),c,image_builtins=seal); "
                "record=ctx.input(ctx.address(str(m.IMAGE_BUILTIN_ROOT/'stddef.h')),'include'); "
                "assert ctx.files[record]['scope']=='image'; "
                "assert ctx.portable_image()==m.image_builtin_identity(seal); "
                "print(json.dumps({'profile':h.PROFILE,'files':sorted(ids),"
                "'image':ctx.portable_image(),'schema':sorted(e.TOP_KEYS)}))"
            )
            with mock.patch.dict(os.environ, {"PYTHONPATH": "/untrusted/site"}):
                process = subprocess.run(
                    [sys.executable, "-I", "-B", "-S", "-c", program, str(artifacts.path)],
                    check=True, capture_output=True, timeout=10)
            value = json.loads(process.stdout)
            self.assertEqual(value["profile"], task.COMPILE_ONLY_PROFILE)
            self.assertEqual(value["image"], task.image_builtin_identity(image_builtins))
            self.assertEqual(set(value["schema"]), evidence.TOP_KEYS)
            self.assertEqual({name: task.file_identity(input_dir / name) for name in sources}, sources)
            self.assertFalse(list(input_dir.rglob("__pycache__")))
            input_dir.chmod(0o700)
            for path in input_dir.rglob("*"):
                if path.is_dir():
                    path.chmod(0o700)

    def test_real_e3_collect_accepts_fixed_seal_and_rejects_missing_proof_without_execution(self):
        helper, evidence, catalog, _ = launcher.compile_support()
        with self.packet() as (artifacts, image_builtins):
            roots = {key: artifacts.path / key for key in ("carla", "ue", "cmake_cache")}
            for path in roots.values():
                path.mkdir(mode=0o700)
            api = task.evidence_api()
            api.ROOTS = roots
            api.check_disk_budget = mock.Mock()
            originals = {name: getattr(api, name) for name in (
                "directory_fd", "regular_file", "file_identity", "read_bytes")}
            def mapped(path):
                return image_builtins["files_root"] / path.relative_to(task.IMAGE_BUILTIN_ROOT) \
                    if path.is_relative_to(task.IMAGE_BUILTIN_ROOT) else path
            for name, function in originals.items():
                setattr(api, name, (lambda original: lambda path, *args, **kwargs:
                                   original(mapped(path), *args, **kwargs))(function))
            actual_image_seal = {**image_builtins, "files_root": task.IMAGE_BUILTIN_ROOT}
            with mock.patch.object(evidence.subprocess, "Popen",
                                   side_effect=AssertionError("no replay may execute without proof")), \
                    self.assertRaisesRegex(ValueError, "fixed effective before/after"):
                evidence.collect_selected_evidence(
                    roots, artifacts.path / "output", {}, {},
                    deadline=task.time.monotonic() + 5, initial_free=FREE_SPACE.free,
                    task_api=api, catalog=catalog, image_builtins=actual_image_seal)
            incomplete = json.loads((artifacts.path / "output/selected/compile-incomplete.json").read_bytes())
            self.assertEqual(incomplete["status"], "SELECTED_COMPILE_INCOMPLETE")
            self.assertEqual(incomplete["started_processes"], 0)
            self.assertFalse((artifacts.path / "output/selected/compile-evidence.json").exists())

    def test_real_e3_child_schema_host_validation_consumes_e2_extracted_seal(self):
        fixture_module, _ = task.load_fixed_module(
            ROOT / "tests/test_carla_ue_compile_evidence.py", "e2_e3_protocol_fixture")
        fixture = fixture_module.Fixture(self.base)
        _, real_evidence, _, _ = launcher.compile_support()
        with fixture.builtin_fixture() as (task_seal, image_source):
            descriptor = fixture.collect(image_builtins=task_seal)
            # The actual fixture image contains one builtin; extraction must seal
            # that exact file set and produce the same portable manifest identity.
            archive = builtin_tar([
                ("include", tarfile.DIRTYPE, b"", ""),
                ("include/stddef.h", tarfile.REGTYPE, (image_source / "stddef.h").read_bytes(), ""),
            ])
            with self.packet(archive=archive) as (artifacts, host_seal):
                self.assertEqual(task.image_builtin_identity(host_seal), task.image_builtin_identity(task_seal))
                mapped_roots = {}
                for key, source in fixture.roots.items():
                    mapped_roots[key] = self.base / ("mapped-" + key)
                    shutil.copytree(source, mapped_roots[key])
                with mock.patch.object(real_evidence, "_profile", return_value=fixture.profile), \
                        mock.patch.object(real_evidence.subprocess, "Popen",
                                          side_effect=AssertionError("host must never replay")):
                    value = real_evidence.validate_selected_evidence(
                        fixture.output, mapped_roots, descriptor, fixture.before, fixture.after,
                        task_api=fixture.api, catalog={}, image_builtins=host_seal)
                    self.assertEqual(set(value), real_evidence.TOP_KEYS)
                    self.assertEqual(value["image_builtins"], task.image_builtin_identity(host_seal))
                    self.assertNotIn("files_root", value["image_builtins"])
                    self.assertEqual(value["ubt_pch_provenance"], "UNKNOWN")
                    self.assertEqual(value["selected_replay_pch_provenance"], "NOT_USED")
                    classification = task.classify(
                        fixture.before, fixture.after, {"compile": 0, "link": 0, "other": 0}, 0,
                        profile=task.COMPILE_ONLY_PROFILE, compile_evidence=value)
                    self.assertEqual(classification["status"], "COMPILE_ONLY_PASS_PARTIAL")
                    put(host_seal["files_root"] / "stddef.h", b"mutated independently retained copy")
                    with self.assertRaisesRegex(ValueError, "builtin dependency"):
                        real_evidence.validate_selected_evidence(
                            fixture.output, mapped_roots, descriptor, fixture.before, fixture.after,
                            task_api=fixture.api, catalog={}, image_builtins=host_seal)


if __name__ == "__main__":
    unittest.main()
