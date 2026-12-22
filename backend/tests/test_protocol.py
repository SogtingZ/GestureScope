from __future__ import annotations

import json

import pytest

from gesture_scope.protocol import (
    DecodedFrame,
    ParseIssue,
    StreamDecoder,
    crc16_ccitt_false,
    decode_line,
    encode_frame,
)
from gesture_scope.semantics import (
    ACTION_CODES,
    FIRMWARE_CODES,
    RAW_GESTURES,
    decode_touch,
    enrich_frame,
)


def test_crc_known_vector():
    assert crc16_ccitt_false(b"123456789") == 0x29B1


def test_encode_is_deterministic_and_signed():
    payload = {"type": "hello", "v": 1, "protocol": "mgc.telemetry/1"}
    first = encode_frame(payload)
    second = encode_frame(dict(reversed(list(payload.items()))))
    assert first == second
    assert first.startswith(b"@MGC1 ")
    decoded = decode_line(first[:-1])
    assert isinstance(decoded, DecodedFrame)
    assert decoded.payload == payload


def test_stream_decoder_handles_partial_and_coalesced_reads():
    a = encode_frame({"v": 1, "type": "heartbeat", "seq": 1})
    b = encode_frame({"v": 1, "type": "sample", "seq": 2})
    stream = a + b
    decoder = StreamDecoder()
    # Explicit arbitrary chunks including a split in the middle of a UTF-8/general frame.
    output = []
    for index in range(0, len(stream), 3):
        output.extend(decoder.feed(stream[index : index + 3]))
    assert [x.payload["seq"] for x in output if isinstance(x, DecodedFrame)] == [1, 2]
    assert decoder.buffered_bytes == 0


def test_crc_mismatch_and_foreign_text_are_issues():
    good = encode_frame({"v": 1, "type": "heartbeat", "seq": 1}).rstrip(b"\n")
    corrupt = good[:6] + (b"0" if good[6:7] != b"0" else b"1") + good[7:]
    issue = decode_line(corrupt)
    assert isinstance(issue, ParseIssue) and issue.code == "crc_mismatch"
    issue = decode_line("[debug] raw=0 X=0 Y=0 Z=0")
    assert isinstance(issue, ParseIssue) and issue.code == "foreign_text"


def test_invalid_json_and_non_object_after_valid_crc():
    prefix = b"@MGC1 "
    body = b"{not json"
    line = prefix + f"{crc16_ccitt_false(body):04X} ".encode() + body
    issue = decode_line(line)
    assert isinstance(issue, ParseIssue) and issue.code == "invalid_json"
    body = b"[1,2,3]"
    issue = decode_line(prefix + f"{crc16_ccitt_false(body):04X} ".encode() + body)
    assert isinstance(issue, ParseIssue) and issue.code == "non_object_json"


def test_invalid_utf8_version_and_oversized_buffer():
    issue = decode_line(b"\xff\xfe")
    assert isinstance(issue, ParseIssue) and issue.code == "invalid_utf8"
    issue = decode_line(encode_frame({"v": 2, "type": "sample"}).rstrip())
    assert isinstance(issue, ParseIssue) and issue.code == "unsupported_version"
    decoder = StreamDecoder(max_line_bytes=100)
    issues = decoder.feed(b"x" * 130)
    assert issues and isinstance(issues[0], ParseIssue) and issues[0].code == "line_too_long"
    assert decoder.buffered_bytes == 0
    # A long complete line is dropped and the next valid line still decodes.
    more = decoder.feed(b"\n" + encode_frame({"v": 1, "type": "heartbeat"}))
    assert any(isinstance(item, DecodedFrame) for item in more)


def test_raw_namespace_is_distinct_from_firmware_and_action_namespaces():
    assert RAW_GESTURES[5]["id"] == "flick_ud"
    assert FIRMWARE_CODES[5]["id"] == "circle_cw"
    assert ACTION_CODES[5]["id"] == "scroll_down"
    assert RAW_GESTURES[1]["kind"] == "rejected"
    assert len(FIRMWARE_CODES) == 9
    assert set(ACTION_CODES) == set(range(17))
    assert [ACTION_CODES[i]["id"] for i in range(13,17)] == [
        "volume_up", "volume_down", "brightness_up", "brightness_down"
    ]
    assert ACTION_CODES[8]["id"] == "double_click"


def test_touch_bits_are_not_collapsed():
    decoded = decode_touch((1 << 0) | (1 << 9) | (1 << 14))
    assert {item["id"] for item in decoded["active"]} == {"touch_down", "tap_center", "double_tap_center"}
    assert decoded["families"] == {"touch": True, "tap": True, "double_tap": True}
    assert decode_touch(0)["active"] == []


def test_invalid_flag_wins_even_when_coordinates_are_numeric_and_zero():
    payload = {
        "v": 1,
        "type": "sample",
        "position_valid": False,
        "xyz": [0, 0, 0],
        "library_xyz": [0, 0, 0],
        "gesture_code": 0,
        "touch_raw": 0,
    }
    semantics = enrich_frame(payload)["semantics"]
    assert semantics["position"] == {"valid": False, "x": None, "y": None, "z": None, "label": "位置无效（不绘制原点）"}


def test_valid_zero_is_preserved_and_policy_mirror_marked():
    payload = {
        "v": 1,
        "type": "event",
        "position_valid": True,
        "xyz": [0, 0, 0],
        "gesture_code": 12,
        "touch_raw": 0,
        "policy": {"decision": "recognized", "action_code": 1, "reason": "mapped"},
    }
    semantics = enrich_frame(payload)["semantics"]
    assert semantics["position"]["valid"] is True
    assert (semantics["position"]["x"], semantics["position"]["y"], semantics["position"]["z"]) == (0, 0, 0)
    assert semantics["raw_gesture"]["known"] is False
    assert semantics["policy"]["would_execute"] is True
    assert semantics["policy"]["mirror_only"] is True

