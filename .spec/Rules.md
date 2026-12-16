# Rules & Engineering Standards (.spec/Rules.md)

## 1. ASD-STE100 Technical Writing
- Avoid marketing buzzwords and vague qualifiers.
- Use active voice and concise sentences (`<= 25` words per sentence in spec prose).
- Validate documentation with `syzygy validate`.

## 2. Code & Scientific Rigor
- Zero heap allocation after `init()` in `core/`.
- Explicit deterministic seeds in simulation, bootstrap CI, and golden tests.
- Never extrapolate clinical claims from simulated or bench data.
- Maintain 1:1 traceability from `FR-01`..`FR-42` and `NFR-01`..`NFR-09` into `tests/`.
- Attach `MANDATORY_DISCLAIMER` to every result object, BLE device info, API response, and export artifact.
