from pathlib import Path
import pandas as pd, json

end = "2026-11-30"
funds = "SPY RSP QQQ QQQE SPMO QQQA".split()


def day(a):
    return pd.to_datetime(a, unit="s").normalize()


def read(p):
    a = json.loads(p.read_bytes())["chart"]["result"][0]
    if "timestamp" not in a:
        return None
    t = day(a["timestamp"])
    c = pd.Series(a["indicators"]["quote"][0]["close"], index=t, dtype=float).loc[:end]
    out = pd.DataFrame(
        {"p": c, "a": pd.Series(a["indicators"]["adjclose"][0]["adjclose"], index=t, dtype=float), "d": 0.0, "s": 1.0}
    ).loc[:end]
    for ev, key in [("dividends", "d"), ("splits", "s"), ("capitalGains", "d")]:
        for z in a.get("events", {}).get(ev, {}).values():
            dt = day(z["date"])
            if dt in out.index:
                out.loc[dt, key] = z["numerator"] / z["denominator"] if key == "s" else out.loc[dt, key] + z["amount"]
    return out


def load():
    h = pd.read_csv("h.csv", keep_default_na=False)
    h["code"] = h.ticker.where(h.ticker != "", "?" + h.id)
    data = {p.name: read(p) for p in sorted(Path("px").iterdir())}
    return h, {k: v for k, v in data.items() if v is not None}


if __name__ == "__main__":
    h, data = load()
    a = []
    for code, g in h.groupby("code"):
        if code not in data:
            continue
        q = data[code]
        close = q.p * (q.s.iloc[::-1].cumprod().iloc[::-1] / q.s)
        for z in g.itertuples():
            t = pd.Timestamp(z.date)
            p = close.loc[t - pd.Timedelta(days=5) : t].last_valid_index()
            if p is not None:
                a.append((code, z.date, z.name, z.val / z.shares / close[p]))
    b = pd.DataFrame(a, columns=["ticker", "d", "n", "k"])
    b.to_csv("verify.csv", index=False)
    print(
        b[(b.k - 1).abs() > 0.05]
        .groupby(["ticker"])
        .agg({"k": ["min", "max", "count"], "n": "first"})
        .round(2)
        .to_string()[:2300]
    )
    print("missing", h[~h.code.isin(data)].groupby("fund").pct.sum() / h.groupby("fund").date.nunique())
