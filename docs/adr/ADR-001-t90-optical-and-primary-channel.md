# ADR-001: Optical Metric Naming (`t90_optical`) and Primary Channel Policy

- **Status:** Accepted
- **Findings Addressed:** F1, F2, F3
- **Context:** Clinical CRT thresholds (`<= 3.0 s`, `2.88 s`) reflect visual stopwatches or custom probes rather than single-exponential APDS9960 fits, and four optical bands (`R`, `G`, `B`, `C`) yield four `t90` estimates.
- **Decision:**
  1. Name all parametric recovery outputs `t90_optical_s` and prohibit clinical pass/fail bands.
  2. Always compute and emit all four channels (`R`, `G`, `B`, `C`).
  3. Select `primary_channel` as the channel with maximum blanch contrast (`I_rel - I_base`) among channels passing `G6`, `G7`, and `G8`.
  4. Default LED mode to `WHITE`; log `GREEN_525NM` explicitly for ablation studies.
