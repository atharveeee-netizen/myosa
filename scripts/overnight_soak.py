#!/usr/bin/env python3
"""Hands-off overnight ESP32, sensor, NimBLE GATT, and gateway soak runner.

Runs non-destructive hardware endurance cycles on a connected MYOSA ESP32 unit:
  1. DTR/RTS hardware reset + NVS boot self-check + BLE re-advertising recovery.
  2. Periodic serial diagnostic cycles ('i', 'd', 's', 'b') tracking I2C NACKs,
     FreeRTOS heap/stack high-water marks, BMP180 pressure/temperature drift,
     APDS9960 dark levels, and on-device esp_timer analyse_us.
  3. Periodic live BLE GATT + FastAPI gateway cycles (connect, DEVINFO, START,
     full press-timeout RESULT parity + CRC + CSV export, and ABORT recovery).

Flushes raw.log, soak_metrics.jsonl, report.json, and report.md after every cycle
into hardware_logs/ (gitignored) so partial runs remain intact.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import signal
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
sys.path.insert(0, str(ROOT / "scripts"))

import bringup_capture as bc  # noqa: E402
from qcrt.device import scan_ble_devices  # noqa: E402
from qcrt.gateway.app import create_app  # noqa: E402


def _now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _open_serial(port: str, baud: int = 115200):  # pragma: no cover - hardware
    import serial

    ser = serial.Serial()
    ser.port = port
    ser.baudrate = baud
    ser.timeout = 0.2
    ser.dtr = False
    ser.rts = False
    ser.open()
    return ser


def run_reboot_check(port: str, baud: int = 115200, ble_timeout_s: float = 10.0) -> Dict[str, Any]:  # pragma: no cover
    """Pulse ESP32 RTS reset, verify [BOOT_CHECK], and confirm BLE re-advertising."""
    t0 = time.monotonic()
    boot_lines: List[str] = []
    boot_status: Optional[str] = None
    nvs_loaded: Optional[int] = None

    with _open_serial(port, baud) as ser:
        ser.dtr = False
        ser.rts = True
        time.sleep(0.12)
        ser.rts = False
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            raw = ser.readline().decode("utf-8", errors="replace").rstrip()
            if raw:
                boot_lines.append(raw)
                if raw.startswith("[BOOT_CHECK]"):
                    parsed = bc.parse_log(raw).get("BOOT_CHECK", {})
                    boot_status = parsed.get("device_status")
                    nl = bc._num(parsed.get("nvs_loaded", ""))
                    nvs_loaded = None if nl is None else int(nl)
                    break

    boot_s = round(time.monotonic() - t0, 3)

    # Confirm BLE advertising comes back online cleanly
    ble_found = False
    ble_addr: Optional[str] = None
    ble_t0 = time.monotonic()
    ble_deadline = ble_t0 + ble_timeout_s
    while time.monotonic() < ble_deadline and not ble_found:
        devs = asyncio.run(scan_ble_devices(timeout_s=2.5))
        hit = next((d for d in devs if d.get("is_qcrt") or str(d.get("name", "")).startswith("WANTWO-qCRT")), None)
        if hit:
            ble_found = True
            ble_addr = str(hit["address"])
            break

    return {
        "timestamp_utc": _now_utc(),
        "kind": "reboot",
        "boot_s": boot_s,
        "device_status": boot_status,
        "nvs_loaded": nvs_loaded,
        "ble_recovered": ble_found,
        "ble_address": ble_addr,
        "ble_recovery_s": round(time.monotonic() - ble_t0, 3),
        "ok": (boot_status == "OK") and (nvs_loaded == 1) and ble_found,
        "raw_lines": boot_lines,
    }


def run_serial_cycle(port: str, baud: int = 115200) -> Dict[str, Any]:  # pragma: no cover
    """Run one complete ('i', 'd', 's', 'b') serial diagnostic pass without resetting NVS."""
    lines: List[str] = []
    err_msg: Optional[str] = None
    try:
        with _open_serial(port, baud) as ser:
            def pump(seconds: float, until: Optional[str] = None) -> None:
                end = time.monotonic() + seconds
                while time.monotonic() < end:
                    raw = ser.readline().decode("utf-8", errors="replace").rstrip()
                    if raw:
                        lines.append(raw)
                        if until and raw.startswith(f"[{until}]"):
                            return

            pump(2.0)
            for key, tag, wait in (("i", "I2C_DIAG", 30.0), ("d", "BOOT_CHECK", 15.0), ("s", "M3_STRESS", 40.0),
                                   ("b", "M3_BENCH", 30.0)):
                ser.write(key.encode())
                pump(wait, until=tag)
    except Exception as exc:
        err_msg = str(exc)

    raw_text = "\n".join(lines) + "\n"
    rep = bc.build_report(raw_text, "SOAK")
    parsed = rep["raw_lines"]
    diag = parsed.get("I2C_DIAG", {})
    boot = parsed.get("BOOT_CHECK", {})
    stress = parsed.get("M3_STRESS", {})
    bench = parsed.get("M3_BENCH", {})
    out: Dict[str, Any] = {
        "timestamp_utc": _now_utc(),
        "kind": "serial_cycle",
        "overall": "FAIL" if err_msg else rep["overall"],
        "i2c_reads": int(bc._num(diag.get("reads", "0")) or 0),
        "i2c_nacks": int(bc._num(diag.get("nacks", "-1")) or -1),
        "cadence_missed": int(bc._num(diag.get("cadence_missed", "-1")) or -1),
        "device_status": boot.get("device_status"),
        "dark_c": bc._num(boot.get("dark_c", "")),
        "stress_frames": int(bc._num(stress.get("frames", "0")) or 0),
        "stress_missed": int(bc._num(stress.get("missed", "-1")) or -1),
        "stress_i2c_err": int(bc._num(stress.get("i2c_err", "-1")) or -1),
        "hz": bc._num(stress.get("hz", "")),
        "p_hpa": bc._num(stress.get("p_hpa", "")),
        "temp_c": bc._num(stress.get("temp_c", "")),
        "acc_rms": bc._num(stress.get("acc_rms", "")),
        "gyr_rms": bc._num(stress.get("gyr_rms", "")),
        "heap_free": int(bc._num(stress.get("heap_free", "0")) or 0),
        "heap_min": int(bc._num(stress.get("heap_min", "0")) or 0),
        "hwm_acq": int(bc._num(stress.get("hwm_acq", "0")) or 0),
        "hwm_oled": int(bc._num(stress.get("hwm_oled", "0")) or 0),
        "hwm_ble": int(bc._num(stress.get("hwm_ble", "0")) or 0),
        "analyse_us": int(bc._num(bench.get("analyse_us", "0")) or 0),
        "ok": (rep["overall"] == "PASS") and (err_msg is None),
        "raw_text": raw_text,
    }
    if err_msg:
        out["error"] = err_msg
    return out


def run_ble_gateway_cycle(
    work_dir: Path,
    cycle_idx: int,
    action: str = "timeout_result",
    ble_address: Optional[str] = None,
) -> Dict[str, Any]:  # pragma: no cover - requires BLE hardware
    """Run one live BLE trial through FastAPI TestClient + SQLite + CSV export."""
    from fastapi.testclient import TestClient

    addr = ble_address
    if not addr:
        devs = asyncio.run(scan_ble_devices(timeout_s=5.0))
        hit = next((d for d in devs if d.get("is_qcrt") or str(d.get("name", "")).startswith("WANTWO-qCRT")), None)
        if not hit:
            return {
                "timestamp_utc": _now_utc(),
                "kind": "ble_cycle",
                "action": action,
                "ok": False,
                "error": "WANTWO-qCRT not found in BLE scan",
            }
        addr = str(hit["address"])

    db_path = work_dir / "soak_gateway.sqlite3"
    export_dir = work_dir / "soak_exports"
    t0 = time.monotonic()

    with TestClient(create_app(db_path)) as client:
        conn = client.post("/api/v1/device/connect", json={"mode": "ble", "address_or_path": addr})
        if conn.status_code != 200 or not conn.json().get("connected"):
            return {"timestamp_utc": _now_utc(), "kind": "ble_cycle", "action": action, "ok": False,
                    "error": f"connect failed ({conn.status_code})"}

        sess = client.post(
            "/api/v1/sessions",
            json={"subject_code": f"SOAK_{cycle_idx:03d}", "source_type": "ble", "consent_verified": True},
        )
        sid = int(sess.json()["session_id"])

        start = client.post("/api/v1/trials/start", json={"session_id": sid})
        if start.status_code != 202:
            client.post("/api/v1/device/disconnect")
            return {"timestamp_utc": _now_utc(), "kind": "ble_cycle", "action": action, "ok": False,
                    "error": f"trials/start HTTP {start.status_code}"}
        tid = int(start.json()["trial_id"])

        out: Dict[str, Any] = {
            "timestamp_utc": _now_utc(),
            "kind": "ble_cycle",
            "action": action,
            "address": addr,
            "session_id": sid,
            "trial_id": tid,
        }

        if action == "abort":
            time.sleep(2.5)
            ab = client.post(f"/api/v1/trials/{tid}/abort")
            out["abort_status"] = ab.status_code
            out["aborted"] = ab.status_code == 200 and bool(ab.json().get("aborted"))
            out["ok"] = bool(out["aborted"])
        else:
            deadline = time.monotonic() + 35.0
            saved: Optional[Dict[str, Any]] = None
            while time.monotonic() < deadline:
                tr = client.get(f"/api/v1/trials/{tid}")
                if tr.status_code == 200:
                    saved = tr.json()
                    break
                time.sleep(0.5)
            if saved is None:
                client.post(f"/api/v1/trials/{tid}/abort")
                out["ok"] = False
                out["error"] = "Timed out waiting for saved trial result"
            else:
                exp = client.post(f"/api/v1/exports/{sid}", json={"format": "csv", "output_dir": str(export_dir)})
                frames_resp = client.get(f"/api/v1/trials/{tid}/frames")
                out["frame_count"] = len(frames_resp.json()) if frames_resp.status_code == 200 else 0
                out["crc_verified"] = bool(saved.get("crc_verified"))
                out["device_host_agree"] = saved.get("device_host_agree")
                out["analyse_us"] = saved.get("analyse_us")
                out["dropped_frames_recovered"] = saved.get("dropped_frames_recovered", 0)
                out["export_ok"] = exp.status_code == 200 and Path(exp.json()["data_path"]).is_file()
                out["ok"] = bool(
                    out["crc_verified"] and (out["device_host_agree"] is not False) and out["export_ok"]
                    and out["frame_count"] > 0
                )

        client.post("/api/v1/device/disconnect")
        out["duration_s"] = round(time.monotonic() - t0, 2)
        return out


def summarize_soak(records: List[Dict[str, Any]], started_utc: str, target_minutes: float) -> Dict[str, Any]:
    """Aggregate reboot, serial soak, heap/watermark, thermal drift, and BLE metrics."""
    reboots = [r for r in records if r.get("kind") == "reboot"]
    serials = [r for r in records if r.get("kind") == "serial_cycle"]
    bles = [r for r in records if r.get("kind") == "ble_cycle"]

    heaps = [r["heap_min"] for r in serials if r.get("heap_min")]
    temps = [r["temp_c"] for r in serials if r.get("temp_c") is not None]
    pressures = [r["p_hpa"] for r in serials if r.get("p_hpa") is not None]
    darks = [r["dark_c"] for r in serials if r.get("dark_c") is not None]
    analyse_list = [r["analyse_us"] for r in serials if r.get("analyse_us")]

    dp_dt: Optional[float] = None
    pairs = [(r["temp_c"], r["p_hpa"]) for r in serials if r.get("temp_c") is not None and r.get("p_hpa") is not None]
    if len(pairs) >= 3:
        t_mean = sum(t for t, _ in pairs) / len(pairs)
        p_mean = sum(p for _, p in pairs) / len(pairs)
        denom = sum((t - t_mean) ** 2 for t, _ in pairs)
        if denom > 1e-4:
            dp_dt = round(sum((t - t_mean) * (p - p_mean) for t, p in pairs) / denom, 4)

    all_ok = (
        all(r.get("ok") for r in reboots)
        and all(r.get("ok") for r in serials)
        and all(r.get("ok") for r in bles)
        and not any(r.get("kind") == "disconnect" for r in records)
        and len(records) > 0
    )

    return {
        "schema": 1,
        "started_utc": started_utc,
        "updated_utc": _now_utc(),
        "target_minutes": target_minutes,
        "overall": "PASS" if all_ok else "FAIL",
        "reboots_total": len(reboots),
        "reboots_passed": sum(1 for r in reboots if r.get("ok")),
        "serial_cycles_total": len(serials),
        "serial_cycles_passed": sum(1 for r in serials if r.get("ok")),
        "total_i2c_reads": sum(r.get("i2c_reads", 0) for r in serials),
        "total_i2c_nacks": sum(r.get("i2c_nacks", 0) for r in serials if r.get("i2c_nacks", 0) >= 0),
        "total_stress_frames": sum(r.get("stress_frames", 0) for r in serials),
        "total_missed_samples": sum(r.get("stress_missed", 0) for r in serials if r.get("stress_missed", 0) >= 0),
        "total_i2c_errors": sum(r.get("stress_i2c_err", 0) for r in serials if r.get("stress_i2c_err", 0) >= 0),
        "heap_min_overall_bytes": min(heaps) if heaps else None,
        "heap_delta_bytes": (heaps[-1] - heaps[0]) if len(heaps) >= 2 else 0,
        "min_hwm_acq": min((r["hwm_acq"] for r in serials if r.get("hwm_acq")), default=None),
        "min_hwm_oled": min((r["hwm_oled"] for r in serials if r.get("hwm_oled")), default=None),
        "min_hwm_ble": min((r["hwm_ble"] for r in serials if r.get("hwm_ble")), default=None),
        "temp_c_range": [min(temps), max(temps)] if temps else None,
        "pressure_hpa_range": [min(pressures), max(pressures)] if pressures else None,
        "dp_dt_hpa_per_c": dp_dt,
        "dark_c_range": [min(darks), max(darks)] if darks else None,
        "analyse_us_range": [min(analyse_list), max(analyse_list)] if analyse_list else None,
        "ble_cycles_total": len(bles),
        "ble_cycles_passed": sum(1 for r in bles if r.get("ok")),
    }


def render_soak_markdown(summary: Dict[str, Any]) -> str:
    return (
        f"# MYOSA ESP32 Overnight Soak Report\n\n"
        f"- **Started (UTC):** `{summary['started_utc']}`\n"
        f"- **Last updated (UTC):** `{summary['updated_utc']}`\n"
        f"- **Overall status:** **{summary['overall']}**\n\n"
        f"| Metric | Value |\n|---|---|\n"
        f"| Reboots passed | {summary['reboots_passed']} / {summary['reboots_total']} |\n"
        f"| Serial diagnostic cycles passed | {summary['serial_cycles_passed']} / {summary['serial_cycles_total']} |\n"
        f"| Total I2C reads / NACKs | {summary['total_i2c_reads']} / {summary['total_i2c_nacks']} |\n"
        f"| Total 36 Hz stress frames / missed | {summary['total_stress_frames']} / {summary['total_missed_samples']} |\n"
        f"| Total stress I2C errors | {summary['total_i2c_errors']} |\n"
        f"| Minimum free heap / delta | {summary['heap_min_overall_bytes']} B / {summary['heap_delta_bytes']:+d} B |\n"
        f"| Min stack HWMs (acq / oled / ble) | {summary['min_hwm_acq']} / {summary['min_hwm_oled']} / {summary['min_hwm_ble']} |\n"
        f"| BMP180 temp range (C) | {summary['temp_c_range']} |\n"
        f"| BMP180 pressure range (hPa) | {summary['pressure_hpa_range']} (dP/dT={summary['dp_dt_hpa_per_c']} hPa/C) |\n"
        f"| APDS9960 dark_c range | {summary['dark_c_range']} |\n"
        f"| Device ANALYSE range (us) | {summary['analyse_us_range']} |\n"
        f"| Live BLE + Gateway cycles passed | {summary['ble_cycles_passed']} / {summary['ble_cycles_total']} |\n"
    )


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _flush_outputs(out_dir: Path, records: List[Dict[str, Any]], summary: Dict[str, Any]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write(out_dir / "report.json", json.dumps(summary, indent=2) + "\n")
    _atomic_write(out_dir / "report.md", render_soak_markdown(summary))


def _load_existing_records(jsonl_path: Path) -> List[Dict[str, Any]]:
    if not jsonl_path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    for raw in jsonl_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict) and "kind" in obj:
                out.append(obj)
        except json.JSONDecodeError:
            continue
    return out


def run_soak(
    *,
    port: str,
    out_dir: Path,
    duration_minutes: float = 360.0,
    reboots: int = 3,
    max_cycles: Optional[int] = None,
    ble_every: int = 2,
    sleep_between_s: float = 5.0,
    resume: bool = True,
    reconnect_wait_s: float = 60.0,
    reboot_fn: Callable[[str], Dict[str, Any]] = run_reboot_check,
    serial_fn: Callable[[str], Dict[str, Any]] = run_serial_cycle,
    ble_fn: Callable[[Path, int, str, Optional[str]], Dict[str, Any]] = run_ble_gateway_cycle,
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "soak_metrics.jsonl"
    raw_log_path = out_dir / "raw.log"
    records: List[Dict[str, Any]] = _load_existing_records(jsonl_path) if resume else []
    started = str(records[0]["timestamp_utc"]) if records else _now_utc()
    t_start = time.monotonic()
    t_end = t_start + max(0.0, duration_minutes * 60.0)
    ble_addr: Optional[str] = next(
        (str(r.get("ble_address") or r.get("address")) for r in reversed(records) if r.get("ble_address") or r.get("address")),
        None,
    )
    stop_flag = {"stop": False}

    def _on_signal(_signum: int, _frame: Any) -> None:
        stop_flag["stop"] = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _on_signal)
        except (ValueError, OSError):
            pass

    def _record(item: Dict[str, Any]) -> None:
        raw_text = item.pop("raw_text", None)
        raw_lines = item.pop("raw_lines", None)
        records.append(item)
        with open(jsonl_path, "a", encoding="utf-8") as jf:
            jf.write(json.dumps(item) + "\n")
            jf.flush()
            os.fsync(jf.fileno())
        if raw_text:
            with open(raw_log_path, "a", encoding="utf-8") as rf:
                rf.write(f"=== {item['timestamp_utc']} {item['kind']} ===\n{raw_text}\n")
                rf.flush()
                os.fsync(rf.fileno())
        elif raw_lines:
            with open(raw_log_path, "a", encoding="utf-8") as rf:
                rf.write(f"=== {item['timestamp_utc']} {item['kind']} ===\n" + "\n".join(raw_lines) + "\n")
                rf.flush()
                os.fsync(rf.fileno())
        _flush_outputs(out_dir, records, summarize_soak(records, started, duration_minutes))

    done_reboots = sum(1 for r in records if r.get("kind") == "reboot")
    for idx in range(done_reboots, reboots):
        if stop_flag["stop"] or (max_cycles is not None and idx >= max_cycles and idx > 0):
            break
        try:
            res = reboot_fn(port)
        except Exception as exc:
            _record({"timestamp_utc": _now_utc(), "kind": "disconnect", "phase": "reboot", "error": str(exc), "ok": False})
            break
        if res.get("ble_address"):
            ble_addr = str(res["ble_address"])
        _record(res)
        print(f"[SOAK] Reboot {idx + 1}/{reboots}: ok={res['ok']} status={res.get('device_status')} "
              f"ble={res.get('ble_recovered')} ({res.get('ble_recovery_s')}s)", flush=True)

    cyc = sum(1 for r in records if r.get("kind") == "serial_cycle")
    ble_cyc = sum(1 for r in records if r.get("kind") == "ble_cycle")
    while not stop_flag["stop"]:
        if max_cycles is not None and cyc >= max_cycles:
            break
        if cyc > done_reboots and time.monotonic() >= t_end:
            break
        cyc += 1
        try:
            sres = serial_fn(port)
        except Exception as exc:
            _record({"timestamp_utc": _now_utc(), "kind": "disconnect", "phase": "serial_cycle", "cycle": cyc, "error": str(exc), "ok": False})
            print(f"[SOAK] Serial #{cyc} disconnected ({exc}); progress flushed cleanly.", flush=True)
            if reconnect_wait_s <= 0 or stop_flag["stop"]:
                break
            time.sleep(min(reconnect_wait_s, max(0.0, t_end - time.monotonic())))
            continue
        _record(sres)
        print(f"[SOAK] Serial #{cyc}: overall={sres.get('overall')} heap_min={sres.get('heap_min')} "
              f"T={sres.get('temp_c')}C P={sres.get('p_hpa')}hPa", flush=True)

        if ble_every > 0 and (cyc % ble_every == 0 or cyc == 1) and not stop_flag["stop"]:
            ble_cyc += 1
            action = "abort" if (ble_cyc % 2 == 0) else "timeout_result"
            try:
                bres = ble_fn(out_dir, ble_cyc, action, ble_addr)
            except Exception as exc:
                bres = {"timestamp_utc": _now_utc(), "kind": "ble_cycle", "action": action, "error": str(exc), "ok": False}
            if bres.get("address"):
                ble_addr = str(bres["address"])
            _record(bres)
            print(f"[SOAK] BLE #{ble_cyc} ({action}): ok={bres.get('ok')} frames={bres.get('frame_count')} "
                  f"agree={bres.get('device_host_agree')}", flush=True)

        if max_cycles is not None and cyc >= max_cycles:
            break
        if time.monotonic() >= t_end:
            break
        if sleep_between_s > 0 and not stop_flag["stop"]:
            time.sleep(min(sleep_between_s, max(0.0, t_end - time.monotonic())))

    final_summary = summarize_soak(records, started, duration_minutes)
    _flush_outputs(out_dir, records, final_summary)
    return final_summary


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", default="/dev/ttyUSB0")
    ap.add_argument("--duration-minutes", type=float, default=360.0)
    ap.add_argument("--reboots", type=int, default=3)
    ap.add_argument("--max-cycles", type=int, default=None)
    ap.add_argument("--ble-every", type=int, default=2)
    ap.add_argument("--sleep-s", type=float, default=5.0)
    ap.add_argument("--no-resume", action="store_true")
    ap.add_argument("--reconnect-wait-s", type=float, default=30.0)
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    out = a.out or Path("hardware_logs") / f"overnight_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}"
    summary = run_soak(
        port=a.port,
        out_dir=out,
        duration_minutes=a.duration_minutes,
        reboots=a.reboots,
        max_cycles=a.max_cycles,
        ble_every=a.ble_every,
        sleep_between_s=a.sleep_s,
        resume=not a.no_resume,
        reconnect_wait_s=a.reconnect_wait_s,
    )
    print(json.dumps(summary, indent=2))
    return 0 if summary["overall"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
