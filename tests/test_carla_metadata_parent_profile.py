"""Pure offline fixtures: recorded failure is never candidate daemon evidence."""

import base64
import copy
import hashlib
import importlib
import json
import os
from pathlib import Path, PurePosixPath
import socket
import subprocess
import sys
import unittest
from unittest import mock

from scripts.carla import metadata_parent_profile as profile

legacy = profile.legacy
ID = "a" * 64
RECORDED_ID = "dd006aee69ef7fdb99a713f5969e2d0417c4206dab7db47f8a86c88c22e652df"
# REAL_RECORDED_FAILURE: copied from the sole approved 807-byte leaf.
# Source SHA256: 730d86a78042abec7940a002b8b71d19b8386d451cc0b070a469cf089727d698.
REAL_REQUEST = (
    b"HEAD /containers/" + RECORDED_ID.encode() + b"/archive?path=/root HTTP/1.1\r\n"
    b"Host: docker\r\nConnection: close\r\n\r\n")
REAL_RESPONSE = (
    b"HTTP/1.1 200 OK\r\nApi-Version: 1.53\r\nDocker-Experimental: false\r\nOstype: linux\r\n"
    b"Server: Docker/29.2.1 (linux)\r\nX-Docker-Container-Path-Stat: "
    b"eyJuYW1lIjoicm9vdCIsInNpemUiOjQwOTYsIm1vZGUiOjIxNDc0ODQwOTYsIm10aW1lIjoi"
    b"MjAyNi0wOS0wMlQwNDo0MjoyNCswODowMCIsImxpbmtUYXJnZXQiOiIifQ==\r\n"
    b"Date: Sat, 05 Dec 2026 16:59:27 GMT\r\nConnection: close\r\n\r\n")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def ordinary_stat(index):
    # SYNTHETIC_CANDIDATE: no claim that these directories were observed.
    return {"name": PurePosixPath(legacy.metadata_parent_paths()[index]).name,
            "size": 0, "mode": (1 << 31) | 0o700,
            "mtime": "2026-12-05T00:00:00Z", "linkTarget": ""}


def response(index=0, *, stat_value=None, stat_bytes=None, encoded_stat=None,
             server=b"Docker/29.2.1 (linux)", api=b"1.53"):
    if stat_bytes is None:
        stat_bytes = encode(ordinary_stat(index) if stat_value is None else stat_value)
    if encoded_stat is None:
        encoded_stat = base64.b64encode(stat_bytes)
    return (b"HTTP/1.1 200 OK\r\nServer: " + server + b"\r\nApi-Version: " + api +
            b"\r\nOstype: linux\r\nX-Docker-Container-Path-Stat: " + encoded_stat + b"\r\n\r\n")


def candidate_row(index=0, *, raw_response=None, identifier=ID):
    return profile.parse_head(
        profile.CANDIDATE_PROFILE, identifier, index,
        profile.build_request(profile.CANDIDATE_PROFILE, identifier, index),
        response(index) if raw_response is None else raw_response)


def bad_pad_bits(data):
    # Produce a valid alphabet/padding form which decodes to the SAME bytes.
    alphabet = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    encoded = base64.b64encode(data)
    assert encoded.endswith(b"=")
    index = len(encoded.rstrip(b"=")) - 1
    value = alphabet.index(encoded[index])
    changed = encoded[:index] + bytes([alphabet[value + 1]]) + encoded[index + 1:]
    assert base64.b64decode(changed, validate=True) == data and changed != encoded
    return changed


class MetadataParentProfileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        before = [candidate_row(index) for index in range(41)]
        cls.evidence = profile.candidate_evidence(
            profile.CANDIDATE_PROFILE, ID, before, copy.deepcopy(before))
        cls.data = encode(cls.evidence)

    def parse(self, raw_response, index=0):
        return candidate_row(index, raw_response=raw_response)

    def reject_evidence(self, value):
        with self.assertRaises(ValueError):
            profile.validate_evidence(profile.CANDIDATE_PROFILE, encode(value), ID)

    def test_recorded_failure_identity_and_legacy_rejection_are_preserved(self):
        self.assertEqual("d72155bb1da2273d69fd235a93f5bae049ab1d69cc64b1ff7b1ff3c76f81922f",
                         hashlib.sha256(REAL_REQUEST).hexdigest())
        self.assertEqual("727479a1c44b3568a786ac7b3ecb1079377e87230a116da2fb337267971c462d",
                         hashlib.sha256(REAL_RESPONSE).hexdigest())
        for parser in (legacy.parse_parent_head,
                       lambda *args: profile.parse_head(profile.LEGACY_PROFILE, *args)):
            with self.assertRaisesRegex(ValueError, "unknown daemon parent-Lstat"):
                parser(RECORDED_ID, 0, REAL_REQUEST, REAL_RESPONSE)
        with self.assertRaisesRegex(ValueError, "versioned request"):
            profile.parse_head(profile.CANDIDATE_PROFILE, RECORDED_ID, 0, REAL_REQUEST, REAL_RESPONSE)

    def test_candidate_fixed_builder_and_parsed_only_authorizations(self):
        row = candidate_row()
        self.assertEqual(
            b"HEAD /v1.53/containers/" + ID.encode() +
            b"/archive?path=/root HTTP/1.1\r\nHost: docker\r\nConnection: close\r\n\r\n",
            profile.build_request(profile.CANDIDATE_PROFILE, ID, 0))
        self.assertEqual(2, row["schema_version"])
        self.assertEqual(profile.UPSTREAM_COMMIT, row["upstream_commit"])
        self.assertEqual("1.53", row["requested_api"])
        self.assertEqual("1.53", row["daemon"]["advertised_api"])
        for result in (row, self.evidence):
            self.assertEqual("PARSED_ONLY", result["status"])
            self.assertEqual("SEMANTICS_UNVERIFIED", result["semantics"])
            for flag in ("build_authorized", "capture_authorized", "production_authorized"):
                self.assertIs(result[flag], False)

    def test_legacy_build_parse_and_full_schema1_are_exact_delegation(self):
        before = []
        for index in range(41):
            expected = legacy.parent_head_request(ID, index)
            self.assertEqual(expected, profile.build_request(profile.LEGACY_PROFILE, ID, index))
            for api in (b"1.44", b"1.45", b"1.46", b"1.47"):
                raw = response(index, server=b"Docker/27.5.1 (linux)", api=api)
                original = legacy.parse_parent_head(ID, index, expected, raw)
                actual = profile.parse_head(profile.LEGACY_PROFILE, ID, index, expected, raw)
                self.assertEqual(encode(original), encode(actual))
            before.append(actual)
        envelope = {"schema_version": 1, "profile": legacy.PROFILE, "image_id": legacy.IMAGE_ID,
                    "container_id": ID, "source_root": str(legacy.PACKAGE_METADATA_ROOT),
                    "before": before, "after": copy.deepcopy(before)}
        data = encode(envelope)
        self.assertEqual(encode(legacy.validate_parent_evidence(data, ID)),
                         encode(profile.validate_evidence(profile.LEGACY_PROFILE, data, ID)))
        with self.assertRaises(ValueError):
            profile.validate_evidence(profile.CANDIDATE_PROFILE, data, ID)
        with self.assertRaises(ValueError):
            profile.validate_evidence(profile.LEGACY_PROFILE, self.data, ID)
        with mock.patch.object(legacy, "parse_parent_head", return_value={"delegated": True}) as called:
            self.assertEqual({"delegated": True},
                             profile.parse_head(profile.LEGACY_PROFILE, ID, 0, b"", b""))
            called.assert_called_once_with(ID, 0, b"", b"")

    def test_explicit_profile_and_expected_full_id_fixed_index_required(self):
        for value in (None, True, 0, {}, "", profile.CANDIDATE_PROFILE + " ",
                      "Docker/29.2.1 (linux)", "1.53"):
            with self.subTest(profile=value), self.assertRaises(ValueError):
                profile.build_request(value, ID, 0)
        for identifier in (None, True, b"a" * 64, "name", "a" * 63, "A" * 64,
                           ID + "/archive", ID + "\r\nHost: other"):
            with self.subTest(identifier=identifier), self.assertRaises(ValueError):
                profile.build_request(profile.CANDIDATE_PROFILE, identifier, 0)
        for index in (True, 0.0, -1, 41, "/root", None):
            with self.subTest(index=index), self.assertRaises(ValueError):
                profile.build_request(profile.CANDIDATE_PROFILE, ID, index)
        with self.assertRaises(ValueError):
            profile.candidate_evidence(profile.LEGACY_PROFILE, ID, [], [])

    def test_request_api_path_host_and_identity_injections_rejected(self):
        good = profile.build_request(profile.CANDIDATE_PROFILE, ID, 0)
        for wrong in (
            good.replace(b"/v1.53/", b"/"), good.replace(b"/v1.53/", b"/v1.47/"),
            good.replace(b"Host: docker", b"Host: other"), good.replace(ID.encode(), b"b" * 64),
            good.replace(b"path=/root", b"path=/root/.nuget"),
            good.replace(b"path=/root", b"path=/root/../elsewhere"),
            good.replace(b"/root", b"/root%2f"), good + b"GET / HTTP/1.1\r\n\r\n",
            bytearray(good),
        ):
            with self.subTest(request=wrong), self.assertRaises(ValueError):
                profile.parse_head(profile.CANDIDATE_PROFILE, ID, 0, wrong, response())
        with self.assertRaises(ValueError):
            legacy.parse_parent_head(ID, 0, good, response(server=b"Docker/27.5.1 (linux)", api=b"1.47"))

    def test_non200_redirect_body_chunk_truncation_and_header_bounds(self):
        good = response()
        mutations = (
            good.replace(b"200 OK", b"404 Not Found"), good.replace(b"200 OK", b"400 Bad Request"),
            good.replace(b"200 OK", b"500 Internal Server Error"),
            good.replace(b"200 OK", b"302 Found"), good.replace(b"HTTP/1.1", b"HTTP/1.0"),
            good.replace(b"\r\n\r\n", b"\r\nLocation: /elsewhere\r\n\r\n"),
            good.replace(b"\r\n\r\n", b"\r\nTransfer-Encoding: chunked\r\n\r\n"),
            good.replace(b"\r\n\r\n", b"\r\nContent-Length: 1\r\n\r\n"),
            good + b"body", good[:-1], good.replace(b"\r\n", b"\n"),
            good.replace(b"\r\n\r\n", b"\r\n\r\nExtra: x\r\n\r\n"),
            good.replace(b"\r\n\r\n", b"\r\nX-Long: " + b"x" * 16384 + b"\r\n\r\n"),
            good.replace(b"\r\n\r\n", b"".join(
                b"\r\nX-" + str(i).encode() + b": x" for i in range(100)) + b"\r\n\r\n"),
        )
        for raw in mutations:
            with self.subTest(raw=raw[:60]), self.assertRaises(ValueError):
                self.parse(raw)
        self.assertEqual(candidate_row()["stat"],
                         self.parse(good.replace(b"\r\n\r\n", b"\r\nContent-Length: 0\r\n\r\n"))["stat"])

    def test_case_insensitive_duplicate_invalid_and_mixed_daemon_headers(self):
        good = response()
        for field in (b"sErVeR: Docker/29.2.1 (linux)", b"api-version: 1.53",
                      b"X-Docker-Container-Path-Stat: e30=", b"Bad Name: x",
                      b" folded-value", b"X-Test: \x00", b"X-Test: \xff"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.parse(good.replace(b"\r\n\r\n", b"\r\n" + field + b"\r\n\r\n"))
        for old, new in ((b"Docker/29.2.1 (linux)", b"Docker/27.5.1 (linux)"),
                         (b"Api-Version: 1.53", b"Api-Version: 1.47"),
                         (b"Api-Version: 1.53", b"Api-Version: 1.54"),
                         (b"Ostype: linux", b"Ostype: windows"),
                         (b"Ostype: linux\r\n", b"")):
            with self.subTest(new=new), self.assertRaises(ValueError):
                self.parse(good.replace(old, new))

    def test_canonical_base64_json_fields_duplicates_depth_and_byte_bounds(self):
        raw_json = encode(ordinary_stat(0))
        while len(raw_json) % 3 == 0:
            raw_json += b" "
        noncanonical = bad_pad_bits(raw_json)
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            self.parse(response(encoded_stat=noncanonical))
        for data in (b"", b"{}", b"[]", b"\xff", b"NaN", b"[" * 1500 + b"]" * 1500,
                     raw_json[:-1] + b',"extra":0}', b'{"name":"root","name":"root"}',
                     b"x" * 8193):
            with self.subTest(json=data[:40]), self.assertRaises(ValueError):
                self.parse(response(stat_bytes=data))
        for encoded in (b"?", b"e30=\n", b"A" * (4 * ((8192 + 2) // 3) + 1)):
            with self.subTest(encoded=encoded[:30]), self.assertRaises(ValueError):
                self.parse(response(encoded_stat=encoded))
        extra = ordinary_stat(0)
        extra["extra"] = 0
        with self.assertRaisesRegex(ValueError, "stat fields"):
            self.parse(response(stat_value=extra))

    def test_stat_exact_types_size_mode_link_basename_and_timestamp(self):
        invalid = {
            "size": (True, 0.0, -1, 2**63, "0", None),
            "mode": (True, 2147484096.0, -1, 2**32, 0o700, (1 << 27) | 0o777,
                     (1 << 31) | (1 << 20) | 0o700, (1 << 31) | (1 << 23),
                     (1 << 31) | (1 << 26)),
            "name": ("other", "/root", "root/", True, []),
            "linkTarget": ("/root", True, [], None),
            "mtime": (True, 0.0, "", "2026-99-01T00:00:00Z", "2026-12-05",
                      "x" * 129),
        }
        for name, values in invalid.items():
            for value in values:
                stat_value = ordinary_stat(0)
                stat_value[name] = value
                with self.subTest(field=name, value=value), self.assertRaises(ValueError):
                    self.parse(response(stat_value=stat_value))
        valid = ordinary_stat(0)
        valid.update(size=2**63 - 1, mode=(1 << 31) | 0o777)
        self.assertEqual(valid, self.parse(response(stat_value=valid))["stat"])

    def test_full_candidate_evidence_replays_raw_and_exact_accounting(self):
        actual = profile.validate_evidence(profile.CANDIDATE_PROFILE, self.data, ID)
        self.assertEqual(self.evidence, actual)
        self.assertEqual(41, len(actual["before"]))
        self.assertEqual(41, len(actual["after"]))
        counts = actual["counts"]
        raw = [row for phase in ("before", "after") for row in actual[phase]]
        self.assertEqual(82, counts["head_requests"])
        self.assertEqual(sum(len(base64.b64decode(r["request"])) for r in raw), counts["request_bytes"])
        self.assertEqual(sum(len(base64.b64decode(r["response"])) for r in raw), counts["response_bytes"])
        self.assertEqual(counts["head_stream_bytes"], counts["request_bytes"] + counts["response_bytes"])
        self.assertEqual({"evaluation_calls": 38, "head_requests": 82, "metadata_members": 14,
                          "parent_paths": 41, "control_commands": 7, "seconds": 120},
                         {k: actual["limits"][k] for k in ("evaluation_calls", "head_requests",
                          "metadata_members", "parent_paths", "control_commands", "seconds")})

    def test_schema_profile_policy_identity_success_and_authorization_forgery(self):
        values = {
            "schema_version": (1, True, 2.0),
            "semantic_profile": (profile.LEGACY_PROFILE, "automatic", ""),
            "request_policy": ("unversioned", "negotiate"),
            "requested_api": ("1.47", 1.53, None),
            "upstream_commit": ("0" * 40,),
            "platform": ("windows",),
            "container_id": ("b" * 64,),
            "image_id": ("sha256:" + "0" * 64,),
            "source_root": ("/root/.nuget/packages/elsewhere",),
            "status": ("CAPTURED", "METADATA_INVENTORY_CAPTURED_UNEVALUATED"),
            "semantics": ("VERIFIED",),
            "build_authorized": (True, 0),
            "capture_authorized": (True, 0),
            "production_authorized": (True, 0),
        }
        for name, variants in values.items():
            for variant in variants:
                value = copy.deepcopy(self.evidence)
                value[name] = variant
                with self.subTest(field=name, value=variant):
                    self.reject_evidence(value)
        for delete in (False, True):
            value = copy.deepcopy(self.evidence)
            if delete:
                del value["status"]
            else:
                value["extra"] = True
            self.reject_evidence(value)

    def test_limits_and_all_counts_cannot_be_rewritten_or_float(self):
        for section in ("limits", "counts"):
            for name in self.evidence[section]:
                for changed in (0, float(self.evidence[section][name]), True):
                    value = copy.deepcopy(self.evidence)
                    value[section][name] = changed
                    with self.subTest(section=section, field=name, value=changed):
                        self.reject_evidence(value)
            value = copy.deepcopy(self.evidence)
            value[section]["extra"] = 0
            self.reject_evidence(value)

    def test_raw_parsed_row_and_phase_set_tampering_rejected(self):
        replacements = {
            "parent_index": True, "path": "/other", "schema_version": 1,
            "requested_api": "1.47", "request_policy": "unversioned",
            "semantic_profile": profile.LEGACY_PROFILE, "status": "CAPTURED",
            "semantics": "VERIFIED", "capture_authorized": True,
            "production_authorized": True, "build_authorized": True,
        }
        for name, changed in replacements.items():
            value = copy.deepcopy(self.evidence)
            value["before"][0][name] = changed
            with self.subTest(field=name):
                self.reject_evidence(value)
        for field in ("stat", "daemon", "raw_counts"):
            value = copy.deepcopy(self.evidence)
            value["before"][0][field][next(iter(value["before"][0][field]))] = "forged"
            self.reject_evidence(value)
        for phase in ("before", "after"):
            value = copy.deepcopy(self.evidence)
            value[phase].pop()
            self.reject_evidence(value)
            value = copy.deepcopy(self.evidence)
            value[phase][0], value[phase][1] = value[phase][1], value[phase][0]
            self.reject_evidence(value)
        value = copy.deepcopy(self.evidence)
        value["before"][0]["request"] = base64.b64encode(
            legacy.parent_head_request(ID, 0)).decode()
        self.reject_evidence(value)
        value = copy.deepcopy(self.evidence)
        value["before"][0]["response"] = base64.b64encode(REAL_RESPONSE).decode()
        self.reject_evidence(value) # Raw changed; retained parsed stat/counts are still synthetic.

    def test_before_after_valid_stat_drift_and_daemon_drift_rejected(self):
        value = copy.deepcopy(self.evidence)
        stat_value = ordinary_stat(0)
        stat_value["size"] = 1
        value["after"][0] = candidate_row(raw_response=response(stat_value=stat_value))
        self.reject_evidence(value)
        value = copy.deepcopy(self.evidence)
        raw = response(api=b"1.54")
        value["after"][0]["response"] = base64.b64encode(raw).decode()
        value["after"][0]["daemon"]["advertised_api"] = "1.54"
        self.reject_evidence(value)
        with self.assertRaises(ValueError):
            profile.candidate_evidence(profile.CANDIDATE_PROFILE, ID,
                                       value["before"], value["after"])

    def test_retained_base64_json_and_evidence_bytes_are_bounded(self):
        for raw in (b"", b"[]", b"NaN", b"\xff", b" " * (profile.MAX_EVIDENCE_BYTES + 1),
                    self.data.decode(), b"[" * 1500 + b"]" * 1500,
                    self.data[:-1] + b',"status":"PARSED_ONLY"}'):
            with self.subTest(raw_type=type(raw)), self.assertRaises(ValueError):
                profile.validate_evidence(profile.CANDIDATE_PROFILE, raw, ID)
        for raw_field, variant in (("request", "\N{SNOWMAN}"), ("response", "A" * 22000),
                                   ("request", "A" * 6000),
                                   ("request", self.evidence["before"][0]["request"] + "\n")):
            value = copy.deepcopy(self.evidence)
            value["before"][0][raw_field] = variant
            self.reject_evidence(value)
        value = copy.deepcopy(self.evidence)
        # Noncanonical outer evidence base64 must fail even when raw bytes match.
        index = next(i for i, row in enumerate(value["before"])
                     if len(base64.b64decode(row["request"])) % 3 != 0)
        request = base64.b64decode(value["before"][index]["request"])
        value["before"][index]["request"] = bad_pad_bits(request).decode()
        self.reject_evidence(value)
        value = copy.deepcopy(self.evidence)
        value["before"][0]["request"] = "A" * 6000
        with mock.patch.object(profile, "_decode_canonical",
                               side_effect=AssertionError("decoder must not be reached")):
            with self.assertRaisesRegex(ValueError, "encoded byte bound"):
                profile.candidate_evidence(profile.CANDIDATE_PROFILE, ID,
                                           value["before"], value["after"])

    def test_import_and_pure_operations_have_no_io_process_socket_or_capture(self):
        source = Path(profile.__file__).read_text()
        compiled = compile(source, profile.__file__, "exec")
        namespace = {"__name__": "scripts.carla._profile_pure_probe", "__package__": "scripts.carla"}
        with mock.patch("builtins.open", side_effect=AssertionError("file I/O")), \
                mock.patch.object(os, "open", side_effect=AssertionError("fd I/O")), \
                mock.patch.object(Path, "open", side_effect=AssertionError("path I/O")), \
                mock.patch.object(socket, "socket", side_effect=AssertionError("socket")), \
                mock.patch.object(subprocess, "Popen", side_effect=AssertionError("process")):
            exec(compiled, namespace)
            importlib.reload(profile)
            row = candidate_row()
            self.assertEqual("PARSED_ONLY", row["status"])
            self.assertEqual(self.evidence,
                             profile.validate_evidence(profile.CANDIDATE_PROFILE, self.data, ID))
        self.assertNotIn("scripts.carla.inventory_private_ubt_metadata", sys.modules)
        self.assertNotIn("scripts.carla.run_isolated_baseline", sys.modules)
        self.assertNotIn("scripts.carla.isolated_build_task", sys.modules)
        self.assertFalse(any(name in namespace for name in ("main", "capture", "execute")))
