"""BLE GATT binary protocol encoder/decoder and CRC-16/CCITT-FALSE matching core/protocol.cpp."""

from __future__ import annotations

import struct
from typing import Any, Dict, List, Tuple

from .constants import PROTOCOL_VERSION

FRAME_PACKET_FMT = "<BBIIQfHHHHhHH"
FRAME_PACKET_BYTES = struct.calcsize(FRAME_PACKET_FMT)
assert FRAME_PACKET_BYTES == 36

DUMP_HEADER_FMT = "<BBIIHHH"
DUMP_HEADER_BYTES = 12
DUMP_ITEM_FMT = "<IQfHHHHH"
DUMP_ITEM_BYTES = struct.calcsize(DUMP_ITEM_FMT)
assert DUMP_ITEM_BYTES == 26


def crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def encode_frame_packet(frame: Dict[str, Any], trial_id: int) -> bytes:
    temp_x100 = max(-32768, min(32767, int(round(float(frame["temp_c"]) * 100.0))))
    payload = struct.pack(
        "<BBIIQfHHHHhH",
        PROTOCOL_VERSION,
        0x01,
        int(trial_id),
        int(frame["seq_no"]),
        int(frame["timestamp_us"]),
        float(frame["pressure_hpa"]),
        int(frame["r"]),
        int(frame["g"]),
        int(frame["b"]),
        int(frame["c"]),
        temp_x100,
        int(frame["flags"]),
    )
    crc = crc16_ccitt(payload)
    return payload + struct.pack("<H", crc)


def decode_frame_packet(packet: bytes) -> Tuple[int, Dict[str, Any]]:
    if len(packet) != FRAME_PACKET_BYTES:
        raise ValueError(f"Expected {FRAME_PACKET_BYTES} bytes, got {len(packet)}")
    ver, pkt_type, trial_id, seq_no, ts_us, p_hpa, r, g, b, c, t_x100, flags, crc = struct.unpack(
        FRAME_PACKET_FMT, packet
    )
    if ver != PROTOCOL_VERSION or pkt_type != 0x01:
        raise ValueError("Unsupported frame packet version or type")
    expected_crc = crc16_ccitt(packet[:-2])
    if crc != expected_crc:
        raise ValueError(f"CRC mismatch: expected 0x{expected_crc:04x}, got 0x{crc:04x}")
    return trial_id, {
        "seq_no": seq_no,
        "timestamp_us": ts_us,
        "pressure_hpa": float(p_hpa),
        "temp_c": float(t_x100) / 100.0,
        "r": r,
        "g": g,
        "b": b,
        "c": c,
        "accel_g": [0.0, 0.0, 1.0],
        "gyro_dps": [0.0, 0.0, 0.0],
        "flags": flags,
    }


def encode_dump_chunks(
    trial_id: int,
    frames: List[Dict[str, Any]],
    frames_per_chunk: int = 5,
) -> List[bytes]:
    if not frames:
        return []
    chunks_list = [frames[i:i + frames_per_chunk] for i in range(0, len(frames), frames_per_chunk)]
    total = len(chunks_list)
    out: List[bytes] = []
    for idx, chunk in enumerate(chunks_list):
        parts = [struct.pack("<BBIHHH", PROTOCOL_VERSION, 0x04, trial_id, idx, total, len(chunk))]
        for f in chunk:
            parts.append(
                struct.pack(
                    DUMP_ITEM_FMT,
                    int(f["seq_no"]),
                    int(f["timestamp_us"]),
                    float(f["pressure_hpa"]),
                    int(f["r"]),
                    int(f["g"]),
                    int(f["b"]),
                    int(f["c"]),
                    int(f["flags"]),
                )
            )
        body = b"".join(parts)
        out.append(body + struct.pack("<H", crc16_ccitt(body)))
    return out


def decode_dump_chunks(chunks: List[bytes]) -> Tuple[int, List[Dict[str, Any]]]:
    if not chunks:
        raise ValueError("No dump chunks received")
    parsed: Dict[int, List[Dict[str, Any]]] = {}
    expected_total = None
    trial_id_ref = None
    for raw in chunks:
        expected_crc = crc16_ccitt(raw[:-2])
        actual_crc = struct.unpack("<H", raw[-2:])[0]
        if expected_crc != actual_crc:
            raise ValueError("Dump chunk CRC mismatch")
        ver, pkt_type, tid, idx, total, count = struct.unpack("<BBIHHH", raw[:DUMP_HEADER_BYTES])
        if ver != PROTOCOL_VERSION or pkt_type != 0x04:
            raise ValueError("Invalid dump chunk header")
        expected_total = total
        trial_id_ref = tid
        items: List[Dict[str, Any]] = []
        offset = DUMP_HEADER_BYTES
        for _ in range(count):
            seq, ts_us, p_hpa, r, g, b, c, flags = struct.unpack(
                DUMP_ITEM_FMT, raw[offset:offset + DUMP_ITEM_BYTES]
            )
            items.append({
                "seq_no": seq,
                "timestamp_us": ts_us,
                "pressure_hpa": float(p_hpa),
                "temp_c": 29.0,
                "r": r,
                "g": g,
                "b": b,
                "c": c,
                "accel_g": [0.0, 0.0, 1.0],
                "gyro_dps": [0.0, 0.0, 0.0],
                "flags": flags,
            })
            offset += DUMP_ITEM_BYTES
        parsed[idx] = items
    assert expected_total is not None and trial_id_ref is not None
    if len(parsed) != expected_total:
        raise ValueError(f"Missing dump chunks: got {len(parsed)} of {expected_total}")
    merged: List[Dict[str, Any]] = []
    for idx in range(expected_total):
        merged.extend(parsed[idx])
    return trial_id_ref, merged


def detect_sequence_gaps(seq_numbers: List[int]) -> List[int]:
    if not seq_numbers:
        return []
    seen = set(seq_numbers)
    lo, hi = min(seq_numbers), max(seq_numbers)
    return [s for s in range(lo, hi + 1) if s not in seen]
