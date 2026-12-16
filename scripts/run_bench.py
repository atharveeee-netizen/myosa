#!/usr/bin/env python3
"""Run 500-trial NFR-01 accuracy, NFR-02 CI honesty, and NFR-04 timing benchmark."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from qcrt.constants import MANDATORY_DISCLAIMER, QcrtConfig
from qcrt.core_bridge import CppCoreBridge
from qcrt.simulator import SimScenario, simulate_trial


def run_benchmark(n_trials: int = 500, out_path: Path | None = None) -> dict:
    bridge = CppCoreBridge()
    cfg = QcrtConfig()

    rel_errors = []
    cov_residual = []
    cov_block = []
    eval_times_ms = []
    passed_count = 0

    rng = np.random.default_rng(2027)
    taus = rng.uniform(1.0, 6.0, size=n_trials)

    for i in range(n_trials):
        tau = float(taus[i])
        mst = int(1 + (i % 10))
        sim_out = simulate_trial(
            SimScenario(true_tau_s=tau, mst_tone=mst, seed=10000 + i),
            cfg,
        )
        t_start = time.perf_counter()
        res = bridge.evaluate_trial(i + 1, cfg, sim_out["frames"], sim_out["windows"])
        t_end = time.perf_counter()
        eval_times_ms.append((t_end - t_start) * 1000.0)

        if not res["passed"]:
            continue
        passed_count += 1
        ch = res["channels"][res["primary_channel"]]
        rel_err = abs(ch["tau_s"] - tau) / tau
        rel_errors.append(rel_err)

        t90_true = tau * math.log(10.0)
        cov_residual.append(ch["ci_residual_low_s"] <= t90_true <= ch["ci_residual_high_s"])
        cov_block.append(ch["ci_block_low_s"] <= t90_true <= ch["ci_block_high_s"])

    mean_rel_err = float(np.mean(rel_errors))
    p95_rel_err = float(np.percentile(rel_errors, 95))
    max_rel_err = float(np.max(rel_errors))
    res_cov = float(np.mean(cov_residual))
    blk_cov = float(np.mean(cov_block))
    host_mean_ms = float(np.mean(eval_times_ms))
    # Cycle-proportional analytical estimate: host ~3.5 GHz OOO vs ESP32 240 MHz scalar FPU (~25x factor)
    esp32_est_ms = host_mean_ms * 25.0

    report = {
        "n_trials": n_trials,
        "passed_trials": passed_count,
        "pass_rate": passed_count / float(n_trials),
        "nfr01_mean_rel_tau_error": mean_rel_err,
        "nfr01_p95_rel_tau_error": p95_rel_err,
        "nfr01_max_rel_tau_error": max_rel_err,
        "nfr01_pass": mean_rel_err < 0.05 and p95_rel_err < 0.05,
        "nfr02_residual_ci_coverage": res_cov,
        "nfr02_moving_block_ci_coverage": blk_cov,
        "nfr02_pass": 0.90 <= blk_cov <= 0.98,
        "nfr04_host_mean_eval_ms": host_mean_ms,
        "nfr04_esp32_estimated_ms": esp32_est_ms,
        "nfr04_budget_ms": 3000.0,
        "nfr04_pass": esp32_est_ms <= 3000.0,
        "mandatory_disclaimer": MANDATORY_DISCLAIMER,
    }

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trials", type=int, default=500)
    parser.add_argument("--out", type=Path, default=ROOT / "build" / "bench_report.json")
    args = parser.parse_args()
    rep = run_benchmark(args.trials, args.out)
    print(json.dumps(rep, indent=2))
    if not (rep["nfr01_pass"] and rep["nfr02_pass"] and rep["nfr04_pass"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
