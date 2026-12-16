#pragma once

#include <cstddef>
#include <cstdint>
#include "qcrt/types.hpp"

namespace qcrt {

struct BootstrapInterval {
    float low_s = 0.0f;
    float high_s = 0.0f;
    float median_s = 0.0f;
    uint16_t valid_refits = 0;
};

struct BootstrapWorkspace {
    float yhat[MAX_RECORD_SAMPLES];
    float residuals[MAX_RECORD_SAMPLES];
    float ystar[MAX_RECORD_SAMPLES];
    float boot_t90[MAX_BOOTSTRAP_ITERS];
};

// Warm-started 200-iteration bootstrap CI (Eq. 8, F5, F10)
BootstrapInterval run_bootstrap_ci(
    const float* times_s,
    const float* norm_vals,
    size_t count,
    float mle_a,
    float mle_lambda,
    float mle_c,
    CiMethod method,
    uint16_t iterations,
    uint16_t block_len,
    uint32_t seed,
    BootstrapWorkspace* workspace = nullptr
);

}  // namespace qcrt
