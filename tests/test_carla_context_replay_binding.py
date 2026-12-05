"""Fixed source replay composition in a separately bounded native parent."""

import argparse
from contextlib import ExitStack
import importlib.util
import json
import os
from pathlib import Path
import resource
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import uuid

from tests.test_carla_bridge_cpu_native import (
    BUILD_FLAGS, GXX, NATIVE, limits, native_command,
)

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "replay_binding_check", ROOT / "scripts/carla/check_context_replay_binding.py")
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)
FIXTURE = ROOT / "tests/carla_context_replay_binding_fixture.cpp"
EXTRA_FLAGS = [
    "-std=c++20", "-fno-exceptions", "-fno-rtti",
    "-DCARLA_COMPUTE_SHARED_BACKEND_MARKER=1", "-Wno-unused-parameter",
]
CASES = (
    "immediate", "immediate-no-emit", "immediate-not-begun",
    "immediate-no-safe-point", "bypass", "deferred-null",
    "deferred-submitted", "deferred-unbegun", "deferred-begun",
)
INJECTION = (
    "LD_LIBRARY_PATH", "LD_DEBUG", "LD_DEBUG_OUTPUT", "LD_AUDIT", "LD_PRELOAD",
    "CARLA_COMPUTE_WORKER_INCLUDE",
)
LAST_AUDIT = None


def no_owned_children():
    try:
        pid, status = os.waitpid(-1, os.WNOHANG)
    except ChildProcessError:
        return True
    raise AssertionError(f"unexpected owned child after run: pid={pid}, status={status}")


def retained_command(directory, label, command, *, compile=False):
    """Record one call to the existing bounded helper, including raw failures."""
    tag = label + "-" + uuid.uuid4().hex[:12]
    started = time.monotonic()
    try:
        result = native_command(command, compile=compile, cwd=ROOT)
    except BaseException as error:
        receipt = {
            "command": [str(value) for value in command],
            "error_type": type(error).__name__, "error": str(error),
            "elapsed_seconds": time.monotonic() - started,
            "owned_children_reaped": no_owned_children(),
        }
        (directory / f"{tag}.json").write_text(json.dumps(receipt, indent=2) + "\n")
        raise
    stdout, stderr = result.stdout.encode(), result.stderr.encode()
    (directory / f"{tag}.stdout").write_bytes(stdout)
    (directory / f"{tag}.stderr").write_bytes(stderr)
    receipt = {
        "command": [str(value) for value in command],
        "raw_exit": result.returncode,
        "elapsed_seconds": time.monotonic() - started,
        "stdout_bytes": len(stdout), "stderr_bytes": len(stderr),
        "stdout_path": str(directory / f"{tag}.stdout"),
        "stderr_path": str(directory / f"{tag}.stderr"),
        "owned_children_reaped": no_owned_children(),
    }
    cap = (64 if compile else 4) * 1024**2
    C.require(len(stdout) <= cap and len(stderr) <= cap, "native output cap exceeded")
    (directory / f"{tag}.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return result, receipt


def build_prepared(directory):
    C.verify_package(directory)
    binary = directory / ("replay-noexceptions-" + uuid.uuid4().hex[:12])
    result, receipt = retained_command(
        directory, "compile", [
            GXX, *BUILD_FLAGS, *EXTRA_FLAGS, "-I", str(directory), str(FIXTURE),
            str(directory / "carla_compute_backend_marker.cpp"),
            "-o", str(binary),
        ], compile=True)
    if result.returncode or result.stdout or result.stderr:
        raise AssertionError("fixed native build failed; preserved receipt: " +
                             json.dumps(receipt) + "\n" + result.stderr)
    return binary, receipt


class ContextReplayBindingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global LAST_AUDIT
        if not NATIVE:
            raise AssertionError("existing bounded Linux host GCC is required")
        affinity = os.sched_getaffinity(0)
        if not affinity or len(affinity) > 2:
            raise AssertionError("bounded parent affinity must contain 1 or 2 CPUs")
        for name, kind, maximum in (
            ("AS", resource.RLIMIT_AS, 1024**3),
            ("CORE", resource.RLIMIT_CORE, 0),
            ("CPU", resource.RLIMIT_CPU, 35),
            ("FSIZE", resource.RLIMIT_FSIZE, 64 * 1024**2),
        ):
            bounds = resource.getrlimit(kind)
            if (not isinstance(bounds, tuple) or len(bounds) != 2 or
                    any(not isinstance(value, int) or
                        value == resource.RLIM_INFINITY or
                        value < 0 or value > maximum for value in bounds) or
                    bounds[0] > bounds[1]):
                raise AssertionError("bounded parent RLIMIT_" + name +
                                     " soft/hard limits are required")
        cls.directory = Path(tempfile.mkdtemp(prefix="carla-context-replay-test-"))
        LAST_AUDIT = cls.directory
        print("REPLAY_AUDIT " + str(cls.directory), file=sys.stderr, flush=True)
        cls.audit = {"schema_version": 1, **C.CLAIMS, "runs": []}
        cls.results = {}
        cls.sources, cls.metadata = C.read_sources()
        cls.addClassCleanup(cls.finish)
        cls.manifest = C.prepare(cls.directory, cls.sources, cls.metadata)
        cls.binary, cls.audit["compile"] = build_prepared(cls.directory)

    @classmethod
    def finish(cls):
        observed, metadata = C.read_sources()
        preserved = observed == cls.sources and metadata == cls.metadata
        canonical = C.L.read_canonical()
        canonical_preserved = {
            name: {"bytes": len(data), "sha256": C.digest(data)}
            for name, data in canonical.items()
        } == (cls.manifest.get("canonical_inputs", {})
              if hasattr(cls, "manifest") else {})
        cls.audit.update({
            "original_preserved": preserved,
            "canonical_preserved": canonical_preserved,
            "original_body_bytes_this_test_process": 2 * C.SOURCE_SET_BYTES,
            "source_set_bytes": C.SOURCE_SET_BYTES,
            "source_manifest": str(cls.directory / "source-manifest.json"),
            "canonical_inputs": cls.manifest.get("canonical_inputs", {})
            if hasattr(cls, "manifest") else {},
            "owned_children_reaped": no_owned_children(),
            "task_wide_io_counter": "external execution report; not reset here",
        })
        (cls.directory / "test-observations.json").write_text(
            json.dumps(cls.audit, indent=2) + "\n")
        if not preserved or not canonical_preserved:
            raise AssertionError("fixed ORIGINAL or canonical identity drift")

    @classmethod
    def run_case(cls, case):
        if case not in cls.results:
            result, receipt = retained_command(
                cls.directory, case, [str(cls.binary), case])
            cls.audit["runs"].append({"scenario": case, **receipt})
            cls.results[case] = result
        return cls.results[case]

    def payload(self, case):
        result = self.run_case(case)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("", result.stderr)
        self.assertEqual(1, len(result.stdout.splitlines()))
        row = json.loads(result.stdout)
        self.assertEqual("SOURCE_NATIVE_PARTIAL", row["status"])
        self.assertEqual(case, row["scenario"])
        self.assertEqual(2, row["reader_calls"])
        self.assertTrue(row["readers_before_cmd_destroy"])
        self.assertTrue(row["binding_observed_by_reader"])
        self.assertTrue(row["binding_value_retained_after_cmd_destroy"])
        self.assertTrue(row["binding_value_retained_after_finalize"])
        self.assertFalse(row["binding_reset_or_restore_observed"])
        for name in ("owned_cmd_destroyed", "owned_platform_destroyed",
                     "owned_submit_destroyed", "owned_translate_destroyed"):
            self.assertEqual(1, row[name])
        self.assertTrue(row["completion_dispatched"])
        self.assertEqual(1, row["canonical_shared_marker_mode"])
        for name in ("post_delete_dereference_performed", "initialization_proved",
                     "ue_compiled", "ue_linked", "driver_executed",
                     "gpu_runtime_tested", "uaf_confirmed",
                     "bootstrap_factory_proved", "dso_verified"):
            self.assertIs(row[name], False)
        events = row["events"]
        self.assertLess(events.index("cmd.destroy"), events.index("platform.create"))
        self.assertLess(events.index("platform.destroy"), events.index("completion.dispatch"))
        self.assertLess(events.index("completion.dispatch"), events.index("submit.destroy"))
        return row

    def test_actual_fragments_and_independent_reader_pin(self):
        fragments, pins = C.selected(self.sources)
        C.validate_fragments(self.sources, fragments)
        self.assertEqual(C.SHOULD_EMIT_PIN,
                         (pins["should_emit"]["bytes"], pins["should_emit"]["sha256"]))
        self.assertIn("native_finalize", pins)
        self.assertIn("native_submit", pins)
        self.assertEqual(21699, self.manifest["canonical_inputs"]["carla_compute_worker.h"]["bytes"])
        self.assertIn("carla_compute_backend_marker.cpp", self.manifest["canonical_inputs"])

    def test_recorded_immediate_actual_tail_and_safe_point_conditions(self):
        for case, internal in (("immediate", 1), ("immediate-not-begun", 0),
                               ("immediate-no-safe-point", 0)):
            with self.subTest(case=case):
                row = self.payload(case)
                self.assertEqual(internal, row["internal_submit_calls"])
                self.assertEqual(0, row["pool_releases"])
                self.assertEqual(1, row["marker_begin_calls"])
                self.assertEqual(1, row["marker_end_calls"])

    def test_native_deferred_factory_branches_and_pool_return(self):
        for case, prepare, begin in (
            ("deferred-null", 1, 1), ("deferred-submitted", 1, 1),
            ("deferred-unbegun", 0, 1), ("deferred-begun", 0, 0),
        ):
            with self.subTest(case=case):
                row = self.payload(case)
                self.assertEqual(prepare, row["prepare_calls"])
                self.assertEqual(begin, row["begin_calls"])
                self.assertEqual(1, row["pool_releases"])
                self.assertEqual(0, row["internal_submit_calls"])

    def test_bypass_and_non_emitting_reader_remain_live_before_deletion(self):
        row = self.payload("bypass")
        self.assertLess(row["events"].index("reader"),
                        row["events"].index("breadcrumb.walkin"))
        row = self.payload("immediate-no-emit")
        self.assertEqual(0, row["marker_begin_calls"])
        self.assertEqual(0, row["marker_end_calls"])

    def test_source_async_contract_aborts_before_fake_pool_access(self):
        result = self.run_case("unsupported-async")
        self.assertEqual(-signal.SIGABRT, result.returncode)
        self.assertEqual("", result.stderr)
        row = json.loads(result.stdout)
        self.assertTrue(row["source_contract_abort"])
        self.assertEqual("SOURCE_NATIVE_PARTIAL", row["status"])
        self.assertEqual(0, row["fake_leaf_events"])
        self.assertFalse(row["uaf_confirmed"])

    def test_fragment_negatives_reject_sliced_or_injected_lifetime_code(self):
        fragments, _ = C.selected(self.sources)
        for old, new in (
            ("delete CmdList;", ""),
            ("delete PlatformCmdList;", ""),
            ("delete this;", ""),
            ("check(ExecutingCmdList);", ""),
            ("ExecutingCmdList = InCmdList;", "ExecutingCmdList = nullptr;"),
        ):
            mutated = dict(fragments)
            matched = [name for name, text in mutated.items() if old in text]
            self.assertTrue(matched)
            mutated[matched[0]] = mutated[matched[0]].replace(old, new, 1)
            with self.assertRaises(ValueError):
                C.validate_fragments(self.sources, mutated)

    def test_fixed_cli_rejects_arbitrary_path_command_and_backend(self):
        for args in ([], ["unknown"], ["immediate", "extra"]):
            result, receipt = retained_command(
                self.directory, "fixture-cli", [str(self.binary), *args])
            self.audit["runs"].append({"scenario": "fixture-cli", **receipt})
            self.assertEqual(2, result.returncode)
            self.assertEqual("", result.stdout)
        for args in (["--source-root", "/tmp"], ["--command", "true"], ["--backend", "gpu"]):
            result, receipt = retained_command(
                self.directory, "checker-cli",
                [sys.executable, "-B", str(ROOT / "scripts/carla/check_context_replay_binding.py"), *args])
            self.audit["runs"].append({"scenario": "checker-cli", **receipt})
            self.assertEqual(2, result.returncode)
            self.assertEqual("", result.stdout)


class ContextReplayParentGateTest(unittest.TestCase):
    """Only mocked parent facts reach the real setup's first directory call."""

    LIMITS = (
        (resource.RLIMIT_AS, 1024**3),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_CPU, 35),
        (resource.RLIMIT_FSIZE, 64 * 1024**2),
    )

    class Accepted(Exception):
        pass

    def invoke_setup(self, bounds, affinity, *, accepted=False):
        previous_audit = LAST_AUDIT
        with ExitStack() as patches:
            patches.enter_context(mock.patch.object(sys.modules[__name__],
                                                    "NATIVE", True))
            patches.enter_context(mock.patch.object(
                os, "sched_getaffinity", return_value=affinity))
            patches.enter_context(mock.patch.object(
                resource, "getrlimit", side_effect=bounds.get))
            directory = patches.enter_context(mock.patch.object(
                tempfile, "mkdtemp", side_effect=self.Accepted("directory sentinel")))
            forbidden = []
            for target, attribute in (
                (C, "read_sources"), (C, "prepare"),
                (sys.modules[__name__], "build_prepared"),
                (os, "open"), (Path, "open"),
                (subprocess, "Popen"), (socket, "socket"),
                (resource, "setrlimit"), (resource, "prlimit"),
                (os, "sched_setaffinity"), (os, "putenv"), (os, "unsetenv"),
                (type(os.environ), "__setitem__"),
                (type(os.environ), "__delitem__"),
            ):
                forbidden.append(patches.enter_context(mock.patch.object(
                    target, attribute, side_effect=AssertionError(
                        "forbidden gate side effect: " + attribute))))
            forbidden.append(patches.enter_context(mock.patch(
                "builtins.open", side_effect=AssertionError("forbidden file open"))))
            if accepted:
                with self.assertRaisesRegex(self.Accepted, "directory sentinel"):
                    ContextReplayBindingTest.setUpClass()
                directory.assert_called_once_with(prefix="carla-context-replay-test-")
            else:
                with self.assertRaisesRegex(AssertionError, "bounded parent"):
                    ContextReplayBindingTest.setUpClass()
                directory.assert_not_called()
            for blocked in forbidden:
                blocked.assert_not_called()
        self.assertIs(previous_audit, LAST_AUDIT)

    def bounded(self):
        return {kind: (maximum, maximum) for kind, maximum in self.LIMITS}

    def test_review_infinite_cpu_and_file_rejected_before_directory(self):
        bounds = self.bounded()
        for kind in (resource.RLIMIT_CPU, resource.RLIMIT_FSIZE):
            bounds[kind] = (resource.RLIM_INFINITY, resource.RLIM_INFINITY)
        self.invoke_setup(bounds, {0, 1})

    def test_review_unbounded_hard_limits_rejected_before_directory(self):
        bounds = {kind: (maximum, resource.RLIM_INFINITY)
                  for kind, maximum in self.LIMITS}
        self.invoke_setup(bounds, {0, 1})

    def test_each_missing_infinite_negative_or_wide_soft_limit_rejected(self):
        for kind, maximum in self.LIMITS:
            for value in (None, resource.RLIM_INFINITY, -2, maximum + 1):
                with self.subTest(kind=kind, value=value):
                    bounds = self.bounded()
                    bounds[kind] = (value, maximum)
                    self.invoke_setup(bounds, {0, 1})

    def test_each_missing_infinite_negative_or_wide_hard_limit_rejected(self):
        for kind, maximum in self.LIMITS:
            for value in (None, resource.RLIM_INFINITY, -2, maximum + 1):
                with self.subTest(kind=kind, value=value):
                    bounds = self.bounded()
                    bounds[kind] = (0, value)
                    self.invoke_setup(bounds, {0, 1})

    def test_missing_or_incomplete_limit_pairs_rejected(self):
        for kind, _ in self.LIMITS:
            for value in (None, (), (0,), (0, 0, 0)):
                with self.subTest(kind=kind, value=value):
                    bounds = self.bounded()
                    bounds[kind] = value
                    self.invoke_setup(bounds, {0, 1})

    def test_empty_missing_or_excess_affinity_rejected(self):
        for affinity in (set(), None, {0, 1, 2}):
            with self.subTest(affinity=affinity):
                self.invoke_setup(self.bounded(), affinity)

    def test_exact_limits_and_two_cpus_accepted_at_directory_sentinel(self):
        self.invoke_setup(self.bounded(), {0, 1}, accepted=True)

    def test_tighter_soft_hard_and_single_cpu_accepted_without_writes(self):
        for bounds in (
            {kind: (0, maximum) for kind, maximum in self.LIMITS},
            {kind: (maximum // 2, maximum // 2)
             for kind, maximum in self.LIMITS},
        ):
            with self.subTest(bounds=bounds):
                self.invoke_setup(bounds, {1}, accepted=True)

    def test_inverted_soft_hard_pair_rejected(self):
        for kind, maximum in self.LIMITS:
            if maximum:
                with self.subTest(kind=kind):
                    bounds = self.bounded()
                    bounds[kind] = (maximum, maximum - 1)
                    self.invoke_setup(bounds, {0, 1})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    # This entry is its own process. Importing into shared unittest discovery
    # changes neither that parent's environment nor its resource limits.
    for name in INJECTION:
        os.environ.pop(name, None)
    limits(64 * 1024**2, 35)
    started = time.monotonic()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ContextReplayBindingTest)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    summary = {
        "status": "SOURCE_NATIVE_PARTIAL", "methods_run": result.testsRun,
        "failures": len(result.failures), "errors": len(result.errors),
        "skip": len(result.skipped), "elapsed_seconds": time.monotonic() - started,
        "audit_directory": str(LAST_AUDIT) if LAST_AUDIT else None,
        "ue_compiled": False, "gpu_runtime_tested": False,
    }
    if LAST_AUDIT:
        (LAST_AUDIT / "unittest-result.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary))
    return 0 if result.wasSuccessful() and not result.skipped else 1


if __name__ == "__main__":
    raise SystemExit(main())
