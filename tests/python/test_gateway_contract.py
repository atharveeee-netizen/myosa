"""FR-20..FR-25, FR-40..FR-42: Gateway API, OpenAPI v1.0 contract alignment, FileReplay, SQLite, and exports."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import yaml
from fastapi.testclient import TestClient
from qcrt.constants import MANDATORY_DISCLAIMER
from qcrt.gateway.app import create_app


def test_fr22_openapi_contract_paths_match_gateway(tmp_path: Path) -> None:
    """FR-22: Frozen contracts/openapi.yaml paths match live FastAPI routes."""
    spec = yaml.safe_load((ROOT / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
    app = create_app(tmp_path / "gw.sqlite3")
    live_openapi = app.openapi()
    for p, methods in spec["paths"].items():
        assert p in live_openapi["paths"], f"Missing OpenAPI path {p}"
        for m in methods:
            assert m in live_openapi["paths"][p], f"Missing method {m} on {p}"


def test_fr20_fr21_fr24_fr25_end_to_end_gateway_and_consent_gate(tmp_path: Path) -> None:
    """FR-20, FR-21, FR-24, FR-25: Device modes, persistence, CSV/Parquet export, and consent gate."""
    app = create_app(tmp_path / "gw2.sqlite3", demo_mode=True)
    client = TestClient(app)

    assert client.get("/api/v1/health").json()["mandatory_disclaimer"] == MANDATORY_DISCLAIMER
    assert client.get("/api/v1/health").json()["demo_mode"] is True
    assert client.get("/api/v1/device/info").json()["mode"] == "simulated"

    # Update config
    upd = client.put("/api/v1/device/config", json={"ci_method": "moving_block", "led_mode": "WHITE"})
    assert upd.status_code == 200
    assert upd.json()["config_hash"].startswith("0x")

    # Simulated session -> export allowed without human consent
    s_sim = client.post(
        "/api/v1/sessions",
        json={"subject_code": "SIM_001", "source_type": "simulated", "consent_verified": False, "mst_tone": 5},
    ).json()
    sid_sim = s_sim["session_id"]

    tr = client.post("/api/v1/trials/run", json={"session_id": sid_sim, "true_tau_s": 1.6, "seed": 501})
    assert tr.status_code == 201
    tid = tr.json()["trial_id"]
    assert tr.json()["mandatory_disclaimer"] == MANDATORY_DISCLAIMER

    # Retrieve persisted trial & frames
    got_tr = client.get(f"/api/v1/trials/{tid}").json()
    assert got_tr["trial_id"] == tid
    frames = client.get(f"/api/v1/trials/{tid}/frames").json()
    assert len(frames) > 200

    # FileReplayDevice check (FR-20)
    replay_file = tmp_path / "replay.json"
    from qcrt.simulator import SimScenario, simulate_trial
    from qcrt.constants import QcrtConfig

    sim_raw = simulate_trial(SimScenario(true_tau_s=1.4, seed=502), QcrtConfig())
    replay_file.write_text(json.dumps({"frames": sim_raw["frames"], "windows": sim_raw["windows"]}), encoding="utf-8")
    conn_rep = client.post("/api/v1/device/connect", json={"mode": "file_replay", "address_or_path": str(replay_file)})
    assert conn_rep.status_code == 200
    assert conn_rep.json()["mode"] == "file_replay"
    tr_rep = client.post("/api/v1/trials/run", json={"session_id": sid_sim})
    assert tr_rep.status_code == 201
    assert tr_rep.json()["passed"] is True

    # CSV and Parquet exports + datasheet
    for fmt in ("csv", "parquet"):
        exp = client.post(
            f"/api/v1/exports/{sid_sim}",
            json={"format": fmt, "output_dir": str(tmp_path / f"exp_{fmt}")},
        )
        assert exp.status_code == 200
        assert Path(exp.json()["data_path"]).exists()
        assert Path(exp.json()["datasheet_path"]).exists()

    # Non-simulated session without consent -> 403 Forbidden (FR-24, F11)
    s_ble = client.post(
        "/api/v1/sessions",
        json={"subject_code": "BENCH_001", "source_type": "ble", "consent_verified": False},
    ).json()
    exp_blocked = client.post(
        f"/api/v1/exports/{s_ble['session_id']}",
        json={"format": "csv", "output_dir": str(tmp_path / "exp_blocked")},
    )
    assert exp_blocked.status_code == 403

    # Clinical UI navigation routes (Measure, Records, Device, Help)
    for route in (
        "/",
        "/measure",
        "/records",
        "/device",
        "/help",
    ):
        page = client.get(route)
        assert page.status_code == 200
        assert "WANTWO" in page.text
        assert MANDATORY_DISCLAIMER in page.text

    all_tr = client.get("/api/v1/trials")
    assert all_tr.status_code == 200
    assert len(all_tr.json()) == 2

    hist = client.get(f"/api/v1/sessions/{sid_sim}/trials")
    assert hist.status_code == 200
    assert len(hist.json()) == 2

    # Normal app removes /tools/bench, /tools/calibrate, and /tools/analysis (U-07)
    assert client.post("/api/v1/tools/bench", json={"trials": 12}).status_code == 404
    assert (
        client.post(
            "/api/v1/tools/calibrate",
            json={"force_pressure_rows": [{"hx711_force_n": 1.0, "bmp180_gauge_hpa": 14.1}]},
        ).status_code
        == 404
    )
    assert client.get(f"/api/v1/tools/analysis/{sid_sim}").status_code == 404

    dl_csv = client.get(f"/api/v1/exports/{sid_sim}/download?fmt=csv")
    assert dl_csv.status_code == 200
    assert MANDATORY_DISCLAIMER in dl_csv.text

    dl_pq = client.get(f"/api/v1/exports/{sid_sim}/download?fmt=parquet")
    assert dl_pq.status_code == 200
    assert len(dl_pq.content) > 0

    assert client.get("/favicon.ico").status_code == 204


def test_fr40_fr41_fr42_repo_artifacts_present() -> None:
    """FR-40, FR-41, FR-42: Verify CI workflow, backlog, ADRs, and M3 bring-up checklist exist."""
    for rel in (
        ".github/workflows/ci.yml",
        "backlog.json",
        "docs/PRD.md",
        "docs/TRD.md",
        "docs/LOOP.md",
        "docs/M3_BRINGUP_CHECKLIST.md",
        "docs/adr/ADR-001-t90-optical-and-primary-channel.md",
    ):
        assert (ROOT / rel).exists(), f"Missing {rel}"


def test_offline_assets_cors_and_xss_input_validation(tmp_path: Path) -> None:
    """Verify vendored offline CSS/fonts, explicit CORS policy, and stored XSS protections."""
    fe_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert "cdn.tailwindcss.com" not in fe_html
    assert "fonts.googleapis.com" not in fe_html
    assert "/assets/tailwind.css" in fe_html
    assert "/assets/fonts/fonts.css" in fe_html
    assert ".innerHTML" not in fe_html

    app = create_app(tmp_path / "sec.sqlite3")
    client = TestClient(app)

    css = client.get("/assets/tailwind.css")
    assert css.status_code == 200
    assert len(css.content) > 5000

    fonts_css = client.get("/assets/fonts/fonts.css")
    assert fonts_css.status_code == 200
    assert "/assets/fonts/" in fonts_css.text

    # Reject script injection in subject_code (HTTP 422)
    xss = client.post(
        "/api/v1/sessions",
        json={"subject_code": "<script>alert(1)</script>", "source_type": "simulated"},
    )
    assert xss.status_code == 422

    # Explicit loopback CORS only
    ok_cors = client.get("/api/v1/health", headers={"Origin": "http://127.0.0.1:8000"})
    assert ok_cors.headers.get("access-control-allow-origin") == "http://127.0.0.1:8000"
    bad_cors = client.get("/api/v1/health", headers={"Origin": "https://untrusted.example"})
    assert "access-control-allow-origin" not in bad_cors.headers


def test_u05_hardware_first_default_scan_start_abort_and_ws(tmp_path: Path) -> None:
    """U-05: Real BLE is default, --demo gates simulator routes, /device/scan & /trials/start + abort + WS work."""
    import asyncio
    from qcrt.constants import QcrtConfig
    from qcrt.simulator import SimScenario, simulate_trial

    async def fake_scan() -> list[dict]:
        return [{"name": "WANTWO-MYOSA", "address": "AA:BB:CC:DD:EE:01", "rssi": -54, "is_qcrt": True}]

    app = create_app(tmp_path / "hw.sqlite3", ble_scanner=fake_scan)
    with TestClient(app) as client:
        health = client.get("/api/v1/health").json()
        assert health["demo_mode"] is False

        info = client.get("/api/v1/device/info").json()
        assert info["mode"] == "ble"
        assert info["connected"] is False

        # Simulator / /trials/run gated behind --demo
        assert client.post("/api/v1/device/connect", json={"mode": "simulated"}).status_code == 403
        assert client.post("/api/v1/device/connect", json={"mode": "demo"}).status_code == 403
        s_hw = client.post(
            "/api/v1/sessions",
            json={"subject_code": "HW_001", "source_type": "ble", "consent_verified": True},
        ).json()
        assert client.post("/api/v1/trials/run", json={"session_id": s_hw["session_id"]}).status_code == 403

        # Device scan + connect
        scanned = client.get("/api/v1/device/scan").json()
        assert scanned["bluetooth_available"] is True
        assert scanned["devices"][0]["address"] == "AA:BB:CC:DD:EE:01"

        conn = client.post(
            "/api/v1/device/connect",
            json={"mode": "ble", "address_or_path": "AA:BB:CC:DD:EE:01"},
        )
        assert conn.status_code == 200
        assert conn.json()["connected"] is True

        # Attach fake streaming BLE transport for async start + WS events + abort test
        sim_raw = simulate_trial(SimScenario(true_tau_s=1.5, seed=901), QcrtConfig())
        from qcrt.protocol import encode_dump_chunks, encode_frame_packet

        class SlowMockTransport:
            def __init__(self) -> None:
                self.aborted = False
                self.wait_for_abort = False

            async def stream_trial(
                self,
                address: str,
                trial_id: int,
                cfg: QcrtConfig,
                on_state: object = None,
                on_frame: object = None,
                abort_event: asyncio.Event | None = None,
            ) -> dict:
                if callable(on_state):
                    await on_state({"state": "resting"})
                if self.wait_for_abort and abort_event is not None:
                    await abort_event.wait()
                    self.aborted = True
                    raise asyncio.CancelledError()
                pkts = []
                for idx, f in enumerate(sim_raw["frames"]):
                    if abort_event is not None and abort_event.is_set():
                        self.aborted = True
                        raise asyncio.CancelledError()
                    pkt = encode_frame_packet(f, trial_id)
                    pkts.append(pkt)
                    if idx < 5 and callable(on_frame):
                        await on_frame(f)
                return {
                    "frame_packets": pkts,
                    "dump_chunks": encode_dump_chunks(trial_id, sim_raw["frames"]),
                    "state_packets": [],
                    "result_packets": [],
                    "windows": sim_raw["windows"],
                    "imu_override": sim_raw["frames"],
                }

        transport = SlowMockTransport()
        app.state.qcrt.device.transport = transport

        with client.websocket_connect("/api/v1/ws") as ws:
            hello = ws.receive_json()
            assert hello["event"] in ("connected", "device_state")

            started = client.post(
                "/api/v1/trials/start",
                json={"session_id": s_hw["session_id"]},
            )
            assert started.status_code == 202
            assert started.json()["trial_id"] >= 1

            seen_events = set()
            for _ in range(30):
                ev = ws.receive_json()
                seen_events.add(ev["event"])
                if ev["event"] == "result":
                    break
            assert "trial_state" in seen_events
            assert "frame" in seen_events
            assert "result" in seen_events

        # Start second trial and abort it cleanly
        transport.wait_for_abort = True
        started2 = client.post("/api/v1/trials/start", json={"session_id": s_hw["session_id"]})
        assert started2.status_code == 202
        tid2 = started2.json()["trial_id"]
        aborted = client.post(f"/api/v1/trials/{tid2}/abort")
        assert aborted.status_code == 200
        assert aborted.json()["aborted"] is True


def test_u07_service_mode_gates_calibration_and_removes_bench_routes(tmp_path: Path) -> None:
    """U-07: Normal gateway rejects /tools/*; --service exposes guided calibration under Device only."""
    srv_app = create_app(tmp_path / "svc.sqlite3", service_mode=True)
    srv_client = TestClient(srv_app)

    health = srv_client.get("/api/v1/health").json()
    assert health["service_mode"] is True

    cal = srv_client.post(
        "/api/v1/tools/calibrate",
        json={
            "operator_id": "OP-U07",
            "device_id": "MYOSA-U07",
            "force_pressure_rows": [
                {"hx711_force_n": 1.0, "bmp180_gauge_hpa": 14.1},
                {"hx711_force_n": 2.0, "bmp180_gauge_hpa": 28.2},
                {"hx711_force_n": 3.0, "bmp180_gauge_hpa": 42.3},
                {"hx711_force_n": 4.0, "bmp180_gauge_hpa": 56.4},
                {"hx711_force_n": 5.0, "bmp180_gauge_hpa": 70.5},
            ],
        },
    )
    assert cal.status_code == 200
    assert 7.0 < cal.json()["effective_piston_area_cm2"] < 7.2
    assert srv_client.post("/api/v1/tools/bench", json={"trials": 10}).status_code == 404
    assert srv_client.get("/api/v1/tools/analysis/1").status_code == 404

    fe_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="service-calibration-card"' in fe_html


def test_u09_session_hand_finger_and_ble_consent_enforcement(tmp_path: Path) -> None:
    """U-09: Sessions store hand/finger/notes cleanly and BLE trials require verified consent."""
    app = create_app(tmp_path / "u09.sqlite3")
    with TestClient(app) as client:
        # Reject invalid hand or finger
        bad_hand = client.post(
            "/api/v1/sessions",
            json={"subject_code": "P-101", "source_type": "ble", "hand": "both", "consent_verified": True},
        )
        assert bad_hand.status_code == 422

        # Valid session without consent
        no_consent = client.post(
            "/api/v1/sessions",
            json={
                "subject_code": "P-102",
                "source_type": "ble",
                "hand": "left",
                "finger": "index",
                "notes": "Resting bench check",
                "consent_verified": False,
            },
        )
        assert no_consent.status_code == 201
        data = no_consent.json()
        assert data["hand"] == "left"
        assert data["finger"] == "index"

        # Connect fake BLE device and verify starting without consent returns 403
        conn = client.post("/api/v1/device/connect", json={"mode": "ble", "address_or_path": "AA:BB:CC:DD:EE:09"})
        assert conn.status_code == 200
        blocked = client.post("/api/v1/trials/start", json={"session_id": data["session_id"]})
        assert blocked.status_code == 403

        # Session with consent starts cleanly
        with_consent = client.post(
            "/api/v1/sessions",
            json={
                "subject_code": "P-103",
                "source_type": "ble",
                "hand": "right",
                "finger": "middle",
                "consent_verified": True,
            },
        ).json()
        assert with_consent["consent_verified"] is True
        assert with_consent["hand"] == "right"
        assert with_consent["finger"] == "middle"


def test_h01_algo_version_freeze_result_api_and_exports(tmp_path: Path) -> None:
    """H-01: ALGO_VERSION appears in C++ core, reference DSP, gateway API, and CSV/Parquet exports."""
    import csv
    import pyarrow.parquet as pq
    from qcrt.constants import ALGO_VERSION, QcrtConfig
    from qcrt.core_bridge import CppCoreBridge
    from qcrt.reference_dsp import evaluate_trial_reference
    from qcrt.simulator import SimScenario, simulate_trial

    assert ALGO_VERSION == "1.0.0"
    bridge = CppCoreBridge()
    assert bridge.algo_version() == ALGO_VERSION

    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.6, seed=1101), cfg)
    cpp_res = bridge.evaluate_trial(1, cfg, sim["frames"], sim["windows"])
    ref_res = evaluate_trial_reference(cfg, sim["frames"], sim["windows"])
    assert cpp_res["algo_version"] == ALGO_VERSION
    assert ref_res["algo_version"] == ALGO_VERSION

    app = create_app(tmp_path / "h01.sqlite3", demo_mode=True)
    with TestClient(app) as client:
        info = client.get("/api/v1/device/info").json()
        assert info["algo_version"] == ALGO_VERSION

        sid = client.post(
            "/api/v1/sessions",
            json={"subject_code": "ALG-01", "source_type": "simulated", "consent_verified": False},
        ).json()["session_id"]
        tr = client.post("/api/v1/trials/run", json={"session_id": sid, "seed": 1102}).json()
        assert tr["algo_version"] == ALGO_VERSION
        fetched = client.get(f"/api/v1/trials/{tr['trial_id']}").json()
        assert fetched["algo_version"] == ALGO_VERSION

        csv_exp = client.post(
            f"/api/v1/exports/{sid}",
            json={"format": "csv", "output_dir": str(tmp_path / "exp_csv")},
        ).json()
        with Path(csv_exp["data_path"]).open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        assert rows and rows[0]["algo_version"] == ALGO_VERSION

        pq_exp = client.post(
            f"/api/v1/exports/{sid}",
            json={"format": "parquet", "output_dir": str(tmp_path / "exp_pq")},
        ).json()
        tbl = pq.read_table(pq_exp["data_path"]).to_pylist()
        assert tbl and tbl[0]["algo_version"] == ALGO_VERSION

    freeze_doc = ROOT / "docs" / "ALGORITHM_FREEZE.md"
    assert freeze_doc.exists()
    doc_txt = freeze_doc.read_text(encoding="utf-8")
    assert ALGO_VERSION in doc_txt
    assert "config_hash" in doc_txt


def test_h05_quality_label_good_fair_rejected_api_export_and_ui(tmp_path: Path) -> None:
    """H-05: Deterministic Good/Fair/Rejected quality label in core, ref DSP, API, exports, TRD, and UI."""
    import csv
    from qcrt.constants import QcrtConfig
    from qcrt.core_bridge import CppCoreBridge
    from qcrt.reference_dsp import evaluate_trial_reference
    from qcrt.simulator import SimScenario, simulate_trial

    cfg = QcrtConfig()
    bridge = CppCoreBridge()
    sim_nom = simulate_trial(SimScenario(true_tau_s=1.6, mst_tone=4, seed=5101), cfg)
    res_good = bridge.evaluate_trial(1, cfg, sim_nom["frames"], sim_nom["windows"])
    ref_good = evaluate_trial_reference(cfg, sim_nom["frames"], sim_nom["windows"])
    assert res_good["quality_label"] == "Good"
    assert ref_good["quality_label"] == "Good"

    sim_spk = simulate_trial(SimScenario(true_tau_s=1.7, mst_tone=4, fault="OPTICAL_SPIKE", seed=5102), cfg)
    res_fair = bridge.evaluate_trial(2, cfg, sim_spk["frames"], sim_spk["windows"])
    assert res_fair["passed"] is True
    assert res_fair["quality_label"] == "Fair"

    sim_rej = simulate_trial(SimScenario(true_tau_s=1.7, mst_tone=4, fault="G1", seed=5103), cfg)
    res_rej = bridge.evaluate_trial(3, cfg, sim_rej["frames"], sim_rej["windows"])
    ref_rej = evaluate_trial_reference(cfg, sim_rej["frames"], sim_rej["windows"])
    assert res_rej["passed"] is False
    assert res_rej["quality_label"] == "Rejected"
    assert ref_rej["quality_label"] == "Rejected"

    app = create_app(tmp_path / "h05.sqlite3", demo_mode=True)
    with TestClient(app) as client:
        sid = client.post(
            "/api/v1/sessions",
            json={"subject_code": "QLB-01", "source_type": "simulated", "consent_verified": False},
        ).json()["session_id"]
        tr_g = client.post("/api/v1/trials/run", json={"session_id": sid, "seed": 5101}).json()
        tr_f = client.post("/api/v1/trials/run", json={"session_id": sid, "fault": "OPTICAL_SPIKE", "seed": 5102}).json()
        tr_r = client.post("/api/v1/trials/run", json={"session_id": sid, "fault": "G1", "seed": 5103}).json()
        assert tr_g["quality_label"] == "Good"
        assert tr_f["quality_label"] == "Fair"
        assert tr_r["quality_label"] == "Rejected"

        csv_exp = client.post(
            f"/api/v1/exports/{sid}",
            json={"format": "csv", "output_dir": str(tmp_path / "exp_q")},
        ).json()
        with Path(csv_exp["data_path"]).open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        assert [r["quality_label"] for r in rows] == ["Good", "Fair", "Rejected"]

    strings_js = (ROOT / "frontend" / "js" / "strings.js").read_text(encoding="utf-8")
    assert "Good" in strings_js and "Fair" in strings_js and "Rejected" in strings_js
    trd_txt = (ROOT / "docs" / "TRD.md").read_text(encoding="utf-8")
    assert "quality_label" in trd_txt and "provisional" in trd_txt.lower()


def test_h06_session_summary_endpoint_and_openapi(tmp_path: Path) -> None:
    """H-06: GET /api/v1/sessions/{id}/summary reports accepted/rejected counts, reasons, and min/med/max."""
    import statistics

    app = create_app(tmp_path / "h06.sqlite3", demo_mode=True)
    with TestClient(app) as client:
        assert client.get("/api/v1/sessions/999/summary").status_code == 404

        sid = client.post(
            "/api/v1/sessions",
            json={"subject_code": "SUM-01", "source_type": "simulated", "consent_verified": False},
        ).json()["session_id"]

        # Empty session before trials
        empty_sum = client.get(f"/api/v1/sessions/{sid}/summary")
        assert empty_sum.status_code == 200
        e_data = empty_sum.json()
        assert e_data["accepted_count"] == 0
        assert e_data["rejected_count"] == 0
        assert e_data["top_rejection_reasons"] == []
        assert e_data["min_refill_s"] is None
        assert e_data["median_refill_s"] is None
        assert e_data["max_refill_s"] is None

        # Run 3 accepted trials with varied tau and 3 rejected trials (G1 x2, G4 x1)
        accepted_vals = []
        for idx, tau in enumerate((1.2, 2.0, 3.0)):
            tr = client.post(
                "/api/v1/trials/run",
                json={"session_id": sid, "true_tau_s": tau, "seed": 6100 + idx},
            ).json()
            assert tr["passed"] is True
            accepted_vals.append(float(tr["t90_optical_s"]))

        for idx, flt in enumerate(("G1", "G1", "G4")):
            rej = client.post(
                "/api/v1/trials/run",
                json={"session_id": sid, "true_tau_s": 1.6, "fault": flt, "seed": 6200 + idx},
            ).json()
            assert rej["passed"] is False

        resp = client.get(f"/api/v1/sessions/{sid}/summary")
        assert resp.status_code == 200
        s = resp.json()
        assert s["session_id"] == sid
        assert s["total_trials"] == 6
        assert s["accepted_count"] == 3
        assert s["rejected_count"] == 3
        assert s["top_rejection_reasons"][0] == {"reason": "G1", "count": 2}
        assert s["top_rejection_reasons"][1] == {"reason": "G4", "count": 1}
        assert abs(s["min_refill_s"] - min(accepted_vals)) < 1e-6
        assert abs(s["median_refill_s"] - statistics.median(accepted_vals)) < 1e-6
        assert abs(s["max_refill_s"] - max(accepted_vals)) < 1e-6
        assert s["mandatory_disclaimer"] == MANDATORY_DISCLAIMER


def test_h08_device_info_startup_health_status(tmp_path: Path) -> None:
    """H-08: Device info exposes 'OK' or 'Check hood' from boot self-check."""
    from qcrt.constants import QcrtConfig
    from qcrt.device import BleDevice, BleGattTransport

    app = create_app(tmp_path / "h08.sqlite3", demo_mode=True)
    with TestClient(app) as client:
        info = client.get("/api/v1/device/info").json()
        assert info["device_status"] == "OK"

    class _HoodCheckTransport(BleGattTransport):
        def execute_trial(self, address: str, trial_id: int, cfg: QcrtConfig) -> dict:
            raise NotImplementedError

    ble = BleDevice("AA:BB:CC:DD:EE:08", transport=_HoodCheckTransport(), device_status="Check hood")
    binfo = ble.device_info(QcrtConfig())
    assert binfo["device_status"] == "Check hood"


def test_h09_platformio_native_test_env_and_ci() -> None:
    """H-09: PlatformIO [env:native] runs C++ core tests via pio test in CI with no on-target test runs."""
    pio_ini = (ROOT / "firmware" / "platformio.ini").read_text(encoding="utf-8")
    assert "[env:native]" in pio_ini
    assert "test_build_src = yes" in pio_ini
    assert "[env:esp32_myosa]" in pio_ini

    pio_runner = ROOT / "firmware" / "test" / "test_core" / "test_main.cpp"
    assert pio_runner.exists()
    assert "test_core.cpp" in pio_runner.read_text(encoding="utf-8")

    ci_yml = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "pio test -d firmware -e native" in ci_yml
    assert "pio run -d firmware -e esp32_myosa" in ci_yml
    assert "pio test -d firmware -e esp32_myosa" not in ci_yml
    assert "pio test -e esp32_myosa" not in ci_yml


def test_h10_pilot_metadata_serial_import_versioned_export_and_docs(tmp_path: Path) -> None:
    """H-10: qcrt import-serial, pilot session metadata, versioned exports, data dictionary, and checklist."""
    import csv
    from qcrt.cli import main as cli_main
    from qcrt.constants import ALGO_VERSION, EXPORT_SCHEMA_VERSION, QcrtConfig
    from qcrt.simulator import SimScenario, simulate_trial

    assert EXPORT_SCHEMA_VERSION == "1.1.0"
    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.7, mst_tone=5, seed=1010), cfg)
    lines = ["[BOOT_CHECK] device_status=OK nvs_loaded=1 nvs_saved=1 dark_c=35"]
    for f in sim["frames"]:
        lines.append(
            f"QCRT_FRAME,1,{f['seq_no']},{f['timestamp_us']},{f['pressure_hpa']:.3f},"
            f"{f['temp_c']:.2f},{f['r']},{f['g']},{f['b']},{f['c']},{f['flags']}"
        )
    lines.append(
        "QCRT_RESULT trial_id=1 passed=1 quality=Good t90_optical=3.9100 "
        "fit_ci_low=3.8100 fit_ci_high=4.0100 analyse_us=421500 config_hash=0x12345678"
    )
    log_path = tmp_path / "serial_capture.log"
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    db_path = tmp_path / "pilot.sqlite3"
    rc = cli_main([
        "import-serial",
        "--log", str(log_path),
        "--db", str(db_path),
        "--subject-code", "PLT-001",
        "--consent-verified",
        "--hood-id", "HOOD-A1",
        "--led-mode", "WHITE",
        "--ambient-light-lux", "185.5",
        "--operator-id", "OP-07",
    ])
    assert rc == 0

    app = create_app(db_path)
    with TestClient(app) as client:
        sessions = client.get("/api/v1/sessions").json()
        assert len(sessions) == 1
        s = sessions[0]
        assert s["hood_id"] == "HOOD-A1"
        assert s["led_mode"] == "WHITE"
        assert abs(s["ambient_light_lux"] - 185.5) < 1e-3
        assert s["operator_id"] == "OP-07"
        assert s["algo_version"] == ALGO_VERSION

        trials = client.get("/api/v1/trials").json()
        assert len(trials) == 1
        assert trials[0]["analyse_us"] == 421500
        assert trials[0]["algo_version"] == ALGO_VERSION

        exp = client.post(
            f"/api/v1/exports/{s['session_id']}",
            json={"format": "csv", "output_dir": str(tmp_path / "pilot_exp")},
        ).json()
        assert exp["export_schema_version"] == EXPORT_SCHEMA_VERSION
        with Path(exp["data_path"]).open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        assert rows and rows[0]["export_schema_version"] == EXPORT_SCHEMA_VERSION
        assert rows[0]["hood_id"] == "HOOD-A1"
        assert rows[0]["operator_id"] == "OP-07"
        assert rows[0]["led_mode"] == "WHITE"
        assert float(rows[0]["ambient_light_lux"]) == 185.5

    dd_doc = ROOT / "docs" / "DATA_DICTIONARY.md"
    pc_doc = ROOT / "docs" / "PILOT_CHECKLIST.md"
    assert dd_doc.exists() and pc_doc.exists()
    dd_txt = dd_doc.read_text(encoding="utf-8")
    assert "export_schema_version" in dd_txt and "hood_id" in dd_txt and "algo_version" in dd_txt
    pc_txt = pc_doc.read_text(encoding="utf-8")
    assert "import-serial" in pc_txt and "approved protocol" in pc_txt.lower()


def test_h11_hood_spec_doc_and_open_questions() -> None:
    """H-11: docs/HOOD_SPEC.md defines measurable EOI optics/mount rules and lists open mentor questions."""
    hood_doc = ROOT / "docs" / "HOOD_SPEC.md"
    assert hood_doc.exists()
    txt = hood_doc.read_text(encoding="utf-8")
    low = txt.lower()
    assert MANDATORY_DISCLAIMER in txt
    assert "1.0 cm" in low
    assert "7.1 cm" in low
    assert "0°" in txt and "90°" in txt
    assert "2 mm" in low and "acrylic" in low
    assert "light-tight" in low and "461" in txt and "G5" in txt
    assert "alignment mark" in low
    assert "70% isopropyl alcohol" in low
    assert "hood_id" in txt and "led_mode" in txt and "ambient_light_lux" in txt
    assert "open questions for mentor" in low


def test_h12_docs_trace_status_matrix_and_changelog_synced() -> None:
    """H-12: PRD, TRD, TRACE.md, ADRs, README status matrix, CHANGELOG, and .spec are updated and synced."""
    from qcrt.constants import ALGO_VERSION, EXPORT_SCHEMA_VERSION

    prd = (ROOT / "docs" / "PRD.md").read_text(encoding="utf-8")
    trd = (ROOT / "docs" / "TRD.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    trace = (ROOT / "docs" / "TRACE.md").read_text(encoding="utf-8")
    adr3 = (ROOT / "docs" / "adr" / "ADR-003-hal-and-zero-alloc-core.md").read_text(encoding="utf-8")
    adr4 = (ROOT / "docs" / "adr" / "ADR-004-ble-and-gateway-contract.md").read_text(encoding="utf-8")

    assert "HOOD_SPEC.md" in prd and "import-serial" in prd and "analyse_us" in prd
    assert "BootCheck" in trd or "boot self-check" in trd.lower()
    assert "Hampel" in trd and ALGO_VERSION in trd and "analyse_us" in trd
    # README contains hardware status markers and documentation links
    assert "Quick Start" in readme and "Status at a Glance" in readme
    assert "HOOD_SPEC.md" in readme and "DATA_DICTIONARY.md" in readme and "import-serial" in readme
    assert "v0.3.0" in changelog and "H-01" in changelog and "H-11" in changelog
    assert "import-serial" in trace and EXPORT_SCHEMA_VERSION in (ROOT / "docs" / "DATA_DICTIONARY.md").read_text(encoding="utf-8")
    assert "BootCheck" in adr3 and "import-serial" in adr4


def test_x07_settings_service_lock_session_lock_and_hash_history(tmp_path: Path) -> None:
    """X-07: Changing hold/LED/G9 requires --service, locks once session has trials, and logs config_hash changes."""
    normal_client = TestClient(create_app(tmp_path / "x07_norm.sqlite3", demo_mode=True, service_mode=False))
    # Normal mode blocks modifying hold_duration_s, led_mode, or enable_g9_cold_hands
    deny_led = normal_client.put("/api/v1/device/config", json={"led_mode": "GREEN_525NM"})
    assert deny_led.status_code == 403
    deny_hold = normal_client.put("/api/v1/device/config", json={"hold_duration_s": 7.0})
    assert deny_hold.status_code == 403
    deny_g9 = normal_client.put("/api/v1/device/config", json={"enable_g9_cold_hands": True})
    assert deny_g9.status_code == 403

    # Service mode allows edits before trials exist and logs every config_hash transition with timestamp
    svc_app = create_app(tmp_path / "x07_svc.sqlite3", demo_mode=True, service_mode=True)
    svc_client = TestClient(svc_app)
    s1 = svc_client.post(
        "/api/v1/sessions",
        json={"subject_code": "X07-A", "source_type": "simulated", "consent_verified": False},
    ).json()
    sid1 = s1["session_id"]

    upd1 = svc_client.put("/api/v1/device/config", json={"hold_duration_s": 6.0, "led_mode": "GREEN_525NM", "session_id": sid1})
    assert upd1.status_code == 200
    h1 = upd1.json()["config_hash"]
    hist = svc_client.get("/api/v1/device/config/history").json()
    assert len(hist) == 1
    assert hist[0]["new_config_hash"] == h1
    assert hist[0]["changed_at"]

    # Record a trial -> settings now locked until a new session begins
    tr = svc_client.post("/api/v1/trials/run", json={"session_id": sid1, "true_tau_s": 1.6, "seed": 707})
    assert tr.status_code == 201
    assert svc_client.get("/api/v1/device/config").json()["locked"] is True

    locked_upd = svc_client.put("/api/v1/device/config", json={"hold_duration_s": 8.0})
    assert locked_upd.status_code == 409
    assert "new session" in locked_upd.json()["detail"].lower()

    # Starting a new session (with no trials yet) unlocks settings again
    s2 = svc_client.post(
        "/api/v1/sessions",
        json={"subject_code": "X07-B", "source_type": "simulated", "consent_verified": False},
    ).json()
    sid2 = s2["session_id"]
    upd2 = svc_client.put("/api/v1/device/config", json={"hold_duration_s": 7.0, "session_id": sid2})
    assert upd2.status_code == 200
    assert upd2.json()["config_hash"] != h1
    hist2 = svc_client.get("/api/v1/device/config/history").json()
    # History is chronological (oldest first); the UI reverses it for display.
    assert len(hist2) == 2
    assert hist2[0]["new_config_hash"] == h1
    assert hist2[1]["old_config_hash"] == h1



