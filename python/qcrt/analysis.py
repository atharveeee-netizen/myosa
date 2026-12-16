"""Statistical analysis tools: Bland-Altman, ICC(2,1), ICC(3,1), mixed-effects, and ablation tables (FR-32)."""

from __future__ import annotations

from collections import defaultdict
import math
from typing import Any, Dict, Iterable, List, Sequence, Tuple

import numpy as np
from scipy import optimize, stats

from .constants import MANDATORY_DISCLAIMER


def bland_altman(meas: Sequence[float], ref: Sequence[float]) -> Dict[str, float]:
    """Compute paired differences (meas - ref), mean bias d_bar, SD, and 95% LoA (Eq. 9)."""
    a = np.asarray(meas, dtype=np.float64)
    b = np.asarray(ref, dtype=np.float64)
    if len(a) != len(b) or len(a) < 2:
        raise ValueError("Bland-Altman requires paired arrays of equal length >= 2.")
    diff = a - b
    mean_pair = 0.5 * (a + b)
    bias = float(np.mean(diff))
    sd = float(np.std(diff, ddof=1))
    return {
        "n": int(len(a)),
        "bias_d_bar": bias,
        "sd": sd,
        "loa_lower": bias - 1.96 * sd,
        "loa_upper": bias + 1.96 * sd,
        "mean_range_min": float(np.min(mean_pair)),
        "mean_range_max": float(np.max(mean_pair)),
    }


def compute_icc(ratings: np.ndarray) -> Dict[str, float]:
    """
    Compute Shrout-Fleiss ICC(2,1) (two-way random, absolute agreement)
    and ICC(3,1) (two-way mixed, consistency) for matrix shape (n_targets, k_raters).
    """
    y = np.asarray(ratings, dtype=np.float64)
    if y.ndim != 2 or y.shape[0] < 2 or y.shape[1] < 2:
        raise ValueError("ICC requires a 2D matrix with n >= 2 targets and k >= 2 raters/channels.")
    n, k = y.shape
    grand_mean = np.mean(y)
    row_means = np.mean(y, axis=1)
    col_means = np.mean(y, axis=0)

    ss_total = np.sum((y - grand_mean) ** 2)
    ss_rows = k * np.sum((row_means - grand_mean) ** 2)
    ss_cols = n * np.sum((col_means - grand_mean) ** 2)
    ss_err = ss_total - ss_rows - ss_cols

    ms_rows = ss_rows / (n - 1)
    ms_cols = ss_cols / (k - 1)
    ms_err = ss_err / ((n - 1) * (k - 1))

    denom_2_1 = ms_rows + (k - 1) * ms_err + (k * (ms_cols - ms_err) / n)
    denom_3_1 = ms_rows + (k - 1) * ms_err
    icc_2_1 = float((ms_rows - ms_err) / denom_2_1) if abs(denom_2_1) > 1e-12 else 0.0
    icc_3_1 = float((ms_rows - ms_err) / denom_3_1) if abs(denom_3_1) > 1e-12 else 0.0

    return {
        "n_targets": int(n),
        "k_raters": int(k),
        "icc_2_1": icc_2_1,
        "icc_3_1": icc_3_1,
    }


def fit_mixed_effects_skin_tone(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Exact profiled maximum likelihood for linear random-intercept mixed-effects model:
      t90_optical_s ~ Intercept + mst_tone + C(channel) + C(polarizer_mode) + (1 | subject_code)
    Solved via Sherman-Morrison block covariance inversion without requiring pandas/patsy.
    """
    data = [
        r for r in rows
        if r.get("t90_optical_s") is not None and r.get("mst_tone") is not None
    ]
    if len(data) < 6:
        raise ValueError("Need at least 6 valid observations for mixed-effects model.")

    channels = sorted({str(r["channel"]) for r in data})
    pols = sorted({str(r["polarizer_mode"]) for r in data})
    col_names = ["Intercept", "mst_tone"] + [f"C(channel)[{c}]" for c in channels[1:]] + [
        f"C(polarizer_mode)[{p}]" for p in pols[1:]
    ]

    y = np.array([float(r["t90_optical_s"]) for r in data], dtype=np.float64)
    x_rows = []
    groups: Dict[str, List[int]] = defaultdict(list)
    for idx, r in enumerate(data):
        row_vec = [1.0, float(r["mst_tone"])]
        for c in channels[1:]:
            row_vec.append(1.0 if str(r["channel"]) == c else 0.0)
        for p in pols[1:]:
            row_vec.append(1.0 if str(r["polarizer_mode"]) == p else 0.0)
        x_rows.append(row_vec)
        groups[str(r["subject_code"])].append(idx)

    X = np.asarray(x_rows, dtype=np.float64)
    n_obs, p_dim = X.shape
    group_indices = [np.array(idxs, dtype=np.int64) for idxs in groups.values()]

    def eval_profile(gamma: float) -> Tuple[float, np.ndarray, np.ndarray, float, float]:
        # V_g^{-1} = I - (gamma / (1 + n_g * gamma)) 1 1^T
        xvx = np.zeros((p_dim, p_dim), dtype=np.float64)
        xvy = np.zeros(p_dim, dtype=np.float64)
        logdet_v = 0.0
        for gi in group_indices:
            ng = len(gi)
            Xg = X[gi]
            yg = y[gi]
            c_fac = gamma / (1.0 + ng * gamma)
            sum_Xg = np.sum(Xg, axis=0)
            sum_yg = float(np.sum(yg))
            xvx += Xg.T @ Xg - c_fac * np.outer(sum_Xg, sum_Xg)
            xvy += Xg.T @ yg - c_fac * sum_Xg * sum_yg
            logdet_v += math.log(1.0 + ng * gamma)

        beta = np.linalg.solve(xvx + 1e-10 * np.eye(p_dim), xvy)
        quad = 0.0
        for gi in group_indices:
            ng = len(gi)
            rg = y[gi] - X[gi] @ beta
            c_fac = gamma / (1.0 + ng * gamma)
            sum_rg = float(np.sum(rg))
            quad += float(np.dot(rg, rg)) - c_fac * (sum_rg ** 2)

        sigma2_e = max(quad / float(n_obs), 1e-12)
        nll = 0.5 * (n_obs * math.log(2.0 * math.pi * sigma2_e) + logdet_v + n_obs)
        cov_beta = sigma2_e * np.linalg.inv(xvx + 1e-10 * np.eye(p_dim))
        return nll, beta, cov_beta, sigma2_e, gamma * sigma2_e

    opt = optimize.minimize_scalar(
        lambda log_g: eval_profile(math.exp(log_g))[0],
        bounds=(-12.0, 6.0),
        method="bounded",
    )
    gamma_hat = math.exp(float(opt.x))
    nll, beta, cov_beta, sigma2_e, sigma2_u = eval_profile(gamma_hat)
    se = np.sqrt(np.maximum(np.diag(cov_beta), 1e-15))
    z_vals = beta / se
    pvals = 2.0 * stats.norm.sf(np.abs(z_vals))
    aic = 2.0 * (p_dim + 2) + 2.0 * nll

    return {
        "n_obs": int(n_obs),
        "n_groups": int(len(group_indices)),
        "converged": bool(opt.success),
        "aic": float(aic),
        "sigma_subject": float(math.sqrt(sigma2_u)),
        "sigma_resid": float(math.sqrt(sigma2_e)),
        "fixed_effects": {col_names[i]: float(beta[i]) for i in range(p_dim)},
        "pvalues": {col_names[i]: float(pvals[i]) for i in range(p_dim)},
        "mandatory_disclaimer": MANDATORY_DISCLAIMER,
    }


def channel_polarizer_ablation_table(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Summarize pass rate, contrast, R2, and t90 error by channel and polarizer/LED mode."""
    row_list = list(rows)
    if not row_list:
        return []
    sample = row_list[0]
    group_cols = [c for c in ("channel", "polarizer_mode", "led_mode") if c in sample]
    if not group_cols:
        group_cols = ["channel"]

    buckets: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
    for r in row_list:
        key = tuple(r[c] for c in group_cols)
        buckets[key].append(r)

    summary: List[Dict[str, Any]] = []
    for key in sorted(buckets.keys()):
        grp = buckets[key]
        t90_vals = [float(r["t90_optical_s"]) for r in grp if r.get("t90_optical_s") is not None]
        r2_vals = [float(r["r2"]) for r in grp if r.get("r2") is not None]
        cnt_vals = [float(r["contrast_counts"]) for r in grp if r.get("contrast_counts") is not None]

        entry: Dict[str, Any] = {col: key[i] for i, col in enumerate(group_cols)}
        entry["n_trials"] = len(t90_vals)
        entry["mean_t90_s"] = float(np.mean(t90_vals)) if t90_vals else None
        entry["std_t90_s"] = float(np.std(t90_vals, ddof=1)) if len(t90_vals) > 1 else 0.0
        entry["mean_r2"] = float(np.mean(r2_vals)) if r2_vals else None
        entry["mean_contrast"] = float(np.mean(cnt_vals)) if cnt_vals else None
        if "passed" in sample:
            entry["pass_rate"] = float(np.mean([1.0 if str(r["passed"]).lower() in ("1", "true") or r["passed"] is True else 0.0 for r in grp]))
        if "true_t90_s" in sample and t90_vals:
            rel_errs = [
                abs(float(r["t90_optical_s"]) - float(r["true_t90_s"])) / max(float(r["true_t90_s"]), 1e-6)
                for r in grp
                if r.get("t90_optical_s") is not None and r.get("true_t90_s") is not None
            ]
            entry["mean_rel_err"] = float(np.mean(rel_errs)) if rel_errs else None
        summary.append(entry)
    return summary
