#!/usr/bin/env python3
"""Read historical TLS evidence without executing archived scripts or binaries."""

import argparse
import hashlib
import json
from pathlib import Path
import re


MASK64 = (1 << 64) - 1
ROOT = Path(__file__).resolve().parents[2]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def word(value):
    require(isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]{1,16}", value),
            "invalid 64-bit hexadecimal word")
    return int(value, 16)


def validate_capture(fault, control):
    require(fault["signal"] == "SIGSEGV", "capture is not SIGSEGV")
    require(fault["driver_pc_offset"] == "0x34d610", "unexpected instruction offset")
    registers = fault["registers"]
    x0, x3, x6 = (word(registers[key]) for key in ("x0", "x3", "x6"))
    require(word(registers["pc"]) == word(fault["driver_base"]) + 0x34D610,
            "PC and driver base do not match")
    require((x0 + x3) & MASK64 == 8, "effective address is not 0x8")
    require(re.search(r"si_addr\s*=\s*0x8\b", fault["siginfo"]),
            "signal address is not 0x8")

    descriptor = fault["candidate_descriptor"]
    require(word(descriptor["words"][0]) == x6, "TLS resolver register mismatch")
    argument = fault["candidate_dynamic_argument"]
    require(word(descriptor["words"][1]) == word(argument["address"]),
            "descriptor does not point to captured dynamic argument")
    mapping = descriptor["resolver_mapping"]
    require(mapping["start"] <= x6 < mapping["end"], "resolver is outside mapping")
    resolver_offset = x6 - mapping["start"] + mapping["offset"]
    require(resolver_offset == 0x142D8, "unexpected loader resolver offset")
    module, offset, generation = map(word, argument["words"])
    tcb = fault["candidate_tcb"]
    require(word(tcb["address"]) == x3, "captured TCB differs from thread pointer")
    dtv = word(tcb["words"][0])
    slot = fault["candidate_dtv_slot"]
    require(dtv + module * 16 == word(slot["address"]), "DTV slot address mismatch")
    require(list(map(word, slot["words"])) == [0, 0] and offset == 8,
            "capture does not show null TLS base plus eight")
    targets = control["unreturned"]
    require(len(targets) == 1, "ambiguous unreturned driver calls")
    target = targets[0]
    require(target["kind"] == "compute" and target["thread"] == fault["thread"][1],
            "fault and compute marker threads differ")
    require(control["compute_enters"] == control["compute_returns"] + 1,
            "control compute counts are inconsistent")
    return {
        "fault_entry": target["entry"], "thread": target["thread"],
        "effective_address": "0x8", "tls_module": module, "module_offset": offset,
        "descriptor_generation": generation, "resolver_offset": hex(resolver_offset),
    }


def analyze(root):
    root = Path(root).resolve()
    evidence = []

    def read(name, limit=16 * 1024 * 1024):
        path = root / name
        require(not path.is_symlink() and path.resolve().is_relative_to(root),
                f"unsafe evidence path: {name}")
        require(path.is_file() and 0 < path.stat().st_size <= limit,
                f"missing or unbounded evidence: {name}")
        data = path.read_bytes()
        evidence.append({"file": name, "bytes": len(data),
                         "sha256": hashlib.sha256(data).hexdigest()})
        return data

    def load(name):
        return json.loads(read(name))

    fault = load("fault-run/fault-tls.json")
    control = load("fault-driver-entry-analysis.json")
    preload = load("preload-driver-entry-analysis.json")
    mechanism = validate_capture(fault, control)
    loaded = {Path(item["path"]).name: item for item in fault["loaded_files"]}
    # Only archived files are read: the current host driver may have changed.
    for name in ("ld-linux-aarch64.so.1", "libc.so.6"):
        data = read(name)
        require(hashlib.sha256(data).hexdigest() == loaded[name]["sha256"],
                f"archived library hash mismatch: {name}")

    baseline_command = load("fault-run/command.json")
    preload_command = load("preload-run/command.json")
    setting = ("set environment LD_PRELOAD "
               "/usr/lib/aarch64-linux-gnu/libnvidia-glvkspirv.so.580.173.02")
    require(preload_command.count(setting) == 1, "missing or repeated preload setting")
    index = preload_command.index(setting)
    require(index > 0 and preload_command[index - 1] == "-ex",
            "preload setting is not inferior-only")
    normalized = preload_command[:index - 1] + preload_command[index + 1:]
    normalized = [item.replace("/rea/preload-run", "/rea/fault-run")
                  for item in normalized]
    require(normalized == baseline_command, "comparison changed more than preload/output path")
    marker = control["unreturned"][0]["marker"]
    require(Path(marker).name == marker and marker.endswith(".enter.txt"),
            "unsafe baseline marker name")
    marker_text = read(f"fault-run/{marker}", limit=16384).decode("utf-8")
    fields = dict(line.split("=", 1) for line in marker_text.splitlines() if "=" in line)
    require(fields.get("entry") == mechanism["fault_entry"]
            and fields.get("thread") == str(mechanism["thread"])
            and fields.get("end") == "1", "baseline raw marker mismatch")
    targets = list((root / "preload-run").glob(
        f"driver-compute-*-{mechanism['fault_entry']}.enter.txt"))
    require(0 < len(targets) <= 16, "preload did not capture the original failing entry")
    for target in targets:
        text = read(str(target.relative_to(root)), limit=16384).decode("utf-8")
        fields = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
        require(fields.get("entry") == mechanism["fault_entry"] and fields.get("end") == "1",
                "preload raw entry mismatch")
        name = str(target.relative_to(root)).replace(".enter.txt", ".result.txt")
        text = read(name, limit=16384).decode("utf-8")
        result = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
        require(result.get("result") == "0" and result.get("end") == "1",
                "original failing entry did not return success during preload comparison")
    require(preload["compute_enters"] == preload["compute_returns"] == 34,
            "preload compute counts differ from historical comparison")
    require(control["compute_enters"] == 4 and control["compute_returns"] == 3,
            "unexpected historical baseline counts")
    log = read("preload-run/gdb.log").decode("utf-8")
    require("VK_ERROR_DEVICE_LOST" in log and
            re.search(r"\[Inferior \d+ \(process \d+\) exited with code 01\]", log),
            "expected device-loss/inferior-exit evidence is missing")
    kernel = read("host-kernel-gpu-check.log").decode("utf-8")
    require("109" in kernel and "CTX SWITCH TIMEOUT" in kernel,
            "historical host GPU impact is not recorded")
    return {
        "schema_version": 1, "status": "HISTORICAL_EVIDENCE_VALIDATED",
        "scope": "Archive consistency only; no live driver, UE or GPU execution",
        "mechanism": mechanism,
        "preload_outcome": "DEVICE_LOST_EXIT_1",
        "host_impact": "RECORDED_XID_109",
        "current_host_driver_identity_checked": False,
        "causal_fix_proven": False, "carla_runtime_accepted": False,
        "evidence": evidence,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path,
                        default=ROOT / "artifacts/rea-bridge-20261107")
    args = parser.parse_args()
    try:
        report = analyze(args.evidence_dir)
        print(json.dumps(report, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print(json.dumps({"status": "FAIL", "error": str(error)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
