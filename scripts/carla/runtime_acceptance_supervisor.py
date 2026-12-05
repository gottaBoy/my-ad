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
        self.record = {
            "schema_version": 1, "kind": "CPU_PROCESS_FIXTURE", "mode": mode,
            "pid": None, "process_group": None, "descendants": [],
            "start_exit": None, "stop_exit": None, "server_exit": None,
            "ready": False, "timed_out": False, "forced_kill": False,
            "reaped": False, "group_absent": False,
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
                if self.process.poll() is not None:
                    raise ValueError("CPU fixture exited before readiness: " + str(self.process.returncode))
            self.record["timed_out"] = True
            raise TimeoutError("fixed CPU fixture readiness deadline")
        except Exception as error:
            self._error("readiness", error)
            raise

    def _signal(self, number):
        try:
            os.killpg(self.process.pid, number)
            self.record["events"].append("term" if number == signal.SIGTERM else "kill")
        except ProcessLookupError:
            pass

    def stop(self, deadline):
        if self.record["stop_exit"] is not None:
            return self.record["stop_exit"]
        if self.process is None:
            raise ValueError("no owned CPU fixture process")
        deadline = min(deadline, time.monotonic() + STOP_SECONDS)
        grace = min(deadline, time.monotonic() + GRACE_SECONDS)
        try:
            if self.process.poll() is None:
                self._signal(signal.SIGTERM)
            while time.monotonic() < grace and (self.process.poll() is None or self._alive()):
                self._drain(min(0.02, grace - time.monotonic()))
            if self.process.poll() is None:
                self.record["timed_out"] = self.record["forced_kill"] = True
                self._error("stop-timeout", TimeoutError("graceful CPU fixture stop deadline"))
                self._signal(signal.SIGKILL)
            while time.monotonic() < deadline:
                self._drain(min(0.02, deadline - time.monotonic()))
                if self.process.poll() is not None and not self._alive():
                    break
            self.record["server_exit"] = self.process.poll()
            self.record["reaped"] = self.process.returncode is not None
            self.record["group_absent"] = not self._alive()
            self.record["events"].append("reaped" if self.record["reaped"] else "reap-unconfirmed")
            self.record["events"].append("group-absent" if self.record["group_absent"] else "group-unconfirmed")
            for _ in range(8):
                if not self.selector.get_map():
                    break
                self._drain(0.0)
            if not self.record["reaped"] or not self.record["group_absent"]:
                self._error("cleanup", ValueError("CPU fixture process/group cleanup unconfirmed"))
            self.record["stop_exit"] = 0 if (self.record["reaped"] and self.record["group_absent"]
                                                     and not self.record["forced_kill"]) else 124
            return self.record["stop_exit"]
        finally:
            self.record["wall_seconds"] = time.monotonic() - self.started
            for name in ("stdout", "stderr"):
                self.record[name + "_hex"] = bytes(self.logs[name]).hex()
                getattr(self.process, name).close()
            self.selector.close()

    def raw_exit(self):
        return None if self.process is None else self.process.poll()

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
            while True:
                signal.pause()

    def finish(signum, frame):
        if child is not None:
            os.waitpid(child, 0)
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
