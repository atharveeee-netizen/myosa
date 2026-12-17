"""Canonical constants and configuration defaults for WANTWO qCRT."""

from __future__ import annotations

from dataclasses import dataclass
import math

MANDATORY_DISCLAIMER = (
    "Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. "
    "Does not replace clinical judgment."
)

PROTOCOL_VERSION = 1
FIRMWARE_VERSION = "0.1.0-r0"
ALGO_VERSION = "1.0.0"
EXPORT_SCHEMA_VERSION = "1.1.0"
LN10 = math.log(10.0)

CHANNELS = ("R", "G", "B", "C")
GATE_NAMES = {
    1: "G1",
    2: "G2",
    3: "G3",
    4: "G4",
    5: "G5",
    6: "G6",
    7: "G7",
    8: "G8",
    9: "G9",
}

FLAG_NONE = 0x0000
FLAG_LED_ON = 0x0001
FLAG_MISSED_SAMPLE = 0x0002
FLAG_PRESSURE_FRESH = 0x0004
FLAG_COLD_HANDS_VALID = 0x0008
FLAG_SIMULATED = 0x0010
FLAG_OLED_SILENT = 0x0020

GATE_G1_PRESS = 0x0001
GATE_G2_HOLD = 0x0002
GATE_G3_RELEASE = 0x0004
GATE_G4_MOTION = 0x0008
GATE_G5_DARK = 0x0010
GATE_G6_CLIPPING = 0x0020
GATE_G7_CONTRAST = 0x0040
GATE_G8_FIT = 0x0080
GATE_G9_COLD_HANDS = 0x0100

LED_MODE_TO_INT = {"WHITE": 0, "GREEN_525NM": 1, "OFF": 2}
CI_METHOD_TO_INT = {"residual": 0, "moving_block": 1}
G7_MODE_TO_INT = {"absolute": 0, "cnr": 1}
QUALITY_LABEL_NAMES = {0: "Rejected", 1: "Fair", 2: "Good"}


@dataclass
class QcrtConfig:
    force_min_n: float = 3.0
    force_max_n: float = 5.0
    preload_max_hpa: float = 7.0
    post_release_max_hpa: float = 10.0
    valve_limit_hpa: float = 78.0
    hold_duration_s: float = 5.0
    release_max_lag_s: float = 0.30
    optical_fs_hz: float = 36.0
    integration_cycles: int = 9
    baseline_duration_s: float = 2.0
    record_duration_s: float = 10.0
    dark_frame_count: int = 4
    accel_rms_max_g: float = 0.08
    gyro_rms_max_dps: float = 15.0
    level_tilt_max_deg: float = 25.0
    dark_max_frac: float = 0.05
    clip_frac: float = 0.80
    min_contrast_counts: float = 120.0
    min_r2: float = 0.90
    max_t90_rel_diff: float = 0.25
    enable_g9_cold_hands: bool = False
    cold_hands_min_c: float = 28.0
    led_mode: str = "WHITE"
    ci_method: str = "moving_block"
    bootstrap_iterations: int = 200
    bootstrap_block_len: int = 12
    bootstrap_seed: int = 1337
    piston_area_cm2: float = 7.1
    enable_spike_rejection: bool = True
    g7_mode: str = "absolute"
    g7_min_cnr: float = 6.0
    # Provisional deterministic quality-label thresholds (H-05)
    quality_good_min_r2: float = 0.95
    quality_good_max_ci_rel_width: float = 0.25
    quality_good_max_spikes: int = 4

    def force_to_hpa(self, force_n: float) -> float:
        return force_n / (self.piston_area_cm2 * 0.01)

    def hpa_to_force(self, delta_p_hpa: float) -> float:
        return delta_p_hpa * (self.piston_area_cm2 * 0.01)

    def effective_full_scale(self) -> float:
        return min(65535.0, 1025.0 * float(self.integration_cycles))
