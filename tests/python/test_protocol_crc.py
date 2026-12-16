"""FR-11, FR-23: BLE frame encoding/decoding, CRC parity with C++, and dropped-frame dump recovery."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import pytest
from qcrt.constants import QcrtConfig
from qcrt.core_bridge import CppCoreBridge
from qcrt.device import SimulatedDevice
from qcrt.protocol import (
    crc16_ccitt,
    decode_dump_chunks,
    decode_frame_packet,
    detect_sequence_gaps,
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
