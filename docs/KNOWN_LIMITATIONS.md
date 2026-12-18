# Known Limitations

> Last updated: v0.3.0 (R5) — `2026-12-18`

This document records known limitations, assumptions, and open questions in the WANTWO qCRT platform. Items marked **SIMULATION** have only been verified in silico; items marked **MOCK-TESTED** use simulated hardware interfaces; items marked **NOT YET DONE** await physical hardware or human verification.

---

## 1. Timing & Latency

| Item | Status | Details |
| --- | --- | --- |
| ESP32 `ANALYSE` latency (`analyse_us`) | **BENCH-VERIFIED (`1.92 s`)** | Physical `esp_timer_get_time()` benchmark (`'b'` / `scripts/m3_bringup.py --stress --run-bench --bench-trials 500`) measured `analyse_us = 1924436` (`1.924 s <= 3.0 s` NFR-04 budget), retiring the `host_ms × 25` estimate (`nfr04_measurement_label = "measured"`). Accepted human-subject trial `analyse_us` over live BLE awaits physical enclosed-hood press capture (`trial 10` press-timeout measured `6386 us`). |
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
| ESP32 firmware on-target | **BENCH-VERIFIED (ON-DESK)** | Flashed on physical `ESP32-WROOM-32E` MYOSA kit (`/dev/ttyUSB0`): `400 kHz` I²C `1,000` reads (`0` NACKs, `1.75 ms` mean / `1.82 ms` max), `20 s` continuous `35.72 Hz` run (`715` frames, `0` missed, `0` I²C errors, stationary noise `std_rgbc=[0.49,0.48,0.48,0.85]`, `pressure_std=0.039 hPa`, `acc_rms=0.0135 g`, `gyr_rms=3.957 dps`, `heap_min=88788`), `analyse_us = 1.924 s`, and `[BOOT_CHECK]` dark-ambient NVS persistence (`device_status=OK`, `nvs_saved=1`, `nvs_loaded=1`). Accepted finger-press capture remains pending enclosed-hood assembly. |
| NimBLE stack integration | **HARDWARE-VERIFIED (BLE)** | Live discovery (`WANTWO-qCRT`, `EC:64:C9:6E:DD:82`), GATT `devinfo`/`PING`/`SET_CONFIG`/`START`/`ABORT`/`REQUEST_DUMP`, `604`-frame streaming, CRC verification, and result packets tested end-to-end against physical ESP32. |
| I2C sensor addresses | **HARDWARE-VERIFIED @ 400 kHz** | Confirmed via `[I2C_DIAG]` on physical MYOSA kit: `APDS9960` at `0x39` (`id=0xA8`), `BMP180` at `0x77` (`id=0x55`), `MPU6050` at `0x69` (`WHO_AM_I=0x68`), `SSD1306` at `0x3C`. |
| Push button pin (`PIN_BTN = GPIO4`) | **SCHEMATIC / CONTINUITY CHECK OPEN** | `firmware/include/pins.hpp` binds `PIN_BTN` to `GPIO4` and configures `OLED_RESET = -1` (physical `SSD1306` at `0x3C` works on board); PCB continuity check for physical switch vs unused reset line remains open. |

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
