import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import unittest

try:
    import resource
except ImportError:
    resource = None


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts/carla/bridge_mock"
GXX = shutil.which("g++")
NATIVE = platform.system() == "Linux" and GXX is not None and resource is not None
SCENARIOS = {
    "snapshot-move": (1, 0),
    "unsupported-inputs": (0, 0),
    "disabled-fallback": (1, 1),
    "startup-failure": (1, 1),
    "allocation-failure": (1, 1),
    "queue-full": (3, 1),
    "completion-visibility": (1, 0),
    "spurious-wakeup": (1, 0),
    "cancel-queued": (2, 1),
    "deadline-running": (1, 0),
    "recursive-submit": (1, 0),
    "owner-shutdown": (1, 0),
    "generation-poison": (1, 0),
    "result-propagation": (4, 0),
    "worker-exception": (1, 0),
    "consume-once": (1, 0),
    "joined-shutdown": (2, 0),
}
BUILD_FLAGS = [
    "-std=c++17", "-O2", "-g", "-DNDEBUG", "-Wall", "-Wextra",
    "-Werror", "-pthread",
]


def limits(file_size, cpu_seconds):
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])
    for kind, maximum in (
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_AS, 1024 * 1024 * 1024),
        (resource.RLIMIT_CPU, cpu_seconds),
        (resource.RLIMIT_FSIZE, file_size),
    ):
        soft, hard = resource.getrlimit(kind)
        bounded_hard = (maximum if hard == resource.RLIM_INFINITY
                        else min(hard, maximum))
        bounded_soft = (bounded_hard if soft == resource.RLIM_INFINITY
                        else min(soft, bounded_hard))
        resource.setrlimit(kind, (bounded_soft, bounded_hard))


def native_command(command, *, compile=False, maps_path=None, **kwargs):
    environment = {"PATH": os.defpath, "LANG": "C", "LC_ALL": "C", "TZ": "UTC"}
    if maps_path is not None:
        environment["CARLA_BRIDGE_MOCK_MAPS"] = str(maps_path)
    return subprocess.run(
        command, env=environment, capture_output=True, text=True,
        timeout=45 if compile else 10,
        preexec_fn=lambda: limits(
            (64 if compile else 4) * 1024 * 1024, 35 if compile else 5),
        **kwargs,
    )


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


@unittest.skipUnless(NATIVE, "CPU bridge fixture requires existing Linux GCC")
class BridgeCpuNativeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="carla-bridge-native-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        cls.binary = cls.build("bridge_cpu_mock")

    @classmethod
    def build(cls, name, extra_flags=()):
        binary = cls.directory / name
        result = native_command(
            [
                GXX, *BUILD_FLAGS, *extra_flags, "-I", str(SOURCE.parent),
                str(SOURCE / "bridge.cpp"),
                str(SOURCE / "probe.cpp"), "-o", str(binary),
            ],
            compile=True,
        )
        if result.returncode:
            raise AssertionError(f"native build failed:\n{result.stderr}")
        return binary

    def test_all_17_real_native_scenarios_exact_contract_and_own_maps(self):
        for scenario, (driver, fallback) in SCENARIOS.items():
            with self.subTest(scenario=scenario):
                maps = self.directory / f"{scenario}.maps"
                result = native_command([str(self.binary), scenario], maps_path=maps)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual("", result.stderr)
                self.assertEqual(1, len(result.stdout.splitlines()))
                payload = json.loads(result.stdout, object_pairs_hook=unique_object)
                self.assertEqual({
                    "schema_version": 1,
                    "status": "BRIDGE_CPU_MOCK_CASE_PASS",
                    "scenario": scenario,
                    "driver_calls": driver,
                    "fallback_calls": fallback,
                    "all_workers_joined": True,
                    "engine_integration": False,
                    "gpu_runtime_tested": False,
                    "carla_runtime_accepted": False,
                    "fault_reproduced": False,
                }, payload)
                for key in ("schema_version", "driver_calls", "fallback_calls"):
                    self.assertIs(type(payload[key]), int)
                for key in (
                    "all_workers_joined", "engine_integration", "gpu_runtime_tested",
                    "carla_runtime_accepted", "fault_reproduced",
                ):
                    self.assertIs(type(payload[key]), bool)
                text = maps.read_text()
                self.assertIn(str(self.binary), text)
                self.assertFalse(any(
                    name in text.lower() for name in
                    ("libcuda", "libnvidia", "libvulkan", "libue4", "libcarla")
                ))
                self.assertEqual(0o600, maps.stat().st_mode & 0o777)

    def test_cli_rejects_missing_extra_unknown_and_option_arguments(self):
        for arguments in ([], ["snapshot-move", "extra"], ["unknown"], ["--help"]):
            with self.subTest(arguments=arguments):
                result = native_command([str(self.binary), *arguments])
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertTrue(result.stderr.startswith("bridge_cpu_mock: "))
                self.assertNotIn("PASS", result.stderr)

    def test_maps_refuses_existing_symlink_directory_fifo_and_missing_parent(self):
        existing = self.directory / "existing-maps"
        existing.write_text("untouched")
        symlink = self.directory / "symlink-maps"
        symlink.symlink_to(existing)
        directory = self.directory / "directory-maps"
        directory.mkdir()
        fifo = self.directory / "fifo-maps"
        os.mkfifo(fifo)
        for path in (
            existing, symlink, directory, fifo,
            self.directory / "missing-parent" / "maps",
        ):
            with self.subTest(path=path):
                result = native_command(
                    [str(self.binary), "snapshot-move"], maps_path=path)
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertIn("maps output", result.stderr)
                self.assertNotIn("PASS", result.stderr)
        self.assertEqual("untouched", existing.read_text())
        self.assertTrue(symlink.is_symlink())

    def test_maps_refuses_symlinked_parent_and_intermediate_components(self):
        directory = self.directory / "parent-components"
        real = directory / "real"
        (real / "nested").mkdir(parents=True)
        (directory / "parent-alias").symlink_to(real, target_is_directory=True)
        (directory / "outer").mkdir()
        (directory / "outer/middle-alias").symlink_to(
            real, target_is_directory=True)
        for absolute in (False, True):
            for index, (parent, target_parent) in enumerate((
                ("parent-alias", real),
                ("parent-alias/nested", real / "nested"),
                ("outer/middle-alias/nested", real / "nested"),
            )):
                with self.subTest(absolute=absolute, parent=parent):
                    name = f"{absolute}-{index}.maps"
                    relative = Path(parent) / name
                    maps = directory / relative if absolute else relative
                    result = native_command(
                        [str(self.binary), "snapshot-move"],
                        maps_path=maps, cwd=directory,
                    )
                    self.assertEqual(2, result.returncode)
                    self.assertEqual("", result.stdout)
                    self.assertIn("maps output parent", result.stderr)
                    self.assertNotIn("PASS", result.stderr)
                    self.assertFalse((target_parent / name).exists())

    def test_maps_relative_directories_work_and_parent_traversal_is_rejected(self):
        directory = self.directory / "relative-components"
        (directory / "nested").mkdir(parents=True)
        for path in ("nested/relative.maps", "./nested/dot.maps"):
            with self.subTest(path=path):
                result = native_command(
                    [str(self.binary), "snapshot-move"],
                    maps_path=path, cwd=directory,
                )
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual("", result.stderr)
                self.assertIn(str(self.binary), (directory / path).read_text())
        for absolute in (False, True):
            with self.subTest(traversal_absolute=absolute):
                name = f"escape-{absolute}.maps"
                path = Path("nested") / ".." / name
                if absolute:
                    path = directory / path
                result = native_command(
                    [str(self.binary), "snapshot-move"],
                    maps_path=path, cwd=directory,
                )
                self.assertEqual(2, result.returncode)
                self.assertEqual("", result.stdout)
                self.assertIn("maps output path forbids parent traversal",
                              result.stderr)
                self.assertFalse((directory / name).exists())

    def test_maps_write_failure_fails_scenario(self):
        maps = self.directory / "too-small.maps"
        environment = {
            "PATH": os.defpath, "LANG": "C",
            "CARLA_BRIDGE_MOCK_MAPS": str(maps),
        }

        def bounded_files():
            import signal
            limits(1, 5)
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)

        result = subprocess.run(
            [str(self.binary), "snapshot-move"], env=environment,
            capture_output=True, text=True, timeout=10, preexec_fn=bounded_files,
        )
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("maps output read/write/close failed", result.stderr)

    def test_assertions_remain_active_with_ndebug(self):
        binary = self.build("forced_failure", ["-DBRIDGE_MOCK_FORCE_FAILURE"])
        result = native_command([str(binary), "snapshot-move"])
        self.assertEqual(2, result.returncode)
        self.assertEqual("", result.stdout)
        self.assertIn("forced always-on assertion failure", result.stderr)
        self.assertNotIn("PASS", result.stderr)

    def test_supplementary_request_lifetime_dispatch_commit_and_null_cache(self):
        binary = self.build("supplementary_units", ["-DBRIDGE_MOCK_UNIT_TESTS"])
        result = native_command([str(binary)])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stdout)
        self.assertEqual("", result.stderr)

    def test_legacy_thread_exit_shutdown_returns_before_controller_join_and_owner_cleanup(self):
        binary = self.build("legacy_thread_exit", ["-DBRIDGE_MOCK_THREAD_EXIT_TEST"])
        result = native_command([str(binary)])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stdout)
        self.assertEqual("", result.stderr)

    def test_no_runtime_gpu_dependencies_in_elf(self):
        readelf = shutil.which("readelf")
        if readelf is None:
            self.skipTest("readelf is not installed")
        result = native_command([readelf, "-d", str(self.binary)])
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse(any(
            name in result.stdout.lower() for name in
            ("vulkan", "nvidia", "cuda", "carla", "libue")
        ))


if __name__ == "__main__":
    unittest.main()
