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
    assert R.classify({"netAnnualizedReturn": 0.086, "maxDrawdown": -0.41}, base)["class"] == "INVESTABLE_CANDIDATE"
    assert R.classify({"netAnnualizedReturn": 0.07, "maxDrawdown": -0.30}, base)["class"] == "RISK_ONLY_TRADEOFF"
    assert R.classify({"netAnnualizedReturn": 0.081, "maxDrawdown": -0.39}, base)["class"] == "NOT_SUPPORTED"
    assert R.classify(base, base, data_ready=False)["class"] == "NOT_TESTED"
    loeo = {"signStable": False}
    assert R.classify({"netAnnualizedReturn": 0.09, "maxDrawdown": -0.40}, base, loeo=loeo)["reasons"] == ["ONE_EPISODE_DECIDES_THE_SIGN"]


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
    K.assert_no_forbidden_keys(a)


def test_committed_spec_is_the_module_protocol():
    spec = json.loads(SPEC.read_text())
    assert spec["protocol"] == json.loads(json.dumps(R.protocol()))
    assert spec["protocolSha256"] == R.canonical_sha(spec["protocol"])
    assert spec["execution"]["authorized"] is False


def test_execute_refuses_without_owner_authorization(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("run_regime_policy_v1", ROOT / "scripts" / "run_regime_policy_v1.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    monkeypatch.setattr(runner, "AUTH_PATH", tmp_path / "missing.json")
    monkeypatch.setattr(runner, "RESULT_DIR", tmp_path / "results")
    read = []
    monkeypatch.setattr(runner, "_normalized", lambda sid: read.append(sid))
    with pytest.raises(SystemExit, match="NO_OWNER_AUTHORIZATION"):
        runner.execute("KR")
    assert read == [] and not (tmp_path / "results").exists()
    (tmp_path / "auth.json").write_text(json.dumps({"owner": "x", "protocolSha256": "0" * 64, "markets": ["KR"]}))
    monkeypatch.setattr(runner, "AUTH_PATH", tmp_path / "auth.json")
    with pytest.raises(SystemExit, match="AUTHORIZATION_DOES_NOT_PIN_THIS_PROTOCOL"):
        runner.execute("KR")
    assert read == []
