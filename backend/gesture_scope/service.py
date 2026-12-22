"""Live acquisition service: one pipeline for serial telemetry and deterministic simulation."""

from __future__ import annotations

import asyncio
from collections import Counter, deque
import copy
from datetime import datetime
import json
from pathlib import Path
import time
from typing import Any

import serial
from serial.tools import list_ports

from .ai_service import AgentService
from .trajectory import Trajectory
from .analytics import summarize_records, summarize_trials
from .build_service import FirmwareBuildService, PROJECT_ROOT
from .diagnostics import diagnose_records
from .protocol import DecodedFrame, ParseIssue, PROTOCOL_NAME, PROTOCOL_VERSION, StreamDecoder
from .semantics import enrich_frame
from .simulator import TelemetrySimulator, scenario_list
from .storage import SessionRecorder, Storage, load_recording, utc_now


def _empty_state() -> dict[str, Any]:
    return {
        "source": "idle",
        "session_id": None,
        "scenario": None,
        "windows_port": {"port": None, "status": "not_selected", "detail": "尚未选择端口", "open_age_ms": 0},
        "link": {
            "status": "idle",
            "protocol": None,
            "valid_frames": 0,
            "total_bytes": 0,
            "errors": {},
            "open_age_ms": 0,
            "last_valid_host_ms": None,
            "last_error": None,
        },
        "firmware": {
            "phase": "waiting",
            "build_id": None,
            "firmware_version": None,
            "board": None,
            "sketch": None,
            "driver": None,
            "boot_id": None,
            "config": {},
            "capabilities": [],
            "init_steps": {},
            "failed_steps": [],
        },
        "stream": {
            "records": 0,
            "samples": 0,
            "events": 0,
            "heartbeats": 0,
            "stats": 0,
            "arrival_rate_hz": None,
            "median_arrival_interval_ms": None,
            "sequence_gaps": 0,
            "boot_changes": 0,
            "last_sample_host_ms": None,
            "last_frame_host_ms": None,
            "latest_stats": {},
        },
        "position": {
            "status": "no_samples",
            "samples": 0,
            "valid": 0,
            "invalid": 0,
            "valid_ratio": None,
            "last_valid": None,
        },
    }


DEMO_MODES = ("ppt", "mouse", "volume", "brightness", "draw", "pause")


class ScopeService:
    def __init__(self, data_dir: str | Path, *, project_root: Path | None = None) -> None:
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.storage = Storage(self.data_dir)
        self.project_root = (project_root or PROJECT_ROOT).resolve()
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._state = _empty_state()
        self._records: deque[dict[str, Any]] = deque(maxlen=60_000)
        self._recorder: SessionRecorder | None = None
        self._session: dict[str, Any] | None = None
        self._session_t0 = time.monotonic()
        self._decoder = StreamDecoder()
        self._trajectory = Trajectory()
        self._simulator: TelemetrySimulator | None = None
        self._serial: serial.Serial | None = None
        self._serial_task: asyncio.Task[None] | None = None
        self._tick_task: asyncio.Task[None] | None = None
        self._closed = False
        self._current_boot: str | None = None
        self._last_sample_seq: int | None = None
        self._sample_times: deque[float] = deque(maxlen=240)
        self._findings_hash = ""
        self._firmware = FirmwareBuildService(self.storage, self.broadcast, project_root=self.project_root)
        self._agent = AgentService(self.storage)
        self._last_state_broadcast = 0.0

    @property
    def agent(self) -> AgentService:
        return self._agent

    @property
    def firmware(self) -> FirmwareBuildService:
        return self._firmware

    async def start(self) -> None:
        self.storage.mark_interrupted_sessions()
        self._tick_task = asyncio.create_task(self._ticker(), name="scope-ticker")

    async def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        await self._firmware.shutdown()
        await self.stop_source(status="interrupted", broadcast_final=False)
        if self._tick_task:
            self._tick_task.cancel()
            try:
                await self._tick_task
            except asyncio.CancelledError:
                pass
            self._tick_task = None

    # ------------------------------ pub/sub ------------------------------
    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1500)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    async def broadcast(self, message: dict[str, Any]) -> None:
        for queue in list(self._subscribers):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                pass

    def public_state(self) -> dict[str, Any]:
        state = copy.deepcopy(self._state)
        if self._session:
            now = (time.monotonic() - self._session_t0) * 1000
            link, stream = state["link"], state["stream"]
            for key, timestamp in (("frame_age_ms", link["last_valid_host_ms"]),
                                   ("sample_age_ms", stream["last_sample_host_ms"]),
                                   ("heartbeat_age_ms", stream.get("last_heartbeat_host_ms"))):
                stream[key] = None if timestamp is None else max(0, round(now - timestamp))
            if state["windows_port"]["status"] == "open":
                timeout = 8000 if state["firmware"]["phase"] == "initializing" else 3200
                if (stream["frame_age_ms"] or 0) > timeout:
                    link["status"] = "stalled"
                elif link["status"] == "streaming" and (stream["sample_age_ms"] if stream["sample_age_ms"] is not None else now) > 2000 and state["firmware"]["phase"] not in ("initializing", "init_failed"):
                    link["status"] = "no_samples"
            if link["status"] in ("no_samples", "stalled", "port_unavailable"):
                stream["arrival_rate_hz"] = 0
                state["position"]["status"] = "no_samples"
        return state

    async def _broadcast_state(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_state_broadcast < 0.04:
            return
        self._last_state_broadcast = now
        await self.broadcast({"type": "state", "state": self.public_state()})

    def snapshot(self) -> dict[str, Any]:
        frames = [r for r in self._records if (r.get("frame") or {}).get("boot_id") == self._current_boot]
        samples = [r for r in frames if r.get("kind") == "sample"][-900:]
        events = [r for r in frames if r.get("kind") == "event"][-250:]
        return {
            "state": self.public_state(),
            "samples": samples,
            "events": events,
            "findings": diagnose_records(frames, connection_state=self.public_state()),
            "firmware": self._firmware.snapshot(),
            "scenarios": scenario_list(),
            "protocol": {"name": PROTOCOL_NAME, "version": PROTOCOL_VERSION},
        }

    # ----------------------------- lifecycle -----------------------------
    async def _stop_transport(self) -> None:
        if self._simulator:
            await self._simulator.stop()
            self._simulator = None
        if self._serial_task:
            self._serial_task.cancel()
            try:
                await self._serial_task
            except asyncio.CancelledError:
                pass
            self._serial_task = None
        if self._serial:
            try:
                await asyncio.to_thread(self._serial.close)
            except Exception:
                pass
            self._serial = None

    def _close_recorder(self) -> None:
        if self._recorder:
            self._recorder.close()
            self._recorder = None

    async def stop_source(self, *, status: str = "finished", broadcast_final: bool = True) -> dict[str, Any] | None:
        old_session = self._session
        await self._stop_transport()
        self._close_recorder()
        if old_session:
            summary = summarize_records(load_recording(self.storage.recording_path(old_session["id"]))[0] if len(self._records) == self._records.maxlen else self._records)
            summary["findings"] = [f["id"] for f in diagnose_records(self._records, connection_state=self.public_state())]
            self.storage.finish_session(old_session["id"], summary, status=status)
            old_session = self.storage.get_session(old_session["id"])
        self._session = None
        self._records.clear()
        self._sample_times.clear()
        self._decoder = StreamDecoder()
        self._trajectory = Trajectory()
        self._state = _empty_state()
        self._current_boot = None
        self._last_sample_seq = None
        self._findings_hash = ""
        if broadcast_final:
            await self.broadcast({"type": "session_ended", "session": old_session})
            await self._broadcast_state(force=True)
            await self.broadcast({"type": "findings", "findings": []})
        return old_session

    def _begin_session(self, *, source: str, is_simulated: bool, scenario: str | None = None, port: str | None = None) -> dict[str, Any]:
        session = self.storage.create_session(source=source, is_simulated=is_simulated, scenario=scenario, port=port, protocol=PROTOCOL_NAME)
        self._session = session
        self._session_t0 = time.monotonic()
        self._records.clear()
        self._decoder = StreamDecoder()
        self._trajectory = Trajectory()
        self._state = _empty_state()
        self._state.update(source=source, session_id=session["id"], scenario=scenario)
        if is_simulated:
            self._state["windows_port"] = {"port": f"SIMULATOR:{scenario}", "status": "open", "detail": "内置确定性模拟源（非真实串口）", "open_age_ms": 0}
            self._state["link"]["status"] = "opening"
        else:
            self._state["windows_port"].update(port=port, status="opening", detail="正在打开 Windows 串口…")
            self._state["link"]["status"] = "opening"
        self._recorder = SessionRecorder(self.storage.recording_path(session["id"]))
        self._current_boot = None
        self._last_sample_seq = None
        self._sample_times.clear()
        self._findings_hash = ""
        return session

    async def start_simulator(self, scenario: str, seed: int = 3130) -> dict[str, Any]:
        await self.stop_source(status="finished", broadcast_final=False)
        session = self._begin_session(source="simulator", is_simulated=True, scenario=scenario)
        self._simulator = TelemetrySimulator(scenario, self._emit_from_simulator, seed=seed)
        self._simulator.start()
        await self._broadcast_state(force=True)
        await self.broadcast({"type": "findings", "findings": []})
        return session

    async def select_demo(self, mode: str) -> None:
        if mode not in DEMO_MODES:
            raise ValueError("未知演示模式")
        device = self._serial
        if not device or self._state["firmware"]["config"].get("demo") not in DEMO_MODES:
            raise ValueError("请连接已启用演示控制的 PPT 固件")
        command = f"DEMO {mode}\n".encode("ascii")
        written = await asyncio.to_thread(device.write, command)
        if written != len(command) or self._serial is not device:
            raise ValueError("串口连接已改变，请重试")

    async def connect_serial(self, port: str, baud: int = 115200) -> dict[str, Any]:
        port = port.strip()
        if not port:
            raise ValueError("请选择一个串口")
        if baud != 115200:
            # Keep the wire contract reproducible; arbitrary baud can be added only with
            # an explicit protocol preference and real hardware validation.
            raise ValueError("当前 Telemetry v1 固定使用 115200 8N1")
        await self.stop_source(status="finished", broadcast_final=False)
        session = self._begin_session(source="serial", is_simulated=False, port=port)
        await self._broadcast_state(force=True)
        opened = asyncio.Event()
        self._serial_task = asyncio.create_task(self._serial_loop(port, baud, opened), name=f"serial-{port}")
        try:
            await asyncio.wait_for(opened.wait(), timeout=3)
        except asyncio.TimeoutError:
            pass  # still opening; never claim success until the reader reports it
        return session

    # ------------------------------ simulator -----------------------------
    async def _emit_from_simulator(self, data: bytes | str) -> None:
        if self._state["source"] != "simulator":
            return
        raw = data.encode("utf-8") if isinstance(data, str) else data
        await self._feed_bytes(raw, from_serial=False)

    # ------------------------------- serial -------------------------------
    async def list_ports(self) -> list[dict[str, Any]]:
        try:
            raw_ports = await asyncio.to_thread(list_ports.comports)
        except Exception:
            raw_ports = []
        return [
            {
                "port": item.device,
                "description": item.description or "",
                "manufacturer": item.manufacturer or "",
                "product": item.product or "",
                "hwid": item.hwid or "",
                "vid": f"0x{item.vid:04X}" if item.vid is not None else None,
                "pid": f"0x{item.pid:04X}" if item.pid is not None else None,
            }
            for item in sorted(raw_ports, key=lambda p: p.device)
        ]

    async def _serial_loop(self, port: str, baud: int, opened: asyncio.Event) -> None:
        serial_obj: serial.Serial | None = None
        try:
            try:
                serial_obj = await asyncio.to_thread(
                    serial.Serial,
                    port=port,
                    baudrate=baud,
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    timeout=0.1,
                    write_timeout=0.2,
                    exclusive=True,
                )
            except (serial.SerialException, OSError, ValueError) as exc:
                text = str(exc)
                lower = text.lower()
                if any(word in lower for word in ("access is denied", "permission", "busy", "resource temporarily", "exclusively lock")):
                    status, detail = "busy", f"端口被占用或拒绝访问：{text}"
                elif any(word in lower for word in ("filenotfound", "no such file", "cannot find", "找不到")):
                    status, detail = "absent", f"端口不存在：{text}"
                else:
                    status, detail = "error", f"串口打开失败：{text}"
                self._state["windows_port"].update(status=status, detail=detail)
                self._state["link"]["status"] = "port_unavailable"
                await self._broadcast_state(force=True)
                return
            if self._state["source"] != "serial" or self._session is None:
                await asyncio.to_thread(serial_obj.close)
                return
            self._serial = serial_obj
            self._state["windows_port"].update(status="open", detail="端口已打开，等待遥测握手", open_age_ms=0)
            self._state["link"]["status"] = "no_telemetry"
            opened.set()
            await self._broadcast_state(force=True)
            while self._state["source"] == "serial":
                try:
                    data = await asyncio.to_thread(lambda: serial_obj.read(min(8192, serial_obj.in_waiting or 1)))
                except (serial.SerialException, OSError) as exc:
                    self._state["windows_port"].update(status="error", detail=f"读取中断：{exc}")
                    self._state["link"]["status"] = "port_unavailable"
                    await self._broadcast_state(force=True)
                    return
                if data:
                    await self._feed_bytes(data, from_serial=True)
                else:
                    await asyncio.sleep(0.005)
        except asyncio.CancelledError:
            raise
        finally:
            opened.set()
            if serial_obj is not None:
                try:
                    await asyncio.to_thread(serial_obj.close)
                except Exception:
                    pass
            if self._serial is serial_obj:
                self._serial = None

    # ------------------------------ decoding ------------------------------
    async def _feed_bytes(self, raw: bytes, *, from_serial: bool) -> None:
        self._state["link"]["total_bytes"] += len(raw)
        results = self._decoder.feed(raw)
        for result in results:
            if isinstance(result, ParseIssue):
                await self._handle_issue(result)
            else:
                await self._handle_frame(result, from_serial=from_serial)

    async def _handle_issue(self, issue: ParseIssue) -> None:
        if self._session is None:
            return
        host_ms = round((time.monotonic() - self._session_t0) * 1000, 3)
        record = {
            "record": "error",
            "host_ms": host_ms,
            "received_at": utc_now(),
            "code": issue.code,
            "message": issue.message,
            "raw_preview": issue.raw_preview,
        }
        if self._recorder:
            self._recorder.append(record)
        self._records.append(record)
        link = self._state["link"]
        link["errors"][issue.code] = int(link["errors"].get(issue.code, 0)) + 1
        link["last_error"] = {"code": issue.code, "message": issue.message, "host_ms": host_ms}
        if not link["valid_frames"]:
            link["status"] = "protocol_mismatch" if issue.code == "unsupported_version" else ("corrupt" if issue.code not in ("foreign_text",) else "unrecognized_text")
        await self.broadcast({"type": "parse_issue", "issue": record})
        await self._broadcast_state(force=True)

    async def _handle_frame(self, decoded: DecodedFrame, *, from_serial: bool) -> None:
        if self._session is None:
            return
        payload = decoded.payload
        if payload.get("type") == "sample" and "library_xyz" not in payload:
            # Compact v0.2 samples omit redundant fields; preserve raw_line verbatim.
            if isinstance(payload.get("output_mask"), int) and (payload["output_mask"] & 31)==30 and isinstance(payload.get("raw_hex"), str):
                try:
                    raw = bytes.fromhex(payload["raw_hex"])
                except ValueError:
                    raw = b""
                if len(raw) == 24:
                    payload.update(touch_word=int.from_bytes(raw[12:16], "little"), airwheel_raw=raw[16],
                                   airwheel_valid=bool(raw[7] & 2), read_ok=True,
                                   gesture_raw=payload.get("gesture_code"), library_xyz=payload.get("xyz") or [0, 0, 0])
        if payload.get("type") == "hello" and payload.get("protocol") != PROTOCOL_NAME:
            await self._handle_issue(ParseIssue("protocol_mismatch", f"握手协议为 {payload.get('protocol')!r}，需要 {PROTOCOL_NAME}", decoded.raw_line[:120]))
            return
        host_ms = round((time.monotonic() - self._session_t0) * 1000, 3)
        record = {
            "record": "frame",
            "kind": payload.get("type"),
            "host_ms": host_ms,
            "received_at": utc_now(),
            "raw_line": decoded.raw_line,
            "frame": payload,
            "semantics": enrich_frame(payload).get("semantics", {}),
        }
        hint = self._trajectory.observe(payload, host_ms)
        if hint:
            record["trajectory"] = hint
        if self._recorder:
            self._recorder.append(record)
        self._records.append(record)
        await self._apply_frame(payload, record, from_serial=from_serial)
        await self.broadcast({"type": "frame", "record": record})
        await self._broadcast_state()

    async def _apply_frame(self, payload: dict[str, Any], record: dict[str, Any], *, from_serial: bool) -> None:
        kind = str(payload.get("type"))
        host_ms = float(record["host_ms"])
        link = self._state["link"]
        stream = self._state["stream"]
        firmware = self._state["firmware"]
        link["valid_frames"] += 1
        link["last_valid_host_ms"] = host_ms
        link["status"] = "streaming"
        link["protocol"] = PROTOCOL_NAME
        if from_serial:
            self._state["windows_port"]["detail"] = "串口已打开 · 已收到 MGC1"
        stream["records"] += 1
        stream["last_frame_host_ms"] = host_ms
        boot_id = payload.get("boot_id")
        if isinstance(boot_id, str) and boot_id:
            if self._current_boot is None:
                self._current_boot = boot_id
                firmware["boot_id"] = boot_id
                self._last_sample_seq = None
            elif boot_id != self._current_boot:
                self._current_boot = boot_id
                stream["boot_changes"] += 1
                firmware.update(_empty_state()["firmware"])
                firmware.update(boot_id=boot_id, phase="initializing")
                stream.update(last_sample_host_ms=None, last_heartbeat_host_ms=None, latest_stats={})
                await self.broadcast({"type": "boot_changed"})
                self._last_sample_seq = None
                self._state["position"].update(status="no_samples", samples=0, valid=0, invalid=0, valid_ratio=None, last_valid=None)
                self._sample_times.clear()
        if kind == "hello":
            self.storage.update_session(
                self._session["id"],
                protocol=payload.get("protocol"),
                firmware_version=str(payload.get("firmware_version") or ""),
                build_id=str(payload.get("build_id") or ""),
                config_json=payload.get("config") if isinstance(payload.get("config"), dict) else {},
            )
            firmware.update(
                build_id=payload.get("build_id"),
                firmware_version=payload.get("firmware_version"),
                board=payload.get("board"),
                sketch=payload.get("sketch"),
                driver=payload.get("driver"),
                config=payload.get("config") if isinstance(payload.get("config"), dict) else {},
                capabilities=payload.get("capabilities") if isinstance(payload.get("capabilities"), list) else [],
                boot_id=payload.get("boot_id") or firmware.get("boot_id"),
                phase="initializing",
                init_steps={},
                failed_steps=[],
            )
            await self._firmware.observe_hello(payload, source="serial" if from_serial else "simulator")
        elif kind == "init":
            step = str(payload.get("step") or "unknown")
            firmware["init_steps"][step] = payload
            failed = {str(f.get("step")): f for f in firmware.get("failed_steps", [])}
            if payload.get("status") == "failed":
                failed[step] = payload
            elif payload.get("status") == "ok":
                failed.pop(step, None)
            firmware["failed_steps"] = list(failed.values())
            if failed:
                firmware["phase"] = "init_failed"
            elif firmware.get("phase") not in ("running", "degraded"):
                firmware["phase"] = "initializing"
        elif kind == "sample":
            stream["samples"] += 1
            stream["last_sample_host_ms"] = host_ms
            self._sample_times.append(host_ms)
            seq = payload.get("seq")
            if isinstance(seq, int):
                if self._last_sample_seq is not None and seq - self._last_sample_seq > 1:
                    stream["sequence_gaps"] += seq - self._last_sample_seq - 1
                self._last_sample_seq = seq
            position = self._state["position"]
            position["samples"] += 1
            valid_position = payload.get("position_valid") is True and isinstance(payload.get("xyz"), (list, tuple)) and len(payload["xyz"]) == 3
            if valid_position:
                position["valid"] += 1
                position["last_valid"] = {"host_ms": host_ms, "x": payload["xyz"][0], "y": payload["xyz"][1], "z": payload["xyz"][2], "seq": seq}
                if firmware.get("phase") in ("initializing", "waiting"):
                    firmware["phase"] = "running"
            else:
                position["invalid"] += 1
                if firmware.get("phase") in ("initializing", "waiting"):
                    firmware["phase"] = "running_no_position"
            if firmware["phase"] != "init_failed":
                firmware["phase"] = "degraded_dsp_not_running" if payload.get("dsp_running") is False else "running" if valid_position else "running_no_position"
            position["valid_ratio"] = round(position["valid"] / position["samples"], 4)
            if not valid_position:
                position["status"] = "invalid"
            elif position["valid_ratio"] < 0.6 and position["samples"] - position["valid"] >= 3:
                position["status"] = "intermittent"
            else:
                position["status"] = "valid"
        elif kind == "event":
            stream["events"] += 1
        elif kind == "heartbeat":
            stream["heartbeats"] += 1
            if payload.get("demo") in DEMO_MODES:
                firmware["config"]["demo"] = payload["demo"]
            else:
                firmware["config"].pop("demo", None)
            stream["last_heartbeat_host_ms"] = host_ms
            if isinstance(payload.get("phase"), str):
                firmware["phase"] = ("running_no_position" if payload["phase"]=="running" and
                                     self._state["position"]["status"]=="invalid" else payload["phase"])
            if "mode" in payload:
                firmware["config"]["mode"]=payload["mode"]
            if "position_only" in payload:
                firmware["config"]["position_only"]=payload["position_only"]
            if payload.get("control"):
                firmware["config"]["profile"] = payload["control"]
            init_ok = payload.get("init_ok")
            if isinstance(init_ok, list):
                for completed in init_ok:
                    if isinstance(completed,str) and firmware["init_steps"].get(completed,{}).get("status") != "ok":
                        firmware["init_steps"][completed] = {"step":completed,"status":"ok","message":"心跳补报已完成步骤"}
                        firmware["failed_steps"] = [f for f in firmware["failed_steps"] if f.get("step")!=completed]
            step = payload.get("init_step")
            if isinstance(step, str) and firmware["init_steps"].get(step,{}).get("status") != payload.get("init_status"):
                firmware["init_steps"][step] = {"step": step, "status": payload.get("init_status"), "message": payload.get("init_message") or "心跳补报最近步骤", "return_code":payload.get("init_code")}
                if payload.get("init_status") == "failed":
                    firmware["failed_steps"] = [firmware["init_steps"][step]]
            if from_serial and payload.get("build_id") and not firmware.get("build_id") and payload.get("boot_id"):
                await self._firmware.observe_hello(payload,source="serial")
            if payload.get("build_id") and not firmware.get("build_id"):
                firmware["build_id"] = payload["build_id"]
            if payload.get("firmware_version") and not firmware.get("firmware_version"):
                firmware["firmware_version"] = payload["firmware_version"]
        elif kind == "stats":
            stream["stats"] += 1
            stream["latest_stats"] = payload

    # ----------------------------- diagnostics ----------------------------
    def current_findings(self) -> list[dict[str, Any]]:
        return diagnose_records(list(self._records)[-600:], connection_state=self.public_state())

    async def _ticker(self) -> None:
        last_broadcast = 0.0
        while True:
            try:
                await asyncio.sleep(0.5)
                now = time.monotonic()
                source = self._state["source"]
                if source != "idle":
                    opened_at = self._session_t0
                    age = int((now - opened_at) * 1000)
                    self._state["windows_port"]["open_age_ms"] = age
                    self._state["link"]["open_age_ms"] = age
                    times = list(self._sample_times)
                    if len(times) >= 2 and times[-1] > times[0]:
                        span = (times[-1] - times[0]) / 1000
                        self._state["stream"]["arrival_rate_hz"] = round((len(times) - 1) / span, 2) if span > 0 else None
                        intervals = [b - a for a, b in zip(times, times[1:]) if b >= a]
                        if intervals:
                            ordered = sorted(intervals)
                            self._state["stream"]["median_arrival_interval_ms"] = round(ordered[len(ordered) // 2], 2)
                    else:
                        self._state["stream"]["arrival_rate_hz"] = None
                        self._state["stream"]["median_arrival_interval_ms"] = None
                    findings = self.current_findings()
                    digest = json.dumps([f["id"] for f in findings], ensure_ascii=False)
                    if digest != self._findings_hash or now - last_broadcast >= 1.0:
                        self._findings_hash = digest
                        await self.broadcast({"type": "findings", "findings": findings})
                    if now - last_broadcast >= 1.0:
                        last_broadcast = now
                        await self._broadcast_state(force=True)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # keep diagnostics from killing acquisition
                print(f"[scope-ticker] {exc}")
                await asyncio.sleep(1)

    # ------------------------------ sessions ------------------------------
    def get_records(self, session_id: str) -> tuple[list[dict[str, Any]], int]:
        if self._session and self._session["id"] == session_id:
            return list(self._records), 0
        session = self.storage.get_session(session_id)
        if not session:
            raise KeyError(session_id)
        return load_recording(self.storage.recording_path(session_id))

    def session_detail(self, session_id: str) -> dict[str, Any]:
        session = self.storage.get_session(session_id)
        if not session:
            raise KeyError(session_id)
        records, skipped = self.get_records(session_id)
        trials = summarize_trials(self.storage.list_trials(session_id), records)
        live = bool(self._session and self._session["id"] == session_id)
        return {
            "session": session,
            "summary": summarize_records(records),
            "findings": diagnose_records(records, connection_state=self.public_state() if live else None),
            "trials": trials,
            "recording_records": len(records),
            "recording_skipped_lines": skipped,
        }

    def replay_payload(self, session_id: str) -> dict[str, Any]:
        session = self.storage.get_session(session_id)
        if not session:
            raise KeyError(session_id)
        records, skipped = self.get_records(session_id)
        trials = [self._enrich_trial(t, records) for t in self.storage.list_trials(session_id)]
        return {
            "session": session,
            "records": records,
            "findings": diagnose_records(records),
            "summary": summarize_records(records),
            "trials": trials,
            "skipped_lines": skipped,
        }

    def _enrich_trial(self, trial: dict[str, Any], records: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        from .analytics import enrich_trial

        if records is None:
            records, _ = self.get_records(trial["session_id"])
        return enrich_trial(trial, records)

    def trials_for_session(self, session_id: str) -> dict[str, Any]:
        if not self.storage.get_session(session_id):
            raise KeyError(session_id)
        records, _ = self.get_records(session_id)
        return summarize_trials(self.storage.list_trials(session_id), records)

    def current_host_ms(self, session_id: str) -> float:
        if self._session and self._session["id"] == session_id:
            return round((time.monotonic() - self._session_t0) * 1000, 3)
        records, _ = self.get_records(session_id)
        numeric = [float(r["host_ms"]) for r in records if isinstance(r.get("host_ms"), (int, float))]
        return (max(numeric) if numeric else 0.0) + 1.0

