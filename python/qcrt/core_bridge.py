"""ctypes bridge executing the compiled C++17 qcrt_core shared library."""

from __future__ import annotations

import ctypes
import platform
from pathlib import Path
from typing import Any, Dict, List

from .constants import (
    ALGO_VERSION,
    CHANNELS,
    CI_METHOD_TO_INT,
    G7_MODE_TO_INT,
    GATE_NAMES,
    LED_MODE_TO_INT,
    MANDATORY_DISCLAIMER,
    QUALITY_LABEL_NAMES,
    QcrtConfig,
)


class _CConfig(ctypes.Structure):
    _fields_ = [
        ("force_min_n", ctypes.c_float),
        ("force_max_n", ctypes.c_float),
        ("preload_max_hpa", ctypes.c_float),
        ("post_release_max_hpa", ctypes.c_float),
        ("valve_limit_hpa", ctypes.c_float),
        ("hold_duration_s", ctypes.c_float),
        ("release_max_lag_s", ctypes.c_float),
        ("optical_fs_hz", ctypes.c_float),
        ("integration_cycles", ctypes.c_uint8),
        ("accel_rms_max_g", ctypes.c_float),
        ("gyro_rms_max_dps", ctypes.c_float),
        ("level_tilt_max_deg", ctypes.c_float),
        ("dark_max_frac", ctypes.c_float),
        ("clip_frac", ctypes.c_float),
        ("min_contrast_counts", ctypes.c_float),
        ("min_r2", ctypes.c_float),
        ("max_t90_rel_diff", ctypes.c_float),
        ("enable_g9_cold_hands", ctypes.c_uint8),
        ("cold_hands_min_c", ctypes.c_float),
        ("led_mode", ctypes.c_uint8),
        ("ci_method", ctypes.c_uint8),
        ("bootstrap_iterations", ctypes.c_uint16),
        ("bootstrap_block_len", ctypes.c_uint16),
        ("bootstrap_seed", ctypes.c_uint32),
        ("enable_spike_rejection", ctypes.c_uint8),
        ("g7_mode", ctypes.c_uint8),
        ("g7_min_cnr", ctypes.c_float),
        ("quality_good_min_r2", ctypes.c_float),
        ("quality_good_max_ci_rel_width", ctypes.c_float),
        ("quality_good_max_spikes", ctypes.c_uint32),
    ]


class _CFrame(ctypes.Structure):
    _fields_ = [
        ("seq_no", ctypes.c_uint32),
        ("timestamp_us", ctypes.c_uint64),
        ("pressure_hpa", ctypes.c_float),
        ("temp_c", ctypes.c_float),
        ("rgbc", ctypes.c_uint16 * 4),
        ("accel_g", ctypes.c_float * 3),
        ("gyro_dps", ctypes.c_float * 3),
        ("flags", ctypes.c_uint16),
    ]


class _CChannelResult(ctypes.Structure):
    _fields_ = [
        ("tau_s", ctypes.c_float),
        ("t90_optical_s", ctypes.c_float),
        ("t90_interp_s", ctypes.c_float),
        ("amplitude", ctypes.c_float),
        ("offset", ctypes.c_float),
        ("r2", ctypes.c_float),
        ("i_dark", ctypes.c_float),
        ("i_base", ctypes.c_float),
        ("i_rel", ctypes.c_float),
        ("contrast_counts", ctypes.c_float),
        ("peak_counts", ctypes.c_float),
        ("cnr", ctypes.c_float),
        ("ci_residual_low_s", ctypes.c_float),
        ("ci_residual_high_s", ctypes.c_float),
        ("ci_block_low_s", ctypes.c_float),
        ("ci_block_high_s", ctypes.c_float),
        ("pass_g6", ctypes.c_uint8),
        ("pass_g7", ctypes.c_uint8),
        ("pass_g8", ctypes.c_uint8),
        ("passed", ctypes.c_uint8),
        ("rejected_spikes", ctypes.c_uint32),
    ]


class _CTrialResult(ctypes.Structure):
    _fields_ = [
        ("trial_id", ctypes.c_uint32),
        ("config_hash", ctypes.c_uint32),
        ("algo_version", ctypes.c_char * 16),
        ("passed", ctypes.c_uint8),
        ("has_headline", ctypes.c_uint8),
        ("failed_gate_mask", ctypes.c_uint16),
        ("primary_failed_gate", ctypes.c_uint8),
        ("primary_channel", ctypes.c_uint8),
        ("t90_optical_s", ctypes.c_float),
        ("fit_ci_low_s", ctypes.c_float),
        ("fit_ci_high_s", ctypes.c_float),
        ("ci_method", ctypes.c_uint8),
        ("t0_s", ctypes.c_float),
        ("t0_coarse_s", ctypes.c_float),
        ("release_lag_s", ctypes.c_float),
        ("hold_duration_s", ctypes.c_float),
        ("mean_hold_force_n", ctypes.c_float),
        ("missed_samples", ctypes.c_uint32),
        ("sample_count", ctypes.c_uint32),
        ("rejected_spike_count", ctypes.c_uint32),
        ("quality_label", ctypes.c_uint8),
        ("analyse_time_ms", ctypes.c_float),
        ("channels", _CChannelResult * 4),
    ]


class _CWindows(ctypes.Structure):
    _fields_ = [
        ("baseline_start", ctypes.c_uint32),
        ("baseline_end", ctypes.c_uint32),
        ("press_start", ctypes.c_uint32),
        ("hold_start", ctypes.c_uint32),
        ("hold_end", ctypes.c_uint32),
        ("release_onset", ctypes.c_uint32),
        ("record_start", ctypes.c_uint32),
        ("record_end", ctypes.c_uint32),
        ("ambient_pressure_hpa", ctypes.c_float),
    ]


def _find_shared_lib() -> Path:
    root = Path(__file__).resolve().parents[2]
    build_dir = root / "build"
    sys_name = platform.system()
    if sys_name == "Windows":
        candidates = [build_dir / "qcrt_core.dll", build_dir / "Release" / "qcrt_core.dll"]
    elif sys_name == "Darwin":
        candidates = [build_dir / "libqcrt_core.dylib"]
    else:
        candidates = [build_dir / "libqcrt_core.so"]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        f"Compiled C++ shared library not found in {build_dir}. Run `python scripts/build_core.py` first."
    )


class CppCoreBridge:
    """Thin ctypes wrapper invoking the native C++17 qcrt_core library."""

    def __init__(self, lib_path: Path | None = None) -> None:
        path = lib_path or _find_shared_lib()
        self._lib = ctypes.CDLL(str(path))
        self._configure_signatures()

    def _configure_signatures(self) -> None:
        self._lib.qcrt_mandatory_disclaimer.restype = ctypes.c_char_p
        self._lib.qcrt_algo_version.restype = ctypes.c_char_p
        self._lib.qcrt_default_config.argtypes = [ctypes.POINTER(_CConfig)]
        self._lib.qcrt_config_hash.argtypes = [ctypes.POINTER(_CConfig)]
        self._lib.qcrt_config_hash.restype = ctypes.c_uint32
        self._lib.qcrt_evaluate_trial.argtypes = [
            ctypes.c_uint32,
            ctypes.POINTER(_CConfig),
            ctypes.POINTER(_CFrame),
            ctypes.c_uint32,
            ctypes.POINTER(_CWindows),
            ctypes.POINTER(_CTrialResult),
        ]
        self._lib.qcrt_evaluate_trial.restype = ctypes.c_int
        self._lib.qcrt_crc16_ccitt.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint32]
        self._lib.qcrt_crc16_ccitt.restype = ctypes.c_uint16
        self._lib.qcrt_encode_frame_packet.argtypes = [
            ctypes.POINTER(_CFrame),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
        ]
        self._lib.qcrt_encode_frame_packet.restype = ctypes.c_uint32
        self._lib.qcrt_decode_frame_packet.argtypes = [
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(_CFrame),
        ]
        self._lib.qcrt_decode_frame_packet.restype = ctypes.c_int

    def mandatory_disclaimer(self) -> str:
        return self._lib.qcrt_mandatory_disclaimer().decode("utf-8")

    def algo_version(self) -> str:
        return self._lib.qcrt_algo_version().decode("utf-8")

    def _to_c_config(self, cfg: QcrtConfig) -> _CConfig:
        c = _CConfig()
        self._lib.qcrt_default_config(ctypes.byref(c))
        c.force_min_n = cfg.force_min_n
        c.force_max_n = cfg.force_max_n
        c.preload_max_hpa = cfg.preload_max_hpa
        c.post_release_max_hpa = cfg.post_release_max_hpa
        c.valve_limit_hpa = cfg.valve_limit_hpa
        c.hold_duration_s = cfg.hold_duration_s
        c.release_max_lag_s = cfg.release_max_lag_s
        c.optical_fs_hz = cfg.optical_fs_hz
        c.integration_cycles = cfg.integration_cycles
        c.accel_rms_max_g = cfg.accel_rms_max_g
        c.gyro_rms_max_dps = cfg.gyro_rms_max_dps
        c.level_tilt_max_deg = cfg.level_tilt_max_deg
        c.dark_max_frac = cfg.dark_max_frac
        c.clip_frac = cfg.clip_frac
        c.min_contrast_counts = cfg.min_contrast_counts
        c.min_r2 = cfg.min_r2
        c.max_t90_rel_diff = cfg.max_t90_rel_diff
        c.enable_g9_cold_hands = 1 if cfg.enable_g9_cold_hands else 0
        c.cold_hands_min_c = cfg.cold_hands_min_c
        c.led_mode = LED_MODE_TO_INT[cfg.led_mode]
        c.ci_method = CI_METHOD_TO_INT[cfg.ci_method]
        c.bootstrap_iterations = cfg.bootstrap_iterations
        c.bootstrap_block_len = cfg.bootstrap_block_len
        c.bootstrap_seed = cfg.bootstrap_seed
        c.enable_spike_rejection = 1 if cfg.enable_spike_rejection else 0
        c.g7_mode = G7_MODE_TO_INT[cfg.g7_mode]
        c.g7_min_cnr = cfg.g7_min_cnr
        c.quality_good_min_r2 = cfg.quality_good_min_r2
        c.quality_good_max_ci_rel_width = cfg.quality_good_max_ci_rel_width
        c.quality_good_max_spikes = cfg.quality_good_max_spikes
        return c

    def config_hash(self, cfg: QcrtConfig) -> str:
        c_cfg = self._to_c_config(cfg)
        val = self._lib.qcrt_config_hash(ctypes.byref(c_cfg))
        return f"0x{val:08x}"

    def crc16_ccitt(self, data: bytes) -> int:
        arr = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        return int(self._lib.qcrt_crc16_ccitt(arr, len(data)))

    def evaluate_trial(
        self,
        trial_id: int,
        cfg: QcrtConfig,
        frames: List[Dict[str, Any]],
        windows: Dict[str, Any],
    ) -> Dict[str, Any]:
        n = len(frames)
        c_cfg = self._to_c_config(cfg)
        arr_type = _CFrame * n
        c_frames = arr_type()
        for i, f in enumerate(frames):
            cf = c_frames[i]
            cf.seq_no = int(f["seq_no"])
            cf.timestamp_us = int(f["timestamp_us"])
            cf.pressure_hpa = float(f["pressure_hpa"])
            cf.temp_c = float(f["temp_c"])
            cf.rgbc[0] = int(f["r"])
            cf.rgbc[1] = int(f["g"])
            cf.rgbc[2] = int(f["b"])
            cf.rgbc[3] = int(f["c"])
            ag = f["accel_g"]
            gd = f["gyro_dps"]
            for k in range(3):
                cf.accel_g[k] = float(ag[k])
                cf.gyro_dps[k] = float(gd[k])
            cf.flags = int(f["flags"])

        c_win = _CWindows(
            baseline_start=int(windows["baseline_start"]),
            baseline_end=int(windows["baseline_end"]),
            press_start=int(windows["press_start"]),
            hold_start=int(windows["hold_start"]),
            hold_end=int(windows["hold_end"]),
            release_onset=int(windows["release_onset"]),
            record_start=int(windows["record_start"]),
            record_end=int(windows["record_end"]),
            ambient_pressure_hpa=float(windows["ambient_pressure_hpa"]),
        )
        c_res = _CTrialResult()
        rc = self._lib.qcrt_evaluate_trial(
            trial_id,
            ctypes.byref(c_cfg),
            c_frames,
            n,
            ctypes.byref(c_win),
            ctypes.byref(c_res),
        )
        if rc != 0:
            raise RuntimeError(f"qcrt_evaluate_trial failed with code {rc}")

        channels: Dict[str, Dict[str, Any]] = {}
        for idx, ch_name in enumerate(CHANNELS):
            ch = c_res.channels[idx]
            channels[ch_name] = {
                "channel": ch_name,
                "tau_s": float(ch.tau_s),
                "t90_optical_s": float(ch.t90_optical_s),
                "t90_interp_s": float(ch.t90_interp_s),
                "r2": float(ch.r2),
                "amplitude": float(ch.amplitude),
                "offset": float(ch.offset),
                "i_dark": float(ch.i_dark),
                "i_base": float(ch.i_base),
                "i_rel": float(ch.i_rel),
                "contrast_counts": float(ch.contrast_counts),
                "peak_counts": float(ch.peak_counts),
                "cnr": float(ch.cnr),
                "ci_residual_low_s": float(ch.ci_residual_low_s),
                "ci_residual_high_s": float(ch.ci_residual_high_s),
                "ci_block_low_s": float(ch.ci_block_low_s),
                "ci_block_high_s": float(ch.ci_block_high_s),
                "pass_g6": bool(ch.pass_g6),
                "pass_g7": bool(ch.pass_g7),
                "pass_g8": bool(ch.pass_g8),
                "passed": bool(ch.passed),
                "rejected_spikes": int(ch.rejected_spikes),
            }

        passed = bool(c_res.passed)
        has_headline = bool(c_res.has_headline)
        primary_ch = CHANNELS[c_res.primary_channel] if c_res.primary_channel < 4 else None
        primary_fail = GATE_NAMES.get(int(c_res.primary_failed_gate)) if c_res.primary_failed_gate else None

        return {
            "trial_id": int(c_res.trial_id),
            "config_hash": f"0x{c_res.config_hash:08x}",
            "algo_version": c_res.algo_version.decode("utf-8") or ALGO_VERSION,
            "passed": passed,
            "has_headline": has_headline,
            "failed_gate_mask": int(c_res.failed_gate_mask),
            "primary_failed_gate": primary_fail,
            "primary_channel": primary_ch,
            "t90_optical_s": float(c_res.t90_optical_s) if has_headline else None,
            "fit_ci_low_s": float(c_res.fit_ci_low_s) if has_headline else None,
            "fit_ci_high_s": float(c_res.fit_ci_high_s) if has_headline else None,
            "ci_method": cfg.ci_method,
            "ci_label": "fit CI",
            "t0_s": float(c_res.t0_s),
            "t0_coarse_s": float(c_res.t0_coarse_s),
            "release_lag_s": float(c_res.release_lag_s),
            "hold_duration_s": float(c_res.hold_duration_s),
            "mean_hold_force_n": float(c_res.mean_hold_force_n),
            "missed_samples": int(c_res.missed_samples),
            "sample_count": int(c_res.sample_count),
            "rejected_spike_count": int(c_res.rejected_spike_count),
            "quality_label": QUALITY_LABEL_NAMES.get(int(c_res.quality_label), "Rejected"),
            "analyse_us": None,
            "channels": channels,
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        }
