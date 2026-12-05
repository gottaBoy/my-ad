"""Synthetic compiler protocol fixtures only; none is actual UE evidence."""

import copy
from contextlib import contextmanager, nullcontext
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


task = load("selected_task_fixture", "scripts/carla/isolated_build_task.py")
evidence = load("selected_evidence_fixture", "scripts/carla/ue_compile_evidence.py")
TUS = tuple(("ue", "Engine/Source/Runtime/" + path) for path in (
    "RHI/Private/DynamicRHI.cpp", "RHI/Private/PipelineStateCache.cpp",
    "VulkanRHI/Private/VulkanRHI.cpp", "VulkanRHI/Private/VulkanDevice.cpp",
    "VulkanRHI/Private/VulkanPipeline.cpp", "VulkanRHI/Private/VulkanDebug.cpp",
))
HEADERS = tuple(("ue", "Engine/Source/" + name) for name in (
    "carla_parent_admission.h", "carla_owner_admission.h", "carla_compute_worker.h",
    "carla_vulkan_compute_adapter.h", "carla_ue_compute_context.h",
    "carla_vulkan_debug_callback_state.h",
))
VULKAN = tuple(("ue", evidence.VULKAN + name) for name in (
    "vulkan/vulkan_core.h", "vulkan/vk_platform.h",
    "vk_video/vulkan_video_codec_h264std.h", "vk_video/vulkan_video_codec_h264std_encode.h",
    "vk_video/vulkan_video_codec_h265std.h", "vk_video/vulkan_video_codec_h265std_encode.h",
    "vk_video/vulkan_video_codec_h264std_decode.h", "vk_video/vulkan_video_codec_h265std_decode.h",
    "vk_video/vulkan_video_codec_av1std.h", "vk_video/vulkan_video_codec_av1std_decode.h",
    "vk_video/vulkan_video_codecs_common.h",
))
OTHER = (
    ("ue", "Engine/Source/Runtime/RHI/Public/DynamicRHI.h"),
    ("ue", "Engine/Source/Runtime/VulkanRHI/Public/VulkanDynamicRHI.h"),
    ("ue", "Engine/Source/Runtime/VulkanRHI/Private/VulkanDevice.h"),
    ("ue", "Engine/Source/Runtime/VulkanRHI/Private/VulkanPipeline.h"),
    ("carla", "Unreal/CarlaUnreal/Source/CarlaUnreal.Target.cs"),
)
MACROS = dict.fromkeys((
    "CARLA_UE_COMPILE_ONLY_20261205", "CARLA_RHI_PARENT_ADMISSION",
    "CARLA_VULKAN_DEBUG_CALLBACK_STATE", "CARLA_VULKAN_OWNER_ADAPTER",
    "CARLA_VULKAN_COMPUTE_SERVICE",
), "1")
TARGET = ("Unreal/CarlaUnreal/Intermediate/Build/LinuxArm64/"
          "arm64/CarlaUnreal/Development/Fixture")

# This executable simulates only the compiler output protocol. It neither compiles
# C++ nor supplies production declarations; the test profile/catalog are injected.
COMPILER = r'''#!/usr/bin/python3
import json, os, resource, shlex, signal, sys, time
from pathlib import Path
resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
spec = json.loads(Path(__file__).with_name("fixture.json").read_text())
args = shlex.split(Path(sys.argv[1][1:]).read_text())
mode = spec.get("mode", "")
if mode == "exit":
    sys.exit(7)
if mode == "signal":
    os.kill(os.getpid(), signal.SIGTERM)
if mode in ("exhaust-exit", "exhaust-signal"):
    Path(args[args.index("-o") + 1]).write_bytes(b"x" * spec["bulk_bytes"])
    if mode == "exhaust-signal":
        os.kill(os.getpid(), signal.SIGTERM)
    sys.exit(7)
if mode == "timeout":
    time.sleep(30)
if mode == "slow":
    time.sleep(0.1)
if mode == "log":
    os.write(1, b"x" * 8192)
    time.sleep(0.2)
if mode == "file":
    with open(args[args.index("-o") + 1], "wb") as stream:
        stream.truncate(16384)
    time.sleep(0.2)
product = Path(args[args.index("-o") + 1])
source = next(value for index, value in enumerate(args)
              if value.endswith((".cpp", ".h")) and
              (index == 0 or args[index - 1] not in ("-include", "-include-pch")))
source = str(Path(source) if Path(source).is_absolute() else Path.cwd() / source)
headers = spec["headers"] + spec["forced"]
if "-x" in args and args[args.index("-x") + 1] == "c++-header":
    headers = headers + [spec["pch_header"]]
if "-include-pch" in args and spec.get("hide_pch"):
    headers = spec["forced"]
if mode == "missing-header":
    headers = headers[1:]
if mode == "external-header":
    headers = headers + ["/usr/include/vulkan/vulkan_core.h"]
if mode == "shadow":
    headers = headers + [spec["shadow"]]
if "-c" in args:
    elf = bytearray(64)
    elf[:6] = b"\x7fELF\x02\x01"
    elf[16:18] = (1).to_bytes(2, "little")
    elf[18:20] = (183).to_bytes(2, "little")
    product.write_bytes((b"CPCH synthetic fixture" if "-x" in args and
                        args[args.index("-x") + 1] == "c++-header" else
                        elf + b"synthetic fixture object"))
    if mode == "bad-pch" and "c++-header" in args:
        product.write_bytes(b"not a clang PCH")
    def escape(value):
        return value.replace("\\", "\\\\").replace(" ", "\\ ").replace("#", "\\#")
    dependencies = [source] + headers
    if "-include-pch" in args:
        dependencies.append(args[args.index("-include-pch") + 1])
    if mode == "missing-source":
        dependencies = headers
    Path(args[args.index("-MF") + 1]).write_text(
        escape(str(product)) + ": \\\n " +
        " \\\n ".join(escape(value) for value in dependencies) + "\n")
elif "-dM" in args:
    values = dict(spec["macros"])
    values.update({"__cplusplus": "202002L", "__GXX_RTTI": "1",
                   "_LIBCPP_VERSION": "180000", "_LIBCPP_ABI_VERSION": "1",
                   "VK_NO_PROTOTYPES": "1"})
    if mode == "macro0":
        values["CARLA_VULKAN_COMPUTE_SERVICE"] = "0"
    if mode == "no-vk":
        values.pop("VK_NO_PROTOTYPES")
    if mode == "exceptions":
        values["__EXCEPTIONS"] = "1"
    product.write_text("".join("#define " + key + " " + value + "\n"
                               for key, value in values.items()) +
                       "#define FUNCTION_MACRO(value, ...) value\n")
else:
    product.write_text("".join('# 1 "' + value + '" 1\n' for value in
                               [source] + ([] if mode == "no-markers" else headers)))
    if mode != "no-includes":
        sys.stderr.write("".join(". " + value + "\n" for value in headers))
if mode == "tool-mutation":
    with open(__file__, "a") as stream:
        stream.write("\n")
if mode == "rsp-mutation":
    with open(spec["rsp"], "a") as stream:
        stream.write("\n-fplugin=/tmp/forbidden\n")
if mode == "child":
    import subprocess
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    Path(spec["child_pid"]).write_text(str(child.pid))
'''


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_bytes(data.encode() if isinstance(data, str) else data)


class Fixture:
    def __init__(self, base):
        self.base, self.output = base, base / "output"
        self.output.mkdir(mode=0o700)
        self.roots = {key: base / key for key in evidence.ROOT_KEYS}
        for root in self.roots.values():
            root.mkdir(mode=0o700)
        self.api = SimpleNamespace(**{name: getattr(task, name) for name in (
            "regular_file", "directory_fd", "file_identity", "read_bytes", "write_new",
            "write_json", "build_environment", "SCOPE", "MAX_FILE", "MAX_JSON", "MAX_LOG",
            "MAX_HASH_BYTES", "MAX_ENTRIES",
        )}, ROOTS=self.roots, check_disk_budget=mock.Mock(),
            tool_paths=lambda roots: {"sdk_clang": roots["ue"] / evidence.SDK / "bin/clang++"})
        self.tool = self.roots["ue"] / evidence.SDK / "bin/clang++"
        put(self.tool, COMPILER)
        self.tool.chmod(0o700)
        for key in (*TUS, *HEADERS, *VULKAN, *OTHER):
            put(self.local(key), "// synthetic fixed fixture " + key[1] + "\n")
        for relative in (evidence.LIBCXX, evidence.LIBCXX + "/c++/v1", evidence.SDK):
            (self.roots["ue"] / relative).mkdir(parents=True, exist_ok=True)
        self.definitions = ("carla", TARGET + "/Definitions.Fixture.h")
        self.shared_definitions = ("carla", TARGET + "/SharedDefinitions.Fixture.h")
        put(self.local(self.definitions), '#pragma once\n#include "' +
            str(self.local(self.shared_definitions)) + '"\n#define UE_MODULE_NAME "Fixture"\n')
        put(self.local(self.shared_definitions), "#pragma once\n" + "".join(
            "#define " + key + " 1\n" for key in MACROS))
        self.shared = ("carla", TARGET + "/Fixture.Shared.rsp")
        put(self.local(self.shared), evidence._quote([
            "-c", "-pipe", "-I" + str(self.roots["ue"] / "Engine/Source"),
            "-isystem" + str(self.roots["ue"] / evidence.LIBCXX),
            "-isystem" + str(self.roots["ue"] / evidence.LIBCXX / "c++/v1"),
        ]))
        self.responses = []
        for index, key in enumerate(TUS):
            response = ("carla", TARGET + f"/Fixture{index}.cpp.o.rsp")
            self.responses.append(response)
            put(self.local(response), evidence._quote(self.arguments(key, index)))
        self.effective = {key: task.file_identity(self.local(key))
                          for key in (*TUS, *HEADERS, *OTHER)}
        self.vulkan = {key: task.file_identity(self.local(key)) for key in VULKAN}
        self.profile = SimpleNamespace(
            PROFILE="ue-gbh-compile-only-20261205", SELECTED_TUS=TUS,
            EXPECTED_MACROS=MACROS, effective_identities=lambda catalog: self.effective,
            vulkan_identities=lambda catalog: self.vulkan,
        )
        self.spec = {
            "headers": [str(self.local(key)) for key in (*HEADERS, *VULKAN)],
            "forced": [str(self.local(self.definitions)), str(self.local(self.shared_definitions))],
            "macros": MACROS, "rsp": str(self.local(self.responses[0])),
        }
        self.save_spec()
        self.refresh()
        self.before = copy.deepcopy(self.after)

    def local(self, key):
        return self.roots[key[0]] / key[1]

    def arguments(self, source, index=0):
        return [
            "-c", "-Wall", "-Werror", "-Wno-error=shadow", "-O3", "-fno-exceptions",
            "-frtti", "-nostdinc++", "--driver-mode=g++", "-target",
            "aarch64-unknown-linux-gnueabi", "--sysroot=../" +
            evidence.SDK.removeprefix("Engine/"), "@" + str(self.local(self.shared)),
            "-include", str(self.local(self.definitions)), "-x", "c++", "-std=c++20",
            "-fpch-validate-input-files-content", str(self.local(source)), "-MD",
            "-MF" + str(self.roots["carla"] / TARGET / f"Fixture{index}.cpp.d"),
            "-o", str(self.roots["carla"] / TARGET / f"Fixture{index}.cpp.o"),
        ]

    def refresh(self):
        self.after = {key: task.file_identity(self.local(key)) for key in
                      (*TUS, *HEADERS, *VULKAN, *OTHER, self.definitions,
                       self.shared_definitions, self.shared,
                       ("ue", evidence.SDK + "/bin/clang++"), *self.responses)}
        for response in self.responses:
            tokens = evidence._tokens(self.local(response).read_bytes())
            if "-MD" not in tokens or "-o" not in tokens:
                continue
            source = tokens[tokens.index("-MD") - 1]
            output = tokens[tokens.index("-o") + 1]
            dependency = next(value[3:] for value in tokens if value.startswith("-MF"))
            headers = self.spec["headers"] + self.spec["forced"]
            if "c++-header" in tokens:
                headers += [self.spec["pch_header"]]
            if "-include-pch" in tokens:
                headers += [tokens[tokens.index("-include-pch") + 1]]
            def escape(value):
                return value.replace("\\", "\\\\").replace(" ", "\\ ").replace("#", "\\#")
            put(Path(dependency), escape(output) + ": " + " ".join(
                escape(value) for value in [source, *headers]) + "\n")
            for root, path in self.roots.items():
                if Path(dependency).is_relative_to(path):
                    key = root, Path(dependency).relative_to(path).as_posix()
                    self.after[key] = task.file_identity(Path(dependency))
        for key in getattr(self, "pch_inputs", ()):
            self.after[key] = task.file_identity(self.local(key))

    def save_spec(self, **updates):
        self.spec.update(updates)
        put(self.tool.with_name("fixture.json"), json.dumps(self.spec))

    def rewrite(self, index, tokens):
        put(self.local(self.responses[index]), evidence._quote(tokens))
        self.refresh()

    def collect(self, seconds=20, image_builtins=None):
        with mock.patch.object(evidence, "_profile", return_value=self.profile):
            return evidence.collect_selected_evidence(
                self.roots, self.output, self.before, self.after,
                deadline=time.monotonic() + seconds, initial_free=1024 * evidence.GIB,
                task_api=self.api, catalog={}, image_builtins=image_builtins)

    def validate(self, descriptor, roots=None, image_builtins=None):
        with mock.patch.object(evidence, "_profile", return_value=self.profile), \
                mock.patch.object(evidence.subprocess, "Popen", side_effect=AssertionError(
                    "host must never execute a compiler")):
            return evidence.validate_selected_evidence(
                self.output, roots or self.roots, descriptor, self.before, self.after,
                task_api=self.api, catalog={}, image_builtins=image_builtins)

    def add_pch(self):
        pch = ("carla", TARGET + "/SharedPCH.Engine.Cpp20.h.gch")
        wrapper = ("carla", TARGET + "/SharedPCH.Engine.Cpp20.h")
        producer = ("carla", pch[1] + ".rsp")
        header = ("ue", "Engine/Source/Runtime/Engine/Public/EngineSharedPCH.h")
        put(self.local(pch), b"CPCH synthetic original PCH")
        put(self.local(header), "// synthetic PCH source header\n")
        put(self.local(wrapper), '#include "' + str(self.local(self.shared_definitions)) +
            '"\n#include "Runtime/Engine/Public/EngineSharedPCH.h"\n')
        args = self.arguments(wrapper, 99)
        args[args.index("c++")] = "c++-header"
        args[-1] = str(self.local(pch))
        put(self.local(producer), evidence._quote(args))
        for index, response in enumerate(self.responses):
            put(self.local(response), evidence._quote([
                "-include-pch", str(self.local(pch)), *self.arguments(TUS[index], index)]))
        self.responses.append(producer)
        self.pch_inputs = (pch, wrapper, header)
        self.save_spec(pch_header=str(self.local(header)), hide_pch=True)
        self.refresh()
        return pch, wrapper, producer

    def add_unselected(self):
        source = ("ue", "Engine/Source/Runtime/Unselected.cpp")
        header = ("ue", "Engine/Source/Runtime/Unselected.h")
        response = ("carla", TARGET + "/Unselected.cpp.o.rsp")
        put(self.local(source), '#include "Unselected.h"\n')
        put(self.local(header), "// unselected dependency\n")
        put(self.local(response), evidence._quote(self.arguments(source, 8)))
        self.responses.append(response)
        self.refresh()
        for key in (source, header):
            self.after[key] = task.file_identity(self.local(key))
        tokens = evidence._tokens(self.local(response).read_bytes())
        dependency = Path(next(token[3:] for token in tokens if token.startswith("-MF")))
        put(dependency, dependency.read_text().rstrip() + " " +
            str(self.local(header)).replace(" ", "\\ ") + "\n")
        key = "carla", dependency.relative_to(self.roots["carla"]).as_posix()
        self.after[key] = task.file_identity(dependency)
        return source, header

    @contextmanager
    def builtin_fixture(self):
        actual = self.base / "image-source"
        actual.mkdir()
        image_path = str(evidence.BUILTIN_ROOT / "stddef.h")
        put(actual / "stddef.h", "// synthetic sealed builtin\n")
        files = {image_path: task.file_identity(actual / "stddef.h")}
        manifest = (json.dumps({"path": image_path, **files[image_path]}, sort_keys=True)
                    + "\n").encode()
        seal = {
            "image_id": evidence.IMAGE_ID, "root": str(evidence.BUILTIN_ROOT),
            "manifest": {"bytes": len(manifest), "sha256": hashlib.sha256(manifest).hexdigest()},
            "files": files, "files_root": evidence.BUILTIN_ROOT,
        }
        self.save_spec(headers=[*self.spec["headers"], image_path])
        # The executable only emits the path; guarded I/O is mapped to a private
        # fixture, so no host /usr header is read or changed.
        def mapped(path):
            path = Path(path)
            return actual / path.relative_to(evidence.BUILTIN_ROOT) if path.is_relative_to(
                evidence.BUILTIN_ROOT) else path
        originals = {name: getattr(self.api, name) for name in (
            "directory_fd", "regular_file", "file_identity", "read_bytes")}
        with mock.patch.multiple(self.api, **{
            name: (lambda function: lambda path, *args, **kwargs:
                   function(mapped(path), *args, **kwargs))(function)
            for name, function in originals.items()
        }):
            self.refresh()
            yield seal, actual

    def reseal(self, descriptor, mutate):
        value = json.loads((self.output / descriptor["path"]).read_bytes())
        mutate(value)
        put(self.output / descriptor["path"], json.dumps(value))
        return {"path": descriptor["path"],
                **task.file_identity(self.output / descriptor["path"])}


class ProcessGroupSafetyTest(unittest.TestCase):
    def test_unsafe_pids_never_reach_the_signal_syscall_or_coerce(self):
        class IntegerPID(int):
            pass

        pid_mock = mock.MagicMock()
        for pid in (None, False, True, -10, -1, 0, 1, "42", 42.0, IntegerPID(42), pid_mock):
            with self.subTest(pid=repr(pid)), mock.patch.object(evidence.os, "killpg") as kill:
                with self.assertRaisesRegex(ValueError, "unsafe process group PID"):
                    evidence._kill_group(SimpleNamespace(pid=pid))
                kill.assert_not_called()
        pid_mock.__index__.assert_not_called()

    def test_caller_process_group_and_session_never_receive_a_signal(self):
        with mock.patch.object(evidence.os, "getpid", return_value=41), \
                mock.patch.object(evidence.os, "getpgrp", return_value=42), \
                mock.patch.object(evidence.os, "getsid", return_value=43), \
                mock.patch.object(evidence.os, "killpg") as kill:
            for pid in (41, 42, 43):
                with self.subTest(pid=pid), self.assertRaisesRegex(ValueError, "caller"):
                    evidence._kill_group(SimpleNamespace(pid=pid))
            kill.assert_not_called()

    def test_owned_group_cleanup_handles_exit_but_surfaces_permission_errors(self):
        process = SimpleNamespace(pid=44)
        with mock.patch.object(evidence.os, "getpid", return_value=41), \
                mock.patch.object(evidence.os, "getpgrp", return_value=42), \
                mock.patch.object(evidence.os, "getsid", return_value=43), \
                mock.patch.object(evidence.os, "killpg") as kill:
            evidence._kill_group(process)
            kill.assert_called_once_with(44, signal.SIGKILL)
            kill.reset_mock()
            kill.side_effect = ProcessLookupError
            evidence._kill_group(process)
            kill.assert_called_once_with(44, signal.SIGKILL)
            kill.side_effect = PermissionError
            with self.assertRaises(PermissionError):
                evidence._kill_group(process)


class SelectedEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="selected fixture ")
        self.fixture = Fixture(Path(self.temporary.name))

    def tearDown(self):
        self.temporary.cleanup()

    def rejected(self, pattern, **kwargs):
        with self.assertRaisesRegex((ValueError, OSError), pattern):
            self.fixture.collect(**kwargs)
        self.assertFalse((self.fixture.output / "selected/compile-evidence.json").exists())

    def test_mocked_process_on_pipe_error_never_sends_a_signal(self):
        with mock.patch.object(evidence.subprocess, "Popen") as launched, \
                mock.patch.object(evidence.selectors.DefaultSelector, "register",
                                  side_effect=OSError("synthetic pipe failure")), \
                mock.patch.object(evidence.os, "killpg") as kill:
            self.rejected("refusing unsafe process group PID")
            launched.assert_called_once()
            kill.assert_not_called()
            launched.return_value.pid.__index__.assert_not_called()

    def test_valid_real_format_protocol_and_host_mapping(self):
        fixture = self.fixture
        descriptor = fixture.collect()
        value = fixture.validate(descriptor)
        self.assertEqual(len(value["actions"]), 6)
        self.assertEqual(len(value["tus"]), 6)
        self.assertEqual(len(value["macro_scan"]), 6)
        self.assertEqual(value["source_to_binary"], "UNKNOWN")
        self.assertIs(value["full_action_binding"], False)
        self.assertEqual(value["thread_start_linkage"], "UNPROVEN")
        self.assertEqual(value["actions"][0]["macros"]["libcxx"]["_LIBCPP_ABI_VERSION"], "1")
        mapped = {}
        for key, source in fixture.roots.items():
            mapped[key] = fixture.base / ("host-" + key)
            shutil.copytree(source, mapped[key])
        self.assertEqual(fixture.validate(descriptor, mapped), value)

    def test_import_with_isolated_python_and_missing_adjacent_profile(self):
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", "-c",
             "import importlib.util; s=importlib.util.spec_from_file_location('e', " +
             repr(str(ROOT / "scripts/carla/ue_compile_evidence.py")) +
             "); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)"],
            capture_output=True, timeout=5, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unity_deduplicates_six_tus_to_one_compile(self):
        fixture = self.fixture
        unity = ("carla", TARGET + "/Module.Fixture.1.cpp")
        put(fixture.local(unity), "// Generated unity\n" + "".join(
            '#include "' + str(fixture.local(key)) + '"\n' for key in TUS))
        fixture.responses = fixture.responses[:1]
        fixture.rewrite(0, fixture.arguments(unity))
        fixture.after[unity] = task.file_identity(fixture.local(unity))
        value = fixture.validate(fixture.collect())
        self.assertEqual(len(value["actions"]), 1)
        self.assertEqual(len(value["actions"][0]["runs"]), 3)
        self.assertEqual({row["action"] for row in value["tus"]}, {0})

    def test_gnu_quoting_round_trip_spaces_quotes_and_defines(self):
        tokens = ['-I/a path', '-DNAME="a string"', "single'quote", r"back\slash"]
        self.assertEqual(evidence._tokens(evidence._quote(tokens)), tokens)
        self.assertEqual(evidence._tokens(b'-I"/a path"\n-DNAME=\'"a string"\''), tokens[:2])
        for data in (b'"unterminated', b"-I$HOME", b"-I`id`", b"a\0b",
                     b'"back\\ space"', b"'back\\slash'"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                evidence._tokens(data)

    def test_forced_header_propagates_all_five_macros(self):
        value = self.fixture.validate(self.fixture.collect())
        self.assertEqual(value["macro_scan"][0]["macros"], MACROS)
        self.assertEqual(len(value["macro_scan"][0]["forced"]), 2)

    def test_conflict_in_transitive_forced_definitions(self):
        fixture = self.fixture
        text = fixture.local(fixture.shared_definitions).read_text()
        put(fixture.local(fixture.shared_definitions),
            text.replace("CARLA_RHI_PARENT_ADMISSION 1", "CARLA_RHI_PARENT_ADMISSION 0"))
        fixture.refresh()
        self.rejected("conflicting target macro")

    def test_conflict_in_unselected_target_response(self):
        fixture = self.fixture
        source = ("ue", "Engine/Source/Runtime/Unselected.cpp")
        put(fixture.local(source), "// synthetic source\n")
        extra = ("carla", TARGET + "/Unselected.cpp.o.rsp")
        put(fixture.local(extra), evidence._quote(
            ["-DCARLA_VULKAN_OWNER_ADAPTER=0", *fixture.arguments(source, 8)]))
        fixture.responses.append(extra)
        fixture.refresh()
        fixture.after[source] = task.file_identity(fixture.local(source))
        self.rejected("conflicting target macro")

    def test_unselected_spliced_commented_defines_and_undefs_are_rejected(self):
        fixture = self.fixture
        keys = fixture.add_unselected()
        originals = {key: fixture.local(key).read_bytes() for key in keys}
        spellings = (
            "#def\\\nine CARLA_RHI_PARENT_ADMISSION 0\n",
            "#define /**/ CARLA_RHI_PARENT_ADMISSION 0\n",
            "#un\\\ndef CARLA_RHI_PARENT_ADMISSION\n",
            "#undef /**/ CARLA_RHI_PARENT_ADMISSION\n",
            "#/**/define CARLA_RHI_PARENT_ADMISS\\\nION 0\n",
            "#define /\\\n**/ CARLA_RHI_PARENT_ADMISSION \\\n0\n",
            "#define /* comment\nacross lines */ CARLA_RHI_PARENT_ADMISSION 0\n",
            "#define CARLA_RHI_PARENT_ADMISSION 0 /* trailing comment */\n",
            "%:define CARLA_RHI_PARENT_ADMISSION 0\n",
            "\ufeff#define CARLA_RHI_PARENT_ADMISSION 0\n",
        )
        for key in keys:
            for spelling in spellings:
                with self.subTest(key=key, spelling=spelling):
                    try:
                        put(fixture.local(key), spelling)
                        fixture.after[key] = task.file_identity(fixture.local(key))
                        with mock.patch.object(
                                evidence.subprocess, "Popen",
                                side_effect=AssertionError(
                                    "rejected inputs must not start a compiler")
                        ) as launched:
                            self.rejected("conflicting/conditional target macro")
                        launched.assert_not_called()
                    finally:
                        shutil.rmtree(fixture.output / "selected", ignore_errors=True)
                        put(fixture.local(key), originals[key])
                        fixture.after[key] = task.file_identity(fixture.local(key))

    def test_host_reconstructs_unselected_directive_normalization(self):
        fixture = self.fixture
        keys = fixture.add_unselected()
        descriptor = fixture.collect()
        value = fixture.validate(descriptor)
        self.assertEqual(len(value["macro_scan"]), 7)
        proof = (fixture.output / descriptor["path"]).read_bytes()
        spellings = ("#def\\\nine CARLA_RHI_PARENT_ADMISSION 0\n",
                     "#define /**/ CARLA_RHI_PARENT_ADMISSION 0\n",
                     "#define /* comment\nacross lines */ CARLA_RHI_PARENT_ADMISSION 0\n",
                     "#un\\\ndef /**/ CARLA_RHI_PARENT_ADMISSION\n")
        for key in keys:
            original = fixture.local(key).read_bytes()
            for spelling in spellings:
                with self.subTest(key=key, spelling=spelling):
                    put(fixture.local(key), spelling)
                    current = task.file_identity(fixture.local(key))
                    fixture.after[key] = current
                    put(fixture.output / descriptor["path"], proof)
                    def reseal_input(data):
                        row = next(row for row in data["files"]
                                   if (row["root"], row["path"]) == key)
                        row.update(current)
                        self.assertIsNone(row["retained"])
                    altered = fixture.reseal(descriptor, reseal_input)
                    with self.assertRaisesRegex(ValueError, "conflicting/conditional target macro"):
                        fixture.validate(altered)
            put(fixture.local(key), original)
            fixture.after[key] = task.file_identity(fixture.local(key))

    def test_normalized_directives_preserve_inactive_and_unknown_conditions(self):
        fixture = self.fixture
        source, header = fixture.add_unselected()
        protected = "CARLA_RHI_PARENT_ADMISSION"
        text = (
            f"#if\\\nndef /**/ {protected}\n#define /**/ {protected} 0\n"
            f"#un\\\ndef /**/ {protected}\n#endif\n"
            f"// a continued comment \\\n#define {protected} 0\n"
            f"/* #ifndef {protected}\n#define {protected} 0\n*/\n"
            f'const char *text = "/* #undef {protected}";\n'
            f'const char *raw = R"tag(\n#ifndef {protected}\n'
            f"#undef {protected}\n)tag\";\n"
            f"#define /**/ {protected} /* value */ 1 // still enabled\n"
        )
        put(fixture.local(header), text)
        fixture.after[header] = task.file_identity(fixture.local(header))
        descriptor = fixture.collect()
        self.assertEqual(len(fixture.validate(descriptor)["macro_scan"]), 7)
        for text in (
            f"#if UNKNOWN_SWITCH\n#def\\\nine /**/ {protected} 0\n#endif\n",
            f"#ifdef UNKNOWN_SWITCH\n#undef /**/ {protected}\n#endif\n",
            f"#ifndef {protected}\n#else /**/\n#un\\\ndef {protected}\n#endif\n",
            f"#ifndef {protected}\n#elifdef /**/ {protected}\n"
            f"#define /**/ {protected} 0\n#endif\n",
            f"/*\n#ifndef {protected}\n*/\n#define /**/ {protected} 0\n",
            f'const char *raw = R"tag(\n#ifndef {protected}\n)tag";\n'
            f"#define /**/ {protected} 0\n",
        ):
            with self.subTest(text=text):
                shutil.rmtree(fixture.output / "selected")
                put(fixture.local(header), text)
                fixture.after[header] = task.file_identity(fixture.local(header))
                self.rejected("conflicting/conditional target macro")

    def test_directive_normalization_has_explicit_bounds(self):
        fixture = self.fixture
        _, header = fixture.add_unselected()
        for text, patches, diagnostic in (
            ("#define CARLA_\\\nRHI_PARENT_ADMISSION 0\n",
             {"MAX_LINE": 32}, "logical line bound"),
            ("#define FIRST /*\n*/ SECOND /*\n*/ THIRD\n",
             {"MAX_LINE": 24}, "logical line bound"),
            ("/* unclosed\n#define CARLA_RHI_PARENT_ADMISSION 0\n",
             {}, "unterminated continuation/comment/raw"),
            ("#define \\\t\n CARLA_RHI_PARENT_ADMISSION 0\n",
             {}, "unsupported spaced continuation"),
            ("// first\r#define CARLA_RHI_PARENT_ADMISSION 0\n", {}, "bare CR"),
            ('const char *raw = R"tag(content\\\n)tag";\n',
             {}, "unsupported spliced raw literal"),
        ):
            with self.subTest(diagnostic=diagnostic):
                put(fixture.local(header), text)
                fixture.after[header] = task.file_identity(fixture.local(header))
                with mock.patch.multiple(evidence, **patches) if patches else nullcontext():
                    # Exercise just this dependency, so a small logical-line
                    # ceiling cannot first reject an unrelated long rsp/dependency.
                    with mock.patch.object(evidence, "_profile", return_value=fixture.profile):
                        context = evidence.Context(fixture.roots, fixture.output, fixture.before,
                                                   fixture.after, fixture.api, {})
                    with self.assertRaisesRegex(ValueError, diagnostic):
                        evidence._scan_dependency_macros(context, header)

    def test_directive_physical_line_and_conditional_depth_bounds(self):
        fixture = self.fixture
        _, header = fixture.add_unselected()
        for text, limit, diagnostic in (
            ("// first\n// second\n// third\n", 2, "physical line count bound"),
            ("#ifdef UNKNOWN\n" * 257 + "#endif\n" * 257,
             task.MAX_ENTRIES, "conditional depth bound"),
        ):
            with self.subTest(diagnostic=diagnostic):
                put(fixture.local(header), text)
                fixture.after[header] = task.file_identity(fixture.local(header))
                with mock.patch.object(evidence, "_profile", return_value=fixture.profile):
                    context = evidence.Context(fixture.roots, fixture.output, fixture.before,
                                               fixture.after, fixture.api, {})
                with mock.patch.object(fixture.api, "MAX_ENTRIES", limit):
                    with self.assertRaisesRegex(ValueError, diagnostic):
                        evidence._scan_dependency_macros(context, header)

    def test_duplicate_and_undefined_target_macros(self):
        for flag in ("-UCARLA_RHI_PARENT_ADMISSION", "-DCARLA_RHI_PARENT_ADMISSION=0",
                     "-DCARLA_RHI_PARENT_ADMISSION=1\n-DCARLA_RHI_PARENT_ADMISSION=1"):
            with self.subTest(flag=flag):
                tokens = self.fixture.arguments(TUS[0])
                self.fixture.rewrite(0, flag.splitlines() + tokens)
                if (self.fixture.output / "selected").exists():
                    shutil.rmtree(self.fixture.output / "selected")
                self.rejected("target macro")

    def test_opaque_consumed_pch_is_incomplete_and_preserves_inputs(self):
        fixture = self.fixture
        pch = ("carla", TARGET + "/SharedPCH.Engine.Cpp20.h.gch")
        wrapper = ("carla", TARGET + "/SharedPCH.Engine.Cpp20.h")
        producer = ("carla", pch[1] + ".rsp")
        put(fixture.local(pch), b"synthetic opaque PCH")
        put(fixture.local(wrapper), '#include "' + str(fixture.local(fixture.definitions)) + '"\n')
        args = fixture.arguments(wrapper)
        args[args.index("c++")] = "c++-header"
        args[-1] = str(fixture.local(pch))
        put(fixture.local(producer), evidence._quote(args))
        fixture.rewrite(0, ["-include-pch", str(fixture.local(pch)), *fixture.arguments(TUS[0])])
        for key in (pch, wrapper, producer):
            fixture.after[key] = task.file_identity(fixture.local(key))
        self.rejected("PCH_PROVENANCE_INCOMPLETE")
        self.assertTrue(list((fixture.output / "selected").glob("input-*.txt")))

    def test_executed_pch_producer_substitution_and_hidden_include_provenance(self):
        fixture = self.fixture
        fixture.add_pch()
        descriptor = fixture.collect()
        value = fixture.validate(descriptor)
        self.assertEqual(len(value["pch_actions"]), 1)
        self.assertEqual(value["ubt_pch_provenance"], "UNKNOWN")
        self.assertEqual(value["selected_replay_pch_provenance"], "EXECUTED_PRODUCER")
        producer = value["pch_actions"][0]
        for action in value["actions"]:
            self.assertEqual(action["pch"][0]["derived"], producer["derived_pch"])
            self.assertEqual(action["pch"][0]["producer"], 0)
            self.assertGreater(len(action["effective_include_order"]), len(action["include_order"]))
            derived = (fixture.output / value["files"][action["runs"][0]["response"]]["path"]
                       ).read_text()
            self.assertIn("producer-00-compile.gch", derived)
            self.assertIn("SharedPCH.Engine.Cpp20.h.gch", " ".join(action["original_argv"]))

    def test_pch_missing_recursive_and_ambiguous_producer(self):
        fixture = self.fixture
        pch, wrapper, producer = fixture.add_pch()
        saved = copy.deepcopy(fixture.after)
        fixture.after.pop(producer)
        self.rejected("PCH_PROVENANCE_INCOMPLETE")
        shutil.rmtree(fixture.output / "selected")
        fixture.after = saved
        tokens = evidence._tokens(fixture.local(producer).read_bytes())
        put(fixture.local(producer), evidence._quote([
            "-include-pch", str(fixture.local(pch)), *tokens]))
        fixture.refresh()
        self.rejected("recursive PCH")
        shutil.rmtree(fixture.output / "selected")
        put(fixture.local(producer), evidence._quote(tokens))
        duplicate = ("carla", TARGET + "/Other.pch.rsp")
        put(fixture.local(duplicate), evidence._quote(tokens))
        fixture.responses.append(duplicate)
        fixture.refresh()
        self.rejected("ambiguous producer")

    def test_pch_dependency_conflict_missing_dependency_and_bad_format(self):
        fixture = self.fixture
        pch, wrapper, producer = fixture.add_pch()
        header = fixture.local(fixture.pch_inputs[-1])
        put(header, "#define CARLA_VULKAN_OWNER_ADAPTER 0\n")
        fixture.refresh()
        self.rejected("target macro in actual dependency")
        shutil.rmtree(fixture.output / "selected")
        put(header, "// synthetic PCH header\n")
        fixture.refresh()
        args = evidence._tokens(fixture.local(producer).read_bytes())
        dependency = next(token[3:] for token in args if token.startswith("-MF"))
        key = ("carla", Path(dependency).relative_to(fixture.roots["carla"]).as_posix())
        fixture.after.pop(key)
        self.rejected("input absent from after inventory")
        shutil.rmtree(fixture.output / "selected")
        fixture.refresh()
        fixture.save_spec(mode="bad-pch")
        self.rejected("unknown derived clang PCH format")

    def test_pch_host_rejects_forged_substitution_and_mutation(self):
        fixture = self.fixture
        pch, wrapper, producer = fixture.add_pch()
        descriptor = fixture.collect()
        value = fixture.validate(descriptor)
        path = fixture.output / value["files"][value["pch_actions"][0]["derived_pch"]]["path"]
        original = path.read_bytes()
        put(path, original + b"changed")
        with self.assertRaisesRegex(ValueError, "identity"):
            fixture.validate(descriptor)
        put(path, original)
        for mutate in (
            lambda data: data["actions"][0]["pch"][0].update(derived=0),
            lambda data: data["pch_actions"][0].update(original_pch=0),
            lambda data: data.update(ubt_pch_provenance="PROVEN"),
            lambda data: data["actions"][0].update(effective_include_order=[]),
        ):
            raw = (fixture.output / descriptor["path"]).read_bytes()
            altered = fixture.reseal(descriptor, mutate)
            with self.assertRaises(ValueError):
                fixture.validate(altered)
            put(fixture.output / descriptor["path"], raw)

    def test_pch_producer_nonzero_and_macro0_are_failures(self):
        fixture = self.fixture
        fixture.add_pch()
        fixture.save_spec(mode="exit")
        self.rejected("SELECTED_PROCESS_EXIT")
        raw = json.loads((fixture.output / "selected/producer-00-compile-exit.json").read_bytes())
        self.assertEqual(raw, {"kind": "compile", "exit": 7})
        shutil.rmtree(fixture.output / "selected")
        fixture.save_spec(mode="macro0")
        self.rejected("effective target macros")

    def test_dependency_only_sysroot_spelling(self):
        fixture = self.fixture
        relative = "usr/include/synthetic.h"
        key = ("ue", evidence.SDK + "/" + relative)
        put(fixture.local(key), "// synthetic sysroot header\n")
        fixture.refresh()
        response = evidence._tokens(fixture.local(fixture.responses[0]).read_bytes())
        dependency = Path(next(token[3:] for token in response if token.startswith("-MF")))
        spelling = "../" + evidence.SDK.removeprefix("Engine/") + "/" + relative
        put(dependency, dependency.read_text().rstrip() + " " + spelling + "\n")
        dep_key = ("carla", dependency.relative_to(fixture.roots["carla"]).as_posix())
        fixture.after[dep_key] = task.file_identity(dependency)
        value = fixture.validate(fixture.collect())
        self.assertIn(key, {(row["root"], row["path"]) for row in value["files"]})
        # The same relative spelling is not a source/command escape allowance.
        with mock.patch.object(evidence, "_profile", return_value=fixture.profile):
            context = evidence.Context(fixture.roots, fixture.output, fixture.before,
                                       fixture.after, fixture.api, {})
        with self.assertRaisesRegex(ValueError, "traversal"):
            context.address(spelling)
        for value in (spelling + "/../evil", spelling + "//evil",
                      "../Extras/ThirdPartyNotUE/SDKs/elsewhere/evil"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                context.address(value, dependency=True)

    def test_independent_image_builtin_seal_and_host_copies(self):
        fixture = self.fixture
        with fixture.builtin_fixture() as (seal, image_source):
            descriptor = fixture.collect(image_builtins=seal)
            value = fixture.validate(descriptor, image_builtins=seal)
            self.assertNotIn("files_root", value["image_builtins"])
            mapped = {}
            for key, path in fixture.roots.items():
                mapped[key] = fixture.base / ("host-" + key)
                shutil.copytree(path, mapped[key])
            copied = fixture.output.parent / "input/image-builtins"
            shutil.copytree(image_source, copied)
            host_seal = {**seal, "files_root": copied}
            self.assertEqual(fixture.validate(descriptor, mapped, host_seal), value)
            put(copied / "stddef.h", "mutated host builtin\n")
            with self.assertRaisesRegex(ValueError, "builtin dependency"):
                fixture.validate(descriptor, mapped, host_seal)

    def test_unsealed_builtin_and_wrong_image_seal_fail(self):
        fixture = self.fixture
        with fixture.builtin_fixture() as (seal, _):
            self.rejected("unsealed image builtin")
            shutil.rmtree(fixture.output / "selected")
            for field, value in (("image_id", "wrong"), ("root", "/usr/include"),
                                 ("files_root", fixture.base / "image-source")):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    fixture.collect(image_builtins={**seal, field: value})

    def test_macro0_actual_preprocessor_fails(self):
        self.fixture.save_spec(mode="macro0")
        self.rejected("effective target macros")

    def test_missing_tu(self):
        fixture = self.fixture
        fixture.after.pop(fixture.responses[-1])
        self.rejected("missing selected TU")

    def test_missing_fixed_header(self):
        fixture = self.fixture
        fixture.after.pop(HEADERS[0])
        self.rejected("fixed effective before/after")

    def test_actual_include_and_dependency_proof_required(self):
        for mode, diagnostic in (
            ("missing-header", "missing canonical"), ("no-includes", "missing actual -H"),
            ("no-markers", "line provenance"), ("missing-source", "dependency closure"),
            ("external-header", "external command"), ("no-vk", "VK_NO_PROTOTYPES"),
            ("exceptions", "exception flags"),
        ):
            with self.subTest(mode=mode):
                if (self.fixture.output / "selected").exists():
                    shutil.rmtree(self.fixture.output / "selected")
                self.fixture.save_spec(mode=mode)
                self.rejected(diagnostic)

    def test_header_shadowing(self):
        shadow = self.fixture.roots["ue"] / "Engine/Source/Wrong/carla_parent_admission.h"
        put(shadow, "// shadow\n")
        self.fixture.save_spec(mode="shadow", shadow=str(shadow))
        self.rejected("canonical header shadowed")

    def test_plugins_config_and_action_injections(self):
        for option in ("-fplugin=/tmp/plugin.so", "--config=/tmp/clang.cfg", "-Xclang",
                       "-cc1", "-B/tmp/tools", "-save-temps", "-MJ/tmp/extra",
                       "-fmodules", "-wrapper", "-Wl,--plugin=evil", "-E"):
            with self.subTest(option=option):
                if (self.fixture.output / "selected").exists():
                    shutil.rmtree(self.fixture.output / "selected")
                self.fixture.rewrite(0, [option, *self.fixture.arguments(TUS[0])])
                self.rejected("unsupported compiler option")

    def test_nested_duplicate_escaped_and_unknown_response(self):
        fixture = self.fixture
        for tokens, diagnostic in (
            (["@" + str(fixture.local(fixture.shared))] + fixture.arguments(TUS[0]),
             "duplicate response"),
            (["@/tmp/outside.Shared.rsp"] + fixture.arguments(TUS[0]), "external command"),
            (["@../escape.Shared.rsp"] + fixture.arguments(TUS[0]), "traversal"),
            (fixture.arguments(TUS[0]) + [str(fixture.local(TUS[1]))], "duplicate source"),
            (fixture.arguments(TUS[0]) + ["-o", str(fixture.roots["carla"] / TARGET / "dup.o")],
             "duplicate object"),
        ):
            with self.subTest(diagnostic=diagnostic):
                if (fixture.output / "selected").exists():
                    shutil.rmtree(fixture.output / "selected")
                fixture.rewrite(0, tokens)
                self.rejected(diagnostic)
        shutil.rmtree(fixture.output / "selected")
        fixture.rewrite(0, fixture.arguments(TUS[0]))
        put(fixture.local(fixture.shared), b"@/tmp/nested.Shared.rsp")
        fixture.refresh()
        self.rejected("nested response")

    def test_unknown_rsp_and_duplicate_selected_tu(self):
        fixture = self.fixture
        extra = ("carla", TARGET + "/Unknown.response")
        put(fixture.local(extra), b"-c")
        fixture.after[extra] = task.file_identity(fixture.local(extra))
        self.rejected("unknown target response")
        shutil.rmtree(fixture.output / "selected")
        fixture.after.pop(extra)
        duplicate = ("carla", TARGET + "/Duplicate.cpp.o.rsp")
        put(fixture.local(duplicate), evidence._quote(fixture.arguments(TUS[0], 8)))
        fixture.responses.append(duplicate)
        fixture.refresh()
        self.rejected("duplicate selected TU")

    def test_symlink_rsp_and_external_source(self):
        fixture = self.fixture
        source = fixture.local(fixture.responses[0])
        other = fixture.base / "other.rsp"
        source.rename(other)
        source.symlink_to(other)
        self.rejected("regular file")
        shutil.rmtree(fixture.output / "selected")
        source.unlink()
        other.rename(source)
        tokens = fixture.arguments(TUS[0])
        tokens[tokens.index(str(fixture.local(TUS[0])))] = "/tmp/external.cpp"
        fixture.rewrite(0, tokens)
        self.rejected("external command")

    def test_no_action_does_not_pass(self):
        self.fixture.after = {key: value for key, value in self.fixture.after.items()
                              if key not in self.fixture.responses}
        self.rejected("NO_ACTION")

    def test_nonzero_and_signal_preserve_raw_exit(self):
        for mode, code in (("exit", 7), ("signal", -signal.SIGTERM)):
            with self.subTest(mode=mode):
                if (self.fixture.output / "selected").exists():
                    shutil.rmtree(self.fixture.output / "selected")
                self.fixture.save_spec(mode=mode)
                self.rejected("SELECTED_PROCESS_EXIT")
                value = json.loads((self.fixture.output /
                                    "selected/action-00-compile-exit.json").read_bytes())
                self.assertEqual(value["exit"], code)

    def test_shared_deadline_and_log_and_file_bounds(self):
        fixture = self.fixture
        fixture.save_spec(mode="timeout")
        started = time.monotonic()
        self.rejected("SELECTED_TIMEOUT", seconds=0.3)
        self.assertLess(time.monotonic() - started, 3)
        shutil.rmtree(fixture.output / "selected")
        fixture.save_spec(mode="log")
        fixture.api.MAX_LOG = 1024
        self.rejected("SELECTED_LOG_LIMIT")
        self.assertLessEqual((fixture.output / "selected/action-00-compile.stdout").stat().st_size,
                             1024)
        shutil.rmtree(fixture.output / "selected")
        fixture.save_spec(mode="file")
        fixture.api.MAX_LOG = task.MAX_LOG
        # Keep ordinary snapshot inputs below the test acceptance bound.
        fixture.api.MAX_FILE = 8192
        self.rejected("SELECTED_FILE_LIMIT")
        self.assertLessEqual((fixture.output / "selected/action-00-compile.o").stat().st_size, 8192)

    def test_deadline_is_shared_across_derived_modes(self):
        fixture = self.fixture
        fixture.save_spec(mode="slow")
        started = time.monotonic()
        self.rejected("SELECTED_TIMEOUT", seconds=0.6)
        self.assertLess(time.monotonic() - started, 3)
        failure = json.loads((fixture.output / "selected/compile-incomplete.json").read_bytes())
        self.assertGreaterEqual(failure["started_processes"], 2)
        self.assertLess(failure["started_processes"], 18)

    def test_successful_parent_cannot_leave_live_descendants(self):
        fixture = self.fixture
        pid_path = fixture.base / "child.pid"
        fixture.save_spec(mode="child", child_pid=str(pid_path))
        fixture.collect()
        child = int(pid_path.read_text())
        status = Path(f"/proc/{child}/stat")
        try:
            state = status.read_text().split()[2]
        except FileNotFoundError:
            state = "X"
        self.assertIn(state, ("Z", "X"))

    def test_failure_of_independent_validation_removes_success_seal(self):
        with mock.patch.object(evidence, "_validate_selected_evidence",
                               side_effect=ValueError("independent validation fixture")):
            self.rejected("independent validation")
        failure = json.loads((self.fixture.output / "selected/compile-incomplete.json").read_bytes())
        self.assertEqual(failure["status"], "SELECTED_COMPILE_INCOMPLETE")

    def test_cumulative_derived_output_and_disk_failure(self):
        fixture = self.fixture
        with mock.patch.object(evidence, "DERIVED_BYTES", 1024):
            self.rejected("SELECTED_DERIVED_LIMIT")
        shutil.rmtree(fixture.output / "selected")
        fixture.api.check_disk_budget.side_effect = ValueError("BUILD_RESERVE fixture")
        self.rejected("BUILD_RESERVE")

    def test_partial_cleanup_preserves_existing_exit_before_bulk(self):
        fixture = self.fixture
        fixture.api.MAX_JSON = 128
        with mock.patch.object(evidence, "_profile", return_value=fixture.profile):
            context = evidence.Context(fixture.roots, fixture.output, fixture.before,
                                       fixture.after, fixture.api, {})
        selected = fixture.output / "selected"
        selected.mkdir()
        product, raw_exit = selected / "action-00-compile.o", selected / "action-01-compile-exit.json"
        put(product, b"x" * 250)
        raw = b'{"kind":"compile","exit":7}\n'
        put(raw_exit, raw)
        with mock.patch.object(evidence, "DERIVED_BYTES", 256):
            with self.assertRaisesRegex(ValueError, "SELECTED_DERIVED_LIMIT"):
                evidence._selected_sizes(context)
            evidence._bound_partial(context)
            self.assertEqual(raw_exit.read_bytes(), raw)
            self.assertEqual(product.stat().st_size, 256 - 128 - len(raw))
            self.assertLessEqual(evidence._selected_sizes(context), 256 - 128)

    def test_failure_mutation_gate_absent_and_exact_true_preserve_legacy_cleanup(self):
        for mode in ("absent", "true"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(prefix="selected gate allowed ") as temporary:
                fixture = Fixture(Path(temporary))
                gate = mock.Mock(return_value=True)
                if mode == "true":
                    fixture.api.allow_partial_mutation = gate
                def failed(context):
                    put(context.output / "selected/compile-evidence.json", b"old success-name bytes")
                    put(context.output / "selected/action-00-compile-exit.json", b'{"kind":"compile","exit":7}\n')
                    put(context.output / "selected/bulk.o", bytes(8192))
                    raise ValueError("ORIGINAL_COLLECTION_REJECTION")
                with mock.patch.object(evidence, "_collect", side_effect=failed), \
                        mock.patch.object(evidence, "DERIVED_BYTES", 4096), \
                        self.assertRaisesRegex(ValueError, "ORIGINAL_COLLECTION_REJECTION"):
                    fixture.collect()
                selected = fixture.output / "selected"
                self.assertFalse((selected / "compile-evidence.json").exists())
                self.assertTrue((selected / "compile-incomplete.json").exists())
                self.assertEqual((selected / "action-00-compile-exit.json").read_bytes(),
                                 b'{"kind":"compile","exit":7}\n')
                self.assertLess((selected / "bulk.o").stat().st_size, 8192)
                self.assertEqual(gate.call_count, mode == "true")

    def test_refused_malformed_or_throwing_failure_gate_performs_zero_cleanup_mutation(self):
        class BoolLike:
            def __bool__(self):
                return True
        callbacks = [mock.Mock(return_value=value) for value in (False, 0, 1, None, BoolLike())]
        callbacks += [False, mock.Mock(side_effect=RuntimeError("gate unavailable")),
                      mock.Mock(side_effect=SystemExit("gate exited")), mock.Mock(side_effect=KeyboardInterrupt())]
        for callback in callbacks:
            with self.subTest(callback=callback), tempfile.TemporaryDirectory(prefix="selected gate denied ") as temporary:
                fixture = Fixture(Path(temporary))
                fixture.api.allow_partial_mutation = callback
                original = {"compile-evidence.json": b"old success-name bytes",
                            "action-00-compile-exit.json": b'{"kind":"compile","exit":7}\n',
                            "bulk.o": bytes(8192)}
                def failed(context):
                    for name, data in original.items():
                        put(context.output / "selected" / name, data)
                    raise ValueError("ORIGINAL_COLLECTION_REJECTION")
                with mock.patch.object(evidence, "_collect", side_effect=failed), \
                        mock.patch.object(evidence.os, "unlink") as unlink, \
                        mock.patch.object(evidence.os, "ftruncate") as truncate, \
                        mock.patch.object(evidence, "_bound_partial") as partial, \
                        mock.patch.object(fixture.api, "write_new") as write, \
                        self.assertRaisesRegex(ValueError, "ORIGINAL_COLLECTION_REJECTION.*"
                                               "SELECTED_FAILURE_PARTIAL_MUTATION_DEFERRED.*retention-INCOMPLETE"):
                    fixture.collect()
                unlink.assert_not_called()
                truncate.assert_not_called()
                partial.assert_not_called()
                write.assert_not_called()
                selected = fixture.output / "selected"
                self.assertEqual({path.name: path.read_bytes() for path in selected.iterdir()}, original)
                if callable(callback):
                    callback.assert_called_once_with()

    def test_success_never_evaluates_failure_mutation_gate(self):
        gate = mock.Mock(side_effect=AssertionError("success evaluated a failure gate"))
        self.fixture.api.allow_partial_mutation = gate
        with mock.patch.object(evidence, "_collect", return_value={"synthetic_success": True}):
            self.assertEqual(self.fixture.collect(), {"synthetic_success": True})
        gate.assert_not_called()

    def test_compound_exhaustion_preserves_nonzero_and_signal_with_incomplete_record(self):
        fixture = self.fixture
        fixture.api.MAX_JSON = 512
        real_popen = evidence.subprocess.Popen
        def completed_protocol_child(*args, **kwargs):
            # Only the inert child runs here, with empty pipes and a bounded wait.
            # Finish its immediate exit/signal before testing retention, so a
            # poll-limit kill cannot race the intended signed raw returncode.
            process = real_popen(*args, **kwargs)
            process.wait(timeout=5)
            return process
        for mode, code in (("exhaust-exit", 7), ("exhaust-signal", -signal.SIGTERM)):
            with self.subTest(mode=mode):
                if (fixture.output / "selected").exists():
                    shutil.rmtree(fixture.output / "selected")
                fixture.save_spec(mode=mode, bulk_bytes=65536)
                with mock.patch.object(evidence, "DERIVED_BYTES", 32768), \
                        mock.patch.object(evidence.subprocess, "Popen",
                                          side_effect=completed_protocol_child):
                    self.rejected("SELECTED_DERIVED_LIMIT")
                selected = fixture.output / "selected"
                raw = json.loads((selected / "action-00-compile-exit.json").read_bytes())
                self.assertEqual(raw, {"kind": "compile", "exit": code})
                failure_path = selected / "compile-incomplete.json"
                failure = json.loads(failure_path.read_bytes())
                self.assertEqual(failure["status"], "SELECTED_COMPILE_INCOMPLETE")
                self.assertIn("SELECTED_DERIVED_LIMIT", failure["reason"])
                self.assertEqual(failure["started_processes"], 1)
                self.assertLessEqual(failure_path.stat().st_size, fixture.api.MAX_JSON)
                self.assertLessEqual(sum(path.stat().st_size for path in selected.iterdir()), 32768)
                self.assertLess((selected / "action-00-compile.o").stat().st_size, 65536)

    def test_impossible_metadata_budget_is_explicit_and_nondestructive(self):
        fixture = self.fixture
        fixture.api.MAX_JSON = 128
        with mock.patch.object(evidence, "_profile", return_value=fixture.profile):
            context = evidence.Context(fixture.roots, fixture.output, fixture.before,
                                       fixture.after, fixture.api, {})
        selected = fixture.output / "selected"
        selected.mkdir()
        product, raw_exit = selected / "action-00-compile.o", selected / "action-01-compile-exit.json"
        put(product, b"x" * 250)
        raw = b'{"kind":"compile","exit":7}\n'
        put(raw_exit, raw)
        with mock.patch.object(evidence, "DERIVED_BYTES", 16):
            with self.assertRaisesRegex(ValueError, "SELECTED_METADATA_LIMIT"):
                evidence._bound_partial(context, reserve=0)
            self.assertEqual(raw_exit.read_bytes(), raw)
            self.assertEqual(product.stat().st_size, 0)
            with mock.patch.object(
                    evidence.subprocess, "Popen",
                    side_effect=AssertionError("invalid budget must not start a compiler")
            ) as launched:
                with self.assertRaisesRegex(ValueError, "SELECTED_METADATA_LIMIT"):
                    evidence._run(context, None, 0, None, "compile")
            launched.assert_not_called()
            self.assertEqual(context.processes, 0)

    def test_tool_and_original_response_mutation(self):
        self.fixture.save_spec(mode="tool-mutation")
        self.rejected("compiler tool mutated")
        shutil.rmtree(self.fixture.output / "selected")
        put(self.fixture.tool, COMPILER)
        self.fixture.refresh()
        self.fixture.save_spec(mode="rsp-mutation")
        self.rejected("after input identity changed")

    def test_host_rejects_output_rsp_tool_and_source_mutation(self):
        fixture = self.fixture
        descriptor = fixture.collect()
        value = fixture.validate(descriptor)
        for path in (
            fixture.output / "selected/action-00-compile.o",
            fixture.output / "selected/action-00-compile.rsp",
            fixture.local(fixture.responses[0]), fixture.tool, fixture.local(TUS[0]),
        ):
            with self.subTest(path=path):
                original = path.read_bytes()
                put(path, original + b"\n")
                with self.assertRaisesRegex(ValueError, "identity"):
                    fixture.validate(descriptor)
                put(path, original)
        self.assertEqual(value["status"], "SELECTED_COMPILE_PASS_PARTIAL")

    def test_host_reparses_schema_commands_and_output_binding(self):
        fixture = self.fixture
        descriptor = fixture.collect()
        original = (fixture.output / descriptor["path"]).read_bytes()
        mutations = (
            lambda value: value.update(unrecognized=True),
            lambda value: value.update(source_to_binary="PROVEN"),
            lambda value: value["actions"][0]["runs"][0].update(exit=False),
            lambda value: value["actions"][0]["runs"][0]["argv"].append("-fplugin=evil"),
            lambda value: value["actions"][0].update(configuration={}),
            lambda value: value["actions"][0]["runs"][0].update(product=0),
            lambda value: value["macro_scan"][0]["macros"].update(CARLA_RHI_PARENT_ADMISSION="0"),
            lambda value: value["actions"][0].update(source=value["actions"][1]["source"]),
            lambda value: value["actions"][0].update(include_order=[]),
        )
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                put(fixture.output / descriptor["path"], original)
                altered = fixture.reseal(descriptor, mutate)
                with self.assertRaises(ValueError):
                    fixture.validate(altered)

    def test_host_duplicate_json_and_unsealed_dependency(self):
        fixture = self.fixture
        descriptor = fixture.collect()
        original = (fixture.output / descriptor["path"]).read_bytes()
        put(fixture.output / descriptor["path"], original.replace(
            b'"schema_version": 1,', b'"schema_version": 1, "schema_version": 1,'))
        altered = {"path": descriptor["path"], **task.file_identity(
            fixture.output / descriptor["path"])}
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            fixture.validate(altered)
        value = json.loads(original)
        dependency = value["files"][value["actions"][0]["runs"][0]["dependency"]]
        dependency_path = fixture.output / dependency["path"]
        unsealed = fixture.roots["ue"] / "Engine/Source/Unsealed.h"
        put(unsealed, "// unsealed dependency\n")
        put(dependency_path, dependency_path.read_text().rstrip() + " " +
            str(unsealed).replace(" ", "\\ ") + "\n")
        dependency.update(task.file_identity(dependency_path))
        put(fixture.output / descriptor["path"], json.dumps(value))
        altered = {"path": descriptor["path"], **task.file_identity(
            fixture.output / descriptor["path"])}
        with self.assertRaisesRegex(ValueError, "actual compiler evidence|unsealed"):
            fixture.validate(altered)


if __name__ == "__main__":
    unittest.main()
