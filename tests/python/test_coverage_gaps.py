"""Targeted edge-case and error-path tests for protocol, device, serial_import, run_bench, and gateway."""

from __future__ import annotations

import struct
import sys
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
sys.path.insert(0, str(ROOT / "scripts"))

import run_bench as rb  # noqa: E402
from qcrt.constants import ALGO_VERSION, QcrtConfig  # noqa: E402
from qcrt.device import BleDevice, BleGattTransport  # noqa: E402
from qcrt.gateway.app import create_app  # noqa: E402
from qcrt.protocol import (  # noqa: E402
    crc16_ccitt,
    decode_dump_chunks,
    decode_result_packet,
    encode_dump_chunks,
)
from qcrt.serial_import import import_serial_log, parse_serial_log  # noqa: E402
from qcrt.simulator import SimScenario, simulate_trial  # noqa: E402


def test_dump_chunks_mismatch_and_rejected_t0_preserved() -> None:
    frames = [
        {
            "seq_no": i,
            "timestamp_us": i * 27778,
            "pressure_hpa": 1013.25,
            "r": 100,
            "g": 110,
            "b": 90,
            "c": 200,
            "flags": 0x05,
        }
        for i in range(10)
    ]
    c1 = encode_dump_chunks(10, frames[:5], frames_per_chunk=5)
    c2_other_tid = encode_dump_chunks(11, frames[5:], frames_per_chunk=5)
    with pytest.raises(ValueError, match="Inconsistent dump chunk metadata"):
        decode_dump_chunks([c1[0], c2_other_tid[0]])

    chunks_3 = encode_dump_chunks(10, frames, frames_per_chunk=4)
    with pytest.raises(ValueError, match="Missing dump chunks"):
        decode_dump_chunks([chunks_3[0], chunks_3[2]])

    # Rejected RESULT packet still carries non-null t0_s
    from qcrt.protocol import PROTOCOL_VERSION, RESULT_PACKET_FMT

    cfg_hash = 0xAABBCCDD
    body = struct.pack(
        RESULT_PACKET_FMT[:-1],
        PROTOCOL_VERSION,
        0,          # passed_u8 = 0
        0,          # has_headline_u8 = 0
        255,        # primary_ch_u8 = NONE
        1,          # primary_gate_u8 = G1
        1,          # ci_method_u8 = moving_block
        0x0001,     # failed_gate_mask
        55,         # tid
        cfg_hash,   # cfg_hash
        0.0,        # t90_optical_s
        0.0,        # fit_ci_low_s
        0.0,        # fit_ci_high_s
        1.375,      # t0_s
        0.0,        # mean_hold_force_n
        0,          # missed_samples
        *(0.0,) * 16,
        12345,      # analyse_us_raw
    )
    pkt = body + struct.pack("<H", crc16_ccitt(body))
    dec = decode_result_packet(pkt)
    assert dec["passed"] is False
    assert dec["t90_optical_s"] is None
    assert dec["t0_s"] == pytest.approx(1.375, abs=1e-4)


def test_serial_import_skips_corrupt_line_and_detects_mask_mismatch(tmp_path: Path) -> None:
    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.8, seed=91), cfg)
    lines = ["[BOOT_CHECK] device_status=OK nvs_saved=1"]
    lines.append("QCRT_FRAME,bad,not,an,int,x,1,2,3,4,5")
    for f in sim["frames"]:
        ax, ay, az = f["accel_g"]
        gx, gy, gz = f["gyro_dps"]
        lines.append(
            f"QCRT_FRAME,7,{f['seq_no']},{f['timestamp_us']},{f['pressure_hpa']:.2f},"
            f"{f['temp_c']:.2f},{f['r']},{f['g']},{f['b']},{f['c']},{f['flags']},"
            f"{ax:.3f},{ay:.3f},{az:.3f},{gx:.2f},{gy:.2f},{gz:.2f}"
        )
    # Report impossible mask=999 so device_host_discrepancy triggers cleanly, also check hex firmware QCRT_RESULT
    hex_parsed = parse_serial_log(
        lines[10] + "\nQCRT_RESULT trial_id=42 passed=0 failed_gate_mask=0x004f t90_optical=0.0000 primary_channel=NONE algo_version=1.0.0\n"
    )
    assert hex_parsed["device_result"]["failed_gate_mask"] == 0x004F
    assert hex_parsed["device_result"]["t90_optical_s"] == 0.0
    lines.append("QCRT_RESULT trial_id=7 passed=0 mask=999 t90_ms=0 primary=NONE analyse_us=1924436")
    log_text = "\n".join(lines) + "\n"
    parsed = parse_serial_log(log_text)
    assert len(parsed["frames"]) == len(sim["frames"])
    assert parsed["device_result"]["failed_gate_mask"] == 999

    log_path = tmp_path / "cap.log"
    db_path = tmp_path / "ser.sqlite3"
    log_path.write_text(log_text, encoding="utf-8")
    summary = import_serial_log(log_path, db_path)
    assert summary["frame_count"] == len(sim["frames"])
    assert summary["device_host_agree"] is False

    from qcrt.storage import QcrtStorage
    st = QcrtStorage(db_path)
    try:
        tr = st.get_trial(summary["trial_id"])
        assert tr is not None
        assert tr["device_host_agree"] is False
        assert tr["review_status"] == "needs review"
        assert tr["device_host_diff"]["device_failed_gate_mask"] == 999
    finally:
        st.close()


def test_ble_dump_recovery_preserves_live_temp_and_imu() -> None:
    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.5, seed=77), cfg)
    frames = sim["frames"]
    frames[0]["temp_c"] = 31.25

    class PartialDropTransport(BleGattTransport):
        def execute_trial(self, address: str, trial_id: int, c: QcrtConfig) -> Dict[str, Any]:
            from qcrt.protocol import encode_frame_packet

            pkts = [encode_frame_packet(f, trial_id) for idx, f in enumerate(frames) if idx != 5]
            # Corrupt packet 10 CRC so stream skips it cleanly
            pkts[10] = pkts[10][:-1] + bytes([pkts[10][-1] ^ 0xFF])
            chunks = encode_dump_chunks(trial_id, frames, frames_per_chunk=10)
            return {
                "frame_packets": pkts,
                "result_packets": [],
                "dump_chunks": chunks,
                "dump_complete": True,
                "devinfo": f"fw=0.1.0-r0;proto=1;algo={ALGO_VERSION};device_status=OK",
            }

        def fetch_dump(self, address: str, trial_id: int) -> list[bytes]:
            return encode_dump_chunks(trial_id, frames, frames_per_chunk=10)

    dev = BleDevice(address="AA:BB:CC:DD:EE:FF", transport=PartialDropTransport())
    res = dev.run_trial(12, cfg, {})
    assert res["dropped_frames_recovered"] >= 2
    assert len(res["frames"]) == len(frames)
    # Non-dropped frame 0 keeps its live BMP180 temp_c instead of dump's 29.0 fallback
    assert res["frames"][0]["temp_c"] == pytest.approx(frames[0]["temp_c"], abs=0.2)


def test_gateway_validation_and_empty_bench_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(tmp_path / "gw.sqlite3", service_mode=True)
    client = TestClient(app)

    h = client.get("/api/v1/health").json()
    assert h["algo_version"] == ALGO_VERSION

    bad_rep = client.post("/api/v1/device/connect", json={"mode": "file_replay", "address_or_path": str(tmp_path / "nope.json")})
    assert bad_rep.status_code == 400

    bad_cfg = client.put("/api/v1/device/config", json={"force_min_n": 5.0, "force_max_n": 3.0})
    assert bad_cfg.status_code == 422

    sid = client.post(
        "/api/v1/sessions",
        json={"subject_code": "SUB_01", "source_type": "simulated", "consent_verified": False},
    ).json()["session_id"]

    bad_exp = client.post(f"/api/v1/exports/{sid}", json={"format": "csv", "output_dir": "../escape"})
    assert bad_exp.status_code == 400

    bad_dl = client.get(f"/api/v1/exports/{sid}/download?fmt=exe")
    assert bad_dl.status_code == 400

    # run_bench empty rel_errors fallback when 0 trials pass
    from qcrt.core_bridge import CppCoreBridge

    def always_fail(self: Any, trial_id: int, cfg: QcrtConfig, frames: Any, windows: Any) -> Dict[str, Any]:
        return {"passed": False, "primary_failed_gate": "G1", "primary_channel": None, "channels": {}}

    monkeypatch.setattr(CppCoreBridge, "evaluate_trial", always_fail)
    rep = rb.run_benchmark(n_trials=2, n_seeds=1, out_path=None)
    assert rep["passed_trials"] == 0
    assert rep["nfr01_pass"] is False
    assert rep["nfr02_pass"] is False
