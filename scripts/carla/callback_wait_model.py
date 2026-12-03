#!/usr/bin/env python3
"""Analyze ten declared callback wait graphs; no engine or runtime backend."""

import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).absolute().parents[2]
_spec = importlib.util.spec_from_file_location(
    "callback_wait_receipts", Path(__file__).with_name("check_bridge_source_audit.py")
)
receipts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(receipts)
BOUNDARIES = receipts.BOUNDARIES
ReadOnlyInputs = receipts.ReadOnlyInputs
exact_keys = receipts.exact_keys
integer = receipts.integer
require = receipts.require
strict_json = receipts.strict_json
text = receipts.text
validate_report = receipts.validate_report

DATA_PATH = ROOT / "config/carla/bridge-callback-waits-20261203.json"
AUDIT_PATHS = {
    "owner-lifecycle": ROOT / "config/carla/bridge-owner-audit-20261202.json",
    "cache-callbacks": ROOT / "config/carla/bridge-cache-audit-20261202.json",
}
MAX_INPUT_BYTES = 256 * 1024
SCENARIOS = (
    ("independent-callback-lock", "SAFE_IN_MODEL"),
    ("shared-read-compatible", "SAFE_IN_MODEL"),
    ("caller-compute-lock", "CYCLE"),
    ("cache-write-upgrade", "CYCLE"),
    ("wrapper-lock-before-enqueue", "CYCLE"),
    ("shutdown-lock-across-drain", "CYCLE"),
    ("recursive-worker-wait", "CYCLE"),
    ("unknown-log-sink", "UNKNOWN"),
    ("null-allocator-debug-unknown", "UNKNOWN"),
    ("external-cache-users-unknown", "UNKNOWN"),
)


def entries(value, minimum, maximum, context):
    require(type(value) is list and minimum <= len(value) <= maximum,
            f"{context}: expected {minimum}..{maximum} entries")
    return value


def name(value, context):
    require(type(value) is str and 1 <= len(value) <= 80
            and re.fullmatch(r"[a-z0-9-]+", value) is not None,
            f"{context}: expected 1..80 ASCII lowercase name characters")
    return value


def validate_case(case, source_ids):
    exact_keys(case, (
        "scenario", "actors", "dependencies", "locks", "coverage_complete",
        "unknowns", "assumptions", "source_refs", "expected",
    ), "case")
    name(case["scenario"], "scenario")
    actors = set()
    for actor in entries(case["actors"], 1, 16, "actors"):
        name(actor, "actor")
        require(actor not in actors, "duplicate actor")
        actors.add(actor)
    dependencies = set()
    for edge in entries(case["dependencies"], 0, 32, "dependencies"):
        exact_keys(edge, ("waiter", "dependency"), "dependency")
        pair = tuple(name(edge[key], key) for key in ("waiter", "dependency"))
        require(all(actor in actors for actor in pair), "undeclared dependency actor")
        require(pair not in dependencies, "duplicate dependency")
        dependencies.add(pair)
    locks = set()
    for lock in entries(case["locks"], 0, 16, "locks"):
        exact_keys(lock, ("name", "holders", "requests"), "lock")
        lock_name = name(lock["name"], "lock name")
        require(lock_name not in locks, "duplicate lock")
        locks.add(lock_name)
        for field in ("holders", "requests"):
            seen = set()
            for entry in entries(lock[field], 0, 16, field):
                exact_keys(entry, ("actor", "mode"), field)
                actor = name(entry["actor"], field + " actor")
                require(actor in actors, "undeclared lock actor")
                require(actor not in seen, f"duplicate {field} actor")
                seen.add(actor)
                require(type(entry["mode"]) is str
                        and entry["mode"] in ("shared", "exclusive"), "invalid lock mode")
        exclusive = sum(entry["mode"] == "exclusive" for entry in lock["holders"])
        require(exclusive == 0 or len(lock["holders"]) == 1,
                "invalid snapshot: exclusive holder must be alone")
    require(type(case["coverage_complete"]) is bool, "coverage_complete must be bool")
    for field, minimum in (("unknowns", 0), ("assumptions", 1)):
        for explanation in entries(case[field], minimum, 16, field):
            text(explanation, field, 2000)
    for ref in entries(case["source_refs"], 1, 16, "source_refs"):
        exact_keys(ref, ("audit_kind", "finding_id"), "source ref")
        kind = ref["audit_kind"]
        require(type(kind) is str and kind in AUDIT_PATHS, "invalid source audit kind")
        identifier = name(ref["finding_id"], "finding_id")
        require(identifier in source_ids.get(kind, set()), "unknown source finding/kind")
    require(type(case["expected"]) is str
            and case["expected"] in ("SAFE_IN_MODEL", "CYCLE", "UNKNOWN"),
            "invalid expected classification")
    return case


def validate_data(data, source_ids):
    require(type(data) in (str, bytes), "input must be JSON text")
    size = len(data.encode("utf-8")) if type(data) is str else len(data)
    require(size <= MAX_INPUT_BYTES, "model JSON exceeds 256 KiB")
    model = strict_json(data)
    exact_keys(model, ("schema_version", "scope", "cases"), "model")
    integer(model["schema_version"], 1, 1, "schema_version")
    scope = {"model_only": True, **BOUNDARIES}
    exact_keys(model["scope"], scope, "scope")
    require(all(type(model["scope"][key]) is bool and model["scope"][key] is value
                for key, value in scope.items()), "model scope boundary differs")
    for case, (scenario, expected) in zip(
        entries(model["cases"], 10, 10, "cases"), SCENARIOS,
    ):
        validate_case(case, source_ids)
        require(case["scenario"] == scenario and case["expected"] == expected,
                "fixed scenario order or expected classification differs")
    return model


def analyze_case(case):
    """Analyze a validated simultaneous snapshot of mandatory blocking waits.

    Listed holders retain their locks through these waits. Coexistence is an
    explicit input assumption, not something this pure analyzer can infer.
    """
    graph = {actor: set() for actor in case["actors"]}
    for edge in case["dependencies"]:
        graph[edge["waiter"]].add(edge["dependency"])
    for lock in case["locks"]:
        for request in lock["requests"]:
            for holder in lock["holders"]:
                if request["mode"] == "exclusive" or holder["mode"] == "exclusive":
                    graph[request["actor"]].add(holder["actor"])

    finished = set()
    active = {}
    path = []

    def visit(actor):
        if actor in active:
            return path[active[actor]:] + [actor]
        if actor in finished:
            return []
        active[actor] = len(path)
        path.append(actor)
        for dependency in sorted(graph[actor]):
            cycle = visit(dependency)
            if cycle:
                return cycle
        path.pop()
        del active[actor]
        finished.add(actor)
        return []

    cycle = []
    for actor in sorted(graph):
        cycle = visit(actor)
        if cycle:
            break
    classification = (
        "CYCLE" if cycle else
        "UNKNOWN" if not case["coverage_complete"] or case["unknowns"] else
        "SAFE_IN_MODEL"
    )
    return {
        "scenario": case["scenario"], "classification": classification,
        "cycle": cycle, "unknowns": list(case["unknowns"]),
    }


def run_all():
    inputs = ReadOnlyInputs()
    source_ids = {}
    for kind, path in AUDIT_PATHS.items():
        audit = validate_report(inputs.read(path, MAX_INPUT_BYTES))
        require(audit["audit_kind"] == kind, "fixed audit file has wrong audit kind")
        source_ids[kind] = {finding["id"] for finding in audit["findings"]}
    model = validate_data(inputs.read(DATA_PATH, MAX_INPUT_BYTES), source_ids)
    results = []
    for case in model["cases"]:
        result = analyze_case(case)
        require(result["classification"] == case["expected"],
                f"expected classification differs: {case['scenario']}")
        results.append(result)
    inputs.recheck()
    return {
        "schema_version": 1, "status": "CALLBACK_WAIT_MODEL_PASS", "cases": results,
        "thread_sanitizer": {
            "status": "NOT_RUN",
            "reason": "Pure Python graph analysis; no instrumented native build was run.",
        },
        "profile_enabled": False, **BOUNDARIES,
    }


class ModelArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv=None):
    try:
        parser = ModelArgumentParser(description=__doc__, allow_abbrev=False)
        parser.add_argument("--all", action="store_true", required=True)
        parser.parse_args(argv)
        report = run_all()
        encoded = json.dumps(report, indent=2, sort_keys=True)
    except (OSError, ValueError, RecursionError) as error:
        print(f"CALLBACK_WAIT_MODEL_FAILED: {error}", file=sys.stderr)
        return 2
    print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
