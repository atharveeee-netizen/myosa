# qCRT Domain Invariants

1. Always use the single canonical disclaimer string from `core/include/qcrt/types.hpp` (`qcrt::MANDATORY_DISCLAIMER`) and `python/qcrt/constants.py` (`MANDATORY_DISCLAIMER`).
2. Never rename `t90_optical_s` to `crt_s`. Never implement a 2.88 s or 3.0 s clinical alarm threshold.
3. Always compute both `residual` and `moving_block` 200-iteration bootstrap 95% confidence intervals and label them `fit CI`.
4. Never skip a failed quality gate (`G1`–`G9` when enabled). If any active gate fails, suppress the headline `t90_optical_s` (`has_headline = false`) and expose `primary_failed_gate` and `failed_gate_mask`.
5. Maintain strict parity between `core/` (C++17) and `python/qcrt/reference_dsp.py` via `scripts/generate_golden.py` and `tests/python/test_golden_parity.py`.
6. Every FR (`FR-01`..`FR-42`) and NFR (`NFR-01`..`NFR-09`) must be referenced in test names or docstrings.
