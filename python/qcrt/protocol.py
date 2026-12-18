"""BLE GATT binary protocol encoder/decoder and CRC-16/CCITT-FALSE matching core/protocol.cpp."""

from __future__ import annotations

import struct
from typing import Any, Dict, List, Tuple

from .constants import CHANNELS, CI_METHOD_TO_INT, GATE_NAMES, LED_MODE_TO_INT, PROTOCOL_VERSION, QcrtConfig

BLE_SVC_UUID = "4fafc201-1fb5-459e-8fcc-c5c9c331914b"
BLE_CHAR_CONTROL_UUID = "4fafc201-1fb5-459e-8fcc-c5c9c331914c"
BLE_CHAR_STATE_UUID = "4fafc201-1fb5-459e-8fcc-c5c9c331914d"
BLE_CHAR_FRAME_UUID = "4fafc201-1fb5-459e-8fcc-c5c9c331914e"
BLE_CHAR_RESULT_UUID = "4fafc201-1fb5-459e-8fcc-c5c9c331914f"
BLE_CHAR_DUMP_UUID = "4fafc201-1fb5-459e-8fcc-c5c9c3319150"
BLE_CHAR_DEVINFO_UUID = "4fafc201-1fb5-459e-8fcc-c5c9c3319151"

BLE_OP_START = 0x01
BLE_OP_ABORT = 0x02
BLE_OP_SET_CONFIG = 0x03
BLE_OP_REQUEST_DUMP = 0x04
BLE_OP_PING = 0x05

STATE_PACKET_FMT = "<BBIIIfHHH"
STATE_PACKET_BYTES = struct.calcsize(STATE_PACKET_FMT)
assert STATE_PACKET_BYTES == 24

CONTROL_PACKET_FMT = "<BBIffBBBBH"
CONTROL_PACKET_BYTES = struct.calcsize(CONTROL_PACKET_FMT)
assert CONTROL_PACKET_BYTES == 20

FRAME_PACKET_FMT = "<BBIIQfHHHHhHH"
FRAME_PACKET_BYTES = struct.calcsize(FRAME_PACKET_FMT)
assert FRAME_PACKET_BYTES == 36

DUMP_HEADER_FMT = "<BBIIHHH"
DUMP_HEADER_BYTES = 12
DUMP_ITEM_FMT = "<IQfHHHHH"
DUMP_ITEM_BYTES = struct.calcsize(DUMP_ITEM_FMT)
assert DUMP_ITEM_BYTES == 26
RESULT_HEADER_FMT = "<BBBBBBHIIfffffI"
RESULT_CHANNEL_FMT = "<ffff"
RESULT_PACKET_FMT = "<BBBBBBHIIfffffI" + ("ffff" * 4) + "I2xH"
RESULT_PACKET_BYTES = struct.calcsize(RESULT_PACKET_FMT)
assert RESULT_PACKET_BYTES == 112

INT_TO_CI_METHOD = {v: k for k, v in CI_METHOD_TO_INT.items()}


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


def decode_dump_chunk_header(raw: bytes) -> Tuple[int, int, int, int]:
    """Validate CRC-16 and header of a dump chunk; return (trial_id, chunk_idx, total_chunks, count)."""
    if len(raw) < DUMP_HEADER_BYTES + 2:
        raise ValueError(f"Expected >= {DUMP_HEADER_BYTES + 2} dump chunk bytes, got {len(raw)}")
    expected_crc = crc16_ccitt(raw[:-2])
    actual_crc = struct.unpack("<H", raw[-2:])[0]
    if expected_crc != actual_crc:
        raise ValueError("Dump chunk CRC mismatch")
    ver, pkt_type, tid, idx, total, count = struct.unpack("<BBIHHH", raw[:DUMP_HEADER_BYTES])
    if ver != PROTOCOL_VERSION or pkt_type != 0x04:
        raise ValueError("Invalid dump chunk header")
    expected_len = DUMP_HEADER_BYTES + count * DUMP_ITEM_BYTES + 2
    if len(raw) != expected_len:
        raise ValueError(f"Dump chunk length mismatch: expected {expected_len}, got {len(raw)}")
    return tid, idx, total, count


def decode_dump_chunks(chunks: List[bytes]) -> Tuple[int, List[Dict[str, Any]]]:
    if not chunks:
        raise ValueError("No dump chunks received")
    parsed: Dict[int, List[Dict[str, Any]]] = {}
    expected_total = None
    trial_id_ref = None
    for raw in chunks:
        tid, idx, total, count = decode_dump_chunk_header(raw)
        if expected_total is None:
            expected_total = total
            trial_id_ref = tid
        elif total != expected_total or tid != trial_id_ref:
            raise ValueError(f"Inconsistent dump chunk metadata: expected trial={trial_id_ref} total={expected_total}, got trial={tid} total={total}")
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
        if idx not in parsed:
            raise ValueError(f"Missing dump chunk index {idx} of {expected_total}")
        merged.extend(parsed[idx])
    return trial_id_ref, merged


def detect_sequence_gaps(seq_numbers: List[int]) -> List[int]:
    if not seq_numbers:
        return []
    seen = set(seq_numbers)
    lo, hi = min(seq_numbers), max(seq_numbers)
    return [s for s in range(lo, hi + 1) if s not in seen]


def encode_control_packet(
    opcode: int,
    trial_id: int = 0,
    cfg: QcrtConfig | None = None,
) -> bytes:
    """Encode a 20-byte CRC-protected BLE CONTROL write packet matching MyosaHal."""
    c = cfg or QcrtConfig()
    body = struct.pack(
        "<BBIffBBBB",
        PROTOCOL_VERSION,
        int(opcode),
        int(trial_id),
        float(c.hold_duration_s),
        float(c.record_duration_s),
        int(LED_MODE_TO_INT[c.led_mode]),
        int(CI_METHOD_TO_INT[c.ci_method]),
        1 if c.enable_g9_cold_hands else 0,
        0,
    )
    return body + struct.pack("<H", crc16_ccitt(body))


def decode_state_packet(packet: bytes) -> Dict[str, Any]:
    if len(packet) != STATE_PACKET_BYTES:
        raise ValueError(f"Expected {STATE_PACKET_BYTES} state bytes, got {len(packet)}")
    ver, state_u8, tid, cfg_hash, elapsed_ms, pressure_hpa, gate_mask, _res, crc = struct.unpack(
        STATE_PACKET_FMT, packet
    )
    if ver != PROTOCOL_VERSION:
        raise ValueError("Unsupported state packet version")
    if crc != crc16_ccitt(packet[:-2]):
        raise ValueError("State packet CRC mismatch")
    return {
        "state": state_u8,
        "trial_id": tid,
        "config_hash": f"0x{cfg_hash:08x}",
        "elapsed_ms": elapsed_ms,
        "live_pressure_hpa": float(pressure_hpa),
        "failed_gate_mask": gate_mask,
    }


def decode_result_packet(packet: bytes) -> Dict[str, Any]:
    """Decode a 112-byte CRC-protected BLE RESULT notification matching core/protocol.cpp."""
    if len(packet) != RESULT_PACKET_BYTES:
        raise ValueError(f"Expected {RESULT_PACKET_BYTES} result bytes, got {len(packet)}")
    unpacked = struct.unpack(RESULT_PACKET_FMT, packet)
    (
        ver,
        passed_u8,
        has_headline_u8,
        primary_ch_u8,
        primary_gate_u8,
        ci_method_u8,
        failed_gate_mask,
        tid,
        cfg_hash,
        t90_optical_s,
        fit_ci_low_s,
        fit_ci_high_s,
        t0_s,
        mean_hold_force_n,
        missed_samples,
    ) = unpacked[:15]
    analyse_us_raw = unpacked[-2]
    crc = unpacked[-1]
    if ver != PROTOCOL_VERSION:
        raise ValueError("Unsupported result packet version")
    expected_crc = crc16_ccitt(packet[:-2])
    if crc != expected_crc:
        raise ValueError(f"Result packet CRC mismatch: expected 0x{expected_crc:04x}, got 0x{crc:04x}")

    has_headline = bool(has_headline_u8)
    channels_data = unpacked[15:-2]
    channels: Dict[str, Dict[str, float]] = {}
    for idx, ch_name in enumerate(CHANNELS):
        base = idx * 4
        channels[ch_name] = {
            "tau_s": float(channels_data[base]),
            "t90_optical_s": float(channels_data[base + 1]),
            "r2": float(channels_data[base + 2]),
            "contrast_counts": float(channels_data[base + 3]),
        }

    return {
        "trial_id": tid,
        "passed": bool(passed_u8),
        "has_headline": has_headline,
        "primary_channel": CHANNELS[primary_ch_u8] if primary_ch_u8 < len(CHANNELS) else None,
        "primary_failed_gate": GATE_NAMES.get(primary_gate_u8),
        "ci_method": INT_TO_CI_METHOD.get(ci_method_u8, "moving_block"),
        "failed_gate_mask": failed_gate_mask,
        "config_hash": f"0x{cfg_hash:08x}",
        "t90_optical_s": float(t90_optical_s) if has_headline else None,
        "fit_ci_low_s": float(fit_ci_low_s) if has_headline else None,
        "fit_ci_high_s": float(fit_ci_high_s) if has_headline else None,
        "t0_s": round(float(t0_s), 4),
        "mean_hold_force_n": float(mean_hold_force_n),
        "missed_samples": missed_samples,
        "analyse_us": int(analyse_us_raw) if analyse_us_raw > 0 else None,
        "channels": channels,
    }
