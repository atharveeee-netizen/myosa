"""Independent Python/NumPy/SciPy reference DSP for FR-31 golden vector parity."""

from __future__ import annotations

import math
from typing import Any, Dict, List

import numpy as np
from scipy.optimize import least_squares

from .constants import ALGO_VERSION, CHANNELS, FLAG_LED_ON, LN10, MANDATORY_DISCLAIMER, QcrtConfig


def reject_optical_spikes_hampel3_ref(
    counts: np.ndarray,
    sigma_mult: float = 5.0,
    min_abs_thresh: float = 120.0,
) -> tuple[np.ndarray, int]:
    """Median-of-3 Hampel-style outlier filter on raw optical counts without smoothing."""
    out = counts.astype(np.float64).copy()
    n = len(out)
    if n < 3:
        return out, 0
    orig = out.copy()
    devs = np.abs(orig[1:-1] - 0.5 * (orig[:-2] + orig[2:]))
    med_dev = float(np.median(devs))
    sigma_est = med_dev * 1.2105396
    thresh = max(sigma_mult * sigma_est, min_abs_thresh)
    rejected = 0
    for i in range(1, n - 1):
        med3 = sorted((float(orig[i - 1]), float(orig[i]), float(orig[i + 1])))[1]
        if abs(float(orig[i]) - med3) > thresh:
            out[i] = med3
            rejected += 1
    return out, rejected


def normalize_recovery_ref(intensity: np.ndarray, i_base: float, i_rel: float) -> np.ndarray:
    denom = i_rel - i_base
    if abs(denom) < 1e-6:
        return np.zeros_like(intensity, dtype=np.float64)
    return (intensity.astype(np.float64) - i_base) / denom


def fit_exponential_ref(times_s: np.ndarray, norm_vals: np.ndarray) -> Dict[str, float]:
    if len(times_s) < 4:
        return {"amplitude": 1.0, "tau_s": 2.0, "t90_optical_s": 2.0 * LN10, "offset": 0.0, "r2": 0.0}

    tail_n = max(4, len(norm_vals) // 7)
    raw_c = float(np.mean(norm_vals[-tail_n:]))
    c0 = 0.0 if raw_c > 0.12 else float(np.clip(raw_c, -0.25, 0.25))

    mask = (times_s <= 0.75 * float(times_s[-1])) & ((norm_vals - c0) > 0.12)
    lam0, a0 = 0.5, 1.0
    if np.sum(mask) >= 4:
        slope, intercept = np.polyfit(times_s[mask], np.log(norm_vals[mask] - c0), 1)
        lam0 = float(np.clip(-slope, 0.08, 5.0))
        a0 = float(np.clip(np.exp(intercept), 0.3, 2.0))

    def residuals(p: np.ndarray) -> np.ndarray:
        return p[0] * np.exp(-p[1] * times_s) + p[2] - norm_vals

    res = least_squares(
        residuals,
        x0=np.array([a0, lam0, c0], dtype=np.float64),
        bounds=([0.1, 0.05, -0.5], [5.0, 10.0, 0.5]),
        method="trf",
        ftol=1e-9,
        xtol=1e-9,
    )
    a, lam, c = (float(res.x[0]), float(res.x[1]), float(res.x[2]))
    pred = a * np.exp(-lam * times_s) + c
    ss_res = float(np.sum((norm_vals - pred) ** 2))
    ss_tot = float(np.sum((norm_vals - np.mean(norm_vals)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-9 else 0.0
    tau = 1.0 / lam
    return {
        "amplitude": a,
        "tau_s": tau,
        "t90_optical_s": tau * LN10,
        "offset": c,
        "r2": r2,
    }


def model_free_t90_ref(times_s: np.ndarray, norm_vals: np.ndarray) -> float:
    n = len(norm_vals)
    if n < 5:
        return 0.0
    smoothed = np.empty(n, dtype=np.float64)
    for i in range(n):
        idx = np.clip(np.arange(i - 2, i + 3), 0, n - 1)
        smoothed[i] = float(np.mean(norm_vals[idx]))

    def cross(thresh: float) -> float:
        for i in range(1, n):
            if times_s[i] < 0.05:
                continue
            if smoothed[i - 1] > thresh >= smoothed[i]:
                if i + 1 < n and smoothed[i + 1] > thresh + 0.06:
                    continue
                denom = smoothed[i] - smoothed[i - 1]
                if abs(denom) < 1e-6:
                    return float(times_s[i])
                frac = float(np.clip((thresh - smoothed[i - 1]) / denom, 0.0, 1.0))
                return float(times_s[i - 1] + frac * (times_s[i] - times_s[i - 1]))
        return -1.0

    for thresh, scale in (
        (0.10, 1.0),
        (0.25, LN10 / math.log(4.0)),
        (math.exp(-1.0), LN10),
        (0.50, LN10 / math.log(2.0)),
    ):
        t_val = cross(thresh)
        if t_val > 0.0:
            return t_val * scale
    return 0.0


def evaluate_trial_reference(
    cfg: QcrtConfig,
    frames: List[Dict[str, Any]],
    windows: Dict[str, Any],
) -> Dict[str, Any]:
    t0_origin = frames[0]["timestamp_us"]
    frame_times = np.array([(f["timestamp_us"] - t0_origin) * 1e-6 for f in frames], dtype=np.float64)
    gauge_p = np.array([f["pressure_hpa"] - windows["ambient_pressure_hpa"] for f in frames], dtype=np.float64)

    dark_frames = [f for f in frames if (f["flags"] & FLAG_LED_ON) == 0]
    dark_mean = {
        ch: float(np.mean([f[ch.lower()] for f in dark_frames])) if dark_frames else 0.0
        for ch in CHANNELS
    }

    hold_s, hold_e = windows["hold_start"], windows["hold_end"]
    p_hold_mean = float(np.mean(gauge_p[hold_s:hold_e])) if hold_e > hold_s else 0.0
    rel_idx = windows["release_onset"]
    rec_e = windows["record_end"]

    coarse_idx = rel_idx
    for i in range(rel_idx, rec_e):
        if gauge_p[i] < 0.5 * p_hold_mean:
            coarse_idx = i
            break
    opt_c = np.array([max(0.0, f["c"] - dark_mean["C"]) for f in frames], dtype=np.float64)
    t0_idx = coarse_idx
    if coarse_idx + 2 < rec_e:
        drop0 = opt_c[coarse_idx] - opt_c[coarse_idx + 1]
        drop1 = opt_c[coarse_idx + 1] - opt_c[coarse_idx + 2]
        thresh = 0.015 * opt_c[coarse_idx]
        if drop0 <= thresh and drop1 > thresh:
            t0_idx = coarse_idx + 1
    t0_refined_s = float(frame_times[t0_idx])

    base_frames = [f for f in frames[windows["baseline_start"]:windows["baseline_end"]] if (f["flags"] & FLAG_LED_ON) != 0]
    hold_frames = frames[windows["hold_start"]:windows["hold_end"]]
    hold_forces = [cfg.hpa_to_force(float(gauge_p[i])) for i in range(windows["hold_start"], windows["hold_end"])]
    preload_hpa = float(np.mean([gauge_p[i] for i in range(windows["baseline_start"], windows["baseline_end"]) if (frames[i]["flags"] & FLAG_LED_ON) != 0])) if base_frames else 0.0
    max_press_hpa = float(np.max(gauge_p[windows["press_start"]:windows["hold_end"]])) if windows["hold_end"] > windows["press_start"] else 0.0
    mean_hold_f = float(np.mean(hold_forces)) if hold_forces else 0.0
    g1_ok = bool(base_frames and preload_hpa <= cfg.preload_max_hpa and hold_forces and cfg.force_min_n <= mean_hold_f <= cfg.force_max_n and max_press_hpa <= cfg.valve_limit_hpa)
    hold_dur = (float(frame_times[windows["hold_end"] - 1] - frame_times[windows["hold_start"]]) + 1.0 / cfg.optical_fs_hz) if len(hold_frames) > 1 else 0.0
    inband_frac = (sum(1 for x in hold_forces if cfg.force_min_n <= x <= cfg.force_max_n) / float(len(hold_forces))) if hold_forces else 0.0
    g2_ok = bool(hold_dur >= cfg.hold_duration_s - 0.15 and inband_frac >= 0.85)
    release_lag = float(frame_times[coarse_idx] - frame_times[rel_idx])
    g3_ok = bool(-0.05 <= release_lag <= cfg.release_max_lag_s)
    fs_eff = cfg.effective_full_scale()
    dark_limit = cfg.dark_max_frac * fs_eff
    g5_ok = bool(len(dark_frames) >= 2 and all(dark_mean[ch] <= dark_limit for ch in CHANNELS))

    press_hold_frames = [f for f in frames[windows["press_start"]:t0_idx] if (f["flags"] & FLAG_LED_ON) != 0]
    rec_indices = [i for i in range(t0_idx, rec_e) if (frames[i]["flags"] & FLAG_LED_ON) != 0]
    rec_times = np.array([frame_times[i] - t0_refined_s for i in rec_indices], dtype=np.float64)

    clip_thresh = cfg.clip_frac * fs_eff
    channels_out: Dict[str, Dict[str, Any]] = {}
    best_ch = None
    best_contrast = -1.0
    total_rejected_spikes = 0

    for ch in CHANNELS:
        key = ch.lower()
        ch_spikes = 0
        peak_raw = 0.0

        base_raw = np.array([f[key] for f in base_frames], dtype=np.float64)
        if cfg.enable_spike_rejection and len(base_raw) >= 3:
            base_raw, n_spk = reject_optical_spikes_hampel3_ref(base_raw)
            ch_spikes += n_spk
        if len(base_raw) > 0:
            peak_raw = max(peak_raw, float(np.max(base_raw)))
            base_corr = base_raw - dark_mean[ch]
            i_base = float(np.mean(base_corr))
            sigma_raw = float(np.std(base_corr, ddof=1)) if len(base_corr) > 1 else 2.0
            sigma_eff = max(sigma_raw, 2.0)
        else:
            i_base = 0.0
            sigma_eff = 2.0

        hold_raw = np.array([f[key] for f in press_hold_frames], dtype=np.float64)
        if cfg.enable_spike_rejection and len(hold_raw) >= 3:
            hold_raw, n_spk = reject_optical_spikes_hampel3_ref(hold_raw)
            ch_spikes += n_spk
        if len(hold_raw) > 0:
            peak_raw = max(peak_raw, float(np.max(hold_raw)))

        rec_raw = np.array([frames[i][key] for i in rec_indices], dtype=np.float64)
        if cfg.enable_spike_rejection and len(rec_raw) >= 3:
            rec_raw, n_spk = reject_optical_spikes_hampel3_ref(rec_raw)
            ch_spikes += n_spk
        if len(rec_raw) > 0:
            peak_raw = max(peak_raw, float(np.max(rec_raw)))
        rec_vals = rec_raw - dark_mean[ch]
        total_rejected_spikes += ch_spikes

        rel_samples = [rec_vals[j] for j in range(min(2, len(rec_vals))) if rec_times[j] <= 0.065]
        i_rel = float(np.mean(rel_samples)) if rel_samples else float(rec_vals[0])
        contrast = i_rel - i_base
        cnr = contrast / sigma_eff
        pass_g6 = 0.0 < peak_raw < clip_thresh
        if cfg.g7_mode == "cnr":
            pass_g7 = (contrast > 0.0) and (cnr >= cfg.g7_min_cnr)
        else:
            pass_g7 = contrast >= cfg.min_contrast_counts
        norm = normalize_recovery_ref(rec_vals, i_base, i_rel)
        fit = fit_exponential_ref(rec_times, norm)
        t90_int = model_free_t90_ref(rec_times, norm)
        rel_diff = abs(fit["t90_optical_s"] - t90_int) / t90_int if t90_int > 0.05 else 999.0
        pass_g8 = (fit["r2"] >= cfg.min_r2) and (t90_int > 0.05) and (rel_diff <= cfg.max_t90_rel_diff)
        passed = pass_g6 and pass_g7 and pass_g8
        if passed and contrast > best_contrast:
            best_contrast = contrast
            best_ch = ch
        channels_out[ch] = {
            "tau_s": fit["tau_s"],
            "t90_optical_s": fit["t90_optical_s"],
            "t90_interp_s": t90_int,
            "r2": fit["r2"],
            "contrast_counts": contrast,
            "cnr": cnr,
            "rejected_spikes": ch_spikes,
            "passed": passed,
        }

    passed_trial = bool(g1_ok and g2_ok and g3_ok and g5_ok and best_ch is not None)
    if passed_trial and best_ch is not None:
        pk_r2 = float(channels_out[best_ch]["r2"])
        is_good = (
            pk_r2 >= cfg.quality_good_min_r2
            and total_rejected_spikes <= cfg.quality_good_max_spikes
        )
        quality_label = "Good" if is_good else "Fair"
    else:
        quality_label = "Rejected"

    return {
        "algo_version": ALGO_VERSION,
        "passed": passed_trial,
        "quality_label": quality_label,
        "primary_channel": best_ch,
        "t0_s": t0_refined_s,
        "rejected_spike_count": total_rejected_spikes,
        "channels": channels_out,
        "mandatory_disclaimer": MANDATORY_DISCLAIMER,
    }
