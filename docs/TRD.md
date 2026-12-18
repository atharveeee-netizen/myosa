# Technical Requirements Document (TRD): WANTWO qCRT Software Platform

**Version:** 1.1.0 (`ALGO_VERSION = "1.0.0"` frozen)  
**Source Baseline:** `docs/source/WANTWO_MYOSA_EOI_Proposal.pdf` and `docs/PRD.md`.  
**Scope:** Portable C++17 core, ESP32-WROOM-32E PlatformIO firmware, BLE GATT protocol, Python simulator, reference DSP, FastAPI gateway, OpenAPI v1.0 contract, calibration, and statistical analysis tools.

---

## 1. System Architecture & Findings Mitigation (F1–F12)

| Finding | Design Mitigation in Codebase |
| :--- | :--- |
| **F1** (`t90` != clinical CRT) | Output fields are named `t90_optical_s` everywhere. No clinical pass/fail band exists. |
| **F2** (4 channels, no primary rule) | All 4 channels (`R`, `G`, `B`, `C`) are computed and returned. `primary_channel` picks the highest blanch contrast (`I_rel - I_base`) among channels passing `G6`, `G7`, and `G8`. |
| **F3** (White vs 525 nm green LED) | `led_mode` (`WHITE` default, `GREEN_525NM` ablation, `OFF`) is logged in config and trial metadata. |
| **F4** (G1 5.5 N vs 80 hPa valve margin) | Default force band is `3.0 N` to `5.0 N` (`42.25 hPa` to `70.42 hPa`), leaving `~9.6 hPa` margin below the `+80 hPa` valve. Calibration CLI reports exact valve margin. |
| **F5** (Residual bootstrap autocorrelation) | Both 200-iteration `residual` bootstrap and 200-iteration `moving_block` bootstrap (`L = 12` samples default) are implemented and labeled `fit CI`. |
| **F6** (Preload & finger contact) | `G1` checks baseline preload `<= 7.0 hPa` before pressing; `G3` checks post-release pressure settles near preload (`<= 10.0 hPa`) while remaining above open-air lift-off. |
| **F7** (Sealed-chamber thermal drift) | Ambient pressure `P_amb` is re-zeroed immediately prior to `PRESS`. BMP180 temperature is logged per frame; calibration tool estimates `dP/dT`. |
| **F8** (APDS9960 timing & 9-cycle FS) | Effective full scale is `min(65535, 1025 * integration_cycles)` (`9225` at `Nc = 9`). Each frame carries `timestamp_us`, `FLAG_MISSED_SAMPLE`, and `missed_sample_count`. |
| **F9** (No human reference standard) | Platform runs simulator and bench references (`HX711`, `TMP117`) only; analysis CLI supports paired designs with explicit simulated/bench provenance tags. |
| **F10** (ESP32 `ANALYSE` compute budget) | Gauss-Newton refits warm-start from the MLE estimate (`3-6` iterations per bootstrap), run in single-precision float with fixed buffers, and support primary-channel-only fallback if wall-time exceeds `2.5 s`. |
| **F11** (Open dataset privacy) | Exports enforce pseudonymous `subject_code`, drop PII fields, and block non-simulated export unless `consent_verified == true`. |
| **F12** (Gateway independence) | Firmware + SSD1306 + BLE phone log work standalone without the Python gateway. |

---

## 2. Mathematical & Signal Processing Specification

### 2.1 Pneumatic Conversion (Proposal Eq. 1)
- Piston effective area $A_p = 7.1\text{ cm}^2 = 7.1 \times 10^{-4}\text{ m}^2$.
- Indenter area $A_i = 1.0\text{ cm}^2 = 1.0 \times 10^{-4}\text{ m}^2$.
- Gauge pressure from force: $\Delta P(\text{hPa}) = \frac{F(\text{N})}{0.071}$, force from gauge pressure: $F(\text{N}) = 0.071\,\Delta P(\text{hPa})$.
- Skin pressure: $p_s(\text{kPa}) = 10\,F(\text{N})$.

### 2.2 Release Detection & Refinement (Proposal Eq. 2, FR-04)
- Coarse release instant $t_{0,\text{coarse}} = \min\{t \ge t_{\text{rel}} : \Delta P(t) < 0.5\,\Delta P_{\text{hold}}\}$.
- Optical refinement searches $[t_{0,\text{coarse}} - 0.15\text{ s},\; t_{0,\text{coarse}} + 0.15\text{ s}]$ for peak negative optical slope ($-dI_C/dt$) optionally corroborated by IMU release jerk.
- Gate `G3` passes if $t_0 - t_{\text{rel}} \le 0.30\text{ s}$ and post-release pressure remains bounded near preload ($\Delta P_{\text{post}} \le \Delta P_{\text{post,max}}$).

### 2.3 Dark Subtraction, Normalization & Fit (Proposal Eqs. 4–7, FR-05, FR-06)
1. Compute dark offset $\bar{I}_{\text{dark},k}$ from LED-off frames bracketing the trial.
2. Subtract dark offset from baseline and recording optical samples: $I_k(t) = I_{\text{raw},k}(t) - \bar{I}_{\text{dark},k}$.
3. Baseline intensity $I_{\text{base},k}$ = median/mean of dark-corrected LED-on baseline frames.
4. Release intensity $I_{\text{rel},k}$ = mean of first 3 dark-corrected optical frames at $t \in [t_0, t_0 + 0.085\text{ s}]$.
5. Normalized recovery (Eq. 4):
   $$n_k(t) = \frac{I_k(t) - I_{\text{base},k}}{I_{\text{rel},k} - I_{\text{base},k}}$$
6. Model (Eq. 5) parameterized as rate $\lambda_k = 1 / \tau_k$:
   $$n_k(t) = A_k e^{-\lambda_k t} + c_k$$
   - Initialization: estimate $c_{k,0}$ from mean of last 15% of $[0, 10]\text{ s}$; regress $\ln(n_k(t) - c_{k,0})$ on $t$ over valid points $n_k(t) - c_{k,0} > 0.12$ and $t \le 4.5\text{ s}$.
   - Refinement: damped Gauss-Newton (`lambda_lm = 1e-4`, max 25 iterations, convergence tolerance `1e-6`) solving the $3 \times 3$ linear system with zero heap allocation.
7. Parametric time constant and $t_{90}$ (Eq. 6):
   $$\tau_k = \frac{1}{\lambda_k}, \qquad t_{90,k}^{\text{par}} = \tau_k \ln 10$$
8. Model-free $t_{90,k}^{\text{int}}$: 5-point zero-phase smoothed $n_k(t)$ linearly interpolated at first downward crossing of $0.10$.
9. Gate `G8` acceptance (Eq. 7): $R^2 \ge 0.90$ and $|t_{90}^{\text{par}} - t_{90}^{\text{int}}| / t_{90}^{\text{int}} \le 0.25$.

### 2.4 Dual Bootstrap 95% Fit CI (Proposal Eq. 8, FR-07)
- Deterministic `xorshift32` PRNG seeded by `config.bootstrap_seed`.
- Residuals $e_i = n_k(t_i) - \hat{n}_k(t_i)$, centered to mean 0.
- `B = 200` refits warm-started from $\hat{\theta}$:
  - **Residual (`RESIDUAL`)**: i.i.d. sampling with replacement from $\{e_i\}$.
  - **Moving-block (`MOVING_BLOCK`)**: circular contiguous blocks of length `block_len = 12` ($\approx 0.33\text{ s}$ at 36 Hz) sampled with replacement.
- `CI95% = [percentile(2.5), percentile(97.5)]` reported strictly as `fit CI`.

### 2.5 Hampel Median-of-3 Optical Spike Rejection (`H-03`)
- Pre-normalization only (zero smoothing): across raw baseline and recording optical counts (`R`, `G`, `B`, `C`), isolated single-sample positive or negative glitches exceeding `6.0 × max(1.4826 * MAD, 3.0)` relative to their 3-sample median (`a, b, c`) are replaced with `median(a, b, c)` before normalization (`n_k(t)`).
- Core (`reject_optical_spikes_hampel3`) and Python reference DSP (`reject_optical_spikes_hampel3_ref`) match with zero dynamic allocation and expose `rejected_spike_count`.

### 2.6 Algorithm Version Freeze (`H-01`, `ALGO_VERSION = "1.0.0"`)
- `ALGO_VERSION` is compiled into `core/` (`qcrt_core_algo_version()`), folded into `compute_config_hash()`, attached to every evaluated `ResultPacket`, REST/WS payload, session record, and CSV/Parquet export (`docs/ALGORITHM_FREEZE.md`).

---

## 3. Eight-State FSM & Nine Quality Gates

### 3.1 FSM States (FR-01)
`IDLE` $\to$ `BASELINE` $\to$ `PRESS` $\to$ `HOLD` $\to$ `RELEASE` $\to$ `RECORD` $\to$ `ANALYSE` $\to$ `RESULT` $\to$ `IDLE`.  
`ABORT` transitions from any active state back to `IDLE`.

### 3.2 Nine Quality Gates (FR-08)
| Bit | Gate | Condition | Failure Mode |
| --- | --- | --- | --- |
| `0x001` | `G1` | Preload $\le 7.0\text{ hPa}$ and peak/mean press force $\in [3.0, 5.0]\text{ N}$ (`[42.25, 70.42] hPa`) | Loose press, over-press, or preload violation |
| `0x002` | `G2` | Hold duration $\ge T_{\text{hold}}$ with $\ge 85\%$ in-band samples | Early release or unstable hold |
| `0x004` | `G3` | $t_0 - t_{\text{rel}} \le 0.30\text{ s}$ and post-release $\Delta P \le 10.0\text{ hPa}$ | Slow release or lingering load |
| `0x008` | `G4` | Accel perturbation RMS $\le 0.08\,g$, gyro RMS $\le 15^\circ/\text{s}$, tilt $\le 25^\circ$ | Table tap, tremor, or tilt |
| `0x010` | `G5` | Dark frames present and $\bar{I}_{\text{dark}} \le 5\%$ of $\text{FS}_{\text{eff}}$ | Light leak or missing dark frames |
| `0x020` | `G6` | Max optical reading $< 0.80 \times \text{FS}_{\text{eff}}$ | Optical saturation / clipping |
| `0x040` | `G7` | Default `g7_mode = "absolute"`: $I_{\text{rel},k} - I_{\text{base},k} \ge \Delta I_{\min}$ (`120` counts). Opt-in `g7_mode = "cnr"` (`ADR-005`): $(I_{\text{rel},k} - I_{\text{base},k}) / \max(\sigma_{\text{base},k}, 2) \ge 6.0$ | Insufficient blanch contrast |
| `0x080` | `G8` | $R^2 \ge 0.90$ and $|t_{90}^{\text{par}} - t_{90}^{\text{int}}| / t_{90}^{\text{int}} \le 0.25$ | Poor exponential fit or non-monotonic recovery |
| `0x100` | `G9` | Optional SI7021 skin temp $\ge 28.0^\circ\text{C}$ (disabled by default) | Cold-hands perfusion artifact |

### 3.3 Startup Boot Self-Check Outside FSM (`H-08`)
- Before `g_fsm.init()`, `BootCheck::run()` (`core/src/self_check.cpp`) executes outside the 8-state measurement FSM with `LED_EN = OFF`: samples dark baselines (`R, G, B, C`), loads/persists per-unit dark offsets in ESP32 NVS (`qcrt_nvs` via `Hal`), and sets `device_status = "OK"` if dark leakage `<= 0.05 × FS_eff`, else `"Check hood"` (exposed over `DEVICE_INFO`, `GET /api/v1/device/info`, and `[BOOT_CHECK]` serial line).

---

## 4. Hardware Abstraction & BLE GATT Specification

### 4.1 I²C Bus & Pin Map (400 kHz target verified at M3)
- `0x39`: APDS9960 RGBC (`Nc = 9` cycles, `ATIME = 0xF7`, AVALID polling at 36 Hz)
- `0x77`: BMP180 barometer (async state machine, OSS 1–2, 25–50 Hz)
- `0x69`: MPU6050 6-axis IMU ($\ge 50\text{ Hz}$; EOI Table 2 originally listed `0x68`, confirmed at `0x69` on MYOSA `AccelAndGyro` during M3 400 kHz hardware bring-up, with `0x68` runtime fallback)
- `0x3C`: SSD1306 128x64 OLED (page-wise refresh; **silent during `RECORD`**)
- `0x40`: Optional SI7021 (Legacy kit only, off by default)
- GPIOs (`firmware/include/pins.hpp`): `PIN_BTN = 4` (`GPIO4`, active low), `PIN_LED_EN = 16` (`GPIO16`, N-MOSFET gate with 100 $\Omega$ / 10 k$\Omega$ pulldown), `PIN_I2C_SDA = 21`, `PIN_I2C_SCL = 22` (`OLED_RESET = -1`).

### 4.2 BLE GATT Service (`4fafc201-1fb5-459e-8fcc-c5c9c331914b`)
- `...914c` **CONTROL** (Write): opcodes `0x01 START`, `0x02 ABORT`, `0x03 SET_CONFIG`, `0x04 REQUEST_DUMP`, `0x05 PING`
- `...914d` **STATE** (Read/Notify): 24-byte packed packet with CRC-16/CCITT-FALSE
- `...914e` **FRAME_STREAM** (Notify): 32-byte packed sensor frame with `seq_no` and CRC-16
- `...914f` **RESULT** (Read/Notify): 112-byte packed multi-channel result + `config_hash` + `analyse_us` (`esp_timer` microseconds at reserved bytes `104..107`) + `CRC-16`
- `...9150` **TRIAL_DUMP** (Notify/Indicate): chunked raw frames for dropped-frame recovery (FR-23)
- `...9151` **DEVICE_INFO** (Read): firmware version, protocol version (`1`), disclaimer string

---

## 5. Requirements Traceability Matrix

| Requirement | Implementation Module(s) | Verification Test(s) |
| --- | --- | --- |
| `FR-01` | `core/src/fsm.cpp` | `test_core.cpp`, `test_gates_and_fsm.py` |
| `FR-02` | `core/include/qcrt/types.hpp`, `firmware/src/myosa_hal.cpp` | `test_core.cpp`, `test_protocol_crc.py` |
| `FR-03` | `core/src/gates.cpp`, `core/src/fsm.cpp` | `test_core.cpp`, `test_gates_and_fsm.py` |
| `FR-04` | `core/src/dsp.cpp`, `core/src/gates.cpp` | `test_core.cpp`, `test_gates_and_fsm.py` |
| `FR-05` | `core/src/dsp.cpp`, `core/src/gates.cpp` | `test_core.cpp`, `test_gates_and_fsm.py` |
| `FR-06` | `core/src/dsp.cpp`, `python/qcrt/reference_dsp.py` | `test_core.cpp`, `test_golden_parity.py` |
| `FR-07` | `core/src/bootstrap.cpp` | `test_core.cpp`, `test_simulator_nfr.py` |
| `FR-08` | `core/src/gates.cpp` | `test_core.cpp`, `test_gates_and_fsm.py` |
| `FR-09` | `core/src/fsm.cpp`, `python/qcrt/reference_dsp.py` | `test_core.cpp`, `test_gates_and_fsm.py` |
| `FR-10` | `firmware/src/myosa_hal.cpp` | `test_core.cpp` (OLED silent flag in RECORD) |
| `FR-11` | `core/src/protocol.cpp`, `python/qcrt/protocol.py` | `test_protocol_crc.py`, `test_core.cpp` |
| `FR-12` | `core/src/config.cpp` | `test_core.cpp`, `test_gateway_contract.py` |
| `FR-13` | `core/`, `firmware/src/sim_hal.cpp`, `firmware/src/main.cpp` | `scripts/build_core.py` |
| `FR-20`..`FR-25` | `python/qcrt/device.py`, `storage.py`, `exporter.py`, `gateway/` | `test_gateway_contract.py`, `test_mandatory_wording.py` |
| `FR-30`..`FR-33` | `python/qcrt/simulator.py`, `reference_dsp.py`, `analysis.py`, `calibration.py` | `test_golden_parity.py`, `test_simulator_nfr.py`, `test_calibration_analysis.py` |
| `FR-40`..`FR-42` | `.github/workflows/ci.yml`, `scripts/syzygy_loop.py`, `docs/` | `scripts/syzygy_loop.py --verify-only` |
| `NFR-01`..`NFR-09` | `scripts/run_bench.py`, `core/`, `tests/python/` | `test_simulator_nfr.py`, `test_mandatory_wording.py`, `run_bench.py` |

## 8. Deterministic Quality Label Rules (`H-05`)

Every evaluated trial produces a deterministic three-level `quality_label` (`Good`, `Fair`, `Rejected`) without machine learning models or 0–100 numeric sub-scores:

1. **`Rejected`:** Any enabled quality gate (`G1..G9`) fails or no optical channel passes `G6..G8` (`passed = false`).
2. **`Good`:** All enabled gates pass (`passed = true`), AND on the winning `primary_channel` with bootstrap fit CI:
   - `r2 >= quality_good_min_r2` (**provisional default:** `0.95`), AND
   - `(fit_ci_high_s - fit_ci_low_s) / max(t90_optical_s, 1e-4) <= quality_good_max_ci_rel_width` (**provisional default:** `0.25`), AND
   - `rejected_spike_count <= quality_good_max_spikes` (**provisional default:** `4`).
3. **`Fair`:** All enabled gates pass (`passed = true`), AND one or more provisional margins (`r2`, relative fit-CI width, or corrected outlier spike count) fall outside the `Good` band.

Thresholds `quality_good_min_r2`, `quality_good_max_ci_rel_width`, and `quality_good_max_spikes` are configurable in `Config`/`QcrtConfig` and explicitly **provisional** pending M3 pilot data calibration; clinical UI views display only the plain text label (`Good`, `Fair`, or `Rejected`).

---

### 4.3 Serial Telemetry & Timing Honesty (`X-06`)
- **RESULT (`QCRT_RESULT` / `0x914F`):** Reports `r.analyse_us` from `esp_timer` inside the `ANALYSE` state directly; `0` means unmeasured and is normalized to `None`/`null` in Python/SQLite (never substituted from full `fsm.step()` duration).
- **Per-Frame Serial Stream (`QCRT_FRAME`):** Disabled in the default production build (`[env:esp32_myosa]`) and enabled only in `[env:esp32_myosa_serial]` via `-DQCRT_SERIAL_LOG=1`, draining a lock-free queue on a low-priority Core 0 task (`serial_log_task`) outside `g_fsm_mutex`.

---

## 9. Device vs Host Evaluation Agreement & Authoritative Source (`X-05`)

During hardware BLE trials (`BleDevice._finalize_raw_trial`), both the firmware (`device_result`, transmitted over GATT `RESULT`) and the host (`CppCoreBridge::evaluate_trial`, executed on the lossless recovered `frames` series in double precision) evaluate the captured trial. Every trial with a `device_result` packet runs a deterministic parity check across three criteria:

1. **Optical Refill Time (`t90_optical_s`):** Either both device and host report no headline value (`None`), or `|t90_device - t90_host| <= 0.05 s`.
2. **Quality Gate Mask (`failed_gate_mask`):** Exact bitwise equality between device and host gate failure masks.
3. **Algorithm Version (`ALGO_VERSION`):** Exact string equality between the firmware's reported algorithm version and the host `ALGO_VERSION` (verified via `DEVICE_INFO` or matching `config_hash`).

**Authoritative Source & Disagreement Policy:**
- When all three checks match (`device_host_agree = true`, `review_status = "ok"`), the lossless host raw-frame re-evaluation (`frames` + double-precision `CppCoreBridge`) is the **authoritative archival record**, with on-device BLE evaluation parity confirmed.
- When any criterion diverges (`device_host_agree = false`, `review_status = "needs review"`), **neither source is silently chosen as authoritative**. Both `device_result` and host metrics plus `device_host_diff` are persisted in SQLite (`trials`) and dataset exports, and the operator UI displays an explicit `"Needs review"` warning showing both sensor and app values side by side for human inspection before downstream use.

