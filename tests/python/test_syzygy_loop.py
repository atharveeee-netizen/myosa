"""Tests for scripts/syzygy_loop.py orchestration, topological sort, human gates, and failure cascading."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Tuple

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import syzygy_loop as sl  # noqa: E402


def test_verify_command_docs_sync_and_unknown() -> None:
    ok_docs, err_docs = sl.verify_command("docs_sync", with_syzygy=False)
    assert ok_docs is True and err_docs == ""
    ok_unk, err_unk = sl.verify_command("does_not_exist", with_syzygy=False)
    assert ok_unk is False
    assert "Unknown verify_cmd" in err_unk


def test_main_unknown_task_returns_1(tmp_path: Path) -> None:
    rc = sl.main([
        "--task", "NO_SUCH_TASK",
        "--state-file", str(tmp_path / "state.json"),
        "--report-out", str(tmp_path / "rep.json"),
    ])
    assert rc == 1


def test_topological_sort_human_gates_and_failure_cascade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    backlog = {
        "tasks": [
            {"id": "B", "title": "Second", "depends_on": ["A"], "verify_cmd": "c2"},
            {"id": "A", "title": "First", "depends_on": [], "verify_cmd": "c1"},
            {"id": "HG", "title": "Gate", "human_gate": True, "status": "awaiting_human_gate", "depends_on": ["A"], "verify_cmd": "c3"},
            {"id": "POST_HG_DONE", "title": "Already Done", "status": "done", "depends_on": ["HG"], "verify_cmd": "c4"},
            {"id": "FAIL_ROOT", "title": "Fails", "depends_on": [], "verify_cmd": "c_fail"},
            {"id": "DOWNSTREAM", "title": "Skipped Dep", "depends_on": ["FAIL_ROOT"], "verify_cmd": "c5"},
        ]
    }
    bfile = tmp_path / "backlog.json"
    bfile.write_text(json.dumps(backlog), encoding="utf-8")
    state_file = tmp_path / "state.json"
    rep_file = tmp_path / "report.json"

    exec_order: list[str] = []

    def fake_verify(cmd: str, with_syzygy: bool = False) -> Tuple[bool, str]:
        exec_order.append(cmd)
        if cmd == "c_fail":
            return False, "boom"
        return True, ""

    monkeypatch.setattr(sl, "BACKLOG_PATH", bfile)
    monkeypatch.setattr(sl, "verify_command", fake_verify)

    rc = sl.main([
        "--max-retries", "1",
        "--state-file", str(state_file),
        "--report-out", str(rep_file),
    ])
    assert rc == 1  # FAIL_ROOT failed
    assert exec_order[:2] == ["c1", "c2"]  # A ran before B via topological sort
    assert "c4" in exec_order  # POST_HG_DONE still verified despite HG human gate

    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert state["tasks"]["A"]["status"] == "done"
    assert state["tasks"]["B"]["status"] == "done"
    assert state["tasks"]["HG"]["status"] == "human_gate"
    assert state["tasks"]["POST_HG_DONE"]["status"] == "done"
    assert state["tasks"]["FAIL_ROOT"]["status"] == "blocked"
    assert state["tasks"]["FAIL_ROOT"]["attempts"] == 2
    assert state["tasks"]["DOWNSTREAM"]["status"] == "blocked_by_dep"

    # Now confirm human gate and remove failing tasks to verify clean 0 exit
    backlog["tasks"] = backlog["tasks"][:4]
    bfile.write_text(json.dumps(backlog), encoding="utf-8")
    rc_ok = sl.main([
        "--confirm-human-gate", "HG",
        "--state-file", str(state_file),
        "--report-out", str(rep_file),
    ])
    assert rc_ok == 0
    state2 = json.loads(state_file.read_text(encoding="utf-8"))
    assert state2["tasks"]["HG"]["status"] == "done"
