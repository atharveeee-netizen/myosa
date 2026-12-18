#pragma once

#include <cstdint>
#include "qcrt/types.hpp"

namespace qcrt {

struct UnitOffsets {
    uint16_t dark_rgbc[NUM_CHANNELS] = {0, 0, 0, 0};
    float pressure_offset_hpa = 0.0f;
    bool valid = false;
};

enum class DeviceHealthStatus : uint8_t {
    OK = 0,
    CHECK_HOOD = 1
};

class Hal {
public:
    virtual ~Hal() = default;

    virtual uint64_t clock_us() = 0;
    virtual void delay_ms(uint32_t ms) { (void)ms; }
    virtual bool read_optical_rgbc(uint16_t out_rgbc[NUM_CHANNELS], bool& out_valid) = 0;
    virtual bool read_pressure_temp(float& out_pressure_hpa, float& out_temp_c, bool& out_fresh) = 0;
    virtual bool read_imu(float out_accel_g[3], float out_gyro_dps[3]) = 0;
    virtual bool read_cold_hands_temp(float& out_temp_c) { (void)out_temp_c; return false; }

    virtual void set_led(LedMode mode, bool on) = 0;
    virtual bool button_pressed_edge() = 0;

    // Optional per-unit NVS persistence hooks (used by boot self-check outside FSM)
    virtual bool nvs_load_offsets(UnitOffsets& out_offsets) { (void)out_offsets; return false; }
    virtual bool nvs_save_offsets(const UnitOffsets& offsets) { (void)offsets; return false; }

    // OLED callbacks (MUST NOT be called with active I2C writes during RECORD, FR-10)
    virtual void oled_update(
        FsmState state,
        float live_force_n,
        float target_min_n,
        float target_max_n,
        const TrialResult* result_or_null
    ) = 0;

    // BLE notifications
    virtual void ble_notify_state(const uint8_t* payload, size_t len) = 0;
    virtual void ble_notify_frame(const uint8_t* payload, size_t len) = 0;
    virtual void ble_notify_result(const uint8_t* payload, size_t len) = 0;
};

}  // namespace qcrt
