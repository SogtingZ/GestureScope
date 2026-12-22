import json
import math
from pathlib import Path
import shutil
import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient

from gesture_scope.app import create_app
from gesture_scope.protocol import decode_line, encode_frame
from gesture_scope.service import ScopeService
from gesture_scope.trajectory import Trajectory
from gesture_scope.analytics import ReadOnlyAnalysis, summarize_records
from gesture_scope.ai_service import AgentService
from gesture_scope.storage import Storage


@pytest.mark.skipif(not shutil.which("g++"),reason="host C++ compiler required")
def test_cpp_driver_and_protocol(tmp_path):
    root=Path(__file__).resolve().parents[2]
    host=root/"tools"/"firmware_host_check"
    sketch=root/"firmware"/"GestureScopeTelemetry"
    exe=tmp_path/"driver.exe"
    subprocess.run(["g++","-std=c++17",f"-I{host}",f"-I{sketch}",host/"check_translation_unit.cpp",
                    *sketch.glob("*.cpp"),"-o",exe],check=True)
    rows=[decode_line(r).payload for r in subprocess.check_output([exe]).splitlines()]
    assert rows[0]["config"]["approach_enabled"] and rows[0]["config"]["gestures_enabled"]
    assert "approach_on" in rows[-2]["init_ok"]
    assert rows[0]["config"]["profile"]=="diagnostic_no_hid"
    samples=[r for r in rows if r["type"]=="sample"]
    events=[r for r in rows if r["type"]=="event"]
    assert samples[0]["gesture_word"]==2**31
    assert events[0]["gesture_code"]==2 and events[0]["xyz"]==[0xa65a,0x5312,0xa6b]
    assert events[0]["policy"]["mirror_only"]
    assert samples[2]["xyz"]==[0,20,30]
    assert events[1]["gesture_id"]=="approach"
    assert events[2]["gesture_code"]==3 and events[2]["xyz"] is None
    assert rows[-1]["short_reads"]==1
    assert rows[-2]["init_step"]=="calibrate"
    assert events[0]["policy"]["reason"]=="missing_path"
    assert samples[-1]["sd"]==[10,-20,30,40,50]
    assert samples[-1]["xyz"]==[20000,20000,20000]
    assert samples[-1]["filtered_xyz"] is not None


@pytest.mark.asyncio
async def test_stale_heartbeat_and_reboot(tmp_path):
    s=ScopeService(tmp_path)
    s._begin_session(source="serial",is_simulated=False,port="test")
    s._state["windows_port"]["status"]="open"
    async def send(**values):
        await s._feed_bytes(encode_frame({"v":1,**values}),from_serial=True)
    await send(type="heartbeat",phase="init_failed",init_step="i2c_scan",init_status="failed",boot_id="a")
    assert s.public_state()["firmware"]["failed_steps"]
    await send(type="sample",seq=0,position_valid=True,xyz=[0,0,0],boot_id="b")
    assert not s.public_state()["firmware"]["failed_steps"]
    s._session_t0-=5
    assert s.public_state()["link"]["status"]=="stalled"
    await send(type="heartbeat",phase="running",boot_id="b")
    assert s.public_state()["link"]["status"]=="no_samples"
    assert "NO_SENSOR_SAMPLES" in {f["id"] for f in s.current_findings()}
    await send(type="sample",seq=1,position_valid=True,xyz=[1,2,3],boot_id="b")
    assert s.public_state()["link"]["status"]=="streaming"
    await s.shutdown()


@pytest.mark.parametrize("sign,expected",[(1,"circle_ccw"),(-1,"circle_cw")])
def test_trajectory(sign,expected):
    tracker=Trajectory()
    results=[]
    for i in range(25):
        theta=sign*i*math.pi/12
        f=dict(type="sample",seq=i,position_valid=True,xyz=[30000+8000*math.cos(theta),30000+8000*math.sin(theta),1000])
        hint=tracker.observe(f,i*50)
        if hint:
            results.append(hint["class"])
    assert expected in results


def test_swipe_hint_separate_and_invalid_breaks_track():
    tracker=Trajectory()
    records=[]
    for i in range(12):
        frame=dict(type="sample",seq=i,position_valid=i!=4,xyz=[i*3000,100,0])
        hint=tracker.observe(frame,i*50)
        records.append(dict(record="frame",frame=frame,host_ms=i*50,trajectory=hint))
    hints=[r["trajectory"] for r in records if r["trajectory"]]
    assert len(hints)==1 and hints[0]["class"]=="flick_lr" and hints[0]["start_seq"]==5
    assert summarize_records(records)["event_frames"]==0
    result=ReadOnlyAnalysis(records,[],{}).dispatch("query_samples",{"start_ms":200,"end_ms":300})
    assert result["total"]==3 and result["samples"][0]["xyz"] is None


def test_editor_and_export(tmp_path):
    root=tmp_path/"Example"
    root.mkdir()
    source=root/"Example.ino"
    source.write_bytes(b"// v1\r\n")
    with TestClient(create_app(data_dir=tmp_path/"data")) as c:
        c.headers["X-Scope-Token"]=c.get("/api/bootstrap").json()["token"]
        assert c.post("/api/firmware/sketch",json={"path":str(root)}).is_success
        params={"directory":str(root),"name":source.name}
        doc=c.get("/api/firmware/file",params=params).json()
        assert c.get("/api/firmware/file",params={**params,"name":"../Example/Example.ino"}).status_code==400
        update={**params,"sha":doc["sha"],"content":"// v2\n"}
        assert c.put("/api/firmware/file",json=update).is_success
        assert source.read_bytes()==b"// v2\r\n"
        assert (tmp_path/"data"/"source_backups"/(doc["sha"]+".bak")).read_bytes()==b"// v1\r\n"
        assert c.put("/api/firmware/file",json=update).status_code==409
        sid=c.post("/api/simulator/start",json={"scenario":"healthy"}).json()["session"]["id"]
        base="/api/sessions/"+sid
        c.post(base+"/trials",json=dict(start_ms=0,end_ms=100,expected="flick_lr",notes="private-note"))
        c.post("/api/disconnect")
        for name in ["report.md","log.md"]:
            result=c.get(base+"/export/"+name)
            assert "模拟数据" in result.text and "没有产生事件" in result.text and "private-note" not in result.text


@pytest.mark.asyncio
async def test_small_model_fallback(tmp_path):
    db=Storage(tmp_path)
    session=db.create_session(source="simulator",is_simulated=True,scenario="healthy",protocol="mgc.telemetry/1")
    def provider(request):
        data=json.loads(request.content)
        if "tools" in data:
            return httpx.Response(400,text="tools unsupported")
        assert "trajectory_hints" in data["messages"][-1]["content"]
        return httpx.Response(200,json={"choices":[{"message":{"content":"无标注，无法计算。"}}]})
    agent=AgentService(db,transport=httpx.MockTransport(provider))
    response=await agent.chat(session=session,records=[],trials=[],message="总结",consent=True,base_url="http://localhost",model="offline")
    assert response["message"]["content"]=="无标注，无法计算。"
