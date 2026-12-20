from __future__ import annotations

import os
import time

import pytest
from fastapi.testclient import TestClient

from gesture_scope.app import create_app
from gesture_scope.protocol import encode_frame
from gesture_scope.simulator import hello_payload, init_payloads, sample_payload

pty = pytest.importorskip("pty")


def _wait(client, headers, predicate, timeout=4.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = client.get("/api/state", headers=headers).json()
        if predicate(last):
            return last
        time.sleep(0.04)
    raise AssertionError(f"serial condition not met: {last['state'] if last else None}")


@pytest.mark.skipif(os.name == "nt", reason="POSIX pseudo-terminal test; Windows COM requires hardware acceptance")
def test_real_pyserial_reader_through_pseudo_terminal_uses_same_pipeline(tmp_path):
    master, slave = pty.openpty()
    slave_path = os.ttyname(slave)
    try:
        with TestClient(create_app(data_dir=tmp_path)) as client:
            headers = {"X-Scope-Token": client.get("/api/bootstrap").json()["token"]}
            response = client.post("/api/serial/connect", json={"port": slave_path, "baud": 115200}, headers=headers)
            assert response.status_code == 200
            assert response.json()["session"]["is_simulated"] is False
            # Split a frame at arbitrary byte offsets to exercise StreamDecoder via a real serial read loop.
            hello = encode_frame(hello_payload("pty-boot", "serial-test"))
            os.write(master, hello[:9])
            time.sleep(0.04)
            os.write(master, hello[9:])
            for payload in init_payloads("pty-boot"):
                os.write(master, encode_frame(payload))
            for seq in range(4):
                frame = sample_payload(boot_id="pty-boot", seq=seq, t_ms=seq * 50, position_valid=True, xyz=(1000 + seq, 2000 + seq, 3000 + seq))
                os.write(master, encode_frame(frame))

            state = _wait(client, headers, lambda s: len(s["samples"]) >= 4)
            assert state["state"]["source"] == "serial"
            assert state["state"]["windows_port"]["status"] == "open"
            assert state["state"]["link"]["status"] == "streaming"
            assert state["state"]["firmware"]["build_id"] == "sim0000000000000"
            assert state["state"]["firmware"]["phase"] == "running"
            assert state["state"]["position"]["valid"] == 4
            assert state["samples"][0]["frame"]["xyz"] == [1000, 2000, 3000]
    finally:
        os.close(master)
        os.close(slave)

