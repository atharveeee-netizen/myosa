#!/usr/bin/env python3
"""Run multi-seed NFR-01 accuracy, NFR-02 dual bootstrap CI honesty, stress-suite, and NFR-04 timing benchmark."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from qcrt.constants import MANDATORY_DISCLAIMER, QcrtConfig
from qcrt.core_bridge import CppCoreBridge
from qcrt.simulator import SimScenario, simulate_trial


def wilson_ci_95(successes: int, total: int) -> List[float]:
    """Exact 95% Wilson score interval for empirical coverage proportions."""
    if total <= 0:
        return [0.0, 0.0]
    z = 1.959963984540054
    p_hat = successes / float(total)
    denom = 1.0 + (z * z) / total
    center = (p_hat + (z * z) / (2.0 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1.0 - p_hat) + (z * z) / (4.0 * total)) / total)) / denom
    return [max(0.0, center - margin), min(1.0, center + margin)]


def _empty_mst_stats() -> Dict[str, Dict[str, Any]]:
    return {
        str(m): {
            "total": 0,
            "passed": 0,
            "pass_rate": 0.0,
            "mean_rel_tau_error": None,
            "p95_rel_tau_error": None,
            "winning_channels": {"R": 0, "G": 0, "B": 0, "C": 0},
            "rejection_reason_counts": {},
            "_rel_errors": [],
        }
        for m in range(1, 11)
    }


def _finalize_mst_stats(mst_stats: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    for entry in mst_stats.values():
        tot = entry["total"]
        errs = entry.pop("_rel_errors", [])
        entry["pass_rate"] = (entry["passed"] / float(tot)) if tot > 0 else 0.0
        entry["mean_rel_tau_error"] = float(np.mean(errs)) if errs else None
        entry["p95_rel_tau_error"] = float(np.percentile(errs, 95)) if errs else None
    return mst_stats


def evaluate_nfr04_timing(
    host_mean_ms: float,
    device_analyse_us: Sequence[int | None] | None = None,
) -> Dict[str, Any]:
    """Return NFR-04 timing status labeled 'estimate' unless positive device analyse_us values exist."""
    valid_us = [int(v) for v in (device_analyse_us or []) if v is not None and int(v) > 0]
    if valid_us:
        mean_ms = float(np.mean(valid_us)) / 1000.0
        return {
            "nfr04_measurement_label": "measured",
            "nfr04_measurement_status": "measured on-device via esp_timer_get_time() (analyse_us)",
            "nfr04_host_mean_eval_ms": host_mean_ms,
            "nfr04_measured_mean_ms": mean_ms,
            "nfr04_esp32_unmeasured_estimate_ms": None,
            "nfr04_budget_ms": 3000.0,
            "nfr04_pass": mean_ms <= 3000.0,
        }
    est_ms = host_mean_ms * 25.0
    return {
        "nfr04_measurement_label": "estimate",
        "nfr04_measurement_status": "estimate (host C+ctypes eval_ms * 25; real hardware esp_timer timing pending M3)",
        "nfr04_host_mean_eval_ms": host_mean_ms,
        "nfr04_measured_mean_ms": None,
        "nfr04_esp32_unmeasured_estimate_ms": est_ms,
        "nfr04_budget_ms": 3000.0,
        "nfr04_pass": est_ms <= 3000.0,
    }


def run_benchmark(
    n_trials: int = 500,
    n_seeds: int = 3,
    out_path: Path | None = None,
    device_analyse_us: Sequence[int | None] | None = None,
) -> dict:
    bridge = CppCoreBridge()
    cfg = QcrtConfig()

    base_seeds = [2027 + s * 1009 for s in range(max(1, n_seeds))]
    total_nominal = n_trials * len(base_seeds)

    rel_errors: List[float] = []
    cov_residual: List[bool] = []
    cov_block: List[bool] = []
    eval_times_ms: List[float] = []
    mst_stats = _empty_mst_stats()
    overall_winners: Counter[str] = Counter()
    nominal_rejections: Counter[str] = Counter()
    passed_count = 0

    for seed_idx, seed_val in enumerate(base_seeds):
        rng = np.random.default_rng(seed_val)
        taus = rng.uniform(1.0, 6.0, size=n_trials)
        for i in range(n_trials):
            tau = float(taus[i])
            mst = int(1 + ((i + seed_idx) % 10))
            mst_stats[str(mst)]["total"] += 1
            sim_out = simulate_trial(
                SimScenario(true_tau_s=tau, mst_tone=mst, seed=10000 + seed_idx * 5000 + i),
                cfg,
            )
            t_start = time.perf_counter()
            res = bridge.evaluate_trial(i + 1, cfg, sim_out["frames"], sim_out["windows"])
            t_end = time.perf_counter()
            eval_times_ms.append((t_end - t_start) * 1000.0)

            if not res["passed"]:
                reason = str(res["primary_failed_gate"] or "UNKNOWN")
                nominal_rejections[reason] += 1
                rej_map = mst_stats[str(mst)]["rejection_reason_counts"]
                rej_map[reason] = int(rej_map.get(reason, 0)) + 1
                continue
            passed_count += 1
            pk = str(res["primary_channel"])
            mst_stats[str(mst)]["passed"] += 1
            mst_stats[str(mst)]["winning_channels"][pk] += 1
            overall_winners[pk] += 1

            ch = res["channels"][pk]
            rel_err = abs(ch["tau_s"] - tau) / tau
            rel_errors.append(rel_err)
            mst_stats[str(mst)]["_rel_errors"].append(rel_err)
            t90_true = tau * math.log(10.0)
            cov_residual.append(ch["ci_residual_low_s"] <= t90_true <= ch["ci_residual_high_s"])
            cov_block.append(ch["ci_block_low_s"] <= t90_true <= ch["ci_block_high_s"])

    # Hard stress sweep: MST 8..10 dark skin, optical glare leakage, elevated tremor, and drift
    stress_n = max(30, min(200, n_trials // 3))
    stress_rng = np.random.default_rng(9091)
    stress_taus = stress_rng.uniform(1.2, 5.8, size=stress_n)
    stress_mst = _empty_mst_stats()
    stress_passed = 0
    stress_failures: Counter[str] = Counter()
    stress_winners: Counter[str] = Counter()

    for j in range(stress_n):
        tau = float(stress_taus[j])
        mst = int(8 + (j % 3))  # MST 8, 9, 10
        glare = float(stress_rng.uniform(0.12, 0.34))
        tremor = float(stress_rng.uniform(0.02, 0.085))
        drift_k = float(stress_rng.uniform(0.4, 1.4))
        stress_mst[str(mst)]["total"] += 1
        sim_s = simulate_trial(
            SimScenario(
                true_tau_s=tau,
                mst_tone=mst,
                glare_leak_frac=glare,
                tremor_accel_g=tremor,
                temp_rise_c=drift_k,
                seed=70000 + j,
            ),
            cfg,
        )
        res_s = bridge.evaluate_trial(10000 + j, cfg, sim_s["frames"], sim_s["windows"])
        if res_s["passed"]:
            stress_passed += 1
            pk = str(res_s["primary_channel"])
            stress_mst[str(mst)]["passed"] += 1
            stress_mst[str(mst)]["winning_channels"][pk] += 1
            stress_mst[str(mst)]["_rel_errors"].append(
                abs(res_s["channels"][pk]["tau_s"] - tau) / tau
            )
            stress_winners[pk] += 1
        else:
            reason = str(res_s["primary_failed_gate"] or "UNKNOWN")
            stress_failures[reason] += 1
            rej_map = stress_mst[str(mst)]["rejection_reason_counts"]
            rej_map[reason] = int(rej_map.get(reason, 0)) + 1

    # Adversarial fault + compound suite (H-02; CLI only, existing thresholds preserved)
    adv_per_scen = max(4, min(30, max(4, n_trials // 15)))
    adv_scenarios = [
        ("LOW_CONTRAST_MST9_10", (9, 10)),
        ("HIGH_FREQ_TREMOR", tuple(range(1, 11))),
        ("SLOW_RELEASE_05S", tuple(range(1, 11))),
        ("MID_RANGE_CLIPPING", tuple(range(1, 11))),
        ("MISSED_BURST_3", tuple(range(1, 11))),
        ("OPTICAL_SPIKE", tuple(range(1, 11))),
        ("LOW_CONTRAST_MST9_10+MISSED_BURST_3", (9, 10)),
        ("HIGH_FREQ_TREMOR+SLOW_RELEASE_05S", tuple(range(1, 11))),
        ("MID_RANGE_CLIPPING+HIGH_FREQ_TREMOR", tuple(range(1, 11))),
    ]
    adv_rng = np.random.default_rng(12027)
    adv_mst = _empty_mst_stats()
    adv_winners: Counter[str] = Counter()
    adv_rejections: Counter[str] = Counter()
    adv_scen_reports: Dict[str, Dict[str, Any]] = {}
    adv_total = 0
    adv_passed_total = 0

    for s_idx, (fault_name, mst_pool) in enumerate(adv_scenarios):
        sc_pass = 0
        sc_errs: List[float] = []
        sc_win: Counter[str] = Counter()
        sc_rej: Counter[str] = Counter()
        for k in range(adv_per_scen):
            tau = float(adv_rng.uniform(1.2, 5.2))
            mst = int(mst_pool[k % len(mst_pool)])
            adv_total += 1
            adv_mst[str(mst)]["total"] += 1
            sim_a = simulate_trial(
                SimScenario(true_tau_s=tau, mst_tone=mst, fault=fault_name, seed=80000 + s_idx * 500 + k),
                cfg,
            )
            res_a = bridge.evaluate_trial(20000 + s_idx * 500 + k, cfg, sim_a["frames"], sim_a["windows"])
            if res_a["passed"]:
                adv_passed_total += 1
                sc_pass += 1
                pk = str(res_a["primary_channel"])
                err = abs(res_a["channels"][pk]["tau_s"] - tau) / tau
                sc_errs.append(err)
                sc_win[pk] += 1
                adv_winners[pk] += 1
                adv_mst[str(mst)]["passed"] += 1
                adv_mst[str(mst)]["winning_channels"][pk] += 1
                adv_mst[str(mst)]["_rel_errors"].append(err)
            else:
                reason = str(res_a["primary_failed_gate"] or "UNKNOWN")
                sc_rej[reason] += 1
                adv_rejections[reason] += 1
                rej_map = adv_mst[str(mst)]["rejection_reason_counts"]
                rej_map[reason] = int(rej_map.get(reason, 0)) + 1

        adv_scen_reports[fault_name] = {
            "n_trials": adv_per_scen,
            "passed_trials": sc_pass,
            "pass_rate": sc_pass / float(adv_per_scen),
            "mean_rel_tau_error": float(np.mean(sc_errs)) if sc_errs else None,
            "p95_rel_tau_error": float(np.percentile(sc_errs, 95)) if sc_errs else None,
            "winning_channel_counts": dict(sc_win),
            "rejection_reason_counts": dict(sc_rej),
        }

    # H-03 baseline & spike ablation summary
    cfg_no_spk = QcrtConfig(enable_spike_rejection=False)
    spk_pass_on = 0
    spk_pass_off = 0
    spk_n = max(6, min(20, max(6, n_trials // 25)))
    for m_idx in range(spk_n):
        s_sp = simulate_trial(
            SimScenario(true_tau_s=1.4 + (m_idx % 5) * 0.6, mst_tone=2 + (m_idx % 8), fault="OPTICAL_SPIKE", seed=91000 + m_idx),
            cfg,
        )
        if bridge.evaluate_trial(30000 + m_idx, cfg, s_sp["frames"], s_sp["windows"])["passed"]:
            spk_pass_on += 1
        if bridge.evaluate_trial(30100 + m_idx, cfg_no_spk, s_sp["frames"], s_sp["windows"])["passed"]:
            spk_pass_off += 1

    # H-04: per-MST comparison between g7_mode = absolute (default) vs cnr
    cfg_abs = QcrtConfig(g7_mode="absolute")
    cfg_cnr = QcrtConfig(g7_mode="cnr")
    g7_per_mst = max(2, min(10, max(2, n_trials // 50)))
    g7_modes_out: Dict[str, Dict[str, Any]] = {}
    g7_sims: List[tuple[int, Dict[str, Any]]] = []
    for mst in range(1, 11):
        for k_g in range(g7_per_mst):
            # Attenuated/glare coupling at higher MST or borderline dimming
            glare = 0.05 if mst <= 7 else 0.14
            sim_g = simulate_trial(
                SimScenario(
                    true_tau_s=1.5 + 0.4 * (k_g % 4),
                    mst_tone=mst,
                    glare_leak_frac=glare,
                    seed=95000 + mst * 100 + k_g,
                ),
                cfg_abs,
            )
            g7_sims.append((mst, sim_g))

    for mode_name, mode_cfg in (("absolute", cfg_abs), ("cnr", cfg_cnr)):
        m_tot: Counter[str] = Counter()
        m_pass: Counter[str] = Counter()
        tot_pass = 0
        for g_idx, (mst, sim_g) in enumerate(g7_sims):
            m_tot[str(mst)] += 1
            res_g = bridge.evaluate_trial(35000 + g_idx, mode_cfg, sim_g["frames"], sim_g["windows"])
            if res_g["passed"]:
                m_pass[str(mst)] += 1
                tot_pass += 1
        g7_modes_out[mode_name] = {
            "n_trials": len(g7_sims),
            "passed_trials": tot_pass,
            "overall_pass_rate": tot_pass / float(len(g7_sims)),
            "per_mst_pass_rate": {
                str(m): (m_pass[str(m)] / float(m_tot[str(m)]) if m_tot[str(m)] > 0 else 0.0)
                for m in range(1, 11)
            },
        }

    if rel_errors:
        mean_rel_err = float(np.mean(rel_errors))
        p95_rel_err = float(np.percentile(rel_errors, 95))
        max_rel_err = float(np.max(rel_errors))
    else:
        mean_rel_err = 1.0
        p95_rel_err = 1.0
        max_rel_err = 1.0

    res_hits = int(sum(cov_residual))
    blk_hits = int(sum(cov_block))
    res_cov = res_hits / float(len(cov_residual)) if cov_residual else 0.0
    blk_cov = blk_hits / float(len(cov_block)) if cov_block else 0.0
    res_wilson = wilson_ci_95(res_hits, len(cov_residual)) if cov_residual else [0.0, 0.0]
    blk_wilson = wilson_ci_95(blk_hits, len(cov_block)) if cov_block else [0.0, 0.0]

    host_mean_ms = float(np.mean(eval_times_ms))
    nfr04_info = evaluate_nfr04_timing(host_mean_ms, device_analyse_us)

    report = {
        "n_trials_per_seed": n_trials,
        "seeds": base_seeds,
        "n_trials": total_nominal,
        "passed_trials": passed_count,
        "pass_rate": passed_count / float(total_nominal),
        "nfr01_pass_rule": "mean_rel_tau_error < 0.05 AND p95_rel_tau_error < 0.05 (tail max reported separately)",
        "nfr01_mean_rel_tau_error": mean_rel_err,
        "nfr01_p95_rel_tau_error": p95_rel_err,
        "nfr01_max_rel_tau_error": max_rel_err,
        "nfr01_pass": mean_rel_err < 0.05 and p95_rel_err < 0.05,
        "nfr02_pass_rule": "Primary moving_block bootstrap empirical 95% coverage in [0.90, 0.98]; residual reported honestly as autocorrelation ablation",
        "nfr02_moving_block_ci_coverage": blk_cov,
        "nfr02_moving_block_wilson_95": blk_wilson,
        "nfr02_residual_ci_coverage": res_cov,
        "nfr02_residual_wilson_95": res_wilson,
        "nfr02_pass": 0.90 <= blk_cov <= 0.98,
        **nfr04_info,
        "h03_spike_ablation": {
            "n_trials": spk_n,
            "pass_rate_with_spike_rejection": spk_pass_on / float(spk_n),
            "pass_rate_without_spike_rejection": spk_pass_off / float(spk_n),
            "stored_baseline_v1_0_0_mean_rel_err": 0.010202,
            "stored_baseline_v1_0_0_p95_rel_err": 0.026805,
            "non_regression_within_0_1pp": (mean_rel_err <= 0.010202 + 0.001) and (p95_rel_err <= 0.026805 + 0.001),
        },
        "h04_g7_mode_comparison": {
            "human_gate_status": "awaiting_human_decision",
            "default_mode": cfg.g7_mode,
            **g7_modes_out,
        },
        "winning_channel_counts": dict(overall_winners),
        "rejection_reason_counts": dict(nominal_rejections),
        "per_mst_stats": _finalize_mst_stats(mst_stats),
        "stress_suite": {
            "n_trials": stress_n,
            "passed_trials": stress_passed,
            "pass_rate": stress_passed / float(stress_n),
            "winning_channel_counts": dict(stress_winners),
            "failed_gates": dict(stress_failures),
            "rejection_reason_counts": dict(stress_failures),
            "per_mst_stats": _finalize_mst_stats(stress_mst),
        },
        "adversarial_suite": {
            "n_trials": adv_total,
            "passed_trials": adv_passed_total,
            "pass_rate": adv_passed_total / float(adv_total) if adv_total > 0 else 0.0,
            "winning_channel_counts": dict(adv_winners),
            "rejection_reason_counts": dict(adv_rejections),
            "per_mst_stats": _finalize_mst_stats(adv_mst),
            "scenarios": adv_scen_reports,
        },
        "mandatory_disclaimer": MANDATORY_DISCLAIMER,
    }

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--device-analyse-us", type=int, nargs="*", default=None)
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "bench_report.json")
    args = parser.parse_args()
    rep = run_benchmark(args.trials, args.seeds, args.out, device_analyse_us=args.device_analyse_us)
    print(json.dumps(rep, indent=2))
    if not (rep["nfr01_pass"] and rep["nfr02_pass"] and rep["nfr04_pass"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
