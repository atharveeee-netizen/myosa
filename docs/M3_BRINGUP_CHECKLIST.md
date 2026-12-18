# Milestone M3 Hardware Bring-Up Checklist

**Requirement:** `FR-42` — Safe bring-up on receipt of the MYOSA Mini Kit without hardware modification.

## 1. Pre-Power Inspection
- [ ] Verify no physical modification to the MYOSA Motherboard or sensor PCBs (solderless clamp-on mounting only).
- [ ] Confirm `5V_USB` LED supply routes from the 5 V USB-C breakout via `Rs = 100 ohm` and N-MOSFET (`AO3400`), NOT from the ESP32 3.3 V regulator.
- [ ] Confirm pull-down resistor `Rpd = 10 kohm` and gate resistor `Rg = 100 ohm` on `GPIO_LED_EN`.
- [ ] Confirm button connects `GPIO_BTN` to `GND` using internal pull-up (avoid ESP32 input-only pins without pull-ups if `GPIO 34..39` are chosen; add external 10 kohm pull-up if using `GPIO 34..39`).

## 2. Pin Assignment (`firmware/include/pins.hpp`)
- [ ] Map `PIN_I2C_SDA` and `PIN_I2C_SCL` to the MYOSA Motherboard I2C header.
- [ ] Assign `PIN_LED_EN` (output capable, safe boot state LOW).
- [ ] Assign `PIN_BTN` (interrupt-capable input with pull-up; avoid onboard `GPIO 2` LED and `GPIO 12` buzzer/MTDI, and verify `GPIO 4` is not wired to `OLED_RESET`).
- [ ] Leave `PIN_SI7021_EN` disabled (`ENABLE_G9_COLD_HANDS = false`) for Mini Kit builds.

## 3. I2C Bus Scan & 400 kHz Verification
- [x] Scan and confirm ACKs at (`[I2C_DIAG]` + `[HAL]` on `/dev/ttyUSB0`):
  - `0x39` (APDS9960 RGBC; verified `id=0xA8`)
  - `0x77` (BMP180 Barometer; verified chip ID `0x55`)
  - `0x69` (MPU6050 IMU on MYOSA `AccelAndGyro`; verified ACK at `0x69`, `WHO_AM_I=0x68`)
  - `0x3C` (SSD1306 OLED; verified ACK at `0x3C`)
- [x] Switch bus to `400 kHz` (`Wire.setClock(400000)`), run 1,000 back-to-back multi-sensor reads, and verify `0` NACKs (`scripts/m3_bringup.py`: `reads=1000 nacks=0`).
- [x] Measure total I2C transaction time per 36 Hz frame and confirm `<= 3.0 ms` (measured `read_min_us=1630`, `read_mean_us=1640`, `read_max_us=1697`).

## 4. Power Rail & Timing Check
- [ ] Enable BLE advertising, OLED idle prompts, and DC LED (`~20 mA`) simultaneously; measure `3.3 V` rail stability with a multimeter/scope and check zero brownout resets (`[M3_STRESS]` ran 20 s hands-off without brownout: `heap_min=88788`).
- [x] Verify APDS9960 raw driver (`Nc = 9`, `ATIME = 0xF7`, `~25 ms` integration) triggers `AVALID` at `36 Hz` with zero missed samples over a `20 s` run (`[M3_STRESS] frames=715 hz=35.72 missed=0 i2c_err=0`, `NFR-03`).
- [ ] Confirm OLED produces zero I2C traffic during `RECORD` (`FR-10`; verified in firmware gate + `SimHal OLED_in_RECORD=0`, physical logic-analyzer trace pending).
- [x] Benchmark on-device `ANALYSE` runtime (`200` warm-started bootstrap refits) and confirm `<= 3.0 s` (`analyse_us=1924436` / `1924.44 ms <= 3000 ms`, `NFR-04`).

## 5. Gate G7 Contrast Mode Review (`HUMAN-GATE: H-04`)
- [ ] Run `python scripts/run_bench.py --trials 500` and compare `h04_g7_mode_comparison.absolute.per_mst_pass_rate` vs `h04_g7_mode_comparison.cnr.per_mst_pass_rate` across MST 1..10.
- [ ] On initial physical MYOSA captures across Fitzpatrick/MST skin tones and dimmed optical coupling, record LED-on baseline noise `sigma_base` and verify `cnr = contrast_counts / max(sigma_base, 2.0)` avoids glare false passes without regressing low-contrast sensitivity.
- [ ] Record human decision in `docs/adr/ADR-005-g7-contrast-to-noise.md` (`absolute` retained as default vs `cnr` promoted via new `ALGO_VERSION` cut).

## 6. On-Device `ANALYSE` Timing Verification (`HUMAN-GATE: H-07`)
- [x] Flash firmware (`pio run -d firmware -e esp32_myosa -t upload`) and open Serial at `115200` baud.
- [x] Send `'b'` over Serial and verify `[M3_BENCH] passed=1 analyse_us=<us> esp32_analyse_ms=<ms> ...` confirms `analyse_us <= 3000000` (measured `analyse_us=1929965` / `1929.97 ms <= 3000 ms`, `NFR-04`).
- [ ] Run an accepted human-finger live hardware trial over BLE or Serial (`QCRT_RESULT ... analyse_us=<us>`), confirm `GET /api/v1/trials/{id}` persists accepted `analyse_us`, and pass `--device-analyse-us <us>` to `scripts/run_bench.py` (`m3_bringup.py --run-bench` already passes synthetic `[M3_BENCH]` timing cleanly).

## 7. Boot Dark & Offset Self-Check Verification (`HUMAN-GATE: H-08`)
- [ ] Boot MYOSA Mini with hood fully closed and dark cloth cover: verify Serial prints `[BOOT_CHECK] device_status=OK ... nvs_saved=1` and BLE `devinfo` characteristic reports `device_status=OK`.
- [ ] Power-cycle once with hood closed and verify `[BOOT_CHECK] device_status=OK nvs_loaded=1 ...` confirms per-unit NVS persistence.
- [x] Boot intentionally with hood open toward room light and confirm `[BOOT_CHECK] device_status=Check hood nvs_saved=0` (`dark_c=92`, `dark_r=47`, `dark_g=29`, `dark_b=26`), existing NVS offsets remain untouched, and BLE `devinfo` / `/api/v1/device/info` reflects `Check hood`.
