#!/usr/bin/env python3
"""Generate deterministic golden vectors and verify C++ core vs Python reference DSP (FR-31)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from qcrt.constants import CHANNELS, QcrtConfig
from qcrt.core_bridge import CppCoreBridge
from qcrt.reference_dsp import evaluate_trial_reference
from qcrt.simulator import SimScenario, simulate_trial


def generate_and_verify(out_dir: Path | None = None) -> dict:
    bridge = CppCoreBridge()
    cfg = QcrtConfig()
    cases = [
        ("nominal_tau_1_5_mst4", SimScenario(true_tau_s=1.5, mst_tone=4, seed=101)),
        ("fast_tau_1_0_mst2", SimScenario(true_tau_s=1.0, mst_tone=2, seed=102)),
        ("slow_tau_4_5_mst7", SimScenario(true_tau_s=4.5, mst_tone=7, seed=103)),
        ("green_525nm_ablation", SimScenario(true_tau_s=2.0, mst_tone=5, led_mode="GREEN_525NM", seed=104)),
        ("missed_frame_resilient", SimScenario(true_tau_s=1.8, mst_tone=3, fault="MISSED_FRAME", seed=105)),
    ]

    report = {"cases": [], "max_tau_diff_s": 0.0, "max_t90_diff_s": 0.0}
    for idx, (name, scen) in enumerate(cases, start=1):
        cfg_case = QcrtConfig(led_mode=scen.led_mode)
        sim_out = simulate_trial(scen, cfg_case)
        cpp_res = bridge.evaluate_trial(idx, cfg_case, sim_out["frames"], sim_out["windows"])
        ref_res = evaluate_trial_reference(cfg_case, sim_out["frames"], sim_out["windows"])

        assert cpp_res["passed"], f"{name}: C++ trial unexpectedly failed ({cpp_res['primary_failed_gate']})"
        assert cpp_res["primary_channel"] == ref_res["primary_channel"], (
            f"{name}: primary channel mismatch C++={cpp_res['primary_channel']} ref={ref_res['primary_channel']}"
        )

        ch_diffs = {}
        for ch in CHANNELS:
            c_ch = cpp_res["channels"][ch]
            r_ch = ref_res["channels"][ch]
            if c_ch["passed"] and r_ch["passed"]:
                tau_diff = abs(c_ch["tau_s"] - r_ch["tau_s"])
                t90_diff = abs(c_ch["t90_optical_s"] - r_ch["t90_optical_s"])
                report["max_tau_diff_s"] = max(report["max_tau_diff_s"], tau_diff)
                report["max_t90_diff_s"] = max(report["max_t90_diff_s"], t90_diff)
                ch_diffs[ch] = {"tau_diff_s": tau_diff, "t90_diff_s": t90_diff}

        report["cases"].append({
            "name": name,
            "true_tau_s": scen.true_tau_s,
            "primary_channel": cpp_res["primary_channel"],
            "cpp_t90_optical_s": cpp_res["t90_optical_s"],
            "channel_diffs": ch_diffs,
        })

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "golden_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = generate_and_verify(ROOT / "build" / "golden")
    print(json.dumps(rep, indent=2))
