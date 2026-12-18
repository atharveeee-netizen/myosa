#!/usr/bin/env python3
"""SYZYGY Deterministic Loop Runner (FR-41, docs/LOOP.md).

- Reads declarative tasks from tracked backlog.json without mutating it.
- Stores runtime statuses, retry counts, and timestamps in gitignored state.json.
- Writes a structured JSON summary to build/loop_report.json.
- Continues across independent tasks when a task fails and transitions to 'blocked'.
- Preserves human_gate tasks cleanly until explicitly confirmed via --confirm-human-gate.
- Executes optional `syzygy` CLI checks without shell=True only when --with-syzygy is set.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
BACKLOG_PATH = ROOT / "backlog.json"
DEFAULT_STATE_PATH = ROOT / "state.json"
DEFAULT_REPORT_PATH = ROOT / "build" / "loop_report.json"


def _run(cmd: List[str]) -> tuple[bool, str]:
    print(f"[LOOP] Running: {' '.join(cmd)}")
    res = subprocess.run(cmd, cwd=str(ROOT), text=True)
    if res.returncode != 0:
        return False, f"Command exited with code {res.returncode}: {' '.join(cmd)}"
    return True, ""


def _syzygy_validate_docs(required: bool = False) -> tuple[bool, str]:
    syzygy_bin = shutil.which("syzygy")
    if not syzygy_bin:
        msg = "syzygy CLI not found on PATH; skipping opt-in syzygy validation"
        print(f"[LOOP] [SKIP] {msg}")
        return (not required), ("" if not required else msg)

    docs = [
        ROOT / "docs" / "PRD.md",
        ROOT / "docs" / "TRD.md",
        ROOT / "docs" / "LOOP.md",
        ROOT / ".spec" / "PRD.md",
        ROOT / ".spec" / "TechSpec.md",
    ]
    for d in docs:
        if not d.exists():
            return False, f"Missing required spec doc: {d}"
        raw = d.read_text(encoding="utf-8")[:320]
        compact = re.sub(r"\s+", " ", raw).strip()
        # Pass short single-line argument directly with shell=False (never 2500-char Markdown in shell)
        res = subprocess.run(
            [syzygy_bin, "validate", compact],
            cwd=str(ROOT),
            shell=False,
            text=True,
            capture_output=True,
        )
        if res.returncode != 0:
            return False, f"syzygy validate failed for {d.relative_to(ROOT)}: {res.stderr.strip() or res.stdout.strip()}"
        print(f"[LOOP] syzygy validate OK: {d.relative_to(ROOT)}")
    return True, ""


def verify_command(kind: str, with_syzygy: bool = False) -> tuple[bool, str]:
    py = sys.executable
    if kind == "docs_sync":
        ok, err = _run([py, "scripts/sync_docs.py", "--check"])
        if not ok:
            return ok, err
        if with_syzygy:
            return _syzygy_validate_docs(required=True)
        return True, ""
    if kind == "syzygy_docs":
        if with_syzygy:
            return _syzygy_validate_docs(required=True)
        return _run([py, "scripts/sync_docs.py", "--check"])
    if kind == "cpp_core":
        return _run([py, "scripts/build_core.py"])
    if kind == "firmware_check":
        req = [
            ROOT / "firmware" / "platformio.ini",
            ROOT / "firmware" / "include" / "pins.hpp",
            ROOT / "firmware" / "include" / "myosa_hal.hpp",
            ROOT / "firmware" / "src" / "main.cpp",
            ROOT / "firmware" / "src" / "myosa_hal.cpp",
        ]
        if not all(p.exists() for p in req):
            return False, "Missing required firmware source or header file"
        return _run([py, "scripts/build_core.py"])
    if kind == "python_sim":
        ok, err = _run([py, "scripts/generate_golden.py"])
        if not ok:
            return False, err
        return _run([py, "-m", "pytest", "tests/python/test_golden_parity.py", "tests/python/test_gates_and_fsm.py", "-q"])
    if kind == "python_gateway":
        return _run([py, "-m", "pytest", "tests/python/test_protocol_crc.py", "tests/python/test_gateway_contract.py", "tests/python/test_mandatory_wording.py", "-q"])
    if kind == "python_analysis":
        return _run([py, "-m", "pytest", "tests/python/test_calibration_analysis.py", "-q"])
    if kind == "full_suite":
        steps = [
            [py, "scripts/sync_docs.py", "--check"],
            [py, "scripts/build_core.py"],
            [py, "scripts/generate_golden.py"],
            [py, "-m", "mypy", "python/qcrt", "--ignore-missing-imports"],
            [py, "-m", "pytest", "tests/python", "-q"],
            [py, "scripts/run_bench.py", "--trials", "500", "--seeds", "3"],
            [py, "scripts/run_e2e_demo.py"],
        ]
        for step in steps:
            ok, err = _run(step)
            if not ok:
                return False, err
        if with_syzygy:
            return _syzygy_validate_docs(required=True)
        return True, ""
    if kind == "ui_verify":
        return _run([
            py,
            "-m",
            "pytest",
            "tests/python/test_ui_copy.py",
            "tests/python/test_frontend_modules.py",
            "tests/python/test_gateway_contract.py",
            "tests/python/test_mandatory_wording.py",
            "-q",
        ])
    if kind == "human_gate":
        return True, "human_gate"
    return False, f"Unknown verify_cmd: {kind}"


def _load_state(path: Path) -> Dict[str, Any]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"tasks": {}}


def _save_state(path: Path, state: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def _is_human_gate(task: Dict[str, Any]) -> bool:
    return (
        task.get("kind", "automated") == "human_gate"
        or (bool(task.get("human_gate")) and task.get("status") != "done")
    )


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WANTWO qCRT Syzygy Deterministic Loop Runner")
    parser.add_argument("--task", type=str, default=None, help="Verify a specific task ID (e.g. T-02)")
    parser.add_argument("--verify-only", action="store_true", help="Run full_suite without writing state.json")
    parser.add_argument("--with-syzygy", action="store_true", help="Opt in to external syzygy CLI doc validation")
    parser.add_argument("--max-retries", type=int, default=1, help="Retries after a failed check before marking blocked")
    parser.add_argument("--state-file", type=Path, default=DEFAULT_STATE_PATH)
    parser.add_argument("--report-out", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--confirm-human-gate", action="append", default=[], help="Confirm a human_gate task ID (e.g. M3-01)")
    args = parser.parse_args(argv)

    if args.verify_only:
        ok, err = verify_command("full_suite", with_syzygy=args.with_syzygy)
        if not ok:
            print(f"[LOOP] --verify-only FAILED: {err}", file=sys.stderr)
            return 1
        return 0

    backlog: Dict[str, Any] = json.loads(BACKLOG_PATH.read_text(encoding="utf-8"))
    tasks: List[Dict[str, Any]] = backlog["tasks"]
    by_id = {t["id"]: t for t in tasks}
    if args.task and args.task not in by_id:
        print(f"[LOOP] Unknown task ID: {args.task}", file=sys.stderr)
        return 1

    state = _load_state(args.state_file)
    task_states: Dict[str, Dict[str, Any]] = state.setdefault("tasks", {})

    for tid in args.confirm_human_gate:
        if tid in by_id and _is_human_gate(by_id[tid]):
            task_states[tid] = {
                "status": "done",
                "attempts": 1,
                "last_verified_at": datetime.now(timezone.utc).isoformat(),
                "error": "",
            }

    target_tasks = [by_id[args.task]] if args.task else tasks
    if not args.task and len(target_tasks) > 1:
        # Topological sort preserving backlog order as tie-breaker
        ordered: List[Dict[str, Any]] = []
        visiting: set[str] = set()
        visited: set[str] = set()

        def _visit(t: Dict[str, Any]) -> None:
            t_id = t["id"]
            if t_id in visited or t_id in visiting:
                return
            visiting.add(t_id)
            for dep_id in t.get("depends_on", []):
                if dep_id in by_id:
                    _visit(by_id[dep_id])
            visiting.discard(t_id)
            visited.add(t_id)
            ordered.append(t)

        for t in target_tasks:
            _visit(t)
        target_tasks = ordered

    any_failed = False
    report_entries: List[Dict[str, Any]] = []
    cmd_cache: Dict[str, tuple[bool, str]] = {}

    for task in target_tasks:
        tid = task["id"]
        is_human_gate = _is_human_gate(task)

        if is_human_gate:
            cur = task_states.get(tid, {}).get("status", "human_gate")
            if cur != "done":
                cur = "human_gate"
                task_states[tid] = {
                    "status": "human_gate",
                    "attempts": 0,
                    "last_verified_at": None,
                    "error": "Awaiting physical hardware or human verification",
                }
            print(f"[LOOP] [HUMAN_GATE] {tid}: {task['title']} (status={cur})")
            report_entries.append({"id": tid, "status": cur, "attempts": 0, "duration_s": 0.0})
            continue

        dep_statuses = [task_states.get(d, {}).get("status", "pending") for d in task.get("depends_on", [])]
        if any(s in ("blocked", "blocked_by_dep") for s in dep_statuses):
            task_states[tid] = {
                "status": "blocked_by_dep",
                "attempts": 0,
                "last_verified_at": None,
                "error": "Skipped due to blocked dependency",
            }
            print(f"[LOOP] Skipping {tid} (blocked dependency)")
            report_entries.append({"id": tid, "status": "blocked_by_dep", "attempts": 0, "duration_s": 0.0})
            any_failed = True
            continue

        allowed_dep = ("done", "human_gate") if task.get("status") == "done" else ("done",)
        if any(s not in allowed_dep for s in dep_statuses):
            print(f"[LOOP] Skipping {tid} (dependencies incomplete: {dep_statuses})")
            report_entries.append({"id": tid, "status": "pending", "attempts": 0, "duration_s": 0.0})
            continue

        vcmd = task["verify_cmd"]
        if args.task is None and vcmd in cmd_cache and cmd_cache[vcmd][0]:
            t0 = time.perf_counter()
            ok, err_msg = cmd_cache[vcmd]
            attempts = 1
            dur = time.perf_counter() - t0
            print(f"[LOOP] Cached result for {tid} ({vcmd}: PASS)")
        else:
            print(f"[LOOP] Executing verifier for {tid}: {task['title']}")
            t0 = time.perf_counter()
            ok = False
            err_msg = ""
            attempts = 0
            for attempt in range(1, args.max_retries + 2):
                attempts = attempt
                ok, err_msg = verify_command(vcmd, with_syzygy=args.with_syzygy)
                if ok:
                    break
                if attempt <= args.max_retries:
                    print(f"[LOOP] Attempt {attempt} failed for {tid}; retrying...", file=sys.stderr)
            dur = time.perf_counter() - t0
            if args.task is None:
                cmd_cache[vcmd] = (ok, err_msg)

        now_iso = datetime.now(timezone.utc).isoformat()
        if ok:
            task_states[tid] = {"status": "done", "attempts": attempts, "last_verified_at": now_iso, "error": ""}
            print(f"[LOOP] PASSED {tid} ({attempts} attempt(s), {dur:.2f}s)")
            report_entries.append({"id": tid, "status": "done", "attempts": attempts, "duration_s": round(dur, 3)})
        else:
            task_states[tid] = {"status": "blocked", "attempts": attempts, "last_verified_at": now_iso, "error": err_msg}
            print(f"[LOOP] BLOCKED {tid}: {err_msg} (continuing remaining independent tasks)", file=sys.stderr)
            report_entries.append({"id": tid, "status": "blocked", "attempts": attempts, "duration_s": round(dur, 3), "error": err_msg})
            any_failed = True

        _save_state(args.state_file, state)

    _save_state(args.state_file, state)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "with_syzygy": args.with_syzygy,
        "any_failed": any_failed,
        "tasks": report_entries,
    }
    args.report_out.parent.mkdir(parents=True, exist_ok=True)
    args.report_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if any_failed:
        return 1
    print("[LOOP] All automated backlog tasks passed; human_gate tasks preserved for hardware milestones.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
