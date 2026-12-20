import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from gesture_scope.app import create_app
from gesture_scope.diagnostics import diagnose_records
from gesture_scope.workbench import apply_edits


def test_code_agent_preview_and_preset_isolation(tmp_path):
    sent=[]
    def provider(req):
        sent.append(json.loads(req.content))
        data={"explanation":"调整双击窗口","edits":[{"old":"doubleMs = 380","new":"doubleMs = 410"}]}
        return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps(data)}}]})
    with TestClient(create_app(data_dir=tmp_path,ai_transport=httpx.MockTransport(provider))) as c:
        c.headers["X-Scope-Token"]=c.get("/api/bootstrap").json()["token"]
        for mode,num in [("ppt",1),("mouse",2),("position",0),("observe",0)]:
            directory=c.post("/api/firmware/preset/"+mode).json()["directory"]
            assert Path(directory).is_relative_to(tmp_path)
            params=dict(directory=directory,name="Tuning.h")
            doc=c.get("/api/firmware/file",params=params).json()
            assert f"positionOnly = {str(mode=='position').lower()};" in doc["content"]
            assert f"int mode = {num};" in doc["content"]
            assert f"#define GESTURE_SCOPE_HID {int(num!=0)}" in doc["content"]
        config=dict(base_url="http://localhost:11434/v1",model="test")
        assert c.post("/api/ai/config",json=config).is_success
        body=dict(**params,sha=doc["sha"],content=doc["content"],prompt="调整双击",**config)
        url="/api/firmware/propose"
        assert c.post(url,json=body).status_code==400 and not sent
        body["consent"]=True
        body["sha"]="stale"
        assert c.post(url,json=body).status_code==409 and not sent
        body["sha"]=doc["sha"]
        result=c.post(url,json=body).json()
        assert "doubleMs = 410" in result["diff"] and len(sent)==1
        assert "GestureScopeRuntime.cpp" not in str(sent)
        assert c.get("/api/firmware/file",params=params).json()==doc
        assert c.post("/api/firmware/preset/observe").json()["directory"]!=directory
        assert c.post(url,json=body).status_code==409


def test_change_guard():
    for edits in [[{"old":"a","new":"c"}],[{"old":"ab","new":"c"},{"old":"ba","new":"d"}]]:
        with pytest.raises(ValueError):
            apply_edits("aba",edits)


def test_late_connection_and_missing_position_field():
    def frame(**f):
        return dict(record="frame",frame=f,kind=f["type"],host_ms=100)
    flags=diagnose_records([frame(type="heartbeat",init_status="failed",init_step="calibrate",init_message="ack #2000")])
    assert any("ack #2000" in f["summary"] for f in flags)
    flags=diagnose_records([frame(type="sample",output_mask=2,position_valid=False)])
    assert any(f["id"]=="NO_XYZ_FIELD" for f in flags)
