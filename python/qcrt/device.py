"""Unified device interface supporting SimulatedDevice, FileReplayDevice, and BleDevice (FR-20, FR-23)."""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

from .constants import ALGO_VERSION, FIRMWARE_VERSION, MANDATORY_DISCLAIMER, PROTOCOL_VERSION, QcrtConfig


class BluetoothUnavailableError(RuntimeError):
    """Raised when OS Bluetooth adapter is disabled or bleak is missing."""


class DeviceDisconnectedError(RuntimeError):
    """Raised when BLE connection drops unexpectedly."""


class IncompleteTransferError(RuntimeError):
    """Raised when sensor frames are missing and could not be recovered.

    A trial built from partial data must never be evaluated or saved as a result.
    """

    USER_MESSAGE = "Data transfer was incomplete. Please repeat the measurement."

    def __init__(self, detail: str = "") -> None:
        super().__init__(self.USER_MESSAGE)
        self.detail = detail


async def scan_ble_devices(timeout_s: float = 4.0) -> List[Dict[str, Any]]:
    """Scan nearby Bluetooth Low Energy peripherals for WANTWO MYOSA hardware."""
    try:
        from bleak import BleakScanner  # type: ignore
    except ImportError as exc:
        raise BluetoothUnavailableError(
            "Bluetooth support is not installed on this system."
        ) from exc
    try:
        found = await BleakScanner.discover(timeout=timeout_s, return_adv=True)
    except Exception as exc:
        raise BluetoothUnavailableError(f"Bluetooth adapter unavailable: {exc}") from exc

    devices: List[Dict[str, Any]] = []
    items = found.values() if isinstance(found, dict) else [(d, None) for d in found]
    for entry in items:
        dev, adv = entry if isinstance(entry, tuple) else (entry, None)
        name = str(getattr(dev, "name", None) or (getattr(adv, "local_name", None) if adv else "") or "Unknown Device")
        addr = str(getattr(dev, "address", ""))
        rssi = getattr(adv, "rssi", None) if adv else getattr(dev, "rssi", None)
        low = name.lower()
        is_qcrt = any(tok in low for tok in ("qcrt", "wantwo", "myosa"))
        devices.append({"name": name, "address": addr, "rssi": int(rssi) if rssi is not None else None, "is_qcrt": is_qcrt})
    devices.sort(key=lambda d: (not d["is_qcrt"], -(d["rssi"] if d["rssi"] is not None else -120)))
    return devices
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
        self.connected = True
        self.address: Optional[str] = "DEMO-VIRTUAL"
        self.name: Optional[str] = "Demo Sensor"
        self.last_seen: Optional[str] = datetime.datetime.now(datetime.timezone.utc).isoformat()

    def device_info(self, cfg: QcrtConfig) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "firmware_version": FIRMWARE_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "algo_version": ALGO_VERSION,
            "config_hash": self.bridge.config_hash(cfg),
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            "connected": self.connected,
            "address": self.address,
            "name": self.name,
            "last_seen": self.last_seen,
            "device_status": "OK",
        }

    async def stream_trial(
        self,
        trial_id: int,
        cfg: QcrtConfig,
        scenario_params: Optional[Dict[str, Any]] = None,
        on_state: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
        on_frame: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
        abort_event: Optional[asyncio.Event] = None,
    ) -> Dict[str, Any]:
        res = self.run_trial(trial_id, cfg, scenario_params)
        frames = res["frames"]
        win = res["windows"]
        n = len(frames)
        for idx, frame in enumerate(frames):
            if abort_event is not None and abort_event.is_set():
                raise asyncio.CancelledError("Trial aborted by user")
            if on_state is not None:
                if idx == 0:
                    await on_state({"state": "resting"})
                elif idx == win.get("press_start"):
                    await on_state({"state": "pressing"})
                elif idx == win.get("hold_start"):
                    await on_state({"state": "holding"})
                elif idx == win.get("hold_end"):
                    await on_state({"state": "releasing"})
                elif idx == win.get("record_start"):
                    await on_state({"state": "recording"})
            if on_frame is not None and (idx % 4 == 0 or idx == n - 1):
                await on_frame(frame)
            if idx % 20 == 0:
                await asyncio.sleep(0)
        if on_state is not None:
            await on_state({"state": "analysing"})
        self.last_seen = datetime.datetime.now(datetime.timezone.utc).isoformat()
        return res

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
            "algo_version": ALGO_VERSION,
            "config_hash": self.bridge.config_hash(cfg),
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            "connected": True,
            "address": str(self.replay_path),
            "name": self.replay_path.name,
            "device_status": "OK",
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


_FSM_STATE_NAMES = {
    0: "ready",
    1: "resting",
    2: "pressing",
    3: "holding",
    4: "releasing",
    5: "recording",
    6: "analysing",
    7: "result",
}


class BleakGattTransport(BleGattTransport):
    """Real `bleak` GATT client (optional dependency `pip install qcrt[ble]`, hardware-verified at M3)."""

    def __init__(self, dump_timeout_s: float = 15.0) -> None:
        self.dump_timeout_s = float(dump_timeout_s)

    @staticmethod
    async def _resolve_target(address: str) -> Any:
        cleaned = address.strip()
        if cleaned.lower() in {"", "auto"} or cleaned.upper() == "WANTWO-QCRT":
            from bleak import BleakScanner  # type: ignore

            target_name = "WANTWO-qCRT" if cleaned.lower() in {"", "auto"} else cleaned
            dev = await BleakScanner.find_device_by_name(target_name, timeout=10.0)
            if dev is None:
                raise RuntimeError(f"BLE device '{target_name}' not found during scan")
            return dev
        return cleaned

    def read_device_info(self, address: str) -> Optional[Dict[str, Any]]:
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

    async def stream_trial(
        self,
        address: str,
        trial_id: int,
        cfg: QcrtConfig,
        on_state: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
        on_frame: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
        abort_event: Optional[asyncio.Event] = None,
    ) -> Dict[str, Any]:
        try:
            from bleak import BleakClient  # type: ignore
        except ImportError as exc:
            raise BluetoothUnavailableError(
                "BLE hardware mode requires `bleak` (`pip install -e ./python[ble]`) and a powered MYOSA hardware kit."
            ) from exc

        state_packets: List[bytes] = []
        frame_packets: List[bytes] = []
        dump_chunks: List[bytes] = []
        result_packets: List[bytes] = []
        devinfo_text: Optional[str] = None
        result_state_evt = asyncio.Event()
        result_pkt_evt = asyncio.Event()
        dump_done_evt = asyncio.Event()
        disconnected_evt = asyncio.Event()
        expected_dump_chunks: Optional[int] = None
        received_dump_indices: set[int] = set()
        pending_tasks: List[asyncio.Task[Any]] = []
        loop = asyncio.get_running_loop()

        def _spawn_cb(coro: Awaitable[None]) -> None:
            pending_tasks.append(loop.create_task(coro))  # type: ignore[arg-type]

        def on_disconnect(_client: Any) -> None:
            disconnected_evt.set()

        target = await self._resolve_target(address)
        async with BleakClient(target, timeout=15.0, disconnected_callback=on_disconnect) as client:
            mtu_size = getattr(client, "mtu_size", None)
            logger.info("Connected to BLE device %s (mtu_size=%s)", address, mtu_size)

            def on_state_notify(_char: Any, data: bytearray) -> None:
                b = bytes(data)
                state_packets.append(b)
                try:
                    st = decode_state_packet(b)
                    state_name = _FSM_STATE_NAMES.get(int(st["state"]), "running")
                    if on_state is not None:
                        _spawn_cb(on_state({"state": state_name, "raw_state": st}))
                    if int(st["state"]) == 7:  # FsmState::RESULT
                        result_state_evt.set()
                except Exception:
                    pass

            def on_frame_notify(_char: Any, data: bytearray) -> None:
                b = bytes(data)
                frame_packets.append(b)
                if on_frame is not None:
                    try:
                        _, dec = decode_frame_packet(b)
                        _spawn_cb(on_frame(dec))
                    except Exception:
                        pass

            def on_result_notify(_char: Any, data: bytearray) -> None:
                result_packets.append(bytes(data))
                result_pkt_evt.set()

            def on_dump_notify(_char: Any, data: bytearray) -> None:
                nonlocal expected_dump_chunks
                b = bytes(data)
                dump_chunks.append(b)
                try:
                    tid, idx, total, _count = decode_dump_chunk_header(b)
                    if tid == trial_id and total > 0:
                        expected_dump_chunks = total
                        received_dump_indices.add(idx)
                        if len(received_dump_indices) >= total:
                            dump_done_evt.set()
                except Exception:
                    pass

            await client.start_notify(BLE_CHAR_STATE_UUID, on_state_notify)
            await client.start_notify(BLE_CHAR_FRAME_UUID, on_frame_notify)
            await client.start_notify(BLE_CHAR_DUMP_UUID, on_dump_notify)
            await client.start_notify(BLE_CHAR_RESULT_UUID, on_result_notify)

            if hasattr(client, "read_gatt_char"):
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

            wait_timeout = cfg.hold_duration_s + cfg.record_duration_s + 25.0
            waiters = [
                loop.create_task(result_pkt_evt.wait()),
                loop.create_task(result_state_evt.wait()),
                loop.create_task(disconnected_evt.wait()),
            ]
            if abort_event is not None:
                waiters.append(loop.create_task(abort_event.wait()))

            try:
                _, _pending = await asyncio.wait(
                    waiters,
                    timeout=wait_timeout,
                    return_when=asyncio.FIRST_COMPLETED,
                )
            finally:
                for w in waiters:
                    if not w.done():
                        w.cancel()

            if abort_event is not None and abort_event.is_set():
                try:
                    await client.write_gatt_char(
                        BLE_CHAR_CONTROL_UUID, encode_control_packet(BLE_OP_ABORT, trial_id, cfg), response=True
                    )
                except Exception:
                    pass
                if pending_tasks:
                    await asyncio.gather(*pending_tasks, return_exceptions=True)
                raise asyncio.CancelledError("Measurement aborted by user")

            if disconnected_evt.is_set():
                raise DeviceDisconnectedError("Bluetooth connection lost during measurement")

            if not (result_pkt_evt.is_set() or result_state_evt.is_set()):
                try:
                    await client.write_gatt_char(
                        BLE_CHAR_CONTROL_UUID, encode_control_packet(BLE_OP_ABORT, trial_id, cfg), response=True
                    )
                except Exception:
                    pass
                raise TimeoutError("Timed out waiting for measurement completion")

            if not result_pkt_evt.is_set() and hasattr(client, "read_gatt_char"):
                try:
                    await asyncio.wait_for(result_pkt_evt.wait(), timeout=0.5)
                except asyncio.TimeoutError:
                    try:
                        raw_res = bytes(await client.read_gatt_char(BLE_CHAR_RESULT_UUID))
                        if raw_res:
                            result_packets.append(raw_res)
                    except Exception:
                        pass

            decoded_seqs: List[int] = []
            corrupt_seen = False
            for p in frame_packets:
                try:
                    decoded_seqs.append(decode_frame_packet(p)[1]["seq_no"])
                except ValueError:
                    corrupt_seen = True
            gaps = detect_sequence_gaps(decoded_seqs)
            dump_complete = True
            if gaps or corrupt_seen or not decoded_seqs:
                dump_complete = False
                await client.write_gatt_char(
                    BLE_CHAR_CONTROL_UUID, encode_control_packet(BLE_OP_REQUEST_DUMP, trial_id, cfg), response=True
                )
                if not dump_done_evt.is_set() and not disconnected_evt.is_set():
                    dump_waiters = [
                        loop.create_task(dump_done_evt.wait()),
                        loop.create_task(disconnected_evt.wait()),
                    ]
                    if abort_event is not None:
                        dump_waiters.append(loop.create_task(abort_event.wait()))
                    try:
                        await asyncio.wait(
                            dump_waiters,
                            timeout=self.dump_timeout_s,
                            return_when=asyncio.FIRST_COMPLETED,
                        )
                    finally:
                        for dw in dump_waiters:
                            if not dw.done():
                                dw.cancel()
                if abort_event is not None and abort_event.is_set():
                    try:
                        await client.write_gatt_char(
                            BLE_CHAR_CONTROL_UUID, encode_control_packet(BLE_OP_ABORT, trial_id, cfg), response=True
                        )
                    except Exception:
                        pass
                    if pending_tasks:
                        await asyncio.gather(*pending_tasks, return_exceptions=True)
                    raise asyncio.CancelledError("Measurement aborted by user")
                if disconnected_evt.is_set():
                    raise DeviceDisconnectedError("Bluetooth connection lost during data transfer.")
                dump_complete = dump_done_evt.is_set() and (
                    expected_dump_chunks is None or len(received_dump_indices) >= expected_dump_chunks
                )

        if pending_tasks:
            await asyncio.gather(*pending_tasks, return_exceptions=True)

        return {
            "frame_packets": frame_packets,
            "dump_chunks": dump_chunks,
            "dump_complete": dump_complete,
            "state_packets": state_packets,
            "result_packets": result_packets,
            "devinfo": devinfo_text,
        }

    def execute_trial(
        self,
        address: str,
        trial_id: int,
        cfg: QcrtConfig,
    ) -> Dict[str, Any]:
        return asyncio.run(self.stream_trial(address, trial_id, cfg))


def _parse_devinfo_algo(devinfo: Any) -> Optional[str]:
    if not devinfo:
        return None
    import re

    m = re.search(r"\balgo(?:_version)?=([^\s,;|]+)", str(devinfo), flags=re.IGNORECASE)
    return m.group(1).strip() if m else None


def _compare_device_vs_host(
    dev_res: Dict[str, Any],
    host_res: Dict[str, Any],
    *,
    devinfo: Any = None,
    explicit_dev_algo: Any = None,
    t90_tol_s: float = 0.05,
) -> Dict[str, Any]:
    """Compare device-reported BLE RESULT packet against host core evaluation (X-05)."""
    host_algo = str(host_res.get("algo_version", ALGO_VERSION))
    dev_algo = (
        str(explicit_dev_algo).strip()
        if explicit_dev_algo
        else (dev_res.get("algo_version") or _parse_devinfo_algo(devinfo))
    )
    if not dev_algo:
        dev_hash = dev_res.get("config_hash")
        if dev_hash in (None, "0x00000000", host_res.get("config_hash")):
            dev_algo = host_algo
        else:
            dev_algo = f"unknown({dev_hash})"
    dev_algo_str = str(dev_algo)

    dev_t90 = dev_res.get("t90_optical_s")
    host_t90 = host_res.get("t90_optical_s")
    t90_diff_s: Optional[float]
    if dev_t90 is None and host_t90 is None:
        t90_match = True
        t90_diff_s = 0.0
    elif dev_t90 is not None and host_t90 is not None:
        t90_diff_s = round(abs(float(dev_t90) - float(host_t90)), 4)
        t90_match = t90_diff_s <= t90_tol_s
    else:
        t90_diff_s = None
        t90_match = False

    dev_mask = int(dev_res.get("failed_gate_mask", 0))
    host_mask = int(host_res.get("failed_gate_mask", 0))
    gate_mask_match = dev_mask == host_mask
    algo_version_match = dev_algo_str == host_algo

    mismatches: List[str] = []
    if not t90_match:
        mismatches.append("t90_optical_s")
    if not gate_mask_match:
        mismatches.append("failed_gate_mask")
    if not algo_version_match:
        mismatches.append("algo_version")

    agree = len(mismatches) == 0
    if agree:
        return {
            "device_host_agree": True,
            "device_host_diff": {},
            "review_status": "ok",
        }
    return {
        "device_host_agree": False,
        "device_host_diff": {
            "mismatches": mismatches,
            "t90_tolerance_s": t90_tol_s,
            "device_t90_optical_s": float(dev_t90) if dev_t90 is not None else None,
            "host_t90_optical_s": float(host_t90) if host_t90 is not None else None,
            "t90_diff_s": t90_diff_s,
            "device_failed_gate_mask": dev_mask,
            "host_failed_gate_mask": host_mask,
            "device_passed": bool(dev_res.get("passed", False)),
            "host_passed": bool(host_res.get("passed", False)),
            "device_primary_channel": dev_res.get("primary_channel"),
            "host_primary_channel": host_res.get("primary_channel"),
            "device_algo_version": dev_algo_str,
            "host_algo_version": host_algo,
        },
        "review_status": "needs review",
    }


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
    hold_idx = next((i for i in range(press_start, n) if (float(frames[i]["pressure_hpa"]) - p_amb) >= hold_thresh_hpa), None)
    if hold_idx is None:
        # Match TrialFsm::step() press timeout where post-press windows collapse to frame_count
        return {
            "baseline_start": 0,
            "baseline_end": press_start,
            "press_start": press_start,
            "hold_start": n,
            "hold_end": n,
            "release_onset": n,
            "record_start": n,
            "record_end": n,
            "ambient_pressure_hpa": p_amb,
        }
    hold_start = hold_idx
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


class MockGattTransport(BleGattTransport):
    """Mock GATT transport that simulates BLE operations using SimulatedDevice internally.

    Enables hardware-first E2E tests without any BLE hardware or bleak dependency.
    Produces realistic frame sequences, state transitions, and results identical to
    the BleakGattTransport interface contract.
    """

    def __init__(self, seed: int = 42) -> None:
        self._sim = SimulatedDevice(seed=seed)
        self._address: Optional[str] = None

    def execute_trial(
        self,
        address: str,
        trial_id: int,
        cfg: QcrtConfig,
    ) -> Dict[str, Any]:
        """Simulate a full GATT trial: frames, state transitions, and result."""
        self._address = address
        sim_result = self._sim.run_trial(trial_id, cfg)
        frames = sim_result.get("frames", [])
        windows = sim_result.get("windows", {})
        encoded_frames = [encode_frame_packet(f, trial_id) for f in frames]
        # Build a result dict matching both BleakGattTransport packets and high-level test inspection
        return {
            "trial_id": trial_id,
            "frame_packets": encoded_frames,
            "dump_chunks": [],
            "dump_complete": True,
            "result_packets": [],
            "imu_override": [{"accel_g": f["accel_g"], "gyro_dps": f["gyro_dps"]} for f in frames],
            "devinfo": f"fw={FIRMWARE_VERSION};proto={PROTOCOL_VERSION};algo={ALGO_VERSION};device_status=OK | {MANDATORY_DISCLAIMER}",
            "frames": frames,
            "windows": windows,
            "t90_optical_s": sim_result.get("t90_optical_s"),
            "tau_s": sim_result.get("tau_s"),
            "ci_lower_s": sim_result.get("ci_lower_s"),
            "ci_upper_s": sim_result.get("ci_upper_s"),
            "ci_method": sim_result.get("ci_method"),
            "passed": sim_result.get("passed", False),
            "failed_gates": sim_result.get("failed_gates", []),
            "gate_mask": sim_result.get("gate_mask", 0),
            "quality": sim_result.get("quality", "unknown"),
            "primary_channel": sim_result.get("primary_channel"),
            "frames_count": len(frames),
            "crc_verified": True,
            "dropped_frames_recovered": 0,
            "firmware_version": FIRMWARE_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "state_transitions": list(_FSM_STATE_NAMES.values()),
        }

    def read_device_info(self, address: str) -> Optional[Dict[str, Any]]:
        """Return mock device info matching real BLE device info shape."""
        self._address = address
        return {
            "ble_address": address,
            "devinfo": f"fw={FIRMWARE_VERSION};proto={PROTOCOL_VERSION};algo={ALGO_VERSION};device_status=OK | {MANDATORY_DISCLAIMER}",
            "connected": True,
            "mode": "ble",
            "firmware_version": FIRMWARE_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "algo_version": ALGO_VERSION,
        }


class BleDevice(DeviceInterface):
    """Hardware BLE adapter supporting optional `bleak` transport or mock GATT test transports (unverified on hardware until M3)."""

    mode = "ble"

    def __init__(
        self,
        address: Optional[str] = None,
        transport: Optional[BleGattTransport] = None,
        name: Optional[str] = None,
        device_status: str = "OK",
    ) -> None:
        self.address: Optional[str] = address or None
        self.name: Optional[str] = name or ("MYOSA qCRT" if self.address else None)
        self.connected: bool = bool(self.address)
        self.last_seen: Optional[str] = (
            datetime.datetime.now(datetime.timezone.utc).isoformat() if self.connected else None
        )
        self.transport: BleGattTransport = transport or BleakGattTransport()
        self.bridge = CppCoreBridge()
        self.device_status: str = "Check hood" if str(device_status).lower().startswith("check") else "OK"

    def disconnect(self) -> None:
        self.connected = False

    def device_info(self, cfg: QcrtConfig) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "firmware_version": FIRMWARE_VERSION if self.connected else "unavailable",
            "protocol_version": PROTOCOL_VERSION,
            "algo_version": ALGO_VERSION,
            "config_hash": self.bridge.config_hash(cfg),
            "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            "connected": self.connected,
            "address": self.address,
            "name": self.name,
            "last_seen": self.last_seen,
            "device_status": self.device_status,
        }

    def _finalize_raw_trial(
        self,
        trial_id: int,
        cfg: QcrtConfig,
        raw: Dict[str, Any],
    ) -> Dict[str, Any]:
        stream_frames: List[Dict[str, Any]] = []
        corrupt_live = 0
        for pkt in raw.get("frame_packets", []):
            try:
                _, dec = decode_frame_packet(pkt)
                stream_frames.append(dec)
            except ValueError:
                corrupt_live += 1

        gaps = detect_sequence_gaps([int(f["seq_no"]) for f in stream_frames])
        dump_chunks: List[bytes] = raw.get("dump_chunks", [])
        recovered_count = 0
        incomplete = False
        frames: List[Dict[str, Any]] = stream_frames
        if gaps or corrupt_live > 0:
            if not dump_chunks or raw.get("dump_complete") is False:
                incomplete = True
            else:
                try:
                    dump_tid, recovered = decode_dump_chunks(dump_chunks)
                except ValueError:
                    incomplete = True
                    recovered = []
                if not incomplete:
                    if dump_tid != trial_id:
                        raise ValueError(f"BLE dump trial_id mismatch: expected {trial_id}, got {dump_tid}")
                    if not recovered or detect_sequence_gaps([int(f["seq_no"]) for f in recovered]):
                        incomplete = True
                    else:
                        by_seq = {int(f["seq_no"]): f for f in stream_frames}
                        merged_frames: List[Dict[str, Any]] = []
                        for rf in recovered:
                            seq = int(rf["seq_no"])
                            if seq in by_seq:
                                merged_frames.append(by_seq[seq])
                            else:
                                merged_frames.append(rf)
                        if raw.get("imu_override"):
                            for rf, imu in zip(merged_frames, raw["imu_override"]):
                                rf["accel_g"] = imu["accel_g"]
                                rf["gyro_dps"] = imu["gyro_dps"]
                        frames = merged_frames
                        recovered_count = len(gaps) + corrupt_live
        else:
            if raw.get("imu_override"):
                for rf, imu in zip(frames, raw["imu_override"]):
                    rf["accel_g"] = imu["accel_g"]
                    rf["gyro_dps"] = imu["gyro_dps"]

        if len(frames) < 8:
            incomplete = True

        if incomplete:
            self.last_seen = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return {
                "trial_id": trial_id,
                "status": "incomplete",
                "message": "Data transfer was incomplete. Please repeat the measurement.",
                "passed": False,
                "quality_label": "Rejected",
                "has_headline": False,
                "t90_optical_s": None,
                "fit_ci_low_s": None,
                "fit_ci_high_s": None,
                "failed_gate_mask": 0,
                "primary_failed_gate": None,
                "primary_channel": None,
                "crc_verified": True,
                "dropped_frames_recovered": recovered_count,
                "frames": frames,
                "firmware_version": FIRMWARE_VERSION,
                "protocol_version": PROTOCOL_VERSION,
                "algo_version": ALGO_VERSION,
                "mandatory_disclaimer": MANDATORY_DISCLAIMER,
            }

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
        hw_analyse_us: Optional[int] = None
        if decoded_results:
            dev_res = decoded_results[-1]
            res["device_result"] = dev_res
            for dr in decoded_results:
                if dr.get("analyse_us"):
                    hw_analyse_us = int(dr["analyse_us"])
            agreement = _compare_device_vs_host(
                dev_res,
                res,
                devinfo=raw.get("devinfo"),
                explicit_dev_algo=raw.get("device_algo_version"),
            )
            res["device_host_agree"] = agreement["device_host_agree"]
            res["device_host_diff"] = agreement["device_host_diff"]
            res["review_status"] = agreement["review_status"]
        else:
            res["device_host_agree"] = None
            res["device_host_diff"] = None
            res["review_status"] = "ok"
        res["firmware_version"] = FIRMWARE_VERSION
        res["protocol_version"] = PROTOCOL_VERSION
        if hw_analyse_us is None and raw.get("analyse_us"):
            val = int(raw["analyse_us"])
            if val > 0:
                hw_analyse_us = val
        if raw.get("device_status"):
            self.device_status = "Check hood" if str(raw["device_status"]).lower().startswith("check") else "OK"
        elif raw.get("devinfo"):
            info_low = str(raw["devinfo"]).lower()
            if "check hood" in info_low:
                self.device_status = "Check hood"
            elif "device_status=ok" in info_low:
                self.device_status = "OK"
        res["analyse_us"] = hw_analyse_us
        self.last_seen = datetime.datetime.now(datetime.timezone.utc).isoformat()
        return res

    def run_trial(
        self,
        trial_id: int,
        cfg: QcrtConfig,
        scenario_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not self.connected or not self.address:
            raise DeviceDisconnectedError("No Bluetooth sensor connected")
        raw = self.transport.execute_trial(self.address, trial_id, cfg)
        return self._finalize_raw_trial(trial_id, cfg, raw)

    async def stream_trial(
        self,
        trial_id: int,
        cfg: QcrtConfig,
        scenario_params: Optional[Dict[str, Any]] = None,
        on_state: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
        on_frame: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
        abort_event: Optional[asyncio.Event] = None,
    ) -> Dict[str, Any]:
        if not self.connected or not self.address:
            raise DeviceDisconnectedError("No Bluetooth sensor connected")
        stream_fn = getattr(self.transport, "stream_trial", None)
        try:
            if callable(stream_fn):
                raw = await stream_fn(
                    self.address,
                    trial_id,
                    cfg,
                    on_state=on_state,
                    on_frame=on_frame,
                    abort_event=abort_event,
                )
            else:
                if on_state is not None:
                    await on_state({"state": "recording"})
                raw = await asyncio.to_thread(self.transport.execute_trial, self.address, trial_id, cfg)
        except DeviceDisconnectedError:
            self.disconnect()
            raise
        if on_state is not None:
            await on_state({"state": "analysing"})
        return self._finalize_raw_trial(trial_id, cfg, raw)
