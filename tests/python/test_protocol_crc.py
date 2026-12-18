"""FR-11, FR-23: BLE frame encoding/decoding, CRC parity with C++, and dropped-frame dump recovery."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import pytest
from qcrt.constants import PROTOCOL_VERSION, QcrtConfig
from qcrt.core_bridge import CppCoreBridge
from qcrt.device import BleDevice, BleGattTransport, SimulatedDevice
from qcrt.protocol import (
    BLE_OP_START,
    RESULT_PACKET_BYTES,
    crc16_ccitt,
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
from qcrt.simulator import SimScenario, simulate_trial


def test_fr11_crc_parity_with_cpp_and_packet_roundtrip() -> None:
    """FR-11: Python CRC-16/CCITT-FALSE matches C++ core and detects single-bit corruption."""
    bridge = CppCoreBridge()
    sample = b"123456789"
    assert crc16_ccitt(sample) == bridge.crc16_ccitt(sample) == 0x29B1

    sim = simulate_trial(SimScenario(seed=401), QcrtConfig())
    f = sim["frames"][10]
    pkt = encode_frame_packet(f, trial_id=99)
    tid, dec = decode_frame_packet(pkt)
    assert tid == 99
    assert dec["seq_no"] == f["seq_no"]
    assert dec["c"] == f["c"]
    assert dec["flags"] == f["flags"]

    corrupt = bytearray(pkt)
    corrupt[5] ^= 0x80
    with pytest.raises(ValueError, match="CRC mismatch"):
        decode_frame_packet(bytes(corrupt))


def test_fr23_dropped_notification_recovery_via_trial_dump() -> None:
    """FR-23: Dropped stream notifications trigger chunked dump recovery with CRC verification."""
    sim = simulate_trial(SimScenario(seed=402), QcrtConfig())
    frames = sim["frames"]
    dropped_seqs = [f["seq_no"] for i, f in enumerate(frames) if i % 10 != 1]
    gaps = detect_sequence_gaps(dropped_seqs)
    assert len(gaps) > 10

    chunks = encode_dump_chunks(trial_id=55, frames=frames)
    tid, recovered = decode_dump_chunks(chunks)
    assert tid == 55
    assert len(recovered) == len(frames)

    dev = SimulatedDevice(seed=402, drop_every_n=10)
    res = dev.run_trial(55, QcrtConfig())
    assert res["crc_verified"] is True
    assert res["dropped_frames_recovered"] == len(gaps)
    assert res["passed"] is True


def test_fr11_fr20_fr23_ble_device_mock_gatt_and_control_crc() -> None:
    """FR-11, FR-20, FR-23: Verify BleDevice over mock GATT notifications, gap dump recovery, and control CRC."""
    cfg = QcrtConfig()
    ctrl = encode_control_packet(BLE_OP_START, trial_id=88, cfg=cfg)
    assert len(ctrl) == 20
    assert crc16_ccitt(ctrl[:-2]) == int.from_bytes(ctrl[-2:], "little")

    sim = simulate_trial(SimScenario(true_tau_s=1.6, mst_tone=4, seed=403), cfg)
    frames = sim["frames"]

    class _MockGattTransport(BleGattTransport):
        def execute_trial(self, address: str, trial_id: int, cfg: QcrtConfig) -> dict:
            assert address == "AA:BB:CC:DD:EE:FF"
            stream = [encode_frame_packet(f, trial_id) for i, f in enumerate(frames) if i % 12 != 3]
            dumps = encode_dump_chunks(trial_id, frames)
            return {
                "frame_packets": stream,
                "dump_chunks": dumps,
                "imu_override": [{"accel_g": f["accel_g"], "gyro_dps": f["gyro_dps"]} for f in frames],
            }

    ble_dev = BleDevice("AA:BB:CC:DD:EE:FF", transport=_MockGattTransport())
    res = ble_dev.run_trial(88, cfg)
    assert res["crc_verified"] is True
    assert res["dropped_frames_recovered"] > 0
    assert res["passed"] is True
    assert res["t90_optical_s"] is not None
    # Verify C++ state packet CRC decode parity
    bridge = CppCoreBridge()
    assert bridge.config_hash(cfg) == ble_dev.device_info(cfg)["config_hash"]
    with pytest.raises(ValueError, match="state bytes"):
        decode_state_packet(b"short")


def _build_fake_bleak_env(
    frames: list[dict],
    drop_every: int = 0,
    disconnect_after: int | None = None,
    hang_for_abort: bool = False,
) -> tuple[type, list[int]]:
    """Build a fake BleakClient class mimicking bleak GATT notifications and callbacks."""
    from qcrt.protocol import (
        BLE_CHAR_DUMP_UUID,
        BLE_CHAR_FRAME_UUID,
        BLE_CHAR_STATE_UUID,
        BLE_OP_REQUEST_DUMP,
        BLE_OP_START,
        crc16_ccitt,
    )
    import struct

    written_ops: list[int] = []

    def _make_state_pkt(fsm_state: int) -> bytes:
        hdr = struct.pack("<BBIIIfHH", 1, fsm_state, 12, 0x12345678, 1000, 50.0, 0, 0)
        return hdr + struct.pack("<H", crc16_ccitt(hdr))

    class FakeBleakClient:
        def __init__(self, address: str, timeout: float = 15.0, disconnected_callback: object = None) -> None:
            self.address = address
            self.cb_map: dict[str, object] = {}
            self.disconnected_cb = disconnected_callback

        async def __aenter__(self) -> "FakeBleakClient":
            return self

        async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
            return None

        async def start_notify(self, uuid: str, cb: object) -> None:
            self.cb_map[uuid] = cb

        async def write_gatt_char(self, uuid: str, data: bytes, response: bool = True) -> None:
            op = data[1]
            written_ops.append(op)
            if op == BLE_OP_START:
                on_st = self.cb_map[BLE_CHAR_STATE_UUID]
                on_fr = self.cb_map[BLE_CHAR_FRAME_UUID]
                assert callable(on_st) and callable(on_fr)
                if hang_for_abort:
                    on_st(None, bytearray(_make_state_pkt(2)))
                    return
                on_st(None, bytearray(_make_state_pkt(5)))
                for idx, f in enumerate(frames):
                    if disconnect_after is not None and idx == disconnect_after:
                        if callable(self.disconnected_cb):
                            self.disconnected_cb(self)
                        return
                    if drop_every > 0 and idx % drop_every == 1:
                        continue
                    on_fr(None, bytearray(encode_frame_packet(f, trial_id=12)))
                on_st(None, bytearray(_make_state_pkt(7)))
            elif op == BLE_OP_REQUEST_DUMP:
                on_dump = self.cb_map[BLE_CHAR_DUMP_UUID]
                assert callable(on_dump)
                for ch in encode_dump_chunks(12, frames):
                    on_dump(None, bytearray(ch))

    return FakeBleakClient, written_ops


def test_u06_ble_streaming_normal_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """U-06: BleDevice streams state and frames live with zero dump fallback on lossless run."""
    import asyncio
    from qcrt.device import BleakGattTransport

    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.5, seed=601), cfg)
    FakeClient, ops = _build_fake_bleak_env(sim["frames"], drop_every=0)

    import types
    fake_bleak = types.ModuleType("bleak")
    setattr(fake_bleak, "BleakClient", FakeClient)
    monkeypatch.setitem(sys.modules, "bleak", fake_bleak)

    states: list[str] = []
    live_frames: list[dict] = []

    async def on_state(s: dict) -> None:
        states.append(str(s["state"]))

    async def on_frame(f: dict) -> None:
        live_frames.append(f)

    dev = BleDevice("AA:BB:CC:DD:EE:01", transport=BleakGattTransport())
    res = asyncio.run(
        dev.stream_trial(12, cfg, on_state=on_state, on_frame=on_frame)
    )
    assert len(live_frames) == len(sim["frames"])
    assert "recording" in states
    assert res["dropped_frames_recovered"] == 0
    assert res["crc_verified"] is True
    assert 0x04 not in ops  # no BLE_OP_REQUEST_DUMP needed


def test_u06_ble_streaming_dropped_notifications_recovers_dump(monkeypatch: pytest.MonkeyPatch) -> None:
    """U-06: Dropped BLE notifications still stream live frames then recover gaps from dump."""
    import asyncio
    from qcrt.device import BleakGattTransport

    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.6, seed=602), cfg)
    FakeClient, ops = _build_fake_bleak_env(sim["frames"], drop_every=15)

    import types
    fake_bleak = types.ModuleType("bleak")
    setattr(fake_bleak, "BleakClient", FakeClient)
    monkeypatch.setitem(sys.modules, "bleak", fake_bleak)

    live_frames: list[dict] = []

    async def on_frame(f: dict) -> None:
        live_frames.append(f)

    dev = BleDevice("AA:BB:CC:DD:EE:02", transport=BleakGattTransport())
    res = asyncio.run(dev.stream_trial(12, cfg, on_frame=on_frame))
    assert len(live_frames) < len(sim["frames"])
    assert res["dropped_frames_recovered"] > 0
    assert len(res["frames"]) == len(sim["frames"])
    assert 0x04 in ops  # BLE_OP_REQUEST_DUMP issued


def test_u06_ble_streaming_mid_trial_disconnect(monkeypatch: pytest.MonkeyPatch) -> None:
    """U-06: Mid-trial GATT disconnect raises DeviceDisconnectedError and marks device disconnected."""
    import asyncio
    from qcrt.device import BleakGattTransport, DeviceDisconnectedError

    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.5, seed=603), cfg)
    FakeClient, _ = _build_fake_bleak_env(sim["frames"], disconnect_after=12)

    import types
    fake_bleak = types.ModuleType("bleak")
    setattr(fake_bleak, "BleakClient", FakeClient)
    monkeypatch.setitem(sys.modules, "bleak", fake_bleak)

    dev = BleDevice("AA:BB:CC:DD:EE:03", transport=BleakGattTransport())
    with pytest.raises(DeviceDisconnectedError):
        asyncio.run(dev.stream_trial(12, cfg))
    assert dev.connected is False


def test_u06_ble_streaming_abort_sends_op_abort(monkeypatch: pytest.MonkeyPatch) -> None:
    """U-06: Aborting active BleDevice trial writes BLE_OP_ABORT and cancels cleanly."""
    import asyncio
    from qcrt.device import BleakGattTransport

    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.5, seed=604), cfg)
    FakeClient, ops = _build_fake_bleak_env(sim["frames"], hang_for_abort=True)

    import types
    fake_bleak = types.ModuleType("bleak")
    setattr(fake_bleak, "BleakClient", FakeClient)
    monkeypatch.setitem(sys.modules, "bleak", fake_bleak)

    async def _run_and_abort() -> None:
        dev = BleDevice("AA:BB:CC:DD:EE:04", transport=BleakGattTransport())
        abort_evt = asyncio.Event()

        async def _trigger() -> None:
            await asyncio.sleep(0.01)
            abort_evt.set()

        t = asyncio.create_task(_trigger())
        with pytest.raises(asyncio.CancelledError):
            await dev.stream_trial(12, cfg, abort_event=abort_evt)
        await t

    asyncio.run(_run_and_abort())
    assert 0x02 in ops  # BLE_OP_ABORT written to control char


def test_h07_result_packet_analyse_us_ble_and_storage(tmp_path: Path) -> None:
    """H-07: Device result packet analyse_us decodes into BleDevice result and SQLite while sim keeps None."""
    import struct
    from qcrt.device import BleDevice, BleGattTransport, SimulatedDevice
    from qcrt.protocol import crc16_ccitt, decode_result_packet
    from qcrt.storage import QcrtStorage

    cfg = QcrtConfig()
    sim_dev = SimulatedDevice(seed=701)
    sim_res = sim_dev.run_trial(1, cfg)
    assert sim_res.get("analyse_us") is None

    # Construct valid 112-byte RESULT packet with analyse_us = 385120 in reserved offset 104..107
    body = bytearray(110)
    body[0] = 1
    body[1] = 1
    body[2] = 1
    body[3] = 3  # Channel C
    struct.pack_into("<I", body, 8, 99)
    struct.pack_into("<fffff", body, 16, 3.8, 3.6, 4.0, 7.2, 4.1)
    struct.pack_into("<I", body, 104, 385120)
    pkt = bytes(body) + struct.pack("<H", crc16_ccitt(bytes(body)))

    decoded = decode_result_packet(pkt)
    assert decoded["analyse_us"] == 385120

    sim = simulate_trial(SimScenario(true_tau_s=1.6, seed=702), cfg)
    pkts = [encode_frame_packet(f, trial_id=99) for f in sim["frames"]]

    class _TimedMockTransport(BleGattTransport):
        def execute_trial(self, address: str, trial_id: int, cfg: QcrtConfig) -> dict:
            return {
                "frame_packets": pkts,
                "dump_chunks": [],
                "result_packets": [pkt],
                "imu_override": sim["frames"],
                "windows": sim["windows"],
            }

    ble_dev = BleDevice("AA:BB:CC:DD:EE:07", transport=_TimedMockTransport())
    res = ble_dev.run_trial(99, cfg)
    assert res["analyse_us"] == 385120

    st = QcrtStorage(tmp_path / "h07.sqlite3")
    sid = st.create_session("H07-01", "ble", consent_verified=True)["session_id"]
    saved = st.save_trial(sid, res, {}, sim["frames"])
    assert saved["analyse_us"] == 385120


def _build_cpp_result_packet(
    *,
    trial_id: int,
    config_hash_int: int,
    passed: bool = True,
    has_headline: bool = True,
    primary_channel: int = 1,
    primary_failed_gate: int = 0,
    failed_gate_mask: int = 0,
) -> bytes:
    header = struct.pack(
        "<BBBBBBHIIfffffI",
        PROTOCOL_VERSION,
        1 if passed else 0,
        1 if has_headline else 0,
        primary_channel,
        primary_failed_gate,
        1,
        failed_gate_mask,
        trial_id,
        config_hash_int,
        4.15,
        3.85,
        4.45,
        0.18,
        3.95,
        2,
    )
    channels = b"".join(
        struct.pack("<ffff", 1.5 + 0.1 * k, 3.45 + 0.2 * k, 0.96 - 0.01 * k, 800.0 + 100.0 * k)
        for k in range(4)
    )
    body = header + channels + (b"\x00" * 6)
    return body + struct.pack("<H", crc16_ccitt(body))


def test_fr11_result_packet_decode_and_corruption_detection() -> None:
    """FR-11: Verify 112-byte C++ RESULT packet layout decoding, CRC checks, and failed-gate handling."""
    pkt = _build_cpp_result_packet(trial_id=91, config_hash_int=0x1234ABCD)
    assert len(pkt) == RESULT_PACKET_BYTES == 112

    dec = decode_result_packet(pkt)
    assert dec["trial_id"] == 91
    assert dec["passed"] is True
    assert dec["has_headline"] is True
    assert dec["primary_channel"] == "G"
    assert dec["primary_failed_gate"] is None
    assert dec["ci_method"] == "moving_block"
    assert dec["config_hash"] == "0x1234abcd"
    assert dec["t90_optical_s"] == pytest.approx(4.15, rel=1e-6)
    assert dec["mean_hold_force_n"] == pytest.approx(3.95, rel=1e-6)
    assert dec["missed_samples"] == 2
    assert dec["channels"]["G"]["r2"] == pytest.approx(0.95, rel=1e-6)

    failed_pkt = _build_cpp_result_packet(
        trial_id=92,
        config_hash_int=0xDEADBEEF,
        passed=False,
        has_headline=False,
        primary_channel=255,
        primary_failed_gate=4,
        failed_gate_mask=0x0008,
    )
    failed_dec = decode_result_packet(failed_pkt)
    assert failed_dec["passed"] is False
    assert failed_dec["primary_channel"] is None
    assert failed_dec["primary_failed_gate"] == "G4"
    assert failed_dec["t90_optical_s"] is None

    bad = bytearray(pkt)
    bad[20] ^= 0x01
    with pytest.raises(ValueError, match="Result packet CRC mismatch"):
        decode_result_packet(bytes(bad))
    with pytest.raises(ValueError, match="Expected 112 result bytes"):
        decode_result_packet(b"short")


def test_fr11_dump_header_and_ble_device_result_verification() -> None:
    """FR-11, FR-23: Verify dump chunk header parsing and BleDevice result_packets verification."""
    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.8, mst_tone=3, seed=404), cfg)
    frames = sim["frames"]
    dumps = encode_dump_chunks(77, frames)
    tid, idx, total, cnt = decode_dump_chunk_header(dumps[0])
    assert (tid, idx, total, cnt) == (77, 0, len(dumps), 5)

    bad_dump = bytearray(dumps[0])
    bad_dump[-1] ^= 0xFF
    with pytest.raises(ValueError, match="Dump chunk CRC mismatch"):
        decode_dump_chunk_header(bytes(bad_dump))

    cfg_hash_int = int(CppCoreBridge().config_hash(cfg), 16)
    valid_res_pkt = _build_cpp_result_packet(trial_id=77, config_hash_int=cfg_hash_int)

    class _ResultTransport(BleGattTransport):
        def __init__(self, result_pkt: bytes) -> None:
            self._result_pkt = result_pkt

        def execute_trial(self, address: str, trial_id: int, cfg: QcrtConfig) -> dict:
            return {
                "frame_packets": [encode_frame_packet(f, trial_id) for f in frames],
                "dump_chunks": [],
                "result_packets": [self._result_pkt],
                "imu_override": [{"accel_g": f["accel_g"], "gyro_dps": f["gyro_dps"]} for f in frames],
            }

    dev = BleDevice("AA:BB:CC:DD:EE:01", transport=_ResultTransport(valid_res_pkt))
    out = dev.run_trial(77, cfg)
    assert out["passed"] is True
    assert out["device_result"]["trial_id"] == 77
    assert out["device_result"]["config_hash"] == CppCoreBridge().config_hash(cfg)

    mismatch_pkt = _build_cpp_result_packet(trial_id=999, config_hash_int=cfg_hash_int)
    bad_dev = BleDevice("AA:BB:CC:DD:EE:01", transport=_ResultTransport(mismatch_pkt))
    with pytest.raises(ValueError, match="result trial_id mismatch"):
        bad_dev.run_trial(77, cfg)


def test_x04_incomplete_dump_disconnect_abort_and_public_mtu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """X-04: Incomplete dump/frames return status='incomplete' without evaluation; public mtu_size logged; mid-dump disconnect & abort handled."""
    import asyncio
    import logging
    import struct
    import types
    from fastapi.testclient import TestClient
    from qcrt.device import BleakGattTransport, DeviceDisconnectedError
    from qcrt.gateway.app import create_app
    from qcrt.protocol import (
        BLE_CHAR_DUMP_UUID,
        BLE_CHAR_FRAME_UUID,
        BLE_CHAR_STATE_UUID,
        BLE_OP_ABORT,
        BLE_OP_REQUEST_DUMP,
        BLE_OP_START,
        crc16_ccitt,
    )

    device_src = (ROOT / "python" / "qcrt" / "device.py").read_text(encoding="utf-8")
    assert "_backend" not in device_src
    assert "_acquire_mtu" not in device_src
    assert "mtu_size" in device_src

    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.5, seed=804), cfg)
    frames = sim["frames"]

    def _make_mock_bleak(mode: str) -> tuple[type, list[int]]:
        written_ops: list[int] = []

        def _make_state_pkt(fsm_state: int) -> bytes:
            hdr = struct.pack("<BBIIIfHH", 1, fsm_state, 15, 0x12345678, 1000, 50.0, 0, 0)
            return hdr + struct.pack("<H", crc16_ccitt(hdr))

        class MockClient:
            mtu_size = 247

            def __init__(self, address: str, timeout: float = 15.0, disconnected_callback: object = None) -> None:
                self.address = address
                self.cb_map: dict[str, object] = {}
                self.disconnected_cb = disconnected_callback
                self.active_tid = 15

            async def __aenter__(self) -> "MockClient":
                return self

            async def __aexit__(self, *_args: object) -> None:
                return None

            async def start_notify(self, uuid: str, cb: object) -> None:
                self.cb_map[uuid] = cb

            async def write_gatt_char(self, uuid: str, data: bytes, response: bool = True) -> None:
                op = data[1]
                written_ops.append(op)
                if len(data) >= 6:
                    self.active_tid = struct.unpack_from("<I", data, 2)[0]
                if op == BLE_OP_START:
                    on_st = self.cb_map[BLE_CHAR_STATE_UUID]
                    on_fr = self.cb_map[BLE_CHAR_FRAME_UUID]
                    assert callable(on_st) and callable(on_fr)
                    on_st(None, bytearray(_make_state_pkt(5)))
                    for idx, f in enumerate(frames):
                        if idx % 20 == 2:
                            continue  # force dump request
                        on_fr(None, bytearray(encode_frame_packet(f, trial_id=self.active_tid)))
                    on_st(None, bytearray(_make_state_pkt(7)))
                elif op == BLE_OP_REQUEST_DUMP:
                    on_dump = self.cb_map[BLE_CHAR_DUMP_UUID]
                    assert callable(on_dump)
                    chunks = encode_dump_chunks(self.active_tid, frames)
                    if mode == "dropped_chunks":
                        on_dump(None, bytearray(chunks[0]))
                    elif mode == "disconnect_mid_dump":
                        on_dump(None, bytearray(chunks[0]))
                        if callable(self.disconnected_cb):
                            self.disconnected_cb(self)
                    elif mode == "abort_mid_dump":
                        on_dump(None, bytearray(chunks[0]))

        return MockClient, written_ops

    # 1) Dropped chunks -> logs mtu_size, never calls evaluate_trial, returns status='incomplete'
    FakeDrop, ops_drop = _make_mock_bleak("dropped_chunks")
    fake_bleak = types.ModuleType("bleak")
    setattr(fake_bleak, "BleakClient", FakeDrop)
    monkeypatch.setitem(sys.modules, "bleak", fake_bleak)

    caplog.set_level(logging.INFO, logger="qcrt.device")
    transport = BleakGattTransport(dump_timeout_s=0.1)
    dev = BleDevice("AA:BB:CC:DD:EE:15", transport=transport)
    eval_calls = 0

    def _fail_if_eval(*_args: object, **_kwargs: object) -> dict:
        nonlocal eval_calls
        eval_calls += 1
        raise AssertionError("evaluate_trial must not be called on incomplete dump")

    monkeypatch.setattr(dev.bridge, "evaluate_trial", _fail_if_eval)
    res_inc = asyncio.run(dev.stream_trial(15, cfg))
    assert res_inc["status"] == "incomplete"
    assert res_inc["message"] == "Data transfer was incomplete. Please repeat the measurement."
    assert res_inc["passed"] is False
    assert res_inc["t90_optical_s"] is None
    assert eval_calls == 0
    assert BLE_OP_REQUEST_DUMP in ops_drop
    assert any("247" in rec.message for rec in caplog.records)

    # Gateway contract: incomplete trial saves nothing to SQLite and broadcasts 'incomplete'
    app = create_app(tmp_path / "x04.sqlite3")
    with TestClient(app) as client:
        client.post("/api/v1/device/connect", json={"mode": "ble", "address_or_path": "AA:BB:CC:DD:EE:15"})
        assert isinstance(app.state.qcrt.device, BleDevice)
        app.state.qcrt.device.transport = transport
        sid = client.post(
            "/api/v1/sessions",
            json={"subject_code": "X04-01", "source_type": "ble", "consent_verified": True},
        ).json()["session_id"]
        with client.websocket_connect("/api/v1/ws") as ws:
            ws.receive_json()
            st = client.post("/api/v1/trials/start", json={"session_id": sid})
            assert st.status_code == 202
            events = []
            for _ in range(1000):
                ev = ws.receive_json()
                events.append(ev)
                if ev.get("event") in ("incomplete", "result", "error"):
                    break
            assert any(e.get("event") == "incomplete" and e.get("status") == "incomplete" for e in events)
        assert client.get(f"/api/v1/sessions/{sid}/trials").json() == []

    # 2) Disconnect mid-dump -> raises DeviceDisconnectedError
    FakeDisc, _ = _make_mock_bleak("disconnect_mid_dump")
    setattr(fake_bleak, "BleakClient", FakeDisc)
    dev_disc = BleDevice("AA:BB:CC:DD:EE:16", transport=BleakGattTransport(dump_timeout_s=0.3))
    with pytest.raises(DeviceDisconnectedError):
        asyncio.run(dev_disc.stream_trial(15, cfg))
    assert dev_disc.connected is False

    # 3) Abort mid-dump -> sends BLE_OP_ABORT and raises CancelledError
    FakeAbort, ops_abort = _make_mock_bleak("abort_mid_dump")
    setattr(fake_bleak, "BleakClient", FakeAbort)
    dev_ab = BleDevice("AA:BB:CC:DD:EE:17", transport=BleakGattTransport(dump_timeout_s=2.0))

    async def _abort_mid_dump() -> None:
        ab = asyncio.Event()

        async def _trigger() -> None:
            for _ in range(40):
                if BLE_OP_REQUEST_DUMP in ops_abort:
                    ab.set()
                    return
                await asyncio.sleep(0.01)

        t = asyncio.create_task(_trigger())
        with pytest.raises(asyncio.CancelledError):
            await dev_ab.stream_trial(15, cfg, abort_event=ab)
        await t

    asyncio.run(_abort_mid_dump())
    assert BLE_OP_ABORT in ops_abort


def test_x05_device_host_result_agreement_and_needs_review(tmp_path: Path) -> None:
    """X-05: Device vs host agreement checks (t90<=0.05s, gate mask, ALGO_VERSION), 'needs review' on mismatch, DB+export persistence."""
    import csv
    from qcrt.constants import ALGO_VERSION, FIRMWARE_VERSION
    from qcrt.core_bridge import CppCoreBridge
    from qcrt.device import BleDevice, BleGattTransport
    from qcrt.exporter import export_session_dataset
    from qcrt.storage import QcrtStorage

    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.8, mst_tone=3, seed=505), cfg)
    frames = sim["frames"]
    bridge = CppCoreBridge()
    host_eval = bridge.evaluate_trial(101, cfg, frames, sim["windows"])
    host_t90 = float(host_eval["t90_optical_s"])
    cfg_hash_int = int(bridge.config_hash(cfg), 16)

    def _make_pkt(
        trial_id: int,
        t90_val: float,
        gate_mask: int = 0,
        passed: bool = True,
        has_headline: bool = True,
    ) -> bytes:
        body = bytearray(110)
        body[0] = PROTOCOL_VERSION
        body[1] = 1 if passed else 0
        body[2] = 1 if has_headline else 0
        body[3] = 3  # C
        body[4] = 0 if passed else 1
        body[5] = 1  # moving_block
        struct.pack_into("<HII", body, 6, gate_mask, trial_id, cfg_hash_int)
        struct.pack_into("<fffff", body, 16, t90_val, t90_val - 0.15, t90_val + 0.15, float(host_eval["t0_s"]), 4.0)
        return bytes(body) + struct.pack("<H", crc16_ccitt(bytes(body)))

    class _StaticTransport(BleGattTransport):
        def __init__(self, res_pkt: bytes, devinfo: str = f"fw={FIRMWARE_VERSION};algo={ALGO_VERSION}") -> None:
            self._res_pkt = res_pkt
            self._devinfo = devinfo

        def execute_trial(self, address: str, trial_id: int, cfg: QcrtConfig) -> dict:
            return {
                "frame_packets": [encode_frame_packet(f, trial_id) for f in frames],
                "dump_chunks": [],
                "result_packets": [self._res_pkt],
                "imu_override": [{"accel_g": f["accel_g"], "gyro_dps": f["gyro_dps"]} for f in frames],
                "windows": sim["windows"],
                "devinfo": self._devinfo,
            }

    # 1. Agreement case: within 0.05 s, matching gate mask, matching ALGO_VERSION
    agree_pkt = _make_pkt(101, round(host_t90 + 0.02, 4), gate_mask=int(host_eval["failed_gate_mask"]), passed=bool(host_eval["passed"]))
    dev_ok = BleDevice("AA:BB:CC:DD:EE:51", transport=_StaticTransport(agree_pkt))
    out_ok = dev_ok.run_trial(101, cfg)
    assert out_ok["device_host_agree"] is True
    assert out_ok["review_status"] == "ok"
    assert out_ok["device_host_diff"] == {}

    # 2. Disagreeing t90 (> 0.05 s)
    bad_t90 = round(host_t90 + 0.25, 4)
    diff_t90_pkt = _make_pkt(102, bad_t90, gate_mask=int(host_eval["failed_gate_mask"]), passed=True)
    dev_t90 = BleDevice("AA:BB:CC:DD:EE:52", transport=_StaticTransport(diff_t90_pkt))
    out_t90 = dev_t90.run_trial(102, cfg)
    assert out_t90["device_host_agree"] is False
    assert out_t90["review_status"] == "needs review"
    assert "t90_optical_s" in out_t90["device_host_diff"]["mismatches"]
    assert out_t90["device_host_diff"]["device_t90_optical_s"] == pytest.approx(bad_t90, abs=1e-3)
    assert out_t90["device_host_diff"]["host_t90_optical_s"] == pytest.approx(host_t90, abs=1e-3)
    assert out_t90["t90_optical_s"] == pytest.approx(host_t90, abs=1e-4)
    assert out_t90["device_result"]["t90_optical_s"] == pytest.approx(bad_t90, abs=1e-3)

    # 3. Disagreeing gate mask
    diff_gate_pkt = _make_pkt(103, host_t90, gate_mask=0x0008, passed=False, has_headline=False)
    dev_gate = BleDevice("AA:BB:CC:DD:EE:53", transport=_StaticTransport(diff_gate_pkt))
    out_gate = dev_gate.run_trial(103, cfg)
    assert out_gate["device_host_agree"] is False
    assert out_gate["review_status"] == "needs review"
    assert "failed_gate_mask" in out_gate["device_host_diff"]["mismatches"]

    # 4. Disagreeing ALGO_VERSION
    same_vals_pkt = _make_pkt(104, host_t90, gate_mask=int(host_eval["failed_gate_mask"]), passed=bool(host_eval["passed"]))
    dev_algo = BleDevice("AA:BB:CC:DD:EE:54", transport=_StaticTransport(same_vals_pkt, devinfo=f"fw={FIRMWARE_VERSION};algo=0.9.0"))
    out_algo = dev_algo.run_trial(104, cfg)
    assert out_algo["device_host_agree"] is False
    assert out_algo["review_status"] == "needs review"
    assert "algo_version" in out_algo["device_host_diff"]["mismatches"]

    # 5. Persistence & CSV export
    st = QcrtStorage(tmp_path / "x05.sqlite3")
    sid = st.create_session("X05-01", "ble", consent_verified=True)["session_id"]
    st.save_trial(sid, out_ok, {}, frames)
    saved_bad = st.save_trial(sid, out_t90, {}, frames)
    assert saved_bad["device_host_agree"] is False
    assert saved_bad["review_status"] == "needs review"
    assert "t90_optical_s" in saved_bad["device_host_diff"]["mismatches"]
    exp = export_session_dataset(st, sid, tmp_path / "out", fmt="csv")
    with Path(exp["data_path"]).open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows[1]["review_status"] == "needs review"
    assert rows[1]["device_host_agree"] == "False"


def test_x06_firmware_serial_log_gating_and_zero_analyse_us_maps_to_null(tmp_path: Path) -> None:
    """X-06: Firmware never fakes analyse_us, gates QCRT_FRAME on QCRT_SERIAL_LOG out of mutex path, and 0->null."""
    from qcrt.serial_import import import_serial_log, parse_serial_log
    from qcrt.storage import QcrtStorage

    main_cpp = (Path(__file__).resolve().parents[2] / "firmware" / "src" / "main.cpp").read_text(encoding="utf-8")
    pio_ini = (Path(__file__).resolve().parents[2] / "firmware" / "platformio.ini").read_text(encoding="utf-8")

    # 1. PlatformIO defines [env:esp32_myosa_serial] with QCRT_SERIAL_LOG and keeps [env:esp32_myosa] off by default
    assert "[env:esp32_myosa_serial]" in pio_ini
    assert "-DQCRT_SERIAL_LOG=1" in pio_ini
    base_sec = pio_ini.split("[env:esp32_myosa]", 1)[1].split("[env:", 1)[0]
    assert "QCRT_SERIAL_LOG" not in base_sec

    # 2. main.cpp gates QCRT_FRAME behind QCRT_SERIAL_LOG, uses low-priority queue/task, and avoids Serial inside mutex block
    assert "#ifdef QCRT_SERIAL_LOG" in main_cpp
    assert "g_serial_frame_queue" in main_cpp
    assert "serial_log_task" in main_cpp
    acq_sec = main_cpp.split("void acq_fsm_task", 1)[1].split("void oled_task", 1)[0]
    step_block = acq_sec.split("g_fsm.step()", 1)[1].split("xSemaphoreGive(g_fsm_mutex)", 1)[0]
    assert "Serial.printf" not in step_block
    assert "t_step_us" not in acq_sec
    assert "step_dt_us" not in main_cpp

    # 3. analyse_us=0 maps to None/null in protocol, serial parser, and SQLite
    zero_pkt = _build_cpp_result_packet(trial_id=88, config_hash_int=0x1234ABCD)
    assert decode_result_packet(zero_pkt)["analyse_us"] is None

    cfg = QcrtConfig()
    sim = simulate_trial(SimScenario(true_tau_s=1.7, mst_tone=3, seed=606), cfg)
    lines = [
        f"QCRT_FRAME,88,{f['seq_no']},{f['timestamp_us']},{f['pressure_hpa']:.3f},{f['temp_c']:.2f},{f['r']},{f['g']},{f['b']},{f['c']},{f['flags']}"
        for f in sim["frames"]
    ]
    lines.append("QCRT_RESULT trial_id=88 passed=1 quality=Good t90_optical=3.9140 fit_ci_low=3.7000 fit_ci_high=4.1200 analyse_us=0 config_hash=0x1234abcd")
    log_text = "\n".join(lines) + "\n"
    parsed = parse_serial_log(log_text)
    assert parsed["analyse_us"] is None

    log_path = tmp_path / "x06_serial.log"
    db_path = tmp_path / "x06_serial.sqlite3"
    log_path.write_text(log_text, encoding="utf-8")
    imported = import_serial_log(log_path, db_path, subject_code="X06-SUBJ", consent_verified=True)
    assert imported["analyse_us"] is None
    st = QcrtStorage(db_path)
    loaded = st.get_trial(int(imported["trial_id"]))
    assert loaded is not None and loaded["analyse_us"] is None
    st.close()


def test_press_timeout_infer_windows_matches_firmware_gate_mask() -> None:
    """When PRESS times out without reaching hold threshold, host windows match firmware FSM parity."""
    from qcrt.core_bridge import CppCoreBridge
    from qcrt.device import infer_windows_from_frames

    cfg = QcrtConfig()
    bridge = CppCoreBridge()
    n = 160
    frames = []
    for i in range(n):
        led_flag = 0 if i < 4 else 1
        frames.append(
            {
                "seq_no": i,
                "timestamp_us": i * 28000,
                "pressure_hpa": 968.8 + (0.05 if (i % 3 == 0) else 0.0),
                "temp_c": 27.8,
                "r": 52,
                "g": 32,
                "b": 28,
                "c": 100,
                "accel_g": [0.0, 0.0, 1.0],
                "gyro_dps": [0.0, 0.0, 0.0],
                "flags": led_flag,
            }
        )

    inferred = infer_windows_from_frames(frames, cfg)
    assert inferred["hold_start"] == n
    assert inferred["hold_end"] == n
    assert inferred["release_onset"] == n
    assert inferred["record_start"] == n
    assert inferred["record_end"] == n

    res_inferred = bridge.evaluate_trial(9, cfg, frames, inferred)
    # G1 (1) | G2 (2) | G3 (4) | G7 (64) = 71, identical to firmware TrialFsm timeout
    assert res_inferred["failed_gate_mask"] == 71
    assert res_inferred["passed"] is False



