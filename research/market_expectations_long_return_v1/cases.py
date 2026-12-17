"""Known outcomes only. Source link & timestamp in filings.csv."""

import json, re
from panel import D, px, pd, np, save, ret, price, annual, us, root, nextday, factor
from collect import ids
from releases import dates

filings = []
for t in dates:
    a = json.loads((root / (t + ".sub")).read_bytes())["filings"]["recent"]
    if t in ("META", "NFLX"):
        older = json.loads((root / (t + ".old")).read_bytes())
        a = {k: a[k] + older[k] for k in a}
    for i, date in enumerate(a["filingDate"]):
        if a["form"][i] != "8-K" or "2.02" not in a["items"][i]:
            continue
        f = root / (t + date + ".8k")
        if not f.exists():
            continue
        acc = a["accessionNumber"][i].replace("-", "")
        s = f.read_text(errors="replace")
        name = re.search(r"<TYPE>EX-99[^<]+<SEQUENCE>[^<]+<FILENAME>([^\s<]+)", s)[1]
        filings.append(
            dict(
                t=t,
                date=date,
                accepted=a["acceptanceDateTime"][i],
                source=f"https://www.sec.gov/Archives/edgar/data/{ids[t]}/{acc}/{name}",
            )
        )
save(pd.DataFrame(filings), "filings")


def stats(t, a, d, b="SPY"):
    cal = px[b].index
    r = dict(
        t=t,
        b=b,
        pre=a,
        buy=d,
        close0=price(t, a, "c"),
        close=price(t, d, "c"),
        rx=ret(t, a, d),
        pre11=ret(
            t, cal[cal.searchsorted(a - pd.DateOffset(months=12))], cal[cal.searchsorted(a - pd.DateOffset(months=1))]
        ),
    )
    for h in (6, 12, 24, 36, 48, 60):
        e = nextday(d + pd.DateOffset(months=h) - pd.Timedelta(1, "d"), cal)
        if pd.isna(e):
            continue
        r[f"end{h}"] = e
        r[f"r{h}"] = ret(t, d, e)
        r[f"b{h}"] = ret(b, d, e)
        r[f"ex{h}"] = (1 + ret(t, d, e)) * 0.999**2 - (1 + ret(b, d, e)) * 0.9997**2
        if h == 12:
            p = px[t].loc[d:e, "a"]
            r["dd12"] = (p / p.cummax() - 1).min()
            r["price12"] = px[t].at[e, "c"] / px[t].at[d, "c"] - 1
            if b == "SPY":
                r["fx12"] = ret("KRW=X", d, e)
    return r


cases = []
for t, v in dates.items():
    for day in [v[0], v[2]] if t == "MU" else [v[0]]:
        a = D(day)
        if t == "COST":
            a = D("20220923")
        if t == "MA":
            a = us[us.searchsorted(a) - 1]
        r = stats(t, a, nextday(a))
        cases.append(r)
for date in ["20221027", "20240319"]:
    for t in ["000660.KS", "005930.KS", "091160.KS"]:
        a = D(date)
        d = nextday(a, px["069500.KS"].index)
        cases.append(stats(t, a, d, "069500.KS"))
for t, base in [("267260.KS", "20240423"), ("010140.KS", "20240229")]:
    a = D(base)
    cases.append(stats(t, a, nextday(a, px["069500.KS"].index), "069500.KS"))
save(pd.DataFrame(cases), "cases")
print(
    pd.DataFrame(cases)
    .reindex(columns="t pre buy close0 close rx pre11 r12 b12 ex12 r24 ex24 r36 dd12".split())
    .round(4)
    .to_string(index=False)
)
links = []
for t, fy, from_date in [
    ("META", 2022, "20230202"),
    ("NVDA", 2023, "20230525"),
    ("PYPL", 2021, "20220202"),
    ("MSFT", 2022, "20230125"),
    ("COST", 2022, "20220926"),
    ("AMD", 2022, "20230503"),
    ("MA", 2021, "20220127"),
    ("ZM", 2021, "20210302"),
]:
    s = annual[annual.t == t]
    x = s[s.end.dt.year == fy].iloc[-1]
    y = s[s.end.dt.year == fy + 2].iloc[-1]
    d = D(from_date)
    e = nextday(y.filed)
    a = px[t].at[d, "c"]
    b = px[t].at[e, "c"]
    if (
        pd.isna([x.ni, y.ni, x.eps, y.eps, x.adjustedShares, y.adjustedShares]).any()
        or min(x.ni, y.ni, x.op, y.op, x.eps, y.eps) <= 0
        or pd.isna([x.op, y.op, x.s, y.s]).any()
    ):
        continue
    ex = x.eps / factor(t, x.filed)
    ey = y.eps / factor(t, y.filed)
    ratios = dict(
        sales=y.s / x.s,
        margin=y.om / x.om,
        below=(y.ni / y.op) / (x.ni / x.op),
        shares=x.adjustedShares / y.adjustedShares,
        rounding=(ey / ex) / (y.ni / x.ni * x.adjustedShares / y.adjustedShares),
        multiple=(b / ey) / (a / ex),
        dist=(1 + ret(t, d, e)) / (b / a),
    )
    assert abs(np.prod(list(ratios.values())) - 1 - ret(t, d, e)) < 1e-7, (t, ratios)
    links.append(
        dict(
            t=t,
            d=d,
            e=e,
            eps0=ex,
            eps1=ey,
            pe0=a / ex,
            pe1=b / ey,
            total=ret(t, d, e),
            spy=ret("SPY", d, e),
            **{k: 100 * np.log(v) for k, v in ratios.items()},
        )
    )
save(pd.DataFrame(links), "attribution")
print(pd.DataFrame(links).round(3).to_string(index=False))
