"""FR-11, FR-23: BLE frame encoding/decoding, CRC parity with C++, and dropped-frame dump recovery."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import pytest
from qcrt.constants import PROTOCOL_VERSION, QcrtConfig
from qcrt.core_bridge import CppCoreBridge
from qcrt.device import BleDevice, BleGattTransport, SimulatedDevice
from qcrt.protocol import (
    BLE_OP_START,
    RESULT_PACKET_BYTES,
    crc16_ccitt,
    decode_dump_chunk_header,
    decode_dump_chunks,
    decode_frame_packet,
    decode_result_packet,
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


def _build_cpp_result_packet(
    *,
    trial_id: int,
    config_hash_int: int,
    passed: bool = True,
    has_headline: bool = True,
    primary_channel: int = 1,
    primary_failed_gate: int = 0,
    failed_gate_mask: int = 0,
) -> bytes:
    header = struct.pack(
        "<BBBBBBHIIfffffI",
        PROTOCOL_VERSION,
        1 if passed else 0,
        1 if has_headline else 0,
        primary_channel,
        primary_failed_gate,
        1,
        failed_gate_mask,
        trial_id,
        config_hash_int,
        4.15,
        3.85,
        4.45,
        0.18,
        3.95,
        2,
    )
    channels = b"".join(
        struct.pack("<ffff", 1.5 + 0.1 * k, 3.45 + 0.2 * k, 0.96 - 0.01 * k, 800.0 + 100.0 * k)
        for k in range(4)
    )
    body = header + channels + (b"\x00" * 6)
    return body + struct.pack("<H", crc16_ccitt(body))


def test_fr11_result_packet_decode_and_corruption_detection() -> None:
    """FR-11: Verify 112-byte C++ RESULT packet layout decoding, CRC checks, and failed-gate handling."""
    pkt = _build_cpp_result_packet(trial_id=91, config_hash_int=0x1234ABCD)
    assert len(pkt) == RESULT_PACKET_BYTES == 112

    dec = decode_result_packet(pkt)
    assert dec["trial_id"] == 91
    assert dec["passed"] is True
    assert dec["has_headline"] is True
    assert dec["primary_channel"] == "G"
    assert dec["primary_failed_gate"] is None
    assert dec["ci_method"] == "moving_block"
    assert dec["config_hash"] == "0x1234abcd"
    assert dec["t90_optical_s"] == pytest.approx(4.15, rel=1e-6)
    assert dec["mean_hold_force_n"] == pytest.approx(3.95, rel=1e-6)
    assert dec["missed_samples"] == 2
    assert dec["channels"]["G"]["r2"] == pytest.approx(0.95, rel=1e-6)

    failed_pkt = _build_cpp_result_packet(
        trial_id=92,
        config_hash_int=0xDEADBEEF,
        passed=False,
        has_headline=False,
        primary_channel=255,
        primary_failed_gate=4,
        failed_gate_mask=0x0008,
    )
    failed_dec = decode_result_packet(failed_pkt)
    assert failed_dec["passed"] is False
    assert failed_dec["primary_channel"] is None
    assert failed_dec["primary_failed_gate"] == "G4"
    assert failed_dec["t90_optical_s"] is None

    bad = bytearray(pkt)
    bad[20] ^= 0x01
    with pytest.raises(ValueError, match="Result packet CRC mismatch"):
        decode_result_packet(bytes(bad))
    with pytest.raises(ValueError, match="Expected 112 result bytes"):
        decode_result_packet(b"short")


def test_fr11_dump_header_and_ble_device_result_verification() -> None:
    """FR-11, FR-23: Verify dump chunk header parsing and BleDevice result_packets verification."""
    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.8, mst_tone=3, seed=404), cfg)
    frames = sim["frames"]
    dumps = encode_dump_chunks(77, frames)
    tid, idx, total, cnt = decode_dump_chunk_header(dumps[0])
    assert (tid, idx, total, cnt) == (77, 0, len(dumps), 5)

    bad_dump = bytearray(dumps[0])
    bad_dump[-1] ^= 0xFF
    with pytest.raises(ValueError, match="Dump chunk CRC mismatch"):
        decode_dump_chunk_header(bytes(bad_dump))

    cfg_hash_int = int(CppCoreBridge().config_hash(cfg), 16)
    valid_res_pkt = _build_cpp_result_packet(trial_id=77, config_hash_int=cfg_hash_int)

    class _ResultTransport(BleGattTransport):
        def __init__(self, result_pkt: bytes) -> None:
            self._result_pkt = result_pkt

        def execute_trial(self, address: str, trial_id: int, cfg: QcrtConfig) -> dict:
            return {
                "frame_packets": [encode_frame_packet(f, trial_id) for f in frames],
                "dump_chunks": [],
                "result_packets": [self._result_pkt],
                "imu_override": [{"accel_g": f["accel_g"], "gyro_dps": f["gyro_dps"]} for f in frames],
            }

    dev = BleDevice("AA:BB:CC:DD:EE:01", transport=_ResultTransport(valid_res_pkt))
    out = dev.run_trial(77, cfg)
    assert out["passed"] is True
    assert out["device_result"]["trial_id"] == 77
    assert out["device_result"]["config_hash"] == CppCoreBridge().config_hash(cfg)

    mismatch_pkt = _build_cpp_result_packet(trial_id=999, config_hash_int=cfg_hash_int)
    bad_dev = BleDevice("AA:BB:CC:DD:EE:01", transport=_ResultTransport(mismatch_pkt))
    with pytest.raises(ValueError, match="result trial_id mismatch"):
        bad_dev.run_trial(77, cfg)
