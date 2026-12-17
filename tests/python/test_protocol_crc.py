"""FR-11, FR-23: BLE frame encoding/decoding, CRC parity with C++, and dropped-frame dump recovery."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import pytest
from qcrt.constants import QcrtConfig
from qcrt.core_bridge import CppCoreBridge
from qcrt.device import BleDevice, BleGattTransport, SimulatedDevice
from qcrt.protocol import (
    BLE_OP_START,
    crc16_ccitt,
    decode_dump_chunks,
    decode_frame_packet,
    decode_state_packet,
    detect_sequence_gaps,
    encode_control_packet,
    encode_dump_chunks,
    encode_frame_packet,
)
from qcrt.simulator import SimScenario, simulate_trial


def test_fr11_crc_parity_with_cpp_and_packet_roundtrip() -> None:
    """FR-11: Python CRC-16/CCITT-FALSE matches C++ core and detects single-bit corruption."""
    bridge = CppCoreBridge()
    sample = b"123456789"
    assert crc16_ccitt(sample) == bridge.crc16_ccitt(sample) == 0x29B1

    sim = simulate_trial(SimScenario(seed=401), QcrtConfig())
    f = sim["frames"][10]
    pkt = encode_frame_packet(f, trial_id=99)
    tid, dec = decode_frame_packet(pkt)
    assert tid == 99
    assert dec["seq_no"] == f["seq_no"]
    assert dec["c"] == f["c"]
    assert dec["flags"] == f["flags"]

    corrupt = bytearray(pkt)
    corrupt[5] ^= 0x80
    with pytest.raises(ValueError, match="CRC mismatch"):
        decode_frame_packet(bytes(corrupt))


def test_fr23_dropped_notification_recovery_via_trial_dump() -> None:
    """FR-23: Dropped stream notifications trigger chunked dump recovery with CRC verification."""
    sim = simulate_trial(SimScenario(seed=402), QcrtConfig())
    frames = sim["frames"]
    dropped_seqs = [f["seq_no"] for i, f in enumerate(frames) if i % 10 != 1]
    gaps = detect_sequence_gaps(dropped_seqs)
    assert len(gaps) > 10

    chunks = encode_dump_chunks(trial_id=55, frames=frames)
    tid, recovered = decode_dump_chunks(chunks)
    assert tid == 55
    assert len(recovered) == len(frames)

    dev = SimulatedDevice(seed=402, drop_every_n=10)
    res = dev.run_trial(55, QcrtConfig())
    assert res["crc_verified"] is True
    assert res["dropped_frames_recovered"] == len(gaps)
    assert res["passed"] is True


def test_fr11_fr20_fr23_ble_device_mock_gatt_and_control_crc() -> None:
    """FR-11, FR-20, FR-23: Verify BleDevice over mock GATT notifications, gap dump recovery, and control CRC."""
    cfg = QcrtConfig()
    ctrl = encode_control_packet(BLE_OP_START, trial_id=88, cfg=cfg)
    assert len(ctrl) == 20
    assert crc16_ccitt(ctrl[:-2]) == int.from_bytes(ctrl[-2:], "little")

    sim = simulate_trial(SimScenario(true_tau_s=1.6, mst_tone=4, seed=403), cfg)
    frames = sim["frames"]

    class _MockGattTransport(BleGattTransport):
        def execute_trial(self, address: str, trial_id: int, cfg: QcrtConfig) -> dict:
            assert address == "AA:BB:CC:DD:EE:FF"
            stream = [encode_frame_packet(f, trial_id) for i, f in enumerate(frames) if i % 12 != 3]
            dumps = encode_dump_chunks(trial_id, frames)
            return {
                "frame_packets": stream,
                "dump_chunks": dumps,
                "imu_override": [{"accel_g": f["accel_g"], "gyro_dps": f["gyro_dps"]} for f in frames],
            }

    ble_dev = BleDevice("AA:BB:CC:DD:EE:FF", transport=_MockGattTransport())
    res = ble_dev.run_trial(88, cfg)
    assert res["crc_verified"] is True
    assert res["dropped_frames_recovered"] > 0
    assert res["passed"] is True
    assert res["t90_optical_s"] is not None
    # Verify C++ state packet CRC decode parity
    bridge = CppCoreBridge()
    assert bridge.config_hash(cfg) == ble_dev.device_info(cfg)["config_hash"]
    with pytest.raises(ValueError, match="state bytes"):
        decode_state_packet(b"short")
