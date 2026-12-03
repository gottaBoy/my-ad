#!/usr/bin/env python3
"""Fixed control and startup-only file-size treatment; never invoke a build."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import resource
import re
import selectors
import shutil
import signal
import stat
import subprocess
import time


DOTNET = "/usr/share/dotnet/dotnet"
GDB = "/usr/bin/gdb"
MAX_SECONDS = 600
COMMAND_SECONDS = 120
GDB_SECONDS = 180
MAX_STREAM = 16 * 1024**2
MAX_OUTPUT = 40 * 1024**2
MAX_JSON = 1024**2
FILE_LIMIT = 8 * 1024**3
CONTROL = "control"
TREATMENT = "startup-fsize-2tib"
PROFILES = (CONTROL, TREATMENT)
TREATMENT_FSIZE = 2199023255552
EXPECTED_SDK = "8.0.425"
RESERVE = 256 * 1024**3
OUTPUT = Path("/output")
SYSCALL_NUMBERS = {"memfd_create": 279, "ftruncate": 46}
GDB_ARCHITECTURE_PATTERN = (
    r'The target architecture is set to (?:"auto" \(currently "aarch64"\)|"aarch64")\.'
)
PHASE_BASIS = "PER_THREAD_PAIRED_STOPS_FROM_FRESH_RUN"
SCOPE = dict.fromkeys((
    "engine_runtime_tested", "gpu_runtime_tested", "carla_runtime_accepted",
    "fault_reproduced", "profile_enabled",
), False)
OUTPUT_NAMES = {
    "list-runtimes.stdout", "list-runtimes.stderr", "list-sdks.stdout", "list-sdks.stderr",
    "version.stdout", "version.stderr",
    "gdb.stdout", "gdb.stderr", "gdb-capture.gdb", "gdb-evidence.json", "task-result.json",
}


def process_fsize(profile: str) -> int:
    if type(profile) is not str or profile not in PROFILES:
        raise ValueError("unknown fixed diagnostic profile")
    return TREATMENT_FSIZE if profile == TREATMENT else FILE_LIMIT


def task_limits(profile: str) -> dict:
    return {"container_seconds": MAX_SECONDS, "command_seconds": COMMAND_SECONDS,
            "gdb_seconds": GDB_SECONDS, "stream_bytes": MAX_STREAM,
            "output_bytes": MAX_OUTPUT, "file_bytes": process_fsize(profile), "core_bytes": 0}


def treatment_status(commands: dict, stdout: bytes) -> str:
    value = commands.get("version", {})
    passed = type(value.get("returncode")) is int and value["returncode"] == 0 \
        and value.get("signal") is None and value.get("capture_error") is None \
        and value.get("timed_out") is False and stdout == (EXPECTED_SDK + "\n").encode()
    return "DOTNET_FSIZE_TREATMENT_PASSED" if passed else "DOTNET_FSIZE_TREATMENT_FAILED"


def build_environment() -> dict[str, str]:
    return {
        "PATH": "/usr/lib/llvm-18/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
        "HOME": "/home/build", "TMPDIR": "/tmp",
        "DOTNET_ROOT": "/usr/share/dotnet",
        "DOTNET_CLI_HOME": "/home/build",
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1",
        "DOTNET_NOLOGO": "1",
        "NVIDIA_VISIBLE_DEVICES": "void", "CUDA_VISIBLE_DEVICES": "-1",
        "UE_SDKS_ROOT": "",
    }


def gdb_script() -> bytes:
    # GDB reads only this fixed task-owned program; inferior paths never become commands.
    source = r'''
import collections, hashlib, json, os, re, stat, time
import gdb
EXPECTED_ENV = __ENVIRONMENT__
SYSCALL_NUMBERS = __SYSCALL_NUMBERS__
ARCHITECTURE_PATTERN = __ARCHITECTURE_PATTERN__
PHASE_BASIS = __PHASE_BASIS__
report = {"schema_version": 1, "status": "GDB_UNAVAILABLE", "cause_confirmed": False,
          "syscalls": [], "errors": [], "inferior_cleanup_confirmed": False,
          "inferior_kill_attempted": False, "signal_delivery_attempted": False,
          "inferior_final_signal": None, "normal_signal_termination_confirmed": False,
          "syscall_numbers": SYSCALL_NUMBERS, "syscall_catchpoints": []}
history = collections.deque(maxlen=64)
pending = {}
saved_fds = set()
last = {}
deadline = time.monotonic() + 165
inferior_pid = None
def stopped(event):
    last.clear()
    last["signal"] = getattr(event, "stop_signal", None)
    last["breakpoints"] = [item.number for item in getattr(event, "breakpoints", [])]
def exited(event):
    last.clear()
    last["exited"] = getattr(event, "exit_code", None)
gdb.events.stop.connect(stopped)
gdb.events.exited.connect(exited)
def proc_bytes(pid, name, maximum):
    fd = os.open("/proc/%d/%s" % (pid, name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        data = bytearray()
        while True:
            if time.monotonic() > deadline:
                raise ValueError("inferior proc read deadline exceeded")
            block = os.read(fd, min(65536, maximum + 1 - len(data)))
            if not block:
                return bytes(data)
            data.extend(block)
            if len(data) > maximum:
                raise ValueError("inferior proc field exceeds bound")
    finally:
        os.close(fd)
def own_inferior():
    pid = int(gdb.selected_inferior().pid)
    if pid <= 1 or pid == os.getpid():
        raise ValueError("no live owned inferior")
    fields = {}
    for line in proc_bytes(pid, "status", 16384).decode().splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key] = value.strip()
    if int(fields["PPid"]) != os.getpid() or any(
            int(value) != 1000 for value in fields["Uid"].split()):
        raise ValueError("inferior parent/uid identity differs")
    if proc_bytes(pid, "cmdline", 4096).split(b"\0")[:2] != [
            b"/usr/share/dotnet/dotnet", b"--version"]:
        raise ValueError("inferior is not the fixed version command")
    return pid
def descriptor(pid, number):
    if not 0 <= number <= 4096:
        return {"fd": number, "status": "NOT_A_DESCRIPTOR_ARGUMENT"}
    path = "/proc/%d/fd/%d" % (pid, number)
    result = {"fd": number}
    try:
        result["link_text"] = os.readlink(path)[:4096]
        metadata = os.stat(path)
        result["identity"] = {key: getattr(metadata, key) for key in (
            "st_dev", "st_ino", "st_mode", "st_size", "st_uid", "st_gid")}
        result["fdinfo"] = proc_bytes(pid, "fdinfo/%d" % number, 4096).decode("ascii", "replace")
    except (OSError, ValueError) as error:
        result["error"] = str(error)[:1024]
    return result
def registers():
    return {name: int(gdb.parse_and_eval("$" + name)) for name in (
        "x0", "x1", "x8", "pc", "sp", "lr")}
def text(command):
    value = gdb.execute(command, to_string=True)
    if len(value) > 65536:
        report.setdefault("text_truncated", []).append(command)
    return value[:65536]
def deliver_sigxfsz():
    report["signal_delivery_attempted"] = True
    gdb.execute("signal SIGXFSZ")
    try:
        report["inferior_final_signal"] = int(gdb.parse_and_eval("$_exitsignal"))
        if report["inferior_final_signal"] != 25:
            report["errors"].append("inferior final signal differs from SIGXFSZ")
    except Exception as error:
        report["errors"].append("inferior final signal unavailable: " + str(error)[:1024])
def image_mapping(pid):
    matches = []
    maps = proc_bytes(pid, "maps", 1024**2).decode("utf-8", "replace").splitlines()
    wanted = re.compile(r"/usr/share/dotnet/shared/Microsoft[.]NETCore[.]App/"
                        r"([0-9]+[.][0-9]+[.][0-9]+[A-Za-z0-9.+-]*)/(libcoreclr|libhostpolicy)[.]so")
    seen = set()
    for line in maps:
        parts = line.split(None, 5)
        if len(parts) != 6:
            continue
        path = parts[5]
        match = wanted.fullmatch(path)
        if not match or path in seen:
            continue
        seen.add(path)
        if len(seen) > 4:
            raise ValueError("loaded runtime mapping count exceeds bound")
        resolved = os.path.realpath(path)
        if not resolved.startswith("/usr/"):
            raise ValueError("loaded runtime escapes immutable image")
        fd = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            metadata = os.fstat(fd)
            major, minor = (int(value, 16) for value in parts[3].split(":"))
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_ino != int(parts[4]) or (
                    os.major(metadata.st_dev), os.minor(metadata.st_dev)) != (major, minor):
                raise ValueError("loaded runtime map/inode identity differs")
            if not 0 < metadata.st_size <= 64 * 1024**2:
                raise ValueError("loaded runtime file exceeds hash bound")
            digest = hashlib.sha256()
            remaining = metadata.st_size
            while remaining:
                if time.monotonic() > deadline:
                    raise ValueError("runtime identity deadline exceeded")
                block = os.read(fd, min(65536, remaining))
                if not block:
                    raise ValueError("loaded runtime file shrank")
                remaining -= len(block)
                digest.update(block)
            if os.read(fd, 1):
                raise ValueError("loaded runtime file grew")
            after = os.fstat(fd)
            if (metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns) != (
                    after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise ValueError("loaded runtime changed while hashing")
            matches.append({"path": path, "resolved_path": resolved,
                            "runtime_version": match.group(1), "tool": match.group(2),
                            "bytes": metadata.st_size, "sha256": digest.hexdigest(),
                            "device": metadata.st_dev, "inode": metadata.st_ino,
                            "maps_evidence": line[:8192]})
        finally:
            os.close(fd)
    return matches
try:
    gdb.execute("set pagination off")
    gdb.execute("set confirm off")
    gdb.execute("set startup-with-shell off")
    gdb.execute("set disable-randomization off")
    gdb.execute("unset environment")
    for name, value in EXPECTED_ENV.items():
        gdb.execute("set environment " + name + "=" + value)
    native = os.uname()
    report["architecture_context"] = {
        "system": native.sysname, "machine": native.machine,
        "gdb_show_architecture": None, "linux_aarch64_confirmed": False}
    architecture = gdb.execute("show architecture", to_string=True)
    report["architecture_context"]["gdb_show_architecture"] = architecture[:512]
    if len(architecture) > 512 or native.sysname != "Linux" or native.machine != "aarch64" \
            or re.fullmatch(ARCHITECTURE_PATTERN, architecture.strip()) is None:
        raise ValueError("fixed numeric syscalls require confirmed Linux AArch64 target architecture")
    report["architecture_context"]["linux_aarch64_confirmed"] = True
    syscall_breakpoints = {}
    for syscall, number in SYSCALL_NUMBERS.items():
        previous = {item.number for item in gdb.breakpoints() or ()}
        gdb.execute("catch syscall " + str(number))
        created = [item for item in gdb.breakpoints() or () if item.number not in previous]
        if len(created) != 1:
            raise ValueError("fixed numeric syscall catchpoint was not uniquely created")
        syscall_breakpoints[created[0].number] = (syscall, number)
        report["syscall_catchpoints"].append({
            "catchpoint": created[0].number, "syscall": syscall, "syscall_number": number})
    gdb.execute("catch signal SIGXFSZ")
    gdb.execute("handle SIGXFSZ stop print pass")
    gdb.execute("run")
    for index in range(128):
        if time.monotonic() > deadline:
            raise ValueError("GDB observation deadline exceeded")
        if "exited" in last:
            report["status"] = "GDB_SIGXFSZ_NOT_REPRODUCED"
            report["inferior_exit"] = last["exited"]
            break
        inferior_pid = own_inferior()
        report["inferior_pid"] = inferior_pid
        values = registers()
        if last.get("signal") == "SIGXFSZ":
            report["status"] = "SIGXFSZ_CAPTURED"
            report["stop_signal"] = "SIGXFSZ"
            report["registers"] = values
            report["backtrace"] = text("bt 12")
            report["register_text"] = text("info registers")
            report["disassembly"] = text("x/16i $pc-32")
            report["siginfo"] = text("p $_siginfo")
            raw_env = proc_bytes(inferior_pid, "environ", 16384)
            pairs = [item.split(b"=", 1) for item in raw_env.split(b"\0") if item]
            observed_env = {key.decode(): value.decode() for key, value in pairs}
            report["environment_matches"] = observed_env == EXPECTED_ENV and len(pairs) == len(observed_env)
            report["environment_sha256"] = hashlib.sha256(raw_env).hexdigest()
            limits = proc_bytes(inferior_pid, "limits", 16384).decode("ascii", "replace")
            report["inferior_limits"] = limits
            report["limits_match"] = bool(
                re.search(r"Max file size\s+8589934592\s+8589934592\s+bytes", limits)
                and re.search(r"Max core file size\s+0\s+0\s+bytes", limits))
            report["descriptors"] = [
                descriptor(inferior_pid, number) for number in sorted(saved_fds)]
            report["loaded_runtime"] = image_mapping(inferior_pid)
            deliver_sigxfsz()
            break
        hits = [number for number in last.get("breakpoints", []) if number in syscall_breakpoints]
        if len(hits) != 1:
            report["unexpected_stop"] = dict(last)
            break
        syscall, syscall_number = syscall_breakpoints[hits[0]]
        thread = gdb.selected_thread().ptid
        key = (thread, syscall)
        observation = {"sequence": index, "syscall": syscall, "syscall_number": syscall_number,
                       "catchpoint": hits[0], "phase_basis": PHASE_BASIS,
                       "thread_ptid": list(thread), "registers": values}
        if key not in pending:
            if len(pending) >= 64:
                raise ValueError("GDB pending syscall count exceeded")
            observation["phase"] = "ENTRY"
            if syscall == "ftruncate":
                number = values["x0"]
                if 0 <= number <= 4096 and len(saved_fds) < 16:
                    saved_fds.add(number)
                observation["fd"] = number
                observation["requested_length"] = values["x1"]
                observation["descriptor_at_entry"] = descriptor(inferior_pid, number)
            else:
                try:
                    observation["name_at_entry"] = bytes(
                        gdb.selected_inferior().read_memory(values["x0"], 64)).split(b"\0", 1)[0].decode(
                            "utf-8", "replace")
                except Exception as error:
                    observation["name_error"] = str(error)[:1024]
            pending[key] = dict(observation)
        else:
            entry = pending.pop(key)
            observation["phase"] = "RETURN"
            observation["entry_sequence"] = entry["sequence"]
            raw = values["x0"]
            observation["raw_return"] = raw
            observation["signed_return"] = raw if raw < 2**63 else raw - 2**64
            if syscall == "ftruncate":
                observation["fd"] = entry["fd"]
                observation["requested_length"] = entry["requested_length"]
            elif 0 <= raw <= 4096:
                if len(saved_fds) < 16:
                    saved_fds.add(raw)
                observation["returned_descriptor"] = descriptor(inferior_pid, raw)
        history.append(observation)
        if index == 127:
            raise ValueError("GDB syscall-stop count exceeded")
        gdb.execute("continue")
    else:
        raise ValueError("GDB syscall-stop count exceeded")
except Exception as error:
    report["errors"].append(str(error)[:2048])
finally:
    report["syscalls"] = list(history)
    report["pending_syscalls"] = list(pending.values())
    try:
        current = int(gdb.selected_inferior().pid)
        if current and report.get("stop_signal") == "SIGXFSZ" and not report.get(
                "signal_delivery_attempted"):
            if inferior_pid is None or current != inferior_pid:
                raise ValueError("inferior identity differs before signal delivery")
            deliver_sigxfsz()
            current = int(gdb.selected_inferior().pid)
        if current:
            if inferior_pid is not None and current != inferior_pid:
                raise ValueError("inferior identity changed before kill")
            report["inferior_kill_attempted"] = True
            gdb.execute("kill", to_string=True)
        report["inferior_cleanup_confirmed"] = int(gdb.selected_inferior().pid) == 0
        report["normal_signal_termination_confirmed"] = (
            report["inferior_cleanup_confirmed"] and not report["inferior_kill_attempted"]
            and type(report["inferior_final_signal"]) is int
            and report["inferior_final_signal"] == 25)
    except Exception as error:
        report["errors"].append("inferior cleanup: " + str(error)[:1024])
    if report["status"] == "SIGXFSZ_CAPTURED" and (
            report["errors"] or not report["normal_signal_termination_confirmed"]
            or report.get("environment_matches") is not True
            or report.get("limits_match") is not True or report.get("text_truncated")):
        report["status"] = "SIGXFSZ_PARTIAL"
    data = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()
    if len(data) > 1024**2:
        raise ValueError("GDB evidence exceeds bound")
    parent = os.open("/output", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open("gdb-evidence.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
    finally:
        os.close(parent)
'''
    source = source.replace("__ENVIRONMENT__", repr(build_environment()))
    source = source.replace("__SYSCALL_NUMBERS__", repr(SYSCALL_NUMBERS))
    source = source.replace("__ARCHITECTURE_PATTERN__", repr(GDB_ARCHITECTURE_PATTERN))
    source = source.replace("__PHASE_BASIS__", repr(PHASE_BASIS))
    return ("python\n" + source + "\nend\n").encode()


def command(name: str) -> list[str]:
    if name in ("list-runtimes", "list-sdks", "version"):
        return [DOTNET, "--" + name]
    if name == "gdb":
        return [
            GDB, "--batch", "--nx", "--nh", "--quiet",
            "-iex", "set auto-load off", "-iex", "set auto-load safe-path /nonexistent",
            "-iex", "set debuginfod enabled off", "-iex", "set startup-with-shell off",
            "-iex", "set disable-randomization off",
            "-x", "/output/gdb-capture.gdb", "--args", DOTNET, "--version",
        ]
    raise ValueError("unknown fixed diagnostic command")


@contextmanager
def output_fd(output: Path):
    fd = os.open(output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        metadata = os.fstat(fd)
        if metadata.st_uid != os.geteuid() or metadata.st_mode & 0o022:
            raise ValueError("diagnostic output must be private and owned")
        yield fd
    finally:
        os.close(fd)


def write_new(output: Path, name: str, data: bytes) -> None:
    if name not in OUTPUT_NAMES or len(data) > MAX_JSON:
        raise ValueError("diagnostic small output outside fixed bounds")
    if output_usage(output) + len(data) > MAX_OUTPUT:
        raise ValueError("diagnostic small output exceeds aggregate bound")
    with output_fd(output) as parent:
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=parent)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)


def identity(path: Path, limit: int, image: bool = False, executable: bool = True) -> dict:
    resolved = path.resolve(strict=True) if image else path
    if image and (not resolved.is_relative_to("/usr")
                  or executable and not os.access(resolved, os.X_OK)):
        raise ValueError("missing executable immutable image tool")
    fd = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit \
                or not image and (before.st_uid != os.geteuid() or before.st_nlink != 1):
            raise ValueError("invalid bounded diagnostic file")
        digest, length = hashlib.sha256(), 0
        while block := os.read(fd, min(65536, limit + 1 - length)):
            length += len(block)
            if length > limit:
                raise ValueError("diagnostic hash exceeds byte bound")
            digest.update(block)
        after = os.fstat(fd)
        if (before.st_ino, before.st_dev, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                after.st_ino, after.st_dev, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise ValueError("diagnostic file changed while hashing")
    finally:
        os.close(fd)
    result = {"bytes": length, "sha256": digest.hexdigest()}
    return {"path": str(path), "resolved_path": str(resolved), **result} if image else result


def output_usage(output: Path) -> int:
    total = 0
    with output_fd(output) as parent, os.scandir(parent) as entries:
        for count, entry in enumerate(entries):
            if count >= len(OUTPUT_NAMES) or entry.name not in OUTPUT_NAMES:
                raise ValueError("unexpected diagnostic output entry")
            metadata = entry.stat(follow_symlinks=False)
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
                    or metadata.st_uid != os.geteuid():
                raise ValueError("unsafe diagnostic output entry")
            total += metadata.st_size
    if total > MAX_OUTPUT:
        raise ValueError("diagnostic output exceeds aggregate bound")
    return total


def run_command(name: str, output: Path, deadline: float) -> dict:
    argv = command(name)
    seconds = GDB_SECONDS if name == "gdb" else COMMAND_SECONDS
    end = min(deadline, time.monotonic() + seconds)
    result = {"argv": argv, "cwd": "/output", "environment": build_environment(),
              "timeout_seconds": seconds, "returncode": None, "signal": None,
              "timed_out": False, "capture_error": None}
    with output_fd(output) as parent:
        handles = [
            os.fdopen(os.open(name + "." + suffix,
                             os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=parent), "wb")
            for suffix in ("stdout", "stderr")
        ]
    process = None
    try:
        process = subprocess.Popen(
            argv, cwd=output, env=build_environment(), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        )
        sizes = [0, 0]
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ, 0)
            selector.register(process.stderr, selectors.EVENT_READ, 1)
            while selector.get_map():
                if time.monotonic() >= end:
                    result["timed_out"] = True
                    raise ValueError("diagnostic command timeout")
                used = output_usage(output)
                if shutil.disk_usage(output).free < RESERVE:
                    raise ValueError("diagnostic disk reserve exhausted")
                for key, _ in selector.select(min(0.1, max(0, end - time.monotonic()))):
                    block = os.read(key.fileobj.fileno(), 65536)
                    if not block:
                        selector.unregister(key.fileobj)
                        continue
                    index = key.data
                    if sizes[index] + len(block) > MAX_STREAM \
                            or used + len(block) > MAX_OUTPUT - MAX_JSON:
                        raise ValueError("diagnostic capture byte bound exceeded")
                    sizes[index] += len(block)
                    used += len(block)
                    handles[index].write(block)
                    handles[index].flush()
        process.wait(timeout=max(0.1, end - time.monotonic()))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        result["capture_error"] = str(error)
    finally:
        if process is not None:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
            result["returncode"] = process.returncode
            if process.returncode < 0:
                result["signal"] = signal.Signals(-process.returncode).name
            process.stdout.close()
            process.stderr.close()
        for handle in handles:
            handle.close()
        output_usage(output)
    result["logs"] = {suffix: identity(output / f"{name}.{suffix}", MAX_STREAM)
                      if (output / f"{name}.{suffix}").stat().st_size else {
                          "bytes": 0, "sha256": hashlib.sha256(b"").hexdigest(),
                      } for suffix in ("stdout", "stderr")}
    return result


def syscall_context_available(value: dict) -> bool:
    context = value.get("architecture_context")
    if type(context) is not dict or context.get("system") != "Linux" \
            or context.get("machine") != "aarch64" \
            or context.get("linux_aarch64_confirmed") is not True \
            or not isinstance(context.get("gdb_show_architecture"), str) \
            or len(context["gdb_show_architecture"]) > 512 \
            or re.fullmatch(GDB_ARCHITECTURE_PATTERN, context["gdb_show_architecture"].strip()) is None:
        return False
    numbers = value.get("syscall_numbers")
    catches = value.get("syscall_catchpoints")
    if type(numbers) is not dict or numbers != SYSCALL_NUMBERS \
            or any(type(number) is not int for number in numbers.values()) \
            or type(catches) is not list or len(catches) != 2:
        return False
    mapping = {}
    for item in catches:
        if type(item) is not dict or set(item) != {"catchpoint", "syscall", "syscall_number"} \
                or type(item["catchpoint"]) is not int or item["catchpoint"] <= 0 \
                or item["catchpoint"] in mapping \
                or type(item["syscall"]) is not str or item["syscall"] not in SYSCALL_NUMBERS \
                or type(item["syscall_number"]) is not int \
                or item["syscall_number"] != SYSCALL_NUMBERS[item["syscall"]]:
            return False
        mapping[item["catchpoint"]] = (item["syscall"], item["syscall_number"])
    if {name for name, _ in mapping.values()} != set(SYSCALL_NUMBERS):
        return False
    for key in ("syscalls", "pending_syscalls"):
        records = value.get(key)
        if type(records) is not list or len(records) > 64:
            return False
        for record in records:
            if type(record) is not dict or record.get("phase") not in ("ENTRY", "RETURN") \
                    or key == "pending_syscalls" and record["phase"] != "ENTRY" \
                    or record.get("phase_basis") != PHASE_BASIS \
                    or type(record.get("sequence")) is not int or record["sequence"] < 0 \
                    or type(record.get("thread_ptid")) is not list or len(record["thread_ptid"]) != 3 \
                    or any(type(number) is not int for number in record["thread_ptid"]) \
                    or type(record.get("catchpoint")) is not int \
                    or type(record.get("syscall_number")) is not int \
                    or mapping.get(record["catchpoint"]) != (
                        record.get("syscall"), record["syscall_number"]):
                return False
            if record["phase"] == "ENTRY" and any(
                    name in record for name in ("raw_return", "signed_return", "entry_sequence")):
                return False
    return True


def capture_available(value: dict) -> bool:
    return type(value) is dict \
        and type(value.get("schema_version")) is int and value["schema_version"] == 1 \
        and syscall_context_available(value) \
        and value.get("status") == "SIGXFSZ_CAPTURED" \
        and value.get("stop_signal") == "SIGXFSZ" \
        and type(value.get("errors")) is list and value["errors"] == [] \
        and value.get("inferior_kill_attempted") is False \
        and type(value.get("inferior_final_signal")) is int \
        and value["inferior_final_signal"] == int(signal.SIGXFSZ) \
        and value.get("normal_signal_termination_confirmed") is True \
        and not value.get("unexpected_stop") and not value.get("text_truncated") \
        and value.get("cause_confirmed") is False \
        and value.get("environment_matches") is True \
        and value.get("limits_match") is True \
        and value.get("signal_delivery_attempted") is True \
        and value.get("inferior_cleanup_confirmed") is True \
        and type(value.get("inferior_pid")) is int and value["inferior_pid"] > 1 \
        and isinstance(value.get("registers"), dict) \
        and all(type(value["registers"].get(name)) is int for name in ("x0", "x1", "x8", "pc", "sp", "lr")) \
        and all(isinstance(value.get(key), str) and value[key]
                for key in ("backtrace", "register_text", "disassembly", "siginfo")) \
        and isinstance(value.get("descriptors"), list) and len(value["descriptors"]) <= 16 \
        and isinstance(value.get("syscalls"), list) and len(value["syscalls"]) <= 64


def classify(commands: dict, evidence: dict | None) -> str:
    version = commands.get("version", {})
    if version.get("capture_error") or type(version.get("returncode")) is not int:
        return "DOTNET_DIAGNOSTIC_FAILED"
    if version["returncode"] == 0:
        return "DOTNET_STARTUP_NOT_REPRODUCED"
    if version["returncode"] != -signal.SIGXFSZ:
        return "DOTNET_STARTUP_OTHER_FAILURE"
    gdb = commands.get("gdb", {})
    if gdb.get("returncode") == 0 and not gdb.get("capture_error") \
            and evidence is not None and capture_available(evidence):
        return "DOTNET_SIGXFSZ_CAPTURED"
    return "DOTNET_SIGXFSZ_UNRESOLVED"


def sdk_versions(data: bytes) -> list[str]:
    if len(data) > 16384:
        raise ValueError("SDK inventory exceeds fixed parse bound")
    result = []
    for line in data.decode().splitlines():
        match = re.fullmatch(r"([0-9]+[.][0-9]+[.][0-9]+[A-Za-z0-9.+-]*) "
                             r"\[/usr/share/dotnet/sdk\]", line)
        if not match or len(result) >= 16:
            raise ValueError("SDK inventory path/version is outside fixed image allowlist")
        result.append(match.group(1))
    return result


def sdk_identities(output: Path) -> list[dict]:
    path = output / "list-sdks.stdout"
    if path.is_symlink() or path.stat().st_size > 16384:
        raise ValueError("SDK inventory exceeds fixed parse bound")
    result = []
    for version in sdk_versions(path.read_bytes()):
        files = {}
        for name in (".version", "dotnet.runtimeconfig.json"):
            candidate = Path("/usr/share/dotnet/sdk") / version / name
            try:
                files[name] = identity(candidate, 65536, image=True, executable=False)
            except FileNotFoundError:
                files[name] = {"status": "MISSING", "path": str(candidate)}
        result.append({"version": version, "path": str(candidate.parent), "files": files})
    return result


def execute_task(output: Path = OUTPUT, profile: str = CONTROL) -> tuple[dict, int]:
    fsize = process_fsize(profile)
    result = {
        "schema_version": 1, "status": "DOTNET_DIAGNOSTIC_FAILED", "failure_stage": "preflight",
        "profile": profile, "expected_fsize_bytes": fsize,
        "scope": SCOPE.copy(), "bridge": "NOT_IMPLEMENTED", "source_to_binary": "UNKNOWN",
        "historical_build_status": "BUILD_FAILED", "cause_status": "UNRESOLVED",
        "cause_confirmed": False, "commands": {}, "tools": {}, "errors": [],
        "limits": task_limits(profile),
        "limitations": [
            "A startup signal alone does not establish its cause.",
            "Numeric syscall catches require confirmed Linux AArch64; no architecture is forced.",
            "Phases follow per-thread paired stops from a fresh run; pending entries have no inferred return.",
            "Debugger/ptrace/Python support may be unavailable without changing protections.",
            "No UBT, target build, or UE/CARLA/GPU runtime is invoked.",
        ],
    }
    if profile == TREATMENT:
        result["limitations"] = [
            "Raised process fsize also permits regular files; there is no memfd-only exemption.",
            "Host file/disk checks are sampled abort/acceptance thresholds, not hard quotas.",
            "Scheduling/write/stop overshoot, shared-filesystem attribution and unlinked-open-file gaps remain.",
            "This version-only run does not observe a mapped CoreCLR or invoke UBT/UE/CARLA/GPU.",
        ]
    code, evidence = 1, None
    try:
        if (os.geteuid(), os.getegid()) != (1000, 1000):
            raise ValueError("diagnostic task requires 1000:1000")
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (fsize, fsize))
        result["effective_fsize"] = list(resource.getrlimit(resource.RLIMIT_FSIZE))
        if result["effective_fsize"] != [fsize, fsize] or any(
                type(value) is not int for value in result["effective_fsize"]):
            raise ValueError("effective task fsize differs from fixed profile")
        with output_fd(output) as parent, os.scandir(parent) as entries:
            if next(entries, None) is not None:
                raise ValueError("diagnostic output must be fresh")
        if shutil.disk_usage(output).free < RESERVE + MAX_OUTPUT:
            raise ValueError("diagnostic requires final disk reserve plus output budget")
        result["tools"]["dotnet"] = identity(Path(DOTNET), 1024**2, image=True)
        deadline = time.monotonic() + MAX_SECONDS - 15
        names = ("list-runtimes", "list-sdks", "version") if profile == CONTROL else ("version",)
        for name in names:
            result["failure_stage"] = name
            result["commands"][name] = run_command(name, output, deadline)
        if profile == CONTROL:
            result["inventory_status"] = {
                name: "RECORDED" if result["commands"][name]["returncode"] == 0
                and not result["commands"][name]["capture_error"] else "COMMAND_FAILED"
                for name in ("list-runtimes", "list-sdks")
            }
            result["sdk_inventory"] = sdk_identities(output)
        result["selected_runtime"] = {"status": "UNKNOWN"}
        if profile == CONTROL and result["commands"]["version"]["returncode"] == -signal.SIGXFSZ:
            result["failure_stage"] = "gdb"
            try:
                result["tools"]["gdb"] = identity(Path(GDB), 32 * 1024**2, image=True)
                write_new(output, "gdb-capture.gdb", gdb_script())
                result["commands"]["gdb"] = run_command("gdb", output, deadline)
                path = output / "gdb-evidence.json"
                if path.exists():
                    if path.is_symlink() or path.stat().st_size > MAX_JSON:
                        raise ValueError("invalid GDB evidence file")
                    evidence = json.loads(path.read_bytes())
                    result["gdb_evidence"] = identity(path, MAX_JSON)
                    result["gdb_capture_errors"] = evidence.get("errors")
                    result["gdb_capture_complete"] = capture_available(evidence)
                    result["gdb_architecture_context"] = evidence.get("architecture_context")
                    result["gdb_syscall_numbers"] = evidence.get("syscall_numbers")
                    if not result["gdb_capture_complete"]:
                        result["gdb_unavailable"] = "Retained GDB evidence is partial or incomplete."
                    observed = [item for item in evidence.get("loaded_runtime", [])
                                if item.get("tool") == "libcoreclr"]
                    if observed:
                        result["selected_runtime"] = {"status": "OBSERVED_CORECLR",
                                                      "identities": observed}
                else:
                    result["gdb_unavailable"] = "No fixed GDB Python evidence was produced."
            except (OSError, ValueError) as error:
                result["gdb_unavailable"] = str(error)
        if profile == TREATMENT:
            with output_fd(output) as parent:
                fd = os.open("version.stdout", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                with os.fdopen(fd, "rb") as stream:
                    observed = stream.read(128)
                    matches = observed == (EXPECTED_SDK + "\n").encode() and not stream.read(1)
            result["expected_sdk_version"] = EXPECTED_SDK
            result["version_output_matches"] = matches
            result["status"] = treatment_status(result["commands"], observed if matches else b"")
            if result["status"] == "DOTNET_FSIZE_TREATMENT_FAILED":
                result["errors"].append({"stage": "version", "error": "fixed version/SDK treatment failed"})
        else:
            result["status"] = classify(result["commands"], evidence)
        result["failure_stage"] = "complete"
        if result["status"] == "DOTNET_FSIZE_TREATMENT_FAILED":
            result["failure_stage"] = "version"
        for name, observed in result["commands"].items():
            if observed.get("capture_error"):
                result["errors"].append({"stage": name, "error": observed["capture_error"]})
        result["output_bytes"] = output_usage(output)
        if shutil.disk_usage(output).free < RESERVE:
            raise ValueError("diagnostic final disk reserve exhausted")
        code = 0 if result["status"] in (
            "DOTNET_STARTUP_NOT_REPRODUCED", "DOTNET_SIGXFSZ_CAPTURED", "DOTNET_SIGXFSZ_UNRESOLVED",
            "DOTNET_FSIZE_TREATMENT_PASSED",
        ) else 1
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        result["status"] = "DOTNET_DIAGNOSTIC_FAILED"
        result["errors"].append({"stage": result["failure_stage"], "error": str(error)})
    result["task_exit"] = code
    write_new(output, "task-result.json", (json.dumps(result, indent=2, sort_keys=True) + "\n").encode())
    return result, code


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--profile", choices=PROFILES, default=CONTROL)
    return execute_task(profile=parser.parse_args().profile)[1]


if __name__ == "__main__":
    raise SystemExit(main())
