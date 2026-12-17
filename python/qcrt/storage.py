"""SQLite persistence layer for sessions, trials, raw frames, channels, and config (FR-21)."""

from __future__ import annotations

import json
import sqlite3
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .constants import ALGO_VERSION, CHANNELS, MANDATORY_DISCLAIMER


class QcrtStorage:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        cur.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS sessions (
                session_id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_code TEXT NOT NULL,
                source_type TEXT NOT NULL,
                consent_verified INTEGER NOT NULL DEFAULT 0,
                mst_tone INTEGER,
                hand TEXT,
                finger TEXT,
                hood_id TEXT,
                led_mode TEXT,
                ambient_light_lux REAL,
                operator_id TEXT,
                algo_version TEXT NOT NULL DEFAULT '1.0.0',
                notes TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS trials (
                trial_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
                passed INTEGER NOT NULL,
                quality_label TEXT NOT NULL DEFAULT 'Rejected',
                failed_gate_mask INTEGER NOT NULL,
                primary_failed_gate TEXT,
                primary_channel TEXT,
                t90_optical_s REAL,
                fit_ci_low_s REAL,
                fit_ci_high_s REAL,
                ci_method TEXT NOT NULL,
                ci_label TEXT NOT NULL,
                t0_s REAL NOT NULL,
                missed_samples INTEGER NOT NULL,
                rejected_spike_count INTEGER NOT NULL DEFAULT 0,
                analyse_us INTEGER,
                device_host_agree INTEGER,
                device_host_diff_json TEXT,
                review_status TEXT NOT NULL DEFAULT 'ok',
                device_result_json TEXT,
                config_hash TEXT NOT NULL,
                config_json TEXT NOT NULL,
                algo_version TEXT NOT NULL DEFAULT '1.0.0',
                firmware_version TEXT NOT NULL,
                protocol_version INTEGER NOT NULL,
                crc_verified INTEGER NOT NULL,
                dropped_frames_recovered INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS channel_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trial_id INTEGER NOT NULL REFERENCES trials(trial_id) ON DELETE CASCADE,
                channel TEXT NOT NULL,
                tau_s REAL NOT NULL,
                t90_optical_s REAL NOT NULL,
                t90_interp_s REAL NOT NULL,
                r2 REAL NOT NULL,
                amplitude REAL NOT NULL,
                offset REAL NOT NULL,
                contrast_counts REAL NOT NULL,
                cnr REAL NOT NULL DEFAULT 0.0,
                ci_residual_low_s REAL NOT NULL,
                ci_residual_high_s REAL NOT NULL,
                ci_block_low_s REAL NOT NULL,
                ci_block_high_s REAL NOT NULL,
                passed INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS frames (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trial_id INTEGER NOT NULL REFERENCES trials(trial_id) ON DELETE CASCADE,
                seq_no INTEGER NOT NULL,
                timestamp_us INTEGER NOT NULL,
                pressure_hpa REAL NOT NULL,
                temp_c REAL NOT NULL,
                r INTEGER NOT NULL,
                g INTEGER NOT NULL,
                b INTEGER NOT NULL,
                c INTEGER NOT NULL,
                accel_json TEXT NOT NULL,
                gyro_json TEXT NOT NULL,
                flags INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS calibrations (
                calibration_id INTEGER PRIMARY KEY AUTOINCREMENT,
                operator_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                sample_count INTEGER NOT NULL,
                rows_json TEXT NOT NULL,
                report_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS config_changes (
                change_id INTEGER PRIMARY KEY AUTOINCREMENT,
                old_config_hash TEXT NOT NULL,
                new_config_hash TEXT NOT NULL,
                config_json TEXT NOT NULL,
                changed_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()
        existing_cols = {
            r[1] for r in self._conn.execute("PRAGMA table_info(sessions)").fetchall()
        }
        if "hand" not in existing_cols:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN hand TEXT")
        if "finger" not in existing_cols:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN finger TEXT")
        if "hood_id" not in existing_cols:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN hood_id TEXT")
        if "led_mode" not in existing_cols:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN led_mode TEXT")
        if "ambient_light_lux" not in existing_cols:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN ambient_light_lux REAL")
        if "operator_id" not in existing_cols:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN operator_id TEXT")
        if "algo_version" not in existing_cols:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN algo_version TEXT NOT NULL DEFAULT '1.0.0'")
        trial_cols = {
            r[1] for r in self._conn.execute("PRAGMA table_info(trials)").fetchall()
        }
        if "algo_version" not in trial_cols:
            self._conn.execute("ALTER TABLE trials ADD COLUMN algo_version TEXT NOT NULL DEFAULT '1.0.0'")
        if "rejected_spike_count" not in trial_cols:
            self._conn.execute("ALTER TABLE trials ADD COLUMN rejected_spike_count INTEGER NOT NULL DEFAULT 0")
        if "quality_label" not in trial_cols:
            self._conn.execute("ALTER TABLE trials ADD COLUMN quality_label TEXT NOT NULL DEFAULT 'Rejected'")
        if "analyse_us" not in trial_cols:
            self._conn.execute("ALTER TABLE trials ADD COLUMN analyse_us INTEGER")
        if "device_host_agree" not in trial_cols:
            self._conn.execute("ALTER TABLE trials ADD COLUMN device_host_agree INTEGER")
        if "device_host_diff_json" not in trial_cols:
            self._conn.execute("ALTER TABLE trials ADD COLUMN device_host_diff_json TEXT")
        if "review_status" not in trial_cols:
            self._conn.execute("ALTER TABLE trials ADD COLUMN review_status TEXT NOT NULL DEFAULT 'ok'")
        if "device_result_json" not in trial_cols:
            self._conn.execute("ALTER TABLE trials ADD COLUMN device_result_json TEXT")
        ch_cols = {
            r[1] for r in self._conn.execute("PRAGMA table_info(channel_results)").fetchall()
        }
        if "cnr" not in ch_cols:
            self._conn.execute("ALTER TABLE channel_results ADD COLUMN cnr REAL NOT NULL DEFAULT 0.0")
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def create_session(
        self,
        subject_code: str,
        source_type: str,
        consent_verified: bool = False,
        mst_tone: Optional[int] = None,
        notes: Optional[str] = None,
        hand: Optional[str] = None,
        finger: Optional[str] = None,
        hood_id: Optional[str] = None,
        led_mode: Optional[str] = None,
        ambient_light_lux: Optional[float] = None,
        operator_id: Optional[str] = None,
        algo_version: str = ALGO_VERSION,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        cur = self._conn.cursor()
        cur.execute(
            """
            INSERT INTO sessions (
                subject_code, source_type, consent_verified, mst_tone, hand, finger,
                hood_id, led_mode, ambient_light_lux, operator_id, algo_version, notes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                subject_code,
                source_type,
                1 if consent_verified else 0,
                mst_tone,
                hand,
                finger,
                hood_id,
                led_mode,
                ambient_light_lux,
                operator_id,
                algo_version,
                notes,
                now,
            ),
        )
        self._conn.commit()
        assert cur.lastrowid is not None
        sid = int(cur.lastrowid)
        return self.get_session(sid)  # type: ignore[return-value]

    def get_session(self, session_id: int) -> Optional[Dict[str, Any]]:
        row = self._conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row is None:
            return None
        cnt_row = self._conn.execute(
            "SELECT COUNT(*) AS cnt FROM trials WHERE session_id = ?", (session_id,)
        ).fetchone()
        return {
            "session_id": int(row["session_id"]),
            "subject_code": row["subject_code"],
            "source_type": row["source_type"],
            "consent_verified": bool(row["consent_verified"]),
            "mst_tone": row["mst_tone"],
            "hand": row["hand"],
            "finger": row["finger"],
            "hood_id": row["hood_id"],
            "led_mode": row["led_mode"],
            "ambient_light_lux": float(row["ambient_light_lux"]) if row["ambient_light_lux"] is not None else None,
            "operator_id": row["operator_id"],
            "algo_version": row["algo_version"],
            "notes": row["notes"],
            "created_at": row["created_at"],
            "trial_count": int(cnt_row["cnt"]) if cnt_row is not None else 0,
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        }

    def has_trials(self, session_id: int) -> bool:
        cnt = self._conn.execute(
            "SELECT COUNT(*) FROM trials WHERE session_id = ?", (session_id,)
        ).fetchone()
        return bool(cnt and int(cnt[0]) > 0)

    def list_sessions(self) -> List[Dict[str, Any]]:
        rows = self._conn.execute("SELECT session_id FROM sessions ORDER BY session_id ASC").fetchall()
        return [self.get_session(int(r["session_id"])) for r in rows]  # type: ignore[misc]

    def save_trial(
        self,
        session_id: int,
        result: Dict[str, Any],
        config_snapshot: Dict[str, Any],
        frames: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        cur = self._conn.cursor()
        cur.execute(
            """
            INSERT INTO trials (
                session_id, passed, quality_label, failed_gate_mask, primary_failed_gate, primary_channel,
                t90_optical_s, fit_ci_low_s, fit_ci_high_s, ci_method, ci_label, t0_s,
                missed_samples, rejected_spike_count, analyse_us,
                device_host_agree, device_host_diff_json, review_status, device_result_json,
                config_hash, config_json, algo_version, firmware_version, protocol_version,
                crc_verified, dropped_frames_recovered, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                1 if result["passed"] else 0,
                str(result.get("quality_label") or ("Good" if result["passed"] else "Rejected")),
                int(result["failed_gate_mask"]),
                result["primary_failed_gate"],
                result["primary_channel"],
                result["t90_optical_s"],
                result["fit_ci_low_s"],
                result["fit_ci_high_s"],
                result["ci_method"],
                result.get("ci_label", "fit CI"),
                float(result["t0_s"]),
                int(result["missed_samples"]),
                int(result.get("rejected_spike_count", 0)),
                int(result["analyse_us"]) if result.get("analyse_us") is not None else None,
                (None if result.get("device_host_agree") is None else (1 if result["device_host_agree"] else 0)),
                (json.dumps(result["device_host_diff"]) if result.get("device_host_diff") is not None else None),
                str(result.get("review_status") or ("needs review" if result.get("device_host_agree") is False else "ok")),
                (json.dumps(result["device_result"]) if result.get("device_result") is not None else None),
                result["config_hash"],
                json.dumps(config_snapshot),
                result.get("algo_version", ALGO_VERSION),
                result["firmware_version"],
                int(result["protocol_version"]),
                1 if result.get("crc_verified", True) else 0,
                int(result.get("dropped_frames_recovered", 0)),
                now,
            ),
        )
        assert cur.lastrowid is not None
        tid = int(cur.lastrowid)

        for ch_name in CHANNELS:
            ch = result["channels"][ch_name]
            cur.execute(
                """
                INSERT INTO channel_results (
                    trial_id, channel, tau_s, t90_optical_s, t90_interp_s, r2, amplitude, offset,
                    contrast_counts, cnr, ci_residual_low_s, ci_residual_high_s,
                    ci_block_low_s, ci_block_high_s, passed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tid,
                    ch_name,
                    ch["tau_s"],
                    ch["t90_optical_s"],
                    ch["t90_interp_s"],
                    ch["r2"],
                    ch["amplitude"],
                    ch["offset"],
                    ch["contrast_counts"],
                    float(ch.get("cnr", 0.0)),
                    ch["ci_residual_low_s"],
                    ch["ci_residual_high_s"],
                    ch["ci_block_low_s"],
                    ch["ci_block_high_s"],
                    1 if ch["passed"] else 0,
                ),
            )

        cur.executemany(
            """
            INSERT INTO frames (
                trial_id, seq_no, timestamp_us, pressure_hpa, temp_c, r, g, b, c, accel_json, gyro_json, flags
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    tid,
                    int(f["seq_no"]),
                    int(f["timestamp_us"]),
                    float(f["pressure_hpa"]),
                    float(f["temp_c"]),
                    int(f["r"]),
                    int(f["g"]),
                    int(f["b"]),
                    int(f["c"]),
                    json.dumps(f["accel_g"]),
                    json.dumps(f["gyro_dps"]),
                    int(f["flags"]),
                )
                for f in frames
            ],
        )
        self._conn.commit()
        return self.get_trial(tid)  # type: ignore[return-value]

    def get_trial(self, trial_id: int) -> Optional[Dict[str, Any]]:
        t = self._conn.execute("SELECT * FROM trials WHERE trial_id = ?", (trial_id,)).fetchone()
        if t is None:
            return None
        ch_rows = self._conn.execute(
            "SELECT * FROM channel_results WHERE trial_id = ?", (trial_id,)
        ).fetchall()
        channels = {
            r["channel"]: {
                "channel": r["channel"],
                "tau_s": float(r["tau_s"]),
                "t90_optical_s": float(r["t90_optical_s"]),
                "t90_interp_s": float(r["t90_interp_s"]),
                "r2": float(r["r2"]),
                "amplitude": float(r["amplitude"]),
                "offset": float(r["offset"]),
                "contrast_counts": float(r["contrast_counts"]),
                "cnr": float(r["cnr"]),
                "ci_residual_low_s": float(r["ci_residual_low_s"]),
                "ci_residual_high_s": float(r["ci_residual_high_s"]),
                "ci_block_low_s": float(r["ci_block_low_s"]),
                "ci_block_high_s": float(r["ci_block_high_s"]),
                "passed": bool(r["passed"]),
            }
            for r in ch_rows
        }
        return {
            "trial_id": int(t["trial_id"]),
            "session_id": int(t["session_id"]),
            "passed": bool(t["passed"]),
            "quality_label": str(t["quality_label"]) if "quality_label" in t.keys() else ("Good" if t["passed"] else "Rejected"),
            "failed_gate_mask": int(t["failed_gate_mask"]),
            "primary_failed_gate": t["primary_failed_gate"],
            "primary_channel": t["primary_channel"],
            "t90_optical_s": t["t90_optical_s"],
            "fit_ci_low_s": t["fit_ci_low_s"],
            "fit_ci_high_s": t["fit_ci_high_s"],
            "ci_method": t["ci_method"],
            "ci_label": t["ci_label"],
            "t0_s": float(t["t0_s"]),
            "missed_samples": int(t["missed_samples"]),
            "rejected_spike_count": int(t["rejected_spike_count"]),
            "analyse_us": int(t["analyse_us"]) if t["analyse_us"] is not None else None,
            "device_host_agree": (None if t["device_host_agree"] is None else bool(t["device_host_agree"])),
            "device_host_diff": (json.loads(t["device_host_diff_json"]) if t["device_host_diff_json"] else ({} if t["device_host_agree"] == 1 else None)),
            "review_status": str(t["review_status"]) if "review_status" in t.keys() else "ok",
            "device_result": (json.loads(t["device_result_json"]) if t["device_result_json"] else None),
            "channels": channels,
            "config_hash": t["config_hash"],
            "algo_version": t["algo_version"],
            "firmware_version": t["firmware_version"],
            "protocol_version": int(t["protocol_version"]),
            "crc_verified": bool(t["crc_verified"]),
            "dropped_frames_recovered": int(t["dropped_frames_recovered"]),
            "created_at": t["created_at"],
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        }

    def get_trial_frames(self, trial_id: int) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM frames WHERE trial_id = ? ORDER BY seq_no ASC", (trial_id,)
        ).fetchall()
        return [
            {
                "seq_no": int(r["seq_no"]),
                "timestamp_us": int(r["timestamp_us"]),
                "pressure_hpa": float(r["pressure_hpa"]),
                "temp_c": float(r["temp_c"]),
                "r": int(r["r"]),
                "g": int(r["g"]),
                "b": int(r["b"]),
                "c": int(r["c"]),
                "accel_g": json.loads(r["accel_json"]),
                "gyro_dps": json.loads(r["gyro_json"]),
                "flags": int(r["flags"]),
            }
            for r in rows
        ]

    def list_session_trials(self, session_id: int) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT trial_id FROM trials WHERE session_id = ? ORDER BY trial_id ASC", (session_id,)
        ).fetchall()
        return [self.get_trial(int(r["trial_id"])) for r in rows]  # type: ignore[misc]

    def get_session_summary(self, session_id: int) -> Optional[Dict[str, Any]]:
        if self.get_session(session_id) is None:
            return None
        trials = self.list_session_trials(session_id)
        accepted_vals = [
            float(t["t90_optical_s"])
            for t in trials
            if t["passed"] and t["t90_optical_s"] is not None
        ]
        rejected_trials = [t for t in trials if not t["passed"]]
        reason_counts: Counter[str] = Counter(
            str(t.get("primary_failed_gate") or "UNKNOWN") for t in rejected_trials
        )
        sorted_reasons = sorted(reason_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        quality_counts: Dict[str, int] = {"Good": 0, "Fair": 0, "Rejected": 0}
        for t in trials:
            lbl = str(t.get("quality_label") or ("Good" if t["passed"] else "Rejected"))
            quality_counts[lbl] = quality_counts.get(lbl, 0) + 1

        return {
            "session_id": session_id,
            "total_trials": len(trials),
            "accepted_count": len([t for t in trials if t["passed"]]),
            "rejected_count": len(rejected_trials),
            "quality_counts": quality_counts,
            "top_rejection_reasons": [
                {"reason": r, "count": c} for r, c in sorted_reasons
            ],
            "min_refill_s": min(accepted_vals) if accepted_vals else None,
            "median_refill_s": float(statistics.median(accepted_vals)) if accepted_vals else None,
            "max_refill_s": max(accepted_vals) if accepted_vals else None,
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        }

    def save_calibration(
        self,
        operator_id: str,
        device_id: str,
        rows: List[Dict[str, Any]],
        report: Dict[str, Any],
        timestamp: Optional[str] = None,
    ) -> Dict[str, Any]:
        ts = timestamp or datetime.now(timezone.utc).isoformat()
        cur = self._conn.cursor()
        cur.execute(
            """
            INSERT INTO calibrations (operator_id, device_id, timestamp, sample_count, rows_json, report_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                operator_id,
                device_id,
                ts,
                len(rows),
                json.dumps(rows),
                json.dumps(report),
            ),
        )
        self._conn.commit()
        cid = int(cur.lastrowid or 0)
        return {
            "calibration_id": cid,
            "operator_id": operator_id,
            "device_id": device_id,
            "timestamp": ts,
            **report,
        }

    def list_calibrations(self) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT calibration_id, operator_id, device_id, timestamp, report_json FROM calibrations ORDER BY calibration_id DESC"
        ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            rep = json.loads(r["report_json"])
            out.append(
                {
                    "calibration_id": int(r["calibration_id"]),
                    "operator_id": r["operator_id"],
                    "device_id": r["device_id"],
                    "timestamp": r["timestamp"],
                    **rep,
                }
            )
        return out

    def record_config_change(
        self,
        old_config_hash: str,
        new_config_hash: str,
        config_snapshot: Dict[str, Any],
    ) -> Dict[str, Any]:
        ts = datetime.now(timezone.utc).isoformat()
        cur = self._conn.cursor()
        cur.execute(
            """
            INSERT INTO config_changes (old_config_hash, new_config_hash, config_json, changed_at)
            VALUES (?, ?, ?, ?)
            """,
            (old_config_hash, new_config_hash, json.dumps(config_snapshot), ts),
        )
        self._conn.commit()
        cid = int(cur.lastrowid or 0)
        return {
            "change_id": cid,
            "old_config_hash": old_config_hash,
            "new_config_hash": new_config_hash,
            "changed_at": ts,
            "hold_duration_s": float(config_snapshot.get("hold_duration_s", 5.0)),
            "led_mode": str(config_snapshot.get("led_mode", "WHITE")),
            "enable_g9_cold_hands": bool(config_snapshot.get("enable_g9_cold_hands", False)),
        }

    def list_config_changes(self) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT change_id, old_config_hash, new_config_hash, config_json, changed_at FROM config_changes ORDER BY change_id ASC"
        ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            snap = json.loads(r["config_json"])
            out.append(
                {
                    "change_id": int(r["change_id"]),
                    "old_config_hash": r["old_config_hash"],
                    "new_config_hash": r["new_config_hash"],
                    "changed_at": r["changed_at"],
                    "hold_duration_s": float(snap.get("hold_duration_s", 5.0)),
                    "led_mode": str(snap.get("led_mode", "WHITE")),
                    "enable_g9_cold_hands": bool(snap.get("enable_g9_cold_hands", False)),
                }
            )
        return out
