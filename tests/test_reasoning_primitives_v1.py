"""Tests for research/reasoning_primitives_v1 (synthetic ledgers and invented numbers; no market data)."""
from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path

import pytest

from research.reasoning_primitives_v1 import reasoning as R

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "research/reasoning_primitives_v1"


@pytest.fixture(scope="module")
def ledger():
    return R.Ledger.load()


def _var(v, unit="x", level="firm", freq="quarterly"):
    return {"variable": v, "unit": unit, "entityLevel": level, "frequency": freq}


def _card(cid, inputs, output, use="IDENTITY_CALC", kind="IDENTITY", type_="A", markets=("all",), industries=("all",),
          lineage=None, data=(), blocks=(), horizon=(0, 100), **extra):
    c = {"id": cid, "version": 2, "title": cid, "type": type_, "relationKind": kind, "direction": "+", "state": "X",
         "use": use, "inputs": [_var(i) for i in inputs], "output": _var(output), "economicMeaning": cid,
         "scope": {"markets": list(markets), "industries": list(industries), "entityLevel": "firm", "sample": "syn"},
         "horizonDays": list(horizon), "conditionsHold": [], "conditionsFail": [], "observedEffect": None, "uncertainty": "",
         "sources": [], "lineage": lineage or cid, "dataLineage": list(data), "counterEvidence": [], "dataLimits": [],
         "dependsOn": [], "conflictsWith": [], "blocks": list(blocks), "allowedUse": "", "prohibitedInference": [],
         "nextTest": "", "causalVerified": False, "liveAuthorized": False}
    c.update(extra)
    return c


def _ledger(cards, variables):
    return R.Ledger({"variables": {v: {"unit": "x", "entityLevel": lvl, "frequency": "quarterly", "description": v}
                                   for v, lvl in variables.items()}, "sources": {}, "cards": cards})


# ------------------------------------------------------------------ preservation


def test_v1_registry_preserved_byte_identical(ledger):
    raw = (DIR / "registry.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == ledger.doc["supersedes"]["sha256"]
    v1 = json.loads(raw)
    assert [c["id"] for c in v1["cards"]] == [f"RP-{i:03d}" for i in range(1, 16)]


def test_every_v1_card_carries_an_audit_with_prior_state(ledger):
    v1 = {c["id"]: c for c in json.loads((DIR / "registry.json").read_text(encoding="utf-8"))["cards"]}
    for cid, old in v1.items():
        a = ledger.cards[cid]["audit"]
        assert a["priorState"] == old["state"] and a["priorUse"] == old["use"]
        assert a["verdict"] in {"CONFIRMED", "CONFIRMED_WITH_ADDITIONS", "CORRECTED"}
        changed_state = ledger.cards[cid]["state"] != old["state"]
        assert not changed_state or any(ch["field"] == "state" for ch in a["changes"])


def test_ledger_validates_and_flags_stay_false(ledger):
    assert R.validate_ledger(ledger) == []
    assert ledger.doc["forecastAuthorized"] is False and ledger.doc["alphaValidated"] is False
    assert not any(c["causalVerified"] or c["liveAuthorized"] for c in ledger.cards.values())


def test_validator_catches_association_used_as_identity():
    bad = _ledger([_card("X1", ["a"], "b", kind="ASSOCIATION", type_="D")], {"a": "firm", "b": "firm"})
    assert "X1:NON_IDENTITY_USED_AS_CALC" in R.validate_ledger(bad)


def test_validator_catches_constraint_without_blocks():
    bad = _ledger([_card("X1", ["a"], "b", use="CONSTRAINT_ONLY", kind="ASSOCIATION", type_="H")], {"a": "firm", "b": "firm"})
    assert "X1:CONSTRAINT_WITHOUT_BLOCKS" in R.validate_ledger(bad)


def test_unverified_quantities_are_null_not_invented(ledger):
    for cid in ("RP-014", "RP-015", "RP-020", "RP-021", "RP-022", "RP-023", "RP-024", "RP-025"):
        assert ledger.cards[cid]["observedEffect"] is None


# ------------------------------------------------------------------ search & links


def test_search_is_deterministic_and_scoped(ledger):
    a = ledger.search(terms=["반도체"], market="KR")
    assert a == ledger.search(terms=["반도체"], market="KR")
    assert all("US" not in ledger.cards[h["id"]]["scope"]["markets"] or "KR" in ledger.cards[h["id"]]["scope"]["markets"] for h in a)
    assert {"RP-006", "RP-007", "RP-016"} <= {h["id"] for h in a}


def test_check_link_reports_level_unit_frequency_mismatch():
    led = R.Ledger({"variables": {}, "sources": {}, "cards": [
        _card("U", ["a"], "m"), _card("D", ["m"], "z")]})
    led.cards["D"]["inputs"][0].update(unit="pct", entityLevel="industry", frequency="monthly")
    r = R.check_link(led, "U", "D")
    assert any(x.startswith("UNIT_MISMATCH") for x in r)
    assert any(x.startswith("AGGREGATION_LEVEL_MISMATCH") for x in r)
    assert any(x.startswith("FREQUENCY_MISMATCH") for x in r)


def test_check_link_refuses_context_card_as_edge(ledger):
    r = R.check_link(ledger, "RP-022", "RP-012")
    assert r[0].startswith("VARIABLE_MISMATCH")
    led = _ledger([_card("U", ["a"], "m"), _card("C", ["m"], "z", use="CONTEXT_ONLY", kind="ASSOCIATION", type_="D")],
                  {"a": "firm", "m": "firm", "z": "firm"})
    assert any(x.startswith("NOT_A_POSITIVE_EDGE:downstream") for x in R.check_link(led, "U", "C"))


# --------------------------------------------------------- the wrong links it refuses


def test_rejects_country_exports_straight_to_firm_profit(ledger):
    r = R.evaluate_proposed_link(ledger, ["semis.export_value_kr"], "firm.operating_income", "KR", "semiconductor")
    assert r["verdict"] == "REJECTED" and r["blockedBy"][0]["by"] == "RP-007"


def test_rejects_earnings_forecast_straight_to_excess_return(ledger):
    for given in ("firm.operating_income", "firm.sue_next"):
        r = R.plan(ledger, {"target": "equity.stock_excess_return", "givens": [given], "market": "KR"})
        assert r["status"] == "HOLD"
        assert "RP-018" in {c["by"] for c in r["trace"]["constraintsApplied"]}


def test_rejects_export_acceleration_to_industry_return(ledger):
    r = R.plan(ledger, {"target": "equity.industry_excess_return", "givens": ["semis.export_accel_kr"], "market": "KR", "industry": "semiconductor"})
    assert r["status"] == "HOLD" and r["derivation"] is None


def test_rejects_capex_boom_to_industry_return(ledger):
    r = R.evaluate_proposed_link(ledger, ["industry.capex_growth"], "equity.industry_excess_return", "US", universe="sp500")
    assert r["verdict"] == "REJECTED" and r["blockedBy"][0]["by"] == "RP-005"


def test_rejects_deflated_volume_as_physical_shipments(ledger):
    r = R.evaluate_proposed_link(ledger, ["semis.export_volume_kr"], "firm.memory_bit_shipments", "KR", "semiconductor")
    assert r["verdict"] == "REJECTED" and r["blockedBy"][0]["by"] == "RP-016"


def test_rejects_exposure_level_as_signal(ledger):
    r = R.evaluate_proposed_link(ledger, ["portfolio.average_exposure"], "portfolio.net_excess_vs_etf", "KR", "semiconductor")
    assert r["verdict"] == "REJECTED" and r["blockedBy"][0]["by"] == "RP-017"


def test_unsupported_relation_is_not_silently_accepted(ledger):
    r = R.evaluate_proposed_link(ledger, ["semis.memory_contract_price"], "firm.revenue", "KR", "semiconductor")
    assert r["verdict"] == "UNSUPPORTED"
    assert any("AGGREGATION_LEVEL_MISMATCH" in x for x in r["reasons"])
    assert any("SOURCE_BLOCKED" in x for x in r["reasons"])


# ---------------------------------------------------------------------- planning


def test_identity_chain_is_exact_only_when_inputs_given(ledger):
    q = {"target": "firm.operating_income", "givens": ["firm.volume", "firm.asp", "firm.cost_structure"], "market": "US", "industry": "machinery"}
    r = R.plan(ledger, q)
    assert r["status"] == "COMPUTABLE_EXACT" and r["knownGivenSourceGaps"] == [] and r["sourceAdmission"] == "UNVERIFIED"
    assert set(r["trace"]["used"]) == {"RP-022", "RP-023"}
    q["givens"] = ["firm.volume", "firm.asp"]
    r = R.plan(ledger, q)
    assert r["status"] == "UNKNOWN"
    assert {"variable": "firm.cost_structure", "neededBy": "RP-023", "status": "NOT_GIVEN"} in r["trace"]["missing"]


def test_semiconductor_givens_are_flagged_source_blocked(ledger):
    r = R.plan(ledger, {"target": "firm.operating_income", "givens": ["firm.volume", "firm.asp", "firm.cost_structure"],
                        "market": "KR", "industry": "semiconductor"})
    assert r["status"] == "COMPUTABLE_EXACT" and r["sourceAdmission"] == "UNVERIFIED"
    assert set(r["knownGivenSourceGaps"]) == {"firm.volume", "firm.asp", "firm.cost_structure"}


def test_missing_source_returns_hold_not_unknown(ledger):
    r = R.plan(ledger, {"target": "firm.revenue", "givens": ["semis.memory_contract_price"], "market": "KR", "industry": "semiconductor"})
    assert r["status"] == "HOLD"
    assert any(m["status"].startswith("SOURCE_BLOCKED:RP-025") for m in r["trace"]["missing"])


def test_assumption_identity_is_scenario(ledger):
    r = R.plan(ledger, {"target": "market.implied_growth", "givens": ["firm.enterprise_value", "firm.fcf_path"], "market": "KR"})
    assert r["status"] == "COMPUTABLE_SCENARIO"
    r = R.plan(ledger, {"target": "semis.export_value_kr", "givens": ["semis.export_price_kr", "semis.export_volume_kr"], "market": "KR", "industry": "semiconductor"})
    assert r["status"] == "COMPUTABLE_SCENARIO"  # RP-016 carries a measured residual, not an exact equality


def test_candidate_edge_gives_hypothesis_only_never_exact():
    led = _ledger([_card("C1", ["a"], "b", use="CANDIDATE_ONLY", kind="ASSOCIATION", type_="E"), _card("I1", ["b"], "c")],
                  {"a": "firm", "b": "firm", "c": "firm"})
    r = R.plan(led, {"target": "c", "givens": ["a"]})
    assert r["status"] == "HYPOTHESIS_ONLY"


def test_constraint_blocks_candidate_edge():
    led = _ledger([_card("C1", ["a"], "b", use="CANDIDATE_ONLY", kind="ASSOCIATION", type_="E"),
                   _card("K1", ["a"], "b", use="CONSTRAINT_ONLY", kind="ASSOCIATION", type_="H", blocks=[{"inputs": ["a"], "output": "b", "reason": "refuted"}])],
                  {"a": "firm", "b": "firm"})
    r = R.plan(led, {"target": "b", "givens": ["a"]})
    assert r["status"] == "HOLD"
    assert {"card": "C1", "reason": "BLOCKED_BY:K1"} in r["trace"]["rejected"]


def test_horizon_mismatch_rejects_chain():
    led = _ledger([_card("I1", ["a"], "b", horizon=(300, 400)), _card("I2", ["b"], "c", horizon=(300, 400))],
                  {"a": "firm", "b": "firm", "c": "firm"})
    assert R.plan(led, {"target": "c", "givens": ["a"], "horizonDays": [600, 800]})["status"] == "COMPUTABLE_EXACT"
    r = R.plan(led, {"target": "c", "givens": ["a"], "horizonDays": [0, 180]})
    assert r["status"] == "UNKNOWN" and any(x["reason"].startswith("HORIZON_MISMATCH") for x in r["trace"]["rejected"])


def test_scope_excludes_out_of_scope_card(ledger):
    r = R.plan(ledger, {"target": "firm.return_on_capital", "givens": ["firm.moat_durability"], "market": "KR", "industry": "semiconductor"})
    assert r["status"] == "UNKNOWN"
    assert {"card": "RP-020", "reason": "SCOPE_MISMATCH"} in r["trace"]["rejected"]


def test_cycle_does_not_recurse_forever():
    led = _ledger([_card("I1", ["a"], "b"), _card("I2", ["b"], "a")], {"a": "firm", "b": "firm"})
    assert R.plan(led, {"target": "b", "givens": []})["status"] == "UNKNOWN"


def test_plan_trace_lists_used_and_unused_with_reasons(ledger):
    r = R.plan(ledger, {"target": "firm.operating_income", "givens": ["semis.export_value_kr"], "market": "KR", "industry": "semiconductor"})
    assert r["status"] == "HOLD"
    reasons = {x["card"]: x["reason"] for x in r["trace"]["rejected"]}
    assert reasons["RP-007"].startswith("CONSTRAINT_CARD_NOT_AN_EDGE") and reasons["RP-023"] == "INPUT_NOT_DERIVABLE"
    assert "RP-006" in r["trace"]["context"]


# ------------------------------------------------------------------ independence


def test_same_lineage_counted_once(ledger):
    r = R.lineage_groups(ledger, ["RP-006", "RP-007", "RP-008"])
    assert r["units"] == 3 and r["lineageGroups"] == 1


def test_shared_data_merges_different_lineages():
    led = _ledger([_card("A", ["a"], "b", lineage="L1", data=["D"]), _card("B", ["a"], "b", lineage="L2", data=["D"]),
                   _card("C", ["a"], "b", lineage="L3", data=["E"])], {"a": "firm", "b": "firm"})
    r = R.lineage_groups(led, ["A", "B", "C"])
    assert r["lineageGroups"] == 2 and r["merges"][0]["because"] == "SHARED_DATA:D"


def test_two_lineage_card_does_not_double_count_its_own_parent(ledger):
    alone = R.lineage_groups(ledger, ["RP-018"])
    assert alone["lineageGroups"] == 2
    with_parent = R.lineage_groups(ledger, ["RP-018", "RP-004", "RP-005"])
    assert with_parent["units"] == 4 and with_parent["lineageGroups"] == 2


# ------------------------------------------------------------------- arithmetic


def test_revenue_identity_is_multiplicative():
    r = R.revenue_from_volume_price(100, 1, 0.10, -0.05)
    assert r["status"] == "EXACT" and math.isclose(r["value"]["revenue"], 104.5)
    assert math.isclose(r["value"]["additiveApproximationError"], 0.005)


def test_operating_income_unknown_without_cost_structure():
    r = R.operating_income(104.5, None, 30)
    assert r["status"] == "UNKNOWN" and r["missing"] == ["variable_cost_ratio"]
    assert math.isclose(R.operating_income(100, 0.45, 30)["value"], 25)


def test_incremental_return_matches_buffett_2007_flightsafety():
    r = R.incremental_return(270 - 111, 509)
    assert r["status"] == "EXACT" and math.isclose(r["value"], 159 / 509)
    assert R.incremental_return(10, 0)["note"] == "UNDEFINED_NON_POSITIVE_CAPITAL"


def test_growth_identity_refuses_unstable_roc():
    assert R.expected_ebit_growth(0.4, 0.2, True)["status"] == "SCENARIO"
    assert math.isclose(R.expected_ebit_growth(0.4, 0.2, True)["value"], 0.08)
    assert R.expected_ebit_growth(0.4, 0.2, False)["status"] == "UNKNOWN"
    assert R.expected_ebit_growth(0.4, 0.2, None)["status"] == "UNKNOWN"


def test_implied_growth_round_trip_and_failure_modes():
    ev = R._dcf(40.0, 0.07, 10, 0.09, 0.02)
    r = R.implied_growth(ev, 40.0, 10, 0.09, 0.02)
    assert r["status"] == "SCENARIO" and abs(r["value"] - 0.07) < 1e-9
    assert R.implied_growth(1000, -5, 5, 0.09, 0.02)["note"].startswith("NON_POSITIVE_FCF0")
    assert R.implied_growth(1000, 40, 5, 0.02, 0.02)["note"] == "DISCOUNT_RATE_NOT_ABOVE_TERMINAL_GROWTH"
    assert R.implied_growth(None, 40, 5, 0.09, 0.02)["status"] == "UNKNOWN"


def test_implied_growth_grid_reports_spread_not_a_point():
    g = R.implied_growth_grid(1000.0, 40.0, [5, 10], [0.08, 0.10], [0.0, 0.02])
    assert g["status"] == "SCENARIO" and g["value"]["total"] == 8
    assert g["value"]["spread"] > 0.05


def test_variance_shares_reproduce_exact_decomposition():
    dp = [0.1, -0.2, 0.3, 0.05, -0.1]
    dq = [0.02, 0.01, -0.03, 0.04, 0.0]
    dv = [p + q for p, q in zip(dp, dq)]
    s = R.variance_shares(dv, dp, dq)["value"]
    assert math.isclose(s["priceShare"] + s["volumeShare"], 1.0)
    assert R.variance_shares([1, 2], [1, 2], [0, 0])["status"] == "UNKNOWN"


def test_outputs_carry_no_investment_instruction_keys(ledger):
    R.assert_no_forbidden_keys(R.plan(ledger, {"target": "market.implied_growth", "givens": ["firm.enterprise_value", "firm.fcf_path"], "market": "US"}))
    with pytest.raises(ValueError):
        R.assert_no_forbidden_keys({"nested": [{"weight": 0.2}]})


def test_context_packet_carries_evidence_as_labelled_context(ledger):
    q = {"target": "equity.stock_excess_return", "givens": ["firm.operating_income"], "market": "KR", "industry": "semiconductor"}
    p = R.context_packet(ledger, q)
    assert p["planStatus"] == "HOLD" and "RP-018" in {c["id"] for c in p["cards"]}
    assert all(c["evidenceRole"] == "CONTEXT_NOT_TRANSFER_COEFFICIENT" for c in p["cards"])
    assert all("counterEvidence" in c and "uncertainty" in c and "sourceAccess" in c for c in p["cards"])


def test_committed_results_match_a_fresh_synthetic_run(tmp_path):
    from research.reasoning_primitives_v1 import semiconductor_source_only as S
    fresh = json.loads(json.dumps(S.synthetic_demo(), ensure_ascii=False))
    committed = json.loads((DIR / "results/synthetic-demo.json").read_text(encoding="utf-8"))
    assert fresh == committed


def test_mutating_a_copy_does_not_touch_the_loaded_ledger(ledger):
    doc = copy.deepcopy(ledger.doc)
    doc["cards"][0]["use"] = "IDENTITY_CALC"
    assert ledger.cards["RP-001"]["use"] == "CONTEXT_ONLY"


# ------------------------------------------------- review additions (#395 comments)


def test_peer_disclosure_card_is_hypothesis_only_in_scope_and_refused_out_of_scope(ledger):
    q = {"target": "firm.revenue_growth_same_q", "market": "KR",
         "givens": ["industry.peer_early_revenue_growth", "market.early_revenue_growth", "firm.revenue_growth_prior_q"]}
    assert R.plan(ledger, {**q, "industry": "financials"})["status"] == "HYPOTHESIS_ONLY"
    out = R.plan(ledger, {**q, "industry": "semiconductor"})
    assert out["status"] == "UNKNOWN" and {"card": "RP-026", "reason": "SCOPE_MISMATCH"} in out["trace"]["rejected"]
    assert any("삼성SDI" in x for x in ledger.cards["RP-026"]["counterEvidence"])


def test_priced_in_constraint_is_not_stated_as_proven(ledger):
    c = ledger.cards["RP-018"]
    assert "대부분 반영돼 있었다" not in c["economicMeaning"]
    assert c["audit"]["verdict"] == "CORRECTED" and c["audit"]["priorVersion"] == 2


# ------------------------------------- non-author review 7256345969: adversarial regressions


def test_partial_inputs_are_not_card_exists(ledger):
    r = R.evaluate_proposed_link(ledger, ["firm.volume"], "firm.revenue", "US", "machinery")
    assert r["verdict"] == "CARD_INCOMPLETE_INPUTS"
    assert r["cards"][0]["card"] == "RP-022" and r["cards"][0]["missingInputs"] == ["firm.asp"]
    full = R.evaluate_proposed_link(ledger, ["firm.volume", "firm.asp"], "firm.revenue", "US", "machinery")
    assert full["verdict"] == "CARD_EXISTS" and full["cards"][0]["conditionsUnchecked"]


def test_unspecified_scope_cannot_establish_applicability(ledger):
    c = ledger.cards["RP-026"]
    assert R.scope_check(c, "KR", None) == "SCOPE_INDUSTRY_UNSPECIFIED"
    assert R.scope_check(c, None, "financials") == "SCOPE_MARKET_UNSPECIFIED"
    assert R.scope_check(c, "KR", "financials") is None
    top = ledger.cards["RP-004"]
    assert R.scope_check(top, "KR", "financials") == "SCOPE_UNIVERSE_UNSPECIFIED"
    assert R.scope_check(top, "KR", None, "top120") is None
    assert R.scope_check(top, "KR", None, "kosdaq150") == "SCOPE_UNIVERSE_MISMATCH"


def test_out_of_scope_constraint_is_precaution_not_refutation(ledger):
    kr = R.evaluate_proposed_link(ledger, ["risk.credit_vix_signal"], "risk.drawdown_entry_prob", "KR", "market")
    assert kr["verdict"] != "REJECTED"
    assert [p["by"] for p in kr["precautionaryConstraints"]] == ["RP-009"]
    us = R.evaluate_proposed_link(ledger, ["risk.credit_vix_signal"], "risk.drawdown_entry_prob", "US", "market")
    assert us["verdict"] == "REJECTED" and us["blockedBy"][0]["by"] == "RP-009"


def test_plan_checks_edge_metadata_and_validator_flags_it():
    led = _ledger([_card("I1", ["a"], "b"), _card("I2", ["b"], "c")], {"a": "firm", "b": "firm", "c": "firm"})
    led.cards["I2"]["inputs"][0]["unit"] = "pct"
    r = R.plan(led, {"target": "c", "givens": ["a"]})
    assert r["status"] == "UNKNOWN"
    assert any(x["reason"].startswith("LINK_INCOMPATIBLE:b:UNIT_MISMATCH") for x in r["trace"]["rejected"])
    assert "I2:NON_CANONICAL_VARIABLE_METADATA:b" in R.validate_ledger(led)


def test_horizon_filter_runs_before_path_choice():
    # Preferred path (one identity) is too long; the feasible alternative must still be found.
    led = _ledger([_card("A1", ["a"], "c", horizon=(500, 600)),
                   _card("B1", ["a"], "b", horizon=(10, 20)), _card("B2", ["b"], "c", horizon=(10, 20))],
                  {"a": "firm", "b": "firm", "c": "firm"})
    assert R.plan(led, {"target": "c", "givens": ["a"]})["trace"]["used"] == ["A1"]
    r = R.plan(led, {"target": "c", "givens": ["a"], "horizonDays": [0, 60]})
    assert r["status"] == "COMPUTABLE_EXACT" and r["trace"]["used"] == ["B1", "B2"]


def test_public_partial_semis_inputs_recorded_as_not_admitted(ledger):
    c = ledger.cards["RP-025"]
    assert "SKH6K" in c["sources"]
    assert any("적격화된(admitted) 입력 부재" in x for x in c["dataLimits"])


# ------------------------------------------------- RP-025 correction (GPT relay #292 7278146892)


def _skh_evidence():
    return json.loads((DIR / "results/skhynix-product-revenue-sec.json").read_text(encoding="utf-8"))


def test_skhynix_product_revenue_reconciles_within_and_across_filings():
    e = _skh_evidence()
    s, prods = e["stated"], ("DRAM", "NAND", "Others", "Total")
    for col, v in s.items():
        assert v["DRAM"] + v["NAND"] + v["Others"] == v["Total"], col
    # 2026Q1 stated in the 424B4 equals H1 (Q2 6-K) minus Q2: two different filings.
    assert s["2026Q1"]["src"] != s["2026H1"]["src"]
    for p in prods:
        assert s["2026H1"][p] - s["2026Q2"][p] == s["2026Q1"][p]
        assert s["2026M9"][p] - s["2026H1"][p] == s["2026Q3"][p]
        assert s["2025H1"][p] - s["2025Q2"][p] == s["2025Q1"][p]
        assert s["FY2025"][p] - s["2025M9"][p] == e["derivedNotStated"]["2025Q4"][p]
    # The issuer's own one-million rounding in 2025 nine months is recorded, not smoothed.
    got = [s["2025M9"][p] - s["2025Q3"][p] - s["2025H1"][p] for p in prods]
    assert got == e["reconciliation"]["crossPeriod"]["2025M9-2025Q3-2025H1"] == [0, -1, 1, 0]
    inc = e["statedIncome2026Q3"]
    assert inc["revenue"] - inc["costOfSales"] - inc["sellingAndAdmin"] == inc["operatingProfit"]
    assert inc["costOfSales"] + inc["sellingAndAdmin"] == inc["byNature"]["total"]
    assert e["forecastProduced"] is False
    R.assert_no_forbidden_keys(e)


def test_rp025_v3_preserves_v2_byte_identity_in_history(ledger):
    c = copy.deepcopy(ledger.cards["RP-025"])
    assert c["version"] == 3
    h = c["revisionHistory"][0]
    prior = {k: v for k, v in c.items() if k not in ("fieldAdmission", "revisionHistory")}
    prior["version"] = 2
    prior["dataLimits"] = list(prior["dataLimits"])
    i = next(i for i, x in enumerate(prior["dataLimits"]) if x.startswith("공개 정보 부재가 아니라"))
    prior["dataLimits"][i] = h["supersededDataLimit"]
    prior["missingNote"] = h["supersededMissingNote"]
    prior["sources"] = h["supersededSources"]
    canon = json.dumps(prior, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    assert hashlib.sha256(canon).hexdigest() == h["cardSha256Canonical"]
    assert "DRAM/NAND 매출 금액은 없고" in h["supersededDataLimit"]
    # Industry-scope gap stays: one firm located, Samsung DS is not memory-only.
    assert "firm.segment_revenue_memory" in c["missingVariables"]
    assert c["fieldAdmission"]["firm.segment_revenue_memory"]["pitEligibleHistorical"].startswith("NONE")
    assert ledger.doc["sources"]["SKH6K"]["supersededAccess"].startswith("PRIMARY_PARTIAL 2026-11-29")


def test_semiconductor_chain_row_keeps_superseded_state():
    from research.reasoning_primitives_v1 import semiconductor_source_only as S
    row = next(r for r in S.CHAIN if r["link"] == "산업 수출 -> 기업 메모리 매출")
    assert row["status"] == "PARTIAL_LOCATED_ONE_FIRM"
    assert row["superseded"]["status"] == "SOURCE_BLOCKED"
    committed = json.loads((DIR / "results/semiconductor-source-only.json").read_text(encoding="utf-8"))
    assert next(r for r in committed["chain"] if r["link"] == row["link"]) == json.loads(json.dumps(row, ensure_ascii=False))
