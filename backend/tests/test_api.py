from __future__ import annotations

import gzip
import io
import time

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from gesture_scope.app import create_app


def wait_for(client: TestClient, headers: dict[str, str], condition, timeout: float = 4.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = client.get("/api/state", headers=headers).json()
        if condition(last):
            return last
        time.sleep(0.05)
    raise AssertionError(f"condition not met; last state={last['state'] if last else None}")


def auth(client: TestClient) -> dict[str, str]:
    boot = client.get("/api/bootstrap")
    assert boot.status_code == 200
    return {"X-Scope-Token": boot.json()["token"]}


def test_local_token_is_required_and_bootstrap_is_safe(tmp_path):
    with TestClient(create_app(data_dir=tmp_path)) as client:
        assert client.get("/api/bootstrap").status_code == 200
        assert client.get("/api/bootstrap", headers={"host": "evil.example"}).status_code == 400
        assert client.get("/api/state").status_code == 401
        headers = auth(client)
        assert client.get("/api/state", headers=headers).status_code == 200
        assert client.post("/api/simulator/start", json={"scenario": "healthy"}).status_code == 401


def test_invalid_position_simulator_export_replay_and_trial_flow(tmp_path):
    with TestClient(create_app(data_dir=tmp_path)) as client:
        headers = auth(client)
        started = client.post("/api/simulator/start", json={"scenario": "invalid_position_zero"}, headers=headers)
        assert started.status_code == 200
        session_id = started.json()["session"]["id"]
        assert started.json()["session"]["is_simulated"] is True

        state = wait_for(client, headers, lambda s: len(s["samples"]) >= 8)
        assert state["state"]["position"]["status"] == "invalid"
        assert state["state"]["position"]["valid"] == 0
        for record in state["samples"]:
            frame = record["frame"]
            assert frame["position_valid"] is False
            assert frame["xyz"] is None
            assert frame["library_xyz"] == [0, 0, 0]
            assert record["semantics"]["position"]["valid"] is False
            assert record["semantics"]["position"]["x"] is None
        assert "POSITION_NEVER_VALID" in {finding["id"] for finding in state["findings"]}
        assert "POSITION_STATIC" not in {finding["id"] for finding in state["findings"]}

        # Create and finish a labelled trial, then edit it and verify revision history.
        created = client.post(
            f"/api/sessions/{session_id}/trials",
            headers=headers,
            json={"expected": "flick_lr", "material": "无遮挡", "distance_cm": 5, "notes": "test only"},
        )
        assert created.status_code == 200
        trial_id = created.json()["trial"]["id"]
        assert created.json()["trial"]["analysis"]["outcome"] == "pending"
        time.sleep(0.15)
        stopped = client.post(f"/api/trials/{trial_id}/stop", headers=headers)
        assert stopped.status_code == 200
        assert stopped.json()["trial"]["analysis"]["outcome"] == "no_event"
        revised = client.patch(f"/api/trials/{trial_id}", headers=headers, json={"expected": "idle", "notes": "=formula-safe"})
        assert revised.status_code == 200
        assert revised.json()["trial"]["revision"] == 2
        assert revised.json()["trial"]["analysis"]["outcome"] == "correct_idle"
        assert client.post(f"/api/trials/{trial_id}/stop", headers=headers).json()["trial"]["expected"] == "idle"

        # Save/close, then replay after the live in-memory deque is gone.
        ended = client.post("/api/disconnect", headers=headers)
        assert ended.status_code == 200
        assert ended.json()["state"]["source"] == "idle"
        sessions = client.get("/api/sessions", headers=headers).json()["sessions"]
        assert sessions[0]["id"] == session_id
        replay = client.get(f"/api/sessions/{session_id}/replay", headers=headers)
        assert replay.status_code == 200
        payload = replay.json()
        assert payload["session"]["is_simulated"] is True
        assert payload["summary"]["sample_frames"] >= 8
        assert len(payload["trials"]) == 1 and payload["trials"][0]["revision"] == 2

        raw_export = client.get(f"/api/sessions/{session_id}/export/jsonl", headers=headers)
        assert raw_export.status_code == 200
        lines = gzip.GzipFile(fileobj=io.BytesIO(raw_export.content)).read().decode("utf-8").splitlines()
        assert '"export_format":"gesture-scope-export/1"' in lines[0]
        assert any('"record":"frame"' in line for line in lines[1:])
        csv_export = client.get(f"/api/sessions/{session_id}/export/summary.csv", headers=headers)
        text = csv_export.content.decode("utf-8-sig")
        assert "is_simulated" in text and "correct_idle" in text
        assert "'=formula-safe" in text


def test_policy_and_corrupt_streams_are_exposed_as_findings(tmp_path):
    with TestClient(create_app(data_dir=tmp_path)) as client:
        headers = auth(client)
        assert client.post("/api/simulator/start", json={"scenario": "cooldown_demo"}, headers=headers).status_code == 200
        state = wait_for(client, headers, lambda s: len(s["events"]) >= 2, timeout=5)
        decisions = [record["semantics"]["policy"]["decision"] for record in state["events"]]
        assert "cooldown_blocked" in decisions
        assert "POLICY_COOLDOWN" in {f["id"] for f in state["findings"]}

        assert client.post("/api/simulator/start", json={"scenario": "corrupt_frames"}, headers=headers).status_code == 200
        state = wait_for(client, headers, lambda s: s["state"]["link"]["errors"].get("crc_mismatch", 0) >= 1, timeout=5)
        assert state["state"]["link"]["errors"]["foreign_text"] >= 1
        assert "FRAME_INTEGRITY_ERRORS" in {f["id"] for f in state["findings"]}


def test_init_failure_and_unknown_scenario_validation(tmp_path):
    with TestClient(create_app(data_dir=tmp_path)) as client:
        headers = auth(client)
        assert client.post("/api/simulator/start", json={"scenario": "does_not_exist"}, headers=headers).status_code == 400
        started = client.post("/api/simulator/start", json={"scenario": "init_i2c_fail"}, headers=headers)
        assert started.status_code == 200
        state = wait_for(client, headers, lambda s: len(s["state"]["firmware"]["failed_steps"]) >= 1)
        assert state["state"]["firmware"]["phase"] == "init_failed"
        assert "I2C_OR_INIT_FAILURE" in {f["id"] for f in state["findings"]}
        assert state["state"]["position"]["samples"] == 0


def test_websocket_requires_token_and_sends_snapshot(tmp_path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as client:
        headers = auth(client)
        token = headers["X-Scope-Token"]
        with client.websocket_connect(f"/ws?token={token}") as socket:
            snapshot = socket.receive_json()
            assert snapshot["type"] == "snapshot"
            assert snapshot["state"]["source"] == "idle"
            assert len(snapshot["scenarios"]) == 9
            assert "clipping_demo" in {s["id"] for s in snapshot["scenarios"]}
        with pytest.raises(WebSocketDisconnect) as closed:
            with client.websocket_connect("/ws?token=wrong") as socket:
                socket.receive_json()
        assert closed.value.code == 4401


def test_cloud_only_allows_own_forwarded_host(tmp_path, monkeypatch):
    monkeypatch.setenv("CODESPACES", "true")
    monkeypatch.setenv("CODESPACE_NAME", "scope-test")
    monkeypatch.setenv("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "app.github.dev")
    with TestClient(create_app(data_dir=tmp_path)) as client:
        for name, code in [("scope-test", 200), ("other", 400)]:
            host = name + "-8765.app.github.dev"
            assert client.get("/api/bootstrap", headers={"host": host}).status_code == code
