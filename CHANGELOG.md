# Changelog

## v0.1.0 (Release R0 + R1 Tooling)
- Implemented SYZYGY `.spec/` suite, `docs/PRD.md`, `docs/TRD.md`, `docs/LOOP.md`, ADRs, and M3 bring-up checklist (with MPU6050 `0x69` / `0x68` fallback flagged as unverified until M3 hardware arrival).
- Implemented zero-allocation C++17 `core/` (FSM, G1–G9 gates, Gauss-Newton fit, dual 200-iter bootstrap CI, CRC-16 BLE protocol, C ABI) — compiled and verified on Windows MSVC, Linux GCC, and Xtensa ESP32 CI.
- Written (not yet hardware-tested) PlatformIO `firmware/` targeting `ESP32-WROOM-32E`: `MyosaHal`, FreeRTOS task split with I²C mutex, NimBLE GATT control write callbacks + MTU negotiation, `esp_timer` on-device benchmark hook, and noisy `SimHal` native runner.
- Implemented Python `qcrt` package: `CppCoreBridge`, `simulator.py` (MST 1–10 skin-tone contrast crossover & adversarial glare/tremor stress cases), `reference_dsp.py`, FastAPI gateway (`contracts/openapi.yaml` v1.0), SQLite storage, CSV/Parquet export, `BleDevice` mock-tested GATT client (awaiting M3 hardware), HX711/TMP117 calibration CLI, and Bland-Altman/ICC/mixed-effects analysis CLI.
- Added automated golden parity, gate coverage, gateway contract, XSS-safe offline Stitch frontend, multi-seed `run_bench.py` (with Wilson intervals + unmeasured NFR-04 estimate clearly labeled), APSCON E2E demo, and opt-in `scripts/syzygy_loop.py`.
