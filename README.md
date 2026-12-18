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

# CLI bench, serial fallback, & statistical analysis workflows (not exposed in the normal UI)
python scripts/run_e2e_demo.py
python scripts/run_bench.py --trials 500 --seeds 3
python -m qcrt.cli import-serial --help
python -m qcrt.cli calibrate --help
python -m qcrt.cli analyze --help
python -m qcrt.cli export --help
```

---

## Verification & Hardware Status Matrix

| Subsystem | Current Status | Notes |
| --- | --- | --- |
| Zero-allocation C++17 `core/` (`ALGO_VERSION = "1.0.0"`, FSM, G1–G9, Hampel-3 spikes, Gauss–Newton fit, dual bootstrap, quality label, CRC-16) | **Verified in CI** | Compiled via MSVC (`Windows`), `g++` + `gcovr >= 90%` (`Ubuntu`), PlatformIO `pio test -e native`, and golden-checked against `reference_dsp.py`. |
| Adversarial simulator (`N = 500 × 3` seeds, MST 1–10 contrast, fault injectors, `g7_mode = absolute \| cnr` ablation) | **Simulated (CI-verified)** | Host simulator characterizes noise/fault envelopes cleanly (`NFR-01` & `NFR-02` `moving_block`); biological clinical performance is NOT measured until approved pilot. |
| Hardware-first FastAPI gateway, SQLite store, & offline ES-module clinical UI | **Verified in CI & headless browser** | Zero external CDNs; self-hosted fonts; defaults to Bluetooth hardware; `Measure`, `Records`, `Device`, `Help`, `/sessions/{id}/summary`, and `qcrt import-serial` fallback. |
| PlatformIO ESP32 firmware (`MyosaHal`, FreeRTOS tasks + I²C mutex, NimBLE callbacks, boot NVS self-check, `esp_timer` `analyse_us`) | **Compile-verified & mock-HAL tested; NOT hardware-tested** | Builds cleanly in CI (`pio run -e esp32_myosa`); boot check verified against `SimHal`; awaits physical MYOSA Mini Kit bring-up (`M3-01`..`M3-04` and human gates `H-04`, `H-07`, `H-08` in `docs/M3_BRINGUP_CHECKLIST.md`). Hardware-first E2E test over mock GATT transport (`X-09`). |
| `BleDevice` live streaming client & gap-recovery (`python/qcrt/device.py`) | **Mock-GATT tested; NOT hardware-tested** | Live stream, gap dump recovery, disconnect handling, and abort verified against mock GATT; reusable `MockGattTransport` class (`device.py`) for E2E tests. Physical BLE test awaits `M3-03`. |
| `NFR-04` ESP32 `ANALYSE` latency (`analyse_us`) | **UNMEASURED ESTIMATE (`host_ms x 25`)** | `esp_timer_get_time()` instrumentation written in firmware (`bytes 104..107` / `QCRT_RESULT`), labeled `"estimate"` in bench reports until live board capture (`H-07`). |
| Clinical UI browser smoke tests | **SIMULATION (Playwright, optional)** | Console errors, demo-banner scoping, disclaimer visibility, above-fold layout at 1280×800 and 768×1024, keyboard navigation, and axe-core accessibility (`X-10`). Skips when browsers not installed. |
| Optical Hood CAD & Pilot Study Docs (`HOOD_SPEC.md`, `DATA_DICTIONARY.md`, `PILOT_CHECKLIST.md`) | **Documented (Mentor review pending)** | `HOOD_SPEC.md` locks EOI geometry (`Ai = 1 cm²`, `Ap = 7.1 cm²`, `0°/90°` polarizers, `2 mm` acrylic) and lists open geometric questions for faculty mentor sign-off before fabrication. |

---

## Documentation

- [Algorithm Version Freeze (`ALGO_VERSION`)](docs/ALGORITHM_FREEZE.md)
- [Known Limitations (`KNOWN_LIMITATIONS.md`)](docs/KNOWN_LIMITATIONS.md)
- [Optical Hood & Mount Specification (`HOOD_SPEC.md`)](docs/HOOD_SPEC.md)
- [Pilot Software Checklist](docs/PILOT_CHECKLIST.md) & [Data Dictionary (`1.1.0`)](docs/DATA_DICTIONARY.md)
- [Operator User Guide](docs/USER_GUIDE.md)
- [Windows & Raspberry Pi Deployment Guide](docs/DEPLOYMENT.md)
- [Clinical UI Design System](docs/UI.md)
- [Competition & Demonstration Materials](docs/competition/README.md)
- [Milestone M3 Bring-Up Checklist](docs/M3_BRINGUP_CHECKLIST.md)
- [Hardware-First Architecture & PRD/TRD](docs/PRD.md)
- [ADR-005: Gate G7 Contrast-to-Noise Option](docs/adr/ADR-005-g7-contrast-to-noise.md)

---

## Licensing

- Source code is licensed under **Apache-2.0** ([LICENSE](LICENSE)).
- Documentation and specifications are licensed under **CC BY 4.0**.
