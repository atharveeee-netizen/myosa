#!/usr/bin/env python3
"""End-to-end 2-minute APSCON tabletop demonstration script on simulator + gateway (Proposal 3d)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from qcrt.constants import MANDATORY_DISCLAIMER
from qcrt.gateway.app import create_app


def run_demo(out_dir: Path | None = None) -> dict:
    out_dir = out_dir or (ROOT / "build" / "e2e_demo")
    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = out_dir / "demo.sqlite3"
    if db_path.exists():
        db_path.unlink()

    app = create_app(db_path, demo_mode=True)
    client = TestClient(app)

    # 1. Connect simulated MYOSA device & create pseudonymized demo session
    conn = client.post("/api/v1/device/connect", json={"mode": "simulated", "seed": 2027})
    assert conn.status_code == 200
    sess = client.post(
        "/api/v1/sessions",
        json={
            "subject_code": "DEMO_PHANTOM_01",
            "source_type": "simulated",
            "consent_verified": False,
            "mst_tone": 4,
            "notes": "APSCON 2-minute live demo script",
        },
    )
    assert sess.status_code == 201
    sid = sess.json()["session_id"]

    # 2. Trial 1: Good press (nominal tau = 1.5 s) -> PASS with t90_optical + 95% fit CI
    t_good = client.post(
        "/api/v1/trials/run",
        json={"session_id": sid, "scenario": "nominal", "true_tau_s": 1.5, "seed": 301},
    ).json()
    assert t_good["passed"] is True
    assert t_good["t90_optical_s"] is not None
    assert MANDATORY_DISCLAIMER in t_good["mandatory_disclaimer"]

    # 3. Trial 2: Deliberate loose press -> REJECT naming G1
    t_loose = client.post(
        "/api/v1/trials/run",
        json={"session_id": sid, "scenario": "loose_press", "true_tau_s": 1.5, "fault": "G1", "seed": 302},
    ).json()
    assert t_loose["passed"] is False
    assert t_loose["primary_failed_gate"] == "G1"
    assert t_loose["t90_optical_s"] is None

    # 4. Trial 3: Deliberate table tap -> REJECT naming G4
    t_tap = client.post(
        "/api/v1/trials/run",
        json={"session_id": sid, "scenario": "table_tap", "true_tau_s": 1.5, "fault": "G4", "seed": 303},
    ).json()
    assert t_tap["passed"] is False
    assert t_tap["primary_failed_gate"] == "G4"
    assert t_tap["t90_optical_s"] is None

    # 5. Export BLE/gateway log CSV + datasheet
    exp = client.post(
        f"/api/v1/exports/{sid}",
        json={"format": "csv", "output_dir": str(out_dir / "exports")},
    )
    assert exp.status_code == 200
    export_meta = exp.json()
    assert Path(export_meta["data_path"]).exists()
    assert Path(export_meta["datasheet_path"]).exists()

    summary = {
        "session_id": sid,
        "good_trial": {
            "passed": t_good["passed"],
            "primary_channel": t_good["primary_channel"],
            "t90_optical_s": t_good["t90_optical_s"],
            "fit_ci_95": [t_good["fit_ci_low_s"], t_good["fit_ci_high_s"]],
        },
        "loose_press_rejection": {
            "passed": t_loose["passed"],
            "primary_failed_gate": t_loose["primary_failed_gate"],
            "t90_optical_s": t_loose["t90_optical_s"],
        },
        "table_tap_rejection": {
            "passed": t_tap["passed"],
            "primary_failed_gate": t_tap["primary_failed_gate"],
            "t90_optical_s": t_tap["t90_optical_s"],
        },
        "export": export_meta,
        "mandatory_disclaimer": MANDATORY_DISCLAIMER,
    }
    (out_dir / "e2e_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(run_demo(), indent=2))
