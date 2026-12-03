"""CPU lifecycle checks and independent mutations of the frozen result contract."""

import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import threading
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/carla/owner_protocol_mock.py"
SPEC = importlib.util.spec_from_file_location("owner_protocol_mock_tests", SCRIPT)
model = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(model)
EXPECTED = (
    ("enter-before-access", 1, 0, 1),
    ("cache-hit-covered", 1, 0, 1),
    ("unsupported-fallback-covered", 1, 1, 1),
    ("queue-full-fallback-covered", 2, 1, 2),
    ("producer-close-race", 1, 0, 1),
    ("shutdown-waits-consume", 1, 0, 1),
    ("direct-destroy-shared-gate", 1, 0, 1),
    ("generation-reject", 0, 0, 0),
    ("poison-no-fallback", 1, 0, 1),
    ("inflight-after-poison", 2, 1, 2),
)
FALSE_BOUNDARIES = {
    "engine_integration": False,
    "gpu_runtime_tested": False,
    "carla_runtime_accepted": False,
    "fault_reproduced": False,
}


def case_result(name, backend, fallback, peak):
    return {
        "schema_version": 1, "status": "OWNER_PROTOCOL_CASE_PASS",
        "scenario": name, "backend_calls": backend, "fallback_calls": fallback,
        "active_peak": peak, "destroyed_after_join": True, **FALSE_BOUNDARIES,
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


def execute(*arguments):
    return subprocess.run(
        [sys.executable, "-I", "-B", "-S", str(SCRIPT), *arguments],
        capture_output=True, text=True, timeout=15, preexec_fn=child_limits,
        env={"PATH": os.defpath, "LANG": "C", "LC_ALL": "C",
             "CUDA_VISIBLE_DEVICES": "-1", "NVIDIA_VISIBLE_DEVICES": "void"},
    )


class SchemaTest(unittest.TestCase):
    def test_exact_ten_names_counts_and_integer_types(self):
        self.assertEqual(list(EXPECTED), [(name, *counts)
                                         for name, counts in model.SCENARIOS.items()])
        self.assertEqual((10, 11, 3, 11), (
            len(EXPECTED), sum(row[1] for row in EXPECTED),
            sum(row[2] for row in EXPECTED), sum(row[3] for row in EXPECTED),
        ))
        for row in EXPECTED:
            expected = case_result(*row)
            self.assertEqual(expected, model.expected_result(row[0]))
            self.assertEqual(expected, model.validate_result(json.dumps(expected), row[0]))

    def test_missing_extra_wrong_types_values_and_counts_rejected(self):
        original = case_result(*EXPECTED[0])
        variants = []
        for key, value in original.items():
            missing = dict(original)
            del missing[key]
            variants.append(missing)
            for wrong in (None, [], {}, str(value), 1.0, True, False):
                if type(wrong) is type(value) and wrong == value:
                    continue
                changed = dict(original)
                changed[key] = wrong
                variants.append(changed)
        variants.extend([
            {**original, "extra": False}, {**original, "backend_calls": 2},
            {**original, "scenario": "cache-hit-covered"},
            {**original, "all_workers_joined": True},
        ])
        for result in variants:
            with self.subTest(result=result), self.assertRaises(model.ProtocolError):
                model.validate_result(json.dumps(result), EXPECTED[0][0])

    def test_duplicate_nonfinite_trailing_nonobject_and_encoding_rejected(self):
        raw = json.dumps(case_result(*EXPECTED[0]))
        variants = [
            raw[:-1] + ',"backend_calls":1}', raw[:-1] + ',"extra":{"a":1,"a":1}}',
            raw + raw, "[]", "null", '"text"', "{", b"\xff",
            '{"value":NaN}', '{"value":Infinity}', '{"value":-Infinity}',
        ]
        for data in variants:
            with self.subTest(data=data), self.assertRaises(model.ProtocolError):
                model.validate_result(data, EXPECTED[0][0])

    def test_report_rejects_wrong_schema_case_sets_boundaries_and_sanitizer(self):
        original = model.expected_report()
        self.assertEqual(original, model.validate_report(json.dumps(original)))
        mutations = (
            lambda r: r.update(schema_version=True),
            lambda r: r.update(extra=1),
            lambda r: r.pop("all_workers_joined"),
            lambda r: r.update(all_workers_joined=1),
            lambda r: r.update(engine_integration=True),
            lambda r: r["thread_sanitizer"].update(status="PASS"),
            lambda r: r["cases"].pop(),
            lambda r: r["cases"].append(r["cases"][0]),
            lambda r: r["cases"].reverse(),
            lambda r: r["cases"][0].update(backend_calls=True),
            lambda r: r["cases"][0].update(destroyed_after_join=1),
        )
        for mutation in mutations:
            value = copy.deepcopy(original)
            mutation(value)
            with self.subTest(mutation=mutation), self.assertRaises(model.ProtocolError):
                model.validate_report(json.dumps(value))


class ProtocolTest(unittest.TestCase):
    def complete(self, fixture):
        fixture.gate.begin_shutdown()
        fixture.check()

    def test_no_access_dispatch_or_release_without_valid_outer_protocol(self):
        with model.Fixture() as f:
            gate = f.gate
            for invalid in (None, model.Declined("closed"), object()):
                with self.assertRaisesRegex(model.ProtocolError, "outer token"):
                    gate.capture_and_access(invalid)
                with self.assertRaises(model.ProtocolError):
                    gate.dispatch_or_fallback(invalid, supported=False)
            token = f.token(capture=False)
            with self.assertRaisesRegex(model.ProtocolError, "first-access permission"):
                gate._access(token, "layout")
            with self.assertRaisesRegex(model.ProtocolError, "completed capture"):
                gate.dispatch_or_fallback(token)
            with self.assertRaisesRegex(model.ProtocolError, "before result consumption"):
                token.release()
            self.assertEqual([], gate.ledger.accesses)
            gate.capture_and_access(token)
            gate.dispatch_or_fallback(token)
            f.finish(token)
            self.complete(f)

    def test_shutdown_wins_before_first_access_cancels_without_invented_result(self):
        with model.Fixture() as f:
            gate = f.gate
            token = f.token(capture=False)
            shutdown = f.start(gate.begin_shutdown)
            model.wait_event(gate.shutdown_waiting, "closed before access decision")
            result = gate.capture_and_access(token)
            self.assertIs(type(result), model.Declined)
            self.assertFalse(token.access_permitted)
            with self.assertRaises(model.ProtocolError):
                gate.dispatch_or_fallback(token, supported=False)
            self.assertEqual(result, gate.consume_and_publish(token))
            self.assertEqual((0, 0, [], {}, []), (
                gate.backend_calls, gate.fallback_calls, gate.ledger.accesses,
                gate.ledger.handles, gate.jobs,
            ))
            self.assertEqual(0, gate.ledger.destroy_count)
            token.release()
            shutdown.join()
            f.check()

    def test_first_access_permission_wins_then_raw_work_and_fallback_drain_closing(self):
        for supported in (True, False):
            with self.subTest(supported=supported), model.Fixture() as f:
                gate = f.gate
                token = f.token(capture=False)
                self.assertIs(token, gate.first_access_permission(token))
                self.assertFalse(gate.ledger.accesses)
                shutdown = f.start(gate.begin_shutdown)
                model.wait_event(gate.shutdown_waiting, "permission before close")
                raw_access = gate._access

                def access_without_gate(*args):
                    self.assertTrue(gate.cv.acquire(timeout=model.WAIT_SECONDS))
                    gate.cv.release()
                    raw_access(*args)

                with mock.patch.object(gate, "_access", side_effect=access_without_gate):
                    self.assertIs(token, gate.capture_and_access(token, cache_hit=True))
                    gate.dispatch_or_fallback(token, supported=supported)
                    self.assertEqual(model.Result("OK", 101), f.finish(token))
                shutdown.join()
                self.assertEqual((1, int(not supported)),
                                 (gate.backend_calls, gate.fallback_calls))
                close = gate.trace.index(("close", None))
                self.assertLess(gate.trace.index(("permit", token.serial)), close)
                self.assertLess(close, gate.trace.index(("access", token.serial)))
                f.check()

    def test_producer_close_does_not_revoke_token_and_other_producer_stays_open(self):
        with model.Fixture() as f:
            gate = f.gate
            gate.register_producer("cache")
            existing = f.token(capture=False)
            close = f.start(lambda: gate.close_producer("engine"))
            close.join()
            self.assertIs(type(gate.enter(gate.generation)), model.Declined)
            self.assertIs(gate.capture_and_access(existing), existing)
            other = gate.enter(gate.generation, "cache")
            self.assertIs(type(other), model.Token)
            gate.capture_and_access(other)
            for token in (existing, other):
                gate.dispatch_or_fallback(token)
                f.finish(token)
            gate.close_producer("engine")
            self.complete(f)

    def test_terminal_job_without_consume_or_release_cannot_destroy_owner(self):
        with model.Fixture() as f:
            gate = f.gate
            token = f.token()
            job = gate.dispatch_or_fallback(token)
            gate.wait_terminal(job)
            with self.assertRaisesRegex(model.ProtocolError, "before result consumption"):
                token.release()
            with self.assertRaisesRegex(model.ProtocolError, "tokens are active"):
                gate.destroy_owner()
            shutdown = f.start(gate.begin_shutdown)
            model.wait_event(gate.shutdown_waiting, "unconsumed job keeps shutdown waiting")
            self.assertFalse(gate.joined)
            self.assertEqual({}, gate.ledger.handles)
            gate.consume_and_publish(token)
            self.assertEqual(1, gate.active)
            self.assertEqual(0, gate.ledger.destroy_count)
            with self.assertRaises(model.ProtocolError):
                gate.destroy_owner()
            token.release()
            shutdown.join()
            with self.assertRaisesRegex(model.ProtocolError, "twice"):
                gate.destroy_owner()
            f.check()

    def test_second_consumer_cannot_enter_while_first_waits_for_backend(self):
        with model.Fixture() as f:
            gate = f.gate
            token = f.token()
            plan = f.plan(blocked=True)
            gate.dispatch_or_fallback(token, plan)
            model.wait_event(plan.entered, "backend before consumer reservation")
            consumer = f.start(lambda: gate.consume_and_publish(token))
            model.wait_event(token.consume_started, "first consumer reserved result")
            with self.assertRaisesRegex(model.ProtocolError, "consume requires dispatch"):
                gate.consume_and_publish(token)
            with self.assertRaisesRegex(model.ProtocolError, "before result consumption"):
                token.release()
            self.assertFalse(gate.ledger.handles)
            plan.proceed.set()
            self.assertEqual(plan.result, consumer.join())
            self.assertEqual({token.serial: plan.result}, gate.ledger.handles)
            token.release()
            self.complete(f)

    def test_two_token_running_and_queued_poison_has_peak_two_and_no_queued_backend(self):
        with model.Fixture() as f:
            gate = f.gate
            first = f.token()
            plan = f.plan(model.Result("DEVICE_LOST", 701), blocked=True, callback=gate.poison)
            running = gate.dispatch_or_fallback(first, plan)
            model.wait_event(plan.entered, "first independent token is in backend")
            second = f.token()
            queued = gate.dispatch_or_fallback(second)
            gate.wait_queued(queued)
            self.assertEqual((2, 2), (gate.active, gate.active_peak))
            self.assertTrue(first.access_permitted and second.access_permitted)
            plan.proceed.set()
            self.assertEqual(plan.result, gate.wait_terminal(running))
            cancelled = gate.wait_terminal(queued)
            self.assertIs(type(cancelled), model.Declined)
            self.assertFalse(queued.committed or queued.backend_started)
            self.assertIs(type(gate.enter(gate.generation)), model.Declined)
            self.assertEqual(plan.result, f.finish(first))
            self.assertEqual(cancelled, f.finish(second))
            self.assertEqual({first.serial: plan.result}, gate.ledger.handles)
            self.assertEqual((1, 0, 2),
                             (gate.backend_calls, gate.fallback_calls, gate.active_peak))
            self.assertTrue(running.consumed and queued.consumed)
            self.complete(f)

    def test_concurrent_shutdown_and_direct_destroy_share_one_drain_join_and_destruction(self):
        for direct_first in (False, True):
            with self.subTest(direct_first=direct_first), model.Fixture() as f:
                gate = f.gate
                token = f.token()
                callback_ran = threading.Event()

                def callback():
                    with gate.cv:
                        self.assertEqual("Closing", gate.state)
                        callback_ran.set()

                plan = f.plan(blocked=True, callback=callback)
                job = gate.dispatch_or_fallback(token, plan)
                model.wait_event(plan.entered, "backend before concurrent closers")
                leader = f.start(gate.direct_destroy if direct_first else gate.begin_shutdown)
                model.wait_event(gate.shutdown_waiting, "leader drains active token")
                follower = f.start(gate.begin_shutdown if direct_first else gate.direct_destroy)
                model.wait_event(gate.shutdown_follower_waiting, "follower entered shared gate")
                self.assertEqual((1, 0, 0, 0),
                                 (gate.active, gate.join_count, gate.ledger.destroy_count,
                                  gate.prepare_calls))
                self.assertTrue(leader.thread.is_alive() and follower.thread.is_alive())
                plan.proceed.set()
                gate.wait_terminal(job)
                model.wait_event(callback_ran, "callback acquires gate while closers wait")
                self.assertEqual(0, gate.join_count)
                gate.consume_and_publish(token)
                self.assertEqual((1, 0), (gate.active, gate.ledger.destroy_count))
                token.release()
                leader.join()
                follower.join()
                gate.prepare_for_destroy()
                gate.direct_destroy()
                self.assertEqual(("Closed", 1, 1),
                                 (gate.state, gate.join_count, gate.ledger.destroy_count))
                f.check()

    def test_destruction_failure_reaches_both_concurrent_closers_without_success(self):
        for direct_first in (False, True):
            with self.subTest(direct_first=direct_first), model.Fixture() as f:
                gate = f.gate
                token = f.token()
                plan = f.plan(blocked=True)
                gate.dispatch_or_fallback(token, plan)
                model.wait_event(plan.entered, "backend before failing concurrent closers")
                destroying = threading.Event()
                fail_destruction = threading.Event()
                failure = model.ProtocolError("injected owner destruction failure")

                def destroy_after_join(actual_gate):
                    self.assertIs(actual_gate, gate)
                    self.assertEqual((0, True, 1, False), (
                        gate.active, gate.joined, gate.join_count, gate.worker.is_alive(),
                    ))
                    destroying.set()
                    model.wait_event(fail_destruction, "release injected destruction failure")
                    raise failure

                def close(operation):
                    try:
                        operation()
                    except model.ProtocolError as error:
                        return error
                    self.fail("closer claimed success after owner destruction failed")

                with mock.patch.object(gate.ledger, "destroy", side_effect=destroy_after_join) as destroy, \
                        mock.patch.object(gate.worker, "join", wraps=gate.worker.join) as worker_join:
                    leader = f.start(lambda: close(
                        gate.direct_destroy if direct_first else gate.begin_shutdown
                    ))
                    model.wait_event(gate.shutdown_waiting, "failure leader drains active token")
                    follower = f.start(lambda: close(
                        gate.begin_shutdown if direct_first else gate.direct_destroy
                    ))
                    model.wait_event(gate.shutdown_follower_waiting,
                                     "failure follower entered shared gate")
                    self.assertEqual((1, 0, 0), (
                        gate.active, gate.join_count, gate.ledger.destroy_count,
                    ))
                    plan.proceed.set()
                    f.finish(token)
                    try:
                        model.wait_event(destroying, "destruction attempted after worker join")
                        self.assertTrue(leader.thread.is_alive() and follower.thread.is_alive())
                    finally:
                        fail_destruction.set()
                    leader_error = leader.join()
                    follower_error = follower.join()
                    self.assertIs(leader_error, failure)
                    self.assertIs(gate.shutdown_error, failure)
                    self.assertIs(type(follower_error), model.ProtocolError)
                    self.assertEqual(f"shutdown failed: {failure}", str(follower_error))
                    with mock.patch.object(
                        model, "run_scenario", side_effect=lambda _: gate.begin_shutdown()
                    ), mock.patch("sys.stdout", new_callable=io.StringIO) as output, \
                            mock.patch("sys.stderr", new_callable=io.StringIO) as errors:
                        self.assertEqual(2, model.main(["enter-before-access"]))
                    self.assertEqual("", output.getvalue())
                    self.assertIn(str(failure), errors.getvalue())
                    self.assertNotIn("PASS", output.getvalue() + errors.getvalue())
                    destroy.assert_called_once_with(gate)
                    worker_join.assert_called_once_with(model.WAIT_SECONDS)
                self.assertEqual(("Closing", 0, 1, 0), (
                    gate.state, gate.active, gate.join_count, gate.ledger.destroy_count,
                ))
                self.assertTrue(all(count == 0 for count in gate.ledger.destroyed.values()))
                self.assertNotIn(("destroy", None), gate.trace)
                self.assertTrue(token.consumed and token.released)
                self.assertTrue(all(task.joined and not task.thread.is_alive() for task in f.tasks))
                self.assertFalse(gate.worker.is_alive())
                with self.assertRaisesRegex(model.ProtocolError, "admission not drained"):
                    gate.check_finished()

    def test_poison_after_access_permission_forbids_worker_and_original_fallback(self):
        for supported in (True, False):
            with self.subTest(supported=supported), model.Fixture() as f:
                gate = f.gate
                token = f.token()
                gate.poison()
                self.assertEqual(("Open", "Poisoned"), (gate.state, gate.health))
                job = gate.dispatch_or_fallback(token, supported=supported)
                self.assertIs(type(f.finish(token)), model.Declined)
                self.assertFalse(job.committed or job.backend_started)
                self.assertEqual((0, 0, {}), (
                    gate.backend_calls, gate.fallback_calls, gate.ledger.handles,
                ))
                with self.assertRaises(model.ProtocolError):
                    gate.register_producer("late")
                self.complete(f)

    def test_poison_during_closing_does_not_regress_lifecycle_or_bypass_drain(self):
        with model.Fixture() as f:
            gate = f.gate
            token = f.token()
            plan = f.plan(model.Result("DEVICE_LOST", 801), blocked=True)
            gate.dispatch_or_fallback(token, plan)
            model.wait_event(plan.entered, "inflight before closing poison")
            shutdown = f.start(gate.begin_shutdown)
            model.wait_event(gate.shutdown_waiting, "closing before poison")
            gate.poison()
            gate.poison()
            self.assertEqual(("Closing", "Poisoned", 0, 0), (
                gate.state, gate.health, gate.join_count, gate.ledger.destroy_count,
            ))
            self.assertIs(type(gate.enter(gate.generation)), model.Declined)
            plan.proceed.set()
            self.assertEqual(plan.result, f.finish(token))
            shutdown.join()
            with self.assertRaises(model.ProtocolError):
                gate.poison()
            self.assertEqual(("Closed", "Poisoned"), (gate.state, gate.health))
            f.check()

    def test_irrevocable_decision_before_poison_may_start_real_backend_after_poison(self):
        with model.Fixture() as f:
            gate = f.gate
            token = f.token()
            plan = f.plan(model.Result("REAL_ERROR_WITH_HANDLE", 901), commit_blocked=True)
            job = gate.dispatch_or_fallback(token, plan)
            model.wait_event(plan.committed, "decision before poison")
            self.assertFalse(plan.entered.is_set())
            self.assertEqual(0, gate.backend_calls)
            gate.poison()
            plan.dispatch_ready.set()
            self.assertEqual(plan.result, gate.consume_and_publish(token))
            self.assertEqual({token.serial: plan.result}, gate.ledger.handles)
            with self.assertRaises(model.ProtocolError):
                gate.dispatch_or_fallback(token, supported=False)
            with self.assertRaises(model.ProtocolError):
                gate.consume_and_publish(token)
            with self.assertRaises(model.ProtocolError):
                gate._invoke(job)
            self.assertEqual((1, 0), (gate.backend_calls, gate.fallback_calls))
            token.release()
            with self.assertRaises(model.ProtocolError):
                token.release()
            self.complete(f)

    def test_stale_generation_closed_and_poison_rejection_never_fall_back(self):
        with model.Fixture() as f:
            gate = f.gate
            for generation in (gate.generation - 1, True, float(gate.generation)):
                declined = gate.enter(generation)
                self.assertIs(type(declined), model.Declined)
                with self.assertRaises(model.ProtocolError):
                    gate.dispatch_or_fallback(declined, supported=False)
            self.complete(f)
            declined = gate.enter(gate.generation)
            with self.assertRaises(model.ProtocolError):
                gate.dispatch_or_fallback(declined, supported=False)
            self.assertEqual((0, 0, 0, []), (
                gate.backend_calls, gate.fallback_calls, gate.active_peak, gate.ledger.accesses,
            ))

    def test_queue_full_fallback_holds_token_through_publication_without_gate_lock(self):
        with model.Fixture() as f:
            gate = f.gate
            gate.pause_worker()
            first = f.token()
            gate.wait_queued(gate.dispatch_or_fallback(first))
            second = f.token()
            plan = f.plan(blocked=True)
            fallback = f.start(lambda: gate.dispatch_or_fallback(second, plan))
            model.wait_event(plan.entered, "original fallback still active")
            shutdown = f.start(gate.begin_shutdown)
            model.wait_event(gate.shutdown_waiting, "shutdown during fallback")
            gate.resume_worker()
            f.finish(first)
            self.assertEqual((1, 0), (gate.active, gate.ledger.destroy_count))
            plan.proceed.set()
            fallback.join()
            publishing = threading.Event()
            publish_release = threading.Event()
            raw_access = gate._access

            def access(token, owner):
                if token is second and owner == "manager":
                    publishing.set()
                    model.wait_event(publish_release, "map publication release")
                raw_access(token, owner)

            try:
                with mock.patch.object(gate, "_access", side_effect=access):
                    consumer = f.start(lambda: gate.consume_and_publish(second))
                    model.wait_event(publishing, "fallback publication paused")
                    with gate.cv:
                        self.assertEqual(("Closing", 1, 0, 0), (
                            gate.state, gate.active, gate.join_count, gate.ledger.destroy_count,
                        ))
                    publish_release.set()
                    self.assertEqual(plan.result, consumer.join())
            finally:
                publish_release.set()
            self.assertEqual(1, gate.active)
            second.release()
            shutdown.join()
            self.assertEqual((2, 1, 2),
                             (gate.backend_calls, gate.fallback_calls, gate.active_peak))
            f.check()


class CliTest(unittest.TestCase):
    def test_all_ten_fresh_processes_emit_exact_schema_and_counts(self):
        for row in EXPECTED:
            with self.subTest(scenario=row[0]):
                completed = execute(row[0])
                self.assertEqual(0, completed.returncode, completed.stderr)
                self.assertEqual("", completed.stderr)
                self.assertEqual(1, len(completed.stdout.splitlines()))
                result = model.validate_result(completed.stdout, row[0])
                self.assertEqual(case_result(*row), result)

    def test_aggregate_report_runs_exact_ten_and_records_sanitizer_not_run(self):
        before = {kind: resource.getrlimit(kind) for kind in (
            resource.RLIMIT_AS, resource.RLIMIT_CPU, resource.RLIMIT_FSIZE,
            resource.RLIMIT_CORE, resource.RLIMIT_NPROC,
        )}
        affinity = os.sched_getaffinity(0)
        completed = execute("--all")
        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertEqual("", completed.stderr)
        report = model.validate_report(completed.stdout)
        self.assertEqual([case_result(*row) for row in EXPECTED], report["cases"])
        self.assertEqual("NOT_RUN", report["thread_sanitizer"]["status"])
        self.assertIs(report["all_workers_joined"], True)
        self.assertEqual(before, {kind: resource.getrlimit(kind) for kind in before})
        self.assertEqual(affinity, os.sched_getaffinity(0))

    def test_bad_arguments_exit_two_without_pass_or_partial_stdout(self):
        for arguments in ((), ("unknown",), ("--help",), ("--all", "extra")):
            with self.subTest(arguments=arguments):
                completed = execute(*arguments)
                self.assertEqual(2, completed.returncode)
                self.assertEqual("", completed.stdout)
                self.assertTrue(completed.stderr.startswith("owner_protocol_mock: "))
                self.assertNotIn("PASS", completed.stdout)

    def test_internal_failure_or_wrong_schema_cannot_emit_partial_pass(self):
        for method, arguments, value in (
            ("run_scenario", [EXPECTED[0][0]], {"status": "OWNER_PROTOCOL_CASE_PASS"}),
            ("run_report", ["--all"], {"status": "OWNER_PROTOCOL_MODEL_PASS"}),
        ):
            with mock.patch.object(model, method, return_value=value), \
                    mock.patch("sys.stdout", new_callable=io.StringIO) as output, \
                    mock.patch("sys.stderr", new_callable=io.StringIO) as errors:
                self.assertEqual(2, model.main(arguments))
                self.assertEqual("", output.getvalue())
                self.assertIn("differ", errors.getvalue())
        with mock.patch.object(model, "run_scenario", side_effect=model.ProtocolError("broken")), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as output, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as errors:
            self.assertEqual(2, model.main([EXPECTED[0][0]]))
            self.assertEqual("", output.getvalue())
            self.assertIn("broken", errors.getvalue())

    def test_real_backend_exception_stops_worker_without_safe_destruction_claim(self):
        created = []
        original = model.OwnerProtocol

        def gate():
            value = original()
            created.append(value)
            return value

        with mock.patch.object(model, "OwnerProtocol", side_effect=gate), \
                mock.patch.object(model.BackendPlan, "invoke", side_effect=RuntimeError("backend broke")), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as output, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as errors:
            self.assertEqual(2, model.main(["enter-before-access"]))
        self.assertEqual("", output.getvalue())
        self.assertIn("backend broke", errors.getvalue())
        self.assertEqual(1, len(created))
        self.assertFalse(created[0].worker.is_alive())
        self.assertEqual(0, created[0].ledger.destroy_count)
        self.assertFalse(created[0].joined)

    def test_resource_bounds_never_raise_an_inherited_soft_or_hard_limit(self):
        for inherited in ((resource.RLIM_INFINITY, resource.RLIM_INFINITY), (128, 512)):
            with mock.patch.object(resource, "getrlimit", return_value=inherited), \
                    mock.patch.object(resource, "setrlimit") as limits, \
                    mock.patch.object(os, "sched_getaffinity", return_value={0, 1, 2}), \
                    mock.patch.object(os, "sched_setaffinity") as affinity:
                child_limits()
            for call in limits.call_args_list:
                soft, hard = call.args[1]
                self.assertLessEqual(soft, hard)
                if inherited[0] != resource.RLIM_INFINITY:
                    self.assertLessEqual(soft, inherited[0])
                    self.assertLessEqual(hard, inherited[1])
                self.assertNotEqual(resource.RLIMIT_NPROC, call.args[0])
            affinity.assert_called_once_with(0, [0, 1])


if __name__ == "__main__":
    unittest.main()
