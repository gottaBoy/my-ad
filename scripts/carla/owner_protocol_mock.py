#!/usr/bin/env python3
"""Standalone CPU owner admission model; no engine or driver imports."""

from collections import deque, namedtuple
import json
import sys
import threading


SCENARIOS = {
    "enter-before-access": (1, 0, 1),
    "cache-hit-covered": (1, 0, 1),
    "unsupported-fallback-covered": (1, 1, 1),
    "queue-full-fallback-covered": (2, 1, 2),
    "producer-close-race": (1, 0, 1),
    "shutdown-waits-consume": (1, 0, 1),
    "direct-destroy-shared-gate": (1, 0, 1),
    "generation-reject": (0, 0, 0),
    "poison-no-fallback": (1, 0, 1),
    "inflight-after-poison": (2, 1, 2),
}
BOUNDARIES = {
    "engine_integration": False,
    "gpu_runtime_tested": False,
    "carla_runtime_accepted": False,
    "fault_reproduced": False,
}
WAIT_SECONDS = 5
OWNERS = ("device", "manager", "layout", "module", "cache")
Result = namedtuple("Result", "status handle")
Declined = namedtuple("Declined", "reason")
SANITIZER = {
    "status": "NOT_RUN",
    "reason": "Python stdlib model; no instrumented native build was run",
}


class ProtocolError(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise ProtocolError(reason)


def wait_event(event, reason):
    require(event.wait(WAIT_SECONDS), f"latch timeout: {reason}")


def strict_json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ProtocolError(f"non-finite JSON constant: {value}")

    try:
        result = json.loads(
            data, object_pairs_hook=unique, parse_constant=invalid_constant
        )
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ProtocolError(f"invalid JSON: {error}") from error
    require(type(result) is dict, "JSON must be an object")
    return result


def expected_result(scenario):
    require(scenario in SCENARIOS, "unknown owner protocol scenario")
    backend, fallback, peak = SCENARIOS[scenario]
    return {
        "schema_version": 1,
        "status": "OWNER_PROTOCOL_CASE_PASS",
        "scenario": scenario,
        "backend_calls": backend,
        "fallback_calls": fallback,
        "active_peak": peak,
        "destroyed_after_join": True,
        **BOUNDARIES,
    }


def validate_result(data, scenario):
    result = strict_json(data)
    expected = expected_result(scenario)
    require(result == expected and all(
        type(result[key]) is type(value) for key, value in expected.items()
    ), "case JSON keys, types, values, or counts differ from contract")
    return result


class BackendPlan:
    """An actual invocation acknowledges entry before waiting on its latch."""

    def __init__(self, result=Result("OK", 101), *, blocked=False,
                 commit_blocked=False, callback=None):
        self.result = result
        self.callback = callback
        self.committed = threading.Event()
        self.dispatch_ready = threading.Event()
        self.entered = threading.Event()
        self.proceed = threading.Event()
        if not commit_blocked:
            self.dispatch_ready.set()
        if not blocked:
            self.proceed.set()

    def invoke(self):
        self.entered.set()
        wait_event(self.proceed, "backend release")
        if self.callback is not None:
            self.callback()
        return self.result


class OwnerLedger:
    def __init__(self):
        self.lock = threading.Lock()
        self.destroy_count = 0
        self.destroyed = {name: 0 for name in OWNERS}
        self.accesses = []
        self.handles = {}

    def destroy(self, gate):
        require(not self.destroy_count, "owner destruction attempted twice")
        require(gate.active == 0, "owner destruction while tokens are active")
        require(gate.joined and not gate.worker.is_alive(),
                "owner destruction before worker join")
        require(not gate.queue and not gate.running, "owner destruction before drain")
        require(all(token.released for token in gate.tokens),
                "owner destruction before outer token release")
        require(all(job.consumed for job in gate.jobs),
                "owner destruction before result consumption")
        self.destroy_count += 1
        for name in OWNERS:
            self.destroyed[name] += 1
        gate.trace.append(("destroy", None))


class Token:
    def __init__(self, gate, serial, producer):
        self.gate = gate
        self.serial = serial
        self.producer = producer
        self.phase = "entered"
        self.job = None
        self.disposition = None
        self.consumed = False
        self.released = False
        self.access_permitted = False
        self.consume_started = threading.Event()

    def release(self):
        self.gate.release(self)


class Job:
    def __init__(self, token, plan, route):
        self.token = token
        self.plan = plan
        self.route = route
        self.submitter = threading.get_ident()
        self.backend_thread = None
        self.committed = False
        self.backend_started = False
        self.terminal = False
        self.consumed = False
        self.result = None
        self.error = None


class OwnerProtocol:
    """The control block outlives raw owners; the CV lock is never a backend lock."""

    def __init__(self, *, generation=7, queue_capacity=1):
        require(type(generation) is int, "generation must be an integer")
        require(type(queue_capacity) is int and queue_capacity >= 1,
                "queue capacity must be a positive integer")
        self.cv = threading.Condition(threading.Lock())
        self.generation = generation
        self.producers = {"engine": True}
        self.state = "Open"
        self.health = "Healthy"
        self.active = self.active_peak = 0
        self.backend_calls = self.fallback_calls = 0
        self.tokens = []
        self.jobs = []
        self.queue = deque()
        self.queue_capacity = queue_capacity
        self.running = 0
        self.worker_paused = False
        self.stopping = False
        self.joined = False
        self.join_count = 0
        self.prepare_calls = 0
        self.shutdown_leader = False
        self.shutdown_error = None
        self.shutdown_started = threading.Event()
        self.shutdown_waiting = threading.Event()
        self.shutdown_follower_waiting = threading.Event()
        self.trace = []
        self.ledger = OwnerLedger()
        # Daemon status bounds failure exits; successful cases must explicitly join.
        self.worker = threading.Thread(
            target=self._work, name="owner-protocol-worker", daemon=True
        )
        self.worker.start()

    @property
    def poisoned(self):
        return self.health == "Poisoned"

    def _wait(self, predicate, reason):
        require(self.cv.wait_for(predicate, WAIT_SECONDS), f"condition timeout: {reason}")

    def register_producer(self, producer):
        with self.cv:
            require(self.state == "Open" and not self.poisoned,
                    "registration after admission closed or poison")
            require(producer not in self.producers, "producer already registered")
            self.producers[producer] = True

    def close_producer(self, producer):
        with self.cv:
            require(producer in self.producers, "unregistered producer")
            self.producers[producer] = False
            self.trace.append(("close_producer", producer))
            self.cv.notify_all()

    def enter(self, generation, producer="engine"):
        with self.cv:
            if type(generation) is not int or generation != self.generation:
                return Declined("stale generation")
            if self.state != "Open" or self.poisoned:
                return Declined("poisoned" if self.poisoned else "admission closed")
            if not self.producers.get(producer, False):
                return Declined("producer closed or unregistered")
            token = Token(self, len(self.tokens), producer)
            self.tokens.append(token)
            self.active += 1
            self.active_peak = max(self.active_peak, self.active)
            self.trace.append(("enter", token.serial))
            return token

    def _live(self, token):
        require(isinstance(token, Token) and token.gate is self,
                "owner access requires this gate's outer token")
        require(token in self.tokens and not token.released,
                "outer token is not live")
        require(self.ledger.destroy_count == 0, "raw owner is already destroyed")

    def _access(self, token, owner):
        # Raw work uses its own lock, never the admission/shutdown mutex.
        with self.ledger.lock:
            self._live(token)
            require(token.access_permitted, "raw access before first-access permission")
            require(owner in OWNERS, "unknown raw owner")
            self.ledger.accesses.append((token.serial, token.phase, owner))
            self.trace.append(("access", token.serial))

    def first_access_permission(self, token):
        with self.cv:
            self._live(token)
            require(token.phase == "entered", "first-access decision must follow admission once")
            # Shutdown between enter and the very first raw access cancels explicitly.
            if self.state != "Open" or self.poisoned:
                token.disposition = Declined(
                    "poisoned" if self.poisoned else "closed before first owner access"
                )
                token.phase = "declined"
                return token.disposition
            token.access_permitted = True
            token.phase = "permitted"
            self.trace.append(("permit", token.serial))
            return token

    def capture_and_access(self, token, *, cache_hit=False):
        with self.cv:
            self._live(token)
        if token.phase == "entered":
            disposition = self.first_access_permission(token)
            if type(disposition) is Declined:
                return disposition
        with self.cv:
            self._live(token)
            require(token.phase == "permitted", "capture requires first-access permission")
        for owner in OWNERS:
            self._access(token, owner)
        with self.cv:
            token.phase = "captured"
            self.trace.append(("cache_hit" if cache_hit else "capture", token.serial))
            return token

    def pause_worker(self):
        with self.cv:
            require(not self.queue and self.running == 0, "pause requires idle worker")
            require(self.state == "Open", "pause after close")
            self.worker_paused = True

    def resume_worker(self):
        with self.cv:
            self.worker_paused = False
            self.cv.notify_all()

    def wait_queued(self, job):
        with self.cv:
            self._wait(lambda: job in self.queue, "queued job")

    def _decline(self, job, reason):
        require(not job.committed, "cannot revoke an irrevocable decision")
        job.result = Declined(reason)
        job.terminal = True
        self.cv.notify_all()

    def _commit(self, job):
        self._live(job.token)
        require(not self.poisoned, "new dispatch decision after poison")
        require(not job.committed and not job.terminal, "dispatch decision repeated")
        job.committed = True
        self.trace.append(("commit", job.token.serial))
        job.plan.committed.set()

    def dispatch_or_fallback(self, token, plan=None, *, supported=True):
        plan = BackendPlan() if plan is None else plan
        with self.cv:
            self._live(token)
            require(token.phase == "captured", "dispatch requires one completed capture")
            token.phase = "dispatched"
            route = ("unsupported" if not supported else
                     "queue-full" if len(self.queue) >= self.queue_capacity else "worker")
            job = Job(token, plan, route)
            token.job = job
            self.jobs.append(job)
            if self.poisoned:
                self._decline(job, "poisoned")
                return job
            if route == "worker":
                self.queue.append(job)
                self.cv.notify_all()
                return job
            self._commit(job)
        self._invoke(job)
        return job

    def _invoke(self, job):
        with self.cv:
            self._live(job.token)
            require(job.committed and not job.backend_started,
                    "backend requires one irrevocable dispatch decision")
        # Backend and callbacks may acquire the admission lock during shutdown.
        try:
            wait_event(job.plan.dispatch_ready, "committed backend start")
            with self.cv:
                self._live(job.token)
                require(not job.backend_started, "backend invoked twice")
                expected_thread = self.worker.ident if job.route == "worker" else job.submitter
                require(threading.get_ident() == expected_thread,
                        "backend ran outside worker or original fallback caller")
                job.backend_thread = threading.get_ident()
                job.backend_started = True
                self.backend_calls += 1
                self.fallback_calls += int(job.route != "worker")
                self.trace.append(("backend", job.token.serial))
            result = job.plan.invoke()
            require(type(result) is Result, "backend must return its real status and handle")
        except BaseException as error:
            with self.cv:
                job.error = error
                job.terminal = True
                self.cv.notify_all()
        else:
            with self.cv:
                job.result = result
                job.terminal = True
                self.cv.notify_all()

    def _work(self):
        while True:
            with self.cv:
                self.cv.wait_for(
                    lambda: self.stopping or (self.queue and not self.worker_paused)
                )
                if self.stopping and not self.queue:
                    return
                job = self.queue.popleft()
                if self.poisoned:
                    self._decline(job, "poisoned queued job")
                    continue
                self._commit(job)
                self.running += 1
            try:
                self._invoke(job)
            finally:
                with self.cv:
                    self.running -= 1
                    self.cv.notify_all()

    def wait_terminal(self, job):
        with self.cv:
            require(job in self.jobs, "unknown job")
            self._wait(lambda: job.terminal, "job completion")
            if job.error is not None:
                raise ProtocolError(f"backend failed: {job.error}") from job.error
            return job.result

    def consume_and_publish(self, token):
        with self.cv:
            self._live(token)
            require(not token.consumed, "result already consumed")
            phase = token.phase
            require(phase in ("dispatched", "declined"),
                    "consume requires dispatch or cancellation")
            token.phase = "consuming"
            token.consume_started.set()
            if phase == "declined":
                result = token.disposition
            else:
                job = token.job
                self._wait(lambda: job.terminal, "consume terminal result")
                require(job.error is None, f"backend failed: {job.error}")
                require(not job.consumed, "job consumed twice")
                result = job.result
                if type(result) is Result:
                    require(job.committed and job.backend_started, "result without backend")
                else:
                    require(type(result) is Declined and not job.committed,
                            "invalid cancellation disposition")
        if type(result) is Result:
            self._access(token, "manager")
            with self.ledger.lock:
                require(token.serial not in self.ledger.handles, "duplicate handle publication")
                self.ledger.handles[token.serial] = result
                self.trace.append(("publish", token.serial))
        with self.cv:
            self._live(token)
            if token.job is not None:
                job = token.job
                job.consumed = True
            token.consumed = True
            token.phase = "consumed"
            self.trace.append(("consume", token.serial))
            return result

    def release(self, token):
        with self.cv:
            self._live(token)
            require(token.consumed, "release before result consumption/publication")
            token.released = True
            token.phase = "released"
            self.active -= 1
            self.trace.append(("release", token.serial))
            self.cv.notify_all()

    def poison(self):
        with self.cv:
            require(self.state != "Closed", "poison after owner destruction")
            self.health = "Poisoned"
            for producer in self.producers:
                self.producers[producer] = False
            while self.queue:
                self._decline(self.queue.popleft(), "poisoned queued job")
            self.trace.append(("poison", None))
            self.cv.notify_all()

    def destroy_owner(self):
        with self.cv:
            self.ledger.destroy(self)

    def begin_shutdown(self):
        with self.cv:
            if self.state == "Closed":
                return
            if self.shutdown_leader:
                self.shutdown_follower_waiting.set()
                self._wait(
                    lambda: self.state == "Closed" or self.shutdown_error is not None,
                    "concurrent shutdown",
                )
                require(self.shutdown_error is None, f"shutdown failed: {self.shutdown_error}")
                return
            self.shutdown_leader = True
            self.state = "Closing"
            for producer in self.producers:
                self.producers[producer] = False
            self.trace.append(("close", None))
            self.shutdown_started.set()
        try:
            with self.cv:
                if self.active:
                    self.shutdown_waiting.set()
                self._wait(lambda: self.active == 0, "outer token drain")
                self.stopping = True
                self.worker_paused = False
                self.cv.notify_all()
            self.worker.join(WAIT_SECONDS)
            require(not self.worker.is_alive(), "worker join timed out")
            with self.cv:
                self.joined = True
                self.join_count += 1
                self.trace.append(("join", None))
                self.ledger.destroy(self)
                self.state = "Closed"
                self.cv.notify_all()
        except BaseException as error:
            with self.cv:
                self.shutdown_error = error
                self.cv.notify_all()
            raise

    def prepare_for_destroy(self):
        with self.cv:
            self.prepare_calls += 1
        self.begin_shutdown()

    def direct_destroy(self):
        self.begin_shutdown()

    def check_finished(self):
        with self.cv:
            require(self.state == "Closed" and self.active == 0, "admission not drained")
            require(self.joined and self.join_count == 1 and not self.worker.is_alive(),
                    "worker not joined exactly once")
            require(self.ledger.destroy_count == 1 and
                    all(count == 1 for count in self.ledger.destroyed.values()),
                    "owner ledger is not destroyed exactly once")
            require(all(token.consumed and token.released for token in self.tokens),
                    "outer operation did not finish")
            require(all(job.terminal and job.consumed for job in self.jobs),
                    "accepted job did not finish consumption")
            require(all(
                job.backend_thread == (self.worker.ident if job.route == "worker"
                                       else job.submitter)
                for job in self.jobs if job.backend_started
            ), "backend or original-thread fallback changed execution thread")
            require(not self.queue and self.running == 0, "worker not drained")
            for token in self.tokens:
                start = self.trace.index(("enter", token.serial))
                end = self.trace.index(("release", token.serial))
                accesses = [i for i, entry in enumerate(self.trace)
                            if entry == ("access", token.serial)]
                require(all(start < i < end for i in accesses), "access outside outer token")
                if accesses:
                    permit = self.trace.index(("permit", token.serial))
                    require(start < permit < min(accesses), "raw access preceded permission")
            require(self.trace.index(("join", None)) < self.trace.index(("destroy", None)),
                    "destruction preceded join")


class Task:
    def __init__(self, function):
        self.error = None
        self.result = None
        self.joined = False

        def run():
            try:
                self.result = function()
            except BaseException as error:
                self.error = error

        self.thread = threading.Thread(target=run, name="owner-protocol-caller", daemon=True)
        self.thread.start()

    def join(self):
        self.thread.join(WAIT_SECONDS)
        require(not self.thread.is_alive(), "caller thread join timed out")
        self.joined = True
        if self.error is not None:
            raise ProtocolError(f"caller failed: {self.error}") from self.error
        return self.result


class Fixture:
    """Failure cleanup stops threads; it never invents safe destruction evidence."""

    def __init__(self):
        self.gate = OwnerProtocol()
        self.tasks = []
        self.plans = []

    def __enter__(self):
        return self

    def plan(self, *args, **kwargs):
        plan = BackendPlan(*args, **kwargs)
        self.plans.append(plan)
        return plan

    def start(self, function):
        task = Task(function)
        self.tasks.append(task)
        return task

    def token(self, *, capture=True, cache_hit=False):
        token = self.gate.enter(self.gate.generation)
        require(type(token) is Token, "unexpected admission rejection")
        if capture:
            require(self.gate.capture_and_access(token, cache_hit=cache_hit) is token,
                    "unexpected capture rejection")
        return token

    def finish(self, token):
        result = self.gate.consume_and_publish(token)
        token.release()
        return result

    def check(self):
        require(all(task.joined and not task.thread.is_alive() for task in self.tasks),
                "caller thread not joined")
        self.gate.check_finished()

    def __exit__(self, kind, error, traceback):
        if kind is None:
            return
        for plan in self.plans:
            plan.dispatch_ready.set()
            plan.proceed.set()
        with self.gate.cv:
            self.gate.worker_paused = False
            self.gate.stopping = True
            self.gate.cv.notify_all()
        for task in self.tasks:
            task.thread.join(WAIT_SECONDS)
        self.gate.worker.join(WAIT_SECONDS)


def _simple(fixture, scenario):
    gate = fixture.gate
    token = fixture.token(cache_hit=scenario == "cache-hit-covered")
    gate.dispatch_or_fallback(token, supported=scenario != "unsupported-fallback-covered")
    require(fixture.finish(token) == Result("OK", 101), "result/handle changed")


def _queue_full(fixture):
    gate = fixture.gate
    gate.pause_worker()
    first = fixture.token()
    queued = gate.dispatch_or_fallback(first)
    gate.wait_queued(queued)
    second = fixture.token()
    fallback = gate.dispatch_or_fallback(second)
    require(fallback.route == "queue-full" and fallback.committed, "queue did not decline safely")
    fixture.finish(second)
    gate.resume_worker()
    fixture.finish(first)


def _producer_close(fixture):
    gate = fixture.gate
    token = fixture.token(capture=False)
    closed = fixture.start(lambda: gate.close_producer("engine"))
    closed.join()
    require(type(gate.enter(gate.generation)) is Declined, "closed producer admitted work")
    require(gate.capture_and_access(token) is token, "producer close revoked existing token")
    gate.dispatch_or_fallback(token)
    fixture.finish(token)


def _shutdown_waits(fixture, *, direct=False):
    gate = fixture.gate
    token = fixture.token()
    callback_ran = threading.Event()

    def callback():
        with gate.cv:
            require(gate.state == "Closing" and gate.active == 1,
                    "callback did not reenter during active shutdown")
            callback_ran.set()

    plan = fixture.plan(blocked=True, callback=callback)
    job = gate.dispatch_or_fallback(token, plan)
    wait_event(plan.entered, "backend entered before shutdown")
    shutdown = fixture.start(gate.direct_destroy if direct else gate.begin_shutdown)
    wait_event(gate.shutdown_waiting, "shutdown waits for active token")
    require(gate.ledger.destroy_count == 0 and not gate.joined, "shutdown completed too early")
    if direct:
        require(gate.prepare_calls == 0, "direct destroy depended on Prepare analogue")
    plan.proceed.set()
    gate.wait_terminal(job)
    wait_event(callback_ran, "callback reentry")
    require(gate.active == 1 and not token.consumed and not gate.joined,
            "terminal job was mistaken for consumed outer operation")
    gate.consume_and_publish(token)
    require(gate.active == 1 and gate.ledger.destroy_count == 0,
            "publication released outer admission early")
    token.release()
    shutdown.join()
    gate.prepare_for_destroy()
    gate.direct_destroy()
    require(gate.join_count == 1, "idempotent shutdown joined twice")


def _poison_future(fixture):
    gate = fixture.gate
    first = fixture.token()
    plan = fixture.plan(Result("DEVICE_LOST", 501), callback=gate.poison)
    gate.dispatch_or_fallback(first, plan)
    require(fixture.finish(first) == plan.result, "triggering loss result/handle changed")
    require(type(gate.enter(gate.generation)) is Declined, "poison admitted future work")
    require(gate.backend_calls == 1 and gate.fallback_calls == 0, "poison created a backend call")


def _inflight_poison(fixture):
    gate = fixture.gate
    first = fixture.token()
    worker_plan = fixture.plan(Result("DEVICE_LOST", 501), blocked=True)
    worker_job = gate.dispatch_or_fallback(first, worker_plan)
    wait_event(worker_plan.entered, "irrevocable worker call")
    second = fixture.token()
    fallback_plan = fixture.plan(
        Result("REAL_PARTIAL_RESULT", 502), blocked=True, commit_blocked=True
    )
    fallback = fixture.start(
        lambda: gate.dispatch_or_fallback(second, fallback_plan, supported=False)
    )
    wait_event(fallback_plan.committed, "irrevocable fallback decision")
    gate.poison()
    require(worker_job.committed and second.job.committed, "calls not committed before poison")
    require(type(gate.enter(gate.generation)) is Declined, "poison admitted new backend work")
    require(not fallback_plan.entered.is_set(), "fallback started before ordered poison")
    fallback_plan.dispatch_ready.set()
    worker_plan.proceed.set()
    fallback_plan.proceed.set()
    fallback.join()
    require(fixture.finish(first) == worker_plan.result, "inflight worker status/handle replaced")
    require(fixture.finish(second) == fallback_plan.result, "inflight fallback status/handle replaced")
    require(gate.ledger.handles == {first.serial: worker_plan.result,
                                   second.serial: fallback_plan.result},
            "real handles were not published exactly once")
    require(gate.backend_calls == 2, "inflight completion started another backend call")


def run_scenario(scenario):
    require(scenario in SCENARIOS, "unknown owner protocol scenario")
    with Fixture() as fixture:
        gate = fixture.gate
        if scenario in ("enter-before-access", "cache-hit-covered", "unsupported-fallback-covered"):
            _simple(fixture, scenario)
        elif scenario == "queue-full-fallback-covered":
            _queue_full(fixture)
        elif scenario == "producer-close-race":
            _producer_close(fixture)
        elif scenario == "shutdown-waits-consume":
            _shutdown_waits(fixture)
        elif scenario == "direct-destroy-shared-gate":
            _shutdown_waits(fixture, direct=True)
        elif scenario == "generation-reject":
            require(type(gate.enter(gate.generation - 1)) is Declined,
                    "stale generation admitted")
            require(not gate.ledger.accesses and not gate.jobs, "stale generation accessed owner")
        elif scenario == "poison-no-fallback":
            _poison_future(fixture)
        elif scenario == "inflight-after-poison":
            _inflight_poison(fixture)
        gate.begin_shutdown()
        fixture.check()
        result = {
            "schema_version": 1,
            "status": "OWNER_PROTOCOL_CASE_PASS",
            "scenario": scenario,
            "backend_calls": gate.backend_calls,
            "fallback_calls": gate.fallback_calls,
            "active_peak": gate.active_peak,
            "destroyed_after_join": True,
            **BOUNDARIES,
        }
        return validate_result(json.dumps(result, allow_nan=False), scenario)


def expected_report():
    return {
        "schema_version": 1,
        "status": "OWNER_PROTOCOL_MODEL_PASS",
        "thread_sanitizer": dict(SANITIZER),
        "all_workers_joined": True,
        **BOUNDARIES,
        "cases": [expected_result(scenario) for scenario in SCENARIOS],
    }


def validate_report(data):
    report = strict_json(data)
    expected = expected_report()
    require(report == expected and all(type(report[key]) is type(value)
                                      for key, value in expected.items()),
            "model report keys, types, values, or case set differ")
    for case, scenario in zip(report["cases"], SCENARIOS):
        validate_result(json.dumps(case, allow_nan=False), scenario)
    return report


def run_report():
    report = expected_report()
    report["cases"] = [run_scenario(scenario) for scenario in SCENARIOS]
    return validate_report(json.dumps(report, allow_nan=False))


def main(arguments=None):
    arguments = sys.argv[1:] if arguments is None else arguments
    try:
        require(len(arguments) == 1, "usage: owner_protocol_mock.py SCENARIO | --all")
        result = run_report() if arguments[0] == "--all" else run_scenario(arguments[0])
        encoded = json.dumps(result, allow_nan=False)
        if arguments[0] == "--all":
            validate_report(encoded)
        else:
            validate_result(encoded, arguments[0])
        output = json.dumps(result, separators=(",", ":"), allow_nan=False)
    except (Exception, KeyboardInterrupt) as error:
        print(f"owner_protocol_mock: {error}", file=sys.stderr)
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
