"""Synthetic tests for research/us_regime_attention_v1 (no market data)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

STUDY = Path(__file__).resolve().parents[1] / "research/us_regime_attention_v1"
sys.path.insert(0, str(STUDY))
# The study's modules use generic names; drop any same-named module another test loaded.
for _name in ("io_raw", "panel", "model", "evaluate", "ledger", "diagnostics", "run"):
    _m = sys.modules.get(_name)
    if _m is not None and Path(getattr(_m, "__file__", "") or "").parent != STUDY:
        del sys.modules[_name]

import evaluate as E  # noqa: E402
import ledger as L  # noqa: E402
import model as M  # noqa: E402
import panel as P  # noqa: E402
import run as R  # noqa: E402

assert all(Path(m.__file__).parent == STUDY for m in (E, L, M, P, R))


def synth_panel(n=200, seed=0, k=6):
    rng = np.random.default_rng(seed)
    idx = pd.period_range("1990-01", periods=n, freq="M")
    X = pd.DataFrame(rng.normal(size=(n, k)), index=idx, columns=[f"x{i}" for i in range(k)])
    X["y"] = (0.3 * X.x0.shift(0) + rng.normal(size=n)).shift(-1)  # y at t realised in t+1
    return X


FEATS = {"M1": ["x0", "x1"], "M2": ["x0", "x1", "x2", "x3"]}


def test_past_forecasts_do_not_change_when_future_data_change():
    p = synth_panel()
    dec = p.index[80:150]
    f1 = M.forecast(p, "y", FEATS, 1, dec, "1990-01")
    q = p.copy()
    q.loc[p.index[150]:, :] = 99.0          # rewrite everything from the first unused month on
    f2 = M.forecast(q, "y", FEATS, 1, dec, "1990-01")
    pd.testing.assert_frame_equal(f1, f2)


def test_label_maturity_excludes_rows_after_t_minus_h():
    p = synth_panel()
    t = p.index[120]
    for h in (1, 3, 12):
        base = M.forecast(p, "y", FEATS, h, [t], "1990-01")
        q = p.copy()
        q.loc[t - h + 1:t, "y"] = 1e6       # labels not yet matured at t
        assert np.allclose(M.forecast(q, "y", FEATS, h, [t], "1990-01").values,
                           base.values, equal_nan=True)


def test_minimum_training_rows_returns_missing_then_fifty_fifty():
    p = synth_panel()
    f = M.forecast(p, "y", FEATS, 1, p.index[:70], "1990-01")
    assert f["M1"].iloc[:60].isna().all() and f["M1"].iloc[61:].notna().all()
    w = R.tilt(f["M1"])
    assert (w.iloc[:60] == 0.5).all() and set(w.unique()) <= {0.25, 0.5, 0.75}


def test_prediction_override_touches_prediction_rows_only():
    p = synth_panel()
    dec = p.index[100:110]
    alt = pd.DataFrame({"x0": 5.0}, index=dec)
    f0 = M.forecast(p, "y", FEATS, 1, dec, "1990-01")
    f1 = M.forecast(p, "y", FEATS, 1, dec, "1990-01", xrows=alt)
    assert (f0["M0"] == f1["M0"]).all()
    assert (f0["alpha_M1"] == f1["alpha_M1"]).all()      # training unchanged
    assert not np.allclose(f0["M1"], f1["M1"])


def test_ridge_with_large_penalty_collapses_to_mean():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(100, 3))
    y = rng.normal(size=100)
    w = np.ones(100)
    ybar, mu, sd, bs = M._path(X, y, w, (1e9,))
    assert abs(M._predict(X[0], ybar, mu, sd, bs[0]) - y.mean()) < 1e-6


def test_feature_sets_follow_lock_changes():
    fs = P.feature_sets("y_mom_h1")
    assert "rel12_mom" in fs["M1"] and "rel12" not in fs["M4"] and "rel1_mom" in fs["M2"]
    fr = P.feature_sets("y_risk_h1")
    assert fr["M1"][-1] == "rv_rel" and len(fr["M4"]) == len(P.MODELS["M4"]) + 1
    fp = P.feature_sets("y_proxy_h1")
    assert fp == P.MODELS
    assert fp["M4"][-3:] == ["i_infl", "i_pol", "i_grow"]


def test_vintage_growth_reads_only_its_own_vintage():
    obs = [f"2000:{m:02d}" for m in range(1, 13)]
    v1 = pd.Period("2000-08", "M")
    v2 = pd.Period("2000-09", "M")
    vint = pd.DataFrame({v1: [100 * 1.01 ** i for i in range(7)] + [np.nan] * 5,
                         v2: [100 * 1.02 ** i for i in range(8)] + [np.nan] * 4}, index=obs)
    months = pd.period_range("2000-07", "2000-10", freq="M")
    g = P.vintage_growth(vint, months)
    assert np.isnan(g.loc["2000-07", "g"])
    assert np.isclose(g.loc["2000-08", "g"], 4 * 3 * np.log(1.01))
    assert np.isclose(g.loc["2000-09", "g"], 4 * 3 * np.log(1.02))
    assert np.isclose(g.loc["2000-10", "g"], g.loc["2000-09", "g"])   # carried, not refreshed


def test_by_adjust_is_monotone_and_bounded():
    p = np.array([0.001, 0.02, 0.5, np.nan, 0.04])
    q = E.by_adjust(p)
    assert np.isnan(q[3]) and (q[~np.isnan(q)] <= 1).all()
    order = np.argsort(p[~np.isnan(p)])
    assert np.all(np.diff(q[~np.isnan(q)][order]) >= -1e-12)
    assert q[0] >= p[0]


def test_clark_west_rejects_only_with_signal():
    rng = np.random.default_rng(3)
    y = rng.normal(size=400)
    base = np.zeros(400)
    noise = rng.normal(scale=0.3, size=400)
    assert E.compare(y, noise, base)["cw_p"] > 0.01
    good = 0.8 * y + rng.normal(scale=0.3, size=400)
    assert E.compare(y, good, base)["cw_p"] < 0.001


# ---------------------------------------------------------------- ledger
def synth_clock(n=40, r_q=0.02, r_s=0.01, fx=1000.0, divy=0.0):
    dates = pd.bdate_range("2011-02-01", periods=n, freq="BMS")
    tr = pd.DataFrame({"QQQ": (1 + r_q) ** np.arange(n), "SPY": (1 + r_s) ** np.arange(n)}, index=dates)
    dv = pd.DataFrame({"QQQ": 0.0, "SPY": divy}, index=dates[1:])
    return L.Clock(dates=dates, tr=tr, divy=dv, fx=pd.Series(fx, index=dates))


def test_no_cost_static_ledger_matches_closed_form():
    c = synth_clock()
    w = pd.Series(1.0, index=c.dates[:-1])
    s, df = L.run(c, w, 0.0, 1e8, "NM", L.NO_COST)
    assert np.isclose(s["final_krw"], 1e8 * 1.02 ** (len(c.dates) - 1))
    w = pd.Series(0.5, index=c.dates[:-1])
    s, _ = L.run(c, w, 0.0, 1e8, "RB", L.NO_COST)
    assert np.isclose(s["final_krw"], 1e8 * 1.015 ** (len(c.dates) - 1))


def test_dca_contributions_and_final_liquidation_reconcile():
    c = synth_clock(r_q=0.0, r_s=0.0)
    w = pd.Series(0.3, index=c.dates[:-1])
    s, df = L.run(c, w, 1e6, 0.0, "RB", L.NO_COST)
    assert np.isclose(s["paid_in_krw"], 1e6 * (len(c.dates) - 1))
    assert np.isclose(s["final_krw"], s["paid_in_krw"])
    assert np.isclose(df["contrib_krw"].sum(), s["paid_in_krw"])


def test_tax_is_funded_from_the_account_and_deducted_once():
    c = synth_clock(n=30, r_q=0.03, r_s=0.03)
    w = pd.Series(0.5, index=c.dates[:-1])
    cost = L.Costs(trade=0.0, fx=0.0, div_wht=0.0)
    s_in, _ = L.run(c, w, 0.0, 1e8, "RB", cost)
    s_end, _ = L.run(c, w, 0.0, 1e8, "RB", L.Costs(trade=0.0, fx=0.0, div_wht=0.0, tax_in_account=False))
    gross = 1e8 * 1.03 ** (len(c.dates) - 1)
    gain = gross - 1e8
    # deferring the whole tax to the end: one deduction per realisation year, no compounding loss
    assert s_end["tax_paid_krw"] <= gain * 0.22 + 1e-6
    assert s_in["final_krw"] < gross and s_end["final_krw"] < gross
    # paying in May reduces the compounding base, so it never beats deferral
    assert s_in["final_krw"] <= s_end["final_krw"] + 1e-6


def test_weights_never_execute_before_decision():
    c = synth_clock()
    f = pd.Series(np.arange(-20, 30, dtype=float),
                  index=pd.period_range("2009-01", periods=50, freq="M"))
    w = R.weights_for(c, f, 0)
    first = c.dates[0]
    assert w[first] == R.tilt(f).loc[first.to_period("M") - 1]
    w1 = R.weights_for(c, f, 1)
    assert w1[c.dates[5]] == R.tilt(f).loc[c.dates[5].to_period("M") - 2]


def test_dividend_withholding_reduces_units_only():
    c = synth_clock(r_q=0.0, r_s=0.0, divy=0.01)
    w = pd.Series(0.0, index=c.dates[:-1])
    s0, _ = L.run(c, w, 0.0, 1e8, "NM", L.NO_COST)
    s1, _ = L.run(c, w, 0.0, 1e8, "NM", L.Costs(trade=0.0, fx=0.0, cgt=0.0))
    n = len(c.dates) - 1
    assert np.isclose(s0["final_krw"], 1e8)            # total-return level already includes the dividend
    assert np.isclose(s1["final_krw"], 1e8 * (1 - 0.15 * 0.01 / 1.01) ** n, rtol=1e-9)


def test_decomposition_is_exact():
    rows = []
    for cfg in ("M1_RB", "static_M1_RB", "RB50"):
        for sc, v in (("gross", 10), ("cost_no_tax", 9), ("base", 8)):
            rows.append(dict(config=cfg, funding="lump", scenario=sc, final_krw=v + len(cfg)))
            rows.append(dict(config=cfg, funding="dca", scenario=sc, final_krw=v + len(cfg)))
    for k in R.MODELS:
        for mode in ("NM", "RB"):
            for cfg in (f"{k}_{mode}", f"static_{k}_{mode}", f"{mode}50"):
                for fn in ("lump", "dca"):
                    for sc, v in (("gross", 10.0), ("cost_no_tax", 9.5), ("base", 8.0)):
                        rows.append(dict(config=cfg, funding=fn, scenario=sc,
                                         final_krw=v * (1 + 0.1 * len(cfg) + (cfg[0] == "M"))))
    d = R.decompose(pd.DataFrame(rows).drop_duplicates(["config", "funding", "scenario"], keep="last"))
    assert np.allclose(d["check"], 0)


def test_actual_target_is_strictly_after_decision():
    dates = pd.bdate_range("2011-01-03", "2011-06-30")
    tr = pd.DataFrame({"QQQ": np.linspace(1, 2, len(dates)), "SPY": np.linspace(1, 1.5, len(dates))},
                      index=dates)
    etf = {"totalReturnClose": tr}
    sched = P.etf_schedule(etf)
    t = P.actual_targets(etf)
    assert list(t.index.astype(str)) == ["2011-01", "2011-02", "2011-03", "2011-04"]
    for dec, row in t.iterrows():
        a, b = sched.loc[dec + 1], sched.loc[dec + 2]
        assert np.isclose(row.r_qqq, b.QQQ / a.QQQ - 1)
        first_exec = tr.index[tr.index.to_period("M") == dec + 1][0]
        assert first_exec.to_period("M") > dec
