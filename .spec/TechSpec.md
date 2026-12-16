# Technical Specification (.spec/TechSpec.md)

## 1. Runtime & Language Stack
- **Embedded / Core:** C++17 (`core/`), zero dynamic heap allocation after `init()`, zero Arduino dependencies (`NFR-06`).
- **Firmware Build:** PlatformIO (`espressif32`, Arduino framework on `ESP32-WROOM-32E`) + `NimBLE-Arduino` + `Adafruit SSD1306` (page-wise, silent in `RECORD`).
- **Native Host Build:** CMake + MSVC `cl.exe` (Windows) / `g++`/`clang++` (Linux/macOS), building shared library `qcrt_core` + `test_core`.
- **Host Simulator, Gateway & Analysis:** Python 3.12+, `numpy`, `scipy`, `pandas`, `pyarrow`, `statsmodels`, `fastapi`, `uvicorn`, `pydantic`, `sqlite3`, `bleak` (optional for hardware BLE).

## 2. Timing & Resource Bounds
- Optical sampling: `36 Hz` (`27.78 ms` period, `Nc = 9` cycles x `2.78 ms = 25.02 ms`, `~2.8 ms` headroom, effective FS `9225` counts).
- Pressure sampling: `25-50 Hz` async BMP180 (`OSS 1-2`).
- IMU sampling: `>= 50 Hz` MPU6050.
- `ANALYSE` budget: `<= 3.0 s` on ESP32 single-precision FPU (`200` warm-started float32 refits per active channel, primary-channel fallback if budget approaches limit).
- Total trial time (`IDLE` to `RESULT`): `<= 60 s` at default `5 s` hold + `10 s` record window (`NFR-05`).
