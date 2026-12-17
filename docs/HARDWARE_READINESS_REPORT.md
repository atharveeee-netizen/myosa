# WANTWO qCRT — Hardware & Pilot Readiness Report (`H-01`..`H-12`)

> **Mandatory Notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

**Target Milestone:** Hardware & Pilot Readiness (`R4`, following Hardware-First UI `U-01`..`U-13` documented in [docs/UI_REPORT.md](UI_REPORT.md))  
**Frozen Algorithm Version:** `ALGO_VERSION = "1.0.0"` ([docs/ALGORITHM_FREEZE.md](ALGORITHM_FREEZE.md))  
**Export Schema Version:** `EXPORT_SCHEMA_VERSION = "1.1.0"` ([docs/DATA_DICTIONARY.md](DATA_DICTIONARY.md))  
**Classification Scope:** Zero clinical diagnosis, zero clinical thresholds, zero machine-learning black boxes, zero pre-fit smoothing. Physical MYOSA Mini Kit bring-up items remain explicitly marked **awaiting physical hardware / human gate**.

---

## 1. Completed & Gated Backlog Summary (`H-01`..`H-12`)

| ID | Summary | Status | Commit | Key Artifacts / Files |
| --- | --- | --- | --- | --- |
| `H-01` | Algorithm version freeze across C++ core, `config_hash`, API, and exports | `done` | `4cea595` | `core/include/qcrt/{types.hpp,capi.h}`, `core/src/{config,gates,capi}.cpp`, `docs/ALGORITHM_FREEZE.md` |
| `H-02` | Adversarial fault simulator (single + compound faults) & per-MST bench CLI | `done` | `c8c8636` | `python/qcrt/simulator.py`, `scripts/run_bench.py`, `tests/python/test_simulator_nfr.py` |
| `H-03` | Pre-normalization Hampel median-of-3 optical spike rejection (`rejected_spike_count`) | `done` | `7b2c521` | `core/src/{dsp,gates}.cpp`, `python/qcrt/reference_dsp.py`, `tests/cpp/test_core.cpp` |
| `H-04` | Configurable Gate G7 contrast mode (`g7_mode = absolute \| cnr`, default `absolute`) + `ADR-005` | `awaiting_human_gate` | `58e83bf` | `docs/adr/ADR-005-g7-contrast-to-noise.md`, `core/`, `scripts/run_bench.py`, `docs/M3_BRINGUP_CHECKLIST.md` §5 |
| `H-05` | Deterministic `Good` / `Fair` / `Rejected` quality label from provisional TRD rules | `done` | `cce008e` | `core/src/gates.cpp`, `python/qcrt/{reference_dsp,storage,exporter}.py`, `docs/TRD.md` §8, `frontend/` |
| `H-06` | Session statistics endpoint `GET /api/v1/sessions/{session_id}/summary` & OpenAPI | `done` | `054bcd0` | `python/qcrt/gateway/{app,schemas}.py`, `python/qcrt/storage.py`, `contracts/openapi.yaml` |
| `H-07` | On-device ESP32 `esp_timer` `analyse_us` wiring, storage, & `NFR-04` `"estimate"` rule | `awaiting_human_gate` | `235b895` | `core/src/{fsm,protocol}.cpp`, `firmware/src/main.cpp`, `python/qcrt/{protocol,device,storage}.py`, `docs/M3_BRINGUP_CHECKLIST.md` §6 |
| `H-08` | Startup dark/offset self-check outside FSM with ESP32 NVS (`OK \| Check hood`) | `awaiting_human_gate` | `8a28372` | `core/include/qcrt/{hal,self_check}.hpp`, `core/src/self_check.cpp`, `firmware/src/{main,myosa_hal,sim_hal}.cpp`, `docs/M3_BRINGUP_CHECKLIST.md` §7 |
| `H-09` | PlatformIO `[env:native]` C++ core test runner (`pio test -d firmware -e native`) in CI | `done` | `4a82d4b` | `firmware/platformio.ini`, `firmware/test/test_core/test_main.cpp`, `.github/workflows/ci.yml` |
| `H-10` | Pilot readiness: `qcrt import-serial`, pilot metadata, versioned schema, docs | `done` | `e7c8c26` | `firmware/src/main.cpp`, `python/qcrt/{serial_import,cli,storage,exporter}.py`, `docs/DATA_DICTIONARY.md`, `docs/PILOT_CHECKLIST.md` |
| `H-11` | Measurable optical hood specification (`Ai=1cm²`, `Ap=7.1cm²`, `0°/90°`, `G5`, mentor open questions) | `done` | `4096f5a` | `docs/HOOD_SPEC.md` |
| `H-12` | Documentation, PRD, TRD, ADRs, README status matrix, `.spec/`, `TRACE.md`, CHANGELOG sync | `done` | `95cae0f` | `docs/{PRD,TRD,TRACE}.md`, `docs/adr/ADR-00{3,4}*.md`, `README.md`, `CHANGELOG.md`, `.spec/` |

---

## 2. Host Verification & Simulator Benchmark Results

All checks below were executed cleanly after committing `H-12`:

- **C++17 Core Build & Native Unit Tests (`python scripts/build_core.py`):** MSVC build of `qcrt_core.dll` and native `test_core.exe` passed (`[PASS] All C++ core tests passed.`). Native demo binary prints `State=RESULT Passed=1 Primary=C t90_optical=4.131s fit_CI=[4.082, 4.178] OLED_in_RECORD=0`.
- **Golden Parity (`python scripts/generate_golden.py`):** C++ `core/` vs Python `reference_dsp.py` across 5 canonical scenarios matched within floating-point noise (`max_tau_diff_s = 3.27e-07`, `max_t90_diff_s = 7.04e-07`).
- **Python Test Suite (`python -m pytest tests/python -q`):** `65 passed in 18.56s` (`0` failed, `0` skipped), covering golden parity, C++ gates/FSM/self-check/quality label, BLE binary protocol CRC + `analyse_us` slot, mock-GATT drop/disconnect/abort recovery, mandatory disclaimer, FastAPI & OpenAPI v1.0 contract, `qcrt import-serial`, `ui_copy` clinical lint, and `HOOD_SPEC.md` / doc sync checks.
- **Static & Docs Checks:**
  - `python -m mypy python/qcrt --ignore-missing-imports`: `Success: no issues found in 16 source files`
  - `python -m ruff check python scripts tests`: `All checks passed!`
  - `python scripts/sync_docs.py --check` & `python scripts/generate_trace.py --check`: up to date.
  - `python scripts/run_e2e_demo.py`: `All checks passed!` (accepted `G`..`C` recovery, loose-press `G1` rejection, table-tap `G4` rejection, version `1.1.0` CSV export).
- **500-Trial Multi-Seed Benchmark (`python scripts/run_bench.py --trials 500`, seeds `2027, 3036, 4045`, `N = 1500` nominal trials):**
  - `passed_trials`: `1500 / 1500` (`1.0`)
  - `NFR-01` relative $\tau$ error: `mean = 0.010202`, `p95 = 0.026805`, `max = 0.048904` (`nfr01_pass = true`)
  - `NFR-02` dual 95% fit-CI coverage:
    - Primary `moving_block`: `0.9213` (Wilson 95% CI `[0.9066, 0.9339]`, `nfr02_pass = true`)
    - Reference `residual`: `0.8300` (Wilson 95% CI `[0.8102, 0.8482]`)
  - `NFR-04` ESP32 `ANALYSE` timing: **`estimate`** (`host_mean_eval_ms = 25.542 ms`, `esp32_unmeasured_estimate_ms = 638.555 ms`, `measured_mean_ms = null`; budget `3000.0 ms`). Real hardware latency remains **unmeasured** until a physical MYOSA capture supplies `analyse_us`.
  - `H-03` Hampel-3 Spike Ablation (`20` spike-injected trials): `pass_rate_with_spike_rejection = 1.0`, `pass_rate_without_spike_rejection = 0.0`, clean non-regression within `0.1 pp` verified against stored `v1.0.0` baseline.
  - `H-04` G7 Mode Comparison (`default_mode = "absolute"`, `human_gate_status = "awaiting_human_decision"`): `100 / 100` pass across MST `1..10` for both `absolute` and `cnr` in nominal sweep; low-contrast & glare hardware trade-off awaits physical MYOSA skin-tone dataset review.
  - Stress (`166` trials, MST `8–10` + tilt/motion stress): `84 / 166` passed (`winning_channels: G=40, R=44`; `82` rejected on `G4`).
  - Adversarial Fault Suite (`270` trials across `9` single/compound fault scenarios): `60 / 270` passed (`MISSED_BURST_3` `30/30`, `OPTICAL_SPIKE` `30/30`; injected `G3`, `G4`, `G6`, and `G7` fault scenarios rejected `0/30` cleanly on their target gates).

---

## 3. Open `HUMAN-GATE` Tasks & Pre-Pilot Actions

Code and automated host/mock tests for these items are finished; in addition, integration with `origin/main` (`6b13676`, `4fbd267`, `bd4fc9a`) incorporates NimBLE stack updates, worker-thread BLE dispatch, OLED throttling, and the `#ifdef QCRT_TARGET_ESP32` single-precision optimization (commit message `bd4fc9a` notes `1.92 s` on ESP32). Physical MYOSA verification on the merged firmware binary remains open for the human-gate checks below:

1. **`H-04` — Gate G7 Default Contrast Mode Review ([docs/M3_BRINGUP_CHECKLIST.md](M3_BRINGUP_CHECKLIST.md) §5, [docs/adr/ADR-005-g7-contrast-to-noise.md](adr/ADR-005-g7-contrast-to-noise.md)):** Evaluate real LED-on baseline noise `sigma_base` and modulation contrast across skin tones before deciding whether `g7_mode` remains `"absolute"` or transitions to `"cnr"` via an explicit `ALGO_VERSION` increment.
2. **`H-07` — On-Device `esp_timer` `ANALYSE` Benchmark ([docs/M3_BRINGUP_CHECKLIST.md](M3_BRINGUP_CHECKLIST.md) §6):** Flash `[env:esp32_myosa]`, send `'b'` over Serial (`115200` baud) to read `[M3_BENCH] analyse_us=<us>`, confirm `analyse_us <= 3000000` (`NFR-04`), verify non-null `analyse_us` persistence in `GET /api/v1/trials/{id}`, and pass `--device-analyse-us` to `scripts/run_bench.py` to retire the `"estimate"` label.
3. **`H-08` — Startup Boot Dark & NVS Self-Check Verification ([docs/M3_BRINGUP_CHECKLIST.md](M3_BRINGUP_CHECKLIST.md) §7):** Boot the assembled MYOSA Mini with hood closed (`[BOOT_CHECK] device_status=OK nvs_saved=1` -> power cycle -> `nvs_loaded=1`) and intentionally open toward room light (`device_status=Check hood nvs_saved=0`), verifying BLE `DEVICE_INFO` and `GET /api/v1/device/info`.
4. **`M3-01`..`M3-04` Hardware Bring-Up Milestones ([docs/M3_BRINGUP_CHECKLIST.md](M3_BRINGUP_CHECKLIST.md) §1–4):** Confirm non-modifying `GPIO` pins in `firmware/include/pins.hpp`, verify `0x69` vs `0x68` MPU6050 I²C address at `400 kHz` (`<= 3.0 ms` read cycle), confirm `3.3 V` rail stability with BLE + OLED + DC LED active, and execute the thermal-drift bench study (`F7`).
5. **Optical Mount Mentor Sign-Off ([docs/HOOD_SPEC.md](HOOD_SPEC.md) §7):** Finalize LED-to-skin standoff, emitter-sensor pitch, internal baffle septum, acrylic-vs-polarizer axial stack order, crossed-polarizer angular tolerance, cuff elastomer preload interaction, and PMMA vs borosilicate cleaning selection prior to CAD freeze.
