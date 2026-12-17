# WANTWO qCRT Data Dictionary (`EXPORT_SCHEMA_VERSION = "1.1.0"`)

> **Mandatory Notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

This data dictionary defines every column emitted by `export_session_dataset()` (`csv` / `parquet`) and archived in SQLite (`QcrtStorage`).

---

## 1. Export & Session Metadata Columns

| Column | Type | Nullable | Description |
| --- | --- | --- | --- |
| `export_schema_version` | `string` | No | Version of the export schema (`"1.1.0"`). |
| `trial_id` | `integer` | No | Monotonic local trial primary key. |
| `session_id` | `integer` | No | Parent session identifier. |
| `subject_code` | `string` | No | Pseudonymized subject identifier (`^[A-Za-z0-9_-]{1,32}$`). Direct names/PII prohibited (`NFR-09`). |
| `source_type` | `string` | No | Capture path (`simulated`, `demo`, `bench`, `ble`, `serial`). |
| `consent_verified` | `boolean` | No | Must be `true` before non-simulated sessions export (`FR-24`). |
| `mst_tone` | `integer` | Yes | Optional Monk Skin Tone `1..10` for benchmark stratification (never consumed by DSP gates). |
| `hood_id` | `string` | Yes | Identifier of physical optical hood unit used (`FR-42`, `docs/HOOD_SPEC.md`). |
| `led_mode` | `string` | Yes | Session illumination mode (`WHITE`, `GREEN_525NM`, `OFF`). |
| `ambient_light_lux` | `float` | Yes | Recorded ambient room illuminance (lux) during setup. |
| `operator_id` | `string` | Yes | Pseudonymized operator identifier (`^[A-Za-z0-9_-]{1,32}$`). |
| `session_algo_version` | `string` | No | `ALGO_VERSION` recorded on the session (`"1.0.0"`). |

---

## 2. Trial Quality, Timing & Provenance Columns

| Column | Type | Nullable | Description |
| --- | --- | --- | --- |
| `passed` | `boolean` | No | Overall acceptance flag across enabled quality gates (`G1..G9`). |
| `quality_label` | `string` | No | Deterministic quality class (`Good`, `Fair`, or `Rejected`; provisional rules in `docs/TRD.md`). |
| `failed_gate_mask` | `integer` | No | Bitmask of failed quality gates (`0x001` G1 .. `0x100` G9). |
| `primary_failed_gate` | `string` | Yes | Lowest-index failed gate (`G1`..`G9`), or `null` when passed. |
| `primary_channel` | `string` | Yes | Highest-contrast passing channel (`R`, `G`, `B`, `C`), or `null` when rejected. |
| `t90_optical_s` | `float` | Yes | Optical 90% blanch recovery time in seconds (`tau * ln(10)`). `null` when rejected. **Not calibrated to clinical CRT thresholds.** |
| `fit_ci_low_s` | `float` | Yes | Lower 95% bootstrap fit confidence interval bound (seconds), labeled strictly `fit CI`. |
| `fit_ci_high_s` | `float` | Yes | Upper 95% bootstrap fit confidence interval bound (seconds). |
| `ci_method` | `string` | No | Bootstrap CI variant (`moving_block` or `residual`). |
| `ci_label` | `string` | No | Fixed interval label (`"fit CI"`). |
| `config_hash` | `string` | No | 32-bit hex FNV-1a fingerprint over `ALGO_VERSION` and all active config fields. |
| `rejected_spike_count` | `integer` | No | Count of single-sample raw optical outliers replaced by Hampel median-of-3 across channels before normalization. |
| `analyse_us` | `integer` | Yes | On-device ESP32 `esp_timer_get_time()` `ANALYSE` duration in microseconds (`null` when not captured on physical hardware). |
| `algo_version` | `string` | No | Frozen algorithm version (`ALGO_VERSION`, e.g. `"1.0.0"`). |
| `firmware_version` | `string` | No | Firmware semantic version (`"0.1.0-r0"`). |
| `protocol_version` | `integer` | No | BLE binary frame protocol version (`1`). |
| `mandatory_disclaimer` | `string` | No | Verbatim non-diagnostic notice. |

---

## 3. Per-Channel Columns (`p` in `r`, `g`, `b`, `c`)

| Column | Type | Nullable | Description |
| --- | --- | --- | --- |
| `<p>_tau_s` | `float` | No | Fitted exponential decay constant `tau` (seconds). |
| `<p>_t90_optical_s` | `float` | No | Fitted `tau * ln(10)` (seconds). |
| `<p>_t90_interp_s` | `float` | No | Model-free smoothed crossing `t90` cross-check (seconds). |
| `<p>_r2` | `float` | No | Coefficient of determination (`R^2`) on normalized recovery curve. |
| `<p>_contrast_counts` | `float` | No | Blanch modulation contrast `I_rel - I_base` in dark-corrected ADC counts. |
| `<p>_passed` | `boolean` | No | Channel pass status across `G6`, `G7`, and `G8`. |
