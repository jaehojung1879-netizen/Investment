"""STEP 2: one observable valuation basis for every arm, G-K differences split into their causes, research credited
only where its channel moved, and Q/G/K books built by one fixed rule."""
import json
from pathlib import Path

import pytest

from research.integrated_decision_tool_v1 import allocate, analyze, compare, knowledge

HERE = Path(compare.__file__).resolve().parent
BASIS = json.loads((HERE / "valuation-basis-20261212.json").read_text())


def test_basis_metrics_are_rebuilt_from_printed_components_and_carry_sources():
    for t, c in BASIS["companies"].items():
        assert c["price"]["close"] > 0 and c["price"]["date"] == BASIS["priceDate"], t
        for m in c["metrics"]:
            if m["status"] == "VERIFIED":
                comps = m["components"]
                assert all(x["source"].startswith("http") for x in comps), (t, m["id"])
                if len(comps) == 3:  # TTM = fiscal year + this year-to-date - last year-to-date
                    expect = comps[0]["value"] + comps[1]["value"] - comps[2]["value"]
                    if m["id"].startswith("PROFIT_TOTAL_PER"):
                        expect /= c["shares"]["value"]
                    assert m["value"] == pytest.approx(expect, rel=1e-3), (t, m["id"])
            else:
                assert m["value"] is None, (t, m["id"])  # a mixed or unread definition never carries a number


def test_mixed_definitions_and_unread_facts_give_no_multiple():
    nvda = compare.basis_multiples(BASIS["companies"]["NVDA"])
    assert nvda["EPS_GAAP_DILUTED_TTM"]["pe"] == pytest.approx(127.53 / 9.31)
    assert nvda["EPS_NONGAAP_DILUTED_TTM"]["pe"] is None  # NVIDIA moved SBC into non-GAAP in FY27
    assert nvda["EPS_GAAP_DILUTED_TTM"]["netCashPerShare"] == pytest.approx(21141 / 24186)
    kcc = compare.basis_multiples(BASIS["companies"]["002380.KS"])
    assert all(v["pe"] is None for v in kcc.values())


def _case(name, metric, multiple, price_bridge=0.0, dist=2.0, basis="EPS_GAAP_DILUTED_TTM", period="TTM to 2028-12"):
    return {"name": name, "metricValue": metric, "multiple": multiple, "impliedPrice": metric * multiple + price_bridge,
            "cumulativeDistributionsPerShare": dist, "basisMetric": basis, "metricPeriod": period, "horizonMonths": 24}


def _analysis(cases, status="CONDITIONAL", sources=(), horizon=24):
    return {"ticker": "NVDA", "priceRef": {"close": 127.53}, "status": status, "scenarioGrid": cases,
            "sources": [{"url": u} for u in sources], "bestHorizonMonths": horizon, "cyclePosition": "PEAK",
            "falsifiers": []}


def test_shapley_split_adds_up_and_hold_multiple_uses_todays_basis_multiple():
    g = _analysis([_case("bear", 8, 10), _case("base", 15, 11), _case("bull", 20, 14)], sources=["a", "b"])
    k = _analysis([_case("bear", 8.5, 10), _case("base", 17, 13), _case("bull", 22, 14)], sources=["a", "c"])
    ex = compare.explain_pair(g, k, BASIS["companies"]["NVDA"])
    base = ex["cases"]["base"]
    assert sum(base["components"].values()) == pytest.approx(base["difference"])
    assert base["components"]["metric"] > 0.02 and base["components"]["multiple"] > 0.02
    causes = {d["cause"] for d in ex["drivers"]}
    assert {"EARNINGS_OUTLOOK", "VALUATION_MULTIPLE", "DIFFERENT_FACTS_READ"} <= causes
    assert ex["runVariance"]["status"] == "UNMEASURED"
    hold = base["holdMultiple"]["K"]
    assert hold["todayMultipleKind"] == "PE"
    assert hold["holdMultipleReturn"] == pytest.approx((17 * 127.53 / 9.31 + 2) / 127.53 - 1)
    assert hold["caseReturn"] - hold["holdMultipleReturn"] == pytest.approx(hold["reratingReturn"])
    # adding terminal net cash means the case's multiple is ex-cash; today's ex-cash multiple is held instead
    bridged = compare.hold_multiple_return(_case("base", 17, 13, price_bridge=3.0), BASIS["companies"]["NVDA"])
    ex_cash = (127.53 - 21141 / 24186) / 9.31
    assert bridged["todayMultipleKind"] == "EX_CASH_PE" and bridged["todayMultiple"] == pytest.approx(ex_cash)
    assert bridged["holdMultipleReturn"] == pytest.approx((17 * ex_cash + 3 + 2) / 127.53 - 1)
    kcc = compare.hold_multiple_return(_case("base", 17, 13), BASIS["companies"]["002380.KS"])
    assert kcc["status"] == "NOT_COMPARABLE"


def test_undeclared_or_different_definitions_are_not_split():
    g = _analysis([_case("base", 15, 11, basis=None)])
    k = _analysis([_case("base", 17, 11, basis=None)])
    ex = compare.explain_pair(g, k)
    assert ex["cases"]["base"]["definition"] == "UNDECLARED" and "components" not in ex["cases"]["base"]
    assert ex["drivers"][0]["cause"] == "DEFINITION_MISMATCH"
    reviewed = compare.explain_pair(g, k, reviewed_basis={"base": "EPS_NONGAAP_NTM_AT_HORIZON_END"})
    assert reviewed["cases"]["base"]["definition"] == "SAME_BASIS_METRIC"
    other = _analysis([{**_case("base", 17, 11), "horizonMonths": 12}])
    assert compare.explain_pair(_analysis([_case("base", 15, 11)]), other)["cases"]["base"]["definition"] == \
        "DIFFERENT_BASIS_METRIC"
    with pytest.raises(ValueError, match="same close"):
        compare.explain_pair(g, {**k, "priceRef": {"close": 1.0}})


def test_repeated_runs_absorb_a_gap_inside_run_variance():
    g = _analysis([_case("base", 15, 11)])
    k = _analysis([_case("base", 15.5, 11)])
    ex = compare.explain_pair(g, k, repeats={"G": [.30, .40], "K": [.35, .38]})
    assert ex["runVariance"]["status"] == "MEASURED"
    assert "WITHIN_RUN_VARIANCE" in {d["cause"] for d in ex["drivers"]}


def test_research_credit_needs_the_cards_channel_to_move_not_the_arms_word():
    applied = [{"id": "STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS", "effect": "CHANGED_JUDGMENT"},
               {"id": "CAP_WEIGHT_CONCENTRATION_AND_BENCHMARK", "effect": "CHANGED_JUDGMENT"},
               {"id": "PRICE_MOMENTUM_12_1", "effect": "CONFIRMED"}]
    ex = {"drivers": [{"cause": "EARNINGS_OUTLOOK"}], "statusDiffers": False, "runVariance": {"status": "UNMEASURED"}}
    got = {c["id"]: c["verdict"] for c in knowledge.credit(applied, ex)}
    assert got == {"STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS": "CREDIT_CANDIDATE_RUN_VARIANCE_UNMEASURED",
                   "CAP_WEIGHT_CONCENTRATION_AND_BENCHMARK": "CLAIM_WITHOUT_CHANNEL_DIFFERENCE",
                   "PRICE_MOMENTUM_12_1": "NOT_CLAIMED"}
    ex["runVariance"] = {"status": "MEASURED"}
    assert knowledge.credit(applied[:1], ex)[0]["verdict"] == "CREDITED"
    assert set(knowledge.CHANNELS) == {e["id"] for e in json.loads(knowledge.LEDGER.read_text())["entries"]}


def test_method_code_and_new_routes():
    assert knowledge.method_code("MEMORY: 공급 능력 ... (#410/#411)") == "MEMORY"
    assert knowledge.method_code("SEMICONDUCTOR_AI_ACCELERATOR_FORWARD_EPS. ...") == "SEMICONDUCTORS"
    assert knowledge.method_code("GENERIC(세그먼트 합산 관점)") == "GENERIC"
    assert knowledge.method_code("하이브리드 설명") == "GENERIC"
    ids = [i for i, _ in knowledge.applicable({}, "MEMORY: long text", [], None, "STOCK", quant_status="SELECTED")]
    assert {"STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS", "CONTRACT_TO_CASH_VS_RETURN_TRANSMISSION",
            "MARKET_RISK_AND_TIMING", "QUANT_MODEL_OVERRIDE_DISCIPLINE"} <= set(ids)
    plain = [i for i, _ in knowledge.applicable({}, "CONSUMER", [], None, "STOCK")]
    assert "CONTRACT_TO_CASH_VS_RETURN_TRANSMISSION" not in plain and "QUANT_MODEL_OVERRIDE_DISCIPLINE" not in plain
    items = knowledge.packet_items({}, "MEMORY", [], None, "STOCK")
    assert all(i["evidenceStatus"] and i["canMove"] for i in items)


def test_scenarios_must_name_a_verified_basis_metric():
    pkt = {"commonFacts": {"valuationBasis": {"todayMultiples": compare.basis_multiples(BASIS["companies"]["NVDA"])}}}
    ok = {"scenarioGrid": [{"name": "base", "basisMetric": "EPS_GAAP_DILUTED_TTM"}]}
    assert analyze.validate_basis_metric(ok, pkt) == []
    bad = {"scenarioGrid": [{"name": "base", "basisMetric": "EPS_NONGAAP_DILUTED_TTM"}, {"name": "bear"}]}
    assert len(analyze.validate_basis_metric(bad, pkt)) == 2
    kcc = {"commonFacts": {"valuationBasis": {"todayMultiples": compare.basis_multiples(BASIS["companies"]["002380.KS"])}}}
    assert analyze.validate_basis_metric(bad, kcc) == []  # nothing verified to anchor on: not demanded


@pytest.mark.parametrize("quant,ai,action,revision", [
    ("SELECTED", None, "HOLD", None), ("NOT_SELECTED", None, "EXCLUDE", None),
    ("SELECTED", "PRICE_UNATTRACTIVE", "EXCLUDE", "REMOVE"), ("SELECTED", "CONDITIONAL", "HOLD", None),
    ("BOUNDARY_OUT", "SUPPORT", "INCLUDE_REVIEW", "ADD"), ("NOT_SELECTED", "OBSERVE", "OBSERVE", None),
    ("SELECTED", "DATA_BLOCKED", "DATA_HOLD", "TO_FACT_LEDGER"), ("PENDING_QUANT", "SUPPORT", "INCLUDE_REVIEW", "ADD")])
def test_qgk_action(quant, ai, action, revision):
    got = allocate.qgk_action(quant, ai)
    assert (got["action"], got["revision"]) == (action, revision)


def test_qgk_books_share_one_rule_and_differ_only_in_names():
    rows = [{"ticker": "A", "quantStatus": "SELECTED", "G": "CONDITIONAL", "K": "AVOID_ECONOMIC"},
            {"ticker": "B", "quantStatus": "SELECTED", "G": "SUPPORT", "K": "SUPPORT"},
            {"ticker": "C", "quantStatus": "NOT_SELECTED", "G": "OBSERVE", "K": "SUPPORT"}]
    prices = {"SPY": 700.0, "A": 50.0, "B": 80.0, "C": 120.0}
    out = allocate.qgk_books(rows, etf="SPY", active_share=.3, capital=100000, prices=prices, as_of="2026-12-12",
                             region="US")
    assert out["Q"]["targets"] == pytest.approx({"SPY": .7, "A": .15, "B": .15})
    assert out["K"]["targets"] == pytest.approx({"SPY": .7, "B": .15, "C": .15})
    assert out["differences"]["KvsQ"] == {"added": ["C"], "removed": ["A"]}
    assert all(out[a]["status"] == "BUILT" and out[a]["orders"] for a in ("Q", "G", "K"))
    assert allocate.fixed_mix_targets("SPY", [], .3) == {"SPY": 1.0}
    with pytest.raises(ValueError):
        allocate.fixed_mix_targets("SPY", ["A"], 1.5)


def test_every_basis_metric_states_whose_earnings_it_is():
    for t, c in BASIS["companies"].items():
        for m in c["metrics"]:
            assert m.get("attribution"), (t, m["id"])
    assert "NON_CONTROLLING" in BASIS["companies"]["000660.KS"]["metrics"][0]["attribution"]
    assert BASIS["companies"]["005930.KS"]["metrics"][0]["attribution"].startswith("OWNERS_OF_PARENT")


def test_a_name_without_a_verified_basis_gets_no_common_basis_return():
    a = _analysis([_case("bear", 8, 10), _case("base", 15, 11), _case("bull", 20, 14)])
    view = compare._arm_view(a, BASIS["companies"]["002380.KS"])
    assert view["comparableOnCommonBasis"] is False
    assert all(r["returnLabel"] == "ANALYST_SCENARIO_ONLY_NOT_ON_COMMON_BASIS" for r in view["cases"].values())
    assert all(r["holdMultiple"]["status"] == "NOT_COMPARABLE" for r in view["cases"].values())
    assert compare._arm_view(a, None)["comparableOnCommonBasis"] is False
    gate = allocate.inclusion_gate({**view, "status": "SUPPORT", "openFactChecks": 0})
    assert gate == {"pass": False, "reasons": ["NO_COMMON_VALUATION_BASIS"]}


def test_net_cash_added_to_a_net_debt_company_is_flagged():
    amzn = BASIS["companies"]["AMZN"]  # net debt in the basis
    hold = compare.hold_multiple_return(_case("base", 15, 20, price_bridge=5.0), amzn)
    assert hold["todayMultipleKind"] == "EX_CASH_PE_BRIDGE_SIGN_CONFLICT"
    a = {**_analysis([_case("base", 15, 20, price_bridge=5.0)]), "priceRef": {"close": 252.39}}
    assert compare._arm_view(a, amzn)["comparableOnCommonBasis"] is False


def _record(arm, *, model="m1", facts="f1", valid=True, knowledge=True, budget=20, price=127.53, extra=None):
    pkt = {"schema": "analysis-packet-v5", "commonFacts": {"comparativeBudget": {"webFetchLimit": budget}},
           "commonFactsSha256": facts, **(extra or {})}
    if arm == "K" and knowledge:
        pkt["applicableKnowledge"] = [{"id": "X"}]
    return {"asOf": "2026-12-12", "commonFactsSha256": facts, "promptSha256": "p", "promptVersion": "v3",
            "model": model, "valid": valid, "errors": [] if valid else ["missing status"], "packet": pkt,
            "analysis": {"priceRef": {"close": price}, "scenarioGrid": [_case("base", 15, 11)]}}


def test_pair_eligibility_requires_same_setup_and_only_research_cards_differing():
    ok = compare.pair_eligibility(_record("G"), _record("K"))
    assert ok == {"eligible": True, "reasons": [], "runStates": {"G": "VALID", "K": "VALID"}}
    cases = {
        "G_NOT_RUN": (None, _record("K")),
        "K_RUN_FAILED": (_record("G"), _record("K", valid=False)),
        "MODEL_UNRECORDED": (_record("G", model=None), _record("K", model=None)),
        "MODEL_DIFFERS": (_record("G", model="m1"), _record("K", model="m2")),
        "COMMONFACTSSHA256_DIFFERS": (_record("G", facts="f1"), _record("K", facts="f2")),
        "BUDGET_DIFFERS": (_record("G", budget=20), _record("K", budget=40)),
        "PRICE_DIFFERS": (_record("G"), _record("K", price=120.0)),
        "PACKET_DIFFERS_BEYOND_RESEARCH_CARDS": (_record("G"), _record("K", extra={"priorThesis": {}})),
        "K_PACKET_HAS_NO_RESEARCH_CARDS": (_record("G"), _record("K", knowledge=False)),
    }
    for reason, (g, k) in cases.items():
        got = compare.pair_eligibility(g, k)
        assert not got["eligible"] and reason in got["reasons"], (reason, got)
    assert compare.run_state(None) == {"state": "NOT_RUN"}
    assert compare.run_state({"valid": True, "errors": [], "analysis": {"parseError": "x"}})["state"] == "RUN_FAILED"


def test_ai_not_available_keeps_the_quant_decision_and_support_needs_the_gate():
    assert allocate.qgk_action("SELECTED", None, run_state="RUN_FAILED") | {} == {
        "action": "HOLD", "label": "유지", "revision": "AI_NOT_AVAILABLE", "held": True, "revisionKind": None}
    assert allocate.qgk_action("NOT_SELECTED", None, run_state="NOT_RUN")["held"] is False
    blocked = allocate.qgk_action("NOT_SELECTED", "SUPPORT", gate={"pass": False, "reasons": ["OPEN_FACT_VERIFICATION"]})
    assert (blocked["action"], blocked["revision"], blocked["held"]) == ("INCLUDE_REVIEW", "ADD_PENDING", False)
    data = allocate.qgk_action("SELECTED", "DATA_BLOCKED")
    assert (data["held"], data["revisionKind"], data["label"]) == (False, "DATA", "데이터 확인 보류")
    assert allocate.qgk_action("SELECTED", "AVOID_ECONOMIC")["revisionKind"] == "ECONOMIC"
    view = {"runState": "VALID", "status": "SUPPORT", "openFactChecks": 1, "comparableOnCommonBasis": True}
    assert allocate.inclusion_gate(view)["reasons"] == ["OPEN_FACT_VERIFICATION"]
    assert allocate.inclusion_gate({**view, "openFactChecks": 0})["pass"]
    assert allocate.inclusion_gate({"runState": "NOT_RUN"})["reasons"] == ["AI_NOT_AVAILABLE"]


def test_book_diagnostics_report_breadth_industry_look_through_tracking_error_and_fill():
    rows = [{"ticker": "A", "quantStatus": "SELECTED", "G": "CONDITIONAL", "K": "CONDITIONAL"},
            {"ticker": "B", "quantStatus": "SELECTED", "G": "SUPPORT", "K": "SUPPORT"}]
    prices = {"SPY": 700.0, "A": 50.0, "B": 80.0}
    funds = {"SPY": {"A": .05, "B": .01, "C": .94}}
    cov = {i: {j: (.04 if i == j else .01) for j in ("A", "B", "C")} for i in ("A", "B", "C")}
    out = allocate.qgk_books(rows, etf="SPY", active_share=.2, capital=100000, prices=prices, as_of="2026-12-12",
                             region="US", industries={"A": "Semis", "B": "Semis"}, fund_weights=funds, cov=cov)
    d = out["Q"]["diagnostics"]
    assert d["names"] == 2 and d["topIndustryShare"] == 1.0 and d["industryHHI"] == 1.0
    assert d["lookThroughTop"]["A"] == pytest.approx(.8 * .05 + .1)
    act = {"A": .1 - .2 * .05, "B": .1 - .2 * .01, "C": -.2 * .94}
    var = sum(act[i] * act[j] * cov[i][j] for i in act for j in act)
    assert d["trackingError"]["annualTrackingError"] == pytest.approx(var ** .5)
    assert all(abs(v["gap"]) < .01 for v in d["targetVsRealised"].values())
    assert all(out[a]["diagnostics"]["activeShareTarget"] == pytest.approx(.2) for a in ("Q", "G", "K"))
    no_cov = allocate.qgk_books(rows, etf="SPY", active_share=.2, capital=100000, prices=prices, as_of="2026-12-12",
                                region="US", fund_weights=funds, cov={"A": {"A": .04}})
    assert no_cov["Q"]["diagnostics"]["trackingError"]["status"] == "NOT_COMPUTED"


def test_outlook_change_is_not_accuracy_and_repeats_are_a_fixed_sample(tmp_path):
    g, k = _case("base", 15, 11), _case("base", 17, 11)
    assert compare.forecast_accuracy(g, k, None) == {"status": "UNSCORED_UNTIL_REALISED"}
    scored = compare.forecast_accuracy(g, k, 16.5)
    assert scored["closer"] == "K" and scored["absErrorG"] == pytest.approx(1.5)
    assert compare.forecast_accuracy(g, {**k, "basisMetric": "OTHER"}, 16.5)["status"] == "NOT_SCORABLE"
    names = [f"T{i}" for i in range(20)]
    s1 = compare.repeat_sample(names, .2, "salt")
    assert s1 == compare.repeat_sample(list(reversed(names)), .2, "salt") and len(s1) == 4
    assert s1 != compare.repeat_sample(names, .2, "other")
    for folder, metric in (("analysis-records", 15), ("analysis-records-r1", 16), ("analysis-records-r2", 14)):
        (tmp_path / folder).mkdir()
        rec = {**_record("K"), "analysis": _analysis([_case("base", metric, 11)])}
        (tmp_path / folder / "NVDA.json").write_text(json.dumps(rec))
    reps = compare.collect_repeats({"K": tmp_path / "analysis-records"}, "NVDA", 2)
    assert len(reps["K"]) == 3
