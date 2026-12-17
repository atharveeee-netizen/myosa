#include "qcrt/fsm.hpp"
#include "qcrt/protocol.hpp"
#include "qcrt/types.hpp"

#ifdef ARDUINO
#include <Arduino.h>
#include <cmath>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/task.h>
#include "myosa_hal.hpp"

namespace {
qcrt::MyosaHal g_hal;
qcrt::TrialFsm g_fsm;
qcrt::Config g_cfg{};
SemaphoreHandle_t g_fsm_mutex = nullptr;
volatile bool g_dump_requested = false;
volatile uint32_t g_dump_trial_id = 0;

class M3SynthHal final : public qcrt::Hal {
public:
    uint64_t clock_us() override { return synthetic_us_; }
    void step_clock() { synthetic_us_ += 27778ull; }
    bool read_optical_rgbc(uint16_t out_rgbc[qcrt::NUM_CHANNELS], bool& out_valid) override {
        out_valid = true;
        const float t_s = static_cast<float>(synthetic_us_ - start_us_) * 1e-6f;
        const float dark[4] = {18.0f, 22.0f, 15.0f, 35.0f};
        if (!led_on_) {
            for (int k = 0; k < 4; ++k) out_rgbc[k] = static_cast<uint16_t>(dark[k]);
            return true;
        }
        const float base[4] = {2100.0f, 2600.0f, 1650.0f, 4400.0f};
        const float blanch[4] = {780.0f, 1280.0f, 540.0f, 1850.0f};
        const float t_hold = 2.2f;
        const float t_rel = 7.3f;
        float frac = 0.0f;
        if (t_s >= t_hold && t_s < t_rel) frac = 1.0f - std::exp(-(t_s - t_hold) / 0.8f);
        else if (t_s >= t_rel) frac = std::exp(-(t_s - t_rel) / 1.8f);
        for (int k = 0; k < 4; ++k) out_rgbc[k] = static_cast<uint16_t>(dark[k] + base[k] + frac * blanch[k]);
        return true;
    }
    bool read_pressure_temp(float& out_p, float& out_t, bool& out_fresh) override {
        out_fresh = true;
        out_t = 28.5f;
        const float t_s = static_cast<float>(synthetic_us_ - start_us_) * 1e-6f;
        const float target_hpa = 4.2f / 0.071f;
        float g_hpa = 1.5f;
        if (t_s >= 2.15f && t_s < 7.3f) g_hpa = target_hpa;
        else if (t_s >= 7.3f && t_s < 7.38f) g_hpa = 0.25f * target_hpa;
        out_p = 1013.25f + g_hpa;
        return true;
    }
    bool read_imu(float out_a[3], float out_g[3]) override {
        out_a[0] = 0.0f; out_a[1] = 0.0f; out_a[2] = 1.0f;
        out_g[0] = 0.0f; out_g[1] = 0.0f; out_g[2] = 0.0f;
        return true;
    }
    void set_led(qcrt::LedMode, bool on) override { led_on_ = on; }
    bool button_pressed_edge() override {
        const bool p = pending_;
        pending_ = false;
        return p;
    }
    void oled_update(qcrt::FsmState, float, float, float, const qcrt::TrialResult*) override {}
    void ble_notify_state(const uint8_t*, size_t) override {}
    void ble_notify_frame(const uint8_t*, size_t) override {}
    void ble_notify_result(const uint8_t*, size_t) override {}

    void trigger() { pending_ = true; start_us_ = static_cast<uint64_t>(esp_timer_get_time()); synthetic_us_ = start_us_; }

private:
    uint64_t start_us_ = 0;
    uint64_t synthetic_us_ = 0;
    bool led_on_ = false;
    bool pending_ = false;
};

void run_m3_analyse_benchmark() {
    if (!g_fsm_mutex || xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(100)) != pdTRUE) {
        Serial.println("[M3_BENCH] busy: g_fsm_mutex unavailable");
        return;
    }
    M3SynthHal synth;
    g_fsm.init(g_cfg, &synth);
    synth.trigger();
    int64_t t_step0 = 0;
    float analyse_hw_ms = 0.0f;
    for (int i = 0; i < 900; ++i) {
        const qcrt::FsmState prev_state = g_fsm.state();
        t_step0 = esp_timer_get_time();
        g_fsm.step();
        const qcrt::FsmState next_state = g_fsm.state();
        if (prev_state != qcrt::FsmState::RESULT && next_state == qcrt::FsmState::RESULT) {
            analyse_hw_ms = static_cast<float>(esp_timer_get_time() - t_step0) * 1e-3f;
            break;
        }
        synth.step_clock();
    }
    const auto& r = g_fsm.last_result();
    Serial.printf(
        "[M3_BENCH] passed=%d esp32_analyse_ms=%.2f t90_optical=%.3f fit_CI=[%.3f,%.3f]\n",
        r.passed ? 1 : 0, analyse_hw_ms, r.t90_optical_s, r.fit_ci_low_s, r.fit_ci_high_s
    );
    g_fsm.init(g_cfg, &g_hal);
    xSemaphoreGive(g_fsm_mutex);
}

void acq_fsm_task(void* arg) {
    (void)arg;
    TickType_t last_wake = xTaskGetTickCount();
    const TickType_t period_ticks = pdMS_TO_TICKS(28);  // ~36 Hz optical/FSM cadence

    for (;;) {
        vTaskDelayUntil(&last_wake, period_ticks);
        qcrt::ControlCommand cmd{};
        while (g_hal.pop_control_command(cmd)) {
            if (xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(20)) == pdTRUE) {
                switch (cmd.opcode) {
                    case qcrt::BleOpcode::START:
                        if (g_fsm.state() == qcrt::FsmState::RESULT) {
                            g_fsm.abort_trial();
                        }
                        if (g_fsm.state() == qcrt::FsmState::IDLE) {
                            const uint32_t next_id = (cmd.trial_id > 0) ? cmd.trial_id : (g_fsm.trial_id() + 1u);
                            g_fsm.start_trial(next_id);
                        }
                        break;
                    case qcrt::BleOpcode::ABORT:
                        g_fsm.abort_trial();
                        break;
                    case qcrt::BleOpcode::SET_CONFIG:
                        if (cmd.has_config_payload && g_fsm.state() == qcrt::FsmState::IDLE) {
                            g_cfg.hold_duration_s = cmd.hold_duration_s;
                            g_cfg.record_duration_s = cmd.record_duration_s;
                            g_cfg.led_mode = cmd.led_mode;
                            g_cfg.ci_method = cmd.ci_method;
                            g_cfg.enable_g9_cold_hands = cmd.enable_g9_cold_hands;
                            if (qcrt::validate_config(g_cfg)) {
                                g_fsm.set_config(g_cfg);
                            }
                        }
                        break;
                    case qcrt::BleOpcode::REQUEST_DUMP:
                        g_dump_trial_id = cmd.trial_id;
                        g_dump_requested = true;
                        break;
                    case qcrt::BleOpcode::PING: {
                        uint8_t st_buf[qcrt::STATE_PACKET_BYTES];
                        const uint32_t cfg_hash = qcrt::compute_config_hash(g_fsm.config());
                        const size_t n = qcrt::encode_state_packet(
                            g_fsm.state(),
                            g_fsm.trial_id(),
                            cfg_hash,
                            0u,
                            g_fsm.live_pressure_hpa(),
                            g_fsm.last_result().failed_gate_mask,
                            st_buf,
                            sizeof(st_buf)
                        );
                        if (n > 0) g_hal.ble_notify_state(st_buf, n);
                        break;
                    }
                    default:
                        break;
                }
                xSemaphoreGive(g_fsm_mutex);
            }
        }

        if (xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(15)) == pdTRUE) {
            g_fsm.step();
            xSemaphoreGive(g_fsm_mutex);
        }
    }
}

void oled_task(void* arg) {
    (void)arg;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(150));
        if (xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(20)) == pdTRUE) {
            const qcrt::FsmState st = g_fsm.state();
            const float force_n = g_fsm.live_force_n();
            const qcrt::TrialResult res_copy = g_fsm.last_result();
            xSemaphoreGive(g_fsm_mutex);

            if (st != qcrt::FsmState::RECORD) {  // FR-10: strict silent OLED during RECORD
                const qcrt::TrialResult* ptr = (st == qcrt::FsmState::RESULT) ? &res_copy : nullptr;
                g_hal.oled_update(st, force_n, g_cfg.force_min_n, g_cfg.force_max_n, ptr);
            }
        }
    }
}

void ble_task(void* arg) {
    (void)arg;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(25));
        if (g_dump_requested && g_hal.ble_is_connected()) {
            g_dump_requested = false;
            uint32_t tid = 0;
            size_t total_frames = 0;
            if (xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(30)) == pdTRUE) {
                tid = (g_dump_trial_id > 0) ? g_dump_trial_id : g_fsm.trial_id();
                total_frames = g_fsm.frame_count();
                xSemaphoreGive(g_fsm_mutex);
            } else {
                continue;
            }

            uint8_t chunk_buf[160];
            if (total_frames == 0u) {
                const size_t n = qcrt::encode_dump_chunk(
                    tid, 0u, 1u, nullptr, 0u, chunk_buf, sizeof(chunk_buf)
                );
                if (n > 0) g_hal.ble_notify_dump_chunk(chunk_buf, n);
                continue;
            }

            const uint16_t per_chunk = static_cast<uint16_t>(qcrt::DUMP_MAX_FRAMES_PER_CHUNK);
            const uint16_t total_chunks = static_cast<uint16_t>(
                (total_frames + per_chunk - 1u) / per_chunk
            );
            uint8_t chunk_retries = 0;
            for (uint16_t c_idx = 0; c_idx < total_chunks; ++c_idx) {
                if (!g_hal.ble_is_connected() || g_dump_requested) break;
                qcrt::SensorFrame local_frames[qcrt::DUMP_MAX_FRAMES_PER_CHUNK];
                uint16_t cnt = 0;
                bool valid_trial = true;
                if (xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(30)) == pdTRUE) {
                    const uint32_t cur_tid = (g_dump_trial_id > 0) ? g_dump_trial_id : g_fsm.trial_id();
                    const size_t cur_total = g_fsm.frame_count();
                    const qcrt::SensorFrame* frames = g_fsm.frames();
                    const size_t offset = static_cast<size_t>(c_idx) * per_chunk;
                    if (cur_tid != tid || cur_total < total_frames || offset >= cur_total) {
                        valid_trial = false;
                    } else {
                        const size_t avail = cur_total - offset;
                        cnt = static_cast<uint16_t>((avail < per_chunk) ? avail : per_chunk);
                        for (uint16_t i = 0; i < cnt; ++i) {
                            local_frames[i] = frames[offset + i];
                        }
                    }
                    xSemaphoreGive(g_fsm_mutex);
                } else {
                    if (++chunk_retries < 5u) {
                        --c_idx;
                        vTaskDelay(pdMS_TO_TICKS(10));
                    }
                    continue;
                }
                chunk_retries = 0;
                if (!valid_trial || cnt == 0u) break;
                const size_t n = qcrt::encode_dump_chunk(
                    tid, c_idx, total_chunks, local_frames, cnt, chunk_buf, sizeof(chunk_buf)
                );
                if (n > 0) {
                    g_hal.ble_notify_dump_chunk(chunk_buf, n);
                    vTaskDelay(pdMS_TO_TICKS(35));
                }
            }
        }
    }
}
}  // namespace

void setup() {
    Serial.begin(115200);
    g_fsm_mutex = xSemaphoreCreateMutex();
    g_hal.begin(g_cfg);
    g_fsm.init(g_cfg, &g_hal);
    Serial.println(qcrt::MANDATORY_DISCLAIMER);

    xTaskCreatePinnedToCore(acq_fsm_task, "qcrt_acq_fsm", 12288, nullptr, 3, nullptr, 1);
    xTaskCreatePinnedToCore(oled_task, "qcrt_oled", 4096, nullptr, 1, nullptr, 0);
    xTaskCreatePinnedToCore(ble_task, "qcrt_ble", 4096, nullptr, 2, nullptr, 0);
}

size_t getArduinoLoopTaskStackSize(void) {
    return 12288;
}

void loop() {
    if (Serial.available() > 0) {
        const int ch = Serial.read();
        if (ch == 'b' || ch == 'B') {
            run_m3_analyse_benchmark();
        }
    }
    vTaskDelay(pdMS_TO_TICKS(100));
}

#else
#include <cstdio>
#include "sim_hal.hpp"

int main() {
    qcrt::Config cfg{};
    qcrt::SimHal sim;
    sim.configure_scenario(1.8f, 4.2f, 5.0f, false);

    qcrt::TrialFsm fsm;
    fsm.init(cfg, &sim);
    sim.trigger_button();

    for (int tick = 0; tick < 1000; ++tick) {
        fsm.step();
        if (fsm.state() == qcrt::FsmState::RESULT) {
            break;
        }
        sim.advance_to_next_tick();
    }

    const auto& r = fsm.last_result();
    std::printf("State=%s Passed=%d Primary=%s t90_optical=%.3fs fit_CI=[%.3f, %.3f] OLED_in_RECORD=%d\n",
        qcrt::state_name(fsm.state()),
        r.passed ? 1 : 0,
        qcrt::channel_name(r.primary_channel),
        r.t90_optical_s,
        r.fit_ci_low_s,
        r.fit_ci_high_s,
        sim.oled_written_during_record() ? 1 : 0);
    std::printf("%s\n", qcrt::MANDATORY_DISCLAIMER);
    return (r.passed && !sim.oled_written_during_record()) ? 0 : 1;
}
#endif
