import pandas as pd, json, re
from pathlib import Path


def dates(ts):
    return pd.to_datetime(ts, unit="s").normalize()


def read(p):
    z = json.loads(p.read_bytes())["chart"]["result"][0]
    if not z.get("timestamp"):
        return
    idx = dates(z["timestamp"])
    c = pd.Series(z["indicators"]["quote"][0]["close"], index=idx, dtype=float)
    a = pd.Series(z["indicators"]["adjclose"][0]["adjclose"], index=idx, dtype=float)
    d = pd.Series(0.0, index=idx)
    s = pd.Series(1.0, index=idx)
    for k, x in z.get("events", {}).get("dividends", {}).items():
        t = dates(int(k))
        if t in idx:
            d[t] += x["amount"]
    end = 1
    for path in [p, Path("../ix/px", p.name)]:
        if not path.exists():
            continue
        zz = json.loads(path.read_bytes())["chart"]["result"][0]
        for k, x in zz.get("events", {}).get("splits", {}).items():
            t = dates(int(k))
            q = x["numerator"] / x["denominator"]
            if t in idx:
                s[t] = q
            elif t.year >= 2020:
                end *= q
    return pd.DataFrame(dict(p=c, d=d, a=a, raw=c * end * s.iloc[::-1].cumprod().iloc[::-1] / s)).loc[:"2019"]


def load():
    xs = {}
    for p in sorted(Path("prices").iterdir()):
        if p.name in ["KRW=X", "%5ESP500MUT"]:
            continue
        x = read(p)
        if x is not None:
            xs[p.name] = x
    for p in sorted(Path("F").glob("*.csv")):
        if p.stem in xs:
            continue
        x = pd.read_csv(p, parse_dates=["Date"], index_col="Date").loc[:"2019"]
        if len(x) < 10:
            continue
        d = (x["Adj Close"].pct_change(fill_method=None) + 1) * x.Close.shift() - x.Close
        xs[p.stem] = pd.DataFrame(dict(p=x.Close, d=d.where(d > 0.0005, 0), a=x["Adj Close"], raw=x.Close))
    ix = xs["SPY"].index
    for col in ["p", "a", "raw", "d"]:
        y = pd.DataFrame({k: q[col] for k, q in xs.items()}, index=ix)
        y.to_pickle(col + ".pkl")
    z = pd.Series(
        {d: float(v) for d, v in re.findall(r"#(\d{4}-\d\d-\d\d)\|\s*([0-9.]+)", open("fx2").read()) if v != "."}
    )
    z.index = pd.to_datetime(z.index)
    print(z.index.min(), z.index.max(), len(z), len(xs))
    z.reindex(ix, method="ffill").to_pickle("fx.pkl")


if __name__ == "__main__":
    load()
