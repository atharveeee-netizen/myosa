"""U-02: Verify clean ES-module frontend architecture and static asset routing."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

import pytest
from fastapi.testclient import TestClient
from qcrt.gateway.app import create_app

REQUIRED_FILES = [
    "frontend/index.html",
    "frontend/css/app.css",
    "frontend/js/api.js",
    "frontend/js/state.js",
    "frontend/js/strings.js",
    "frontend/js/main.js",
    "frontend/js/views/measure.js",
    "frontend/js/views/records.js",
    "frontend/js/views/device.js",
    "frontend/js/views/help.js",
]


def test_frontend_module_layout_and_no_inline_script() -> None:
    """U-02: Frontend follows ES module structure with no inline application scripts."""
    for rel in REQUIRED_FILES:
        path = ROOT / rel
        assert path.exists(), f"Missing required module file: {rel}"

    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert '<link rel="stylesheet" href="/css/app.css">' in index_html
    assert '<script type="module" src="/js/main.js"></script>' in index_html
    assert "/assets/fonts/fonts.css" in index_html
    assert "http://" not in index_html and "https://" not in index_html
    assert "<script>\n" not in index_html and "<script>" not in index_html

    for js_file in (ROOT / "frontend" / "js").rglob("*.js"):
        txt = js_file.read_text(encoding="utf-8")
        assert ".innerHTML" not in txt, f"Disallowed .innerHTML in {js_file}"


def test_frontend_module_http_routes(tmp_path: Path) -> None:
    """U-02: Gateway serves /css/* and /js/* modules locally offline."""
    app = create_app(tmp_path / "u02.sqlite3")
    client = TestClient(app)

    for url in (
        "/",
        "/css/app.css",
        "/js/main.js",
        "/js/api.js",
        "/js/state.js",
        "/js/strings.js",
        "/js/views/measure.js",
        "/js/views/records.js",
        "/js/views/device.js",
        "/js/views/help.js",
    ):
        res = client.get(url)
        assert res.status_code == 200, f"GET {url} returned {res.status_code}"


def test_design_tokens_and_ui_doc() -> None:
    """U-03: Clinical CSS variables, base components, accessibility rules, and docs/UI.md."""
    css = (ROOT / "frontend" / "css" / "app.css").read_text(encoding="utf-8")
    for token in (
        "--bg:",
        "--surface:",
        "--surface-muted:",
        "--border:",
        "--text:",
        "--text-muted:",
        "--accent:",
        "--status-ok:",
        "--status-warn:",
        "--status-err:",
        "--font-sans:",
        "--font-mono:",
    ):
        assert token in css, f"Missing CSS token {token}"

    for selector in (
        ".btn",
        ".card",
        ".status-chip",
        ".banner",
        ".gauge",
        ".chart-frame",
        ".toast",
        ".disclosure",
        ".data-table",
        ".result-value",
        ":focus-visible",
    ):
        assert selector in css, f"Missing component selector {selector}"

    assert "min-height: 44px" in css
    assert "64px" in css
    assert "tabular-nums" in css
    assert (ROOT / "docs" / "UI.md").exists(), "Missing docs/UI.md"


def test_navigation_and_no_equations() -> None:
    """U-04: App navigation is strictly Measure, Records, Device, Help with no equations or competition script."""
    import re

    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    data_views = re.findall(r'data-view="([^"]+)"', index_html)
    assert data_views == ["measure", "records", "device", "help"], f"Unexpected nav views: {data_views}"
    for label in ("Measure", "Records", "Device", "Help"):
        assert label in index_html, f"Missing nav tab label {label}"
    for removed in (
        "view-analysis",
        "view-calibration",
        "view-how-it-works",
        "Core Signal Processing Equations",
        "Live Demonstration Script",
        "Bland–Altman",
        "Channel &amp; Crossed-Polarizer Ablation",
    ):
        assert removed not in index_html, f"Legacy UI content still present: {removed}"
    assert not (ROOT / "frontend" / "js" / "views" / "legacy.js").exists()
    assert (ROOT / "docs" / "competition" / "TABLETOP_AND_EQUATIONS.md").exists()


def test_u08_measure_states_quality_messages_and_result_card() -> None:
    """U-08: Measure screen has all 10 states, exact plain-language gate messages, Details disclosure, and Start/Cancel/Repeat."""
    strings_js = (ROOT / "frontend" / "js" / "strings.js").read_text(encoding="utf-8")
    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    measure_js = (ROOT / "frontend" / "js" / "views" / "measure.js").read_text(encoding="utf-8")

    expected_gates = [
        "The press was outside the target zone. Press until the bar is in the green zone.",
        "The press was not held long enough. Keep steady pressure until prompted.",
        "The release was not clean. Lift the finger straight up in one motion.",
        "The hand moved or the device was not level. Rest the hand and keep still.",
        "The sensor baseline check failed. Close the hood fully and block stray light.",
        "The signal was too bright. Check the hood and finger placement.",
        "The colour change was too small to measure. Check placement and warm the hand.",
        "The recovery curve did not fit well. Please repeat the measurement.",
    ]
    for msg in expected_gates:
        assert msg in strings_js, f"Missing exact G1-G8 message: {msg}"

    for st in ("no_device", "ready", "resting", "pressing", "holding", "releasing", "recording", "result", "rejected", "error"):
        assert st in strings_js or st in measure_js, f"Missing Measure state handler: {st}"

    for snippet in (
        "Refill time",
        "Likely range",
        "Quality",
        "Details",
        'id="run-trial-btn"',
        'id="cancel-trial-btn"',
        'id="repeat-trial-btn"',
        'id="result-disclaimer"',
        'id="rejected-panel"',
        'id="hold-countdown"',
    ):
        assert snippet in index_html, f"Missing Measure UI element: {snippet}"

    assert "ENABLE_G9" in strings_js or "g9Enabled" in measure_js


def test_u09_subject_panel_and_no_hardcoded_subject() -> None:
    """U-09: Validated Subject panel present with zero hardcoded subject or session strings."""
    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    for el_id in (
        'id="subject-id-input"',
        'id="subject-hand-select"',
        'id="subject-finger-select"',
        'id="subject-note-input"',
        'id="subject-consent-checkbox"',
    ):
        assert el_id in index_html, f"Missing Subject panel control: {el_id}"

    for js_file in (ROOT / "frontend" / "js").rglob("*.js"):
        txt = js_file.read_text(encoding="utf-8")
        assert "SUBJECT_01" not in txt, f"Hardcoded subject found in {js_file}"
        assert "Active trial session" not in txt, f"Hardcoded session note found in {js_file}"


def test_u10_records_table_filters_drawer_and_exports() -> None:
    """U-10: Records uses clinical columns, date/quality filters, detail drawer, CSV + Advanced Parquet, zero gate/CRC KPIs."""
    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    for col in ("Time", "Subject", "Hand / Finger", "Refill time", "Range", "Quality"):
        assert f">{col}<" in index_html, f"Missing Records column header: {col}"
    assert 'id="records-date-filter"' in index_html
    assert 'id="record-detail-drawer"' in index_html
    assert 'id="record-drawer-svg"' in index_html
    assert ">Advanced<" in index_html
    assert 'id="export-parquet-btn"' in index_html
    assert 'id="export-history-csv-btn"' in index_html
    for removed_kpi in ("hist-crc-rate", "hist-pass-rate", "Frame Integrity", "Accepted Quality Rate"):
        assert removed_kpi not in index_html, f"Removed KPI card still present: {removed_kpi}"


def test_u11_device_scan_select_connect_and_slim_footer() -> None:
    """U-11: Device view supports scan, select, connect/disconnect, status chip, fw version, last seen; slim footer."""
    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    device_js = (ROOT / "frontend" / "js" / "views" / "device.js").read_text(encoding="utf-8")

    for el_id in (
        'id="device-scan-btn"',
        'id="device-select"',
        'id="device-connect-btn"',
        'id="device-disconnect-btn"',
        'id="device-status-chip"',
        'id="device-fw-version"',
        'id="device-last-seen"',
    ):
        assert el_id in index_html, f"Missing Device UI element: {el_id}"

    assert "/api/v1/device/scan" in device_js
    assert "/api/v1/device/connect" in device_js
    assert "/api/v1/device/disconnect" in device_js

    footer_chunk = index_html[index_html.index("<footer") :]
    assert 'id="gateway-status-label"' in footer_chunk
    assert 'id="footer-disclaimer"' in footer_chunk
    assert "36 Hz" not in footer_chunk
    assert "cfg:" not in footer_chunk


def test_u12_plain_errors_empty_states_and_auto_reconnect() -> None:
    """U-12: Plain-language errors, empty states, no raw HTTP codes, and automatic BLE/WS reconnect."""
    strings_js = (ROOT / "frontend" / "js" / "strings.js").read_text(encoding="utf-8")
    api_js = (ROOT / "frontend" / "js" / "api.js").read_text(encoding="utf-8")
    main_js = (ROOT / "frontend" / "js" / "main.js").read_text(encoding="utf-8")
    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")

    for msg in (
        "Bluetooth is turned off or unavailable.",
        "Connection to the sensor was lost.",
        "The measurement timed out before finishing.",
        "Nothing recorded yet",
    ):
        assert (msg in strings_js) or (msg in index_html), f"Missing plain-language state/error: {msg}"

    assert "friendlyError" in api_js
    assert "attemptAutoReconnect" in main_js
    for js_file in (ROOT / "frontend" / "js").rglob("*.js"):
        txt = js_file.read_text(encoding="utf-8")
        assert "res.status" not in txt or "friendlyError" in txt
        assert "HTTP $" not in txt
        assert "Request error (" not in txt


def test_u13_docs_and_screenshot_script() -> None:
    """U-13: User guide, Windows/RPi deployment docs, screenshot script, and docs/screens captures exist."""
    assert (ROOT / "docs" / "USER_GUIDE.md").exists()
    assert (ROOT / "docs" / "DEPLOYMENT.md").exists()
    deploy_doc = (ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8")
    assert "Windows" in deploy_doc and "Raspberry Pi" in deploy_doc
    user_doc = (ROOT / "docs" / "USER_GUIDE.md").read_text(encoding="utf-8")
    assert "Non-diagnostic perfusion indicator" in user_doc
    assert "Clean" in user_doc or "clean" in user_doc
    assert (ROOT / "scripts" / "ui_screenshots.py").exists()

    screens_dir = ROOT / "docs" / "screens"
    assert screens_dir.exists()
    for vp in ("1280x800", "768x1024"):
        for st in (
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
        ):
            assert (screens_dir / f"measure_{st}_{vp}.png").exists(), f"Missing screenshot measure_{st}_{vp}.png"


def test_x01_service_calibration_validation_and_persistence(tmp_path: Path) -> None:
    """X-01: Service calibration requires >=5 real points across 1-6 N, saves operator/device/timestamp, and UI starts at --."""
    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    for el_id in (
        'id="svc-cal-operator"',
        'id="svc-cal-device"',
        'id="svc-cal-force-input"',
        'id="svc-cal-pressure-input"',
        'id="svc-cal-add-row-btn"',
        'id="svc-cal-paste"',
        'id="svc-cal-csv"',
        'id="svc-cal-rows-tbody"',
        'id="svc-cal-saved-meta"',
    ):
        assert el_id in index_html, f"Missing service calibration input/output element: {el_id}"

    assert ">-- cm²<" in index_html or "-- cm" in index_html
    assert ">-- hPa<" in index_html

    app = create_app(tmp_path / "x01.sqlite3", service_mode=True)
    client = TestClient(app)

    # Fewer than 5 rows rejected cleanly
    bad_few = client.post(
        "/api/v1/tools/calibrate",
        json={
            "operator_id": "OP-01",
            "device_id": "MYOSA-01",
            "force_pressure_rows": [
                {"hx711_force_n": 1.0, "bmp180_gauge_hpa": 14.1},
                {"hx711_force_n": 3.0, "bmp180_gauge_hpa": 42.3},
                {"hx711_force_n": 5.0, "bmp180_gauge_hpa": 70.5},
            ],
        },
    )
    assert bad_few.status_code == 400

    # Valid 5+ points across 1-6 N saves calibration with timestamp, operator, device ID
    ok = client.post(
        "/api/v1/tools/calibrate",
        json={
            "operator_id": "OP-01",
            "device_id": "MYOSA-01",
            "force_pressure_rows": [
                {"hx711_force_n": 1.0, "bmp180_gauge_hpa": 14.1},
                {"hx711_force_n": 2.0, "bmp180_gauge_hpa": 28.2},
                {"hx711_force_n": 3.5, "bmp180_gauge_hpa": 49.3},
                {"hx711_force_n": 4.5, "bmp180_gauge_hpa": 63.4},
                {"hx711_force_n": 6.0, "bmp180_gauge_hpa": 84.5},
            ],
        },
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["operator_id"] == "OP-01"
    assert body["device_id"] == "MYOSA-01"
    assert body["timestamp"]
    assert body["calibration_id"] >= 1
    assert abs(body["effective_piston_area_cm2"] - 7.1) < 0.05

    listed = client.get("/api/v1/tools/calibrations")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["operator_id"] == "OP-01"


def test_x02_live_status_chips_all_states(tmp_path: Path) -> None:
    """X-02: Remove static VIEW_META badges/tags; bind header chips to connection, trial, and demo-only mode."""
    import json
    import subprocess
    import threading
    import time
    import urllib.request

    strings_js = (ROOT / "frontend" / "js" / "strings.js").read_text(encoding="utf-8")
    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    main_js = (ROOT / "frontend" / "js" / "main.js").read_text(encoding="utf-8")

    for removed in ("STANDBY", "SAVED SESSIONS", "PSEUDONYMISED", "OPERATOR INFO", "badge:", "tag:"):
        assert removed not in strings_js, f"Static badge/tag string `{removed}` still in strings.js"
    assert "STANDBY" not in index_html

    for el_id in ('id="header-connection-chip"', 'id="header-trial-chip"', 'id="header-mode-chip"'):
        assert el_id in index_html, f"Missing live header chip: {el_id}"

    for conn_label in ("Not connected", "Connecting", "Connected", "Lost"):
        assert f"'{conn_label}'" in strings_js, f"Missing connection chip state `{conn_label}` in strings.js"

    for trial_label in ("Ready", "Resting", "Pressing", "Holding", "Releasing", "Recording", "Calculating", "Result", "Failed"):
        assert f"'{trial_label}'" in strings_js, f"Missing trial chip state `{trial_label}` in strings.js"

    assert "'Demo'" in strings_js
    assert "VIEW_META[target].badge" not in main_js

    # Live DOM verification via headless Chromium/Edge when present
    sys.path.insert(0, str(ROOT / "scripts"))
    from ui_screenshots import LINUX_BROWSER_FLAGS, MinimalCdpClient, _find_browser, _free_port  # type: ignore
    try:
        browser_exe = _find_browser()
    except RuntimeError:
        pytest.skip("no Chromium, Chrome or Edge available for browser checks")

    import uvicorn
    app = create_app(tmp_path / "x02_demo.sqlite3", demo_mode=True)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            with urllib.request.urlopen(f"{base_url}/api/v1/health", timeout=1.0) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.1)

    cdp_port = _free_port()
    proc = subprocess.Popen(
        [
            browser_exe,
            "--headless=new",
            "--disable-gpu",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={tmp_path / 'prof'}",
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
                    for tg in json.loads(r.read().decode("utf-8")):
                        if tg.get("type") == "page" and tg.get("webSocketDebuggerUrl"):
                            ws_url = tg["webSocketDebuggerUrl"]
                            break
                if ws_url:
                    break
            except Exception:
                time.sleep(0.1)
        if not ws_url:
            proc.terminate()
            proc.wait()
            pytest.skip("browser started but CDP connection failed")
        cdp = MinimalCdpClient(ws_url)
        try:
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call("Page.navigate", {"url": f"{base_url}/"})
            time.sleep(0.6)

            def _eval_val(js: str):
                res = cdp.call("Runtime.evaluate", {"expression": js, "awaitPromise": True, "returnByValue": True})
                return res.get("result", {}).get("value")

            # Mode chip shows "Demo" in demo mode and header never shows "Hardware"
            mode_info = _eval_val("""
                (() => {
                  const m = document.getElementById('header-mode-chip');
                  const hdr = document.querySelector('header.app-header').textContent;
                  return { visible: !m.hidden, text: document.getElementById('header-mode-text').textContent, hdr };
                })()
            """)
            assert mode_info["visible"] is True
            assert mode_info["text"] == "Demo"
            assert "Hardware" not in mode_info["hdr"]

            # Test every connection state
            for key, expected in [
                ("not_connected", "Not connected"),
                ("connecting", "Connecting"),
                ("connected", "Connected"),
                ("lost", "Lost"),
            ]:
                got = _eval_val(f"""
                    (async () => {{
                      const {{ setConnectionChip }} = await import('/js/state.js');
                      setConnectionChip({json.dumps(key)});
                      return document.getElementById('header-connection-text').textContent;
                    }})()
                """)
                assert got == expected

            # Test every trial state
            for key, expected in [
                ("ready", "Ready"),
                ("resting", "Resting"),
                ("pressing", "Pressing"),
                ("holding", "Holding"),
                ("releasing", "Releasing"),
                ("recording", "Recording"),
                ("analysing", "Calculating"),
                ("result", "Result"),
                ("rejected", "Failed"),
            ]:
                got = _eval_val(f"""
                    (async () => {{
                      const {{ setMeasureState }} = await import('/js/views/measure.js');
                      setMeasureState({json.dumps(key)});
                      return document.getElementById('header-trial-text').textContent;
                    }})()
                """)
                assert got == expected

            # In non-demo hardware mode, Demo mode chip stays hidden
            mode_off = _eval_val("""
                (async () => {
                  const { setModeChip } = await import('/js/state.js');
                  setModeChip(false);
                  return document.getElementById('header-mode-chip').hidden;
                })()
            """)
            assert mode_off is True
        finally:
            cdp.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except Exception:
            proc.kill()
        server.should_exit = True
        th.join(timeout=2)
        app.state.qcrt.storage.close()


def test_x03_compact_viewport_6step_guide_and_subject_collapse(tmp_path: Path) -> None:
    """X-03: 6-step guide, 1-line collapsed Subject Setup with Edit, and above-fold fit at 1280x800 & 768x1024."""
    import json
    import re
    import subprocess
    import threading
    import time
    import urllib.request

    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    steps = re.findall(r'class="fsm-step[^"]*"[^>]*><span[^>]*>([^<]+)</span>', index_html)
    assert steps == ["Rest", "Press", "Hold", "Release", "Recording", "Result"], f"Unexpected step guide: {steps}"
    assert 'id="subject-collapsed-bar"' in index_html
    assert 'id="subject-summary-text"' in index_html
    assert 'id="subject-edit-btn"' in index_html

    sys.path.insert(0, str(ROOT / "scripts"))
    from ui_screenshots import LINUX_BROWSER_FLAGS, MinimalCdpClient, _find_browser, _free_port  # type: ignore
    try:
        browser_exe = _find_browser()
    except RuntimeError:
        pytest.skip("no Chromium, Chrome or Edge available for browser checks")

    import uvicorn
    app = create_app(tmp_path / "x03_demo.sqlite3", demo_mode=True)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            with urllib.request.urlopen(f"{base_url}/api/v1/health", timeout=1.0) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.1)

    cdp_port = _free_port()
    proc = subprocess.Popen(
        [
            browser_exe,
            "--headless=new",
            "--disable-gpu",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={tmp_path / 'prof'}",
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
                    for tg in json.loads(r.read().decode("utf-8")):
                        if tg.get("type") == "page" and tg.get("webSocketDebuggerUrl"):
                            ws_url = tg["webSocketDebuggerUrl"]
                            break
                if ws_url:
                    break
            except Exception:
                time.sleep(0.1)
        if not ws_url:
            proc.terminate()
            proc.wait()
            pytest.skip("browser started but CDP connection failed")
        cdp = MinimalCdpClient(ws_url)
        try:
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call("Page.navigate", {"url": f"{base_url}/"})
            time.sleep(0.6)

            def _eval_val(js: str):
                res = cdp.call("Runtime.evaluate", {"expression": js, "awaitPromise": True, "returnByValue": True})
                return res.get("result", {}).get("value")

            for w, h in ((1280, 800), (768, 1024)):
                cdp.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": False})
                time.sleep(0.15)
                check = _eval_val("""
                    (async () => {
                      const { setMeasureState, renderTrial } = await import('/js/views/measure.js');
                      document.getElementById('subject-id-input').value = 'P-901';
                      document.getElementById('subject-hand-select').value = 'right';
                      document.getElementById('subject-finger-select').value = 'middle';
                      setMeasureState('holding');
                      const collapsed = !document.getElementById('subject-collapsed-bar').hidden
                        && document.getElementById('subject-fields-wrap').hidden;
                      const summaryText = document.getElementById('subject-summary-text').textContent;
                      const boxes = {
                        innerH: window.innerHeight,
                        gaugeBottom: document.getElementById('pressure-gauge').getBoundingClientRect().bottom,
                        countdownBottom: document.getElementById('hold-countdown').getBoundingClientRect().bottom,
                        hintBottom: document.getElementById('measure-state-hint').getBoundingClientRect().bottom,
                        stepsBottom: document.getElementById('fsm-steps').getBoundingClientRect().bottom,
                        resultBottom: document.getElementById('result-card').getBoundingClientRect().bottom,
                      };
                      // Clicking Edit after result re-expands Subject Setup
                      renderTrial({
                        trial_id: 1, passed: true, quality_label: 'Good', failed_gate_mask: 0,
                        t90_optical_s: 3.12, fit_ci_low_s: 2.95, fit_ci_high_s: 3.30,
                        primary_channel: 'C', config_hash: '0x12345678', ci_method: 'moving_block',
                        mandatory_disclaimer: 'Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.',
                        channels: { C: { t90_optical_s: 3.12, ci_block_low_s: 2.95, ci_block_high_s: 3.3, r2: 0.98 } }
                      }, []);
                      const resultFit = document.getElementById('result-card').getBoundingClientRect().bottom <= window.innerHeight;
                      document.getElementById('subject-edit-btn').click();
                      const reopened = !document.getElementById('subject-fields-wrap').hidden;
                      return { collapsed, summaryText, boxes, resultFit, reopened };
                    })()
                """)
                assert check["collapsed"] is True, check
                assert "P-901" in check["summaryText"]
                assert check["reopened"] is True
                assert check["resultFit"] is True, f"Result card overflows {w}x{h}: {check}"
                b = check["boxes"]
                for k in ("gaugeBottom", "countdownBottom", "hintBottom", "stepsBottom", "resultBottom"):
                    assert b[k] <= b["innerH"], f"{k}={b[k]} exceeds viewport {w}x{h} height {b['innerH']}"
        finally:
            cdp.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except Exception:
            proc.kill()
        server.should_exit = True
        th.join(timeout=2)
        app.state.qcrt.storage.close()


def test_x05_needs_review_warning_displays_both_sources(tmp_path: Path) -> None:
    """X-05: UI displays explicit 'Needs review' warning showing both sensor and app values on mismatch."""
    import json
    import subprocess
    import threading
    import time
    import urllib.request

    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    measure_js = (ROOT / "frontend" / "js" / "views" / "measure.js").read_text(encoding="utf-8")
    records_js = (ROOT / "frontend" / "js" / "views" / "records.js").read_text(encoding="utf-8")
    assert 'id="review-warning-panel"' in index_html
    assert 'id="review-warning-details"' in index_html
    assert 'id="record-drawer-review"' in index_html
    assert "needs review" in measure_js
    assert "needs review" in records_js

    sys.path.insert(0, str(ROOT / "scripts"))
    from ui_screenshots import LINUX_BROWSER_FLAGS, MinimalCdpClient, _find_browser, _free_port  # type: ignore

    try:
        browser_exe = _find_browser()
    except RuntimeError:
        pytest.skip("no Chromium, Chrome or Edge available for browser checks")

    import uvicorn
    app = create_app(tmp_path / "x05_ui.sqlite3", demo_mode=True)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            with urllib.request.urlopen(f"{base_url}/api/v1/health", timeout=1.0) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.1)

    cdp_port = _free_port()
    proc = subprocess.Popen(
        [
            browser_exe,
            "--headless=new",
            "--disable-gpu",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={tmp_path / 'prof'}",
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
                    for tg in json.loads(r.read().decode("utf-8")):
                        if tg.get("type") == "page" and tg.get("webSocketDebuggerUrl"):
                            ws_url = tg["webSocketDebuggerUrl"]
                            break
                if ws_url:
                    break
            except Exception:
                time.sleep(0.1)
        if not ws_url:
            proc.terminate()
            proc.wait()
            pytest.skip("browser started but CDP connection failed")
        cdp = MinimalCdpClient(ws_url)
        try:
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call("Page.navigate", {"url": f"{base_url}/"})
            time.sleep(0.6)
            res = cdp.call(
                "Runtime.evaluate",
                {
                    "expression": """
                    (async () => {
                      const { renderTrial } = await import('/js/views/measure.js');
                      renderTrial({
                        trial_id: 2, passed: true, quality_label: 'Good', failed_gate_mask: 0,
                        t90_optical_s: 3.12, fit_ci_low_s: 2.95, fit_ci_high_s: 3.30,
                        primary_channel: 'C', config_hash: '0x12345678', ci_method: 'moving_block',
                        device_host_agree: false,
                        review_status: 'needs review',
                        device_host_diff: {
                          mismatches: ['t90_optical_s'],
                          device_t90_optical_s: 3.80,
                          host_t90_optical_s: 3.12
                        },
                        mandatory_disclaimer: 'Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.',
                        channels: { C: { t90_optical_s: 3.12, ci_block_low_s: 2.95, ci_block_high_s: 3.3, r2: 0.98 } }
                      }, []);
                      const shown = !document.getElementById('review-warning-panel').hidden;
                      const detail = document.getElementById('review-warning-details').textContent;
                      const badge = document.getElementById('verdict-text').textContent;
                      renderTrial({
                        trial_id: 3, passed: true, quality_label: 'Good', failed_gate_mask: 0,
                        t90_optical_s: 3.12, fit_ci_low_s: 2.95, fit_ci_high_s: 3.30,
                        primary_channel: 'C', config_hash: '0x12345678', ci_method: 'moving_block',
                        device_host_agree: true,
                        review_status: 'ok',
                        mandatory_disclaimer: 'Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.',
                        channels: { C: { t90_optical_s: 3.12, ci_block_low_s: 2.95, ci_block_high_s: 3.3, r2: 0.98 } }
                      }, []);
                      const hiddenOnAgree = document.getElementById('review-warning-panel').hidden;
                      return { shown, detail, badge, hiddenOnAgree };
                    })()
                    """,
                    "awaitPromise": True,
                    "returnByValue": True,
                },
            ).get("result", {}).get("value")
            assert res["shown"] is True
            assert "3.80 s" in res["detail"] and "3.12 s" in res["detail"]
            assert "Needs review" in res["badge"]
            assert res["hiddenOnAgree"] is True
        finally:
            cdp.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except Exception:
            proc.kill()
        server.should_exit = True
        th.join(timeout=2)
        app.state.qcrt.storage.close()


def test_x07_settings_summary_normal_vs_service_and_session_lock(tmp_path: Path) -> None:
    """X-07: Normal mode shows read-only plain summary; --service unlocks editing unless session has trials."""
    import json
    import subprocess
    import threading
    import time
    import urllib.request

    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'id="device-settings-summary"' in index_html
    assert 'id="device-settings-edit"' in index_html
    assert 'id="settings-lock-notice"' in index_html
    assert 'id="cfg-history-tbody"' in index_html
    assert 'id="new-session-btn"' in index_html

    sys.path.insert(0, str(ROOT / "scripts"))
    from ui_screenshots import LINUX_BROWSER_FLAGS, MinimalCdpClient, _find_browser, _free_port  # type: ignore

    try:
        browser_exe = _find_browser()
    except RuntimeError:
        pytest.skip("no Chromium, Chrome or Edge available for browser checks")

    import uvicorn

    for mode_idx, svc_flag in enumerate((False, True)):
        app = create_app(tmp_path / f"x07_ui_{mode_idx}.sqlite3", demo_mode=True, service_mode=svc_flag)
        port = _free_port()
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        th = threading.Thread(target=server.run, daemon=True)
        th.start()
        base_url = f"http://127.0.0.1:{port}"
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"{base_url}/api/v1/health", timeout=1.0) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.1)

        cdp_port = _free_port()
        proc = subprocess.Popen(
            [
                browser_exe,
                "--headless=new",
                "--disable-gpu",
                f"--remote-debugging-port={cdp_port}",
                f"--user-data-dir={tmp_path / f'prof_{mode_idx}'}",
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
                        for tg in json.loads(r.read().decode("utf-8")):
                            if tg.get("type") == "page" and tg.get("webSocketDebuggerUrl"):
                                ws_url = tg["webSocketDebuggerUrl"]
                                break
                    if ws_url:
                        break
                except Exception:
                    time.sleep(0.1)
            if not ws_url:
                proc.terminate()
                proc.wait()
                pytest.skip("browser started but CDP connection failed")
            cdp = MinimalCdpClient(ws_url)
            try:
                cdp.call("Page.enable")
                cdp.call("Runtime.enable")
                cdp.call("Page.navigate", {"url": f"{base_url}/"})
                ready = False
                for _ in range(40):
                    state_chk = cdp.call(
                        "Runtime.evaluate",
                        {
                            "expression": """(() => {
                              const modeChip = document.getElementById('header-mode-chip');
                              const sum = document.getElementById('device-settings-summary');
                              return Boolean(
                                modeChip && !modeChip.hidden &&
                                sum && sum.textContent && sum.textContent.includes('Hold')
                              );
                            })()""",
                            "returnByValue": True,
                        },
                    ).get("result", {}).get("value")
                    if state_chk:
                        ready = True
                        break
                    time.sleep(0.1)
                assert ready, "initGateway() did not finish syncing settings visibility in time"
                out = cdp.call(
                    "Runtime.evaluate",
                    {
                        "expression": """
                        (async () => {
                          const editWrap = document.getElementById('device-settings-edit');
                          const summaryVisible = !document.getElementById('device-settings-summary').hidden;
                          const editHidden = editWrap.hidden;
                          let lockedAfterTrial = null;
                          if (!editHidden) {
                            const { renderTrial } = await import('/js/views/measure.js');
                            renderTrial({
                              trial_id: 1, passed: true, quality_label: 'Good', failed_gate_mask: 0,
                              t90_optical_s: 3.1, fit_ci_low_s: 2.9, fit_ci_high_s: 3.3,
                              primary_channel: 'C', config_hash: '0x12345678', ci_method: 'moving_block',
                              mandatory_disclaimer: 'Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. Does not replace clinical judgment.',
                              channels: { C: { t90_optical_s: 3.1, ci_block_low_s: 2.9, ci_block_high_s: 3.3, r2: 0.98 } }
                            }, []);
                            lockedAfterTrial = document.getElementById('save-cfg-btn').disabled && !document.getElementById('settings-lock-notice').hidden;
                          }
                          return { summaryVisible, editHidden, lockedAfterTrial };
                        })()
                        """,
                        "awaitPromise": True,
                        "returnByValue": True,
                    },
                ).get("result", {}).get("value")
                assert out["summaryVisible"] is True
                if svc_flag:
                    assert out["editHidden"] is False
                    assert out["lockedAfterTrial"] is True
                else:
                    assert out["editHidden"] is True
            finally:
                cdp.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except Exception:
                proc.kill()
            server.should_exit = True
            th.join(timeout=2)
            app.state.qcrt.storage.close()


def test_pilot_site_details_and_records_session_summary() -> None:
    """Pilot checklist optional site metadata and H-06 session summary card are wired in the UI."""
    index_html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    api_js = (ROOT / "frontend" / "js" / "api.js").read_text(encoding="utf-8")
    records_js = (ROOT / "frontend" / "js" / "views" / "records.js").read_text(encoding="utf-8")
    for el_id in (
        'id="subject-operator-input"',
        'id="subject-hood-input"',
        'id="subject-lux-input"',
        'id="subject-mst-select"',
        'id="records-session-summary"',
        'id="records-summary-counts"',
    ):
        assert el_id in index_html, f"Missing UI element: {el_id}"
    assert "operator_id" in api_js and "hood_id" in api_js and "ambient_light_lux" in api_js and "mst_tone" in api_js
    assert "/summary" in records_js and "renderSessionSummary" in records_js





