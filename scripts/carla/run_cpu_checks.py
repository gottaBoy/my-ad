#!/usr/bin/env python3
"""Run one fixed offline test suite in its own resource-limited process."""

import argparse
import os
from pathlib import Path
import resource
import sys
import unittest


SUITES = {
    "runtime-acceptance": ("tests.test_carla_runtime_acceptance_plan", 20),
    "metadata-parent-profile": ("tests.test_carla_metadata_parent_profile", 10),
    "daemon-semantics-fixture": ("tests.test_carla_daemon_semantics_fixture", 10),
    "context-replay-parent-gate": (
        "tests.test_carla_context_replay_binding.ContextReplayParentGateTest", 10),
    "daemon-fixture-transport": ("tests.test_carla_daemon_fixture_transport", 10),
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=tuple(SUITES))
    args = parser.parse_args(argv)
    module, cpu_seconds = SUITES[args.suite]

    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])
    for kind, bound in (
        (resource.RLIMIT_AS, 1024**3),
        (resource.RLIMIT_CPU, cpu_seconds),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_FSIZE, 16 * 1024**2),
    ):
        soft, hard = resource.getrlimit(kind)
        hard = bound if hard == resource.RLIM_INFINITY else min(hard, bound)
        soft = hard if soft == resource.RLIM_INFINITY else min(soft, hard)
        resource.setrlimit(kind, (soft, hard))

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    suite = unittest.defaultTestLoader.loadTestsFromName(module)
    if suite.countTestCases() == 0:
        raise ValueError("fixed CPU suite contains no tests")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() and not result.skipped else 1


if __name__ == "__main__":
    raise SystemExit(main())
