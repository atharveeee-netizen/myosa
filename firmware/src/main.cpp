#include "qcrt/fsm.hpp"
#include "qcrt/protocol.hpp"
#include "qcrt/self_check.hpp"
#include "qcrt/types.hpp"

#ifdef ARDUINO
#include <Arduino.h>
#include <cmath>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/semphr.h>
#include <freertos/task.h>
#include "myosa_hal.hpp"

namespace {
qcrt::MyosaHal g_hal;
qcrt::TrialFsm g_fsm;
qcrt::Config g_cfg{};
SemaphoreHandle_t g_fsm_mutex = nullptr;
TaskHandle_t g_acq_task_handle = nullptr;
TaskHandle_t g_oled_task_handle = nullptr;
TaskHandle_t g_ble_task_handle = nullptr;
volatile bool g_dump_requested = false;
volatile uint32_t g_dump_trial_id = 0;

#ifdef QCRT_SERIAL_LOG
struct SerialFrameLog {
    uint32_t trial_id;
    uint32_t seq_no;
    uint64_t timestamp_us;
    float pressure_hpa;
    float temp_c;
    uint16_t rgbc[qcrt::NUM_CHANNELS];
    float accel_g[3];
    float gyro_dps[3];
    uint8_t flags;
};

QueueHandle_t g_serial_frame_queue = nullptr;
#endif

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
    uint32_t analyse_us = 0;
    float analyse_hw_ms = 0.0f;
    for (int i = 0; i < 900; ++i) {
        const qcrt::FsmState prev_state = g_fsm.state();
        t_step0 = esp_timer_get_time();
        g_fsm.step();
        const qcrt::FsmState next_state = g_fsm.state();
        if (prev_state != qcrt::FsmState::RESULT && next_state == qcrt::FsmState::RESULT) {
            const int64_t dt_us = esp_timer_get_time() - t_step0;
            analyse_us = (dt_us > 0) ? static_cast<uint32_t>(dt_us) : 0u;
            analyse_hw_ms = static_cast<float>(analyse_us) * 1e-3f;
            break;
        }
        synth.step_clock();
    }
    const auto& r = g_fsm.last_result();
    Serial.printf(
        "[M3_BENCH] passed=%d analyse_us=%lu esp32_analyse_ms=%.2f t90_optical=%.3f fit_CI=[%.3f,%.3f]\n",
        r.passed ? 1 : 0,
        static_cast<unsigned long>(analyse_us),
        analyse_hw_ms,
        r.t90_optical_s,
        r.fit_ci_low_s,
        r.fit_ci_high_s
    );
    g_fsm.init(g_cfg, &g_hal);
    xSemaphoreGive(g_fsm_mutex);
}

void run_m3_i2c_diagnostic() {
    if (!g_fsm_mutex || xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(100)) != pdTRUE) {
        Serial.println("[I2C_DIAG] busy: g_fsm_mutex unavailable");
        return;
    }
    if (g_fsm.state() != qcrt::FsmState::IDLE) {
        Serial.println("[I2C_DIAG] busy: trial active");
        xSemaphoreGive(g_fsm_mutex);
        return;
    }
    qcrt::I2cDiagReport rep{};
    const bool ran = g_hal.run_i2c_diagnostic(rep);
    if (!ran) {
        Serial.println("[I2C_DIAG] error=i2c_lock_failed");
    } else {
        Serial.printf(
            "[I2C_DIAG] clock_hz=%lu apds=%d(id=0x%02X) bmp=%d(id=0x%02X) mpu=%d(0x%02X,who=0x%02X) oled=%d(0x3C) reads=%u nacks=%u read_min_us=%lu read_mean_us=%lu read_max_us=%lu cadence_frames=%u cadence_hz=%.2f cadence_missed=%u\n",
            static_cast<unsigned long>(rep.clock_hz),
            rep.apds_ack ? 1 : 0,
            rep.apds_id,
            rep.bmp_ack ? 1 : 0,
            rep.bmp_id,
            rep.mpu_ack ? 1 : 0,
            rep.mpu_addr,
            rep.mpu_who,
            rep.oled_ack ? 1 : 0,
            static_cast<unsigned>(rep.reads_attempted),
            static_cast<unsigned>(rep.nacks),
            static_cast<unsigned long>(rep.read_min_us),
            static_cast<unsigned long>(rep.read_mean_us),
            static_cast<unsigned long>(rep.read_max_us),
            static_cast<unsigned>(rep.cadence_frames),
            rep.cadence_hz,
            static_cast<unsigned>(rep.cadence_missed)
        );
    }
    g_fsm.init(g_cfg, &g_hal);
    xSemaphoreGive(g_fsm_mutex);
}

void run_m3_dark_check() {
    if (!g_fsm_mutex || xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(100)) != pdTRUE) {
        Serial.println("[BOOT_CHECK] busy: g_fsm_mutex unavailable");
        return;
    }
    if (g_fsm.state() != qcrt::FsmState::IDLE) {
        Serial.println("[BOOT_CHECK] busy: trial active");
        xSemaphoreGive(g_fsm_mutex);
        return;
    }
    const qcrt::StartupSelfCheckResult boot_chk = qcrt::run_startup_self_check(g_cfg, g_hal);
    g_hal.set_boot_status(boot_chk.status);
    Serial.printf(
        "[BOOT_CHECK] device_status=%s nvs_loaded=%d nvs_saved=%d dark_c=%u dark_r=%u dark_g=%u dark_b=%u\n",
        qcrt::device_health_status_name(boot_chk.status),
        boot_chk.nvs_loaded ? 1 : 0,
        boot_chk.nvs_saved ? 1 : 0,
        static_cast<unsigned>(boot_chk.measured_dark_rgbc[3]),
        static_cast<unsigned>(boot_chk.measured_dark_rgbc[0]),
        static_cast<unsigned>(boot_chk.measured_dark_rgbc[1]),
        static_cast<unsigned>(boot_chk.measured_dark_rgbc[2])
    );
    xSemaphoreGive(g_fsm_mutex);
}

void run_m3_stress_diagnostic() {
    if (!g_fsm_mutex || xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(100)) != pdTRUE) {
        Serial.println("[M3_STRESS] busy: g_fsm_mutex unavailable");
        return;
    }
    if (g_fsm.state() != qcrt::FsmState::IDLE) {
        Serial.println("[M3_STRESS] busy: trial active");
        xSemaphoreGive(g_fsm_mutex);
        return;
    }
    qcrt::StressDiagReport rep{};
    const bool ok = g_hal.run_20s_stress_diagnostic(rep);
    if (!ok) {
        Serial.println("[M3_STRESS] error=diag_failed");
    } else {
        const unsigned acq_hwm = g_acq_task_handle ? static_cast<unsigned>(uxTaskGetStackHighWaterMark(g_acq_task_handle)) : 0u;
        const unsigned oled_hwm = g_oled_task_handle ? static_cast<unsigned>(uxTaskGetStackHighWaterMark(g_oled_task_handle)) : 0u;
        const unsigned ble_hwm = g_ble_task_handle ? static_cast<unsigned>(uxTaskGetStackHighWaterMark(g_ble_task_handle)) : 0u;
        Serial.printf(
            "[M3_STRESS] frames=%u missed=%u i2c_err=%u hz=%.2f dark_c=%.2f(sd=%.2f) lit_c=%.2f(sd=%.2f) lit_rgbc=%.1f/%.1f/%.1f/%.1f std_rgbc=%.2f/%.2f/%.2f/%.2f p_hpa=%.2f(sd=%.3f) temp_c=%.2f acc_rms=%.4f gyr_rms=%.3f heap_free=%lu heap_min=%lu hwm_acq=%u hwm_oled=%u hwm_ble=%u\n",
            static_cast<unsigned>(rep.frames_total),
            static_cast<unsigned>(rep.missed_samples),
            static_cast<unsigned>(rep.i2c_errors),
            rep.cadence_hz,
            rep.dark_mean[3],
            rep.dark_std[3],
            rep.lit_mean[3],
            rep.lit_std[3],
            rep.lit_mean[0],
            rep.lit_mean[1],
            rep.lit_mean[2],
            rep.lit_mean[3],
            rep.lit_std[0],
            rep.lit_std[1],
            rep.lit_std[2],
            rep.lit_std[3],
            rep.press_mean_hpa,
            rep.press_std_hpa,
            rep.temp_mean_c,
            rep.accel_rms_g,
            rep.gyro_rms_dps,
            static_cast<unsigned long>(rep.free_heap_bytes),
            static_cast<unsigned long>(rep.min_free_heap_bytes),
            acq_hwm,
            oled_hwm,
            ble_hwm
        );
    }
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
                        if (cmd.has_config_payload &&
                            (g_fsm.state() == qcrt::FsmState::IDLE || g_fsm.state() == qcrt::FsmState::RESULT)) {
                            if (g_fsm.state() == qcrt::FsmState::RESULT) {
                                g_fsm.abort_trial();
                            }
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

        bool has_new_result = false;
        qcrt::TrialResult result_snap{};
#ifdef QCRT_SERIAL_LOG
        bool has_new_frame = false;
        SerialFrameLog frame_snap{};
#endif

        if (xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(15)) == pdTRUE) {
            const qcrt::FsmState prev_st = g_fsm.state();
            const size_t prev_cnt = g_fsm.frame_count();
            g_fsm.step();
#ifdef QCRT_SERIAL_LOG
            const size_t cur_cnt = g_fsm.frame_count();
            if (cur_cnt > prev_cnt && cur_cnt > 0u) {
                const auto& fr = g_fsm.frames()[cur_cnt - 1u];
                frame_snap.trial_id = g_fsm.trial_id();
                frame_snap.seq_no = fr.seq_no;
                frame_snap.timestamp_us = fr.timestamp_us;
                frame_snap.pressure_hpa = fr.pressure_hpa;
                frame_snap.temp_c = fr.temp_c;
                for (size_t k = 0; k < qcrt::NUM_CHANNELS; ++k) {
                    frame_snap.rgbc[k] = fr.rgbc[k];
                }
                for (size_t k = 0; k < 3; ++k) {
                    frame_snap.accel_g[k] = fr.accel_g[k];
                    frame_snap.gyro_dps[k] = fr.gyro_dps[k];
                }
                frame_snap.flags = fr.flags;
                has_new_frame = true;
            }
#else
            (void)prev_cnt;
#endif
            const qcrt::FsmState next_st = g_fsm.state();
            if (prev_st != qcrt::FsmState::RESULT && next_st == qcrt::FsmState::RESULT) {
                result_snap = g_fsm.last_result();
                has_new_result = true;
            }
            xSemaphoreGive(g_fsm_mutex);
        }

#ifdef QCRT_SERIAL_LOG
        if (has_new_frame && g_serial_frame_queue) {
            xQueueSend(g_serial_frame_queue, &frame_snap, 0);
        }
#endif
        if (has_new_result) {
            // Report only measured ANALYSE duration from core FSM (0 indicates unmeasured; host stores null).
            const unsigned long hw_analyse_us = static_cast<unsigned long>(result_snap.analyse_us);
            Serial.printf(
                "QCRT_RESULT trial_id=%lu passed=%d quality=%s t90_optical=%.4f fit_ci_low=%.4f fit_ci_high=%.4f analyse_us=%lu config_hash=0x%08lx failed_gate_mask=0x%04x primary_failed_gate=%s primary_channel=%s t0_s=%.4f algo_version=%s\n",
                static_cast<unsigned long>(result_snap.trial_id),
                result_snap.passed ? 1 : 0,
                qcrt::quality_label_name(result_snap.quality_label),
                result_snap.t90_optical_s,
                result_snap.fit_ci_low_s,
                result_snap.fit_ci_high_s,
                hw_analyse_us,
                static_cast<unsigned long>(result_snap.config_hash),
                static_cast<unsigned>(result_snap.failed_gate_mask),
                qcrt::gate_name(result_snap.primary_failed_gate),
                qcrt::channel_name(result_snap.primary_channel),
                result_snap.t0_s,
                result_snap.algo_version
            );
        }
    }
}

void oled_task(void* arg) {
    (void)arg;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(150));
        if (xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(20)) == pdTRUE) {
            const qcrt::FsmState st = g_fsm.state();
            if (st != qcrt::FsmState::RECORD) {  // FR-10: strict silent OLED during RECORD
                const float force_n = g_fsm.live_force_n();
                const qcrt::TrialResult res_copy = g_fsm.last_result();
                const qcrt::TrialResult* ptr = (st == qcrt::FsmState::RESULT) ? &res_copy : nullptr;
                g_hal.oled_update(st, force_n, g_cfg.force_min_n, g_cfg.force_max_n, ptr);
            }
            xSemaphoreGive(g_fsm_mutex);
        }
    }
}

void ble_task(void* arg) {
    (void)arg;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(25));
        if (g_dump_requested && g_hal.ble_is_connected()) {
            uint32_t tid = 0;
            size_t total_frames = 0;
            if (xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(150)) == pdTRUE) {
                g_dump_requested = false;
                tid = g_fsm.trial_id();
                if (g_dump_trial_id != 0u && g_dump_trial_id != tid) {
                    total_frames = 0u;
                    tid = g_dump_trial_id;
                } else {
                    total_frames = g_fsm.frame_count();
                }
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

            const uint16_t mtu = g_hal.ble_mtu();
            const uint16_t att_payload = (mtu > 20u) ? static_cast<uint16_t>(mtu - 3u) : 20u;
            const uint16_t mtu_items = (att_payload > 14u)
                ? static_cast<uint16_t>((att_payload - 14u) / qcrt::DUMP_ITEM_BYTES)
                : 1u;
            const uint16_t per_chunk = static_cast<uint16_t>(
                (mtu_items >= qcrt::DUMP_MAX_FRAMES_PER_CHUNK)
                    ? qcrt::DUMP_MAX_FRAMES_PER_CHUNK
                    : ((mtu_items >= 1u) ? mtu_items : 1u)
            );
            const uint16_t total_chunks = static_cast<uint16_t>(
                (total_frames + per_chunk - 1u) / per_chunk
            );
            uint8_t chunk_retries = 0;
            for (uint16_t c_idx = 0; c_idx < total_chunks; ++c_idx) {
                if (!g_hal.ble_is_connected() || g_dump_requested) break;
                qcrt::SensorFrame local_frames[qcrt::DUMP_MAX_FRAMES_PER_CHUNK];
                uint16_t cnt = 0;
                bool valid_trial = true;
                if (xSemaphoreTake(g_fsm_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                    const uint32_t cur_tid = g_fsm.trial_id();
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
#ifdef QCRT_SERIAL_LOG
void serial_log_task(void* arg) {
    (void)arg;
    SerialFrameLog rec{};
    for (;;) {
        if (g_serial_frame_queue && xQueueReceive(g_serial_frame_queue, &rec, portMAX_DELAY) == pdTRUE) {
            Serial.printf(
                "QCRT_FRAME,%lu,%lu,%llu,%.3f,%.2f,%u,%u,%u,%u,%u,%.4f,%.4f,%.4f,%.3f,%.3f,%.3f\n",
                static_cast<unsigned long>(rec.trial_id),
                static_cast<unsigned long>(rec.seq_no),
                static_cast<unsigned long long>(rec.timestamp_us),
                rec.pressure_hpa,
                rec.temp_c,
                static_cast<unsigned>(rec.rgbc[0]),
                static_cast<unsigned>(rec.rgbc[1]),
                static_cast<unsigned>(rec.rgbc[2]),
                static_cast<unsigned>(rec.rgbc[3]),
                static_cast<unsigned>(rec.flags),
                rec.accel_g[0],
                rec.accel_g[1],
                rec.accel_g[2],
                rec.gyro_dps[0],
                rec.gyro_dps[1],
                rec.gyro_dps[2]
            );
        } else {
            vTaskDelay(pdMS_TO_TICKS(50));
        }
    }
}
#endif
}  // namespace

void setup() {
    Serial.begin(115200);
    g_fsm_mutex = xSemaphoreCreateMutex();
#ifdef QCRT_SERIAL_LOG
    g_serial_frame_queue = xQueueCreate(64, sizeof(SerialFrameLog));
#endif
    g_hal.begin(g_cfg);
    const qcrt::StartupSelfCheckResult boot_chk = qcrt::run_startup_self_check(g_cfg, g_hal);
    g_hal.set_boot_status(boot_chk.status);
    Serial.printf(
        "[BOOT_CHECK] device_status=%s nvs_loaded=%d nvs_saved=%d dark_c=%u dark_r=%u dark_g=%u dark_b=%u\n",
        qcrt::device_health_status_name(boot_chk.status),
        boot_chk.nvs_loaded ? 1 : 0,
        boot_chk.nvs_saved ? 1 : 0,
        static_cast<unsigned>(boot_chk.measured_dark_rgbc[3]),
        static_cast<unsigned>(boot_chk.measured_dark_rgbc[0]),
        static_cast<unsigned>(boot_chk.measured_dark_rgbc[1]),
        static_cast<unsigned>(boot_chk.measured_dark_rgbc[2])
    );
    g_fsm.init(g_cfg, &g_hal);
    Serial.println(qcrt::MANDATORY_DISCLAIMER);

    xTaskCreatePinnedToCore(acq_fsm_task, "qcrt_acq_fsm", 12288, nullptr, 3, &g_acq_task_handle, 1);
    xTaskCreatePinnedToCore(oled_task, "qcrt_oled", 4096, nullptr, 1, &g_oled_task_handle, 0);
    xTaskCreatePinnedToCore(ble_task, "qcrt_ble", 4096, nullptr, 2, &g_ble_task_handle, 0);
#ifdef QCRT_SERIAL_LOG
    xTaskCreatePinnedToCore(serial_log_task, "qcrt_serial_log", 4096, nullptr, 1, nullptr, 0);
#endif
}

size_t getArduinoLoopTaskStackSize(void) {
    return 12288;
}

void loop() {
    if (Serial.available() > 0) {
        const int ch = Serial.read();
        if (ch == 'b' || ch == 'B') {
            run_m3_analyse_benchmark();
        } else if (ch == 'i' || ch == 'I') {
            run_m3_i2c_diagnostic();
        } else if (ch == 'd' || ch == 'D') {
            run_m3_dark_check();
        } else if (ch == 's' || ch == 'S') {
            run_m3_stress_diagnostic();
        } else if (ch == '?' || ch == 'h' || ch == 'H') {
            Serial.println("[M3_HELP] commands: b=analyse_bench i=i2c_400k_1000reads_cadence d=boot_dark_check s=20s_stress_noise");
        }
    }
    vTaskDelay(pdMS_TO_TICKS(100));
}

#elif !defined(UNIT_TEST)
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
