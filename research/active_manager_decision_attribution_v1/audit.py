from study import setup, P, company
from wealth import simulate
import pandas as pd
import numpy as np


def diagnostic(f, q, px, tr):
    z = pd.read_csv(P / "cohorts.csv")
    e = pd.read_csv(P / "events.csv")
    s = z.query("clock=='public' and h==12")
    names = ["H1", "H2", "H3", "H4", "H5", "H7"]
    print("wins", (s[names] > 0).sum().to_dict())
    print("matched total", s[["newPairs", "addPairs", "soldPairs", "newN", "addN", "soldN"]].sum().to_dict())
    print("mean by horizon", z.groupby(["clock", "h"])[names].mean().round(5))
    print("end", z.query("clock=='end' and h==12").mean(numeric_only=True).round(5).to_dict())
    for seed in range(4):
        used = []
        end = ""
        for i, r in s.iloc[seed:].iterrows():
            if r.start >= end:
                used.append(i)
                end = r.end
        print("disjoint", len(used), s.loc[used, names].mean().round(5).tolist())
    # Paired quarterly observations in circular blocks of 4, all companies together.
    rng = np.random.default_rng(292)
    idx = (rng.integers(0, len(s), (10000, 6, 1)) + np.arange(4)) % len(s)
    draws = s[names].values[idx].mean(axis=(1, 2))
    print("block intervals", np.quantile(draws, [0.025, 0.975], axis=0).round(4))
    a = e.query("clock=='public'").copy()
    a["company"] = a.t.map(company)
    a["piece"] = a.ret / a.groupby("date").new.transform("sum")
    print("new leaders", a[a.new].groupby("company").piece.sum().nlargest(4) / len(s))
    for drop in [1, 3]:
        leaders = a[a.new].groupby("company").piece.sum().nlargest(drop).index
        x = a[~a.company.isin(leaders)]
        print("drop", drop, (x[x.new].groupby("date").ret.mean() - x[x.old].groupby("date").ret.mean()).mean())
    # Match the new-name sample itself, including control-sector availability
    print("first within panel")
    first = (q > 0).idxmax()
    aa = a[a.new & a.date.eq(a.t.map(first).dt.strftime("%Y-%m-%d"))]
    print(len(aa), aa.ret.mean(), (aa.ret < 0).sum(), (aa.groupby("date").ret.mean() - s.set_index("date").old).mean())
    print(
        "matched",
        s[["first", "firstMatch", "firstSame", "newMatch", "newSame", "addMatch", "soldMatch", "again"]].mean(),
        s.firstPairs.sum(),
    )
    parts = pd.read_csv(P / "publicparts.csv")
    for y, g in parts.groupby(parts.date < "2023"):
        print(y, g.groupby("company").SPY.sum().nlargest(5))
    print("lowest", parts.groupby("company").contribution.sum().nsmallest(4))
    for t in ["NVDA", "META", "AMZN", "MSFT", "AVGO", "GOOGL", "GOOG"]:
        v = q[t]
        j = (v > 0).idxmax()
        print(
            t,
            j.date(),
            (v > 0).sum(),
            round(tr[t].iloc[-1] / tr.at[f.at[j, "public"], t] - 1, 3),
            round(v.iloc[-1] / v.loc[j], 3),
            round(v.iloc[-1] / v.loc[j] / f.flowScale.loc[j:].iloc[1:].prod(), 3),
        )
    # Compare fully rolled wealth and exposure in complete calendar months.
    nav = {}
    for b in ["P2", "P3", "SPY", "QQQ", "XLK", "VUG", "FCNTX", "SPMO"]:
        n = simulate(f, q, px, tr, "public", b)[2]
        nav[b] = n[~n.index.duplicated(keep="last")]
    r = pd.DataFrame(nav).resample("ME").last().iloc[:-1].pct_change().dropna()
    for b in ["P2", "P3", "SPY", "QQQ", "FCNTX", "SPMO"]:
        print(
            b,
            "arithmetic",
            12 * r[b].mean(),
            "geometric",
            (1 + r[b]).prod() ** (12 / len(r)) - 1,
            "vol",
            r[b].std() * 12**0.5,
        )
    for b in ["FCNTX", "P2"]:
        m = np.column_stack([np.ones(len(r)), r.SPY, r.VUG - r.SPY, r.XLK - r.SPY])
        print(b, len(r), np.linalg.lstsq(m, r[b] - r.SPY, rcond=None)[0])
    raw = pd.read_csv(P / "raw.csv")
    print("foreign", raw[raw.country != "US"].pct.sum() / len(f), "cash", (f.cash / f.nav).mean())
    # Delisted identifiers retained for adjacent marks, no imputed terminal value.
    hist = raw[raw.t.isin(["ALXN", "ATVI", "COUP", "HES", "PXD"])].copy()
    marks = (
        hist.assign(price=hist.value / hist.q)
        .pivot(index="date", columns="t", values="price")
        .reindex(f.index.strftime("%Y-%m-%d"))
    )
    rr = marks.pct_change(fill_method=None)
    print("delisted", hist.pct.sum() / len(f), rr.count().sum(), (rr < 0).sum(), rr.stack().mean(), rr.min().min())
    # First and last public sessions are deliberately not fixed to quarter boundaries.
    print("lag", (f.public - f.index).dt.days.describe())
    print("q magnitude", q.shape, (q > 0).sum().sum(), (q > 0).all().sum(), f.flowScale.prod())
    print(
        "eligible",
        len(raw),
        len(
            raw.query(
                'cat=="EC" and side=="Long" and country=="US" and currency=="USD" and private=="N" and units=="NS" and level==1'
            )
        ),
    )
    # All publicly observed classes aggregated by entity for the H3 control
    means = []
    for _, row in s.iterrows():
        g = a[(a.date == row.date) & (a.w > 0)]
        means.append(row.P2 - (g.ret * g.w).groupby(g.company).sum().div(g.groupby("company").w.sum()).mean())
    print("company H3", np.mean(means))
    assert np.allclose(z.H4, z.filter(regex="Effect$").sum(axis=1))
    assert z.missing.sum() == 0


if __name__ == "__main__":
    diagnostic(*setup())
