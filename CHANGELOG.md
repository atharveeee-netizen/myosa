# Changelog

## Unreleased
- **Hardware bring-up (`M3-01`..`M3-03`):** Added firmware Serial diagnostics `'i'` (`[I2C_DIAG]` 400 kHz sensor/ID probe, 1,000-read stress test, 2 s `AVALID` cadence check) and `'d'` (`[BOOT_CHECK]` on-demand dark self-check), host automation `scripts/m3_bringup.py` (`make m3-bringup`) + unit tests (`tests/python/test_m3_bringup.py`), and verified on physical MYOSA kit (`0` NACKs / `1.64 ms` mean @ `400 kHz`, `analyse_us = 1929965`, live NimBLE `WANTWO-qCRT` scan/connect/PING/604-frame stream).
- **Parity fix:** Aligned `infer_windows_from_frames()` with firmware `TrialFsm` PRESS timeout when no hold threshold is crossed (`device_host_agree = true`), and cleared stale SVG recovery curves when a run fails before recording.
- **Bench:** `scripts/bench_dead_weight.py` checks the force/chamber-pressure relation from a dead-weight run (mass to force, tare, effective piston area, linearity, worst residual and hysteresis in newtons, PASS/FAIL against PROVISIONAL criteria). It reuses the service calibration code and validation.
- **Tests:** The axe-core accessibility test now pins the library version and skips visibly when the CDN is unreachable instead of failing offline.
- **Browser smoke tests fix:** Removed a stray `urlopen("http://127.0.0.1:0")` call that made every `demo_server` fixture error, declared the missing `hw_server` fixture parameter in `test_demo_banner_only_in_demo_mode`, and skip the module cleanly when Chromium cannot launch.
- **WebSocket dependency:** Depend on `uvicorn[standard]` so `/api/v1/ws` works after a plain `pip install -e ./python` (bare `uvicorn` has no WebSocket library and the handshake returned 404).
- **CI fix:** Removed a duplicate `[env:esp32_myosa_serial]` section from `firmware/platformio.ini` (PlatformIO could not parse the file) and corrected the X-07 test, which asserted newest-first config history while the API is chronological. Added `tests/python/test_firmware_config.py`.
- **Settings guard:** Any change to the measurement configuration now requires `--service`, and changes are refused while a measurement is running.
- **X-09:** Hardware-mode end-to-end test on a mock BLE transport (consent gate, live events, dump recovery, Records, CSV export). Added reusable `MockGattTransport` class to `device.py`.
- **X-10:** Playwright browser smoke tests (console errors, demo-banner scoping, disclaimer visibility, above-fold layout, keyboard navigation, axe-core accessibility) and `make ui-test` target.
- **X-11:** Renamed CI e2e step to "Run end-to-end simulator demo (headless)". Isolated competition materials in `docs/competition/` with README. Added `docs/KNOWN_LIMITATIONS.md`. Updated README status matrix and documentation links.

## v0.3.0 (Hardware & Pilot Readiness `H-01`..`H-12`)
- **H-01 Algorithm Freeze:** Froze `ALGO_VERSION = "1.0.0"` across C++ `core/`, `config_hash`, REST/WS payloads, SQLite persistence, CSV/Parquet exports, and `docs/ALGORITHM_FREEZE.md`.
- **H-02 Adversarial Stress Simulator:** Added configurable single and compound fault injection (`LOW_CONTRAST_MST9_10`, `HIGH_FREQ_TREMOR`, `SLOW_RELEASE_05S`, `MID_RANGE_CLIPPING`, `MISSED_BURST_3`) and per-MST CLI breakdowns in `scripts/run_bench.py`.
- **H-03 Optical Spike Rejection:** Implemented zero-allocation Hampel median-of-3 pre-normalization optical glitch rejection (`rejected_spike_count`) in `core/` and `reference_dsp.py` with golden parity preserved and spike ablation verified.
- **H-04 Contrast-to-Noise Gate Option:** Added `ADR-005` and configurable `g7_mode = "absolute" | "cnr"` (default `"absolute"`) behind a config flag with side-by-side per-MST bench reporting; default change gated behind human review.
- **H-05 Deterministic Quality Labels:** Added `Good`, `Fair`, and `Rejected` labels driven by documented provisional thresholds in `docs/TRD.md` §8 across core, API, exports, and clinical UI label badges.
- **H-06 Session Summary Endpoint:** Added `GET /api/v1/sessions/{session_id}/summary` returning accepted/rejected counts, top rejection reasons, and accepted `t90_optical_s` min/median/max statistics.
- **H-07 On-Device Timing Telemetry:** Added `esp_timer_get_time()` `ANALYSE` measurement (`analyse_us`) in firmware (`RESULT_PACKET` bytes `104..107`, `QCRT_RESULT`, `[M3_BENCH]`), persistence, exports, and `NFR-04` `"estimate"` fallback rule.
- **H-08 Startup Hood/Offset Self-Check:** Added `BootCheck` (`core/src/self_check.cpp`) outside the 8-state FSM with ESP32 NVS (`qcrt_nvs`) persistence and `"OK" | "Check hood"` status (`DEVICE_INFO` / `[BOOT_CHECK]`), verified via mock HAL tests.
- **H-09 Native Firmware Test CI:** Added PlatformIO `[env:native]` (`pio test -d firmware -e native`) to CI alongside `[env:esp32_myosa]` compilation without on-target runner assumptions.
- **H-10 Pilot Data Readiness:** Added serial frame logging (`QCRT_FRAME`) and `qcrt import-serial` offline fallback, pilot session metadata (`hood_id`, `led_mode`, `ambient_light_lux`, `operator_id`, `algo_version`), `EXPORT_SCHEMA_VERSION = "1.1.0"`, `docs/DATA_DICTIONARY.md`, and `docs/PILOT_CHECKLIST.md`.
- **H-11 Optical Hood Spec:** Added `docs/HOOD_SPEC.md` capturing EOI optical/pneumatic dimensions, `0°/90°` polarizer alignment fiducials, `G5` dark threshold, `70%` IPA cleaning procedure, per-unit logging, and explicit mentor open questions without unverified CAD assumptions.
- **H-12 Documentation & Trace Sync:** Updated `docs/PRD.md`, `docs/TRD.md`, `ADR-003`, `ADR-004`, `README.md` status matrix, `.spec/` generated summaries, `docs/TRACE.md`, and `docs/HARDWARE_READINESS_REPORT.md`.

## v0.2.0 (Hardware-First Clinical UI `U-01`..`U-13`)
- Modularized offline clinical web UI (`frontend/index.html`, `frontend/css/app.css`, `frontend/js/{api,state,strings,main}.js`, `frontend/js/views/{measure,records,device,help}.js`) using light neutral theme, clinical teal accent, vendored self-hosted fonts, `>= 44px` touch targets, `>= 64px` tabular result typography, and zero external CDN requests.
- Enforced UI copy hygiene (`test_ui_copy.py`), simplified navigation to **Measure / Records / Device / Help**, removed competition/benchmark views from the app, and relocated demonstration walkthrough notes to `docs/competition/TABLETOP_AND_EQUATIONS.md`.
- Made real Bluetooth LE (`BleDevice`) the default gateway mode with `/api/v1/device/scan`, `/api/v1/device/disconnect`, `/api/v1/trials/start`, `/api/v1/trials/{id}/abort`, live WebSocket frame/state streaming + mock-GATT tests, `--demo` simulator gating with persistent amber demo banner, `--service` guided calibration mode under **Device**, validated Subject setup with consent enforcement, plain-language `G1..G8` guidance, clinical **Records** detail drawer + CSV / Advanced Parquet exports, friendly errors, and auto-reconnect.
- Added `docs/UI.md`, `docs/USER_GUIDE.md`, `docs/DEPLOYMENT.md` (Windows laptop + Raspberry Pi), `scripts/ui_screenshots.py`, and multi-viewport screenshots in `docs/screens/`.

## v0.1.0 (Release R0 + R1 Tooling)
- Implemented SYZYGY `.spec/` suite, `docs/PRD.md`, `docs/TRD.md`, `docs/LOOP.md`, ADRs, and M3 bring-up checklist.
- Implemented zero-allocation C++17 `core/`, PlatformIO `firmware/` (compile-verified), Python `qcrt` package, FastAPI gateway, SQLite persistence, and multi-seed evaluation tooling.
