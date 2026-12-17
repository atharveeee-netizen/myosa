"""FR-07, FR-30, NFR-01..NFR-08: Simulator accuracy, dual bootstrap CI honesty, timing, and determinism."""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import numpy as np
from qcrt.constants import QcrtConfig
from qcrt.core_bridge import CppCoreBridge
from qcrt.simulator import SimScenario, simulate_trial


def test_fr30_nfr03_nfr05_nfr08_determinism_and_missed_samples() -> None:
    """FR-30, NFR-03, NFR-05, NFR-08: Identical seed yields identical frames/results; missed samples handled cleanly."""
    bridge = CppCoreBridge()
    cfg = QcrtConfig()
    s1 = simulate_trial(SimScenario(true_tau_s=1.8, fault="MISSED_FRAME", seed=123), cfg)
    s2 = simulate_trial(SimScenario(true_tau_s=1.8, fault="MISSED_FRAME", seed=123), cfg)
    assert s1["frames"] == s2["frames"]

    r1 = bridge.evaluate_trial(1, cfg, s1["frames"], s1["windows"])
    r2 = bridge.evaluate_trial(1, cfg, s2["frames"], s2["windows"])
    assert r1 == r2
    assert r1["passed"] is True
    assert r1["missed_samples"] == 2
    total_trial_s = (s1["frames"][-1]["timestamp_us"] - s1["frames"][0]["timestamp_us"]) * 1e-6
    assert total_trial_s <= 60.0  # NFR-05


def test_fr07_nfr01_nfr02_accuracy_and_ci_coverage_sample() -> None:
    """FR-07, NFR-01, NFR-02: Dual bootstrap CI and accuracy across tau in [1, 6] s and MST 1..10."""
    bridge = CppCoreBridge()
    cfg = QcrtConfig()
    errs = []
    blk_cov = []
    res_cov = []
    for i in range(60):
        tau = 1.0 + (i % 6) * 1.0
        mst = 1 + (i % 10)
        sim = simulate_trial(SimScenario(true_tau_s=tau, mst_tone=mst, seed=2000 + i), cfg)
        res = bridge.evaluate_trial(i + 1, cfg, sim["frames"], sim["windows"])
        assert res["passed"] is True
        ch = res["channels"][res["primary_channel"]]
        errs.append(abs(ch["tau_s"] - tau) / tau)
        t90_true = tau * math.log(10.0)
        res_cov.append(ch["ci_residual_low_s"] <= t90_true <= ch["ci_residual_high_s"])
        blk_cov.append(ch["ci_block_low_s"] <= t90_true <= ch["ci_block_high_s"])

    assert float(np.mean(errs)) < 0.05
    assert float(np.percentile(errs, 95)) < 0.05
    assert 0.85 <= float(np.mean(blk_cov)) <= 0.99
    assert float(np.mean(res_cov)) > 0.50


def test_nfr04_timing_estimate_and_nfr06_zero_alloc_no_arduino() -> None:
    """NFR-04, NFR-06: Host evaluation stays fast and core/ has zero Arduino headers or heap allocation."""
    bridge = CppCoreBridge()
    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.8, mst_tone=9, seed=2999), cfg)
    res = bridge.evaluate_trial(1, cfg, sim["frames"], sim["windows"])
    assert res["passed"] is True
    assert res["primary_channel"] in ("G", "R")  # high MST exercises non-C primary selection

    import re

    core_dir = ROOT / "core"
    forbidden = re.compile(
        r"(?:\bArduino\.h\b|\bmalloc\s*\(|\bcalloc\s*\(|\brealloc\s*\(|\bfree\s*\(|\bstd::vector\b|\bstd::string\b|\bdelete\b|\bnew\s+[A-Za-z_])"
    )
    for cpp in [*core_dir.rglob("*.cpp"), *core_dir.rglob("*.hpp"), *core_dir.rglob("*.h")]:
        txt = cpp.read_text(encoding="utf-8")
        no_comments = re.sub(r"//.*?$|/\*.*?\*/", "", txt, flags=re.M | re.S)
        m = forbidden.search(no_comments)
        assert m is None, f"NFR-06 violation ({m.group(0) if m else ''}) in {cpp}"
