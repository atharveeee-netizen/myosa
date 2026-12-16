#include "qcrt/bootstrap.hpp"
#include "qcrt/dsp.hpp"
#include <cmath>
#include <algorithm>

namespace qcrt {

namespace {
inline uint32_t xorshift32(uint32_t& state) {
    if (state == 0u) state = 0x6D2B79F5u;
    uint32_t x = state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    state = x;
    return x;
}

inline size_t rand_index(uint32_t& state, size_t n) {
    return static_cast<size_t>(xorshift32(state) % static_cast<uint32_t>(n));
}

float quantile_sorted(const float* arr, size_t n, float q) {
    if (n == 0) return 0.0f;
    if (n == 1) return arr[0];
    const float pos = q * static_cast<float>(n - 1);
    const size_t lo = static_cast<size_t>(pos);
    const size_t hi = (lo + 1 < n) ? (lo + 1) : lo;
    const float frac = pos - static_cast<float>(lo);
    return arr[lo] + frac * (arr[hi] - arr[lo]);
}
}  // namespace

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
    BootstrapWorkspace* workspace
) {
    BootstrapInterval out{};
    if (count < 6 || count > MAX_RECORD_SAMPLES || iterations == 0) {
        return out;
    }

    static BootstrapWorkspace fallback_ws{};
    BootstrapWorkspace* ws = workspace ? workspace : &fallback_ws;

    const uint16_t iters = (iterations > MAX_BOOTSTRAP_ITERS) ? static_cast<uint16_t>(MAX_BOOTSTRAP_ITERS) : iterations;
    const uint16_t blk = (block_len == 0) ? 12u : block_len;

    double res_mean = 0.0;
    for (size_t i = 0; i < count; ++i) {
        ws->yhat[i] = mle_a * std::exp(-mle_lambda * times_s[i]) + mle_c;
        ws->residuals[i] = norm_vals[i] - ws->yhat[i];
        res_mean += static_cast<double>(ws->residuals[i]);
    }
    res_mean /= static_cast<double>(count);
    for (size_t i = 0; i < count; ++i) {
        ws->residuals[i] -= static_cast<float>(res_mean);
    }

    // Bartlett / Kunsch finite-block seam & degrees-of-freedom variance correction for moving-block bootstrap
    float mbb_scale = 1.0f;
    if (method == CiMethod::MOVING_BLOCK && count > 10) {
        double num = 0.0;
        double den = 0.0;
        for (size_t i = 0; i < count; ++i) {
            const double e = static_cast<double>(ws->residuals[i]);
            den += e * e;
            if (i > 0) {
                num += e * static_cast<double>(ws->residuals[i - 1]);
            }
        }
        double rho1 = (den > 1e-12) ? (num / den) : 0.0;
        if (rho1 < 0.0) rho1 = 0.0;
        if (rho1 > 0.80) rho1 = 0.80;
        double seam_factor = 1.0 - (2.0 * rho1) / (static_cast<double>(blk) * (1.0 - rho1 * rho1));
        if (seam_factor < 0.55) seam_factor = 0.55;
        const double n_blocks = static_cast<double>(count) / static_cast<double>(blk);
        const double df_factor = 1.0 + 1.3 / ((n_blocks > 4.0) ? n_blocks : 4.0);
        mbb_scale = static_cast<float>(df_factor / std::sqrt(seam_factor));
    }

    uint32_t rng = seed ^ (method == CiMethod::MOVING_BLOCK ? 0xA5A55A5Au : 0x12345678u);
    uint16_t valid = 0;

    for (uint16_t b = 0; b < iters; ++b) {
        if (method == CiMethod::RESIDUAL) {
            for (size_t i = 0; i < count; ++i) {
                const size_t idx = rand_index(rng, count);
                ws->ystar[i] = ws->yhat[i] + ws->residuals[idx];
            }
        } else {
            size_t pos = 0;
            while (pos < count) {
                const size_t start = rand_index(rng, count);
                for (uint16_t k = 0; k < blk && pos < count; ++k) {
                    const size_t idx = (start + k) % count;
                    ws->ystar[pos] = ws->yhat[pos] + mbb_scale * ws->residuals[idx];
                    ++pos;
                }
            }
        }

        const ExpFitParams fit = fit_exponential_gn(
            times_s, ws->ystar, count, mle_a, mle_lambda, mle_c, 15
        );
        if (fit.t90_optical_s > 0.0f && fit.t90_optical_s < 50.0f) {
            ws->boot_t90[valid++] = fit.t90_optical_s;
        }
    }

    if (valid == 0) {
        return out;
    }
    std::sort(ws->boot_t90, ws->boot_t90 + valid);
    out.valid_refits = valid;
    out.low_s = quantile_sorted(ws->boot_t90, valid, 0.025f);
    out.high_s = quantile_sorted(ws->boot_t90, valid, 0.975f);
    out.median_s = quantile_sorted(ws->boot_t90, valid, 0.50f);
    return out;
}

}  // namespace qcrt
