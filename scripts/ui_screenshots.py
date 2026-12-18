#!/usr/bin/env python3
"""Capture 1280x800 and 768x1024 offline UI screenshots of every Measure state and top-level view in demo mode."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

from qcrt.gateway.app import create_app

MEASURE_STATES = [
    "no_device",
    "ready",
    "resting",
    "pressing",
    "holding",
    "releasing",
    "recording",
    "result",
    "rejected",
    "error",
]

VIEWPORTS: List[Tuple[int, int]] = [
    (1280, 800),
    (768, 1024),
]


# Linux containers and CI runners restrict Chrome's sandbox (for example Ubuntu 24.04 blocks
# unprivileged user namespaces), so headless Chrome exits unless the sandbox is disabled. This is
# only used to drive a throwaway browser against a local test server.
LINUX_BROWSER_FLAGS: list[str] = (
    ["--no-sandbox", "--disable-dev-shm-usage"] if sys.platform.startswith("linux") else []
)


def _find_browser() -> str:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("chromium-browser") or "",
        shutil.which("msedge") or "",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    raise RuntimeError("No Chromium/Edge/Chrome binary found for headless screenshots")


class MinimalCdpClient:
    """Zero-dependency RFC 6455 WebSocket client speaking Chrome DevTools Protocol."""

    def __init__(self, ws_url: str) -> None:
        assert ws_url.startswith("ws://")
        rest = ws_url[5:]
        host_port, path = rest.split("/", 1)
        host, port_s = host_port.split(":")
        self._sock = socket.create_connection((host, int(port_s)), timeout=15.0)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self._sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise RuntimeError("CDP WebSocket handshake closed")
            buf += chunk
        self._extra = buf.split(b"\r\n\r\n", 1)[1]
        self._msg_id = 0

    def close(self) -> None:
        try:
            self._sock.close()
        except Exception:
            pass

    def _recv_exact(self, n: int) -> bytes:
        out = bytearray()
        if self._extra:
            take = min(n, len(self._extra))
            out.extend(self._extra[:take])
            self._extra = self._extra[take:]
        while len(out) < n:
            chunk = self._sock.recv(n - len(out))
            if not chunk:
                raise RuntimeError("CDP connection closed")
            out.extend(chunk)
        return bytes(out)

    def _send_text(self, text: str) -> None:
        payload = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(length.to_bytes(2, "big"))
        else:
            header.append(0x80 | 127)
            header.extend(length.to_bytes(8, "big"))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def _recv_frame(self) -> Tuple[int, bytes]:
        b1, b2 = self._recv_exact(2)
        opcode = b1 & 0x0F
        masked = (b2 & 0x80) != 0
        length = b2 & 0x7F
        if length == 126:
            length = int.from_bytes(self._recv_exact(2), "big")
        elif length == 127:
            length = int.from_bytes(self._recv_exact(8), "big")
        mask = self._recv_exact(4) if masked else b""
        data = bytearray(self._recv_exact(length))
        if masked:
            for i in range(length):
                data[i] ^= mask[i % 4]
        return opcode, bytes(data)

    def _recv_message(self) -> str:
        chunks = []
        while True:
            b1, b2 = self._recv_exact(2)
            fin = (b1 & 0x80) != 0
            opcode = b1 & 0x0F
            length = b2 & 0x7F
            if length == 126:
                length = int.from_bytes(self._recv_exact(2), "big")
            elif length == 127:
                length = int.from_bytes(self._recv_exact(8), "big")
            data = self._recv_exact(length)
            if opcode == 0x8:
                raise RuntimeError("CDP closed")
            if opcode == 0x9:
                # pong
                continue
            chunks.append(data)
            if fin:
                return b"".join(chunks).decode("utf-8")

    def call(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self._msg_id += 1
        target_id = self._msg_id
        self._send_text(json.dumps({"id": target_id, "method": method, "params": params or {}}))
        while True:
            raw = self._recv_message()
            msg = json.loads(raw)
            if msg.get("id") == target_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP error {method}: {msg['error']}")
                return msg.get("result", {})


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def generate_screenshots(out_dir: Optional[Path] = None) -> List[Path]:
    out_path = out_dir or (ROOT / "docs" / "screens")
    out_path.mkdir(parents=True, exist_ok=True)
    saved: List[Path] = []

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        tmp = Path(tmpdir)
        db_file = tmp / "screens.sqlite3"
        app = create_app(db_file, demo_mode=True, service_mode=True)

        port = _free_port()
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        server = uvicorn.Server(config)
        t = threading.Thread(target=server.run, daemon=True)
        t.start()

        base_url = f"http://127.0.0.1:{port}"
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"{base_url}/api/v1/health", timeout=1.0) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.1)

        # Pre-seed a realistic demo session with 1 accepted & 1 rejected trial via REST API
        def _post_json(path: str, body: dict) -> dict:
            req = urllib.request.Request(
                f"{base_url}{path}",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                return json.loads(resp.read().decode("utf-8"))

        sess = _post_json(
            "/api/v1/sessions",
            {
                "subject_code": "P-042",
                "source_type": "simulated",
                "consent_verified": True,
                "hand": "left",
                "finger": "index",
                "notes": "Baseline tabletop session",
            },
        )
        sid = sess["session_id"]
        good_trial = _post_json(
            "/api/v1/trials/run",
            {"session_id": sid, "scenario": "nominal", "true_tau_s": 1.6, "seed": 401},
        )
        bad_trial = _post_json(
            "/api/v1/trials/run",
            {"session_id": sid, "scenario": "fault-g1", "true_tau_s": 1.6, "fault": "G1", "seed": 402},
        )

        # Verify minimal SHA digest presence isn't broken (just keeps hashlib imported if needed)
        _ = hashlib.sha256

        cdp_port = _free_port()
        user_data_dir = tmp / "browser_profile"
        browser_exe = _find_browser()
        proc = subprocess.Popen(
            [
                browser_exe,
                "--headless=new",
                "--disable-gpu",
                f"--remote-debugging-port={cdp_port}",
                f"--user-data-dir={user_data_dir}",
                "--no-first-run",
                *LINUX_BROWSER_FLAGS,
                "--no-default-browser-check",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            ws_url = None
            for _ in range(50):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=1.0) as r:
                        targets = json.loads(r.read().decode("utf-8"))
                        for tg in targets:
                            if tg.get("type") == "page" and tg.get("webSocketDebuggerUrl"):
                                ws_url = tg["webSocketDebuggerUrl"]
                                break
                    if ws_url:
                        break
                except Exception:
                    time.sleep(0.1)
            if not ws_url:
                raise RuntimeError("Could not attach CDP to headless browser")

            cdp = MinimalCdpClient(ws_url)
            try:
                cdp.call("Page.enable")
                cdp.call("Runtime.enable")
                cdp.call("Page.navigate", {"url": f"{base_url}/"})
                time.sleep(1.0)

                def _eval(js: str) -> None:
                    cdp.call("Runtime.evaluate", {"expression": js, "awaitPromise": True, "returnByValue": True})

                def _snap(name: str, w: int, h: int) -> None:
                    cdp.call(
                        "Emulation.setDeviceMetricsOverride",
                        {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": False},
                    )
                    time.sleep(0.15)
                    res = cdp.call("Page.captureScreenshot", {"format": "png"})
                    dest = out_path / f"{name}_{w}x{h}.png"
                    dest.write_bytes(base64.b64decode(res["data"]))
                    saved.append(dest)

                good_js = json.dumps(good_trial)
                bad_js = json.dumps(bad_trial)

                for w, h in VIEWPORTS:
                    for st_name in MEASURE_STATES:
                        if st_name == "result":
                            js = f"""
                            (async () => {{
                              const {{ switchView }} = await import('/js/main.js');
                              const {{ renderTrial }} = await import('/js/views/measure.js');
                              switchView('measure');
                              const frames = await fetch('/api/v1/trials/{good_trial["trial_id"]}/frames').then(r => r.json());
                              renderTrial({good_js}, frames);
                            }})();
                            """
                        elif st_name == "rejected":
                            js = f"""
                            (async () => {{
                              const {{ switchView }} = await import('/js/main.js');
                              const {{ renderTrial }} = await import('/js/views/measure.js');
                              switchView('measure');
                              const frames = await fetch('/api/v1/trials/{bad_trial["trial_id"]}/frames').then(r => r.json());
                              renderTrial({bad_js}, frames);
                            }})();
                            """
                        else:
                            press_map = {"resting": 2.0, "pressing": 34.0, "holding": 56.0, "releasing": 12.0, "recording": 1.0}
                            p_val = press_map.get(st_name, 0.0)
                            js = f"""
                            (async () => {{
                              const {{ switchView }} = await import('/js/main.js');
                              const {{ setMeasureState, renderGates }} = await import('/js/views/measure.js');
                              switchView('measure');
                              renderGates(null);
                              setMeasureState({json.dumps(st_name)});
                              document.getElementById('pressure-readout').textContent = '{p_val:.1f} hPa ({p_val * 0.071:.2f} N)';
                              document.getElementById('pressure-bar-fill').style.width = '{min(100.0, (p_val / 90.0) * 100.0):.1f}%';
                            }})();
                            """
                        _eval(js)
                        _snap(f"measure_{st_name}", w, h)

                    for view_name in ("records", "device", "help"):
                        _eval(f"(async () => {{ const {{ switchView }} = await import('/js/main.js'); switchView('{view_name}'); }})();")
                        time.sleep(0.2)
                        _snap(f"view_{view_name}", w, h)
            finally:
                cdp.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
            server.should_exit = True
            t.join(timeout=2.0)
            try:
                app.state.qcrt.storage.close()
            except Exception:
                pass
    return saved


def main() -> int:
    paths = generate_screenshots()
    print(f"Saved {len(paths)} screenshots in docs/screens/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
