# Changelog

## v0.2.0 (Hardware-First Clinical UI `U-01`..`U-13`)
- Modularized offline clinical web UI (`frontend/index.html`, `frontend/css/app.css`, `frontend/js/{api,state,strings,main}.js`, `frontend/js/views/{measure,records,device,help}.js`) using light neutral theme, clinical teal accent, vendored self-hosted fonts, `>= 44px` touch targets, `>= 64px` tabular result typography, and zero external CDN requests.
- Enforced UI copy hygiene (`test_ui_copy.py`), simplified navigation to **Measure / Records / Device / Help**, removed competition/benchmark views from the app, and relocated demonstration walkthrough notes to `docs/competition/TABLETOP_AND_EQUATIONS.md`.
- Made real Bluetooth LE (`BleDevice`) the default gateway mode with `/api/v1/device/scan`, `/api/v1/device/disconnect`, `/api/v1/trials/start`, `/api/v1/trials/{id}/abort`, live WebSocket frame/state streaming + mock-GATT tests, `--demo` simulator gating with persistent amber demo banner, `--service` guided calibration mode under **Device**, validated Subject setup with consent enforcement, plain-language `G1..G8` guidance, clinical **Records** detail drawer + CSV / Advanced Parquet exports, friendly errors, and auto-reconnect.
- Added `docs/UI.md`, `docs/USER_GUIDE.md`, `docs/DEPLOYMENT.md` (Windows laptop + Raspberry Pi), `scripts/ui_screenshots.py`, and multi-viewport screenshots in `docs/screens/`.

## v0.1.0 (Release R0 + R1 Tooling)
- Implemented SYZYGY `.spec/` suite, `docs/PRD.md`, `docs/TRD.md`, `docs/LOOP.md`, ADRs, and M3 bring-up checklist.
- Implemented zero-allocation C++17 `core/`, PlatformIO `firmware/` (compile-verified), Python `qcrt` package, FastAPI gateway, SQLite persistence, and multi-seed evaluation tooling.
