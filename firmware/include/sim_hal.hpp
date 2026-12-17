#pragma once

#include "qcrt/hal.hpp"
#include "qcrt/protocol.hpp"
#include <cstdint>

namespace qcrt {

class SimHal final : public Hal {
public:
    SimHal();

    void configure_scenario(float true_tau_s, float press_force_n, float hold_s, bool inject_tremor = false);
    void set_boot_dark_stray_light(uint16_t stray_counts);
    void trigger_button();
    void advance_to_next_tick();

    bool nvs_load_offsets(UnitOffsets& out_offsets) override;
    bool nvs_save_offsets(const UnitOffsets& offsets) override;
    const UnitOffsets& mock_nvs_offsets() const { return mock_nvs_; }

    uint64_t clock_us() override;
    bool read_optical_rgbc(uint16_t out_rgbc[NUM_CHANNELS], bool& out_valid) override;
    bool read_pressure_temp(float& out_pressure_hpa, float& out_temp_c, bool& out_fresh) override;
    bool read_imu(float out_accel_g[3], float out_gyro_dps[3]) override;

    void set_led(LedMode mode, bool on) override;
    bool button_pressed_edge() override;
    void oled_update(
        FsmState state,
        float live_force_n,
        float target_min_n,
        float target_max_n,
        const TrialResult* result_or_null
    ) override;
    void ble_notify_state(const uint8_t* payload, size_t len) override;
    void ble_notify_frame(const uint8_t* payload, size_t len) override;
    void ble_notify_result(const uint8_t* payload, size_t len) override;

    bool oled_written_during_record() const { return oled_in_record_; }
    uint32_t state_packets_sent() const { return state_pkts_; }
    uint32_t frame_packets_sent() const { return frame_pkts_; }
    uint32_t result_packets_sent() const { return result_pkts_; }

private:
    uint64_t clock_us_ = 0;
    uint64_t start_trial_us_ = 0;
    float true_tau_s_ = 1.6f;
    float press_force_n_ = 4.2f;
    float hold_s_ = 5.0f;
    bool inject_tremor_ = false;
    uint32_t rng_state_ = 0x13579BDFu;
    float ar_drift_[NUM_CHANNELS] = {0.0f, 0.0f, 0.0f, 0.0f};
    bool button_pending_ = false;
    float next_unit_normal();
    bool led_on_ = false;
    LedMode led_mode_ = LedMode::WHITE;
    bool oled_in_record_ = false;
    uint32_t state_pkts_ = 0;
    uint32_t frame_pkts_ = 0;
    uint32_t result_pkts_ = 0;
    uint16_t boot_stray_light_ = 0;
    UnitOffsets mock_nvs_{};
};

}  // namespace qcrt
