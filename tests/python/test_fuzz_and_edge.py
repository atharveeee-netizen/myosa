"""Randomized property and fuzz tests for BLE binary codecs, serial parser, and DSP parity."""

from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

from qcrt.constants import QcrtConfig  # noqa: E402
from qcrt.core_bridge import CppCoreBridge  # noqa: E402
from qcrt.protocol import (  # noqa: E402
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
from qcrt.serial_import import parse_serial_log  # noqa: E402


def test_fuzz_binary_packet_decoders_reject_arbitrary_bytes_and_bitflips() -> None:
    rng = random.Random(20261219)
    cfg = QcrtConfig()
    ctrl = encode_control_packet(0x01, 17, cfg)
    assert len(ctrl) == 20 and int.from_bytes(ctrl[-2:], "little") == crc16_ccitt(ctrl[:-2])

    frame = encode_frame_packet(
        {
            "seq_no": 12,
            "timestamp_us": 444444,
            "pressure_hpa": 1014.5,
            "temp_c": 29.1,
            "r": 120,
            "g": 210,
            "b": 90,
            "c": 450,
            "accel_g": [0.01, -0.02, 1.0],
            "gyro_dps": [0.2, -0.3, 0.1],
            "flags": 0x05,
        },
        17,
    )
    tid, dec_f = decode_frame_packet(frame)
    assert tid == 17 and dec_f["seq_no"] == 12

    for _ in range(60):
        # Single-bit corruption on frame packet must always raise ValueError
        bad = bytearray(frame)
        idx = rng.randrange(len(bad))
        bad[idx] ^= 1 << rng.randrange(8)
        with pytest.raises(ValueError):
            decode_frame_packet(bytes(bad))

    for length in (0, 1, 5, 19, 21, 35, 37, 111, 128):
        noise = bytes(rng.getrandbits(8) for _ in range(length))
        with pytest.raises(ValueError):
            decode_frame_packet(noise)

    for length in (0, 7, 23, 25, 64):
        noise = bytes(rng.getrandbits(8) for _ in range(length))
        with pytest.raises(ValueError):
            decode_state_packet(noise)
        with pytest.raises(ValueError):
            decode_result_packet(noise)
        with pytest.raises(ValueError):
            decode_dump_chunk_header(noise)


def test_fuzz_dump_roundtrip_and_sequence_gaps_randomized() -> None:
    rng = random.Random(9911)
    for trial in range(15):
        n_frames = rng.randint(5, 80)
        chunk_sz = rng.randint(1, 9)
        frames = [
            {
                "seq_no": i,
                "timestamp_us": i * 27778,
                "pressure_hpa": 1000.0 + i * 0.25,
                "r": rng.randint(10, 5000),
                "g": rng.randint(10, 5000),
                "b": rng.randint(10, 5000),
                "c": rng.randint(10, 9000),
                "flags": 0x05,
            }
            for i in range(n_frames)
        ]
        chunks = encode_dump_chunks(100 + trial, frames, frames_per_chunk=chunk_sz)
        rng.shuffle(chunks)
        tid_out, merged = decode_dump_chunks(chunks)
        assert tid_out == 100 + trial
        assert [m["seq_no"] for m in merged] == list(range(n_frames))

        drop_k = rng.randint(1, max(1, n_frames // 4))
        kept = sorted(rng.sample(range(n_frames), k=n_frames - drop_k))
        gaps = detect_sequence_gaps(kept)
        assert len(gaps) == (max(kept) - min(kept) + 1) - len(kept)


def test_fuzz_serial_parser_resists_mixed_corrupt_lines() -> None:
    rng = random.Random(5512)
    garbage = [
        "QCRT_FRAME",
        "QCRT_FRAME,1,2,NaN,inf",
        "QCRT_FRAME,1,bad_seq,100,1013.2,29.0,1,2,3,4,5",
        "{not json}",
        '{"seq_no": 1}',
        "QCRT_RESULT bad_fields=xyz",
        "[BOOT_CHECK] device_status=MAYBE",
    ]
    valid_frames = [
        f"QCRT_FRAME,9,{i},{i * 27778},1013.25,29.00,{10 + i},{20 + i},{30 + i},{40 + i},5,0.0,0.0,1.0,0.1,0.2,0.3"
        for i in range(12)
    ]
    combined = garbage + valid_frames
    rng.shuffle(combined)
    parsed = parse_serial_log("\n".join(combined) + "\n")
    assert [f["seq_no"] for f in parsed["frames"]] == list(range(12))


def test_config_hash_monotonic_with_bridge() -> None:
    bridge = CppCoreBridge()
    base = bridge.config_hash(QcrtConfig())
    assert bridge.config_hash(QcrtConfig(hold_duration_s=6.0)) != base
    assert bridge.config_hash(QcrtConfig(led_mode="GREEN_525NM")) != base
    assert bridge.config_hash(QcrtConfig(g7_mode="cnr")) != base
