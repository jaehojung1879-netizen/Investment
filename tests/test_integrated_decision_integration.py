"""Integration rules of the 2026-12-11 unified decision path: one facts ledger linked by condition id, new facts
send a name back for re-judgment, the full population is required, public outputs carry no snapshot values."""
import json
from pathlib import Path

import pytest

from research.integrated_decision_tool_v1 import allocate, analyze, compare, decide, shadow_paths

HERE = Path(decide.__file__).resolve().parent


def _thesis(conds, types, as_of="2026-12-10", ticker="X.KS"):
    return {"ticker": ticker, "status": "CONDITIONAL", "asOf": as_of, "conditions": conds, "conditionTypes": types}


def _facts(units, settles):
    return {"facts": {f["factId"]: f for f in units}, "settles": {s["conditionId"]: s for s in settles}, "checks": {}}


def test_linked_facts_settle_a_condition_by_id_not_wording():
    th = _thesis(["순현금과 주식 수를 원문으로 확인", "FY 결산 배당 확인", "1Q 계약가"],
                 ["FACT_VERIFICATION", "FACT_VERIFICATION", "FUTURE_EVENT"])
    c0, c1 = (decide.condition_id("X.KS", t) for t in th["conditions"][:2])
    facts = _facts([{"factId": "X:NC", "ticker": "X.KS", "status": "VERIFIED", "checkedOn": "2026-12-11"},
                    {"factId": "X:SH", "ticker": "X.KS", "status": "UNVERIFIED", "checkedOn": None}],
                   [{"conditionId": c0, "factIds": ["X:NC"]}, {"conditionId": c1, "factIds": [], "resolution": "RECLASSIFIED_FUTURE"}])
    st = decide.condition_states(th, facts)
    assert [s["state"] for s in st] == ["SETTLED", "RECLASSIFIED_FUTURE", "FUTURE_EVENT"]
    facts["settles"][c0]["factIds"] = ["X:NC", "X:SH"]
    assert decide.condition_states(th, facts)[0]["state"] == "PARTIAL"
    facts["facts"]["X:SH"]["status"] = "CONTRADICTED"
    assert decide.condition_states(th, facts)[0]["state"] == "CONTRADICTED"


def test_allocation_reads_the_same_ledger(monkeypatch):
    th = _thesis(["순현금 확인", "결산 배당"], ["FACT_VERIFICATION", "FACT_VERIFICATION"])
    c0, c1 = (decide.condition_id("X.KS", t) for t in th["conditions"])
    led = _facts([{"factId": "X:NC", "ticker": "X.KS", "status": "VERIFIED", "checkedOn": "2026-12-09"}],
                 [{"conditionId": c0, "factIds": ["X:NC"]}, {"conditionId": c1, "factIds": [], "resolution": "RECLASSIFIED_FUTURE"}])
    monkeypatch.setattr(decide, "FACTS", led)
    monkeypatch.setattr(allocate.DECIDE, "FACTS", led)
    types = [t for t, _, _ in allocate.open_conditions(th)]
    assert types == [None, "FUTURE_EVENT"]
    # every public fact verified and the rest priced as future events: half-size tier, no longer blocked
    assert allocate.sizing_tier(th, {"directBook": {"level": 2}}) == "CONDITIONAL_FUTURE_EVENTS_ONLY"


def test_a_fact_checked_after_the_thesis_sends_the_name_back_not_to_a_buy(monkeypatch):
    th = {**_thesis([], []), "status": "SUPPORT", "evidenceSufficiency": "SUFFICIENT", "falsifiers": []}
    led = _facts([{"factId": "X:NC", "ticker": "X.KS", "status": "VERIFIED", "checkedOn": "2026-12-11"}], [])
    monkeypatch.setattr(decide, "FACTS", led)
    monkeypatch.setattr(decide, "EXTENDED", {"on": True})
    policy = json.loads((HERE / "policy-v3.json").read_text())
    rec = {"ticker": "X.KS", "name": "X", "region": "KR", "groupMember": False, "groupWeight": 0.0, "legs": [],
           "validLegs": [], "invalidLegs": [], "mom121": None, "cluster": None}
    row = decide.decide_row(rec, th, policy, set(), set(), "2026-12-10")
    assert row["directBook"]["factsAfterThesis"] == ["X:NC"]
    assert row["directBook"]["action"] == "REVIEW_BEFORE_BUY" and row["directBook"]["reviewRequired"]
    th["asOf"] = "2026-12-11"
    row = decide.decide_row(dict(rec), th, policy, set(), set(), "2026-12-11")
    assert not row["directBook"]["factsAfterThesis"] and not row["directBook"]["reviewRequired"]


def test_shared_review_never_falls_back_to_a_partial_roster(tmp_path):
    m = json.loads((HERE / "manifest-integrated-20261211.json").read_text())
    m["inputs"]["discoverySnapshot"] = "../outputs/does-not-exist/snapshot.json"
    p = tmp_path / "m.json"
    p.write_text(json.dumps(m))
    with pytest.raises(SystemExit, match="FULL_POPULATION_INPUT_MISSING"):
        decide.run(p)


def test_public_view_drops_snapshot_values():
    out = {"rows": [{"ticker": "A", "discoveryFacts": {"eligible": True, "metrics": {"earningsYield": {"value": 0.1}},
                                                       "discovery": {"VALUE": {"status": "REVIEW_SIGNAL",
                                                                               "triggers": [{"percentile": 90}]}}}}],
           "selectionLedger": {"US": {"rows": [{"ticker": "A", "routes": [{"route": "VALUE", "status": "REVIEW_SIGNAL",
                                                                              "triggers": [{"percentile": 90}]}]}]}},
           "reviewQueue": {"US": [{"ticker": "A", "name": "A", "metrics": {"x": 1}}]}}
    po = json.dumps(decide.public_view(out))
    assert "percentile" not in po and "earningsYield" not in po and '"x"' not in po
    assert '"VALUE": "REVIEW_SIGNAL"' in po


def test_look_through_reports_the_remainder_the_etf_needs():
    grid = [{"name": n, "horizonMonths": 12, "impliedTotalReturn": r} for n, r in (("bear", -0.1), ("base", 0.1), ("bull", 0.3))]
    th = {"A": {"name": "A", "scenarioGrid": [dict(g, impliedTotalReturn=0.5) for g in grid]},
          "E": {"name": "E", "scenarioGrid": grid}}
    funds = {"funds": {"E": {"issuerWeights": {"A": 0.5}, "holdingsDate": "2026-12-01"}}}
    es = compare.summary("E", th["E"], None, {})
    lt = compare.look_through("E", es, th, {}, {}, funds)
    # 0.5 x 50% + 0.5 x r = 10%  ->  r = -30%, below the ETF's own bear case
    assert lt["impliedRemainderAnnual"] == pytest.approx(-0.3) and lt["consistent"] is False


def test_valuation_flag_catches_net_debt_after_an_equity_multiple():
    grid = {"base": {"metric": "조정 EPS", "netCashPerShare": -9.0}, "bear": {"metric": "EV/EBITDA", "netCashPerShare": -9.0}}
    flags = compare.valuation_flags(grid)
    assert len(flags) == 1 and flags[0].startswith("base:")


def test_ev_bridge_keeps_senior_claim_and_eps_multiples_remove_duplicate_adjustments():
    grid = {"base": {"metricValue": 10.0, "multiple": 20.0, "netCashPerShare": -30.0, "impliedPrice": 170.0}}
    adjusted, revisions = compare.equity_values({"ticker": "X"}, grid, "COMMON_EPS_PE")
    ev, _ = compare.equity_values({"ticker": "X"}, grid, "EV_PER_SHARE_TO_COMMON")
    assert adjusted["base"]["impliedPrice"] == 200 and revisions[0]["original"] == 170
    assert ev["base"]["impliedPrice"] == 170 and grid["base"]["netCashPerShare"] == -30
    with pytest.raises(ValueError, match="arithmetic mismatch"):
        compare.equity_values({"ticker": "X"}, {"base": {**grid["base"], "impliedPrice": 80}}, "COMMON_EPS_PE")


def test_same_day_fact_change_requeues_only_affected_thesis():
    fact = {"factId": "X:NC", "ticker": "X.KS", "status": "VERIFIED", "value": 10,
            "checkedOn": "2026-12-10", "availableOn": "2026-12-10"}
    th = {**_thesis([], []), "reviewedFactDigests": {"X:NC": decide.fact_digest(fact)}}
    assert decide.facts_after_thesis(th, _facts([fact], [])) == []
    assert decide.facts_after_thesis(th, _facts([{**fact, "value": 8}], [])) == ["X:NC"]
    assert decide.facts_after_thesis(th, _facts([{**fact, "ticker": "Y.KS", "value": 8}], [])) == []


def test_prospective_tape_keeps_unmatured_horizons_and_refuses_unequal_arms():
    arm = {"built": True}
    shadow = {"asOf": "2026-12-10", "capital": {"KR": 100},
              "paths": {"KR": {"A_MARKET_ETF": arm, "E_INTEGRATED": arm,
                                "D_GENERAL_AI": {**arm, "evidence": "ARCHIVED_REPRICED"}}}}
    def row(value):
        return {"grossNav": value, "preTaxNav": value, "netNav": value, "turnover": 0, "analysisCost": 0}

    left = {"date": "2027-01-01", "homeFx": 1, "regime": "FLAT",
            "arms": {"A_MARKET_ETF": row(100), "E_INTEGRATED": row(100)}}
    right = {**left, "date": "2027-07-01", "regime": "UP",
             "arms": {"A_MARKET_ETF": row(105), "E_INTEGRATED": row(108)}}
    tape = {"schema": "shadow-accounting-tape-v1", "shadowAsOf": "2026-12-10", "state": "OWNER_ACTIVATED",
            "activatedOn": "2027-01-01", "sources": ["synthetic unit test"], "sessions": {"KR": [left, right]}}
    result = shadow_paths.evaluate_accounting_tape(shadow, tape)["results"]["KR"]["E_INTEGRATED"]
    assert result[6]["benchmarkReturnGap"] == pytest.approx(.03)
    assert result[48]["status"] == "NOT_MATURED"
    del right["arms"]["A_MARKET_ETF"]
    with pytest.raises(ValueError, match="Missing or ineligible arm"):
        shadow_paths.evaluate_accounting_tape(shadow, tape)


def test_triage_flags_are_arithmetic_warnings():
    df = {"metrics": {"earningsYield": {"value": 0.05}, "earningsChangeToCap": {"value": 0.09}},
          "accountingFacts": {"ni": 1.0}}
    assert analyze.triage_flags(df) == ["EARNINGS_CHANGE_EXCEEDS_LEVEL", "THIN_VALUE_DATA"]
    df["metrics"]["operatingCashYield"] = {"value": 0.04}
    assert analyze.triage_flags(df) == ["EARNINGS_CHANGE_EXCEEDS_LEVEL"]


def test_fractional_month_irr_and_kosdaq_settlement():
    from research.integrated_decision_tool_v1.codex_investment_policy import annual_irr
    from research.integrated_decision_tool_v1.codex_paired_review import net

    assert annual_irr([-100, 110], payment_months=[6]) == pytest.approx(.21)
    assert annual_irr([-100, 0, 133.1], payment_months=[12, 18]) == pytest.approx(.21)
    assert annual_irr([-100, 11, 108.9], payment_months=[6, 12]) == pytest.approx(.21)
    with pytest.raises(ValueError, match="strictly ordered"):
        annual_irr([-100, 1, 121], payment_months=[12, 12])
    inputs = (100, 110, [2.0], "2026-12-12")
    assert net("X.KQ", *inputs, payment_months=[6]) == net("X.KS", *inputs, payment_months=[6])
    assert net("X.KQ", *inputs, payment_months=[6]) != net("X", *inputs, payment_months=[6])
    assert analyze.to_thesis({"ticker": "X.KQ", "asOf": "2026-12-12", "priceRef": {"close": 100},
                              "changesVsPrior": [], "falsifiers": []}, "record")["market"] == "KR"


def test_distributions_use_explicit_dates_or_prorated_stub():
    case = {"cumulativeDistributionsPerShare": 3.0}
    assert compare.payment_schedule(case, 18) == ([12, 18], [2.0, 1.0])
    payout = [{"month": 6, "amount": 1.0}, {"month": 18, "amount": 2.0}]
    assert compare.payment_schedule({**case, "distributionSchedule": payout}, 18) == ([6, 18], [1.0, 2.0])
    with pytest.raises(ValueError, match="schedule"):
        compare.payment_schedule({**case, "distributionSchedule": payout}, 12)


def test_native_horizon_needs_an_economic_alternative():
    thesis = {"bestHorizonMonths": 18}
    def path(base, bear):
        return {"netAnnualIRR": {"base": base, "bear": bear, "bull": .35}, "basis": "NATIVE_HORIZON"}
    assets = {"X": {"paths": {"18": path(.14, -.08), "24": path(.08, -.08)}},
              "SPY": {"paths": {"18": path(.10, -.10), "24": path(.10, -.10)}},
              "QQQ": {"paths": {"18": path(.17, -.20)}},
              "CASH_USD": {"paths": {"18": path(.04, .04)}}}
    ctx = {"theses": {"X": thesis}, "alloc": {"core": {"US": "SPY"}, "evidenceMargin": 0},
           "matched": {"commonMonths": 24, "assets": assets}}
    assert not allocate.investment_comparison("X", "US", ctx)["passes"]
    ctx["economics"] = {"nativeHorizon": True, "fundingEtf": True}
    matched = allocate.investment_comparison("X", "US", ctx)
    assert matched["passes"] and matched["etfReferenceSource"] == "SPY" and matched["horizonMonths"] == 18
    del assets["SPY"]["paths"]["18"]
    assert not allocate.investment_comparison("X", "US", ctx)["passes"]


def test_adopted_switch_reaches_whole_share_execution_and_does_not_sell_on_deposit(monkeypatch):
    monkeypatch.setattr(allocate, "build_targets", lambda *args, **kwargs: {"targets": {"SPY": 1.0}, "notes": []})
    before = allocate.PF.State(region="US", cash=0, positions={"SPMO": allocate.PF.Position(10, 95)})
    ctx = {"prices": {"SPMO": 100, "SPY": 100}, "asOf": "2026-12-12", "k4": {},
           "alloc": {"noTradeBand": .005, "cashReserve": 0}}
    change = {"incumbent": "SPMO", "alternative": "SPY", "target": {"SPY": 1.0}}
    result = allocate.rebalance_from(before, ctx, {"SPMO"}, selected_switch=change)
    assert [x["side"] for x in result["orders"]] == ["SELL", "BUY"]
    assert result["stateAfter"]["positions"]["SPY"]["qty"] == 9
    assert result["adoptedSwitch"] == change and result["taxEstimate"] > 0

    monkeypatch.setattr(allocate, "portfolio_comparison", lambda *args: {})
    extra = allocate.deposit_only(before, 200, ctx)
    assert [x["side"] for x in extra["orders"]] == ["BUY"]
    assert extra["combinedState"]["positions"]["SPMO"]["qty"] == 10


def test_economic_stress_separates_prices_and_value_and_preserves_original_cash_flows():
    path = {"basis": "NATIVE_HORIZON", "cashFlows": {"base": [130, [1, 2]]},
            "paymentMonths": {"base": [6, 18]}}
    from research.integrated_decision_tool_v1.codex_paired_review import net
    path["netAnnualIRR"] = {"base": net("X", 100, 130, [1, 2], "2026-12-12", payment_months=[6, 18])}
    assets = {ticker: {"price": 100, "paths": {"18": path}} for ticker in ("X", "Y", "Z", "U")}
    event = {"cashRateChange": {}, "assets": {
        t: {"quoteMove": -.2, "review": "UNRESOLVED" if t == "U" else "SCOPED",
            "revisions": {case: {"metric": change, "multiple": change, "payout": 0}
                          for case in ("bear", "base", "bull")}}
        for t, change in (("X", 0), ("Y", -.05), ("Z", -.25), ("U", 0))}}
    result = compare.stress_paths({"assets": assets}, event, "2026-12-12")["assets"]
    price_only = compare.stress_paths({"assets": assets}, event, "2026-12-12", price_only=True)["assets"]
    assert result["X"]["paths"]["18"]["priceValueState"] == "VALUE_MAINTAINED_OR_UP"
    assert result["Y"]["paths"]["18"]["priceValueState"] == "PRICE_FELL_MORE"
    assert result["Z"]["paths"]["18"]["priceValueState"] == "VALUE_FELL_MORE"
    assert result["U"]["paths"]["18"]["priceValueState"] == "UNRESOLVED"
    assert result["Y"]["paths"]["18"]["cashFlows"]["base"][0] == pytest.approx(130 * .95 ** 2)
    assert result["Y"]["paths"]["18"]["paymentMonths"]["base"] == [6, 18]
    assert price_only["Z"]["price"] == 80 and assets["Z"]["price"] == 100
    assert price_only["Z"]["paths"]["18"]["cashFlows"]["base"] == path["cashFlows"]["base"]
    event["assets"]["Y"]["revisions"]["bear"]["metric"] = .9
    with pytest.raises(ValueError, match="ordered"):
        compare.stress_paths({"assets": assets}, event, "2026-12-12")


def test_event_entry_price_solves_after_tax_comparison():
    from research.integrated_decision_tool_v1.codex_paired_review import net
    price = compare.price_for_hurdle("X", 90, 137, [2, 3], "2026-12-12", [6, 18], .12)
    assert net("X", price, 137, [2, 3], "2026-12-12", payment_months=[6, 18]) == pytest.approx(.12, abs=1e-6)
    with pytest.raises(ValueError, match="hypothetical"):
        allocate.economic_stress({"asOf": "2026-12-12"}, {"classification": "OBSERVED"})


def test_reasoning_review_alters_only_research_routing_and_preserves_common_facts(monkeypatch, tmp_path):
    from research.integrated_decision_tool_v1 import knowledge

    settings = {"referenceCapital": {"US": 30000}, "comparisonMonths": 24, "budget": {"webFetchLimit": 0}}
    unit = {"status": "VERIFIED", "route": "ECONOMIC_LINK", "factId": "T:END_CUSTOMER"}
    ctx = {"referenceHoldings": {"US": [{"capital": 30000, "asOf": "2026-12-12", "lines": []}]},
           "referenceFunds": {"asOf": "2026-12-12", "funds": {}},
           "manifest": {"sharedReview": settings, "output": str(tmp_path), "inputs": {"discoverySnapshot": "snapshot"}},
           "discovery": analyze._mod("reasoning_test_discovery", HERE / "discovery.py")}
    monkeypatch.setattr(analyze, "discovery_packet", lambda *a, **kw: {
        "industryMethod": "GENERIC", "assetType": "STOCK", "commonFacts": {"commonFactUnits": [unit]}, "instructions": ""})
    row = {"ticker": "T", "region": "US", "discoveryFacts": {"discovery": {"CAPITAL_RETURN": {"events": [{}]}}}}
    monkeypatch.setitem(analyze.ARM, "knowledge", True)
    args = (ctx, row, None, {"close": 100}, "GENERIC", ["SPY"], None, "")
    old = analyze.shared_packet(*args)
    default_record_dir = analyze.run_record_dir(ctx)
    assert "economicReasoningReview" not in old
    settings["economicReasoningReview"] = True
    e = analyze.shared_packet(*args)
    assert e["commonFactsSha256"] == old["commonFactsSha256"]
    assert analyze.run_record_dir(ctx).name == default_record_dir.name + "-reasoning"
    assert analyze.build_overlay("2026-12-12", ctx).stem.endswith("-reasoning")
    actual = {k["id"] for k in e["applicableKnowledge"]}
    assert "CONTRACT_TO_CASH_VS_RETURN_TRANSMISSION" in actual
    assert "STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS" not in actual
    monkeypatch.setitem(analyze.ARM, "knowledge", False)
    control = analyze.shared_packet(*args)
    assert {k for k, v in e.items() if control[k] != v} == {"applicableKnowledge"}
    assert not control["applicableKnowledge"]
    assert all(lid != "CONTRACT_TO_CASH_VS_RETURN_TRANSMISSION"
               for lid, _ in knowledge.applicable(row, "GENERIC", [{"route": "US_CAPITAL_RETURN"}], None, "STOCK"))


def test_reasoning_evidence_accepts_time_bound_forecast_and_rejects_untraceable_claims():
    forecast = {"metric": "cash", "period": "FY27 Q1", "unit": "USD", "source": "Issuer 10-Q",
                "reviewBy": "2027-05-15", "point": 110, "range": [100, 120], "falsifier": "Cash below 100"}
    reasoning = {"ordinaryInference": "A", "incrementalInference": "B", "alternativeExplanation": "C",
                 "decisionImpact": "Keep", "forecasts": [forecast]}
    is_valid = analyze.validate_reasoning_evidence
    assert not is_valid(reasoning, as_of="2026-12-12", has_knowledge=True)
    assert is_valid(reasoning, as_of="2026-12-12", has_knowledge=False)
    forecast["point"] = 130
    forecast["reviewBy"] = "2026-12-12"
    errors = is_valid(reasoning, as_of="2026-12-12", has_knowledge=True)
    assert any("within its range" in e for e in errors)
    assert any("must follow asOf" in e for e in errors)


def test_analysis_context_loads_earlier_fact_overlay_but_rejects_future(tmp_path):
    facts, manifest = tmp_path / "facts.json", tmp_path / "manifest.json"
    (tmp_path / "decisions.json").write_text('{"rows": []}')
    facts.write_text('{"asOf": "2026-12-10"}')
    empty = tmp_path / "empty-theses.json"
    empty.write_text('{"notes": {}, "theses": []}')
    manifest.write_text(json.dumps({"asOf": "2026-12-12", "output": str(tmp_path), "inputs": {
        "discoveryFactOverlay": str(facts), "economicNotes": str(empty), "theses": str(empty),
        "carryover": str(empty)}}))
    assert analyze.context(manifest)["verified"]["asOf"] == "2026-12-10"
    facts.write_text('{"asOf": "2026-12-13"}')
    with pytest.raises(ValueError, match="cannot be later"):
        analyze.context(manifest)


def test_separate_horizons_use_their_own_current_multiple_and_equity_convention(tmp_path):
    archive = tmp_path / "archive.json"
    archive.write_text('{"asOf":"2026-12-12","netAnnualIRR24m":{},"caseInputs":{}}')

    def grid(months, adjustment):
        return [{"name": name, "horizonMonths": months, "metricValue": 10.0, "multiple": 10.0,
                 "netCashPerShare": adjustment, "impliedPrice": 100.0 + adjustment,
                 "cumulativeDistributionsPerShare": 0.0} for name in ("bear", "base", "bull")]

    manifest = {"asOf": "2026-12-12", "inputs": {"commonValuations": str(archive)},
                "integratedReview": {"quoteDates": {"US": "2026-12-11"}, "comparisonMonths": 24,
                                     "valuationMethods": {"X": "EV_PER_SHARE_TO_COMMON"}}}
    theses = {"X": {"ticker": "X", "scenarioGrid": grid(24, 20.0), "currentImplied": {"impliedMultiple": 9.0},
                    "additionalHorizonScenarios": {"18": grid(18, 20.0)},
                    "additionalHorizonBases": {"18": {"currentMultiple": 8.0, "valuationMethod": "COMMON_FCF_PER_SHARE"}}}}
    paths = compare.matched_cases(manifest, theses, {"X": {"date": "2026-12-11", "currency": "USD", "close": 80.0}})
    marks = paths["assets"]["X"]["paths"]
    assert marks["24"]["cashFlows"]["noRerating"][0] == 110.0
    assert marks["18"]["cashFlows"]["noRerating"][0] == 80.0
