from __future__ import annotations

import pytest

from gesture_scope.analytics import summarize_records, summarize_trials, trial_result
from gesture_scope.simulator import sample_payload


def rec(payload, host_ms):
    return {"record": "frame", "kind": payload["type"], "host_ms": host_ms, "frame": payload}


def trial(expected, start=0, end=1000, status="completed"):
    return {"id": f"t-{expected}-{start}", "session_id": "s", "expected": expected, "start_ms": start, "end_ms": end, "status": status}


def move_event(code=2, host=200, touch=0, boot="b1", seq=1):
    payload = sample_payload(boot_id=boot, seq=seq, t_ms=host, position_valid=True, xyz=(100, 200, 300), gesture_code=code, touch_raw=touch)
    payload["type"] = "event"
    return rec(payload, host)


def test_trial_scoring_distinguishes_all_event_outcomes():
    records = [move_event(2, 200), move_event(3, 1200), move_event(1, 2200), move_event(5, 3200), move_event(0, 4200, 0x0200)]
    assert trial_result(trial("flick_lr", 0, 1000), records)["outcome"] == "correct"
    assert trial_result(trial("flick_lr", 1000, 2000), records)["outcome"] == "misclassified"
    assert trial_result(trial("flick_lr", 2000, 3000), records)["outcome"] == "rejected"
    assert trial_result(trial("flick_rl", 5000, 6000), records)["outcome"] == "no_event"
    assert trial_result(trial("tap", 4000, 5000), records)["outcome"] == "correct"
    idle = trial_result(trial("idle", 3000, 4000), records)
    assert idle["outcome"] == "false_trigger"
    assert idle["observed_offset_ms"] == 200.0


def test_duplicate_in_idle_and_pending_voided_rules():
    records = [move_event(2, 200), move_event(2, 400), move_event(0, 600, 0x0200)]
    assert trial_result(trial("flick_lr", 0, 1000), records)["outcome"] == "duplicate"
    assert trial_result(trial("idle", 0, 1000), records)["outcome"] == "false_trigger"
    assert trial_result(trial("flick_lr", 0, None, "active"), records)["outcome"] == "pending"
    assert trial_result(trial("flick_lr", 0, 1000, "voided"), records)["outcome"] == "voided"
    # A click/tap must not count as harmless while idle.
    assert trial_result(trial("idle", 500, 700), records)["outcome"] == "false_trigger"


def test_trial_statistics_exclude_pending_and_voided_from_accuracy():
    records = [move_event(2, 200), move_event(3, 1200), move_event(0, 2200)]
    trials = [
        trial("flick_lr", 0, 1000),
        trial("circle_cw", 1000, 2000),
        trial("idle", 2000, 3000),
        trial("flick_lr", 0, None, "active"),
        trial("flick_lr", 0, 1000, "voided"),
    ]
    summary = summarize_trials(trials, records)
    assert summary["total"] == 5
    assert summary["completed"] == 3
    assert summary["active"] == 1 and summary["voided"] == 1
    assert summary["outcomes"] == {"correct": 1, "misclassified": 1, "correct_idle": 1}
    assert summary["correct_rate"] == pytest.approx(2 / 3, abs=1e-4)


def test_event_class_counts_do_not_collapse_touch_families():
    rows = [move_event(0, 100, 0x0200), move_event(0, 200, 0x0010), move_event(0, 300, 0x4000), move_event(1, 400)]
    summary = summarize_records(rows)
    assert summary["event_class_counts"] == {"tap": 1, "touch": 1, "double_tap": 1, "garbage": 1}
    assert summary["event_frames"] == 4


def test_summary_seq_gap_does_not_span_reboot():
    def s(seq, boot, host):
        return rec(sample_payload(boot_id=boot, seq=seq, t_ms=host, position_valid=True, xyz=(1, 2, 3)), host)
    rows = [s(10, "a", 0), s(11, "a", 50), s(0, "b", 500), s(1, "b", 550)]
    summary = summarize_records(rows)
    assert summary["boot_changes"] == 1
    assert summary["sequence_gaps"] == 0
    rows.append(s(4, "b", 600))
    assert summarize_records(rows)["sequence_gaps"] == 2

