"""Integrated Investment Decision Tool v1: join reproduction, determinism, corrected rules, role map, runner gates."""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "research/integrated_decision_tool_v1"
MANIFEST = TOOL / "manifest-20261209.json"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


DECIDE = _load("idt_decide", TOOL / "decide.py")
ROLEMAP = _load("idt_rolemap", TOOL / "build_role_map.py")
RUNNER = _load("idt_runner", TOOL / "backtest_runner.py")
POLICY = json.loads((TOOL / "policy-v1.json").read_text())
AS_OF = "2026-12-09"


# ---------------------------------------------------------------- join port reproduces #423
def test_join_port_reproduces_committed_423_output():
    m = json.loads(MANIFEST.read_text())
    k = DECIDE.parse(ROOT / m["inputs"]["krGroupBook"])
    u = DECIDE.parse(ROOT / m["inputs"]["usGroupBook"])
    notes = json.loads((ROOT / m["inputs"]["economicNotes"]).read_text())["notes"]
    got = DECIDE.join_candidates(k, u, notes)
    want = json.loads((ROOT / "research/investment_opportunities_v1/evidence-linked-candidates-20261209.json").read_text())
    assert got["kr"] == want["kr"]
    assert got["us"] == want["us"]


# ---------------------------------------------------------------- determinism
def test_same_manifest_reproduces_committed_output_byte_for_byte():
    out = DECIDE.run(MANIFEST)
    text = json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    assert text == (TOOL / "out-20261209/decisions.json").read_text()
    assert DECIDE.report(out) == (TOOL / "out-20261209/DECISIONS-ko.md").read_text()
    assert DECIDE.run(MANIFEST) == out


def test_every_input_is_hashed_and_no_absolute_path_is_recorded():
    out = DECIDE.run(MANIFEST)
    for v in out["inputs"].values():
        assert len(v["sha256"]) == 64 and not v["path"].startswith("/")


# ---------------------------------------------------------------- corrected decision rules (GPT 7538529263)
def _rec(region="KR", legs=("ocf_me", "ret_12_1"), mom=-0.3, member=True):
    return {"ticker": "SYN_A", "name": "SYN_A", "region": region, "groupMember": member, "groupWeight": 0.01,
            "legs": list(legs), "validLegs": list(legs), "invalidLegs": [], "mom121": mom, "cluster": None}


def _th(status, suff="PARTIAL_SECONDARY_SOURCES", falsifiers=()):
    return {"ticker": "SYN_A", "status": status, "evidenceSufficiency": suff, "conditions": ["c"],
            "falsifiers": list(falsifiers), "validUntil": "2027-01-01", "nextEvent": None}


def test_negative_price_direction_is_an_attribute_not_a_cap():
    row = DECIDE.decide_row(_rec(mom=-0.45), _th("CONDITIONAL"), POLICY, set(), set(), AS_OF)
    assert row["directBook"]["level"] == 2
    assert any(c["ref"] == "#408" and c["kind"] == "ATTRIBUTE" for c in row["counterEvidence"])


def test_independent_thesis_with_sufficient_evidence_can_reach_buy():
    row = DECIDE.decide_row(_rec(legs=(), member=False, mom=None), _th("SUPPORT", "SUFFICIENT"), POLICY, set(), set(), AS_OF)
    assert row["directBook"]["level"] == 1 and row["directBook"]["action"] == "BUY_ADD"
    assert row["directBook"]["independentThesis"] is True
    assert not any(c["ref"] == "#409" for c in row["counterEvidence"])


def test_support_without_primary_source_sufficiency_stays_conditional():
    row = DECIDE.decide_row(_rec(), _th("SUPPORT"), POLICY, set(), set(), AS_OF)
    assert row["directBook"]["level"] == 2


def test_reconciliation_reuses_economic_facts_by_id_and_keeps_future_events_separate():
    original = "Open the filing and estimate the eventual payout"
    thesis = {**_th("SUPPORT", "SUFFICIENT"), "conditions": [original], "conditionTypes": ["FACT_VERIFICATION"]}
    index = {"SYN_A": thesis}
    definition = {"id": "balance.common_units", "value": 52, "unit": "shares", "period": "2026Q3",
                  "availableOn": "2026-11-02", "source": "https://example.com/quarterly", "state": "VERIFIED"}
    item = {"facts": [definition], "note": "decompose the prior condition", "bindings": {"0": {
        "conditionSha256": DECIDE.condition_digest(original), "replaces": [
            {"kind": "FACT_VERIFICATION", "text": "Observed common units", "factIds": ["balance.common_units"]},
            {"kind": "FUTURE_EVENT", "text": "Board declares the payout", "factIds": []}]}}}
    bundle = {"schema": "decision-fact-reconciliation-v1", "asOf": AS_OF, "companies": {"SYN_A": item}}
    DECIDE.apply_fact_reconciliation(index, bundle, AS_OF)
    assert index["SYN_A"]["conditions"] == ["Board declares the payout"]
    assert DECIDE.direct_level(index["SYN_A"], POLICY, AS_OF)[0] == 1

    misses = copy.deepcopy(bundle)
    misses["companies"]["SYN_A"]["facts"][0]["state"] = "UNVERIFIED"
    index = {"SYN_A": thesis}
    DECIDE.apply_fact_reconciliation(index, misses, AS_OF)
    assert DECIDE.direct_level(index["SYN_A"], POLICY, AS_OF)[0] == 2

    with pytest.raises(ValueError, match="Stale legacy condition"):
        DECIDE.apply_fact_reconciliation({"SYN_A": {**thesis, "conditions": ["changed"]}}, bundle, AS_OF)
    future = copy.deepcopy(bundle)
    future["companies"]["SYN_A"]["facts"][0]["availableOn"] = "2026-12-10"
    with pytest.raises(ValueError, match="Unusable primary fact"):
        DECIDE.apply_fact_reconciliation({"SYN_A": thesis}, future, AS_OF)


def test_triggered_falsifier_exits_a_held_name_and_unknown_never_triggers():
    f = {"id": "F", "metric": "m", "comparator": "<", "threshold": 5, "unit": "", "source": "", "checkAt": ""}
    held = {"SYN_A"}
    obs = {"observed": 3, "observedDisclosedOn": "2026-11-01"}
    hit = DECIDE.decide_row(_rec(), _th("CONDITIONAL", falsifiers=[{**f, **obs, "onCross": "WITHDRAW"}]), POLICY, held, set(), AS_OF)
    assert hit["directBook"]["level"] == 5 and hit["directBook"]["action"] == "EXIT"
    # a REVIEW falsifier crossing sends the name back for re-analysis; it is not a withdrawal
    rev = DECIDE.decide_row(_rec(), _th("CONDITIONAL", falsifiers=[{**f, **obs, "onCross": "REVIEW"}]), POLICY, held, set(), AS_OF)
    assert rev["directBook"]["level"] != 5 and rev["directBook"]["reviewRequired"] is True
    unknown = DECIDE.decide_row(_rec(), _th("CONDITIONAL", falsifiers=[{**f, "observed": None}]), POLICY, held, set(), AS_OF)
    assert unknown["directBook"]["action"] == "HOLD"
    assert unknown["directBook"]["falsifiers"][0]["state"] == "UNKNOWN"


def test_reentry_after_exit_requires_level_one():
    ex = {"SYN_A"}
    assert DECIDE.decide_row(_rec(), _th("SUPPORT", "SUFFICIENT"), POLICY, set(), ex, AS_OF)["directBook"]["action"] == "REENTER"
    assert DECIDE.decide_row(_rec(), _th("CONDITIONAL"), POLICY, set(), ex, AS_OF)["directBook"]["action"] == "OBSERVE_UNTIL_CONDITIONS"


def test_negative_economic_review_never_removes_a_group_member():
    out = DECIDE.run(MANIFEST)
    kepco = next(r for r in out["rows"] if r["ticker"] == "015760.KS")
    assert kepco["directBook"]["level"] == 5
    assert kepco["groupBook"] == {"member": True, "action": "FOLLOW_GROUP_REBALANCE", "route": "KR_K4_GROUP",
                                  "researchSetOnly": None}


# ---------------------------------------------------------------- acceptance cases from the Codex review (c077cf91)
def test_us_group_comparator_is_exactly_the_100_replica_rows_and_nasdaq_only_names_are_research_set():
    m = json.loads(MANIFEST.read_text())
    sp = DECIDE.parse(ROOT / m["inputs"]["usGroupBook"])["books"]["SPMO_REPLICA_SP500"]["weights"]
    out = DECIDE.run(MANIFEST)
    us = {r["ticker"]: r for r in out["rows"] if r["region"] == "US"}
    members = {t: r["groupWeight"] for t, r in us.items() if r["groupBook"]["member"]}
    assert members == {t: w for t, w in sp.items() if w > 0} and len(members) == 100
    research = sorted(t for t, r in us.items() if r["groupBook"]["researchSetOnly"])
    assert research == ["AAPL", "ADI", "ADP", "CCEP", "COST", "CTAS", "DXCM", "FTNT", "MDLZ", "REGN", "SBUX", "STX", "WDC"]
    for t in research:
        assert us[t]["groupBook"]["action"] is None and us[t]["directBook"]["action"] != "GROUP_ONLY"
    shadow = RUNNER.shadow(TOOL / "out-20261209/decisions.json")
    assert not set(research) & set(shadow["paths"]["QUANT_ONLY"]["members"])
    assert set(members) <= set(shadow["paths"]["QUANT_ONLY"]["members"])


def test_amd_disclosed_inventory_falsifier_applies_with_its_dates():
    th = json.loads((TOOL / "theses-20261209.json").read_text())
    amd = th["theses"]["AMD"] if isinstance(th["theses"], dict) else next(x for x in th["theses"] if x["ticker"] == "AMD")
    f = DECIDE.falsifier_state(next(x for x in amd["falsifiers"] if x["id"] == "AMD-F1"), AS_OF)
    assert f["state"] == "TRIGGERED" and f["observed"] == 35.37
    assert (f["observedPeriodEnd"], f["observedDisclosedOn"], f["ruleEffectiveFrom"]) == ("2026-09-26", "2026-11-04", "2026-12-09")
    assert f["knownBeforeRule"] is True
    out = DECIDE.run(MANIFEST)
    row = next(r for r in out["rows"] if r["ticker"] == "AMD")
    assert row["directBook"]["level"] != 1  # REVIEW: re-analysis before any buy
    assert row["groupBook"]["member"] is True  # the group book is untouched by a direct-book falsifier


def test_observation_not_yet_public_is_not_used_and_undated_value_is_refused():
    f = {"id": "F", "comparator": ">", "threshold": 25, "observed": 35, "observedDisclosedOn": "2026-11-04"}
    assert DECIDE.falsifier_state(f, "2026-11-03") == {"id": "F", "state": "UNKNOWN", "pendingObservationDisclosedOn": "2026-11-04"}
    assert DECIDE.falsifier_state(f, "2026-11-04")["state"] == "TRIGGERED"
    with pytest.raises(ValueError):
        DECIDE.falsifier_state({**f, "observedDisclosedOn": None}, "2026-12-09")


def test_every_conditional_name_has_a_valid_until_and_next_event():
    out = DECIDE.run(MANIFEST)
    lvl2 = [r for r in out["rows"] if r["directBook"]["level"] == 2]
    assert lvl2 and all(r["directBook"]["validUntil"] and r["directBook"]["nextEvent"] for r in lvl2)


def test_accounting_unsuitability_blocks_only_that_leg():
    out = DECIDE.run(MANIFEST)
    rows = {r["ticker"]: r for r in out["rows"]}
    for t, r in rows.items():
        if r["region"] == "KR" and r.get("accountingClass") == "BANK" and "ret_12_1" in (r.get("legs") or []):
            assert "ret_12_1" in r["validLegs"]
            assert not any(x == "ocf_me" for x in r["validLegs"])
            break
    else:
        pytest.fail("no bank with a momentum leg in the committed book")


def test_review_queue_covers_both_markets_and_excludes_reviewed_names():
    out = DECIDE.run(MANIFEST)
    reviewed = {r["ticker"] for r in out["rows"] if r["directBook"]["level"] is not None}
    for region in ("KR", "US"):
        q = out["reviewQueue"][region]
        assert len(q) == 15 and not ({x["ticker"] for x in q} & reviewed)


def test_policy_declares_unestablished_choices_as_hypotheses():
    for key in ("onePerCluster", "sellThresholds"):
        assert POLICY["hypothesisChoices"][key]["strength"] == "HYPOTHESIS"
    assert POLICY["hypothesisChoices"]["targetWeights"]["strength"] == "DEFERRED_TO_ALLOCATION_CYCLE"
    for key in ("compositeScore", "fixedNameCount", "requiredLegCount", "positiveMomentumRequirement",
                "unconditionalIndustryNeutrality", "marketDirectionAsBasis"):
        assert key in POLICY["forbidden"]


def test_theses_carry_required_fields_and_dated_sources():
    th = json.loads((TOOL / "theses-20261209.json").read_text())
    deep = [t for t in th["theses"] if t["reviewDepth"] == "DEEP"]
    assert sum(t["market"] == "KR" for t in deep) >= 10 and sum(t["market"] == "US" for t in deep) >= 10
    for t in deep:
        for f in POLICY["thesisTemplate"]["required"]:
            assert t.get(f), (t["ticker"], f)
        assert all(s["published"] and s["url"].startswith("https://") for s in t["sources"])
        assert t["referencePrice"]["date"] and t["referencePrice"]["value"] > 0
    blob = json.dumps(th)
    assert "claude-" not in blob.lower() or "claude.ai/code" in blob  # no model identifier in artifacts


# ---------------------------------------------------------------- role map
def test_role_map_reproduces_and_covers_required_scope():
    index = json.loads((TOOL / "pr-index.json").read_text())
    manual = json.loads((TOOL / "roles-manual.json").read_text())
    triage = json.loads((TOOL / "roles-triage-106.json").read_text())
    out = ROLEMAP.build(index, manual, triage)
    assert json.dumps(out, ensure_ascii=False, indent=1) + "\n" == (TOOL / "research-role-map.json").read_text()
    s = out["summary"]
    assert s["missingRequiredPrs"] == [] and s["missingRequiredFamilies"] == [] and s["unresolvedAppliedAt"] == []
    assert s["keywordUnreviewed"] == 0 and s["triageReviewed"] == len(triage["entries"])
    assert sum(s["byCategory"].values()) == s["manualUnits"] + s["triageReviewed"]
    assert index["count"] == len(index["prs"]) and index["prs"][-1]["n"] >= 424


def test_role_map_rejects_refuted_study_as_discovery_and_bad_reference():
    manual = json.loads((TOOL / "roles-manual.json").read_text())
    index = json.loads((TOOL / "pr-index.json").read_text())
    bad = copy.deepcopy(manual)
    e = next(x for x in bad["entries"] if x["registryCategory"] == "A")
    e["role"] = "DISCOVERY"
    with pytest.raises(ValueError):
        ROLEMAP.build(index, bad)
    assert ROLEMAP.resolve_applied("policy-v1.json#forbidden.compositeScore")
    assert ROLEMAP.resolve_applied("policy-v1.json#counterEvidence.#406")
    assert not ROLEMAP.resolve_applied("policy-v1.json#forbidden.noSuchKey")
    assert not ROLEMAP.resolve_applied("decide.py:no_such_function")


# ---------------------------------------------------------------- backtest runner gates
def test_execute_refuses_a_second_run_or_a_run_without_matching_authorization():
    # Before approval there is no authorization file; after the one approved run the lock exists and the protocol
    # records the result, so the pinned hashes no longer match. Either way a further execute must refuse.
    if RUNNER.AUTH_PATH.exists():
        assert RUNNER.LOCK_PATH.exists()
    with pytest.raises(SystemExit, match="REFUSED"):
        RUNNER.execute("HEAD", "2016-01-01", None)


def test_synthetic_engine_is_point_in_time_and_deterministic():
    p = RUNNER.SyntheticProvider(n_names=40, n_months=18, seed=3)
    a = RUNNER.replay(p, p.months, "INTEGRATED_K4_LEG_BLOCK", p.classes)
    # Corrupting every FUTURE return leaves every earlier weight decision unchanged.
    q = RUNNER.SyntheticProvider(n_names=40, n_months=18, seed=3)
    for month in q.months[10:]:
        q._rets[month] = {t: 9.9 for t in q.tickers}
    b = RUNNER.replay(q, q.months, "INTEGRATED_K4_LEG_BLOCK", q.classes)
    assert a["turnover"][:10] == b["turnover"][:10]
    assert [x["nav"] for x in a["path"][:10]] == [x["nav"] for x in b["path"][:10]]
    assert RUNNER.synthetic() == RUNNER.synthetic()


def test_leg_block_removes_only_accounting_legs():
    p = RUNNER.SyntheticProvider(n_names=30, n_months=2, seed=1)
    c = p.chars(p.months[0])
    blocked = RUNNER.block_invalid_legs(c, p.classes)
    bank = [t for t, k in p.classes.items() if k == "BANK"][0]
    row = blocked[blocked.ticker == bank].iloc[0]
    assert np.isnan(row.ocf_me) and np.isnan(row.ope_be) and not np.isnan(row.ret_12_1)


def test_readiness_reads_no_values(monkeypatch):
    opened = []
    real = Path.read_text

    def spy(self, *a, **k):
        opened.append(str(self))
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", spy)
    out = RUNNER.readiness("HEAD")
    assert out["readValues"].startswith("NONE")
    assert all(("ledger/" not in f) for f in opened)


# ---------------------------------------------------------------- portfolio state, allocation, agent analyses
PF = _load("idt_portfolio_t", TOOL / "portfolio.py")
ALLOC = _load("idt_allocate_t", TOOL / "allocate.py")
ANALYZE = _load("idt_analyze_t", TOOL / "analyze.py")


def test_rebalance_conserves_value_net_of_costs_and_taxes():
    st = PF.State(region="US", cash=0.0)
    st.positions["AAA"] = PF.Position(100, 10.0)  # cost basis 10, price 20 -> taxable gain on sale
    prices = {"AAA": 20.0, "BBB": 50.0}
    res = PF.rebalance(st, {"BBB": 0.99}, prices, AS_OF, band=0.0, cash_reserve=0.01)
    new = res["state"]
    assert new.positions.get("AAA") is None or new.positions["AAA"].qty == 0
    assert res["taxEstimate"] > 0  # US realised gain is taxed (research assumption 22%)
    assert abs(new.value(prices) - (2000 - res["tradingCost"] - res["taxEstimate"])) < 1e-6
    assert new.cash >= 0


def test_korean_sell_tax_applies_to_stocks_not_etfs_and_unpriced_holding_raises():
    stock, etf = PF.cost_rates("KR", AS_OF, False), PF.cost_rates("KR", AS_OF, True)
    assert stock["sellTax"] > 0 and etf["sellTax"] == 0
    st = PF.State(region="KR", cash=0.0, positions={"X": PF.Position(1, 1.0)})
    with pytest.raises(KeyError):
        st.value({})  # a held name without a price is never valued at zero


def test_no_trade_band_skips_small_trades_but_never_a_full_exit():
    st = PF.State(region="KR", cash=10_000.0, positions={"069500.KS": PF.Position(100, 900.0),
                                                         "OLD": PF.Position(1, 100.0)})
    prices = {"069500.KS": 900.0, "OLD": 100.0}
    v = st.value(prices)
    res = PF.rebalance(st, {"069500.KS": 90_000 / v + 0.001}, prices, AS_OF, band=0.005, cash_reserve=0.0)
    tickers = {o["ticker"]: o for o in res["orders"]}
    assert "069500.KS" not in tickers  # inside the band
    assert tickers["OLD"]["side"] == "SELL"  # full exit is executed even though it is tiny


def test_etf_gate_uses_the_theses_own_arithmetic_and_refuses_text_scenarios():
    alloc = POLICY["allocation"]
    th = {"scenarioGrid": [{"name": "bear", "horizonMonths": 12, "impliedTotalReturn": -0.2},
                           {"name": "base", "horizonMonths": 12, "impliedTotalReturn": 0.30},
                           {"name": "bull", "horizonMonths": 12, "impliedTotalReturn": 0.6}]}
    ok = ALLOC.etf_comparison(th, "KR", AS_OF, alloc)
    assert ok["passes"] and ok["hurdle"] > alloc["etfReferenceReturn"]["KR"] + alloc["evidenceMargin"]
    th["scenarioGrid"][1]["impliedTotalReturn"] = 0.05
    assert not ALLOC.etf_comparison(th, "KR", AS_OF, alloc)["passes"]
    assert not ALLOC.etf_comparison({"scenarios": {"base": "text"}}, "KR", AS_OF, alloc)["passes"]


def test_model_portfolio_targets_sum_to_one_and_conditional_names_are_not_bought():
    ctx = ALLOC.context(MANIFEST)
    for region, cap in (("KR", 100_000_000), ("US", 30_000)):
        tg = ALLOC.build_targets(region, cap, ctx, held_direct={})
        assert abs(sum(tg["targets"].values()) + ctx["alloc"]["cashReserve"] - 1) < 1e-9
        lvl2 = {t for t, r in ctx["rows"].items() if r["region"] == region and r["directBook"]["level"] == 2}
        assert not lvl2 & set(tg["direct"])
        assert all(w <= ctx["alloc"]["directNameMax"] + 1e-12 for w in tg["direct"].values())
    # a held direct name without a fresh thesis is kept, not sold for missing information (#202)
    held = next(t for t, r in ctx["rows"].items() if r["region"] == "KR" and r["directBook"]["level"] == 3)
    tg = ALLOC.build_targets("KR", 100_000_000, ctx, held_direct={held: 0.03})
    assert tg["direct"].get(held) == 0.03


def test_k4_sleeve_capacity_rule_is_measured_not_assumed():
    ctx = ALLOC.context(MANIFEST)
    small = ALLOC.build_targets("KR", 10_000_000, ctx, held_direct={})
    big = ALLOC.build_targets("KR", 300_000_000, ctx, held_direct={})
    assert small["strategyWeight"] == 0.0 and small["strategySleeveDeviation"] > POLICY["allocation"]["sleeveMaxDeviation"]
    assert big["strategySleeveDeviation"] < small["strategySleeveDeviation"]


def _analysis(**kw):
    a = {k: None for k in ANALYZE.REQUIRED}
    a.update({"ticker": "SYN", "name": "syn", "asOf": AS_OF, "status": "CONDITIONAL",
              "evidenceSufficiency": "PARTIAL_SECONDARY_SOURCES",
              "priceRef": {"close": 100.0, "date": AS_OF},
              "scenarioGrid": [{"name": n, "horizonMonths": 12, "metric": "eps", "metricValue": 10.0, "multiple": m,
                                "netCashPerShare": 0.0, "cumulativeDistributionsPerShare": 0.0, "impliedPrice": 10.0 * m,
                                "impliedTotalReturn": 10.0 * m / 100 - 1} for n, m in (("bear", 8), ("base", 11), ("bull", 14))],
              "falsifiers": [{"id": "F1", "metric": "m", "comparator": "<", "threshold": 1, "thresholdBasis": "ANALYST_HYPOTHESIS",
                              "onCross": "REVIEW", "observed": None}],
              "sources": [{"url": "https://example.invalid/a", "published": "2026-12-01", "primary": False}]})
    a.update(kw)
    return a


def test_agent_analysis_validation_checks_arithmetic_dates_and_sufficiency():
    good = _analysis()
    errs = ANALYZE.validate(good, AS_OF)
    assert not [e for e in errs if "scenario" in e or "source" in e or "falsifier" in e], errs
    bad = copy.deepcopy(good)
    bad["scenarioGrid"][1]["impliedTotalReturn"] = 0.9  # does not follow from its own inputs
    assert any("scenario" in e for e in ANALYZE.validate(bad, AS_OF))
    late = _analysis(sources=[{"url": "https://example.invalid/b", "published": "2026-12-10", "primary": True}])
    assert any("after asOf" in e for e in ANALYZE.validate(late, AS_OF))
    undated = _analysis()
    undated["falsifiers"][0]["observed"] = 0.5
    assert any("without disclosure date" in e for e in ANALYZE.validate(undated, AS_OF))
    suff = _analysis(evidenceSufficiency="SUFFICIENT")
    assert any("primary" in e for e in ANALYZE.validate(suff, AS_OF))


def test_metrics_mdd_counts_initial_capital_and_sortino_uses_downside_deviation():
    run = {"path": [{"month": f"2020-{m:02d}", "ret": r} for m, r in zip(range(1, 5), (-0.10, 0.05, 0.05, 0.02))],
           "turnover": [1, 0, 0, 0], "cost": [0, 0, 0, 0], "effectiveN": [5] * 4, "maxWeight": [0.2] * 4}
    m = RUNNER.metrics(run)
    assert abs(m["mdd"] - (-0.10)) < 1e-12  # the first-period loss from the initial NAV of 1.0
    r = np.array([-0.10, 0.05, 0.05, 0.02])
    dd = np.sqrt(np.mean(np.minimum(r, 0) ** 2))
    assert abs(m["sortino"] - r.mean() / dd * np.sqrt(12)) < 1e-9


def test_a_held_name_without_a_return_blocks_the_path_instead_of_zero():
    p = RUNNER.SyntheticProvider(n_names=30, n_months=6, seed=2)
    w = RUNNER.target_weights(p.chars(p.months[2]), "QUANT_ONLY_K4", p.classes)
    gone = next(iter(w))
    del p._rets[p.months[2]][gone]
    run = RUNNER.replay(p, p.months, "QUANT_ONLY_K4", p.classes)
    assert run["blocked"] and gone in run["firstFailure"]["names"] and len(run["path"]) == 2
    assert RUNNER.metrics(run)["blocked"] is True


def test_triage_rejects_an_entry_with_both_or_neither_reference():
    index = json.loads((TOOL / "pr-index.json").read_text())
    manual = json.loads((TOOL / "roles-manual.json").read_text())
    triage = json.loads((TOOL / "roles-triage-106.json").read_text())
    bad = copy.deepcopy(triage)
    bad["entries"][0]["appliedAt"], bad["entries"][0]["unusedReason"] = None, None
    with pytest.raises(ValueError):
        ROLEMAP.build(index, manual, bad)


def test_suspended_name_is_marked_at_its_last_trade_and_a_terminated_name_blocks():
    import pandas as pd
    p = RUNNER.RealKRProvider.__new__(RUNNER.RealKRProvider)
    idx = pd.to_datetime(["2016-01-04", "2016-01-05", "2016-03-02"])
    p.frames = {"A": pd.DataFrame({"Close": [100.0, 110.0, 121.0]}, index=idx)}
    assert p.mark_date("A", "2016-02-01") == pd.Timestamp("2016-01-05")  # halted on the date: last trade, no look-ahead
    assert p.mark_date("A", "2016-01-03") is None
    assert p.mark_date("A", "2016-06-30") is None  # never trades again after the date: blocks
    p.frames["B"] = pd.DataFrame({"Close": [10.0, 12.0]}, index=pd.to_datetime(["2016-01-04", "2017-10-30"]))
    assert p.mark_date("B", "2016-10-04") == pd.Timestamp("2016-01-04")  # long halt that later resumes: carried
    assert p.stale_marks(["A"], "2016-02-01") == 1


# ---------------------------------------------------------------- R3/R4 and the bound authorization (pre-outcome)
def _provider(terminal):
    import pandas as pd
    p = RUNNER.RealKRProvider.__new__(RUNNER.RealKRProvider)
    p.terminal, p.terminalEvents = terminal, []
    idx = pd.to_datetime(["2016-01-04", "2016-01-05", "2016-02-01", "2016-02-02", "2016-02-15"])
    p.calendar = pd.DatetimeIndex(sorted(set(idx) | {pd.Timestamp("2016-03-02"), pd.Timestamp("2016-03-03")}))
    p.frames = {"LIVE": pd.DataFrame({"Close": [100.0, 101.0, 105.0, 110.0, 111.0]}, index=idx).reindex(p.calendar).ffill(),
                "GONE": pd.DataFrame({"Close": [50.0, 50.0, 40.0, 40.0, 30.0]}, index=idx)}
    p.universe = {"2016-01-04": [{"ticker": "LIVE"}, {"ticker": "GONE"}]}
    return p


def test_execution_is_the_next_session_and_terminal_bounds_are_declared(monkeypatch):
    monkeypatch.setattr(RUNNER.BUILD, "split_adjusted_return", lambda f, a, b: f.loc[b, "Close"] / f.loc[a, "Close"] - 1)
    p = _provider("BLOCK")
    assert p.exec_date("2016-01-04") == "2016-01-05"  # never the close the book was computed from
    r = p.returns("2016-01-04", "2016-03-02")
    assert r["LIVE"] == pytest.approx(111.0 / 101.0 - 1) and r["GONE"] is None  # primary: blocks
    up = _provider("LAST_TRADE").returns("2016-01-04", "2016-03-02")
    assert up["GONE"] == pytest.approx(30.0 / 50.0 - 1)
    assert _provider("ZERO").returns("2016-01-04", "2016-03-02")["GONE"] == -1.0
    with pytest.raises(ValueError):
        RUNNER.RealKRProvider.__init__(RUNNER.RealKRProvider.__new__(RUNNER.RealKRProvider), terminal="MEAN")


def test_authorization_binds_ref_period_dependencies_and_one_shot(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    monkeypatch.setattr(RUNNER, "AUTH_PATH", auth)
    monkeypatch.setattr(RUNNER, "LOCK_PATH", tmp_path / "lock")
    good = {"protocolSha256": RUNNER.sha256(RUNNER.PROTOCOL_PATH), "runnerSha256": RUNNER.sha256(Path(RUNNER.__file__)),
            "dependencySha256": {str(Path(f).relative_to(ROOT)): RUNNER.sha256(Path(f)) for f in RUNNER.DEPENDENCIES},
            "refCommit": "abc", "start": "2016-01-01", "returnBasis": "A_PRICE_BOTH_SIDES"}
    auth.write_text(json.dumps(good))
    assert RUNNER.check_authorization("abc", "2016-01-01", tmp_path / "out.json")["refCommit"] == "abc"
    for k, bad in (("refCommit", "zzz"), ("start", "2017-01-01")):
        with pytest.raises(SystemExit, match=k):
            RUNNER.check_authorization(bad if k == "refCommit" else "abc", bad if k == "start" else "2016-01-01",
                                       tmp_path / "out.json")
    (tmp_path / "lock").write_text("{}")
    with pytest.raises(SystemExit, match="one-shot"):
        RUNNER.check_authorization("abc", "2016-01-01", tmp_path / "out.json")


# ---------------------------------------------------------------- policy v2 (hypotheses, Codex 7550900870 corrections)
MANIFEST_V2 = TOOL / "manifest-20261209-v2.json"


def _ctx_v2():
    return ALLOC.context(MANIFEST_V2)


def test_v2_direct_names_are_capped_overweights_and_untyped_or_fact_conditions_are_not_bought():
    ctx = _ctx_v2()
    a = ctx["alloc"]
    for region, cap in (("KR", 100_000_000), ("US", 30_000)):
        tg = ALLOC.build_targets(region, cap, ctx, held_direct={})
        assert abs(sum(tg["targets"].values()) + a["cashReserve"] - 1) < 1e-9
        assert sum(tg["direct"].values()) <= a["activeBudget"] + 1e-12
        assert all(w <= a["activeNameMax"] + 1e-12 for w in tg["direct"].values())
        for t in tg["direct"]:
            tier = ALLOC.sizing_tier(ctx["theses"][t], ctx["rows"].get(t))
            assert tier != "OTHER"
            if ctx["theses"][t]["status"] != "SUPPORT":  # a SUPPORT verdict lists remaining facts as follow-ups
                assert all(ty != "FACT_VERIFICATION" for ty, _, _ in ALLOC.open_conditions(ctx["theses"][t]))


def test_v2_sizing_tier_separates_unverified_facts_from_future_events():
    base = {"status": "CONDITIONAL", "evidenceSufficiency": "PARTIAL_SECONDARY_SOURCES", "conditions": ["a"]}
    assert ALLOC.sizing_tier({**base, "conditionTypes": ["FUTURE_EVENT"]}, None) == "CONDITIONAL_FUTURE_EVENTS_ONLY"
    assert ALLOC.sizing_tier({**base, "conditionTypes": ["FACT_VERIFICATION"]}, None) == "OTHER"
    assert ALLOC.sizing_tier(base, None) == "OTHER"  # v1 prose condition: cannot be told apart
    assert ALLOC.sizing_tier({**base, "status": "SUPPORT", "evidenceSufficiency": "SUFFICIENT"}, None) == "SUPPORT_SUFFICIENT"


def test_v2_held_k4_members_are_not_sold_for_an_implementation_limit():
    ctx = _ctx_v2()
    held = dict(list({t: 0.01 for t in ctx["k4"]}.items())[:29])
    tg = ALLOC.build_targets("KR", 10_000_000, ctx, held_direct={}, held_group=held)
    assert set(held) <= set(tg["targets"]) and tg["strategyWeight"] == pytest.approx(0.29)
    fresh = ALLOC.build_targets("KR", 10_000_000, ctx, held_direct={})
    assert fresh["strategyWeight"] == 0.0  # 1천만: neither full nor compact K4 is close enough to K4


def test_v2_compact_k4_only_within_the_declared_active_share():
    ctx = _ctx_v2()
    tg = ALLOC.build_targets("KR", 100_000_000, ctx, held_direct={})
    k4_names = set(ctx["k4"]) & set(tg["targets"])
    assert tg["strategyWeight"] == pytest.approx(0.30) and 0 < len(k4_names) < len(ctx["k4"])
    assert any("compact top-" in n for n in tg["notes"])


def test_no_knowledge_packet_carries_no_research():
    ctx = ANALYZE.context(MANIFEST)
    ANALYZE.ARM["knowledge"] = False
    try:
        pkt = ANALYZE.packet(ctx, "000270.KS")
        assert ANALYZE.record_dir(AS_OF).name == "v2-noknowledge"
    finally:
        ANALYZE.ARM["knowledge"] = True
    for k in ("researchKnowledge", "researchNotes", "priorThesis", "priorDecision", "quant", "industryMethodGuide"):
        assert k not in pkt
    assert pkt["priceRef"] == ANALYZE.packet(ctx, "000270.KS")["priceRef"]


def test_rerating_split_and_fact_checks_close_only_verified_public_facts():
    th = {"ticker": "SYN", "referencePrice": {"value": 100.0}, "currentImplied": {"impliedMultiple": 10.0},
          "scenarioGrid": [{"name": "base", "horizonMonths": 12, "metricValue": 10.0, "multiple": 15.0,
                            "netCashPerShare": 0.0, "cumulativeDistributionsPerShare": 0.0, "impliedTotalReturn": 0.5}]}
    rr = ALLOC.rerating(th)
    assert rr["atTodaysMultipleAnnualised"] == pytest.approx(0.0) and rr["dependent"]
    th["scenarioGrid"][0]["multiple"] = 100.0  # a different metric family (P/B vs P/E): no split is claimed
    assert ALLOC.rerating(th) is None
    base = {"ticker": "SYN", "status": "CONDITIONAL", "evidenceSufficiency": "PARTIAL_SECONDARY_SOURCES",
            "conditions": ["[FACT_VERIFICATION] net cash in the 10-Q", "[FUTURE_EVENT] 2027 guidance"],
            "conditionTypes": ["FACT_VERIFICATION", "FUTURE_EVENT"]}
    ALLOC.FACT_CHECKS.clear()
    assert ALLOC.sizing_tier(base, None) == "OTHER"
    ALLOC.FACT_CHECKS["SYN"] = [{"conditionPrefix": "net cash", "status": "UNRESOLVED"}]
    assert ALLOC.sizing_tier(base, None) == "OTHER"
    ALLOC.FACT_CHECKS["SYN"] = [{"conditionPrefix": "net cash", "status": "VERIFIED"}]
    assert ALLOC.sizing_tier(base, None) == "CONDITIONAL_FUTURE_EVENTS_ONLY"
    ALLOC.FACT_CHECKS["SYN"] = [{"conditionPrefix": "2027 guidance", "status": "CONTRADICTED"}]
    assert ALLOC.sizing_tier(base, None) == "OTHER"
    ALLOC.FACT_CHECKS.clear()


def test_v2_a_share_larger_than_its_target_stays_in_the_core_etf():
    ctx = _ctx_v2()
    tg = ALLOC.build_targets("KR", 10_000_000, ctx, held_direct={})
    assert "000660.KS" not in tg["direct"]
    assert any(r["ticker"] == "000660.KS" and "one share" in r["why"] for r in tg["rejected"])


class _DatedProvider:
    """Three names: A trades on the execution date, H is halted that day but trades later, T never trades again."""
    def exec_status(self, ticker, month):
        return {"A": "TRADES", "B": "TRADES", "H": "HALTED", "T": "TERMINATED"}[ticker]


def test_r5_untradable_targets_are_dropped_and_halted_holdings_frozen():
    p = _DatedProvider()
    w = RUNNER.executable_weights(p, "2017-01-02", {"A": 0.5, "T": 0.3, "H": 0.2}, {"H": 0.1, "B": 0.4})
    assert w["H"] == 0.1  # frozen at its drifted weight, not re-targeted to 0.2
    assert "T" not in w  # a name that never trades again cannot be bought
    assert abs(w["A"] - 0.9) < 1e-12 and abs(sum(w.values()) - 1.0) < 1e-12
    assert RUNNER.exec_status(object(), "X", "2017-01-02") == "TRADES"  # synthetic providers are unaffected


def test_r5_attempt_one_files_are_not_the_attempt_two_gate():
    assert RUNNER.AUTH_PATH.name.endswith("-attempt2.json") and RUNNER.LOCK_PATH.name.endswith("-attempt2.lock")


# ---------------------------------------------------------------- policy v3 / information ledger
def _resolve_hook(hook: str) -> bool:
    if ":" in hook and "#" not in hook:
        f, sym = hook.split(":", 1)
        return f"def {sym}(" in (TOOL / f).read_text()
    f, path = hook.split("#", 1)
    node = json.loads((TOOL / f).read_text())
    head, _, rest = path.partition(".")
    keys = [head] + (rest.split(".") if rest else [])
    if head == "counterEvidence" and rest:  # keys such as "#406" contain no dot
        keys = [head, rest]
    for k in keys:
        if not isinstance(node, dict) or k not in node:
            return False
        node = node[k]
    return True


def test_information_ledger_hooks_resolve_and_carry_no_weight():
    led = json.loads((TOOL / "information-ledger-v1.json").read_text())
    for e in led["entries"]:
        assert e["decisionHooks"], e["id"]
        for h in e["decisionHooks"]:
            assert _resolve_hook(h), (e["id"], h)
        assert not {"weight", "score", "targetWeight"} & set(e), e["id"]
        assert e["basis"]["level"] in led["evidenceLevels"]
        for oe in e["ownEvidence"]:
            assert oe["level"] in led["evidenceLevels"]


def test_v3_k4_runoff_keeps_held_members_up_to_cap_and_buys_none():
    alloc = _load("idt_allocate_v3", TOOL / "allocate.py")
    ctx = alloc.context(TOOL / "manifest-20261210-v3.json")
    k4 = list(ctx["k4"])[:3]
    fresh = alloc.build_targets("KR", 1e8, ctx, held_direct={})
    assert fresh["strategyWeight"] == 0 and not any(t in fresh["targets"] for t in ctx["k4"] if t not in fresh["direct"])
    held = {k4[0]: 0.5, k4[1]: 0.3, "999999.KS": 0.1}  # one non-member: never kept by the run-off
    tg = alloc.build_targets("KR", 1e8, ctx, held_direct={}, held_group={t: w for t, w in held.items() if t in ctx["k4"]})
    cap = ctx["alloc"]["strategySleeve"]["KR"]["runOffCap"]
    assert tg["strategyWeight"] == pytest.approx(cap)
    assert "999999.KS" not in tg["targets"]
    small = alloc.build_targets("KR", 1e8, ctx, held_direct={}, held_group={k4[2]: 0.04})
    assert small["strategyWeight"] == pytest.approx(0.04)  # below the cap: kept as is, nothing added


# ---------------------------------------------------------------- v4: discovery routes, knowledge packets
DISC = _load("idt_discovery_scan", TOOL / "discovery_scan.py")
KNOW = _load("idt_knowledge", TOOL / "knowledge.py")


def _kr_frame():
    import pandas as pd
    base = {"industry": "IND", "ocf_me": 0.1, "ope_be": 0.2, "ret_12_1": 0.1, "opChangeToPrice": 0.01,
            "financial": False, "accountingClass": None}
    rows = []
    for i in range(12):
        r = {**base, "ticker": f"{i:06d}.KS", "name": f"N{i}", "ocf_me": 0.01 * i, "ret_12_1": 0.1 * i - 0.5,
             "ope_be": 0.05 * i, "opChangeToPrice": 0.002 * i}
        r["valueMetric"], r["profitMetric"] = r["ocf_me"], r["ope_be"]
        rows.append(r)
    rows[11].update(accountingClass="HOLDCO", valueMetric=None, profitMetric=None, opChangeToPrice=None)
    return pd.DataFrame(rows)


def test_discovery_route_keeps_strength_and_skips_unmeasured_holdco():
    df = _kr_frame()
    v = DISC.route_members(df, "KR_VALUE")
    assert "000011.KS" not in set(v.ticker)  # holdco: no value metric, not a zero
    assert list(v.value) == sorted(v.value, reverse=True) and v.mktPct.iloc[0] == 1.0
    assert set(v.columns) >= {"value", "mktPct", "indPct", "evidenceLevel"}


def test_review_queue_is_route_round_robin_and_skips_names_with_a_thesis():
    df = _kr_frame()
    q = DISC.review_queue(df, "KR", analysed={"000010.KS"}, size=4)
    assert "000010.KS" not in [x["ticker"] for x in q]
    order = sorted((r for r, v in DISC.ROUTES.items() if v[0] == "KR"),
                   key=lambda r: (DISC.EVIDENCE_ORDER[DISC.ROUTES[r][3]], r))
    assert [x["foundBy"] for x in q][:2] == order[:2]
    assert len({x["ticker"] for x in q}) == len(q)


def test_accounting_class_uses_424_list_and_group_parents():
    assert DISC.accounting_class("105560.KS", "KB금융") == "BANK"
    assert DISC.accounting_class("000210.KS", "DL") == "HOLDCO"
    assert DISC.accounting_class("999999.KS", "어떤홀딩스") == "HOLDCO"
    assert DISC.accounting_class("005930.KS", "삼성전자") is None


def test_knowledge_applied_must_cover_exactly_the_packet_items():
    pkt = {"applicableKnowledge": [{"id": "A"}, {"id": "B"}]}
    ok = {"knowledgeApplied": [{"id": "A", "effect": "CONFIRMED", "how": "x"},
                               {"id": "B", "effect": "NOT_DECISIVE", "how": "y"}]}
    assert KNOW.validate_knowledge_applied(ok, pkt) == []
    bad = {"knowledgeApplied": [{"id": "A", "effect": "MAYBE", "how": ""}, {"id": "C", "effect": "CONFIRMED", "how": "z"}]}
    errs = KNOW.validate_knowledge_applied(bad, pkt)
    assert any("misses B" in e for e in errs) and any("cites C" in e for e in errs)
    assert any("effect MAYBE" in e for e in errs) and any("without how" in e for e in errs)


def test_knowledge_items_carry_evidence_and_failure_conditions_not_weights():
    items = KNOW.packet_items({"ret_12_1": -0.2}, "MEMORY", [{"route": "KR_VALUE"}], 0.3, "STOCK")
    ids = {i["id"] for i in items}
    assert {"VALUE_PRICE_VS_CASH_EARNINGS_BOOK", "STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS"} <= ids
    for i in items:
        assert i["failureConditions"] and i["basis"]
        assert not ({"weight", "score"} & set(i))


def test_v3_packets_give_both_arms_the_same_facts():
    an = _load("idt_analyze_v3", TOOL / "analyze.py")
    ctx = an.context(TOOL / "manifest-20261210-v4.json")
    an.set_prompt_version("v3")
    try:
        an.ARM["knowledge"] = True
        k = an.packet(ctx, "009150.KS", "q")
        an.ARM["knowledge"] = False
        n = an.packet(ctx, "009150.KS", "q")
    finally:
        an.ARM["knowledge"] = True
        an.set_prompt_version("v2")
    assert k["facts"] == n["facts"] and k["priceRef"] == n["priceRef"] and k["alternatives"] == n["alternatives"]
    assert k["facts"]["discovery"][0]["route"] == "KR_MOMENTUM"
    assert "applicableKnowledge" in k and "applicableKnowledge" not in n and "industryMethodGuide" not in n
    for key in ("priorThesis", "lookThrough", "trigger", "priorDecision"):
        assert k[key] == n[key]
