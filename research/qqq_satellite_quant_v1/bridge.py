import json
import numpy as np
import pandas as pd
from panel import cal, datestr, px, read, tr, write
from itertools import combinations

f = (1 - 0.0008) * (1 - 0.00083)
f2 = (1 - 0.00083) / (1 + 0.0008)


def audit(h):
    s = pd.read_csv(f"352/results/US/full-contribution-{h}.csv.gz")
    c = (
        pd.read_csv(f"351/results/US/cohorts-{h}.csv.gz")
        .query("config=='PRICE_CONFIRMED'")
        .set_index("date")
    )
    s["S"] = s.netReturn - s.netExcessContribution / s.weight
    g = s.groupby("date")
    S = g.S.median()
    Q = S + c.legacy - c.legacyVsQQQ
    print(
        h,
        (g.S.max() - g.S.min()).max(),
        (g.weight.sum() - 1).abs().max(),
        (g.netExcessContribution.sum() - c.passive).abs().max(),
    )
    m = pd.read_csv("434/results/monthly.csv", parse_dates=["entry", "exit"]).set_index(
        "entry"
    )
    i = cal.get_indexer(pd.to_datetime(S.index)) + 1
    for t, x in [("SPY", S), ("QQQ", Q)]:
        a = tr[t].values
        z = (a[i + h] / a[i] * f - 1) - x.reindex(S.index).values
        chk = []
        for day, end, v in zip(cal[i], cal[i + h], x.reindex(S.index)):
            if day in m.index and end in set(m.exit):
                y = m.loc[(m.index >= day) & (m.exit <= end), t]
                if y.notna().all():
                    chk.append((1 + y).prod() * f - 1 - v)
        print(t, "434 abs median/max", np.median(np.abs(chk)), max(np.abs(chk)))
        print(
            t,
            "same H Yahoo abs median/max",
            np.median(abs(z)),
            max(abs(z)),
            "434 exact",
            sum((cal[i].isin(m.index)) & (cal[i + h].isin(m.exit))),
        )
    return s


audit(126)
s = audit(252)
nav = json.load(open("344/results/nav-segments.json"))[0]["segments"][0]
daily = pd.DataFrame(nav["daily"]).set_index("date").nav
conc = {
    r["signal"]: r["sector_weights"]
    for r in json.load(open("344/results/concentration.json"))
    if r["k"] == 5 and r["weighting"] == "company_market_cap"
}
ref = (
    pd.read_csv("344/results/fixed-holding-performance.csv")
    .query("weighting=='equal_company' and k==5 and horizon==252")
    .set_index("signal_year")
)
facts = read("sec_AMZN")["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"][
    "shares"
]
pool = "AAPL MSFT GOOG GOOGL AMZN NVDA META TSLA BRK-B PKG AVGO LLY JPM".split()
comb = np.array(
    [ix for ix in combinations(range(len(pool)), 5) if not {2, 3} <= set(ix)]
)
rows = []
prev = 1
for r in nav["weekly"]:
    e = pd.Timestamp(r["entry"])
    i = cal.get_loc(e)
    d = datestr(cal[i - 1])
    h = cal[i + 252]
    y = (
        daily[(daily.index > r["entry"]) & (daily.index <= r["mark"])]
        / prev
        / (1 - r["fee"])
    )
    prev = r["nav"]
    a = tr.loc[pd.to_datetime(y.index), pool] / tr.loc[e, pool]
    rm = np.sqrt(((a.values.T[comb].mean(1) - y.values) ** 2).mean(1))
    chosen = [pool[j] for j in comb[rm.argmin()]]
    b = s[s.date == d].sort_values("weight", ascending=False).set_index("ticker")
    top = list(b.index[:5])
    x = b.netReturn - b.S
    z = tr.loc[h] / tr.loc[e]
    raw = z - z.SPY
    converted = ["GOOG" if t == "GOOGL" else t for t in top]
    sec = conc[d]
    m = sec.get("Materials", 0)
    cnt = max([v for v in facts if v["filed"] < d], key=lambda k: k["end"])["val"]
    implied = (
        m
        / sec["Consumer Discretionary"]
        * cnt
        * px.at[pd.Timestamp(d), "AMZN"]
        / px.at[pd.Timestamp(d), "PKG"]
        if m
        else None
    )
    v = x[top].mean()
    w = v + ((x.PKG - x.NVDA) / 5 if m else 0)
    repl = [t if not (m and t == "NVDA") else "PKG" for t in top]
    obs = raw[top].mean() * f
    swap = raw[repl].mean() * f
    cl = raw[chosen].mean() * f
    rows.append(
        dict(
            date=d,
            entry=e,
            exit=h,
            group="PKG14" if m else ("other24" if d[:4] == "2023" else d[:4]),
            top352=" ".join(top),
            fit344=" ".join(chosen),
            nav_rmse_bp=rm.min() * 1e4,
            next_rmse_bp=np.partition(rm, 1)[1] * 1e4,
            class_only=raw[converted].mean() * f,
            mat=m,
            implied_shares=implied,
            corrected_weight=m / (1000 - 999 * m),
            NVDA=x.get("NVDA"),
            PKG=x.get("PKG"),
            spy352=b.S.median(),
            base=v,
            fixed_swap=w,
            swap_impact=v - w,
            common352=obs,
            common_swap=swap,
            common_class_selection=cl,
            common_cost344=cl * f2 / f,
            restore_nvda=(raw.NVDA - raw[top[-1]]) * f / 5
            if "NVDA" not in b.index
            else 0,
            low_one_slot=v + (x.min() - x[top].max()) / 5,
            high_one_slot=v + (x.max() - x[top].min()) / 5,
        )
    )
a = pd.DataFrame(rows)
write(a, "rank_bridge.csv")
print(a.groupby("group").mean(numeric_only=True).T.to_string())
print(a.groupby(["group", "fit344"]).size().to_string()[:1200])
for year, b in [("ALL", a), *a.groupby(a.date.str[:4])]:
    u = ref.loc[year, "mean_excess"]
    print(
        year,
        b.base.mean(),
        u,
        b.fixed_swap.mean() - u,
        b.common_cost344.mean() - u,
        b.nav_rmse_bp.max(),
        b.next_rmse_bp.min(),
    )
print(a.implied_shares.describe(), a.swap_impact.mean())
