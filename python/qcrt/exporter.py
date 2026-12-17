"""Dataset exporter for CSV/Parquet with datasheet and consent gate (FR-24, NFR-09)."""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List

import pyarrow as pa
import pyarrow.parquet as pq

from .constants import ALGO_VERSION, CHANNELS, EXPORT_SCHEMA_VERSION, MANDATORY_DISCLAIMER
from .storage import QcrtStorage


class ConsentRequiredError(PermissionError):
    """Raised when attempting to export non-simulated trials without consent_verified=True."""


def export_session_dataset(
    storage: QcrtStorage,
    session_id: int,
    output_dir: Path | str,
    fmt: str = "csv",
) -> Dict[str, Any]:
    session = storage.get_session(session_id)
    if session is None:
        raise ValueError(f"Session {session_id} not found")

    if session["source_type"] != "simulated" and not session["consent_verified"]:
        raise ConsentRequiredError(
            "Non-simulated dataset export requires consent_verified=True (Finding F11, FR-24)."
        )

    trials = storage.list_session_trials(session_id)
    rows: List[Dict[str, Any]] = []
    for t in trials:
        row: Dict[str, Any] = {
            "export_schema_version": EXPORT_SCHEMA_VERSION,
            "trial_id": t["trial_id"],
            "session_id": session_id,
            "subject_code": session["subject_code"],  # pseudonymized only (NFR-09)
            "source_type": session["source_type"],
            "consent_verified": bool(session["consent_verified"]),
            "mst_tone": session["mst_tone"],
            "hood_id": session.get("hood_id"),
            "led_mode": session.get("led_mode"),
            "ambient_light_lux": session.get("ambient_light_lux"),
            "operator_id": session.get("operator_id"),
            "session_algo_version": session.get("algo_version", ALGO_VERSION),
            "passed": bool(t["passed"]),
            "quality_label": t.get("quality_label", "Good" if t["passed"] else "Rejected"),
            "failed_gate_mask": int(t["failed_gate_mask"]),
            "primary_failed_gate": t["primary_failed_gate"],
            "primary_channel": t["primary_channel"],
            "t90_optical_s": t["t90_optical_s"],
            "fit_ci_low_s": t["fit_ci_low_s"],
            "fit_ci_high_s": t["fit_ci_high_s"],
            "ci_method": t["ci_method"],
            "ci_label": t["ci_label"],
            "config_hash": t["config_hash"],
            "rejected_spike_count": int(t.get("rejected_spike_count", 0)),
            "analyse_us": t.get("analyse_us"),
            "device_host_agree": t.get("device_host_agree"),
            "review_status": t.get("review_status", "ok"),
            "device_host_diff_json": (
                json.dumps(t["device_host_diff"]) if t.get("device_host_diff") is not None else None
            ),
            "algo_version": t.get("algo_version", ALGO_VERSION),
            "firmware_version": t["firmware_version"],
            "protocol_version": int(t["protocol_version"]),
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        }
        for ch in CHANNELS:
            c = t["channels"][ch]
            p = ch.lower()
            row[f"{p}_tau_s"] = float(c["tau_s"])
            row[f"{p}_t90_optical_s"] = float(c["t90_optical_s"])
            row[f"{p}_t90_interp_s"] = float(c["t90_interp_s"])
            row[f"{p}_r2"] = float(c["r2"])
            row[f"{p}_contrast_counts"] = float(c["contrast_counts"])
            row[f"{p}_passed"] = bool(c["passed"])
        rows.append(row)

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    fmt_lower = fmt.lower()

    if fmt_lower == "csv":
        data_file = out_path / f"session_{session_id}_trials.csv"
        fieldnames = list(rows[0].keys()) if rows else ["trial_id", "session_id", "mandatory_disclaimer"]
        with data_file.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
    elif fmt_lower == "parquet":
        data_file = out_path / f"session_{session_id}_trials.parquet"
        table = pa.Table.from_pylist(rows) if rows else pa.table({"trial_id": pa.array([], type=pa.int64())})
        pq.write_table(table, data_file)
    else:
        raise ValueError(f"Unsupported export format: {fmt}")

    datasheet_src = Path(__file__).resolve().parents[2] / "docs" / "DATASET_DATASHEET.md"
    datasheet_dst = out_path / f"session_{session_id}_DATASHEET.md"
    if datasheet_src.exists():
        shutil.copyfile(datasheet_src, datasheet_dst)
    else:
        datasheet_dst.write_text(f"# WANTWO qCRT Dataset\n\n{MANDATORY_DISCLAIMER}\n", encoding="utf-8")

    return {
        "export_schema_version": EXPORT_SCHEMA_VERSION,
        "data_path": str(data_file),
        "datasheet_path": str(datasheet_dst),
        "row_count": len(rows),
        "mandatory_disclaimer": MANDATORY_DISCLAIMER,
    }
