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


def test_h02_adversarial_scenarios_and_compounds() -> None:
    """H-02: Verify adversarial fault scenarios, 3-frame burst, and compound 2-fault combinations."""
    from qcrt.constants import (
        FLAG_MISSED_SAMPLE,
        GATE_G3_RELEASE,
        GATE_G4_MOTION,
        GATE_G6_CLIPPING,
        GATE_G7_CONTRAST,
    )

    bridge = CppCoreBridge()
    cfg = QcrtConfig()

    # 1. Low contrast at MST 9-10 -> triggers G7
    sim_lc = simulate_trial(
        SimScenario(true_tau_s=1.8, mst_tone=10, fault="LOW_CONTRAST_MST9_10", seed=3101),
        cfg,
    )
    res_lc = bridge.evaluate_trial(1, cfg, sim_lc["frames"], sim_lc["windows"])
    assert sim_lc["scenario"].mst_tone >= 9
    assert not res_lc["passed"]
    assert (res_lc["failed_gate_mask"] & GATE_G7_CONTRAST) != 0

    # 2. High-frequency tremor -> triggers G4 motion gate
    sim_tr = simulate_trial(
        SimScenario(true_tau_s=1.6, mst_tone=4, fault="HIGH_FREQ_TREMOR", seed=3102),
        cfg,
    )
    res_tr = bridge.evaluate_trial(2, cfg, sim_tr["frames"], sim_tr["windows"])
    assert not res_tr["passed"]
    assert (res_tr["failed_gate_mask"] & GATE_G4_MOTION) != 0

    # 3. Slow release over >= 0.5 s -> triggers G3 release gate
    sim_sr = simulate_trial(
        SimScenario(true_tau_s=1.7, mst_tone=5, fault="SLOW_RELEASE_05S", seed=3103),
        cfg,
    )
    res_sr = bridge.evaluate_trial(3, cfg, sim_sr["frames"], sim_sr["windows"])
    assert not res_sr["passed"]
    assert res_sr["release_lag_s"] >= 0.45
    assert (res_sr["failed_gate_mask"] & GATE_G3_RELEASE) != 0

    # 4. Mid-range clipping -> triggers G6 clipping gate
    sim_cl = simulate_trial(
        SimScenario(true_tau_s=1.5, mst_tone=3, fault="MID_RANGE_CLIPPING", seed=3104),
        cfg,
    )
    res_cl = bridge.evaluate_trial(4, cfg, sim_cl["frames"], sim_cl["windows"])
    assert not res_cl["passed"]
    assert (res_cl["failed_gate_mask"] & GATE_G6_CLIPPING) != 0

    # 5. Contiguous burst of 3 missed frames -> recorded cleanly via missed_samples == 3
    sim_mb = simulate_trial(
        SimScenario(true_tau_s=1.8, mst_tone=4, fault="MISSED_BURST_3", seed=3105),
        cfg,
    )
    missed_flags = [i for i, f in enumerate(sim_mb["frames"]) if (f["flags"] & FLAG_MISSED_SAMPLE) != 0]
    assert len(missed_flags) == 3
    assert missed_flags[2] - missed_flags[0] == 2  # contiguous 3-frame burst
    res_mb = bridge.evaluate_trial(5, cfg, sim_mb["frames"], sim_mb["windows"])
    assert res_mb["missed_samples"] == 3

    # 6. Compound combination of two faults (HIGH_FREQ_TREMOR + SLOW_RELEASE_05S) -> triggers both G3 & G4
    sim_cmp = simulate_trial(
        SimScenario(true_tau_s=1.8, mst_tone=6, fault="HIGH_FREQ_TREMOR+SLOW_RELEASE_05S", seed=3106),
        cfg,
    )
    res_cmp = bridge.evaluate_trial(6, cfg, sim_cmp["frames"], sim_cmp["windows"])
    assert not res_cmp["passed"]
    assert (res_cmp["failed_gate_mask"] & GATE_G3_RELEASE) != 0
    assert (res_cmp["failed_gate_mask"] & GATE_G4_MOTION) != 0


def test_h02_bench_reports_per_mst_errors_and_rejections() -> None:
    """H-02: CLI benchmark reports per-MST tau error, pass rate, winning channel, and rejection counts."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from run_bench import run_benchmark

    rep = run_benchmark(n_trials=30, n_seeds=1)
    assert "rejection_reason_counts" in rep
    assert "adversarial_suite" in rep
    for m in range(1, 11):
        entry = rep["per_mst_stats"][str(m)]
        assert "pass_rate" in entry
        assert "mean_rel_tau_error" in entry
        assert "p95_rel_tau_error" in entry
        assert "winning_channels" in entry
        assert "rejection_reason_counts" in entry
    adv = rep["adversarial_suite"]
    assert "scenarios" in adv and "rejection_reason_counts" in adv
    assert "HIGH_FREQ_TREMOR" in adv["scenarios"]
    assert "LOW_CONTRAST_MST9_10+MISSED_BURST_3" in adv["scenarios"]


def test_h03_spike_rejection_improves_spiked_pass_rate_without_clean_regression() -> None:
    """H-03: Hampel median-of-3 spike rejection rescues spike-injected trials and preserves clean baseline."""
    from qcrt.reference_dsp import evaluate_trial_reference

    bridge = CppCoreBridge()
    cfg_on = QcrtConfig(enable_spike_rejection=True)
    cfg_off = QcrtConfig(enable_spike_rejection=False)

    pass_on = 0
    pass_off = 0
    for i in range(15):
        tau = 1.3 + (i % 5) * 0.7
        mst = 2 + (i % 8)
        sim = simulate_trial(SimScenario(true_tau_s=tau, mst_tone=mst, fault="OPTICAL_SPIKE", seed=4100 + i), cfg_on)
        r_on = bridge.evaluate_trial(i + 1, cfg_on, sim["frames"], sim["windows"])
        r_off = bridge.evaluate_trial(i + 1, cfg_off, sim["frames"], sim["windows"])
        ref_on = evaluate_trial_reference(cfg_on, sim["frames"], sim["windows"])
        assert r_on["rejected_spike_count"] > 0
        assert r_on["rejected_spike_count"] == ref_on["rejected_spike_count"]
        assert r_off["rejected_spike_count"] == 0
        if r_on["passed"]:
            pass_on += 1
        if r_off["passed"]:
            pass_off += 1

    assert pass_on > pass_off
    assert pass_on >= 12


def test_h04_g7_mode_cnr_and_bench_per_mst_comparison() -> None:
    """H-04: Default g7_mode is absolute; cnr uses baseline noise without skin-tone input; bench compares both."""
    from qcrt.reference_dsp import evaluate_trial_reference

    assert (ROOT / "docs" / "adr" / "ADR-005-g7-contrast-to-noise.md").exists()
    bridge = CppCoreBridge()
    cfg_abs = QcrtConfig()
    assert cfg_abs.g7_mode == "absolute"
    cfg_cnr = QcrtConfig(g7_mode="cnr")
    assert bridge.config_hash(cfg_abs) != bridge.config_hash(cfg_cnr)

    sim = simulate_trial(SimScenario(true_tau_s=1.8, mst_tone=9, seed=4201), cfg_cnr)
    cpp_res = bridge.evaluate_trial(1, cfg_cnr, sim["frames"], sim["windows"])
    ref_res = evaluate_trial_reference(cfg_cnr, sim["frames"], sim["windows"])
    assert cpp_res["passed"] is True
    assert cpp_res["primary_channel"] == ref_res["primary_channel"]
    pk = str(cpp_res["primary_channel"])
    assert cpp_res["channels"][pk]["cnr"] >= cfg_cnr.g7_min_cnr
    assert abs(cpp_res["channels"][pk]["cnr"] - ref_res["channels"][pk]["cnr"]) < 1e-3

    sys.path.insert(0, str(ROOT / "scripts"))
    from run_bench import run_benchmark

    rep = run_benchmark(n_trials=20, n_seeds=1)
    assert "h04_g7_mode_comparison" in rep
    comp = rep["h04_g7_mode_comparison"]
    assert "absolute" in comp and "cnr" in comp
    assert "per_mst_pass_rate" in comp["absolute"]
    assert "per_mst_pass_rate" in comp["cnr"]


def test_h07_nfr04_estimate_vs_measured_label_logic() -> None:
    """H-07: NFR-04 is labeled 'estimate' unless positive on-device analyse_us values exist."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from run_bench import evaluate_nfr04_timing

    est = evaluate_nfr04_timing(25.0, None)
    assert est["nfr04_measurement_label"] == "estimate"
    assert est["nfr04_measured_mean_ms"] is None

    est_empty = evaluate_nfr04_timing(25.0, [])
    assert est_empty["nfr04_measurement_label"] == "estimate"

    meas = evaluate_nfr04_timing(25.0, [412000, 418000])
    assert meas["nfr04_measurement_label"] == "measured"
    assert abs(meas["nfr04_measured_mean_ms"] - 415.0) < 1e-6
    assert meas["nfr04_pass"] is True
