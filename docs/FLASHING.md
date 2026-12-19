# Flashing the firmware

For the person putting the firmware on a board. You do not need to understand the code.

**Research prototype. Not for use on people unless an approved protocol allows it.**

## What you need
- The MYOSA Motherboard (ESP32-WROOM-32E) and a USB cable that carries data (some cables are charge-only).
- A laptop with Python 3.11 or newer.
- A release folder containing `manifest.json` (see "Get the firmware").
- The USB driver for your board if the laptop does not show a COM port: CP210x or CH340.

## Get the firmware
**Option A: download it.** Open the repository on GitHub, go to Actions, open the latest green run on `main`,
and download the artifact named `qcrt-firmware-<commit>`. Unzip it. That folder is the release folder.

**Option B: build it.**
```
pip install platformio
pio run -d firmware -e esp32_myosa
python scripts/make_release.py
```
The release folder is then `firmware/release/`. It holds four firmware parts, a merged factory image,
`manifest.json` and `SHA256SUMS`.

## Install the flash tool
```
pip install "esptool==4.8.1"
```
(or `pip install -e "./python[flash]"` from the repository).

## Flash
Run a dry run first. It checks the files against their checksums and shows what would be written.
```
python scripts/flash.py --release-dir firmware/release --dry-run
```
Then flash. On Windows find the port in Device Manager (for example COM5). On Linux it is usually `/dev/ttyUSB0`.
```
python scripts/flash.py --release-dir firmware/release --port COM5
```
Without `--port` the tool looks for a single board and stops if it finds none or several.

What it does by default:
- Writes the bootloader, partition table, boot_app0 and the app, each at its own address.
- **Keeps stored settings** (calibration and pin overrides). Nothing is erased.
- Refuses to write a file whose checksum does not match `manifest.json`.

Options you should only use on purpose:
- `--erase` wipes the whole flash first, including stored settings.
- `--mode factory --confirm-reset-settings` writes the merged image, which also blanks the settings area.

## If flashing fails
| Symptom | Try |
|---|---|
| No port found | Use a data cable, install the CP210x or CH340 driver, pass `--port COMx` |
| "Failed to connect" or timeout | Hold the BOOT button while the tool starts, release when it says "Writing" |
| Errors partway through | `--baud 115200`, a shorter cable, a different USB port |
| Port busy | Close any serial monitor that has the port open |
| Checksum error | Do not flash. Download or build the release again |

## After flashing
1. Open a serial monitor at 115200 baud, for example `python -m serial.tools.miniterm COM5 115200`.
2. Press `?` to list the diagnostic keys: `b` analysis timing, `i` I2C check, `d` boot dark check, `s` 20 s stress test.
3. Close the monitor, then run the guided capture, which presses those keys for you and saves a report:
```
python scripts/bringup_capture.py --port COM5 --unit UNIT-01
```
Send the whole `hardware_logs/...` folder back. See [HARDWARE_HANDOFF.md](HARDWARE_HANDOFF.md) for the full checklist.
