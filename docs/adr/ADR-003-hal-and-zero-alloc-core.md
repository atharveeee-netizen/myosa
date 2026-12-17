# ADR-003: Zero-Allocation C++17 Core Behind Hardware Abstraction Layer

- **Status:** Accepted
- **Findings Addressed:** F8, F10, NFR-06, FR-13
- **Context:** The MYOSA Mini Kit hardware arrives at M3, yet DSP, FSM, and gate verification must run deterministically on host during M2 and compile unchanged for `ESP32-WROOM-32E`.
- **Decision:**
  1. Isolate all hardware dependencies behind `qcrt::Hal`.
  2. Restrict `core/` to C++17 with fixed-capacity arrays (`MAX_SAMPLES = 720`), zero dynamic allocation after `init()`, and zero Arduino headers.
  3. Expose a pure C ABI (`core/include/qcrt/capi.h`) so Python executes the exact compiled C++ core via `ctypes` without requiring host compiler toolchains beyond CMake/MSVC/GCC.
  4. Run startup optical dark/offset checks (`BootCheck` in `core/src/self_check.cpp`) outside the 8-state FSM via NVS virtual hooks on `qcrt::Hal` (`read_nvs_dark_offset` / `write_nvs_dark_offset`), verified with mock HAL tests ahead of ESP32 bring-up.
