# WANTWO qCRT — MYOSA-Native Quantitative Capillary Refill Time Meter

> **Mandatory Notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

An open-source software platform for the **MYOSA Event 7.0 (IEEE APSCON 2027)** pneumatic-optical qCRT instrument built around the MYOSA Mini Kit (`ESP32-WROOM-32E`, `BMP180`, `APDS9960`, `MPU6050`, `SSD1306`).

---

## Architecture Overview

- **`core/`**: Zero-allocation C++17 core (`NFR-06`) implementing the 8-state FSM (`IDLE`..`RESULT`), 9 automated quality gates (`G1`..`G9`), warm-started Gauss-Newton exponential fit ($n_k(t) = A_k e^{-t/\tau_k} + c_k$), dual 200-iteration bootstrap 95% `fit CI` (`residual` and `moving_block`), primary-channel selection, and CRC-16/CCITT-FALSE BLE GATT codec.
- **`firmware/`**: PlatformIO project targeting `ESP32-WROOM-32E` (`MyosaHal` with 400 kHz I2C, raw 36 Hz APDS9960 driver, async BMP180 state machine, silent OLED in `RECORD`, NimBLE GATT) plus `SimHal` for native laptop execution (`FR-13`).
- **`python/qcrt/`**:
  - `core_bridge.py`: `ctypes` bridge running the exact compiled C++17 `qcrt_core` shared library.
  - `simulator.py`: Ground-truth qCRT simulator across MST skin tones `1..10`, LED modes (`WHITE`, `GREEN_525NM`), shot/read/AR(1) drift noise, valve clamp, thermal drift, and fault injectors (`G1`..`G9`).
  - `reference_dsp.py`: Independent NumPy/SciPy reference DSP for golden vector parity (`FR-31`).
  - `gateway/`: FastAPI `/api/v1` REST + WebSocket server matching frozen `contracts/openapi.yaml` v1.0, SQLite persistence, CRC-verified BLE dump recovery, and CSV/Parquet export with consent checks.
  - `calibration.py` & `analysis.py`: HX711/TMP117 bench calibration CLI and Bland-Altman, `ICC(2,1)`, `ICC(3,1)`, linear mixed-effects, and channel/polarizer ablation tools.
- **`frontend/`**: Google Stitch live dashboard (`frontend/index.html`) served at `/` by the FastAPI gateway and wired to `/api/v1` REST + `/api/v1/ws` WebSocket endpoints.
- **`.spec/` & `docs/`**: SYZYGY 8-file SDD suite, `PRD.md`, `TRD.md`, `LOOP.md`, ADRs, and M3 hardware bring-up checklist.

---

## Quick Start

```bash
# 1. Build C++17 shared library, run C++ unit tests, and run native firmware
python scripts/build_core.py

# 2. Verify full test suite, golden parity, and 2-minute APSCON E2E demo
python scripts/generate_golden.py
python -m pytest tests/python -v
python scripts/run_e2e_demo.py

# 3. Run 500-trial accuracy (NFR-01), CI honesty (NFR-02), and timing benchmark
python scripts/run_bench.py --trials 500

# 4. Run the deterministic SYZYGY backlog loop
python scripts/syzygy_loop.py

# 5. Launch the FastAPI gateway + Google Stitch UI at http://127.0.0.1:8000/
PYTHONPATH=python python -m qcrt.cli serve
```

---

## Licensing

- Source code is licensed under **Apache-2.0** (`LICENSE`).
- Documentation and specifications are licensed under **CC BY 4.0**.
