"""FR-31: Golden vector parity between compiled C++17 core and Python reference DSP."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import pytest
from qcrt.constants import CHANNELS, QcrtConfig
from qcrt.core_bridge import CppCoreBridge
from qcrt.reference_dsp import evaluate_trial_reference
from qcrt.simulator import SimScenario, simulate_trial


@pytest.mark.parametrize(
    "tau_s,mst_tone,led_mode,fault",
    [
        (1.5, 4, "WHITE", None),
        (1.0, 2, "WHITE", None),
        (4.5, 7, "WHITE", None),
        (2.0, 5, "GREEN_525NM", None),
        (1.8, 3, "WHITE", "MISSED_FRAME"),
        (1.9, 4, "WHITE", "OPTICAL_SPIKE"),
    ],
)
def test_fr31_cpp_python_golden_parity(tau_s: float, mst_tone: int, led_mode: str, fault: str | None) -> None:
    """FR-31, FR-06, FR-09: Verify C++ core matches Python reference DSP within 1e-4 s."""
    bridge = CppCoreBridge()
    cfg = QcrtConfig(led_mode=led_mode)
    sim = simulate_trial(
        SimScenario(true_tau_s=tau_s, mst_tone=mst_tone, led_mode=led_mode, fault=fault, seed=700 + mst_tone),
        cfg,
    )
    cpp_res = bridge.evaluate_trial(1, cfg, sim["frames"], sim["windows"])
    ref_res = evaluate_trial_reference(cfg, sim["frames"], sim["windows"])

    assert cpp_res["passed"] is True
    assert cpp_res["primary_channel"] == ref_res["primary_channel"]
    for ch in CHANNELS:
        c_ch = cpp_res["channels"][ch]
        r_ch = ref_res["channels"][ch]
        if c_ch["passed"] and r_ch["passed"]:
            assert abs(c_ch["tau_s"] - r_ch["tau_s"]) < 1e-4
            assert abs(c_ch["t90_optical_s"] - r_ch["t90_optical_s"]) < 1e-4
