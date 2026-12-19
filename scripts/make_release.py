#!/usr/bin/env python3
"""Collect everything needed to flash the firmware into one release folder.

Input: the PlatformIO build folder (bootloader.bin, partitions.bin, firmware.bin) and boot_app0.bin.
Output (default firmware/release/):
  bootloader.bin, partitions.bin, boot_app0.bin, firmware.bin   each flashed at its own offset
  qcrt-<version>-<git>-factory.bin   all four merged into one image written at offset 0x0
  manifest.json                      versions, offsets, sizes and SHA-256 of every file
  SHA256SUMS                         checksums in the usual `sha256sum -c` format

Updates should use the separate parts: they leave the settings area (NVS) alone. The factory image
fills the gaps with 0xFF, so writing it erases stored settings.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]

# Flash layout of the default ESP32 Arduino partition scheme.
PARTS = [  # (name, file name in the release folder, offset)
    ("bootloader", "bootloader.bin", 0x1000),
    ("partitions", "partitions.bin", 0x8000),
    ("boot_app0", "boot_app0.bin", 0xE000),
    ("app", "firmware.bin", 0x10000),
]
SOURCE_NAMES = {"bootloader": "bootloader.bin", "partitions": "partitions.bin", "app": "firmware.bin"}
NVS_RANGE = (0x9000, 0xE000)  # untouched by part writes, erased by the factory image
USE_NOTICE = "Research prototype. Not for use on people unless an approved protocol allows it."


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_versions(header: Path = ROOT / "core" / "include" / "qcrt" / "types.hpp") -> Dict[str, str]:
    text = header.read_text(encoding="utf-8")
    out = {}
    for key, pattern in (
        ("firmware_version", r'FIRMWARE_VERSION\s*=\s*"([^"]+)"'),
        ("algo_version", r'ALGO_VERSION\s*=\s*"([^"]+)"'),
        ("protocol_version", r"PROTOCOL_VERSION\s*=\s*(\d+)"),
    ):
        m = re.search(pattern, text)
        if not m:
            raise RuntimeError(f"Could not read {key} from {header}")
        out[key] = m.group(1)
    return out


def git_state(repo: Path = ROOT) -> Dict[str, Any]:
    def run(*args: str) -> Optional[str]:
        try:
            r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
            return r.stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    sha = run("rev-parse", "--short=12", "HEAD") or "unknown"
    status = run("status", "--porcelain")
    return {"git_sha": sha, "dirty": bool(status)}


def merge_factory_image(out: Path, files: Dict[str, Path], mode: str, freq: str, size: str) -> None:
    cmd: List[str] = [
        sys.executable, "-m", "esptool", "--chip", "esp32", "merge_bin", "-o", str(out),
        "--flash_mode", mode, "--flash_freq", freq, "--flash_size", size,
    ]
    for name, _fname, offset in PARTS:
        cmd += [hex(offset), str(files[name])]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - interpreter always exists
        raise RuntimeError("Could not run Python to call esptool.") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"esptool merge_bin failed: {exc.stderr.strip() or exc.stdout.strip()}") from exc


def build_release(
    build_dir: Path,
    boot_app0: Path,
    out_dir: Path,
    merge: bool = True,
    flash_mode: str = "dio",
    flash_freq: str = "40m",
    flash_size: str = "4MB",
    env_name: str = "esp32_myosa",
    versions: Optional[Dict[str, str]] = None,
    git: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    versions = versions or read_versions()
    git = git or git_state()
    sources: Dict[str, Path] = {n: build_dir / f for n, f in SOURCE_NAMES.items()}
    sources["boot_app0"] = boot_app0
    missing = [str(p) for p in sources.values() if not p.is_file()]
    if missing:
        raise FileNotFoundError("Missing build output: " + ", ".join(missing))

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*"):
        if old.is_file():
            old.unlink()
    staged: Dict[str, Path] = {}
    for name, fname, _off in PARTS:
        staged[name] = out_dir / fname
        shutil.copyfile(sources[name], staged[name])

    parts = [
        {"name": name, "file": fname, "offset": hex(off), "size": staged[name].stat().st_size,
         "sha256": sha256_file(staged[name])}
        for name, fname, off in PARTS
    ]

    factory = None
    if merge:
        fname = f"qcrt-{versions['firmware_version']}-{git['git_sha']}-factory.bin"
        merge_factory_image(out_dir / fname, staged, flash_mode, flash_freq, flash_size)
        factory = {
            "file": fname, "offset": "0x0", "size": (out_dir / fname).stat().st_size,
            "sha256": sha256_file(out_dir / fname),
            "warning": "Writing this image erases the settings area (NVS). Use the separate parts for updates.",
        }

    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    built = dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc) if epoch else dt.datetime.now(dt.timezone.utc)
    manifest: Dict[str, Any] = {
        "schema": 1,
        "product": "WANTWO qCRT",
        **versions,
        "git_sha": git["git_sha"],
        "dirty_tree": bool(git["dirty"]),
        "build_env": env_name,
        "built_utc": built.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "chip": "esp32",
        "flash": {"mode": flash_mode, "freq": flash_freq, "size": flash_size},
        "nvs_range": [hex(NVS_RANGE[0]), hex(NVS_RANGE[1])],
        "parts": parts,
        "factory_image": factory,
        "use_notice": USE_NOTICE,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    sums = [(p["sha256"], p["file"]) for p in parts]
    if factory:
        sums.append((factory["sha256"], factory["file"]))
    (out_dir / "SHA256SUMS").write_text("".join(f"{h}  {f}\n" for h, f in sums), encoding="utf-8")
    return manifest


def find_boot_app0() -> Optional[Path]:
    root = Path.home() / ".platformio"
    for found in root.rglob("boot_app0.bin"):
        return found
    return None


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--build-dir", type=Path, default=ROOT / "firmware" / ".pio" / "build" / "esp32_myosa")
    ap.add_argument("--boot-app0", type=Path, default=None, help="default: search ~/.platformio")
    ap.add_argument("--out", type=Path, default=ROOT / "firmware" / "release")
    ap.add_argument("--no-merge", action="store_true", help="skip the merged factory image")
    ap.add_argument("--flash-mode", default="dio")
    ap.add_argument("--flash-freq", default="40m")
    ap.add_argument("--flash-size", default="4MB")
    a = ap.parse_args(argv)
    boot = a.boot_app0 or find_boot_app0()
    if boot is None or not Path(boot).is_file():
        print("error: boot_app0.bin not found; pass --boot-app0", file=sys.stderr)
        return 2
    try:
        m = build_release(a.build_dir, Path(boot), a.out, not a.no_merge, a.flash_mode, a.flash_freq, a.flash_size)
    except (FileNotFoundError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"release {m['firmware_version']} ({m['git_sha']}) written to {a.out}")
    for p in m["parts"]:
        print(f"  {p['offset']:>8}  {p['file']:<16} {p['size']:>8} bytes  {p['sha256'][:12]}")
    if m["factory_image"]:
        print(f"  factory image: {m['factory_image']['file']} (erases settings)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
