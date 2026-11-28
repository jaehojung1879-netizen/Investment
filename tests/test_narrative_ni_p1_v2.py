"""NI-P1 v2 packet: byte continuity and offline rules. No model call, no forecast."""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from research.narrative_intelligence import ni_p1_v2 as ni

PACKET = Path(ni.HERE) / "ni-p1-v2-packet.json"


@pytest.fixture(scope="module")
def frozen():
    return ni.load_frozen()


def test_v1_wire_bytes_reproduced_from_preserved_inputs(frozen):
    assert ni.v1_hashes(frozen) == ni.V1_HASHES


def test_preserved_inputs_refuse_mutation(tmp_path):
    raw = ni.FROZEN_INPUTS.read_bytes()
    bad = tmp_path / "frozen.json"
    bad.write_bytes(raw.replace(b"2.2", b"2.3", 1))
    with pytest.raises(ValueError, match="FROZEN_INPUTS_CHANGED"):
        ni.load_frozen(bad)


def test_arms_differ_only_in_qualitative_slot(frozen):
    assert ni.arm_difference(frozen) == ["qualitative_evidence"]
    assert ni.payload(frozen, "A")["qualitative_evidence"] == []
    assert len(ni.payload(frozen, "B")["qualitative_evidence"]) == 4
    assert len(frozen["common"]["numeric_facts"]) == 12


def test_v2_replaces_only_provider_fields(frozen):
    body = ni.v2_request(frozen, "A")
    assert body["model"] == "gpt-6.2-astra"
    assert body["instructions"] == frozen["system_instruction"]
    assert body["input"][0]["content"] == ni.user_content(frozen, "A")
    for removed in ("temperature", "top_p", "n", "messages", "response_format", "tools"):
        assert removed not in body
    assert body["store"] is False and body["reasoning"] == {"effort": "max"}


def test_packet_hashes_match_builder_and_status_is_hold(frozen):
    packet = json.loads(PACKET.read_text(encoding="utf-8"))
    assert packet["status"] == "HOLD" and packet["runnable"] is False
    assert packet["model_calls"] == 0 and packet["actual_predictions_registered"] == 0
    assert packet["wire_sha256"]["v2"] == ni.v2_hashes(frozen)
    assert packet["wire_sha256"]["v1_preserved"] == ni.V1_HASHES
    assert packet["provider"]["model_id"] == ni.V2_MODEL_ID


def test_builder_has_no_network_or_provider_client():
    source = Path(ni.__file__).read_text(encoding="utf-8")
    for token in ("import requests", "urllib", "http.client", "import socket", "import openai", "subprocess"):
        assert token not in source


@pytest.mark.parametrize("text,status", [
    ('{"gdp_saar_pct":1.9,"p_negative_headline":0.2,"abstention_reason":null}', "VALID"),
    ('{"gdp_saar_pct":null,"p_negative_headline":null,"abstention_reason":"INSUFFICIENT_EVIDENCE"}', "ABSTAIN"),
    ('{"gdp_saar_pct":1.9,"p_negative_headline":null,"abstention_reason":"INSUFFICIENT_EVIDENCE"}', "ABSTAIN"),
    ('{"gdp_saar_pct":1.9,"p_negative_headline":1.2,"abstention_reason":null}', "INVALID"),
    ('{"gdp_saar_pct":true,"p_negative_headline":0.2,"abstention_reason":null}', "INVALID"),
    ('{"gdp_saar_pct":1.9,"p_negative_headline":0.2,"abstention_reason":"INSUFFICIENT_EVIDENCE"}', "INVALID"),
    ('{"gdp_saar_pct":1.9,"p_negative_headline":0.2}', "INVALID"),
    ('{"gdp_saar_pct":NaN,"p_negative_headline":0.2,"abstention_reason":null}', "INVALID"),
    ("not json", "INVALID"),
])
def test_output_validator(text, status):
    assert ni.validate_output(text)["status"] == status


def test_resolution_rules():
    assert ni.headline_negative("-0.1") and not ni.headline_negative("-0.0")
    assert not ni.headline_negative("0.0")
    result = ni.losses(2.2, 0.209, "1.5")
    assert result["abs_error"] == Decimal("0.7") and result["brier"] == Decimal("0.209") ** 2
    assert ni.losses(2.2, 0.209, None)["status"] == "UNRESOLVED_NO_IMPUTATION"


def test_order_is_derived_from_t0_digest_only():
    assert ni.first_order("0" + "f" * 63) == "A"
    assert ni.first_order("F" + "0" * 63) == "B"
