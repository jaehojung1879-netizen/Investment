"""The 2026-12-12 E/E-K experiment is a frozen research record, and no forward path fills at the analysis price."""
import hashlib
import json
from pathlib import Path

import pytest

from research.integrated_decision_tool_v1 import shadow_paths

HERE = Path(__file__).resolve().parents[1] / "research/integrated_decision_tool_v1"
FROZEN = HERE / "out-claude-20261212/FROZEN-20261212.json"


def test_frozen_files_are_byte_identical():
    rec = json.loads(FROZEN.read_text())
    assert rec["state"] == "FROZEN"
    for rel, digest in rec["publicFiles"].items():
        assert hashlib.sha256((HERE / rel).read_bytes()).hexdigest() == digest, rel


def test_every_public_record_pins_its_private_original():
    rec = json.loads(FROZEN.read_text())
    records = sorted(str(p.relative_to(HERE)) for p in (HERE / "analyses/2026-12-12").rglob("*.json"))
    assert records == sorted(rec["privateOriginals"])
    for rel, pin in rec["privateOriginals"].items():
        assert json.loads((HERE / rel).read_text())["packetRedaction"]["fullRecordSha256"] == pin["sha256"]


def _snap(kr_day, us_day):
    return {"closes": {"069500.KS": {"date": kr_day, "close": 80000.0}, "SPY": {"date": us_day, "close": 700.0}}}


def test_execution_never_fills_on_or_before_the_analysis_quote():
    quotes = {"KR": "2026-12-11", "US": "2026-12-11"}
    with pytest.raises(ValueError):
        shadow_paths.execution_marks(_snap("2026-12-11", "2026-12-14"), quotes, "2026-12-13T09:00:00+09:00")
    with pytest.raises(ValueError):  # a session before the decision became final is not executable either
        shadow_paths.execution_marks(_snap("2026-12-14", "2026-12-14"), quotes, "2026-12-15T09:00:00+09:00")
    fill = shadow_paths.execution_marks(_snap("2026-12-14", "2026-12-14"), quotes, "2026-12-13T09:00:00+09:00")
    assert fill == {"069500.KS": 80000.0, "SPY": 700.0}


def test_first_common_auction_rejects_later_session_and_after_cutoff_fill():
    quotes = {"KR": "2026-12-11", "US": "2026-12-11"}
    with pytest.raises(ValueError, match="first common session"):
        shadow_paths.execution_marks(_snap("2026-12-15", "2026-12-15"), quotes, "2026-12-13T12:00:00Z")
    # Seoul's same-day closing call has already begun, even though New York has not opened.
    at_korean_cutoff = "2026-12-14T15:20:00+09:00"
    with pytest.raises(ValueError, match="first common session"):
        shadow_paths.execution_marks(_snap("2026-12-14", "2026-12-14"), quotes, at_korean_cutoff)
    fill = shadow_paths.execution_marks(_snap("2026-12-15", "2026-12-15"), quotes, at_korean_cutoff)
    assert fill == {"069500.KS": 80000.0, "SPY": 700.0}
    with pytest.raises(ValueError, match="timezone-aware"):
        shadow_paths.execution_marks(_snap("2026-12-14", "2026-12-14"), quotes, "2026-12-13T12:00:00")
