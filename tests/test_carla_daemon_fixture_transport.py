"""All source tuples, file metadata, CLI results and HTTP below are SYNTHETIC."""

import contextlib
import copy
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tarfile
import types
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "carla"))
import observe_daemon_fixture as b


P_CONTEXT = b.Context("20261206T010203Z-" + "1" * 32)
F_CONTEXT = b.Context("20261206T040506Z-" + "2" * 32)
CID = "c" * 64
ENV = {"HOME": "/SENSITIVE_HOME_SENTINEL", "home": "", "CODEX_HOME": "/SECRET_CODEX",
       "DOCKER_CONFIG": "/foreign", "DOCKER_CONTEXT": "foreign",
       "DOCKER_HOST": "foreign", "DOCKER_TLS_VERIFY": "1",
       "DOCKER_CUSTOM_HEADERS": "Authorization=SECRET_HEADER",
       "LD_PRELOAD": "/foreign.so", "PATH": "/foreign/bin",
       "DOCKER_API_VERSION": "1.00"}
ENTRY_AS = (None, None)


def samples(duration=1, *, free=257 << 30, growth=0):
    times = list(range(0, duration + 1, 1000))
    if times[-1] != duration:
        times.append(duration)
    return tuple({"at_ms": t, "device": 1, "roots": [b.ROOT, "/var/lib/docker"],
                  "free_bytes": free, "growth_bytes": growth} for t in times)


def result(stdout=b"", *, rc=0, duration=1, **kwargs):
    return b.Result(stdout=stdout, returncode=rc, duration_ms=duration,
                    samples=samples(duration), **kwargs)


def jresult(value, *, rc=None, **kwargs):
    return result(b.canonical(value), rc=rc, **kwargs)


def identity(size, inode=10):
    return {"device": 1, "inode": inode, "mode": 0o100644, "uid": 0, "gid": 0,
            "size": size, "mtime_ns": b.fixture.T0 * 1000000000,
            "ctime_ns": b.fixture.T0 * 1000000000}


def source_bundle(pid):
    # Tiny imaginary binary bytes are never read from system paths.
    binaries = [b"SYNTHETIC_DOCKERD", b"SYNTHETIC_CLI"]
    manifests = [(hashlib.md5(raw).hexdigest() + "  " + path.lstrip("/") + "\n").encode()
                 for raw, path in zip(binaries, b.FILES[:2])]
    files = []
    for i, raw in enumerate(binaries + manifests):
        files.append({"path": b.FILES[i], "identity": identity(len(raw), i + 1),
                      "sha256": b.sha(raw), "md5": hashlib.md5(raw).hexdigest()})
    return {
        "origin": "SYNTHETIC", "pid": pid, "proc_target": b.FILES[0],
        "proc_identity": copy.deepcopy(files[0]["identity"]), "files": files,
        "manifests": [{"bytes": len(raw), "sha256": b.sha(raw)} for raw in manifests],
        "nofollow_components": True, "stable_fd_and_path": True,
    }, manifests


def setup(phase, context, entry_as=ENTRY_AS):
    return {"origin": "SYNTHETIC", "phase": phase, "run": context.run,
            "output": context.directory(phase), "config": context.config(phase),
            "owned": True, "uid": 1000, "mode": 0o700, "config_empty": True,
            "nofollow": True, "entry_as": list(entry_as), "exit_as": list(entry_as)}


def version():
    return {"Client": {"Version": "SYNTHETIC"}, "Server": {
        "Version": "29.2.1", "ApiVersion": "1.53", "Os": "linux", "Arch": "arm64",
        "GitCommit": b.fixture.UPSTREAM}}


def info():
    return {"DockerRootDir": "/var/lib/docker", "Driver": "overlay2",
            "DriverStatus": [["SYNTHETIC_STORE", "not an actual observation"]]}


def packet_record(packet):
    return {"origin": "SYNTHETIC", "path": F_CONTEXT.archive, "sha256": b.A,
            "plan_sha256": b.sha(packet.plan), "before": identity(20480, 100),
            "after": identity(20480, 100), "nofollow": True, "held_fd": True}


def image():
    return [{"Id": b.IMAGE, "Architecture": "arm64", "Os": "linux",
             "RepoTags": [], "RepoDigests": [],
             "RootFS": {"Type": "layers", "Layers": ["sha256:" + b.D]},
             "Config": b.fixture._config(b.D)["config"]}]


def container():
    config = b.fixture._config(b.D)["config"]
    config["Labels"].update(F_CONTEXT.labels)
    config.update(Image=b.IMAGE, Tty=False, OpenStdin=False)
    return [{"Id": CID, "Image": b.IMAGE, "Name": "/" + F_CONTEXT.name,
             "Platform": "linux", "Mounts": [], "RestartCount": 0,
             "Config": config, "HostConfig": b.host_config(),
             "State": {"Status": "created", "Running": False, "Paused": False,
                       "Restarting": False, "OOMKilled": False, "Dead": False,
                       "Pid": 0, "ExitCode": 0, "Error": "",
                       "StartedAt": "0001-01-01T00:00:00Z",
                       "FinishedAt": "0001-01-01T00:00:00Z"}}]


def head(index):
    if index in (8, 9, 10, 11):
        status = 404 if index == 10 else 500
        tail = "Content-Length: 73\r\n"
    else:
        status = 200
        case = b.fixture.CASES[index]
        stat = {"name": case.path.rsplit("/", 1)[-1], "mode": case.mode,
                "size": 4096 if case.size is None else case.size,
                "mtime": b.fixture.CREATED, "linkTarget": case.target}
        tail = "X-Docker-Container-Path-Stat: " + b.fixture._b64(b.canonical(stat)) + "\r\n"
    return ("HTTP/1.1 %d SYNTHETIC\r\nServer: Docker/29.2.1 (linux)\r\n"
            "Api-Version: 1.53\r\n" % status + tail + "\r\n").encode()


def script(phase, packet=None, *, entry_as=ENTRY_AS):
    context, pid = (P_CONTEXT, 12345) if phase == "P" else (F_CONTEXT, 23456)
    source, manifests = source_bundle(pid)
    events = {
        "R:setup": jresult(setup(phase, context, entry_as)),
        "R:source_begin": jresult(source), "R:source_end": jresult(source),
        "R:manifest0": result(manifests[0], rc=None),
        "R:manifest1": result(manifests[1], rc=None),
        "C:" + phase + "1": result((str(pid) + "\n").encode()),
        "C:" + phase + "2": jresult(version(), rc=0),
        "C:" + phase + "3": jresult(info(), rc=0),
    }
    if phase == "P":
        events["C:P4"] = result(
            b"docker-ce\tSYNTHETIC-29.2.1\tarm64\tinstall ok installed\n"
            b"docker-ce-cli\tSYNTHETIC-29.2.1\tarm64\tinstall ok installed\n")
        events["C:P5"] = result(b"12345\n")
    else:
        events.update({
            "R:packet_before": jresult(packet_record(packet)),
            "R:packet_after": jresult(packet_record(packet)),
            "C:F4": result(b"", rc=1, stderr=b.canonical({
                "kind": "SYNTHETIC_IMAGE_NOT_FOUND", "image": b.IMAGE})),
            "C:F5": result(("Loaded image ID: " + b.IMAGE + "\n").encode()),
            "C:F6": jresult(image(), rc=0),
            "C:F7": result((CID + "\n").encode()),
            "C:F8": jresult(container(), rc=0), "C:F9": jresult(container(), rc=0),
            "C:F10": jresult(container(), rc=0),
            "C:F11": result((CID + "\n").encode()),
            "C:F12": jresult(image(), rc=0),
            "C:F13": result(("Deleted: " + b.IMAGE + "\n").encode()),
            "C:F14": result(b"23456\n"),
        })
        for phase_name in ("before", "after"):
            for index in range(13):
                events["H:" + phase_name + ":" + str(index)] = result(head(index), rc=None)
    return events


def synthetic(events):
    return b.SyntheticIO([b.Event(key, value) for key, value in events.items()])


def aggregate_p_script():
    """Exact per-stream-cap construction from the independent aggregate probe."""
    events = script("P")
    source, manifests = source_bundle(12345)
    for index in range(2):
        prefix = b"0" * 32 + b"  usr/share/"
        available = (1 << 20) - len(manifests[index]) - len(prefix) - 1
        manifests[index] += prefix + b"x" * available + b"\n"
        item = source["files"][index + 2]
        item["identity"]["size"] = len(manifests[index])
        item["sha256"] = b.sha(manifests[index])
        item["md5"] = hashlib.md5(manifests[index]).hexdigest()
        source["manifests"][index] = {"bytes": len(manifests[index]),
                                    "sha256": b.sha(manifests[index])}
        events["R:manifest" + str(index)] = result(manifests[index], rc=None)
    events["R:source_begin"] = jresult(source)
    events["R:source_end"] = jresult(source)
    for key in ("R:setup", "R:source_begin", "R:source_end", "C:P3"):
        raw = events[key].stdout
        events[key] = replace(events[key], stdout=raw + b" " * (65536 - len(raw)))
    raw = events["C:P2"].stdout
    events["C:P2"] = replace(events["C:P2"], stdout=raw + b" " * (262144 - len(raw)))
    for key, value in list(events.items()):
        events[key] = replace(value, stderr=b"e" * 65536)
    return events, source, manifests


def observed_total(events, stream, exclude=None):
    total = 0
    for key, event in events.items():
        if key != exclude:
            count = getattr(event, "observed_" + stream)
            total += len(getattr(event, stream)) if count is None else count
    return total


class TransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet = b.fixture.generate_packet()
        cls.p_events = script("P")
        cls.provenance = b.simulate_provenance(synthetic(cls.p_events), P_CONTEXT,
                                               inherited=ENV, entry_as=ENTRY_AS)
        cls.binding = b.ProvenanceInput(cls.provenance, b.sha(cls.provenance.receipt),
                                       P_CONTEXT, ENV, ENTRY_AS)

    def p(self, changes=None, *, events=None, entry_as=ENTRY_AS, inherited=ENV):
        values = script("P", entry_as=entry_as) if events is None else events
        values.update(changes or {})
        io_adapter = synthetic(values)
        evidence = b.simulate_provenance(io_adapter, P_CONTEXT,
                                         inherited=inherited, entry_as=entry_as)
        return evidence, json.loads(evidence.receipt), io_adapter

    def f(self, changes=None, *, events=None, entry_as=ENTRY_AS, inherited=ENV):
        values = script("F", self.packet, entry_as=entry_as) if events is None else events
        values.update(changes or {})
        io_adapter = synthetic(values)
        evidence = b.simulate_fixture(io_adapter, F_CONTEXT, self.packet, self.binding,
                                      inherited=inherited, entry_as=entry_as)
        return evidence, json.loads(evidence.receipt), io_adapter

    def replay(self, evidence, phase):
        return b.validate_evidence(
            evidence, P_CONTEXT if phase == "P" else F_CONTEXT,
            inherited=ENV, entry_as=ENTRY_AS,
            packet=self.packet if phase == "F" else None,
            provenance=self.binding if phase == "F" else None)

    def reject_observed_before_dispatch(self, phase, events, stream):
        adapter = synthetic(events)
        with mock.patch.object(b.SyntheticIO, "exchange") as exchange:
            with self.assertRaisesRegex(
                    b.PreparationError, "phase " + stream + " observed counter before dispatch"):
                if phase == "P":
                    b.simulate_provenance(adapter, P_CONTEXT,
                                         inherited=ENV, entry_as=ENTRY_AS)
                else:
                    b.simulate_fixture(adapter, F_CONTEXT, self.packet, self.binding,
                                       inherited=ENV, entry_as=ENTRY_AS)
            exchange.assert_not_called()
        self.assertEqual(adapter.calls, [])

    def test_normal_P_fixed_sequence_and_no_automatic_F(self):
        evidence, receipt, io_adapter = self.p()
        self.assertEqual(receipt["status"], "SYNTHETIC_UNREVIEWED")
        self.assertEqual([x for x in io_adapter.calls if x.startswith("C:")],
                         ["C:P" + str(i) for i in range(1, 6)])
        self.assertFalse(any("F" in key for key in io_adapter.calls))
        self.assertEqual(self.replay(evidence, "P"), receipt)
        self.assertEqual(receipt["derived"]["pid"], 12345)
        self.assertEqual(receipt["provenance"], "UNVERIFIED")

    def test_normal_F_14_slots_26_HEAD_source_restart_and_cleanup(self):
        evidence, receipt, io_adapter = self.f()
        self.assertEqual(receipt["status"], "SYNTHETIC_UNREVIEWED")
        self.assertEqual([x for x in io_adapter.calls if x.startswith("C:")],
                         ["C:F" + str(i) for i in range(1, 15)])
        self.assertEqual(receipt["counts"]["head"], 26)
        self.assertEqual(receipt["derived"]["pid"], 23456)
        self.assertEqual(receipt["derived"]["create_state"], b.OWNED)
        self.assertEqual(receipt["derived"]["cleanup_status"], "CONFIRMED_SYNTHETIC")
        self.assertTrue(receipt["derived"]["image_removed"])
        self.assertTrue(receipt["derived"]["container_removed"])
        self.assertEqual(self.replay(evidence, "F"), receipt)
        self.assertTrue(all(receipt[k] is False for k in b.PERMISSIONS))
        rows = json.loads(evidence.raw)["events"]
        head_row = next(row for row in rows if row["key"] == "H:before:0")
        self.assertTrue(head_row["result"]["complete"])
        self.assertNotIn("transport_complete", receipt["derived"])

    def test_environment_preserves_HOME_presence_and_no_sensitive_output(self):
        original = copy.deepcopy(ENV)
        env = b.environment(ENV)
        for name in ("HOME", "home", "CODEX_HOME"):
            self.assertEqual(env[name], ENV[name])
        self.assertEqual(ENV, original)
        for name in b.REMOVED_ENV:
            self.assertNotIn(name, env)
        self.assertFalse(any(k.startswith("LD_") for k in env))
        self.assertEqual(env["DOCKER_API_VERSION"], "1.53")
        absent = b.environment({})
        self.assertFalse(any(k in absent for k in ("HOME", "home", "CODEX_HOME")))
        io_adapter = synthetic(script("P"))
        with mock.patch.object(io_adapter, "exchange", wraps=io_adapter.exchange) as exchange:
            evidence = b.simulate_provenance(io_adapter, P_CONTEXT,
                                             inherited=ENV, entry_as=ENTRY_AS)
        for args, _ in exchange.call_args_list:
            self.assertEqual(args[3], env)
            self.assertEqual(args[4], [None, None])
        self.assertNotIn(b"SENSITIVE_HOME_SENTINEL", evidence.raw + evidence.receipt)
        self.assertNotIn(b"SECRET_CODEX", evidence.raw + evidence.receipt)
        self.assertNotIn(b"SECRET_HEADER", evidence.raw + evidence.receipt)

    def test_all_Docker_slots_use_one_owned_config_fixed_host(self):
        for phase, context, slots in (("P", P_CONTEXT, b.P_SLOTS),
                                       ("F", F_CONTEXT, b.F_SLOTS)):
            for slot in slots:
                argv = b.command(context, phase, slot, CID)
                if argv[0] == "/usr/bin/docker":
                    self.assertEqual(argv[:4], [
                        "/usr/bin/docker", "--config", context.config(phase),
                        "--host=unix:///var/run/docker.sock"])
                    self.assertEqual(argv.count("--config"), 1)
                    self.assertEqual(argv[2], context.config(phase))
        with self.assertRaises(b.PreparationError):
            b.command(F_CONTEXT, "invalid", "F1")
        for slot in ("run", "exec", "F15", "P6", "stop", "kill", "prune"):
            with self.assertRaises(b.PreparationError):
                b.command(F_CONTEXT, "F", slot, CID)
        create = b.command(F_CONTEXT, "F", "F7")
        for forbidden in ("--force", "--privileged", "--volume", "--entrypoint", "--tty"):
            self.assertNotIn(forbidden, create)
        self.assertEqual(create[-1], b.IMAGE)

    def test_AS_preserved_without_setting_limits_and_stages_independent(self):
        for entry in ((None, None), (536870912, 1073741824), (0, 0)):
            _, receipt, io_adapter = self.f(entry_as=entry)
            self.assertEqual(receipt["status"], "SYNTHETIC_UNREVIEWED")
            row = io_adapter.events["R:setup"].result
            self.assertEqual(json.loads(row.stdout)["entry_as"], list(entry))
        bad = setup("P", P_CONTEXT)
        bad["exit_as"] = [1073741824, 1073741824]
        _, receipt, io_adapter = self.p({"R:setup": jresult(bad)})
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertNotIn("C:P1", io_adapter.calls)
        for invalid in ((True, None), (2, 1), (None, 1), (-1, -1)):
            with self.assertRaises(b.PreparationError):
                self.p(entry_as=invalid)

    def test_wire_nonrepresentable_samples_refused_without_dispatch(self):
        original = script("P")["C:P2"]
        for field, value in (("at_ms", 0.0), ("at_ms", float("nan")),
                             ("device", b.fixture.MAX_INT + 1),
                             ("growth_bytes", -b.fixture.MAX_INT - 1)):
            monitor = list(original.samples)
            monitor[0] = dict(monitor[0], **{field: value})
            bad = replace(original, returncode=-9, samples=tuple(monitor))
            events = script("P")
            events["C:P2"] = bad
            with self.subTest(field=field, value=value):
                with mock.patch.object(b.SyntheticIO, "exchange") as exchange:
                    with self.assertRaises(b.PreparationError):
                        synthetic(events)
                    exchange.assert_not_called()
                self.assertEqual(bad.returncode, -9)
                if field == "at_ms" and value == 0.0:
                    self.assertIs(type(bad.samples[0][field]), float)

    def test_wire_other_structures_refused_without_dispatch(self):
        nested = None
        for _ in range(22):
            nested = [nested]
        cases = (
            b.Event("C:P1", result(b"12345\n"), {"argv": [0.0]}),
            b.Event("C:P1", result(b"12345\n"), {True: "invalid key"}),
            b.Event("C:P1", result(b"12345\n"), {"nested": nested}),
            b.Event("C:P1", result(b"12345\n"), {"wide": [None] * 129}),
            b.Event("C:P1", replace(result(b"12345\n"), exception=object())),
        )
        for event in cases:
            with self.subTest(key=event.key):
                with mock.patch.object(b.SyntheticIO, "exchange") as exchange:
                    with self.assertRaises(b.PreparationError):
                        b.SyntheticIO([event])
                    exchange.assert_not_called()

    def test_AS_wire_range_refused_before_P_or_F_dispatch(self):
        oversized = (2 ** 63, 2 ** 63)
        for phase in ("P", "F"):
            adapter = synthetic(script(phase, self.packet if phase == "F" else None))
            with self.subTest(phase=phase), self.assertRaises(b.PreparationError):
                if phase == "P":
                    b.simulate_provenance(adapter, P_CONTEXT,
                                         inherited=ENV, entry_as=oversized)
                else:
                    b.simulate_fixture(adapter, F_CONTEXT, self.packet, self.binding,
                                       inherited=ENV, entry_as=oversized)
            self.assertEqual(adapter.calls, [])
        self.assertEqual(oversized, (2 ** 63, 2 ** 63))
        maximum = (b.fixture.MAX_INT, b.fixture.MAX_INT)
        evidence, receipt, _ = self.p(entry_as=maximum)
        self.assertEqual(receipt["status"], "SYNTHETIC_UNREVIEWED")
        self.assertEqual(b.validate_evidence(evidence, P_CONTEXT,
                                           inherited=ENV, entry_as=maximum), receipt)

    def test_wire_valid_semantic_error_preserves_exit_and_replays(self):
        event = script("P")["C:P2"]
        monitor = list(event.samples)
        monitor[0] = dict(monitor[0], at_ms=False)
        evidence, receipt, adapter = self.p({
            "C:P2": replace(event, returncode=-9, samples=tuple(monitor))})
        self.assertEqual(receipt["status"], "INCOMPLETE")
        row = next(row for row in json.loads(evidence.raw)["events"]
                   if row["key"] == "C:P2")
        self.assertEqual(row["result"]["returncode"], -9)
        self.assertIs(row["result"]["samples"][0]["at_ms"], False)
        self.assertIn("C:P2", adapter.calls)
        self.assertEqual(self.replay(evidence, "P"), receipt)

    def test_wire_embedding_depth_matches_frozen_reader(self):
        for levels in (14, 15):
            nested = None
            for _ in range(levels):
                nested = [nested]
            original = script("P")["C:P2"]
            monitor = list(original.samples)
            monitor[0] = dict(monitor[0], extra=nested)
            event = replace(original, returncode=-9, samples=tuple(monitor))
            events = script("P")
            events["C:P2"] = event
            if levels == 15:  # samples is embedded four levels below the raw root.
                with mock.patch.object(b.SyntheticIO, "exchange") as exchange:
                    with self.assertRaises(b.PreparationError):
                        synthetic(events)
                    exchange.assert_not_called()
            else:
                evidence, receipt, _ = self.p(events=events)
                self.assertEqual(receipt["status"], "INCOMPLETE")
                self.assertEqual(self.replay(evidence, "P"), receipt)

    def test_observed_stdout_independent_probe_refused_before_dispatch(self):
        events = script("P")
        events["C:P2"] = replace(events["C:P2"], returncode=-9,
                                 observed_stdout=b.fixture.MAX_INT)
        self.assertGreater(observed_total(events, "stdout"), b.fixture.MAX_INT)
        self.reject_observed_before_dispatch("P", events, "stdout")
        self.assertEqual(events["C:P2"].returncode, -9)
        self.assertEqual(events["C:P2"].observed_stdout, b.fixture.MAX_INT)

    def test_observed_stderr_overflow_in_final_source_tail_refused(self):
        events = script("P")
        events["C:P2"] = replace(events["C:P2"], returncode=-9,
                                 observed_stderr=b.fixture.MAX_INT)
        events["R:source_end"] = replace(events["R:source_end"], stderr=b"x")
        self.assertEqual(observed_total(events, "stderr"), b.fixture.MAX_INT + 1)
        self.reject_observed_before_dispatch("P", events, "stderr")
        self.assertEqual(events["C:P2"].returncode, -9)

    def test_observed_P_F_multi_event_sums_refused_before_dispatch(self):
        for phase, keys in (("P", ("C:P2", "C:P5")),
                            ("F", ("C:F7", "C:F14"))):
            for stream in ("stdout", "stderr"):
                events = script(phase, self.packet if phase == "F" else None)
                for key in keys:
                    events[key] = replace(events[key], **{
                        "observed_" + stream: b.fixture.MAX_INT // 2 + 1})
                with self.subTest(phase=phase, stream=stream):
                    self.assertGreater(observed_total(events, stream), b.fixture.MAX_INT)
                    self.reject_observed_before_dispatch(phase, events, stream)

    def test_observed_P_exact_MAX_and_lower_totals_are_replayable(self):
        for stream in ("stdout", "stderr"):
            for target in (b.fixture.MAX_INT, b.fixture.MAX_INT - 1, 1000000):
                events = script("P")
                value = target - observed_total(events, stream, exclude="R:source_end")
                events["R:source_end"] = replace(events["R:source_end"], **{
                    "observed_" + stream: value})
                with self.subTest(stream=stream, target=target):
                    self.assertEqual(observed_total(events, stream), target)
                    evidence, receipt, adapter = self.p(events=events)
                    self.assertEqual(receipt["status"], "INCOMPLETE")
                    self.assertEqual(receipt["counts"]["observed_" + stream + "_bytes"], target)
                    self.assertEqual(len(adapter.calls), 10)
                    row = json.loads(evidence.raw)["events"][-1]
                    self.assertEqual(row["key"], "R:source_end")
                    self.assertEqual(row["result"][stream]["observed_bytes"], value)
                    self.assertIsNone(row["result"]["returncode"])
                    self.assertEqual(self.replay(evidence, "P"), receipt)

    def test_observed_F_exact_MAX_and_lower_totals_are_replayable(self):
        for stream in ("stdout", "stderr"):
            for target in (b.fixture.MAX_INT, b.fixture.MAX_INT - 1, 1000000):
                events = script("F", self.packet)
                value = target - observed_total(events, stream, exclude="R:source_end")
                events["R:source_end"] = replace(events["R:source_end"], **{
                    "observed_" + stream: value})
                with self.subTest(stream=stream, target=target):
                    self.assertEqual(observed_total(events, stream), target)
                    evidence, receipt, adapter = self.f(events=events)
                    self.assertEqual(receipt["status"], "INCOMPLETE")
                    self.assertEqual(receipt["counts"]["observed_" + stream + "_bytes"], target)
                    self.assertEqual(len(adapter.calls), 47)
                    self.assertEqual(self.replay(evidence, "F"), receipt)

    def test_observed_independent_stream_MAX_totals_remain_wire_values(self):
        events = script("P")
        values = {stream: b.fixture.MAX_INT - observed_total(
            events, stream, exclude="R:source_end") for stream in ("stdout", "stderr")}
        events["R:source_end"] = replace(events["R:source_end"],
                                         observed_stdout=values["stdout"],
                                         observed_stderr=values["stderr"])
        evidence, receipt, _ = self.p(events=events)
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertEqual(receipt["counts"]["observed_stdout_bytes"], b.fixture.MAX_INT)
        self.assertEqual(receipt["counts"]["observed_stderr_bytes"], b.fixture.MAX_INT)
        self.assertEqual(self.replay(evidence, "P"), receipt)

    def test_observed_admitted_failure_preserves_negative_rc_and_original_count(self):
        events = script("P")
        value = b.fixture.MAX_INT - observed_total(events, "stdout", exclude="C:P2")
        events["C:P2"] = replace(events["C:P2"], returncode=-9, observed_stdout=value)
        self.assertEqual(observed_total(events, "stdout"), b.fixture.MAX_INT)
        evidence, receipt, adapter = self.p(events=events)
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertEqual(len(adapter.calls), 8)
        row = next(row for row in json.loads(evidence.raw)["events"] if row["key"] == "C:P2")
        self.assertEqual(row["result"]["returncode"], -9)
        self.assertEqual(row["result"]["stdout"]["observed_bytes"], value)
        self.assertLess(receipt["counts"]["observed_stdout_bytes"], b.fixture.MAX_INT)
        self.assertEqual(self.replay(evidence, "P"), receipt)

    def test_observed_missing_events_zero_and_cleanup_tail_reserved(self):
        setup_event = replace(script("P")["R:setup"], observed_stdout=b.fixture.MAX_INT)
        evidence, receipt, adapter = self.p(events={"R:setup": setup_event})
        self.assertEqual(adapter.calls, ["R:setup"])
        self.assertEqual(receipt["counts"]["observed_stdout_bytes"], b.fixture.MAX_INT)
        self.assertIsNone(json.loads(evidence.raw)["events"][0]["result"]["returncode"])
        self.assertEqual(self.replay(evidence, "P"), receipt)
        events = {"R:setup": setup_event, "C:P5": script("P")["C:P5"]}
        self.assertGreater(observed_total(events, "stdout"), b.fixture.MAX_INT)
        self.reject_observed_before_dispatch("P", events, "stdout")

    def test_observed_cleanup_exception_at_MAX_preserves_None_and_replays(self):
        events = script("F", self.packet)
        value = b.fixture.MAX_INT - observed_total(events, "stderr", exclude="C:F14")
        events["C:F14"] = replace(events["C:F14"], returncode=None,
                                  exception="KeyboardInterrupt", observed_stderr=value)
        self.assertEqual(observed_total(events, "stderr"), b.fixture.MAX_INT)
        evidence, receipt, adapter = self.f(events=events)
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertEqual(receipt["counts"]["observed_stderr_bytes"], b.fixture.MAX_INT)
        row = json.loads(evidence.raw)["events"][-1]
        self.assertEqual(row["key"], "C:F14")
        self.assertIsNone(row["result"]["returncode"])
        self.assertEqual(row["result"]["exception"], "KeyboardInterrupt")
        self.assertEqual(row["result"]["stderr"]["observed_bytes"], value)
        self.assertNotIn("R:source_end", adapter.calls)
        self.assertEqual(self.replay(evidence, "F"), receipt)

    def test_P_aggregate_at_per_stream_caps_refused_without_dispatch(self):
        events, source, manifests = aggregate_p_script()
        self.assertEqual([len(raw) for raw in manifests], [1 << 20, 1 << 20])
        self.assertEqual(len(events), 10)
        b.parse_sources(b.canonical(source), 12345, manifests)
        for key, event in events.items():
            self.assertLessEqual(len(event.stdout), b._cap(key))
            self.assertEqual(len(event.stderr), 65536)
        adapter = synthetic(events)
        with self.assertRaisesRegex(b.PreparationError, "phase capacity before dispatch"):
            b.simulate_provenance(adapter, P_CONTEXT, inherited=ENV, entry_as=ENTRY_AS)
        self.assertEqual(adapter.calls, [])

    def test_F_aggregate_capacity_refused_without_dispatch(self):
        events = script("F", self.packet)
        for key, event in list(events.items()):
            cap = b._cap(key)
            stdout = event.stdout + b" " * (cap - len(event.stdout))
            events[key] = replace(event, stdout=stdout, stderr=b"e" * 65536)
            self.assertEqual(len(events[key].stdout), cap)
        adapter = synthetic(events)
        with mock.patch.object(b.SyntheticIO, "exchange") as exchange:
            with self.assertRaisesRegex(b.PreparationError, "phase capacity before dispatch"):
                b.simulate_fixture(adapter, F_CONTEXT, self.packet, self.binding,
                                   inherited=ENV, entry_as=ENTRY_AS)
            exchange.assert_not_called()
        self.assertEqual(adapter.calls, [])

    def test_receipt_projection_capacity_refused_before_dispatch(self):
        value = info()
        value["DriverStatus"] = [["\U0001f600" * 1000, "x"] for _ in range(4)]
        # Input is below the stdout cap but canonical receipt expansion is large.
        wire = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
        self.assertLess(len(wire), 65536)
        self.assertGreater(len(b.canonical(b._info(wire))), 32768)
        events = script("P")
        events["C:P3"] = result(wire)
        adapter = synthetic(events)
        with self.assertRaisesRegex(b.PreparationError, "receipt projection capacity"):
            b.simulate_provenance(adapter, P_CONTEXT, inherited=ENV, entry_as=ENTRY_AS)
        self.assertEqual(adapter.calls, [])

    def test_environment_precheck_rejects_before_serializer(self):
        cases = (
            {"HOME": "x" * 65537}, {"x" * 65537: ""},
            {"K%d" % i: "x" * 600 for i in range(128)},
            {"HOME": '"' * 32768}, {"HOME": "\x01" * 11000},
            {"HOME": "\U0001f600" * 6000},
        )
        for value in cases:
            with self.subTest(entries=len(value)):
                with mock.patch.object(b, "canonical",
                                       side_effect=AssertionError("serializer reached")) as encoder:
                    with self.assertRaises(b.PreparationError):
                        b.environment(value)
                    encoder.assert_not_called()

    def test_environment_escaped_and_many_key_inputs_remain_supported(self):
        for home in ("x" * 40000, "\U0001f600" * 5000,
                     "quotes\"\\\n\t" * 1000, "\u6c49" * 1000):
            original = {"HOME": home, "home": "", "CODEX_HOME": "/SYNTHETIC"}
            preserved = copy.deepcopy(original)
            env = b.environment(original)
            for key, value in original.items():
                self.assertEqual(env[key], value)
            self.assertEqual(original, preserved)
            self.assertLessEqual(len(b.canonical(env)), 65536)
        original = {"K%d" % i: "x" for i in range(128)}
        env = b.environment(original)
        self.assertEqual(len(env), 128 + len(b.FIXED_ENV))
        self.assertTrue(all(env[key] == value for key, value in original.items()))

    def test_reserved_missing_event_failure_tail_is_replayable(self):
        evidence, receipt, adapter = self.p(events={"R:setup": script("P")["R:setup"]})
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertEqual(adapter.calls, ["R:setup", "C:P1"])
        slot = next(row for row in receipt["slots"] if row["slot"] == "P2")
        self.assertIsNone(slot["result"])
        self.assertEqual(self.replay(evidence, "P"), receipt)

    def test_P_failure_never_chains_and_F_rejects_failed_P_before_IO(self):
        evidence, receipt, io_adapter = self.p({"C:P2": result(b"", rc=-9,
                                                              complete=False)})
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertNotIn("C:P3", io_adapter.calls)
        self.assertIn("C:P5", io_adapter.calls)
        binding = replace(self.binding, evidence=evidence, pin=b.sha(evidence.receipt))
        target = synthetic({})
        with self.assertRaises(b.PreparationError):
            b.simulate_fixture(target, F_CONTEXT, self.packet, binding,
                               inherited=ENV, entry_as=ENTRY_AS)
        self.assertEqual(target.calls, [])
        self.assertEqual(self.replay(evidence, "P"), receipt)

    def test_unknown_proc_version_package_store_and_metadata_fail_closed(self):
        source, _ = source_bundle(12345)
        variants = []
        for key, value in (("proc_target", "/foreign"), ("nofollow_components", False),
                           ("stable_fd_and_path", False), ("pid", True)):
            changed = copy.deepcopy(source)
            changed[key] = value
            variants.append({"R:source_begin": jresult(changed)})
        changed = copy.deepcopy(source)
        changed["files"][0]["identity"]["size"] = 129 << 20
        variants.append({"R:source_begin": jresult(changed)})
        changed = version()
        changed["Server"]["GitCommit"] = b.fixture.UPSTREAM[:7]
        variants.append({"C:P2": jresult(changed, rc=0)})
        changed = info()
        changed["DockerRootDir"] = "/foreign"
        variants.append({"C:P3": jresult(changed, rc=0)})
        variants.append({"C:P4": result(b"docker-ce\tSYNTHETIC\tarm64\tunknown\n")})
        variants.append({"R:source_begin": result(
            rc=None, stderr=b"EACCES", complete=False, exception="OSError")})
        for changes in variants:
            with self.subTest(keys=list(changes)):
                evidence, receipt, _ = self.p(changes)
                self.assertEqual(receipt["status"], "INCOMPLETE")
                self.assertEqual(self.replay(evidence, "P"), receipt)

    def test_manifest_raw_hash_target_duplicate_and_path_validation(self):
        source, manifests = source_bundle(12345)
        for raw in (b"invalid\n", manifests[0] + manifests[0],
                    manifests[0].replace(b"usr/bin/dockerd", b"../escape"),
                    manifests[0].replace(b"usr/bin/dockerd", b"usr/bin/foreign")):
            changed = copy.deepcopy(source)
            changed["files"][2]["identity"]["size"] = len(raw)
            changed["files"][2]["sha256"] = b.sha(raw)
            changed["files"][2]["md5"] = hashlib.md5(raw).hexdigest()
            changed["manifests"][0] = {"bytes": len(raw), "sha256": b.sha(raw)}
            _, receipt, _ = self.p({"R:source_begin": jresult(changed),
                                    "R:manifest0": result(raw, rc=None)})
            self.assertEqual(receipt["status"], "INCOMPLETE")

    def test_manifest_entry_budget_is_shared_between_both_fixed_files(self):
        source, manifests = source_bundle(12345)
        for i in range(2):
            manifests[i] += b"".join(
                b"0" * 32 + ("  usr/share/SYNTHETIC_%d\n" % n).encode()
                for n in range(300))
            source["files"][i + 2]["identity"]["size"] = len(manifests[i])
            source["files"][i + 2]["sha256"] = b.sha(manifests[i])
            source["files"][i + 2]["md5"] = hashlib.md5(manifests[i]).hexdigest()
            source["manifests"][i] = {"bytes": len(manifests[i]),
                                     "sha256": b.sha(manifests[i])}
        evidence, receipt, io_adapter = self.p({
            "R:source_begin": jresult(source),
            "R:manifest0": result(manifests[0], rc=None),
            "R:manifest1": result(manifests[1], rc=None)})
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertNotIn("C:P2", io_adapter.calls)
        self.assertEqual(self.replay(evidence, "P"), receipt)

    def test_preexisting_or_unclassified_absence_no_load_no_delete(self):
        for value in (jresult(image(), rc=0),
                      result(b"", rc=1, stderr=b"No such image"),
                      result(b"", rc=1, stderr=b.canonical({
                          "kind": "SYNTHETIC_IMAGE_NOT_FOUND", "image": "foreign"})),
                      result(b"", rc=1, timed_out=True, complete=False)):
            evidence, receipt, io_adapter = self.f({"C:F4": value})
            self.assertEqual(receipt["status"], "INCOMPLETE")
            self.assertNotIn("C:F5", io_adapter.calls)
            self.assertNotIn("C:F12", io_adapter.calls)
            self.assertNotIn("C:F13", io_adapter.calls)
            self.assertEqual(self.replay(evidence, "F"), receipt)

    def test_packet_identity_owner_source_or_external_pin_rejects(self):
        for key, value in (("held_fd", False), ("nofollow", False),
                           ("sha256", "0" * 64), ("path", "/foreign")):
            descriptor = packet_record(self.packet)
            descriptor[key] = value
            _, receipt, io_adapter = self.f({"R:packet_before": jresult(descriptor)})
            self.assertEqual(receipt["status"], "INCOMPLETE")
            self.assertNotIn("C:F5", io_adapter.calls)
        descriptor = packet_record(self.packet)
        descriptor["after"]["inode"] += 1
        _, receipt, io_adapter = self.f({"R:packet_after": jresult(descriptor)})
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertNotIn("C:F6", io_adapter.calls)
        self.assertTrue(receipt["derived"]["load_unknown"])
        setup_value = setup("F", F_CONTEXT)
        setup_value["owned"] = False
        _, receipt, io_adapter = self.f({"R:setup": jresult(setup_value)})
        self.assertEqual(io_adapter.calls, ["R:setup"])
        self.assertEqual(receipt["status"], "INCOMPLETE")
        for packet, binding in (
            (b.fixture.Packet(self.packet.archive[:-1], self.packet.plan), self.binding),
            (self.packet, replace(self.binding, pin="0" * 64)),
        ):
            target = synthetic({})
            with self.assertRaises((b.PreparationError, b.fixture.FixtureError)):
                b.simulate_fixture(target, F_CONTEXT, packet, binding,
                                   inherited=ENV, entry_as=ENTRY_AS)
            self.assertEqual(target.calls, [])

    def test_wrong_image_config_prevents_create_and_cleanup(self):
        for key, value in (("Id", "sha256:" + "0" * 64),
                           ("Architecture", "amd64"), ("RepoTags", ["foreign"])):
            obj = image()
            obj[0][key] = value
            _, receipt, io_adapter = self.f({"C:F6": jresult(obj, rc=0)})
            self.assertEqual(receipt["status"], "INCOMPLETE")
            self.assertNotIn("C:F7", io_adapter.calls)
            self.assertNotIn("C:F12", io_adapter.calls)
        obj = image()
        obj[0]["Config"]["Cmd"] = ["/bin/sh"]
        _, receipt, _ = self.f({"C:F6": jresult(obj, rc=0)})
        self.assertEqual(receipt["status"], "INCOMPLETE")

    def test_load_timeout_interrupt_or_rejection_retains_unknown_late_effect(self):
        for value in (result(b"partial", rc=None, timed_out=True, complete=False),
                      result(b"partial", rc=None, exception="KeyboardInterrupt"),
                      result(b"", rc=1, stderr=b"late effect may still happen")):
            evidence, receipt, io_adapter = self.f({"C:F5": value})
            self.assertTrue(receipt["derived"]["load_unknown"])
            self.assertTrue(receipt["derived"]["load_attempted"])
            self.assertEqual(receipt["derived"]["create_state"], b.NOT_ATTEMPTED)
            for key in ("C:F6", "C:F7", "C:F10", "C:F11", "C:F12", "C:F13"):
                self.assertNotIn(key, io_adapter.calls)
            self.assertEqual(self.replay(evidence, "F"), receipt)

    def test_create_timeout_no_ID_or_unproved_NO_EFFECT_always_UNKNOWN(self):
        for value in (
            result(b"partial", rc=None, timed_out=True, complete=False),
            result(b"", rc=0), result(b"c" * 63 + b"\n", rc=0),
            result(b"d" * 64 + b"\n", rc=1),
            result(b"", rc=1, stderr=b'{"kind":"NO_EFFECT"}'),
            result(b"", rc=None, exception="KeyboardInterrupt"),
            result(b"", rc=-9, complete=False),
        ):
            evidence, receipt, io_adapter = self.f({"C:F7": value})
            self.assertEqual(receipt["derived"]["create_state"], b.UNKNOWN)
            self.assertTrue(receipt["derived"]["image_owned"])
            self.assertFalse(receipt["derived"]["image_removed"])
            for key in ("C:F8", "C:F9", "C:F10", "C:F11", "C:F12", "C:F13"):
                self.assertNotIn(key, io_adapter.calls)
            self.assertIn("C:F14", io_adapter.calls)
            self.assertEqual(self.replay(evidence, "F"), receipt)

    def test_foreign_used_or_mutated_container_never_gets_rm_authority(self):
        variants = []
        for key, value in (("Image", "foreign"), ("Mounts", [{"foreign": True}]),
                           ("RestartCount", True), ("Name", "/foreign")):
            obj = container()
            obj[0][key] = value
            variants.append(obj)
        for field, value in (("Pid", 1), ("Running", True), ("StartedAt", b.fixture.CREATED)):
            obj = container()
            obj[0]["State"][field] = value
            variants.append(obj)
        obj = container()
        obj[0]["Config"]["Labels"]["com.carla.fixture.run"] = "foreign"
        variants.append(obj)
        obj = container()
        obj[0]["HostConfig"]["DeviceRequests"] = [{"Capabilities": [["gpu"]]}]
        variants.append(obj)
        for obj in variants:
            _, receipt, io_adapter = self.f({"C:F8": jresult(obj, rc=0),
                                            "C:F10": jresult(obj, rc=0)})
            self.assertEqual(receipt["status"], "INCOMPLETE")
            self.assertNotIn("C:F11", io_adapter.calls)
            self.assertNotIn("C:F12", io_adapter.calls)
            self.assertNotIn("C:F13", io_adapter.calls)

    def test_container_rm_unconfirmed_blocks_image_inspect_and_rm(self):
        for value in (result(b"", rc=None, timed_out=True, complete=False),
                      result(b"", rc=1), result(b"foreign\n", rc=0)):
            evidence, receipt, io_adapter = self.f({"C:F11": value})
            self.assertFalse(receipt["derived"]["container_removed"])
            self.assertNotIn("C:F12", io_adapter.calls)
            self.assertNotIn("C:F13", io_adapter.calls)
            self.assertEqual(self.replay(evidence, "F"), receipt)

    def test_image_rm_conflict_unknown_and_identity_drift_not_cleaned(self):
        for value in (result(b"", rc=1, stderr=b"reference conflict"),
                      result(b"", rc=None, timed_out=True, complete=False),
                      result(b"other\n", rc=0)):
            _, receipt, io_adapter = self.f({"C:F13": value})
            self.assertEqual(receipt["status"], "INCOMPLETE")
            self.assertEqual(receipt["derived"]["cleanup_status"], "UNCONFIRMED")
            self.assertFalse(receipt["derived"]["image_removed"])
            self.assertEqual(io_adapter.calls.count("C:F13"), 1)
        obj = image()
        obj[0]["Id"] = "foreign"
        _, _, io_adapter = self.f({"C:F12": jresult(obj, rc=0)})
        self.assertNotIn("C:F13", io_adapter.calls)

    def test_deadline_before_create_keeps_NOT_ATTEMPTED_and_can_remove_owned_image(self):
        events = script("F", self.packet)
        keys = ["R:setup", "C:F1", "R:source_begin", "R:manifest0", "R:manifest1",
                "C:F2", "C:F3", "C:F4", "R:packet_before", "C:F5",
                "R:packet_after", "C:F6"]
        # Work ends exactly at90s; no F7 dispatch occurred.
        durations = [1, 10000, 10000, 10000, 10000, 10000,
                     10000, 10000, 9999, 9998, 1, 1]
        self.assertEqual(sum(durations), 90000)
        for key, duration in zip(keys, durations):
            events[key] = replace(events[key], duration_ms=duration, samples=samples(duration))
        evidence, receipt, io_adapter = self.f(events=events)
        self.assertEqual(receipt["derived"]["create_state"], b.NOT_ATTEMPTED)
        self.assertNotIn("C:F7", io_adapter.calls)
        self.assertNotIn("C:F10", io_adapter.calls)
        self.assertIn("C:F12", io_adapter.calls)
        self.assertTrue(receipt["derived"]["image_removed"])
        self.assertEqual(self.replay(evidence, "F"), receipt)

    def test_cleanup_reserve_clamp_F14_timeout_and_no_deadline_extension(self):
        # Each cleanup call gets <=5s; an overrun cannot be washed away by rc0.
        evidence, receipt, io_adapter = self.f({"C:F14": result(b"23456\n", duration=5001)})
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertNotIn("R:source_end", io_adapter.calls)
        rows = json.loads(evidence.raw)["events"]
        for row in rows:
            self.assertLessEqual(row["deadline_ms"], 120000)
            if row["key"] in ("C:F10", "C:F11", "C:F12", "C:F13", "C:F14"):
                self.assertLessEqual(row["deadline_ms"] - row["start_ms"], 5000)
                self.assertLessEqual(row["deadline_ms"], 115000)
        self.assertEqual(receipt["absolute_deadline_ms"], 120000)
        self.assertEqual(receipt["work_deadline_ms"], 90000)

    def test_F14_not_dispatched_when_cleanup_late_effect_consumes_its_window(self):
        events = script("F", self.packet)
        for key in ("R:setup", "C:F1", "R:source_begin", "R:manifest0",
                    "R:manifest1", "C:F2", "C:F3", "C:F4"):
            events[key] = replace(events[key], duration_ms=10000, samples=samples(10000))
        events["C:F5"] = replace(events["C:F5"], duration_ms=9868, samples=samples(9868))
        for key in ("C:F10", "C:F11", "C:F12"):
            events[key] = replace(events[key], duration_ms=5000, samples=samples(5000))
        events["C:F13"] = replace(events["C:F13"], duration_ms=10101, samples=samples(10101))
        evidence, receipt, io_adapter = self.f(events=events)
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertEqual(receipt["elapsed_ms"], 115001)
        self.assertEqual(receipt["absolute_deadline_ms"], 120000)
        self.assertNotIn("C:F14", io_adapter.calls)
        self.assertNotIn("R:source_end", io_adapter.calls)
        slot = next(x for x in receipt["slots"] if x["slot"] == "F14")
        self.assertEqual(slot["state"], "NOT_EXECUTED")
        self.assertIsNone(slot["result"])
        self.assertFalse(receipt["derived"]["image_removed"])
        self.assertEqual(self.replay(evidence, "F"), receipt)

    def test_source_PID_file_identity_or_store_drift_invalidate_receipt(self):
        for phase in ("P", "F"):
            final_slot = "C:P5" if phase == "P" else "C:F14"
            run = self.p if phase == "P" else self.f
            _, receipt, _ = run({final_slot: result(b"999\n")})
            self.assertEqual(receipt["status"], "INCOMPLETE")
            source, _ = source_bundle(12345 if phase == "P" else 23456)
            source["files"][1]["identity"]["inode"] += 1
            _, receipt, _ = run({"R:source_end": jresult(source)})
            self.assertEqual(receipt["status"], "INCOMPLETE")
        changed = info()
        changed["DriverStatus"] = [["changed", "store"]]
        _, receipt, io_adapter = self.f({"C:F3": jresult(changed, rc=0)})
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertNotIn("C:F4", io_adapter.calls)

    def test_partial_truncated_or_oversized_raw_preserved_with_original_exit(self):
        evidence, receipt, io_adapter = self.p({"C:P2": result(
            b"x" * 262145, rc=-9, complete=False, stderr=b"signal")})
        self.assertEqual(receipt["status"], "INCOMPLETE")
        row = next(x for x in json.loads(evidence.raw)["events"] if x["key"] == "C:P2")
        self.assertEqual(row["result"]["stdout"]["bytes"], 262144)
        self.assertEqual(row["result"]["stdout"]["observed_bytes"], 262145)
        self.assertTrue(row["result"]["truncated"])
        self.assertEqual(row["result"]["returncode"], -9)
        self.assertNotIn("C:P3", io_adapter.calls)
        self.assertEqual(self.replay(evidence, "P"), receipt)
        unexecuted = next(x for x in receipt["slots"] if x["slot"] == "P3")
        self.assertIsNone(unexecuted["result"])
        self.assertIsNone(unexecuted["argv"])

    def test_disk_reserve_growth_sampling_and_logical_caps_fail_closed(self):
        for monitor in (
            samples(free=255 << 30), samples(growth=9 << 20), (),
            ({"at_ms": 1, "device": 1, "roots": [b.ROOT, "/var/lib/docker"],
              "free_bytes": 257 << 30, "growth_bytes": 0},),
        ):
            event = replace(script("P")["R:setup"], samples=monitor)
            _, receipt, io_adapter = self.p({"R:setup": event})
            self.assertEqual(receipt["status"], "INCOMPLETE")
            self.assertEqual(io_adapter.calls, ["R:setup"])

    def test_filesystem_device_drift_is_not_silently_rebased(self):
        monitor = list(samples())
        monitor[-1] = dict(monitor[-1], device=2)
        event = replace(script("P")["C:P1"], samples=tuple(monitor))
        evidence, receipt, io_adapter = self.p({"C:P1": event})
        self.assertEqual(receipt["status"], "INCOMPLETE")
        self.assertNotIn("R:source_begin", io_adapter.calls)
        self.assertEqual(self.replay(evidence, "P"), receipt)

    def test_HEAD_failure_counts_raw_and_A_parser_not_transport_proof(self):
        for value in (result(head(0), rc=None, complete=False),
                      result(head(0), rc=None, timed_out=True),
                      result(head(0) + b"body", rc=None)):
            evidence, receipt, io_adapter = self.f({"H:before:0": value})
            self.assertEqual(receipt["status"], "INCOMPLETE")
            self.assertEqual(receipt["counts"]["head"], 1)
            self.assertNotIn("H:before:1", io_adapter.calls)
            self.assertNotIn("observations_sha256", receipt["derived"])
            self.assertEqual(self.replay(evidence, "F"), receipt)
        late = result(head(0), rc=None, duration=2001)
        _, receipt, _ = self.f({"H:before:0": late})
        self.assertEqual(receipt["status"], "INCOMPLETE")

    def test_strict_JSON_duplicate_nonfinite_bool_and_extra_fields(self):
        source, _ = source_bundle(12345)
        raws = [b.canonical(source)[:-1] + b',"pid":12345}',
                b'{"pid":NaN}', b'{"pid":1.0}', b"\xff", b"[" * 100]
        for raw in raws:
            _, receipt, _ = self.p({"R:source_begin": result(raw, rc=None)})
            self.assertEqual(receipt["status"], "INCOMPLETE")
        for value in (True, 0.0, "0"):
            with self.assertRaises(b.PreparationError):
                self.p({"C:P1": result(b"12345\n", rc=value)})
        source["extra"] = True
        _, receipt, _ = self.p({"R:source_begin": jresult(source)})
        self.assertEqual(receipt["status"], "INCOMPLETE")

    def test_raw_argv_identity_counts_permissions_and_summary_forgery(self):
        evidence, _, _ = self.f()
        for key, value in (("production_authorized", True), ("build_authorized", 0),
                           ("status", "READY"), ("provenance", "VERIFIED"),
                           ("elapsed_ms", 0), ("extra", None)):
            changed = json.loads(evidence.receipt)
            changed[key] = value
            with self.subTest(key=key), self.assertRaises(b.PreparationError):
                self.replay(b.Evidence(b.canonical(changed), evidence.raw), "F")
        for change in ("argv", "bytes", "pid", "order", "duplicate", "origin", "deadline"):
            raw = json.loads(evidence.raw)
            if change == "argv":
                next(row for row in raw["events"] if row["key"] == "C:F7")["request"]["argv"].append("--privileged")
            elif change == "bytes":
                raw["events"][0]["result"]["stdout"]["bytes"] += 1
            elif change == "pid":
                row = next(row for row in raw["events"] if row["key"] == "C:F1")
                row["result"]["stdout"] = dict(b.fixture._record(b"999\n"), observed_bytes=4)
            elif change == "order":
                raw["events"][:2] = list(reversed(raw["events"][:2]))
            elif change == "duplicate":
                raw["events"].append(raw["events"][0])
            elif change == "origin":
                raw["origin"] = "REAL"
            else:
                raw["events"][0]["deadline_ms"] += 1
            encoded = b.canonical(raw)
            summary = json.loads(evidence.receipt)
            summary["raw_sha256"], summary["raw_bytes"] = b.sha(encoded), len(encoded)
            with self.subTest(change=change), self.assertRaises(b.PreparationError):
                self.replay(b.Evidence(b.canonical(summary), encoded), "F")
        for raw in (evidence.raw + b" ", b"x" * ((8 << 20) + 1)):
            with self.assertRaises(b.PreparationError):
                self.replay(b.Evidence(evidence.receipt, raw), "F")

    def test_default_plan_execute_and_local_adapter_always_PAUSED(self):
        with mock.patch.object(b.fixture, "generate_packet",
                               side_effect=AssertionError("no default archive")):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(b.main([]), 0)
                self.assertEqual(b.main(["--execute"]), 3)
                self.assertEqual(b.main(["--execute", "--pin", "fake"]), 3)
            rows = [json.loads(line) for line in output.getvalue().splitlines()]
            self.assertEqual([row["mode"] for row in rows],
                             ["PLAN_ONLY", "PAUSED", "PAUSED"])
        for pin in (None, "forged"):
            with mock.patch.object(b, "_LIVE_REVIEW_PIN", pin):
                with self.assertRaises(b.PausedError):
                    b.execute()
                with self.assertRaises(b.PausedError):
                    b.PausedLocalAdapter().exchange("C:P1", {}, 1, {}, [None, None])
        with self.assertRaises(b.PreparationError):
            b.simulate_provenance(b.PausedLocalAdapter(), P_CONTEXT,
                                 inherited=ENV, entry_as=ENTRY_AS)

    def test_no_real_I_O_process_socket_source_reads_or_special_nodes(self):
        with contextlib.ExitStack() as stack:
            for target in ("builtins.open", "io.open", "os.open", "os.stat",
                           "subprocess.Popen", "socket.socket", "socket.create_connection",
                           "os.readlink", "os.mkfifo", "os.symlink",
                           "tarfile.TarFile.extract", "tarfile.TarFile.extractall"):
                stack.enter_context(mock.patch(target, side_effect=AssertionError(target)))
            p, _, _ = self.p()
            self.replay(p, "P")
            f, _, _ = self.f()
            self.replay(f, "F")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main([]), 0)

    def test_import_performs_no_environment_platform_filesystem_or_transport_probe(self):
        source = (ROOT / "scripts/carla/observe_daemon_fixture.py").read_bytes()
        compiled = compile(source, "<B-import-probe>", "exec")
        module = types.ModuleType("_B_import_probe")
        with contextlib.ExitStack() as stack:
            for target in ("builtins.open", "io.open", "os.open", "os.getenv", "os.stat",
                           "subprocess.Popen", "socket.socket", "os.sched_getaffinity"):
                stack.enter_context(mock.patch(target, side_effect=AssertionError(target)))
            stack.enter_context(mock.patch.dict(sys.modules, {module.__name__: module}))
            exec(compiled, module.__dict__)
        self.assertIsNone(module._LIVE_REVIEW_PIN)


if __name__ == "__main__":
    unittest.main()
