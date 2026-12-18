"""Offline tests for Milestone M3 hardware bring-up parsing, evaluation, and reporting."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "python"))

from m3_bringup import (  # type: ignore
    evaluate_bringup,
    main as bringup_main,
    parse_boot_check_line,
    parse_i2c_diag_line,
    parse_m3_bench_line,
    parse_m3_stress_line,
)
from qcrt.constants import MANDATORY_DISCLAIMER


SAMPLE_BOOT = "[BOOT_CHECK] device_status=Check hood nvs_loaded=0 nvs_saved=0 dark_c=101 dark_r=53 dark_g=33 dark_b=29"
SAMPLE_I2C = (
    "[I2C_DIAG] clock_hz=400000 apds=1(id=0xA8) bmp=1(id=0x55) mpu=1(0x69,who=0x68) "
    "oled=1(0x3C) reads=1000 nacks=0 read_min_us=1629 read_mean_us=1640 read_max_us=1719 "
    "cadence_frames=88 cadence_hz=43.76 cadence_missed=0"
)
SAMPLE_BENCH = "[M3_BENCH] passed=1 analyse_us=1930401 esp32_analyse_ms=1930.40 t90_optical=4.144 fit_CI=[4.144,4.145]"
SAMPLE_STRESS = (
    "[M3_STRESS] frames=715 missed=0 i2c_err=0 hz=35.71 dark_c=25.82(sd=1.05) lit_c=25.82(sd=1.11) "
    "lit_rgbc=8.6/7.9/8.6/25.8 std_rgbc=0.48/0.28/0.48/1.11 p_hpa=969.10(sd=0.041) temp_c=27.80 "
    "acc_rms=0.0084 gyr_rms=3.956 heap_free=89412 heap_min=89244 hwm_acq=11668 hwm_oled=3180 hwm_ble=3112"
)


def test_parse_firmware_diagnostic_lines() -> None:
    boot = parse_boot_check_line(SAMPLE_BOOT)
    assert boot is not None
    assert boot["device_status"] == "Check hood"
    assert boot["dark_c"] == 101
    assert boot["dark_r"] == 53

    i2c = parse_i2c_diag_line(SAMPLE_I2C)
    assert i2c is not None
    assert i2c["clock_hz"] == 400000
    assert i2c["apds_ack"] and i2c["apds_id"] == "0xA8"
    assert i2c["mpu_ack"] and i2c["mpu_addr"] == "0x69"
    assert i2c["nacks"] == 0
    assert i2c["read_max_us"] == 1719

    bench = parse_m3_bench_line(SAMPLE_BENCH)
    assert bench is not None
    assert bench["passed"] is True
    assert bench["analyse_us"] == 1930401

    stress = parse_m3_stress_line(SAMPLE_STRESS)
    assert stress is not None
    assert stress["frames"] == 715
    assert stress["missed_samples"] == 0
    assert stress["accel_rms_g"] < 0.08


def test_evaluate_bringup_pass_and_fail_criteria() -> None:
    i2c = parse_i2c_diag_line(SAMPLE_I2C)
    boot = parse_boot_check_line(SAMPLE_BOOT)
    bench = parse_m3_bench_line(SAMPLE_BENCH)
    stress = parse_m3_stress_line(SAMPLE_STRESS)

    ok_report = evaluate_bringup(
        i2c,
        boot,
        bench,
        {"connected": True, "devinfo_has_disclaimer": True, "ping_ok": True},
        stress=stress,
    )
    assert ok_report["overall_pass"] is True
    assert all(c["pass"] is True for c in ok_report["checks"])

    assert i2c is not None
    bad_i2c = {**i2c, "nacks": 2}
    fail_report = evaluate_bringup(bad_i2c, boot, bench, {"skipped": True})
    assert fail_report["overall_pass"] is False
    assert next(c for c in fail_report["checks"] if c["id"] == "M3-01")["pass"] is False
    assert next(c for c in fail_report["checks"] if c["id"] == "M3-03")["pass"] is None


def test_bringup_cli_with_mocked_serial_and_ble(monkeypatch, tmp_path: Path) -> None:
    import m3_bringup  # type: ignore

    monkeypatch.setattr(
        m3_bringup,
        "collect_serial_diagnostics",
        lambda port, baud, include_stress=False: {
            "boot_check": parse_boot_check_line(SAMPLE_BOOT),
            "i2c_diag": parse_i2c_diag_line(SAMPLE_I2C),
            "m3_bench": parse_m3_bench_line(SAMPLE_BENCH),
            "stress_diag": parse_m3_stress_line(SAMPLE_STRESS) if include_stress else None,
            "raw_lines": [SAMPLE_BOOT, SAMPLE_I2C, SAMPLE_BENCH],
        },
    )

    async def _fake_ble(addr=None, timeout_s=8.0):
        return {
            "connected": True,
            "address": "EC:64:C9:6E:DD:82",
            "service_uuid_found": True,
            "devinfo": f"device_status=Check hood | {MANDATORY_DISCLAIMER}",
            "devinfo_has_disclaimer": True,
            "ping_ok": True,
        }

    monkeypatch.setattr(m3_bringup, "collect_ble_health", _fake_ble)
    out_file = tmp_path / "m3_report.json"
    rc = bringup_main(["--port", "/dev/null", "--out", str(out_file), "--strict"])
    assert rc == 0
    saved = json.loads(out_file.read_text(encoding="utf-8"))
    assert saved["overall_pass"] is True
    assert saved["m3_bench"]["analyse_us"] == 1930401
