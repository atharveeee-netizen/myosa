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
    app = create_app(tmp_path / "gw2.sqlite3")
    client = TestClient(app)

    assert client.get("/api/v1/health").json()["mandatory_disclaimer"] == MANDATORY_DISCLAIMER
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

    # Wired Google Stitch frontend (all 5 screens) & UI helper endpoints
    for route in (
        "/",
        "/live-trial-runner/LiveTrialRunner.html",
        "/trial-history/TrialHistory.html",
        "/analysis-ablations/AnalysisAblations.html",
        "/device-calibration/DeviceCalibration.html",
        "/how-it-works/HowItWorks.html",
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

    bench = client.post("/api/v1/tools/bench", json={"trials": 12})
    assert bench.status_code == 200
    b_json = bench.json()
    assert b_json["n_trials"] == 12
    assert len(b_json["ablation_rows"]) == 4
    assert b_json["mean_rel_tau_error_pct"] < 5.0

    cal = client.post(
        "/api/v1/tools/calibrate",
        json={
            "force_pressure_rows": [
                {"hx711_force_n": 1.0, "bmp180_gauge_hpa": 14.1},
                {"hx711_force_n": 3.0, "bmp180_gauge_hpa": 42.3},
                {"hx711_force_n": 5.0, "bmp180_gauge_hpa": 70.5},
            ]
        },
    )
    assert cal.status_code == 200
    assert 7.0 < cal.json()["effective_piston_area_cm2"] < 7.2

    ana = client.get(f"/api/v1/tools/analysis/{sid_sim}")
    assert ana.status_code == 200
    assert ana.json()["passed_trials"] == 2
    assert "icc_channels" in ana.json()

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
