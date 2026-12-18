"""Dead-weight bench script: mass to force, tare, area, residual and hysteresis checks."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "python"))

import bench_dead_weight as bdw  # noqa: E402

G = 9.80665
MASSES_G = [100, 200, 300, 400, 500, 600]


def _write(path: Path, area_cm2: float = 7.1, tare_pa: float = 100800.0, hyst_pa: float = 0.0,
           noise_pa: float = 0.0, with_direction: bool = False) -> Path:
    slope_pa_per_n = 100.0 * 100.0 / area_cm2  # 1 N over A cm^2, expressed in Pa
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["mass_g", "pressure_pa"] + (["direction"] if with_direction else []))
        w.writerow([0, tare_pa] + (["up"] if with_direction else []))
        for i, m in enumerate(MASSES_G):
            p = tare_pa + (m / 1000.0 * G) * slope_pa_per_n + (noise_pa if i % 2 else -noise_pa)
            w.writerow([m, p] + (["up"] if with_direction else []))
            if with_direction:
                w.writerow([m, p + hyst_pa, "down"])
    return path


def test_ideal_data_recovers_nominal_area_and_passes(tmp_path: Path) -> None:
    res = bdw.analyze(bdw._read(_write(tmp_path / "ok.csv")))
    assert res["effective_piston_area_cm2"] == pytest.approx(7.1, rel=1e-3)
    assert res["linearity_r2"] > 0.9999
    assert res["max_residual_n"] < 1e-3
    assert res["overall"] == "PASS (hysteresis not measured)"
    assert res["criteria_status"] == "PROVISIONAL"


def test_tare_removes_the_offset(tmp_path: Path) -> None:
    a = bdw.analyze(bdw._read(_write(tmp_path / "a.csv", tare_pa=100800.0)))
    b = bdw.analyze(bdw._read(_write(tmp_path / "b.csv", tare_pa=95000.0)))
    assert a["effective_piston_area_cm2"] == pytest.approx(b["effective_piston_area_cm2"], rel=1e-6)


def test_wrong_area_fails_the_area_check(tmp_path: Path) -> None:
    res = bdw.analyze(bdw._read(_write(tmp_path / "bad.csv", area_cm2=8.5)))
    assert res["overall"] == "FAIL"
    assert "effective_area_within_tolerance" in res["failed_checks"]


def test_hysteresis_is_measured_and_checked(tmp_path: Path) -> None:
    ok = bdw.analyze(bdw._read(_write(tmp_path / "h0.csv", with_direction=True, hyst_pa=0.0)))
    assert ok["max_hysteresis_n"] == pytest.approx(0.0, abs=1e-6) and ok["overall"] == "PASS"
    bad = bdw.analyze(bdw._read(_write(tmp_path / "h1.csv", with_direction=True, hyst_pa=500.0)))
    assert bad["max_hysteresis_n"] > 0.20 and "hysteresis_n" in bad["failed_checks"]


def test_noisy_data_can_fail_the_residual_check(tmp_path: Path) -> None:
    res = bdw.analyze(bdw._read(_write(tmp_path / "n.csv", noise_pa=400.0)))
    assert res["max_residual_n"] > 0.15 and "max_residual_n" in res["failed_checks"]


def test_input_errors_are_plain_value_errors(tmp_path: Path) -> None:
    no_tare = tmp_path / "t.csv"
    no_tare.write_text("mass_g,pressure_pa\n100,100900\n200,101000\n300,101100\n400,101200\n500,101300\n600,101400\n")
    with pytest.raises(ValueError, match="0 g row"):
        bdw.analyze(bdw._read(no_tare))
    few = tmp_path / "f.csv"
    few.write_text("mass_g,pressure_pa\n0,100800\n100,100900\n200,101000\n")
    with pytest.raises(ValueError, match="At least 5"):
        bdw.analyze(bdw._read(few))
    junk = tmp_path / "j.csv"
    junk.write_text("mass_g,pressure_pa\n0,100800\nabc,1\n")
    with pytest.raises(ValueError, match="not numeric"):
        bdw.analyze(bdw._read(junk))
    wrong_cols = tmp_path / "w.csv"
    wrong_cols.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="mass_g"):
        bdw.analyze(bdw._read(wrong_cols))


def test_cli_writes_json_and_strict_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = _write(tmp_path / "g.csv")
    out = tmp_path / "report.json"
    assert bdw.main([str(good), "--out", str(out), "--strict"]) == 0
    assert json.loads(out.read_text())["overall"].startswith("PASS")
    bad = _write(tmp_path / "b.csv", area_cm2=8.5)
    assert bdw.main([str(bad), "--strict"]) == 1
    assert bdw.main([str(bad)]) == 0
    assert bdw.main([str(tmp_path / "missing.csv")]) == 2
    assert "error:" in capsys.readouterr().err


def test_rejects_negative_nan_no_loaded_and_nonpositive_slope(tmp_path: Path) -> None:
    neg = tmp_path / "neg.csv"
    neg.write_text("mass_g,pressure_pa\n0,100800\n-10,100900\n100,101000\n")
    with pytest.raises(ValueError, match="negative mass_g"):
        bdw.analyze(bdw._read(neg))

    nan_csv = tmp_path / "nan.csv"
    nan_csv.write_text("mass_g,pressure_pa\n0,100800\n100,nan\n")
    with pytest.raises(ValueError, match="non-finite"):
        bdw.analyze(bdw._read(nan_csv))

    zero_only = tmp_path / "z.csv"
    zero_only.write_text("mass_g,pressure_pa\n0,100800\n0,100801\n")
    with pytest.raises(ValueError, match="positive mass_g"):
        bdw.analyze(bdw._read(zero_only))

    flat = tmp_path / "flat.csv"
    flat.write_text(
        "mass_g,pressure_pa\n0,100800\n100,101800\n200,101600\n300,101400\n400,101200\n500,101000\n"
    )
    with pytest.raises(ValueError, match="slope"):
        bdw.analyze(bdw._read(flat))
