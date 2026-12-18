#pragma once

#include <cstdint>
#include <cstddef>

namespace qcrt {

inline constexpr const char* MANDATORY_DISCLAIMER =
    "Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.";

inline constexpr uint8_t PROTOCOL_VERSION = 1;
inline constexpr const char* FIRMWARE_VERSION = "0.1.0-r0";
inline constexpr const char* ALGO_VERSION = "1.0.0";

inline constexpr size_t NUM_CHANNELS = 4;
#ifdef QCRT_TARGET_ESP32
inline constexpr size_t MAX_TRIAL_FRAMES = 1100;
inline constexpr size_t MAX_RECORD_SAMPLES = 420;
#else
inline constexpr size_t MAX_TRIAL_FRAMES = 1024;
inline constexpr size_t MAX_RECORD_SAMPLES = 540;
#endif
inline constexpr size_t MAX_BOOTSTRAP_ITERS = 200;

enum class FsmState : uint8_t {
    IDLE = 0,
    BASELINE = 1,
    PRESS = 2,
    HOLD = 3,
    RELEASE = 4,
    RECORD = 5,
    ANALYSE = 6,
    RESULT = 7
};

enum class ChannelId : uint8_t {
    R = 0,
    G = 1,
    B = 2,
    C = 3,
    NONE = 255
};

enum class LedMode : uint8_t {
    WHITE = 0,
    GREEN_525NM = 1,
    OFF = 2
};

enum class CiMethod : uint8_t {
    RESIDUAL = 0,
    MOVING_BLOCK = 1
};

enum class G7Mode : uint8_t {
    ABSOLUTE = 0,
    CNR = 1
};

enum class QualityLabel : uint8_t {
    REJECTED = 0,
    FAIR = 1,
    GOOD = 2
};

enum FrameFlags : uint16_t {
    FLAG_NONE = 0x0000,
    FLAG_LED_ON = 0x0001,
    FLAG_MISSED_SAMPLE = 0x0002,
    FLAG_PRESSURE_FRESH = 0x0004,
    FLAG_COLD_HANDS_VALID = 0x0008,
    FLAG_SIMULATED = 0x0010,
    FLAG_OLED_SILENT = 0x0020
};

enum GateBit : uint16_t {
    GATE_NONE = 0x0000,
    GATE_G1_PRESS = 0x0001,
    GATE_G2_HOLD = 0x0002,
    GATE_G3_RELEASE = 0x0004,
    GATE_G4_MOTION = 0x0008,
    GATE_G5_DARK = 0x0010,
    GATE_G6_CLIPPING = 0x0020,
    GATE_G7_CONTRAST = 0x0040,
    GATE_G8_FIT = 0x0080,
    GATE_G9_COLD_HANDS = 0x0100
};

struct SensorFrame {
    uint64_t timestamp_us = 0;
    uint32_t seq_no = 0;
    float pressure_hpa = 0.0f;
    float temp_c = 25.0f;
    float accel_g[3] = {0.0f, 0.0f, 1.0f};
    float gyro_dps[3] = {0.0f, 0.0f, 0.0f};
    uint16_t rgbc[NUM_CHANNELS] = {0, 0, 0, 0};
    uint16_t flags = FLAG_NONE;
};

struct ChannelFitResult {
    float tau_s = 0.0f;
    float t90_optical_s = 0.0f;
    float t90_interp_s = 0.0f;
    float amplitude = 0.0f;
    float offset = 0.0f;
    float r2 = 0.0f;
    float i_dark = 0.0f;
    float i_base = 0.0f;
    float i_rel = 0.0f;
    float contrast_counts = 0.0f;
    float peak_counts = 0.0f;
    float cnr = 0.0f;
    float ci_residual_low_s = 0.0f;
    float ci_residual_high_s = 0.0f;
    float ci_block_low_s = 0.0f;
    float ci_block_high_s = 0.0f;
    uint32_t rejected_spikes = 0;
    bool pass_g6 = false;
    bool pass_g7 = false;
    bool pass_g8 = false;
    bool passed = false;
};

struct TrialResult {
    uint32_t trial_id = 0;
    uint32_t config_hash = 0;
    char algo_version[16] = "1.0.0";
    bool passed = false;
    bool has_headline = false;
    uint16_t failed_gate_mask = GATE_NONE;
    uint8_t primary_failed_gate = 0;  // 0 = none, 1..9 = G1..G9
    ChannelId primary_channel = ChannelId::NONE;
    float t90_optical_s = 0.0f;
    float fit_ci_low_s = 0.0f;
    float fit_ci_high_s = 0.0f;
    CiMethod ci_method = CiMethod::MOVING_BLOCK;
    float t0_s = 0.0f;
    float t0_coarse_s = 0.0f;
    float release_lag_s = 0.0f;
    float hold_duration_s = 0.0f;
    float mean_hold_force_n = 0.0f;
    uint32_t missed_samples = 0;
    uint32_t sample_count = 0;
    uint32_t rejected_spike_count = 0;
    QualityLabel quality_label = QualityLabel::REJECTED;
    uint32_t analyse_us = 0;
    float analyse_time_ms = 0.0f;
    ChannelFitResult channels[NUM_CHANNELS];
};

const char* state_name(FsmState s);
const char* gate_name(uint8_t gate_index);
const char* channel_name(ChannelId ch);
const char* quality_label_name(QualityLabel q);
uint8_t first_failed_gate(uint16_t mask);

}  // namespace qcrt
