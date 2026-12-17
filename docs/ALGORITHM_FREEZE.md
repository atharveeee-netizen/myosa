# Algorithm Freeze Specification (`docs/ALGORITHM_FREEZE.md`)

**Frozen Algorithm Version:** `1.0.0` (`ALGO_VERSION`)  
**Classification:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

---

## 1. Scope Frozen Under `ALGO_VERSION = "1.0.0"`

The compiled C++17 core (`core/`) and its golden-parity Python reference (`python/qcrt/reference_dsp.py`) freeze the deterministic signal-processing and quality-gating pipeline under `ALGO_VERSION`:

1. **Coarse & Optical Release Detection (`FR-04`, Eq. 2):** Force/pressure threshold crossing + optical inflection refinement for `t0_s`.
2. **Normalization (`FR-06`, Eq. 4):** Dark-subtracted intensity normalized between LED-on baseline (`i_base`) and immediate post-release peak (`i_rel`).
3. **Exponential Fitting & Model-Free Cross-Check:** Damped Gauss-Newton 3-parameter mono-exponential fit (`tau_s`, `t90_optical_s = tau_s * ln(10)`, `r2`) and smoothed piecewise linear interpolation (`t90_interp_s`).
4. **Dual Bootstrap Fit CIs (`FR-07`, ADR-002):** Warm-started residual and moving-block bootstrap percentile intervals (`ci_label = "fit CI"`), never presented as clinical thresholds.
5. **Quality Gates (`G1..G9`, `FR-08`) & Primary Channel Policy (`FR-09`):** Default gate criteria and highest-contrast passing channel selection.
6. **Configuration Fingerprinting (`FR-12`):** `compute_config_hash(cfg)` hashes `ALGO_VERSION` together with all DSP, optical, pressure, IMU, and bootstrap parameters so changing `ALGO_VERSION` deterministically changes `config_hash`.

---

## 2. How a New Version Is Cut

Any intentional change to core DSP math, fit convergence criteria, gate definitions, or default gate parameters MUST follow all five steps:

1. **ADR First:** Author a numbered Architecture Decision Record in `docs/adr/` documenting the rationale and expected effect on simulated and bench trials.
2. **SemVer Bump:** Update `qcrt::ALGO_VERSION` in `core/include/qcrt/types.hpp` and `ALGO_VERSION` in `python/qcrt/constants.py` identically:
   - **MAJOR (`X.0.0`):** Incompatible changes to `t90_optical_s` semantics, normalization equations, or default gate thresholds.
   - **MINOR (`1.X.0`):** Opt-in additive algorithms/modes behind config flags whose default preserves prior behavior, or backward-compatible metadata enrichments (`H-03`..`H-05`).
   - **PATCH (`1.0.X`):** Defect fixes that restore intended specification behavior without altering default numerical behavior on valid trials.
3. **Golden Parity Update:** Update `python/qcrt/reference_dsp.py` to match and verify `python scripts/generate_golden.py` keeps max tau discrepancy within tolerance.
4. **Benchmark Non-Regression:** Run `python scripts/run_bench.py --trials 500` and compare `NFR-01` error and `NFR-02` dual CI coverage against the frozen baseline.
5. **Contract & Docs Sync:** Verify `tests/python` and `contracts/openapi.yaml` pass before tagging.

---

## 3. How Historical Data Stays Labelled

- **Database Persistence (`python/qcrt/storage.py`):** Every row in `trials` permanently records `algo_version`, `config_hash`, `config_json`, `firmware_version`, and `protocol_version` at capture time. Existing rows are never silently overwritten when upgrading software.
- **API & Wire Results (`core/`, `gateway/`):** `qcrt_algo_version()` and `TrialResult.algo_version` propagate through `CppCoreBridge`, `/api/v1/device/info`, `/api/v1/trials/run`, `/api/v1/trials/start`, and `/api/v1/trials/{id}`.
- **Dataset Exports (`python/qcrt/exporter.py`):** CSV and Parquet exports emit `algo_version` and `config_hash` on every row alongside raw frames (`frames` table / export archive), allowing raw captures to be cleanly stratified or explicitly re-evaluated offline while preserving original clinical/bench outputs verbatim.
