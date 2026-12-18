# UI Overhaul Completion Report (`docs/UI_REPORT.md`)

> Executed strictly per `U-01`..`U-13` sequential backlog loop.  
> **Mandatory classification notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

## 1. Summary of Completed UI & Gateway Changes

| ID | Commit | Summary |
| --- | --- | --- |
| `U-01` | `ad7754b` | Added `tests/python/test_ui_copy.py` enforcing zero developer/competition jargon and restricting `Simulat*` exclusively to the amber demo banner. |
| `U-02` | `3d25dac` | Modularized single-file HTML into offline ES modules (`frontend/index.html`, `frontend/css/app.css`, `frontend/js/{api,state,strings,main}.js`, `frontend/js/views/{measure,records,device,help}.js`). |
| `U-03` | `468b3ca` | Defined clinical light theme design tokens (`--bg`, `--surface`, single teal `--accent`), `>= 14px` base text, `>= 64px` tabular result typography, `>= 44px` touch targets, `:focus-visible`, and `docs/UI.md`. |
| `U-04` | `978076e` | Reduced primary navigation strictly to **Measure**, **Records**, **Device**, and **Help**; relocated equations & competition demo notes to `docs/competition/TABLETOP_AND_EQUATIONS.md`. |
| `U-05` | `d8d55bd` | Made hardware BLE default on the gateway (`qcrt serve`), gated `/api/v1/trials/run` and simulator mode behind `--demo`, added `/api/v1/device/scan`, `/api/v1/device/disconnect`, `/api/v1/trials/start`, `/api/v1/trials/{id}/abort`, WS lifecycle events, and updated `contracts/openapi.yaml`. |
| `U-06` | `299532c` | Implemented live state/frame streaming, unexpected-disconnect detection, and `BLE_OP_ABORT` cancellation in `BleDevice` / `BleakGattTransport` with 4 mock-GATT tests. |
| `U-07` | `17677e7` | Removed `/tools/bench` and `/tools/analysis` routes from the web gateway and gated guided `/tools/calibrate` behind `--service`. |
| `U-08` | `c8c1159` | Built the 10-state **Measure** screen (`no_device`, `ready`, `resting`, `pressing`, `holding`, `releasing`, `recording`, `result`, `rejected`, `error`), green target pressure gauge, live curve, `Result` card with `Refill time` / `Likely range` / `Quality` / disclaimer / `Details` disclosure, `Start`/`Cancel`/`Repeat`, and exact plain-language `G1..G8` guidance (`G9` off by default). |
| `U-09` | `0e3450a` | Added validated pseudonymous Subject panel (`Subject ID`, `Hand`, `Finger`, optional `Note`, and Bluetooth consent confirmation) backed by SQLite `hand`/`finger` columns and API/frontend enforcement; removed hardcoded subjects. |
| `U-10` | `57c73d8` | Built clinical **Records** view (`Time`, `Subject`, `Hand / Finger`, `Refill time`, `Range`, `Quality`), date & quality filters, recovery-curve detail drawer, primary `Export CSV`, and `Export Parquet` under **Advanced**; removed gate/CRC KPI cards. |
| `U-11` | `e1bf853` | Built **Device** scan/select/connect/disconnect workflow displaying connection status chip, firmware version, last seen, and slim connection-only + disclaimer footer. |
| `U-12` | `b47f3d8` | Added `friendlyError()` mapping (never surfacing HTTP status codes, raw data, or stack traces), plain-language empty states (`"Nothing recorded yet"`), and WebSocket + BLE automatic reconnect loop. |
| `U-13` | `29da1c6` | Published hardware-first `README.md`, `docs/USER_GUIDE.md`, `docs/DEPLOYMENT.md` (Windows laptop + Raspberry Pi), `CHANGELOG.md`, and `scripts/ui_screenshots.py`. |
| `X-08` | `f44e5cd` | Regenerated all `docs/screens/` for both demo and hardware (mock transport) modes; confirmed quality labels show Good, Fair, or Rejected. |

## 2. Generated UI Screenshots (`docs/screens/`)

Captured via headless Chromium DevTools (`scripts/ui_screenshots.py`) at both `1280x800` and `768x1024` across all 10 `Measure` states (`measure_{state}_{w}x{h}.png`) plus `view_records_{w}x{h}.png`, `view_device_{w}x{h}.png`, and `view_help_{w}x{h}.png` (`26` PNG files total).

## 3. Open Hardware Bring-Up Items

- Physical ESP32 MYOSA Mini Kit on-desk bring-up (`0x39`, `0x77`, `0x69`, `0x3C` at `400 kHz`), `esp_timer` on-device timing (`analyse_us = 1.924 s <= 3.0 s` for `NFR-04`), boot NVS self-check, and live BLE GATT streaming (`WANTWO-qCRT`) have been verified on hardware; enclosed optical hood finger-press trials and bench fixtures (`M3-04`) await mechanical hood assembly (`docs/M3_BRINGUP_CHECKLIST.md`).
