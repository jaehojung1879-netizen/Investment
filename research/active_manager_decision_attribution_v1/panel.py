import json
import pandas as pd
from source import read, P
from prices import BASE


def stamp(ts):
    return pd.to_datetime(ts, unit="s").normalize()


def panel():
    f, h = read()
    close = {}
    tr = {}
    splits = {}
    for t in sorted(set(h.t.dropna()) | set(BASE + ["VUG", "XLK"])):
        path = P / (t + ".json")
        if not path.exists():
            continue
        j = json.loads(path.read_text())["chart"]["result"][0]
        assert j["meta"]["symbol"] == t
        dates = stamp(j["timestamp"])
        for book, v in [
            (close, j["indicators"]["quote"][0]["close"]),
            (tr, j["indicators"]["adjclose"][0]["adjclose"]),
        ]:
            s = pd.Series(v, index=dates, dtype=float)
            book[t] = s[~s.index.duplicated(keep="last")]
        splits[t] = [
            (stamp(e["date"]), e["numerator"] / e["denominator"])
            for e in j.get("events", {}).get("splits", {}).values()
        ]
    cal = tr["SPY"].dropna().loc[:"2026-12-16"].index
    px = pd.DataFrame(close).reindex(cal)
    total = pd.DataFrame(tr).reindex(cal)
    h = h[h.t.isin(px.columns)].copy()
    h["date"] = pd.to_datetime(h.date)
    f.index = pd.to_datetime(f.index)
    f["end"] = cal[cal.searchsorted(f.index, side="right") - 1]
    f["public"] = cal[
        cal.searchsorted(pd.to_datetime(f[["filed", "accepted"]].map(lambda x: x[:10]).max(axis=1)), side="right")
    ]
    import math

    h["qty"] = [r.q * math.prod(k for day, k in splits[r.t] if day > r.date) for r in h.itertuples()]
    h["ratio"] = [r.value / r.qty / px.at[f.at[r.date, "end"], r.t] for r in h.itertuples()]
    h.to_csv(P / "matched.csv", index=False)
    return f, h, px, total


if __name__ == "__main__":
    f, h, px, tr = panel()
    print(
        h[~h.ratio.between(0.99, 1.01)]
        .groupby("t")
        .agg({"pct": "sum", "ratio": ["min", "max"]})
        .sort_values(("pct", "sum"), ascending=False)
        .head(25)
    )
    print((tr.FCNTX.loc[f.end].pct_change().values - f.ret).round(4).to_list())
    print(h.groupby("date").pct.sum().round(1).to_list())
