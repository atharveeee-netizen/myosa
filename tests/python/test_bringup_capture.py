"""Bring-up report parsing and provisional evaluation, using logs shaped like the firmware's output."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import bringup_capture as bc  # noqa: E402

GOOD = """\
boot noise that is ignored
[I2C_DIAG] clock_hz=400000 apds=1(id=0xAB) bmp=1(id=0x55) mpu=1(0x69,who=0x68) oled=1(0x3C) reads=1000 nacks=0 read_min_us=250 read_mean_us=310 read_max_us=900 cadence_frames=250 cadence_hz=36.01 cadence_missed=0
[BOOT_CHECK] device_status=OK nvs_loaded=1 nvs_saved=1 dark_c=3 dark_r=1 dark_g=1 dark_b=1
[M3_STRESS] frames=720 missed=0 i2c_err=0 hz=36.00 dark_c=3.00(sd=0.40) lit_c=2100.00(sd=5.00) lit_rgbc=2100.0/900.0/800.0/700.0 std_rgbc=5.00/3.00/3.00/3.00 p_hpa=1007.20(sd=0.040) temp_c=29.10 acc_rms=0.0030 gyr_rms=0.200 heap_free=180000 heap_min=150000 hwm_acq=2100 hwm_oled=1500 hwm_ble=3000
[M3_BENCH] passed=1 analyse_us=640000 esp32_analyse_ms=640.00 t90_optical=3.100 fit_CI=[3.000,3.200]
"""


def _by_name(report: dict) -> dict:
    return {c["check"]: c for c in report["checks"]}


def test_good_log_passes_every_check() -> None:
    report = bc.build_report(GOOD, "UNIT-T")
    assert report["overall"] == "PASS"
    assert report["limits_status"] == "PROVISIONAL"
    by = _by_name(report)
    assert by["APDS9960 answers"]["value"] == 1
    assert by["ANALYSE time on the device"]["value"] == 640000
    assert by["Frame rate"]["status"] == "PASS"


def test_missing_sensor_and_bus_errors_fail() -> None:
    bad = GOOD.replace("apds=1(id=0xAB)", "apds=0(id=0x00)").replace("nacks=0", "nacks=7")
    report = bc.build_report(bad, "UNIT-T")
    assert report["overall"] == "FAIL"
    by = _by_name(report)
    assert by["APDS9960 answers"]["status"] == "FAIL" and by["I2C NACKs over the test"]["status"] == "FAIL"


def test_unmeasured_analyse_time_is_not_a_pass() -> None:
    log = GOOD.replace("analyse_us=640000", "analyse_us=0")
    by = _by_name(bc.build_report(log, "UNIT-T"))
    assert by["ANALYSE time on the device"]["status"] == "FAIL"
    assert "did not measure" in by["ANALYSE time on the device"]["note"]


def test_missing_sections_are_unknown_not_pass() -> None:
    report = bc.build_report("[BOOT_CHECK] device_status=Check hood nvs_loaded=0 nvs_saved=1\n", "UNIT-T")
    by = _by_name(report)
    assert by["Boot self-check"]["status"] == "FAIL"
    assert by["I2C diagnostic ran (key i)"]["status"] == "UNKNOWN"
    empty = bc.build_report("", "UNIT-T")
    assert empty["overall"] == "INCOMPLETE" and all(c["status"] == "UNKNOWN" for c in empty["checks"])


def test_last_line_per_tag_wins_and_other_lines_are_ignored() -> None:
    parsed = bc.parse_log("[M3_BENCH] analyse_us=1\nnoise\n[M3_BENCH] analyse_us=2\n[OTHER] x=1\n")
    assert parsed == {"M3_BENCH": {"analyse_us": "2"}}


def test_cli_from_log_writes_report_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = tmp_path / "raw.log"
    log.write_text(GOOD, encoding="utf-8")
    out = tmp_path / "out"
    assert bc.main(["--from-log", str(log), "--unit", "U9", "--out", str(out)]) == 0
    assert json.loads((out / "report.json").read_text())["unit"] == "U9"
    md = (out / "report.md").read_text()
    assert "PROVISIONAL" in md and "| APDS9960 answers | PASS |" in md
    assert (out / "raw.log").read_text() == GOOD
    log.write_text(GOOD.replace("hz=36.00", "hz=20.00"), encoding="utf-8")
    assert bc.main(["--from-log", str(log), "--out", str(tmp_path / "o2")]) == 1
    assert bc.main([]) == 2
