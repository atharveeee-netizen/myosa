#include "qcrt/self_check.hpp"

namespace qcrt {

const char* device_health_status_name(DeviceHealthStatus status) {
    return (status == DeviceHealthStatus::OK) ? "OK" : "Check hood";
}

StartupSelfCheckResult run_startup_self_check(const Config& cfg, Hal& hal) {
    StartupSelfCheckResult out{};
    out.dark_limit_counts = cfg.dark_max_frac * cfg.effective_full_scale();

    UnitOffsets stored{};
    out.nvs_loaded = hal.nvs_load_offsets(stored) && stored.valid;
    if (out.nvs_loaded) {
        out.offsets = stored;
    }

    // Force illumination OFF before reading baseline dark/offset levels
    hal.set_led(cfg.led_mode, false);

    const uint8_t target_samples = (cfg.dark_frame_count > 0) ? cfg.dark_frame_count : 4u;
    uint32_t dark_acc[NUM_CHANNELS] = {0, 0, 0, 0};
    uint8_t valid_dark_reads = 0;

    for (uint8_t s = 0; s < target_samples * 10u && valid_dark_reads < target_samples; ++s) {
        uint16_t rgbc[NUM_CHANNELS] = {0, 0, 0, 0};
        bool opt_valid = false;
        if (hal.read_optical_rgbc(rgbc, opt_valid) && opt_valid) {
            for (size_t k = 0; k < NUM_CHANNELS; ++k) {
                dark_acc[k] += rgbc[k];
            }
            ++valid_dark_reads;
        } else {
            hal.delay_ms(5u);
        }
    }

    float p_abs = 1013.25f;
    float t_c = 25.0f;
    bool p_fresh = false;
    const bool p_ok = hal.read_pressure_temp(p_abs, t_c, p_fresh);
    out.measured_pressure_hpa = p_abs;

    bool dark_ok = (valid_dark_reads >= 2u) && p_ok;
    if (valid_dark_reads > 0u) {
        for (size_t k = 0; k < NUM_CHANNELS; ++k) {
            const uint16_t mean_v = static_cast<uint16_t>(dark_acc[k] / valid_dark_reads);
            out.measured_dark_rgbc[k] = mean_v;
            if (static_cast<float>(mean_v) > out.dark_limit_counts) {
                dark_ok = false;
            }
        }
    }

    if (dark_ok) {
        out.status = DeviceHealthStatus::OK;
        UnitOffsets updated{};
        for (size_t k = 0; k < NUM_CHANNELS; ++k) {
            updated.dark_rgbc[k] = out.measured_dark_rgbc[k];
        }
        updated.pressure_offset_hpa = p_abs;
        updated.valid = true;
        out.offsets = updated;
        out.nvs_saved = hal.nvs_save_offsets(updated);
    } else {
        out.status = DeviceHealthStatus::CHECK_HOOD;
        out.nvs_saved = false;
    }
    return out;
}

}  // namespace qcrt
