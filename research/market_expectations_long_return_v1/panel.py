"""MELR1 inputs. All results and source caches stay outside the repository."""

import json, sys
from pathlib import Path
from math import prod
import numpy as np
import pandas as pd
from collect import ids, etfs

D = pd.Timestamp
root = Path(sys.argv[1])
out = root.parent / "tables"
out.mkdir(exist_ok=True)


def save(x, name):
    x.to_csv(out / (name + ".csv"), index=False, float_format="%.9g")


def members(d):
    s = set(
        "MMM GE NKE AXP GS PFE AAPL HD PG BA INTC TRV CAT IBM UNH CVX JNJ RTX CSCO JPM VZ KO MCD V DD MRK WMT XOM MSFT DIS".split()
    )
    for day, old, new in [
        ("20170901", "DD", "DWDP"),
        ("20180626", "GE", "WBA"),
        ("20190402", "DWDP", "DOW"),
        ("20200831", "XOM PFE RTX", "CRM AMGN HON"),
        ("20240226", "WBA", "AMZN"),
        ("20241108", "DOW INTC", "SHW NVDA"),
    ]:
        if D(day) <= d:
            s.difference_update(old.split())
            s.update(new.split())
    assert len(s) == 30
    return sorted(s)


omit = set("AXP GS TRV UNH JPM V MSFT NVDA".split())
sector = {
    t: k
    for k, l in dict(
        XLI="MMM GE BA CAT RTX HON",
        XLE="CVX XOM",
        XLY="HD NKE MCD AMZN",
        XLP="KO WMT PG WBA COST",
        XLK="AAPL IBM CSCO CRM MSFT",
        SMH="INTC NVDA AMD MU AVGO",
        XLC="VZ DIS META SNAP NFLX",
        XLV="AMGN MRK JNJ PFE",
        XLB="SHW DOW DD DWDP",
        XLF="V MA PYPL",
    ).items()
    for t in l.split()
}
px = {}
spl = {}


def ts(n):
    return pd.to_datetime(n, unit="s").normalize()


for t in list(ids) + etfs:
    path = root / (t + ".px")
    if not path.exists() or t == "DD":
        continue
    a = json.loads(path.read_bytes())["chart"]["result"][0]
    q = a["indicators"]
    p = pd.DataFrame(
        dict(c=q["quote"][0]["close"], a=q["adjclose"][0]["adjclose"], v=q["quote"][0]["volume"]),
        index=ts(a["timestamp"]),
    )
    px[t] = p.loc[:"2026-11-30"].dropna(subset=["c", "a"])
    spl[t] = {ts(e["date"]): e["numerator"] / e["denominator"] for e in a.get("events", {}).get("splits", {}).values()}


def factor(t, d):
    return prod(x for day, x in spl.get(t, {}).items() if day > d)


def price(t, d, k="a"):
    if t not in px or d not in px[t].index or (t != "KRW=X" and px[t].at[d, "v"] <= 0):
        return np.nan
    return px[t].at[d, k] * (factor(t, d) if k == "c" else 1)


def ret(t, d, e):
    return price(t, e) / price(t, d) - 1


us = px["SPY"].index


def nextday(d, cal=us, j=0):
    i = cal.searchsorted(d, side="right") + j
    return cal[i] if 0 <= i < len(cal) else pd.NaT


def sig(y):
    return us[us.searchsorted(D(y, 6, 1)) - 1]


def exitday(y, h):
    return nextday(D(y, 5, 1) + pd.offsets.MonthEnd(h + 1))


tags = dict(
    s="RevenueFromContractWithCustomerExcludingAssessedTax Revenues SalesRevenueNet RevenueFromContractWithCustomerIncludingAssessedTax SalesRevenueGoodsNet",
    cf="NetCashProvidedByUsedInOperatingActivities NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    cap="PaymentsToAcquirePropertyPlantAndEquipment PaymentsToAcquireProductiveAssets",
    op="OperatingIncomeLoss",
    ni="NetIncomeLoss",
    shr="WeightedAverageNumberOfDilutedSharesOutstanding",
    eps="EarningsPerShareDiluted",
    gp="GrossProfit",
    assets="Assets",
    debt="LongTermDebtNoncurrent",
    cash="CashAndCashEquivalentsAtCarryingValue",
)


def read(t):
    a = json.loads((root / (t + ".sec")).read_bytes())["facts"]["us-gaap"]
    data = {}
    for col, opts in tags.items():
        if t == "MA" and col == "s":
            opts = "Revenues"
        if t == "PG" and col == "s":
            opts = opts.replace("Revenues SalesRevenueNet", "SalesRevenueNet Revenues")
        for tag in opts.split():
            for v in a.get(tag, {}).get("units", {}).get(dict(shr="shares", eps="USD/shares").get(col, "USD"), []):
                if v["form"] != "10-K" or v["fp"] != "FY":
                    continue
                end = D(v["end"])
                day = D(v["filed"])
                if not 0 < (day - end).days < 180 or day > D("20261130"):
                    continue
                if "start" in v and not 350 <= (end - D(v["start"])).days <= 380:
                    continue
                row = data.setdefault((end, day, v["accn"]), dict(t=t, end=end, filed=day, acc=v["accn"]))
                row.setdefault(col, v["val"])
                row.setdefault(col + "Tag", tag)
    df = pd.DataFrame(data.values()).reindex(columns=["t", "end", "filed", "acc", *tags, *[k + "Tag" for k in tags]])
    return df.sort_values(["end", "filed"]).drop_duplicates("end")


annual = pd.concat([read(t) for t in ids], ignore_index=True)
annual["scale"] = 1
for scale in (1000, 1000000):
    mask = (annual.shr < 1e6) & (annual.ni / annual.shr / scale - annual.eps).abs().lt(0.02)
    annual.loc[mask, "shr"] *= scale
    annual.loc[mask, "scale"] = scale
annual["strict"] = (
    (annual.capTag == "PaymentsToAcquirePropertyPlantAndEquipment")
    & (annual.cfTag == "NetCashProvidedByUsedInOperatingActivities")
    & (annual.sTag != "SalesRevenueGoodsNet")
)
annual["fc"] = annual.cf - annual.cap
annual["fm"] = annual.fc / annual.s
annual["om"] = annual.op / annual.s
annual["adjustedShares"] = [r.shr * factor(r.t, r.filed) for r in annual.itertuples()]
annual["fps"] = annual.fc / annual.adjustedShares
save(annual, "annual")
db = {}
for t, tab in annual.groupby("t"):
    for y in range(2013, 2027):
        d = sig(y)
        u = tab.loc[(tab.filed < d) & (tab.filed >= d - pd.Timedelta(365, "d"))]
        if u.empty:
            continue
        r = u.iloc[-1].copy()
        r["mkt"] = price(t, d, "c") * r.adjustedShares / factor(t, d)
        r["pfc"] = r.mkt / r.fc if r.fc > 0 else np.nan
        db[t, y] = r


def metric(t, y):
    d = sig(y)
    r = db.get((t, y))
    b = db.get((t, y - 1))
    o = db.get((t, y - 3))
    x = dict(t=t, y=y, sec=sector.get(t), date=d, buy=nextday(d), status="missing annual")
    if r is None or b is None or not 350 <= (r.end - b.end).days <= 380:
        return x
    x.update(
        filed=r.filed,
        acc=r.acc,
        mkt=r.mkt,
        sales=r.s,
        margin=r.fm,
        prev=b.fm,
        mom=ret(t, sig(y - 1), us[us.searchsorted(D(y, 5, 1)) - 1]),
    )
    if pd.isna([r.fm, b.fm, r.s, b.s, r.shr]).any():
        return dict(x, status="missing tag")
    g = "A" if r.s > b.s and r.fm > b.fm else "B" if r.s > b.s else "C"
    x.update(
        g=g,
        strict=r.strict and b.strict,
        breaks=r.s < b.s or r.fm < b.fm,
        status="eligible" if pd.notna(price(t, d)) else "no price",
        pfc=r.pfc,
    )
    for j in (1, 3):
        z = db.get((t, y + j))
        if z is None or abs((z.end - r.end).days - j * 365) > 18:
            continue
        if j == 1:
            if pd.notna([r.op, z.op]).all():
                x["opUp"] = float(z.op > r.op)
            if pd.notna(z.fc):
                x["fcUp"] = float(z.fc > r.fc)
        else:
            x["real"] = z.fps
    past = [db[t, k].pfc for k in range(y - 3, y) if (t, k) in db and pd.notna(db[t, k].pfc)]
    if (
        len(past) >= 2
        and o is not None
        and o.s > 0
        and r.fc > 0
        and pd.notna(r.mkt)
        and abs((r.end - o.end).days - 1095) < 19
    ):
        mult = np.median(past)
        need = r.mkt / r.adjustedShares * 1.1**3 / mult
        x.update(required=need, projection=r.fps * r.s / o.s, multiple=mult)
        x["ratio"] = x["projection"] / need
        x["pf"] = "P" if x["ratio"] >= 1 else "F"
        if pd.notna(x.get("real")):
            x["hit"] = float(x["real"] >= need)
    return x


rows = []
for y in range(2016, 2026):
    for t in members(sig(y)):
        rows.append(
            metric(t, y)
            if t not in omit
            else dict(t=t, y=y, status="named case" if t in ["MSFT", "NVDA"] else "financial")
        )
panel = pd.DataFrame(rows)
save(panel, "membership")
if __name__ == "__main__":
    print(panel.groupby(["status", "y"]).size().unstack(fill_value=0))
    print(panel[~panel.status.isin(["eligible", "financial", "named case"])].groupby(["status", "t"]).y.apply(list))
    print(panel.groupby(["y", "g"]).size().unstack())
    print("days", us[-1], exitday(2025, 12), exitday(2025, 6))
    print(
        "bad",
        annual[annual.shr.notna() & annual.eps.notna() & ((annual.ni / annual.shr - annual.eps).abs() > 0.5)]
        .loc[:, ["t", "end", "eps", "ni", "shr"]]
        .tail(12),
    )
