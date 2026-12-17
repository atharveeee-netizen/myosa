"""UI Copy Lint (U-01): Fail on developer, benchmark, or competition copy inside frontend/."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT / "frontend"

BANNED_TOKENS = [
    "APSCON",
    "MYOSA Event",
    "Stitch",
    "benchmark",
    "500-Trial",
    "NFR-",
    "FR-",
    "Finding F",
    "OpenAPI",
    "CRC-16",
    "JSON",
    "ground truth",
    "breakout",
    "bootstrap",
    "moving_block",
    "STITCH_RUNNER",
    "Run 500",
]

TEXT_EXTS = {".html", ".js", ".css", ".svg"}


def _iter_frontend_text_files() -> list[Path]:
    files: list[Path] = []
    for p in sorted(FRONTEND_DIR.rglob("*")):
        if not p.is_file():
            continue
        if "dev" in p.relative_to(FRONTEND_DIR).parts:
            continue
        if p.suffix.lower() in TEXT_EXTS:
            files.append(p)
    return files


def _strip_js_builtin_json_api(text: str) -> str:
    """Allow technical JS/HTTP JSON serialization idioms without allowing 'JSON' in copy, comments, or HTML."""
    out = re.sub(r"\bJSON\.(?:stringify|parse)\b", "", text)
    out = re.sub(r"application/json", "", out, flags=re.IGNORECASE)
    out = re.sub(r"\bapiJson\b", "apiRequest", out)
    out = re.sub(r"\.json\s*\(", ".body(", out)
    return out


def test_frontend_contains_no_banned_copy_or_jargon() -> None:
    """U-01: Ensure user-facing frontend assets contain zero developer or competition jargon."""
    violations: list[str] = []
    for path in _iter_frontend_text_files():
        raw = path.read_text(encoding="utf-8", errors="ignore")
        cleaned = _strip_js_builtin_json_api(raw)
        rel = path.relative_to(ROOT).as_posix()
        for lineno, line in enumerate(cleaned.splitlines(), start=1):
            low = line.lower()
            for tok in BANNED_TOKENS:
                if tok.lower() in low:
                    violations.append(f"{rel}:{lineno}: found '{tok}' in {line.strip()[:100]}")
    assert not violations, "Banned UI copy detected:\n" + "\n".join(violations[:25])


def test_simulat_only_allowed_in_demo_banner() -> None:
    """U-01: 'Simulat*' is permitted exclusively inside the explicit demo mode banner."""
    violations: list[str] = []
    for path in _iter_frontend_text_files():
        raw = path.read_text(encoding="utf-8", errors="ignore")
        rel = path.relative_to(ROOT).as_posix()
        for lineno, line in enumerate(raw.splitlines(), start=1):
            if "simulat" not in line.lower():
                continue
            stripped = re.sub(r"demo mode:\s*simulated data", "", line, flags=re.IGNORECASE)
            if "simulat" in stripped.lower():
                violations.append(f"{rel}:{lineno}: unauthorized 'Simulat*' outside demo banner: {line.strip()[:100]}")
    assert not violations, "Unauthorized 'Simulat*' in frontend:\n" + "\n".join(violations[:25])


def test_no_hardcoded_measurement_or_calibration_values_in_frontend_js() -> None:
    """X-01: Fail if frontend/js contains hardcoded calibration numbers or fabricated sensor readings."""
    patterns = [
        re.compile(r"\bhx711_force_n\s*:\s*-?\d", re.IGNORECASE),
        re.compile(r"\bbmp180_gauge_hpa\s*:\s*-?\d", re.IGNORECASE),
        re.compile(r"\bforce_pressure_rows\s*:\s*\[\s*\{[^\]]*\d", re.IGNORECASE),
        re.compile(r"\bt90_optical_s\s*:\s*\d", re.IGNORECASE),
    ]
    violations: list[str] = []
    for path in _iter_frontend_text_files():
        if path.suffix.lower() != ".js":
            continue
        raw = path.read_text(encoding="utf-8", errors="ignore")
        rel = path.relative_to(ROOT).as_posix()
        for pat in patterns:
            for m in pat.finditer(raw):
                violations.append(f"{rel}: matched prohibited hardcoded literal `{m.group(0)}`")
    assert not violations, "Hardcoded calibration/measurement values found in frontend/js:\n" + "\n".join(violations)
