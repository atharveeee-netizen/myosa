"""Hardening fixes: honest calibration input, live status chips, and incomplete BLE transfers."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import pytest
from fastapi.testclient import TestClient
from qcrt.calibration import validate_force_pressure_rows
from qcrt.constants import QcrtConfig
from qcrt.device import BleDevice, BleGattTransport, IncompleteTransferError
from qcrt.gateway.app import create_app
from qcrt.protocol import encode_dump_chunks, encode_frame_packet
from qcrt.simulator import SimScenario, simulate_trial

FRONTEND = ROOT / "frontend"


def _rows(forces: list[float], slope: float = 14.1) -> list[dict]:
    return [{"hx711_force_n": f, "bmp180_gauge_hpa": f * slope} for f in forces]


# ---- Calibration input must come from real readings -------------------------------------------


def test_calibration_validation_rejects_too_few_or_narrow_or_invalid_readings() -> None:
    with pytest.raises(ValueError, match="At least 5"):
        validate_force_pressure_rows(_rows([1.0, 3.0, 5.0]))
    with pytest.raises(ValueError, match="range of at least"):
        validate_force_pressure_rows(_rows([1.0, 1.5, 2.0, 2.5, 3.0]))
    with pytest.raises(ValueError, match="force must be above 0"):
        validate_force_pressure_rows(_rows([0.0, 1.0, 2.0, 3.0, 4.0]))
    with pytest.raises(ValueError, match="pressure must be between"):
        validate_force_pressure_rows([{"hx711_force_n": f, "bmp180_gauge_hpa": 500.0} for f in (1, 2, 3, 4, 5)])
    with pytest.raises(ValueError, match="not valid"):
        validate_force_pressure_rows([{"hx711_force_n": 1.0}] * 5)
    with pytest.raises(ValueError, match="list"):
        validate_force_pressure_rows("nope")  # type: ignore[arg-type]
    assert len(validate_force_pressure_rows(_rows([1.0, 2.0, 3.0, 4.0, 5.0]))) == 5


def test_service_calibration_endpoint_requires_enough_real_readings(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path / "svc.sqlite3", service_mode=True))
    bad = client.post("/api/v1/tools/calibrate", json={"force_pressure_rows": _rows([1.0, 3.0, 5.0])})
    assert bad.status_code == 400
    ok = client.post("/api/v1/tools/calibrate", json={"force_pressure_rows": _rows([1.0, 2.0, 3.0, 4.0, 5.0])})
    assert ok.status_code == 200
    assert 7.0 < ok.json()["effective_piston_area_cm2"] < 7.2


def test_frontend_has_no_hardcoded_calibration_values() -> None:
    pattern = re.compile(r"(hx711_force_n|bmp180_gauge_hpa)\s*:\s*-?\d")
    for path in sorted((FRONTEND / "js").rglob("*.js")):
        assert not pattern.search(path.read_text(encoding="utf-8")), f"hardcoded calibration literal in {path}"
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert 'id="svc-cal-paste"' in html and 'id="svc-cal-csv"' in html
    # Result fields must start empty, never with a computed-looking value.
    assert 'id="svc-cal-area" class="text-xl font-bold tabular-nums">-- cm²' in html


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_calibration_text_parser_in_node() -> None:
    script = """
    import { parseCalibrationText } from './frontend/js/calibration_input.js';
    const ok = parseCalibrationText('force,pressure\\n1,10\\n2;20\\n3 30\\n4\\t40\\n5, 50\\n# note\\n');
    const bad = (t) => { try { parseCalibrationText(t); return 'accepted'; } catch (e) { return e.message; } };
    console.log(JSON.stringify({
      n: ok.length, first: ok[0],
      few: bad('1,10\\n2,20'),
      narrow: bad('1,10\\n1.2,12\\n1.4,14\\n1.6,16\\n1.8,18'),
      junk: bad('a,b\\n1,2\\nx,y\\n3,4\\n5,6\\n7,8'),
      range: bad('1,10\\n2,20\\n3,30\\n4,40\\n50,50'),
    }));
    """
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["n"] == 5
    assert got["first"] == {"hx711_force_n": 1, "bmp180_gauge_hpa": 10}
    assert "at least 5" in got["few"]
    assert "force range" in got["narrow"]
    assert "not a valid reading" in got["junk"]
    assert "force must be" in got["range"]


# ---- Status chips follow live state -----------------------------------------------------------


def test_status_chips_are_bound_to_live_state_not_fixed_labels() -> None:
    strings = (FRONTEND / "js" / "strings.js").read_text(encoding="utf-8")
    for stale in ("badge:", "tag:", "STANDBY", "'HARDWARE'", "SAVED SESSIONS"):
        assert stale not in strings, f"static chip label left in strings.js: {stale}"
    html = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert 'id="header-connection-chip"' in html and 'id="header-trial-chip"' in html
    assert ">READY</span>" not in html
    assert "STANDBY" not in html
    status_js = (FRONTEND / "js" / "status.js").read_text(encoding="utf-8")
    assert "updateStatusChips" in status_js and "state.deviceInfo" in status_js and "state.measureState" in status_js
    measure_js = (FRONTEND / "js" / "views" / "measure.js").read_text(encoding="utf-8")
    device_js = (FRONTEND / "js" / "views" / "device.js").read_text(encoding="utf-8")
    assert "updateStatusChips();" in measure_js and "updateStatusChips();" in device_js


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_status_labels_in_node() -> None:
    script = """
    globalThis.document = { getElementById: () => null };
    const { connectionLabel, trialLabel } = await import('./frontend/js/status.js');
    console.log(JSON.stringify([
      connectionLabel(null),
      connectionLabel({ connected: false }),
      connectionLabel({ connected: true, mode: 'ble', demo_mode: false }),
      connectionLabel({ connected: true, mode: 'simulated', demo_mode: true }),
      trialLabel('holding'),
      trialLabel('result'),
    ]));
    """
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    labels = json.loads(out.stdout.strip().splitlines()[-1])
    assert labels[:4] == ["Not connected", "Not connected", "Sensor connected", "Demo sensor"]
    assert labels[4] == "Hold steady" and labels[5] == "Result ready"


# ---- Incomplete BLE transfers must never be evaluated -----------------------------------------


def _frames() -> list[dict]:
    return simulate_trial(SimScenario(true_tau_s=1.6, mst_tone=4, seed=991), QcrtConfig())["frames"]


class _Transport(BleGattTransport):
    def __init__(self, raw: dict) -> None:
        self._raw = raw

    def execute_trial(self, address: str, trial_id: int, cfg: QcrtConfig) -> dict:
        return self._raw


def _device(raw: dict) -> BleDevice:
    return BleDevice("AA:BB:CC:DD:EE:FF", transport=_Transport(raw))


def test_missing_frames_without_dump_are_rejected_not_evaluated() -> None:
    frames = _frames()
    stream = [encode_frame_packet(f, 7) for i, f in enumerate(frames) if i % 12 != 3]
    res = _device({"frame_packets": stream, "dump_chunks": []}).run_trial(7, QcrtConfig())
    assert res["status"] == "incomplete"
    assert res["message"] == IncompleteTransferError.USER_MESSAGE
    assert res["passed"] is False and res["t90_optical_s"] is None


def test_partial_dump_is_rejected_not_evaluated() -> None:
    frames = _frames()
    stream = [encode_frame_packet(f, 8) for i, f in enumerate(frames) if i % 12 != 3]
    dumps = encode_dump_chunks(8, frames)
    assert len(dumps) > 2
    res = _device({"frame_packets": stream, "dump_chunks": dumps[:-1]}).run_trial(8, QcrtConfig())
    assert res["status"] == "incomplete"
    assert res["message"] == IncompleteTransferError.USER_MESSAGE
    assert res["passed"] is False and res["t90_optical_s"] is None


def test_complete_stream_and_complete_dump_still_work() -> None:
    frames = _frames()
    full = [encode_frame_packet(f, 9) for f in frames]
    assert _device({"frame_packets": full, "dump_chunks": []}).run_trial(9, QcrtConfig())["crc_verified"] is True
    gappy = [encode_frame_packet(f, 10) for i, f in enumerate(frames) if i % 12 != 3]
    res = _device({"frame_packets": gappy, "dump_chunks": encode_dump_chunks(10, frames)}).run_trial(10, QcrtConfig())
    assert res["dropped_frames_recovered"] > 0


def test_empty_stream_is_rejected() -> None:
    res = _device({"frame_packets": [], "dump_chunks": []}).run_trial(11, QcrtConfig())
    assert res["status"] == "incomplete"
    assert res["passed"] is False and res["t90_optical_s"] is None
