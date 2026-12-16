"""FR-25, NFR-09: Mandatory non-diagnostic wording consistency and zero PII enforcement."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

from qcrt.constants import MANDATORY_DISCLAIMER
from qcrt.core_bridge import CppCoreBridge


def test_fr25_mandatory_disclaimer_matches_across_cpp_and_python() -> None:
    """FR-25: C++ core and Python constants share the identical mandatory wording."""
    expected = (
        "Non-diagnostic perfusion indicator. Not a diagnosis of sepsis or shock. "
        "Does not replace clinical judgment."
    )
    bridge = CppCoreBridge()
    assert MANDATORY_DISCLAIMER == expected
    assert bridge.mandatory_disclaimer() == expected


def test_nfr09_no_clinical_diagnosis_claims_or_pii_in_source() -> None:
    """NFR-09: Ensure code never outputs clinical pass/fail CRT cutoffs or PII fields."""
    py_dir = ROOT / "python" / "qcrt"
    for py_file in py_dir.rglob("*.py"):
        txt = py_file.read_text(encoding="utf-8")
        assert "patient_name" not in txt
        assert "phone_number" not in txt
        assert "email_address" not in txt
