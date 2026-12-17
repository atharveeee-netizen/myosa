"""FastAPI REST and WebSocket server matching contracts/openapi.yaml v1.0 (FR-22, FR-25)."""

from __future__ import annotations

import asyncio
from dataclasses import asdict
import math
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

import numpy as np
from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..analysis import bland_altman, compute_icc
from ..calibration import calibrate_bench_rows
from ..constants import MANDATORY_DISCLAIMER, QcrtConfig
from ..core_bridge import CppCoreBridge
from ..device import (
    BleDevice,
    BluetoothUnavailableError,
    DeviceDisconnectedError,
    DeviceInterface,
    FileReplayDevice,
    SimulatedDevice,
    scan_ble_devices,
)
from ..exporter import ConsentRequiredError, export_session_dataset
from ..simulator import SimScenario, simulate_trial
from ..storage import QcrtStorage
from .schemas import (
    ConfigAckResponse,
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
        ble_scanner: Optional[Callable[[], Any]] = None,
    ) -> None:
        self.storage = QcrtStorage(db_path)
        self.cfg = QcrtConfig()
        self.demo_mode = bool(demo_mode)
        self.ble_scanner = ble_scanner
        self.device: DeviceInterface = (
            SimulatedDevice(seed=42) if self.demo_mode else BleDevice(address="")
        )
        self.bridge = CppCoreBridge()
        self.ws_clients: Set[WebSocket] = set()
        self.active_trial_id: Optional[int] = None
        self.active_trial_task: Optional[asyncio.Task[Any]] = None
        self.active_abort_event: Optional[asyncio.Event] = None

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
    state = GatewayState(db_path, demo_mode=demo_mode, ble_scanner=ble_scanner)
    app.state.qcrt = state

    @app.get("/api/v1/health", response_model=HealthResponse)
    def get_health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            api_version="1.0.0",
            openapi_version="3.0.3",
            mandatory_disclaimer=MANDATORY_DISCLAIMER,
            demo_mode=state.demo_mode,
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
            state.device = FileReplayDevice(Path(req.address_or_path))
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
            state.active_trial_task.cancel()
        if isinstance(state.device, BleDevice):
            state.device.disconnect()
        else:
            state.device = BleDevice(address="")
        payload = state.device_payload()
        await state.broadcast({"event": "device_state", "state": "disconnected", **payload})
        await state.broadcast({"event": "disconnected", "reason": "Disconnected by user", "mandatory_disclaimer": MANDATORY_DISCLAIMER})
        return DeviceInfoResponse(**payload)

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
        src = "simulated" if req.source_type == "demo" else req.source_type
        sess = state.storage.create_session(
            subject_code=req.subject_code,
            source_type=src,
            consent_verified=req.consent_verified,
            mst_tone=req.mst_tone,
            notes=req.notes,
        )
        return SessionSummary(**sess)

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
        if state.active_trial_task is not None and not state.active_trial_task.done():
            raise HTTPException(status_code=409, detail="Measurement already in progress")

        run_tid = len(state.storage.list_session_trials(req.session_id)) + 1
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
                state.active_trial_task.cancel()
                try:
                    await state.active_trial_task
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
                rows.append(enriched)
        rows.sort(key=lambda x: int(x["trial_id"]), reverse=True)
        return rows

    @app.get("/api/v1/sessions/{session_id}/trials", include_in_schema=False)
    def list_session_trials_ui(session_id: int) -> List[Dict[str, Any]]:
        if state.storage.get_session(session_id) is None:
            raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
        return state.storage.list_session_trials(session_id)

    @app.post("/api/v1/tools/calibrate", include_in_schema=False)
    def run_calibration_ui(payload: Dict[str, Any]) -> Dict[str, Any]:
        fp_rows = payload.get("force_pressure_rows", [])
        th_rows = payload.get("thermal_rows")
        try:
            return calibrate_bench_rows(fp_rows, th_rows)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/v1/tools/bench", include_in_schema=False)
    def run_bench_ui(payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        n_trials = int((payload or {}).get("trials", 500))
        n_trials = max(6, min(500, n_trials))
        rng = np.random.default_rng(2027)
        taus = rng.uniform(1.0, 6.0, size=n_trials)

        rel_errs: List[float] = []
        cov_blk: List[bool] = []
        cov_res: List[bool] = []
        meas_t90: List[float] = []
        true_t90: List[float] = []
        tau_buckets: Dict[int, List[float]] = {k: [] for k in range(1, 7)}
        icc_rows: List[List[float]] = []

        for i in range(n_trials):
            tau = float(taus[i])
            mst = 1 + (i % 10)
            sim = simulate_trial(SimScenario(true_tau_s=tau, mst_tone=mst, seed=10000 + i), state.cfg)
            r = state.bridge.evaluate_trial(i + 1, state.cfg, sim["frames"], sim["windows"])
            if not r["passed"] or r["primary_channel"] is None:
                continue
            ch = r["channels"][r["primary_channel"]]
            re = abs(ch["tau_s"] - tau) / tau
            rel_errs.append(re)
            t90_gt = tau * math.log(10.0)
            meas_t90.append(float(ch["t90_optical_s"]))
            true_t90.append(t90_gt)
            cov_blk.append(ch["ci_block_low_s"] <= t90_gt <= ch["ci_block_high_s"])
            cov_res.append(ch["ci_residual_low_s"] <= t90_gt <= ch["ci_residual_high_s"])
            bucket = max(1, min(6, int(round(tau))))
            tau_buckets[bucket].append(re * 100.0)
            if all(r["channels"][c]["passed"] for c in ("R", "G", "B", "C")):
                icc_rows.append([float(r["channels"][c]["t90_optical_s"]) for c in ("R", "G", "B", "C")])

        ba = bland_altman(meas_t90, true_t90) if len(meas_t90) >= 2 else None
        icc = compute_icc(np.asarray(icc_rows, dtype=np.float64)) if len(icc_rows) >= 2 else None
        points = [
            {"mean": float(0.5 * (m + t)), "diff": float(m - t)}
            for m, t in zip(meas_t90[:40], true_t90[:40])
        ]
        tau_curve = [
            {"tau_s": float(k), "mean_rel_err_pct": float(np.mean(v)) if v else 0.0}
            for k, v in sorted(tau_buckets.items())
        ]

        # Run quick 4-config channel/polarizer/LED ablation on real C++17 core
        ablation_configs = [
            ("White LED + 0/90 Polarizers", "MST 1-4", 3, "WHITE", 0.0),
            ("White LED + 0/90 Polarizers", "MST 5-10", 8, "WHITE", 0.0),
            ("White LED (Unpolarized)", "MST 1-10", 5, "WHITE", 0.35),
            ("525 nm Green LED (Ablation)", "MST 5-10", 8, "GREEN_525NM", 0.0),
        ]
        ablation_rows: List[Dict[str, Any]] = []
        for label, cohort, mst, led_m, glare in ablation_configs:
            cfg_a = QcrtConfig(led_mode=led_m)
            sim_a = simulate_trial(
                SimScenario(true_tau_s=1.8, mst_tone=mst, led_mode=led_m, glare_leak_frac=glare, seed=8100 + mst),
                cfg_a,
            )
            res_a = state.bridge.evaluate_trial(1, cfg_a, sim_a["frames"], sim_a["windows"])
            pk = res_a["primary_channel"] or ("G" if led_m == "GREEN_525NM" else "C")
            ch_a = res_a["channels"][pk]
            ablation_rows.append({
                "configuration": label,
                "mst_cohort": cohort,
                "primary_channel": pk,
                "contrast_counts": float(ch_a["contrast_counts"]),
                "r2": float(ch_a["r2"]),
                "rel_tau_err_pct": abs(float(ch_a["tau_s"]) - 1.8) / 1.8 * 100.0,
            })

        return {
            "n_trials": n_trials,
            "passed_trials": len(rel_errs),
            "mean_rel_tau_error_pct": float(np.mean(rel_errs)) * 100.0 if rel_errs else 0.0,
            "p95_rel_tau_error_pct": float(np.percentile(rel_errs, 95)) * 100.0 if rel_errs else 0.0,
            "ci_block_coverage_pct": float(np.mean(cov_blk)) * 100.0 if cov_blk else 0.0,
            "ci_residual_coverage_pct": float(np.mean(cov_res)) * 100.0 if cov_res else 0.0,
            "bland_altman": ba,
            "bland_altman_points": points,
            "icc": icc,
            "tau_error_curve": tau_curve,
            "ablation_rows": ablation_rows,
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        }

    @app.get("/api/v1/tools/analysis/{session_id}", include_in_schema=False)
    def run_session_analysis_ui(session_id: int) -> Dict[str, Any]:
        trials = state.storage.list_session_trials(session_id)
        passing = [t for t in trials if t["passed"] and t["t90_optical_s"] is not None]
        out: Dict[str, Any] = {
            "session_id": session_id,
            "total_trials": len(trials),
            "passed_trials": len(passing),
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        }
        if len(passing) >= 2:
            r_vals = [float(t["channels"]["R"]["t90_optical_s"]) for t in passing]
            g_vals = [float(t["channels"]["G"]["t90_optical_s"]) for t in passing]
            b_vals = [float(t["channels"]["B"]["t90_optical_s"]) for t in passing]
            c_vals = [float(t["channels"]["C"]["t90_optical_s"]) for t in passing]
            mat = np.column_stack([r_vals, g_vals, b_vals, c_vals])
            out["icc_channels"] = compute_icc(mat)
            out["bland_altman_g_vs_c"] = bland_altman(g_vals, c_vals)
        return out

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
        fmt_clean = "parquet" if fmt.lower() == "parquet" else "csv"
        media = "application/octet-stream" if fmt_clean == "parquet" else "text/csv"
        try:
            res = export_session_dataset(state.storage, session_id, out_dir, fmt=fmt_clean)
        except ConsentRequiredError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return FileResponse(res["data_path"], media_type=media, filename=Path(res["data_path"]).name)

    return app
