"""The PlatformIO project file must parse; a duplicate section breaks every firmware build."""

from __future__ import annotations

import configparser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIO_INI = ROOT / "firmware" / "platformio.ini"


def _load() -> configparser.ConfigParser:
    parser = configparser.ConfigParser(inline_comment_prefixes=("#", ";"), interpolation=None)
    parser.read(PIO_INI, encoding="utf-8")  # strict mode raises DuplicateSectionError on repeats
    return parser


def test_platformio_ini_parses_without_duplicate_sections() -> None:
    cfg = _load()
    for env in ("env:native", "env:esp32_myosa", "env:esp32_myosa_serial"):
        assert cfg.has_section(env), f"missing {env}"


def test_serial_env_extends_production_env_and_only_it_enables_frame_logging() -> None:
    cfg = _load()
    assert cfg.get("env:esp32_myosa_serial", "extends").strip() == "env:esp32_myosa"
    assert "QCRT_SERIAL_LOG" in cfg.get("env:esp32_myosa_serial", "build_flags")
    assert "QCRT_SERIAL_LOG" not in cfg.get("env:esp32_myosa", "build_flags")
    assert "QCRT_SERIAL_LOG" not in cfg.get("env:native", "build_flags")


def test_every_extends_target_exists() -> None:
    cfg = _load()
    for section in cfg.sections():
        if cfg.has_option(section, "extends"):
            target = cfg.get(section, "extends").strip()
            assert cfg.has_section(target), f"{section} extends unknown {target}"
