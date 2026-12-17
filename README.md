# WANTWO qCRT — Optical Capillary Refill Indicator & Platform

[![WANTWO qCRT CI](https://github.com/atharveeee-netizen/myosa/actions/workflows/ci.yml/badge.svg)](https://github.com/atharveeee-netizen/myosa/actions/workflows/ci.yml)

> **Mandatory Notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

An offline, hardware-first pneumatic-optical capillary refill measurement application built around the **MYOSA Mini Kit** (`ESP32-WROOM-32E`, `BMP180`, `APDS9960`, `MPU6050`, `SSD1306`) and a zero-allocation C++17 processing core.

---

## Hardware-First Quick Start

```bash
# 1. Install the editable Python package with BLE + dev support
pip install -e "./python[ble,dev]"

# 2. Build the zero-allocation C++17 processing core
python scripts/build_core.py

# 3. Launch the offline clinical web app in hardware mode (http://127.0.0.1:8000/)
python -m qcrt.cli serve
```

Optional runtime flags:
- `--demo`: Enable virtual simulated sensor runs (`/api/v1/trials/run` and interactive demo mode, labeled permanently by the amber `"Demo mode: simulated data"` banner).
- `--service`: Enable guided force-pressure calibration under **Device**.

---

## Command-Line Tools & Verification

```bash
# Sync & contract checks
python scripts/sync_docs.py --check
python scripts/generate_trace.py --check

# Golden parity, test suite, lint, and type checking
python scripts/generate_golden.py
python -m ruff check python tests scripts
python -m mypy python/qcrt --ignore-missing-imports
python -m pytest tests/python -q --cov=qcrt

# CLI bench & statistical analysis workflows (not exposed in the normal UI)
python scripts/run_e2e_demo.py
python scripts/run_bench.py --trials 500 --seeds 3
python -m qcrt.cli calibrate --help
python -m qcrt.cli analyze --help
python -m qcrt.cli export --help
```

---

## Verification & Hardware Status Matrix

| Subsystem | Current Status | Notes |
| --- | --- | --- |
| Zero-allocation C++17 `core/` (FSM, G1–G9 gates, Gauss–Newton fit, dual bootstrap, CRC-16 codec) | **Verified in CI** | Compiled via MSVC (`Windows`), `g++` + `gcovr >= 90%` (`Ubuntu`), and golden-checked against `reference_dsp.py`. |
| Hardware-first FastAPI gateway & offline ES-module clinical UI | **Verified in CI & headless browser** | Zero external CDNs; self-hosted fonts; defaults to Bluetooth hardware; `Measure`, `Records`, `Device`, `Help` views. |
| PlatformIO ESP32 firmware (`MyosaHal`, FreeRTOS tasks + I²C mutex, NimBLE control callbacks) | **Compile-verified; NOT hardware-tested** | Builds cleanly in CI; awaits physical MYOSA Mini Kit bring-up (`H-01`..`H-04` in `docs/M3_BRINGUP_CHECKLIST.md`). |
| `BleDevice` live streaming client & gap-recovery (`python/qcrt/device.py`) | **Mock-GATT verified; hardware unverified** | Live stream, gap dump recovery, disconnect handling, and abort verified against mock GATT; hardware test at `H-03`. |
| `NFR-04` ESP32 `ANALYSE` timing | **UNMEASURED ESTIMATE (`host_ms x 25`)** | Measured `esp_timer` timing added in hardware phase; physical kit measurement at `H-02`. |

---

## Documentation

- [Operator User Guide](docs/USER_GUIDE.md)
- [Windows & Raspberry Pi Deployment Guide](docs/DEPLOYMENT.md)
- [Clinical UI Design System](docs/UI.md)
- [Milestone M3 Bring-Up Checklist](docs/M3_BRINGUP_CHECKLIST.md)
- [Hardware-First Architecture & PRD/TRD](docs/PRD.md)

---

## Licensing

- Source code is licensed under **Apache-2.0** ([LICENSE](LICENSE)).
- Documentation and specifications are licensed under **CC BY 4.0**.
