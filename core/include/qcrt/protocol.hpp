#pragma once

#include <cstddef>
#include <cstdint>
#include "qcrt/types.hpp"

namespace qcrt {

static constexpr size_t STATE_PACKET_BYTES = 24;
static constexpr size_t FRAME_PACKET_BYTES = 36;
static constexpr size_t RESULT_PACKET_BYTES = 112;
static constexpr size_t DUMP_MAX_FRAMES_PER_CHUNK = 5;
static constexpr size_t DUMP_CHUNK_HEADER_BYTES = 12;
static constexpr size_t DUMP_ITEM_BYTES = 26;

enum class BleOpcode : uint8_t {
    START = 0x01,
    ABORT = 0x02,
    SET_CONFIG = 0x03,
    REQUEST_DUMP = 0x04,
    PING = 0x05
};

// CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF)
uint16_t crc16_ccitt(const uint8_t* data, size_t len);

size_t encode_state_packet(
    FsmState state,
    uint32_t trial_id,
    uint32_t config_hash,
    uint32_t elapsed_ms,
    float live_pressure_hpa,
    uint16_t failed_gate_mask,
    uint8_t* out_buf,
    size_t max_len
);

size_t encode_frame_packet(
    const SensorFrame& frame,
    uint32_t trial_id,
    uint8_t* out_buf,
    size_t max_len
);

bool decode_frame_packet(
    const uint8_t* buf,
    size_t len,
    uint32_t& out_trial_id,
    SensorFrame& out_frame
);

size_t encode_result_packet(
    const TrialResult& res,
    uint8_t* out_buf,
    size_t max_len
);

size_t encode_dump_chunk(
    uint32_t trial_id,
    uint16_t chunk_idx,
    uint16_t total_chunks,
    const SensorFrame* frames,
    uint16_t count,
    uint8_t* out_buf,
    size_t max_len
);

}  // namespace qcrt
