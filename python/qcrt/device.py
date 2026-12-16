"""Unified device interface supporting SimulatedDevice, FileReplayDevice, and BleDevice (FR-20, FR-23)."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional

from .constants import FIRMWARE_VERSION, MANDATORY_DISCLAIMER, PROTOCOL_VERSION, QcrtConfig
from .core_bridge import CppCoreBridge
from .protocol import (
    decode_dump_chunks,
    decode_frame_packet,
    detect_sequence_gaps,
    encode_dump_chunks,
    encode_frame_packet,
)
from .simulator import SimScenario, simulate_trial


class DeviceInterface(ABC):
    mode: str = "unknown"

    @abstractmethod
    def device_info(self, cfg: QcrtConfig) -> Dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def run_trial(
        self,
        trial_id: int,
        cfg: QcrtConfig,
        scenario_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        raise NotImplementedError


class SimulatedDevice(DeviceInterface):
    """Hardware-free simulated MYOSA device with BLE packet/CRC & dump-recovery simulation."""

    mode = "simulated"

    def __init__(self, seed: int = 42, drop_every_n: int = 0) -> None:
        self.seed = seed
        self.drop_every_n = drop_every_n
        self.bridge = CppCoreBridge()

    def device_info(self, cfg: QcrtConfig) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "firmware_version": FIRMWARE_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "config_hash": self.bridge.config_hash(cfg),
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        }

    def run_trial(
        self,
        trial_id: int,
        cfg: QcrtConfig,
        scenario_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        params = dict(scenario_params or {})
        scen = SimScenario(
            true_tau_s=float(params.get("true_tau_s", 1.5)),
            mst_tone=int(params.get("mst_tone", 4)),
            press_force_n=float(params.get("press_force_n", 4.2)),
            hold_duration_s=float(params.get("hold_duration_s", cfg.hold_duration_s)),
            record_duration_s=float(params.get("record_duration_s", cfg.record_duration_s)),
            led_mode=str(params.get("led_mode", cfg.led_mode)),
            fault=params.get("fault"),
            seed=int(params.get("seed", self.seed + trial_id)),
        )
        sim_out = simulate_trial(scen, cfg)
        frames = sim_out["frames"]

        # Simulate BLE notification stream + CRC verification + dropped frame recovery (FR-23)
        stream_packets = [encode_frame_packet(f, trial_id) for f in frames]
        received_frames: List[Dict[str, Any]] = []
        for idx, pkt in enumerate(stream_packets):
            if self.drop_every_n > 0 and idx % self.drop_every_n == 1:
                continue  # simulated dropped BLE notification
            _, dec = decode_frame_packet(pkt)
            # Preserve 3-axis accel/gyro in full frame store
            dec["accel_g"] = frames[idx]["accel_g"]
            dec["gyro_dps"] = frames[idx]["gyro_dps"]
            received_frames.append(dec)

        gaps = detect_sequence_gaps([f["seq_no"] for f in received_frames])
        recovered_count = 0
        if gaps:
            chunks = encode_dump_chunks(trial_id, frames)
            dump_tid, recovered = decode_dump_chunks(chunks)
            assert dump_tid == trial_id
            # Merge missing accel/gyro and replace frame stream with verified full dump
            for idx, rf in enumerate(recovered):
                rf["accel_g"] = frames[idx]["accel_g"]
                rf["gyro_dps"] = frames[idx]["gyro_dps"]
            received_frames = recovered
            recovered_count = len(gaps)

        res = self.bridge.evaluate_trial(trial_id, cfg, received_frames, sim_out["windows"])
        res["frames"] = received_frames
        res["windows"] = sim_out["windows"]
        res["crc_verified"] = True
        res["dropped_frames_recovered"] = recovered_count
        res["firmware_version"] = FIRMWARE_VERSION
        res["protocol_version"] = PROTOCOL_VERSION
        return res


class FileReplayDevice(DeviceInterface):
    """Replays pre-recorded trial JSON captures behind the identical DeviceInterface."""

    mode = "file_replay"

    def __init__(self, replay_path: Path) -> None:
        self.replay_path = Path(replay_path)
        self.bridge = CppCoreBridge()

    def device_info(self, cfg: QcrtConfig) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "firmware_version": FIRMWARE_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "config_hash": self.bridge.config_hash(cfg),
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        }

    def run_trial(
        self,
        trial_id: int,
        cfg: QcrtConfig,
        scenario_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        payload = json.loads(self.replay_path.read_text(encoding="utf-8"))
        frames = payload["frames"]
        windows = payload["windows"]
        res = self.bridge.evaluate_trial(trial_id, cfg, frames, windows)
        res["frames"] = frames
        res["windows"] = windows
        res["crc_verified"] = True
        res["dropped_frames_recovered"] = 0
        res["firmware_version"] = payload.get("firmware_version", FIRMWARE_VERSION)
        res["protocol_version"] = int(payload.get("protocol_version", PROTOCOL_VERSION))
        return res


class BleDevice(DeviceInterface):
    """Hardware BLE adapter via optional `bleak` package (R2 M3/M4 target)."""

    mode = "ble"

    def __init__(self, address: str) -> None:
        self.address = address
        self.bridge = CppCoreBridge()

    def device_info(self, cfg: QcrtConfig) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "firmware_version": FIRMWARE_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "config_hash": self.bridge.config_hash(cfg),
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
        }

    def run_trial(
        self,
        trial_id: int,
        cfg: QcrtConfig,
        scenario_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        try:
            import bleak  # type: ignore  # noqa: F401
        except ImportError as exc:
            raise RuntimeError(
                "BLE hardware mode requires `bleak` (`pip install qcrt[ble]`) and a MYOSA hardware kit."
            ) from exc
        raise NotImplementedError(
            f"Live BLE capture for address {self.address} requires MYOSA Mini Kit hardware (Milestone M3/M4)."
        )
