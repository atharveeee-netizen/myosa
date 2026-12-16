# Changelog

## v0.1.0 (Release R0 + R1 Tooling)
- Implemented SYZYGY 8-file `.spec/` suite, `docs/PRD.md`, `docs/TRD.md`, `docs/LOOP.md`, ADRs, and M3 bring-up checklist.
- Implemented zero-allocation C++17 `core/` (FSM, G1-G9 gates, Gauss-Newton fit, dual 200-iter bootstrap CI, CRC-16 BLE protocol, C ABI).
- Implemented PlatformIO `firmware/` with `SimHal` native runner and `MyosaHal` ESP32 drivers.
- Implemented Python `qcrt` package: `CppCoreBridge`, `simulator.py`, `reference_dsp.py`, FastAPI gateway (`contracts/openapi.yaml` v1.0), SQLite storage, CSV/Parquet exporter, HX711/TMP117 calibration CLI, and Bland-Altman/ICC/mixed-effects analysis CLI.
- Added automated golden parity, gate coverage, gateway contract, 500-trial NFR benchmark, APSCON E2E demo, and `scripts/syzygy_loop.py`.
