#include "qcrt/fsm.hpp"
#include "qcrt/protocol.hpp"
#include <cstring>

namespace qcrt {

void TrialFsm::init(const Config& cfg, Hal* hal) {
    cfg_ = cfg;
    hal_ = hal;
    state_ = FsmState::IDLE;
    trial_id_ = 0;
    seq_counter_ = 0;
    frame_count_ = 0;
    missed_samples_ = 0;
    live_pressure_hpa_ = 0.0f;
    std::memset(&win_, 0, sizeof(win_));
    std::memset(&last_result_, 0, sizeof(last_result_));
    if (hal_) {
        hal_->set_led(cfg_.led_mode, false);
        refresh_ui(hal_->clock_us());
    }
}

void TrialFsm::set_config(const Config& cfg) {
    cfg_ = cfg;
}

bool TrialFsm::start_trial(uint32_t trial_id) {
    if (!hal_ || state_ != FsmState::IDLE) {
        return false;
    }
    trial_id_ = trial_id;
    seq_counter_ = 0;
    frame_count_ = 0;
    missed_samples_ = 0;
    ambient_sum_hpa_ = 0.0;
    ambient_count_ = 0;
    dark_pre_captured_ = 0;
    dark_post_captured_ = 0;
    current_led_on_ = false;
    post_dark_phase_ = false;
    std::memset(&win_, 0, sizeof(win_));
    std::memset(&last_result_, 0, sizeof(last_result_));

    const uint64_t now = hal_->clock_us();
    last_sample_us_ = now;
    hal_->set_led(cfg_.led_mode, false);
    transition_to(FsmState::BASELINE, now);
    return true;
}

void TrialFsm::abort_trial() {
    if (!hal_) return;
    current_led_on_ = false;
    post_dark_phase_ = false;
    hal_->set_led(cfg_.led_mode, false);
    transition_to(FsmState::IDLE, hal_->clock_us());
}

void TrialFsm::transition_to(FsmState next, uint64_t now_us) {
    state_ = next;
    state_enter_us_ = now_us;
    if (!hal_) return;

    uint8_t buf[STATE_PACKET_BYTES];
    const uint32_t elapsed_ms = static_cast<uint32_t>((now_us - state_enter_us_) / 1000ull);
    const size_t n = encode_state_packet(
        state_, trial_id_, compute_config_hash(cfg_),
        elapsed_ms, live_pressure_hpa_,
        (state_ == FsmState::RESULT) ? last_result_.failed_gate_mask : static_cast<uint16_t>(GATE_NONE),
        buf, sizeof(buf)
    );
    if (n > 0) {
        hal_->ble_notify_state(buf, n);
    }
    if (state_ != FsmState::RECORD) {
        refresh_ui(now_us);
    }
}

void TrialFsm::refresh_ui(uint64_t now_us) {
    if (!hal_ || state_ == FsmState::RECORD) {
        return;  // FR-10: SSD1306 silent during RECORD
    }
    last_oled_us_ = now_us;
    const TrialResult* res_ptr = (state_ == FsmState::RESULT) ? &last_result_ : nullptr;
    hal_->oled_update(
        state_, live_force_n(), cfg_.force_min_n, cfg_.force_max_n, res_ptr
    );
}

void TrialFsm::run_analysis(uint64_t start_us) {
    const uint64_t a_start = hal_ ? hal_->clock_us() : start_us;
    evaluate_trial(trial_id_, cfg_, frames_, frame_count_, win_, last_result_);
    const uint64_t end_us = hal_ ? hal_->clock_us() : a_start;
    const uint64_t dt_us = (end_us >= a_start) ? (end_us - a_start) : 0ull;
    last_result_.analyse_us = static_cast<uint32_t>(dt_us);
    last_result_.analyse_time_ms = static_cast<float>(dt_us) * 1e-3f;
    if (hal_) {
        uint8_t res_buf[RESULT_PACKET_BYTES];
        const size_t n = encode_result_packet(last_result_, res_buf, sizeof(res_buf));
        if (n > 0) {
            hal_->ble_notify_result(res_buf, n);
        }
    }
}

bool TrialFsm::step() {
    if (!hal_) return false;
    const uint64_t now = hal_->clock_us();

    if (state_ == FsmState::IDLE) {
        if (hal_->button_pressed_edge()) {
            start_trial(trial_id_ + 1u);
        }
        return false;
    }
    if (state_ == FsmState::RESULT) {
        if (hal_->button_pressed_edge()) {
            transition_to(FsmState::IDLE, now);
        }
        return false;
    }

    uint16_t rgbc[NUM_CHANNELS] = {0, 0, 0, 0};
    bool opt_valid = false;
    hal_->read_optical_rgbc(rgbc, opt_valid);
    if (!opt_valid) {
        return false;
    }

    float abs_p = 1013.25f;
    float temp_c = 25.0f;
    bool p_fresh = false;
    hal_->read_pressure_temp(abs_p, temp_c, p_fresh);

    float accel[3] = {0.0f, 0.0f, 1.0f};
    float gyro[3] = {0.0f, 0.0f, 0.0f};
    hal_->read_imu(accel, gyro);

    float cold_t = temp_c;
    const bool has_cold = hal_->read_cold_hands_temp(cold_t);
    if (has_cold) temp_c = cold_t;

    const uint64_t expected_period_us = static_cast<uint64_t>(1000000.0f / cfg_.optical_fs_hz);
    const bool missed = (frame_count_ > 0) && ((now - last_sample_us_) > (expected_period_us * 3ull / 2ull));
    if (missed) {
        ++missed_samples_;
    }
    last_sample_us_ = now;

    // LED state that was physically active during this optical integration window
    const bool frame_led_on = current_led_on_;
    if (!frame_led_on) {
        if (state_ == FsmState::BASELINE && dark_pre_captured_ < cfg_.dark_frame_count) {
            ++dark_pre_captured_;
            ambient_sum_hpa_ += static_cast<double>(abs_p);
            ++ambient_count_;
            ambient_pressure_hpa_ = static_cast<float>(ambient_sum_hpa_ / static_cast<double>(ambient_count_));
            win_.ambient_pressure_hpa = ambient_pressure_hpa_;
        } else if (state_ == FsmState::RECORD && post_dark_phase_) {
            ++dark_post_captured_;
        }
    }

    live_pressure_hpa_ = abs_p - ambient_pressure_hpa_;

    if (frame_count_ < MAX_TRIAL_FRAMES) {
        SensorFrame& f = frames_[frame_count_];
        f.seq_no = seq_counter_++;
        f.timestamp_us = now;
        f.pressure_hpa = abs_p;
        f.temp_c = temp_c;
        for (size_t k = 0; k < NUM_CHANNELS; ++k) f.rgbc[k] = rgbc[k];
        for (size_t k = 0; k < 3; ++k) {
            f.accel_g[k] = accel[k];
            f.gyro_dps[k] = gyro[k];
        }
        f.flags = FLAG_NONE;
        if (frame_led_on) f.flags |= FLAG_LED_ON;
        if (missed) f.flags |= FLAG_MISSED_SAMPLE;
        if (p_fresh) f.flags |= FLAG_PRESSURE_FRESH;
        if (has_cold) f.flags |= FLAG_COLD_HANDS_VALID;
        if (state_ == FsmState::RECORD) f.flags |= FLAG_OLED_SILENT;

        uint8_t pkt[FRAME_PACKET_BYTES];
        const size_t n = encode_frame_packet(f, trial_id_, pkt, sizeof(pkt));
        if (n > 0) {
            hal_->ble_notify_frame(pkt, n);
        }
        ++frame_count_;
    }

    const float elapsed_s = static_cast<float>(now - state_enter_us_) * 1e-6f;
    const float live_f = live_force_n();

    switch (state_) {
        case FsmState::BASELINE:
            if (dark_pre_captured_ >= cfg_.dark_frame_count && elapsed_s >= cfg_.baseline_duration_s) {
                win_.baseline_end = frame_count_;
                win_.press_start = frame_count_;
                transition_to(FsmState::PRESS, now);
            }
            break;
        case FsmState::PRESS:
            if (live_f >= cfg_.force_min_n) {
                win_.hold_start = (frame_count_ > 0) ? (frame_count_ - 1u) : 0u;
                transition_to(FsmState::HOLD, now);
            } else if (elapsed_s > 15.0f) {
                // Press timeout -> evaluate and reject via G1
                win_.hold_start = frame_count_;
                win_.hold_end = frame_count_;
                win_.release_onset = frame_count_;
                win_.record_start = frame_count_;
                win_.record_end = frame_count_;
                transition_to(FsmState::ANALYSE, now);
                run_analysis(now);
                transition_to(FsmState::RESULT, hal_->clock_us());
            }
            break;
        case FsmState::HOLD:
            if (elapsed_s >= cfg_.hold_duration_s) {
                win_.hold_end = frame_count_;
                win_.release_onset = frame_count_;
                transition_to(FsmState::RELEASE, now);
            }
            break;
        case FsmState::RELEASE:
            if (live_f < 0.5f * cfg_.force_min_n || elapsed_s >= 1.0f) {
                win_.record_start = (frame_count_ > 0) ? (frame_count_ - 1u) : 0u;
                transition_to(FsmState::RECORD, now);
            }
            break;
        case FsmState::RECORD:
            if (!post_dark_phase_ && elapsed_s >= cfg_.record_duration_s) {
                post_dark_phase_ = true;
            }
            if (dark_post_captured_ >= cfg_.dark_frame_count) {
                win_.record_end = frame_count_;
                current_led_on_ = false;
                hal_->set_led(cfg_.led_mode, false);
                transition_to(FsmState::ANALYSE, now);
                run_analysis(now);
                transition_to(FsmState::RESULT, hal_->clock_us());
            }
            break;
        default:
            break;
    }

    // Update LED for the NEXT integration period
    if (state_ != FsmState::IDLE && state_ != FsmState::ANALYSE && state_ != FsmState::RESULT) {
        const bool next_pre_dark = (state_ == FsmState::BASELINE && dark_pre_captured_ < cfg_.dark_frame_count);
        const bool next_post_dark = (state_ == FsmState::RECORD && post_dark_phase_);
        const bool next_led_on = !(next_pre_dark || next_post_dark) && (cfg_.led_mode != LedMode::OFF);
        if (next_led_on != current_led_on_) {
            current_led_on_ = next_led_on;
            hal_->set_led(cfg_.led_mode, current_led_on_);
        }
    }

    if (state_ != FsmState::RECORD && (now - last_oled_us_) >= 150000ull) {
        refresh_ui(now);
    }
    if ((now - last_ble_us_) >= 100000ull) {
        last_ble_us_ = now;
        uint8_t sbuf[STATE_PACKET_BYTES];
        const uint32_t st_ms = static_cast<uint32_t>((now - state_enter_us_) / 1000ull);
        const size_t n = encode_state_packet(
            state_, trial_id_, compute_config_hash(cfg_), st_ms, live_pressure_hpa_,
            (state_ == FsmState::RESULT) ? last_result_.failed_gate_mask : static_cast<uint16_t>(GATE_NONE),
            sbuf, sizeof(sbuf)
        );
        if (n > 0) hal_->ble_notify_state(sbuf, n);
    }

    return true;
}

}  // namespace qcrt
