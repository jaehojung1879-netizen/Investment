"""Run from this directory. Derived tables remain private."""

import gzip, json
from pathlib import Path
import numpy as np
import pandas as pd
from panel import panel, P
from prices import BASE
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pipeline.benchmark_alpha import REALISTIC_COSTS

policy = REALISTIC_COSTS["US"]
BUY = (policy["commissionBps"] + policy["spreadBps"] / 2) / 10000
SELL = BUY + policy["sellTaxBps"] / 10000


def net(r):
    return (1 + r) * (1 - BUY) * (1 - SELL) - 1


def norm(w):
    return w / w.sum() if w.sum() > 0 else w * np.nan


def company(t):
    return {
        "GOOG": "Alphabet",
        "GOOGL": "Alphabet",
        "BRK-A": "Berkshire",
        "BRK-B": "Berkshire",
        "FOX": "Fox",
        "FOXA": "Fox",
        "NWSA": "News",
        "NWS": "News",
    }.get(t, t)


def mean(x):
    return x.mean() if len(x) else np.nan


sectors = json.load(gzip.open("../../data/research/us-capital-allocation-alpha-v1/sp500-snapshot-sectors.json.gz"))[
    "snapshots"
]


def pairs(d, tr, idx, groups):
    rows = max((s for s in sectors if s["date"] <= str(d.date())), key=lambda s: s["date"])["rows"]
    past = tr.loc[:d].tail(253)
    rt = past.pct_change(fill_method=None).dropna(axis=1, thresh=2)
    beta = rt.corrwith(rt.SPY) * rt.std() / rt.SPY.std()
    m = past.iloc[-1] / past.iloc[0] - 1
    x = pd.DataFrame(dict(m=m, b=beta)).reindex(idx).dropna()
    x = (x - x.mean()) / x.std()
    x["sector"] = [rows.get(t, {}).get("sector") for t in x.index]
    result = {}
    for name, control in [("new", "old"), ("first", "old"), ("add", "rest"), ("sold", "kept")]:
        out = []
        for t in x.index.intersection(idx[groups[name]]):
            y = x.loc[x.index.intersection(idx[groups[control]])]
            y = y[(y.sector == x.at[t, "sector"]) & (y.index.map(company) != company(t))]
            if len(y):
                out.append((t, ((y.m - x.at[t, "m"]) ** 2 + (y.b - x.at[t, "b"]) ** 2).idxmin()))
        result[name] = out
    return result


def cohorts(f, q, px, tr):
    results = []
    events = []
    for i in range(1, len(f)):
        d = f.index[i]
        last = f.iloc[i - 1]
        now = f.iloc[i]
        idx = q.columns[(q.iloc[i] + q.iloc[i - 1]) > 0]
        a = q.iloc[i - 1][idx]
        b = q.iloc[i][idx]
        passive = a * (1 + now.flow / last.nav)
        new = a == 0
        old = (a > 0) & (b > 0)
        sold = b < passive
        groups = dict(
            new=new,
            old=old,
            add=old & (b > passive),
            rest=old & (b <= passive),
            sold=sold,
            kept=old & ~sold,
            exit=b == 0,
            trim=old & sold,
            rawadd=old & (b > a),
            rawrest=old & (b <= a),
        )
        before = tr.loc[now.end, idx] / tr.loc[last.end, idx] - 1
        groups["first"] = new & (q.iloc[:i][idx].max() == 0)
        groups["again"] = new & ~groups["first"]
        groups["lossadd"] = groups["add"] & (before < 0)
        groups["lossrest"] = groups["rest"] & (before < 0)
        matched = pairs(now.end, tr, idx, groups)
        for clock in ["end", "public"]:
            start = now[clock]
            p = px.loc[start, idx]
            w = norm(p * b)
            u = norm(p * a)
            for months in [3, 6, 12, 24, 36, 60]:
                limit = start + pd.DateOffset(months=months)
                if limit > tr.index[-1]:
                    continue
                end = tr.index[tr.index.searchsorted(limit, "right") - 1]
                r = tr.loc[end] / tr.loc[start] - 1
                y = net(r[idx]).where(p.notna())
                row = dict(
                    date=d,
                    clock=clock,
                    h=months,
                    start=start,
                    end=end,
                    missing=y.isna().sum(),
                    count=len(idx),
                    P2=norm(w[y.notna()]).dot(y.dropna()),
                    P3=y[b > 0].mean(),
                    P4=norm(u[y.notna()]).dot(y.dropna()),
                    **{t: r[t] if t in BASE[3:] else net(r[t]) for t in BASE + ["VUG", "XLK"]},
                )
                for k, g in groups.items():
                    row[k] = y[g].mean()
                    row[k + "N"] = y[g].count()
                for k, v in matched.items():
                    diff = pd.Series([y[t] - y[c] for t, c in v], dtype=float)
                    row[k + "Match"] = diff.mean()
                    row[k + "Pairs"] = diff.count()
                    row[k + "Same"] = (
                        mean(pd.Series([y[t] for t, c in v], dtype=float))
                        - y[groups[dict(new="old", first="old", add="rest", sold="kept")[k]]].mean()
                    )
                for k, v in [
                    ("H1", "new old"),
                    ("H2", "add rest"),
                    ("H3", "P2 P3"),
                    ("H4", "P2 P4"),
                    ("H5", "kept sold"),
                    ("H7", "P2 SPY"),
                    ("raw", "rawadd rawrest"),
                    ("loss", "lossadd lossrest"),
                ]:
                    left, right = v.split()
                    row[k] = row[left] - row[right]
                delta = norm(w[y.notna()]) - norm(u[y.notna()])
                for k, g in [
                    ("init", new),
                    ("plus", groups["add"]),
                    ("cut", groups["trim"]),
                    ("out", groups["exit"]),
                    ("equal", old & (b == passive)),
                ]:
                    row[k + "Effect"] = (delta * (y - row["SPY"]))[g].sum()
                sale = (passive - b).clip(lower=0) * p / (passive * p).sum()
                buy = norm(((b - passive).clip(lower=0) * p)[y.notna()])
                row["avoided"] = -(sale * y.clip(upper=0)).sum()
                row["missed"] = (sale * y.clip(lower=0)).sum()
                row["reinvest"] = (sale * ((buy * y).sum() - y)).sum()
                results.append(row)
                if months == 12:
                    events.append(
                        pd.DataFrame(
                            dict(clock=clock, date=d, t=idx, ret=y, w=w, u=u, delta=delta, sale=sale, **groups)
                        )
                    )
    z = pd.DataFrame(results)
    z.to_csv(P / "cohorts.csv", index=False)
    pd.concat(events).to_csv(P / "events.csv", index=False)
    return z


def setup():
    f, h, px, tr = panel()
    assert (
        len(f) == 29
        and f.index.to_period("Q").is_monotonic_increasing
        and np.all(np.diff(f.index.to_period("Q").asi8) == 1)
    )
    # Exclude across all dates if a price mismatch would create a false exit.
    bad = h.loc[~h.ratio.between(0.99, 1.01), "t"].unique()
    h = h[~h.t.isin(bad)]
    q = h.pivot(index="date", columns="t", values="qty").fillna(0)
    f["coverage"] = h.groupby("date").pct.sum()
    f["gainResidual"] = f.nav.diff() - f.flow
    f["flowScale"] = 1 + f.flow / f.nav.shift()
    f["p1check"] = tr.FCNTX.loc[f.end].pct_change().values - f.ret
    f.to_csv(P / "overview.csv")
    return f, q, px, tr


if __name__ == "__main__":
    f, q, px, tr = setup()
    z = cohorts(f, q, px, tr)
    print(z.query("h==12").groupby("clock").mean(numeric_only=True).round(5).to_string())
