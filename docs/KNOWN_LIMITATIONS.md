# Known Limitations

> Last updated: v0.3.0 (R5) — `2026-12-18`

This document records known limitations, assumptions, and open questions in the WANTWO qCRT platform. Items marked **SIMULATION** have only been verified in silico; items marked **MOCK-TESTED** use simulated hardware interfaces; items marked **NOT YET DONE** await physical hardware or human verification.

---

## 1. Timing & Latency

| Item | Status | Details |
| --- | --- | --- |
| ESP32 `ANALYSE` latency (`analyse_us`) | **UNMEASURED ESTIMATE** | Firmware instruments `esp_timer_get_time()` and stores bytes 104–107 in `QCRT_RESULT`, but the value is labeled `"estimate"` in bench reports. Host benchmark uses `host_ms × 25` multiplier. Physical capture requires `M3-02` / `H-07` hardware bring-up. |
| BLE frame drop tolerance | **SIMULATION** | Dump-recovery logic handles up to 3 dropped notification frames in simulator tests. Real-world RF interference patterns on the actual device are untested. |
| Zero-allocation guarantee | **SIMULATION** | C++ core uses stack-only storage and static arrays; no `new`/`malloc` after init. Verified via static analysis and CI native build. ESP32 Flash/NVS writes use ESP-IDF APIs whose allocation behavior is outside our control. |

## 2. Clinical & Measurement

| Item | Status | Details |
| --- | --- | --- |
| Biological clinical performance | **NOT YET DONE** | Simulator characterizes noise/fault envelopes (`NFR-01`, `NFR-02`), but actual human-subject data is not yet collected. Approved pilot required before any clinical claims. |
| Quality-label thresholds | **PROVISIONAL** | Good/Fair/Rejected thresholds follow documented rules in `docs/TRD.md` §8 but are not yet validated against a clinical reference standard. |
| Optical hood geometry | **DOCUMENTED (Mentor review pending)** | `docs/HOOD_SPEC.md` locks EOI geometry but lists open geometric questions for faculty mentor sign-off before fabrication. |
| Thermal drift compensation | **SIMULATION** | TMP117 thermal-drift estimate is modeled in simulator; sealed-chamber bench study (`M3-04`) is not yet completed. |

## 3. Hardware & Firmware

| Item | Status | Details |
| --- | --- | --- |
| ESP32 firmware on-target | **COMPILE-VERIFIED; NOT HARDWARE-TESTED** | Builds cleanly in CI (`pio run -e esp32_myosa`); boot NVS self-check verified against `SimHal`. Awaits physical MYOSA Mini Kit bring-up (`M3-01`..`M3-04`). |
| NimBLE stack integration | **COMPILE-VERIFIED** | ESP32 NimBLE control callbacks compile but have not been tested on actual hardware. |
| I2C sensor addresses | **UNVERIFIED ON HARDWARE** | MPU6050 address assumed to be `0x68` (AD0 low); some boards use `0x69`. `M3-01` bring-up checklist includes I2C scan to confirm. |
| OLED reset pin (GPIO4) | **UNVERIFIED ON HARDWARE** | Pin mapping in `pins.hpp` assumes GPIO4 for SSD1306 RESET; physical board layout must confirm. |

## 4. Software & Testing

| Item | Status | Details |
| --- | --- | --- |
| Browser smoke tests | **OPTIONAL DEPENDENCY** | `tests/python/test_browser_smoke.py` requires Playwright; tests skip cleanly when browsers are not installed. Not run in CI by default. |
| Mock-GATT transport | **MOCK-TESTED** | `MockGattTransport` in `device.py` simulates full BLE GATT lifecycle for E2E tests. Real BLE radio behavior (pairing, encryption, MTU negotiation) is untested without hardware. |
| Platform coverage | **WINDOWS + UBUNTU** | CI runs on `ubuntu-latest`; local development tested on Windows (MSVC). macOS is not in CI matrix but should compile with `clang++`/`g++`. |

## 5. Data & Exports

| Item | Status | Details |
| --- | --- | --- |
| Export schema version | **STABLE** | `EXPORT_SCHEMA_VERSION = "1.1.0"`; backward-compatible additions only. Breaking changes require schema bump and `PILOT_CHECKLIST.md` update. |
| Pseudonymous subject codes | **ENFORCED** | No PII stored; subject codes are user-provided. `test_mandatory_wording.py` verifies disclaimer inclusion. |
| Parquet export dependencies | **OPTIONAL** | Parquet export requires `pyarrow`; CSV export works without it. |

## 6. Compliance & Disclaimers

| Item | Status | Details |
| --- | --- | --- |
| Non-diagnostic disclaimer | **ENFORCED** | Mandatory wording attached to every result payload and visible in the UI footer. Not a diagnosis of sepsis or shock. |
| Regulatory classification | **NOT YET SUBMITTED** | Product is currently a research/performance indicator. Regulatory filing (FDA, CE, etc.) is out of scope for this release. |

---

*This file is updated as part of the SYZYGY loop. New limitations should be added here and referenced in the relevant backlog task.*
