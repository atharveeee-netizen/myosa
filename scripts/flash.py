#!/usr/bin/env python3
"""Flash the qCRT firmware onto an ESP32 board from a release folder (see make_release.py).

  python scripts/flash.py --release-dir firmware/release
  python scripts/flash.py --release-dir firmware/release --port COM5
  python scripts/flash.py --release-dir firmware/release --dry-run      (show commands, change nothing)

Default behaviour writes bootloader, partition table, boot_app0 and the app at their own offsets. This leaves
the settings area (stored calibration and pin overrides) alone. Nothing is erased unless you pass --erase.
The merged factory image is available with --mode factory and needs --confirm-reset-settings.

Before writing, every file is checked against the SHA-256 values in manifest.json.
Requires: pip install esptool==4.8.1 (included in the dev extras).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

KNOWN_USB_IDS = {  # (vendor id, product id): adapter name on common ESP32 boards
    (0x10C4, 0xEA60): "CP210x",
    (0x1A86, 0x7523): "CH340",
    (0x1A86, 0x55D4): "CH9102",
    (0x0403, 0x6001): "FTDI FT232",
    (0x0403, 0x6015): "FTDI FT231X",
    (0x303A, None): "Espressif USB",
}


class FlashError(RuntimeError):
    """A problem the person flashing can fix (bad file, wrong port, missing flag)."""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_release(release_dir: Path) -> Dict[str, Any]:
    """Read manifest.json and check every listed file exists and matches its checksum."""
    manifest_path = release_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FlashError(f"No manifest.json in {release_dir}. Build or download a release first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = list(manifest.get("parts", []))
    if manifest.get("factory_image"):
        entries.append(manifest["factory_image"])
    if not manifest.get("parts"):
        raise FlashError("manifest.json lists no firmware parts.")
    for e in entries:
        f = release_dir / e["file"]
        if not f.is_file():
            raise FlashError(f"Missing file {e['file']}.")
        if f.stat().st_size != e["size"] or _sha256(f) != e["sha256"]:
            raise FlashError(f"{e['file']} does not match its checksum in manifest.json. Do not flash it.")
    return manifest


def detect_port(ports: Optional[Iterable[Any]] = None) -> str:
    """Pick the serial port of the only connected board, or explain what to do."""
    if ports is None:
        try:
            from serial.tools import list_ports
        except ImportError as exc:
            raise FlashError("pyserial is missing. Run: pip install esptool==4.8.1") from exc
        ports = list_ports.comports()
    candidates = []
    for p in ports:
        vid, pid = getattr(p, "vid", None), getattr(p, "pid", None)
        if any(vid == v and (want is None or pid == want) for (v, want) in KNOWN_USB_IDS):
            candidates.append(p.device)
    if not candidates:
        raise FlashError(
            "No ESP32 serial port found. Check the USB cable (it must carry data), install the CP210x or CH340 "
            "driver, then pass --port COMx (Windows) or --port /dev/ttyUSB0 (Linux)."
        )
    if len(candidates) > 1:
        raise FlashError("More than one serial port found: " + ", ".join(sorted(candidates)) + ". Pass --port.")
    return candidates[0]


def build_commands(
    manifest: Dict[str, Any],
    release_dir: Path,
    port: str,
    baud: int = 460800,
    mode: str = "parts",
    erase: bool = False,
    confirm_reset_settings: bool = False,
) -> List[List[str]]:
    base = [sys.executable, "-m", "esptool", "--chip", manifest.get("chip", "esp32"), "--port", port, "--baud", str(baud)]
    fl = manifest["flash"]
    flags = ["--flash_mode", fl["mode"], "--flash_freq", fl["freq"], "--flash_size", fl["size"]]
    cmds: List[List[str]] = []
    if erase:
        cmds.append(base + ["erase_flash"])
    if mode == "factory":
        if not confirm_reset_settings:
            raise FlashError(
                "The factory image erases stored settings (calibration, pin overrides). "
                "Add --confirm-reset-settings if you really want that, or use the default parts mode."
            )
        fac = manifest.get("factory_image")
        if not fac:
            raise FlashError("This release has no factory image.")
        cmds.append(base + ["write_flash", "-z", *flags, fac["offset"], str(release_dir / fac["file"])])
    elif mode == "parts":
        pairs: List[str] = []
        for p in manifest["parts"]:
            pairs += [p["offset"], str(release_dir / p["file"])]
        cmds.append(base + ["write_flash", "-z", *flags, *pairs])
    else:
        raise FlashError(f"Unknown mode {mode!r}.")
    return cmds


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--release-dir", type=Path, default=Path("firmware/release"))
    ap.add_argument("--port", default=None, help="serial port, e.g. COM5 or /dev/ttyUSB0 (default: auto-detect)")
    ap.add_argument("--baud", type=int, default=460800, help="lower it (115200) if flashing is unreliable")
    ap.add_argument("--mode", choices=("parts", "factory"), default="parts")
    ap.add_argument("--erase", action="store_true", help="erase the whole flash first (also erases settings)")
    ap.add_argument("--confirm-reset-settings", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="print the commands and stop")
    a = ap.parse_args(argv)
    try:
        manifest = load_release(a.release_dir)
        port = a.port or (detect_port() if not a.dry_run else "<auto-detected port>")
        cmds = build_commands(manifest, a.release_dir, port, a.baud, a.mode, a.erase, a.confirm_reset_settings)
    except (FlashError, OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"Firmware {manifest['firmware_version']} (git {manifest['git_sha']}), algorithm {manifest['algo_version']}")
    if manifest.get("dirty_tree"):
        print("note: this release was built from a tree with uncommitted changes.")
    for c in cmds:
        print("$ " + " ".join(c))
    if a.dry_run:
        print("dry run: nothing was written.")
        return 0
    for c in cmds:
        if subprocess.run(c).returncode != 0:
            print("error: flashing failed. Check the cable and port, hold BOOT while connecting, or try --baud 115200.",
                  file=sys.stderr)
            return 1
    print("Done. Open a serial monitor at 115200 baud to see the boot messages (see docs/FLASHING.md).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
