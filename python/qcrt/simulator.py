"""Ground-truth qCRT simulator with MST 1-10 skin tones, noise, drift, and G1-G9 fault injectors (FR-30)."""

from __future__ import annotations

import math
from dataclasses import dataclass
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from .constants import (
    CHANNELS,
    FLAG_COLD_HANDS_VALID,
    FLAG_LED_ON,
    FLAG_MISSED_SAMPLE,
    FLAG_PRESSURE_FRESH,
    FLAG_SIMULATED,
    QcrtConfig,
)


@dataclass
class SimScenario:
    true_tau_s: float = 1.6
    mst_tone: int = 4  # Monk Skin Tone 1..10
    press_force_n: float = 4.2
    hold_duration_s: float = 5.0
    record_duration_s: float = 10.0
    ambient_pressure_hpa: float = 1013.25
    ambient_temp_c: float = 29.0
    thermal_drift_hpa_per_k: float = 3.4
    temp_rise_c: float = 0.25
    glare_leak_frac: float = 0.0
    tremor_accel_g: float = 0.008
    tremor_gyro_dps: float = 0.4
    shot_noise_scale: float = 0.25
    read_noise_counts: float = 2.0
    drift_ar_rho: float = 0.65
    drift_ar_sigma_frac: float = 0.0045
    led_mode: str = "WHITE"
    fault: Optional[str] = None  # None, G1..G9, MISSED_FRAME, VALVE_CLAMP, or + delimited compounds
    faults: Optional[Tuple[str, ...]] = None
    seed: int = 42


def _parse_fault_tokens(fault: Optional[str], faults: Optional[Tuple[str, ...]]) -> Set[str]:
    tokens: Set[str] = set()
    if fault:
        for tok in re.split(r"[+,|]", fault):
            cleaned = tok.strip().upper()
            if cleaned and cleaned != "NONE":
                tokens.add(cleaned)
    if faults:
        for tok in faults:
            cleaned = str(tok).strip().upper()
            if cleaned and cleaned != "NONE":
                tokens.add(cleaned)
    return tokens


def _skin_tone_optical_profile(mst_tone: int, led_mode: str) -> Tuple[Dict[str, float], Dict[str, float]]:
    """Model per-channel reflectance baseline and blanch contrast across MST 1..10 and LED mode.

    On lighter skin (MST 1..6), broadband Clear (C) dominates contrast; on mid-dark skin (MST 7..9),
    epidermal melanin strongly attenuates short/broadband flux so Green (G) leads; on very dark skin
    (MST 10), Red (R) retains higher deep dermal blanch contrast than attenuated C/B/G (Finding F2).
    """
    tone_clamped = max(1, min(10, int(mst_tone)))
    melanin_factor = (tone_clamped - 1) / 9.0
    base = {
        "R": 2500.0 * (1.0 - 0.22 * melanin_factor),
        "G": 2900.0 * (1.0 - 0.44 * melanin_factor),
        "B": 1900.0 * (1.0 - 0.68 * melanin_factor),
        "C": 4800.0 * (1.0 - 0.52 * melanin_factor),
    }
    blanch = {
        "R": 1120.0 * (1.0 - 0.08 * melanin_factor),
        "G": 1480.0 * (1.0 - 0.34 * melanin_factor),
        "B": 620.0 * (1.0 - 0.68 * melanin_factor),
        "C": 2100.0 * (1.0 - 0.72 * (melanin_factor ** 1.15)),
    }
    if led_mode == "GREEN_525NM":
        # Finding F3: 525 nm green LED starves R and B channels
        base["R"] *= 0.08
        blanch["R"] *= 0.06
        base["B"] *= 0.10
        blanch["B"] *= 0.08
        base["C"] *= 0.65
        blanch["C"] *= 0.68
    elif led_mode == "OFF":
        for ch in CHANNELS:
            base[ch] = 0.0
            blanch[ch] = 0.0
    return base, blanch


def simulate_trial(
    scenario: SimScenario,
    cfg: Optional[QcrtConfig] = None,
) -> Dict[str, Any]:
    cfg = cfg or QcrtConfig()
    rng = np.random.default_rng(scenario.seed)
    fs = cfg.optical_fs_hz
    dt_s = 1.0 / fs
    dt_us = int(round(1_000_000.0 / fs))

    fault_tokens = _parse_fault_tokens(scenario.fault, scenario.faults)
    eff_mst = scenario.mst_tone
    if "LOW_CONTRAST_MST9_10" in fault_tokens and eff_mst < 9:
        eff_mst = 9
    base_opt, blanch_opt = _skin_tone_optical_profile(eff_mst, scenario.led_mode)
    dark_counts = {"R": 18.0, "G": 22.0, "B": 15.0, "C": 36.0}

    press_force_n = scenario.press_force_n
    hold_s = scenario.hold_duration_s
    preload_hpa = 1.5
    release_frames = 1
    post_rel_hpa = 1.5
    tilt_deg = 2.0
    glare_leak_frac = scenario.glare_leak_frac

    if "G1" in fault_tokens:
        press_force_n = 1.4  # loose press below 3.0 N
    if "VALVE_CLAMP" in fault_tokens:
        press_force_n = 6.5  # exceeds +80 hPa relief valve
    if "G2" in fault_tokens:
        hold_s = max(1.5, cfg.hold_duration_s - 2.5)
    if "G3" in fault_tokens or "SLOW_RELEASE_05S" in fault_tokens or "SLOW_RELEASE" in fault_tokens:
        release_frames = 20  # >= 0.50 s slow release at 36 Hz (> 0.30 s gate)
    if "G5" in fault_tokens:
        dark_counts = {"R": 900.0, "G": 1100.0, "B": 850.0, "C": 1800.0}
    if "G7" in fault_tokens:
        blanch_opt = {ch: 30.0 for ch in CHANNELS}
    if "LOW_CONTRAST_MST9_10" in fault_tokens or "LOW_CONTRAST" in fault_tokens:
        blanch_opt = {ch: blanch_opt[ch] * 0.08 for ch in CHANNELS}
        glare_leak_frac = max(glare_leak_frac, 0.12)

    pre_dark_n = cfg.dark_frame_count
    base_led_n = int(round(2.0 * fs))
    press_n = 6
    hold_n = int(round(hold_s * fs))
    slow_release_active = (
        "G3" in fault_tokens or "SLOW_RELEASE_05S" in fault_tokens or "SLOW_RELEASE" in fault_tokens
    )
    if not slow_release_active:
        release_frames = 1  # single partial-release frame > 0.5*P_hold before record_start drops < 0.5*P_hold
    rec_n = int(round(scenario.record_duration_s * fs))
    post_dark_n = cfg.dark_frame_count

    # Correlated AR(1) optical drift per channel (Finding F5)
    ar_state = np.zeros(4, dtype=np.float64)

    frames: List[Dict[str, Any]] = []
    cur_ts_us = 0
    seq = 0

    def append_frame(
        gauge_hpa: float,
        led_on: bool,
        blanch_frac: float,
        temp_c: float,
        force_motion: bool = False,
        missed: bool = False,
        cold_valid: bool = False,
        spike_offset: float = 0.0,
    ) -> None:
        nonlocal cur_ts_us, seq, ar_state
        p_abs = scenario.ambient_pressure_hpa + min(gauge_hpa, 80.0)  # +80 hPa relief valve clamp

        if ("G4" in fault_tokens and force_motion) or ("HIGH_FREQ_TREMOR" in fault_tokens):
            freq_scale = 2.45 if "HIGH_FREQ_TREMOR" in fault_tokens else 1.3
            amp_g = 0.22 if "HIGH_FREQ_TREMOR" in fault_tokens else 0.32
            gyro_dps = 24.0 if "HIGH_FREQ_TREMOR" in fault_tokens else 28.0
            ax = float(amp_g * math.sin(seq * freq_scale) + rng.normal(0.0, 0.03))
            ay = float(amp_g * 0.85 * math.cos(seq * freq_scale * 0.9) + rng.normal(0.0, 0.03))
            az = 0.94
            gx = float(gyro_dps * math.sin(seq * freq_scale))
            gy = float(gyro_dps * 0.8 * math.cos(seq * 1.15))
            gz = 6.0
        else:
            tilt_rad = math.radians(tilt_deg)
            ax = float(math.sin(tilt_rad) + rng.normal(0.0, scenario.tremor_accel_g))
            ay = float(rng.normal(0.0, scenario.tremor_accel_g))
            az = float(math.cos(tilt_rad) + rng.normal(0.0, scenario.tremor_accel_g * 0.5))
            gx = float(rng.normal(0.0, scenario.tremor_gyro_dps))
            gy = float(rng.normal(0.0, scenario.tremor_gyro_dps))
            gz = float(rng.normal(0.0, scenario.tremor_gyro_dps * 0.5))

        rgbc_vals: Dict[str, int] = {}
        for idx, ch in enumerate(CHANNELS):
            if not led_on or scenario.led_mode == "OFF":
                mean_cnt = dark_counts[ch]
                noise = rng.normal(0.0, scenario.read_noise_counts)
                cnt = mean_cnt + noise
            else:
                # Superficial glare leakage adds unmodulated DC flux and slightly damps dermal modulation
                glare = glare_leak_frac * 3500.0
                mod_scale = max(0.25, 1.0 - 0.45 * glare_leak_frac)
                signal = dark_counts[ch] + base_opt[ch] + (blanch_frac * blanch_opt[ch] * mod_scale) + glare
                sigma_ar = scenario.drift_ar_sigma_frac * max(blanch_opt[ch], 50.0)
                ar_state[idx] = scenario.drift_ar_rho * ar_state[idx] + rng.normal(0.0, sigma_ar)
                shot_std = scenario.shot_noise_scale * math.sqrt(max(signal, 1.0))
                glare_jitter = glare_leak_frac * 95.0
                cnt = signal + ar_state[idx] + rng.normal(0.0, shot_std + scenario.read_noise_counts + glare_jitter)
                if "G6" in fault_tokens:
                    cnt = 8800.0  # saturates >= 80% of 9225 FS
                elif "MID_RANGE_CLIPPING" in fault_tokens and blanch_frac >= 0.45:
                    cnt = max(cnt, 0.88 * cfg.effective_full_scale())
                if spike_offset != 0.0:
                    cnt += spike_offset
            rgbc_vals[ch.lower()] = int(np.clip(round(cnt), 0, 65535))

        flags = FLAG_PRESSURE_FRESH | FLAG_SIMULATED
        if led_on and scenario.led_mode != "OFF":
            flags |= FLAG_LED_ON
        if missed:
            flags |= FLAG_MISSED_SAMPLE
        if cold_valid or cfg.enable_g9_cold_hands or ("G9" in fault_tokens):
            flags |= FLAG_COLD_HANDS_VALID

        frames.append({
            "seq_no": seq,
            "timestamp_us": cur_ts_us,
            "pressure_hpa": float(p_abs),
            "temp_c": float(temp_c),
            "r": rgbc_vals["r"],
            "g": rgbc_vals["g"],
            "b": rgbc_vals["b"],
            "c": rgbc_vals["c"],
            "accel_g": [ax, ay, az],
            "gyro_dps": [gx, gy, gz],
            "flags": int(flags),
        })
        seq += 1
        step_us = dt_us * 2 if missed else dt_us
        cur_ts_us += step_us

    baseline_start = 0
    for _ in range(pre_dark_n):
        append_frame(preload_hpa, led_on=False, blanch_frac=0.0, temp_c=scenario.ambient_temp_c)
    for _ in range(base_led_n):
        t_c = 22.0 if "G9" in fault_tokens else scenario.ambient_temp_c
        append_frame(preload_hpa, led_on=True, blanch_frac=0.0, temp_c=t_c)
    baseline_end = len(frames)

    press_start = len(frames)
    target_hpa = cfg.force_to_hpa(press_force_n)
    for i in range(press_n):
        frac = float(i + 1) / float(press_n)
        append_frame(frac * target_hpa, led_on=True, blanch_frac=0.04 * frac, temp_c=scenario.ambient_temp_c)

    hold_start = len(frames)
    for i in range(hold_n):
        t_h = i * dt_s
        drift_p = scenario.thermal_drift_hpa_per_k * scenario.temp_rise_c * (t_h / max(hold_s, 1.0))
        tremor_p = float(rng.normal(0.0, 0.8))
        b_frac = 1.0 - math.exp(-t_h / 0.8)
        append_frame(
            target_hpa + drift_p + tremor_p,
            led_on=True,
            blanch_frac=b_frac,
            temp_c=scenario.ambient_temp_c + scenario.temp_rise_c * (t_h / max(hold_s, 1.0)),
        )
    hold_end = len(frames)

    release_onset = len(frames)
    for i in range(release_frames):
        if slow_release_active:
            # Slow release: stays above 0.5 * P_hold for >= 0.50 s before dropping
            frac_drop = 0.95 - 0.35 * (float(i) / max(1, release_frames - 4))
            p_now = max(post_rel_hpa, target_hpa * (0.25 if i >= release_frames - 2 else frac_drop))
        else:
            p_now = max(post_rel_hpa, target_hpa * 0.72)
        append_frame(p_now, led_on=True, blanch_frac=1.0, temp_c=scenario.ambient_temp_c + scenario.temp_rise_c)

    record_start = len(frames)
    t_rec_elapsed = 0.0
    for i in range(rec_n):
        is_missed = (
            ("MISSED_FRAME" in fault_tokens and i in (25, 110))
            or ("MISSED_BURST_3" in fault_tokens and i in (30, 31, 32))
        )
        if "G8" in fault_tokens:
            # Corrupted oscillatory non-exponential trace
            b_frac = 0.55 + 0.45 * math.sin(t_rec_elapsed * 4.5)
        else:
            b_frac = math.exp(-t_rec_elapsed / scenario.true_tau_s)
        t_c = 22.0 if "G9" in fault_tokens else (scenario.ambient_temp_c + scenario.temp_rise_c)
        spike_val = 0.0
        if "OPTICAL_SPIKE" in fault_tokens and i in (18, 46, 88, 132, 185, 240):
            spike_val = 2600.0 if i in (18, 88, 185) else -1900.0
        append_frame(
            post_rel_hpa,
            led_on=True,
            blanch_frac=b_frac,
            temp_c=t_c,
            force_motion=(20 <= i <= 140),
            missed=is_missed,
            spike_offset=spike_val,
        )
        t_rec_elapsed += dt_s * (2.0 if is_missed else 1.0)

    for _ in range(post_dark_n):
        append_frame(post_rel_hpa, led_on=False, blanch_frac=0.0, temp_c=scenario.ambient_temp_c)
    record_end = len(frames)

    windows = {
        "baseline_start": baseline_start,
        "baseline_end": baseline_end,
        "press_start": press_start,
        "hold_start": hold_start,
        "hold_end": hold_end,
        "release_onset": release_onset,
        "record_start": record_start,
        "record_end": record_end,
        "ambient_pressure_hpa": scenario.ambient_pressure_hpa,
    }
    return {
        "scenario": scenario,
        "frames": frames,
        "windows": windows,
        "true_t90_s": scenario.true_tau_s * math.log(10.0),
    }
