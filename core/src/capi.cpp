#ifndef QCRT_BUILD_DLL
#define QCRT_BUILD_DLL
#endif
#include "qcrt/capi.h"
#include "qcrt/config.hpp"
#include "qcrt/gates.hpp"
#include "qcrt/protocol.hpp"
#include "qcrt/types.hpp"
#include <cstring>

namespace {
qcrt::Config to_cpp_config(const qcrt_c_config_t& c) {
    qcrt::Config cfg{};
    cfg.force_min_n = c.force_min_n;
    cfg.force_max_n = c.force_max_n;
    cfg.preload_max_hpa = c.preload_max_hpa;
    cfg.post_release_max_hpa = c.post_release_max_hpa;
    cfg.valve_limit_hpa = c.valve_limit_hpa;
    cfg.hold_duration_s = c.hold_duration_s;
    cfg.release_max_lag_s = c.release_max_lag_s;
    cfg.optical_fs_hz = c.optical_fs_hz;
    cfg.integration_cycles = c.integration_cycles;
    cfg.accel_rms_max_g = c.accel_rms_max_g;
    cfg.gyro_rms_max_dps = c.gyro_rms_max_dps;
    cfg.level_tilt_max_deg = c.level_tilt_max_deg;
    cfg.dark_max_frac = c.dark_max_frac;
    cfg.clip_frac = c.clip_frac;
    cfg.min_contrast_counts = c.min_contrast_counts;
    cfg.min_r2 = c.min_r2;
    cfg.max_t90_rel_diff = c.max_t90_rel_diff;
    cfg.enable_g9_cold_hands = (c.enable_g9_cold_hands != 0);
    cfg.cold_hands_min_c = c.cold_hands_min_c;
    cfg.led_mode = static_cast<qcrt::LedMode>(c.led_mode);
    cfg.ci_method = static_cast<qcrt::CiMethod>(c.ci_method);
    cfg.bootstrap_iterations = c.bootstrap_iterations;
    cfg.bootstrap_block_len = c.bootstrap_block_len;
    cfg.bootstrap_seed = c.bootstrap_seed;
    cfg.enable_spike_rejection = (c.enable_spike_rejection != 0);
    cfg.g7_mode = static_cast<qcrt::G7Mode>(c.g7_mode);
    cfg.g7_min_cnr = c.g7_min_cnr;
    cfg.quality_good_min_r2 = c.quality_good_min_r2;
    cfg.quality_good_max_ci_rel_width = c.quality_good_max_ci_rel_width;
    cfg.quality_good_max_spikes = c.quality_good_max_spikes;
    return cfg;
}
}  // namespace

extern "C" {

const char* qcrt_mandatory_disclaimer(void) {
    return qcrt::MANDATORY_DISCLAIMER;
}

const char* qcrt_algo_version(void) {
    return qcrt::ALGO_VERSION;
}

void qcrt_default_config(qcrt_c_config_t* out_cfg) {
    if (!out_cfg) return;
    const qcrt::Config d{};
    std::memset(out_cfg, 0, sizeof(qcrt_c_config_t));
    out_cfg->force_min_n = d.force_min_n;
    out_cfg->force_max_n = d.force_max_n;
    out_cfg->preload_max_hpa = d.preload_max_hpa;
    out_cfg->post_release_max_hpa = d.post_release_max_hpa;
    out_cfg->valve_limit_hpa = d.valve_limit_hpa;
    out_cfg->hold_duration_s = d.hold_duration_s;
    out_cfg->release_max_lag_s = d.release_max_lag_s;
    out_cfg->optical_fs_hz = d.optical_fs_hz;
    out_cfg->integration_cycles = d.integration_cycles;
    out_cfg->accel_rms_max_g = d.accel_rms_max_g;
    out_cfg->gyro_rms_max_dps = d.gyro_rms_max_dps;
    out_cfg->level_tilt_max_deg = d.level_tilt_max_deg;
    out_cfg->dark_max_frac = d.dark_max_frac;
    out_cfg->clip_frac = d.clip_frac;
    out_cfg->min_contrast_counts = d.min_contrast_counts;
    out_cfg->min_r2 = d.min_r2;
    out_cfg->max_t90_rel_diff = d.max_t90_rel_diff;
    out_cfg->enable_g9_cold_hands = d.enable_g9_cold_hands ? 1 : 0;
    out_cfg->cold_hands_min_c = d.cold_hands_min_c;
    out_cfg->led_mode = static_cast<uint8_t>(d.led_mode);
    out_cfg->ci_method = static_cast<uint8_t>(d.ci_method);
    out_cfg->bootstrap_iterations = d.bootstrap_iterations;
    out_cfg->bootstrap_block_len = d.bootstrap_block_len;
    out_cfg->bootstrap_seed = d.bootstrap_seed;
    out_cfg->enable_spike_rejection = d.enable_spike_rejection ? 1 : 0;
    out_cfg->g7_mode = static_cast<uint8_t>(d.g7_mode);
    out_cfg->g7_min_cnr = d.g7_min_cnr;
    out_cfg->quality_good_min_r2 = d.quality_good_min_r2;
    out_cfg->quality_good_max_ci_rel_width = d.quality_good_max_ci_rel_width;
    out_cfg->quality_good_max_spikes = d.quality_good_max_spikes;
}

uint32_t qcrt_config_hash(const qcrt_c_config_t* cfg) {
    if (!cfg) return 0u;
    return qcrt::compute_config_hash(to_cpp_config(*cfg));
}

int qcrt_evaluate_trial(
    uint32_t trial_id,
    const qcrt_c_config_t* cfg,
    const qcrt_c_frame_t* frames,
    uint32_t frame_count,
    const qcrt_c_windows_t* windows,
    qcrt_c_trial_result_t* out_res
) {
    if (!cfg || !frames || !windows || !out_res) return -1;
    if (frame_count == 0 || frame_count > qcrt::MAX_TRIAL_FRAMES) return -2;

    static qcrt::SensorFrame buf[qcrt::MAX_TRIAL_FRAMES];
    for (uint32_t i = 0; i < frame_count; ++i) {
        buf[i].seq_no = frames[i].seq_no;
        buf[i].timestamp_us = frames[i].timestamp_us;
        buf[i].pressure_hpa = frames[i].pressure_hpa;
        buf[i].temp_c = frames[i].temp_c;
        for (int k = 0; k < 4; ++k) buf[i].rgbc[k] = frames[i].rgbc[k];
        for (int k = 0; k < 3; ++k) {
            buf[i].accel_g[k] = frames[i].accel_g[k];
            buf[i].gyro_dps[k] = frames[i].gyro_dps[k];
        }
        buf[i].flags = frames[i].flags;
    }

    qcrt::TrialWindowIndices win{};
    win.baseline_start = windows->baseline_start;
    win.baseline_end = windows->baseline_end;
    win.press_start = windows->press_start;
    win.hold_start = windows->hold_start;
    win.hold_end = windows->hold_end;
    win.release_onset = windows->release_onset;
    win.record_start = windows->record_start;
    win.record_end = windows->record_end;
    win.ambient_pressure_hpa = windows->ambient_pressure_hpa;

    qcrt::TrialResult cpp_res{};
    qcrt::evaluate_trial(trial_id, to_cpp_config(*cfg), buf, frame_count, win, cpp_res);

    std::memset(out_res, 0, sizeof(qcrt_c_trial_result_t));
    out_res->trial_id = cpp_res.trial_id;
    out_res->config_hash = cpp_res.config_hash;
    std::memcpy(out_res->algo_version, cpp_res.algo_version, sizeof(out_res->algo_version));
    out_res->algo_version[sizeof(out_res->algo_version) - 1] = '\0';
    out_res->passed = cpp_res.passed ? 1 : 0;
    out_res->has_headline = cpp_res.has_headline ? 1 : 0;
    out_res->failed_gate_mask = cpp_res.failed_gate_mask;
    out_res->primary_failed_gate = cpp_res.primary_failed_gate;
    out_res->primary_channel = static_cast<uint8_t>(cpp_res.primary_channel);
    out_res->t90_optical_s = cpp_res.t90_optical_s;
    out_res->fit_ci_low_s = cpp_res.fit_ci_low_s;
    out_res->fit_ci_high_s = cpp_res.fit_ci_high_s;
    out_res->ci_method = static_cast<uint8_t>(cpp_res.ci_method);
    out_res->t0_s = cpp_res.t0_s;
    out_res->t0_coarse_s = cpp_res.t0_coarse_s;
    out_res->release_lag_s = cpp_res.release_lag_s;
    out_res->hold_duration_s = cpp_res.hold_duration_s;
    out_res->mean_hold_force_n = cpp_res.mean_hold_force_n;
    out_res->missed_samples = cpp_res.missed_samples;
    out_res->sample_count = cpp_res.sample_count;
    out_res->rejected_spike_count = cpp_res.rejected_spike_count;
    out_res->quality_label = static_cast<uint8_t>(cpp_res.quality_label);
    out_res->analyse_time_ms = cpp_res.analyse_time_ms;
    for (int k = 0; k < 4; ++k) {
        const auto& src = cpp_res.channels[k];
        auto& dst = out_res->channels[k];
        dst.tau_s = src.tau_s;
        dst.t90_optical_s = src.t90_optical_s;
        dst.t90_interp_s = src.t90_interp_s;
        dst.amplitude = src.amplitude;
        dst.offset = src.offset;
        dst.r2 = src.r2;
        dst.i_dark = src.i_dark;
        dst.i_base = src.i_base;
        dst.i_rel = src.i_rel;
        dst.contrast_counts = src.contrast_counts;
        dst.peak_counts = src.peak_counts;
        dst.cnr = src.cnr;
        dst.ci_residual_low_s = src.ci_residual_low_s;
        dst.ci_residual_high_s = src.ci_residual_high_s;
        dst.ci_block_low_s = src.ci_block_low_s;
        dst.ci_block_high_s = src.ci_block_high_s;
        dst.pass_g6 = src.pass_g6 ? 1 : 0;
        dst.pass_g7 = src.pass_g7 ? 1 : 0;
        dst.pass_g8 = src.pass_g8 ? 1 : 0;
        dst.passed = src.passed ? 1 : 0;
        dst.rejected_spikes = src.rejected_spikes;
    }
    return 0;
}

uint16_t qcrt_crc16_ccitt(const uint8_t* data, uint32_t len) {
    return qcrt::crc16_ccitt(data, len);
}

uint32_t qcrt_encode_frame_packet(
    const qcrt_c_frame_t* frame,
    uint32_t trial_id,
    uint8_t* out_buf,
    uint32_t max_len
) {
    if (!frame || !out_buf) return 0u;
    qcrt::SensorFrame f{};
    f.seq_no = frame->seq_no;
    f.timestamp_us = frame->timestamp_us;
    f.pressure_hpa = frame->pressure_hpa;
    f.temp_c = frame->temp_c;
    for (int k = 0; k < 4; ++k) f.rgbc[k] = frame->rgbc[k];
    for (int k = 0; k < 3; ++k) {
        f.accel_g[k] = frame->accel_g[k];
        f.gyro_dps[k] = frame->gyro_dps[k];
    }
    f.flags = frame->flags;
    return static_cast<uint32_t>(qcrt::encode_frame_packet(f, trial_id, out_buf, max_len));
}

int qcrt_decode_frame_packet(
    const uint8_t* buf,
    uint32_t len,
    uint32_t* out_trial_id,
    qcrt_c_frame_t* out_frame
) {
    if (!buf || !out_trial_id || !out_frame) return -1;
    qcrt::SensorFrame f{};
    uint32_t tid = 0;
    if (!qcrt::decode_frame_packet(buf, len, tid, f)) return -2;
    *out_trial_id = tid;
    std::memset(out_frame, 0, sizeof(qcrt_c_frame_t));
    out_frame->seq_no = f.seq_no;
    out_frame->timestamp_us = f.timestamp_us;
    out_frame->pressure_hpa = f.pressure_hpa;
    out_frame->temp_c = f.temp_c;
    for (int k = 0; k < 4; ++k) out_frame->rgbc[k] = f.rgbc[k];
    for (int k = 0; k < 3; ++k) {
        out_frame->accel_g[k] = f.accel_g[k];
        out_frame->gyro_dps[k] = f.gyro_dps[k];
    }
    out_frame->flags = f.flags;
    return 0;
}

}
