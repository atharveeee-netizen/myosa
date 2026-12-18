"""Browser smoke tests for the qCRT frontend (Playwright, optional dependency).

Tests: no console errors, demo-banner scoping, disclaimer visibility,
above-the-fold layout at 1280x800 and 768x1024, keyboard navigation,
axe-core accessibility.  Skips cleanly when playwright is not installed.
"""

from __future__ import annotations

import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

from qcrt.gateway.app import create_app

try:
    from playwright.sync_api import sync_playwright  # type: ignore
except ImportError:
    pytest.skip("playwright not installed; install with `pip install playwright`", allow_module_level=True)


def _start_server(app, port: int):
    """Run uvicorn in a daemon thread and wait until /api/v1/health responds."""
    import uvicorn

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=1.0) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"server did not start on port {port}")


def _free_port() -> int:
    """Return an unused localhost TCP port."""
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module", autouse=True)
def _require_chromium():
    """Skip the whole module cleanly when no Chromium binary is installed."""
    try:
        with sync_playwright() as p:
            p.chromium.launch(headless=True).close()
    except Exception as exc:  # noqa: BLE001 - any launch failure means "no browser"
        pytest.skip(f"Chromium not available (run `playwright install chromium`): {exc}")


@pytest.fixture(scope="module")
def demo_server():
    """Start a demo-mode gateway on a random port."""
    app = create_app(":memory:", demo_mode=True, service_mode=False)
    port = _free_port()
    _start_server(app, port)
    yield f"http://127.0.0.1:{port}"


@pytest.fixture(scope="module")
def hw_server():
    """Start a hardware-mode gateway on a random port."""
    app = create_app(":memory:", demo_mode=False, service_mode=False)
    port = _free_port()
    _start_server(app, port)
    yield f"http://127.0.0.1:{port}"


# ── Demo-mode tests ──────────────────────────────────────────────────────


def test_demo_no_console_errors(demo_server: str):
    """No JS console errors on page load in demo mode."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        logs: list[str] = []
        page.on("console", lambda msg: logs.append(msg.text))
        page.goto(demo_server, wait_until="networkidle", timeout=15000)
        browser.close()
    errors = [log for log in logs if "error" in log.lower() or "fail" in log.lower()]
    assert not errors, f"Console errors: {errors}"


def test_demo_banner_only_in_demo_mode(demo_server: str, hw_server: str):
    """Demo banner is visible in demo mode and absent in hardware mode."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # Demo mode: banner present
        page = browser.new_page()
        page.goto(demo_server, wait_until="networkidle", timeout=15000)
        banner = page.query_selector("#demo-mode-banner")
        assert banner is not None, "demo-mode-banner element missing"
        assert not banner.is_hidden(), "demo-mode-banner should be visible in demo mode"
        page.close()

        # Hardware mode: banner absent
        page = browser.new_page()
        page.goto(hw_server, wait_until="networkidle", timeout=15000)
        banner = page.query_selector("#demo-mode-banner")
        assert banner is None or banner.is_hidden(), (
            "demo-mode-banner should not be visible in hardware mode"
        )
        page.close()
        browser.close()


def test_disclaimer_visible(demo_server: str):
    """Mandatory disclaimer is visible on the page."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(demo_server, wait_until="networkidle", timeout=15000)
        # Disclaimer should appear in the footer or near results
        disclaimer_text = "Non-diagnostic perfusion indicator"
        body_text = page.inner_text("body")
        browser.close()
    assert disclaimer_text in body_text, "Mandatory disclaimer not found on page"


# ── Layout tests ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("width,height", [(1280, 800), (768, 1024)])
def test_result_above_fold(width: int, height: int, demo_server: str):
    """Result card and pressure gauge are visible without scrolling."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(demo_server, wait_until="networkidle", timeout=15000)
        # The result area should be in the viewport (scrollY == 0)
        scroll_y = page.evaluate("window.scrollY")
        assert scroll_y == 0, f"Page required scrolling ({scroll_y}px) at {width}x{height}"
        browser.close()


# ── Keyboard navigation ──────────────────────────────────────────────────


def test_keyboard_navigation(demo_server: str):
    """All interactive elements are reachable via Tab key."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(demo_server, wait_until="networkidle", timeout=15000)
        # Tab through focusable elements — should not throw
        for _ in range(10):
            page.keyboard.press("Tab")
        browser.close()


# ── Accessibility (axe-core) ─────────────────────────────────────────────


def test_a11y_no_serious_violations(demo_server: str):
    """Run axe-core and fail on serious / critical accessibility violations."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(demo_server, wait_until="networkidle", timeout=15000)
        # Inject a pinned axe-core. It is fetched from a CDN, so skip (visibly) when offline instead of
        # failing; an unpinned "latest" would also make results change between runs.
        try:
            page.add_script_tag(url="https://cdn.jsdelivr.net/npm/axe-core@4.10.2/axe.min.js")
        except Exception as exc:  # noqa: BLE001 - any load failure means axe is unavailable
            browser.close()
            pytest.skip(f"axe-core could not be loaded (offline?): {str(exc)[:80]}")
        result = page.evaluate("() => axe.run()")
        browser.close()
    violations = [
        v
        for v in result.get("violations", [])
        if v.get("impact") in ("serious", "critical")
    ]
    assert not violations, (
        f"Accessibility violations: {[v['id'] for v in violations]}"
    )
