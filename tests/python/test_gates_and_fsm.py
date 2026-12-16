"""FR-01..FR-13, NFR-07: Quality gates G1..G9 pass/fail, primary channel policy, and config hash."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import pytest
from qcrt.constants import (
    GATE_G1_PRESS,
    GATE_G2_HOLD,
    GATE_G3_RELEASE,
    GATE_G4_MOTION,
    GATE_G5_DARK,
    GATE_G6_CLIPPING,
    GATE_G7_CONTRAST,
    GATE_G8_FIT,
    GATE_G9_COLD_HANDS,
    QcrtConfig,
)
from qcrt.core_bridge import CppCoreBridge
from qcrt.simulator import SimScenario, simulate_trial


def test_fr01_fr10_fr13_cpp_fsm_and_native_firmware() -> None:
    """FR-01, FR-02, FR-03, FR-04, FR-05, FR-10, FR-13: Run compiled C++ unit test suite and native firmware."""
    for exe_name in ("test_core.exe", "test_core", "firmware_native.exe", "firmware_native"):
        p = ROOT / "build" / exe_name
        if p.exists():
            res = subprocess.run([str(p)], check=False, capture_output=True, text=True)
            assert res.returncode == 0, res.stderr or res.stdout


@pytest.mark.parametrize(
    "fault,expected_gate_bit,expected_name",
    [
        ("G1", GATE_G1_PRESS, "G1"),
        ("VALVE_CLAMP", GATE_G1_PRESS, "G1"),
        ("G2", GATE_G2_HOLD, "G2"),
        ("G3", GATE_G3_RELEASE, "G3"),
        ("G4", GATE_G4_MOTION, "G4"),
        ("G5", GATE_G5_DARK, "G5"),
        ("G6", GATE_G6_CLIPPING, "G6"),
        ("G7", GATE_G7_CONTRAST, "G7"),
        ("G8", GATE_G8_FIT, "G8"),
    ],
)
def test_fr08_nfr07_every_gate_rejects_and_suppresses_headline(
    fault: str, expected_gate_bit: int, expected_name: str
) -> None:
    """FR-08, NFR-07: Every fault injector triggers its expected gate and hides t90_optical_s."""
    bridge = CppCoreBridge()
    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.6, fault=fault, seed=901), cfg)
    res = bridge.evaluate_trial(1, cfg, sim["frames"], sim["windows"])
    assert res["passed"] is False
    assert res["has_headline"] is False
    assert res["t90_optical_s"] is None
    assert (res["failed_gate_mask"] & expected_gate_bit) != 0
    assert res["primary_failed_gate"] == expected_name


def test_fr08_g9_optional_cold_hands() -> None:
    """FR-08: Gate G9 is off by default and rejects cold hands (<28 C) only when enabled."""
    bridge = CppCoreBridge()
    cfg_off = QcrtConfig(enable_g9_cold_hands=False)
    sim = simulate_trial(SimScenario(true_tau_s=1.6, fault="G9", seed=902), cfg_off)
    res_off = bridge.evaluate_trial(1, cfg_off, sim["frames"], sim["windows"])
    assert res_off["passed"] is True

    cfg_on = QcrtConfig(enable_g9_cold_hands=True)
    res_on = bridge.evaluate_trial(2, cfg_on, sim["frames"], sim["windows"])
    assert res_on["passed"] is False
    assert (res_on["failed_gate_mask"] & GATE_G9_COLD_HANDS) != 0


def test_fr09_fr12_primary_channel_and_config_hash() -> None:
    """FR-09, FR-12: Green 525 nm LED switches primary_channel to G; config_hash reflects settings."""
    bridge = CppCoreBridge()
    cfg_w = QcrtConfig(led_mode="WHITE")
    cfg_g = QcrtConfig(led_mode="GREEN_525NM")
    assert bridge.config_hash(cfg_w) != bridge.config_hash(cfg_g)

    sim = simulate_trial(SimScenario(true_tau_s=1.7, led_mode="GREEN_525NM", seed=903), cfg_g)
    res = bridge.evaluate_trial(1, cfg_g, sim["frames"], sim["windows"])
    assert res["passed"] is True
    assert res["primary_channel"] == "G"
    assert res["config_hash"] == bridge.config_hash(cfg_g)
