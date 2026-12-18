# PRD: WANTWO qCRT Software Platform

## 1. Product summary

qCRT turns bedside capillary refill into a controlled, timestamped, quality-gated measurement with an uncertainty interval. This PRD covers the software platform: firmware, core algorithms, protocol, simulator, gateway and analysis. Hardware design (hood, optics, pneumatics) is out of scope but constrains the software.

**Mandatory wording** everywhere a result is shown or served: 'Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.' It is a constant in one source file and tested.

## 2. Goals and non-goals

| Goals | Non-goals |
| --- | --- |
| A complete, tested pipeline from raw frames to t90 with CI and gate verdict, runnable with no hardware | Any clinical claim, threshold-based diagnosis or alerting |
| Firmware that builds for ESP32 and runs its core on a laptop | Frontend or UI (comes from Stitch) |
| A stable, versioned BLE protocol and REST/WebSocket contract | Cloud services, accounts, multi-tenant anything |
| A simulator with known ground truth so accuracy and CI coverage are measurable | Human-subject data collection (needs ethics approval) |
| Open, reproducible, documented code other student labs can reuse | Modifying MYOSA boards |

## 3. Users

| User | Need |
| --- | --- |
| Operator (student at the bench) | Press, hold, release, read t90 and CI, see which gate failed and why |
| Analyst | Pull trials, run agreement and reliability statistics, run channel and polarizer ablations |
| Contributor (another lab) | Clone, run `make verify`, run the simulator, swap sensors behind the HAL |
| Demo audience at APSCON | A 2-minute run, a deliberate rejection with the failed gate named, a phone log |

## 4. Releases

| Release | Window | Content |
| --- | --- | --- |
| R0 | Now | Simulator, reference DSP, C++ core, FSM, gates, protocol, gateway in simulated mode. No hardware. |
| R1 | M2, Dec 2026 to Jan 2027 | Calibration tooling for HX711 and TMP117 bench data, simulator tau-error validation, thermal-drift study scripts |
| R2 | M3 to M4, on kit receipt | Real drivers, 400 kHz I²C, OLED, BLE on device, on-device timing and ANALYSE benchmarks |
| R3 | M5 to M6, APSCON 2027 | Demo scenario, open firmware and dataset release, frontend integration against the frozen contract |
| R4 | Hardware & Pilot Readiness (`H-01..H-12`) | Frozen `ALGO_VERSION` (`1.0.0`), adversarial fault simulator, Hampel-3 spike rejection, opt-in CNR G7 mode, Good/Fair/Rejected quality label, session summary endpoint, `esp_timer` `analyse_us`, boot NVS self-check, PlatformIO native CI, `qcrt import-serial`, `HOOD_SPEC.md`, `DATA_DICTIONARY.md` |

## 5. Functional requirements

Priority: P0 must have, P1 should have, P2 nice to have. Every FR ID must appear in at least one test name or docstring (see traceability in the TRD).

**Device and core**

| ID | Requirement | Pri | Rel |
| --- | --- | --- | --- |
| FR-01 | 8-state FSM: IDLE, BASELINE, PRESS, HOLD, RELEASE, RECORD, ANALYSE, RESULT. A button starts a trial; abort is legal from any state. | P0 | R0 |
| FR-02 | Acquire pressure at 25 Hz or more, optical R,G,B,C at 36 Hz, IMU at 50 Hz or more. Every frame carries a monotonic microsecond stamp and flags (LED state, missed sample, pressure-fresh). | P0 | R0 |
| FR-03 | Press validation from chamber pressure (G1), live pressure band value, hold of 5 s by default (configurable 5 to 10 s), hold completeness (G2). | P0 | R0 |
| FR-04 | Release instant t0 from the pressure drop (Eq. 2), refined by the optical inflection and the IMU; | t0 − release onset | ≤ 0.3 s (G3). | P0 | R0 |
| FR-05 | LED-off dark frames before baseline and after recording; dark subtraction (G5). | P0 | R0 |
| FR-06 | Per-channel normalised recovery (Eq. 4), exponential fit (Eq. 5), t90 = τ ln 10 (Eq. 6), model-free interpolated t90, agreement check (Eq. 7). | P0 | R0 |
| FR-07 | 95% CI by residual bootstrap (200 refits, Eq. 8) and by moving-block bootstrap; method selectable; reported as 'fit CI'. | P0 | R0 |
| FR-08 | Nine gates G1 to G9 with a failed-gate bitmask; a failed trial returns no t90 headline and names the gate. G9 is off by default. | P0 | R0 |
| FR-09 | Primary-channel policy (finding F2); all four channels always reported. | P0 | R0 |
| FR-10 | SSD1306 prompts, live pressure band, result with CI, failed gate; silent during RECORD. | P1 | R2 |
| FR-11 | BLE GATT: control, state, frame stream, result, trial dump, device info. Protocol versioned and CRC-protected. | P0 | R0 |
| FR-12 | Configuration (hold time, record window, LED mode, gate thresholds, `g7_mode`, quality thresholds, CI method) via defaults file and BLE; a `config_hash` covering frozen `ALGO_VERSION` (`1.0.0`) is echoed in every result. | P1 | R0/R4 |
| FR-13 | The same firmware logic runs on a laptop (native build) and on the ESP32 with a simulated sensor layer. | P0 | R0 |

**Gateway**

| ID | Requirement | Pri | Rel |
| --- | --- | --- | --- |
| FR-20 | Device modes: BLE device, simulated device, file replay, and serial-log fallback (`qcrt import-serial`) behind one data pipeline. | P0 | R0/R4 |
| FR-21 | Persist sessions, trials, raw frames, per-channel results, gates, deterministic `quality_label`, `rejected_spike_count`, `analyse_us`, config snapshot, `algo_version`, firmware version, and pilot metadata (`hood_id`, `led_mode`, `ambient_light_lux`, `operator_id`). | P0 | R0/R4 |
| FR-22 | REST and WebSocket API under `/api/v1` (including `/api/v1/sessions/{id}/summary` and device boot `device_status`), matching `contracts/openapi.yaml`. | P0 | R0/R4 |
| FR-23 | Trial integrity: detect dropped notification frames, fetch the full trial dump by sequence number, verify CRC. | P0 | R0 |
| FR-24 | Export CSV and Parquet (`EXPORT_SCHEMA_VERSION = "1.1.0"`) with `DATA_DICTIONARY.md` and `DATASET_DATASHEET.md`; pseudonymised subject codes; consent flag required for non-simulated data. | P1 | R1/R4 |
| FR-25 | The mandatory wording is attached to every result payload. | P0 | R0 |

**Simulator, reference, analysis**

| ID | Requirement | Pri | Rel |
| --- | --- | --- | --- |
| FR-30 | Simulator with known ground-truth τ, skin-tone contrast per channel (MST 1 to 10), shot/read/drift noise, glare leakage, tremor, slow release, clipping, missed bursts, optical spikes, compound faults, and per-MST CLI breakdowns. | P0 | R0/R4 |
| FR-31 | Python reference DSP (`Hampel-3` spike rejection + curve fit + dual bootstrap), cross-checked against the C++ core by golden vectors. | P0 | R0/R4 |
| FR-32 | Analysis CLI: Bland–Altman with limits of agreement, ICC(2,1) and ICC(3,1), mixed-effects models, channel and polarization ablation tables. | P1 | R1 |
| FR-33 | Calibration tool: HX711 force against chamber pressure, effective piston area, linearity, valve margin, thermal-drift estimate; output as JSON. | P1 | R1 |

**Process**

| ID | Requirement | Pri | Rel |
| --- | --- | --- | --- |
| FR-40 | CI on every push: lint, unit, golden, contract, PlatformIO native core tests (`pio test -e native`), and ESP32 compile (`pio run -e esp32_myosa`). | P0 | R0/R4 |
| FR-41 | The syzygy loop (Part 5) drives development from a machine-readable backlog with a deterministic verifier. | P0 | R0 |
| FR-42 | README status matrix, quickstart, ADRs (`ADR-001`..`ADR-005`), `ALGORITHM_FREEZE.md`, `HOOD_SPEC.md`, `DATA_DICTIONARY.md`, `PILOT_CHECKLIST.md`, and `M3_BRINGUP_CHECKLIST.md`. | P1 | R0/R4 |

## 6. Non-functional requirements

| ID | Requirement |
| --- | --- |
| NFR-01 | Simulator accuracy: **mean and p95** relative τ error below 5% (Eq. 9) for τ from 1 s to 6 s at the default noise level, across multiple seeded sweeps (>= 500 trials per seed). Tail `max` is reported alongside `mean` and `p95` and may slightly exceed 5% on extreme noise draws. |
| NFR-02 | CI honesty: report both `moving_block` and `residual` empirical 95% coverage with exact 95% Wilson intervals across seeded simulator sweeps. Pass rule: primary `moving_block` coverage in 90%–98% (autocorrelated residuals under AR(1) drift cause `residual` bootstrap to under-cover as an expected ablation result). |
| NFR-03 | Timing: zero missed optical samples over a 20 s trial on device (R2); host tests assert the logic handles a missed sample cleanly. |
| NFR-04 | ANALYSE finishes in 3 s or less on the ESP32 (`esp_timer_get_time()` exported as `analyse_us`; bench-verified `1924436 us` / `1.924 s` on physical ESP32-WROOM-32E MYOSA kit); when no physical `analyse_us` is supplied, host benchmarks explicitly label timing telemetry as **unmeasured estimate** (`host C+ctypes ms x 25`). |
| NFR-05 | Whole trial from button press to RESULT in 60 s or less at default settings. |
| NFR-06 | The core has no dynamic allocation after init and no Arduino dependency; it compiles on host and ESP32. |
| NFR-07 | Core line coverage 90% or more; every gate has a passing and a failing test. |
| NFR-08 | Everything is deterministic given a seed; CI is reproducible. |
| NFR-09 | No personal data in the repo. Subject codes are pseudonymous. |

## 7. Success metrics

`make verify` green on a clean clone; NFR-01 and NFR-02 reports generated by `make bench`; an end-to-end run (`make e2e`) that produces the demo script of Part 3d of the proposal (good trial, loose press rejected with G1 named, table tap rejected with G4 named) entirely on the simulator; OpenAPI contract frozen at v1.0 before frontend work starts.

## 8. Risks

See findings F1 to F12 in Part 1. The two that can sink the demo are F10 (compute budget) and F8 (timing). Both are therefore benchmarked early.
