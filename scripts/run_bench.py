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
from typing import Any, Dict, List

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
        str(m): {"total": 0, "passed": 0, "pass_rate": 0.0, "winning_channels": {"R": 0, "G": 0, "B": 0, "C": 0}}
        for m in range(1, 11)
    }


def _finalize_mst_stats(mst_stats: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    for entry in mst_stats.values():
        tot = entry["total"]
        entry["pass_rate"] = (entry["passed"] / float(tot)) if tot > 0 else 0.0
    return mst_stats


def run_benchmark(n_trials: int = 500, n_seeds: int = 3, out_path: Path | None = None) -> dict:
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
                continue
            passed_count += 1
            pk = str(res["primary_channel"])
            mst_stats[str(mst)]["passed"] += 1
            mst_stats[str(mst)]["winning_channels"][pk] += 1
            overall_winners[pk] += 1

            ch = res["channels"][pk]
            rel_errors.append(abs(ch["tau_s"] - tau) / tau)
            t90_true = tau * math.log(10.0)
            cov_residual.append(ch["ci_residual_low_s"] <= t90_true <= ch["ci_residual_high_s"])
            cov_block.append(ch["ci_block_low_s"] <= t90_true <= ch["ci_block_high_s"])

    # Hard stress sweep: MST 8..10 dark skin, optical glare leakage, elevated tremor, and drift
    stress_n = max(60, min(200, n_trials // 3))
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
            stress_winners[pk] += 1
        else:
            stress_failures[str(res_s["primary_failed_gate"] or "UNKNOWN")] += 1

    mean_rel_err = float(np.mean(rel_errors))
    p95_rel_err = float(np.percentile(rel_errors, 95))
    max_rel_err = float(np.max(rel_errors))

    res_hits = int(sum(cov_residual))
    blk_hits = int(sum(cov_block))
    res_cov = res_hits / float(len(cov_residual))
    blk_cov = blk_hits / float(len(cov_block))
    res_wilson = wilson_ci_95(res_hits, len(cov_residual))
    blk_wilson = wilson_ci_95(blk_hits, len(cov_block))

    host_mean_ms = float(np.mean(eval_times_ms))
    # Explicitly labeled analytical unmeasured estimate (includes Python/ctypes overhead); real timing at M3 via esp_timer_get_time().
    esp32_unmeasured_estimate_ms = host_mean_ms * 25.0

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
        "nfr04_measurement_status": "UNMEASURED ESTIMATE (host C+ctypes eval_ms * 25; hardware esp_timer benchmark runs at Milestone M3)",
        "nfr04_host_mean_eval_ms": host_mean_ms,
        "nfr04_esp32_unmeasured_estimate_ms": esp32_unmeasured_estimate_ms,
        "nfr04_budget_ms": 3000.0,
        "nfr04_pass": esp32_unmeasured_estimate_ms <= 3000.0,
        "winning_channel_counts": dict(overall_winners),
        "per_mst_stats": _finalize_mst_stats(mst_stats),
        "stress_suite": {
            "n_trials": stress_n,
            "passed_trials": stress_passed,
            "pass_rate": stress_passed / float(stress_n),
            "winning_channel_counts": dict(stress_winners),
            "failed_gates": dict(stress_failures),
            "per_mst_stats": _finalize_mst_stats(stress_mst),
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
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "bench_report.json")
    args = parser.parse_args()
    rep = run_benchmark(args.trials, args.seeds, args.out)
    print(json.dumps(rep, indent=2))
    if not (rep["nfr01_pass"] and rep["nfr02_pass"] and rep["nfr04_pass"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
