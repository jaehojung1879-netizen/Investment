"""US-REENTRY-NET-01. New data cache outside the repo. No imports from legacy runners."""

import base64, gzip, hashlib, json, os
from pathlib import Path
from urllib.request import Request, urlopen
import exchange_calendars as xc
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = Path(os.environ.get("REENTRY_CACHE", Path.cwd() / "local/raw"))
OUT = Path(os.environ.get("REENTRY_OUT", Path.cwd() / "local/results"))
OUT.mkdir(exist_ok=True, parents=True)
END = "2026-11-30"


def save(name, rows):
    a = pd.DataFrame(rows)
    a.to_csv(OUT / (name + ".csv"), index=False, float_format="%.10g")
    return a


def sources():
    urls = {
        i + ".csv": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=" + i
        for i in ["DTB3", "T10Y3M", "VIXCLS", "BAMLH0A0HYM2"]
    }
    for i in ["SPY", "QQQ", "SPMO", "GSPC", "AGG"]:
        key = "agg2" if i == "AGG" else i + ".y"
        urls[key] = (
            "https://query2.finance.yahoo.com/v8/finance/chart/"
            + ("%5EGSPC" if i == "GSPC" else i)
            + "?period1="
            + str({"AGG": 946684800, "GSPC": 631152000}.get(i, 728524800))
            + "&period2=1796083200&interval=1d&events=div%2Csplits"
            + ("" if i == "AGG" else "%2CcapitalGains")
            + "&includeAdjustedClose=true"
        )
    return urls


def acquire():
    RAW.mkdir(exist_ok=True, parents=True)
    rows = []
    for name, url in sources().items():
        p = RAW / name
        if not p.exists():
            with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; research)"}), timeout=45) as f:
                data = f.read()
            if len(data) < 1000:
                raise ValueError(name)
            p.write_bytes(data)
        rows.append(dict(file=name, url=url, sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
    save("sources", rows)


def legacy():
    folder = ROOT / "docs/research-program/results"
    p = folder / "regime-policy-v1/US-result.json"
    assert (
        hashlib.sha256(p.read_bytes()).hexdigest() == "d8da4513e9fbe2e49c4aa305c317d3229d21218f112107218103b07d98e9b600"
    )
    j = json.loads(p.read_bytes())
    p = folder / "rp1-c1-us-exposure-formal-20261024/payload/result.json.gz.b64"
    r = json.loads(gzip.decompress(base64.b64decode(p.read_bytes())))
    return j, pd.DataFrame(r["candidates"]["C1"]["diagnostics"]["falseAlarmList"])


def read_asset(name, grid):
    j = json.loads((RAW / ("agg2" if name == "AGG" else name + ".y")).read_bytes())["chart"]["result"][0]
    assert j["meta"]["symbol"].strip("^") == name
    ix = pd.to_datetime(j["timestamp"], unit="s").normalize().as_unit("ns")
    a = pd.DataFrame(j["indicators"]["quote"][0], index=ix)
    assert ix.equals(grid[grid >= ix[0]]) and a.close.gt(0).all()
    a["div"] = 0.0
    for kind in ["dividends", "capitalGains"]:
        for d in j.get("events", {}).get(kind, {}).values():
            day = pd.Timestamp(d["date"], unit="s").normalize()
            assert day in ix
            a.at[day, "div"] += d["amount"]
    a["income"] = a["div"] / a.close.shift()
    a["r"] = a.close.pct_change() + a.income
    a["tr"] = (1 + a.r.fillna(0)).cumprod()
    a["adj"] = j["indicators"]["adjclose"][0]["adjclose"]
    return a


def fred(name, grid):
    v = pd.read_csv(RAW / (name + ".csv"), index_col=0, parse_dates=True, na_values=["."]).iloc[:, 0].dropna()
    v.index = v.index.as_unit("ns") + pd.Timedelta(days=4)
    return v.reindex(grid, method="ffill", tolerance=pd.Timedelta(days=10))


def decisions(c, spread, vix):
    ix = c.index
    w = ix.to_period("W-FRI")
    m = ix.to_period("M")
    # Only completed weeks. A later quote cannot change the sampled value.
    weekly = ~w.duplicated(keep="last")
    weekly[-1] = False
    end = ~m.duplicated(keep="last")
    slow = ((spread > 0) & (spread.rolling(504).min() < 0))[end].reindex(ix, method="ffill").fillna(False)
    v = vix[weekly].expanding(156).apply(lambda x: ((x < x[-1]).sum() + 0.5 * (x == x[-1]).sum()) / len(x), raw=True)
    fast = (c < c.rolling(200).mean()).astype(int) + (c.pct_change().rolling(63).std() * np.sqrt(252) > 0.25).astype(
        int
    )
    gate = slow | v.ge(0.8).reindex(ix, fill_value=False)
    base = pd.Series(np.select([fast.eq(2), fast.eq(1) & gate], [0.4, 0.7], default=1.0), index=ix)
    br = (fast == 1) & (c > c.shift().rolling(20).max())
    z = pd.DataFrame(dict(base=base, fast=base.mask(br, 1.0), decision=ix, flags=fast, gate=gate, break20=br))
    return z.where(pd.Series(weekly, index=ix), axis=0).shift().ffill()


def timing(ix):
    # Hurricane Sandy was not known at the start of the last planned five sessions.
    plan = ix.union(
        pd.to_datetime(["2012-10-29", "2012-10-30"]).as_unit("ns").intersection(pd.date_range(ix.min(), ix.max()))
    )
    rows = []
    for m in plan.to_period("M").unique():
        days = plan[plan.to_period("M") == m]
        if len(days) < 16:
            continue
        for place in (0, 10):
            t = ix.get_indexer([days[-5 - place]])[0]
            e = ix.get_indexer([days[-1 - place]])[0]
            u = ix.get_indexer([days[0]])[0]
            if min(t, e, u) >= 0:
                rows.append([u, t, t + 1, e, place])
    return rows


def imbalance(s, b):
    return 0.60 - 0.60 * s / (0.60 * s + 0.40 * b)


def get():
    acquire()
    ix = xc.get_calendar("XNYS", start="1990-01-01", end="2026-12-31").sessions
    ix = ix[ix <= END].as_unit("ns")
    a = {s: read_asset(s, ix) for s in ["SPY", "AGG", "QQQ", "SPMO", "GSPC"]}
    save(
        "coverage",
        [
            dict(
                asset=k,
                start=v.index[0],
                end=v.index[-1],
                n=len(v),
                distributions=(v["div"] != 0).sum(),
                max_adjusted_gap=(v.r - v.adj.pct_change()).abs().max(),
                max_return=v.r.max(),
                min_return=v.r.min(),
            )
            for k, v in a.items()
        ],
    )
    z = decisions(a["GSPC"].close, fred("T10Y3M", ix), fred("VIXCLS", ix))
    z["cash"] = fred("DTB3", ix).shift() * ix.to_series().diff().dt.days / 36000
    z["oas"] = fred("BAMLH0A0HYM2", ix).diff(21)
    z["D"] = np.nan
    z["wait"] = False
    for u, t, b, e, p in timing(ix):
        if ix[u] < pd.Timestamp("2003-10-01") or p:
            continue
        s, h = [a[k].at[ix[t], "tr"] / a[k].at[ix[u - 1], "tr"] for k in ["SPY", "AGG"]]
        z.at[ix[t], "D"] = imbalance(s, h)
        z.at[ix[b if s < h else e], "wait"] = True
    assert z.cash.loc["2003-10":].notna().all()
    return a, z
