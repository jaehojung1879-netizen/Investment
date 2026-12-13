"""STEP 2 Q/G/K: both AI arms see the same disclosed facts and the quant model's own output; neither sees an earlier
Investment verdict; only the research cards (applicableKnowledge) separate K from G."""
import json
from pathlib import Path

import pytest

from research.integrated_decision_tool_v1 import analyze

HERE = Path(analyze.__file__).resolve().parent


def _ctx(tmp_path, settings, quant=None):
    ctx = {"referenceHoldings": {"US": [{"capital": 30000, "asOf": "2026-12-12", "lines": []}]},
           "referenceFunds": {"asOf": "2026-12-12", "funds": {}},
           "manifest": {"sharedReview": settings, "output": str(tmp_path), "inputs": {"discoverySnapshot": "s"}},
           "discovery": analyze._mod("qgk_test_discovery", HERE / "discovery.py")}
    if quant is not None:
        ctx["quantCandidates"] = quant
    return ctx


def _packet_stub(*a, **kw):
    unit = {"factId": "T:NC", "ticker": "T", "status": "VERIFIED", "value": 1.0, "unit": "USD bn",
            "availableOn": "2026-11-01", "source": "10-Q", "note": "Investment reading: cash is excess",
            "checkedBy": "Codex"}
    return {"industryMethod": "GENERIC", "assetType": "STOCK", "instructions": "",
            "commonFacts": {"commonFactUnits": [unit], "priorThesis": {"status": "SUPPORT"},
                            "verifiedAdditions": [{"fact": "x"}], "businessPeerIdeas": ["Y"],
                            "comparatorScenarios": [{"ticker": "SPY", "base": .08}],
                            "peers": [{"ticker": "P", "metrics": {}, "hasPriorAnalysis": True}],
                            "factChecks": [{"ticker": "T", "status": "VERIFIED", "value": "v", "note": "opinion"}]}}


def test_withheld_arms_share_facts_and_quant_output_and_differ_only_in_research(monkeypatch, tmp_path):
    settings = {"referenceCapital": {"US": 30000}, "comparisonMonths": 24, "budget": {"webFetchLimit": 0},
                "priorConclusions": "WITHHELD"}
    quant = {"T": {"status": "BOUNDARY_OUT", "rankInIndustry": 4, "model": "astra-step1-v2-W"}}
    ctx = _ctx(tmp_path, settings, quant)
    monkeypatch.setattr(analyze, "discovery_packet", _packet_stub)
    row = {"ticker": "T", "region": "US", "directBook": {"status": "SUPPORT", "level": "SUPPORT"},
           "discoveryFacts": {"discovery": {"MOMENTUM": {"pct": .9}}}}
    args = (ctx, row, {"status": "SUPPORT", "base": .2}, {"close": 100}, "GENERIC", ["SPY"], None, "")
    monkeypatch.setitem(analyze.ARM, "knowledge", True)
    k = analyze.shared_packet(*args)
    monkeypatch.setitem(analyze.ARM, "knowledge", False)
    g = analyze.shared_packet(*args)
    assert {key for key, v in k.items() if g[key] != v} == {"applicableKnowledge"}
    assert k["applicableKnowledge"] and not g["applicableKnowledge"]
    facts = g["commonFacts"]
    for key in ("priorThesis", "priorDecision", "verifiedAdditions", "businessPeerIdeas", "comparatorScenarios"):
        assert key not in facts
    assert "note" not in facts["commonFactUnits"][0] and "checkedBy" not in facts["commonFactUnits"][0]
    assert facts["commonFactUnits"][0]["value"] == 1.0
    assert "note" not in facts["factChecks"][0]
    assert facts["peers"] == [{"ticker": "P", "metrics": {}}]
    assert facts["quantModel"]["status"] == "BOUNDARY_OUT"
    assert g["priorConclusions"] == "WITHHELD"
    assert g["commonFactsSha256"] == ctx["discovery"].stamp(facts)
    ctx["quantCandidates"] = {}
    assert analyze.shared_packet(*args)["commonFacts"]["quantModel"] == {"status": "NOT_IN_QUANT_CANDIDATE_FILE"}


def test_default_shared_review_still_carries_the_prior_thesis(monkeypatch, tmp_path):
    settings = {"referenceCapital": {"US": 30000}, "comparisonMonths": 24, "budget": {"webFetchLimit": 0}}
    ctx = _ctx(tmp_path, settings)
    monkeypatch.setattr(analyze, "discovery_packet", _packet_stub)
    monkeypatch.setitem(analyze.ARM, "knowledge", False)
    row = {"ticker": "T", "region": "US", "discoveryFacts": {"discovery": {}}}
    p = analyze.shared_packet(ctx, row, {"status": "SUPPORT"}, {"close": 100}, "GENERIC", ["SPY"], None, "")
    assert p["commonFacts"]["priorThesis"] == {"status": "SUPPORT"} and "quantModel" not in p["commonFacts"]


def test_quant_candidates_are_taken_as_handed_over(tmp_path):
    path = tmp_path / "q.json"
    doc = {"asOf": "2026-12-12", "model": "astra-step1-v2-W", "candidates": [
        {"ticker": "A", "status": "SELECTED", "activeWeight": .01, "industry": "Banks"},
        {"ticker": "B", "status": "NOT_SELECTED", "reason": "rank 7 of 9"}]}
    path.write_text(json.dumps(doc))
    q = analyze.load_quant_candidates(path, "2026-12-13")
    assert q["A"] == {"status": "SELECTED", "industry": "Banks", "activeWeight": .01, "model": "astra-step1-v2-W"}
    with pytest.raises(ValueError, match="later than"):
        analyze.load_quant_candidates(path, "2026-12-11")
    doc["candidates"].append({"ticker": "A", "status": "SELECTED"})
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="duplicate"):
        analyze.load_quant_candidates(path, "2026-12-13")
    doc["candidates"] = [{"ticker": "C", "status": "BUY"}]
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="unknown quant status"):
        analyze.load_quant_candidates(path, "2026-12-13")
