#!/usr/bin/env python3
"""Automated Milestone M3 hardware bring-up check (Serial I2C/cadence/ANALYSE/boot + BLE GATT).

Drives firmware Serial commands ('d', 'i', 'b') and verifies BLE discovery/GATT devinfo/PING
against Milestone M3 acceptance criteria in docs/M3_BRINGUP_CHECKLIST.md, optionally feeding
the measured hardware analyse_us into scripts/run_bench.py so NFR-04 transitions to 'measured'.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from qcrt.constants import MANDATORY_DISCLAIMER, QcrtConfig  # noqa: E402
from qcrt.device import scan_ble_devices  # noqa: E402
from qcrt.protocol import (  # noqa: E402
    BLE_CHAR_CONTROL_UUID,
    BLE_CHAR_DEVINFO_UUID,
    BLE_CHAR_STATE_UUID,
    BLE_OP_PING,
    BLE_SVC_UUID,
    decode_state_packet,
    encode_control_packet,
)

I2C_DIAG_RE = re.compile(
    r"^\[I2C_DIAG\]\s+clock_hz=(\d+)\s+"
    r"apds=(\d)\(id=0x([0-9A-Fa-f]+)\)\s+"
    r"bmp=(\d)\(id=0x([0-9A-Fa-f]+)\)\s+"
    r"mpu=(\d)\(0x([0-9A-Fa-f]+),who=0x([0-9A-Fa-f]+)\)\s+"
    r"oled=(\d)\(0x([0-9A-Fa-f]+)\)\s+"
    r"reads=(\d+)\s+nacks=(\d+)\s+"
    r"read_min_us=(\d+)\s+read_mean_us=(\d+)\s+read_max_us=(\d+)\s+"
    r"cadence_frames=(\d+)\s+cadence_hz=([0-9.]+)\s+cadence_missed=(\d+)"
)

BOOT_CHECK_RE = re.compile(
    r"^\[BOOT_CHECK\]\s+device_status=(OK|Check hood)\s+"
    r"nvs_loaded=(\d)\s+nvs_saved=(\d)\s+dark_c=(\d+)"
    r"(?:\s+dark_r=(\d+)\s+dark_g=(\d+)\s+dark_b=(\d+))?"
)

M3_BENCH_RE = re.compile(
    r"^\[M3_BENCH\]\s+passed=(\d)\s+analyse_us=(\d+)\s+esp32_analyse_ms=([0-9.]+)\s+"
    r"t90_optical=([0-9.]+)\s+fit_CI=\[([0-9.]+),([0-9.]+)\]"
)

M3_STRESS_RE = re.compile(
    r"^\[M3_STRESS\]\s+frames=(\d+)\s+missed=(\d+)\s+i2c_err=(\d+)\s+hz=([0-9.]+)\s+"
    r"dark_c=([0-9.]+)\(sd=([0-9.]+)\)\s+lit_c=([0-9.]+)\(sd=([0-9.]+)\)\s+"
    r"lit_rgbc=([0-9.]+)/([0-9.]+)/([0-9.]+)/([0-9.]+)\s+"
    r"std_rgbc=([0-9.]+)/([0-9.]+)/([0-9.]+)/([0-9.]+)\s+"
    r"p_hpa=([0-9.]+)\(sd=([0-9.]+)\)\s+temp_c=(-?[0-9.]+)\s+"
    r"acc_rms=([0-9.]+)\s+gyr_rms=([0-9.]+)\s+"
    r"heap_free=(\d+)\s+heap_min=(\d+)\s+hwm_acq=(\d+)\s+hwm_oled=(\d+)\s+hwm_ble=(\d+)"
)


def parse_i2c_diag_line(line: str) -> Optional[Dict[str, Any]]:
    """Parse structured [I2C_DIAG] firmware line into typed metrics."""
    m = I2C_DIAG_RE.match(line.strip())
    if not m:
        return None
    return {
        "clock_hz": int(m.group(1)),
        "apds_ack": m.group(2) == "1",
        "apds_id": f"0x{m.group(3).upper()}",
        "bmp_ack": m.group(4) == "1",
        "bmp_id": f"0x{m.group(5).upper()}",
        "mpu_ack": m.group(6) == "1",
        "mpu_addr": f"0x{m.group(7).upper()}",
        "mpu_who": f"0x{m.group(8).upper()}",
        "oled_ack": m.group(9) == "1",
        "oled_addr": f"0x{m.group(10).upper()}",
        "reads": int(m.group(11)),
        "nacks": int(m.group(12)),
        "read_min_us": int(m.group(13)),
        "read_mean_us": int(m.group(14)),
        "read_max_us": int(m.group(15)),
        "cadence_frames": int(m.group(16)),
        "cadence_hz": float(m.group(17)),
        "cadence_missed": int(m.group(18)),
    }


def parse_boot_check_line(line: str) -> Optional[Dict[str, Any]]:
    """Parse [BOOT_CHECK] line into typed startup self-check metadata."""
    m = BOOT_CHECK_RE.match(line.strip())
    if not m:
        return None
    return {
        "device_status": m.group(1),
        "nvs_loaded": m.group(2) == "1",
        "nvs_saved": m.group(3) == "1",
        "dark_c": int(m.group(4)),
        "dark_r": int(m.group(5)) if m.group(5) is not None else None,
        "dark_g": int(m.group(6)) if m.group(6) is not None else None,
        "dark_b": int(m.group(7)) if m.group(7) is not None else None,
    }


def parse_m3_bench_line(line: str) -> Optional[Dict[str, Any]]:
    """Parse [M3_BENCH] esp_timer output line."""
    m = M3_BENCH_RE.match(line.strip())
    if not m:
        return None
    return {
        "passed": m.group(1) == "1",
        "analyse_us": int(m.group(2)),
        "esp32_analyse_ms": float(m.group(3)),
        "t90_optical_s": float(m.group(4)),
        "fit_ci_low_s": float(m.group(5)),
        "fit_ci_high_s": float(m.group(6)),
    }


def parse_m3_stress_line(line: str) -> Optional[Dict[str, Any]]:
    """Parse [M3_STRESS] 20 s cadence and stationary sensor noise floor summary."""
    m = M3_STRESS_RE.match(line.strip())
    if not m:
        return None
    return {
        "frames": int(m.group(1)),
        "missed_samples": int(m.group(2)),
        "i2c_errors": int(m.group(3)),
        "cadence_hz": float(m.group(4)),
        "dark_c_mean": float(m.group(5)),
        "dark_c_std": float(m.group(6)),
        "lit_c_mean": float(m.group(7)),
        "lit_c_std": float(m.group(8)),
        "lit_rgbc_mean": [float(m.group(9)), float(m.group(10)), float(m.group(11)), float(m.group(12))],
        "lit_rgbc_std": [float(m.group(13)), float(m.group(14)), float(m.group(15)), float(m.group(16))],
        "pressure_mean_hpa": float(m.group(17)),
        "pressure_std_hpa": float(m.group(18)),
        "temp_mean_c": float(m.group(19)),
        "accel_rms_g": float(m.group(20)),
        "gyro_rms_dps": float(m.group(21)),
        "heap_free_bytes": int(m.group(22)),
        "heap_min_bytes": int(m.group(23)),
        "hwm_acq_bytes": int(m.group(24)),
        "hwm_oled_bytes": int(m.group(25)),
        "hwm_ble_bytes": int(m.group(26)),
    }


def evaluate_bringup(
    i2c: Optional[Dict[str, Any]],
    boot: Optional[Dict[str, Any]],
    bench: Optional[Dict[str, Any]],
    ble: Optional[Dict[str, Any]] = None,
    stress: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate Milestone M3 pass/fail gates from collected serial and BLE diagnostics."""
    i2c_ok = bool(
        i2c
        and i2c["clock_hz"] == 400000
        and i2c["apds_ack"]
        and i2c["bmp_ack"]
        and i2c["mpu_ack"]
        and i2c["oled_ack"]
        and i2c["reads"] >= 1000
        and i2c["nacks"] == 0
        and i2c["read_mean_us"] <= 3000
        and i2c["read_max_us"] <= 3000
        and i2c["cadence_frames"] >= 50
        and i2c["cadence_missed"] == 0
        and i2c["cadence_hz"] >= 30.0
    )
    bench_ok = bool(bench and bench["passed"] and 0 < bench["analyse_us"] <= 3_000_000)

    if ble is None or ble.get("skipped"):
        ble_ok: Optional[bool] = None
    else:
        ble_ok = bool(ble.get("connected") and ble.get("devinfo_has_disclaimer") and ble.get("ping_ok"))

    stress_ok: Optional[bool]
    if stress is None:
        stress_ok = None
    else:
        stress_ok = bool(
            stress["frames"] >= 600
            and stress["missed_samples"] == 0
            and stress["i2c_errors"] == 0
            and stress["cadence_hz"] >= 30.0
            and stress["heap_min_bytes"] > 16384
        )

    checks = [
        {"id": "M3-01", "name": "400 kHz I2C scan, 1000 reads (0 NACKs <= 3 ms), 36 Hz cadence", "pass": i2c_ok},
        {"id": "M3-01-STRESS", "name": "20 s continuous 36 Hz multi-sensor + BLE + stationary noise check", "pass": stress_ok},
        {"id": "M3-02", "name": "ESP32 esp_timer ANALYSE <= 3.0 s (NFR-04)", "pass": bench_ok},
        {"id": "H-08", "name": "Startup boot dark check telemetry parsed", "pass": boot is not None},
        {"id": "M3-03", "name": "Live BLE GATT discovery, devinfo, and PING state read", "pass": ble_ok},
    ]
    overall_pass = i2c_ok and bench_ok and (boot is not None) and (ble_ok is not False) and (stress_ok is not False)
    return {
        "schema_version": "1.0.0",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "overall_pass": overall_pass,
        "checks": checks,
        "i2c_diag": i2c,
        "boot_check": boot,
        "m3_bench": bench,
        "stress_diag": stress,
        "ble_check": ble,
        "mandatory_disclaimer": MANDATORY_DISCLAIMER,
    }


def collect_serial_diagnostics(
    port: str,
    baud: int = 115200,
    timeout_s: float = 20.0,
    include_stress: bool = False,
) -> Dict[str, Any]:
    """Trigger and collect 'd', 'i', 'b', and optional 's' diagnostics from the ESP32 over Serial."""
    import serial  # type: ignore

    i2c_data: Optional[Dict[str, Any]] = None
    boot_data: Optional[Dict[str, Any]] = None
    bench_data: Optional[Dict[str, Any]] = None
    stress_data: Optional[Dict[str, Any]] = None
    raw_lines: List[str] = []

    with serial.Serial(port, baud, timeout=0.25) as ser:
        time.sleep(2.2)
        while ser.in_waiting:
            line = ser.readline().decode(errors="replace").strip()
            if line:
                raw_lines.append(line)

        def _send_and_wait(cmd: bytes, parser: Any, max_wait: float) -> Optional[Dict[str, Any]]:
            ser.write(cmd)
            deadline = time.time() + max_wait
            while time.time() < deadline:
                ln = ser.readline().decode(errors="replace").strip()
                if not ln:
                    continue
                raw_lines.append(ln)
                parsed = parser(ln)
                if parsed is not None:
                    return parsed
            return None

        boot_data = _send_and_wait(b"d\n", parse_boot_check_line, min(5.0, timeout_s))
        i2c_data = _send_and_wait(b"i\n", parse_i2c_diag_line, min(10.0, timeout_s))
        bench_data = _send_and_wait(b"b\n", parse_m3_bench_line, min(10.0, timeout_s))
        if include_stress:
            stress_data = _send_and_wait(b"s\n", parse_m3_stress_line, max(26.0, timeout_s + 6.0))

    return {
        "boot_check": boot_data,
        "i2c_diag": i2c_data,
        "m3_bench": bench_data,
        "stress_diag": stress_data,
        "raw_lines": raw_lines,
    }


async def collect_ble_health(address: Optional[str] = None, timeout_s: float = 8.0) -> Dict[str, Any]:
    """Scan BLE, connect to WANTWO-qCRT, read devinfo, and verify CRC PING state response."""
    from bleak import BleakClient  # type: ignore

    found = await scan_ble_devices(timeout_s=timeout_s)
    target_addr = address
    target_name = None
    if not target_addr:
        qcrt_devs = [d for d in found if d.get("is_qcrt")]
        if not qcrt_devs:
            return {"connected": False, "error": "No WANTWO-qCRT BLE device discovered", "discovered": len(found)}
        target_addr = str(qcrt_devs[0]["address"])
        target_name = str(qcrt_devs[0]["name"])

    async with BleakClient(target_addr, timeout=12.0) as client:
        services = [str(s.uuid).lower() for s in client.services]
        raw_info = bytes(await client.read_gatt_char(BLE_CHAR_DEVINFO_UUID))
        devinfo = raw_info.decode("utf-8", errors="replace").rstrip("\x00")
        await client.write_gatt_char(
            BLE_CHAR_CONTROL_UUID,
            encode_control_packet(BLE_OP_PING, 0, QcrtConfig()),
            response=True,
        )
        raw_state = bytes(await client.read_gatt_char(BLE_CHAR_STATE_UUID))
        state = decode_state_packet(raw_state)
        return {
            "connected": True,
            "address": target_addr,
            "name": target_name or "WANTWO-qCRT",
            "service_uuid_found": BLE_SVC_UUID in services,
            "devinfo": devinfo,
            "devinfo_has_disclaimer": MANDATORY_DISCLAIMER in devinfo,
            "ping_ok": True,
            "state": state,
        }


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", default="/dev/ttyUSB0", help="Serial port for ESP32 diagnostics")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--ble-address", default=None, help="Optional BLE MAC address (auto-scans if omitted)")
    ap.add_argument("--skip-ble", action="store_true", help="Skip live BLE GATT health check")
    ap.add_argument("--stress", action="store_true", help="Run 20s continuous 36 Hz + stationary sensor stress test ('s')")
    ap.add_argument("--run-bench", action="store_true", help="Run run_bench.py using measured device analyse_us")
    ap.add_argument("--bench-trials", type=int, default=100, help="Trials per seed when --run-bench is enabled")
    ap.add_argument("--out", type=Path, default=ROOT / "build" / "m3_bringup_report.json")
    ap.add_argument("--strict", action="store_true", help="Exit non-zero if any required check fails")
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    serial_res = collect_serial_diagnostics(args.port, args.baud, include_stress=args.stress)

    if args.skip_ble:
        ble_res: Dict[str, Any] = {"skipped": True}
    else:
        try:
            ble_res = asyncio.run(collect_ble_health(args.ble_address))
        except Exception as exc:
            ble_res = {"connected": False, "error": str(exc)}

    report = evaluate_bringup(
        i2c=serial_res["i2c_diag"],
        boot=serial_res["boot_check"],
        bench=serial_res["m3_bench"],
        ble=ble_res,
        stress=serial_res.get("stress_diag"),
    )

    if args.run_bench and serial_res["m3_bench"]:
        sys.path.insert(0, str(ROOT / "scripts"))
        from run_bench import run_benchmark  # type: ignore

        bench_out = args.out.parent / "m3_nfr_measured_bench.json"
        bench_summary = run_benchmark(
            n_trials=args.bench_trials,
            n_seeds=3,
            out_path=bench_out,
            device_analyse_us=[int(serial_res["m3_bench"]["analyse_us"])],
        )
        report["nfr_measured_summary"] = {
            "nfr01_pass": bench_summary["nfr01_pass"],
            "nfr02_pass": bench_summary["nfr02_pass"],
            "nfr04_pass": bench_summary["nfr04_pass"],
            "nfr04_measurement_label": bench_summary["nfr04_measurement_label"],
            "nfr04_measured_mean_ms": bench_summary["nfr04_measured_mean_ms"],
            "report_path": str(bench_out),
        }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if (report["overall_pass"] or not args.strict) else 1


if __name__ == "__main__":
    raise SystemExit(main())
