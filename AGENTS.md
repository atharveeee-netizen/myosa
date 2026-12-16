# AGENTS.md — WANTWO qCRT (`myosa`) Engineering Directives

> Repository: MYOSA Event 7.0 (IEEE APSCON 2027) — Quantitative Capillary Refill Time (qCRT) Meter.
> Source proposal: `docs/source/WANTWO_MYOSA_EOI_Proposal.pdf`.

## 1. Non-Negotiable Invariants
1. **Non-Diagnostic Wording (FR-25):** Every UI, OLED, BLE info, REST, WebSocket, and export payload MUST carry the exact constant:
   `Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.`
2. **Optical Metric Labeling (Finding F1):** Always label output `t90_optical` (never clinical CRT). Never add a diagnostic pass/fail threshold.
3. **Primary Channel Policy (Finding F2, FR-09):** Report all four channels (`R`, `G`, `B`, `C`). Select `primary_channel` as the channel with highest blanch contrast among channels passing `G6`, `G7`, and `G8`.
4. **Zero-Allocation Core (NFR-06):** Code inside `core/` MUST compile with C++17 on both host and ESP32 with zero dynamic memory allocation after `init()` and zero Arduino dependencies.
5. **Determinism & Seeds (NFR-08):** All simulation, bootstrap resampling, and golden tests take explicit seeds.
6. **Hardware Abstraction (FR-13):** Sensor drivers stay behind `qcrt::Hal`; never modify MYOSA hardware boards.
7. **Privacy & Consent (NFR-09, FR-24):** Never commit PII. Exported datasets use pseudonymous subject codes and require an explicit `consent_verified=true` flag for non-simulated trials.

## 2. Repository Structure & Canonical Paths
- `.spec/` — SYZYGY 8-File Spec-Driven Development documents.
- `docs/PRD.md`, `docs/TRD.md`, `docs/LOOP.md` — Product, technical, and loop specifications.
- `contracts/openapi.yaml` — Frozen v1.0 REST and WebSocket contract for the frontend.
- `core/` — Portable C++17 DSP, 9-gate evaluator, 8-state FSM, bootstrap CI, BLE codec, C ABI.
- `firmware/` — PlatformIO ESP32-WROOM-32E firmware + native host simulator runner.
- `python/` — Python `qcrt` package: C++ ctypes bridge, reference DSP, ground-truth simulator, FastAPI gateway, calibration, analysis CLI.
- `scripts/` — Build, golden parity, NFR benchmarks, APSCON 2-minute E2E demo, and Syzygy loop runner.
- `tests/` — C++ unit tests and Python pytest suite mapped 1:1 to FR/NFR IDs.

## 3. SYZYGY Compliance
- Validate documentation with `syzygy validate` (ASD-STE100 simplified technical English, zero buzzwords, <= 25 words per sentence where practical).
- Run `make verify` (or `python scripts/syzygy_loop.py --verify-only`) after every change.
