"""P7-18: the closed pilot, executed as a test so it cannot silently rot.

The scenario lives in ``scripts/p7_pilot.py`` because it also writes the evidence file the
Gate 7 report quotes. Running it from pytest keeps the claim honest: if the two-device
isolation breaks, the suite fails.

Scope note: both device identities run on this one machine. They use different key pairs,
pairing codes and WebSocket sessions, so the protocol isolation is real; two physical PCs
were not available and the report says so.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import p7_pilot  # noqa: E402

pytestmark = pytest.mark.skipif(
    not (ROOT / ".venv" / "Scripts" / "python.exe").exists(), reason="the control plane needs the project venv"
)


def test_two_devices_and_the_console_work_together():
    report = p7_pilot.run()
    assert report.get("error") is None, report.get("error")
    assert report["ok"] is True, report["checks"]
    checks = report["checks"]
    assert checks["twoDevicesPaired"] is True
    assert checks["eachDeviceSeesOnlyItsOwnOffer"] is True, "one device must not see another device's offer"
    assert checks["credentialsRedactedBeforeStorage"] is True
    assert checks["plaintextNotOnDisk"] is True
    evidence = json.loads((ROOT / "evidence" / "p7_pilot.json").read_text(encoding="utf-8"))
    assert evidence["numbers"]["devices"] == 2
    assert any("single machine" in note for note in evidence["notes"])
