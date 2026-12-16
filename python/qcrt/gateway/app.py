"""FastAPI REST and WebSocket server matching contracts/openapi.yaml v1.0 (FR-22, FR-25)."""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect

from ..constants import MANDATORY_DISCLAIMER, QcrtConfig
from ..core_bridge import CppCoreBridge
from ..device import BleDevice, DeviceInterface, FileReplayDevice, SimulatedDevice
from ..exporter import ConsentRequiredError, export_session_dataset
from ..storage import QcrtStorage
from .schemas import (
    ConfigAckResponse,
    CreateSessionRequest,
    DeviceConfigModel,
    DeviceConnectRequest,
    DeviceInfoResponse,
    ExportRequest,
    ExportResponse,
    HealthResponse,
    RunTrialRequest,
    SessionSummary,
    TrialResultResponse,
)


class GatewayState:
    def __init__(self, db_path: Path | str) -> None:
        self.storage = QcrtStorage(db_path)
        self.cfg = QcrtConfig()
        self.device: DeviceInterface = SimulatedDevice(seed=42)
        self.bridge = CppCoreBridge()
        self.ws_clients: Set[WebSocket] = set()

    async def broadcast(self, event: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        for ws in list(self.ws_clients):
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.ws_clients.discard(ws)


def create_app(db_path: Path | str = "qcrt_gateway.sqlite3") -> FastAPI:
    app = FastAPI(title="WANTWO qCRT Gateway API", version="1.0.0")
    state = GatewayState(db_path)
    app.state.qcrt = state

    @app.get("/api/v1/health", response_model=HealthResponse)
    def get_health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            api_version="1.0.0",
            openapi_version="3.0.3",
            mandatory_disclaimer=MANDATORY_DISCLAIMER,
        )

    @app.get("/api/v1/device/info", response_model=DeviceInfoResponse)
    def get_device_info() -> DeviceInfoResponse:
        return DeviceInfoResponse(**state.device.device_info(state.cfg))

    @app.post("/api/v1/device/connect", response_model=DeviceInfoResponse)
    def connect_device(req: DeviceConnectRequest) -> DeviceInfoResponse:
        if req.mode == "simulated":
            state.device = SimulatedDevice(seed=req.seed)
        elif req.mode == "file_replay":
            if not req.address_or_path:
                raise HTTPException(status_code=400, detail="address_or_path required for file_replay")
            state.device = FileReplayDevice(Path(req.address_or_path))
        elif req.mode == "ble":
            if not req.address_or_path:
                raise HTTPException(status_code=400, detail="address_or_path required for ble")
            state.device = BleDevice(req.address_or_path)
        return DeviceInfoResponse(**state.device.device_info(state.cfg))

    @app.put("/api/v1/device/config", response_model=ConfigAckResponse)
    def update_device_config(req: DeviceConfigModel) -> ConfigAckResponse:
        state.cfg.hold_duration_s = req.hold_duration_s
        state.cfg.record_duration_s = req.record_duration_s
        state.cfg.led_mode = req.led_mode
        state.cfg.ci_method = req.ci_method
        state.cfg.force_min_n = req.force_min_n
        state.cfg.force_max_n = req.force_max_n
        state.cfg.enable_g9_cold_hands = req.enable_g9_cold_hands
        state.cfg.bootstrap_seed = req.bootstrap_seed
        return ConfigAckResponse(
            config_hash=state.bridge.config_hash(state.cfg),
            config=req,
            mandatory_disclaimer=MANDATORY_DISCLAIMER,
        )

    @app.get("/api/v1/sessions", response_model=List[SessionSummary])
    def list_sessions() -> List[SessionSummary]:
        return [SessionSummary(**s) for s in state.storage.list_sessions()]

    @app.post("/api/v1/sessions", response_model=SessionSummary, status_code=201)
    def create_session(req: CreateSessionRequest) -> SessionSummary:
        sess = state.storage.create_session(
            subject_code=req.subject_code,
            source_type=req.source_type,
            consent_verified=req.consent_verified,
            mst_tone=req.mst_tone,
            notes=req.notes,
        )
        return SessionSummary(**sess)

    @app.post("/api/v1/trials/run", response_model=TrialResultResponse, status_code=201)
    async def run_trial(req: RunTrialRequest) -> TrialResultResponse:
        sess = state.storage.get_session(req.session_id)
        if sess is None:
            raise HTTPException(status_code=404, detail=f"Session {req.session_id} not found")

        params: Dict[str, Any] = {
            "true_tau_s": req.true_tau_s,
            "mst_tone": sess["mst_tone"] if sess["mst_tone"] is not None else 4,
            "fault": req.fault,
            "seed": req.seed,
        }
        next_tid = len(state.storage.list_session_trials(req.session_id)) + 1
        raw_res = state.device.run_trial(next_tid, state.cfg, params)
        frames = raw_res.pop("frames")
        raw_res.pop("windows", None)
        saved = state.storage.save_trial(req.session_id, raw_res, asdict(state.cfg), frames)

        await state.broadcast({
            "event": "trial_completed",
            "trial": saved,
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        })
        return TrialResultResponse(**saved)

    @app.get("/api/v1/trials/{trial_id}", response_model=TrialResultResponse)
    def get_trial(trial_id: int) -> TrialResultResponse:
        trial = state.storage.get_trial(trial_id)
        if trial is None:
            raise HTTPException(status_code=404, detail=f"Trial {trial_id} not found")
        return TrialResultResponse(**trial)

    @app.get("/api/v1/trials/{trial_id}/frames")
    def get_trial_frames(trial_id: int) -> List[Dict[str, Any]]:
        trial = state.storage.get_trial(trial_id)
        if trial is None:
            raise HTTPException(status_code=404, detail=f"Trial {trial_id} not found")
        return state.storage.get_trial_frames(trial_id)

    @app.post("/api/v1/exports/{session_id}", response_model=ExportResponse)
    def export_session(session_id: int, req: ExportRequest) -> ExportResponse:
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
            await ws.send_json({
                "event": "connected",
                "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            })
            while True:
                await asyncio.wait_for(ws.receive_text(), timeout=30.0)
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        finally:
            state.ws_clients.discard(ws)

    return app
