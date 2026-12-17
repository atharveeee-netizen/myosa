"""Bench calibration tool for HX711 force vs BMP180 chamber pressure and TMP117 thermal drift (FR-33)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import numpy as np

from .constants import MANDATORY_DISCLAIMER


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def calibrate_bench_rows(
    force_pressure_rows: Iterable[Dict[str, Any]],
    thermal_rows: Optional[Iterable[Dict[str, Any]]] = None,
    valve_nominal_hpa: float = 80.0,
    gate_upper_n: float = 5.0,
    min_points: int = 3,
    force_range: Optional[tuple[float, float]] = None,
) -> Dict[str, Any]:
    """
    Fit linear calibration between HX711 force (N) and BMP180 gauge pressure (hPa):
      delta_P_hPa = slope_hpa_per_n * force_N + intercept_hpa
    Effective piston area (cm^2): A_p = 100.0 / slope_hpa_per_n  (1 N / cm^2 = 100 hPa).
    """
    fp_list = list(force_pressure_rows)
    forces = np.array([float(r["hx711_force_n"]) for r in fp_list], dtype=np.float64)
    pressures = np.array([float(r["bmp180_gauge_hpa"]) for r in fp_list], dtype=np.float64)
    if len(forces) < min_points:
        raise ValueError(f"Need at least {min_points} force-pressure pairs for calibration.")
    if force_range is not None:
        lo_n, hi_n = force_range
        if np.any((forces < lo_n) | (forces > hi_n)):
            raise ValueError(f"Calibration force values must lie between {lo_n:g} and {hi_n:g} N.")
        if float(np.max(forces) - np.min(forces)) < 2.0:
            raise ValueError("Calibration points must span across the 1–6 N operating range (at least 2 N spread).")

    slope, intercept = np.polyfit(forces, pressures, 1)
    pred = slope * forces + intercept
    residuals = pressures - pred
    rmse_hpa = float(np.sqrt(np.mean(residuals ** 2)))
    ss_tot = float(np.sum((pressures - np.mean(pressures)) ** 2))
    r2 = float(1.0 - np.sum(residuals ** 2) / ss_tot) if ss_tot > 1e-12 else 0.0

    effective_area_cm2 = float(100.0 / slope) if slope > 1e-6 else 0.0
    gate_upper_hpa = float(slope * gate_upper_n + intercept)
    valve_margin_hpa = float(valve_nominal_hpa - gate_upper_hpa)

    thermal_drift_hpa_per_k = None
    thermal_r2 = None
    if thermal_rows is not None:
        th_list = list(thermal_rows)
        if len(th_list) >= 3:
            temps = np.array([float(r["tmp117_temp_c"]) for r in th_list], dtype=np.float64)
            p_drift = np.array([float(r["bmp180_gauge_hpa"]) for r in th_list], dtype=np.float64)
            t_slope, t_int = np.polyfit(temps, p_drift, 1)
            t_pred = t_slope * temps + t_int
            t_ss_tot = float(np.sum((p_drift - np.mean(p_drift)) ** 2))
            thermal_drift_hpa_per_k = float(t_slope)
            thermal_r2 = float(1.0 - np.sum((p_drift - t_pred) ** 2) / t_ss_tot) if t_ss_tot > 1e-12 else 0.0

    return {
        "sample_count": int(len(forces)),
        "slope_hpa_per_n": float(slope),
        "intercept_hpa": float(intercept),
        "effective_piston_area_cm2": effective_area_cm2,
        "linearity_r2": r2,
        "rmse_hpa": rmse_hpa,
        "gate_upper_n": float(gate_upper_n),
        "gate_upper_hpa": gate_upper_hpa,
        "valve_nominal_hpa": float(valve_nominal_hpa),
        "valve_margin_hpa": valve_margin_hpa,
        "thermal_drift_hpa_per_k": thermal_drift_hpa_per_k,
        "thermal_r2": thermal_r2,
        "mandatory_disclaimer": MANDATORY_DISCLAIMER,
    }


def run_calibration_from_csv(
    force_csv: Path,
    thermal_csv: Optional[Path] = None,
    out_json: Optional[Path] = None,
) -> Dict[str, Any]:
    fp_rows = _read_csv_rows(force_csv)
    th_rows = _read_csv_rows(thermal_csv) if thermal_csv is not None else None
    report = calibrate_bench_rows(fp_rows, th_rows)
    if out_json is not None:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
