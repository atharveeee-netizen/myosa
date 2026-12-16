#!/usr/bin/env python3
"""SYZYGY Deterministic Loop Runner (FR-41, docs/LOOP.md)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
BACKLOG_PATH = ROOT / "backlog.json"


def _run(cmd: List[str]) -> bool:
    print(f"[LOOP] Running: {' '.join(cmd)}")
    res = subprocess.run(cmd, cwd=str(ROOT), text=True)
    return res.returncode == 0


def _syzygy_validate_docs() -> bool:
    docs = [
        ROOT / "docs" / "PRD.md",
        ROOT / "docs" / "TRD.md",
        ROOT / "docs" / "LOOP.md",
        ROOT / ".spec" / "PRD.md",
        ROOT / ".spec" / "TechSpec.md",
    ]
    for d in docs:
        if not d.exists():
            print(f"[LOOP] Missing required spec doc: {d}", file=sys.stderr)
            return False
        text = d.read_text(encoding="utf-8")[:2500]
        res = subprocess.run(
            ["syzygy", "validate", text],
            cwd=str(ROOT),
            shell=True,
            text=True,
            capture_output=True,
        )
        if res.returncode != 0:
            print(f"[LOOP] syzygy validate failed for {d}: {res.stderr}", file=sys.stderr)
            return False
        print(f"[LOOP] syzygy validate OK: {d.relative_to(ROOT)}")
    return True


def verify_command(kind: str) -> bool:
    py = sys.executable
    if kind == "syzygy_docs":
        return _syzygy_validate_docs()
    if kind == "cpp_core":
        return _run([py, "scripts/build_core.py"])
    if kind == "firmware_check":
        req = [
            ROOT / "firmware" / "platformio.ini",
            ROOT / "firmware" / "include" / "pins.hpp",
            ROOT / "firmware" / "src" / "main.cpp",
            ROOT / "firmware" / "src" / "myosa_hal.cpp",
        ]
        return all(p.exists() for p in req) and _run([py, "scripts/build_core.py"])
    if kind == "python_sim":
        return _run([py, "scripts/generate_golden.py"]) and _run(
            [py, "-m", "pytest", "tests/python/test_golden_parity.py", "tests/python/test_gates_and_fsm.py", "-q"]
        )
    if kind == "python_gateway":
        return _run(
            [py, "-m", "pytest", "tests/python/test_protocol_crc.py", "tests/python/test_gateway_contract.py", "tests/python/test_mandatory_wording.py", "-q"]
        )
    if kind == "python_analysis":
        return _run([py, "-m", "pytest", "tests/python/test_calibration_analysis.py", "-q"])
    if kind == "full_suite":
        return (
            _run([py, "scripts/build_core.py"])
            and _run([py, "scripts/generate_golden.py"])
            and _run([py, "-m", "mypy", "python/qcrt", "--ignore-missing-imports"])
            and _run([py, "-m", "pytest", "tests/python", "-q"])
            and _run([py, "scripts/run_bench.py", "--trials", "500"])
            and _run([py, "scripts/run_e2e_demo.py"])
            and _syzygy_validate_docs()
        )
    raise ValueError(f"Unknown verify_cmd: {kind}")


def main() -> int:
    parser = argparse.ArgumentParser(description="WANTWO qCRT Syzygy Deterministic Loop Runner")
    parser.add_argument("--task", type=str, default=None, help="Verify a specific task ID (e.g. T-02)")
    parser.add_argument("--verify-only", action="store_true", help="Run full verification without mutating backlog.json")
    args = parser.parse_args()

    if args.verify_only:
        ok = verify_command("full_suite")
        return 0 if ok else 1

    backlog: Dict[str, Any] = json.loads(BACKLOG_PATH.read_text(encoding="utf-8"))
    tasks: List[Dict[str, Any]] = backlog["tasks"]
    by_id = {t["id"]: t for t in tasks}

    target_tasks = [by_id[args.task]] if args.task else tasks
    for task in target_tasks:
        deps_done = all(by_id[d]["status"] == "done" for d in task.get("depends_on", []))
        if not deps_done:
            print(f"[LOOP] Skipping {task['id']} (dependencies incomplete)")
            continue
        print(f"[LOOP] Executing verifier for {task['id']}: {task['title']}")
        ok = verify_command(task["verify_cmd"])
        if not ok:
            task["status"] = "blocked"
            BACKLOG_PATH.write_text(json.dumps(backlog, indent=2) + "\n", encoding="utf-8")
            print(f"[LOOP] FAILED at {task['id']}", file=sys.stderr)
            return 1
        task["status"] = "done"
        task["last_verified_at"] = datetime.now(timezone.utc).isoformat()
        BACKLOG_PATH.write_text(json.dumps(backlog, indent=2) + "\n", encoding="utf-8")
        print(f"[LOOP] PASSED {task['id']}")

    print("[LOOP] All requested backlog tasks verified and marked done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
