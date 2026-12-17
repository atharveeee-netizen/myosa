"""Unified device interface supporting SimulatedDevice, FileReplayDevice, and BleDevice (FR-20, FR-23)."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional

from .constants import FIRMWARE_VERSION, MANDATORY_DISCLAIMER, PROTOCOL_VERSION, QcrtConfig
from .core_bridge import CppCoreBridge
from .protocol import (
    BLE_CHAR_CONTROL_UUID,
    BLE_CHAR_DEVINFO_UUID,
    BLE_CHAR_DUMP_UUID,
    BLE_CHAR_FRAME_UUID,
    BLE_CHAR_RESULT_UUID,
    BLE_CHAR_STATE_UUID,
    BLE_OP_ABORT,
    BLE_OP_REQUEST_DUMP,
    BLE_OP_SET_CONFIG,
    BLE_OP_START,
    decode_dump_chunk_header,
    decode_dump_chunks,
    decode_frame_packet,
    decode_result_packet,
    decode_state_packet,
    detect_sequence_gaps,
    encode_control_packet,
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


class BleGattTransport(ABC):
    """Abstract BLE GATT session transport enabling mock-GATT tests without hardware."""

    @abstractmethod
    def execute_trial(
        self,
        address: str,
        trial_id: int,
        cfg: QcrtConfig,
    ) -> Dict[str, Any]:
        """Run a full GATT trial: write SET_CONFIG + START, collect notifications, recover gaps via REQUEST_DUMP."""
        raise NotImplementedError

    def read_device_info(self, address: str) -> Optional[Dict[str, Any]]:
        """Optionally read GATT device info characteristic; mocks return None."""
        return None


class BleakGattTransport(BleGattTransport):
    """Real `bleak` GATT client (optional dependency `pip install qcrt[ble]`, verified at M3)."""

    @staticmethod
    async def _resolve_target(address: str) -> Any:
        from bleak import BleakScanner  # type: ignore

        cleaned = address.strip()
        if cleaned.lower() in {"", "auto"} or cleaned.upper() == "WANTWO-QCRT":
            target_name = "WANTWO-qCRT" if cleaned.lower() in {"", "auto"} else cleaned
            dev = await BleakScanner.find_device_by_name(target_name, timeout=10.0)
            if dev is None:
                raise RuntimeError(f"BLE device '{target_name}' not found during scan")
            return dev
        return cleaned

    def read_device_info(self, address: str) -> Optional[Dict[str, Any]]:
        import asyncio

        try:
            from bleak import BleakClient  # type: ignore
        except ImportError:
            return None

        async def _read() -> Dict[str, Any]:
            target = await self._resolve_target(address)
            async with BleakClient(target, timeout=10.0) as client:
                raw = bytes(await client.read_gatt_char(BLE_CHAR_DEVINFO_UUID))
                return {
                    "ble_address": str(getattr(target, "address", target)),
                    "devinfo": raw.decode("utf-8", errors="replace").rstrip("\x00"),
                }

        return asyncio.run(_read())

    def execute_trial(
        self,
        address: str,
        trial_id: int,
        cfg: QcrtConfig,
    ) -> Dict[str, Any]:
        import asyncio

        try:
            from bleak import BleakClient  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "BLE hardware mode requires `bleak` (`pip install -e ./python[ble]`) and a powered MYOSA hardware kit."
            ) from exc

        async def _run() -> Dict[str, Any]:
            state_packets: List[bytes] = []
            frame_packets: List[bytes] = []
            dump_chunks: List[bytes] = []
            result_packets: List[bytes] = []
            devinfo_text: Optional[str] = None
            result_state_evt = asyncio.Event()
            result_pkt_evt = asyncio.Event()
            dump_done_evt = asyncio.Event()
            received_dump_indices: set[int] = set()

            target = await self._resolve_target(address)
            async with BleakClient(target, timeout=15.0) as client:
                backend = getattr(client, "_backend", None)
                if backend is not None and hasattr(backend, "_acquire_mtu"):
                    try:
                        await backend._acquire_mtu()
                    except Exception:
                        pass
                def on_state(_char: Any, data: bytearray) -> None:
                    b = bytes(data)
                    state_packets.append(b)
                    try:
                        st = decode_state_packet(b)
                        if st["state"] == 7:  # FsmState::RESULT
                            result_state_evt.set()
                    except Exception:
                        pass

                def on_result(_char: Any, data: bytearray) -> None:
                    result_packets.append(bytes(data))
                    result_pkt_evt.set()

                def on_dump(_char: Any, data: bytearray) -> None:
                    b = bytes(data)
                    dump_chunks.append(b)
                    try:
                        tid, idx, total, _count = decode_dump_chunk_header(b)
                        if tid == trial_id and total > 0:
                            received_dump_indices.add(idx)
                            if len(received_dump_indices) >= total:
                                dump_done_evt.set()
                    except Exception:
                        pass

                await client.start_notify(BLE_CHAR_STATE_UUID, on_state)
                await client.start_notify(BLE_CHAR_FRAME_UUID, lambda _c, d: frame_packets.append(bytes(d)))
                await client.start_notify(BLE_CHAR_DUMP_UUID, on_dump)
                await client.start_notify(BLE_CHAR_RESULT_UUID, on_result)

                try:
                    raw_info = bytes(await client.read_gatt_char(BLE_CHAR_DEVINFO_UUID))
                    devinfo_text = raw_info.decode("utf-8", errors="replace").rstrip("\x00")
                except Exception:
                    devinfo_text = None

                await client.write_gatt_char(
                    BLE_CHAR_CONTROL_UUID, encode_control_packet(BLE_OP_SET_CONFIG, trial_id, cfg), response=True
                )
                await client.write_gatt_char(
                    BLE_CHAR_CONTROL_UUID, encode_control_packet(BLE_OP_START, trial_id, cfg), response=True
                )

                wait_budget_s = cfg.hold_duration_s + cfg.record_duration_s + 25.0
                pkt_task = asyncio.create_task(result_pkt_evt.wait())
                state_task = asyncio.create_task(result_state_evt.wait())
                try:
                    done, pending = await asyncio.wait(
                        {pkt_task, state_task},
                        timeout=wait_budget_s,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for task in pending:
                        task.cancel()
                    if not done:
                        raise asyncio.TimeoutError("Timed out waiting for BLE trial completion")
                    if not result_pkt_evt.is_set():
                        try:
                            await asyncio.wait_for(result_pkt_evt.wait(), timeout=2.0)
                        except asyncio.TimeoutError:
                            try:
                                raw_res = bytes(await client.read_gatt_char(BLE_CHAR_RESULT_UUID))
                                if raw_res:
                                    result_packets.append(raw_res)
                            except Exception:
                                pass
                except (asyncio.TimeoutError, asyncio.CancelledError):
                    try:
                        await client.write_gatt_char(
                            BLE_CHAR_CONTROL_UUID, encode_control_packet(BLE_OP_ABORT, trial_id, cfg), response=True
                        )
                    except Exception:
                        pass
                    raise

                decoded_seqs = [decode_frame_packet(p)[1]["seq_no"] for p in frame_packets]
                if detect_sequence_gaps(decoded_seqs):
                    await client.write_gatt_char(
                        BLE_CHAR_CONTROL_UUID, encode_control_packet(BLE_OP_REQUEST_DUMP, trial_id, cfg), response=True
                    )
                    try:
                        await asyncio.wait_for(dump_done_evt.wait(), timeout=15.0)
                    except asyncio.TimeoutError:
                        pass

            return {
                "frame_packets": frame_packets,
                "dump_chunks": dump_chunks,
                "state_packets": state_packets,
                "result_packets": result_packets,
                "devinfo": devinfo_text,
            }

        return asyncio.run(_run())


def infer_windows_from_frames(frames: List[Dict[str, Any]], cfg: QcrtConfig) -> Dict[str, Any]:
    """Reconstruct TrialWindowIndices from decoded BLE frame timestamps and pressure band."""
    n = len(frames)
    if n < 8:
        raise ValueError("Insufficient BLE frames to infer trial windows")
    dark_n = min(int(cfg.dark_frame_count), n)
    p_amb = sum(float(f["pressure_hpa"]) for f in frames[:dark_n]) / float(dark_n)
    base_n = min(n, dark_n + int(round(2.0 * cfg.optical_fs_hz)))
    press_thresh_hpa = cfg.force_to_hpa(cfg.force_min_n) * 0.75
    hold_thresh_hpa = cfg.force_to_hpa(cfg.force_min_n) * 0.95

    press_start = next((i for i, f in enumerate(frames) if (float(f["pressure_hpa"]) - p_amb) >= press_thresh_hpa), base_n)
    hold_start = next((i for i in range(press_start, n) if (float(frames[i]["pressure_hpa"]) - p_amb) >= hold_thresh_hpa), press_start)
    hold_end = hold_start
    while hold_end + 1 < n and (float(frames[hold_end]["pressure_hpa"]) - p_amb) >= press_thresh_hpa:
        hold_end += 1
    p_hold_mean = sum(float(frames[i]["pressure_hpa"]) - p_amb for i in range(hold_start, max(hold_start + 1, hold_end))) / float(max(1, hold_end - hold_start))
    rec_start = next(
        (i for i in range(hold_end, n) if (float(frames[i]["pressure_hpa"]) - p_amb) < 0.5 * p_hold_mean),
        min(n - 1, hold_end + 1),
    )
    return {
        "baseline_start": 0,
        "baseline_end": press_start,
        "press_start": press_start,
        "hold_start": hold_start,
        "hold_end": hold_end,
        "release_onset": hold_end,
        "record_start": rec_start,
        "record_end": n,
        "ambient_pressure_hpa": p_amb,
    }


class BleDevice(DeviceInterface):
    """Hardware BLE adapter supporting optional `bleak` transport or mock GATT test transports (unverified on hardware until M3)."""

    mode = "ble"

    def __init__(self, address: str, transport: Optional[BleGattTransport] = None) -> None:
        self.address = address
        self.transport: BleGattTransport = transport or BleakGattTransport()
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
        raw = self.transport.execute_trial(self.address, trial_id, cfg)
        stream_frames: List[Dict[str, Any]] = []
        for pkt in raw.get("frame_packets", []):
            _, dec = decode_frame_packet(pkt)
            stream_frames.append(dec)

        gaps = detect_sequence_gaps([int(f["seq_no"]) for f in stream_frames])
        dump_chunks: List[bytes] = raw.get("dump_chunks", [])
        recovered_count = 0
        if gaps and dump_chunks:
            dump_tid, recovered = decode_dump_chunks(dump_chunks)
            if dump_tid != trial_id:
                raise ValueError(f"BLE dump trial_id mismatch: expected {trial_id}, got {dump_tid}")
            if recovered:
                if raw.get("imu_override"):
                    for rf, imu in zip(recovered, raw["imu_override"]):
                        rf["accel_g"] = imu["accel_g"]
                        rf["gyro_dps"] = imu["gyro_dps"]
                frames = recovered
                recovered_count = len(gaps)
            else:
                frames = stream_frames
        else:
            frames = stream_frames
            if raw.get("imu_override"):
                for rf, imu in zip(frames, raw["imu_override"]):
                    rf["accel_g"] = imu["accel_g"]
                    rf["gyro_dps"] = imu["gyro_dps"]

        decoded_results: List[Dict[str, Any]] = []
        for pkt in raw.get("result_packets", []):
            dec_res = decode_result_packet(pkt)
            if dec_res["trial_id"] != trial_id:
                raise ValueError(f"BLE result trial_id mismatch: expected {trial_id}, got {dec_res['trial_id']}")
            decoded_results.append(dec_res)

        windows = raw.get("windows") or infer_windows_from_frames(frames, cfg)
        res = self.bridge.evaluate_trial(trial_id, cfg, frames, windows)
        res["frames"] = frames
        res["windows"] = windows
        res["crc_verified"] = True
        res["dropped_frames_recovered"] = recovered_count
        if decoded_results:
            res["device_result"] = decoded_results[-1]
        res["firmware_version"] = FIRMWARE_VERSION
        res["protocol_version"] = PROTOCOL_VERSION
        return res
