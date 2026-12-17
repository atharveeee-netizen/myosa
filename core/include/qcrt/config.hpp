#pragma once

#include <cstdint>
#include "qcrt/types.hpp"

namespace qcrt {

struct Config {
    // Pneumatic & hold parameters (FR-03, F4, F6)
    float piston_area_cm2 = 7.1f;
    float indenter_area_cm2 = 1.0f;
    float force_min_n = 3.0f;
    float force_max_n = 5.0f;
    float preload_max_hpa = 7.0f;
    float post_release_max_hpa = 10.0f;
    float valve_limit_hpa = 78.0f;
    float hold_duration_s = 5.0f;
    float hold_min_inband_frac = 0.85f;
    float release_max_lag_s = 0.30f;

    // Timing & sampling (FR-02, F8)
    float optical_fs_hz = 36.0f;
    uint8_t integration_cycles = 9;
    float baseline_duration_s = 2.0f;
    float record_duration_s = 10.0f;
    uint8_t dark_frame_count = 4;

    // Optical & motion gate thresholds (G4..G8)
    float accel_rms_max_g = 0.08f;
    float gyro_rms_max_dps = 15.0f;
    float level_tilt_max_deg = 25.0f;
    float dark_max_frac = 0.05f;
    float clip_frac = 0.80f;
    float min_contrast_counts = 120.0f;
    float min_r2 = 0.90f;
    float max_t90_rel_diff = 0.25f;

    // Optional cold-hands G9 (off by default on Mini Kit)
    bool enable_g9_cold_hands = false;
    float cold_hands_min_c = 28.0f;

    // LED & Bootstrap settings (F3, F5, F10)
    LedMode led_mode = LedMode::WHITE;
    CiMethod ci_method = CiMethod::MOVING_BLOCK;
    uint16_t bootstrap_iterations = 200;
    uint16_t bootstrap_block_len = 12;
    uint32_t bootstrap_seed = 1337u;
    float analyse_budget_s = 2.5f;

    // Pre-normalization outlier spike rejection (H-03)
    bool enable_spike_rejection = true;

    // Gate G7 contrast mode (H-04, ADR-005; default preserves frozen ABSOLUTE behavior)
    G7Mode g7_mode = G7Mode::ABSOLUTE;
    float g7_min_cnr = 6.0f;

    // Provisional deterministic quality-label rules (H-05; subject to calibration review)
    float quality_good_min_r2 = 0.95f;
    float quality_good_max_ci_rel_width = 0.25f;
    uint32_t quality_good_max_spikes = 4u;

    float force_to_hpa(float force_n) const {
        // Eq. (1): deltaP(Pa) = F(N) / (Ap_cm2 * 1e-4); 1 hPa = 100 Pa => F / (Ap_cm2 * 0.01)
        return force_n / (piston_area_cm2 * 0.01f);
    }

    float hpa_to_force(float delta_p_hpa) const {
        return delta_p_hpa * (piston_area_cm2 * 0.01f);
    }

    float effective_full_scale() const {
        const float raw_fs = 1025.0f * static_cast<float>(integration_cycles);
        return (raw_fs < 65535.0f) ? raw_fs : 65535.0f;
    }
};

uint32_t compute_config_hash(const Config& cfg);
bool validate_config(const Config& cfg);

}  // namespace qcrt
