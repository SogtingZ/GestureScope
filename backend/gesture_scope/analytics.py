"""Deterministic summaries, trial scoring, and read-only AI analysis tools."""

from __future__ import annotations

from collections import Counter
from statistics import median
from typing import Any, Iterable

from .semantics import EXPECTED_OPTIONS, expected_signature, matches_expected

OUTCOME_LABELS = {
    "correct": "正确识别",
    "correct_idle": "空闲无误触发",
    "misclassified": "识别成其他事件",
    "rejected": "未通过确认",
    "no_event": "没有产生事件",
    "duplicate": "一次尝试多次触发",
    "false_trigger": "空闲时误触发",
    "pending": "试验进行中",
    "voided": "已作废",
}

_EXPECTED_LABELS = {item["id"]: item["label"] for item in EXPECTED_OPTIONS}


def frame_of(record: dict[str, Any]) -> dict[str, Any] | None:
    if record.get("record") == "frame" and isinstance(record.get("frame"), dict):
        return record["frame"]
    return None


def _touch_family(mask: int) -> str | None:
    if mask & 0x03E0:
        return "tap"
    if mask & 0x7C00:
        return "double_tap"
    if mask & 0x001F:
        return "touch"
    return None


def summarize_records(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = list(records)
    typed = [(r, frame_of(r)) for r in rows]
    typed = [(r, f) for r, f in typed if f is not None]
    samples = [(r, f) for r, f in typed if f.get("type") == "sample"]
    events = [(r, f) for r, f in typed if f.get("type") == "event"]
    stats = [(r, f) for r, f in typed if f.get("type") == "stats"]
    errors = [r for r in rows if r.get("record") == "error"]
    valid_pos = [
        f
        for _, f in samples
        if f.get("position_valid") is True and isinstance(f.get("xyz"), (list, tuple)) and len(f["xyz"]) == 3
    ]
    raw_gestures: Counter[str] = Counter()
    event_classes: Counter[str] = Counter()
    policy_decisions: Counter[str] = Counter()
    for _, f in events:
        code = int(f.get("gesture_code") or 0)
        if code:
            raw_gestures[f"raw_{code}"] += 1
        observed = expected_signature("tap", f)
        if observed:
            event_classes[observed] += 1
        policy = f.get("policy") if isinstance(f.get("policy"), dict) else {}
        policy_decisions[str(policy.get("decision") or "unknown")] += 1
    boots = []
    for _, f in typed:
        boot = f.get("boot_id")
        if boot and (not boots or boots[-1] != boot):
            boots.append(boot)
    boot_changes = max(0, len(boots) - 1)
    # Number gaps only within a boot. Firmware resets seq on boot.
    gaps = 0
    previous: dict[str, int] = {}
    for _, f in samples:
        boot = str(f.get("boot_id") or "")
        seq = f.get("seq")
        if not isinstance(seq, int):
            continue
        if boot in previous and seq - previous[boot] > 1:
            gaps += seq - previous[boot] - 1
        previous[boot] = seq
    sample_times = [float(r.get("host_ms", 0)) for r, _ in samples if isinstance(r.get("host_ms"), (int, float))]
    rate = None
    median_interval = None
    if len(sample_times) >= 2:
        span = sample_times[-1] - sample_times[0]
        if span > 0:
            rate = round((len(sample_times) - 1) * 1000 / span, 2)
            intervals = [b - a for a, b in zip(sample_times, sample_times[1:]) if b >= a]
            median_interval = round(median(intervals), 2) if intervals else None
    first_host = next((r.get("host_ms") for r in rows if isinstance(r.get("host_ms"), (int, float))), None)
    last_host = next((r.get("host_ms") for r in reversed(rows) if isinstance(r.get("host_ms"), (int, float))), None)
    dropped = None
    for _, f in reversed(stats):
        value = f.get("tx_dropped", f.get("dropped"))
        if isinstance(value, (int, float)):
            dropped = int(value)
            break
    return {
        "records_total": len(rows),
        "valid_frames": len(typed),
        "sample_frames": len(samples),
        "event_frames": len(events),
        "stats_frames": len(stats),
        "decode_or_record_errors": len(errors),
        "position_valid_frames": len(valid_pos),
        "position_valid_ratio": round(len(valid_pos) / len(samples), 4) if samples else None,
        "arrival_rate_hz": rate,
        "median_arrival_interval_ms": median_interval,
        "sequence_gaps": gaps,
        "boot_changes": boot_changes,
        "raw_gesture_counts": dict(raw_gestures),
        "event_class_counts": dict(event_classes),
        "policy_decision_counts": dict(policy_decisions),
        "firmware_tx_dropped": dropped,
        "first_host_ms": first_host,
        "last_host_ms": last_host,
    }


def trial_result(trial: dict[str, Any], records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    expected = str(trial.get("expected") or "")
    status = str(trial.get("status") or "completed")
    if status == "voided":
        return {
            "outcome": "voided",
            "outcome_label": OUTCOME_LABELS["voided"],
            "events": [],
            "observed_classes": [],
            "matching_events": 0,
            "observed_offset_ms": None,
            "position_valid_ratio": None,
            "matching_label": _EXPECTED_LABELS.get(expected, expected),
        }
    if status == "active" or trial.get("end_ms") is None:
        return {
            "outcome": "pending",
            "outcome_label": OUTCOME_LABELS["pending"],
            "events": [],
            "observed_classes": [],
            "matching_events": 0,
            "observed_offset_ms": None,
            "position_valid_ratio": None,
            "matching_label": _EXPECTED_LABELS.get(expected, expected),
        }
    start = float(trial["start_ms"])
    end = float(trial["end_ms"])
    window = [r for r in records if isinstance(r.get("host_ms"), (int, float)) and start <= float(r["host_ms"]) <= end]
    typed = [(r, frame_of(r)) for r in window]
    typed = [(r, f) for r, f in typed if f is not None]
    samples = [(r, f) for r, f in typed if f.get("type") == "sample"]
    events = [(r, f) for r, f in typed if f.get("type") == "event"]
    observed_events: list[dict[str, Any]] = []
    classes: list[str] = []
    for record, frame in events:
        observed = expected_signature("tap", frame)
        if observed is None:
            continue
        classes.append(observed)
        policy = frame.get("policy") if isinstance(frame.get("policy"), dict) else {}
        observed_events.append(
            {
                "seq": frame.get("seq"),
                "host_ms": record.get("host_ms"),
                "offset_ms": round(float(record.get("host_ms", start)) - start, 1),
                "observed_class": observed,
                "gesture_code": frame.get("gesture_code"),
                "touch_raw": frame.get("touch_raw"),
                "policy_decision": policy.get("decision"),
            }
        )
    # Proximity and the contact preceding a tap are not extra commands.
    context = {"approach", "touch"} - {expected}
    if expected == "idle":
        context = set()
    # Keep the chip class in the event log without crediting an unverified candidate.
    candidates = {"quality_blocked", "chip_only", "path_candidate"}
    scored = [e for e in observed_events if e["observed_class"] not in context and e["policy_decision"] not in candidates]
    matching = [e for e in scored if matches_expected(expected, e["observed_class"])]
    non_garbage = [e for e in scored if e["observed_class"] != "garbage"]
    if expected == "idle":
        outcome = "correct_idle" if not non_garbage else "false_trigger"
    elif matching:
        outcome = "duplicate" if len(matching)>1 else "misclassified" if len(non_garbage)>1 else "correct"
    elif non_garbage:
        outcome = "misclassified"
    elif any(e["observed_class"] == "garbage" or e["policy_decision"] in candidates for e in observed_events):
        outcome = "rejected"
    else:
        outcome = "no_event"
    valid = [f for _, f in samples if f.get("position_valid") is True]
    valid_ratio = round(len(valid) / len(samples), 4) if samples else None
    reference_event = matching[0] if matching else (non_garbage[0] if non_garbage else (observed_events[0] if observed_events else None))
    return {
        "outcome": outcome,
        "outcome_label": OUTCOME_LABELS[outcome],
        "events": observed_events,
        "observed_classes": classes,
        "matching_events": len(matching),
        "observed_offset_ms": reference_event["offset_ms"] if reference_event else None,
        "position_valid_ratio": valid_ratio,
        "matching_label": _EXPECTED_LABELS.get(expected, expected),
        "note": "observed_offset_ms 是事件到达主机相对试验窗口起点的偏移，不是传感器内部处理延迟。",
    }


def enrich_trial(trial: dict[str, Any], records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    result = dict(trial)
    result["expected_label"] = _EXPECTED_LABELS.get(str(trial.get("expected")), str(trial.get("expected")))
    result["analysis"] = trial_result(trial, records)
    return result


def summarize_trials(trials: Iterable[dict[str, Any]], records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = list(records)
    enriched = [enrich_trial(t, rows) for t in trials]
    completed = [t for t in enriched if t["status"] == "completed"]
    outcomes: Counter[str] = Counter(t["analysis"]["outcome"] for t in completed)
    by_expected: Counter[str] = Counter(t["expected"] for t in completed)
    correct_like = outcomes["correct"] + outcomes["correct_idle"]
    attempts = [t for t in completed if t["expected"] != "idle"]
    detected = [t for t in attempts if t["analysis"]["outcome"] not in ("no_event","rejected")]
    correct = outcomes["correct"]
    return {
        "gesture_metrics": {
            "attempts":len(attempts), "detected":len(detected), "correct":correct,
            "detection_rate":round(len(detected)/len(attempts),4) if attempts else None,
            "classification_rate":round(correct/len(detected),4) if detected else None,
            "success_rate":round(correct/len(attempts),4) if attempts else None,
            "idle":len(completed)-len(attempts),"false_triggers":outcomes["false_trigger"],
            "hid_checked":sum(t.get("hid_result") in ("目视生效","目视未生效","方向或动作错误") for t in attempts),
            "hid_ok":sum(t.get("hid_result")=="目视生效" for t in attempts)
        },
        "total": len(enriched),
        "completed": len(completed),
        "active": sum(1 for t in enriched if t["status"] == "active"),
        "voided": sum(1 for t in enriched if t["status"] == "voided"),
        "outcomes": dict(outcomes),
        "by_expected": dict(by_expected),
        "outcomes_by_expected": {k:dict(Counter(t["analysis"]["outcome"] for t in completed if t["expected"]==k)) for k in by_expected},
        "correct_like": correct_like,
        "correct_rate": round(correct_like / len(completed), 4) if completed else None,
        "trials": enriched,
        "definition": "手势指标排除空闲、进行中和作废试验。检出指存在可分类事件，正确要求仅有一次匹配且无异类指令。接近与普通接触仅在对应试验或空闲时计入。拦截事件仍可被识别，电脑响应需单独核对。",
    }


class ReadOnlyAnalysis:
    """Bounded query surface exposed to the optional model as read-only tools."""

    def __init__(self, records: list[dict[str, Any]], trials: list[dict[str, Any]], session: dict[str, Any]):
        self.records = records
        self.trials = trials
        self.session = session
        self.start_ms = float(records[0].get("host_ms", 0)) if records else 0.0
        self.end_ms = float(records[-1].get("host_ms", 0)) if records else self.start_ms

    def dispatch(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "get_session_summary": self.get_session_summary,
            "get_state_timeline": self.get_state_timeline,
            "get_rule_findings": self.get_rule_findings,
            "query_events": self.query_events,
            "query_samples": self.query_samples,
            "get_trial_stats": self.get_trial_stats,
            "compare_windows": self.compare_windows,
            "get_config_and_build": self.get_config_and_build,
        }
        if name not in allowed:
            return {"error": f"unknown read-only tool: {name}"}
        try:
            return allowed[name](**arguments)
        except (TypeError, ValueError) as exc:
            return {"error": f"invalid arguments: {exc}"}

    def _bounds(self, start_ms: Any = None, end_ms: Any = None) -> tuple[float, float]:
        start = self.start_ms if start_ms is None else max(self.start_ms, float(start_ms))
        end = self.end_ms if end_ms is None else min(self.end_ms, float(end_ms))
        if end < start:
            raise ValueError("end_ms must not be earlier than start_ms")
        return start, end

    def _window(self, start_ms: float, end_ms: float) -> list[dict[str, Any]]:
        return [r for r in self.records if isinstance(r.get("host_ms"), (int, float)) and start_ms <= float(r["host_ms"]) <= end_ms]

    def get_session_summary(self, start_ms: Any = None, end_ms: Any = None) -> dict[str, Any]:
        start, end = self._bounds(start_ms, end_ms)
        summary = summarize_records(self._window(start, end))
        return {
            "session_id": self.session.get("id"),
            "source": self.session.get("source"),
            "is_simulated": self.session.get("is_simulated"),
            "started_at": self.session.get("started_at"),
            "window": {"start_ms": start, "end_ms": end},
            "summary": summary,
        }

    def get_state_timeline(self, limit: int = 80) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        previous = None
        for record in self._window(self.start_ms, self.end_ms):
            frame = frame_of(record)
            if not frame:
                continue
            kind = frame.get("type")
            state: dict[str, Any] | None = None
            if kind == "hello":
                state = {"event": "hello", "build_id": frame.get("build_id"), "boot_id": frame.get("boot_id")}
            elif kind == "init":
                state = {"event": "init", "step": frame.get("step"), "status": frame.get("status"), "attempt": frame.get("attempt")}
            elif kind == "sample":
                valid = frame.get("position_valid") is True
                if previous is None or previous.get("valid") != valid or previous.get("boot_id") != frame.get("boot_id"):
                    state = {"event": "position_validity_changed", "valid": valid, "seq": frame.get("seq")}
            if state is not None:
                item = {"host_ms": record.get("host_ms"), **state}
                items.append(item)
                if kind == "sample":
                    previous = {"valid": frame.get("position_valid") is True, "boot_id": frame.get("boot_id")}
        return {"total_transitions": len(items), "items": items[: max(1, min(int(limit), 300))]}

    def get_rule_findings(self) -> dict[str, Any]:
        from .diagnostics import diagnose_records

        return {"findings": diagnose_records(self._window(self.start_ms, self.end_ms))}

    def query_samples(self, start_ms=None, end_ms=None):
        rows = [r for r in self._window(*self._bounds(start_ms,end_ms)) if (frame_of(r) or {}).get("type")=="sample"]
        return {"total":len(rows), "samples":[{"host_ms":r["host_ms"],"seq":f.get("seq"),"boot_id":f.get("boot_id"),
                "xyz":f.get("xyz") if f.get("position_valid") else None, "gesture":f.get("gesture_code"),
                "in_progress":bool((f.get("gesture_word") or 0)&0x80000000),"mask":f.get("output_mask")}
                for r in rows[:80] if (f:=frame_of(r))]}

    def query_events(self, start_ms: Any = None, end_ms: Any = None, event_class: str | None = None, limit: int = 50) -> dict[str, Any]:
        start, end = self._bounds(start_ms, end_ms)
        rows = []
        for record in self._window(start, end):
            frame = frame_of(record)
            if not frame or frame.get("type") != "event":
                continue
            cls = expected_signature("tap", frame)
            if event_class and cls != event_class:
                continue
            policy = frame.get("policy") if isinstance(frame.get("policy"), dict) else {}
            rows.append(
                {
                    "seq": frame.get("seq"),
                    "host_ms": record.get("host_ms"),
                    "gesture_code": frame.get("gesture_code"),
                    "touch_raw": frame.get("touch_raw"),
                    "class": cls,
                    "position_valid": frame.get("position_valid") is True,
                    "policy_decision": policy.get("decision"),
                    "policy_action_code": policy.get("action_code"),
                    "reason":policy.get("reason"), "mirror_only":policy.get("mirror_only"),
                    "t_ms":frame.get("t_ms"), "decided_ms":frame.get("decided_ms"),
                    "xyz":frame.get("xyz") if frame.get("position_valid") else None,
                }
            )
        cap = max(1, min(int(limit), 200))
        return {"total_matching": len(rows), "returned": min(len(rows), cap), "events": rows[:cap], "window": {"start_ms": start, "end_ms": end}}

    def get_trial_stats(self) -> dict[str, Any]:
        summary = summarize_trials(self.trials, self.records)
        summary.pop("trials", None)
        return summary

    def compare_windows(self, first_start_ms: float, first_end_ms: float, second_start_ms: float, second_end_ms: float) -> dict[str, Any]:
        a0, a1 = self._bounds(first_start_ms, first_end_ms)
        b0, b1 = self._bounds(second_start_ms, second_end_ms)
        return {
            "first": {"window": [a0, a1], "summary": summarize_records(self._window(a0, a1))},
            "second": {"window": [b0, b1], "summary": summarize_records(self._window(b0, b1))},
        }

    def get_config_and_build(self) -> dict[str, Any]:
        frames = [(r, frame_of(r)) for r in self.records]
        frames = [(r, f) for r, f in frames if f is not None]
        hello = next((f for _, f in frames if f.get("type") == "hello"), None)
        boots = []
        for _, f in frames:
            boot = f.get("boot_id")
            if boot and (not boots or boots[-1] != boot):
                boots.append(boot)
        return {
            "session": {
                "id": self.session.get("id"),
                "source": self.session.get("source"),
                "is_simulated": self.session.get("is_simulated"),
                "scenario": self.session.get("scenario"),
            },
            "hello": hello or {},
            "boot_ids_in_order": boots,
        }


def build_rule_report(findings: list[dict[str, Any]]) -> str:
    if not findings:
        return "当前时间窗内没有触发确定性诊断规则。未触发规则不表示硬件或全部流程已经通过验收。"
    lines = []
    for finding in findings:
        lines.append(f"[{finding['severity']}] {finding['title']}：{finding['summary']}")
        for step in finding.get("next_steps", []):
            lines.append(f"  - {step}")
    return "\n".join(lines)

