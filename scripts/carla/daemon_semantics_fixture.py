"""Data-only, offline daemon fixture bytes and unreviewed HEAD observations.

No filesystem, process, transport, extraction, or capture entry point lives here.
The fixed archive is not permission to load an image or start a container.
"""

import base64
import binascii
import datetime
import hashlib
import json
import re
import tarfile
from dataclasses import dataclass


T0 = 1735689600
CREATED = "2025-01-01T00:00:00Z"
UPSTREAM = "6bc6209b88a7a834c91f77d848e025c79e0227a1"
PROFILE = "carla-data-only-linux-arm64-docker29.2.1-api1.53-v1"
PACKET_SCHEMA = "carla-daemon-data-only-packet-v1"
OBSERVATION_SCHEMA = "carla-daemon-fixture-observations-v1"
LAYER_BYTES = 10240
ARCHIVE_BYTES = 20480
MAX_ARCHIVE = 32768
MAX_PLAN = 65536
MAX_ENVELOPE = 1048576
MAX_RESPONSE = 16384
MAX_STAT = 8192
MAX_REQUEST = 512
MAX_TOTAL_RAW = 524288
MAX_INT = (1 << 63) - 1
SERVER = "Docker/29.2.1 (linux)"
API = "1.53"
ORIGINS = ("SYNTHETIC", "RECORDED_UNATTESTED")
GO_DIR = 1 << 31
GO_LINK = 1 << 27
GO_FIFO = 1 << 25


class FixtureError(ValueError):
    """Input does not satisfy this one fixed offline protocol."""


@dataclass(frozen=True)
class Node:
    name: str
    kind: bytes
    mode: int
    data: bytes = b""
    link: str = ""


NODES = (
    Node("fixture/", b"5", 0o755),
    Node("fixture/dir/", b"5", 0o750),
    Node("fixture/dir/child.txt", b"0", 0o640, b"abc\n"),
    Node("fixture/plain.txt", b"0", 0o600, b"plain\n"),
    Node("fixture/leaf-link", b"2", 0o777, link="plain.txt"),
    Node("fixture/ancestor-link", b"2", 0o777, link="dir"),
    Node("fixture/dangling-link", b"2", 0o777, link="absent-target"),
    Node("fixture/loop-a", b"2", 0o777, link="loop-b"),
    Node("fixture/loop-b", b"2", 0o777, link="loop-a"),
    Node("fixture/pipe", b"6", 0o600),
)


@dataclass(frozen=True)
class Case:
    path: str
    classification: str
    mode: int = 0
    size: object = None
    target: str = ""


CASES = (
    Case("/fixture", "DIRECTORY", GO_DIR | 0o755),
    Case("/fixture/dir", "DIRECTORY", GO_DIR | 0o750),
    Case("/fixture/dir/child.txt", "REGULAR", 0o640, 4),
    Case("/fixture/plain.txt", "REGULAR", 0o600, 6),
    Case("/fixture/leaf-link", "SYMLINK", GO_LINK | 0o777, 9,
         "/fixture/plain.txt"),
    Case("/fixture/ancestor-link", "SYMLINK", GO_LINK | 0o777, 3,
         "/fixture/dir"),
    Case("/fixture/ancestor-link/child.txt", "REGULAR", 0o640, 4),
    Case("/fixture/dangling-link", "SYMLINK", GO_LINK | 0o777, 13,
         "/fixture/absent-target"),
    Case("/fixture/loop-a", "UNCLASSIFIED_LOOP"),
    Case("/fixture/loop-b", "UNCLASSIFIED_LOOP"),
    Case("/fixture/missing", "NOT_FOUND"),
    Case("/fixture/plain.txt/child.txt", "UNCLASSIFIED_ENOTDIR"),
    Case("/fixture/pipe", "FIFO", GO_FIFO | 0o600, 0),
)


@dataclass(frozen=True)
class Packet:
    archive: bytes
    plan: bytes


def _require(condition, message):
    if not condition:
        raise FixtureError(message)


def _bytes(value, limit, label):
    _require(type(value) is bytes and len(value) <= limit, label + " limit/type")
    return value


def _int(value, maximum, label):
    _require(type(value) is int and 0 <= value <= maximum, label + " integer")
    return value


def _sha(value):
    return hashlib.sha256(value).hexdigest()


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def _object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def _no_float(value):
    raise FixtureError("float/nonfinite JSON")


def _check_tree(value, depth=0):
    _require(depth <= 20, "JSON depth")
    if type(value) is dict:
        _require(len(value) <= 128, "JSON object entries")
        for key, item in value.items():
            _require(type(key) is str and len(key) <= 128, "JSON key")
            _check_tree(item, depth + 1)
    elif type(value) is list:
        _require(len(value) <= 128, "JSON list entries")
        for item in value:
            _check_tree(item, depth + 1)
    elif type(value) is int:
        _require(-MAX_INT <= value <= MAX_INT, "JSON integer range")
    else:
        _require(value is None or type(value) in (str, bool), "JSON value type")


def _load_json(raw, limit):
    _bytes(raw, limit, "JSON")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_object,
                           parse_float=_no_float, parse_constant=_no_float)
        _check_tree(value)
        return value
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise FixtureError("invalid bounded JSON: " + str(exc)) from exc


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def _unb64(value, limit):
    _require(type(value) is str and len(value) <= 4 * ((limit + 2) // 3),
             "base64 size/type")
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise FixtureError("invalid base64") from exc
    _require(len(raw) <= limit and _b64(raw) == value, "noncanonical base64")
    return raw


def _record(raw):
    return {"base64": _b64(raw), "bytes": len(raw), "sha256": _sha(raw)}


def _header(node):
    info = tarfile.TarInfo(node.name)
    info.type = node.kind
    info.mode = node.mode
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    info.mtime = T0
    info.size = len(node.data)
    info.linkname = node.link
    raw = bytearray(info.tobuf(format=tarfile.USTAR_FORMAT, encoding="ascii"))
    # TarInfo emits NUL-only unused device fields; the sealed plan uses octal 0.
    raw[329:345] = b"0000000\0" * 2
    raw[148:156] = b" " * 8
    raw[148:156] = ("%06o\0 " % sum(raw)).encode("ascii")
    return bytes(raw)


def _tar(nodes, length):
    chunks = []
    for node in nodes:
        chunks.extend((_header(node), node.data, bytes((-len(node.data)) % 512)))
    chunks.append(bytes(1024))
    raw = b"".join(chunks)
    _require(len(raw) <= length, "fixed tar capacity")
    return raw + bytes(length - len(raw))


def _config(diff_id):
    return {
        "architecture": "arm64", "os": "linux", "created": CREATED,
        "config": {
            "User": "1000:1000", "WorkingDir": "/", "Env": [],
            "Entrypoint": None, "Cmd": ["/__carla_fixture_must_never_execute__"],
            "Labels": {
                "com.carla.daemon-fixture.schema": "data-only-v1",
                "com.carla.daemon-fixture.upstream": UPSTREAM,
            },
        },
        "rootfs": {"type": "layers", "diff_ids": ["sha256:" + diff_id]},
        "history": [{"created": CREATED,
                     "created_by": "carla data-only daemon fixture v1"}],
    }


def _manifest(config_id):
    return [{"Config": config_id + ".json", "Layers": ["layer.tar"],
             "RepoTags": []}]


def generate_packet():
    """Return ordinary in-memory bytes only; no output or host node is created."""
    layer = _tar(NODES, LAYER_BYTES)
    config = _json(_config(_sha(layer)))
    config_id = _sha(config)
    manifest = _json(_manifest(config_id))
    archive = _tar((
        Node("manifest.json", b"0", 0o600, manifest),
        Node(config_id + ".json", b"0", 0o600, config),
        Node("layer.tar", b"0", 0o600, layer),
    ), ARCHIVE_BYTES)
    return Packet(archive, _json(read_archive(archive)))


def _octal(field, digits, label):
    _require(len(field) == digits + 1 and field[-1:] == b"\0"
             and re.fullmatch(rb"[0-7]{" + str(digits).encode() + rb"}",
                              field[:-1]) is not None, "tar " + label)
    return int(field[:-1], 8)


def _text(field, label):
    head, sep, tail = field.partition(b"\0")
    _require(sep == b"\0" and tail == bytes(len(tail)), "tar " + label + " NUL")
    try:
        text = head.decode("ascii")
    except UnicodeError as exc:
        raise FixtureError("tar ASCII") from exc
    _require(all(32 <= ord(ch) < 127 for ch in text), "tar text control")
    return text


def _read_tar(raw, exact_bytes, max_entries):
    """Read fixed USTAR records; never ask tarfile to unpack or resolve a name."""
    _bytes(raw, MAX_ARCHIVE, "tar")
    _require(len(raw) == exact_bytes, "tar exact size")
    entries = []
    offset = 0
    while offset + 512 <= len(raw) and raw[offset:offset + 512] != bytes(512):
        _require(len(entries) < max_entries, "extra tar entry")
        header = raw[offset:offset + 512]
        checksum_field = header[148:156]
        _require(re.fullmatch(rb"[0-7]{6}\0 ", checksum_field) is not None,
                 "tar checksum encoding")
        checksum = sum(header[:148]) + 8 * 32 + sum(header[156:])
        _require(int(checksum_field[:6], 8) == checksum, "tar checksum")
        _require(header[257:265] == b"ustar\0" + b"00", "only USTAR")
        _require(header[265:329] == bytes(64)
                 and header[345:512] == bytes(167), "tar reserved fields")
        _require(_octal(header[108:116], 7, "uid") == 0
                 and _octal(header[116:124], 7, "gid") == 0, "tar ownership")
        _require(_octal(header[136:148], 11, "mtime") == T0, "tar T0")
        _require(_octal(header[329:337], 7, "devmajor") == 0
                 and _octal(header[337:345], 7, "devminor") == 0, "tar device")
        name = _text(header[:100], "name")
        link = _text(header[157:257], "link")
        _require(name and not name.startswith("/") and "\\" not in name
                 and all(part not in ("", ".", "..")
                         for part in name.rstrip("/").split("/")), "tar path")
        mode = _octal(header[100:108], 7, "mode")
        size = _octal(header[124:136], 11, "size")
        _require(size <= MAX_ARCHIVE, "tar payload limit")
        kind = header[156:157]
        _require(kind in (b"0", b"2", b"5", b"6"), "tar forbidden type")
        _require(kind == b"0" or size == 0, "tar nonregular payload")
        _require(kind != b"0" or mode & 0o111 == 0, "executable payload")
        _require(kind == b"2" or link == "", "tar unexpected link")
        end = offset + 512 + size
        padded_end = end + (-size) % 512
        _require(padded_end <= len(raw), "tar truncated payload")
        _require(raw[end:padded_end] == bytes(padded_end - end), "tar data padding")
        entries.append((Node(name, kind, mode, raw[offset + 512:end], link), header))
        offset = padded_end
    _require(len(raw) - offset >= 1024
             and raw[offset:] == bytes(len(raw) - offset), "tar end/padding")
    _require(len({node.name for node, _ in entries}) == len(entries),
             "duplicate tar entry")
    return entries


def _entry_description(node, header):
    return {"name": node.name, "type": node.kind.decode("ascii"), "mode": node.mode,
            "uid": 0, "gid": 0, "mtime": T0, "size": len(node.data),
            "linkname": node.link, "payload_sha256": _sha(node.data),
            "header_base64": _b64(header)}


def _case_description(case, index):
    return {"index": index, "path": case.path, "classification": case.classification,
            "mode": case.mode, "size": case.size, "linkTarget": case.target}


def read_archive(archive):
    """Independently verify raw headers, JSON, contents, hashes and fixed layout."""
    outer = _read_tar(archive, ARCHIVE_BYTES, 3)
    _require(len(outer) == 3, "three outer entries required")
    manifest, config, layer = (entry[0] for entry in outer)
    _require(manifest.name == "manifest.json" and layer.name == "layer.tar",
             "outer entry order")
    _require(all(node.kind == b"0" and node.mode == 0o600
                 and not node.link for node, _ in outer), "outer regular files")
    _require(len(manifest.data) <= 1024 and len(config.data) <= 4096,
             "manifest/config size")
    inner = _read_tar(layer.data, LAYER_BYTES, 10)
    _require(tuple(node for node, _ in inner) == NODES, "exact layer nodes")
    diff_id = _sha(layer.data)
    parsed_config = _load_json(config.data, 4096)
    _require(config.data == _json(parsed_config)
             and config.data == _json(_config(diff_id)), "fixed config JSON")
    config_id = _sha(config.data)
    _require(config.name == config_id + ".json", "ConfigID filename")
    parsed_manifest = _load_json(manifest.data, 1024)
    _require(manifest.data == _json(parsed_manifest)
             and manifest.data == _json(_manifest(config_id)), "fixed manifest JSON")
    return {
        "schema": PACKET_SCHEMA, "status": "DATA_ONLY_PACKET_VALID",
        "semantic_profile": PROFILE, "upstream": UPSTREAM,
        "archive_sha256": _sha(archive), "config_sha256": config_id,
        "layer_diff_id": diff_id, "image_id": "sha256:" + config_id,
        "archive_bytes": len(archive), "layer_bytes": len(layer.data),
        "config_bytes": len(config.data), "manifest_bytes": len(manifest.data),
        "outer_entries": [_entry_description(*entry) for entry in outer],
        "layer_entries": [_entry_description(*entry) for entry in inner],
        "head_cases": [_case_description(case, index)
                       for index, case in enumerate(CASES)],
        "bounds": {"archive": MAX_ARCHIVE, "plan": MAX_PLAN,
                   "request": MAX_REQUEST, "response": MAX_RESPONSE,
                   "stat": MAX_STAT, "observations": 26,
                   "total_raw": MAX_TOTAL_RAW, "envelope": MAX_ENVELOPE},
        "source_binding": "EXTERNAL_REVIEW_ONLY_NO_EXECUTION_AUTHORITY",
        "daemon_provenance": "UNVERIFIED", "live_semantics": "UNVERIFIED",
        "capture_authorized": False, "build_authorized": False,
        "production_authorized": False,
    }


def validate_packet(packet):
    _require(type(packet) is Packet, "Packet required")
    parsed = _load_json(packet.plan, MAX_PLAN)
    expected = read_archive(packet.archive)
    _require(packet.plan == _json(parsed) == _json(expected), "packet plan binding")
    return expected


def _container_id(value):
    _require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None,
             "full container ID")
    return value


def _case(index):
    _int(index, len(CASES) - 1, "case index")
    return CASES[index]


def request_head(container_id, index):
    """Build one fixed request; producing bytes does not send them."""
    case = _case(index)
    path = "/v1.53/containers/" + _container_id(container_id)
    raw = ("HEAD " + path + "/archive?path=" + case.path
           + " HTTP/1.1\r\nHost: docker\r\nConnection: close\r\n\r\n").encode("ascii")
    return _bytes(raw, MAX_REQUEST, "request")


def _mtime(value):
    _require(type(value) is str and len(value) <= 64, "mtime text")
    match = re.fullmatch(
        r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.([0-9]{1,9}))?"
        r"(Z|[+-]([0-9]{2}):([0-9]{2}))", value)
    _require(match is not None, "mtime RFC3339")
    _require(not match[2] or set(match[2]) == {"0"}, "mtime fractional T0")
    _require(match[3] == "Z" or int(match[4]) < 24 and int(match[5]) < 60,
             "mtime offset")
    try:
        parsed = datetime.datetime.fromisoformat(match[1] + match[3].replace("Z", "+00:00"))
        expected = datetime.datetime.fromtimestamp(T0, datetime.timezone.utc)
        _require(parsed == expected, "mtime T0")
    except (ValueError, OverflowError) as exc:
        raise FixtureError("mtime invalid") from exc


def _stat(raw, case):
    stat = _load_json(raw, MAX_STAT)
    _require(type(stat) is dict
             and set(stat) == {"name", "size", "mode", "mtime", "linkTarget"},
             "stat exact fields")
    _require(type(stat["name"]) is str
             and stat["name"] == case.path.rsplit("/", 1)[-1], "stat basename")
    _int(stat["size"], MAX_INT, "stat size")
    _int(stat["mode"], (1 << 32) - 1, "Go mode")
    _require(stat["mode"] == case.mode, "stat mode")
    _require(case.size is None or stat["size"] == case.size, "stat fixed size")
    _require(type(stat["linkTarget"]) is str and stat["linkTarget"] == case.target,
             "stat linkTarget")
    _mtime(stat["mtime"])
    return stat


def _http(raw):
    _bytes(raw, MAX_RESPONSE, "response")
    _require(raw.endswith(b"\r\n\r\n") and raw.count(b"\r\n\r\n") == 1,
             "HEAD requires complete headers and no actual body")
    lines = raw[:-4].split(b"\r\n")
    _require(1 <= len(lines) <= 65, "HTTP header count")
    match = re.fullmatch(rb"HTTP/1\.1 ([0-9]{3}) ([ -~]{1,96})", lines[0])
    _require(match is not None, "HTTP status line")
    status = int(match[1])
    _require(status == 200 or 400 <= status <= 599, "HTTP status/redirect")
    headers = {}
    for line in lines[1:]:
        key, sep, value = line.partition(b":")
        _require(sep == b":" and re.fullmatch(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+", key)
                 is not None, "HTTP header name")
        _require(all(32 <= byte <= 126 for byte in value), "HTTP header value")
        key = key.decode("ascii").lower()
        _require(key not in headers, "duplicate HTTP header")
        headers[key] = value.decode("ascii").strip(" ")
    _require(not set(headers).intersection(
        {"transfer-encoding", "trailer", "location", "upgrade", "content-range"}),
        "unsupported HTTP framing")
    _require(headers.get("server") == SERVER
             and headers.get("api-version") == API, "daemon cohort")
    _require("ostype" not in headers or headers["ostype"] == "linux", "daemon OS")
    content_length = None
    if "content-length" in headers:
        value = headers["content-length"]
        _require(re.fullmatch(r"0|[1-9][0-9]{0,18}", value) is not None,
                 "HTTP content-length")
        content_length = _int(int(value), MAX_INT, "HTTP content-length")
    return status, headers, content_length


def parse_observation(container_id, phase, index, request, response, *, origin):
    """Parse a single diagnostic only; errors/special nodes never become parents."""
    _require(origin in ORIGINS and type(origin) is str, "explicit observation origin")
    _require(type(phase) is str and phase in ("before", "after"), "phase")
    case = _case(index)
    _bytes(request, MAX_REQUEST, "request")
    _require(request == request_head(container_id, index), "exact versioned request")
    status, headers, content_length = _http(response)
    encoded_stat = headers.get("x-docker-container-path-stat")
    stat = None
    stat_raw = b""
    diagnostic = case.classification.startswith("UNCLASSIFIED") or case.classification == "NOT_FOUND"
    if diagnostic:
        _require(status != 200, "diagnostic path unexpectedly successful")
        _require(encoded_stat is None, "error cannot publish stat")
        _require(case.classification != "NOT_FOUND" or status == 404, "missing must be 404")
    else:
        _require(status == 200 and encoded_stat is not None, "expected 200 stat")
        stat_raw = _unb64(encoded_stat, MAX_STAT)
        stat = _stat(stat_raw, case)
    return {
        "phase": phase, "index": index,
        "ordinal": index + (0 if phase == "before" else 13),
        "path": case.path, "container_id": container_id, "origin": origin,
        "semantic_profile": PROFILE, "request_policy": "FIXED_VERSIONED_HEAD_1_53",
        "requested_api": API,
        "daemon": {"server": SERVER, "advertised_api": API, "os": "linux"},
        "request": _record(request), "response": _record(response),
        "http_status": status, "headers": headers,
        "declared_content_length": content_length, "actual_body_bytes": 0,
        "classification": case.classification,
        "unclassified": case.classification.startswith("UNCLASSIFIED"),
        "stat": stat, "stat_bytes": len(stat_raw), "stat_sha256": _sha(stat_raw),
        "headers_complete": True, "transport_complete": None, "timed_out": None,
    }


def build_observations(packet, container_id, raw_pairs, *, origin):
    """Label supplied raw, never acquire it or authenticate the caller's origin."""
    plan = validate_packet(packet)
    _container_id(container_id)
    _require(type(origin) is str and origin in ORIGINS, "explicit observation origin")
    _require(type(raw_pairs) in (list, tuple) and len(raw_pairs) == 26,
             "exact 26 observations")
    rows = []
    total_request = total_response = 0
    for ordinal, pair in enumerate(raw_pairs):
        _require(type(pair) in (list, tuple) and len(pair) == 2, "raw request/response pair")
        request, response = pair
        row = parse_observation(container_id, "before" if ordinal < 13 else "after",
                                ordinal % 13, request, response, origin=origin)
        rows.append(row)
        total_request += len(request)
        total_response += len(response)
    _require(total_request + total_response <= MAX_TOTAL_RAW, "total raw budget")
    for before, after in zip(rows[:13], rows[13:]):
        for key in ("stat", "daemon", "http_status", "classification", "unclassified"):
            _require(_json(before[key]) == _json(after[key]), "before/after drift: " + key)
    result = {
        "schema": OBSERVATION_SCHEMA, "semantic_profile": PROFILE,
        "request_policy": "FIXED_VERSIONED_HEAD_1_53", "requested_api": API,
        "packet_sha256": plan["archive_sha256"], "image_id": plan["image_id"],
        "container_id": container_id, "origin": origin,
        "status": "SYNTHETIC" if origin == "SYNTHETIC" else "FIXTURE_OBSERVATIONS_UNREVIEWED",
        "daemon_provenance": "UNVERIFIED", "live_semantics": "UNVERIFIED",
        "origin_authentication": "CALLER_LABEL_ONLY",
        "counts": {"before": 13, "after": 13, "total": 26,
                   "request_bytes": total_request, "response_bytes": total_response,
                   "raw_bytes": total_request + total_response},
        "rows": rows, "capture_authorized": False, "build_authorized": False,
        "production_authorized": False,
    }
    encoded = _json(result)
    _bytes(encoded, MAX_ENVELOPE, "observation envelope")
    return encoded


def validate_observations(raw, packet, *, container_id, origin):
    """Reparse every raw byte, with identity/origin supplied by external context."""
    envelope = _load_json(raw, MAX_ENVELOPE)
    _require(type(envelope) is dict and type(envelope.get("rows")) is list
             and len(envelope["rows"]) == 26, "observation envelope rows")
    pairs = []
    for row in envelope["rows"]:
        _require(type(row) is dict, "observation row")
        pair = []
        for key, limit in (("request", MAX_REQUEST), ("response", MAX_RESPONSE)):
            record = row.get(key)
            _require(type(record) is dict and "base64" in record, "raw record")
            pair.append(_unb64(record["base64"], limit))
        pairs.append(tuple(pair))
    rebuilt = build_observations(packet, container_id, pairs, origin=origin)
    _require(raw == _json(envelope) == rebuilt, "raw/parsed/envelope binding")
    return envelope
