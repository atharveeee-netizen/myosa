"""Unified CLI for WANTWO qCRT platform (serve, calibrate, analyze, export)."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np
import uvicorn

from .analysis import (
    bland_altman,
    channel_polarizer_ablation_table,
    compute_icc,
    fit_mixed_effects_skin_tone,
)
from .calibration import run_calibration_from_csv
from .constants import MANDATORY_DISCLAIMER
from .exporter import export_session_dataset
from .gateway.app import create_app
from .serial_import import import_serial_log
from .storage import QcrtStorage


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qcrt", description="WANTWO qCRT Platform CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    serve_p = sub.add_parser("serve", help="Run FastAPI gateway server")
    serve_p.add_argument("--db", default="qcrt_gateway.sqlite3")
    serve_p.add_argument("--host", default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=8000)
    serve_p.add_argument(
        "--demo",
        action="store_true",
        default=False,
        help="Enable simulated demo mode and simulator endpoints",
    )
    serve_p.add_argument(
        "--service",
        action="store_true",
        default=False,
        help="Enable guided hardware service calibration endpoints",
    )

    cal_p = sub.add_parser("calibrate", help="Run HX711/TMP117 bench calibration (FR-33)")
    cal_p.add_argument("--force-csv", required=True, type=Path)
    cal_p.add_argument("--thermal-csv", type=Path, default=None)
    cal_p.add_argument("--out", type=Path, required=True)

    ana_p = sub.add_parser("analyze", help="Run Bland-Altman, ICC, mixed-effects, ablation analysis (FR-32)")
    ana_p.add_argument("--trials-csv", required=True, type=Path)
    ana_p.add_argument("--out", type=Path, default=None)

    exp_p = sub.add_parser("export", help="Export session trials to CSV or Parquet (FR-24)")
    exp_p.add_argument("--db", required=True, type=Path)
    exp_p.add_argument("--session-id", required=True, type=int)
    exp_p.add_argument("--format", choices=["csv", "parquet"], default="csv")
    exp_p.add_argument("--out-dir", required=True, type=Path)

    imp_p = sub.add_parser("import-serial", help="Import firmware Serial capture log into gateway SQLite (H-10)")
    imp_p.add_argument("--log", required=True, type=Path)
    imp_p.add_argument("--db", required=True, type=Path)
    imp_p.add_argument("--session-id", type=int, default=None)
    imp_p.add_argument("--subject-code", default="SERIAL-001")
    imp_p.add_argument("--source-type", default="serial", choices=["serial", "bench", "ble"])
    imp_p.add_argument("--consent-verified", action="store_true", default=False)
    imp_p.add_argument("--mst-tone", type=int, default=None)
    imp_p.add_argument("--hand", default=None, choices=["left", "right"])
    imp_p.add_argument("--finger", default=None, choices=["thumb", "index", "middle", "ring", "little"])
    imp_p.add_argument("--hood-id", default=None)
    imp_p.add_argument("--led-mode", default=None, choices=["WHITE", "GREEN_525NM", "OFF"])
    imp_p.add_argument("--ambient-light-lux", type=float, default=None)
    imp_p.add_argument("--operator-id", default=None)
    imp_p.add_argument("--notes", default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "serve":
        if args.host not in ("127.0.0.1", "localhost", "::1"):
            print(
                f"[SECURITY WARNING] Binding unauthenticated qCRT gateway to non-loopback host '{args.host}'. "
                "This server has no authentication; bind to 127.0.0.1 or place behind an authenticated TLS reverse proxy.",
                file=sys.stderr,
            )
        app = create_app(
            args.db,
            demo_mode=bool(args.demo),
            service_mode=bool(args.service),
        )
        uvicorn.run(app, host=args.host, port=args.port)
        return 0

    if args.cmd == "calibrate":
        rep = run_calibration_from_csv(args.force_csv, args.thermal_csv, args.out)
        print(json.dumps(rep, indent=2))
        return 0

    if args.cmd == "analyze":
        with args.trials_csv.open("r", newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        summary: dict = {"mandatory_disclaimer": MANDATORY_DISCLAIMER}
        if rows and {"t90_optical_s", "true_t90_s"}.issubset(rows[0].keys()):
            valid = [r for r in rows if r["t90_optical_s"] and r["true_t90_s"]]
            summary["bland_altman"] = bland_altman(
                [float(r["t90_optical_s"]) for r in valid],
                [float(r["true_t90_s"]) for r in valid],
            )
        if rows and {"r_t90_optical_s", "g_t90_optical_s", "b_t90_optical_s", "c_t90_optical_s"}.issubset(rows[0].keys()):
            mat_rows = [
                [
                    float(r["r_t90_optical_s"]),
                    float(r["g_t90_optical_s"]),
                    float(r["b_t90_optical_s"]),
                    float(r["c_t90_optical_s"]),
                ]
                for r in rows
                if r["r_t90_optical_s"] and r["g_t90_optical_s"] and r["b_t90_optical_s"] and r["c_t90_optical_s"]
            ]
            if len(mat_rows) >= 2:
                summary["icc_channels"] = compute_icc(np.asarray(mat_rows, dtype=np.float64))
        if rows and {"subject_code", "mst_tone", "channel", "polarizer_mode", "t90_optical_s"}.issubset(rows[0].keys()):
            summary["mixed_effects"] = fit_mixed_effects_skin_tone(rows)
            summary["ablation"] = channel_polarizer_ablation_table(rows)
        out_txt = json.dumps(summary, indent=2)
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(out_txt, encoding="utf-8")
        print(out_txt)
        return 0

    if args.cmd == "export":
        st = QcrtStorage(args.db)
        try:
            res = export_session_dataset(st, args.session_id, args.out_dir, fmt=args.format)
            print(json.dumps(res, indent=2))
        finally:
            st.close()
        return 0

    if args.cmd == "import-serial":
        imp = import_serial_log(
            log_path=args.log,
            db_path=args.db,
            subject_code=args.subject_code,
            source_type=args.source_type,
            consent_verified=bool(args.consent_verified),
            mst_tone=args.mst_tone,
            hand=args.hand,
            finger=args.finger,
            hood_id=args.hood_id,
            led_mode=args.led_mode,
            ambient_light_lux=args.ambient_light_lux,
            operator_id=args.operator_id,
            notes=args.notes,
            session_id=args.session_id,
        )
        print(json.dumps(imp, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
