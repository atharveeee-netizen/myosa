#pragma once

#include "qcrt/config.hpp"
#include "qcrt/hal.hpp"
#include "qcrt/protocol.hpp"

namespace qcrt {

struct ControlCommand {
    BleOpcode opcode = BleOpcode::PING;
    uint32_t trial_id = 0;
    float hold_duration_s = 5.0f;
    float record_duration_s = 10.0f;
    LedMode led_mode = LedMode::WHITE;
    CiMethod ci_method = CiMethod::MOVING_BLOCK;
    bool enable_g9_cold_hands = false;
    bool has_config_payload = false;
};

struct I2cDiagReport {
    uint32_t clock_hz = 400000u;
    bool apds_ack = false;
    uint8_t apds_id = 0;
    bool bmp_ack = false;
    uint8_t bmp_id = 0;
    bool mpu_ack = false;
    uint8_t mpu_addr = 0;
    uint8_t mpu_who = 0;
    bool oled_ack = false;
    uint16_t reads_attempted = 1000u;
    uint16_t nacks = 0u;
    uint32_t read_min_us = 0u;
    uint32_t read_mean_us = 0u;
    uint32_t read_max_us = 0u;
    uint16_t cadence_frames = 0u;
    uint16_t cadence_missed = 0u;
    float cadence_hz = 0.0f;
};

struct StressDiagReport {
    uint32_t duration_ms = 20000u;
    uint16_t frames_total = 0u;
    uint16_t missed_samples = 0u;
    uint16_t i2c_errors = 0u;
    uint16_t dark_frames = 0u;
    uint16_t lit_frames = 0u;
    float cadence_hz = 0.0f;
    float dark_mean[NUM_CHANNELS] = {0.0f, 0.0f, 0.0f, 0.0f};
    float dark_std[NUM_CHANNELS] = {0.0f, 0.0f, 0.0f, 0.0f};
    float lit_mean[NUM_CHANNELS] = {0.0f, 0.0f, 0.0f, 0.0f};
    float lit_std[NUM_CHANNELS] = {0.0f, 0.0f, 0.0f, 0.0f};
    float press_mean_hpa = 0.0f;
    float press_std_hpa = 0.0f;
    float temp_mean_c = 0.0f;
    float accel_rms_g = 0.0f;
    float gyro_rms_dps = 0.0f;
    uint32_t free_heap_bytes = 0u;
    uint32_t min_free_heap_bytes = 0u;
};

class MyosaHal final : public Hal {
public:
    bool begin(const Config& cfg);

    uint64_t clock_us() override;
    void delay_ms(uint32_t ms) override;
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
    void ble_notify_dump_chunk(const uint8_t* payload, size_t len);
    bool nvs_load_offsets(UnitOffsets& out_offsets) override;
    bool nvs_save_offsets(const UnitOffsets& offsets) override;
    void set_boot_status(DeviceHealthStatus status);

    bool pop_control_command(ControlCommand& out_cmd);
    bool ble_is_connected() const;
    uint16_t ble_mtu() const;
    bool lock_i2c(uint32_t timeout_ms = 20);
    void unlock_i2c();
    bool run_i2c_diagnostic(I2cDiagReport& out_report);
    bool run_20s_stress_diagnostic(StressDiagReport& out_report);

private:
    enum class BmpStage : uint8_t { IDLE = 0, WAIT_TEMP = 1, WAIT_PRESS = 2 };
    BmpStage bmp_stage_ = BmpStage::IDLE;
    uint64_t bmp_ready_us_ = 0;
    int32_t bmp_ut_ = 0;
    float last_pressure_hpa_ = 1013.25f;
    float last_temp_c_ = 25.0f;
    uint8_t mpu_addr_ = 0x69;
    bool apds_ready_ = false;
    bool bmp_ready_ = false;
    bool mpu_ready_ = false;
    bool last_btn_state_ = true;
    uint64_t last_btn_edge_us_ = 0;
};

}  // namespace qcrt
