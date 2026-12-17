#pragma once

#include <cstddef>
#include <cstdint>
#include "qcrt/types.hpp"

namespace qcrt {

struct ExpFitParams {
    float amplitude = 1.0f;
    float rate_per_s = 0.5f;  // lambda = 1 / tau
    float offset = 0.0f;
    float tau_s = 2.0f;
    float t90_optical_s = 4.605170f;
    float r2 = 0.0f;
    float sse = 0.0f;
    uint16_t iterations = 0;
    bool converged = false;
};

// Median-of-3 Hampel-style outlier rejection on raw optical counts before normalization.
// Zero allocation; non-outlier samples remain unmodified. scratch_work and scratch_orig require >= count floats.
uint32_t reject_optical_spikes_hampel3(
    float* counts,
    size_t count,
    float* scratch_work,
    float* scratch_orig,
    float sigma_mult = 5.0f,
    float min_abs_thresh = 120.0f
);

// Normalize optical recovery Eq. (4): n(t) = (I(t) - I_base) / (I_rel - I_base)
void normalize_recovery(
    const float* intensity,
    size_t count,
    float i_base,
    float i_rel,
    float* out_norm
);

// Log-linear initial estimate for n(t) = A * exp(-t / tau) + c
void init_exponential_params(
    const float* times_s,
    const float* norm_vals,
    size_t count,
    float& out_a,
    float& out_lambda,
    float& out_c
);

// Damped Gauss-Newton exponential fit (zero allocation)
ExpFitParams fit_exponential_gn(
    const float* times_s,
    const float* norm_vals,
    size_t count,
    float init_a,
    float init_lambda,
    float init_c,
    uint16_t max_iters = 25
);

// Model-free smoothed linear interpolation for 90% recovery crossing (n <= 0.10)
float compute_model_free_t90(
    const float* times_s,
    const float* norm_vals,
    size_t count
);

// Detect coarse pressure release t0 (Eq. 2) and refine via optical recovery inflection (FR-04)
void detect_release_instant(
    const float* frame_times_s,
    const float* pressure_hpa,
    const float* opt_clear,
    size_t count,
    size_t release_onset_idx,
    float p_hold_mean_hpa,
    float& out_t0_coarse_s,
    float& out_t0_refined_s,
    size_t& out_t0_idx
);

}  // namespace qcrt
