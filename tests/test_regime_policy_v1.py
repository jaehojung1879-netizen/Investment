"""regime-policy-v1: synthetic-only tests. No real price, rate or outcome is read anywhere in this file."""
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pipeline import kr_market_risk_anatomy as M
from pipeline import kr_market_risk_model as K
from pipeline import regime_policy_v1 as R
from pipeline import rp1_c1_us_exposure as U

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "docs" / "research-program" / "proposals" / "regime-policy-v1.json"


def _world(seed=7, start="2004-01-01", end="2012-12-31", crash=True):
    rng = np.random.default_rng(seed)
    days = M.kr_sessions(start, end)
    r = rng.normal(0.0004, 0.011, len(days))
    if crash:
        r[600:680] -= 0.012
        r[680:720] += 0.012
    close = pd.Series(100 * np.cumprod(1 + r), index=days)
    fast = K.fast_states(close)["fast"]
    states = pd.DataFrame({"fast": fast, "slow": (rng.random(len(days)) < 0.3).astype(float),
                           "transition": (rng.random(len(days)) < 0.25).astype(float)}, index=days)
    schedule = K.decision_schedule(days, str(days[260].date()), str(days[-1].date()))
    first = schedule["executionDate"].iloc[0]
    rets = pd.DataFrame({"MKT": close.pct_change(), "DEF": pd.Series(rng.normal(0.0002, 0.006, len(days)), index=days),
                         "SAT": pd.Series(r * 1.2, index=days)}, index=days)
    rets.loc[rets.index[:900], "DEF"] = np.nan          # defensive instrument lists later
    income = pd.DataFrame({"MKT": 0.0, "DEF": 0.0, "SAT": 0.0}, index=days)
    income.iloc[::63, 0] = 0.005
    cash = pd.Series(0.0001, index=days)
    ref = close[close.index >= first]
    fw = M.forward_targets(close, K.FALSE_ALARM_HORIZON)["forwardWorstLoss"]
    inputs = {"states": states, "signal_close": close, "schedule": schedule, "returns": rets[rets.index >= first], "income": income,
              "cash_returns": cash, "ref_close": ref, "forward_worst": fw}
    config = {"market": "MKT", "defensive": ["DEF"], "satellite": "SAT",
              "costs": {"MKT": (0.0008, 0.00083), "DEF": (0.0008, 0.00083), "SAT": (0.0008, 0.00083)},
              "taxScenarios": {"PRE_TAX": {"gains": 0.0, "income": 0.0, "cash": 0.0}, "TAXED": {"gains": 0.22, "income": 0.15, "cash": 0.154}}}
    return inputs, config, close


def test_overlays_are_the_289_values_and_change_one_cell_each():
    assert R.BREAKOUT_LOOKBACK == 20 and R.HARD_EXIT_TARGET == 0.0
    for base, (s, t, f), b in itertools.product(R.BASES, itertools.product((0, 1), (0, 1), (0, 1, 2)), (False, True)):
        plain = K.rule(base, s, t, f)
        assert R.overlay_rule(base, False, False, s, t, f, b) == plain
        hard = R.overlay_rule(base, True, False, s, t, f, b)
        assert hard == (0.0 if f == 2 else plain)
        fast = R.overlay_rule(base, False, True, s, t, f, b)
        assert fast == (1.0 if (f == 1 and b) else plain)
        both = R.overlay_rule(base, True, True, s, t, f, b)
        assert both == (0.0 if f == 2 else 1.0 if (f == 1 and b) else plain)


def test_breakout_excludes_the_decision_day_and_needs_20_prior_closes():
    c = pd.Series(np.r_[np.arange(1, 21, dtype=float), 20.0, 21.0])
    b = R.breakout(c)
    assert b.iloc[:20].isna().all()
    assert b.iloc[20] == 0.0 and b.iloc[21] == 1.0


def test_targets_do_not_read_the_future():
    inputs, _, close = _world()
    sched = inputs["schedule"]
    cut = sched["decisionDate"].iloc[200]
    a = R.arm_targets(inputs["states"], close, sched, "C0_COMBINED")
    later = close.copy()
    later[later.index > cut] *= 0.5
    states2 = inputs["states"].copy()
    states2.loc[states2.index > cut, "fast"] = 2.0
    b = R.arm_targets(states2, later, sched, "C0_COMBINED")
    keep = a["decisionDate"] <= cut
    assert a[keep]["target"].tolist() == b[keep]["target"].tolist()


def test_single_asset_replay_is_the_sealed_replay():
    inputs, config, close = _world()
    sched = inputs["schedule"]
    tg = R.arm_targets(inputs["states"], close, sched, "C1_BASE")["target"].tolist()
    mine = R.replay(inputs["returns"][["MKT"]], None, sched, R.sleeve_weights(tg, "MKT", R.SLEEVE_ZERO), config["costs"], "MKT")
    sealed = K.replay_path(close, sched, tg, buy_cost=0.0008, sell_cost=0.00083)
    assert np.allclose(mine["nav"].to_numpy(), sealed["nav"].to_numpy(), rtol=0, atol=1e-12)
    assert np.allclose(mine["cost"].to_numpy(), sealed["cost"].to_numpy(), atol=1e-14)
    cash = inputs["cash_returns"]
    mine_c = R.replay(inputs["returns"][["MKT"]], cash, sched, R.sleeve_weights(tg, "MKT", R.SLEEVE_CASH), config["costs"], "MKT")
    sealed_c = U.replay_path_with_cash(close, sched, tg, cash, buy_cost=0.0008, sell_cost=0.00083)
    assert np.allclose(mine_c["nav"].to_numpy(), sealed_c["nav"].to_numpy(), rtol=0, atol=1e-12)


def test_sleeve_and_satellite_weights():
    w = R.sleeve_weights([1.0, 0.7, 0.0], "MKT", "DEF")
    assert w == [{"MKT": 1.0}, {"MKT": 0.7, "DEF": pytest.approx(0.3)}, {"MKT": 0.0, "DEF": 1.0}]
    assert R.sleeve_weights([0.4], "MKT", R.SLEEVE_CASH) == [{"MKT": 0.4}]
    inputs, _, _ = _world()
    for mode in R.SATELLITE_MODES:
        for w in R.satellite_weights(inputs["states"], inputs["schedule"], "MKT", "SAT", mode):
            assert sum(w.values()) == pytest.approx(1.0)


def test_income_withholding_and_annual_gains_tax():
    days = M.kr_sessions("2010-01-01", "2011-12-31")
    sched = pd.DataFrame({"decisionDate": [days[0], days[100], days[300]], "executionDate": [days[1], days[101], days[301]]})
    rets = pd.DataFrame({"A": 0.001}, index=days)
    income = pd.DataFrame({"A": 0.0}, index=days)
    income.loc[days[50], "A"] = 0.001
    w = [{"A": 1.0}, {"A": 0.5}, {"A": 1.0}]
    costs = {"A": (0.0, 0.0)}
    pre = R.replay(rets, None, sched, w, costs, "A")
    taxed = R.replay(rets, None, sched, w, costs, "A", tax={"gains": 0.2, "income": 0.15, "cash": 0.0}, income=income)
    assert taxed["nav"].iloc[-1] < pre["nav"].iloc[-1]
    assert taxed["tax"].sum() > 0
    assert taxed.attrs["afterTaxLiquidationValue"] < taxed["nav"].iloc[-1]
    untaxed = R.replay(rets, None, sched, w, costs, "A", tax={"gains": 0.0, "income": 0.0, "cash": 0.0}, income=income)
    assert np.allclose(untaxed["nav"].to_numpy(), pre["nav"].to_numpy(), atol=1e-14)


def test_classification_bands_are_the_sealed_bands():
    base = {"netAnnualizedReturn": 0.08, "maxDrawdown": -0.40}
    stable = {"signStable": True, "removed": [{"difference": 0.01}]}
    good = {"netAnnualizedReturn": 0.086, "maxDrawdown": -0.41}
    full = dict(static=base, cost_stress=(good, base), loeo=stable)
    assert R.classify(good, base, **full)["class"] == "INVESTABLE_CANDIDATE"
    assert R.classify({"netAnnualizedReturn": 0.07, "maxDrawdown": -0.30}, base)["class"] == "RISK_ONLY_TRADEOFF"
    assert R.classify({"netAnnualizedReturn": 0.081, "maxDrawdown": -0.39}, base)["class"] == "NOT_SUPPORTED"
    assert R.classify(base, base, data_ready=False)["class"] == "NOT_TESTED"
    unstable = {"signStable": False, "removed": [{"difference": -0.01}]}
    assert R.classify({"netAnnualizedReturn": 0.09, "maxDrawdown": -0.40}, base, static=base, cost_stress=(good, base),
                      loeo=unstable)["reasons"] == ["ONE_EPISODE_DECIDES_THE_SIGN"]
    none = {"signStable": False, "removed": []}
    assert R.classify(good, base, static_required=False, cost_stress=(good, base), loeo=none)["reasons"] == ["NO_PRIMARY_EPISODE_IN_WINDOW"]


def test_an_unverified_comparison_is_never_a_candidate():
    base = {"netAnnualizedReturn": 0.08, "maxDrawdown": -0.40}
    good = {"netAnnualizedReturn": 0.09, "maxDrawdown": -0.35}
    stable = {"signStable": True, "removed": [{"difference": 0.01}]}
    for kwargs in ({}, {"cost_stress": (good, base)}, {"loeo": stable}, {"cost_stress": (good, base), "loeo": stable}):
        out = R.classify(good, base, **kwargs)
        assert out["class"] == "NOT_TESTED" and all(r.startswith("REQUIRED_CHECK_NOT_RUN:") for r in out["reasons"])
    assert R.classify(good, base, static_required=False, cost_stress=(good, base), loeo=stable)["class"] == "INVESTABLE_CANDIDATE"
    worse_x2 = ({"netAnnualizedReturn": 0.07, "maxDrawdown": -0.35}, base)
    assert R.classify(good, base, static_required=False, cost_stress=worse_x2, loeo=stable)["reasons"] == ["FAILS_AT_2X_COSTS"]


def _one_asset(days, price_return, income_rate, every=63):
    rets = pd.DataFrame({"A": price_return}, index=days)
    income = pd.DataFrame({"A": 0.0}, index=days)
    income.iloc[every::every, 0] = income_rate
    rets["A"] = rets["A"] + income["A"]          # total return = price return + distribution yield
    return rets, income


def test_reinvested_distributions_enter_cost_basis_and_are_not_taxed_twice():
    days = M.kr_sessions("2010-01-01", "2013-12-31")
    sched = pd.DataFrame({"decisionDate": [days[0], days[10]], "executionDate": [days[1], days[11]]})
    rets, income = _one_asset(days, 0.0, 0.01)        # flat price: every gain is a distribution
    rates = {"gains": 0.22, "income": 0.15, "cash": 0.0}
    path = R.replay(rets, None, sched, [{"A": 1.0}, {"A": 1.0}], {"A": (0.0, 0.0)}, "A", tax=rates, income=income)
    led = path.attrs["taxLedger"]
    assert led["incomeTax"] > 0 and led["gainsTaxPaid"] == 0.0 and led["finalYearGainsTax"] == pytest.approx(0.0, abs=1e-12)
    assert path.attrs["afterTaxLiquidationValue"] == pytest.approx(path["nav"].iloc[-1], abs=1e-12)


def test_tax_bill_sale_pays_costs_and_its_gain_belongs_to_the_new_year():
    days = M.kr_sessions("2010-01-01", "2012-12-31")
    first = next(i for i, d in enumerate(days) if d.year == 2010 and d.month == 6)
    sched = pd.DataFrame({"decisionDate": [days[0], days[first]], "executionDate": [days[1], days[first + 1]]})
    rets = pd.DataFrame({"A": 0.001, "B": 0.0005}, index=days)
    costs = {"A": (0.001, 0.002), "B": (0.001, 0.002)}
    rates = {"gains": 0.22, "income": 0.0, "cash": 0.0}
    path = R.replay(rets, None, sched, [{"A": 1.0}, {"A": 0.5, "B": 0.5}], costs, "A", tax=rates)
    led = path.attrs["taxLedger"]
    # fully invested: the 2010 bill is paid by a sale in 2011, whose own gain is taxed by a second sale in 2012
    assert led["gainsTaxPaid"] > 0 and led["taxSales"] == 2
    assert led["taxSaleCost"] == pytest.approx(led["gainsTaxPaid"] / (1 - 0.002) * 0.002, rel=1e-9)
    assert led["taxSaleRealized"] > 0
    pay_day = next(d for d in path.index if d.year == 2011)
    assert path.loc[pay_day, "cost"] > 0 and path.loc[pay_day, "notional"] > 0
    assert path.attrs["afterTaxLiquidationValue"] < path["nav"].iloc[-1] - led["liquidationCost"] + 1e-12
    untaxed = R.replay(rets, None, sched, [{"A": 1.0}, {"A": 0.5, "B": 0.5}], costs, "A")
    assert np.allclose(untaxed["nav"].to_numpy(), R.replay(rets, None, sched, [{"A": 1.0}, {"A": 0.5, "B": 0.5}], costs, "A",
                                                           tax={"gains": 0.0, "income": 0.0, "cash": 0.0})["nav"].to_numpy(), atol=1e-14)


def test_buy_cost_enters_basis_and_sell_cost_reduces_the_gain():
    days = M.kr_sessions("2010-01-01", "2010-12-31")
    sched = pd.DataFrame({"decisionDate": [days[0], days[50], days[100]], "executionDate": [days[1], days[51], days[101]]})
    rets = pd.DataFrame({"A": 0.0}, index=days)
    costs = {"A": (0.01, 0.01)}
    path = R.replay(rets, None, sched, [{"A": 0.5}, {"A": 1.0}, {"A": 0.5}], costs, "A", tax={"gains": 0.5, "income": 0.0, "cash": 0.0})
    # a flat price: buying and selling with costs can only produce a realized LOSS, so no gains tax is ever due
    assert path.attrs["taxLedger"]["finalYearGainsTax"] == 0.0


def test_run_market_end_to_end_is_deterministic_and_clean():
    inputs, config, _ = _world()
    a = R.run_market(inputs, config)
    b = R.run_market(inputs, config)
    assert R.canonical_sha(json.loads(json.dumps(a, default=str))) == R.canonical_sha(json.loads(json.dumps(b, default=str)))
    assert set(a["arms"]) == set(R.EXPOSURE_ARMS)
    for arm in a["arms"].values():
        assert arm["classification"]["class"] in R.CLASSES
        assert arm["leaveOneEpisodeOut"]["removed"] is not None
    assert set(a["decomposition"]) == set(R.BASES)
    assert "DEF" in a["defense"] and "C0_COMBINED" in a["defense"]["DEF"]
    assert a["defense"]["DEF"]["C0_BASE"]["window"][0] > str(inputs["schedule"]["executionDate"].iloc[0].date())
    assert "conditionalVersusFixed" in a["satellite"]
    for row in a["defense"]["DEF"].values():                       # the same economic bar as the exposure arms
        assert {"costX2", "leaveOneEpisodeOut"} <= set(row) and row["defensiveVersusCash"]["class"] in R.CLASSES
        assert not any(r.startswith("REQUIRED_CHECK_NOT_RUN") for r in row["defensiveVersusCash"].get("reasons", []))
    assert {"costX2", "leaveOneEpisodeOut"} <= set(a["satellite"])
    assert not any(r.startswith("REQUIRED_CHECK_NOT_RUN") for r in a["satellite"]["conditionalVersusFixed"].get("reasons", []))
    for t in a["metrics"]["C0_COMBINED"]["afterTax"].values():
        assert set(t["taxLedger"]) >= {"incomeTax", "gainsTaxPaid", "taxSaleCost", "liquidationCost"}
    K.assert_no_forbidden_keys(a)
    text = R.report_markdown(json.loads(json.dumps(a, default=str)), [{"instrument": "DEF", "source": "s", "prior": "p"}])
    assert "## 1. 노출 정책" in text and "C0_COMBINED" in text and "## 5. 방어 ETF" in text and "## 7. Codex" in text


def test_one_instrument_failing_never_stops_another_policy():
    inputs, config, _ = _world()
    rets = inputs["returns"].copy()
    rets["GAP"] = rets["DEF"]
    rets.loc[rets.index[1200], "GAP"] = np.nan                          # a gap inside the live window
    rets["SHORT"] = np.nan
    rets.loc[rets.index[-50:], "SHORT"] = 0.0                           # under one year
    inputs = {**inputs, "returns": rets}
    costs = {**config["costs"], "GAP": (0.0008, 0.00083), "SHORT": (0.0008, 0.00083)}
    out = R.run_market(inputs, {**config, "defensive": ["GAP", "DEF", "SHORT", "MISSING"], "costs": costs})
    assert out["defense"]["GAP"]["class"] == "NOT_TESTED" and "MISSING_SESSION" in out["defense"]["GAP"]["reason"]
    assert out["defense"]["SHORT"]["class"] == "NOT_TESTED" and out["defense"]["MISSING"]["class"] == "NOT_TESTED"
    assert "C0_BASE" in out["defense"]["DEF"] and set(out["arms"]) == set(R.EXPOSURE_ARMS) and "FIXED_MIX" in out["satellite"]
    broken = R.run_market(inputs, {**config, "satellite": "MISSING"})
    assert broken["satellite"]["class"] == "NOT_TESTED" and "C0_BASE" in broken["defense"]["DEF"]


def test_committed_spec_is_the_module_protocol():
    spec = json.loads(SPEC.read_text())
    assert spec["protocol"] == json.loads(json.dumps(R.protocol()))
    assert spec["protocolSha256"] == R.canonical_sha(spec["protocol"])
    assert spec["execution"]["authorized"] is False


def _runner():
    import importlib.util
    spec = importlib.util.spec_from_file_location("run_regime_policy_v1", ROOT / "scripts" / "run_regime_policy_v1.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return runner


class FakeGitHub:
    """Synthetic GitHub: records every call; refs are created once (422 afterwards), exactly as the REST API behaves."""
    def __init__(self, owner="owner", comment_body="", author="owner", association="OWNER", refs=(), app=None):
        self.owner, self.body, self.author, self.association, self.refs, self.calls = owner, comment_body, author, association, dict(refs), []
        self.app = app

    def __call__(self, method, path, payload=None):
        self.calls.append((method, path))
        if method == "GET" and path == "":
            return 200, {"owner": {"login": self.owner}}
        if method == "GET" and path.startswith("/issues/comments/"):
            return 200, {"user": {"login": self.author}, "author_association": self.association, "body": self.body,
                         "performed_via_github_app": self.app}
        if method == "GET" and path.startswith("/git/matching-refs/"):
            return 200, [{"ref": r} for r in self.refs if r.startswith("refs/" + path[len("/git/matching-refs/"):])]
        if method == "GET" and path.startswith("/git/commits/"):
            return 200, {}
        if method == "POST" and path == "/git/refs":
            if payload["ref"] in self.refs:
                return 422, {}
            self.refs[payload["ref"]] = payload["sha"]
            return 201, {}
        if method == "GET" and path.startswith("/git/ref/"):
            ref = "refs/" + path[len("/git/ref/"):]
            return (200, {"object": {"sha": self.refs[ref]}}) if ref in self.refs else (404, {})
        raise AssertionError(path)


class FakeBranchLock:
    """Simulated compare-and-swap on the execution branch tip; `claim_branch_lock` itself is tested on real git repositories below."""
    def __init__(self, tip="abc123"):
        self.tip, self.calls = tip, []

    def __call__(self, marker, document, head, branch):
        import os
        self.calls.append((Path(marker).name, head, branch))
        if self.tip != head:
            raise SystemExit("REMOTE_BRANCH_TIP_IS_NOT_THE_AUTHORIZED_HEAD_NOTHING_SPENT")
        Path(marker).parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(marker), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "w") as handle:
            handle.write(json.dumps(document, default=str))
        self.tip = "lock-" + head
        return {"lock": "BRANCH_MARKER_COMPARE_AND_SWAP", "branch": branch, "fromHead": head, "lockCommit": self.tip}


def _authorized(runner, tmp_path, monkeypatch, markets=("KR", "US")):
    spec = runner.load_spec()
    auth = {"studyId": R.STUDY, "ownerLogin": "owner", "protocolSha256": spec["protocolSha256"], "markets": list(markets),
            "harnessSha256": {f: runner.sha_file(ROOT / f) for f in runner.HARNESS_FILES},
            "acknowledgments": {k: True for k in runner.ACKNOWLEDGMENTS}, "executionBranch": "exec-branch"}
    path = ROOT / "docs" / "research-program" / "authorizations" / "_test-regime-policy-v1.json"
    raw = json.dumps(auth).encode()
    monkeypatch.setattr(runner, "AUTH_PATH", path)
    monkeypatch.setattr(runner, "RESULT_DIR", tmp_path / "results")
    files = {"docs/research-program/authorizations/_test-regime-policy-v1.json": raw}

    def git(args):
        if args[0] == "rev-parse":
            return b"abc123\n"
        rel = args[1].split(":", 1)[1]
        return files[rel] if rel in files else (ROOT / rel).read_bytes()
    path.write_bytes(raw)
    return git, __import__("hashlib").sha256(raw).hexdigest(), path


def test_execute_refuses_without_owner_authorization(tmp_path, monkeypatch):
    runner = _runner()
    monkeypatch.setattr(runner, "AUTH_PATH", tmp_path / "missing.json")
    monkeypatch.setattr(runner, "RESULT_DIR", tmp_path / "results")
    read = []
    monkeypatch.setattr(runner, "_normalized", lambda sid: read.append(sid))
    api = FakeGitHub()
    with pytest.raises(SystemExit, match="NO_OWNER_AUTHORIZATION"):
        runner.execute("KR", "1", api=api)
    assert read == [] and not (tmp_path / "results").exists() and not api.calls
    (tmp_path / "auth.json").write_text(json.dumps({"studyId": R.STUDY, "protocolSha256": "0" * 64, "markets": ["KR"]}))
    monkeypatch.setattr(runner, "AUTH_PATH", tmp_path / "auth.json")
    with pytest.raises(SystemExit, match="AUTHORIZATION_DOES_NOT_PIN_THIS_PROTOCOL"):
        runner.execute("KR", "1", api=api)
    assert read == [] and not api.calls


@pytest.mark.parametrize("change,error", [({"author": "someone"}, "OWNER_APPROVAL_COMMENT"), ({"association": "COLLABORATOR"}, "OWNER_APPROVAL_COMMENT"),
                                          ({"comment_body": "approve"}, "OWNER_APPROVAL_COMMENT"),
                                          ({"app": {"slug": "claude"}}, "POSTED_THROUGH_AN_APP"),
                                          ({"app": {"slug": "chatgpt-codex-connector"}}, "POSTED_THROUGH_AN_APP"),
                                          ({"refs": {"refs/tags/regime-policy-v1-execution-lock-KR": "x"}}, "EXECUTION_LOCK_ALREADY_EXISTS")])
def test_owner_comment_and_lock_state_are_checked_before_any_value(tmp_path, monkeypatch, change, error):
    runner = _runner()
    git, auth_sha, path = _authorized(runner, tmp_path, monkeypatch)
    try:
        read = []
        monkeypatch.setattr(runner, "_normalized", lambda sid: read.append(sid))
        api, lock = FakeGitHub(**{"comment_body": "승인 " + auth_sha, **change}), FakeBranchLock()
        with pytest.raises(SystemExit, match=error):
            runner.execute("KR", "7", git=git, api=api, lock=lock)
        assert read == [] and not lock.calls and not any(m == "POST" for m, _ in api.calls) and not (tmp_path / "results").exists()
    finally:
        path.unlink()


def test_lock_is_atomic_marker_precedes_values_and_a_second_run_is_refused(tmp_path, monkeypatch):
    runner = _runner()
    git, auth_sha, path = _authorized(runner, tmp_path, monkeypatch)
    try:
        inputs, config, _ = _world()
        order = []

        def fake_inputs(spec):
            order.append(("values", (tmp_path / "results" / "KR-execution-started.json").exists()))
            return inputs
        monkeypatch.setattr(runner, "kr_inputs", fake_inputs)
        spec = runner.load_spec()
        monkeypatch.setitem(spec["markets"]["KR"], "config", {**config, "costs": {k: list(v) for k, v in config["costs"].items()}})
        monkeypatch.setattr(runner, "load_spec", lambda: spec)
        api, lock = FakeGitHub(comment_body="owner approves " + auth_sha), FakeBranchLock()
        runner.execute("KR", "7", git=git, api=api, lock=lock)
        assert order == [("values", True)]
        assert lock.calls == [("KR-execution-started.json", "abc123", "exec-branch")] and not any(m == "POST" for m, _ in api.calls)
        marker = json.loads((tmp_path / "results" / "KR-execution-started.json").read_text())
        assert marker["valuesReadBeforeThisMarker"] == 0 and marker["head"] == "abc123"
        result = json.loads((tmp_path / "results" / "KR-result.json").read_text())
        assert result["lockRef"]["lockCommit"] == "lock-abc123"
        assert "## 1. 노출 정책" in (tmp_path / "results" / "KR-report-ko.md").read_text()
        with pytest.raises(SystemExit, match="ALREADY_EXECUTED_FOR_THIS_MARKET"):
            runner.execute("KR", "7", git=git, api=api, lock=lock)
        for name in ("KR-result.json", "KR-execution-started.json", "KR-report-ko.md"):
            (tmp_path / "results" / name).unlink()
        with pytest.raises(SystemExit, match="REMOTE_BRANCH_TIP_IS_NOT_THE_AUTHORIZED_HEAD"):   # the durable branch marker refuses with local files gone
            runner.execute("KR", "7", git=git, api=api, lock=lock)
        tagged = FakeGitHub(comment_body="owner approves " + auth_sha, refs={"refs/tags/regime-policy-v1-execution-lock-KR": "x"})
        with pytest.raises(SystemExit, match="EXECUTION_LOCK_ALREADY_EXISTS"):                  # a tag lock taken elsewhere still refuses
            runner.execute("KR", "7", git=git, api=tagged, lock=FakeBranchLock())
    finally:
        path.unlink()


def _git(repo, *args):
    import subprocess
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)
    return out.stdout.strip()


@pytest.fixture
def branch_repos(tmp_path):
    """A bare 'GitHub' remote and two clones on the execution branch at the same tip."""
    remote, a, b = tmp_path / "remote.git", tmp_path / "a", tmp_path / "b"
    _git(tmp_path, "init", "-q", "--bare", str(remote))
    _git(tmp_path, "clone", "-q", str(remote), str(a))
    for repo in (a,):
        _git(repo, "config", "user.name", "t")
        _git(repo, "config", "user.email", "t@example.invalid")
        _git(repo, "checkout", "-q", "-b", "exec")
        (repo / "README").write_text("x")
        _git(repo, "add", "README")
        _git(repo, "commit", "-q", "-m", "base")
        _git(repo, "push", "-q", "origin", "exec")
    _git(tmp_path, "clone", "-q", "-b", "exec", str(remote), str(b))
    _git(b, "config", "user.name", "t")
    _git(b, "config", "user.email", "t@example.invalid")
    return remote, a, b, _git(a, "rev-parse", "HEAD")


def test_branch_lock_is_one_compare_and_swap_and_the_loser_spends_nothing(branch_repos, monkeypatch):
    runner = _runner()
    remote, a, b, head = branch_repos
    info = runner.claim_branch_lock(a / "results" / "KR-execution-started.json", {"valuesReadBeforeThisMarker": 0}, head, "exec", repo=a)
    assert _git(remote, "rev-parse", "exec") == info["lockCommit"] != head
    assert _git(remote, "show", "exec:results/KR-execution-started.json").startswith("{")
    assert _git(remote, "diff", "--name-only", head, "exec") == "results/KR-execution-started.json"   # the lock commit holds the marker only
    # the second clone is still at the old tip: refused before anything is written
    with pytest.raises(SystemExit, match="REMOTE_BRANCH_TIP_IS_NOT_THE_AUTHORIZED_HEAD_NOTHING_SPENT"):
        runner.claim_branch_lock(b / "results" / "KR-execution-started.json", {}, head, "exec", repo=b)
    assert not (b / "results").exists() and _git(b, "rev-parse", "HEAD") == head
    # a race: both read the old tip before either pushed -> GitHub's lease refuses the second push; its commit and marker are undone
    real, seen = runner._remote_tip, []

    def stale_once(repo, remote_name, branch):
        seen.append(1)
        return head if len(seen) == 1 else real(repo, remote_name, branch)
    monkeypatch.setattr(runner, "_remote_tip", stale_once)
    with pytest.raises(SystemExit, match="EXECUTION_LOCK_NOT_TAKEN_NOTHING_SPENT"):
        runner.claim_branch_lock(b / "results" / "KR-execution-started.json", {}, head, "exec", repo=b)
    assert not (b / "results" / "KR-execution-started.json").exists() and _git(b, "rev-parse", "HEAD") == head
    assert _git(remote, "rev-parse", "exec") == info["lockCommit"]


def test_branch_lock_refuses_a_wrong_branch_a_dirty_tree_and_an_existing_marker(branch_repos):
    runner = _runner()
    remote, a, b, head = branch_repos
    with pytest.raises(SystemExit, match="NOT_ON_THE_AUTHORIZED_EXECUTION_BRANCH"):
        runner.claim_branch_lock(a / "m.json", {}, head, "other", repo=a)
    (a / "README").write_text("changed")
    with pytest.raises(SystemExit, match="TRACKED_TREE_NOT_CLEAN"):
        runner.claim_branch_lock(a / "m.json", {}, head, "exec", repo=a)
    _git(a, "checkout", "-q", "README")
    (a / "m.json").write_text("{}")
    with pytest.raises(SystemExit, match="EXECUTION_MARKER_ALREADY_EXISTS"):
        runner.claim_branch_lock(a / "m.json", {}, head, "exec", repo=a)
    assert _git(remote, "rev-parse", "exec") == head


def test_us_required_source_failure_stops_before_the_lock_and_optional_failure_does_not(tmp_path, monkeypatch):
    runner = _runner()
    spec = runner.load_spec()

    def probe(blocked):
        def inner(ticker):
            if ticker in blocked:
                raise RuntimeError("HTTP Error 429")
            return {"symbol": ticker}
        return inner
    with pytest.raises(SystemExit, match="US_REQUIRED_SOURCE_BLOCKED_BEFORE_LOCK_NOTHING_SPENT"):
        runner.preflight(spec, "US", probe({"SPY"}), fetch=lambda url: b"")
    out = runner.preflight(spec, "US", probe({"COWZ", "SPMO"}), fetch=lambda url: b"")
    assert out["optional"]["COWZ"]["status"] == "NOT_TESTED" and out["optional"]["DVY"]["status"] == "PROBED"
    assert runner.preflight(spec, "KR")["inputs"] and all(v == "SHA256_MATCH" for v in runner.preflight(spec, "KR")["inputs"].values())


def test_failure_after_the_lock_consumes_only_that_market(tmp_path, monkeypatch):
    runner = _runner()
    git, auth_sha, path = _authorized(runner, tmp_path, monkeypatch)
    try:
        monkeypatch.setattr(runner, "kr_inputs", lambda spec: (_ for _ in ()).throw(ValueError("BROKEN")))
        api, lock = FakeGitHub(comment_body=auth_sha), FakeBranchLock()
        with pytest.raises(SystemExit, match="FAILED_AFTER_LOCK_MARKET_CONSUMED"):
            runner.execute("KR", "7", git=git, api=api, lock=lock)
        failure = json.loads((tmp_path / "results" / "KR-failure.json").read_text())
        assert failure["consumed"] is True and failure["lockRef"]["lockCommit"] == "lock-abc123" and len(lock.calls) == 1
        assert not (tmp_path / "results" / "US-failure.json").exists()
    finally:
        path.unlink()


def test_kr_inputs_run_end_to_end_on_synthetic_files_in_the_committed_formats(tmp_path, monkeypatch):
    """The committed KR file formats (date,value CSVs; KODEX quotes and distributions; BOK events), filled with invented numbers, pass through
    kr_inputs and run_market, so a schema or alignment bug cannot first appear after the lock."""
    runner = _runner()
    rng = np.random.default_rng(3)
    days = M.kr_sessions("1990-01-01", "2026-09-17")
    snap = tmp_path / "sources"

    def write(sid, values):
        (snap / sid).mkdir(parents=True)
        lines = ["date,value"] + [f"{d.date()},{v:.6f}" for d, v in zip(days, values)]
        (snap / sid / "normalized.csv").write_text("\n".join(lines) + "\n")
    ks = 100 * np.cumprod(1 + rng.normal(0.0003, 0.012, len(days)))
    write("FDR_KS200", ks)
    write("FRED_DGS10", 3 + rng.normal(0, 0.05, len(days)).cumsum() * 0.01)
    write("FRED_DGS3MO", 2 + rng.normal(0, 0.05, len(days)).cumsum() * 0.01)
    write("FRED_VIXCLS", 18 + np.abs(rng.normal(0, 5, len(days))))
    write("YAHOO_069500", ks * 100)
    tr_days = [d for d in days if pd.Timestamp("2012-01-02") <= d <= pd.Timestamp("2026-09-14")]
    quotes = [{"date": str(d.date()), "Close": float(ks[days.get_loc(d)] * 120)} for d in tr_days]
    dists = [{"exDate": str(tr_days[i].date()), "cashKrwPerUnit": 50.0, "recordDate": None, "sourceRefs": [], "ticker": "069500"}
             for i in range(200, len(tr_days), 250)]
    (tmp_path / "kodex.json").write_text(json.dumps({"correctedBenchmarkQuotes": quotes, "distributions": dists}))
    (tmp_path / "bok.json").write_text(json.dumps({"events": [{"date": "2010-01-01", "annualRatePct": 2.0}, {"date": "2020-03-17", "annualRatePct": 0.75}]}))
    monkeypatch.setattr(runner, "KR_SNAPSHOT", snap)
    monkeypatch.setattr(runner, "KODEX_TR", tmp_path / "kodex.json")
    monkeypatch.setattr(runner, "BOK", tmp_path / "bok.json")
    spec = runner.load_spec()
    inputs = runner.kr_inputs(spec)
    assert (inputs["income"]["KODEX200"] > 0).sum() == len(dists)
    config = {k: v for k, v in spec["markets"]["KR"]["config"].items()}
    config["costs"] = {a: tuple(c) for a, c in config["costs"].items()}
    out = R.run_market(inputs, config)
    assert set(out["arms"]) == set(R.EXPOSURE_ARMS) and out["defense"] == {} and "satellite" not in out
    led = out["metrics"]["C0_BASE"]["afterTax"]["KRW_KR_LISTED_DOMESTIC_EQUITY_ETF_SCENARIO"]["taxLedger"]
    assert led["incomeTax"] > 0 and led["gainsTaxPaid"] == 0.0
    text = R.report_markdown(json.loads(json.dumps({**out, "taxScenarioNature": spec["markets"]["KR"]["taxScenarioNature"]}, default=str)),
                             spec["codexLink"])
    assert "## 4. 세후 시나리오" in text and "시험 대상 없음" in text


def test_us_inputs_run_end_to_end_on_synthetic_vendor_responses(monkeypatch):
    """Invented Yahoo chart and FRED CSV responses in the vendor formats pass through us_inputs, the reproduction gate and run_market; an
    instrument the vendor refuses is NOT_TESTED and the rest still runs."""
    runner = _runner()
    rng = np.random.default_rng(5)
    days = U.market_sessions("US", "1990-01-01", "2026-09-17")
    listed = {"%5EGSPC": "1990-01-01", "SPY": "1993-01-29", "DVY": "2003-11-07", "SPLV": "2011-05-05", "COWZ": "2016-12-16", "SPMO": "2015-10-09"}
    paths = {t: 100 * np.cumprod(1 + rng.normal(0.0003, 0.011, len(days))) for t in listed}

    def chart(ticker):
        keep = days >= pd.Timestamp(listed[ticker])
        stamps = [int((d + pd.Timedelta(hours=14, minutes=30)).timestamp()) for d in days[keep]]
        events = {"dividends": {str(s): {"amount": 0.4, "date": s} for s in stamps[60::63]}} if ticker != "%5EGSPC" else {}
        return json.dumps({"chart": {"result": [{"meta": {"symbol": ticker.replace("%5E", "^"), "currency": "USD", "gmtoffset": -18000},
                                                 "timestamp": stamps, "indicators": {"quote": [{"close": list(paths[ticker][keep])}]},
                                                 "events": events}]}}).encode()

    def fake_get(url, attempts=4):
        if "fred.stlouisfed.org" in url:
            return ("DATE,DTB3\n" + "\n".join(f"{d.date()},{2.0 + 0.001 * i % 3:.2f}" for i, d in enumerate(days))).encode()
        ticker = url.split("/chart/")[1].split("?")[0]
        if ticker == "COWZ":
            raise RuntimeError("HTTP Error 429")
        return chart(ticker)
    monkeypatch.setattr(runner, "_get", fake_get)
    spec = runner.load_spec()
    inputs, status, close = runner.us_inputs(spec, ["DVY", "SPLV", "COWZ", "SPMO"])
    assert status["SPY"]["status"] == "ACQUIRED" and status["COWZ"]["status"] == "NOT_TESTED"
    gate = runner.us_reproduction_gate(inputs["states"], inputs["signal_close"], inputs["schedule"])
    assert gate["status"] in ("REPRODUCES_SEALED_US_C1", "REPRODUCTION_MISMATCH_NOT_INTERPRETED")
    config = {k: v for k, v in spec["markets"]["US"]["config"].items()}
    config["costs"] = {a: tuple(c) for a, c in config["costs"].items()}
    config["defensive"] = [d for d in config["defensive"] if status[d]["status"] == "ACQUIRED"]
    out = R.run_market(inputs, config)
    assert set(out["defense"]) == {"DVY", "SPLV"} and all("C0_COMBINED" in v for v in out["defense"].values())
    assert "conditionalVersusFixed" in out["satellite"] and set(out["arms"]) == set(R.EXPOSURE_ARMS)


def test_committed_authorization_request_pins_the_current_harness_and_authorizes_nothing_alone():
    runner = _runner()
    auth = json.loads(runner.AUTH_PATH.read_text())
    assert auth["protocolSha256"] == runner.load_spec()["protocolSha256"]
    assert auth["harnessSha256"] == {f: runner.sha_file(ROOT / f) for f in runner.HARNESS_FILES}
    assert set(auth["acknowledgments"]) == set(runner.ACKNOWLEDGMENTS) and "comment" in auth["effectiveOnlyWith"]
    assert auth["executionBranch"] == "claude/wonderful-goldberg-k5vc0j"
    # Both one-shot executions have since run (owner comment 7501032725). This line used to assert that no result existed,
    # which encoded the pre-execution state; it now pins the exact post-execution set, so a rerun or a silent extra or
    # missing record still fails. Each market's execution-started marker is the spent one-shot lock.
    results = ROOT / "docs" / "research-program" / "results" / "regime-policy-v1"
    assert {p.name for p in results.glob("*.json")} == {
        "KR-execution-started.json", "KR-failure.json", "US-execution-started.json", "US-result.json"}
