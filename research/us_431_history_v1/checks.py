import numpy as np, pandas as pd
from types import SimpleNamespace
from history import adj, growth, cash_tax, annual, taxable, select, score, bounds, normalize, paired
from snapshot import choose
from pathlib import Path


def test_public():
    t = pd.Timestamp("2008-02-29")
    a = pd.DataFrame(
        dict(
            reportDate=pd.to_datetime(["2006-01-01", "2007-09-30", "2008-03-31"]),
            public=pd.to_datetime(["2006-03-01", "2007-11-30", "2008-06-02"]),
        )
    )
    assert choose(a, None, t).name == 1
    assert choose(a.iloc[[0, 2]], None, t) is None
    assert choose(a, None, pd.Timestamp("2008-06-02")).name == 2


def test_signal():
    days = pd.bdate_range("1998-12-01", "2001-03-16")
    z = np.random.default_rng(1).normal(0.0001, 0.01, (len(days), 24))
    p = pd.DataFrame(100 * np.cumprod(1 + z, axis=0), index=days)
    p.loc[:"2000-03-31", 0] = np.nan
    m = SimpleNamespace(p=p)
    t = pd.Timestamp("2001-02-28")
    a = score(m, np.ones(24), t)
    assert a[0] > 0
    p.loc["2001-02-01":] *= 2
    assert np.allclose(a, score(m, np.ones(24), t))
    p.loc["2001-01-31", 1] *= 2
    assert not np.allclose(a, score(m, np.ones(24), t))


def test_first_and_buffer():
    s = np.arange(25, 0, -1)
    v = np.zeros(25, bool)
    assert (select(s, v, 1) == select(s, v, 0)).all()
    v[[5, 6]] = True
    assert np.flatnonzero(select(s, v, 1)).tolist() == [0, 1, 2, 3, 5]


def test_cap():
    b = normalize(np.r_[40.0, np.ones(30)])
    y = normalize(np.r_[400.0, np.ones(30)])
    w = bounds(y, b, None)
    assert w.max() <= 0.0900001 and np.all(w < 3 * b + 1e-8) and np.isclose(w.sum(), 1)
    assert np.isclose(w[0], 0.09)


def test_split_dividend_and_exit():
    # Two-for-one split is already embedded in historical close.
    p = pd.Series([100 / 2, 50, 49, np.nan])
    d = pd.Series([0, 0, 1, 0])
    z = adj(p, d)
    assert np.allclose(z, 1)
    assert np.isclose(adj(p, d, 0.15).iloc[-1], 0.997)
    assert growth(1.0, True, True) == 0 and growth(1.0, True, False) == 1


def test_tax():
    v = np.array([5e7, 5e7])
    b = np.array([4e7, 4e7])
    fee = 0.001
    after, book, t = cash_tax(v, b, 1, 2e7, fee, fee)
    f = 1 - after.sum() / v.sum()
    assert np.isclose(t, 0.22 * (2e7 + f * (v.sum() * (1 - fee) - b.sum()) - 2500000))
    assert np.isclose(book.sum(), (1 - f) * b.sum())
    assert cash_tax(v, b, 1, 2.5e6, fee, fee)[2] == 0


def test_no_rebalance():
    dt = pd.to_datetime(["2016-10-12", "2016-12-30", "2017-12-29"])
    m = SimpleNamespace(fx=pd.Series(1.0, index=dt))
    g = np.array([[1.1], [1.1]])
    args = (m, dt, g, g * 0, {0: np.ones(1)}, 0.0003, False, dt, 0.001)
    a = taxable(*args)[0]
    b = annual(*args)[0]
    assert np.isclose(a, b) and a < 1.21e8


def test_gaps():
    x = np.zeros((38, 3))
    x[:, 1] = 0.01
    y = paired(x, x, True)
    assert y["windows36"] == 2 and y["windows60"] == 0 and y["p"] == 1


def read(name):
    return pd.read_csv(Path(__file__).parent / "result" / (name + ".csv"))


def test_source():
    s = read("sources")
    v = s[s.key.str.contains("0000932471-08-001222")].iloc[0]
    assert v.n == 509 and v.value == v.target == 109416802 and v.filingDate == "2008-05-30"
    a = read("coverage")
    assert len(a) == 88 and (a.gap == 0).all() and (a.public <= a.ref).all() and (a.ref < a.trade).all()
    assert (a.filingDate < a.public).all() and a.age.max() <= 365
    assert not a[a.trade.str.startswith("2008-03")].key.str.contains("2008-03").any()
    assert a.end.max() == "2019-12-31"


def test_wealth():
    s = read("identity")
    assert np.allclose(s.selection + s.retention + s.score - s.uncap, s.limit_vs_eligible)
    a = s.dropna()
    assert len(a) == 6 and np.allclose(a.uncap + a.replication, a.total_gap)
    v = read("performance")
    assert (v.net <= v.gross).all() and (v.double <= v.net).all()
    assert np.allclose(v.turnover, v.replacement + v.retarget)


def test_path():
    d = read("eras")
    for (book, left, right), g in d.groupby(["book", "left", "right"]):
        a = read("performance")
        s = a[(a.book == book) & (a.scope == "history")].set_index("rule")
        assert np.isclose(g.left_multiple.prod(), s.loc[left, "net"])
        assert np.isclose(g.right_multiple.prod(), s.loc[right, "net"])


def test_tax_detail():
    s = (
        read("tax_loss")
        .query("loss==False")
        .merge(read("tax").query("mult==1"), on=["book", "start", "rule", "account"])
    )
    assert len(s) == 16 and np.allclose(s.wealth, s.annual_tax_krw)


def test_crosscheck():
    c = read("crosscheck")
    assert c.n.sum() == 8081 and c.max_abs.eq(0).all()
    a = read("arithmetic")
    t = read("tests")
    both = a.merge(t, on=["book", "start", "scope", "left", "right"], validate="one_to_one")
    assert len(both) == len(t) == 79
    assert np.allclose(both.arithmetic_pa + both.compounding_pa, both.net_log_pa, atol=1e-9, rtol=0)


def test_separate_price_and_coverage():
    c = read("coverage")
    assert np.allclose(c.priced + c.unpriced, 1)
    assert c.groupby("book").size().to_dict() == {"I": 38, "V": 50}
    assert c.groupby("book").key.nunique().sum() == 79
    assert set(read("sources").key) == {
        Path(x).name for x in Path(__file__).with_name("SEC-ORDER").read_text().splitlines()
    }
    assert read("official").end.max() == "2019-12-31"
    for _, part in c.groupby("book"):
        assert part.end.tolist()[:-1] == part.trade.tolist()[1:]
