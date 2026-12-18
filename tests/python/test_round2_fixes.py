"""Round 2: configuration guards and a hardware-first end-to-end flow on a mock BLE transport."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

from fastapi.testclient import TestClient
from qcrt.constants import QcrtConfig
from qcrt.device import BleDevice, BleGattTransport
from qcrt.gateway.app import create_app
from qcrt.protocol import encode_dump_chunks, encode_frame_packet
from qcrt.simulator import SimScenario, simulate_trial


def test_normal_mode_rejects_every_measurement_setting_change_but_allows_unchanged(tmp_path: Path) -> None:
    """Any change to the measurement configuration needs --service, not only hold/LED/G9."""
    client = TestClient(create_app(tmp_path / "norm.sqlite3", demo_mode=True, service_mode=False))
    current = client.get("/api/v1/device/config").json()["config"]

    same = client.put("/api/v1/device/config", json=current)
    assert same.status_code == 200

    for field, value in (
        ("force_max_n", current["force_max_n"] + 0.5),
        ("force_min_n", max(0.5, current["force_min_n"] - 0.5)),
        ("g7_min_cnr", current["g7_min_cnr"] + 1.0),
        ("enable_spike_rejection", not current["enable_spike_rejection"]),
        ("bootstrap_seed", int(current["bootstrap_seed"]) + 1),
    ):
        body = dict(current)
        body[field] = value
        denied = client.put("/api/v1/device/config", json=body)
        assert denied.status_code == 403, f"{field} change was not blocked in normal mode"
        assert "service mode" in denied.json()["detail"].lower()
    assert client.get("/api/v1/device/config").json()["config"] == current


def test_service_mode_cannot_change_settings_while_a_measurement_is_running(tmp_path: Path) -> None:
    app = create_app(tmp_path / "svc.sqlite3", demo_mode=True, service_mode=True)
    client = TestClient(app)
    current = client.get("/api/v1/device/config").json()["config"]
    changed = dict(current)
    changed["hold_duration_s"] = 6.0

    app.state.qcrt.active_trial_id = 123  # a measurement is in progress
    busy = client.put("/api/v1/device/config", json=changed)
    assert busy.status_code == 409
    assert "in progress" in busy.json()["detail"].lower()

    app.state.qcrt.active_trial_id = None
    ok = client.put("/api/v1/device/config", json=changed)
    assert ok.status_code == 200
    assert ok.json()["config"]["hold_duration_s"] == 6.0


class _MockTransport(BleGattTransport):
    """Delivers a complete simulated trial, with a few dropped stream frames recovered from the dump."""

    def __init__(self, frames: list[dict]) -> None:
        self._frames = frames

    def execute_trial(self, address: str, trial_id: int, cfg: QcrtConfig) -> dict:
        stream = [encode_frame_packet(f, trial_id) for i, f in enumerate(self._frames) if i % 20 != 7]
        return {"frame_packets": stream, "dump_chunks": encode_dump_chunks(trial_id, self._frames)}


def test_x09_hardware_mode_connect_start_stream_result_records_and_export(tmp_path: Path) -> None:
    """X-09: no demo flag, mock BLE transport: connect, start, live events, result, Records, export."""
    frames = simulate_trial(SimScenario(true_tau_s=1.6, mst_tone=4, seed=909), QcrtConfig())["frames"]
    app = create_app(tmp_path / "x09.sqlite3")  # hardware mode is the default (no demo flag)
    with TestClient(app) as client:
        assert client.get("/api/v1/health").json()["demo_mode"] is False

        conn = client.post("/api/v1/device/connect", json={"mode": "ble", "address_or_path": "AA:BB:CC:DD:EE:09"})
        assert conn.status_code == 200 and conn.json()["connected"] is True
        assert isinstance(app.state.qcrt.device, BleDevice)
        app.state.qcrt.device.transport = _MockTransport(frames)

        # BLE sessions require verified consent.
        no_consent_sid = client.post(
            "/api/v1/sessions", json={"subject_code": "X09-00", "source_type": "ble", "consent_verified": False}
        ).json()["session_id"]
        refused = client.post("/api/v1/trials/start", json={"session_id": no_consent_sid})
        assert refused.status_code in (400, 403, 409, 422), refused.text
        sid = client.post(
            "/api/v1/sessions", json={"subject_code": "X09-01", "source_type": "ble", "consent_verified": True}
        ).json()["session_id"]

        with client.websocket_connect("/api/v1/ws") as ws:
            ws.receive_json()
            start = client.post("/api/v1/trials/start", json={"session_id": sid})
            assert start.status_code == 202
            events: list[dict] = []
            for _ in range(2000):
                ev = ws.receive_json()
                events.append(ev)
                if ev.get("event") in ("result", "error", "incomplete", "disconnected"):
                    break
        assert events[-1]["event"] == "result", events[-1]
        assert events[-1]["trial"]["t90_optical_s"] is not None
        assert "mandatory_disclaimer" in events[-1]

        trials = client.get(f"/api/v1/sessions/{sid}/trials").json()
        assert len(trials) == 1
        assert trials[0]["crc_verified"] is True
        assert trials[0]["dropped_frames_recovered"] > 0  # stream gaps were filled from the dump
        assert trials[0]["review_status"] != "needs_review" or trials[0]["device_host_agree"] is False

        export = client.post(
            f"/api/v1/exports/{sid}", json={"format": "csv", "output_dir": str(tmp_path / "exports")}
        )
        assert export.status_code == 200, export.text
        assert list((tmp_path / "exports").rglob("*.csv"))
