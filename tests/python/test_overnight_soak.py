"""Unit tests for scripts/overnight_soak.py orchestration, aggregation, and reporting."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import overnight_soak as os_mod  # noqa: E402


def test_soak_aggregation_and_incremental_reports(tmp_path: Path) -> None:
    temps = [28.0, 29.0, 30.0]
    pressures = [1014.0, 1014.5, 1015.0]
    call_idx = {"s": 0}

    def fake_reboot(port: str):
        return {
            "timestamp_utc": "2026-12-19T17:00:00Z",
            "kind": "reboot",
            "boot_s": 1.2,
            "device_status": "OK",
            "nvs_loaded": 1,
            "ble_recovered": True,
            "ble_address": "EC:64:C9:6E:DD:82",
            "ble_recovery_s": 1.8,
            "ok": True,
            "raw_lines": ["[BOOT_CHECK] device_status=OK nvs_loaded=1"],
        }

    def fake_serial(port: str):
        i = call_idx["s"]
        call_idx["s"] += 1
        return {
            "timestamp_utc": "2026-12-19T17:01:00Z",
            "kind": "serial_cycle",
            "overall": "PASS",
            "i2c_reads": 1000,
            "i2c_nacks": 0,
            "cadence_missed": 0,
            "device_status": "OK",
            "dark_c": 50.0 + i,
            "stress_frames": 715,
            "stress_missed": 0,
            "stress_i2c_err": 0,
            "hz": 35.72,
            "p_hpa": pressures[i],
            "temp_c": temps[i],
            "acc_rms": 0.01,
            "gyr_rms": 4.0,
            "heap_free": 77400,
            "heap_min": 77100 - i * 10,
            "hwm_acq": 11000,
            "hwm_oled": 3100,
            "hwm_ble": 3050,
            "analyse_us": 1929000,
            "ok": True,
            "raw_text": "[I2C_DIAG] nacks=0\n",
        }

    def fake_ble(out_dir: Path, idx: int, action: str, addr):
        assert addr == "EC:64:C9:6E:DD:82"
        return {
            "timestamp_utc": "2026-12-19T17:02:00Z",
            "kind": "ble_cycle",
            "action": action,
            "address": addr,
            "frame_count": 605 if action == "timeout_result" else 0,
            "crc_verified": True,
            "device_host_agree": True,
            "ok": True,
        }

    out = tmp_path / "soak"
    rep = os_mod.run_soak(
        port="/dev/ttyUSB0",
        out_dir=out,
        duration_minutes=1.0,
        reboots=2,
        max_cycles=3,
        ble_every=2,
        sleep_between_s=0.0,
        reboot_fn=fake_reboot,
        serial_fn=fake_serial,
        ble_fn=fake_ble,
    )
    assert rep["overall"] == "PASS"
    assert rep["reboots_passed"] == 2
    assert rep["serial_cycles_passed"] == 3
    assert rep["total_i2c_reads"] == 3000
    assert rep["total_stress_frames"] == 2145
    assert rep["ble_cycles_passed"] == 2  # cyc=1 (forced first) + cyc=2
    assert rep["dp_dt_hpa_per_c"] == 0.5
    assert rep["heap_delta_bytes"] == -20
    assert (out / "soak_metrics.jsonl").is_file()
    assert len((out / "soak_metrics.jsonl").read_text().splitlines()) == 7
    assert "PASS" in (out / "report.md").read_text()
    assert json.loads((out / "report.json").read_text())["overall"] == "PASS"


def test_soak_marks_fail_when_any_cycle_fails(tmp_path: Path) -> None:
    rep = os_mod.run_soak(
        port="/dev/ttyUSB0",
        out_dir=tmp_path / "fail_soak",
        duration_minutes=1.0,
        reboots=0,
        max_cycles=1,
        ble_every=0,
        sleep_between_s=0.0,
        serial_fn=lambda _: {
            "timestamp_utc": "2026-12-19T17:00:00Z",
            "kind": "serial_cycle",
            "overall": "FAIL",
            "i2c_reads": 1000,
            "i2c_nacks": 3,
            "stress_frames": 700,
            "stress_missed": 1,
            "stress_i2c_err": 1,
            "ok": False,
        },
    )
    assert rep["overall"] == "FAIL"
    assert rep["total_i2c_nacks"] == 3


def test_disconnect_saves_prior_progress_and_resume_continues(tmp_path: Path) -> None:
    calls = {"n": 0}

    def flaky_serial(_: str):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("ESP32 unplugged / switched off")
        return {
            "timestamp_utc": "2026-12-19T17:05:00Z",
            "kind": "serial_cycle",
            "overall": "PASS",
            "i2c_reads": 1000,
            "i2c_nacks": 0,
            "stress_frames": 715,
            "stress_missed": 0,
            "stress_i2c_err": 0,
            "heap_min": 77100,
            "ok": True,
        }

    out = tmp_path / "power_loss"
    rep1 = os_mod.run_soak(
        port="/dev/ttyUSB0",
        out_dir=out,
        duration_minutes=1.0,
        reboots=0,
        max_cycles=3,
        ble_every=0,
        sleep_between_s=0.0,
        reconnect_wait_s=0.0,
        serial_fn=flaky_serial,
    )
    assert rep1["serial_cycles_passed"] == 1
    assert rep1["overall"] == "FAIL"
    assert (out / "soak_metrics.jsonl").is_file()
    lines = (out / "soak_metrics.jsonl").read_text().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[1])["kind"] == "disconnect"

    # Simulate ESP32 powered back on: resume appends cycle 2 and 3 without wiping cycle 1
    rep2 = os_mod.run_soak(
        port="/dev/ttyUSB0",
        out_dir=out,
        duration_minutes=1.0,
        reboots=0,
        max_cycles=3,
        ble_every=0,
        sleep_between_s=0.0,
        resume=True,
        serial_fn=flaky_serial,
    )
    assert rep2["serial_cycles_passed"] == 3
    lines2 = (out / "soak_metrics.jsonl").read_text().splitlines()
    assert len(lines2) == 4  # cycle1 + disconnect + cycle2 + cycle3
