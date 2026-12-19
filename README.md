# WANTWO qCRT — Optical Capillary Refill Indicator & Platform

[![WANTWO qCRT CI](https://github.com/atharveeee-netizen/myosa/actions/workflows/ci.yml/badge.svg)](https://github.com/atharveeee-netizen/myosa/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![License: CC--BY 4.0](https://img.shields.io/badge/docs-CC--BY%204.0-lightgrey.svg)](docs)

> **Mandatory Notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

An offline, hardware-first pneumatic-optical capillary refill measurement platform built around the **MYOSA Mini Kit** (`ESP32-WROOM-32E`, `BMP180`, `APDS9960`, `MPU6050`, `SSD1306`) with a zero-allocation C++17 processing core, FastAPI gateway, and an offline ES-module clinical UI.

---

## Status at a Glance

| Area | Status |
|---|---|
| C++17 core (DSP, FSM, 9 gates, quality labels) | **Verified in CI** — `g++` + `gcovr >= 90%` coverage, golden-checked against Python reference |
| Adversarial simulator (N = 1500 trials, MST 1–10) | **Simulated (CI-verified)** — NFR-01/02/04 all pass |
| FastAPI gateway + SQLite + clinical UI | **Verified in CI & headless browser** |
| ESP32 firmware | **Compile-verified** — builds in CI; awaits physical hardware |
| BLE streaming client | **Mock-GATT tested** — reusable `MockGattTransport` for E2E tests |
| Browser accessibility | **Playwright smoke tests** — axe-core, keyboard nav, above-fold checks |
| Hardware bring-up | **Pending** — `M3-01`..`M3-04` human gates in [M3_BRINGUP_CHECKLIST.md](docs/M3_BRINGUP_CHECKLIST.md) |

---

## Quick Start

### Demo Mode (No Hardware Needed)

```bash
# 1. Install the editable Python package
pip install -e "./python[dev]"

# 2. Build the C++17 processing core
python scripts/build_core.py

# 3. Launch the clinical web app with simulated sensor data
python -m qcrt.cli serve --demo

# Open http://127.0.0.1:8000/ — amber "Demo mode" banner is visible
```

### Hardware Mode (With MYOSA Mini Kit)

```bash
# 1. Install with BLE support
pip install -e "./python[ble,dev]"

# 2. Build the core
python scripts/build_core.py

# 3. Flash ESP32 firmware (requires PlatformIO)
pio run -d firmware -e esp32_myosa
pio device monitor --baud 115200

# 4. Launch the app in hardware mode (BLE default)
python -m qcrt.cli serve
```

### Service Mode (Calibration Only)

```bash
# Enable guided force-pressure calibration under Device view
python -m qcrt.cli serve --service
```

---

## Verification & Testing

Run the full verification suite:

```bash
# One-liner: sync docs, lint, build, test, bench, e2e
make verify

# Individual steps:
python scripts/sync_docs.py --check          # Docs & .spec/ sync
python scripts/generate_trace.py --check     # Traceability matrix
python scripts/check_confirmations.py        # Pins vs hardware/confirmations.yaml
python -m ruff check python tests scripts    # Lint
python -m mypy python/qcrt                   # Type checking
python scripts/build_core.py                 # C++ core + tests
python scripts/generate_golden.py            # Golden vector parity
python -m pytest tests/python -q             # Unit + integration tests
python scripts/run_bench.py --trials 500 --seeds 3  # NFR-01/02/04 benchmarks
python scripts/run_e2e_demo.py               # End-to-end simulator demo
python scripts/syzygy_loop.py                # Declarative backlog verification
```

### Browser Smoke Tests (Optional)

```bash
pip install playwright
playwright install chromium
make ui-test
```

---

## Command-Line Tools

| Tool | Description |
|---|---|
| `qcrt serve` | Launch clinical web app (hardware or demo mode) |
| `qcrt import-serial` | Offline fallback: import serial frame logs to SQLite |
| `qcrt calibrate` | HX711 force vs chamber pressure calibration CLI |
| `qcrt analyze` | Bland–Altman, ICC, mixed-effects statistical analysis |
| `qcrt export` | CSV / Parquet export with `EXPORT_SCHEMA_VERSION = "1.1.0"` |

```bash
python -m qcrt.cli import-serial --help
python -m qcrt.cli calibrate --help
python -m qcrt.cli analyze --help
python -m qcrt.cli export --help
```

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────┐
│  Clinical UI (offline ES modules, zero CDN)             │
│  Measure │ Records │ Device │ Help                       │
├─────────────────────────────────────────────────────────┤
│  FastAPI Gateway (REST + WebSocket, /api/v1)            │
│  SQLite persistence │ Session summary │ Export (CSV/Parquet) │
├─────────────────────────────────────────────────────────┤
│  BleDevice / MockGattTransport / Simulator / Serial      │
│  BLE GATT │ Gap recovery │ CRC dump │ Abort              │
├─────────────────────────────────────────────────────────┤
│  C++17 Core (zero-allocation)                           │
│  ALGO_VERSION="1.0.0" │ 8-state FSM │ G1–G9 │ Hampel-3 │
│  Dual bootstrap │ Gauss–Newton fit │ Quality labels      │
├─────────────────────────────────────────────────────────┤
│  ESP32 Firmware (PlatformIO)                            │
│  FreeRTOS │ I2C mutex │ NimBLE │ Boot NVS self-check     │
└─────────────────────────────────────────────────────────┘
```

---

## Requirements Traceability

Every requirement from the PRD and TRD is tracked in [docs/TRACE.md](docs/TRACE.md), auto-generated by `scripts/generate_trace.py`:

| Category | Count |
|---|---|
| Functional Requirements (FR) | 26 |
| Non-Functional Requirements (NFR) | 9 |
| Covered in tests | All |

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
- [Flashing Guide](docs/FLASHING.md) & [Hardware Handoff Checklist](docs/HARDWARE_HANDOFF.md)
- [Milestone M3 Bring-Up Checklist](docs/M3_BRINGUP_CHECKLIST.md)
- [Hardware-First Architecture & PRD/TRD](docs/PRD.md)
- [ADR-005: Gate G7 Contrast-to-Noise Option](docs/adr/ADR-005-g7-contrast-to-noise.md)

---

## Development Workflow

This project uses the **SYZYGY deterministic loop** — a machine-readable backlog drives development:

1. `backlog.json` declares tasks with dependencies and verify commands
2. `scripts/syzygy_loop.py` checks dependencies, runs verifiers, tracks state in `state.json`
3. Failed tasks are retried up to 3 times, then marked `blocked` with a doc in `docs/blockers/`
4. Human-gate tasks (hardware milestones) are preserved until explicitly confirmed

```bash
# Run the full syzygy loop
python scripts/syzygy_loop.py

# Run a specific task
python scripts/syzygy_loop.py --task X-12
```

---

## Licensing

- **Source code**: [Apache-2.0](LICENSE)
- **Documentation & specifications**: [CC BY 4.0](docs)
