"""U-02: Verify clean ES-module frontend architecture and static asset routing."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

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
