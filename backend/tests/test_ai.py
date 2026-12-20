from __future__ import annotations

import json

import httpx
import pytest

from gesture_scope.ai_service import AgentService, AIUnavailable
from gesture_scope.storage import Storage


def fixture_storage(tmp_path):
    storage = Storage(tmp_path / "data")
    session = storage.create_session(source="simulator", is_simulated=True, scenario="invalid_position_zero", protocol="mgc.telemetry/1")
    records = [
        {
            "record": "frame",
            "kind": "sample",
            "host_ms": 100.0 + i * 50,
            "frame": {"v": 1, "type": "sample", "boot_id": "b1", "seq": i, "position_valid": False, "xyz": None, "library_xyz": [0, 0, 0], "gesture_code": 0, "touch_raw": 0},
        }
        for i in range(12)
    ]
    return storage, session, records


@pytest.mark.asyncio
async def test_agent_calls_read_only_tool_and_never_persists_or_leaks_key(tmp_path):
    storage, session, records = fixture_storage(tmp_path)
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append((request, body))
        if len(requests) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {"name": "get_session_summary", "arguments": "{}"},
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "观察到的证据\n位置有效帧为 0/12。"}}]})

    service = AgentService(storage, transport=httpx.MockTransport(handler))
    secret = "unit-test-placeholder-token"
    result = await service.chat(
        session=session,
        records=records,
        trials=[],
        message="为什么坐标全是零？",
        consent=True,
        base_url="https://example.invalid/v1",
        model="fake-model",
        api_key=secret,
    )
    assert len(requests) == 2
    assert result["tools_called"] == ["get_session_summary"]
    assert requests[0][0].headers["authorization"] == f"Bearer {secret}"
    tool_messages = [m for m in requests[1][1]["messages"] if m["role"] == "tool"]
    assert len(tool_messages) == 1
    tool_result = json.loads(tool_messages[0]["content"])
    assert tool_result["summary"]["position_valid_ratio"] == 0
    assert tool_result["summary"]["sample_frames"] == 12
    assert "C:\\Users" not in json.dumps(requests[1][1])

    saved_messages = storage.list_ai_messages(session["id"])
    assert [m["role"] for m in saved_messages] == ["user", "assistant"]
    assert secret not in json.dumps(saved_messages, ensure_ascii=False)
    assert secret not in json.dumps(storage.get_setting("ai_config", {}), ensure_ascii=False)
    assert secret not in json.dumps(result, ensure_ascii=False)
    # The evidence stores only structured summary, never HTTP headers.
    assert "authorization" not in json.dumps(saved_messages[1]["evidence"], ensure_ascii=False).lower()


@pytest.mark.asyncio
async def test_consent_key_validation_and_provider_errors(tmp_path):
    storage, session, records = fixture_storage(tmp_path)
    modes = {"status": 200}

    def handler(request: httpx.Request) -> httpx.Response:
        if modes["status"] == 429:
            return httpx.Response(429, json={"error": "slow down"})
        if modes["status"] == 500:
            return httpx.Response(500, text="provider down")
        if modes["status"] == 200:
            return httpx.Response(200, json={"choices": []})
        raise AssertionError

    service = AgentService(storage, transport=httpx.MockTransport(handler))
    base = dict(session=session, records=records, trials=[], message="为什么？", base_url="https://example.invalid/v1", model="fake")
    with pytest.raises(AIUnavailable) as exc:
        await service.chat(**base, consent=False, api_key="key")
    assert exc.value.code == "CONSENT_REQUIRED"
    with pytest.raises(AIUnavailable) as exc:
        await service.chat(**base, consent=True, api_key="")
    assert exc.value.code == "KEY_REQUIRED"
    modes["status"] = 429
    with pytest.raises(AIUnavailable) as exc:
        await service.chat(**base, consent=True, api_key="key")
    assert exc.value.code == "AI_RATE_LIMITED"
    modes["status"] = 500
    with pytest.raises(AIUnavailable) as exc:
        await service.chat(**base, consent=True, api_key="key")
    assert exc.value.code == "AI_PROVIDER_ERROR"
    modes["status"] = 200
    with pytest.raises(AIUnavailable) as exc:
        await service.chat(**base, consent=True, api_key="key")
    assert exc.value.code == "AI_MALFORMED_RESPONSE"
    assert storage.list_ai_messages(session["id"]) == []


def test_ai_config_validation_does_not_store_key(tmp_path):
    storage = Storage(tmp_path / "data")
    service = AgentService(storage)
    with pytest.raises(ValueError):
        service.save_config(base_url="file:///etc/passwd", model="x")
    saved = service.save_config(base_url="http://127.0.0.1:11434/v1/", model="local-model")
    assert saved["base_url"] == "http://127.0.0.1:11434/v1"
    assert "api_key" not in saved

