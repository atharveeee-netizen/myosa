#pragma once

#include <cstddef>
#include "qcrt/types.hpp"
#include "qcrt/config.hpp"

namespace qcrt {

struct TrialWindowIndices {
    size_t baseline_start = 0;
    size_t baseline_end = 0;
    size_t press_start = 0;
    size_t hold_start = 0;
    size_t hold_end = 0;
    size_t release_onset = 0;
    size_t record_start = 0;
    size_t record_end = 0;
    float ambient_pressure_hpa = 1013.25f;
};

// Evaluate all 9 quality gates G1..G9, run channel DSP + bootstrap, and select primary_channel
void evaluate_trial(
    uint32_t trial_id,
    const Config& cfg,
    const SensorFrame* frames,
    size_t frame_count,
    const TrialWindowIndices& win,
    TrialResult& out_result
);

}  // namespace qcrt
