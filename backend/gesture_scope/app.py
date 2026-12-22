"""FastAPI application, authentication, REST endpoints, and WebSocket fan-out."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import hmac
import os
from pathlib import Path
import secrets
from typing import Any, Literal
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, editor, reporting, workbench
from .ai_service import AIUnavailable, AgentService
from .exporting import export_jsonl_gz, export_summary_csv
from .semantics import EXPECTED_OPTIONS
from .service import ScopeService
from .storage import utc_now


def default_data_dir() -> Path:
    override = os.environ.get("GESTURE_SCOPE_DATA")
    if override:
        return Path(override).expanduser()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "GestureScope"
    return Path.home() / ".gesture-scope"


class SimulatorStart(BaseModel):
    scenario: str
    seed: int = 3130


class SerialConnect(BaseModel):
    port: str = Field(min_length=1, max_length=256)
    baud: int = 115200


class TrialCreate(BaseModel):
    expected: str
    material: str = ""
    thickness_mm: float | None = None
    hand: str = ""
    distance_cm: float | None = None
    region: str = ""
    hid_result: str = ""
    notes: str = ""
    start_ms: float | None = None
    end_ms: float | None = None


class TrialPatch(BaseModel):
    expected: str | None = None
    material: str | None = None
    thickness_mm: float | None = None
    hand: str | None = None
    distance_cm: float | None = None
    region: str | None = None
    hid_result: str | None = None
    notes: str | None = None
    status: Literal["active", "completed", "voided"] | None = None
    start_ms: float | None = None
    end_ms: float | None = None
    revise: bool = True


class SourceEdit(BaseModel):
    name: str
    directory: str
    sha: str
    content: str = Field(max_length=1048576)


class Proposal(SourceEdit):
    consent: bool = False
    prompt: str = Field(min_length=1,max_length=8000)
    base_url: str
    model: str
    api_key: str | None = None
    content: str = Field(min_length=1,max_length=120000)


class SketchSelect(BaseModel):
    path: str


class BuildRequest(BaseModel):
    action: Literal["compile", "upload"]
    cli_path: str = "arduino-cli"
    fqbn: str = ""
    board_options: str = ""
    port: str = ""
    sketch_path: str | None = None


class AIConfig(BaseModel):
    base_url: str
    model: str
    timeout_seconds: int = 30


class AIChat(BaseModel):
    session_id: str
    message: str
    consent: bool = False
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    timeout_seconds: int | None = None
    start_ms: float | None = None
    end_ms: float | None = None


def create_app(
    *,
    data_dir: str | Path | None = None,
    project_root: str | Path | None = None,
    ai_transport: Any = None,
) -> FastAPI:
    token = secrets.token_urlsafe(32)
    chosen_data = Path(data_dir) if data_dir else default_data_dir()
    chosen_project = Path(project_root) if project_root else None
    service = ScopeService(chosen_data, project_root=chosen_project)
    if ai_transport is not None:
        service._agent = AgentService(service.storage, transport=ai_transport)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await service.start()
        try:
            yield
        finally:
            await service.shutdown()

    app = FastAPI(title="Gesture Scope", version=__version__, lifespan=lifespan)
    app.state.service = service
    app.state.token = token

    # Allow only this workspace's forwarded URL, never a wildcard domain.
    cloud_host = ""
    if os.getenv("CODESPACES") == "true" and os.getenv("CODESPACE_NAME"):
        suffix = os.getenv("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "app.github.dev")
        cloud_host = f"{os.environ['CODESPACE_NAME']}-8765.{suffix}".lower()

    def host_is_local(value: str | None) -> bool:
        if not value:
            return False
        host = value.strip().lower()
        if host.startswith("["):
            end = host.find("]")
            if end < 0:
                return False
            hostname, remainder = host[: end + 1], host[end + 1 :]
            if remainder and not (remainder.startswith(":") and remainder[1:].isdigit()):
                return False
        else:
            hostname, separator, port = host.partition(":")
            if separator and not port.isdigit():
                return False
        # testserver is used only by Starlette's in-process TestClient.
        return bool(cloud_host and hostname == cloud_host) or hostname in {"127.0.0.1", "localhost", "[::1]", "testserver"}

    @app.middleware("http")
    async def local_token_guard(request: Request, call_next):
        if not host_is_local(request.headers.get("host")):
            return JSONResponse({"detail": "只允许通过本机回环地址访问"}, status_code=400)
        path = request.url.path
        if path.startswith("/api/") and path != "/api/bootstrap":
            supplied = request.headers.get("x-scope-token", "")
            if not hmac.compare_digest(supplied, token):
                return JSONResponse({"detail": "本地会话令牌无效"}, status_code=401)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def get_service() -> ScopeService:
        return service

    def not_found(session_id: str) -> HTTPException:
        return HTTPException(status_code=404, detail=f"找不到会话 {session_id}")

    @app.get("/api/bootstrap")
    async def bootstrap() -> dict[str, Any]:
        return {
            "token": token,
            "version": __version__,
            "expected_options": EXPECTED_OPTIONS,
            "simulator_note": "模拟源使用同一协议与解码管线；标记会贯穿界面、记录和导出。",
            "hardware_validation": "当前软件构建不等同于已在目标 Windows 电脑、Nano ESP32 与 MGC3130 上验收。",
        }

    @app.get("/api/state")
    async def state(svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        return svc.snapshot()

    @app.get("/api/ports")
    async def ports(svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        return {"ports": await svc.list_ports(), "note": "这里只列出 Windows 当前可见的串口，不能代表 Arduino IDE 中选中的板卡。"}

    @app.post("/api/simulator/start")
    async def start_simulator(body: SimulatorStart, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            session = await svc.start_simulator(body.scenario, seed=body.seed)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"session": session, "state": svc.public_state()}

    @app.post("/api/serial/connect")
    async def connect_serial(body: SerialConnect, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            session = await svc.connect_serial(body.port, body.baud)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"session": session, "state": svc.public_state()}

    @app.post("/api/demo/{mode}")
    async def select_demo(mode: str, svc: ScopeService = Depends(get_service)):
        try:
            await svc.select_demo(mode)
        except (ValueError, OSError) as exc:
            raise HTTPException(409, detail=str(exc)) from exc
        return {"requested": mode}

    @app.post("/api/disconnect")
    async def disconnect(svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        ended = await svc.stop_source(status="finished")
        return {"ended": ended, "state": svc.public_state()}

    @app.get("/api/sessions")
    async def sessions(limit: int = 100, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        return {"sessions": svc.storage.list_sessions(limit)}

    @app.get("/api/sessions/{session_id}")
    async def session_detail(session_id: str, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            return svc.session_detail(session_id)
        except KeyError as exc:
            raise not_found(session_id) from exc

    @app.get("/api/sessions/{session_id}/replay")
    async def replay(session_id: str, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            return svc.replay_payload(session_id)
        except KeyError as exc:
            raise not_found(session_id) from exc

    @app.get("/api/sessions/{session_id}/diagnoses")
    async def session_diagnoses(session_id: str, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            detail = svc.session_detail(session_id)
        except KeyError as exc:
            raise not_found(session_id) from exc
        return {"session_id": session_id, "findings": detail["findings"], "summary": detail["summary"]}

    @app.get("/api/sessions/{session_id}/export/jsonl")
    async def export_jsonl(session_id: str, svc: ScopeService = Depends(get_service)) -> Response:
        session = svc.storage.get_session(session_id)
        if not session:
            raise not_found(session_id)
        records, _ = svc.get_records(session_id)
        payload = export_jsonl_gz(session, records)
        return Response(
            content=payload,
            media_type="application/gzip",
            headers={"Content-Disposition": f'attachment; filename="gesture-scope-{session_id}.jsonl.gz"'},
        )

    @app.get("/api/sessions/{session_id}/export/summary.csv")
    async def export_csv(session_id: str, svc: ScopeService = Depends(get_service)) -> Response:
        session = svc.storage.get_session(session_id)
        if not session:
            raise not_found(session_id)
        records, _ = svc.get_records(session_id)
        trials = svc.storage.list_trials(session_id)
        payload = export_summary_csv(session, records, trials)
        return Response(
            content=payload,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="gesture-scope-{session_id}-summary.csv"'},
        )

    @app.get("/api/sessions/{session_id}/export/{document}")
    async def experiment_document(session_id: str, document: Literal["report.md", "log.md"], svc: ScopeService = Depends(get_service)):
        session = svc.storage.get_session(session_id)
        if not session:
            raise not_found(session_id)
        state = svc.public_state()
        records, skipped = svc.get_records(session_id)
        if state["session_id"] == session_id and len(records) >= 60000:
            raise HTTPException(409, "长会话超出内存窗口，请先结束采集再导出完整文档")
        content = await asyncio.to_thread(reporting.render, session, records, svc.storage.list_trials(session_id),
                                          skipped, state if state["session_id"] == session_id else None, document=="log.md")
        return Response(content, media_type="text/markdown", headers={"Content-Disposition": f'attachment; filename="{session_id}-{document}"'})

    def _validate_expected(expected: str) -> None:
        if expected not in {item["id"] for item in EXPECTED_OPTIONS}:
            raise HTTPException(status_code=400, detail="期望动作不在允许的命名空间内")

    @app.get("/api/sessions/{session_id}/trials")
    async def list_trials(session_id: str, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            return svc.trials_for_session(session_id)
        except KeyError as exc:
            raise not_found(session_id) from exc

    @app.post("/api/sessions/{session_id}/trials")
    async def create_trial(session_id: str, body: TrialCreate, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        if not svc.storage.get_session(session_id):
            raise not_found(session_id)
        _validate_expected(body.expected)
        start_ms = body.start_ms if body.start_ms is not None else svc.current_host_ms(session_id)
        if body.end_ms is not None and body.end_ms < start_ms:
            raise HTTPException(status_code=400, detail="end_ms 不能早于 start_ms")
        trial = svc.storage.create_trial(
            session_id=session_id,
            expected=body.expected,
            start_ms=float(start_ms),
            end_ms=float(body.end_ms) if body.end_ms is not None else None,
            material=body.material.strip(),
            thickness_mm=body.thickness_mm,
            hand=body.hand.strip(),
            distance_cm=body.distance_cm,
            region=body.region.strip(),
            hid_result=body.hid_result.strip(),
            notes=body.notes.strip(),
        )
        enriched = svc._enrich_trial(trial)
        await svc.broadcast({"type": "trial", "session_id": session_id, "summary": svc.trials_for_session(session_id)})
        return {"trial": enriched, "summary": svc.trials_for_session(session_id)}

    @app.post("/api/trials/{trial_id}/stop")
    async def stop_trial(trial_id: str, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        trial = svc.storage.get_trial(trial_id)
        if not trial:
            raise HTTPException(status_code=404, detail="找不到试验")
        end_ms = max(float(trial["start_ms"]), svc.current_host_ms(trial["session_id"]))
        updated = svc.storage.update_trial(trial_id, {"end_ms": end_ms, "status": "completed"}, revise=False)
        summary = svc.trials_for_session(trial["session_id"])
        await svc.broadcast({"type": "trial", "session_id": trial["session_id"], "summary": summary})
        return {"trial": svc._enrich_trial(updated), "summary": summary}  # type: ignore[arg-type]

    @app.patch("/api/trials/{trial_id}")
    async def patch_trial(trial_id: str, body: TrialPatch, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        trial = svc.storage.get_trial(trial_id)
        if not trial:
            raise HTTPException(status_code=404, detail="找不到试验")
        changes = body.model_dump(exclude_unset=True)
        revise = bool(changes.pop("revise", True))
        if "expected" in changes and changes["expected"] is not None:
            _validate_expected(str(changes["expected"]))
        for field in ("material", "hand", "region", "hid_result", "notes"):
            if isinstance(changes.get(field), str):
                changes[field] = changes[field].strip()
        start_ms = float(changes.get("start_ms", trial["start_ms"]))
        end_ms = changes.get("end_ms", trial["end_ms"])
        if end_ms is not None and float(end_ms) < start_ms:
            raise HTTPException(status_code=400, detail="结束时间不能早于开始时间")
        if "status" not in changes and end_ms is not None:
            changes["status"] = "completed"
        updated = svc.storage.update_trial(trial_id, changes, revise=revise)
        enriched = svc._enrich_trial(updated)  # type: ignore[arg-type]
        summary = svc.trials_for_session(trial["session_id"])
        await svc.broadcast({"type": "trial", "session_id": trial["session_id"], "summary": summary})
        return {"trial": enriched, "summary": summary}

    # ------------------------------ firmware ------------------------------
    @app.get("/api/firmware/status")
    async def firmware_status(svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            source = await asyncio.to_thread(svc.firmware.inspect)
        except ValueError as exc:
            source = {"error": str(exc), "generated_status": "invalid_path"}
        reported = svc.public_state()["firmware"].get("build_id")
        generated = source.get("generated_build_id")
        computed = source.get("build_id")
        if source.get("error"):
            match = "unknown"
        elif not reported:
            match = "unknown"
        elif reported == computed and (generated == computed or reported == generated):
            match = "match"
        else:
            match = "mismatch"
        return {
            "build": svc.firmware.snapshot(),
            "source": source,
            "device_reported_build_id": reported,
            "source_vs_device": match,
            "cli_config": svc.storage.get_setting("cli_config", {"cli_path": workbench.find_cli(), "fqbn": workbench.BOARD, "board_options": "", "port": ""}),
            "sketch_path": svc.storage.get_setting("sketch_path", str(svc.project_root / "firmware" / "GestureScopeTelemetry")),
            "limits": "外部 Arduino IDE 的当前板卡下拉框、未保存编辑内容和上传进度不可由本工具读取。只有本工具发起的 CLI 上传具有准确进度；外部上传仅能从新 boot_id/build_id 握手推断结果。",
        }

    @app.post("/api/firmware/sketch")
    async def select_sketch(body: SketchSelect, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            info = await asyncio.to_thread(svc.firmware.inspect, body.path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        svc.storage.set_setting("sketch_path", info["sketch_dir"])
        return info

    def linked_root(svc, directory):
        linked = svc.storage.get_setting("sketch_path", str(svc.project_root / "firmware" / "GestureScopeTelemetry"))
        if directory != linked:
            raise HTTPException(409, "已链接的草图发生变化，请刷新")
        return Path(linked)

    @app.get("/api/firmware/file")
    async def read_file(name: str, directory: str, svc: ScopeService = Depends(get_service)):
        try:
            return await asyncio.to_thread(editor.edit, linked_root(svc, directory), name)
        except (ValueError, OSError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.put("/api/firmware/file")
    async def write_file(body: SourceEdit, svc: ScopeService = Depends(get_service)):
        try:
            return await asyncio.to_thread(editor.edit, linked_root(svc, body.directory), body.name,
                                           body.sha, body.content, svc.data_dir / "source_backups")
        except editor.Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/firmware/preset/{mode}")
    async def choose_preset(mode: Literal["observe","position","continuous","calibrate","ppt","mouse","project"], svc: ScopeService = Depends(get_service)):
        try:
            root = await asyncio.to_thread(workbench.preset,svc.project_root,svc.data_dir,mode)
            info = svc.firmware.inspect(root)
            svc.storage.set_setting("sketch_path",info["sketch_dir"])
            return {"directory":info["sketch_dir"],"board":workbench.BOARD}
        except (ValueError,OSError) as exc:
            raise HTTPException(400,str(exc)) from exc

    @app.post("/api/firmware/propose")
    async def propose_edit(body: Proposal, svc: ScopeService = Depends(get_service)):
        try:
            doc=editor.edit(linked_root(svc, body.directory),body.name)
            if doc["sha"]!=body.sha:
                raise HTTPException(409,"源文件已改变，请先合并磁盘版本")
            return await workbench.propose(svc.agent, body)
        except (ValueError,OSError) as exc:
            raise HTTPException(400,str(exc)) from exc

    @app.post("/api/firmware/prepare")
    async def prepare_firmware(svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            info = await asyncio.to_thread(svc.firmware.prepare)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return info

    @app.post("/api/firmware/build")
    async def build_firmware(body: BuildRequest, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            state = await svc.firmware.start(body.action, body.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"build": state}

    @app.post("/api/firmware/cancel")
    async def cancel_firmware(svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        return {"build": await svc.firmware.cancel()}

    # --------------------------------- AI ---------------------------------
    @app.get("/api/ai/config")
    async def get_ai_config(svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        return svc.agent.public_config()

    @app.post("/api/ai/config")
    async def set_ai_config(body: AIConfig, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        try:
            return svc.agent.save_config(base_url=body.base_url, model=body.model, timeout_seconds=body.timeout_seconds)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/ai/messages")
    async def get_ai_messages(session_id: str | None = None, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        return {"messages": svc.storage.list_ai_messages(session_id)}

    @app.delete("/api/ai/messages")
    async def clear_ai_messages(session_id: str | None = None, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        svc.storage.clear_ai_messages(session_id)
        return {"cleared": True}

    @app.post("/api/ai/chat")
    async def ai_chat(body: AIChat, svc: ScopeService = Depends(get_service)) -> dict[str, Any]:
        session = svc.storage.get_session(body.session_id)
        if not session:
            raise not_found(body.session_id)
        records, _ = svc.get_records(body.session_id)
        trials = svc.storage.list_trials(body.session_id)
        config = svc.agent.public_config()
        try:
            return await svc.agent.chat(
                session=session,
                records=records,
                trials=trials,
                message=body.message,
                live_state=svc.public_state() if svc.public_state()["session_id"]==body.session_id else None,
                consent=body.consent,
                base_url=body.base_url or str(config["base_url"]),
                model=body.model or str(config["model"]),
                api_key=body.api_key,
                timeout_seconds=body.timeout_seconds or int(config["timeout_seconds"]),
                start_ms=body.start_ms,
                end_ms=body.end_ms,
            )
        except AIUnavailable as exc:
            status = 400 if exc.code in ("CONSENT_REQUIRED", "EMPTY_MESSAGE", "MESSAGE_TOO_LONG", "INVALID_BASE_URL", "MODEL_REQUIRED", "KEY_REQUIRED") else 502
            raise HTTPException(status_code=status, detail={"code": exc.code, "message": exc.message}) from exc

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        supplied = websocket.query_params.get("token", "")
        if not host_is_local(websocket.headers.get("host")):
            await websocket.close(code=4403, reason="local host required")
            return
        if not hmac.compare_digest(supplied, token):
            await websocket.close(code=4401, reason="invalid local session token")
            return
        origin = websocket.headers.get("origin")
        if origin:
            host = websocket.headers.get("host")
            parsed_origin = urlparse(origin)
            forwarded = cloud_host and origin.lower() == "https://" + cloud_host
            if not forwarded and host and (parsed_origin.scheme not in ("http", "https") or parsed_origin.netloc.lower() != host.lower()):
                await websocket.close(code=4403, reason="origin not allowed")
                return
        await websocket.accept()
        queue = service.subscribe()
        try:
            await websocket.send_json({"type": "snapshot", **service.snapshot()})
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=15.0)
                    await websocket.send_json(message)
                except asyncio.TimeoutError:
                    await websocket.send_json({"type": "ping", "time": utc_now()})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            service.unsubscribe(queue)

    static_dir = Path(__file__).resolve().parent / "static"
    if static_dir.is_dir() and (static_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")
    else:
        @app.get("/")
        async def development_root() -> dict[str, Any]:
            return {
                "name": "Gesture Scope API",
                "frontend": "尚未构建。请先在 frontend/ 执行 npm install 和 npm run build，或使用 Vite 开发服务器。",
                "docs": "/docs",
            }
    return app


