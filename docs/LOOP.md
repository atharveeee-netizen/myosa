# Syzygy Deterministic Development Loop (`docs/LOOP.md`)

**Requirement:** `FR-41` — Drive implementation from a machine-readable backlog (`backlog.json`) with a deterministic verifier and SYZYGY CLI integration.

---

## 1. Architecture of the Loop

```
backlog.json ──► scripts/syzygy_loop.py ──► Task Execution & Code Check
                       │
                       ├──► 1. C++17 Native Build + test_core
                       ├──► 2. Python Reference & Golden Parity Tests
                       ├──► 3. FastAPI / OpenAPI Contract & Disclaimer Tests
                       ├──► 4. SYZYGY ASD-STE100 Audit (`syzygy validate`)
                       └──► 5. NFR Benchmarks (`run_bench.py`) & E2E Demo (`run_e2e_demo.py`)
```

## 2. Real SYZYGY CLI Integration (`ADAPT` Finalized)

Inspected from `syzygy --help`:
- **Project Synthesis:** `syzygy new "<Prompt>" --domain edge --brand linear --dir <DIR>`
- **Anti-Slop Audit:** `syzygy validate "<Text>"`
- **Academic Index:** `syzygy research "<Topic>"`
- **Security Audit:** `syzygy audit --target http://127.0.0.1:8000`
- **Hardware Sizing:** `syzygy architect "deploy on esp32-wroom-32e"`

`scripts/syzygy_loop.py` executes `syzygy validate` directly against `.spec/*.md`, `docs/PRD.md`, `docs/TRD.md`, and `README.md` without placeholder stubs.

## 3. Backlog Schema (`backlog.json`)

Each task entry contains:
- `id`: Stable identifier (e.g., `T-01`).
- `release`: `R0`, `R1`, `R2`, or `R3`.
- `title`: Imperative summary.
- `fr_nfr`: Linked requirements (`FR-*`, `NFR-*`).
- `depends_on`: Task IDs required prior to verification.
- `verify_cmd`: Deterministic command or check group (`core`, `python`, `bench`, `e2e`, `syzygy`).
- `status`: `"pending" | "in_progress" | "done" | "blocked"`.
- `last_verified_at`: ISO-8601 UTC timestamp recorded on pass.

## 4. Running the Loop

```bash
# Run deterministic loop verification across all tasks in backlog.json
python scripts/syzygy_loop.py

# Verify a single task
python scripts/syzygy_loop.py --task T-04

# Check full repository verification (CI parity)
make verify
```

A task transitions to `"done"` strictly when every dependency is `"done"` and its verifier exits with code `0`.
