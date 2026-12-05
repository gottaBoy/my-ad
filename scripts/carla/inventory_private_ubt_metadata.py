#!/usr/bin/env python3
"""Plan or capture the fixed stopped-image package metadata inventory."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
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


def source_seals():
    return {name: task.file_identity(path, task.MAX_JSON)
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


def retained_stream(artifacts, path, limit, deadline, stream):
    try:
        stream.flush()
        return {"path": path, **task.file_identity(artifacts.path / path, limit, deadline=deadline)}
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

    def __init__(self, attempt, artifacts, *, name, deadline, watcher, budget, records):
        super().__init__(attempt, artifacts)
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
                    measured = retained_stream(self.artifacts, row[key], task.MAX_JSON, self.deadline, sink)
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
                    self.artifacts, path, runner.BUILTIN_MAX_STREAM, self.deadline, stdout)
                state["raw_stderr"] = retained_stream(
                    self.artifacts, f"package-metadata-{index}.stderr", task.MAX_JSON, self.deadline, errors)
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


def validate_control_records(artifacts, records, identifier, name, image):
    """Bind parsed inspections to the retained original control stdout bytes."""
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
    inspections = []
    for index, (row, argv) in enumerate(zip(records, expected)):
        if row["argv"] != argv or row["stdout"] != f"control-{index}.stdout" \
                or row["stderr"] != f"control-{index}.stderr":
            raise ValueError("metadata inventory control origin/order differs")
        data = task.read_bytes(artifacts.path / row["stdout"], task.MAX_JSON)
        errors = task.read_bytes(artifacts.path / row["stderr"], task.MAX_JSON)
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
        if not private.same(task.strict_json(task.read_bytes(
                artifacts.path / ("package-metadata-" + phase + ".json"))), inspection):
            raise ValueError("metadata inventory serialized copy inspection origin differs")


def validate_copy_records(attempt, rows, identifier):
    if type(rows) is not list or len(rows) != 14:
        raise ValueError("metadata inventory copy set incomplete")
    for index, row in enumerate(rows):
        if type(row) is not dict or row.get("command") != [
                "container", "cp", identifier + ":" + private.metadata_paths()[index], "-"] \
                or type(row.get("raw_returncode")) is not int or row["raw_returncode"] != 0 \
                or row.get("raw_stdout_complete") is not True:
            raise ValueError("metadata inventory original copy command/exit differs")
        for key, suffix, limit in (("raw_stdout", ".tar", runner.BUILTIN_MAX_STREAM),
                                   ("raw_stderr", ".stderr", task.MAX_JSON)):
            value = row.get(key)
            if type(value) is not dict or set(value) != {"path", "bytes", "sha256"} \
                    or value["path"] != f"package-metadata-{index}" + suffix \
                    or not private.same(task.file_identity(attempt / value["path"], limit),
                                        {name: value[name] for name in ("bytes", "sha256")}):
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


def execute(docker_factory=InventoryDocker):
    if (os.geteuid(), os.getegid()) != (1000, 1000):
        raise ValueError("metadata inventory requires invoking uid:gid 1000:1000")
    result = {**plan(), "status": "METADATA_INVENTORY_INCOMPLETE", "errors": [], "cleaned": False,
              "commands": [], "extraction": {}, "shared_budget": {}}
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
            deadline = time.monotonic() + task.BUILTIN_MAX_SECONDS
            try:
                monitor = runner.DiskMonitor(attempt, pins)
                monitor.start()
                result["sources"] = source_seals()
                private.metadata_cohort(task.read_bytes(SOURCE_PATHS[private.ASSET_UNION_NAME]))
                for filename, source in SOURCE_PATHS.items():
                    artifacts.write_new("sources/" + filename, task.read_bytes(source))
                docker = docker_factory(
                    attempt, artifacts, name=attempt.name, deadline=deadline, watcher=monitor,
                    budget=result["shared_budget"], records=result["commands"])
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
                    row = {"path": relative, "status": "INCOMPLETE"}
                    try:
                        row.update(private.inspect_metadata_document(task.read_bytes(
                            attempt / "input" / private.PACKAGE_METADATA_COPY / relative,
                            private.PACKAGE_METADATA_MAX_FILE), index))
                    except (ValueError, private.ET.ParseError) as error:
                        row["error"] = str(error)
                    result["documents"].append(row)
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
                if monitor is None or not result["cleaned"] or copied is None:
                    raise ValueError("metadata inventory capture/cleanup incomplete")
                runner.validate_disk_monitor(
                    result["disk_monitor"], attempt, runner.BindPins.identity(os.fstat(pins.private_fd(attempt))))
                runner.validate_report_headroom(result["disk_monitor"])
                validate_control_records(artifacts, result["commands"], identifier, attempt.name, image)
                validate_copy_records(attempt, result["extraction"].get("copies"), identifier)
                runner.check_package_metadata(
                    attempt, copied, identifier, attempt.name, None, deadline=deadline, metadata_only=True)
                if not private.same(source_seals(), result["sources"]):
                    raise ValueError("metadata inventory source cohort changed during capture")
                for filename, expected in result["sources"].items():
                    if not private.same(task.file_identity(attempt / "sources" / filename), expected):
                        raise ValueError("metadata inventory retained source bytes changed")
                pins.check()
                if not result["errors"]:
                    result["status"] = "METADATA_INVENTORY_CAPTURED_UNEVALUATED"
            except (OSError, ValueError) as error:
                result["errors"].append(str(error))
            if len(json.dumps(result, indent=2, sort_keys=True).encode()) + 1 > task.MAX_JSON:
                raise ValueError("metadata inventory result exceeds JSON bound; raw artifacts retained")
            artifacts.write_json("inventory-result.json", result)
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
