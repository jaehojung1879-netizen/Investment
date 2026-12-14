"""Refresh check: ETF gate at today's close, manifest input audit, between-run change detection."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "research/integrated_decision_tool_v1"
spec = importlib.util.spec_from_file_location("idt_refresh_check_test", TOOL / "refresh_check.py")
RC = importlib.util.module_from_spec(spec)
sys.modules["idt_refresh_check_test"] = RC
spec.loader.exec_module(RC)
ALLOC = RC.ALLOC

ALLOC_POLICY = {"core": {"KR": "069500.KS", "US": "SPY"}, "evidenceMargin": 0.0,
                "etfReference": {"fallback": {"KR": 0.07, "US": 0.08}}}


def thesis(ticker, ref_close, base, bear, bull, months=12, dist=0.0):
    grid = [{"name": n, "impliedPrice": p, "cumulativeDistributionsPerShare": dist, "horizonMonths": months,
             "impliedTotalReturn": (p + dist) / ref_close - 1} for n, p in (("bear", bear), ("base", base), ("bull", bull))]
    return {"ticker": ticker, "priceRef": {"close": ref_close}, "scenarioGrid": grid, "status": "SUPPORT"}


def test_repriced_moves_only_the_entry_price():
    th = thesis("AAA", 100, 120, 90, 150)
    new, basis = ALLOC.repriced(th, {"AAA": 80})
    assert basis == "CURRENT_CLOSE"
    base = next(s for s in new["scenarioGrid"] if s["name"] == "base")
    assert abs(base["impliedTotalReturn"] - 0.5) < 1e-12 and base["impliedPrice"] == 120
    assert ALLOC.repriced(th, None) == (th, "ANALYSIS_DATE_PRICE")
    assert ALLOC.repriced(th, {"OTHER": 1})[1] == "ANALYSIS_DATE_PRICE"


def test_gate_reprices_candidate_and_etf_on_the_same_date():
    theses = {"SPY": thesis("SPY", 100, 110, 90, 120), "AAA": thesis("AAA", 100, 118, 90, 150)}
    old = ALLOC.etf_comparison(theses["AAA"], "US", "2026-12-14", ALLOC_POLICY, theses)
    # the candidate fell 10% while the ETF fell 5%: the same targets now clear the gate by more
    new = ALLOC.etf_comparison(theses["AAA"], "US", "2026-12-14", ALLOC_POLICY, theses, {"AAA": 90, "SPY": 95})
    assert old["priceBasis"] == "ANALYSIS_DATE_PRICE" and new["priceBasis"] == "CURRENT_CLOSE"
    assert abs(new["etfReference"] - (110 / 95 - 1)) < 1e-12
    assert abs(new["baseAnnualised"] - round(118 / 90 - 1, 4)) < 1e-9
    assert new["excessOverHurdle"] > old["excessOverHurdle"]


def test_gate_closes_is_opt_in_so_recorded_runs_replay():
    ctx = {"alloc": dict(ALLOC_POLICY), "prices": {"AAA": 1}}
    assert ALLOC.gate_closes(ctx) is None
    ctx["alloc"]["priceBasis"] = "CURRENT_CLOSE"
    assert ALLOC.gate_closes(ctx) == {"AAA": 1}


def test_missing_inputs_finds_nested_paths_outside_the_repository():
    m = {"inputs": {"policy": "research/integrated_decision_tool_v1/policy-v3.json", "currentDirectBook": None},
         "thesisOverlays": ["../outputs/x/theses.json"], "output": "research/integrated_decision_tool_v1/out-new",
         "integratedReview": {"economicReview": {"source": "../outputs/y/review.json"}}}
    assert [x["path"] for x in RC.missing_inputs(m)] == ["../outputs/x/theses.json", "../outputs/y/review.json"]


def test_check_dates_and_due_falsifiers():
    assert RC.check_date("2027-01 (4Q26)") == "2027-01-01"
    assert RC.check_date("2026-12-17, 2027-03") == "2026-12-17"
    assert RC.check_date("1Q27 실적 발표") == "2027-05-15"
    assert RC.check_date("매 분기") is None
    th = {"falsifiers": [
        {"id": "due", "checkAt": "2026-12-10", "observed": None, "threshold": 1, "comparator": "<"},
        {"id": "seen", "checkAt": "2026-12-10", "observed": 5, "observedDisclosedOn": "2026-12-11", "threshold": 1,
         "comparator": "<"},
        {"id": "hit", "checkAt": "2027-03", "observed": 0.5, "observedDisclosedOn": "2026-12-11", "threshold": 1,
         "comparator": "<"},
        {"id": "text", "checkAt": "next results", "observed": None, "threshold": 1, "comparator": "<"}]}
    st = RC.falsifier_status(th, "2026-12-14")
    assert [d["id"] for d in st["due"]] == ["due"] and st["crossed"] == ["hit"] and st["unscheduled"] == 1


def test_only_changed_facts_or_falsifiers_queue_analysis():
    th = thesis("AAA", 100, 120, 90, 150)
    th["falsifiers"] = [{"id": "f", "checkAt": "2027-06-30", "observed": 2, "observedDisclosedOn": "2026-12-01",
                         "threshold": 1, "comparator": "<"}]
    same = RC.facts_digest(th)
    assert RC.facts_digest({**th, "priceRef": {"close": 50}}) == same  # a quote alone is not a fact change
    th2 = {**th, "falsifiers": [{**th["falsifiers"][0], "observed": 1.5, "observedDisclosedOn": "2026-12-13"}]}
    assert RC.facts_digest(th2) != same


def test_latest_integrated_manifest_cannot_be_rebuilt_and_stops(capsys):
    rc = RC.main(["--manifest", str(TOOL / "manifest-integrated-20261212.json")])
    assert rc == 2
    out = capsys.readouterr().out
    assert "theses-overlay-20261212-final-review.json" in out


def test_refresh_manifest_runs_and_flags_the_crossed_falsifier(tmp_path):
    out = tmp_path / "refresh.json"
    assert RC.main(["--manifest", str(TOOL / "manifest-refresh-20261214.json"), "--out", str(out)]) == 0
    res = json.loads(out.read_text())
    rows = {r["ticker"]: r for r in res["rows"]}
    assert res["baseline"] is True
    assert rows["ZTS"]["action"] == "REANALYSE" and rows["ZTS"]["falsifiers"]["crossed"]
    assert all(r["gateAtCurrentPrice"]["priceBasis"] == "CURRENT_CLOSE" for r in res["rows"] if r["close"])
    # second run against the first: unchanged facts and prices queue no fresh analysis beyond falsifier triggers
    out2 = tmp_path / "refresh2.json"
    assert RC.main(["--manifest", str(TOOL / "manifest-refresh-20261214.json"), "--previous", str(out),
                    "--out", str(out2)]) == 0
    res2 = json.loads(out2.read_text())
    assert not any("PUBLIC_FACTS_CHANGED" in r["reasons"] for r in res2["rows"])
    assert res2["counts"] == res["counts"]


def test_free_text_check_dates_become_schedules():
    cases = {"매 분기 실적": ("QUARTERLY", None), "event-driven": ("EVENT", None), "매월 초": ("MONTHLY", None),
             "2027년 1월 말": ("DATE", "2027-01-31"), "4Q26 실적": ("DATE", "2027-02-14"),
             "매 분기 실적(다음은 2027년 2월 초)": ("QUARTERLY_FROM", "2027-02-01"),
             "2027 1분기 실적발표부터 매 분기": ("QUARTERLY_FROM", "2027-05-15"), "추후": ("UNSCHEDULED", None)}
    for text, (rule, on) in cases.items():
        assert RC.check_schedule(text) == {"rule": rule, "on": on}, text
    # a quarterly check written after the last results day is not due yet; one written before it is
    after = RC.falsifier_schedule({"id": "a", "checkAt": "매 분기", "ruleEffectiveFrom": "2026-12-09"}, "2026-12-14")
    before = RC.falsifier_schedule({"id": "b", "checkAt": "매 분기", "ruleEffectiveFrom": "2026-10-01"}, "2026-12-14")
    assert (after["due"], after["lastDue"], after["nextDue"]) == (False, "2026-11-14", "2027-02-14")
    assert before["due"] is True
    seen = RC.falsifier_schedule({"id": "c", "checkAt": "매 분기", "ruleEffectiveFrom": "2026-10-01",
                                  "observedDisclosedOn": "2026-11-20"}, "2026-12-14")
    assert seen["due"] is False


def test_private_inputs_resolve_outside_the_repository(tmp_path, monkeypatch):
    rel = "../outputs/final-transition/theses-overlay-20261212-final-review.json"
    monkeypatch.delenv(RC.DECIDE.PRIVATE_ROOT_ENV, raising=False)
    assert RC.DECIDE.resolve(rel) == RC.DECIDE.ROOT / rel
    monkeypatch.setenv(RC.DECIDE.PRIVATE_ROOT_ENV, str(tmp_path))
    assert RC.DECIDE.resolve(rel) == tmp_path / "outputs/final-transition/theses-overlay-20261212-final-review.json"
    assert RC.DECIDE.resolve("research/x.json") == RC.DECIDE.ROOT / "research/x.json"
    target = tmp_path / "outputs/final-transition/theses-overlay-20261212-final-review.json"
    target.parent.mkdir(parents=True)
    target.write_text("{}")
    m = {"thesisOverlays": [rel, "../outputs/missing.json"]}
    assert [x["path"] for x in RC.missing_inputs(m)] == ["../outputs/missing.json"]
