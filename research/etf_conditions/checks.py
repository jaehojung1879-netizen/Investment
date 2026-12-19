"""Run with #433 source folder on PYTHONPATH."""

import numpy as np
import pandas as pd
import model, panel
from predict import forecast, schedule, returns
from account import simulate
from analyze import contiguous


def test_maturity_and_future_price():
    idx = pd.date_range("1990-01-01", periods=90, freq="BMS")
    c = schedule(idx)
    rng = np.random.default_rng(123)
    prices = pd.DataFrame(np.exp(rng.normal(0, 0.03, (90, 2)).cumsum(axis=0)), index=idx, columns=["QQQ", "SPY"])
    x = pd.DataFrame(rng.normal(size=(90, len(panel.MODELS["M4"]))), columns=panel.MODELS["M4"], index=c.index)

    def run(p):
        r = returns(p, c)
        return forecast(model, panel, x, r.QQQ - r.SPY, c.index[60:78])

    f = run(prices)
    assert f.iloc[0].isna().all() and f.iloc[1].notna().all()
    shocked = prices.copy()
    shocked.loc[idx[73] :, "QQQ"] *= 2
    h = run(shocked)
    pd.testing.assert_frame_equal(f.loc[: c.index[72]], h.loc[: c.index[72]])
    assert h.loc[c.index[73], "M0"] != f.loc[c.index[73], "M0"]


def test_gaps():
    z = pd.DataFrame({"x": [1, 2, None, 3, 4, None]})
    assert contiguous(z).x.tolist() == [3, 4]


def test_tax_and_reinvestment():
    dates = pd.date_range("2019-12-01", periods=7, freq="BMS")
    f = np.full(7, 1000.0)
    r = np.zeros((6, 2))
    r[0, 0] = 0.2
    w = np.array([1, 0, 0, 0, 0, 0])
    stats, log = simulate(dates, r, r * 0, f, w, False, True, 0)
    assert stats["paid"] == 0.22 * (2e7 - 2500000)
    assert stats["final"] == 1.2e8 - stats["paid"]
    assert np.isclose(log[1][11], 0)
    w[1:] = 1
    div = np.zeros_like(r)
    div[0, 0] = 0.2 / 1.2
    out, _ = simulate(dates, r, div, f, w, False, True, 0)
    assert np.isclose(out["final"], 1.17e8) and np.isclose(out["paid"], 0)


def test_may_sale():
    dates = pd.date_range("2019-11-01", periods=9, freq="BMS")
    r = np.zeros((8, 2))
    r[0, 0] = 0.2
    w = np.array([1] + [0] * 7)
    stats, log = simulate(dates, r, r * 0, np.full(9, 1000.0), w, False, True, 0)
    assert log[6][0].month == 5 and log[6][10] == stats["paid"] == 3850000


def test_outputs():
    r = pd.read_csv("results/r2.csv")
    assert np.allclose(
        r[(r.window == "archive") & (r.arm == "B")].R2.iloc[[0, 1, 3]], [0.01959443, 0.00246928, 0.00530953]
    )
    assert r[(r.window == "common") & (r["filter"] == "all")].n.tolist() == [269] * 3
    z = pd.read_csv("results/forecasts.csv")
    assert (z.last_allowed_exit.str[:7] == z.decision).all()
    assert z.C_M4.first_valid_index() == 52
    l = pd.read_csv("results/ledger.csv.gz")
    w = pd.read_csv("results/wealth.csv").query("scenario=='base'")
    keys = ["asset", "window", "strategy", "funding"]
    g = l.groupby(keys)
    a = w.set_index(keys).sort_index()
    assert np.allclose(g.paid_krw.sum(), a.cgt_krw)
    assert np.allclose(g.post_krw.last(), a.krw)
    assert (l[["basis", "spy_basis"]].min() > -1e-4).all()
