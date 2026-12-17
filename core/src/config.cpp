#include "qcrt/config.hpp"
#include <cstring>

namespace qcrt {

namespace {
inline void fnv1a_bytes(uint32_t& h, const void* ptr, size_t n) {
    const auto* b = static_cast<const uint8_t*>(ptr);
    for (size_t i = 0; i < n; ++i) {
        h ^= b[i];
        h *= 16777619u;
    }
}

template <typename T>
inline void fnv1a_val(uint32_t& h, const T& v) {
    fnv1a_bytes(h, &v, sizeof(T));
}
}  // namespace

uint32_t compute_config_hash(const Config& cfg) {
    uint32_t h = 2166136261u;
    fnv1a_bytes(h, ALGO_VERSION, std::strlen(ALGO_VERSION));
    fnv1a_val(h, cfg.piston_area_cm2);
    fnv1a_val(h, cfg.indenter_area_cm2);
    fnv1a_val(h, cfg.force_min_n);
    fnv1a_val(h, cfg.force_max_n);
    fnv1a_val(h, cfg.preload_max_hpa);
    fnv1a_val(h, cfg.post_release_max_hpa);
    fnv1a_val(h, cfg.valve_limit_hpa);
    fnv1a_val(h, cfg.hold_duration_s);
    fnv1a_val(h, cfg.hold_min_inband_frac);
    fnv1a_val(h, cfg.release_max_lag_s);
    fnv1a_val(h, cfg.optical_fs_hz);
    fnv1a_val(h, cfg.integration_cycles);
    fnv1a_val(h, cfg.baseline_duration_s);
    fnv1a_val(h, cfg.record_duration_s);
    fnv1a_val(h, cfg.dark_frame_count);
    fnv1a_val(h, cfg.accel_rms_max_g);
    fnv1a_val(h, cfg.gyro_rms_max_dps);
    fnv1a_val(h, cfg.level_tilt_max_deg);
    fnv1a_val(h, cfg.dark_max_frac);
    fnv1a_val(h, cfg.clip_frac);
    fnv1a_val(h, cfg.min_contrast_counts);
    fnv1a_val(h, cfg.min_r2);
    fnv1a_val(h, cfg.max_t90_rel_diff);
    const uint8_t g9 = cfg.enable_g9_cold_hands ? 1u : 0u;
    fnv1a_val(h, g9);
    fnv1a_val(h, cfg.cold_hands_min_c);
    const uint8_t led = static_cast<uint8_t>(cfg.led_mode);
    const uint8_t cim = static_cast<uint8_t>(cfg.ci_method);
    fnv1a_val(h, led);
    fnv1a_val(h, cim);
    fnv1a_val(h, cfg.bootstrap_iterations);
    fnv1a_val(h, cfg.bootstrap_block_len);
    fnv1a_val(h, cfg.bootstrap_seed);
    const uint8_t spk = cfg.enable_spike_rejection ? 1u : 0u;
    fnv1a_val(h, spk);
    const uint8_t g7m = static_cast<uint8_t>(cfg.g7_mode);
    fnv1a_val(h, g7m);
    fnv1a_val(h, cfg.g7_min_cnr);
    fnv1a_val(h, cfg.quality_good_min_r2);
    fnv1a_val(h, cfg.quality_good_max_ci_rel_width);
    fnv1a_val(h, cfg.quality_good_max_spikes);
    return h;
}

bool validate_config(const Config& cfg) {
    if (cfg.piston_area_cm2 <= 0.0f || cfg.indenter_area_cm2 <= 0.0f) return false;
    if (cfg.force_min_n <= 0.0f || cfg.force_max_n <= cfg.force_min_n) return false;
    if (cfg.hold_duration_s < 1.0f || cfg.record_duration_s < 2.0f) return false;
    if (cfg.optical_fs_hz <= 0.0f || cfg.integration_cycles == 0) return false;
    if (cfg.bootstrap_iterations == 0 || cfg.bootstrap_iterations > MAX_BOOTSTRAP_ITERS) return false;
    if (cfg.bootstrap_block_len == 0) return false;
    return true;
}

}  // namespace qcrt
