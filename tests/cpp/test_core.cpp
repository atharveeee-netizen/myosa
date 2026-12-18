#include "qcrt/types.hpp"
#include "qcrt/config.hpp"
#include "qcrt/dsp.hpp"
#include "qcrt/bootstrap.hpp"
#include "qcrt/gates.hpp"
#include "qcrt/fsm.hpp"
#include "qcrt/protocol.hpp"
#include "qcrt/self_check.hpp"
#include "../../firmware/include/sim_hal.hpp"

#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace {

constexpr float LN10_VAL = 2.30258509f;

struct SyntheticTrial {
    qcrt::SensorFrame frames[qcrt::MAX_TRIAL_FRAMES];
    size_t count = 0;
    qcrt::TrialWindowIndices win{};
};

SyntheticTrial make_nominal_trial(float true_tau_s = 1.6f, float press_n = 4.2f, float hold_s = 5.0f) {
    SyntheticTrial st{};
    const qcrt::Config cfg{};
    const float dt_s = 1.0f / 36.0f;
    const uint64_t dt_us = 27778ull;
    const float p_amb = 1013.25f;
    st.win.ambient_pressure_hpa = p_amb;

    const float dark[4] = {20.0f, 25.0f, 18.0f, 40.0f};
    const float base[4] = {2100.0f, 2600.0f, 1700.0f, 4200.0f};
    const float blanch[4] = {750.0f, 1300.0f, 520.0f, 1800.0f};

    size_t idx = 0;
    auto push_frame = [&](float p_gauge_hpa, bool led_on, float blanch_frac, float temp_c = 29.0f, bool cold_valid = false) {
        assert(idx < qcrt::MAX_TRIAL_FRAMES);
        qcrt::SensorFrame& f = st.frames[idx];
        f.seq_no = static_cast<uint32_t>(idx);
        f.timestamp_us = static_cast<uint64_t>(idx) * dt_us;
        f.pressure_hpa = p_amb + p_gauge_hpa;
        f.temp_c = temp_c;
        f.accel_g[0] = 0.0f;
        f.accel_g[1] = 0.0f;
        f.accel_g[2] = 1.0f;
        f.gyro_dps[0] = 0.0f;
        f.gyro_dps[1] = 0.0f;
        f.gyro_dps[2] = 0.0f;
        f.flags = qcrt::FLAG_PRESSURE_FRESH | qcrt::FLAG_SIMULATED;
        if (led_on) f.flags |= qcrt::FLAG_LED_ON;
        if (cold_valid) f.flags |= qcrt::FLAG_COLD_HANDS_VALID;
        for (int k = 0; k < 4; ++k) {
            const float v = led_on ? (dark[k] + base[k] + blanch_frac * blanch[k]) : dark[k];
            f.rgbc[k] = static_cast<uint16_t>(v);
        }
        ++idx;
    };

    st.win.baseline_start = idx;
    for (int i = 0; i < 4; ++i) push_frame(1.0f, false, 0.0f);
    for (int i = 0; i < 68; ++i) push_frame(1.5f, true, 0.0f);
    st.win.baseline_end = idx;

    st.win.press_start = idx;
    const float target_hpa = cfg.force_to_hpa(press_n);
    for (int i = 0; i < 6; ++i) {
        const float frac = static_cast<float>(i + 1) / 6.0f;
        push_frame(frac * target_hpa, true, 0.05f * frac);
    }

    st.win.hold_start = idx;
    const int hold_frames = static_cast<int>(hold_s * 36.0f);
    for (int i = 0; i < hold_frames; ++i) {
        const float t_h = static_cast<float>(i) * dt_s;
        const float b = 1.0f - std::exp(-t_h / 0.8f);
        push_frame(target_hpa, true, b);
    }
    st.win.hold_end = idx;

    st.win.release_onset = idx;
    push_frame(0.75f * target_hpa, true, 1.0f);
    push_frame(0.35f * target_hpa, true, 1.0f);
    st.win.record_start = idx;

    const int rec_frames = 360;  // 10 s
    for (int i = 0; i < rec_frames; ++i) {
        const float t_r = static_cast<float>(i) * dt_s;
        const float b = std::exp(-t_r / true_tau_s);
        push_frame(1.5f, true, b);
    }
    for (int i = 0; i < 4; ++i) push_frame(1.5f, false, 0.0f);
    st.win.record_end = idx;
    st.count = idx;
    return st;
}

void test_fr01_to_fr09_nominal_and_gates() {
    // FR-01..FR-09, NFR-07: nominal pass + primary channel selection + pass/fail for all G1..G9
    const qcrt::Config cfg{};
    assert(qcrt::validate_config(cfg));
    assert(std::strcmp(qcrt::MANDATORY_DISCLAIMER,
        "Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.") == 0);

    // 1. Nominal passing trial
    {
        auto st = make_nominal_trial(1.8f, 4.2f, 5.0f);
        qcrt::TrialResult res{};
        qcrt::evaluate_trial(1, cfg, st.frames, st.count, st.win, res);
        assert(res.passed);
        assert(res.has_headline);
        assert(res.failed_gate_mask == qcrt::GATE_NONE);
        assert(res.primary_channel == qcrt::ChannelId::C);  // highest contrast (1800)
        assert(std::fabs(res.t90_optical_s - 1.8f * LN10_VAL) < 0.25f);
        assert(res.fit_ci_low_s > 0.0f && res.fit_ci_high_s >= res.fit_ci_low_s);
        assert(res.config_hash == qcrt::compute_config_hash(cfg));
    assert(std::strcmp(qcrt::ALGO_VERSION, "1.0.0") == 0);
    assert(std::strcmp(res.algo_version, qcrt::ALGO_VERSION) == 0);
    }

    // 2. Gate G1 fail: loose press (1.5 N) and preload violation
    {
        auto st = make_nominal_trial(1.8f, 1.5f, 5.0f);
        qcrt::TrialResult res{};
        qcrt::evaluate_trial(2, cfg, st.frames, st.count, st.win, res);
        assert(!res.passed);
        assert(!res.has_headline);
        assert((res.failed_gate_mask & qcrt::GATE_G1_PRESS) != 0);
        assert(res.primary_failed_gate == 1);
    }

    // 3. Gate G2 fail: incomplete hold (2.0 s < 5.0 s)
    {
        auto st = make_nominal_trial(1.8f, 4.2f, 2.0f);
        qcrt::TrialResult res{};
        qcrt::evaluate_trial(3, cfg, st.frames, st.count, st.win, res);
        assert(!res.passed);
        assert((res.failed_gate_mask & qcrt::GATE_G2_HOLD) != 0);
    }

    // 4. Gate G3 fail: slow release > 0.30 s
    {
        auto st = make_nominal_trial(1.8f, 4.2f, 5.0f);
        for (size_t i = st.win.release_onset; i < st.win.release_onset + 18 && i < st.count; ++i) {
            st.frames[i].pressure_hpa = st.win.ambient_pressure_hpa + 55.0f;
        }
        qcrt::TrialResult res{};
        qcrt::evaluate_trial(4, cfg, st.frames, st.count, st.win, res);
        assert(!res.passed);
        assert((res.failed_gate_mask & qcrt::GATE_G3_RELEASE) != 0);
    }

    // 5. Gate G4 fail: table tap / motion
    {
        auto st = make_nominal_trial(1.8f, 4.2f, 5.0f);
        for (size_t i = st.win.record_start + 20; i < st.win.record_start + 80; ++i) {
            st.frames[i].accel_g[0] = (i % 2 == 0) ? 0.35f : -0.35f;
            st.frames[i].gyro_dps[1] = 35.0f;
        }
        qcrt::TrialResult res{};
        qcrt::evaluate_trial(5, cfg, st.frames, st.count, st.win, res);
        assert(!res.passed);
        assert((res.failed_gate_mask & qcrt::GATE_G4_MOTION) != 0);
    }

    // 6. Gate G5 fail: light leak in dark frames
    {
        auto st = make_nominal_trial(1.8f, 4.2f, 5.0f);
        for (size_t i = 0; i < st.count; ++i) {
            if ((st.frames[i].flags & qcrt::FLAG_LED_ON) == 0) {
                for (int k = 0; k < 4; ++k) st.frames[i].rgbc[k] = 2000;
            }
        }
        qcrt::TrialResult res{};
        qcrt::evaluate_trial(6, cfg, st.frames, st.count, st.win, res);
        assert(!res.passed);
        assert((res.failed_gate_mask & qcrt::GATE_G5_DARK) != 0);
    }

    // 7. Gate G6 fail: optical clipping >= 80% FS (9225 * 0.8 = 7380)
    {
        auto st = make_nominal_trial(1.8f, 4.2f, 5.0f);
        for (size_t i = 0; i < st.count; ++i) {
            for (int k = 0; k < 4; ++k) st.frames[i].rgbc[k] = 8500;
        }
        qcrt::TrialResult res{};
        qcrt::evaluate_trial(7, cfg, st.frames, st.count, st.win, res);
        assert(!res.passed);
        assert((res.failed_gate_mask & qcrt::GATE_G6_CLIPPING) != 0);
    }

    // 8. Gate G7 fail: insufficient blanch contrast
    {
        auto st = make_nominal_trial(1.8f, 4.2f, 5.0f);
        for (size_t i = st.win.hold_start; i < st.count; ++i) {
            if ((st.frames[i].flags & qcrt::FLAG_LED_ON) != 0) {
                st.frames[i].rgbc[0] = 2125;
                st.frames[i].rgbc[1] = 2630;
                st.frames[i].rgbc[2] = 1720;
                st.frames[i].rgbc[3] = 4245;
            }
        }
        qcrt::TrialResult res{};
        qcrt::evaluate_trial(8, cfg, st.frames, st.count, st.win, res);
        assert(!res.passed);
        assert((res.failed_gate_mask & qcrt::GATE_G7_CONTRAST) != 0);
    }

    // 9. Gate G8 fail: corrupted/non-exponential recovery curve
    {
        auto st = make_nominal_trial(1.8f, 4.2f, 5.0f);
        for (size_t i = st.win.record_start + 5; i < st.win.record_end - 4; ++i) {
            if ((st.frames[i].flags & qcrt::FLAG_LED_ON) != 0) {
                const float osc = ((i % 4) < 2) ? 1.0f : 0.0f;
                st.frames[i].rgbc[0] = static_cast<uint16_t>(2120.0f + osc * 750.0f);
                st.frames[i].rgbc[1] = static_cast<uint16_t>(2625.0f + osc * 1300.0f);
                st.frames[i].rgbc[2] = static_cast<uint16_t>(1718.0f + osc * 520.0f);
                st.frames[i].rgbc[3] = static_cast<uint16_t>(4240.0f + osc * 1800.0f);
            }
        }
        qcrt::TrialResult res{};
        qcrt::evaluate_trial(9, cfg, st.frames, st.count, st.win, res);
        assert(!res.passed);
        assert((res.failed_gate_mask & qcrt::GATE_G8_FIT) != 0);
    }

    // 10. Gate G9 optional cold-hands: off by default, fails when enabled and temp < 28 C
    {
        auto st = make_nominal_trial(1.8f, 4.2f, 5.0f);
        for (size_t i = 0; i < st.count; ++i) {
            st.frames[i].temp_c = 22.5f;
            st.frames[i].flags |= qcrt::FLAG_COLD_HANDS_VALID;
        }
        qcrt::TrialResult res_off{};
        qcrt::evaluate_trial(10, cfg, st.frames, st.count, st.win, res_off);
        assert(res_off.passed);

        qcrt::Config cfg_g9 = cfg;
        cfg_g9.enable_g9_cold_hands = true;
        qcrt::TrialResult res_on{};
        qcrt::evaluate_trial(11, cfg_g9, st.frames, st.count, st.win, res_on);
        assert(!res_on.passed);
        assert((res_on.failed_gate_mask & qcrt::GATE_G9_COLD_HANDS) != 0);
    }
}

void test_fr01_fsm_hal_and_oled_silent_in_record() {
    // FR-01, FR-10, FR-13: Full 8-state FSM run via SimHal + abort from active state
    qcrt::Config cfg{};
    qcrt::SimHal sim;
    sim.configure_scenario(1.7f, 4.2f, 5.0f, false);

    qcrt::TrialFsm fsm;
    fsm.init(cfg, &sim);
    assert(fsm.state() == qcrt::FsmState::IDLE);

    sim.trigger_button();
    for (int i = 0; i < 1000; ++i) {
        fsm.step();
        if (fsm.state() == qcrt::FsmState::RESULT) break;
        sim.advance_to_next_tick();
    }
    assert(fsm.state() == qcrt::FsmState::RESULT);
    assert(!sim.oled_written_during_record());
    assert(fsm.last_result().passed);
    assert(sim.frame_packets_sent() > 200);
    assert(sim.result_packets_sent() == 1);

    // Abort legality from active state
    sim.trigger_button();
    fsm.step();
    assert(fsm.state() == qcrt::FsmState::IDLE);
    assert(fsm.start_trial(99));
    assert(fsm.state() == qcrt::FsmState::BASELINE);
    fsm.abort_trial();
    assert(fsm.state() == qcrt::FsmState::IDLE);
}

void test_fr11_crc_and_frame_packet_roundtrip() {
    // FR-11, FR-23: CRC-16/CCITT-FALSE and frame encode/decode
    const char* vec = "123456789";
    const uint16_t crc = qcrt::crc16_ccitt(reinterpret_cast<const uint8_t*>(vec), 9);
    assert(crc == 0x29B1u);

    qcrt::SensorFrame f{};
    f.seq_no = 42;
    f.timestamp_us = 123456789ull;
    f.pressure_hpa = 1083.5f;
    f.temp_c = 27.34f;
    f.rgbc[0] = 1234; f.rgbc[1] = 2345; f.rgbc[2] = 987; f.rgbc[3] = 4567;
    f.flags = qcrt::FLAG_LED_ON | qcrt::FLAG_PRESSURE_FRESH;

    uint8_t buf[qcrt::FRAME_PACKET_BYTES];
    const size_t n = qcrt::encode_frame_packet(f, 777u, buf, sizeof(buf));
    assert(n == qcrt::FRAME_PACKET_BYTES);

    qcrt::SensorFrame dec{};
    uint32_t tid = 0;
    assert(qcrt::decode_frame_packet(buf, n, tid, dec));
    assert(tid == 777u);
    assert(dec.seq_no == 42u);
    assert(dec.timestamp_us == 123456789ull);
    assert(std::fabs(dec.pressure_hpa - 1083.5f) < 1e-4f);
    assert(dec.rgbc[1] == 2345u);
    assert(dec.flags == f.flags);

    // Corrupt bit -> CRC fails
    buf[10] ^= 0x01u;
    assert(!qcrt::decode_frame_packet(buf, n, tid, dec));
    assert(!qcrt::decode_frame_packet(buf, 4, tid, dec));

    // Chunked dump encode + decode validation
    uint8_t chunk[256];
    const size_t cn = qcrt::encode_dump_chunk(777u, 0, 1, &f, 1, chunk, sizeof(chunk));
    assert(cn == qcrt::DUMP_CHUNK_HEADER_BYTES + 26u + 2u);
    assert(qcrt::encode_dump_chunk(777u, 0, 1, &f, 1, chunk, 10) == 0);
}

void test_nfr07_edge_branches_and_dump_helpers() {
    // Exercise types/config validation error branches and FSM/protocol edge paths for NFR-07 coverage
    assert(std::strcmp(qcrt::state_name(qcrt::FsmState::ANALYSE), "ANALYSE") == 0);
    assert(std::strcmp(qcrt::state_name(static_cast<qcrt::FsmState>(99)), "UNKNOWN") == 0);
    for (uint8_t g = 1; g <= 9; ++g) {
        assert(qcrt::gate_name(g)[0] == 'G');
    }
    assert(std::strcmp(qcrt::gate_name(0), "NONE") == 0);
    assert(qcrt::first_failed_gate(0) == 0);
    assert(qcrt::first_failed_gate(qcrt::GATE_G4_MOTION) == 4);
    assert(std::strcmp(qcrt::channel_name(qcrt::ChannelId::R), "R") == 0);
    assert(std::strcmp(qcrt::channel_name(qcrt::ChannelId::G), "G") == 0);
    assert(std::strcmp(qcrt::channel_name(qcrt::ChannelId::B), "B") == 0);
    assert(std::strcmp(qcrt::channel_name(qcrt::ChannelId::NONE), "NONE") == 0);

    qcrt::Config bad{};
    bad.piston_area_cm2 = 0.0f;
    assert(!qcrt::validate_config(bad));
    bad = qcrt::Config{};
    bad.force_max_n = 2.0f;
    assert(!qcrt::validate_config(bad));
    bad = qcrt::Config{};
    bad.hold_duration_s = 0.5f;
    assert(!qcrt::validate_config(bad));
    bad = qcrt::Config{};
    bad.integration_cycles = 0;
    assert(!qcrt::validate_config(bad));
    bad = qcrt::Config{};
    bad.bootstrap_iterations = 999;
    assert(!qcrt::validate_config(bad));
    bad = qcrt::Config{};
    bad.bootstrap_block_len = 0;
    assert(!qcrt::validate_config(bad));

    // Residual bootstrap CI branch + Green 525 nm primary selection
    qcrt::Config cfg_res{};
    cfg_res.ci_method = qcrt::CiMethod::RESIDUAL;
    cfg_res.led_mode = qcrt::LedMode::GREEN_525NM;
    auto st = make_nominal_trial(1.8f, 4.2f, 5.0f);
    qcrt::TrialResult res{};
    qcrt::evaluate_trial(55, cfg_res, st.frames, st.count, st.win, res);
    assert(res.passed);
    assert(res.fit_ci_low_s > 0.0f);

    // Invalid frame count early exit
    qcrt::evaluate_trial(56, cfg_res, st.frames, 5, st.win, res);
    assert(!res.passed);

    // H-03: Spike rejection on raw optical counts before normalization
    {
        auto spiked = make_nominal_trial(1.8f, 4.2f, 5.0f);
        const size_t offs[] = {18u, 46u, 88u, 132u, 185u};
        for (size_t off : offs) {
            const size_t idx = spiked.win.record_start + off;
            if (idx + 1 < spiked.win.record_end) {
                for (int k = 0; k < 4; ++k) {
                    spiked.frames[idx].rgbc[k] = static_cast<uint16_t>(spiked.frames[idx].rgbc[k] + 2400u);
                }
            }
        }
        qcrt::Config cfg_spk{};
        qcrt::TrialResult res_spk{};
        qcrt::evaluate_trial(57, cfg_spk, spiked.frames, spiked.count, spiked.win, res_spk);
        assert(res_spk.passed);
        assert(res_spk.rejected_spike_count >= 16u);

        qcrt::Config cfg_nospk{};
        cfg_nospk.enable_spike_rejection = false;
        qcrt::TrialResult res_off{};
        qcrt::evaluate_trial(58, cfg_nospk, spiked.frames, spiked.count, spiked.win, res_off);
        assert(res_off.rejected_spike_count == 0u);
        assert(qcrt::compute_config_hash(cfg_spk) != qcrt::compute_config_hash(cfg_nospk));
    }

    // H-04: g7_mode = ABSOLUTE (default) vs CNR using measured baseline noise
    {
        auto quiet_low = make_nominal_trial(1.8f, 4.2f, 5.0f);
        for (size_t i = quiet_low.win.baseline_start + 4; i < quiet_low.win.baseline_end; ++i) {
            const uint16_t jit = (i % 2 == 0) ? 4u : 0u;
            quiet_low.frames[i].rgbc[0] = static_cast<uint16_t>(2120u + jit);
            quiet_low.frames[i].rgbc[1] = static_cast<uint16_t>(2625u + jit);
            quiet_low.frames[i].rgbc[2] = static_cast<uint16_t>(1718u + jit);
            quiet_low.frames[i].rgbc[3] = static_cast<uint16_t>(4236u + jit);
        }
        // Scale recovery amplitude from baseline (~95 counts on C: passes CNR with low noise, fails ABSOLUTE 120)
        for (size_t i = quiet_low.win.hold_start; i < quiet_low.win.record_end; ++i) {
            if ((quiet_low.frames[i].flags & qcrt::FLAG_LED_ON) == 0u) continue;
            const uint16_t excess_c = (quiet_low.frames[i].rgbc[3] > 4240u)
                ? static_cast<uint16_t>(quiet_low.frames[i].rgbc[3] - 4240u)
                : 0u;
            const float scale = 95.0f / 1800.0f;
            quiet_low.frames[i].rgbc[0] = static_cast<uint16_t>(2122u + static_cast<uint16_t>(excess_c * 0.40f * scale));
            quiet_low.frames[i].rgbc[1] = static_cast<uint16_t>(2627u + static_cast<uint16_t>(excess_c * 0.55f * scale));
            quiet_low.frames[i].rgbc[2] = static_cast<uint16_t>(1720u + static_cast<uint16_t>(excess_c * 0.20f * scale));
            quiet_low.frames[i].rgbc[3] = static_cast<uint16_t>(4238u + static_cast<uint16_t>(excess_c * scale));
        }
        qcrt::Config cfg_abs{};
        assert(cfg_abs.g7_mode == qcrt::G7Mode::ABSOLUTE);
        qcrt::TrialResult res_abs{};
        qcrt::evaluate_trial(59, cfg_abs, quiet_low.frames, quiet_low.count, quiet_low.win, res_abs);
        assert(!res_abs.passed);
        assert((res_abs.failed_gate_mask & qcrt::GATE_G7_CONTRAST) != 0);

        qcrt::Config cfg_cnr{};
        cfg_cnr.g7_mode = qcrt::G7Mode::CNR;
        assert(qcrt::compute_config_hash(cfg_abs) != qcrt::compute_config_hash(cfg_cnr));
        qcrt::TrialResult res_cnr{};
        qcrt::evaluate_trial(60, cfg_cnr, quiet_low.frames, quiet_low.count, quiet_low.win, res_cnr);
        assert(res_cnr.channels[3].cnr >= cfg_cnr.g7_min_cnr);
        assert(res_cnr.passed);
    }

    // H-05: Deterministic quality label GOOD / FAIR / REJECTED
    {
        auto nom = make_nominal_trial(1.8f, 4.2f, 5.0f);
        qcrt::Config cfg_q{};
        qcrt::TrialResult r_good{};
        qcrt::evaluate_trial(61, cfg_q, nom.frames, nom.count, nom.win, r_good);
        assert(r_good.passed);
        assert(r_good.quality_label == qcrt::QualityLabel::GOOD);
        assert(std::strcmp(qcrt::quality_label_name(r_good.quality_label), "Good") == 0);

        // Elevated spike count that passes recovery -> FAIR
        auto fair_trk = make_nominal_trial(1.8f, 4.2f, 5.0f);
        const size_t offs_f[] = {18u, 46u, 88u, 132u, 185u};
        for (size_t off : offs_f) {
            const size_t idx = fair_trk.win.record_start + off;
            for (int k = 0; k < 4; ++k) {
                fair_trk.frames[idx].rgbc[k] = static_cast<uint16_t>(fair_trk.frames[idx].rgbc[k] + 2400u);
            }
        }
        qcrt::TrialResult r_fair{};
        qcrt::evaluate_trial(62, cfg_q, fair_trk.frames, fair_trk.count, fair_trk.win, r_fair);
        assert(r_fair.passed);
        assert(r_fair.quality_label == qcrt::QualityLabel::FAIR);

        // Gate failure -> REJECTED
        auto fail_trk = make_nominal_trial(1.8f, 1.4f, 5.0f);
        qcrt::TrialResult r_rej{};
        qcrt::evaluate_trial(63, cfg_q, fail_trk.frames, fail_trk.count, fail_trk.win, r_rej);
        assert(!r_rej.passed);
        assert(r_rej.quality_label == qcrt::QualityLabel::REJECTED);
    }

    // H-07: Result packet carries analyse_us in reserved bytes 104..107 without changing 112B CRC layout
    {
        qcrt::TrialResult timed{};
        timed.trial_id = 77;
        timed.passed = true;
        timed.analyse_us = 412345u;
        uint8_t rbuf[qcrt::RESULT_PACKET_BYTES];
        const size_t rn = qcrt::encode_result_packet(timed, rbuf, sizeof(rbuf));
        assert(rn == qcrt::RESULT_PACKET_BYTES);
        const uint32_t decoded_us =
            static_cast<uint32_t>(rbuf[104]) |
            (static_cast<uint32_t>(rbuf[105]) << 8) |
            (static_cast<uint32_t>(rbuf[106]) << 16) |
            (static_cast<uint32_t>(rbuf[107]) << 24);
        assert(decoded_us == 412345u);
    }

    // H-08: Startup self-check outside FSM with mock NVS offsets and OK / Check hood status
    {
        qcrt::Config cfg_boot{};
        qcrt::SimHal mock_hal;
        mock_hal.set_boot_dark_stray_light(0u);
        const qcrt::StartupSelfCheckResult ok_boot = qcrt::run_startup_self_check(cfg_boot, mock_hal);
        assert(ok_boot.status == qcrt::DeviceHealthStatus::OK);
        assert(std::strcmp(qcrt::device_health_status_name(ok_boot.status), "OK") == 0);
        assert(!ok_boot.nvs_loaded);
        assert(ok_boot.nvs_saved);
        assert(mock_hal.mock_nvs_offsets().valid);
        const uint16_t saved_dark_c = mock_hal.mock_nvs_offsets().dark_rgbc[3];

        // Warm reboot loads prior NVS offsets
        const qcrt::StartupSelfCheckResult warm_boot = qcrt::run_startup_self_check(cfg_boot, mock_hal);
        assert(warm_boot.status == qcrt::DeviceHealthStatus::OK);
        assert(warm_boot.nvs_loaded);

        // Open hood / stray light -> "Check hood" without overwriting stored NVS offsets
        mock_hal.set_boot_dark_stray_light(1500u);
        const qcrt::StartupSelfCheckResult bad_boot = qcrt::run_startup_self_check(cfg_boot, mock_hal);
        assert(bad_boot.status == qcrt::DeviceHealthStatus::CHECK_HOOD);
        assert(std::strcmp(qcrt::device_health_status_name(bad_boot.status), "Check hood") == 0);
        assert(!bad_boot.nvs_saved);
        assert(mock_hal.mock_nvs_offsets().dark_rgbc[3] == saved_dark_c);

        // Verify TrialFsm stays in IDLE and FsmState remains strictly outside boot check
        qcrt::TrialFsm fsm;
        fsm.init(cfg_boot, &mock_hal);
        assert(fsm.state() == qcrt::FsmState::IDLE);
    }
}

void test_nfr07_selfcheck_fsm_dsp_gates_and_types_extra() {
    // types.cpp enum name coverage
    assert(std::strcmp(qcrt::state_name(qcrt::FsmState::IDLE), "IDLE") == 0);
    assert(std::strcmp(qcrt::state_name(qcrt::FsmState::BASELINE), "BASELINE") == 0);
    assert(std::strcmp(qcrt::state_name(qcrt::FsmState::PRESS), "PRESS") == 0);
    assert(std::strcmp(qcrt::state_name(qcrt::FsmState::HOLD), "HOLD") == 0);
    assert(std::strcmp(qcrt::state_name(qcrt::FsmState::RELEASE), "RELEASE") == 0);
    assert(std::strcmp(qcrt::state_name(qcrt::FsmState::RECORD), "RECORD") == 0);
    assert(std::strcmp(qcrt::state_name(qcrt::FsmState::RESULT), "RESULT") == 0);
    assert(std::strcmp(qcrt::channel_name(qcrt::ChannelId::C), "C") == 0);
    assert(std::strcmp(qcrt::quality_label_name(qcrt::QualityLabel::FAIR), "Fair") == 0);
    assert(std::strcmp(qcrt::quality_label_name(qcrt::QualityLabel::REJECTED), "Rejected") == 0);

    // self_check.cpp delay_ms retry path when initial optical polls return !opt_valid
    struct RetryHal : public qcrt::Hal {
        uint64_t now_us = 1000000ull;
        uint32_t delay_calls = 0;
        uint32_t opt_polls = 0;
        uint32_t oled_calls = 0;
        uint64_t clock_us() override { return now_us; }
        void delay_ms(uint32_t ms) override {
            ++delay_calls;
            now_us += static_cast<uint64_t>(ms) * 1000ull;
        }
        bool read_optical_rgbc(uint16_t out_rgbc[qcrt::NUM_CHANNELS], bool& out_valid) override {
            ++opt_polls;
            if (opt_polls <= 2u || opt_polls == 10u) {
                out_valid = false;
                return true;
            }
            for (size_t k = 0; k < qcrt::NUM_CHANNELS; ++k) out_rgbc[k] = 20u;
            out_valid = true;
            return true;
        }
        bool read_pressure_temp(float& out_p, float& out_t, bool& out_fresh) override {
            out_p = 1013.25f;
            out_t = 26.0f;
            out_fresh = true;
            return true;
        }
        bool read_imu(float out_a[3], float out_g[3]) override {
            out_a[0] = 0.0f; out_a[1] = 0.0f; out_a[2] = 1.0f;
            out_g[0] = 0.0f; out_g[1] = 0.0f; out_g[2] = 0.0f;
            return true;
        }
        void set_led(qcrt::LedMode, bool) override {}
        bool button_pressed_edge() override { return false; }
        void oled_update(qcrt::FsmState, float, float, float, const qcrt::TrialResult*) override { ++oled_calls; }
        void ble_notify_state(const uint8_t*, size_t) override {}
        void ble_notify_frame(const uint8_t*, size_t) override {}
        void ble_notify_result(const uint8_t*, size_t) override {}
    };
    RetryHal retry_hal;
    const qcrt::Config default_cfg{};
    const qcrt::StartupSelfCheckResult delayed_boot = qcrt::run_startup_self_check(default_cfg, retry_hal);
    assert(retry_hal.delay_calls >= 2u);
    assert(delayed_boot.status == qcrt::DeviceHealthStatus::OK);

    // bootstrap.cpp early-exit guards (n < 4 and B == 0)
    const float tiny_t[3] = {0.0f, 0.5f, 1.0f};
    const float tiny_n[3] = {1.0f, 0.5f, 0.25f};
    const qcrt::BootstrapInterval small_n = qcrt::run_bootstrap_ci(
        tiny_t, tiny_n, 3u, 1.0f, 1.0f, 0.0f, qcrt::CiMethod::MOVING_BLOCK, 20u, 4u, 7u, nullptr);
    assert(small_n.valid_refits == 0u);
    const qcrt::BootstrapInterval zero_b = qcrt::run_bootstrap_ci(
        tiny_t, tiny_n, 3u, 1.0f, 1.0f, 0.0f, qcrt::CiMethod::RESIDUAL, 0u, 4u, 7u, nullptr);
    assert(zero_b.valid_refits == 0u);

    // dsp.cpp edge branches: small count spike rejection, zero denom normalize, single-spike interp t90, constant fit fallback, zero-len detect_release_instant
    float two_counts[2] = {100.0f, 100.0f};
    float scr_a[4] = {0.0f};
    float scr_b[4] = {0.0f};
    assert(qcrt::reject_optical_spikes_hampel3(two_counts, 2u, scr_a, scr_b) == 0u);
    float norm_zero[3] = {1.0f, 1.0f, 1.0f};
    qcrt::normalize_recovery(tiny_n, 3u, 100.0f, 100.0f, norm_zero);
    assert(norm_zero[0] == 0.0f && norm_zero[2] == 0.0f);

    const float interp_t[8] = {0.0f, 0.5f, 1.0f, 1.5f, 2.0f, 2.5f, 3.0f, 3.5f};
    const float interp_n[8] = {1.0f, 0.05f, 0.8f, 0.4f, 0.2f, 0.08f, 0.04f, 0.02f};
    const float t90_mf = qcrt::compute_model_free_t90(interp_t, interp_n, 8u);
    assert(t90_mf > 1.5f);

    const float const_t[4] = {0.0f, 0.0f, 0.0f, 0.0f};
    const qcrt::ExpFitParams deg_fit = qcrt::fit_exponential_gn(const_t, const_t, 2u, 1.0f, 0.5f, 0.0f, 5u);
    assert(deg_fit.tau_s > 0.0f);

    float t0_c = -1.0f;
    float t0_r = -1.0f;
    size_t t0_idx = 99u;
    qcrt::detect_release_instant(interp_t, interp_t, interp_t, 0u, 0u, 50.0f, t0_c, t0_r, t0_idx);
    assert(t0_c == 0.0f && t0_r == 0.0f);

    // fsm.cpp missed sample, set_config, double start, and PRESS timeout branches
    static qcrt::TrialFsm fsm_extra;
    assert(!fsm_extra.step());  // null hal guard
    fsm_extra.init(default_cfg, &retry_hal);
    qcrt::Config to_cfg = default_cfg;
    to_cfg.baseline_duration_s = 0.05f;
    fsm_extra.set_config(to_cfg);
    assert(fsm_extra.start_trial(77u));
    assert(!fsm_extra.start_trial(78u));  // already active
    // Wait out BASELINE (dark frames + baseline led-on) and trigger 15s PRESS timeout
    for (int i = 0; i < 700 && fsm_extra.state() != qcrt::FsmState::RESULT; ++i) {
        retry_hal.now_us += 27778ull;
        fsm_extra.step();
    }
    assert(fsm_extra.missed_samples() >= 1u);
    assert(fsm_extra.state() == qcrt::FsmState::RESULT);
    assert(!fsm_extra.last_result().passed);

    // gates.cpp FLAG_MISSED_SAMPLE tally
    static SyntheticTrial missed_tr = make_nominal_trial(1.6f, 4.2f, 5.0f);
    missed_tr.frames[missed_tr.win.record_start + 5u].flags |= qcrt::FLAG_MISSED_SAMPLE;
    missed_tr.frames[missed_tr.win.record_start + 6u].flags |= qcrt::FLAG_MISSED_SAMPLE;
    qcrt::TrialResult missed_res{};
    qcrt::evaluate_trial(88u, default_cfg, missed_tr.frames, missed_tr.count, missed_tr.win, missed_res);
    assert(missed_res.missed_samples >= 2u);
}

}  // namespace

inline int qcrt_run_all_core_tests() {
    test_fr01_to_fr09_nominal_and_gates();
    test_fr01_fsm_hal_and_oled_silent_in_record();
    test_fr11_crc_and_frame_packet_roundtrip();
    test_nfr07_edge_branches_and_dump_helpers();
    test_nfr07_selfcheck_fsm_dsp_gates_and_types_extra();
    std::printf("[PASS] All C++ core tests passed.\n");
    return 0;
}

#ifndef UNIT_TEST
int main() {
    return qcrt_run_all_core_tests();
}
#endif
