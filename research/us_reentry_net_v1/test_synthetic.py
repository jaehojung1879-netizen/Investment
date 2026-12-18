import pandas as pd
import numpy as np
from inputs import decisions, imbalance, timing
from books import targets, book


def test_prerequisites():
    ix = pd.bdate_range("2001-01-01", periods=1250)
    c = pd.Series(np.exp(np.arange(len(ix)) * 0.0002), ix)
    c.iloc[1000:] *= 0.50
    v = pd.Series(np.arange(len(ix)), ix)
    z = decisions(c, v, v)
    j = np.flatnonzero(z.base.lt(1))[0]
    assert z.decision.iloc[j] == ix[j - 1] and ix[j - 1].weekday() == 4 and j > 1000
    other = c.copy()
    other.iloc[1051:] = 999.0
    pd.testing.assert_frame_equal(z.iloc[:1051], decisions(other, v, v).iloc[:1051])
    z = z.iloc[:80].copy()
    z["cash"] = 0.0
    z["D"] = np.nan
    z["base"] = 1.0
    z.iloc[2:, z.columns.get_loc("base")] = 0.4
    z.iloc[4, z.columns.get_loc("D")] = imbalance(0.9, 1)
    t = targets(z)
    assert t.flow.iloc[4] == 0.4 and t.flow.iloc[5] == 1 and t.day21.iloc[22] == 0.4 and t.day21.iloc[23] == 1
    a = pd.DataFrame(dict(r=0.0, income=0.0), index=z.index)
    a.iloc[1] = [0.01, 0.01]
    f = book(a, z, t.hold.values, 0, True)
    assert abs(f.nav.iloc[-1] - 10085) < 1e-7 and abs(f.basis.iloc[-1] - 10085) < 1e-7
    f = book(a, z, t.day21.values, 0)
    assert abs(f.nav.iloc[-1] - 10100) < 1e-7 and f.cash.min() >= 0
    h = pd.bdate_range("2012-10-01", "2012-10-31").difference(pd.to_datetime(["2012-10-29", "2012-10-30"]))
    u, t, b, e, p = timing(h)[0]
    assert (h[t].day, h[b].day, h[e].day) == (25, 26, 31)
    assert abs(imbalance(1.0, 1.0)) < 1e-9 and imbalance(1, 0.9) < 0
    print("PASS lag, no look-ahead, one distribution, balance, calendar, sign")


def test_contribution_tax_and_same_close():
    ix = pd.bdate_range("2011-01-03", periods=9)
    z = pd.DataFrame(dict(cash=0.0, base=1.0, fast=1.0, D=np.nan, decision=ix), index=ix)
    a = pd.DataFrame(dict(r=0.0, income=0.0), index=ix)
    a.iloc[1, 0] = 0.1
    # A gain realized once. Remaining equity has the correct pro-rata cost.
    t = np.ones(len(ix))
    t[1:] = 0.4
    f = book(a, z, t, 0.0, True)
    assert np.isclose(f.stock.iloc[1] / f.nav.iloc[1], 0.4)
    assert np.isclose(f.liquid.iloc[-1], 10780)
    now = book(a, z, np.ones(len(ix)), 0.0, False, np.arange(len(ix)) == 0)
    late = book(a, z, np.ones(len(ix)), 0.0, False, np.arange(len(ix)) == 1)
    assert np.isclose(now.nav.iloc[-1], 110.0) and np.isclose(late.nav.iloc[-1], 100.0)
    z.loc[ix[1] :, "base"] = 0.7
    z.loc[ix[1], "D"] = 0.04
    flow = targets(z).flow
    assert flow.iloc[1] == 0.7 and flow.iloc[2] == 1.0


if __name__ == "__main__":
    test_prerequisites()
    test_contribution_tax_and_same_close()
    print("PASS pre-existing gain and timing of contribution")
