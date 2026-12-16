# Product Requirements Document (.spec/PRD.md)

**Project:** WANTWO qCRT — MYOSA-Native Quantitative Capillary Refill Time Meter  
**Classification:** Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.

## 1. Objective
Replace subjective manual bedside capillary refill timing with a deterministic pneumatic-optical measurement on the MYOSA Mini Kit (`ESP32-WROOM-32E`, `BMP180`, `APDS9960`, `MPU6050`, `SSD1306`).

## 2. Core Capabilities
- **Closed-Loop Pneumatics & Optics (`FR-01`..`FR-05`):** Measure chamber gauge pressure via BMP180 over a `7.1 cm^2` rolling-diaphragm piston, hold `3.0-5.0 N` (`42.25-70.42 hPa`), detect release `t0`, subtract LED-off dark frames, and sample `R, G, B, C` at `36 Hz`.
- **On-Device DSP & Dual Bootstrap (`FR-06`..`FR-09`):** Normalize recovery, fit $n_k(t) = A_k e^{-t/\tau_k} + c_k$ via warm-started Gauss-Newton, report $t_{90,\text{optical}} = \tau \ln 10$, validate against model-free $t_{90}^{\text{int}}$, and compute 200-iteration residual and moving-block 95% `fit CI`.
- **Nine Quality Gates (`G1`..`G9`):** Reject invalid presses, holds, releases, motion artifacts, dark-frame leaks, saturation, low blanch contrast, or poor fits while naming the failed gate.
- **Hardware-Optional Simulator & Gateway (`FR-20`..`FR-33`):** Run identical C++17 core logic on host and ESP32, expose frozen OpenAPI v1.0 `/api/v1` REST/WebSocket gateway, and provide HX711/TMP117 calibration and Bland-Altman/ICC analysis tools.
