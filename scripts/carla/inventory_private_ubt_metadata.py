#!/usr/bin/env python3
"""Plan or capture the fixed stopped-image package metadata inventory."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import uuid


HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "carla_metadata_inventory_runner", HERE / "run_isolated_baseline.py")
if SPEC is None or SPEC.loader is None:
    raise ValueError("adjacent reviewed runner is unavailable")
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)
task = runner.task
private, _ = task.load_fixed_module(HERE / task.PRIVATE_HELPER, "ue_private_link_ubt")

OUTPUT_ROOT = runner.PROJECT_ROOT / "artifacts/carla-private-ubt-metadata"
NAME_PATTERN = r"carla-private-ubt-metadata-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}"
SOURCE_PATHS = {
    "inventory_private_ubt_metadata.py": HERE / "inventory_private_ubt_metadata.py",
    "run_isolated_baseline.py": HERE / "run_isolated_baseline.py",
    "isolated_build_task.py": HERE / "isolated_build_task.py",
    task.PRIVATE_HELPER: HERE / task.PRIVATE_HELPER,
    private.ASSET_UNION_NAME: HERE.parent.parent / "config/carla" / private.ASSET_UNION_NAME,
}


class EvidenceIO:
    """One deadline and conservative read reservations within the existing I/O caps."""

    def __init__(self, deadline):
        if type(deadline) not in (int, float) or not math.isfinite(deadline):
            raise ValueError("metadata inventory requires its original absolute deadline")
        self.deadline = deadline
        self.state = {"deadline": deadline, "file_operations": 0, "reserved_read_bytes": 0,
                      "completed_read_bytes": 0, "max_read_bytes": task.MAX_HASH_BYTES,
                      "max_file_operations": task.BUILTIN_MAX_ENTRIES}

    def check(self):
        if time.monotonic() >= self.deadline:
            raise ValueError("metadata inventory original deadline expired")

    def reserve(self, limit, *, operations=1):
        self.check()
        if type(limit) is not int or limit < 0 or type(operations) is not int or operations <= 0:
            raise ValueError("metadata inventory local read reservation type")
        self.state["file_operations"] += operations
        self.state["reserved_read_bytes"] += limit
        if self.state["file_operations"] > task.BUILTIN_MAX_ENTRIES \
                or self.state["reserved_read_bytes"] > task.MAX_HASH_BYTES:
            raise ValueError("metadata inventory existing local hash/read allowance exceeded")

    def read_bytes(self, path, limit=task.MAX_JSON):
        self.reserve(limit)
        data = task.read_bytes(path, limit)
        self.state["completed_read_bytes"] += len(data)
        self.check()
        return data

    def file_identity(self, path, limit=task.MAX_FILE, owned=True, deadline=None):
        if deadline is not None and deadline != self.deadline:
            raise ValueError("metadata inventory local hash deadline differs")
        self.reserve(limit)
        value = task.file_identity(path, limit, owned=owned, deadline=self.deadline)
        self.state["completed_read_bytes"] += value["bytes"]
        self.check()
        return value

    def api(self):
        api = task.evidence_api()
        api.read_bytes, api.file_identity = self.read_bytes, self.file_identity
        return api

    def sample(self):
        self.check()


class RawVerificationReader:
    def __init__(self, stream, evidence, aggregate):
        self.stream, self.evidence, self.aggregate = stream, evidence, aggregate
        self.digest, self.size = hashlib.sha256(), 0

    def read(self, size):
        self.evidence.check()
        block = self.stream.read(min(size, max(0, runner.BUILTIN_MAX_STREAM
                                              - self.aggregate["transport_bytes"]) + 1))
        self.evidence.state["completed_read_bytes"] += len(block)
        self.size += len(block)
        self.digest.update(block)
        self.aggregate["transport_bytes"] += len(block)
        if self.aggregate["transport_bytes"] > runner.BUILTIN_MAX_STREAM:
            raise ValueError("metadata inventory original raw aggregate exceeded")
        self.evidence.check()
        return block

    def identity(self):
        return {"bytes": self.size, "sha256": self.digest.hexdigest()}


def source_seals(*, deadline, evidence):
    if deadline != evidence.deadline:
        raise ValueError("metadata inventory source deadline differs")
    evidence.check()
    return {name: evidence.file_identity(path, task.MAX_JSON, deadline=deadline)
            for name, path in SOURCE_PATHS.items()}


def plan():
    name = ("carla-private-ubt-metadata-"
            + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex)
    return {
        "schema_version": 1, "status": "PLAN_ONLY", "build_authorized": False,
        "image_id": runner.IMAGE_ID, "name": name, "attempt_dir": str(OUTPUT_ROOT / name),
        "container_started": False, "snapshot_required": False,
        "create_argv": runner.create_arguments(
            None, OUTPUT_ROOT / name, name, task.COMPILE_LINK_PROFILE, metadata_only=True),
        "docker_endpoint": runner.DOCKER_ENDPOINT,
        "operations": ["image inspect", "container create", "container inspect",
                       "82 fixed HEAD/archive", "14 fixed container cp", "container inspect", "container rm"],
        "source_paths": list(private.metadata_paths()),
        "parent_paths": list(private.metadata_parent_paths()),
        "copy_destination": "input/" + private.PACKAGE_METADATA_COPY,
        "declaration": private.ASSET_UNION_IDENTITY,
        "limits": {
            **runner.builtin_policy(), "root": str(private.PACKAGE_METADATA_ROOT),
            "file_bytes": private.PACKAGE_METADATA_MAX_FILE,
            "metadata_payload_bytes": private.PACKAGE_METADATA_MAX_BYTES,
            "metadata_members": 14, "head_requests": 82, "control_commands": 7,
            "control_stream_bytes_each": task.MAX_JSON,
            "cpus": 2, "memory": runner.MEMORY, "memory_swap": runner.MEMORY, "pids": 512,
        },
        "host_disk_monitor_policy": runner.disk_monitor_policy(),
        "proves": "FIXED_IMAGE_METADATA_AVAILABILITY_ONLY",
    }


class CaptureSink:
    def __init__(self, stream, budget):
        self.stream, self.budget, self.size = stream, budget, 0
        self.data = bytearray()

    def write(self, data):
        self.size += len(data)
        for key, limit in (("transport_bytes", runner.BUILTIN_MAX_STREAM),
                           ("metadata_bytes", runner.BUILTIN_MAX_METADATA)):
            self.budget[key] = self.budget.get(key, 0) + len(data)
            if self.budget[key] > limit:
                raise ValueError("metadata inventory shared control/raw byte bound exceeded")
        if self.size > task.MAX_JSON:
            raise ValueError("metadata inventory control output exceeds JSON bound")
        written = self.stream.write(data)
        if type(written) is not int or not 0 <= written <= len(data):
            raise ValueError("invalid metadata inventory sink write result")
        self.data.extend(data[:written])
        if written != len(data):
            raise ValueError("short metadata inventory sink write")
        return written

    def flush(self):
        self.stream.flush()


def retained_stream(artifacts, path, limit, evidence, stream):
    try:
        stream.flush()
        return {"path": path, **evidence.file_identity(artifacts.path / path, limit)}
    except (OSError, ValueError) as error:
        return {"path": path, "verification": "INCOMPLETE", "error": str(error)[:4096]}


def daemon_observations(extraction):
    """Display retained headers, without granting unsupported daemon authority."""
    observed = set()
    for rows in extraction.get("parents", {}).values():
        for row in rows[:41]:
            try:
                raw = private.base64.b64decode(row.get("response", ""), validate=True)
                if len(raw) > private.PARENT_RAW_MAX:
                    continue
                headers = tuple(line[:512].decode("ascii", "backslashreplace")
                                for line in raw.split(b"\r\n")
                                if line.lower().startswith((b"server:", b"api-version:")))
                observed.add(headers)
            except (ValueError, TypeError):
                continue
    return [list(headers) for headers in sorted(observed)]


class InventoryDocker(runner.DockerCLI):
    """Use the reviewed transport, with no start/stop/kill/exec operation."""

    def __init__(self, attempt, artifacts, *, name, deadline, watcher, budget, records, evidence):
        super().__init__(attempt, artifacts)
        if evidence.deadline != deadline:
            raise ValueError("metadata inventory transport deadline differs")
        self.evidence = evidence
        self.artifacts, self.name = artifacts, name
        self.deadline, self.watcher, self.budget, self.records = deadline, watcher, budget, records
        self.identifier = None
        self.metadata_only = True

    def call(self, args, timeout=30, sinks=None, check=True, watcher=None):
        valid = args == ["image", "inspect", runner.IMAGE_ID] or (
            self.identifier is None and args == runner.create_arguments(
                None, self.artifacts.path, self.name, task.COMPILE_LINK_PROFILE, metadata_only=True))
        if self.identifier is not None:
            valid = valid or args in (["container", "inspect", self.identifier],
                                      ["container", "rm", self.identifier])
        if not valid or sinks is not None or watcher is not None:
            raise ValueError("operation outside fixed stopped metadata inventory")
        if len(self.records) >= 7:
            raise ValueError("metadata inventory control command count bound")
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("metadata inventory shared capture deadline")
        for key in ("physical_headers", "logical_entries"):
            self.budget[key] = self.budget.get(key, 0) + 1
            if self.budget[key] > task.BUILTIN_MAX_ENTRIES:
                raise ValueError("metadata inventory shared control record count bound")
        index = len(self.records)
        row = {"argv": args, "raw_returncode": None, "stdout": f"control-{index}.stdout",
               "stderr": f"control-{index}.stderr"}
        self.records.append(row)
        with self.artifacts.open_new(row["stdout"]) as stdout, \
                self.artifacts.open_new(row["stderr"]) as stderr:
            output, errors = CaptureSink(stdout, self.budget), CaptureSink(stderr, self.budget)
            try:
                result = super().call(
                    args, timeout=min(timeout, remaining),
                    sinks=(output, errors), check=False, watcher=self.watcher, state=row)
            finally:
                for key, sink in (("stdout", output), ("stderr", errors)):
                    measured = retained_stream(self.artifacts, row[key], task.MAX_JSON, self.evidence, sink)
                    row[key + "_identity"] = {field: value for field, value in measured.items() if field != "path"}
                    row[key + "_retained_bytes"] = measured.get("bytes")
            if check and result.returncode != 0:
                raise ValueError(f"metadata inventory Docker command exited {result.returncode}")
        return subprocess.CompletedProcess(args, result.returncode, bytes(output.data), bytes(errors.data))

    def create(self, arguments):
        self.identifier = super().create(arguments)
        return self.identifier

    def copy_image_builtins(self, *args, **kwargs):
        raise ValueError("builtin copy is outside metadata-only scope")

    def copy_image_link_input(self, *args, **kwargs):
        raise ValueError("archive copy is outside metadata-only scope")

    def copy_package_metadata(self, identifier, index, consume, *, deadline, watcher, stderr, state, budget):
        if identifier != self.identifier or type(index) is not int or not 0 <= index < 14 \
                or deadline != self.deadline or budget is not self.budget or watcher is not self.watcher:
            raise ValueError("metadata inventory fixed owned copy authority")
        path = f"package-metadata-{index}.tar"
        errors = CaptureSink(stderr, budget)
        with self.artifacts.open_new(path) as stdout:
            try:
                return super().copy_package_metadata(
                    identifier, index, consume, deadline=deadline, watcher=watcher,
                    stderr=errors, state=state, budget=budget, raw_stdout=stdout)
            finally:
                state["raw_stdout"] = retained_stream(
                    self.artifacts, path, runner.BUILTIN_MAX_STREAM, self.evidence, stdout)
                state["raw_stderr"] = retained_stream(
                    self.artifacts, f"package-metadata-{index}.stderr", task.MAX_JSON, self.evidence, errors)
                state["raw_stdout_retained_bytes"] = state["raw_stdout"].get("bytes")
                state["raw_stderr_observed_bytes"] = errors.size
                state["raw_stderr_retained_bytes"] = state["raw_stderr"].get("bytes")

    def inspect_package_parents(self, identifier, *, deadline, watcher, state, budget):
        if identifier != self.identifier or deadline != self.deadline \
                or budget is not self.budget or watcher is not self.watcher:
            raise ValueError("metadata inventory fixed owned parent authority")
        return super().inspect_package_parents(
            identifier, deadline=deadline, watcher=watcher, state=state, budget=budget)


def cleanup(docker, identifier, name, attempt):
    result = {"attempted": True, "stopped": False, "removed": False}
    try:
        observed = docker.inspect(identifier)
        runner.validate_container(observed, identifier, name, None, attempt,
                                  task.COMPILE_LINK_PROFILE, metadata_only=True)
        result.update(stopped=True, stopped_inspect=observed)
        result["remove_response"] = docker.remove(identifier)
        if result["remove_response"] != identifier:
            raise ValueError("metadata inventory removal did not confirm full owned ID")
        result["removed"] = True
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    return result


def validate_control_records(artifacts, records, identifier, name, image, *, evidence):
    """Bind parsed inspections to the retained original control stdout bytes."""
    evidence.check()
    fields = {"argv", "raw_returncode", "stdout", "stderr", "stdout_bytes", "stderr_bytes",
              "capture_complete", "stdout_identity", "stderr_identity",
              "stdout_retained_bytes", "stderr_retained_bytes"}
    if type(records) is not list or len(records) != 7 or any(
                                type(row) is not dict or set(row) != fields
                                or type(row.get("raw_returncode")) is not int
                                or row["raw_returncode"] != 0 or row.get("capture_complete") is not True
                                for row in records):
        raise ValueError("metadata inventory control command/exit evidence incomplete")
    expected = [
        ["image", "inspect", runner.IMAGE_ID],
        runner.create_arguments(None, artifacts.path, name, task.COMPILE_LINK_PROFILE, metadata_only=True),
        *(["container", "inspect", identifier] for _ in range(4)),
        ["container", "rm", identifier],
    ]
    inspections, control_bytes = [], 0
    for index, (row, argv) in enumerate(zip(records, expected)):
        if row["argv"] != argv or row["stdout"] != f"control-{index}.stdout" \
                or row["stderr"] != f"control-{index}.stderr":
            raise ValueError("metadata inventory control origin/order differs")
        data = evidence.read_bytes(artifacts.path / row["stdout"], task.MAX_JSON)
        errors = evidence.read_bytes(artifacts.path / row["stderr"], task.MAX_JSON)
        control_bytes += len(data) + len(errors)
        if not private.same(private.identity(data), row["stdout_identity"]) \
                or not private.same(private.identity(errors), row["stderr_identity"]) \
                or type(row.get("stdout_bytes")) is not int or row["stdout_bytes"] != len(data) \
                or type(row.get("stderr_bytes")) is not int or row["stderr_bytes"] != len(errors) \
                or type(row.get("stdout_retained_bytes")) is not int or row["stdout_retained_bytes"] != len(data) \
                or type(row.get("stderr_retained_bytes")) is not int or row["stderr_retained_bytes"] != len(errors):
            raise ValueError("metadata inventory original control stream changed")
        if index == 0:
            if not private.same(runner.json_inspect(data), image):
                raise ValueError("metadata inventory image inspection origin differs")
        elif index in (1, 6):
            if data.decode("ascii").strip() != identifier:
                raise ValueError("metadata inventory full create/removal ID differs")
        else:
            inspection = runner.json_inspect(data)
            runner.validate_container(inspection, identifier, name, None, artifacts.path,
                                      task.COMPILE_LINK_PROFILE, metadata_only=True)
            inspections.append(inspection)
    for phase, inspection in zip(("before", "after"), inspections[1:3]):
        if not private.same(task.strict_json(evidence.read_bytes(
                artifacts.path / ("package-metadata-" + phase + ".json"))), inspection):
            raise ValueError("metadata inventory serialized copy inspection origin differs")
    evidence.check()
    return {
        "transport_bytes": control_bytes, "stream_bytes": 0, "metadata_bytes": control_bytes,
        "physical_headers": 7, "logical_entries": 7, "parent_head_requests": 0,
        "payload_bytes": 0, "package_metadata_payload": 0, "package_metadata_members": 0,
    }


ORIGINAL_LIMITS = {
    "transport_bytes": runner.BUILTIN_MAX_STREAM, "stream_bytes": runner.BUILTIN_MAX_STREAM,
    "metadata_bytes": runner.BUILTIN_MAX_METADATA, "physical_headers": task.BUILTIN_MAX_ENTRIES,
    "logical_entries": task.BUILTIN_MAX_ENTRIES, "parent_head_requests": 82,
    "payload_bytes": task.BUILTIN_MAX_BYTES, "package_metadata_payload": private.PACKAGE_METADATA_MAX_BYTES,
    "package_metadata_members": 14,
}


def check_original_bounds(value):
    if type(value) is not dict or set(value) != set(ORIGINAL_LIMITS) or any(
            type(value[key]) is not int or not 0 <= value[key] <= maximum
            for key, maximum in ORIGINAL_LIMITS.items()):
        raise ValueError("metadata inventory original aggregate bounds/counters differ")


def validate_copy_records(attempt, rows, identifier, *, evidence, control_budget, capture_budget):
    evidence.check()
    check_original_bounds(capture_budget)
    check_original_bounds(control_budget)
    aggregate = control_budget.copy()
    # This is local revalidation of retained inputs, not new transport or copies.
    copied = private.load_copied_metadata(attempt / "input", evidence.api(), deadline=evidence.deadline)
    evidence.check()
    if copied["portable"]["container_id"] != identifier:
        raise ValueError("metadata inventory copied file container identity differs")
    expected_files = {row["source_path"]: {key: row[key] for key in ("bytes", "sha256")}
                      for row in copied["portable"]["files"]}
    parent_data = evidence.read_bytes(attempt / "input" / private.PACKAGE_PARENT_MANIFEST)
    if not private.same(private.identity(parent_data), {
            key: copied["portable"]["parent_evidence"][key] for key in ("bytes", "sha256")}):
        raise ValueError("metadata inventory parent evidence changed during raw verification")
    parents = private.validate_parent_evidence(parent_data, identifier)
    evidence.check()
    for phase in ("before", "after"):
        for row in parents[phase]:
            evidence.check()
            size = sum(len(private.base64.b64decode(row[key], validate=True)) for key in ("request", "response"))
            size += len(json.dumps(row["stat"], indent=2, sort_keys=True).encode())
            for key in ("transport_bytes", "stream_bytes", "metadata_bytes"):
                aggregate[key] += size
            for key in ("physical_headers", "logical_entries", "parent_head_requests"):
                aggregate[key] += 1
            check_original_bounds(aggregate)
    if type(rows) is not list or len(rows) != 14:
        raise ValueError("metadata inventory copy set incomplete")
    for index, row in enumerate(rows):
        if type(row) is not dict or row.get("command") != [
                "container", "cp", identifier + ":" + private.metadata_paths()[index], "-"] \
                or type(row.get("raw_returncode")) is not int or row["raw_returncode"] != 0 \
                or row.get("raw_stdout_complete") is not True:
            raise ValueError("metadata inventory original copy command/exit differs")
        for key, suffix in (("raw_stdout", ".tar"), ("raw_stderr", ".stderr")):
            value = row.get(key)
            if type(value) is not dict or set(value) != {"path", "bytes", "sha256"} \
                    or value["path"] != f"package-metadata-{index}" + suffix \
                    or type(value["bytes"]) is not int or value["bytes"] < 0 \
                    or type(value["sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", value["sha256"]):
                raise ValueError("metadata inventory original copy stream changed")
        if type(row.get("raw_stdout_observed_bytes")) is not int \
                or row["raw_stdout_observed_bytes"] != row["raw_stdout"]["bytes"] \
                or type(row.get("raw_stdout_retained_bytes")) is not int \
                or row.get("raw_stdout_retained_bytes") != row["raw_stdout"]["bytes"]:
            raise ValueError("metadata inventory original copy stdout was only a prefix")
        if type(row.get("raw_stderr_observed_bytes")) is not int \
                or row["raw_stderr_observed_bytes"] != row["raw_stderr"]["bytes"] \
                or type(row.get("raw_stderr_retained_bytes")) is not int \
                or row["raw_stderr_retained_bytes"] != row["raw_stderr"]["bytes"]:
            raise ValueError("metadata inventory original copy stderr was only a prefix")
        observed_errors = evidence.file_identity(attempt / row["raw_stderr"]["path"], task.MAX_JSON)
        if not private.same(observed_errors, {key: row["raw_stderr"][key] for key in ("bytes", "sha256")}):
            raise ValueError("metadata inventory original copy stream changed")
        for key in ("transport_bytes", "metadata_bytes"):
            aggregate[key] += observed_errors["bytes"]
        check_original_bounds(aggregate)
        evidence.reserve(runner.BUILTIN_MAX_STREAM)
        # The existing adjacent helper loader has three bounded source-read
        # segments; reserve their worst case without creating a new hash budget.
        evidence.reserve(3 * task.MAX_JSON, operations=3)
        with task.regular_file(attempt / row["raw_stdout"]["path"], runner.BUILTIN_MAX_STREAM) as (stream, _):
            raw = RawVerificationReader(stream, evidence, aggregate)
            files = runner.extract_builtin_tar(
                raw, None, deadline=evidence.deadline, watcher=evidence, budget=aggregate,
                metadata_index=index, verify_only=True)
            if not private.same(raw.identity(), {key: row["raw_stdout"][key] for key in ("bytes", "sha256")}):
                raise ValueError("metadata inventory original copy stream changed")
        evidence.check()
        source = private.metadata_paths()[index]
        if not private.same(files, {source: expected_files[source]}):
            raise ValueError("metadata inventory original raw payload differs from sealed copied member")
        check_original_bounds(aggregate)
    if not private.same(aggregate, capture_budget):
        raise ValueError("metadata inventory recomputed original aggregate differs from capture counters")
    final_copied = private.load_copied_metadata(
        attempt / "input", evidence.api(), deadline=evidence.deadline)
    if not private.same(final_copied, copied):
        raise ValueError("metadata inventory copied tree changed during original raw verification")
    evidence.check()
    return aggregate


def _absent_publication_leaf(parent, name):
    if name not in ("inventory-result.pending", "inventory-result.failure.json"):
        raise ValueError("unsupported fixed publication guard")
    try:
        os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return
    raise ValueError("metadata inventory publication conflict: " + name)


class _CandidateCloseUncertain(ValueError):
    pass


def _candidate_state(value):
    return runner.BindPins.identity(value) + (
        value.st_size, value.st_nlink, value.st_mtime_ns, value.st_ctime_ns)


@contextmanager
def _result_candidate(artifacts, data, evidence):
    evidence.check()
    if len(data) > task.MAX_JSON:
        raise ValueError("metadata inventory candidate exceeds JSON bound")
    parent = artifacts.directory_fd()
    temporary = getattr(os, "O_TMPFILE", None)
    if type(temporary) is not int:
        raise ValueError("metadata inventory unnamed candidate operation unsupported")
    fd = os.open(".", temporary | os.O_RDWR | os.O_CLOEXEC, 0o600, dir_fd=parent)
    try:
        original = os.fstat(fd)
        if original.st_mode != (stat.S_IFREG | 0o600) or original.st_uid != os.geteuid() \
                or original.st_gid != os.getegid() or original.st_nlink != 0 or original.st_size != 0:
            raise ValueError("metadata inventory unnamed candidate is not private/empty/regular")
        written = 0
        while written < len(data):
            evidence.check()
            count = os.write(fd, data[written:written + 65536])
            if type(count) is not int or not 0 < count <= min(65536, len(data) - written):
                raise ValueError("metadata inventory candidate short/invalid write")
            written += count
        os.fsync(fd)
        evidence.check()
        current = os.fstat(fd)
        if runner.BindPins.identity(current) != runner.BindPins.identity(original):
            raise ValueError("metadata inventory candidate inode changed during write")
        yield fd, current
    finally:
        previous = sys.exc_info()[1]
        try:
            os.close(fd)
        except OSError as error:
            detail = "; original error: " + str(previous)[:1024] if previous is not None else ""
            raise _CandidateCloseUncertain(
                "metadata inventory candidate close is uncertain: " + str(error) + detail) from error


def _candidate_bytes(fd, data, original, evidence, links):
    evidence.check()
    before = os.fstat(fd)
    if before.st_mode != (stat.S_IFREG | 0o600) or before.st_uid != os.geteuid() \
            or before.st_gid != os.getegid() or before.st_nlink != links \
            or before.st_size != len(data) \
            or runner.BindPins.identity(before) != runner.BindPins.identity(original) \
            or before.st_mtime_ns != original.st_mtime_ns \
            or links == 0 and before.st_ctime_ns != original.st_ctime_ns:
        raise ValueError("metadata inventory pinned candidate metadata differs")
    os.lseek(fd, 0, os.SEEK_SET)
    copied = bytearray()
    while len(copied) < len(data):
        evidence.check()
        block = os.read(fd, min(65536, len(data) - len(copied)))
        copied.extend(block)
        evidence.check()
        if not block:
            raise ValueError("metadata inventory pinned candidate ended early")
    after = os.fstat(fd)
    if copied != data or _candidate_state(before) != _candidate_state(after):
        raise ValueError("metadata inventory pinned candidate bytes/metadata changed")
    evidence.check()
    return after


def persist_result(artifacts, result, evidence):
    def serialized():
        data = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
        if len(data) > task.MAX_JSON:
            raise ValueError("metadata inventory result exceeds JSON bound; raw artifacts retained")
        return data

    result["publication_protocol"] = "UNNAMED_FD_LINK_NOREPLACE_V1"
    result["publication_failure_path"] = None
    if result["status"] == "METADATA_INVENTORY_CAPTURED_UNEVALUATED":
        try:
            parent = artifacts.directory_fd()
            artifacts.pins.check()
            _absent_publication_leaf(parent, "inventory-result.pending")
            _absent_publication_leaf(parent, "inventory-result.failure.json")
            # These fixed publication reads are reserved, not added to the
            # completed adapter measurements after the JSON has been frozen.
            evidence.reserve(2 * task.MAX_JSON, operations=2)
            evidence.state["publication_reserved_read_bytes"] = 2 * task.MAX_JSON
            evidence.check()
            data = serialized()
            evidence.check()
            with _result_candidate(artifacts, data, evidence) as (fd, original):
                _candidate_bytes(fd, data, original, evidence, 0)
                artifacts.pins.check()
                _absent_publication_leaf(parent, "inventory-result.pending")
                _absent_publication_leaf(parent, "inventory-result.failure.json")
                evidence.check()
                os.link(f"/proc/self/fd/{fd}", "inventory-result.json",
                        dst_dir_fd=parent, follow_symlinks=True)
                evidence.check()
                published = _candidate_bytes(fd, data, original, evidence, 1)
                linked = os.stat("inventory-result.json", dir_fd=parent, follow_symlinks=False)
                if _candidate_state(linked) != _candidate_state(published):
                    raise ValueError("metadata inventory published leaf differs from pinned candidate")
                _absent_publication_leaf(parent, "inventory-result.pending")
                _absent_publication_leaf(parent, "inventory-result.failure.json")
                artifacts.pins.check()
                evidence.check()
            artifacts.pins.check()
            if artifacts.directory_fd() != parent:
                raise ValueError("metadata inventory held publication parent changed")
            _absent_publication_leaf(parent, "inventory-result.pending")
            _absent_publication_leaf(parent, "inventory-result.failure.json")
            linked = os.stat("inventory-result.json", dir_fd=parent, follow_symlinks=False)
            if _candidate_state(linked) != _candidate_state(published):
                raise ValueError("metadata inventory published leaf changed after candidate close")
            evidence.check()
            return
        except _CandidateCloseUncertain as error:
            result["status"] = "METADATA_INVENTORY_INCOMPLETE"
            result["errors"].append(str(error))
            return
        except (OSError, ValueError) as error:
            result["status"] = "METADATA_INVENTORY_INCOMPLETE"
            result["errors"].append(str(error))
    # The candidate context has closed before any failure write. Existing
    # evidence of any type is never overwritten, followed, or unlinked.
    for name in ("inventory-result.json", "inventory-result.failure.json"):
        result["publication_failure_path"] = name
        try:
            artifacts.write_new(name, serialized())
            return
        except (OSError, ValueError) as error:
            result["errors"].append("failure record " + name + ": " + str(error))
    result["publication_failure_path"] = None


def execute(docker_factory=InventoryDocker):
    if (os.geteuid(), os.getegid()) != (1000, 1000):
        raise ValueError("metadata inventory requires invoking uid:gid 1000:1000")
    deadline = time.monotonic() + task.BUILTIN_MAX_SECONDS
    evidence = EvidenceIO(deadline)
    # The fixed collector and final shared check perform fewer than 256
    # adjacent-helper/metadata read segments, each bounded by MAX_JSON.
    evidence.reserve(256 * task.MAX_JSON, operations=256)
    evidence.state["shared_helper_reserved_read_bytes"] = 256 * task.MAX_JSON
    result = {**plan(), "status": "METADATA_INVENTORY_INCOMPLETE", "errors": [], "cleaned": False,
              "commands": [], "extraction": {}, "shared_budget": {}}
    result["local_evidence_io"] = evidence.state
    attempt = Path(result["attempt_dir"])
    if attempt.parent != OUTPUT_ROOT or not re.fullmatch(NAME_PATTERN, attempt.name):
        raise ValueError("metadata inventory fixed attempt path")
    # Existing project ancestors may be group writable. The new leaf is private
    # and opened without following links, then held by the reviewed FD pins.
    with task.directory_fd(OUTPUT_ROOT.parent) as parent:
        if os.fstat(parent).st_uid != os.geteuid():
            raise ValueError("metadata inventory artifact parent ownership")
        try:
            os.mkdir(OUTPUT_ROOT.name, mode=0o700, dir_fd=parent)
        except FileExistsError:
            pass
        with runner.BindPins([OUTPUT_ROOT]) as pins:
            linked = os.stat(OUTPUT_ROOT.name, dir_fd=parent, follow_symlinks=False)
            if runner.BindPins.identity(linked) != runner.BindPins.identity(
                    os.fstat(pins.private_fd(OUTPUT_ROOT))):
                raise ValueError("metadata inventory artifact root changed")
            pins.mkdir(OUTPUT_ROOT, attempt.name)
            artifacts = runner.AttemptDirectory(attempt, pins)
            artifacts.mkdir("input")
            artifacts.mkdir("sources")
            docker = identifier = monitor = image = copied = None
            try:
                monitor = runner.DiskMonitor(attempt, pins)
                monitor.start()
                result["sources"] = source_seals(deadline=deadline, evidence=evidence)
                private.metadata_cohort(evidence.read_bytes(SOURCE_PATHS[private.ASSET_UNION_NAME]))
                evidence.check()
                for filename, source in SOURCE_PATHS.items():
                    evidence.check()
                    artifacts.write_new("sources/" + filename, evidence.read_bytes(source))
                    evidence.check()
                docker = docker_factory(
                    attempt, artifacts, name=attempt.name, deadline=deadline, watcher=monitor,
                    budget=result["shared_budget"], records=result["commands"], evidence=evidence)
                image = docker.image_inspect()
                runner.validate_image(image)
                artifacts.write_json("image-inspect.json", image)
                identifier = docker.create(result["create_argv"])
                result["container_id"] = identifier
                observed = docker.inspect(identifier)
                runner.validate_container(observed, identifier, attempt.name, None, attempt,
                                          task.COMPILE_LINK_PROFILE, metadata_only=True)
                artifacts.write_json("container-created.json", observed)
                copied = runner.collect_package_metadata(
                    artifacts, docker, identifier, attempt.name, None, deadline=deadline,
                    watcher=monitor, budget=result["shared_budget"], state=result["extraction"],
                    metadata_only=True)
                result["metadata"] = copied
                result["documents"] = []
                for index, relative in enumerate(private.PACKAGE_METADATA_FILES):
                    evidence.check()
                    row = {"path": relative, "status": "INCOMPLETE"}
                    try:
                        row.update(private.inspect_metadata_document(evidence.read_bytes(
                            attempt / "input" / private.PACKAGE_METADATA_COPY / relative,
                            private.PACKAGE_METADATA_MAX_FILE), index))
                    except (ValueError, private.ET.ParseError) as error:
                        row["error"] = str(error)
                    result["documents"].append(row)
                    evidence.check()
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                result["errors"].append(str(error))
            finally:
                if docker is not None and identifier is not None:
                    result["cleanup"] = cleanup(docker, identifier, attempt.name, attempt)
                    result["cleaned"] = result["cleanup"].get("removed") is True
                if monitor is not None:
                    try:
                        monitor.finish()
                    except (OSError, ValueError) as error:
                        result["errors"].append(str(error))
                    finally:
                        monitor.close()
                    result["disk_monitor"] = monitor.report()
                result["observed_daemon_headers_untrusted"] = daemon_observations(result["extraction"])
            try:
                evidence.check()
                if monitor is None or not result["cleaned"] or copied is None:
                    raise ValueError("metadata inventory capture/cleanup incomplete")
                runner.validate_disk_monitor(
                    result["disk_monitor"], attempt, runner.BindPins.identity(os.fstat(pins.private_fd(attempt))))
                runner.validate_report_headroom(result["disk_monitor"])
                control_budget = validate_control_records(
                    artifacts, result["commands"], identifier, attempt.name, image, evidence=evidence)
                result["verified_original_input_budget"] = validate_copy_records(
                    attempt, result["extraction"].get("copies"), identifier, evidence=evidence,
                    control_budget=control_budget, capture_budget=result["shared_budget"])
                runner.check_package_metadata(
                    attempt, copied, identifier, attempt.name, None, deadline=deadline, metadata_only=True)
                evidence.check()
                if not private.same(source_seals(deadline=deadline, evidence=evidence), result["sources"]):
                    raise ValueError("metadata inventory source cohort changed during capture")
                for filename, expected in result["sources"].items():
                    if not private.same(evidence.file_identity(
                            attempt / "sources" / filename, task.MAX_JSON), expected):
                        raise ValueError("metadata inventory retained source bytes changed")
                pins.check()
                evidence.check()
                if not result["errors"]:
                    result["status"] = "METADATA_INVENTORY_CAPTURED_UNEVALUATED"
            except (OSError, ValueError) as error:
                result["errors"].append(str(error))
            persist_result(artifacts, result, evidence)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", action="store_true",
                        help="capture the fixed metadata cohort (requires separate execution approval)")
    args = parser.parse_args(argv)
    try:
        value = execute() if args.capture else plan()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "METADATA_INVENTORY_INCOMPLETE", "error": str(error),
                          "build_authorized": False}, sort_keys=True))
        return 1
    print(json.dumps(value, indent=2, sort_keys=True))
    return 0 if value["status"] in ("PLAN_ONLY", "METADATA_INVENTORY_CAPTURED_UNEVALUATED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
