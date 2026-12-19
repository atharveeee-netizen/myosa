"""hardware/confirmations.yaml must agree with pins.hpp, and nothing may claim to be verified without evidence."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import check_confirmations as cc  # noqa: E402


def _data() -> dict:
    return yaml.safe_load((ROOT / "hardware" / "confirmations.yaml").read_text(encoding="utf-8"))


def test_committed_file_is_consistent_with_the_code() -> None:
    assert cc.check(_data(), cc.read_pins()) == []


def test_every_pin_and_address_constant_is_listed() -> None:
    listed = {i["code_const"] for i in _data()["items"] if "code_const" in i}
    required = {"PIN_I2C_SDA", "PIN_I2C_SCL", "PIN_BTN", "PIN_LED_EN", "I2C_ADDR_APDS9960", "I2C_ADDR_BMP180",
                "I2C_ADDR_MPU6050", "I2C_ADDR_SSD1306"}
    assert required <= listed


def test_nothing_is_claimed_verified_without_evidence() -> None:
    for item in _data()["items"]:
        if item["status"] == "CONFIRMED":
            assert item["observed_value"] is not None or item.get("observed_text")
            assert item["confirmed_by"] and item["date"]


def test_check_catches_drift_and_missing_evidence() -> None:
    pins = {"PIN_BTN": 4}
    base = {"id": "pin_btn", "what": "x", "code_const": "PIN_BTN", "expected_value": 4,
            "status": "UNVERIFIED", "observed_value": None, "confirmed_by": None, "date": None}
    assert cc.check({"items": [base]}, pins) == []
    assert any("expected 5" in p for p in cc.check({"items": [{**base, "expected_value": 5}]}, pins))
    assert any("needs confirmed_by" in p for p in cc.check(
        {"items": [{**base, "status": "CONFIRMED", "observed_value": 4}]}, pins))
    ok = {**base, "status": "CONFIRMED", "observed_value": 4, "confirmed_by": "A. Tester", "date": "2026-12-20"}
    assert cc.check({"items": [ok]}, pins) == []
    assert any("observed 7" in p for p in cc.check({"items": [{**ok, "observed_value": 7}]}, pins))
    assert any("Update pins.hpp" in p for p in cc.check({"items": [{**ok, "status": "CORRECTED"}]}, pins))
    assert any("status must be" in p for p in cc.check({"items": [{**base, "status": "OK"}]}, pins))
    assert any("not found" in p for p in cc.check({"items": [{**base, "code_const": "NOPE"}]}, pins))

    text_item = {"id": "bench", "what": "x", "expected_text": "ok", "status": "CONFIRMED",
                 "observed_value": None, "observed_text": "nacks=0", "confirmed_by": "A. Tester", "date": "2026-12-20"}
    assert cc.check({"items": [text_item]}, pins) == []
    assert any("observed_text" in p for p in cc.check({"items": [{**text_item, "observed_text": None}]}, pins))
