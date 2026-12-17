# ADR-005: Configurable Gate G7 Contrast-to-Noise Ratio (`g7_mode = absolute | cnr`)

- **Status:** Accepted (Default remains `absolute`; changing default to `cnr` requires `HUMAN-GATE` sign-off)
- **Requirement References:** `FR-08`, `FR-09`, `FR-30`, `H-04`
- **Context:**
  Gate G7 guards against insufficient blanching optical contrast before exponential curve normalization (`normalize_recovery`). The frozen `ALGO_VERSION = "1.0.0"` default evaluates `contrast_counts = i_rel - i_base >= min_contrast_counts` (`120.0` counts). On high melanin concentrations (MST 8–10) or dimmed optical paths, raw modulation amplitude can fall just below `120` counts while still maintaining high signal-to-noise recovery when baseline optical noise (`sigma_base`) is low (`10–18` counts). Conversely, unshielded glare raises baseline shot noise, making a fixed count threshold overly permissive. Crucially, DSP gates must remain objective and physical without taking skin tone (`mst_tone`) as an algorithmic input or tuning skin-tone-regressed thresholds.
- **Decision:**
  1. Add `G7Mode` enum (`ABSOLUTE = 0`, `CNR = 1`) to `core/include/qcrt/types.hpp` and `QcrtConfig` (`g7_mode: "absolute" | "cnr"`, default `"absolute"`), hashed directly into `compute_config_hash`.
  2. Add provisional threshold `g7_min_cnr = 6.0` (dimensionless baseline-noise multiples) and compute baseline sample standard deviation `sigma_base` from the spike-cleaned LED-on baseline window `[baseline_start, baseline_end)` with a minimum quantization/floor guard (`max(sigma_base, 2.0f)`).
  3. Under `g7_mode = "cnr"`, Gate G7 evaluates `(contrast_counts > 0.0f) && (cnr >= cfg.g7_min_cnr)` where `cnr = contrast_counts / max(sigma_base, 2.0f)`. Zero skin-tone metadata enters `evaluate_trial` or `evaluate_trial_reference`.
  4. Report per-MST pass rates for both `absolute` and `cnr` side by side in `scripts/run_bench.py` (CLI only).
  5. Record explicit `HUMAN-GATE` review criteria in `docs/M3_BRINGUP_CHECKLIST.md` so an engineering lead/clinical advisor decides whether to switch the default after inspecting synthetic stress and M3 bench hardware captures.
