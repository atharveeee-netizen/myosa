#!/usr/bin/env python3
"""Run the firmware's bring-up diagnostics over USB serial and save one report to send back.

  python scripts/bringup_capture.py --port COM5 --unit UNIT-01
  python scripts/bringup_capture.py --from-log hardware_logs/old/raw.log     (re-evaluate a saved log)

It sends the single-key commands built into the firmware (i = I2C check, d = boot dark check,
s = 20 s stress, b = analysis timing), saves the raw log, and writes report.json and report.md.
All PASS/FAIL limits below are PROVISIONAL starting points, not validated acceptance criteria.
Nothing here marks hardware as verified: a person must still fill in hardware/confirmations.yaml.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

TAGS = ("I2C_DIAG", "BOOT_CHECK", "M3_STRESS", "M3_BENCH")
LINE = re.compile(r"^\[(?P<tag>[A-Z0-9_]+)\]\s*(?P<body>.*)$")
KV = re.compile(r"([A-Za-z_0-9]+)=(\S+)")
NUM = re.compile(r"^-?\d+(?:\.\d+)?")

# PROVISIONAL limits (set from bench evidence before relying on them).
LIMITS = {
    "i2c_clock_hz": 400000,
    "i2c_reads": 1000,
    "frame_rate_hz": (35.0, 37.0),
    "heap_min_bytes": 20000,
    "analyse_budget_us": 3_000_000,  # NFR-04: ANALYSE within 3 s
}


def _num(value: str) -> Optional[float]:
    m = NUM.match(value)
    return float(m.group(0)) if m else None


def parse_log(text: str) -> Dict[str, Dict[str, Any]]:
    """Return the last line seen for each diagnostic tag as {key: raw string value}."""
    out: Dict[str, Dict[str, Any]] = {}
    for raw in text.splitlines():
        m = LINE.match(raw.strip())
        if not m or m.group("tag") not in TAGS:
            continue
        out[m.group("tag")] = {k: v for k, v in KV.findall(m.group("body"))}
    return out


def _check(name: str, ok: Optional[bool], value: Any, limit: Any, note: str = "") -> Dict[str, Any]:
    status = "UNKNOWN" if ok is None else ("PASS" if ok else "FAIL")
    return {"check": name, "status": status, "value": value, "limit": limit, "note": note}


def evaluate(parsed: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    checks: List[Dict[str, Any]] = []
    d = parsed.get("I2C_DIAG")
    for key, label in (("apds", "APDS9960 answers"), ("bmp", "BMP180 answers"), ("mpu", "MPU6050 answers")):
        v = _num(d[key]) if d and key in d else None
        checks.append(_check(label, None if v is None else v == 1, None if v is None else int(v), 1))
    v = _num(d["oled"]) if d and "oled" in d else None
    checks.append(_check("SSD1306 OLED answers", None if v is None else v == 1, None if v is None else int(v), 1,
                         "optional for a trial, needed for the on-device display"))
    if d:
        clock = _num(d.get("clock_hz", ""))
        checks.append(_check("I2C clock", None if clock is None else clock == LIMITS["i2c_clock_hz"], clock,
                             LIMITS["i2c_clock_hz"]))
        nacks = _num(d.get("nacks", ""))
        checks.append(_check("I2C NACKs over the test", None if nacks is None else nacks == 0, nacks, 0))
        missed = _num(d.get("cadence_missed", ""))
        checks.append(_check("Missed optical samples (I2C test)", None if missed is None else missed == 0, missed, 0))
    else:
        checks.append(_check("I2C diagnostic ran (key i)", None, None, "present"))
    b = parsed.get("BOOT_CHECK")
    if b:
        status = b.get("device_status", "")
        checks.append(_check("Boot self-check", status == "OK", status, "OK",
                             "'Check hood' usually means stray light or a hood not closed"))
    else:
        checks.append(_check("Boot self-check ran (key d)", None, None, "present"))
    s = parsed.get("M3_STRESS")
    if s:
        lo, hi = LIMITS["frame_rate_hz"]
        hz = _num(s.get("hz", ""))
        checks.append(_check("Frame rate", None if hz is None else lo <= hz <= hi, hz, f"{lo}-{hi}"))
        for key, label in (("missed", "Missed samples (20 s stress)"), ("i2c_err", "I2C errors (20 s stress)")):
            v = _num(s.get(key, ""))
            checks.append(_check(label, None if v is None else v == 0, v, 0))
        heap = _num(s.get("heap_min", ""))
        checks.append(_check("Minimum free memory", None if heap is None else heap >= LIMITS["heap_min_bytes"], heap,
                             LIMITS["heap_min_bytes"]))
    else:
        checks.append(_check("Stress test ran (key s)", None, None, "present"))
    n = parsed.get("M3_BENCH")
    if n:
        us = _num(n.get("analyse_us", ""))
        ok = None if us is None else (0 < us <= LIMITS["analyse_budget_us"])
        checks.append(_check("ANALYSE time on the device", ok, us, f"0 < us <= {LIMITS['analyse_budget_us']}",
                             "0 means the device did not measure it"))
    else:
        checks.append(_check("Analysis timing ran (key b)", None, None, "present"))
    return checks


def summarize(checks: List[Dict[str, Any]]) -> str:
    states = {c["status"] for c in checks}
    if "FAIL" in states:
        return "FAIL"
    return "INCOMPLETE" if "UNKNOWN" in states else "PASS"


def render_markdown(report: Dict[str, Any]) -> str:
    rows = "\n".join(
        f"| {c['check']} | {c['status']} | {c['value']} | {c['limit']} | {c['note']} |" for c in report["checks"]
    )
    return (
        f"# Bring-up report: {report['unit']}\n\n"
        f"Captured {report['captured_utc']}. Overall: **{report['overall']}**.\n\n"
        f"Limits are PROVISIONAL and this report does not verify the hardware by itself.\n\n"
        f"| Check | Result | Value | Limit | Note |\n|---|---|---|---|---|\n{rows}\n"
    )


def build_report(text: str, unit: str, release_dir: Optional[Path] = None) -> Dict[str, Any]:
    parsed = parse_log(text)
    checks = evaluate(parsed)
    report: Dict[str, Any] = {
        "schema": 1,
        "unit": unit,
        "captured_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "overall": summarize(checks),
        "limits_status": "PROVISIONAL",
        "checks": checks,
        "raw_lines": parsed,
    }
    if release_dir and (release_dir / "manifest.json").is_file():
        m = json.loads((release_dir / "manifest.json").read_text(encoding="utf-8"))
        report["firmware"] = {k: m.get(k) for k in ("firmware_version", "git_sha", "algo_version", "built_utc")}
    return report


def write_outputs(out_dir: Path, text: str, report: Dict[str, Any]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "raw.log").write_text(text, encoding="utf-8")
    (out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (out_dir / "report.md").write_text(render_markdown(report), encoding="utf-8")


def capture(port: str, baud: int = 115200) -> str:  # pragma: no cover - needs hardware
    try:
        import serial
    except ImportError as exc:
        raise RuntimeError("pyserial is missing. Run: pip install esptool==4.8.1") from exc
    lines: List[str] = []
    with serial.Serial(port, baud, timeout=0.2) as ser:
        def pump(seconds: float, until: Optional[str] = None) -> None:
            end = time.time() + seconds
            while time.time() < end:
                raw = ser.readline().decode("utf-8", errors="replace").rstrip()
                if raw:
                    lines.append(raw)
                    print(raw)
                    if until and raw.startswith(f"[{until}]"):
                        return

        pump(3.0)  # boot messages
        for key, tag, wait in (("i", "I2C_DIAG", 30.0), ("d", "BOOT_CHECK", 15.0), ("s", "M3_STRESS", 40.0),
                               ("b", "M3_BENCH", 30.0)):
            print(f"--- sending '{key}' ---")
            ser.write(key.encode())
            pump(wait, until=tag)
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--port", default=None)
    ap.add_argument("--unit", default="UNIT-01", help="label for this board, used in the folder name")
    ap.add_argument("--from-log", type=Path, default=None, help="evaluate a saved raw.log instead of using a port")
    ap.add_argument("--release-dir", type=Path, default=Path("firmware/release"))
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    if a.from_log:
        text = a.from_log.read_text(encoding="utf-8")
    elif a.port:
        try:
            text = capture(a.port)
        except (RuntimeError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    else:
        print("error: pass --port or --from-log", file=sys.stderr)
        return 2
    report = build_report(text, a.unit, a.release_dir)
    out = a.out or Path("hardware_logs") / f"{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}_{a.unit}"
    write_outputs(out, text, report)
    print(f"\nOverall: {report['overall']}. Report saved in {out} (send the whole folder back).")
    return 0 if report["overall"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
