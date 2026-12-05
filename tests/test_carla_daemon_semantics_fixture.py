"""Bounded offline tests: every response below is SYNTHETIC, never daemon raw."""

import ast
import base64
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "carla"))
import daemon_semantics_fixture as fixture


CID = "a" * 64


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def b64(raw):
    return base64.b64encode(raw).decode("ascii")


def independent_archive():
    """Rebuild the documented bytes without TarInfo or the production serializer."""
    def tar_header(name, kind, mode, payload, target=""):
        text = lambda value, size: value.encode("ascii").ljust(size, b"\0")
        octal = lambda value, size: ("%0*o" % (size - 1, value)).encode() + b"\0"
        header = b"".join((
            text(name, 100), octal(mode, 8), octal(0, 8), octal(0, 8),
            octal(len(payload), 12), octal(1735689600, 12), b" " * 8, kind,
            text(target, 100), b"ustar\0", b"00", bytes(64),
            octal(0, 8), octal(0, 8), bytes(167),
        ))
        assert len(header) == 512
        return header[:148] + ("%06o\0 " % sum(header)).encode() + header[156:]

    def tar(nodes, length):
        data = b"".join(tar_header(name, kind, mode, payload, target) + payload
                        + bytes((-len(payload)) % 512)
                        for name, kind, mode, payload, target in nodes)
        assert length - len(data) >= 1024
        return data + bytes(length - len(data))

    layer = tar((
        ("fixture/", b"5", 0o755, b"", ""),
        ("fixture/dir/", b"5", 0o750, b"", ""),
        ("fixture/dir/child.txt", b"0", 0o640, b"abc\n", ""),
        ("fixture/plain.txt", b"0", 0o600, b"plain\n", ""),
        ("fixture/leaf-link", b"2", 0o777, b"", "plain.txt"),
        ("fixture/ancestor-link", b"2", 0o777, b"", "dir"),
        ("fixture/dangling-link", b"2", 0o777, b"", "absent-target"),
        ("fixture/loop-a", b"2", 0o777, b"", "loop-b"),
        ("fixture/loop-b", b"2", 0o777, b"", "loop-a"),
        ("fixture/pipe", b"6", 0o600, b"", ""),
    ), 10240)
    config = canonical({
        "architecture": "arm64", "os": "linux", "created": "2025-01-01T00:00:00Z",
        "config": {
            "User": "1000:1000", "WorkingDir": "/", "Env": [], "Entrypoint": None,
            "Cmd": ["/__carla_fixture_must_never_execute__"],
            "Labels": {"com.carla.daemon-fixture.schema": "data-only-v1",
                       "com.carla.daemon-fixture.upstream":
                           "6bc6209b88a7a834c91f77d848e025c79e0227a1"},
        },
        "rootfs": {"type": "layers", "diff_ids": ["sha256:" + digest(layer)]},
        "history": [{"created": "2025-01-01T00:00:00Z",
                     "created_by": "carla data-only daemon fixture v1"}],
    })
    config_id = digest(config)
    manifest = canonical([{"Config": config_id + ".json",
                           "Layers": ["layer.tar"], "RepoTags": []}])
    return tar((
        ("manifest.json", b"0", 0o600, manifest, ""),
        (config_id + ".json", b"0", 0o600, config, ""),
        ("layer.tar", b"0", 0o600, layer, ""),
    ), 20480), layer, config, manifest


def synth_stat(index):
    case = fixture.CASES[index]
    return {"name": case.path.rsplit("/", 1)[-1],
            "size": 4096 if case.size is None else case.size,
            "mode": case.mode, "mtime": fixture.CREATED, "linkTarget": case.target}


def synth_response(index, *, stat=None, status=None, extra=()):
    """Synthetic fixture only; never relabel this helper's raw as recorded."""
    if status is None:
        status = 404 if index == 10 else 500 if index in (8, 9, 11) else 200
    headers = [("Server", fixture.SERVER), ("Api-Version", "1.53"),
               ("Ostype", "linux")]
    if status == 200:
        headers.append(("X-Docker-Container-Path-Stat",
                        b64(canonical(synth_stat(index) if stat is None else stat))))
    else:
        headers.append(("Content-Length", "73"))
    headers.extend(extra)
    return ("HTTP/1.1 %d Fixture\r\n" % status
            + "".join(key + ": " + value + "\r\n" for key, value in headers)
            + "\r\n").encode("ascii")


def synth_pairs():
    return [(fixture.request_head(CID, i % 13), synth_response(i % 13))
            for i in range(26)]


def repair_checksum(raw, offset=0):
    changed = bytearray(raw)
    changed[offset + 148:offset + 156] = b" " * 8
    checksum = sum(changed[offset:offset + 512])
    changed[offset + 148:offset + 156] = ("%06o\0 " % checksum).encode()
    return bytes(changed)


def replace_field(raw, offset, start, end, value, *, checksum=True):
    changed = bytearray(raw)
    assert len(value) == end - start
    changed[offset + start:offset + end] = value
    return repair_checksum(changed, offset) if checksum else bytes(changed)


class FixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet = fixture.generate_packet()
        cls.plan = fixture.validate_packet(cls.packet)
        cls.archive, cls.layer, cls.config, cls.manifest = independent_archive()
        cls.pairs = synth_pairs()
        cls.envelope = fixture.build_observations(cls.packet, CID, cls.pairs,
                                                  origin="SYNTHETIC")

    def reject_archive(self, raw):
        with self.assertRaises(fixture.FixtureError):
            fixture.read_archive(raw)

    def reject_response(self, raw, index=0):
        with self.assertRaises(fixture.FixtureError):
            fixture.parse_observation(CID, "before", index,
                                      fixture.request_head(CID, index), raw,
                                      origin="SYNTHETIC")

    def reject_envelope(self, value):
        with self.assertRaises(fixture.FixtureError):
            fixture.validate_observations(canonical(value), self.packet,
                                          container_id=CID, origin="SYNTHETIC")

    def test_two_generations_independent_reconstruction_and_tempfiles(self):
        second = fixture.generate_packet()
        self.assertEqual(self.packet, second)
        self.assertEqual(self.packet.archive, self.archive)
        self.assertEqual((len(self.archive), len(self.layer)), (20480, 10240))
        self.assertEqual(self.plan["archive_sha256"], digest(self.archive))
        self.assertEqual(self.plan["layer_diff_id"], digest(self.layer))
        self.assertEqual(self.plan["config_sha256"], digest(self.config))
        self.assertEqual(self.plan["image_id"], "sha256:" + digest(self.config))
        # Only ordinary private temporary files; no archive extraction.
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as other:
            for directory, packet in ((first, self.packet), (other, second)):
                Path(directory, "fixture.tar").write_bytes(packet.archive)
                Path(directory, "fixture-plan.json").write_bytes(packet.plan)
            self.assertEqual(Path(first, "fixture.tar").read_bytes(),
                             Path(other, "fixture.tar").read_bytes())
            self.assertEqual(Path(first, "fixture-plan.json").read_bytes(),
                             Path(other, "fixture-plan.json").read_bytes())

    def test_independent_tarfile_structural_inspection_without_extraction(self):
        with tarfile.open(fileobj=io.BytesIO(self.archive), mode="r:") as outer:
            entries = outer.getmembers()
            self.assertEqual([x.name for x in entries],
                             ["manifest.json", digest(self.config) + ".json", "layer.tar"])
            self.assertTrue(all(x.isreg() and x.mode == 0o600 for x in entries))
        with tarfile.open(fileobj=io.BytesIO(self.layer), mode="r:") as inner:
            entries = inner.getmembers()
            self.assertEqual(len(entries), 10)
            self.assertEqual(sum(x.isdir() for x in entries), 2)
            self.assertEqual(sum(x.isreg() for x in entries), 2)
            self.assertEqual(sum(x.issym() for x in entries), 5)
            self.assertTrue(entries[-1].isfifo())
            self.assertTrue(all(x.mtime == fixture.T0 and x.uid == x.gid == 0
                                and x.uname == x.gname == "" for x in entries))
        for entry in self.plan["outer_entries"] + self.plan["layer_entries"]:
            header = base64.b64decode(entry["header_base64"])
            self.assertEqual(header[329:345], b"0000000\0" * 2)
            self.assertEqual(int(header[148:154], 8),
                             sum(header[:148]) + 8 * 32 + sum(header[156:]))

    def test_archive_size_checksum_payload_and_padding_corruption(self):
        for raw in (self.archive[:-1], self.archive + b"\0",
                    self.archive + bytes(32768), b"",
                    replace_field(self.archive, 0, 100, 108, b"0000601\0", checksum=False)):
            with self.subTest(size=len(raw)):
                self.reject_archive(raw)
        for offset in (512, 511, 1023, 20479):
            raw = bytearray(self.archive)
            raw[offset] ^= 1
            with self.subTest(offset=offset):
                self.reject_archive(bytes(raw))

    def test_header_fields_types_and_path_attacks_even_with_correct_checksum(self):
        changes = [
            (0, 100, b"/absolute".ljust(100, b"\0")),
            (0, 100, b"../escape".ljust(100, b"\0")),
            (0, 100, b"manifest.json/x".ljust(100, b"\0")),
            (100, 108, b"0000700\0"), (108, 116, b"0000001\0"),
            (116, 124, b"0000001\0"), (124, 136, b"\x80" + bytes(11)),
            (136, 148, b"00000000000\0"),
            (157, 257, b"other".ljust(100, b"\0")),
            (257, 265, b"ustar  \0"), (265, 297, b"root".ljust(32, b"\0")),
            (297, 329, b"root".ljust(32, b"\0")),
            (329, 337, bytes(8)), (337, 345, b"0000001\0"),
            (345, 500, b"prefix".ljust(155, b"\0")), (500, 512, b"x" + bytes(11)),
        ]
        for kind in (b"x", b"g", b"L", b"K", b"1", b"2", b"3", b"4", b"6", b"7", b"\0"):
            changes.append((156, 157, kind))
        for start, end, value in changes:
            with self.subTest(start=start, value=value[:20]):
                self.reject_archive(replace_field(self.archive, 0, start, end, value))

    def test_extra_duplicate_outer_entries_and_termination(self):
        # Outer ends at 13312 (3 headers, 1+2+20 data blocks), then zeros.
        end = 512 + ((len(self.manifest) + 511) // 512) * 512
        end += 512 + ((len(self.config) + 511) // 512) * 512
        end += 512 + len(self.layer)
        raw = bytearray(self.archive)
        raw[end:end + 512] = self.archive[:512]
        self.reject_archive(bytes(raw))
        raw = bytearray(self.archive)
        raw[end:end + 512] = b"\0" * 512
        raw[end + 512] = 1
        self.reject_archive(bytes(raw))
        second = 512 + ((len(self.manifest) + 511) // 512) * 512
        self.reject_archive(replace_field(self.archive, second, 0, 100,
                                         b"manifest.json".ljust(100, b"\0")))

    def test_inner_node_fields_payload_links_and_extra_entries(self):
        # Mutate layer through its true outer payload offset.
        layer_offset = 512 + ((len(self.manifest) + 511) // 512) * 512
        layer_offset += 512 + ((len(self.config) + 511) // 512) * 512 + 512
        node_offsets = (0, 512, 1024, 2048, 3072, 3584, 4096, 4608, 5120, 5632)
        for offset in node_offsets:
            for start, end, value in ((100, 108, b"0000000\0"),
                                      (136, 148, b"00000000000\0"),
                                      (156, 157, b"3")):
                with self.subTest(node=offset, field=start):
                    self.reject_archive(replace_field(self.archive, layer_offset + offset,
                                                     start, end, value))
        for offset in node_offsets[4:9]:
            self.reject_archive(replace_field(self.archive, layer_offset + offset, 157, 257,
                                             b"other".ljust(100, b"\0")))
        for offset in (1536, 2560, 6144):
            raw = bytearray(self.archive)
            raw[layer_offset + offset] ^= 1
            self.reject_archive(bytes(raw))

    def test_config_manifest_and_packet_plan_tampering(self):
        for key, value in (("archive_sha256", "0" * 64), ("image_id", "sha256:" + "0" * 64),
                           ("status", "READY"), ("capture_authorized", True),
                           ("build_authorized", 0), ("production_authorized", True),
                           ("schema", "old"), ("extra", None)):
            plan = copy.deepcopy(self.plan)
            plan[key] = value
            with self.subTest(key=key), self.assertRaises(fixture.FixtureError):
                fixture.validate_packet(fixture.Packet(self.archive, canonical(plan)))
        for descriptor in (self.packet.plan + b" ", b"{}", b"\xff", b"[" * 100,
                           b"x" * 65537):
            with self.assertRaises(fixture.FixtureError):
                fixture.validate_packet(fixture.Packet(self.archive, descriptor))
        # Semantically meaningful rehashed config/manifest alterations must still fail.
        nodes = [
            fixture.Node("manifest.json", b"0", 0o600, self.manifest),
            fixture.Node(digest(self.config) + ".json", b"0", 0o600, self.config),
            fixture.Node("layer.tar", b"0", 0o600, self.layer),
        ]
        for config_raw in (
            self.config.replace(b'"arm64"', b'"amd64"'),
            self.config.replace(b'"Cmd":[', b'"Cmd2":['),
            self.config.replace(b'"architecture":"arm64"', b'"architecture":"arm64","architecture":"arm64"'),
            self.config.replace(b'"Env":[]', b'"Env":[NaN]'),
            self.config + b"\n",
        ):
            new_id = digest(config_raw)
            nodes[0] = fixture.Node("manifest.json", b"0", 0o600, canonical([
                {"Config": new_id + ".json", "Layers": ["layer.tar"], "RepoTags": []}]))
            nodes[1] = fixture.Node(new_id + ".json", b"0", 0o600, config_raw)
            self.reject_archive(fixture._tar(nodes, 20480))
        nodes[0] = fixture.Node("manifest.json", b"0", 0o600,
                               self.manifest.replace(b'"RepoTags":[]', b'"RepoTags":["tag"]'))
        nodes[1] = fixture.Node(digest(self.config) + ".json", b"0", 0o600, self.config)
        self.reject_archive(fixture._tar(nodes, 20480))

    def test_all_26_synthetic_cases_reparse_and_permissions(self):
        envelope = fixture.validate_observations(self.envelope, self.packet,
                                                  container_id=CID, origin="SYNTHETIC")
        self.assertEqual(envelope["status"], "SYNTHETIC")
        self.assertEqual(envelope["counts"]["total"], 26)
        self.assertEqual(envelope["counts"]["raw_bytes"],
                         sum(len(req) + len(resp) for req, resp in self.pairs))
        self.assertEqual(envelope["daemon_provenance"], "UNVERIFIED")
        self.assertEqual(envelope["live_semantics"], "UNVERIFIED")
        self.assertEqual([row["classification"] for row in envelope["rows"][:13]],
                         [case.classification for case in fixture.CASES])
        self.assertTrue(all(envelope[name] is False for name in
                            ("capture_authorized", "build_authorized", "production_authorized")))
        self.assertEqual(envelope["rows"][10]["declared_content_length"], 73)
        self.assertEqual(envelope["rows"][10]["actual_body_bytes"], 0)
        self.assertIsNone(envelope["rows"][10]["stat"])
        self.assertTrue(envelope["rows"][10]["headers_complete"])
        self.assertIsNone(envelope["rows"][10]["transport_complete"])
        self.assertIsNone(envelope["rows"][10]["timed_out"])
        self.assertEqual(envelope["rows"][6]["stat"]["name"], "child.txt")
        self.assertEqual(envelope["rows"][7]["stat"]["linkTarget"],
                         "/fixture/absent-target")

    def test_fixed_request_container_index_and_phase(self):
        request = fixture.request_head(CID, 0)
        self.assertEqual(request, (
            "HEAD /v1.53/containers/" + CID
            + "/archive?path=/fixture HTTP/1.1\r\nHost: docker\r\nConnection: close\r\n\r\n"
        ).encode())
        for bad_id in ("a" * 63, "A" * 64, "../x", CID + "?a", 1, None):
            with self.subTest(bad_id=bad_id), self.assertRaises(fixture.FixtureError):
                fixture.request_head(bad_id, 0)
        for index in (-1, 13, True, 0.0, "0", None):
            with self.subTest(index=index), self.assertRaises(fixture.FixtureError):
                fixture.request_head(CID, index)
        for raw in (request.replace(b"/v1.53", b""), request.replace(b"v1.53", b"v1.52"),
                    request.replace(b"docker", b"elsewhere"), request + b"x",
                    request.replace(b"/fixture ", b"/fixture/../etc "),
                    request.replace(CID.encode(), b"b" * 64)):
            with self.assertRaises(fixture.FixtureError):
                fixture.parse_observation(CID, "before", 0, raw, synth_response(0),
                                          origin="SYNTHETIC")
        for phase in ("BEFORE", "after\n", "", 0):
            with self.assertRaises(fixture.FixtureError):
                fixture.parse_observation(CID, phase, 0, request, synth_response(0),
                                          origin="SYNTHETIC")

    def test_directory_observed_size_and_mtime_timezone(self):
        for size in (0, 1, 4096, (1 << 63) - 1):
            stat = synth_stat(0)
            stat.update(size=size, mtime="2025-01-01T09:00:00.000000000+09:00")
            row = fixture.parse_observation(CID, "before", 0, fixture.request_head(CID, 0),
                                            synth_response(0, stat=stat), origin="SYNTHETIC")
            self.assertEqual(row["stat"], stat)
        for mtime in ("2024-12-31T19:00:00-05:00", "2025-01-01T00:00:00+00:00",
                      "2025-01-01T00:00:00.0Z"):
            stat = synth_stat(0)
            stat["mtime"] = mtime
            fixture.parse_observation(CID, "after", 0, fixture.request_head(CID, 0),
                                      synth_response(0, stat=stat), origin="SYNTHETIC")

    def test_stat_exact_fields_types_modes_sizes_links_times(self):
        for index in (0, 1, 2, 3, 4, 5, 6, 7, 12):
            for key, value in (
                ("name", "other"), ("size", True), ("size", 1.0), ("size", -1),
                ("size", 1 << 63), ("mode", True), ("mode", 1.0),
                ("mode", synth_stat(index)["mode"] | (1 << 26)),
                ("linkTarget", "other"), ("linkTarget", None),
                ("mtime", "2025-01-01T00:00:00.000000001Z"),
                ("mtime", "2025-01-01T00:00:01Z"),
                ("mtime", "2025-01-01"), ("mtime", "2025-01-01T00:00:00+00:99"),
                ("mtime", 1735689600),
            ):
                stat = synth_stat(index)
                stat[key] = value
                with self.subTest(index=index, key=key, value=value):
                    self.reject_response(synth_response(index, stat=stat), index)
            for field in ("extra", "missing"):
                stat = synth_stat(index)
                if field == "extra":
                    stat["uid"] = 0
                else:
                    del stat["size"]
                self.reject_response(synth_response(index, stat=stat), index)
        for index in (2, 3, 4, 5, 6, 7, 12):
            stat = synth_stat(index)
            stat["size"] += 1
            self.reject_response(synth_response(index, stat=stat), index)

    def test_loop_enotdir_missing_errors_cannot_be_success(self):
        for index in (8, 9, 11):
            for status in (400, 404, 500, 599):
                row = fixture.parse_observation(CID, "before", index,
                                                fixture.request_head(CID, index),
                                                synth_response(index, status=status),
                                                origin="SYNTHETIC")
                self.assertTrue(row["unclassified"])
                self.assertIsNone(row["stat"])
            self.reject_response(synth_response(index, status=200), index)
        for status in (400, 500):
            self.reject_response(synth_response(10, status=status), 10)
        self.reject_response(synth_response(10, extra=[
            ("X-Docker-Container-Path-Stat", b64(canonical(synth_stat(0))))]), 10)
        for index in (0, 1, 2, 3, 4, 5, 6, 7, 12):
            self.reject_response(synth_response(index, status=404), index)

    def test_http_redirect_body_chunk_truncation_and_bounds(self):
        good = synth_response(0)
        for raw in (
            good[:-1], good[:-4], good + b"body", good + b"\r\n",
            good.replace(b"\r\n", b"\n"), good.replace(b"HTTP/1.1", b"HTTP/1.0"),
            good.replace(b"200 Fixture", b"302 Redirect"),
            good.replace(b"200 Fixture", b"201 Created"),
            b"x" * 16385,
            synth_response(0, extra=[("Transfer-Encoding", "chunked")]),
            synth_response(0, extra=[("Trailer", "x")]),
            synth_response(0, extra=[("Location", "/else")]),
            synth_response(0, extra=[("Upgrade", "h2")]),
            good.replace(b"Server:", b" Server:"),
            good.replace(b"Server:", b"Ser\nver:"),
            good.replace(b"Fixture", b"Bad\x00reason"),
        ):
            with self.subTest(raw=raw[:60]):
                self.reject_response(raw)
        for length in ("-1", "+1", "01", "1.0", str(1 << 63), "x"):
            self.reject_response(synth_response(0, extra=[("Content-Length", length)]))
        # HEAD error's hypothetical JSON body length is not received bytes.
        error = synth_response(10)
        self.reject_response(error + b'{"message":"missing"}', 10)
        self.reject_response(error + b"0\r\n\r\n", 10)

    def test_http_duplicate_case_headers_daemon_and_header_count(self):
        for extra in (
            [("server", fixture.SERVER)], [("API-VERSION", "1.53")],
            [("x-docker-container-path-stat", b64(canonical(synth_stat(0))))],
            [("Content-Length", "0"), ("content-length", "0")],
            [("X-Foo", "x"), ("x-fOO", "x")],
            [("X-%02d" % i, "x") for i in range(65)],
        ):
            self.reject_response(synth_response(0, extra=extra))
        good = synth_response(0)
        for old, new in ((b"Docker/29.2.1", b"Docker/27.5.1"),
                         (b"(linux)", b"(windows)"), (b"1.53", b"1.52"),
                         (b"Ostype: linux", b"Ostype: windows")):
            self.reject_response(good.replace(old, new))

    def test_base64_noncanonical_stat_json_duplicate_extra_and_limit(self):
        good = synth_response(0)
        old = b64(canonical(synth_stat(0))).encode()
        for bad in (old + b"=", old[:4] + b" " + old[4:], old.rstrip(b"="), b"@@",
                    b64(b"x" * 8193).encode(),
                    b64(b'{"name":"fixture","name":"fixture"}').encode(),
                    b64(canonical(synth_stat(0))[:-1] + b',"size":4096}').encode(),
                    b64(b'{"size":NaN}').encode(),
                    b64(b'{"size":Infinity}').encode(),
                    b64(b"\xff").encode(), b64(b"[" * 100).encode()):
            if bad == old:
                continue
            with self.subTest(bad=bad[:60]):
                self.reject_response(good.replace(old, bad))
        # Alternate pad bits decode to the same payload but are not canonical.
        raw = canonical(synth_stat(0)) + b" "
        while len(raw) % 3 != 1:
            raw += b" "
        encoded = b64(raw)
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
        position = len(encoded) - 3
        altered = encoded[:position] + alphabet[alphabet.index(encoded[position]) + 1] + encoded[position + 1:]
        self.assertEqual(base64.b64decode(encoded), base64.b64decode(altered))
        self.reject_response(good.replace(old, altered.encode()))

    def test_envelope_identity_profile_origin_authorization_and_status_forgery(self):
        original = json.loads(self.envelope)
        changes = (
            ("schema", "schema1"), ("semantic_profile", "legacy"),
            ("request_policy", "UNVERSIONED"), ("requested_api", "1.47"),
            ("packet_sha256", "0" * 64), ("image_id", "sha256:" + "0" * 64),
            ("container_id", "b" * 64), ("origin", "RECORDED_UNATTESTED"),
            ("status", "READY"), ("daemon_provenance", "VERIFIED"),
            ("live_semantics", "VERIFIED"), ("origin_authentication", "VERIFIED"),
            ("capture_authorized", True), ("build_authorized", 0),
            ("production_authorized", True), ("extra", False),
        )
        for key, value in changes:
            changed = copy.deepcopy(original)
            changed[key] = value
            with self.subTest(key=key):
                self.reject_envelope(changed)
        for origin in ("", "LIVE_VERIFIED", "REAL", None):
            with self.assertRaises(fixture.FixtureError):
                fixture.build_observations(self.packet, CID, self.pairs, origin=origin)
        # Even a coherent relabel is rejected against the caller's expected origin.
        recorded = fixture.build_observations(self.packet, CID, self.pairs,
                                               origin="RECORDED_UNATTESTED")
        with self.assertRaises(fixture.FixtureError):
            fixture.validate_observations(recorded, self.packet,
                                          container_id=CID, origin="SYNTHETIC")
        # This checks labeling only, and is explicitly not real-daemon evidence.
        labeled = fixture.validate_observations(recorded, self.packet,
                                                container_id=CID,
                                                origin="RECORDED_UNATTESTED")
        self.assertEqual(labeled["status"], "FIXTURE_OBSERVATIONS_UNREVIEWED")
        self.assertFalse(labeled["production_authorized"])

    def test_envelope_row_count_order_phase_index_and_parsed_forgery(self):
        original = json.loads(self.envelope)
        for key, value in (
            ("index", True), ("ordinal", 1), ("phase", "after"), ("path", "/etc"),
            ("origin", "RECORDED_UNATTESTED"), ("container_id", "b" * 64),
            ("http_status", 404), ("classification", "DIRECTORY_OK"),
            ("requested_api", "1.47"), ("headers_complete", False),
            ("transport_complete", True), ("timed_out", False),
            ("stat_bytes", 0), ("stat_sha256", "0" * 64), ("extra", 0),
        ):
            changed = copy.deepcopy(original)
            changed["rows"][0][key] = value
            with self.subTest(key=key):
                self.reject_envelope(changed)
        for key in original["counts"]:
            changed = copy.deepcopy(original)
            changed["counts"][key] += 1
            self.reject_envelope(changed)
        for rows in (original["rows"][:-1], original["rows"] + [original["rows"][0]],
                     list(reversed(original["rows"]))):
            changed = copy.deepcopy(original)
            changed["rows"] = rows
            self.reject_envelope(changed)
        for nested in ("stat", "daemon", "headers", "request", "response"):
            changed = copy.deepcopy(original)
            key = next(iter(changed["rows"][0][nested]))
            changed["rows"][0][nested][key] = None
            self.reject_envelope(changed)

    def test_envelope_raw_reparse_rejects_forged_accounting_and_modified_raw(self):
        original = json.loads(self.envelope)
        for record in ("request", "response"):
            for key, value in (("bytes", True), ("sha256", "0" * 64),
                               ("base64", "x" * 50000), ("extra", 1)):
                changed = copy.deepcopy(original)
                changed["rows"][0][record][key] = value
                self.reject_envelope(changed)
        changed = copy.deepcopy(original)
        altered_stat = synth_stat(0)
        altered_stat["mode"] = 0o755  # A claimed ordinary mode cannot replace Go directory.
        raw = synth_response(0, stat=altered_stat)
        changed["rows"][0]["response"] = {"base64": b64(raw), "bytes": len(raw),
                                        "sha256": digest(raw)}
        self.reject_envelope(changed)
        for raw in (self.envelope + b" ", b"{}", b"[" * 100,
                    b"x" * (1048576 + 1),
                    self.envelope.replace(b'"build_authorized":false',
                                          b'"build_authorized":false,"build_authorized":false')):
            with self.assertRaises(fixture.FixtureError):
                fixture.validate_observations(raw, self.packet,
                                              container_id=CID, origin="SYNTHETIC")

    def test_before_after_raw_stat_daemon_and_error_status_drift(self):
        for index in (0, 1):
            for key, value in (("size", 0), ("mtime", "2025-01-01T09:00:00+09:00")):
                pairs = list(self.pairs)
                stat = synth_stat(index)
                stat[key] = value
                pairs[13 + index] = (fixture.request_head(CID, index),
                                      synth_response(index, stat=stat))
                with self.subTest(index=index, key=key), self.assertRaises(fixture.FixtureError):
                    fixture.build_observations(self.packet, CID, pairs, origin="SYNTHETIC")
        for index in (8, 9, 11):
            pairs = list(self.pairs)
            pairs[13 + index] = (fixture.request_head(CID, index),
                                  synth_response(index, status=400))
            with self.assertRaises(fixture.FixtureError):
                fixture.build_observations(self.packet, CID, pairs, origin="SYNTHETIC")
        pairs = list(self.pairs)
        pairs[13] = (fixture.request_head(CID, 0),
                     synth_response(0).replace(b"1.53", b"1.52"))
        with self.assertRaises(fixture.FixtureError):
            fixture.build_observations(self.packet, CID, pairs, origin="SYNTHETIC")
        # Date may vary; raw is retained, stat and daemon remain exactly stable.
        pairs = list(self.pairs)
        pairs[13] = (fixture.request_head(CID, 0),
                     synth_response(0, extra=[("Date", "Wed, 01 Jan 2025 00:00:01 GMT")]))
        fixture.build_observations(self.packet, CID, pairs, origin="SYNTHETIC")

    def test_no_host_special_nodes_extraction_or_external_effects(self):
        with contextlib.ExitStack() as stack:
            for target in ("tarfile.TarFile.extractall", "tarfile.TarFile.extract",
                           "os.mkfifo", "os.symlink", "subprocess.Popen",
                           "socket.socket", "socket.create_connection"):
                stack.enter_context(mock.patch(target, side_effect=AssertionError(target)))
            packet = fixture.generate_packet()
            fixture.validate_packet(packet)
            envelope = fixture.build_observations(packet, CID, self.pairs, origin="SYNTHETIC")
            fixture.validate_observations(envelope, packet,
                                          container_id=CID, origin="SYNTHETIC")

    def test_import_has_no_io_and_no_transport_or_cli_imports(self):
        source = (ROOT / "scripts/carla/daemon_semantics_fixture.py").read_bytes()
        module = types.ModuleType("_fixture_import_probe")
        compiled = compile(source, "<offline-fixture-probe>", "exec")
        with contextlib.ExitStack() as stack:
            for target in ("builtins.open", "io.open", "os.open", "subprocess.Popen",
                           "socket.socket", "os.mkfifo", "os.symlink"):
                stack.enter_context(mock.patch(target, side_effect=AssertionError(target)))
            stack.enter_context(mock.patch.dict(sys.modules, {module.__name__: module}))
            exec(compiled, module.__dict__)
        tree = ast.parse(source)
        imported = {node.names[0].name.split(".")[0] for node in ast.walk(tree)
                    if isinstance(node, ast.Import)}
        self.assertFalse(imported.intersection({"os", "socket", "subprocess", "argparse"}))


if __name__ == "__main__":
    unittest.main()
