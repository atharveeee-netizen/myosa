# System Architecture (.spec/Architecture.md)

```mermaid
flowchart TD
    PROBE["Fingertip + Pneumatic Piston + Crossed Polarizers"] --> HAL["qcrt::Hal Interface"]
    HAL -->|Real Hardware| MYOSA["MYOSA Mini Kit: BMP180 0x77, APDS9960 0x39, MPU6050 0x69, SSD1306 0x3C"]
    HAL -->|Host / Sim| SIM["Python Ground-Truth Simulator & SimHAL"]
    MYOSA --> CORE["C++17 Core: FSM, 9 Gates, Gauss-Newton DSP, 200x Bootstrap CI, CRC-16"]
    SIM --> CORE
    CORE -->|BLE GATT / Serial / C ABI| GW["FastAPI Gateway /api/v1 + SQLite + Parquet/CSV Export"]
    CORE -->|Page-wise I2C| OLED["SSD1306 Local Readout"]
    GW --> ANALYSIS["Analysis CLI: Calibration, Bland-Altman, ICC, Mixed-Effects"]
    GW -.->|Frozen contracts/openapi.yaml| UI["External Frontend (Google Stitch)"]
```

## Communication Contracts
- **HAL Boundary (`core/include/qcrt/hal.hpp`):** Isolates hardware I²C/GPIO/BLE from deterministic C++ core.
- **BLE GATT (`4fafc201-1fb5-459e-8fcc-c5c9c331914b`):** 6 characteristics (`CONTROL`, `STATE`, `FRAME_STREAM`, `RESULT`, `TRIAL_DUMP`, `DEVICE_INFO`) protected by CRC-16/CCITT-FALSE.
- **Gateway REST/WS (`contracts/openapi.yaml` v1.0):** Device connection, trial execution, session retrieval, CSV/Parquet export, live WebSocket frame/state stream.
