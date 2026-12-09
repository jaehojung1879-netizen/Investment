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


def test_triggered_falsifier_exits_a_held_name_and_unknown_never_triggers():
    f = {"id": "F", "metric": "m", "comparator": "<", "threshold": 5, "unit": "", "source": "", "checkAt": ""}
    held = {"SYN_A"}
    hit = DECIDE.decide_row(_rec(), _th("CONDITIONAL", falsifiers=[{**f, "observed": 3, "observedDisclosedOn": "2026-11-01"}]), POLICY, held, set(), AS_OF)
    assert hit["directBook"]["level"] == 5 and hit["directBook"]["action"] == "EXIT"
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
    out = DECIDE.run(MANIFEST)
    amd = next(r for r in out["rows"] if r["ticker"] == "AMD")
    f = amd["directBook"]["falsifiers"][0]
    assert f["id"] == "AMD-F1" and f["state"] == "TRIGGERED" and f["observed"] == 35.37
    assert (f["observedPeriodEnd"], f["observedDisclosedOn"], f["ruleEffectiveFrom"]) == ("2026-09-26", "2026-11-04", "2026-12-09")
    assert f["knownBeforeRule"] is True
    assert amd["directBook"]["level"] == 5
    assert amd["groupBook"]["member"] is True  # the group book is untouched by a direct-book falsifier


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
    out = ROLEMAP.build(index, manual)
    assert json.dumps(out, ensure_ascii=False, indent=1) + "\n" == (TOOL / "research-role-map.json").read_text()
    s = out["summary"]
    assert s["missingRequiredPrs"] == [] and s["missingRequiredFamilies"] == [] and s["unresolvedAppliedAt"] == []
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
def test_execute_refuses_without_owner_authorization():
    assert not RUNNER.AUTH_PATH.exists()
    with pytest.raises(SystemExit, match="REFUSED"):
        RUNNER.execute()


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
