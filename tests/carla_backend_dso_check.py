"""Strict observations of these self-built ELF fixtures, not a UE ABI audit."""

import re

PROVIDER = "libcarla_backend_marker_fixture.so"
ACCESSOR = "carla_compute_backend_marker_v1"
LEGACY_MARKER = "_ZZN13carla_compute6detail10in_backendEvE6active"
PROVIDER_MARKER = "_ZZ31carla_compute_backend_marker_v1E6active"
SYSTEM_LIBRARIES = {
    "libstdc++.so.6", "libgcc_s.so.1", "libc.so.6", "libm.so.6",
    "libpthread.so.0", "libdl.so.2", "ld-linux-aarch64.so.1", "ld-linux-x86-64.so.2",
}


def symbols(output):
    result = []
    for line in output.splitlines():
        fields = line.split()
        if len(fields) == 8 and fields[0].rstrip(":").isdigit():
            result.append(dict(zip(("index", "value", "size", "type", "binding",
                                    "visibility", "section", "name"), fields)))
    return result


def inspect(dynamic, dyn_symbols, all_symbols, *, provider, shared):
    needed = re.findall(r"\(NEEDED\).*\[([^\]]+)\]", dynamic)
    unexpected = set(needed) - SYSTEM_LIBRARIES - ({PROVIDER} if shared else set())
    if unexpected:
        raise AssertionError("unexpected dynamic dependencies: " + repr(unexpected))
    exported = [item for item in symbols(dyn_symbols) if item["name"] == ACCESSOR]
    marker = [item for item in symbols(all_symbols)
              if item["name"] in (LEGACY_MARKER, PROVIDER_MARKER)]
    if provider:
        if re.findall(r"\(SONAME\).*\[([^\]]+)\]", dynamic) != [PROVIDER]:
            raise AssertionError("provider SONAME differs")
        if len(exported) != 1 or not (
            exported[0]["binding"] == "GLOBAL" and exported[0]["visibility"] == "DEFAULT" and
            exported[0]["section"] != "UND" and exported[0]["type"] == "FUNC"
        ):
            raise AssertionError("provider must export one strong default-visibility accessor")
        if len(marker) != 1 or marker[0]["name"] != PROVIDER_MARKER or marker[0]["type"] != "TLS":
            raise AssertionError("provider must contain one marker TLS object")
        if marker[0]["binding"] != "LOCAL":
            raise AssertionError("provider marker storage must be private")
    elif shared:
        if needed.count(PROVIDER) != 1:
            raise AssertionError("consumer does not need the exact single provider")
        if len(exported) != 1 or not (
            exported[0]["section"] == "UND" and exported[0]["binding"] == "GLOBAL" and
            exported[0]["visibility"] == "DEFAULT"
        ):
            raise AssertionError("consumer must import the versioned accessor")
        if re.findall(r"\((?:RUNPATH|RPATH)\).*\[([^\]]+)\]", dynamic) != ["$ORIGIN"]:
            raise AssertionError("consumer provider search must stay in its self-built directory")
        if marker:
            raise AssertionError("shared consumer defined marker storage")
    else:
        if exported or PROVIDER in needed:
            raise AssertionError("legacy fixture silently used shared provider")
    return {"needed": needed, "accessor": exported, "marker_storage": marker}


def validate_rows(code, rows, safe):
    if code != (0 if safe else 3):
        raise AssertionError(f"incorrect process outcome for safe={safe}: {code}")
    if len(rows) != 4 or {(r["module"], r["fallback"]) for r in rows} != {
            (1, False), (1, True), (2, False), (2, True)}:
        raise AssertionError("missing worker/fallback or independent module cases")
    for row in rows:
        expected = {"worker_active": 1, "guard_active": int(safe), "denied": 63 if safe else 0,
                    "same_marker": safe, "deleted": 4 if safe else 3,
                    "retained": 0 if safe else 1, "separate_thread": 1,
                    "commits": 1, "calls": 1, "consumed": 1, "joined": 1,
                    "cleanup_stages": 3, "status": "SHARED_MARKER" if safe else "GUARD_BYPASS"}
        for key, value in expected.items():
            if row[key] != value:
                raise AssertionError(f"unexpected {key}: {row[key]} != {value}")
        if bool(row["worker_marker"] == row["guard_marker"]) != safe:
            raise AssertionError("marker address evidence differs")
        if not row["separate_marker"] or row["separate_marker"] == row["guard_marker"]:
            raise AssertionError("separate caller thread reused active marker storage")
