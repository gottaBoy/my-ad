"""Private bounded CPU process fixture supervisor; no real server launcher.

This module has no CLI. The only launch is a fixed isolated Python child below.
There is no command/path/environment/backend injection and no CARLA import.
An actual reviewed server argv/ELF, process-tree watchdog and budget are unbound.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import resource
import selectors
import signal
import subprocess
import sys
import time


MODES = ("normal", "no-ready", "bad-ready", "exit7", "crash", "ignore-term",
         "log-overflow", "descendant")
READY_SECONDS, GRACE_SECONDS, STOP_SECONDS = 0.75, 0.15, 0.75
LOG_BYTES = 8192
DESCENDANT_SECONDS = 0.2
LIMITS = {"affinity_cpus": 2, "address_space_bytes": 1024**3, "core_bytes": 0,
          "cpu_seconds": 5, "file_bytes": 4 * 1024**2}


def _cpu_limits():
    os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:LIMITS["affinity_cpus"]])
    for kind, bound in ((resource.RLIMIT_AS, LIMITS["address_space_bytes"]),
                        (resource.RLIMIT_CORE, 0), (resource.RLIMIT_CPU, LIMITS["cpu_seconds"]),
                        (resource.RLIMIT_FSIZE, LIMITS["file_bytes"])):
        soft, hard = resource.getrlimit(kind)
        hard = bound if hard == resource.RLIM_INFINITY else min(hard, bound)
        soft = hard if soft == resource.RLIM_INFINITY else min(soft, hard)
        resource.setrlimit(kind, (soft, hard))


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate readiness key")
        result[key] = value
    return result


class _CPUFixtureSupervisor:
    """One owned process session, finite readiness, drain, stop and raw exit."""

    def __init__(self, mode):
        if mode not in MODES:
            raise ValueError("unsupported fixed CPU fixture mode")
        self.mode, self.process, self.selector, self.started = mode, None, None, None
        self.logs = {"stdout": bytearray(), "stderr": bytearray()}
        self._owned_session = None
        self._last_wait_status = None
        self._wait_lost = False
        self.record = {
            "schema_version": 1, "kind": "CPU_PROCESS_FIXTURE", "mode": mode,
            "pid": None, "process_group": None, "descendants": [],
            "start_exit": None, "stop_exit": None, "server_exit": None,
            "ready": False, "timed_out": False, "forced_kill": False,
            "reaped": False, "group_absent": False, "wait_ownership_lost": False,
            "stdout_hex": "", "stderr_hex": "", "stdout_truncated": False, "stderr_truncated": False,
            "observed_limits": None, "limits": copy.deepcopy(LIMITS),
            "errors": [], "events": [], "wall_seconds": None,
        }

    def _error(self, stage, error):
        self.record["errors"].append({"stage": stage, "type": type(error).__name__,
                                      "message": str(error)[:2048]})

    def start(self):
        if self.process is not None or self.started is not None:
            raise ValueError("CPU fixture supervisor is single-use")
        self.started = time.monotonic()
        # The source and mode are fixed by this module, never by a CLI/config.
        command = [sys.executable, "-I", "-S", "-B", "-c",
                   "import runpy,sys;runpy.run_path(sys.argv[1])['_cpu_fixture_child'](sys.argv[2])",
                   str(Path(__file__).resolve()), self.mode]
        environment = {"PATH": os.defpath, "LANG": "C", "LC_ALL": "C", "TZ": "UTC"}
        try:
            self.process = subprocess.Popen(
                command, cwd=Path(__file__).resolve().parent, env=environment,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                start_new_session=True, close_fds=True, preexec_fn=_cpu_limits)
            self.record["pid"] = self.record["process_group"] = self.process.pid
            identity = (self.process.pid, os.getpgid(self.process.pid), os.getsid(self.process.pid))
            if identity != (self.process.pid,) * 3:
                raise ValueError("fixed child did not establish the owned session/group")
            self._owned_session = identity
            self.record["events"].append("spawn")
            self.selector = selectors.DefaultSelector()
            for name in ("stdout", "stderr"):
                stream = getattr(self.process, name)
                os.set_blocking(stream.fileno(), False)
                self.selector.register(stream, selectors.EVENT_READ, name)
            self.record["start_exit"] = 0
            return 0
        except Exception as error:
            self._error("spawn", error)
            raise

    def _drain(self, seconds=0.0):
        if self.selector is None:
            return
        for key, _ in self.selector.select(max(0.0, min(0.05, seconds))):
            name = key.data
            try:
                block = os.read(key.fileobj.fileno(), 4096)
            except BlockingIOError:
                continue
            if not block:
                self.selector.unregister(key.fileobj)
                continue
            remaining = LOG_BYTES - len(self.logs[name])
            self.logs[name].extend(block[:remaining])
            if len(block) > remaining and not self.record[name + "_truncated"]:
                self.record[name + "_truncated"] = True
                self._error("log-limit", ValueError(name + " truncated at fixed byte bound"))

    def _alive(self):
        if self.process is None:
            return False
        try:
            os.killpg(self.process.pid, 0)
            return True
        except ProcessLookupError:
            return False

    def _peek_exit(self):
        # WNOWAIT keeps the actual Popen child, including a dead leader, as the
        # kernel identity anchor until all group signals have been attempted.
        if self._wait_lost or self.record["reaped"]:
            return self._last_wait_status
        if self.process.returncode is not None:
            self._lose_wait(ValueError("Popen returncode without this supervisor's wait status"))
            return self._last_wait_status
        try:
            value = os.waitid(os.P_PID, self.process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        except ChildProcessError as error:
            self._lose_wait(error)
            return self._last_wait_status
        if value is None:
            return self._last_wait_status
        if value.si_code not in (os.CLD_EXITED, os.CLD_KILLED, os.CLD_DUMPED):
            raise ValueError("unexpected final waitid status")
        return self._observe_wait(value.si_status if value.si_code == os.CLD_EXITED else -value.si_status)

    def _lose_wait(self, error):
        self._owned_session = None
        if not self._wait_lost:
            self._wait_lost = self.record["wait_ownership_lost"] = True
            self._error("group-ownership", error)

    def _observe_wait(self, status):
        if self._last_wait_status is not None and self._last_wait_status != status:
            self._lose_wait(ValueError("kernel wait status changed"))
        else:
            self._last_wait_status = self.record["server_exit"] = status
        return self._last_wait_status

    def _reap(self):
        # Popen.poll synthesizes 0 on ECHILD; only a real owned waitpid status
        # may certify our reap or populate the Popen bookkeeping field.
        if self._wait_lost or self.record["reaped"]:
            return
        lock = self.process._waitpid_lock
        if not lock.acquire(False):
            self._lose_wait(ValueError("wait ownership lock unavailable"))
            return
        try:
            if self.process.returncode is not None:
                self._lose_wait(ValueError("Popen was waited outside this supervisor"))
                return
            try:
                pid, status = os.waitpid(self.process.pid, os.WNOHANG)
            except ChildProcessError as error:
                self._lose_wait(error)
                return
            if pid == self.process.pid:
                code = os.waitstatus_to_exitcode(status)
                self._observe_wait(code)
                if not self._wait_lost:
                    self.record["reaped"] = True
                    self.process.returncode = code
                    self._owned_session = None
            elif pid != 0:
                self._lose_wait(ValueError("waitpid returned another child"))
        finally:
            lock.release()

    def _owns_group(self):
        pid = self.process.pid
        if self._wait_lost or self._owned_session != (pid,) * 3:
            return False
        try:
            return os.getpgid(pid) == pid and os.getsid(pid) == pid
        except OSError:
            return False

    def _readiness(self):
        raw = bytes(self.logs["stdout"])
        if b"\n" not in raw:
            return False
        line = raw.split(b"\n", 1)[0]
        if len(line) > 1024:
            raise ValueError("readiness line bound")
        value = json.loads(line, object_pairs_hook=_pairs)
        if type(value) is not dict or set(value) != {"kind", "version", "pid", "child", "limits"}:
            raise ValueError("readiness fields")
        if value["kind"] != "T9_CPU_FIXTURE_READY" or type(value["version"]) is not int or value["version"] != 1:
            raise ValueError("readiness identity")
        if type(value["pid"]) is not int or value["pid"] != self.process.pid:
            raise ValueError("readiness PID mismatch")
        child = value["child"]
        if child is not None and (type(child) is not int or child <= 0 or self.mode != "descendant"):
            raise ValueError("readiness child identity")
        limits = value["limits"]
        if type(limits) is not dict or set(limits) != set(LIMITS):
            raise ValueError("observed limit fields")
        for name, observed in limits.items():
            if type(observed) is not int or not 0 <= observed <= LIMITS[name]:
                raise ValueError("child inherited resource bound " + name)
        if limits["affinity_cpus"] < 1:
            raise ValueError("child affinity")
        self.record["observed_limits"] = limits
        self.record["descendants"] = [] if child is None else [child]
        self.record["ready"] = True
        self.record["events"].append("ready")
        return True

    def wait_ready(self, deadline):
        if self.process is None:
            raise ValueError("CPU fixture has not started")
        deadline = min(deadline, self.started + READY_SECONDS)
        try:
            while time.monotonic() < deadline:
                self._drain(min(0.05, deadline - time.monotonic()))
                if self.record["errors"]:
                    raise ValueError("CPU fixture log failure")
                if self._readiness():
                    return
                observed_exit = self._peek_exit()
                if observed_exit is not None:
                    raise ValueError("CPU fixture exited before readiness: " + str(observed_exit))
            self.record["timed_out"] = True
            raise TimeoutError("fixed CPU fixture readiness deadline")
        except Exception as error:
            self._error("readiness", error)
            raise

    def _signal(self, number):
        if not self._owns_group():
            self._error("group-ownership", ValueError("owned session/group identity unconfirmed; no signal sent"))
            return False
        try:
            os.killpg(self.process.pid, number)
            self.record["events"].append("term" if number == signal.SIGTERM else "kill")
            return True
        except ProcessLookupError:
            return False

    def stop(self, deadline):
        if self.record["stop_exit"] is not None:
            return self.record["stop_exit"]
        if self.process is None:
            raise ValueError("no owned CPU fixture process")
        errors_before, reported, drain_available = len(self.record["errors"]), set(), True

        def attempt(stage, function):
            try:
                return True, function()
            except (Exception, KeyboardInterrupt) as error:
                if stage not in reported:
                    self._error(stage, error)
                    reported.add(stage)
                return False, None

        def remaining(bound):
            ok, now = attempt("stop-clock", time.monotonic)
            return max(0.0, bound - now) if ok else 0.0

        def drain(seconds):
            nonlocal drain_available
            if drain_available:
                drain_available, _ = attempt("stop-drain", lambda: self._drain(seconds))
            if not drain_available and seconds > 0:
                attempt("stop-pause", lambda: time.sleep(min(0.01, seconds)))

        ok, now = attempt("stop-clock", time.monotonic)
        deadline = min(deadline, now + STOP_SECONDS) if ok else float("-inf")
        grace = min(deadline, now + GRACE_SECONDS) if ok else deadline
        _, observed_exit = attempt("stop-wait", self._peek_exit)
        exited_before_stop = observed_exit is not None
        _, alive = attempt("stop-group-before", self._alive)
        if remaining(deadline) > 0 and alive is not False:
            attempt("stop-term", lambda: self._signal(signal.SIGTERM))
        for _ in range(64):
            seconds = remaining(grace)
            if seconds <= 0:
                break
            _, observed_exit = attempt("stop-wait", self._peek_exit)
            if observed_exit == 0 and not exited_before_stop:
                break
            if observed_exit is not None and self.mode != "descendant":
                break
            drain(min(0.02, seconds))
        _, observed_exit = attempt("stop-wait", self._peek_exit)
        survivors_possible = observed_exit is None or (
            self.mode == "descendant" and (exited_before_stop or observed_exit != 0))
        _, alive = attempt("stop-group-before-kill", self._alive)
        if remaining(deadline) > 0 and survivors_possible and alive is not False:
            self.record["timed_out"] = True
            self._error("stop-timeout", TimeoutError("graceful CPU fixture stop deadline"))
            ok, delivered = attempt("stop-kill", lambda: self._signal(signal.SIGKILL))
            self.record["forced_kill"] = ok and delivered is True
        for _ in range(64):
            seconds = remaining(deadline)
            if seconds <= 0:
                break
            drain(min(0.02, seconds))
            _, observed_exit = attempt("stop-wait", self._peek_exit)
            if observed_exit is not None or self._wait_lost:
                break
        attempt("stop-final-wait", self._peek_exit)
        attempt("stop-reap", self._reap)
        ok, alive = attempt("stop-group-final", self._alive)
        self.record["group_absent"] = ok and alive is False
        self.record["server_exit"] = self._last_wait_status
        self.record["events"].append("reaped" if self.record["reaped"] else "reap-unconfirmed")
        self.record["events"].append("group-absent" if self.record["group_absent"] else "group-unconfirmed")
        for _ in range(8):
            if not drain_available:
                break
            ok, pending = attempt("stop-selector-state", lambda: self.selector.get_map() if self.selector else {})
            if not ok or not pending:
                break
            drain(0.0)
        if not self.record["reaped"] or not self.record["group_absent"]:
            self._error("cleanup", ValueError("CPU fixture process/group cleanup unconfirmed"))
        for name in ("stdout", "stderr"):
            ok, raw = attempt("stop-log-" + name, lambda name=name: bytes(self.logs[name]).hex())
            if ok:
                self.record[name + "_hex"] = raw
        # No pipe or selector is closed until termination, wait and evidence
        # collection have each had their independent bounded attempt.
        for name in ("stdout", "stderr"):
            attempt("stop-close-" + name, lambda name=name: getattr(self.process, name).close())
        if self.selector is not None:
            attempt("stop-close-selector", self.selector.close)
        ok, wall = attempt("stop-wall", lambda: time.monotonic() - self.started)
        if ok:
            self.record["wall_seconds"] = wall
        complete = (self.record["reaped"] and self.record["group_absent"] and not self._wait_lost
                    and not self.record["forced_kill"] and len(self.record["errors"]) == errors_before)
        self.record["stop_exit"] = 0 if complete else 124
        return self.record["stop_exit"]

    def raw_exit(self):
        if self.process is None:
            return None
        return self._last_wait_status if self.record["reaped"] or self._wait_lost else self._peek_exit()

    def evidence(self):
        return copy.deepcopy(self.record)


def _cpu_fixture_child(mode):
    if mode not in MODES:
        raise ValueError("unsupported fixed CPU child mode")
    signal.alarm(3)
    child = None
    if mode == "descendant":
        child = os.fork()
        if child == 0:
            # alarm timers are not inherited across fork; bound this branch
            # independently and exit while the fixed parent remains its reaper.
            signal.alarm(1)
            time.sleep(DESCENDANT_SECONDS)
            os._exit(0)

    def finish(signum, frame):
        if child is not None:
            waited, status = os.waitpid(child, 0)
            os.write(1, (json.dumps({"kind": "T9_CPU_DESCENDANT_REAPED", "pid": waited,
                                     "status": status}, sort_keys=True) + "\n").encode())
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, signal.SIG_IGN if mode == "ignore-term" else finish)
    if mode == "exit7":
        os.write(2, b"CPU fixture intentional exit 7\n")
        raise SystemExit(7)
    if mode == "crash":
        os.write(2, b"CPU fixture intentional abrupt SIGKILL\n")
        os.kill(os.getpid(), signal.SIGKILL)
    if mode == "bad-ready":
        os.write(1, b"CPU fixture malformed readiness\n")
    elif mode == "log-overflow":
        os.write(1, b"x" * (LOG_BYTES + 4096))
    elif mode != "no-ready":
        observed = {"affinity_cpus": len(os.sched_getaffinity(0))}
        for name, kind in (("address_space_bytes", resource.RLIMIT_AS), ("core_bytes", resource.RLIMIT_CORE),
                           ("cpu_seconds", resource.RLIMIT_CPU), ("file_bytes", resource.RLIMIT_FSIZE)):
            observed[name] = resource.getrlimit(kind)[0]
        ready = {"kind": "T9_CPU_FIXTURE_READY", "version": 1, "pid": os.getpid(),
                 "child": child, "limits": observed}
        os.write(1, (json.dumps(ready, sort_keys=True, allow_nan=False) + "\n").encode())
    while True:
        signal.pause()
