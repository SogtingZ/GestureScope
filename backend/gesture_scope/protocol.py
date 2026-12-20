"""Versioned serial framing shared by the firmware simulator and host decoder."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any, Iterable

PROTOCOL_NAME = "mgc.telemetry/1"
PROTOCOL_VERSION = 1
PREFIX = "@MGC1"
MAX_LINE_BYTES = 16_384
CRC_RE = re.compile(r"^@MGC1 ([0-9A-Fa-f]{4}) (.*)$")


def crc16_ccitt_false(data: bytes, init: int = 0xFFFF) -> int:
    """CRC-16/CCITT-FALSE: polynomial 0x1021, no reflection, xorout 0."""
    crc = init
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def encode_frame(payload: dict[str, Any]) -> bytes:
    """Encode a payload as one wire line without altering the JSON after signing."""
    body = canonical_json(payload).encode("utf-8")
    return f"{PREFIX} {crc16_ccitt_false(body):04X} ".encode("ascii") + body + b"\n"


@dataclass(slots=True)
class DecodedFrame:
    payload: dict[str, Any]
    raw_line: str
    crc: int


@dataclass(slots=True)
class ParseIssue:
    code: str
    message: str
    raw_preview: str


def decode_line(line: bytes | str) -> DecodedFrame | ParseIssue:
    """Decode exactly one newline-free line into a signed JSON object."""
    raw_bytes = line.encode("utf-8") if isinstance(line, str) else bytes(line)
    if raw_bytes.endswith(b"\r"):
        raw_bytes = raw_bytes[:-1]
    if not raw_bytes:
        return ParseIssue("empty_line", "收到空行", "")
    if len(raw_bytes) > MAX_LINE_BYTES:
        return ParseIssue("line_too_long", "单行超过 16 KiB 上限", "")
    try:
        text = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return ParseIssue("invalid_utf8", "帧不是合法 UTF-8", raw_bytes[:80].hex())
    match = CRC_RE.match(text)
    if not match:
        if text.startswith(PREFIX):
            return ParseIssue("bad_frame_header", "帧头不符合 @MGC1 <4位CRC> <JSON> 格式", text[:120])
        return ParseIssue("foreign_text", "不是 Gesture Scope 遥测帧，可能为旧草图文本、乱码或波特率不符", text[:120])
    supplied_crc = int(match.group(1), 16)
    body_text = match.group(2)
    body_bytes = body_text.encode("utf-8")
    actual_crc = crc16_ccitt_false(body_bytes)
    if supplied_crc != actual_crc:
        return ParseIssue(
            "crc_mismatch",
            f"CRC 校验失败：帧内为 0x{supplied_crc:04X}，计算为 0x{actual_crc:04X}",
            text[:120],
        )
    try:
        payload = json.loads(body_text)
    except json.JSONDecodeError as exc:
        return ParseIssue("invalid_json", f"CRC 正确但 JSON 无法解析：{exc.msg}", text[:120])
    if not isinstance(payload, dict):
        return ParseIssue("non_object_json", "帧 JSON 顶层必须是对象", text[:120])
    if payload.get("v") != PROTOCOL_VERSION:
        return ParseIssue(
            "unsupported_version",
            f"不支持的协议版本 {payload.get('v')!r}，本程序只解析 v=1",
            text[:120],
        )
    if not isinstance(payload.get("type"), str) or not payload["type"]:
        return ParseIssue("missing_type", "帧缺少 type 字段", text[:120])
    return DecodedFrame(payload=payload, raw_line=text, crc=supplied_crc)


class StreamDecoder:
    """Incremental byte decoder resilient to partial and coalesced serial reads."""

    def __init__(self, max_line_bytes: int = MAX_LINE_BYTES) -> None:
        self.max_line_bytes = max_line_bytes
        self._buffer = bytearray()

    @property
    def buffered_bytes(self) -> int:
        return len(self._buffer)

    def feed(self, chunk: bytes | bytearray | memoryview) -> list[DecodedFrame | ParseIssue]:
        if not chunk:
            return []
        self._buffer.extend(chunk)
        output: list[DecodedFrame | ParseIssue] = []
        while True:
            newline = self._buffer.find(b"\n")
            if newline < 0:
                if len(self._buffer) > self.max_line_bytes:
                    preview = bytes(self._buffer[:80]).hex()
                    self._buffer.clear()
                    output.append(ParseIssue("line_too_long", "连续超过 16 KiB 未出现换行，已丢弃缓冲", preview))
                break
            line = bytes(self._buffer[:newline])
            del self._buffer[: newline + 1]
            if len(line) > self.max_line_bytes:
                output.append(ParseIssue("line_too_long", "单行超过 16 KiB 上限，已丢弃", ""))
                continue
            output.append(decode_line(line))
        return output

    def feed_lines(self, lines: Iterable[bytes | str]) -> list[DecodedFrame | ParseIssue]:
        output: list[DecodedFrame | ParseIssue] = []
        for line in lines:
            raw = line.encode("utf-8") if isinstance(line, str) else bytes(line)
            output.extend(self.feed(raw if raw.endswith(b"\n") else raw + b"\n"))
        return output

