"""Portable exports with unambiguous units and spreadsheet-safe text cells."""

from __future__ import annotations

import csv
import gzip
import io
import json
from typing import Any

from .analytics import summarize_records, summarize_trials


def export_jsonl_gz(session: dict[str, Any], records: list[dict[str, Any]]) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as handle:
        header = {
            "record": "export_header",
            "export_format": "gesture-scope-export/1",
            "exported_at": session.get("ended_at") or session.get("started_at"),
            "session": {
                key: session.get(key)
                for key in (
                    "id",
                    "started_at",
                    "ended_at",
                    "source",
                    "is_simulated",
                    "scenario",
                    "port",
                    "status",
                    "protocol",
                    "firmware_version",
                    "build_id",
                )
            },
            "note": "XYZ 为未标定传感器原始计数；position_valid=false 时 xyz 为 null。策略镜像不代表真实 HID 或目标软件结果。",
        }
        handle.write((json.dumps(header, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
        for record in records:
            handle.write((json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    return buffer.getvalue()


def _safe_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def export_summary_csv(session: dict[str, Any], records: list[dict[str, Any]], trials: list[dict[str, Any]]) -> bytes:
    summary = summarize_records(records)
    trial_summary = summarize_trials(trials, records)
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(["section", "key", "value", "unit_or_note"])
    writer.writerow(["session", "session_id", _safe_text(session.get("id")), "会话标识"])
    writer.writerow(["session", "source", _safe_text(session.get("source")), "serial=真实串口；simulator=模拟源"])
    writer.writerow(["session", "is_simulated", session.get("is_simulated"), "必须结合此列解释数据"])
    writer.writerow(["session", "scenario", _safe_text(session.get("scenario")), "模拟场景，真实会话为空"])
    writer.writerow(["session", "started_at_utc", _safe_text(session.get("started_at")), "UTC ISO 时间"])
    writer.writerow(["session", "firmware_build_id", _safe_text(session.get("build_id")), "板卡自报构建"])
    for key, value in summary.items():
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        writer.writerow(["summary", key, _safe_text(value), ""])
    for key, value in trial_summary["gesture_metrics"].items():
        writer.writerow(["gesture_metrics", key, value, "比例 0–1" if key.endswith("_rate") else "次"])
    writer.writerow([])
    writer.writerow(
        [
            "trial_id",
            "status",
            "expected",
            "expected_label",
            "start_host_ms",
            "end_host_ms",
            "outcome",
            "outcome_label",
            "matching_events",
            "observed_classes",
            "observed_offset_ms",
            "position_valid_ratio",
            "material",
            "thickness_mm",
            "hand",
            "distance_cm",
            "region",
            "hid_result_manual",
            "notes",
            "revision",
        ]
    )
    for trial in trial_summary["trials"]:
        analysis = trial["analysis"]
        writer.writerow(
            [
                trial.get("id"),
                trial.get("status"),
                trial.get("expected"),
                _safe_text(trial.get("expected_label")),
                trial.get("start_ms"),
                trial.get("end_ms"),
                analysis.get("outcome"),
                _safe_text(analysis.get("outcome_label")),
                analysis.get("matching_events"),
                ",".join(analysis.get("observed_classes") or []),
                analysis.get("observed_offset_ms"),
                analysis.get("position_valid_ratio"),
                _safe_text(trial.get("material")),
                trial.get("thickness_mm"),
                _safe_text(trial.get("hand")),
                trial.get("distance_cm"),
                _safe_text(trial.get("region")),
                _safe_text(trial.get("hid_result")),
                _safe_text(trial.get("notes")),
                trial.get("revision"),
            ]
        )
    return out.getvalue().encode("utf-8-sig")

