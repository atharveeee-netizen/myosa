"""FastAPI REST and WebSocket server matching contracts/openapi.yaml v1.0 (FR-22, FR-25)."""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..calibration import calibrate_bench_rows, validate_force_pressure_rows
from ..constants import ALGO_VERSION, MANDATORY_DISCLAIMER, QcrtConfig
from ..core_bridge import CppCoreBridge
from ..device import (
    BleDevice,
    BluetoothUnavailableError,
    DeviceDisconnectedError,
    IncompleteTransferError,
    DeviceInterface,
    FileReplayDevice,
    SimulatedDevice,
    scan_ble_devices,
)
from ..exporter import ConsentRequiredError, export_session_dataset
from ..storage import QcrtStorage
from .schemas import (
    ConfigAckResponse,
    ConfigChangeRecord,
    CreateSessionRequest,
    DeviceConfigModel,
    DeviceConnectRequest,
    DeviceInfoResponse,
    DeviceScanResponse,
    ExportRequest,
    ExportResponse,
    HealthResponse,
    RunTrialRequest,
    ScannedDevice,
    SensorFrame,
    SessionStatsSummary,
    SessionSummary,
    TrialAbortResponse,
    TrialResultResponse,
    TrialStartRequest,
    TrialStartResponse,
)


class GatewayState:
    def __init__(
        self,
        db_path: Path | str,
        demo_mode: bool = False,
        service_mode: bool = False,
        ble_scanner: Optional[Callable[[], Any]] = None,
    ) -> None:
        self.storage = QcrtStorage(db_path)
        self.cfg = QcrtConfig()
        self.demo_mode = bool(demo_mode)
        self.service_mode = bool(service_mode)
        self.ble_scanner = ble_scanner
        self.device: DeviceInterface = (
            SimulatedDevice(seed=42) if self.demo_mode else BleDevice(address="")
        )
        self.bridge = CppCoreBridge()
        self.ws_clients: Set[WebSocket] = set()
        self.active_trial_id: Optional[int] = None
        self.active_trial_task: Optional[asyncio.Task[Any]] = None
        self.active_abort_event: Optional[asyncio.Event] = None
        self.active_session_id: Optional[int] = None

    def is_config_locked(self, session_id: Optional[int] = None) -> bool:
        sid = session_id if session_id is not None else self.active_session_id
        if sid is None:
            return False
        return self.storage.has_trials(sid)

    def device_payload(self) -> Dict[str, Any]:
        info = dict(self.device.device_info(self.cfg))
        info.setdefault("connected", True)
        info["demo_mode"] = self.demo_mode
        return info

    async def broadcast(self, event: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        for ws in list(self.ws_clients):
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.ws_clients.discard(ws)


def create_app(
    db_path: Path | str = "qcrt_gateway.sqlite3",
    cors_origins: Optional[List[str]] = None,
    demo_mode: bool = False,
    service_mode: bool = False,
    ble_scanner: Optional[Callable[[], Any]] = None,
) -> FastAPI:
    app = FastAPI(title="WANTWO qCRT Gateway API", version="1.0.0")
    allowed_origins = cors_origins if cors_origins is not None else [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )
    state = GatewayState(
        db_path,
        demo_mode=demo_mode,
        service_mode=service_mode,
        ble_scanner=ble_scanner,
    )
    app.state.qcrt = state

    @app.get("/api/v1/health", response_model=HealthResponse)
    def get_health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            api_version="1.0.0",
            openapi_version="3.0.3",
            algo_version=ALGO_VERSION,
            mandatory_disclaimer=MANDATORY_DISCLAIMER,
            demo_mode=state.demo_mode,
            service_mode=state.service_mode,
        )

    @app.get("/api/v1/device/info", response_model=DeviceInfoResponse)
    def get_device_info() -> DeviceInfoResponse:
        return DeviceInfoResponse(**state.device_payload())

    @app.get("/api/v1/device/scan", response_model=DeviceScanResponse)
    async def scan_devices() -> DeviceScanResponse | Response:
        try:
            if state.ble_scanner is not None:
                res = state.ble_scanner()
                raw_list = await res if asyncio.iscoroutine(res) else res
            elif state.demo_mode:
                raw_list = [
                    {"name": "Demo Sensor", "address": "DEMO-VIRTUAL", "rssi": -42, "is_qcrt": True}
                ]
            else:
                raw_list = await scan_ble_devices(timeout_s=3.5)
        except BluetoothUnavailableError as exc:
            return JSONResponse(
                status_code=503,
                content=DeviceScanResponse(
                    devices=[],
                    bluetooth_available=False,
                    error_code="bluetooth_off",
                    detail=str(exc),
                    mandatory_disclaimer=MANDATORY_DISCLAIMER,
                ).model_dump(),
            )
        return DeviceScanResponse(
            devices=[ScannedDevice(**d) for d in raw_list],
            bluetooth_available=True,
            mandatory_disclaimer=MANDATORY_DISCLAIMER,
        )

    @app.post("/api/v1/device/connect", response_model=DeviceInfoResponse)
    async def connect_device(req: DeviceConnectRequest) -> DeviceInfoResponse:
        if req.mode in ("simulated", "demo"):
            if not state.demo_mode:
                raise HTTPException(
                    status_code=403,
                    detail="Simulated mode is only available when gateway starts with --demo",
                )
            state.device = SimulatedDevice(seed=req.seed)
        elif req.mode == "file_replay":
            if not req.address_or_path:
                raise HTTPException(status_code=400, detail="address_or_path required for file_replay")
            replay_path = Path(req.address_or_path)
            if not replay_path.is_file():
                raise HTTPException(status_code=400, detail=f"Replay file not found: {replay_path}")
            state.device = FileReplayDevice(replay_path)
        elif req.mode == "ble":
            if not req.address_or_path:
                raise HTTPException(status_code=400, detail="address_or_path required for ble")
            state.device = BleDevice(req.address_or_path)
        payload = state.device_payload()
        await state.broadcast({
            "event": "device_state",
            "state": "connected" if payload["connected"] else "disconnected",
            **payload,
        })
        return DeviceInfoResponse(**payload)

    @app.post("/api/v1/device/disconnect", response_model=DeviceInfoResponse)
    async def disconnect_device() -> DeviceInfoResponse:
        if state.active_abort_event is not None:
            state.active_abort_event.set()
        if state.active_trial_task is not None and not state.active_trial_task.done():
            try:
                await asyncio.wait_for(asyncio.shield(state.active_trial_task), timeout=0.5)
            except (asyncio.TimeoutError, BaseException):
                if not state.active_trial_task.done():
                    state.active_trial_task.cancel()
        if isinstance(state.device, BleDevice):
            state.device.disconnect()
        else:
            state.device = BleDevice(address="")
        payload = state.device_payload()
        await state.broadcast({"event": "device_state", "state": "disconnected", **payload})
        await state.broadcast({"event": "disconnected", "reason": "Disconnected by user", "mandatory_disclaimer": MANDATORY_DISCLAIMER})
        return DeviceInfoResponse(**payload)

    @app.get("/api/v1/device/config", response_model=ConfigAckResponse)
    def get_device_config() -> ConfigAckResponse:
        return ConfigAckResponse(
            config_hash=state.bridge.config_hash(state.cfg),
            config=DeviceConfigModel(**asdict(state.cfg)),
            locked=state.is_config_locked(),
            active_session_id=state.active_session_id,
            mandatory_disclaimer=MANDATORY_DISCLAIMER,
        )

    @app.get("/api/v1/device/config/history", response_model=List[ConfigChangeRecord])
    def get_device_config_history() -> List[ConfigChangeRecord]:
        return [ConfigChangeRecord(**c) for c in state.storage.list_config_changes()]

    @app.put("/api/v1/device/config", response_model=ConfigAckResponse)
    def update_device_config(req: DeviceConfigModel) -> ConfigAckResponse:
        service_only_changed = (
            abs(float(req.hold_duration_s) - float(state.cfg.hold_duration_s)) > 1e-6
            or str(req.led_mode) != str(state.cfg.led_mode)
            or bool(req.enable_g9_cold_hands) != bool(state.cfg.enable_g9_cold_hands)
        )
        if service_only_changed and not state.service_mode:
            raise HTTPException(
                status_code=403,
                detail="Adjusting hold time, light color, or surface temperature check requires service mode (--service).",
            )

        candidate = QcrtConfig(
            hold_duration_s=req.hold_duration_s,
            record_duration_s=req.record_duration_s,
            led_mode=req.led_mode,
            ci_method=req.ci_method,
            force_min_n=req.force_min_n,
            force_max_n=req.force_max_n,
            enable_g9_cold_hands=req.enable_g9_cold_hands,
            enable_spike_rejection=req.enable_spike_rejection,
            g7_mode=req.g7_mode,
            g7_min_cnr=req.g7_min_cnr,
            quality_good_min_r2=req.quality_good_min_r2,
            quality_good_max_ci_rel_width=req.quality_good_max_ci_rel_width,
            quality_good_max_spikes=req.quality_good_max_spikes,
            bootstrap_seed=req.bootstrap_seed,
        )
        old_hash = state.bridge.config_hash(state.cfg)
        new_hash = state.bridge.config_hash(candidate)
        target_sid = req.session_id if req.session_id is not None else state.active_session_id
        if new_hash != old_hash and not state.service_mode:
            # Any change to the measurement configuration (including gate thresholds, CI method and
            # spike rejection) alters what a result means, so it is service-only, not just the
            # three fields shown in the UI.
            raise HTTPException(
                status_code=403,
                detail="Changing measurement settings requires service mode (--service).",
            )
        if new_hash != old_hash and state.active_trial_id is not None:
            raise HTTPException(
                status_code=409,
                detail="A measurement is in progress. Wait for it to finish before changing settings.",
            )
        if new_hash != old_hash and state.is_config_locked(target_sid):
            raise HTTPException(
                status_code=409,
                detail="Settings are locked because the current session already has measurements. Start a new session before changing settings.",
            )

        state.cfg = candidate
        if new_hash != old_hash:
            state.storage.record_config_change(old_hash, new_hash, asdict(state.cfg))

        return ConfigAckResponse(
            config_hash=new_hash,
            config=DeviceConfigModel(**asdict(state.cfg)),
            locked=state.is_config_locked(target_sid),
            active_session_id=state.active_session_id,
            mandatory_disclaimer=MANDATORY_DISCLAIMER,
        )

    @app.get("/api/v1/sessions", response_model=List[SessionSummary])
    def list_sessions() -> List[SessionSummary]:
        return [SessionSummary(**s) for s in state.storage.list_sessions()]

    @app.post("/api/v1/sessions", response_model=SessionSummary, status_code=201)
    def create_session(req: CreateSessionRequest) -> SessionSummary:
        src = "simulated" if req.source_type == "demo" else req.source_type
        sess = state.storage.create_session(
            subject_code=req.subject_code,
            source_type=src,
            consent_verified=req.consent_verified,
            mst_tone=req.mst_tone,
            notes=req.notes,
            hand=req.hand,
            finger=req.finger,
            hood_id=req.hood_id,
            led_mode=req.led_mode or state.cfg.led_mode,
            ambient_light_lux=req.ambient_light_lux,
            operator_id=req.operator_id,
        )
        state.active_session_id = int(sess["session_id"])
        return SessionSummary(**sess)

    @app.get("/api/v1/sessions/{session_id}/summary", response_model=SessionStatsSummary)
    def get_session_summary(session_id: int) -> SessionStatsSummary:
        summary = state.storage.get_session_summary(session_id)
        if summary is None:
            raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
        return SessionStatsSummary(**summary)

    @app.post("/api/v1/trials/run", response_model=TrialResultResponse, status_code=201)
    async def run_trial(req: RunTrialRequest) -> TrialResultResponse:
        if not state.demo_mode:
            raise HTTPException(
                status_code=403,
                detail="/api/v1/trials/run is only available when started with --demo",
            )
        sess = state.storage.get_session(req.session_id)
        if sess is None:
            raise HTTPException(status_code=404, detail=f"Session {req.session_id} not found")
        state.active_session_id = int(req.session_id)
        params: Dict[str, Any] = {
            "true_tau_s": req.true_tau_s,
            "mst_tone": sess["mst_tone"] if sess["mst_tone"] is not None else 4,
            "fault": req.fault,
            "seed": req.seed,
        }
        next_tid = len(state.storage.list_session_trials(req.session_id)) + 1
        raw_res = await asyncio.to_thread(state.device.run_trial, next_tid, state.cfg, params)
        frames = raw_res.pop("frames")
        raw_res.pop("windows", None)
        saved = state.storage.save_trial(req.session_id, raw_res, asdict(state.cfg), frames)

        await state.broadcast({
            "event": "trial_completed",
            "trial": saved,
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        })
        await state.broadcast({
            "event": "result",
            "trial_id": saved["trial_id"],
            "trial": saved,
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        })
        return TrialResultResponse(**saved)

    async def _run_streaming_trial(
        run_tid: int,
        req: TrialStartRequest,
        sess: Dict[str, Any],
        abort_evt: asyncio.Event,
    ) -> None:
        params: Dict[str, Any] = {
            "true_tau_s": req.true_tau_s,
            "mst_tone": sess["mst_tone"] if sess["mst_tone"] is not None else 4,
            "fault": req.fault,
            "seed": req.seed,
        }

        async def _on_state(st: Dict[str, Any]) -> None:
            await state.broadcast({
                "event": "trial_state",
                "trial_id": run_tid,
                "state": st.get("state", "running"),
                "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            })

        async def _on_frame(fr: Dict[str, Any]) -> None:
            await state.broadcast({
                "event": "frame",
                "trial_id": run_tid,
                "frame": fr,
            })

        try:
            await _on_state({"state": "starting"})
            stream_fn = getattr(state.device, "stream_trial", None)
            if callable(stream_fn):
                raw_res = await stream_fn(
                    run_tid,
                    state.cfg,
                    params,
                    on_state=_on_state,
                    on_frame=_on_frame,
                    abort_event=abort_evt,
                )
            else:
                await _on_state({"state": "recording"})
                raw_res = await asyncio.to_thread(state.device.run_trial, run_tid, state.cfg, params)
                await _on_state({"state": "analysing"})

            if raw_res.get("status") == "incomplete":
                msg_txt = str(
                    raw_res.get("message") or "Data transfer was incomplete. Please repeat the measurement."
                )
                await state.broadcast({
                    "event": "trial_state",
                    "trial_id": run_tid,
                    "state": "incomplete",
                    "status": "incomplete",
                    "message": msg_txt,
                    "mandatory_disclaimer": MANDATORY_DISCLAIMER,
                })
                await state.broadcast({
                    "event": "incomplete",
                    "trial_id": run_tid,
                    "status": "incomplete",
                    "message": msg_txt,
                    "mandatory_disclaimer": MANDATORY_DISCLAIMER,
                })
                return

            frames = raw_res.pop("frames")
            raw_res.pop("windows", None)
            saved = state.storage.save_trial(req.session_id, raw_res, asdict(state.cfg), frames)
            await state.broadcast({
                "event": "trial_state",
                "trial_id": run_tid,
                "state": "result" if saved["passed"] else "rejected",
                "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            })
            await state.broadcast({
                "event": "result",
                "trial_id": saved["trial_id"],
                "trial": saved,
                "frames_count": len(frames),
                "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            })
        except asyncio.CancelledError:
            await state.broadcast({
                "event": "trial_state",
                "trial_id": run_tid,
                "state": "aborted",
                "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            })
        except DeviceDisconnectedError as exc:
            if isinstance(state.device, BleDevice):
                state.device.disconnect()
            payload = state.device_payload()
            await state.broadcast({"event": "device_state", "state": "disconnected", **payload})
            await state.broadcast({
                "event": "disconnected",
                "trial_id": run_tid,
                "reason": str(exc) or "Device connection lost",
                "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            })
        except IncompleteTransferError as exc:
            await state.broadcast({
                "event": "error",
                "trial_id": run_tid,
                "error_code": "incomplete_transfer",
                "message": str(exc),
                "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            })
        except Exception as exc:
            await state.broadcast({
                "event": "error",
                "trial_id": run_tid,
                "error_code": "trial_failed",
                "message": str(exc),
                "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            })
        finally:
            if state.active_trial_id == run_tid:
                state.active_trial_id = None
                state.active_trial_task = None
                state.active_abort_event = None

    @app.post("/api/v1/trials/start", response_model=TrialStartResponse, status_code=202)
    async def start_trial(req: TrialStartRequest) -> TrialStartResponse:
        sess = state.storage.get_session(req.session_id)
        if sess is None:
            raise HTTPException(status_code=404, detail=f"Session {req.session_id} not found")
        info = state.device_payload()
        if not info.get("connected", False):
            raise HTTPException(status_code=409, detail="No measurement device connected")
        if info.get("mode") == "ble" and not sess.get("consent_verified", False):
            raise HTTPException(
                status_code=403,
                detail="Consent confirmation is required before measuring on a Bluetooth sensor",
            )
        if state.active_trial_task is not None and not state.active_trial_task.done():
            raise HTTPException(status_code=409, detail="Measurement already in progress")

        run_tid = len(state.storage.list_session_trials(req.session_id)) + 1
        state.active_session_id = int(req.session_id)
        abort_evt = asyncio.Event()
        state.active_trial_id = run_tid
        state.active_abort_event = abort_evt
        state.active_trial_task = asyncio.create_task(
            _run_streaming_trial(run_tid, req, sess, abort_evt)
        )
        return TrialStartResponse(
            trial_id=run_tid,
            session_id=req.session_id,
            state="starting",
            mandatory_disclaimer=MANDATORY_DISCLAIMER,
        )

    @app.post("/api/v1/trials/{trial_id}/abort", response_model=TrialAbortResponse)
    async def abort_trial(trial_id: int) -> TrialAbortResponse:
        if state.active_trial_id == trial_id and state.active_abort_event is not None:
            state.active_abort_event.set()
            if state.active_trial_task is not None and not state.active_trial_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(state.active_trial_task), timeout=0.5)
                except asyncio.TimeoutError:
                    state.active_trial_task.cancel()
                    try:
                        await state.active_trial_task
                    except BaseException:
                        pass
                except BaseException:
                    pass
            return TrialAbortResponse(
                trial_id=trial_id,
                aborted=True,
                state="aborted",
                mandatory_disclaimer=MANDATORY_DISCLAIMER,
            )
        return TrialAbortResponse(
            trial_id=trial_id,
            aborted=False,
            state="idle",
            mandatory_disclaimer=MANDATORY_DISCLAIMER,
        )

    @app.get("/api/v1/trials/{trial_id}", response_model=TrialResultResponse)
    def get_trial(trial_id: int) -> TrialResultResponse:
        trial = state.storage.get_trial(trial_id)
        if trial is None:
            raise HTTPException(status_code=404, detail=f"Trial {trial_id} not found")
        return TrialResultResponse(**trial)

    @app.get("/api/v1/trials/{trial_id}/frames", response_model=List[SensorFrame])
    def get_trial_frames(trial_id: int) -> List[SensorFrame]:
        trial = state.storage.get_trial(trial_id)
        if trial is None:
            raise HTTPException(status_code=404, detail=f"Trial {trial_id} not found")
        return [SensorFrame(**f) for f in state.storage.get_trial_frames(trial_id)]

    @app.post("/api/v1/exports/{session_id}", response_model=ExportResponse)
    def export_session(session_id: int, req: ExportRequest) -> ExportResponse:
        if req.output_dir and ".." in Path(req.output_dir).parts:
            raise HTTPException(status_code=400, detail="Invalid output_dir path traversal")
        out_dir = Path(req.output_dir) if req.output_dir else Path("exports")
        try:
            res = export_session_dataset(state.storage, session_id, out_dir, fmt=req.format)
        except ConsentRequiredError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return ExportResponse(**res)

    @app.websocket("/api/v1/ws")
    async def websocket_stream(ws: WebSocket) -> None:
        await ws.accept()
        state.ws_clients.add(ws)
        try:
            dev_info = state.device_payload()
            await ws.send_json({
                "event": "device_state",
                "state": "connected" if dev_info.get("connected") else "disconnected",
                **dev_info,
            })
            while True:
                await asyncio.wait_for(ws.receive_text(), timeout=30.0)
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        finally:
            state.ws_clients.discard(ws)

    frontend_dir = Path(__file__).resolve().parents[3] / "frontend"
    frontend_index = frontend_dir / "index.html"
    assets_dir = frontend_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")
    css_dir = frontend_dir / "css"
    if css_dir.exists():
        app.mount("/css", StaticFiles(directory=str(css_dir)), name="frontend-css")
    js_dir = frontend_dir / "js"
    if js_dir.exists():
        app.mount("/js", StaticFiles(directory=str(js_dir)), name="frontend-js")

    def _render_ui() -> HTMLResponse:
        if not frontend_index.exists():
            raise HTTPException(status_code=404, detail="Frontend bundle not found")
        return HTMLResponse(frontend_index.read_text(encoding="utf-8"))

    for _ui_route in (
        "/",
        "/measure",
        "/records",
        "/device",
        "/help",
    ):
        app.add_api_route(_ui_route, _render_ui, methods=["GET"], include_in_schema=False)

    @app.get("/api/v1/trials", include_in_schema=False)
    def list_all_trials_ui() -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for sess in state.storage.list_sessions():
            sid = int(sess["session_id"])
            for tr in state.storage.list_session_trials(sid):
                enriched = dict(tr)
                enriched["subject_code"] = sess["subject_code"]
                enriched["source_type"] = sess["source_type"]
                enriched["consent_verified"] = sess["consent_verified"]
                enriched["mst_tone"] = sess["mst_tone"]
                enriched["hand"] = sess.get("hand")
                enriched["finger"] = sess.get("finger")
                enriched["notes"] = sess.get("notes")
                rows.append(enriched)
        rows.sort(key=lambda x: int(x["trial_id"]), reverse=True)
        return rows

    @app.get("/api/v1/sessions/{session_id}/trials", include_in_schema=False)
    def list_session_trials_ui(session_id: int) -> List[Dict[str, Any]]:
        if state.storage.get_session(session_id) is None:
            raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
        return state.storage.list_session_trials(session_id)

    if state.service_mode:
        @app.post("/api/v1/tools/calibrate", include_in_schema=False)
        def run_calibration_service(payload: Dict[str, Any]) -> Dict[str, Any]:
            import re

            raw_op = payload.get("operator_id")
            operator_id = "SERVICE" if raw_op is None else str(raw_op).strip()
            raw_dev = payload.get("device_id")
            default_dev = (
                state.device.address
                if isinstance(state.device, BleDevice) and state.device.address
                else "MYOSA-BENCH"
            )
            device_id = str(default_dev) if raw_dev is None else str(raw_dev).strip()
            if not re.match(r"^[A-Za-z0-9_-]{1,32}$", operator_id):
                raise HTTPException(
                    status_code=400,
                    detail="Enter a pseudonymous operator ID (1-32 letters, digits, - or _).",
                )
            if not device_id or len(device_id) > 64:
                raise HTTPException(status_code=400, detail="Enter a valid device ID.")
            th_rows = payload.get("thermal_rows")
            try:
                fp_rows = validate_force_pressure_rows(payload.get("force_pressure_rows", []))
                report = calibrate_bench_rows(
                    fp_rows,
                    th_rows,
                    min_points=5,
                    force_range=(1.0, 6.0),
                )
            except (ValueError, KeyError, TypeError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return state.storage.save_calibration(operator_id, device_id, fp_rows, report)

        @app.get("/api/v1/tools/calibrations", include_in_schema=False)
        def list_calibrations_service() -> List[Dict[str, Any]]:
            return state.storage.list_calibrations()

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon_noop() -> Response:
        return Response(status_code=204)

    @app.get("/api/v1/exports/{session_id}/download", include_in_schema=False)
    def download_session_csv_ui(session_id: int, fmt: str = "csv") -> FileResponse:
        out_dir = (
            Path(state.storage.db_path).resolve().parent / "exports"
            if state.storage.db_path != ":memory:"
            else Path("exports")
        )
        fmt_low = fmt.lower()
        if fmt_low not in ("csv", "parquet"):
            raise HTTPException(status_code=400, detail="Invalid export format; expected csv or parquet")
        fmt_clean = fmt_low
        media = "application/octet-stream" if fmt_clean == "parquet" else "text/csv"
        try:
            res = export_session_dataset(state.storage, session_id, out_dir, fmt=fmt_clean)
        except ConsentRequiredError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return FileResponse(res["data_path"], media_type=media, filename=Path(res["data_path"]).name)

    return app
