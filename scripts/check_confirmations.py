#!/usr/bin/env python3
"""Check hardware/confirmations.yaml against firmware/include/pins.hpp.

Rules
  UNVERIFIED  the code must still match the expected value (so nothing silently drifts)
  CONFIRMED   needs observed_value, confirmed_by and date, and the code must match the observed value
  CORRECTED   the hardware differs from the code: this check FAILS until pins.hpp is updated

  python scripts/check_confirmations.py            check and exit non-zero on problems
  python scripts/check_confirmations.py --summary  also print the status table
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

ROOT = Path(__file__).resolve().parents[1]
STATUSES = {"UNVERIFIED", "CONFIRMED", "CORRECTED"}


def read_pins(path: Path = ROOT / "firmware" / "include" / "pins.hpp") -> Dict[str, int]:
    out: Dict[str, int] = {}
    for m in re.finditer(r"constexpr\s+(?:u?int\d*_t|int)\s+([A-Z0-9_]+)\s*=\s*(0x[0-9A-Fa-f]+|\d+)\s*;",
                         path.read_text(encoding="utf-8")):
        out[m.group(1)] = int(m.group(2), 0)
    return out


def check(data: Dict[str, Any], pins: Dict[str, int]) -> List[str]:
    problems: List[str] = []
    ids = set()
    for item in data.get("items", []):
        iid = item.get("id", "<no id>")
        if iid in ids:
            problems.append(f"{iid}: duplicate id")
        ids.add(iid)
        status = item.get("status")
        if status not in STATUSES:
            problems.append(f"{iid}: status must be one of {sorted(STATUSES)}")
            continue
        const = item.get("code_const")
        if const is not None:
            if const not in pins:
                problems.append(f"{iid}: {const} not found in pins.hpp")
                continue
            code = pins[const]
            if status == "UNVERIFIED" and item.get("expected_value") != code:
                problems.append(f"{iid}: expected {item.get('expected_value')} but pins.hpp has {code}")
            if status == "CORRECTED":
                problems.append(f"{iid}: hardware differs from the code. Update pins.hpp and the docs, then set CONFIRMED")
            if status == "CONFIRMED" and item.get("observed_value") != code:
                problems.append(f"{iid}: observed {item.get('observed_value')} but pins.hpp has {code}")
        if status in ("CONFIRMED", "CORRECTED"):
            has_obs = item.get("observed_value") not in (None, "") or (
                const is None and item.get("observed_text") not in (None, "")
            )
            if not has_obs:
                problems.append(f"{iid}: {status} needs observed_value" + (" or observed_text" if const is None else ""))
            for field in ("confirmed_by", "date"):
                if item.get(field) in (None, ""):
                    problems.append(f"{iid}: {status} needs {field}")
    return problems


def summary(data: Dict[str, Any]) -> str:
    rows = [f"{i['status']:<11} {i['id']:<20} {i['what']}" for i in data.get("items", [])]
    n_ok = sum(1 for i in data.get("items", []) if i.get("status") == "CONFIRMED")
    return "\n".join(rows) + f"\n{n_ok} of {len(rows)} items confirmed on hardware."


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--file", type=Path, default=ROOT / "hardware" / "confirmations.yaml")
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    data = yaml.safe_load(a.file.read_text(encoding="utf-8"))
    problems = check(data, read_pins())
    if a.summary:
        print(summary(data))
    for p in problems:
        print(f"error: {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
