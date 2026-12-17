# WANTWO qCRT — MYOSA-Native Quantitative Capillary Refill Time Meter

[![WANTWO qCRT CI](https://github.com/atharveeee-netizen/myosa/actions/workflows/ci.yml/badge.svg)](https://github.com/atharveeee-netizen/myosa/actions/workflows/ci.yml)

> **Mandatory Notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

An open-source software platform for the **MYOSA Event 7.0 (IEEE APSCON 2027)** pneumatic-optical qCRT instrument built around the MYOSA Mini Kit (`ESP32-WROOM-32E`, `BMP180`, `APDS9960`, `MPU6050`, `SSD1306`).

---

## Verification & Hardware Status Matrix

| Subsystem | Current Status | Notes |
| --- | --- | --- |
| Zero-allocation C++17 `core/` (FSM, G1–G9 gates, Gauss–Newton fit, dual bootstrap, CRC-16 BLE codec) | **Verified in CI** | Compiled and tested via MSVC (`Windows`), `g++` + `gcovr >= 90%` (`Ubuntu`), and golden parity against `reference_dsp.py`. |
| Python simulator, calibration CLI, statistical analysis CLI, FastAPI `/api/v1` gateway, offline Stitch UI | **Verified in CI & browser** | Runs offline behind frozen `contracts/openapi.yaml` v1.0; `29+` pytest specs, `mypy`, `ruff`, XSS & CORS checks pass. |
| PlatformIO ESP32 firmware (`MyosaHal`, FreeRTOS tasks + I²C mutex, NimBLE control callbacks + MTU 247, `esp_timer` M3 hook) | **Compile-verified; NOT hardware-tested** | Links cleanly for `esp32dev` (`RAM 32.7%`, `Flash 54.9%`). Awaits physical MYOSA Mini Kit arrival (Milestone M3). |
| Sensor wiring (`MPU6050` at `0x69` primary / `0x68` fallback vs EOI Table 2 `0x68`, `GPIO 4` vs `OLED_RESET`) | **Unverified until M3 hardware arrival** | Probing + chip-ID validation written in `firmware/src/myosa_hal.cpp`; hardware scan runs at `H-01`. |
| `BleDevice` client (`python/qcrt/device.py`) & `bleak` GATT transport | **Mock-GATT verified; hardware unverified** | Tested end-to-end against CRC-16 mock GATT + dump recovery; live ESP32 BLE runs at `H-03`. |
| `NFR-04` ESP32 `ANALYSE` timing | **UNMEASURED ESTIMATE (`host_ms x 25`)** | True on-device `esp_timer_get_time()` timing runs via Serial `'b'` on ESP32 hardware (`H-02`). |

---

## Prerequisites

- **Python:** `3.11+` (`3.12` tested in CI).
- **C++17 Compiler:**
  - **Linux/macOS:** `g++` or `clang++` (`gcovr` optional for C++ line coverage).
  - **Windows:** Visual Studio 2019/2022/BuildTools (`cl.exe` via `vcvars64.bat`, auto-detected by `scripts/build_core.py`) or MinGW `g++`. Run commands in PowerShell using `;` rather than bash `&&` when chaining.
- **Optional:**
  - `bleak` (`pip install -e "./python[ble,dev]"`) for live Bluetooth Low Energy hardware sessions.
  - `platformio` (`pip install platformio`) for compiling/flashing `firmware/` (`espressif32@9.0.0`).

---

## Quick Start

```bash
# 1. Install the editable Python package and dev dependencies
pip install -e "./python[dev]"

# 2. Sync check between canonical docs/ and .spec/, then generate traceability matrix
python scripts/sync_docs.py --check
python scripts/generate_trace.py --check

# 3. Build C++17 shared library, run native C++ unit tests, and run noisy SimHal demo
python scripts/build_core.py

# 4. Run golden parity, mypy, ruff, and full pytest suite with coverage
python scripts/generate_golden.py
ruff check python tests scripts
mypy python/qcrt --ignore-missing-imports
pytest tests/python -v --cov=qcrt --cov-report=term-missing

# 5. Run the 2-minute APSCON E2E simulator demo & multi-seed NFR benchmark
python scripts/run_e2e_demo.py
python scripts/run_bench.py --trials 500 --seeds 3

# 6. Run the deterministic backlog loop (state stored in gitignored state.json)
python scripts/syzygy_loop.py

# 7. Launch the offline FastAPI gateway + vendored Stitch UI at http://127.0.0.1:8000/
python -m qcrt.cli serve
```

> Equivalent `make` targets: `make verify`, `make test`, `make cov`, `make bench`, `make e2e`, `make loop`, `make docs-sync`, `make trace`.

---

## Expected Benchmark Output (`python scripts/run_bench.py --trials 500 --seeds 3`)

- **Nominal multi-seed sweep (`1,500` trials, `seeds = [2027, 3036, 4045]`, `τ ∈ [1, 6] s`, MST `1..10`):**
  - **NFR-01:** `mean_rel_tau_error ~ 1.0%`, `p95_rel_tau_error ~ 2.7%` (both gated `< 5.0%`; tail `max` also reported).
  - **NFR-02:** `moving_block` 95% coverage `~92.1%` (Wilson 95% CI `[90.7%, 93.4%]`, gated in `[90%, 98%]`); `residual` coverage `~83.0%` (Wilson 95% CI `[81.0%, 84.8%]`, reported honestly as autocorrelated-drift ablation).
  - **NFR-04:** Reports host mean evaluation latency plus an explicitly labeled **unmeasured estimate** (`host_ms * 25`); actual ESP32 `esp_timer_get_time()` timing runs on hardware at Milestone M3 (`H-02`).
  - **Primary channels across MST 1..10:** MST 1–6 select `C`, MST 7–9 transition between `C`/`G`/`R`, and MST 10 selects `R`.
- **Adversarial stress suite (`166` trials across MST 8–10, elevated glare, tremor, thermal drift):** Exercises rejection boundaries (`G4`, `G7`, `G8`) with realistic `< 100%` pass rates (~50% under adversarial tremor) and `G`/`R` channel dominance.

---

## Repository Layout

- `docs/` (**Canonical Specs:** `PRD.md`, `TRD.md`, `LOOP.md`, `TRACE.md`, `M3_BRINGUP_CHECKLIST.md`, `DATASET_DATASHEET.md`, `adr/`) & `.spec/` (`.spec/PRD.md` and `.spec/TechSpec.md` auto-generated from `docs/` via `scripts/sync_docs.py`).
- `core/`: Zero-allocation C++17 DSP, FSM, G1–G9 gates, dual bootstrap, BLE CRC codec, and `capi.h`.
- `firmware/`: Pinned PlatformIO ESP32 firmware (`espressif32@9.0.0`, `NimBLE-Arduino@1.4.3`) + native `SimHal`.
- `python/qcrt/`: `core_bridge.py`, `simulator.py`, `reference_dsp.py`, `device.py`, `gateway/`, `calibration.py`, `analysis.py`.
- `frontend/`: Fully offline Stitch monochrome workbench (`/assets/tailwind.css` + `/assets/fonts/`) with XSS-safe DOM updates.
- `contracts/openapi.yaml`: Frozen OpenAPI v1.0 contract.

---

## Licensing

- Source code is licensed under **Apache-2.0** ([LICENSE](LICENSE)).
- Documentation and specifications are licensed under **CC BY 4.0**.
