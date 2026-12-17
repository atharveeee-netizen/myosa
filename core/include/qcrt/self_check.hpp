#pragma once

#include <cstdint>
#include "qcrt/config.hpp"
#include "qcrt/hal.hpp"

namespace qcrt {

struct StartupSelfCheckResult {
    DeviceHealthStatus status = DeviceHealthStatus::OK;
    UnitOffsets offsets{};
    uint16_t measured_dark_rgbc[NUM_CHANNELS] = {0, 0, 0, 0};
    float measured_pressure_hpa = 0.0f;
    float dark_limit_counts = 0.0f;
    bool nvs_loaded = false;
    bool nvs_saved = false;
};

const char* device_health_status_name(DeviceHealthStatus status);

// Run LED-off dark + pressure offset boot self-check outside the trial FSM.
StartupSelfCheckResult run_startup_self_check(const Config& cfg, Hal& hal);

}  // namespace qcrt
