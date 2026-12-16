# Workflow: Syzygy Deterministic Development Loop

1. Inspect `backlog.json` and `.spec/Tracker.md` for the next pending task (`status == "pending"`).
2. Check dependency readiness (`depends_on` all `"done"`).
3. Implement code and tests strictly within the scope of that backlog item and `docs/TRD.md`.
4. Run the deterministic verifier:
   ```powershell
   python scripts/syzygy_loop.py --task <TASK_ID>
   ```
5. The verifier executes:
   - C++17 native compile + `test_core` execution
   - `pytest` unit, golden parity, contract, and disclaimer checks
   - `syzygy validate` on modified docs/specs
   - NFR benchmark and E2E demo checks when tagged on the task
6. Only mark a task `"done"` in `backlog.json` when all verifier commands exit `0`.
7. Repeat until all R0/R1 tasks pass and `make verify` + `make bench` + `make e2e` are green.
