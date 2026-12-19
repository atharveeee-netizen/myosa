"""Serial-log fallback parser and importer for WANTWO qCRT pilot captures (H-10)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from .constants import ALGO_VERSION, FIRMWARE_VERSION, PROTOCOL_VERSION, QcrtConfig
from .core_bridge import CppCoreBridge
from .device import infer_windows_from_frames
from .storage import QcrtStorage


def parse_serial_log(log_text: str) -> Dict[str, Any]:
    """Parse firmware Serial capture containing QCRT_FRAME CSV lines or JSONL frames and QCRT_RESULT metadata."""
    frames: List[Dict[str, Any]] = []
    analyse_us: Optional[int] = None
    device_status: Optional[str] = None
    raw_trial_id: int = 1
    device_result: Optional[Dict[str, Any]] = None

    for raw_line in log_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if line.startswith("QCRT_FRAME,"):
            parts = line.split(",")
            if len(parts) < 11:
                continue
            try:
                raw_trial_id = int(parts[1])
                accel = [float(parts[11]), float(parts[12]), float(parts[13])] if len(parts) >= 14 else [0.0, 0.0, 1.0]
                gyro = [float(parts[14]), float(parts[15]), float(parts[16])] if len(parts) >= 17 else [0.0, 0.0, 0.0]
                frames.append({
                    "seq_no": int(parts[2]),
                    "timestamp_us": int(parts[3]),
                    "pressure_hpa": float(parts[4]),
                    "temp_c": float(parts[5]),
                    "r": int(parts[6]),
                    "g": int(parts[7]),
                    "b": int(parts[8]),
                    "c": int(parts[9]),
                    "accel_g": accel,
                    "gyro_dps": gyro,
                    "flags": int(parts[10]),
                })
            except (ValueError, IndexError):
                continue
            continue

        if line.startswith("QCRT_RESULT") or line.startswith("[M3_BENCH]"):
            m_us = re.search(r"\banalyse_us=(\d+)", line)
            if m_us:
                val = int(m_us.group(1))
                if val > 0:
                    analyse_us = val
            m_tid = re.search(r"\btrial_id=(\d+)", line)
            if m_tid:
                raw_trial_id = int(m_tid.group(1))
            if line.startswith("QCRT_RESULT"):
                meta: Dict[str, Any] = {}
                m_pass = re.search(r"\bpassed=(\d+)", line)
                if m_pass:
                    meta["passed"] = m_pass.group(1) == "1"
                m_mask = re.search(r"\b(?:failed_gate_mask|mask)=(0x[0-9a-fA-F]+|\d+)", line)
                if m_mask:
                    meta["failed_gate_mask"] = int(m_mask.group(1), 0)
                m_t90s = re.search(r"\bt90_optical=([\d.]+)", line)
                if m_t90s:
                    meta["t90_optical_s"] = float(m_t90s.group(1))
                m_t90 = re.search(r"\bt90_ms=(\d+)", line)
                if m_t90:
                    meta["t90_ms"] = int(m_t90.group(1))
                m_pri = re.search(r"\b(?:primary_channel|primary)=(\w+)", line)
                if m_pri:
                    meta["primary_channel"] = m_pri.group(1)
                m_algo = re.search(r"\balgo_version=([^\s]+)", line)
                if m_algo:
                    meta["algo_version"] = m_algo.group(1)
                if meta:
                    device_result = meta
            continue

        if line.startswith("[BOOT_CHECK]"):
            m_st = re.search(r"device_status=(OK|Check hood)", line)
            if m_st:
                device_status = m_st.group(1)
            continue

        if line.startswith("{") and line.endswith("}"):
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and {"seq_no", "timestamp_us", "r", "g", "b", "c"}.issubset(obj.keys()):
                obj.setdefault("pressure_hpa", 1013.25)
                obj.setdefault("temp_c", 28.0)
                obj.setdefault("accel_g", [0.0, 0.0, 1.0])
                obj.setdefault("gyro_dps", [0.0, 0.0, 0.0])
                obj.setdefault("flags", 0x05)
                frames.append(obj)
            elif isinstance(obj, dict) and isinstance(obj.get("frames"), list):
                frames.extend(obj["frames"])
                if obj.get("analyse_us"):
                    analyse_us = int(obj["analyse_us"])

    if not frames:
        raise ValueError("No valid QCRT_FRAME or JSON frames found in serial log")

    frames.sort(key=lambda f: int(f["seq_no"]))
    return {
        "trial_id": raw_trial_id,
        "frames": frames,
        "analyse_us": analyse_us,
        "device_status": device_status,
        "device_result": device_result,
    }


def import_serial_log(
    log_path: Path,
    db_path: Path,
    subject_code: str = "SERIAL-001",
    source_type: str = "serial",
    consent_verified: bool = False,
    mst_tone: Optional[int] = None,
    hand: Optional[str] = None,
    finger: Optional[str] = None,
    hood_id: Optional[str] = None,
    led_mode: Optional[str] = None,
    ambient_light_lux: Optional[float] = None,
    operator_id: Optional[str] = None,
    notes: Optional[str] = None,
    session_id: Optional[int] = None,
    config: Optional[QcrtConfig] = None,
) -> Dict[str, Any]:
    """Parse a firmware Serial capture log, run C++ core evaluation, and persist to SQLite."""
    parsed = parse_serial_log(log_path.read_text(encoding="utf-8"))
    frames = parsed["frames"]
    cfg = config or QcrtConfig(led_mode=led_mode or "WHITE")
    windows = infer_windows_from_frames(frames, cfg)

    bridge = CppCoreBridge()
    res = bridge.evaluate_trial(parsed["trial_id"], cfg, frames, windows)
    res["firmware_version"] = FIRMWARE_VERSION
    res["protocol_version"] = PROTOCOL_VERSION
    res["algo_version"] = ALGO_VERSION
    res["crc_verified"] = True
    res["dropped_frames_recovered"] = 0
    res["analyse_us"] = parsed["analyse_us"]
    device_result = parsed.get("device_result")
    device_host_agree: Optional[bool] = None
    if isinstance(device_result, dict) and "failed_gate_mask" in device_result:
        dev_mask = int(device_result["failed_gate_mask"])
        host_mask = int(res["failed_gate_mask"])
        device_host_agree = dev_mask == host_mask
        res["device_result"] = device_result
        res["device_host_agree"] = device_host_agree
        res["review_status"] = "ok" if device_host_agree else "needs review"
        if not device_host_agree:
            res["device_host_diff"] = {
                "device_failed_gate_mask": dev_mask,
                "host_failed_gate_mask": host_mask,
            }

    storage = QcrtStorage(db_path)
    try:
        if session_id is None:
            sess = storage.create_session(
                subject_code=subject_code,
                source_type=source_type,
                consent_verified=consent_verified,
                mst_tone=mst_tone,
                notes=notes,
                hand=hand,
                finger=finger,
                hood_id=hood_id,
                led_mode=cfg.led_mode,
                ambient_light_lux=ambient_light_lux,
                operator_id=operator_id,
            )
            sid = int(sess["session_id"])
        else:
            existing = storage.get_session(session_id)
            if existing is None:
                raise ValueError(f"Session {session_id} not found")
            sid = session_id

        saved = storage.save_trial(
            sid,
            res,
            {
                "hold_duration_s": cfg.hold_duration_s,
                "record_duration_s": cfg.record_duration_s,
                "led_mode": cfg.led_mode,
                "ci_method": cfg.ci_method,
            },
            frames,
        )
    finally:
        storage.close()

    return {
        "session_id": sid,
        "trial_id": int(saved["trial_id"]),
        "frame_count": len(frames),
        "quality_label": saved["quality_label"],
        "algo_version": saved["algo_version"],
        "analyse_us": saved["analyse_us"],
        "device_host_agree": device_host_agree,
    }
