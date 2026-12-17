# Contributing to WANTWO qCRT

> **Mandatory Regulatory Scope:** WANTWO qCRT outputs a non-diagnostic perfusion indicator (`t90_optical`). Never add clinical diagnostic bands, pass/fail sepsis cutoffs, or personally identifiable subject data.

## Development Workflow
1. Fork/clone the repository and install Python dev dependencies:
   ```bash
   pip install -e "./python[dev]"
   ```
2. Canonical specifications live in `docs/PRD.md` and `docs/TRD.md`. After editing them, regenerate derived summaries and the traceability matrix:
   ```bash
   python scripts/sync_docs.py
   python scripts/generate_trace.py
   ```
3. Run pre-commit hooks (`ruff`, `clang-format`) and the full verification suite before opening a PR:
   ```bash
   make verify
   ```
4. `contracts/openapi.yaml` (v1.0) is frozen for UI/gateway parity. Keep internal UI helpers `include_in_schema=False` and run `pytest tests/python/test_gateway_contract.py`.
5. Zero dynamic heap allocation after `init()` and zero Arduino headers are enforced in `core/`.
