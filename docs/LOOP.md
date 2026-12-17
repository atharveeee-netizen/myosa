# Syzygy Deterministic Development Loop (`docs/LOOP.md`)

**Requirement:** `FR-41` — Drive automated software verification from declarative `backlog.json`, keep mutable runtime state out of git (`state.json`), emit JSON run reports (`build/loop_report.json`), and separate automated tasks from physical `human_gate` milestones (`M3-01`..`M3-04`).

---

## 1. Architecture of the Loop

```
backlog.json (declarative) ──► scripts/syzygy_loop.py ──► state.json (gitignored) + build/loop_report.json
                                      │
                                      ├──► T-01: docs_sync (--check .spec vs docs) [+ optional --with-syzygy]
                                      ├──► T-02: C++17 Core Native Build + test_core
                                      ├──► T-03: Firmware & HAL Compile Check (hardware-untested note)
                                      ├──► T-04: Python Reference & Golden Parity Tests
                                      ├──► T-05: Gateway / BleDevice Mock GATT / Privacy Tests
                                      ├──► T-06: Calibration & Analysis CLI Tests
                                      ├──► T-07: Full Multi-Seed NFR Benchmark + E2E Demo
                                      └──► M3-01..M3-04: Physical Hardware human_gate Milestones
```

## 2. Clean Rules

1. **No Git Churn:** `backlog.json` never stores runtime timestamps; execution status, retry counts, and `last_verified_at` live in `state.json` (`.gitignore`).
2. **Continue on Failure + Retries:** Failed tasks retry up to `--max-retries` times, transition to `blocked`, block only their direct dependents (`blocked_by_dep`), and allow independent tasks to continue executing before returning non-zero.
3. **Human Gates (`human_gate`):** Hardware tasks (`M3-01` M3 I2C bring-up, `M3-02` ESP32 `esp_timer` benchmark, `M3-03` live BLE GATT run, `M3-04` bench calibration/thermal study) remain `human_gate` until explicitly acknowledged with `--confirm-human-gate <ID>`. Also code-complete readiness tasks `H-04`, `H-07`, and `H-08` require human decision/hardware sign-off at Milestone M3 as recorded in `docs/M3_BRINGUP_CHECKLIST.md`.
4. **Opt-In External `syzygy` CLI:** `syzygy` validation executes without `shell=True` only when `--with-syzygy` is passed and `shutil.which("syzygy")` resolves, so any contributor can run `python scripts/syzygy_loop.py --verify-only`.
