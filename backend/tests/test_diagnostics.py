from __future__ import annotations

from gesture_scope.diagnostics import diagnose_connection, diagnose_records
from gesture_scope.simulator import hello_payload, init_payloads, sample_payload


def rec(payload, host_ms=0.0):
    return {"record": "frame", "kind": payload["type"], "host_ms": host_ms, "frame": payload}


def sample(seq, host_ms, *, valid=True, xyz=(100, 200, 300), boot="b1", **extra):
    return rec(sample_payload(boot_id=boot, seq=seq, t_ms=int(host_ms), position_valid=valid, xyz=xyz if valid else None, **extra), host_ms)


def ids(findings):
    return {finding["id"] for finding in findings}


def test_no_samples_produces_no_position_diagnosis():
    rows = [rec(hello_payload("b1", "x")), *[rec(p) for p in init_payloads("b1")]]
    findings = diagnose_records(rows)
    assert "POSITION_NEVER_VALID" not in ids(findings)
    assert findings == []


def test_invalid_zero_frames_are_never_treated_as_static_origin():
    rows = [sample(i, i * 50, valid=False) for i in range(20)]
    findings = diagnose_records(rows)
    assert "POSITION_NEVER_VALID" in ids(findings)
    assert "POSITION_STATIC" not in ids(findings)
    finding = next(f for f in findings if f["id"] == "POSITION_NEVER_VALID")
    assert "0 / 20" in str(finding["evidence"])


def test_static_valid_position_is_only_an_info_rule():
    rows = [sample(i, i * 50, xyz=(1234, 2345, 3456)) for i in range(10)]
    finding = next(f for f in diagnose_records(rows) if f["id"] == "POSITION_STATIC")
    assert finding["severity"] == "info"
    assert finding["evidence"][0]["value"] == [0, 0, 0]


def test_garbage_only_and_touch_only_are_distinct():
    valid_rows = [sample(i, i * 50) for i in range(5)]
    garbage = sample_payload(boot_id="b1", seq=5, t_ms=250, position_valid=True, xyz=(1, 2, 3), gesture_code=1)
    garbage["type"] = "event"
    findings = diagnose_records(valid_rows + [rec(garbage, 250)])
    assert "GARBAGE_ONLY" in ids(findings)
    assert "TOUCH_ONLY" not in ids(findings)
    touch = sample_payload(boot_id="b1", seq=6, t_ms=300, position_valid=True, xyz=(1, 2, 3), touch_raw=0x0010)
    touch["type"] = "event"
    findings = diagnose_records(valid_rows + [rec(touch, 300)])
    assert "TOUCH_ONLY" in ids(findings)
    assert "GARBAGE_ONLY" not in ids(findings)


def test_policy_blockers_are_reported_as_software_policy_evidence():
    rows = [sample(i, i * 50) for i in range(4)]
    for seq, decision, host in [(1, "cooldown_blocked", 220), (2, "same_state", 280)]:
        payload = sample_payload(boot_id="b1", seq=10 + seq, t_ms=host, position_valid=True, xyz=(1, 2, 3), gesture_code=2)
        payload.update(type="event", policy={"decision": decision, "action_code": 0})
        rows.append(rec(payload, host))
    findings = diagnose_records(rows)
    assert {"POLICY_COOLDOWN", "POLICY_SAME_STATE"} <= ids(findings)
    assert all("HID" in f["summary"] or "动作" in f["summary"] for f in findings if f["id"].startswith("POLICY"))


def test_sequence_gap_reboot_and_drop_are_distinct():
    rows = [sample(i, i * 50) for i in range(1, 8)]
    rows.append(sample(7, 500, boot="b2"))
    payload = sample_payload(boot_id="b2", seq=8, t_ms=550, position_valid=True, xyz=(1, 2, 3))
    payload.update({"type": "stats", "tx_dropped": 3})
    rows.append(rec(payload, 550))
    findings = diagnose_records(rows)
    assert "DEVICE_REBOOT" in ids(findings)
    assert "FIRMWARE_DROPPED_FRAMES" in ids(findings)
    # Same boot gap.
    rows = [sample(1, 50), sample(2, 100), sample(5, 150)]
    assert "SEQUENCE_GAPS" in ids(diagnose_records(rows))


def test_low_arrival_rate_uses_host_timestamps_and_reports_not_fatal():
    rows = [sample(i + 1, i * 125) for i in range(20)]
    finding = next(f for f in diagnose_records(rows) if f["id"] == "LOW_SAMPLE_RATE")
    assert finding["severity"] == "info"
    assert "不代表" not in finding["summary"] or "不能直接" in finding["summary"]
    assert any(e.get("value") == "20 帧/秒" for e in finding["evidence"])


def test_clipping_and_dsp_flags_are_reported():
    rows = [sample(i, i * 50, xyz=(i * 10, i * 20, i * 30), clipping=True) for i in range(1, 6)]
    payload = rows[-1]["frame"]
    rows.append(sample(7, 350, xyz=(70, 140, 210), dsp_running=False))
    found = ids(diagnose_records(rows))
    assert "SIGNAL_CLIPPING" in found
    assert "DSP_NOT_RUNNING" in found


def test_init_failure_is_traceable_to_step():
    rows = [rec(p) for p in init_payloads("b1", fail_i2c=True)]
    finding = next(f for f in diagnose_records(rows) if f["id"] == "I2C_OR_INIT_FAILURE")
    assert finding["severity"] == "critical"
    assert finding["evidence"][0]["value"] == "i2c_scan"


def test_connection_busy_does_not_infer_hardware_failure():
    state = {
        "source": "serial",
        "windows_port": {"port": "COM7", "status": "busy", "detail": "Access denied"},
        "link": {"valid_frames": 0, "errors": {}, "open_age_ms": 0},
        "firmware": {"failed_steps": []},
    }
    findings = diagnose_connection(state)
    assert [f["id"] for f in findings] == ["PORT_BUSY"]
    assert "COM7" in str(findings[0]["evidence"])


def test_low_quality_chip_labels_are_retained_but_never_count_as_success():
    from gesture_scope.analytics import trial_result
    from gesture_scope.semantics import enrich_frame, expected_signature
    rows = []
    for index, (raw, gid, reason, decision, label) in enumerate([
        (2, "blocked", "clipping", "quality_blocked", "flick_lr"),
        (1, "blocked", "clipping", "quality_blocked", "garbage"),
        (2, "flick_lr", "recovering", "quality_blocked", "flick_lr"),
        (2, "flick_lr", "missing_path", "chip_only", "flick_lr"),
        (1, "flick_lr", "garbage_path", "path_candidate", "flick_lr"),
    ]):
        f = sample_payload(boot_id="b1", seq=index, t_ms=index, position_valid=False, xyz=None,
                           gesture_code=raw, clipping=reason=="clipping")
        f.update(type="event",gesture_id=gid,policy={"decision":decision,"reason":reason,"action_code":0})
        assert expected_signature("",f)==label
        assert not enrich_frame(f)["semantics"]["policy"]["would_execute"]
        rows.append(rec(f,index))
    trial = trial_result(dict(expected="flick_lr",start_ms=0,end_ms=5),rows)
    assert trial["matching_events"]==0 and trial["outcome"]=="rejected"
    finding=next(x for x in diagnose_records(rows) if x["id"]=="QUALITY_BLOCKED")
    assert "削顶 2 次" in finding["summary"] and "恢复期 1 次" in finding["summary"]


def test_position_control_run_and_raw_rejection_report():
    from gesture_scope.reporting import render
    rows=[sample(i,50*i) for i in range(45)]
    assert "XYZ_WITHOUT_EVENTS" in ids(diagnose_records(rows))
    rows.append(rec(dict(type="heartbeat",boot_id="b1",position_only=True),2300))
    assert "XYZ_WITHOUT_EVENTS" not in ids(diagnose_records(rows))
    f=sample_payload(boot_id="b1",seq=46,t_ms=2350,position_valid=True,xyz=[32400,14000,22000],gesture_code=1)
    f.update(type="event",gesture_id="flick_lr",policy={"decision":"path_candidate","reason":"garbage_path","action_code":0})
    report=render(dict(is_simulated=True,id="demo",started_at="demo"),[rec(f,2350)],[],0)
    assert "原始码 1 占比 1/1" in report and "轨迹补判候选 1 条" in report
