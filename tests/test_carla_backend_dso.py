"""Real current G/W/owner in HOST DSOs; fixed builds, no engine inputs."""

import hashlib
import json
from pathlib import Path
import shlex
import shutil
import tempfile
import unittest

from tests import carla_backend_dso_check as check
from tests.test_carla_bridge_cpu_native import BUILD_FLAGS, GXX, NATIVE, native_command

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = ("carla_compute_worker.h", "carla_owner_admission.h", "carla_parent_admission.h",
             "carla_compute_backend_marker.cpp")
LEGACY = {
    "default": ([], True, True),
    "no_unique": (["-fno-gnu-unique"], False, True),
    "hidden": (["-fvisibility=hidden"], False, False),
    "hidden_no_unique": (["-fvisibility=hidden", "-fno-gnu-unique"], False, False),
    "hidden_inline": (["-fvisibility-inlines-hidden"], True, True),
    "symbolic": (["-Wl,-Bsymbolic"], True, True),
}
SHARED = {
    "default": [],
    "no_unique": ["-fno-gnu-unique"],
    "hidden": ["-fvisibility=hidden"],
    "strict": ["-fvisibility=hidden", "-fvisibility-inlines-hidden",
               "-fno-gnu-unique", "-Wl,-Bsymbolic"],
}
MODES = {"normal": [], "noexceptions": ["-fno-exceptions", "-fno-rtti"]}


def command(arguments, *, compile=False):
    result = native_command(arguments, compile=compile)
    if result.returncode or result.stdout or result.stderr:
        raise AssertionError(f"command failed: {arguments}\n{result.stdout}{result.stderr}")


def compile_fixed(directory, output, source, flags, mode, *, shared=False, module=None,
                  provider=False):
    arguments = [GXX, *BUILD_FLAGS, "-fno-elide-constructors", *mode,
                 "-I", str(ROOT / "scripts/carla"), "-I", str(ROOT / "tests")]
    if shared:
        arguments.append("-DCARLA_COMPUTE_SHARED_BACKEND_MARKER=1")
    if module is not None:
        arguments.append("-DCARLA_DSO_MODULE=" + str(module))
    if output.suffix == ".so":
        arguments.extend(["-fPIC", "-shared", *flags])
    arguments.extend(["-MMD", "-MF", str(directory / (output.name + ".d")), str(source)])
    if source.name == "carla_backend_dso_worker.cpp":
        arguments.append("-Wl,--wrap=pthread_create")
    if source.name == "carla_backend_dso_host.cpp":
        arguments.append("-ldl")
    if provider:
        arguments.append("-Wl,-soname," + check.PROVIDER)
    elif shared:
        arguments.extend(["-L", str(directory), "-l:libcarla_backend_marker_fixture.so",
                          "-Wl,-rpath,$ORIGIN"])
    arguments.extend(["-Wl,--no-undefined", "-o", str(output)])
    command(arguments, compile=True)
    return arguments


def build(directory, flags, mode, shared, host, *, mixed=False):
    directory.mkdir()
    shutil.copyfile(host, directory / "host")
    (directory / "host").chmod(0o700)
    commands = []
    if shared:
        commands.append(compile_fixed(
            directory, directory / check.PROVIDER,
            ROOT / "scripts/carla/carla_compute_backend_marker.cpp",
            flags, mode, shared=True, provider=True))
    commands.append(compile_fixed(
        directory, directory / "libbackend_a.so", ROOT / "tests/carla_backend_dso_worker.cpp",
        flags, mode, shared=shared))
    for name, module in (("b", 1), ("c", 2)):
        commands.append(compile_fixed(
            directory, directory / f"libbackend_{name}.so", ROOT / "tests/carla_backend_dso_guard.cpp",
            flags, mode, shared=shared and not mixed, module=module))
    return commands


class BackendDsoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE or not shutil.which("readelf"):
            raise AssertionError("Linux GCC/readelf required; no skipped configurations")
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-backend-dso-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.identities = {name: hashlib.sha256((ROOT / "scripts/carla" / name).read_bytes()).hexdigest()
                          for name in CANONICAL}
        cls.builds = {}
        for mode, mode_flags in MODES.items():
            host = cls.directory / ("host_" + mode)
            compile_fixed(cls.directory, host, ROOT / "tests/carla_backend_dso_host.cpp", [], mode_flags)
            for profile, flags in SHARED.items():
                name = "shared_" + mode + "_" + profile
                directory = cls.directory / name
                commands = build(directory, flags, mode_flags, True, host)
                cls.builds[name] = {"directory": directory, "commands": commands, "shared": True,
                                    "expected": {"local": True, "global": True}}
            if mode == "noexceptions":
                for profile, (flags, local_safe, global_safe) in LEGACY.items():
                    name = "legacy_" + profile
                    directory = cls.directory / name
                    commands = build(directory, flags, mode_flags, False, host)
                    cls.builds[name] = {"directory": directory, "commands": commands, "shared": False,
                                        "expected": {"local": local_safe, "global": global_safe}}
                directory = cls.directory / "mixed_unsupported"
                commands = build(directory, SHARED["strict"], mode_flags, True, host, mixed=True)
                cls.builds["mixed_unsupported"] = {
                    "directory": directory, "commands": commands, "shared": True,
                    "expected": {"local": False, "global": False}, "mixed": True}
        for build_info in cls.builds.values():
            directory = build_info["directory"]
            build_info["runs"] = {}
            for loading in ("local", "global"):
                result = native_command([str(directory / "host"), loading])
                if result.returncode not in (0, 3) or result.stderr:
                    raise AssertionError(result.stdout + result.stderr)
                rows = [json.loads(line) for line in result.stdout.splitlines()]
                build_info["runs"][loading] = (result.returncode, rows)
                check.validate_rows(result.returncode, rows, build_info["expected"][loading])

    @classmethod
    def tearDownClass(cls):
        for name, identity in cls.identities.items():
            if hashlib.sha256((ROOT / "scripts/carla" / name).read_bytes()).hexdigest() != identity:
                raise AssertionError("canonical input changed: " + name)

    def test_shared_provider_all_worker_fallback_modules_and_modes(self):
        for name, info in self.builds.items():
            if name.startswith("shared_"):
                for loading, (code, rows) in info["runs"].items():
                    with self.subTest(build=name, loading=loading):
                        check.validate_rows(code, rows, True)

    def test_legacy_and_mixed_guard_bypasses_remain_explicit(self):
        for name, info in self.builds.items():
            if not name.startswith("shared_"):
                for loading, (code, rows) in info["runs"].items():
                    with self.subTest(build=name, loading=loading):
                        check.validate_rows(code, rows, info["expected"][loading])
        bypass_runs = [result for info in self.builds.values() for result in info["runs"].values()
                       if result[0] == 3]
        self.assertEqual(7, len(bypass_runs)) # Five legacy loader cases + two mixed cases.

    def test_provider_soname_import_export_tls_and_dependencies(self):
        for name, info in self.builds.items():
            names = ["host", "libbackend_a.so", "libbackend_b.so", "libbackend_c.so"]
            if info["shared"]:
                names.append(check.PROVIDER)
            for file in names:
                with self.subTest(build=name, file=file):
                    binary = info["directory"] / file
                    def output(*arguments):
                        result = native_command(["readelf", *arguments, str(binary)])
                        self.assertEqual(0, result.returncode, result.stderr)
                        return result.stdout
                    dynamic = output("-d", "--wide")
                    dyn_symbols = output("--dyn-syms", "--wide")
                    all_symbols = output("-s", "--wide")
                    provider = file == check.PROVIDER
                    shared = info["shared"] and file != "host" and not (
                        info.get("mixed") and file in ("libbackend_b.so", "libbackend_c.so"))
                    check.inspect(dynamic, dyn_symbols, all_symbols, provider=provider, shared=shared)
                    self.assertNotRegex(dynamic.lower(), r"lib(?:vulkan|cuda|nvidia|ue|carla(?!_backend))")

    def test_compile_dependency_closure_and_no_engine_inputs(self):
        for info in self.builds.values():
            for arguments in info["commands"]:
                dependency = Path(arguments[arguments.index("-MF") + 1])
                paths = [Path(word).resolve() for word in shlex.split(
                    dependency.read_text().replace("\\\n", " "))[1:]]
                self.assertTrue(paths)
                self.assertFalse(any("third_party" in path.parts for path in paths))
                self.assertTrue((ROOT / "scripts/carla/carla_compute_worker.h").resolve() in paths)
                self.assertTrue((ROOT / "scripts/carla/carla_owner_admission.h").resolve() in paths)

    def test_missing_duplicate_or_wrong_version_provider_strict_link_fails(self):
        directory = self.directory / "link_negatives"
        directory.mkdir()
        source = directory / "consumer.cpp"
        source.write_text('#include "carla_compute_worker.h"\n'
                          'extern "C" bool probe() { return carla_compute::detail::in_backend(); }\n')
        common = [GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti", "-fPIC", "-shared",
                  "-DCARLA_COMPUTE_SHARED_BACKEND_MARKER=1",
                  "-I", str(ROOT / "scripts/carla"), "-Wl,--no-undefined"]
        provider = ROOT / "scripts/carla/carla_compute_backend_marker.cpp"
        wrong = directory / "wrong.cpp"
        wrong.write_text(provider.read_text().replace(check.ACCESSOR, "carla_compute_backend_marker_v2"))
        for name, sources, diagnostic in (
            ("missing", [source], check.ACCESSOR),
            ("duplicate", [source, provider, provider], "multiple definition"),
            ("wrong_version", [source, wrong], check.ACCESSOR),
        ):
            with self.subTest(case=name):
                binary = directory / (name + ".so")
                run = native_command([*common, *(str(path) for path in sources),
                                      "-o", str(binary)], compile=True)
                self.assertNotEqual(0, run.returncode)
                self.assertIn(diagnostic, run.stderr)
                self.assertFalse(binary.exists())

    def test_invalid_mode_unknown_platform_and_provider_mode_zero_compile_fail(self):
        directory = self.directory / "compile_negatives"
        directory.mkdir()
        source = directory / "consumer.cpp"
        source.write_text('#include "carla_compute_worker.h"\n')
        for name, flags, input_file, diagnostic in (
            ("mode", ["-DCARLA_COMPUTE_SHARED_BACKEND_MARKER=2"], source, "must be 0 or 1"),
            ("platform", ["-DCARLA_COMPUTE_SHARED_BACKEND_MARKER=1", "-U__linux__"],
             source, "requires reviewed Linux linkage"),
            ("provider_zero", [], ROOT / "scripts/carla/carla_compute_backend_marker.cpp",
             "provider must use shared mode 1"),
        ):
            with self.subTest(case=name):
                result = native_command([
                    GXX, *BUILD_FLAGS, "-fno-exceptions", "-fno-rtti", *flags,
                    "-I", str(ROOT / "scripts/carla"), "-c", str(input_file),
                    "-o", str(directory / (name + ".o")),
                ], compile=True)
                self.assertNotEqual(0, result.returncode)
                self.assertIn(diagnostic, result.stderr)

    def test_fixture_cli_is_closed(self):
        host = self.directory / "shared_noexceptions_strict" / "host"
        for arguments in ([], ["unknown"], ["--help"], ["local", "extra"]):
            result = native_command([str(host), *arguments])
            self.assertEqual(2, result.returncode)
            self.assertEqual("", result.stdout + result.stderr)


class BackendModeValidationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NATIVE or not shutil.which("readelf"):
            raise AssertionError("Linux GCC/readelf required; no skipped mode controls")
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-backend-mode-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.source = cls.directory / "consumer.cpp"
        cls.source.write_text(
            '#include "carla_compute_worker.h"\n'
            'extern "C" __attribute__((visibility("default"))) bool* mode_probe() {\n'
            '  return &carla_compute::detail::in_backend();\n}\n')
        # Deliberately omit warning flags: invalid values must be language errors,
        # not warnings promoted by -Werror or an optional -Wundef.
        cls.common = [GXX, *(flag for flag in BUILD_FLAGS
                            if flag not in ("-Wall", "-Wextra", "-Werror")),
                      "-fno-exceptions", "-fno-rtti", "-I", str(ROOT / "scripts/carla")]

    def test_undefined_identifiers_and_malformed_modes_are_compile_errors_without_warnings(self):
        values = ("ON", "TYPO", "", "2", "-1", "0+1", "1+0", "(1)", "0,1",
                  "1u", "01", "0x1", "true", "false", '"1"', "(1")
        for index, value in enumerate(values):
            with self.subTest(mode=value):
                output = self.directory / ("invalid_" + str(index) + ".o")
                arguments = [
                    *self.common, "-DCARLA_COMPUTE_SHARED_BACKEND_MARKER=" + value,
                    "-c", str(self.source), "-o", str(output)]
                self.assertFalse(any(flag.startswith("-W") for flag in arguments))
                run = native_command(arguments, compile=True)
                self.assertNotEqual(0, run.returncode)
                self.assertFalse(output.exists())
                if value in ("ON", "TYPO", "", "2", "1u", "01", "0x1", "true", "false"):
                    self.assertIn("mode must be 0 or 1 after macro expansion", run.stderr)
                    self.assertIn("static assertion failed", run.stderr)

    def test_valid_default_literal_and_expanded_alias_controls_have_correct_elf_storage(self):
        provider = self.directory / check.PROVIDER
        compile_fixed(
            self.directory, provider, ROOT / "scripts/carla/carla_compute_backend_marker.cpp",
            SHARED["strict"], MODES["noexceptions"], shared=True, provider=True)
        macro = "-DCARLA_COMPUTE_SHARED_BACKEND_MARKER="
        controls = (
            ("default", [], False),
            ("zero", [macro + "0"], False),
            ("one", [macro + "1"], True),
            ("alias_zero", [macro + "CARLA_TEST_MODE", "-DCARLA_TEST_MODE=0"], False),
            ("alias_one", [macro + "CARLA_TEST_MODE", "-DCARLA_TEST_MODE=1"], True),
        )
        for name, flags, shared in controls:
            with self.subTest(mode=name):
                output = self.directory / (name + ".so")
                arguments = [*self.common, "-fPIC", "-shared", *SHARED["strict"], *flags,
                             str(self.source), "-Wl,--no-undefined"]
                if shared:
                    arguments.extend(["-L", str(self.directory), "-l:" + check.PROVIDER,
                                      "-Wl,-rpath,$ORIGIN"])
                arguments.extend(["-o", str(output)])
                self.assertFalse("-Wundef" in arguments or "-Werror" in arguments)
                run = native_command(arguments, compile=True)
                self.assertEqual(0, run.returncode, run.stderr)
                observed = []
                for options in (["-d", "--wide"], ["--dyn-syms", "--wide"], ["-s", "--wide"]):
                    run = native_command(["readelf", *options, str(output)])
                    self.assertEqual(0, run.returncode, run.stderr)
                    observed.append(run.stdout)
                result = check.inspect(*observed, provider=False, shared=shared)
                if not shared:
                    markers = result["marker_storage"]
                    self.assertEqual(1, len(markers))
                    self.assertEqual(check.LEGACY_MARKER, markers[0]["name"])
                    self.assertEqual(("TLS", "LOCAL", "1"),
                                     tuple(markers[0][key] for key in ("type", "binding", "size")))
