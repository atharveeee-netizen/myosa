# ADR-002: Dual Bootstrap Fit Confidence Intervals (`fit CI`)

- **Status:** Accepted
- **Findings Addressed:** F5, F10
- **Context:** Residuals of a smooth capillary recovery curve sampled at `36 Hz` exhibit autocorrelation under thermal and microvascular drift, causing i.i.d. residual bootstrap to produce overly narrow intervals.
- **Decision:**
  1. Implement both 200-iteration `residual` bootstrap and 200-iteration `moving_block` bootstrap (`block_len = 12`).
  2. Warm-start each refit from the Gauss-Newton MLE estimate using single-precision floats and fixed buffers.
  3. Label intervals strictly as `fit CI`, report both `moving_block` and `residual` coverage alongside exact 95% Wilson intervals in `scripts/run_bench.py`, and gate `NFR-02` pass/fail strictly on primary `moving_block` empirical coverage in `90%-98%` while retaining `residual` (~82-85%) as an expected under-coverage ablation reference.
