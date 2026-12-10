import json
from pathlib import Path

from research.integrated_decision_tool_v1 import analyze, decide, discovery


def row(ticker, value, *, comparable=True, events=()):
    return {"ticker": ticker, "name": ticker, "region": "US", "eligible": True, "snapshot": "2026-12-07",
            "industry": "Industrials", "marketCap": 100, "events": events,
            "metrics": {"earningsYield": {"value": value, "basis": "SAME", "comparable": comparable}}}


def test_routes_keep_ties_and_denominator_and_can_surface_event_with_no_ratios():
    group = [row(t, v) for t, v in zip("ABCDE", [10, 10, 5, 3, 1], strict=True)]
    ill_defined = row("F", 80, comparable=False)
    dated = row("G", None, events=[{"route": "INDUSTRY_SUPPLY", "availableOn": "2026-12-08"}])
    discovery.build_snapshot(group + [ill_defined, dated])
    first = group[0]["metrics"]["earningsYield"]["market"]
    assert first == {"rank": 1, "n": 5, "percentile": 87.5, "tied": 2}
    assert ill_defined["discovery"] == {}
    assert [x["ticker"] for x in discovery.review_order(group + [dated], {"A"}, limit=2)] == ["B", "G"]


def test_event_cutoff_filters_future_and_unknown_id():
    e = {"ticker": "A", "route": "ECONOMIC_LINK", "availableOn": "2026-12-08",
         "source": "https://www.sec.gov/issuer", "observation": "direct agreement"}
    facts = discovery.admissible_events([e, {**e, "ticker": "B"}, {**e, "availableOn": "2026-12-10"}],
                                       "2026-12-09", {"A"})
    assert facts == {"A": [e]}


def test_same_fact_packet_through_both_arms(monkeypatch, tmp_path):
    sample = row("A", .20)
    signals = {"VALUE": {"triggers": [{"metric": "earningsYield", "percentile": 100, "scope": "industry", "n": 8}],
                         "events": [], "status": "REVIEW_SIGNAL"}}
    sample["discovery"] = signals
    snapshot = {"asOf": "2026-12-09", "schema": "independent-opportunity-snapshot-v4", "rows": [sample]}
    rows = decide.merge_opportunity_snapshot([], snapshot, "2026-12-09")
    assert rows[0]["groupMember"] is False and rows[0]["validLegs"] == []
    ctx = {"asOf": snapshot["asOf"], "rows": {"A": rows[0]}, "prices": {"closes": {"A": {"close": 50}}},
           "manifest": {"inputs": {"discoverySnapshot": "private.json"}, "output": str(tmp_path)},
           "discovery": discovery, "theses": {}}
    monkeypatch.setitem(analyze.ARM, "knowledge", True)
    treated = analyze.packet(ctx, "A")
    monkeypatch.setitem(analyze.ARM, "knowledge", False)
    plain = analyze.packet(ctx, "A")
    assert treated["commonFactsSha256"] == plain["commonFactsSha256"]
    assert treated["commonFacts"] == plain["commonFacts"]
    assert "research" not in plain
    assert any(x["id"] == "VALUE_PRICE_VS_CASH_EARNINGS_BOOK" for x in treated["research"]["evidence"])
    assert Path(analyze.run_record_dir(ctx)).parent == tmp_path
    assert json.dumps(treated, allow_nan=False)
