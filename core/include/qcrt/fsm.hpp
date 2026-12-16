#pragma once

#include <cstddef>
#include <cstdint>
#include "qcrt/types.hpp"
#include "qcrt/config.hpp"
#include "qcrt/gates.hpp"
#include "qcrt/hal.hpp"

namespace qcrt {

class TrialFsm {
public:
    TrialFsm() = default;

    void init(const Config& cfg, Hal* hal);
    void set_config(const Config& cfg);
    const Config& config() const { return cfg_; }

    bool start_trial(uint32_t trial_id);
    void abort_trial();
    bool step();  // Executes one tick; returns true when new frame captured

    FsmState state() const { return state_; }
    uint32_t trial_id() const { return trial_id_; }
    float live_pressure_hpa() const { return live_pressure_hpa_; }
    float live_force_n() const { return cfg_.hpa_to_force(live_pressure_hpa_); }
    const TrialResult& last_result() const { return last_result_; }
    size_t frame_count() const { return frame_count_; }
    const SensorFrame* frames() const { return frames_; }
    uint32_t missed_samples() const { return missed_samples_; }

private:
    void transition_to(FsmState next, uint64_t now_us);
    void run_analysis(uint64_t start_us);
    void refresh_ui(uint64_t now_us);

    Config cfg_{};
    Hal* hal_ = nullptr;
    FsmState state_ = FsmState::IDLE;
    uint32_t trial_id_ = 0;
    uint32_t seq_counter_ = 0;
    uint64_t state_enter_us_ = 0;
    uint64_t last_sample_us_ = 0;
    uint64_t last_oled_us_ = 0;
    uint64_t last_ble_us_ = 0;

    float ambient_pressure_hpa_ = 1013.25f;
    float live_pressure_hpa_ = 0.0f;
    double ambient_sum_hpa_ = 0.0;
    uint32_t ambient_count_ = 0;
    uint32_t dark_pre_captured_ = 0;
    uint32_t dark_post_captured_ = 0;
    uint32_t missed_samples_ = 0;
    bool current_led_on_ = false;
    bool post_dark_phase_ = false;

    TrialWindowIndices win_{};
    SensorFrame frames_[MAX_TRIAL_FRAMES]{};
    size_t frame_count_ = 0;
    TrialResult last_result_{};
};

}  // namespace qcrt
