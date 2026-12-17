# WANTWO qCRT Software Pilot Readiness Checklist (`docs/PILOT_CHECKLIST.md`)

> **Mandatory Notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.  
> **Scope Boundary:** This document covers **software, logging, and hardware-telemetry operations only**. Defer exclusively to the **approved protocol** and ethics board authorization for everything concerning participants, informed consent procedures, inclusion/exclusion criteria, clinical site workflow, and adverse-event governance.

---

## 1. Pre-Session Software Setup
- [ ] Start the local gateway in production hardware mode (WITHOUT `--demo`): `qcrt serve --db pilot_data.sqlite3 --host 127.0.0.1 --port 8000`.
- [ ] Verify `/api/v1/health` returns `demo_mode: false` and `algo_version` matches the frozen `ALGO_VERSION` recorded for the pilot (`docs/ALGORITHM_FREEZE.md`).
- [ ] Connect the paired MYOSA ESP32 unit over Bluetooth in the **Device** view (or confirm Serial USB logging at `115200` baud if running serial fallback).
- [ ] Confirm `/api/v1/device/info` reports `device_status: "OK"` with the hood closed before capturing session baselines. If `"Check hood"` appears, inspect optical seating and repeat boot dark check (`docs/M3_BRINGUP_CHECKLIST.md`).

---

## 2. Session Metadata Logging
- [ ] Record pseudonymous `subject_code` (`^[A-Za-z0-9_-]{1,32}$`; never enter names or direct identifiers) and pseudonymous `operator_id`.
- [ ] Populate session hardware/environment metadata before acquiring trials:
  - `hood_id` (matching serialized optical hood mount per `docs/HOOD_SPEC.md`)
  - `led_mode` (`WHITE` default unless specifically configured)
  - `ambient_light_lux` (measured or logged room illuminance)
  - `hand` and `finger` site labels
  - `consent_verified` as attested under the **approved protocol** (`false` blocks non-simulated exports cleanly).

---

## 3. Capture & Serial-Log Fallback Recovery (`qcrt import-serial`)
- [ ] Observe live BLE trial acquisition cleanly through **Measure**; confirm trials persist `algo_version`, `config_hash`, `quality_label`, and hardware `analyse_us` (when reported).
- [ ] If Bluetooth link drops or is unavailable during a bench/pilot capture, flash or run the serial-logging firmware build (`pio run -d firmware -e esp32_myosa_serial`, which enables `-DQCRT_SERIAL_LOG=1` on a low-priority queue outside the acquisition mutex), save the raw Serial monitor capture (`QCRT_FRAME,...` and `QCRT_RESULT ...` lines) to `<capture>.log`, and ingest it into the gateway store via:
  ```bash
  qcrt import-serial --log <capture>.log --db pilot_data.sqlite3 --subject-code <SUBJ> --hood-id <HOOD> --led-mode WHITE --operator-id <OP> [--consent-verified]
  ```
- [ ] Verify session summary aggregates via `GET /api/v1/sessions/{id}/summary` (`accepted_count`, `rejected_count`, `top_rejection_reasons`).

---

## 4. Export & Integrity Archival
- [ ] Export consented sessions via `qcrt export --db pilot_data.sqlite3 --session-id <id> --format csv --out-dir ./exports` (or Parquet via **Records → Advanced**).
- [ ] Confirm exported files include `export_schema_version` (`1.1.0`), `algo_version`, `config_hash`, and the companion `session_<id>_DATASHEET.md` referencing `docs/DATA_DICTIONARY.md`.
- [ ] Back up the SQLite database (`pilot_data.sqlite3`) and raw Serial fallback logs according to the approved protocol's data-management plan.
