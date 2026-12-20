"""Deterministic telemetry simulator covering healthy and degraded scenarios."""

from __future__ import annotations

import asyncio
import math
import time
from typing import Any, Awaitable, Callable

from .protocol import PROTOCOL_NAME, encode_frame
from .semantics import ACTION_CODES, RAW_GESTURES

Emit = Callable[[bytes | str], Awaitable[None]]

SCENARIOS: list[dict[str, str]] = [
    {"id": "healthy", "label": "正常轨迹与手势", "description": "24 秒循环 · 四向划动、画圈、单击、双击与悬停"},
    {"id": "clipping_demo", "label": "削顶与手势候选", "description": "模拟旧固件 raw 2 和 raw 1，再演示恢复后的轨迹不足与正常划动"},
    {"id": "invalid_position_zero", "label": "有帧但位置无效（全零）", "description": "复现截图中持续收到帧、库坐标为零的情形"},
    {"id": "garbage_only", "label": "只出现拒识 garbage", "description": "位置有效，但识别结果只有 raw_gesture=1"},
    {"id": "init_i2c_fail", "label": "I²C 初始化失败", "description": "固件报告扫描不到 0x42，不产生传感器样本"},
    {"id": "cooldown_demo", "label": "冷却与同值拦截", "description": "原始事件已识别，镜像策略分别报告冷却和回位拦截"},
    {"id": "reboot_gap", "label": "中途复位重启", "description": "boot_id 改变、序号重置，并产生遥测空档"},
    {"id": "corrupt_frames", "label": "受损帧与旧文本", "description": "有效流中夹杂 CRC 错误、旧日志和无换行噪声"},
    {"id": "slow_link", "label": "低速遥测链路", "description": "配置目标 20 帧/秒，实际约 8 帧/秒"},
]


# Demonstration paths and event labels are scripted. Never score these as a device benchmark.
_DEMO = [(2.4, "flick_lr", 1), (4.6, "circle_cw", 5), (6.6, "flick_rl", 2),
         (8.6, "flick_du", 3), (10.6, "flick_ud", 4), (13.0, "circle_ccw", 6),
         (15.0, "tap", 7), (17.0, "double_tap", 8), (18.8, "approach", 9), (19.9, "hover", 10)]


def _demo_position(t: float) -> tuple[int,int,int] | None:
    def ease(start, stop):
        return (1 - math.cos(math.pi * max(0, min(1, (t-start)/(stop-start))))) / 2
    if t < 2.4:
        x = -1 + 2*ease(.8,2.4)
        y = .27*math.sin(t*2.6)
    elif t < 4.6:
        a = math.tau*(t-2.4)/2.2
        x,y = math.cos(a), -math.sin(a)
    elif t < 6.6:
        x,y = 1-2*ease(4.6,6.6), .27*math.sin(math.pi*(t-4.6))
    elif t < 10.6:
        x = -1+ease(6.6,7.3)+.14*math.sin((t-6.6)*3)
        y = -ease(6.6,7.3)+2*ease(7.3,8.6)-2*ease(9.1,10.6)
    elif t < 13:
        a = math.tau*(t-10.6)/2.4
        x,y = math.sin(a),-math.cos(a)
    elif t < 18.2:
        x,y = 0, -1+ease(13,14.3)
    elif t < 18.65 or t>23.5:
        return None
    else:
        a = max(0,t-20)*1.8
        x,y = .87*math.sin(a), .66*math.sin(2*a)
    z = 30500+13750*math.sin(t*2.4)+4600*math.cos(3.7*t)
    if t>13:
        z=29500-26500*max(math.exp(-((t-v)/.19)**2) for v in (15,16.7,17))
    return int(32768+x*24300),int(32768+y*22600),int(z)


def scenario_list() -> list[dict[str, str]]:
    return [dict(item) for item in SCENARIOS]


def _base(message_type: str, **extra: Any) -> dict[str, Any]:
    return {"v": 1, "type": message_type, **extra}


def hello_payload(boot_id: str, scenario: str, *, firmware_version: str = "sim-0.3.0", build_id: str = "sim0000000000000") -> dict[str, Any]:
    return _base(
        "hello",
        protocol=PROTOCOL_NAME,
        firmware_version=firmware_version,
        build_id=build_id,
        board="simulated_nano_esp32",
        sketch="GestureScopeTelemetry(simulator)",
        driver="TelemetryMGC3130/1.0(simulated)",
        boot_id=boot_id,
        capabilities=["sample", "event", "policy_mirror", "raw_frames"],
        config={
            "profile": f"simulator:{scenario}",
            "sample_rate_hz": 20,
            "airwheel_enabled": False,
            "gestures_enabled": True,
            "touch_enabled": True,
            "cooldown_ms": 320 if scenario=="healthy" else 300,
            "wheel_step": 3,
            "mapping_version": "all_in_one_mirror/1",
            "raw_driver": "DFRobot_MGC3130 raw enum v1",
        },
    )


def init_payloads(boot_id: str, *, fail_i2c: bool = False, t_ms: int = 0) -> list[dict[str, Any]]:
    steps = [
        ("i2c_scan", "failed" if fail_i2c else "ok", "未找到地址 0x42" if fail_i2c else "找到 0x42"),
        ("sensor_reset_begin", "skipped" if fail_i2c else "ok", "前置 I²C 扫描失败" if fail_i2c else "begin() 成功"),
        ("airwheel_off", "skipped" if fail_i2c else "ok", "前置步骤未完成" if fail_i2c else "disableAirWheel()=0"),
        ("gestures_on", "skipped" if fail_i2c else "ok", "前置步骤未完成" if fail_i2c else "enableGestures()=0"),
        ("touch_on", "skipped" if fail_i2c else "ok", "前置步骤未完成" if fail_i2c else "enableTouchDetection()=0"),
        ("data_output_lock", "skipped" if fail_i2c else "ok", "前置步骤未完成" if fail_i2c else "配置已锁定"),
    ]
    return [
        _base("init", boot_id=boot_id, t_ms=t_ms + index * 35, step=step, status=status, attempt=1, return_code=None if status != "failed" else -1, message=message)
        for index, (step, status, message) in enumerate(steps)
    ]


def sample_payload(
    *,
    boot_id: str,
    seq: int,
    t_ms: int,
    position_valid: bool,
    xyz: tuple[int, int, int] | None,
    gesture_code: int = 0,
    touch_raw: int = 0,
    airwheel_raw: int = 0,
    clipping: bool = False,
    dsp_running: bool = True,
    library_xyz: tuple[int, int, int] | None = None,
) -> dict[str, Any]:
    sysinfo = 0x80 | (0x01 if position_valid else 0) | (0x02 if airwheel_raw else 0) | (0x20 if clipping else 0)
    raw_bytes = bytearray(
        [24, 0, seq & 0xFF, 0x91, 0x1E, 0, 0, sysinfo, gesture_code & 0xFF, 0, 0, 0, touch_raw & 0xFF, (touch_raw >> 8) & 0xFF, 0, 0, 0, 0]
    )
    values = list(xyz) if position_valid and xyz else [0, 0, 0]
    for value in values:
        raw_bytes.extend((int(value) & 0xFF, (int(value) >> 8) & 0xFF))
    raw_hex = raw_bytes.hex()
    return _base(
        "sample",
        boot_id=boot_id,
        seq=seq,
        t_ms=t_ms,
        frame_seq=seq & 0xFFFF,
        raw_hex=raw_hex,
        output_mask=0x1E,
        system_info=sysinfo,
        position_valid=position_valid,
        dsp_running=dsp_running,
        clipping=clipping,
        gesture_code=gesture_code if gesture_code in RAW_GESTURES else gesture_code,
        gesture_raw=gesture_code,
        gesture_word=gesture_code,
        touch_raw=touch_raw,
        touch_word=touch_raw,
        airwheel_raw=airwheel_raw,
        airwheel_valid=bool(airwheel_raw),
        xyz=list(xyz) if position_valid and xyz is not None else None,
        library_xyz_source="DFRobot_MGC3130::getPositionX/Y/Z",
        library_xyz=list(library_xyz if library_xyz is not None else (xyz if position_valid and xyz is not None else (0, 0, 0))),
    )


def _policy_for(gesture_code: int, touch_raw: int, decision: str | None = None, reason: str = "") -> dict[str, Any]:
    action = 0
    if gesture_code in (2, 3, 4, 5, 6, 7):
        action = {2: 1, 3: 2, 4: 3, 5: 4, 6: 5, 7: 6}[gesture_code]
    elif touch_raw:
        action = 7
    if decision is None:
        if gesture_code == 1:
            decision, reason, action = "ignored_garbage", "garbage_model", 0
        elif gesture_code == 0 and not touch_raw:
            decision, reason, action = "ignored_no_gesture", "no_event", 0
        elif touch_raw and not gesture_code:
            decision, reason = "touch_fallback", "getTouchInfo()!=0"
        else:
            decision, reason = "recognized", "mapped_and_passed_cooldown"
    return {
        "decision": decision,
        "reason": reason,
        "firmware_code": action if action else 0,
        "action_code": action if decision in ("recognized", "touch_fallback") else 0,
        "action_id": ACTION_CODES[action]["id"] if action and decision in ("recognized", "touch_fallback") else "none",
        "mirror_only": True,
    }


class TelemetrySimulator:
    def __init__(self, scenario: str, emit: Emit, seed: int = 3130) -> None:
        if scenario not in {item["id"] for item in SCENARIOS}:
            raise ValueError(f"unknown simulator scenario: {scenario}")
        self.scenario = scenario
        self.emit = emit
        self.seed = seed
        self._stopped = False
        self._task: asyncio.Task[None] | None = None

    async def _send(self, payload: dict[str, Any]) -> None:
        await self.emit(encode_frame(payload))

    async def _send_raw(self, value: bytes | str) -> None:
        await self.emit(value)

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name=f"simulator-{self.scenario}")

    async def stop(self) -> None:
        self._stopped = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _boot(self, boot_id: str, *, fail_i2c: bool = False, t_ms: int = 0) -> None:
        await self._send(hello_payload(boot_id, self.scenario))
        for payload in init_payloads(boot_id, fail_i2c=fail_i2c, t_ms=t_ms):
            await self._send(payload)

    async def _run(self) -> None:
        started = time.monotonic()
        try:
            if self.scenario == "init_i2c_fail":
                await self._boot(f"sim-initfail-{self.seed:x}", fail_i2c=True)
                seq = 0
                while not self._stopped:
                    await asyncio.sleep(1.0)
                    t_ms = int((time.monotonic() - started) * 1000)
                    await self._send(_base("heartbeat", boot_id=f"sim-initfail-{self.seed:x}", seq=seq, t_ms=t_ms, build_id="sim0000000000000", firmware_version="sim-0.3.0", phase="init_failed"))
            elif self.scenario == "reboot_gap":
                await self._normal_phase(f"sim-reboot-a-{self.seed:x}", started, 0.0, 3.0, seq_start=0)
                await asyncio.sleep(1.1)
                await self._boot(f"sim-reboot-b-{self.seed:x}", t_ms=4100)
                await self._normal_phase(f"sim-reboot-b-{self.seed:x}", started, 4.1, 10.5, seq_start=0)
            else:
                boot = f"sim-{self.scenario}-{self.seed:x}"
                await self._boot(boot)
                await self._normal_phase(boot, started, 0.0, None, seq_start=0)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - defensive background task log
            print(f"[simulator] stopped unexpectedly: {exc}")

    async def _normal_phase(
        self,
        boot_id: str,
        started: float,
        start_seconds: float,
        duration_seconds: float | None,
        seq_start: int,
    ) -> None:
        seq = seq_start
        next_tick = started + start_seconds
        event_seq = 0
        sent_dropped = 0
        last_stats = 0.0
        emitted_marks: set[int] = set()
        while not self._stopped:
            now = time.monotonic()
            elapsed = now - started
            if duration_seconds is not None and elapsed - start_seconds >= duration_seconds:
                break
            local = elapsed - start_seconds
            step = 0.12 if self.scenario == "slow_link" else 0.05
            if now < next_tick:
                await asyncio.sleep(min(next_tick - now, 0.05))
                continue
            next_tick += step
            if next_tick < now - step:
                next_tick = now + step
            t_ms = int(elapsed * 1000)
            cycle = local % 10.0

            if self.scenario == "healthy":
                phase = local % 24
                xyz = _demo_position(phase)
                scheduled = None
                for due, gid, action in _DEMO:
                    mark = int(local//24)*24000+round(due*1000)
                    if phase>=due and mark not in emitted_marks:
                        emitted_marks.add(mark)
                        scheduled = (gid,action)
                        break
                code = scheduled[1] if scheduled else 0
                frame = sample_payload(boot_id=boot_id,seq=seq,t_ms=t_ms,position_valid=xyz is not None,xyz=xyz,
                                       gesture_code=code+1 if 1<=code<=6 else 0,
                                       touch_raw={7:512,8:16384}.get(code,0))
                frame["pointer_active"] = 19.9<=phase<=23.5
                if any(due-.85<=phase<due for due,_,a in _DEMO if a<=6):
                    frame["gesture_word"] |= 0x80000000
                    raw = bytearray.fromhex(frame["raw_hex"])
                    raw[11] |= 0x80
                    frame["raw_hex"] = raw.hex()
                await self._send(frame)
                if scheduled:
                    event_seq += 1
                    ev = dict(frame,type="event",seq=event_seq,gesture_id=scheduled[0],decided_ms=t_ms,
                              policy=dict(decision="state" if code>8 else "recognized",reason="demo",
                                          action_code=code,action_id=ACTION_CODES[code]["id"],mirror_only=True))
                    await self._send(ev)
            elif self.scenario == "clipping_demo":
                # Synthetic sequence. Exercise legacy blocked IDs and the new candidate policy.
                valid = cycle >= 6.0
                xyz = (12000+int(min(1,max(0,(cycle-6.5)/0.45),max(0,(9.0-cycle)/0.45))*26000),24000,28000) if valid else None
                schedule = [(0.6, 2, "blocked", "quality_blocked", "clipping"),
                            (2.6, 1, "blocked", "quality_blocked", "clipping"),
                            (4.6, 2, "flick_lr", "chip_only", "missing_path"),
                            (7.0, 2, "flick_lr", "recognized", "chip"),
                            (9.0, 1, "flick_rl", "path_candidate", "garbage_path")]
                due = next((item for item in schedule if cycle >= item[0]
                            and int(local//10)*100+round(item[0]*10) not in emitted_marks), None)
                frame = sample_payload(boot_id=boot_id,seq=seq,t_ms=t_ms,position_valid=valid,xyz=xyz,
                                       gesture_code=due[1] if due else 0,clipping=cycle<3.5)
                await self._send(frame)
                if due:
                    mark,raw_code,gid,decision,reason=due
                    emitted_marks.add(int(local//10)*100+round(mark*10))
                    event_seq += 1
                    await self._send(dict(frame,type="event",seq=event_seq,gesture_id=gid,
                                          policy=_policy_for(raw_code,0,decision,reason)))
            elif self.scenario == "invalid_position_zero":
                frame = sample_payload(boot_id=boot_id, seq=seq, t_ms=t_ms, position_valid=False, xyz=None, library_xyz=(0, 0, 0), dsp_running=True)
                await self._send(frame)
            elif self.scenario == "garbage_only":
                valid = 0.8 <= cycle <= 8.8
                xyz = (int(32768 + 11000 * math.sin(local * 1.3)), int(32768 + 8500 * math.cos(local * 0.9)), int(39000 + 3000 * math.sin(local))) if valid else None
                frame = sample_payload(boot_id=boot_id, seq=seq, t_ms=t_ms, position_valid=valid, xyz=xyz)
                await self._send(frame)
                mark = int(local / 1.5)
                if mark not in emitted_marks and valid and local > 1.0:
                    emitted_marks.add(mark)
                    event_seq += 1
                    ev = sample_payload(boot_id=boot_id, seq=seq, t_ms=t_ms, position_valid=True, xyz=xyz, gesture_code=1)
                    ev.update(type="event", seq=event_seq, policy=_policy_for(1, 0))
                    await self._send(ev)
            else:
                valid = 0.8 <= cycle <= 8.8
                if valid:
                    x = int(32768 + 11500 * math.sin(local * 0.82) * (0.86 + 0.14 * math.sin(local * 0.31)))
                    y = int(32768 + 9200 * math.cos(local * 0.61))
                    z = int(41000 + 6500 * math.sin(local * 0.47))
                    xyz = (max(0, min(65535, x)), max(0, min(65535, y)), max(0, min(65535, z)))
                else:
                    xyz = None
                clipping = valid and local > 5.0 and cycle > 7.8
                frame = sample_payload(boot_id=boot_id, seq=seq, t_ms=t_ms, position_valid=valid, xyz=xyz or None, clipping=clipping)
                if self.scenario != "cooldown_demo" and (1.8 <= cycle < 2.4 or 3.4 <= cycle < 4.2):
                    frame["gesture_word"] |= 0x80000000
                    raw = bytearray.fromhex(frame["raw_hex"])
                    raw[11] |= 0x80
                    frame["raw_hex"] = raw.hex()
                await self._send(frame)

                # Scheduled gesture events. Each mark is emitted once per cycle.
                schedule: list[tuple[float, int, int, dict[str, Any] | None]] = []
                cycle_index = int(local // 10)
                base_cycle = cycle_index * 10.0
                if self.scenario == "cooldown_demo":
                    if cycle_index == 0:
                        schedule = [
                            (base_cycle + 1.5, 2, 0, _policy_for(2, 0, "recognized", "mapped_and_passed_cooldown")),
                            (base_cycle + 1.6, 2, 0, _policy_for(2, 0, "cooldown_blocked", "elapsed<cooldown_ms")),
                            (base_cycle + 2.1, 2, 0, _policy_for(2, 0, "same_state", "code==lastGesture_before_return_to_zero")),
                            (base_cycle + 4.1, 2, 0, _policy_for(2, 0, "recognized", "mapped_and_passed_cooldown")),
                        ]
                    elif cycle_index == 1:
                        schedule = [
                            (base_cycle + 1.5, 0, 0x0200, _policy_for(0, 0x0200, "recognized", "touch_tap_direct")),
                        ]
                elif cycle_index % 2 == 0:
                    schedule = [
                        (base_cycle + 2.4, 2, 0, None),
                        (base_cycle + 4.2, 6, 0, None),
                        (base_cycle + 6.3, 0, 0x0200, None),
                    ]
                else:
                    schedule = [
                        (base_cycle + 2.4, 3, 0, None),
                        (base_cycle + 4.2, 7, 0, None),
                        (base_cycle + 6.3, 0, 0x4000, None),
                    ]
                for due, gesture, touch, policy in schedule:
                    key = int(round(due * 1000))
                    if local >= due and key not in emitted_marks:
                        emitted_marks.add(key)
                        event_seq += 1
                        ev = sample_payload(
                            boot_id=boot_id,
                            seq=seq,
                            t_ms=t_ms,
                            position_valid=valid if xyz else True,
                            xyz=xyz or (32768, 32768, 40000),
                            gesture_code=gesture,
                            touch_raw=touch,
                        )
                        ev.update(type="event", seq=event_seq, policy=policy or _policy_for(gesture, touch))
                        await self._send(ev)
                if self.scenario == "corrupt_frames":
                    if seq > 0 and seq % 37 == 0:
                        await self._send_raw("[ACTION] legacy line without newline protocol\n")
                    if seq > 0 and seq % 53 == 0:
                        good = encode_frame(frame)
                        await self._send_raw(b"@MGC1 0000 " + good.split(b" ", 2)[2])
                    if seq > 0 and seq % 61 == 0:
                        await self._send_raw(b"@MGC1 ABCD {\"v\":1,\"type\":\"sample\"")
            seq += 1
            if now - last_stats >= 1.0:
                last_stats = now
                await self._send(_base("heartbeat", boot_id=boot_id, seq=seq, t_ms=t_ms, phase="running"))
                await self._send(_base("stats", boot_id=boot_id, seq=seq, t_ms=t_ms, tx_dropped=sent_dropped, sample_rate_hz=20, loop_p95_ms=1.2, frames_received=seq, matched_frames=seq,unmatched_frames=0,i2c_read_failures=0))
