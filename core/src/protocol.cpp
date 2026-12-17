#include "qcrt/protocol.hpp"
#include <cstring>

namespace qcrt {

namespace {
inline void put_u16_le(uint8_t* p, uint16_t v) {
    p[0] = static_cast<uint8_t>(v & 0xFFu);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
}

inline void put_u32_le(uint8_t* p, uint32_t v) {
    p[0] = static_cast<uint8_t>(v & 0xFFu);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
    p[2] = static_cast<uint8_t>((v >> 16) & 0xFFu);
    p[3] = static_cast<uint8_t>((v >> 24) & 0xFFu);
}

inline void put_u64_le(uint8_t* p, uint64_t v) {
    for (int i = 0; i < 8; ++i) {
        p[i] = static_cast<uint8_t>((v >> (8 * i)) & 0xFFu);
    }
}

inline void put_i16_le(uint8_t* p, int16_t v) {
    put_u16_le(p, static_cast<uint16_t>(v));
}

inline void put_f32_le(uint8_t* p, float v) {
    uint32_t bits = 0;
    std::memcpy(&bits, &v, sizeof(bits));
    put_u32_le(p, bits);
}

inline uint16_t get_u16_le(const uint8_t* p) {
    return static_cast<uint16_t>(p[0]) | (static_cast<uint16_t>(p[1]) << 8);
}

inline int16_t get_i16_le(const uint8_t* p) {
    return static_cast<int16_t>(get_u16_le(p));
}

inline uint32_t get_u32_le(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

inline uint64_t get_u64_le(const uint8_t* p) {
    uint64_t v = 0;
    for (int i = 0; i < 8; ++i) {
        v |= static_cast<uint64_t>(p[i]) << (8 * i);
    }
    return v;
}

inline float get_f32_le(const uint8_t* p) {
    const uint32_t bits = get_u32_le(p);
    float v = 0.0f;
    std::memcpy(&v, &bits, sizeof(v));
    return v;
}

inline int16_t clamp_i16(float x) {
    if (x > 32767.0f) return 32767;
    if (x < -32768.0f) return -32768;
    return static_cast<int16_t>(x);
}
}  // namespace

uint16_t crc16_ccitt(const uint8_t* data, size_t len) {
    uint16_t crc = 0xFFFFu;
    for (size_t i = 0; i < len; ++i) {
        crc ^= static_cast<uint16_t>(data[i]) << 8;
        for (int b = 0; b < 8; ++b) {
            if ((crc & 0x8000u) != 0u) {
                crc = static_cast<uint16_t>((crc << 1) ^ 0x1021u);
            } else {
                crc = static_cast<uint16_t>(crc << 1);
            }
        }
    }
    return crc;
}

size_t encode_state_packet(
    FsmState state,
    uint32_t trial_id,
    uint32_t config_hash,
    uint32_t elapsed_ms,
    float live_pressure_hpa,
    uint16_t failed_gate_mask,
    uint8_t* out_buf,
    size_t max_len
) {
    if (!out_buf || max_len < STATE_PACKET_BYTES) return 0;
    std::memset(out_buf, 0, STATE_PACKET_BYTES);
    out_buf[0] = PROTOCOL_VERSION;
    out_buf[1] = static_cast<uint8_t>(state);
    put_u32_le(out_buf + 2, trial_id);
    put_u32_le(out_buf + 6, config_hash);
    put_u32_le(out_buf + 10, elapsed_ms);
    put_f32_le(out_buf + 14, live_pressure_hpa);
    put_u16_le(out_buf + 18, failed_gate_mask);
    const uint16_t crc = crc16_ccitt(out_buf, STATE_PACKET_BYTES - 2);
    put_u16_le(out_buf + STATE_PACKET_BYTES - 2, crc);
    return STATE_PACKET_BYTES;
}

size_t encode_frame_packet(
    const SensorFrame& frame,
    uint32_t trial_id,
    uint8_t* out_buf,
    size_t max_len
) {
    if (!out_buf || max_len < FRAME_PACKET_BYTES) return 0;
    std::memset(out_buf, 0, FRAME_PACKET_BYTES);
    out_buf[0] = PROTOCOL_VERSION;
    out_buf[1] = 0x01u;  // frame packet type
    put_u32_le(out_buf + 2, trial_id);
    put_u32_le(out_buf + 6, frame.seq_no);
    put_u64_le(out_buf + 10, frame.timestamp_us);
    put_f32_le(out_buf + 18, frame.pressure_hpa);
    for (size_t k = 0; k < 4; ++k) {
        put_u16_le(out_buf + 22 + 2 * k, frame.rgbc[k]);
    }
    const int16_t temp_x100 = clamp_i16(frame.temp_c * 100.0f);
    put_i16_le(out_buf + 30, temp_x100);
    put_u16_le(out_buf + 32, frame.flags);
    const uint16_t crc = crc16_ccitt(out_buf, FRAME_PACKET_BYTES - 2);
    put_u16_le(out_buf + FRAME_PACKET_BYTES - 2, crc);
    return FRAME_PACKET_BYTES;
}

bool decode_frame_packet(
    const uint8_t* buf,
    size_t len,
    uint32_t& out_trial_id,
    SensorFrame& out_frame
) {
    if (!buf || len != FRAME_PACKET_BYTES) return false;
    if (buf[0] != PROTOCOL_VERSION || buf[1] != 0x01u) return false;
    const uint16_t expected_crc = crc16_ccitt(buf, FRAME_PACKET_BYTES - 2);
    const uint16_t actual_crc = get_u16_le(buf + FRAME_PACKET_BYTES - 2);
    if (expected_crc != actual_crc) return false;

    std::memset(&out_frame, 0, sizeof(SensorFrame));
    out_trial_id = get_u32_le(buf + 2);
    out_frame.seq_no = get_u32_le(buf + 6);
    out_frame.timestamp_us = get_u64_le(buf + 10);
    out_frame.pressure_hpa = get_f32_le(buf + 18);
    for (size_t k = 0; k < 4; ++k) {
        out_frame.rgbc[k] = get_u16_le(buf + 22 + 2 * k);
    }
    out_frame.temp_c = static_cast<float>(get_i16_le(buf + 30)) / 100.0f;
    out_frame.flags = get_u16_le(buf + 32);
    out_frame.accel_g[2] = 1.0f;
    return true;
}

size_t encode_result_packet(
    const TrialResult& res,
    uint8_t* out_buf,
    size_t max_len
) {
    if (!out_buf || max_len < RESULT_PACKET_BYTES) return 0;
    std::memset(out_buf, 0, RESULT_PACKET_BYTES);
    out_buf[0] = PROTOCOL_VERSION;
    out_buf[1] = res.passed ? 1u : 0u;
    out_buf[2] = res.has_headline ? 1u : 0u;
    out_buf[3] = static_cast<uint8_t>(res.primary_channel);
    out_buf[4] = res.primary_failed_gate;
    out_buf[5] = static_cast<uint8_t>(res.ci_method);
    put_u16_le(out_buf + 6, res.failed_gate_mask);
    put_u32_le(out_buf + 8, res.trial_id);
    put_u32_le(out_buf + 12, res.config_hash);
    put_f32_le(out_buf + 16, res.t90_optical_s);
    put_f32_le(out_buf + 20, res.fit_ci_low_s);
    put_f32_le(out_buf + 24, res.fit_ci_high_s);
    put_f32_le(out_buf + 28, res.t0_s);
    put_f32_le(out_buf + 32, res.mean_hold_force_n);
    put_u32_le(out_buf + 36, res.missed_samples);

    // 4 channels * 16 bytes = 64 bytes at offset 40..103
    for (size_t k = 0; k < 4; ++k) {
        uint8_t* cp = out_buf + 40 + k * 16;
        put_f32_le(cp + 0, res.channels[k].tau_s);
        put_f32_le(cp + 4, res.channels[k].t90_optical_s);
        put_f32_le(cp + 8, res.channels[k].r2);
        put_f32_le(cp + 12, res.channels[k].contrast_counts);
    }
    put_u32_le(out_buf + 104, res.analyse_us);
    const uint16_t crc = crc16_ccitt(out_buf, RESULT_PACKET_BYTES - 2);
    put_u16_le(out_buf + RESULT_PACKET_BYTES - 2, crc);
    return RESULT_PACKET_BYTES;
}

size_t encode_dump_chunk(
    uint32_t trial_id,
    uint16_t chunk_idx,
    uint16_t total_chunks,
    const SensorFrame* frames,
    uint16_t count,
    uint8_t* out_buf,
    size_t max_len
) {
    if (!out_buf || (!frames && count > 0)) return 0;
    const size_t total_len = DUMP_CHUNK_HEADER_BYTES + static_cast<size_t>(count) * 26u + 2u;
    if (max_len < total_len) return 0;

    out_buf[0] = PROTOCOL_VERSION;
    out_buf[1] = 0x04u;
    put_u32_le(out_buf + 2, trial_id);
    put_u16_le(out_buf + 6, chunk_idx);
    put_u16_le(out_buf + 8, total_chunks);
    put_u16_le(out_buf + 10, count);

    uint8_t* p = out_buf + DUMP_CHUNK_HEADER_BYTES;
    for (uint16_t i = 0; i < count; ++i) {
        put_u32_le(p + 0, frames[i].seq_no);
        put_u64_le(p + 4, frames[i].timestamp_us);
        put_f32_le(p + 12, frames[i].pressure_hpa);
        for (size_t k = 0; k < 4; ++k) {
            put_u16_le(p + 16 + 2 * k, frames[i].rgbc[k]);
        }
        put_u16_le(p + 24, frames[i].flags);
        p += 26;
    }
    const uint16_t crc = crc16_ccitt(out_buf, total_len - 2);
    put_u16_le(out_buf + total_len - 2, crc);
    return total_len;
}

}  // namespace qcrt
