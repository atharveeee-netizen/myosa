#!/usr/bin/env python3
"""Dead-weight check of the force / chamber-pressure relation (bench only, no people).

Hang known masses on the indenter and record the mean chamber pressure for each.

CSV header: mass_g,pressure_pa[,direction]
  - include at least one 0 g row (unloaded); its mean is the tare
  - direction is optional (up or down) and is used to measure hysteresis
  - pressure_pa is the chamber pressure reading in pascals (absolute or gauge; the tare removes the offset)

Output: JSON with the fitted effective piston area, linearity, worst residual and hysteresis in newtons,
and PASS/FAIL against the criteria below. The criteria are PROVISIONAL placeholders: set them from your
own bench evidence and record the reasoning before relying on them.

Reuses the service calibration code, so the numbers match what the Device screen would compute.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))

from qcrt.calibration import calibrate_bench_rows, validate_force_pressure_rows  # noqa: E402
from qcrt.constants import QcrtConfig  # noqa: E402

G = 9.80665  # standard gravity, m/s^2


def _read(path: Path) -> List[Dict[str, Any]]:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows or "mass_g" not in rows[0] or "pressure_pa" not in rows[0]:
        raise ValueError("CSV needs the columns mass_g and pressure_pa.")
    return rows


def analyze(
    rows: List[Dict[str, Any]],
    nominal_area_cm2: Optional[float] = None,
    area_tol: float = 0.05,
    max_resid_n: float = 0.15,
    max_hyst_n: float = 0.20,
) -> Dict[str, Any]:
    nominal = float(nominal_area_cm2 if nominal_area_cm2 is not None else QcrtConfig().piston_area_cm2)
    parsed = []
    for i, r in enumerate(rows, start=1):
        try:
            m_val = float(r["mass_g"])
            p_val = float(r["pressure_pa"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Row {i} is not numeric.") from exc
        if not (math.isfinite(m_val) and math.isfinite(p_val)):
            raise ValueError(f"Row {i} contains non-finite numbers.")
        if m_val < 0.0:
            raise ValueError(f"Row {i} has negative mass_g ({m_val}); expected >= 0.")
        parsed.append((m_val, p_val, (r.get("direction") or "").strip().lower()))
    tare_vals = [p for m, p, _ in parsed if m == 0.0]
    if not tare_vals:
        raise ValueError("Include at least one 0 g row so the unloaded pressure can be used as the tare.")
    tare_pa = sum(tare_vals) / len(tare_vals)

    loaded = [(m, (p - tare_pa) / 100.0, d) for m, p, d in parsed if m > 0.0]  # gauge hPa
    if not loaded:
        raise ValueError("Include at least one positive mass_g row (> 0 g).")
    fp_rows = validate_force_pressure_rows(
        [{"hx711_force_n": m / 1000.0 * G, "bmp180_gauge_hpa": hpa} for m, hpa, _ in loaded]
    )
    report = calibrate_bench_rows(fp_rows, force_range=(0.0, 10.0))
    slope, intercept = report["slope_hpa_per_n"], report["intercept_hpa"]
    if not math.isfinite(slope) or slope <= 0.0:
        raise ValueError(f"Invalid fitted pressure-vs-force slope ({slope}); expected > 0 hPa/N.")

    resid_n = [abs(r["bmp180_gauge_hpa"] - (slope * r["hx711_force_n"] + intercept)) / slope for r in fp_rows]
    max_resid = max(resid_n)

    by_mass: Dict[float, Dict[str, List[float]]] = {}
    for m, hpa, d in loaded:
        if d in ("up", "down"):
            by_mass.setdefault(m, {}).setdefault(d, []).append(hpa)
    hyst = [
        abs(sum(v["up"]) / len(v["up"]) - sum(v["down"]) / len(v["down"])) / slope
        for v in by_mass.values()
        if "up" in v and "down" in v
    ]
    max_hyst = max(hyst) if hyst else None

    area = report["effective_piston_area_cm2"]
    area_err = (area - nominal) / nominal
    checks = [
        {"name": "effective_area_within_tolerance", "pass": abs(area_err) <= area_tol,
         "value": round(area_err, 4), "limit": area_tol},
        {"name": "max_residual_n", "pass": max_resid <= max_resid_n,
         "value": round(max_resid, 4), "limit": max_resid_n},
    ]
    if max_hyst is None:
        checks.append({"name": "hysteresis_n", "pass": None, "value": None, "limit": max_hyst_n,
                       "note": "not measured: add direction=up/down rows"})
    else:
        checks.append({"name": "hysteresis_n", "pass": max_hyst <= max_hyst_n,
                       "value": round(max_hyst, 4), "limit": max_hyst_n})

    failed = [c["name"] for c in checks if c["pass"] is False]
    return {
        "tare_pa": tare_pa,
        "nominal_area_cm2": nominal,
        "effective_piston_area_cm2": area,
        "area_error_fraction": area_err,
        "linearity_r2": report["linearity_r2"],
        "max_residual_n": max_resid,
        "max_hysteresis_n": max_hyst,
        "readings_used": len(fp_rows),
        "checks": checks,
        "criteria_status": "PROVISIONAL",
        "overall": "FAIL" if failed else ("PASS" if max_hyst is not None else "PASS (hysteresis not measured)"),
        "failed_checks": failed,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path, default=None, help="write the JSON report here")
    ap.add_argument("--nominal-area-cm2", type=float, default=None)
    ap.add_argument("--area-tol", type=float, default=0.05)
    ap.add_argument("--max-resid-n", type=float, default=0.15)
    ap.add_argument("--max-hyst-n", type=float, default=0.20)
    ap.add_argument("--strict", action="store_true", help="exit 1 if any check fails")
    a = ap.parse_args(argv)
    try:
        result = analyze(_read(a.csv), a.nominal_area_cm2, a.area_tol, a.max_resid_n, a.max_hyst_n)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(result, indent=2)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 1 if (a.strict and result["failed_checks"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
