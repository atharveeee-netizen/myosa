#include "qcrt/gates.hpp"
#include "qcrt/dsp.hpp"
#include "qcrt/bootstrap.hpp"
#include <cmath>
#include <cstring>
#include <algorithm>

namespace qcrt {

namespace {
constexpr float RAD_TO_DEG = 57.2957795f;

inline float frame_time_s(const SensorFrame* frames, size_t idx, uint64_t t_origin_us) {
    return static_cast<float>(frames[idx].timestamp_us - t_origin_us) * 1e-6f;
}

inline float calc_gauge_p_hpa(const SensorFrame* frames, size_t idx, float ambient_pressure_hpa) {
    return frames[idx].pressure_hpa - ambient_pressure_hpa;
}

struct EvalWorkspace {
    float rec_times_s[MAX_RECORD_SAMPLES];
    float rec_intensity[MAX_RECORD_SAMPLES];
    float rec_norm[MAX_RECORD_SAMPLES];
    uint16_t tilt_x100[MAX_TRIAL_FRAMES];
    BootstrapWorkspace boot_ws;
};

EvalWorkspace& get_eval_workspace() {
    static EvalWorkspace ws{};
    return ws;
}

inline float clamp_unit(float x) {
    if (x > 1.0f) return 1.0f;
    if (x < -1.0f) return -1.0f;
    return x;
}

size_t extract_rec_intensity(
    const SensorFrame* frames,
    size_t t0_idx,
    size_t rec_e,
    size_t ch_idx,
    float dark_mean_k,
    bool enable_spike_rejection,
    float* rec_intensity,
    float* scratch_med,
    float* scratch_dev,
    uint32_t& out_spikes,
    float& out_peak_raw
) {
    size_t r_idx = 0;
    for (size_t i = t0_idx; i < rec_e && r_idx < MAX_RECORD_SAMPLES; ++i) {
        if ((frames[i].flags & FLAG_LED_ON) == 0u) continue;
        rec_intensity[r_idx++] = static_cast<float>(frames[i].rgbc[ch_idx]);
    }
    if (enable_spike_rejection && r_idx >= 3) {
        out_spikes += reject_optical_spikes_hampel3(rec_intensity, r_idx, scratch_med, scratch_dev);
    }
    for (size_t i = 0; i < r_idx; ++i) {
        if (rec_intensity[i] > out_peak_raw) out_peak_raw = rec_intensity[i];
        rec_intensity[i] -= dark_mean_k;
    }
    return r_idx;
}
}  // namespace

void evaluate_trial(
    uint32_t trial_id,
    const Config& cfg,
    const SensorFrame* frames,
    size_t frame_count,
    const TrialWindowIndices& win,
    TrialResult& out_result
) {
    std::memset(&out_result, 0, sizeof(TrialResult));
    out_result.trial_id = trial_id;
    out_result.config_hash = compute_config_hash(cfg);
    const size_t algo_len = std::strlen(ALGO_VERSION);
    const size_t copy_len = (algo_len < sizeof(out_result.algo_version) - 1)
        ? algo_len
        : (sizeof(out_result.algo_version) - 1);
    std::memcpy(out_result.algo_version, ALGO_VERSION, copy_len);
    out_result.algo_version[copy_len] = '\0';
    out_result.ci_method = cfg.ci_method;
    out_result.primary_channel = ChannelId::NONE;
    out_result.sample_count = static_cast<uint32_t>(frame_count);

    if (!frames || frame_count < 16 || frame_count > MAX_TRIAL_FRAMES) {
        out_result.failed_gate_mask = GATE_G1_PRESS | GATE_G5_DARK;
        out_result.primary_failed_gate = first_failed_gate(out_result.failed_gate_mask);
        return;
    }

    EvalWorkspace& ws = get_eval_workspace();
    const uint64_t t_origin_us = frames[0].timestamp_us;
    uint32_t missed = 0;

    for (size_t i = 0; i < frame_count; ++i) {
        if ((frames[i].flags & FLAG_MISSED_SAMPLE) != 0u) {
            ++missed;
        }
    }
    out_result.missed_samples = missed;

    // ── Gate G5: LED-off dark frames & subtraction (FR-05) ───────────────────
    double dark_sum[NUM_CHANNELS] = {0.0, 0.0, 0.0, 0.0};
    size_t dark_count = 0;
    for (size_t i = 0; i < frame_count; ++i) {
        if ((frames[i].flags & FLAG_LED_ON) == 0u) {
            for (size_t k = 0; k < NUM_CHANNELS; ++k) {
                dark_sum[k] += static_cast<double>(frames[i].rgbc[k]);
            }
            ++dark_count;
        }
    }
    float dark_mean[NUM_CHANNELS] = {0.0f, 0.0f, 0.0f, 0.0f};
    const float fs_eff = cfg.effective_full_scale();
    const float dark_limit = cfg.dark_max_frac * fs_eff;
    bool g5_ok = (dark_count >= 2);
    if (dark_count > 0) {
        for (size_t k = 0; k < NUM_CHANNELS; ++k) {
            dark_mean[k] = static_cast<float>(dark_sum[k] / static_cast<double>(dark_count));
            out_result.channels[k].i_dark = dark_mean[k];
            if (dark_mean[k] > dark_limit) {
                g5_ok = false;
            }
        }
    }
    if (!g5_ok) {
        out_result.failed_gate_mask |= GATE_G5_DARK;
    }

    // Dark-corrected Clear intensity for the release inflection is evaluated on demand in [rel_s, rec_e).

    // Clamp window bounds safely
    const size_t base_s = std::min(win.baseline_start, frame_count);
    const size_t base_e = std::min(win.baseline_end, frame_count);
    const size_t press_s = std::min(win.press_start, frame_count);
    const size_t hold_s = std::min(win.hold_start, frame_count);
    const size_t hold_e = std::min(win.hold_end, frame_count);
    const size_t rel_s = std::min(win.release_onset, frame_count);
    const size_t rec_e = std::min(win.record_end, frame_count);

    // ── Gate G1: Preload & Press Force Band (FR-03, F4, F6) ──────────────────
    double preload_sum = 0.0;
    size_t preload_cnt = 0;
    for (size_t i = base_s; i < base_e; ++i) {
        if ((frames[i].flags & FLAG_LED_ON) != 0u) {
            preload_sum += static_cast<double>(calc_gauge_p_hpa(frames, i, win.ambient_pressure_hpa));
            ++preload_cnt;
        }
    }
    const float preload_mean_hpa = (preload_cnt > 0) ? static_cast<float>(preload_sum / static_cast<double>(preload_cnt)) : 0.0f;

    float max_press_hpa = 0.0f;
    for (size_t i = press_s; i < hold_e; ++i) {
        if (calc_gauge_p_hpa(frames, i, win.ambient_pressure_hpa) > max_press_hpa) {
            max_press_hpa = calc_gauge_p_hpa(frames, i, win.ambient_pressure_hpa);
        }
    }

    double hold_force_sum = 0.0;
    size_t hold_cnt = 0;
    size_t hold_inband = 0;
    for (size_t i = hold_s; i < hold_e; ++i) {
        const float f_n = cfg.hpa_to_force(calc_gauge_p_hpa(frames, i, win.ambient_pressure_hpa));
        hold_force_sum += static_cast<double>(f_n);
        ++hold_cnt;
        if (f_n >= cfg.force_min_n && f_n <= cfg.force_max_n) {
            ++hold_inband;
        }
    }
    const float mean_hold_f = (hold_cnt > 0) ? static_cast<float>(hold_force_sum / static_cast<double>(hold_cnt)) : 0.0f;
    out_result.mean_hold_force_n = mean_hold_f;

    const bool g1_ok =
        (preload_cnt > 0) &&
        (preload_mean_hpa <= cfg.preload_max_hpa) &&
        (hold_cnt > 0) &&
        (mean_hold_f >= cfg.force_min_n) &&
        (mean_hold_f <= cfg.force_max_n) &&
        (max_press_hpa <= cfg.valve_limit_hpa);
    if (!g1_ok) {
        out_result.failed_gate_mask |= GATE_G1_PRESS;
    }

    // ── Gate G2: Hold Completeness (FR-03) ───────────────────────────────────
    float hold_dur = 0.0f;
    if (hold_e > hold_s + 1) {
        hold_dur = (frame_time_s(frames, hold_e - 1, t_origin_us) - frame_time_s(frames, hold_s, t_origin_us)) + (1.0f / cfg.optical_fs_hz);
    }
    out_result.hold_duration_s = hold_dur;
    const float inband_frac = (hold_cnt > 0) ? (static_cast<float>(hold_inband) / static_cast<float>(hold_cnt)) : 0.0f;
    const bool g2_ok = (hold_dur >= cfg.hold_duration_s - 0.15f) && (inband_frac >= cfg.hold_min_inband_frac);
    if (!g2_ok) {
        out_result.failed_gate_mask |= GATE_G2_HOLD;
    }

    // ── Gate G3: Release Detection & Post-Release Contact (FR-04, Eq. 2, F6) ─
    double p_hold_sum = 0.0;
    for (size_t i = hold_s; i < hold_e; ++i) p_hold_sum += static_cast<double>(calc_gauge_p_hpa(frames, i, win.ambient_pressure_hpa));
    const float p_hold_mean = (hold_cnt > 0) ? static_cast<float>(p_hold_sum / static_cast<double>(hold_cnt)) : 0.0f;

    float t0_coarse_s = 0.0f;
    float t0_refined_s = 0.0f;
    size_t t0_idx = (win.record_start < rec_e) ? win.record_start : rel_s;
    constexpr size_t kRelWindowMax = 128;
    float rel_t[kRelWindowMax];
    float rel_p[kRelWindowMax];
    float rel_c[kRelWindowMax];
    const size_t rel_end = (rel_s < rec_e)
        ? (((rec_e - rel_s) < kRelWindowMax) ? rec_e : (rel_s + kRelWindowMax))
        : rel_s;
    const size_t rel_len = (rel_end > rel_s) ? (rel_end - rel_s) : 0;
    for (size_t k = 0; k < rel_len; ++k) {
        const size_t idx = rel_s + k;
        rel_t[k] = frame_time_s(frames, idx, t_origin_us);
        rel_p[k] = calc_gauge_p_hpa(frames, idx, win.ambient_pressure_hpa);
        const float c_corr = static_cast<float>(frames[idx].rgbc[3]) - dark_mean[3];
        rel_c[k] = (c_corr > 0.0f) ? c_corr : 0.0f;
    }
    if (rel_len > 0) {
        size_t local_t0_idx = 0;
        detect_release_instant(
            rel_t, rel_p, rel_c,
            rel_len, 0, p_hold_mean,
            t0_coarse_s, t0_refined_s, local_t0_idx
        );
        t0_idx = rel_s + local_t0_idx;
    } else {
        t0_idx = (rel_s < frame_count) ? rel_s : (frame_count > 0 ? frame_count - 1 : 0);
        t0_coarse_s = (t0_idx < frame_count) ? frame_time_s(frames, t0_idx, t_origin_us) : 0.0f;
        t0_refined_s = t0_coarse_s;
    }
    const float t_rel_s = (rel_s < frame_count) ? frame_time_s(frames, rel_s, t_origin_us) : t0_coarse_s;
    out_result.t0_coarse_s = t0_coarse_s;
    out_result.t0_s = t0_refined_s;
    out_result.release_lag_s = t0_coarse_s - t_rel_s;

    // Post-release pressure stays near preload (0.3 s to 1.5 s after t0)
    double post_p_sum = 0.0;
    size_t post_p_cnt = 0;
    for (size_t i = t0_idx; i < rec_e; ++i) {
        const float dt = frame_time_s(frames, i, t_origin_us) - t0_refined_s;
        if (dt >= 0.30f && dt <= 1.50f) {
            post_p_sum += static_cast<double>(calc_gauge_p_hpa(frames, i, win.ambient_pressure_hpa));
            ++post_p_cnt;
        }
    }
    const float post_p_mean = (post_p_cnt > 0) ? static_cast<float>(post_p_sum / static_cast<double>(post_p_cnt)) : 0.0f;
    const bool g3_ok =
        (out_result.release_lag_s <= cfg.release_max_lag_s) &&
        (out_result.release_lag_s >= -0.05f) &&
        (post_p_cnt > 0) &&
        (post_p_mean <= cfg.post_release_max_hpa) &&
        (post_p_mean >= -5.0f);
    if (!g3_ok) {
        out_result.failed_gate_mask |= GATE_G3_RELEASE;
    }

    // ── Gate G4: Motion Energy & Level Tilt ──────────────────────────────────
    double ax_sum = 0.0, ay_sum = 0.0, az_sum = 0.0;
    size_t motion_cnt = 0;
    for (size_t i = base_s; i < rec_e; ++i) {
        if ((frames[i].flags & FLAG_LED_ON) == 0u) continue;
        // Exclude intentional release transient window
        if (frame_time_s(frames, i, t_origin_us) >= t_rel_s - 0.12f && frame_time_s(frames, i, t_origin_us) <= t0_refined_s + 0.18f) continue;
        ax_sum += frames[i].accel_g[0];
        ay_sum += frames[i].accel_g[1];
        az_sum += frames[i].accel_g[2];
        const float amag = std::sqrt(
            frames[i].accel_g[0] * frames[i].accel_g[0] +
            frames[i].accel_g[1] * frames[i].accel_g[1] +
            frames[i].accel_g[2] * frames[i].accel_g[2]
        );
        const float cos_t = (amag > 1e-4f) ? clamp_unit(std::fabs(frames[i].accel_g[2]) / amag) : 1.0f;
        const float tilt_scaled = std::acos(cos_t) * RAD_TO_DEG * 100.0f;
        ws.tilt_x100[motion_cnt++] = static_cast<uint16_t>((tilt_scaled >= 65535.0f) ? 65535.0f : ((tilt_scaled <= 0.0f) ? 0.0f : tilt_scaled));
    }
    bool g4_ok = (motion_cnt > 4);
    if (motion_cnt > 4) {
        const float ax_mean = static_cast<float>(ax_sum / static_cast<double>(motion_cnt));
        const float ay_mean = static_cast<float>(ay_sum / static_cast<double>(motion_cnt));
        const float az_mean = static_cast<float>(az_sum / static_cast<double>(motion_cnt));
        double acc_var = 0.0;
        double gyro_sq = 0.0;
        for (size_t i = base_s; i < rec_e; ++i) {
            if ((frames[i].flags & FLAG_LED_ON) == 0u) continue;
            if (frame_time_s(frames, i, t_origin_us) >= t_rel_s - 0.12f && frame_time_s(frames, i, t_origin_us) <= t0_refined_s + 0.18f) continue;
            const float dx = frames[i].accel_g[0] - ax_mean;
            const float dy = frames[i].accel_g[1] - ay_mean;
            const float dz = frames[i].accel_g[2] - az_mean;
            acc_var += static_cast<double>(dx * dx + dy * dy + dz * dz);
            gyro_sq += static_cast<double>(
                frames[i].gyro_dps[0] * frames[i].gyro_dps[0] +
                frames[i].gyro_dps[1] * frames[i].gyro_dps[1] +
                frames[i].gyro_dps[2] * frames[i].gyro_dps[2]
            );
        }
        const float accel_rms = std::sqrt(static_cast<float>(acc_var / static_cast<double>(motion_cnt)));
        const float gyro_rms = std::sqrt(static_cast<float>(gyro_sq / static_cast<double>(motion_cnt)));
        std::sort(ws.tilt_x100, ws.tilt_x100 + motion_cnt);
        const float median_tilt = static_cast<float>(ws.tilt_x100[motion_cnt / 2]) * 0.01f;
        if (accel_rms > cfg.accel_rms_max_g || gyro_rms > cfg.gyro_rms_max_dps || median_tilt > cfg.level_tilt_max_deg) {
            g4_ok = false;
        }
    }
    if (!g4_ok) {
        out_result.failed_gate_mask |= GATE_G4_MOTION;
    }

    // ── Gate G9: Optional Cold-Hands Check (off by default) ──────────────────
    if (cfg.enable_g9_cold_hands) {
        double temp_sum = 0.0;
        size_t temp_cnt = 0;
        for (size_t i = base_s; i < rec_e; ++i) {
            if ((frames[i].flags & FLAG_COLD_HANDS_VALID) != 0u) {
                temp_sum += static_cast<double>(frames[i].temp_c);
                ++temp_cnt;
            }
        }
        if (temp_cnt > 0) {
            const float mean_t = static_cast<float>(temp_sum / static_cast<double>(temp_cnt));
            if (mean_t < cfg.cold_hands_min_c) {
                out_result.failed_gate_mask |= GATE_G9_COLD_HANDS;
            }
        }
    }

    // ── Per-Channel DSP + Gates G6, G7, G8 + Bootstrap CI ────────────────────
    size_t rec_cnt = 0;
    for (size_t i = t0_idx; i < rec_e && rec_cnt < MAX_RECORD_SAMPLES; ++i) {
        if ((frames[i].flags & FLAG_LED_ON) == 0u) continue;
        ws.rec_times_s[rec_cnt++] = frame_time_s(frames, i, t_origin_us) - t0_refined_s;
    }

    const float clip_thresh = cfg.clip_frac * fs_eff;
    size_t g6_pass_cnt = 0;
    size_t g7_pass_cnt = 0;
    size_t g8_pass_cnt = 0;
    ChannelId best_ch = ChannelId::NONE;
    float best_contrast = -1.0f;

    for (size_t k = 0; k < NUM_CHANNELS; ++k) {
        ChannelFitResult& ch = out_result.channels[k];
        uint32_t ch_spikes = 0u;
        float peak_raw = 0.0f;

        // Baseline raw LED-on segment + optional Hampel-3 outlier rejection before dark subtraction
        size_t base_cnt = 0;
        for (size_t i = base_s; i < base_e && base_cnt < MAX_RECORD_SAMPLES; ++i) {
            if ((frames[i].flags & FLAG_LED_ON) != 0u) {
                ws.rec_intensity[base_cnt++] = static_cast<float>(frames[i].rgbc[k]);
            }
        }
        if (cfg.enable_spike_rejection && base_cnt >= 3) {
            ch_spikes += reject_optical_spikes_hampel3(
                ws.rec_intensity, base_cnt, ws.rec_norm, ws.boot_ws.residuals
            );
        }
        double base_sum = 0.0;
        for (size_t i = 0; i < base_cnt; ++i) {
            if (ws.rec_intensity[i] > peak_raw) peak_raw = ws.rec_intensity[i];
            base_sum += static_cast<double>(ws.rec_intensity[i] - dark_mean[k]);
        }
        ch.i_base = (base_cnt > 0) ? static_cast<float>(base_sum / static_cast<double>(base_cnt)) : 0.0f;
        double var_sum = 0.0;
        for (size_t i = 0; i < base_cnt; ++i) {
            const double d = static_cast<double>(ws.rec_intensity[i] - dark_mean[k]) - static_cast<double>(ch.i_base);
            var_sum += d * d;
        }
        const float sigma_raw = (base_cnt > 1)
            ? static_cast<float>(std::sqrt(var_sum / static_cast<double>(base_cnt - 1)))
            : 2.0f;
        const float sigma_eff = (sigma_raw > 2.0f) ? sigma_raw : 2.0f;

        // Press/hold raw LED-on segment peak check (with optional spike rejection)
        size_t hold_raw_cnt = 0;
        for (size_t i = press_s; i < t0_idx && hold_raw_cnt < MAX_RECORD_SAMPLES; ++i) {
            if ((frames[i].flags & FLAG_LED_ON) != 0u) {
                ws.rec_intensity[hold_raw_cnt++] = static_cast<float>(frames[i].rgbc[k]);
            }
        }
        if (cfg.enable_spike_rejection && hold_raw_cnt >= 3) {
            ch_spikes += reject_optical_spikes_hampel3(
                ws.rec_intensity, hold_raw_cnt, ws.rec_norm, ws.boot_ws.residuals
            );
        }
        for (size_t i = 0; i < hold_raw_cnt; ++i) {
            if (ws.rec_intensity[i] > peak_raw) peak_raw = ws.rec_intensity[i];
        }

        // Recovery raw LED-on counts + optional spike rejection before normalization
        const size_t r_idx = extract_rec_intensity(
            frames,
            t0_idx,
            rec_e,
            k,
            dark_mean[k],
            cfg.enable_spike_rejection,
            ws.rec_intensity,
            ws.rec_norm,
            ws.boot_ws.residuals,
            ch_spikes,
            peak_raw
        );
        ch.rejected_spikes = ch_spikes;
        out_result.rejected_spike_count += ch_spikes;
        ch.peak_counts = peak_raw;
        ch.pass_g6 = (peak_raw > 0.0f) && (peak_raw < clip_thresh);

        // Release value: mean of first up to 2 frames within [0, 0.065 s]
        double rel_sum = 0.0;
        size_t rel_cnt = 0;
        for (size_t i = 0; i < r_idx && i < 2; ++i) {
            if (ws.rec_times_s[i] <= 0.065f) {
                rel_sum += static_cast<double>(ws.rec_intensity[i]);
                ++rel_cnt;
            }
        }
        if (rel_cnt == 0 && r_idx > 0) {
            rel_sum = static_cast<double>(ws.rec_intensity[0]);
            rel_cnt = 1;
        }
        ch.i_rel = (rel_cnt > 0) ? static_cast<float>(rel_sum / static_cast<double>(rel_cnt)) : 0.0f;
        ch.contrast_counts = ch.i_rel - ch.i_base;
        ch.cnr = ch.contrast_counts / sigma_eff;
        if (cfg.g7_mode == G7Mode::CNR) {
            ch.pass_g7 = (ch.contrast_counts > 0.0f) && (ch.cnr >= cfg.g7_min_cnr);
        } else {
            ch.pass_g7 = (ch.contrast_counts >= cfg.min_contrast_counts);
        }

        if (r_idx >= 6 && std::fabs(ch.contrast_counts) > 1.0f) {
            normalize_recovery(ws.rec_intensity, r_idx, ch.i_base, ch.i_rel, ws.rec_norm);
            float a0 = 1.0f, lam0 = 0.5f, c0 = 0.0f;
            init_exponential_params(ws.rec_times_s, ws.rec_norm, r_idx, a0, lam0, c0);
            const ExpFitParams fit = fit_exponential_gn(ws.rec_times_s, ws.rec_norm, r_idx, a0, lam0, c0, 25);
            ch.amplitude = fit.amplitude;
            ch.offset = fit.offset;
            ch.tau_s = fit.tau_s;
            ch.t90_optical_s = fit.t90_optical_s;
            ch.r2 = fit.r2;
            ch.t90_interp_s = compute_model_free_t90(ws.rec_times_s, ws.rec_norm, r_idx);

            const float rel_diff = (ch.t90_interp_s > 0.05f)
                ? std::fabs(ch.t90_optical_s - ch.t90_interp_s) / ch.t90_interp_s
                : 999.0f;
            ch.pass_g8 = (ch.r2 >= cfg.min_r2) && (ch.t90_interp_s > 0.05f) && (rel_diff <= cfg.max_t90_rel_diff);

#ifndef QCRT_TARGET_ESP32
            if (ch.pass_g6 && ch.pass_g7 && ch.pass_g8) {
                const BootstrapInterval ci_res = run_bootstrap_ci(
                    ws.rec_times_s, ws.rec_norm, r_idx,
                    fit.amplitude, fit.rate_per_s, fit.offset,
                    CiMethod::RESIDUAL, cfg.bootstrap_iterations, cfg.bootstrap_block_len,
                    cfg.bootstrap_seed + static_cast<uint32_t>(k), &ws.boot_ws
                );
                const BootstrapInterval ci_blk = run_bootstrap_ci(
                    ws.rec_times_s, ws.rec_norm, r_idx,
                    fit.amplitude, fit.rate_per_s, fit.offset,
                    CiMethod::MOVING_BLOCK, cfg.bootstrap_iterations, cfg.bootstrap_block_len,
                    cfg.bootstrap_seed + static_cast<uint32_t>(k), &ws.boot_ws
                );
                ch.ci_residual_low_s = ci_res.low_s;
                ch.ci_residual_high_s = ci_res.high_s;
                ch.ci_block_low_s = ci_blk.low_s;
                ch.ci_block_high_s = ci_blk.high_s;
            }
#endif
        }

        ch.passed = ch.pass_g6 && ch.pass_g7 && ch.pass_g8;
        if (ch.pass_g6) ++g6_pass_cnt;
        if (ch.pass_g6 && ch.pass_g7) ++g7_pass_cnt;
        if (ch.passed) {
            ++g8_pass_cnt;
            if (ch.contrast_counts > best_contrast) {
                best_contrast = ch.contrast_counts;
                best_ch = static_cast<ChannelId>(k);
            }
        }
    }

    if (g6_pass_cnt == 0) {
        out_result.failed_gate_mask |= GATE_G6_CLIPPING;
    } else if (g7_pass_cnt == 0) {
        out_result.failed_gate_mask |= GATE_G7_CONTRAST;
    } else if (g8_pass_cnt == 0) {
        out_result.failed_gate_mask |= GATE_G8_FIT;
    }

    out_result.primary_channel = best_ch;
    out_result.primary_failed_gate = first_failed_gate(out_result.failed_gate_mask);
    out_result.passed = (out_result.failed_gate_mask == GATE_NONE) && (best_ch != ChannelId::NONE);

    if (out_result.passed) {
        const size_t pk = static_cast<size_t>(best_ch);
        ChannelFitResult& pch = out_result.channels[pk];
#ifdef QCRT_TARGET_ESP32
        uint32_t esp_unused_spikes = 0u;
        float esp_unused_peak = 0.0f;
        const size_t r_idx = extract_rec_intensity(
            frames,
            t0_idx,
            rec_e,
            pk,
            dark_mean[pk],
            cfg.enable_spike_rejection,
            ws.rec_intensity,
            ws.rec_norm,
            ws.boot_ws.residuals,
            esp_unused_spikes,
            esp_unused_peak
        );
        if (r_idx >= 6 && std::fabs(pch.i_rel - pch.i_base) > 1.0f) {
            normalize_recovery(ws.rec_intensity, r_idx, pch.i_base, pch.i_rel, ws.rec_norm);
        }
        const float rate_per_s = (pch.tau_s > 1e-4f) ? (1.0f / pch.tau_s) : 0.5f;
        const BootstrapInterval ci = run_bootstrap_ci(
            ws.rec_times_s, ws.rec_norm, r_idx,
            pch.amplitude, rate_per_s, pch.offset,
            cfg.ci_method, cfg.bootstrap_iterations, cfg.bootstrap_block_len,
            cfg.bootstrap_seed + static_cast<uint32_t>(pk), &ws.boot_ws
        );
        if (cfg.ci_method == CiMethod::RESIDUAL) {
            pch.ci_residual_low_s = ci.low_s;
            pch.ci_residual_high_s = ci.high_s;
        } else {
            pch.ci_block_low_s = ci.low_s;
            pch.ci_block_high_s = ci.high_s;
        }
#endif
        out_result.has_headline = true;
        out_result.t90_optical_s = pch.t90_optical_s;
        if (cfg.ci_method == CiMethod::RESIDUAL) {
            out_result.fit_ci_low_s = pch.ci_residual_low_s;
            out_result.fit_ci_high_s = pch.ci_residual_high_s;
        } else {
            out_result.fit_ci_low_s = pch.ci_block_low_s;
            out_result.fit_ci_high_s = pch.ci_block_high_s;
        }
        const float r2_pk = out_result.channels[pk].r2;
        const float denom_t90 = (out_result.t90_optical_s > 1e-4f) ? out_result.t90_optical_s : 1e-4f;
        const float ci_rel_width = (out_result.fit_ci_high_s - out_result.fit_ci_low_s) / denom_t90;
        const bool is_good =
            (r2_pk >= cfg.quality_good_min_r2) &&
            (ci_rel_width <= cfg.quality_good_max_ci_rel_width) &&
            (out_result.rejected_spike_count <= cfg.quality_good_max_spikes);
        out_result.quality_label = is_good ? QualityLabel::GOOD : QualityLabel::FAIR;
    } else {
        out_result.has_headline = false;
        out_result.t90_optical_s = 0.0f;
        out_result.fit_ci_low_s = 0.0f;
        out_result.fit_ci_high_s = 0.0f;
        out_result.quality_label = QualityLabel::REJECTED;
    }
}

}  // namespace qcrt
