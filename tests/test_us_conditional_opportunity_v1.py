"""Synthetic tests for research/us_conditional_opportunity_v1 (no market data)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "research/us_conditional_opportunity_v1"
sys.path.insert(0, str(STUDY))
_NAMES = ("io_data", "states", "stats", "h1", "h2", "h3", "ledger", "clocks", "atlas", "run")
for _name in _NAMES:
    _m = sys.modules.get(_name)
    if _m is not None and Path(getattr(_m, "__file__", "") or "").parent != STUDY:
        del sys.modules[_name]

import h1 as H1  # noqa: E402
import h2 as H2  # noqa: E402
import h3 as H3  # noqa: E402
import ledger as LG  # noqa: E402
import run as RUN  # noqa: E402
import states as S  # noqa: E402
import stats as ST  # noqa: E402

assert all(Path(m.__file__).parent == STUDY for m in (H1, H2, H3, LG, RUN, S, ST))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ledger_reproduces_two_asset_ledger_of_433():
    old = _load("ledger_433_for_test", ROOT / "research/us_regime_attention_v1/ledger.py")
    rng = np.random.default_rng(1)
    dates = pd.bdate_range("2011-01-03", periods=60 * 21)
    dates = pd.DatetimeIndex(pd.Series(dates).groupby(dates.to_period("M")).first().values)
    n = len(dates)
    tr = pd.DataFrame({"QQQ": np.cumprod(1 + rng.normal(0.01, 0.06, n)),
                       "SPY": np.cumprod(1 + rng.normal(0.008, 0.04, n))}, index=dates)
    divy = pd.DataFrame({"QQQ": rng.uniform(0, 0.003, n - 1), "SPY": rng.uniform(0, 0.005, n - 1)},
                        index=dates[1:])
    fx = pd.Series(1100 + np.cumsum(rng.normal(0, 10, n)), index=dates)
    ck_old = old.Clock(dates=dates, tr=tr, divy=divy, fx=fx)
    ck_new = LG.Clock(dates=dates, tr=tr, divy=divy, fx=fx)
    w = pd.Series(np.where(np.arange(n) % 5 < 2, 0.8, 0.3), index=dates)
    W = pd.DataFrame({"QQQ": w, "SPY": 1 - w})
    for mode in ("NM", "RB"):
        for ini, con in ((1e8, 0.0), (0.0, 1e6)):
            for tia in (True, False):
                a, _ = old.run(ck_old, w, con, ini, mode, old.Costs(tax_in_account=tia))
                b, _ = LG.run(ck_new, LG.weights_policy(W, mode), con, ini,
                              LG.Costs(tax_in_account=tia))
                assert abs(a["final_krw"] - b["final_krw"]) < 1e-3


def test_ledger_cash_only_has_no_capital_gain_without_fx_move():
    dates = pd.DatetimeIndex(pd.date_range("2020-01-01", periods=25, freq="MS"))
    tr = pd.DataFrame({"EQ": 1.0, "CASH": np.cumprod(np.full(25, 1.004))}, index=dates)
    divy = pd.DataFrame({"EQ": 0.0, "CASH": 0.004}, index=dates[1:])
    fx = pd.Series(1200.0, index=dates)
    W = pd.DataFrame({"EQ": 0.0, "CASH": 1.0}, index=dates[:-1])
    sm, _ = LG.run(LG.Clock(dates, tr, divy, fx), LG.weights_policy(W, "RB"), 0.0, 1e8, LG.NO_COST)
    assert sm["tax_paid_krw"] == 0.0
    assert abs(sm["final_krw"] / 1e8 - 1.004 ** 24) < 1e-9


def _two_state(T=600, seed=3):
    rng = np.random.default_rng(seed)
    s = np.zeros(T, int)
    for t in range(1, T):
        s[t] = s[t - 1] if rng.random() < 0.97 else 1 - s[t - 1]
    y = np.where(s == 1, -1.5, 0.5) + rng.normal(0, 0.5, T)
    return y, s


def test_markov_switching_selects_two_states_and_filter_is_causal():
    y, s = _two_state()
    r = S.ms_select(y)
    assert r["k"] >= 2
    p_low = r["filt"][:, 0]
    acc = np.mean((p_low > 0.5) == (s == 1))
    assert acc > 0.85
    # filtered probabilities up to t do not depend on data after t (same parameters)
    f1, _, _ = S._filter(y, r["mu"], r["var"], r["P"], np.full(r["k"], 1 / r["k"]))
    y2 = y.copy()
    y2[400:] = 10.0
    f2, _, _ = S._filter(y2, r["mu"], r["var"], r["P"], np.full(r["k"], 1 / r["k"]))
    assert np.allclose(f1[:400], f2[:400])


def test_first_pc_recovers_planted_factor_with_missing_values():
    rng = np.random.default_rng(5)
    T, N = 400, 12
    f = rng.normal(size=T)
    X = np.outer(f, rng.uniform(0.5, 1.5, N)) + rng.normal(0, 0.5, (T, N))
    X[rng.random((T, N)) < 0.15] = np.nan
    pc, _ = S.first_pc(pd.DataFrame(X))
    assert abs(np.corrcoef(pc, f)[0, 1]) > 0.95


def test_transform_codes():
    idx = pd.period_range("2000-01", periods=5, freq="M")
    x = pd.DataFrame({"a": [1.0, 2, 4, 8, 16]}, index=idx)
    for code, expect in ((1, 16.0), (2, 8.0), (5, np.log(2)), (6, 0.0)):
        y = S.transform(x, pd.Series({"a": code}))
        assert abs(y["a"].iloc[-1] - expect) < 1e-12


def _synthetic_index():
    days = pd.bdate_range("1990-01-01", "1999-12-31")
    n = len(days)
    path = np.ones(n)
    # rise, a 25% fall, recovery, then a 12% fall and recovery
    seg = np.concatenate([np.linspace(1, 1.3, 600), np.linspace(1.3, 0.975, 200),
                          np.linspace(0.975, 1.5, 700), np.linspace(1.5, 1.32, 150)])
    path[:len(seg)] = seg
    path[len(seg):] = np.linspace(1.32, 2.0, n - len(seg))
    return pd.Series(path, index=days)


def test_h1_episodes_trigger_and_end():
    ep = H1.episodes(_synthetic_index())
    assert len(ep) == 2
    assert ep.dd_trigger.max() <= -0.10
    assert ep.end.notna().all()
    assert abs(ep.depth.iloc[0] - (0.975 / 1.3 - 1)) < 1e-6


def test_h1_policy_weights_do_not_use_future():
    I_d = _synthetic_index()
    ep = H1.episodes(I_d)
    ep["M"] = 1
    months = pd.period_range("1991-01", "1999-11", freq="M")
    w = H1.policy_weights(I_d, ep, months, "P1")
    I2 = I_d.copy()
    I2[I2.index > pd.Timestamp("1995-06-30")] *= 0.5
    ep2 = H1.episodes(I2)
    ep2["M"] = 1
    w2 = H1.policy_weights(I2, ep2, months, "P1")
    cut = pd.Period("1995-06", "M")
    assert w.loc[:cut].equals(w2.loc[:cut])
    assert set(w.unique()) <= {0.5, 1.0}


def test_h1_payroll_flag_reads_only_its_vintage():
    obs = pd.period_range("2000-01", "2000-12", freq="M")
    v1, v2 = pd.Period("2000-07", "M"), pd.Period("2000-08", "M")
    m = pd.DataFrame(index=obs, columns=[v1, v2], dtype=float)
    m.loc[:"2000-06", v1] = [100, 101, 102, 104, 103, 101]
    m.loc[:"2000-07", v2] = [100, 101, 102, 103, 104, 106, 107]
    f = H1.payroll_flag(m)
    assert f.loc[v1, "R"] == 1.0 and f.loc[v2, "R"] == 0.0


def test_h2_features_have_no_future_leakage():
    rng = np.random.default_rng(7)
    idx = pd.period_range("1960-01", "1995-12", freq="M")
    F = pd.DataFrame(rng.normal(size=(len(idx), 3)), index=idx, columns=["a", "b", "c"])
    ind = pd.DataFrame(rng.normal(0.01, 0.05, (len(idx), 6)), index=idx,
                       columns=[f"i{k}" for k in range(6)])
    mkt = ind.mean(axis=1)
    f1 = H2.features(F, ind, mkt)
    s = pd.Period("1985-06", "M")
    F2, ind2 = F.copy(), ind.copy()
    F2.loc[s:] = 9.0          # factor data from month s on is not known at decision s
    ind2.loc[s + 1:] = 0.5    # returns after s are not known at decision s
    f2 = H2.features(F2, ind2, ind2.mean(axis=1))
    for k in f1:
        assert np.allclose(f1[k].loc[s].values, f2[k].loc[s].values, equal_nan=True)


def test_h3_weights_use_past_target_and_cap():
    idx = pd.period_range("1990-01", periods=60, freq="M")
    te = pd.Series(0.10, index=idx)
    te.iloc[50] = 0.01
    te.iloc[55] = 1.0
    w = H3.managed_weights(te)
    assert w.index[0] == idx[H3.MIN_HIST]
    assert abs(w.loc[idx[50]] - H3.BASE * H3.CAP) < 1e-12
    assert abs(w.loc[idx[55]] - H3.BASE * 0.1) < 1e-12
    assert abs(w.loc[idx[40]] - H3.BASE) < 1e-12


def test_stats_helpers():
    p = np.array([0.001, 0.01, 0.04, 0.2, 0.9])
    q = ST.by_adjust(p)
    assert np.all(q >= p) and np.all(np.diff(q[np.argsort(p)]) >= -1e-12)
    a = ST.perm_diff([1, 2, 3, 4], [0, 0, 1, 0], B=2000)
    b = ST.perm_diff([1, 2, 3, 4], [0, 0, 1, 0], B=2000)
    assert a == b and a["p_one"] < 0.1
