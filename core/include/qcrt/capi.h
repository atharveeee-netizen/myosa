#pragma once

#include <stdint.h>

#ifdef _WIN32
  #ifdef QCRT_BUILD_DLL
    #define QCRT_API __declspec(dllexport)
  #else
    #define QCRT_API __declspec(dllimport)
  #endif
#else
  #define QCRT_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    float force_min_n;
    float force_max_n;
    float preload_max_hpa;
    float post_release_max_hpa;
    float valve_limit_hpa;
    float hold_duration_s;
    float release_max_lag_s;
    float optical_fs_hz;
    uint8_t integration_cycles;
    float accel_rms_max_g;
    float gyro_rms_max_dps;
    float level_tilt_max_deg;
    float dark_max_frac;
    float clip_frac;
    float min_contrast_counts;
    float min_r2;
    float max_t90_rel_diff;
    uint8_t enable_g9_cold_hands;
    float cold_hands_min_c;
    uint8_t led_mode;
    uint8_t ci_method;
    uint16_t bootstrap_iterations;
    uint16_t bootstrap_block_len;
    uint32_t bootstrap_seed;
    uint8_t enable_spike_rejection;
    uint8_t g7_mode;
    float g7_min_cnr;
    float quality_good_min_r2;
    float quality_good_max_ci_rel_width;
    uint32_t quality_good_max_spikes;
} qcrt_c_config_t;

typedef struct {
    uint32_t seq_no;
    uint64_t timestamp_us;
    float pressure_hpa;
    float temp_c;
    uint16_t rgbc[4];
    float accel_g[3];
    float gyro_dps[3];
    uint16_t flags;
} qcrt_c_frame_t;

typedef struct {
    float tau_s;
    float t90_optical_s;
    float t90_interp_s;
    float amplitude;
    float offset;
    float r2;
    float i_dark;
    float i_base;
    float i_rel;
    float contrast_counts;
    float peak_counts;
    float cnr;
    float ci_residual_low_s;
    float ci_residual_high_s;
    float ci_block_low_s;
    float ci_block_high_s;
    uint8_t pass_g6;
    uint8_t pass_g7;
    uint8_t pass_g8;
    uint8_t passed;
    uint32_t rejected_spikes;
} qcrt_c_channel_result_t;

typedef struct {
    uint32_t trial_id;
    uint32_t config_hash;
    char algo_version[16];
    uint8_t passed;
    uint8_t has_headline;
    uint16_t failed_gate_mask;
    uint8_t primary_failed_gate;
    uint8_t primary_channel;
    float t90_optical_s;
    float fit_ci_low_s;
    float fit_ci_high_s;
    uint8_t ci_method;
    float t0_s;
    float t0_coarse_s;
    float release_lag_s;
    float hold_duration_s;
    float mean_hold_force_n;
    uint32_t missed_samples;
    uint32_t sample_count;
    uint32_t rejected_spike_count;
    uint8_t quality_label;  // 0=Rejected, 1=Fair, 2=Good
    float analyse_time_ms;
    qcrt_c_channel_result_t channels[4];
} qcrt_c_trial_result_t;

typedef struct {
    uint32_t baseline_start;
    uint32_t baseline_end;
    uint32_t press_start;
    uint32_t hold_start;
    uint32_t hold_end;
    uint32_t release_onset;
    uint32_t record_start;
    uint32_t record_end;
    float ambient_pressure_hpa;
} qcrt_c_windows_t;

QCRT_API const char* qcrt_mandatory_disclaimer(void);
QCRT_API const char* qcrt_algo_version(void);
QCRT_API void qcrt_default_config(qcrt_c_config_t* out_cfg);
QCRT_API uint32_t qcrt_config_hash(const qcrt_c_config_t* cfg);
QCRT_API int qcrt_evaluate_trial(
    uint32_t trial_id,
    const qcrt_c_config_t* cfg,
    const qcrt_c_frame_t* frames,
    uint32_t frame_count,
    const qcrt_c_windows_t* windows,
    qcrt_c_trial_result_t* out_res
);
QCRT_API uint16_t qcrt_crc16_ccitt(const uint8_t* data, uint32_t len);
QCRT_API uint32_t qcrt_encode_frame_packet(
    const qcrt_c_frame_t* frame,
    uint32_t trial_id,
    uint8_t* out_buf,
    uint32_t max_len
);
QCRT_API int qcrt_decode_frame_packet(
    const uint8_t* buf,
    uint32_t len,
    uint32_t* out_trial_id,
    qcrt_c_frame_t* out_frame
);

#ifdef __cplusplus
}
#endif
