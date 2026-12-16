"""FR-32, FR-33: HX711/TMP117 calibration CLI and Bland-Altman, ICC, mixed-effects, ablation analysis."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import numpy as np
from qcrt.analysis import (
    bland_altman,
    channel_polarizer_ablation_table,
    compute_icc,
    fit_mixed_effects_skin_tone,
)
from qcrt.calibration import calibrate_bench_rows
from qcrt.constants import MANDATORY_DISCLAIMER


def _write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow(r)


def test_fr33_hx711_tmp117_calibration_and_cli(tmp_path: Path) -> None:
    """FR-33: Recover effective piston area (7.1 cm^2), valve margin, and thermal drift."""
    forces = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    pressures = forces / 0.071 + 0.15
    fp_rows = [{"hx711_force_n": float(f), "bmp180_gauge_hpa": float(p)} for f, p in zip(forces, pressures)]

    temps = np.array([25.0, 27.0, 29.0, 31.0, 33.0])
    drift_p = 3.4 * (temps - 25.0)
    th_rows = [{"tmp117_temp_c": float(t), "bmp180_gauge_hpa": float(p)} for t, p in zip(temps, drift_p)]

    rep = calibrate_bench_rows(fp_rows, th_rows)
    assert abs(rep["effective_piston_area_cm2"] - 7.1) < 0.05
    assert rep["linearity_r2"] > 0.999
    assert 8.0 < rep["valve_margin_hpa"] < 11.0
    assert abs(rep["thermal_drift_hpa_per_k"] - 3.4) < 0.01
    assert rep["mandatory_disclaimer"] == MANDATORY_DISCLAIMER

    f_csv = tmp_path / "force.csv"
    t_csv = tmp_path / "thermal.csv"
    out_json = tmp_path / "cal.json"
    _write_csv(f_csv, fp_rows)
    _write_csv(t_csv, th_rows)
    from qcrt.cli import main as qcrt_cli_main

    rc = qcrt_cli_main(["calibrate", "--force-csv", str(f_csv), "--thermal-csv", str(t_csv), "--out", str(out_json)])
    assert rc == 0
    assert json.loads(out_json.read_text(encoding="utf-8"))["effective_piston_area_cm2"] > 7.0


def test_fr32_bland_altman_icc_mixed_effects_and_ablation(tmp_path: Path) -> None:
    """FR-32: Verify Bland-Altman LoA, ICC(2,1)/ICC(3,1), mixed-effects model, and ablation table."""
    rng = np.random.default_rng(77)
    ref = np.linspace(2.0, 8.0, 24)
    meas = ref + 0.05 + rng.normal(0.0, 0.08, size=len(ref))
    ba = bland_altman(meas, ref)
    assert abs(ba["bias_d_bar"] - 0.05) < 0.06
    assert ba["loa_upper"] > ba["bias_d_bar"] > ba["loa_lower"]

    ratings = np.column_stack([ref, ref + 0.02, ref - 0.01, ref + rng.normal(0, 0.03, len(ref))])
    icc = compute_icc(ratings)
    assert icc["icc_2_1"] > 0.99
    assert icc["icc_3_1"] > 0.99

    rows = []
    for s in range(6):
        for mst in (2, 5, 8):
            for ch in ("R", "G", "B", "C"):
                for pol in ("crossed", "uncrossed"):
                    t90 = 3.5 + 0.05 * mst + (0.2 if pol == "uncrossed" else 0.0) + rng.normal(0, 0.05)
                    rows.append({
                        "subject_code": f"SUB_{s:02d}",
                        "mst_tone": mst,
                        "channel": ch,
                        "polarizer_mode": pol,
                        "led_mode": "WHITE",
                        "t90_optical_s": float(t90),
                        "true_t90_s": 3.5,
                        "r2": 0.96,
                        "contrast_counts": 1200.0 if pol == "crossed" else 700.0,
                        "passed": True,
                    })

    me = fit_mixed_effects_skin_tone(rows)
    assert me["n_obs"] == len(rows)
    assert me["n_groups"] == 6
    assert me["converged"] is True
    assert abs(me["fixed_effects"]["mst_tone"] - 0.05) < 0.03

    abl = channel_polarizer_ablation_table(rows)
    assert len(abl) == 8  # 4 channels x 2 polarizer modes
    assert min(row["pass_rate"] for row in abl) == 1.0

    csv_path = tmp_path / "ablation.csv"
    out_json = tmp_path / "analysis.json"
    _write_csv(csv_path, rows)
    from qcrt.cli import main as qcrt_cli_main

    rc = qcrt_cli_main(["analyze", "--trials-csv", str(csv_path), "--out", str(out_json)])
    assert rc == 0
    assert "mixed_effects" in json.loads(out_json.read_text(encoding="utf-8"))
