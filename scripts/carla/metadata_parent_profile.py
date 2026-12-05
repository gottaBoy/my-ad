"""Offline parent HEAD profiles; parsing never authorizes capture or execution."""

import base64
from datetime import datetime
import json
from pathlib import PurePosixPath
import re

from . import ue_private_link_ubt as legacy


LEGACY_PROFILE = "docker-27.5.1-linux-parent-head-schema1"
CANDIDATE_PROFILE = "docker-29.2.1-linux-v1.53-parent-head-schema2-offline"
UPSTREAM_COMMIT = "6bc6209b88a7a834c91f77d848e025c79e0227a1"
REQUEST_POLICY = "fixed-full-id-v1.53-archive-parent-index"
REQUESTED_API = "1.53"
MAX_EVIDENCE_BYTES = 4 * 1024**2


def _require(condition, message):
    if not condition:
        raise ValueError("METADATA_PARENT_PROFILE: " + message)


def _profile(profile):
    _require(type(profile) is str and profile in (LEGACY_PROFILE, CANDIDATE_PROFILE),
             "explicit known semantic profile required")
    return profile


def limits():
    """Unchanged production ceilings, described here without invoking production."""
    return {
        "metadata_members": 14, "parent_paths": 41, "head_requests": 82,
        "evaluation_calls": 38, "control_commands": 7, "seconds": 120,
        "head_raw_bytes": 16384, "decoded_stat_bytes": 8192,
        "metadata_file_bytes": 65536, "metadata_payload_bytes": 1048576,
        "stream_bytes": 167772160, "metadata_bytes": 16777216,
        "payload_bytes": 134217728, "physical_headers": 16384,
        "logical_entries": 16384, "pax_bytes_each": 65536,
    }


def _tags():
    return {
        "schema_version": 2, "semantic_profile": CANDIDATE_PROFILE,
        "upstream_commit": UPSTREAM_COMMIT, "platform": "linux",
        "request_policy": REQUEST_POLICY, "requested_api": REQUESTED_API,
        "status": "PARSED_ONLY", "semantics": "SEMANTICS_UNVERIFIED",
        "build_authorized": False, "capture_authorized": False,
        "production_authorized": False,
    }


def build_request(profile, identifier, index):
    """Only the expected full ID and a fixed parent index are inputs."""
    selected = _profile(profile)
    request = legacy.parent_head_request(identifier, index)
    if selected == LEGACY_PROFILE:
        return request
    _require(len(legacy.metadata_paths()) == 14 and len(legacy.metadata_parent_paths()) == 41,
             "fixed metadata/parent set differs")
    return request.replace(b"HEAD /containers/", b"HEAD /v1.53/containers/", 1)


def _decode_canonical(encoded, maximum, name):
    _require(type(encoded) is bytes and len(encoded) <= 4 * ((maximum + 2) // 3),
             name + " encoded byte bound")
    try:
        decoded = base64.b64decode(encoded, validate=True)
    except ValueError as error:
        raise ValueError("METADATA_PARENT_PROFILE: " + name + " invalid base64") from error
    _require(len(decoded) <= maximum and base64.b64encode(decoded) == encoded,
             name + " noncanonical base64/decoded byte bound")
    return decoded


def _json(data):
    try:
        return legacy.strict_json(data)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ValueError("METADATA_PARENT_PROFILE: invalid bounded JSON: " + str(error)) from error


def _http_stat(response, path):
    """Structure only; the caller separately checks the explicit semantic profile."""
    _require(type(response) is bytes and len(response) <= legacy.PARENT_RAW_MAX
             and response.endswith(b"\r\n\r\n"), "HEAD raw header/body bound")
    lines = response[:-4].split(b"\r\n")
    _require(lines and lines[0] == b"HTTP/1.1 200 OK" and len(lines) <= 100,
             "HEAD requires direct HTTP 200")
    headers = {}
    for line in lines[1:]:
        name, separator, value = line.partition(b":")
        _require(separator and re.fullmatch(rb"[A-Za-z0-9-]+", name)
                 and name.lower() not in headers
                 and all(character == 9 or 32 <= character < 127 for character in value),
                 "duplicate/invalid HTTP header")
        headers[name.lower()] = value.strip()
    _require(b"transfer-encoding" not in headers and b"location" not in headers
             and headers.get(b"content-length", b"0") == b"0",
             "HEAD body/chunk/redirect unsupported")
    decoded = _decode_canonical(headers.get(b"x-docker-container-path-stat", b""),
                                legacy.PARENT_STAT_MAX, "stat")
    value = _json(decoded)
    _require(type(value) is dict and set(value) == {"name", "size", "mode", "mtime", "linkTarget"},
             "stat fields")
    _require(type(value["name"]) is str and value["name"] == PurePosixPath(path).name
             and type(value["size"]) is int and 0 <= value["size"] <= 2**63 - 1
             and type(value["mode"]) is int and 0 <= value["mode"] < 2**32
             and value["mode"] & (1 << 31) != 0
             and value["mode"] & ~((1 << 31) | 0o777) == 0
             and type(value["linkTarget"]) is str and value["linkTarget"] == ""
             and type(value["mtime"]) is str and len(value["mtime"]) <= 128
             and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+(?:Z|[+-][0-9]{2}:[0-9]{2})",
                              value["mtime"]), "not a supported ordinary directory stat")
    try:
        datetime.fromisoformat(value["mtime"].replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("METADATA_PARENT_PROFILE: invalid stat timestamp") from error
    return headers, value, len(decoded)


def parse_head(profile, identifier, index, request, response):
    """Legacy returns its unchanged schema1 row; candidate returns an offline row."""
    selected = _profile(profile)
    if selected == LEGACY_PROFILE:
        return legacy.parse_parent_head(identifier, index, request, response)
    expected = build_request(selected, identifier, index)
    _require(type(request) is bytes and request == expected, "fixed versioned request differs")
    path = legacy.metadata_parent_paths()[index]
    headers, value, stat_bytes = _http_stat(response, path)
    _require(headers.get(b"server") == b"Docker/29.2.1 (linux)"
             and headers.get(b"api-version") == b"1.53"
             and headers.get(b"ostype") == b"linux", "candidate daemon/API profile differs")
    return {
        **_tags(), "parent_index": index, "path": path,
        "request": base64.b64encode(request).decode("ascii"),
        "response": base64.b64encode(response).decode("ascii"), "stat": value,
        "daemon": {"server": "Docker/29.2.1 (linux)", "advertised_api": "1.53", "os": "linux"},
        "raw_counts": {"request_bytes": len(request), "response_bytes": len(response),
                       "decoded_stat_bytes": stat_bytes},
    }


def _replay(identifier, before, after):
    _require(type(before) is list and type(after) is list and len(before) == len(after) == 41,
             "complete fixed before/after parent set required")
    counts = {"before_heads": 41, "after_heads": 41, "head_requests": 82,
              "request_bytes": 0, "response_bytes": 0, "decoded_stat_bytes": 0}
    for phase, rows in (("before", before), ("after", after)):
        for index, row in enumerate(rows):
            _require(type(row) is dict and type(row.get("request")) is str
                     and type(row.get("response")) is str, "retained raw row schema")
            _require(len(row["request"]) <= 4 * ((4096 + 2) // 3)
                     and len(row["response"]) <= 4 * ((legacy.PARENT_RAW_MAX + 2) // 3),
                     "retained raw encoded byte bound")
            try:
                request_text = row["request"].encode("ascii")
                response_text = row["response"].encode("ascii")
            except UnicodeError as error:
                raise ValueError("METADATA_PARENT_PROFILE: non-ASCII retained base64") from error
            request = _decode_canonical(request_text, 4096, "retained request")
            response = _decode_canonical(response_text, legacy.PARENT_RAW_MAX, "retained response")
            parsed = parse_head(CANDIDATE_PROFILE, identifier, index, request, response)
            _require(legacy.same(row, parsed), "raw/parsed row identity or authorization differs")
            for name in ("request_bytes", "response_bytes", "decoded_stat_bytes"):
                counts[name] += parsed["raw_counts"][name]
            if phase == "after":
                _require(legacy.same(parsed["stat"], before[index]["stat"])
                         and legacy.same(parsed["daemon"], before[index]["daemon"]),
                         "before/after stat or daemon drift")
    counts["head_stream_bytes"] = counts["request_bytes"] + counts["response_bytes"]
    _require(counts["head_stream_bytes"] <= limits()["stream_bytes"]
             and counts["decoded_stat_bytes"] <= limits()["metadata_bytes"]
             and counts["head_requests"] <= limits()["physical_headers"]
             and counts["head_requests"] <= limits()["logical_entries"],
             "unchanged shared HEAD byte/entry ceilings exceeded")
    return counts


def candidate_evidence(profile, identifier, before, after):
    """Construct only an unverified schema2 envelope, replaying every raw row."""
    _require(_profile(profile) == CANDIDATE_PROFILE, "candidate envelope requires candidate profile")
    build_request(profile, identifier, 0)
    result = {
        **_tags(), "image_id": legacy.IMAGE_ID, "container_id": identifier,
        "source_root": str(legacy.PACKAGE_METADATA_ROOT), "limits": limits(),
        "counts": _replay(identifier, before, after), "before": before, "after": after,
    }
    data = json.dumps(result, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return validate_evidence(profile, data, identifier)


def validate_evidence(profile, data, identifier):
    """Explicit profile only; schema1 is never upgraded or reinterpreted."""
    selected = _profile(profile)
    if selected == LEGACY_PROFILE:
        return legacy.validate_parent_evidence(data, identifier)
    build_request(selected, identifier, 0)
    _require(type(data) is bytes and len(data) <= MAX_EVIDENCE_BYTES,
             "candidate evidence byte bound")
    value = _json(data)
    fixed = {**_tags(), "image_id": legacy.IMAGE_ID, "container_id": identifier,
             "source_root": str(legacy.PACKAGE_METADATA_ROOT), "limits": limits()}
    _require(type(value) is dict and set(value) == set(fixed) | {"counts", "before", "after"},
             "candidate evidence fields/schema")
    _require(legacy.same({name: value[name] for name in fixed}, fixed),
             "candidate profile/schema/identity/status/authorization differs")
    counts = _replay(identifier, value["before"], value["after"])
    _require(legacy.same(value["counts"], counts), "retained HEAD counts differ from raw replay")
    return value
