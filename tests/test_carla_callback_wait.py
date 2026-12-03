"""Finite hypothetical graphs and inert input mutations; no runtime deadlock."""

import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import resource
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/carla/callback_wait_model.py"
SPEC = importlib.util.spec_from_file_location("callback_wait_tests", SCRIPT)
model = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(model)

# Independent contract oracle, not imported from the implementation.
EXPECTED = [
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
]
BOUNDARIES = {
    "profile_enabled": False, "engine_integration": False,
    "gpu_runtime_tested": False, "carla_runtime_accepted": False,
    "fault_reproduced": False,
}
DATA = (ROOT / "config/carla/bridge-callback-waits-20261203.json").read_bytes()
AUDITS = {
    kind: path.read_bytes() for kind, path in model.AUDIT_PATHS.items()
}
SOURCE_IDS = {
    kind: {entry["id"] for entry in json.loads(raw)["findings"]}
    for kind, raw in AUDITS.items()
}


def child_limits():
    for kind, ceiling in (
        (resource.RLIMIT_AS, 1024**3), (resource.RLIMIT_CPU, 10),
        (resource.RLIMIT_FSIZE, 4 * 1024**2), (resource.RLIMIT_CORE, 0),
    ):
        soft, hard = resource.getrlimit(kind)
        hard = ceiling if hard == resource.RLIM_INFINITY else min(hard, ceiling)
        soft = hard if soft == resource.RLIM_INFINITY else min(soft, hard)
        resource.setrlimit(kind, (soft, hard))
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:2])


def execute(*arguments, cwd=None):
    return subprocess.run(
        [sys.executable, "-I", "-B", "-S", str(SCRIPT), *arguments],
        cwd=cwd, capture_output=True, text=True, timeout=15, preexec_fn=child_limits,
        env={"PATH": os.defpath, "LANG": "C", "LC_ALL": "C",
             "CUDA_VISIBLE_DEVICES": "-1", "NVIDIA_VISIBLE_DEVICES": "void"},
    )


def fixture(actors=("a", "b", "c"), dependencies=(), locks=(),
            coverage=True, unknowns=()):
    return {
        "scenario": "synthetic",
        "actors": list(actors),
        "dependencies": [{"waiter": a, "dependency": b} for a, b in dependencies],
        "locks": list(locks),
        "coverage_complete": coverage,
        "unknowns": list(unknowns),
        "assumptions": [
            "Synthetic simultaneous blocking waits with retained locks; "
            "callback targets are conditional, not observed UE behavior."
        ],
        "source_refs": [{"audit_kind": "cache-callbacks", "finding_id": "cache-003"}],
        "expected": "SAFE_IN_MODEL",
    }


def lock(holders=(), requests=(), name="synthetic-lock"):
    return {
        "name": name,
        "holders": [{"actor": actor, "mode": mode} for actor, mode in holders],
        "requests": [{"actor": actor, "mode": mode} for actor, mode in requests],
    }


def at(value, path):
    for part in path:
        value = value[part]
    return value


def replace(value, path, replacement):
    changed = copy.deepcopy(value)
    if not path:
        return replacement
    at(changed, path[:-1])[path[-1]] = replacement
    return changed


def positions(value, path=()):
    """One representative of each repeated list schema is sufficient."""
    yield path, value
    if type(value) is dict:
        for key, item in value.items():
            yield from positions(item, (*path, key))
    elif type(value) is list and value:
        yield from positions(value[0], (*path, 0))


def duplicate_key(value, target, key, path=()):
    if type(value) is dict:
        pairs = [
            json.dumps(name) + ":" + duplicate_key(item, target, key, (*path, name))
            for name, item in value.items()
        ]
        if path == target:
            pairs.append(json.dumps(key) + ":" + json.dumps(value[key]))
        return "{" + ",".join(pairs) + "}"
    if type(value) is list:
        return "[" + ",".join(
            duplicate_key(item, target, key, (*path, index))
            for index, item in enumerate(value)
        ) + "]"
    return json.dumps(value)


class GraphTest(unittest.TestCase):
    def check(self, case, classification, edges=()):
        before = copy.deepcopy(case)
        model.validate_case(case, SOURCE_IDS)
        result = model.analyze_case(case)
        self.assertEqual(before, case, "pure analysis must not mutate input")
        self.assertEqual(classification, result["classification"])
        self.assertEqual(case["unknowns"], result["unknowns"])
        cycle = result["cycle"]
        if classification == "CYCLE":
            self.assertGreaterEqual(len(cycle), 2)
            self.assertEqual(cycle[0], cycle[-1])
            self.assertTrue(set(cycle) <= set(case["actors"]))
            for pair in zip(cycle, cycle[1:]):
                self.assertIn(pair, edges, "witness must use a real directed edge")
        else:
            self.assertEqual([], cycle)
        return result

    def test_fixed_ten_independent_classifications_and_cycle_edges(self):
        data = model.validate_data(DATA, SOURCE_IDS)
        self.assertEqual(EXPECTED, [(case["scenario"], case["expected"])
                                    for case in data["cases"]])
        ordinary = {("caller", "worker"), ("worker", "callback")}
        edges = {
            "caller-compute-lock": ordinary | {("callback", "caller")},
            "cache-write-upgrade": ordinary | {("callback", "caller")},
            "wrapper-lock-before-enqueue": {("caller", "worker"), ("worker", "caller")},
            "shutdown-lock-across-drain": {
                ("closer", "worker"), ("worker", "callback"), ("callback", "closer"),
            },
            "recursive-worker-wait": {
                ("worker", "callback"), ("callback", "queued-work"),
                ("queued-work", "worker"),
            },
        }
        for case, (scenario, expected) in zip(data["cases"], EXPECTED):
            with self.subTest(scenario=scenario):
                self.check(case, expected, edges.get(scenario, set()))
                assumptions = " ".join(case["assumptions"]).lower()
                for phrase in ("simultaneous", "synchronous blocking", "retain",
                               "conditional", "observed"):
                    self.assertIn(phrase, assumptions)

    def test_shared_shared_and_unheld_or_independent_lock_are_compatible(self):
        self.check(fixture(
            dependencies=(("a", "b"),),
            locks=(lock((("a", "shared"),), (("b", "shared"),)),),
        ), "SAFE_IN_MODEL")
        self.check(fixture(dependencies=(("a", "b"),), locks=(
            lock((("a", "exclusive"),), (), "held"),
            lock((), (("b", "exclusive"),), "independent"),
        )), "SAFE_IN_MODEL")

    def test_exclusive_conflicts_in_both_directions(self):
        for held, requested in (
            ("exclusive", "shared"), ("shared", "exclusive"),
            ("exclusive", "exclusive"),
        ):
            with self.subTest(held=held, requested=requested):
                self.check(fixture(
                    dependencies=(("a", "b"),),
                    locks=(lock((("a", held),), (("b", requested),)),),
                ), "CYCLE", {("a", "b"), ("b", "a")})

    def test_exclusive_request_conflicts_with_every_shared_holder(self):
        case = fixture(
            dependencies=(("a", "c"),),
            locks=(lock((("b", "shared"), ("c", "shared")),
                        (("a", "exclusive"),)),),
        )
        self.check(case, "SAFE_IN_MODEL")
        case["dependencies"] = [{"waiter": "c", "dependency": "a"}]
        self.check(case, "CYCLE", {("c", "a"), ("a", "b"), ("a", "c")})

    def test_nonreentrant_conflicts_and_explicit_self_wait(self):
        for held, requested in (
            ("exclusive", "shared"), ("exclusive", "exclusive"),
            ("shared", "exclusive"),
        ):
            self.check(fixture(actors=("a",), locks=(
                lock((("a", held),), (("a", requested),)),
            )), "CYCLE", {("a", "a")})
        self.check(fixture(actors=("a",), locks=(
            lock((("a", "shared"),), (("a", "shared"),)),
        )), "SAFE_IN_MODEL")
        self.check(fixture(actors=("a",), dependencies=(("a", "a"),)),
                   "CYCLE", {("a", "a")})

    def test_long_cycle_and_each_broken_edge(self):
        actors = [f"actor-{index}" for index in range(16)]
        edges = list(zip(actors, actors[1:] + actors[:1]))
        self.check(fixture(actors, edges), "CYCLE", set(edges))
        for index in range(len(edges)):
            self.check(fixture(actors, edges[:index] + edges[index + 1:]),
                       "SAFE_IN_MODEL")

    def test_released_before_wait_and_async_nonblocking_mutations(self):
        cyclic = json.loads(DATA)["cases"][2]
        self.check(cyclic, "CYCLE", {
            ("caller", "worker"), ("worker", "callback"), ("callback", "caller"),
        })
        released = copy.deepcopy(cyclic)
        released["locks"][0]["holders"] = []
        released["assumptions"].append("Caller releases before blocking; no held lock.")
        self.check(released, "SAFE_IN_MODEL")
        asynchronous = copy.deepcopy(cyclic)
        asynchronous["dependencies"].pop(0)
        asynchronous["assumptions"].append(
            "Caller schedules asynchronously and does not block on worker."
        )
        self.check(asynchronous, "SAFE_IN_MODEL")
        released["coverage_complete"] = False
        asynchronous["unknowns"] = ["Remaining UE behavior is unknown."]
        self.check(released, "UNKNOWN")
        self.check(asynchronous, "UNKNOWN")

    def test_cycle_wins_over_unknown_and_incomplete_coverage(self):
        for coverage in (False, True):
            for unknowns in ([], ["Unenumerated sink"], ["one", "two"]):
                case = fixture(dependencies=(("a", "b"), ("b", "a")),
                               coverage=coverage, unknowns=unknowns)
                self.check(case, "CYCLE", {("a", "b"), ("b", "a")})
                case["dependencies"].pop()
                self.check(case, "SAFE_IN_MODEL" if coverage and not unknowns
                           else "UNKNOWN")

    def test_actor_and_edge_reordering_keeps_result_and_valid_witness(self):
        edges = {("a", "b"), ("b", "c"), ("c", "a")}
        case = fixture(dependencies=sorted(edges))
        first = self.check(case, "CYCLE", edges)
        case["actors"].reverse()
        case["dependencies"].reverse()
        self.assertEqual(first, self.check(case, "CYCLE", edges))
        case["expected"] = "UNKNOWN"
        self.assertEqual(first, self.check(case, "CYCLE", edges))

    def test_directed_diamond_and_disconnected_cycle(self):
        edges = {("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")}
        self.check(fixture(("a", "b", "c", "d"), sorted(edges)), "SAFE_IN_MODEL")
        edges |= {("x", "y"), ("y", "x")}
        self.check(fixture(("a", "b", "c", "d", "x", "y"), sorted(edges)),
                   "CYCLE", edges)


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(DATA)
        self.data["cases"][0]["locks"][0]["holders"] = [
            {"actor": "worker", "mode": "shared"}
        ]

    def invalid(self, value):
        with self.assertRaises(ValueError):
            model.validate_data(json.dumps(value), SOURCE_IDS)

    def test_each_schema_position_rejects_wrong_types(self):
        wrongs = (None, True, False, 0, 1, 0.0, 1.0, "", "wrong", [], {})
        for path, original in positions(self.data):
            for wrong in wrongs:
                if type(wrong) is type(original):
                    continue
                with self.subTest(path=path, wrong=wrong):
                    self.invalid(replace(self.data, path, wrong))

    def test_every_object_has_exact_keys_and_rejects_duplicates(self):
        for path, value in positions(self.data):
            if type(value) is not dict:
                continue
            for key in value:
                changed = copy.deepcopy(self.data)
                del at(changed, path)[key]
                with self.subTest(path=path, missing=key):
                    self.invalid(changed)
                with self.subTest(path=path, duplicate=key), self.assertRaises(ValueError):
                    model.validate_data(duplicate_key(self.data, path, key), SOURCE_IDS)
            changed = copy.deepcopy(self.data)
            at(changed, path)["command"] = "never executed"
            self.invalid(changed)

    def test_malformed_nonfinite_overflow_deep_json_and_size(self):
        raw = DATA.decode()
        for wrong in (
            "", "{", raw[:-2], raw + raw, "null", "[]", "true", "1", '"PASS"',
            "NaN", "Infinity", "-Infinity", '{"x":1e9999}', b"\xff",
            "[" * 2000 + "0" + "]" * 2000,
        ):
            with self.subTest(wrong=str(wrong)[:50]), self.assertRaises(ValueError):
                model.validate_data(wrong, SOURCE_IDS)
        for token in ("NaN", "Infinity", "-Infinity", "1e9999", "true", "1.0"):
            with self.subTest(token=token), self.assertRaises(ValueError):
                model.validate_data(raw.replace('"schema_version": 1',
                                               '"schema_version": ' + token), SOURCE_IDS)
        padded = DATA + b" " * (256 * 1024 - len(DATA))
        model.validate_data(padded, SOURCE_IDS)
        with self.assertRaises(ValueError):
            model.validate_data(padded + b" ", SOURCE_IDS)

    def test_fixed_values_boundaries_names_and_order(self):
        self.invalid(replace(self.data, ("schema_version",), 2))
        for key in self.data["scope"]:
            self.invalid(replace(self.data, ("scope", key), not self.data["scope"][key]))
        self.invalid(replace(self.data, ("cases", 0, "expected"), "UNKNOWN"))
        self.invalid(replace(self.data, ("cases", 0, "expected"), "SAFE"))
        reversed_data = copy.deepcopy(self.data)
        reversed_data["cases"].reverse()
        self.invalid(reversed_data)
        for field in ("actors", "name", "scenario", "finding_id"):
            for wrong in ("", "a" * 81, "A", "a_b", "a b", "a/b", "a\n",
                          "a\0", "\u00e9", "\uff41"):
                case = fixture()
                if field == "actors":
                    case["actors"][0] = wrong
                elif field == "name":
                    case["locks"] = [lock(name=wrong)]
                elif field == "finding_id":
                    case["source_refs"][0][field] = wrong
                else:
                    case[field] = wrong
                with self.subTest(field=field, wrong=wrong), self.assertRaises(ValueError):
                    model.validate_case(case, SOURCE_IDS)
        for field in ("unknowns", "assumptions"):
            for wrong in ("", "x" * 2001):
                with self.assertRaises(ValueError):
                    model.validate_case({**fixture(), field: [wrong]}, SOURCE_IDS)
            model.validate_case({**fixture(), field: ["x" * 2000]}, SOURCE_IDS)

    def test_collection_bounds_and_maximum_valid_snapshot(self):
        actors = [f"a-{index}" for index in range(16)]
        case = fixture(actors)
        case["dependencies"] = [
            {"waiter": a, "dependency": b} for a in actors[:2] for b in actors
        ]
        case["locks"] = [
            lock([(a, "shared") for a in actors],
                 [(a, "exclusive") for a in actors], f"lock-{index}")
            for index in range(16)
        ]
        case["unknowns"] = ["unknown"] * 16
        case["assumptions"] *= 16
        case["source_refs"] *= 16
        model.validate_case(case, SOURCE_IDS)
        for path in (("actors",), ("dependencies",), ("locks",),
                     ("unknowns",), ("assumptions",), ("source_refs",),
                     ("locks", 0, "holders"), ("locks", 0, "requests")):
            changed = copy.deepcopy(case)
            at(changed, path).append(copy.deepcopy(at(changed, path)[0]))
            with self.subTest(path=path), self.assertRaises(ValueError):
                model.validate_case(changed, SOURCE_IDS)
        for field in ("actors", "assumptions", "source_refs"):
            with self.assertRaises(ValueError):
                model.validate_case({**fixture(), field: []}, SOURCE_IDS)
        model.validate_case(fixture(("a",)), SOURCE_IDS)
        for count in (0, 9, 11):
            changed = copy.deepcopy(self.data)
            changed["cases"] = (changed["cases"] * 2)[:count]
            self.invalid(changed)
        long_name = "a" * 80
        model.validate_case(fixture((long_name,)), SOURCE_IDS)

    def test_duplicates_missing_actors_modes_and_invalid_holder_snapshots(self):
        case = fixture(dependencies=(("a", "b"),), locks=(
            lock((("a", "shared"),), (("b", "exclusive"),)),
        ))
        for path in (("actors",), ("dependencies",), ("locks",),
                     ("locks", 0, "holders"), ("locks", 0, "requests")):
            changed = copy.deepcopy(case)
            at(changed, path).append(copy.deepcopy(at(changed, path)[0]))
            with self.subTest(path=path), self.assertRaises(ValueError):
                model.validate_case(changed, SOURCE_IDS)
        for path in (("dependencies", 0, "waiter"),
                     ("dependencies", 0, "dependency"),
                     ("locks", 0, "holders", 0, "actor"),
                     ("locks", 0, "requests", 0, "actor")):
            with self.assertRaises(ValueError):
                model.validate_case(replace(case, path, "absent"), SOURCE_IDS)
        for field in ("holders", "requests"):
            for mode in ("", "Shared", "write", "read", True):
                with self.assertRaises(ValueError):
                    model.validate_case(replace(case, ("locks", 0, field, 0, "mode"),
                                                mode), SOURCE_IDS)
            changed = copy.deepcopy(case)
            changed["locks"][0][field].append({
                "actor": changed["locks"][0][field][0]["actor"],
                "mode": "exclusive" if field == "holders" else "shared",
            })
            with self.assertRaises(ValueError):
                model.validate_case(changed, SOURCE_IDS)
        for holders in (
            (("a", "exclusive"), ("b", "exclusive")),
            (("a", "exclusive"), ("b", "shared")),
        ):
            with self.assertRaises(ValueError):
                model.validate_case(fixture(locks=(lock(holders),)), SOURCE_IDS)

    def test_source_refs_require_existing_findings_in_matching_kind(self):
        for kind, identifier in (
            ("other", "cache-003"), ("owner-lifecycle", "cache-003"),
            ("cache-callbacks", "owner-012"), ("cache-callbacks", "cache-999"),
            ("cache-callbacks", "cache-open-001"),
            ("owner-lifecycle", "owner-proposal-001"),
        ):
            changed = fixture()
            changed["source_refs"] = [{"audit_kind": kind, "finding_id": identifier}]
            with self.subTest(kind=kind, identifier=identifier), self.assertRaises(ValueError):
                model.validate_case(changed, SOURCE_IDS)


class FileAndCliTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.root = self.directory / "fixture-root"
        self.parent = self.root / "config"
        self.parent.mkdir(parents=True)
        self.data_path = self.parent / "model.json"
        self.data_path.write_bytes(DATA)
        self.audit_paths = {}
        for kind, raw in AUDITS.items():
            path = self.parent / (kind + ".json")
            path.write_bytes(raw)
            self.audit_paths[kind] = path
        self.paths = [self.data_path, *self.audit_paths.values()]
        self.patch_data = mock.patch.object(model, "DATA_PATH", self.data_path)
        self.patch_audits = mock.patch.object(model, "AUDIT_PATHS", self.audit_paths)
        self.patch_data.start()
        self.patch_audits.start()
        self.addCleanup(self.patch_data.stop)
        self.addCleanup(self.patch_audits.stop)

    def call(self, argv=("--all",)):
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdout", stdout), \
                mock.patch.object(sys, "stderr", stderr):
            code = model.main(list(argv))
        return code, stdout.getvalue(), stderr.getvalue()

    def fails(self):
        code, stdout, stderr = self.call()
        self.assertEqual(2, code)
        self.assertEqual("", stdout)
        self.assertIn("CALLBACK_WAIT_MODEL_FAILED:", stderr)
        self.assertNotIn("PASS", stdout)

    def test_success_exact_report_and_fixed_input_only_cli(self):
        code, stdout, stderr = self.call()
        self.assertEqual((0, ""), (code, stderr))
        report = json.loads(stdout)
        self.assertEqual({
            "schema_version", "status", "cases", "thread_sanitizer", *BOUNDARIES,
        }, set(report))
        self.assertEqual("CALLBACK_WAIT_MODEL_PASS", report["status"])
        self.assertEqual(EXPECTED, [(c["scenario"], c["classification"])
                                    for c in report["cases"]])
        for case in report["cases"]:
            self.assertEqual({"scenario", "classification", "cycle", "unknowns"},
                             set(case))
        for field in BOUNDARIES:
            self.assertIs(report[field], False)
        self.assertEqual("NOT_RUN", report["thread_sanitizer"]["status"])
        self.assertTrue(report["thread_sanitizer"]["reason"])
        for argv in ((), ("--al",), ("--input", str(self.data_path)),
                     ("--all", "--command", "false"), ("--all", str(self.data_path)),
                     ("--all", "--ue-root", str(self.root)), ("--all=false",)):
            code, stdout, stderr = self.call(argv)
            self.assertEqual((2, ""), (code, stdout))
            self.assertTrue(stderr)

    def test_real_subprocess_entrypoint_from_unrelated_working_directory(self):
        result = execute("--all", cwd=self.directory)
        self.assertEqual((0, ""), (result.returncode, result.stderr))
        self.assertEqual(EXPECTED, [
            (case["scenario"], case["classification"])
            for case in json.loads(result.stdout)["cases"]
        ])
        result = execute("--all", "--command", "false", cwd=self.directory)
        self.assertEqual((2, ""), (result.returncode, result.stdout))
        self.assertTrue(result.stderr)

    def test_missing_files_or_bad_reference_or_late_expected_mismatch_no_partial_pass(self):
        for path in self.paths:
            raw = path.read_bytes()
            path.unlink()
            with self.subTest(path=path):
                self.fails()
            path.write_bytes(raw)
        changed = json.loads(DATA)
        changed["cases"][-1]["source_refs"][0]["finding_id"] = "cache-999"
        self.data_path.write_text(json.dumps(changed))
        self.fails()
        changed = json.loads(DATA)
        changed["cases"][-1].update(coverage_complete=True, unknowns=[])
        self.data_path.write_text(json.dumps(changed))
        self.fails()
        self.data_path.write_bytes(DATA)
        changed = json.loads(AUDITS["owner-lifecycle"])
        changed["audit_kind"] = "cache-callbacks"
        self.audit_paths["owner-lifecycle"].write_text(json.dumps(changed))
        self.fails()

    def test_all_inputs_are_bounded_and_strict_json(self):
        for path in self.paths:
            raw = path.read_bytes()
            path.write_bytes(raw + b" " * (256 * 1024 - len(raw)))
            self.assertEqual(0, self.call()[0])
            with path.open("ab") as stream:
                stream.write(b" ")
            self.fails()
            path.write_bytes(raw)
            for malformed in (
                raw.replace(b'"schema_version": 1', b'"schema_version": 1e9999'),
                raw.replace(b'"schema_version": 1',
                            b'"schema_version": 1, "schema_version": 1'),
            ):
                path.write_bytes(malformed)
                self.fails()
            path.write_bytes(raw)

    def test_root_parent_leaf_symlinks_and_loops_rejected(self):
        for original in (self.root, self.parent, *self.paths):
            backup = original.with_name(original.name + "-real")
            original.rename(backup)
            for target in (backup, original):
                original.symlink_to(target, target_is_directory=backup.is_dir())
                with self.subTest(original=original, target=target):
                    self.fails()
                original.unlink()
            backup.rename(original)

    def test_special_files_rejected_before_data_open(self):
        for path in self.paths:
            raw = path.read_bytes()
            path.unlink()
            path.mkdir()
            self.fails()
            path.rmdir()
            os.mkfifo(path)
            self.fails()
            path.unlink()
            with socket.socket(socket.AF_UNIX) as sock:
                sock.bind(str(path))
                self.fails()
            path.unlink()
            path.write_bytes(raw)
        reader = model.ReadOnlyInputs()
        with self.assertRaises(ValueError):
            reader.read(Path("/dev/null"), 256 * 1024)

    def test_changes_during_read_rejected_for_each_input(self):
        actual_read = os.read
        for path in self.paths:
            raw = path.read_bytes()
            changed = False
            inode = path.stat().st_ino

            def drift(fd, count):
                nonlocal changed
                block = actual_read(fd, count)
                if not changed and os.fstat(fd).st_ino == inode:
                    changed = True
                    with path.open("ab") as stream:
                        stream.write(b" ")
                return block

            with self.subTest(path=path), mock.patch.object(os, "read", side_effect=drift):
                self.fails()
            self.assertTrue(changed)
            path.write_bytes(raw)

    def test_changes_after_read_and_parent_replacement_fail_final_recheck(self):
        actual_analyze = model.analyze_case
        for path in self.paths:
            raw = path.read_bytes()
            changed = False

            def drift(case):
                nonlocal changed
                if not changed:
                    changed = True
                    replacement = path.with_name("replacement")
                    replacement.write_bytes(raw)
                    replacement.replace(path)
                return actual_analyze(case)

            with self.subTest(path=path), mock.patch.object(
                model, "analyze_case", side_effect=drift,
            ):
                self.fails()
            self.assertTrue(changed)
        changed = False
        backup = self.parent.with_name("old-config")

        def replace_parent(case):
            nonlocal changed
            if not changed:
                changed = True
                self.parent.rename(backup)
                self.parent.mkdir()
                for old in backup.iterdir():
                    (self.parent / old.name).write_bytes(old.read_bytes())
            return actual_analyze(case)

        with mock.patch.object(model, "analyze_case", side_effect=replace_parent):
            self.fails()
        self.assertTrue(changed)


if __name__ == "__main__":
    unittest.main()
