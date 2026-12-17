#include "qcrt/dsp.hpp"
#include <cmath>
#include <algorithm>

namespace qcrt {

namespace {
constexpr float LN10_F = 2.302585092994046f;
constexpr float LN4_F = 1.3862943611198906f;
constexpr float LN2_F = 0.6931471805599453f;
constexpr float INV_E_F = 0.36787944117144233f;

#ifdef QCRT_TARGET_ESP32
using Real = float;
constexpr Real kPivotEps = 1e-9f;
constexpr Real kMuMin = 1e-6f;
constexpr Real kMuMax = 1e6f;
constexpr Real kRelImproveEps = 1e-6f;
constexpr Real kStepNormEps = 1e-4f;
#else
using Real = double;
constexpr Real kPivotEps = 1e-12;
constexpr Real kMuMin = 1e-7;
constexpr Real kMuMax = 1e6;
constexpr Real kRelImproveEps = 1e-7;
constexpr Real kStepNormEps = 1e-5;
#endif

inline float clamp_f(float v, float lo, float hi) {
    return (v < lo) ? lo : ((v > hi) ? hi : v);
}

bool solve_3x3(Real a[3][3], Real b[3], Real x[3]) {
    for (int col = 0; col < 3; ++col) {
        int pivot = col;
        Real max_val = std::fabs(a[col][col]);
        for (int row = col + 1; row < 3; ++row) {
            const Real val = std::fabs(a[row][col]);
            if (val > max_val) {
                max_val = val;
                pivot = row;
            }
        }
        if (max_val < kPivotEps) {
            return false;
        }
        if (pivot != col) {
            for (int k = col; k < 3; ++k) {
                const Real tmp = a[col][k];
                a[col][k] = a[pivot][k];
                a[pivot][k] = tmp;
            }
            const Real tb = b[col];
            b[col] = b[pivot];
            b[pivot] = tb;
        }
        const Real inv_diag = static_cast<Real>(1.0) / a[col][col];
        for (int row = col + 1; row < 3; ++row) {
            const Real factor = a[row][col] * inv_diag;
            for (int k = col; k < 3; ++k) {
                a[row][k] -= factor * a[col][k];
            }
            b[row] -= factor * b[col];
        }
    }
    for (int row = 2; row >= 0; --row) {
        Real sum = b[row];
        for (int k = row + 1; k < 3; ++k) {
            sum -= a[row][k] * x[k];
        }
        x[row] = sum / a[row][row];
    }
    return true;
}

Real compute_sse(
    const float* times_s,
    const float* norm_vals,
    size_t count,
    Real a,
    Real lam,
    Real c
) {
    Real sse = static_cast<Real>(0.0);
    for (size_t i = 0; i < count; ++i) {
        const Real t = static_cast<Real>(times_s[i]);
        const Real pred = a * std::exp(-lam * t) + c;
        const Real diff = pred - static_cast<Real>(norm_vals[i]);
        sse += diff * diff;
    }
    return sse;
}

float find_crossing_time(
    const float* times_s,
    const float* smoothed,
    size_t count,
    float threshold
) {
    if (count < 3) return -1.0f;
    for (size_t i = 1; i < count; ++i) {
        if (times_s[i] < 0.05f) continue;
        if (smoothed[i - 1] > threshold && smoothed[i] <= threshold) {
            if (i + 1 < count && smoothed[i + 1] > threshold + 0.06f) {
                continue;  // single-sample glitch
            }
            const float denom = smoothed[i] - smoothed[i - 1];
            if (std::fabs(denom) < 1e-6f) {
                return times_s[i];
            }
            const float frac = clamp_f((threshold - smoothed[i - 1]) / denom, 0.0f, 1.0f);
            return times_s[i - 1] + frac * (times_s[i] - times_s[i - 1]);
        }
    }
    return -1.0f;
}
}  // namespace

uint32_t reject_optical_spikes_hampel3(
    float* counts,
    size_t count,
    float* scratch_work,
    float* scratch_orig,
    float sigma_mult,
    float min_abs_thresh
) {
    if (!counts || !scratch_work || !scratch_orig || count < 3) {
        return 0u;
    }
    for (size_t i = 0; i < count; ++i) {
        scratch_orig[i] = counts[i];
    }
    const size_t m_len = count - 2;
    for (size_t i = 1; i + 1 < count; ++i) {
        const float pred = 0.5f * (scratch_orig[i - 1] + scratch_orig[i + 1]);
        scratch_work[i - 1] = std::fabs(scratch_orig[i] - pred);
    }
    std::sort(scratch_work, scratch_work + m_len);
    const float med_dev = (m_len % 2u == 1u)
        ? scratch_work[m_len / 2u]
        : 0.5f * (scratch_work[m_len / 2u - 1u] + scratch_work[m_len / 2u]);
    const float sigma_est = med_dev * 1.2105396f;
    const float thresh = (sigma_mult * sigma_est > min_abs_thresh)
        ? (sigma_mult * sigma_est)
        : min_abs_thresh;

    uint32_t rejected = 0u;
    for (size_t i = 1; i + 1 < count; ++i) {
        float a = scratch_orig[i - 1];
        float b = scratch_orig[i];
        float c = scratch_orig[i + 1];
        if (a > b) { const float t = a; a = b; b = t; }
        if (b > c) { const float t = b; b = c; c = t; }
        if (a > b) { const float t = a; a = b; b = t; }
        const float med3 = b;
        if (std::fabs(scratch_orig[i] - med3) > thresh) {
            counts[i] = med3;
            ++rejected;
        }
    }
    return rejected;
}

void normalize_recovery(
    const float* intensity,
    size_t count,
    float i_base,
    float i_rel,
    float* out_norm
) {
    const float denom = i_rel - i_base;
    if (std::fabs(denom) < 1e-6f) {
        for (size_t i = 0; i < count; ++i) out_norm[i] = 0.0f;
        return;
    }
    const float inv_denom = 1.0f / denom;
    for (size_t i = 0; i < count; ++i) {
        out_norm[i] = (intensity[i] - i_base) * inv_denom;
    }
}

void init_exponential_params(
    const float* times_s,
    const float* norm_vals,
    size_t count,
    float& out_a,
    float& out_lambda,
    float& out_c
) {
    out_a = 1.0f;
    out_lambda = 0.5f;
    out_c = 0.0f;
    if (count < 4) return;

    const size_t tail_n = (count / 7 > 4) ? (count / 7) : 4;
    const size_t tail_start = (count > tail_n) ? (count - tail_n) : 0;
    double tail_sum = 0.0;
    for (size_t i = tail_start; i < count; ++i) {
        tail_sum += static_cast<double>(norm_vals[i]);
    }
    const float raw_c = static_cast<float>(tail_sum / static_cast<double>(count - tail_start));
    // If curve has not reached baseline yet (e.g. slow tau), keep c0 near 0
    out_c = (raw_c < 0.25f && raw_c > -0.25f) ? raw_c : 0.0f;
    if (raw_c > 0.12f) {
        out_c = 0.0f;
    }

    const float max_t = times_s[count - 1];
    double sum_t = 0.0;
    double sum_y = 0.0;
    double sum_tt = 0.0;
    double sum_ty = 0.0;
    size_t valid = 0;

    for (size_t i = 0; i < count; ++i) {
        if (times_s[i] > 0.75f * max_t) continue;
        const float diff = norm_vals[i] - out_c;
        if (diff > 0.12f) {
            const double t = static_cast<double>(times_s[i]);
            const double y = std::log(static_cast<double>(diff));
            sum_t += t;
            sum_y += y;
            sum_tt += t * t;
            sum_ty += t * y;
            ++valid;
        }
    }

    if (valid >= 4) {
        const double n = static_cast<double>(valid);
        const double denom = n * sum_tt - sum_t * sum_t;
        if (std::fabs(denom) > 1e-9) {
            const double slope = (n * sum_ty - sum_t * sum_y) / denom;
            const double intercept = (sum_y - slope * sum_t) / n;
            out_lambda = clamp_f(static_cast<float>(-slope), 0.08f, 5.0f);
            out_a = clamp_f(static_cast<float>(std::exp(intercept)), 0.3f, 2.0f);
        }
    }
}

ExpFitParams fit_exponential_gn(
    const float* times_s,
    const float* norm_vals,
    size_t count,
    float init_a,
    float init_lambda,
    float init_c,
    uint16_t max_iters
) {
    ExpFitParams res{};
    if (count < 4) {
        res.amplitude = init_a;
        res.rate_per_s = init_lambda;
        res.offset = init_c;
        res.tau_s = 1.0f / clamp_f(init_lambda, 0.05f, 10.0f);
        res.t90_optical_s = res.tau_s * LN10_F;
        return res;
    }

    Real a = static_cast<Real>(clamp_f(init_a, 0.1f, 5.0f));
    Real lam = static_cast<Real>(clamp_f(init_lambda, 0.05f, 10.0f));
    Real c = static_cast<Real>(clamp_f(init_c, -0.5f, 0.5f));
    Real mu = static_cast<Real>(1e-4);
    Real sse = compute_sse(times_s, norm_vals, count, a, lam, c);
    bool converged = false;
    uint16_t iter_used = 0;

    for (uint16_t iter = 0; iter < max_iters; ++iter) {
        iter_used = static_cast<uint16_t>(iter + 1u);
        Real h[3][3] = {{static_cast<Real>(0.0)}};
        Real g[3] = {static_cast<Real>(0.0), static_cast<Real>(0.0), static_cast<Real>(0.0)};

        for (size_t i = 0; i < count; ++i) {
            const Real t = static_cast<Real>(times_s[i]);
            const Real e = std::exp(-lam * t);
            const Real pred = a * e + c;
            const Real r = pred - static_cast<Real>(norm_vals[i]);

            const Real j0 = e;
            const Real j1 = -a * t * e;
            const Real j2 = static_cast<Real>(1.0);

            h[0][0] += j0 * j0;
            h[0][1] += j0 * j1;
            h[0][2] += j0 * j2;
            h[1][1] += j1 * j1;
            h[1][2] += j1 * j2;
            h[2][2] += j2 * j2;

            g[0] -= j0 * r;
            g[1] -= j1 * r;
            g[2] -= j2 * r;
        }
        h[1][0] = h[0][1];
        h[2][0] = h[0][2];
        h[2][1] = h[1][2];

        for (int k = 0; k < 3; ++k) {
            const Real diag = (h[k][k] > static_cast<Real>(1e-4)) ? h[k][k] : static_cast<Real>(1e-4);
            h[k][k] += mu * diag;
        }

        Real delta[3] = {static_cast<Real>(0.0), static_cast<Real>(0.0), static_cast<Real>(0.0)};
        if (!solve_3x3(h, g, delta)) {
            mu *= static_cast<Real>(10.0);
            if (mu > kMuMax) break;
            continue;
        }

        const Real na = static_cast<Real>(clamp_f(static_cast<float>(a + delta[0]), 0.1f, 5.0f));
        const Real nlam = static_cast<Real>(clamp_f(static_cast<float>(lam + delta[1]), 0.05f, 10.0f));
        const Real nc = static_cast<Real>(clamp_f(static_cast<float>(c + delta[2]), -0.5f, 0.5f));
        const Real nsse = compute_sse(times_s, norm_vals, count, na, nlam, nc);

        if (nsse <= sse) {
            const Real denom_sse = (sse > static_cast<Real>(1e-9)) ? sse : static_cast<Real>(1e-9);
            const Real rel_improve = (sse - nsse) / denom_sse;
            const Real step_norm = std::fabs(na - a) + std::fabs(nlam - lam) + std::fabs(nc - c);
            a = na;
            lam = nlam;
            c = nc;
            sse = nsse;
            const Real next_mu = mu * static_cast<Real>(0.3);
            mu = (next_mu > kMuMin) ? next_mu : kMuMin;
            if (rel_improve < kRelImproveEps && step_norm < kStepNormEps) {
                converged = true;
                break;
            }
        } else {
            mu *= static_cast<Real>(5.0);
            if (mu > kMuMax) break;
        }
    }

    Real sum_y = static_cast<Real>(0.0);
    for (size_t i = 0; i < count; ++i) {
        sum_y += static_cast<Real>(norm_vals[i]);
    }
    const Real mean_y = sum_y / static_cast<Real>(count);
    Real ss_tot = static_cast<Real>(0.0);
    for (size_t i = 0; i < count; ++i) {
        const Real d = static_cast<Real>(norm_vals[i]) - mean_y;
        ss_tot += d * d;
    }

    res.amplitude = static_cast<float>(a);
    res.rate_per_s = static_cast<float>(lam);
    res.offset = static_cast<float>(c);
    res.tau_s = static_cast<float>(static_cast<Real>(1.0) / lam);
    res.t90_optical_s = res.tau_s * LN10_F;
    res.sse = static_cast<float>(sse);
    res.r2 = (ss_tot > static_cast<Real>(1e-9)) ? static_cast<float>(static_cast<Real>(1.0) - (sse / ss_tot)) : 0.0f;
    res.iterations = iter_used;
    res.converged = converged || (sse >= static_cast<Real>(0.0));
    return res;
}

float compute_model_free_t90(
    const float* times_s,
    const float* norm_vals,
    size_t count
) {
    if (count < 5 || count > MAX_RECORD_SAMPLES) return 0.0f;
    float smoothed[MAX_RECORD_SAMPLES];
    for (size_t i = 0; i < count; ++i) {
        double acc = 0.0;
        for (int k = -2; k <= 2; ++k) {
            int idx = static_cast<int>(i) + k;
            if (idx < 0) idx = 0;
            if (idx >= static_cast<int>(count)) idx = static_cast<int>(count) - 1;
            acc += static_cast<double>(norm_vals[idx]);
        }
        smoothed[i] = static_cast<float>(acc / 5.0);
    }

    const float t90 = find_crossing_time(times_s, smoothed, count, 0.10f);
    if (t90 > 0.0f) return t90;

    // For slow tau (e.g., 4.5-6.0 s in a 10 s window), use intermediate model-free recovery crossing
    const float t75 = find_crossing_time(times_s, smoothed, count, 0.25f);
    if (t75 > 0.0f) return t75 * (LN10_F / LN4_F);

    const float t63 = find_crossing_time(times_s, smoothed, count, INV_E_F);
    if (t63 > 0.0f) return t63 * LN10_F;

    const float t50 = find_crossing_time(times_s, smoothed, count, 0.50f);
    if (t50 > 0.0f) return t50 * (LN10_F / LN2_F);

    return 0.0f;
}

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
) {
    out_t0_idx = (release_onset_idx < count) ? release_onset_idx : (count > 0 ? count - 1 : 0);
    if (count == 0) {
        out_t0_coarse_s = 0.0f;
        out_t0_refined_s = 0.0f;
        return;
    }
    const float half_p = 0.5f * p_hold_mean_hpa;
    size_t coarse_idx = out_t0_idx;
    bool found = false;
    for (size_t i = release_onset_idx; i < count; ++i) {
        if (pressure_hpa[i] < half_p) {
            coarse_idx = i;
            found = true;
            break;
        }
    }
    if (!found) {
        coarse_idx = (release_onset_idx < count) ? release_onset_idx : (count - 1);
    }
    out_t0_coarse_s = frame_times_s[coarse_idx];

    // Optical inflection refinement within +1 frame of coarse_idx:
    // advance by 1 frame if coarse_idx is still on the pre-recovery plateau and coarse_idx+1 begins decaying.
    out_t0_idx = coarse_idx;
    out_t0_refined_s = out_t0_coarse_s;
    if (coarse_idx + 2 < count) {
        const float drop0 = opt_clear[coarse_idx] - opt_clear[coarse_idx + 1];
        const float drop1 = opt_clear[coarse_idx + 1] - opt_clear[coarse_idx + 2];
        const float thresh = 0.015f * opt_clear[coarse_idx];
        if (drop0 <= thresh && drop1 > thresh) {
            out_t0_idx = coarse_idx + 1;
            out_t0_refined_s = frame_times_s[out_t0_idx];
        }
    }
}

}  // namespace qcrt
