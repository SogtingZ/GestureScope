import shutil
import subprocess
from pathlib import Path

import pytest
from gesture_scope.analytics import summarize_trials

ROOT = Path(__file__).resolve().parents[2]

@pytest.mark.parametrize("experimental",[False,True])
@pytest.mark.parametrize("hid",[0,1])
def test_firmware_engine(tmp_path, experimental, hid):
    cc = shutil.which("c++") or shutil.which("g++")
    if not cc:
        pytest.skip("Install a host C++ compiler to test the firmware engine")
    for header in ("Tuning.h", "GestureEngine.h"):
        text = (ROOT/"firmware"/"GestureScopeTelemetry"/header).read_text(encoding="utf-8")
        if experimental:
            text = text.replace("multi = false","multi = true").replace("fallback = false","fallback = true")
        (tmp_path/header).write_text(text,encoding="utf-8")
    binary = tmp_path/"engine_test.exe"
    subprocess.run([cc,"-std=c++11",f"-DGESTURE_SCOPE_HID={hid}","-I",str(tmp_path),str(ROOT/"tools/firmware_host_check/engine_test.cpp"),"-o",str(binary)], check=True)
    subprocess.run([str(binary)],check=True)

def test_score_misses_duplicates_and_idle_separately():
    def trial(i,label):
        return dict(expected=label,status="completed",start_ms=i*100,end_ms=i*100+99)
    def event(t,gid):
        return dict(record="frame",kind="event",host_ms=t,frame=dict(type="event",gesture_id=gid))
    sessions = [trial(0,"tap"),trial(1,"double_tap"),trial(2,"hover"),trial(3,"idle")]
    frames = [event(2,"approach"),event(14,"touch"),event(23,"tap"),event(103,"tap"),
              event(111,"tap"),event(301,"flick_lr")]
    metrics = summarize_trials(sessions,frames)["gesture_metrics"]
    assert metrics["attempts"]==3 and metrics["detected"]==2 and metrics["correct"]==1
    assert metrics["classification_rate"]==0.5 and metrics["success_rate"]==0.3333
    assert metrics["false_triggers"]==1


def test_ppt_trajectory_and_rejection(tmp_path):
    cc=shutil.which("c++")
    if not cc:pytest.skip("Host C++ compiler required")
    for header in ("Tuning.h","GestureEngine.h"):
        src=(ROOT/"firmware"/"GestureScopeTelemetry"/header).read_text()
        (tmp_path/header).write_text(src.replace("constexpr int mode = 0;","constexpr int mode = 1;"))
    binary=tmp_path/"ppt"
    subprocess.run([cc,"-std=c++11","-DGESTURE_SCOPE_HID=1","-I",str(tmp_path),str(ROOT/"tools/firmware_host_check/ppt_test.cpp"),"-o",str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
