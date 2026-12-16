# WANTWO qCRT Dataset Datasheet

> **Mandatory Notice:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

## 1. Provenance & Scope
- **Source Types:** `simulated` (synthetic ground-truth curves with controlled noise and fault modes) or `bench` (breakout / simulator rig validation). Human-subject entries are disallowed unless `consent_verified = true` under institutional ethics approval.
- **Identification:** Only pseudonymous `subject_code` identifiers are permitted (`NFR-09`).

## 2. Schema Summary
- `trial_id`, `session_id`, `subject_code`, `source_type`, `consent_verified`, `mst_tone`
- `passed`, `failed_gate_mask`, `primary_failed_gate`, `primary_channel`
- `t90_optical_s`, `fit_ci_low_s`, `fit_ci_high_s`, `ci_method`, `ci_label`
- Per-channel (`R`, `G`, `B`, `C`): `tau_s`, `t90_optical_s`, `t90_interp_s`, `r2`, `contrast_counts`, `passed`
- `config_hash`, `firmware_version`, `protocol_version`, `mandatory_disclaimer`

## 3. Limitations
- `t90_optical_s` measures optical exponential recovery time to 90% blanch recovery (`tau * ln(10)`). It is not calibrated to visual clinical capillary refill time (`3.0 s` / `2.88 s` cut-offs).
