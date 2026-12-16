#include "sim_hal.hpp"
#include <cmath>

namespace qcrt {

SimHal::SimHal() = default;

void SimHal::configure_scenario(float true_tau_s, float press_force_n, float hold_s, bool inject_tremor) {
    true_tau_s_ = true_tau_s;
    press_force_n_ = press_force_n;
    hold_s_ = hold_s;
    inject_tremor_ = inject_tremor;
}

void SimHal::trigger_button() {
    button_pending_ = true;
    start_trial_us_ = clock_us_;
}

void SimHal::advance_to_next_tick() {
    clock_us_ += 27778ull;  // 36 Hz
}

uint64_t SimHal::clock_us() {
    return clock_us_;
}

bool SimHal::read_optical_rgbc(uint16_t out_rgbc[NUM_CHANNELS], bool& out_valid) {
    out_valid = true;
    const float t_s = static_cast<float>(clock_us_ - start_trial_us_) * 1e-6f;

    const float dark[4] = {18.0f, 22.0f, 15.0f, 35.0f};
    if (!led_on_ || led_mode_ == LedMode::OFF) {
        for (int k = 0; k < 4; ++k) out_rgbc[k] = static_cast<uint16_t>(dark[k]);
        return true;
    }

    const float base[4] = {2100.0f, 2600.0f, 1650.0f, 4400.0f};
    const float blanch[4] = {780.0f, 1280.0f, 540.0f, 1850.0f};
    const float t_hold_start = 2.2f;
    const float t_rel = t_hold_start + hold_s_ + 0.1f;

    float frac = 0.0f;
    if (t_s >= t_hold_start && t_s < t_rel) {
        const float dt_h = t_s - t_hold_start;
        frac = 1.0f - std::exp(-dt_h / 0.8f);
    } else if (t_s >= t_rel) {
        const float dt_r = t_s - t_rel;
        frac = std::exp(-dt_r / true_tau_s_);
    }

    for (int k = 0; k < 4; ++k) {
        const float val = dark[k] + base[k] + frac * blanch[k];
        out_rgbc[k] = static_cast<uint16_t>(val < 0.0f ? 0.0f : (val > 65535.0f ? 65535.0f : val));
    }
    return true;
}

bool SimHal::read_pressure_temp(float& out_pressure_hpa, float& out_temp_c, bool& out_fresh) {
    out_fresh = true;
    out_temp_c = 28.5f;
    const float t_s = static_cast<float>(clock_us_ - start_trial_us_) * 1e-6f;
    const float p_amb = 1013.25f;
    const float target_hpa = press_force_n_ / 0.071f;

    const float t_press_start = 2.15f;
    const float t_rel = 2.2f + hold_s_ + 0.1f;

    float gauge_hpa = 1.5f;
    if (t_s >= t_press_start && t_s < t_rel) {
        gauge_hpa = target_hpa;
    } else if (t_s >= t_rel && t_s < t_rel + 0.08f) {
        gauge_hpa = 0.25f * target_hpa;
    }
    out_pressure_hpa = p_amb + gauge_hpa;
    return true;
}

bool SimHal::read_imu(float out_accel_g[3], float out_gyro_dps[3]) {
    if (inject_tremor_) {
        const float phase = static_cast<float>(clock_us_) * 1e-6f * 35.0f;
        out_accel_g[0] = 0.25f * std::sin(phase);
        out_accel_g[1] = 0.20f * std::cos(phase);
        out_accel_g[2] = 0.96f;
        out_gyro_dps[0] = 28.0f * std::sin(phase);
        out_gyro_dps[1] = 18.0f * std::cos(phase);
        out_gyro_dps[2] = 10.0f;
    } else {
        out_accel_g[0] = 0.01f;
        out_accel_g[1] = -0.01f;
        out_accel_g[2] = 1.00f;
        out_gyro_dps[0] = 0.2f;
        out_gyro_dps[1] = -0.1f;
        out_gyro_dps[2] = 0.1f;
    }
    return true;
}

void SimHal::set_led(LedMode mode, bool on) {
    led_mode_ = mode;
    led_on_ = on;
}

bool SimHal::button_pressed_edge() {
    const bool p = button_pending_;
    button_pending_ = false;
    return p;
}

void SimHal::oled_update(
    FsmState state,
    float live_force_n,
    float target_min_n,
    float target_max_n,
    const TrialResult* result_or_null
) {
    (void)live_force_n;
    (void)target_min_n;
    (void)target_max_n;
    (void)result_or_null;
    if (state == FsmState::RECORD) {
        oled_in_record_ = true;
    }
}

void SimHal::ble_notify_state(const uint8_t* payload, size_t len) {
    (void)payload;
    (void)len;
    ++state_pkts_;
}

void SimHal::ble_notify_frame(const uint8_t* payload, size_t len) {
    (void)payload;
    (void)len;
    ++frame_pkts_;
}

void SimHal::ble_notify_result(const uint8_t* payload, size_t len) {
    (void)payload;
    (void)len;
    ++result_pkts_;
}

}  // namespace qcrt
