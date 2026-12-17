"""Sensitivity and falsification, after results. Retain the locked estimates."""

import pandas as pd
import numpy as np
from pathlib import Path
import sys

f = Path(sys.argv[1]).parent / "tables"


def read(n):
    return pd.read_csv(f / (n + ".csv"))


m = read("membership")
z = read("windows")
s = read("sales")
b = read("books")
c = read("contributions")
e = read("events")
q = z[z.h == 12]
a = q[q.g == "A"]
assert len(m) == 300 and m.groupby("y").size().eq(30).all()
assert not e.acc.duplicated().any() and (e.start > e.day).all()
assert not z[["t", "y", "h"]].duplicated().any()
assert (z.d < z.e).all() and (z.net < z.gross).all()
assert np.allclose(z.net, (1 + z.gross) * 0.999**2 - 1)
assert np.allclose(s.delta, s.etf - s.hold)
for r in read("paths").itertuples():
    v = b[b.book == r.book]
    assert np.isclose((1 + v.net).prod(), (1 + r.cagr) ** 10)
    assert np.isclose(r.arith + r.compound, r.annEx)
for r in read("attribution").itertuples():
    assert np.isclose(
        np.log1p(r.total) * 100, r.sales + r.margin + r.below + r.shares + r.rounding + r.multiple + r.dist
    )


def grow(data, fee=0.001, annualTax=0):
    old = {}
    w = 1
    for y in range(2016, 2026):
        frame = data[data.y == y]
        t = frame.t.tolist()
        if not t:
            return np.nan
        vol = sum(abs((1 / len(t) if name in t else 0) - old.get(name, 0)) for name in set(old) | set(t))
        raw = (1 + frame.gross).mean()
        old = {r.t: (1 + r.gross) / len(t) / raw for r in frame.itertuples()}
        mult = (1 - vol * fee) * raw * (1 - fee if y == 2025 else 1)
        w *= mult - annualTax * max(mult - 1, 0)
    return w**0.1 - 1


annual = read("annual")
for key, data in [("A", a), ("F", a[a.pf == "F"])]:
    total = c[c.book == key].groupby("t").contrib.sum().sort_values(ascending=False)
    print(key, "base, double fee, annual gain tax, top, top3, removed top")
    print(
        grow(data),
        grow(data, 0.002),
        grow(data, 0.001, 0.22),
        total.index[:3].tolist(),
        total.head(3).sum() / total.sum(),
        grow(data[data.t != total.index[0]]),
    )
    print("leaders", data.loc[data.groupby("y").net.idxmax(), "t"].tolist())
    for p in [data.y < 2022, data.y >= 2022]:
        print(key, data[p].groupby("y").ex.mean().mean(), data[p].ex.mean())
for k in ["SPY", "QQQ", "SPMO"]:
    x = b[b.book == k].net
    print(k, "tax", np.prod(1 + x - 0.22 * x.clip(lower=0)) ** 0.1 - 1)
for k, g in s.groupby("rule"):
    print(
        k,
        "cohort years",
        g.groupby("y").delta.mean().round(4).tolist(),
        g.groupby("y").delta.mean().mean(),
        g.groupby("y").etf.mean().mean(),
        g.groupby("y").dcash.mean().mean(),
    )
    print("sold no subsequent positive stock profit", sum(g[g.when.notna()].dcash > 0))
stock = m[m.g.isin(["A", "B"])]
print("base", stock[["opUp", "fcUp"]].agg(["sum", "count", "mean"]))
print("FY", stock.groupby("g")[["opUp", "fcUp"]].agg(["sum", "count", "mean"]))
print("gate", a.groupby("pf").hit.agg(["sum", "count"]))
print("H3", e.groupby(e.rx > 0).ex.agg(["mean", "median", "count", lambda x: sum(x > 0)]))
print("repricing", z[(z.h == 36) & (z.g == "A")].groupby(["pf", "hit"]).ex.agg(["mean", "median", "count"]))
print("H2 on A only", a.groupby("y").pf.value_counts().unstack())
print("post-article", a[a.y == 2025].groupby("pf").ex.mean())
# Within-year valuation pairs. Match using only available signal-date data.
pairs = []
for r in m[(m.g == "A") & (m.pf == "P")].itertuples():
    frame = m[(m.y == r.y) & (m.g == "A") & (m.pf == "F") & (m.sec == r.sec)].copy()
    if frame.empty:
        continue
    frame["dist"] = (
        abs(np.log(frame.mkt / r.mkt))
        + abs(frame.mom - r.mom)
        + abs(frame.margin - r.margin)
        + abs(np.log(frame.pfc / r.pfc))
    )
    v = frame.nsmallest(1, "dist").iloc[0]
    d = a[a.y == r.y].set_index("t")
    pairs.append(dict(y=r.y, t=r.t, peer=v.t, sector=r.sec, gap=d.at[r.t, "net"] - d.at[v.t, "net"], distance=v.dist))
p = pd.DataFrame(pairs)
print(p.to_string(index=False), p.gap.mean())
p.to_csv(f / "pairs.csv", index=False)
# Compare the same case with an unchanged price target.  Report empty
# counterfactual years separately, with SPY only as a sensitivity.
for key, d in [("A", a), ("F", a[a.pf == "F"])]:
    leader = c[c.book == key].groupby("t").contrib.sum().idxmax()
    left = d[d.t != leader]
    print(key, "omitted", leader, "empty years", set(range(2016, 2026)) - set(left.y))
    print(
        key,
        "rest with SPY if empty",
        np.prod(1 + left.groupby("y").net.mean().reindex(range(2016, 2026)).fillna(d.groupby("y").SPY.first())) ** 0.1
        - 1,
    )
print("unpriced A", m.query("status=='no price' and g=='A'")[["y", "t"]])
print("latest case FX", read("cases").query("t=='META'").eval("ex12*(1+fx12)"))
