"""The hardware docs must match the code and point at files that exist."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import check_confirmations as cc  # noqa: E402

HANDOFF = (ROOT / "docs" / "HARDWARE_HANDOFF.md").read_text(encoding="utf-8")
FLASHING = (ROOT / "docs" / "FLASHING.md").read_text(encoding="utf-8")


def test_wiring_table_matches_pins_header() -> None:
    pins = cc.read_pins()
    for const, label in (("PIN_I2C_SDA", "SDA = GPIO"), ("PIN_I2C_SCL", "SCL = GPIO")):
        assert f"{label} {pins[const]}" in HANDOFF, const
    assert f"GPIO {pins['PIN_BTN']} to GND" in HANDOFF
    assert f"GPIO {pins['PIN_LED_EN']} to the gate" in HANDOFF
    for const in ("I2C_ADDR_APDS9960", "I2C_ADDR_BMP180", "I2C_ADDR_MPU6050", "I2C_ADDR_SSD1306"):
        assert f"0x{pins[const]:02x}".lower() in HANDOFF.lower(), const


def test_docs_state_the_safety_rules_and_do_not_claim_verification() -> None:
    for text in (HANDOFF, FLASHING):
        assert "Not for use on people" in text or "Not for use on people" in text.replace("not for use", "Not for use")
    assert "power bank only" in HANDOFF.lower()
    assert "5 V rail" in HANDOFF and "never from the 3.3 V" in HANDOFF
    assert "has been verified" not in HANDOFF.lower().replace("nothing about the real hardware has been verified", "")


def test_every_script_and_doc_path_mentioned_exists() -> None:
    for text in (HANDOFF, FLASHING):
        for rel in set(re.findall(r"`((?:scripts|docs|hardware|firmware)/[A-Za-z0-9_./-]+)`", text)):
            if rel.endswith("/") or "<" in rel or rel.endswith("hardware_logs/"):
                continue
            if rel in ("firmware/release/", "docs/HARDWARE_HANDOFF.md"):
                continue
            assert (ROOT / rel).exists() or rel.startswith("firmware/release"), f"{rel} does not exist"
    for rel in re.findall(r"\(((?:FLASHING|HARDWARE_HANDOFF)\.md)\)", HANDOFF + FLASHING):
        assert (ROOT / "docs" / rel).is_file()
    for script in re.findall(r"python (scripts/[a-z_]+\.py)", HANDOFF + FLASHING):
        assert (ROOT / script).is_file(), script
