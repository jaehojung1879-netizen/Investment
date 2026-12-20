import json
import numpy as np
import pandas as pd
from pathlib import Path
from panel import D, E, datestr, dv, px, q, read, spl, tr, write
from study import F, G, equal, mult, names

s = pd.read_csv("352/results/US/candidate-support.csv.gz", parse_dates=["date"])
s = s[s.date.isin(pd.to_datetime(pd.read_csv(D / "coverage.csv").source))]
changes = []
hist = []
alternative = []
adjusted = []
old = set()
for i, g in enumerate(G):
    a = s[s.date == pd.Timestamp(pd.read_csv(D / "coverage.csv").source.iloc[i])]
    S = set(a.member)
    changes.append(
        dict(
            date=q[i],
            listed=len(S),
            add="|".join(sorted(S - old)) if i else None,
            removed="|".join(sorted(old - S)) if i else None,
            missing_quotes=(a.reason == "NO_DECISION_QUOTE").sum(),
            split_gaps=a.capState.eq("SPLIT_BETWEEN_FILING_AND_OBSERVATION").sum(),
            split_tickers="|".join(
                a.loc[a.capState.eq("SPLIT_BETWEEN_FILING_AND_OBSERVATION"), "member"]
            ),
            proxy_weight_unresolved=1 - g.proxyWeight.sum(),
        )
    )
    old = S
    cap = g.cap.copy()
    if i:
        b = G[i - 1]
        u = b.index.intersection(g.index)
        growth = px.loc[q[i], u] / px.loc[q[i - 1], u]
        scale = (g.cap[u] / b.cap[u] / growth).median()
        for t in a.loc[
            a.capState.eq("SPLIT_BETWEEN_FILING_AND_OBSERVATION"), "priceTicker"
        ]:
            if t in b.index and t not in g.index:
                cap[t] = b.at[t, "cap"] * px.at[q[i], t] / px.at[q[i - 1], t] * scale
        if i == 49 and "WAT" in cap:
            cap = cap.drop("WAT")
    rank = cap.sort_values(ascending=False).dropna().index[:5].tolist()
    adjusted.append(rank)
    if i >= 4 and i + 4 < len(E):
        z = mult(i, i + 4)
        orig = names(i, "I")
        next5 = g.index[5:10]
        base = equal(i, i + 4, "I")
        A = np.array([z[t] for t in orig])
        alternative.append(
            dict(
                date=q[i],
                orig="|".join(orig),
                carry="|".join(rank),
                base=0.2 * (base + 1 - z["QQQ"] * F),
                carry_effect=0.2 * (np.mean([z[t] for t in rank]) - z["QQQ"]) * F,
                rank6_10=0.2 * (np.mean([z[t] for t in next5]) - z["QQQ"]) * F,
                one_loss=0.04 * (A.sum() - A.max() - 5 * z["QQQ"]) * F,
                one_double=0.04 * (A.sum() - A.min() + 2 - 5 * z["QQQ"]) * F,
            )
        )
    for r in "ICP" if i >= 4 else "I":
        for t in names(i, r):
            y = tr.loc[E[i] : E[min(len(E) - 1, i + 4)], t]
            hist.append(
                dict(
                    decision=q[i],
                    rule=r,
                    symbol=t,
                    missing=y.isna().sum(),
                    daily_count=len(y),
                    split_events=spl.loc[y.index, t].count(),
                    div_events=dv.loc[y.index, t].count(),
                    max_abs_daily=y.pct_change(fill_method=None).abs().max(),
                    mature=i + 4 < len(E),
                )
            )
write(changes, "membership.csv")
write(hist, "paths.csv")
write(alternative, "boundary.csv")
print(pd.DataFrame(alternative).mean(numeric_only=True))
print(pd.DataFrame(hist).sum(numeric_only=True))
rows = []
for i in range(4, len(G) - 4):
    for r in "ICP":
        for t in names(i, r):
            fut = next((j for j in range(i + 1, i + 5) if t in names(j, "I")), None)
            old = any(t in names(j, "I") for j in range(i + 1))
            rows.append(
                dict(
                    rule=r,
                    symbol=t,
                    decision=q[i],
                    ever_top=old,
                    top_next_4=fut is not None,
                    first_lead=(fut - i if fut and not old else None),
                    net_vs_Q=(mult(i, i + 4)[t] - mult(i, i + 4)["QQQ"]) * F,
                )
            )
write(rows, "leaders.csv")
z = pd.DataFrame(rows)
print(
    z.groupby("rule").agg(
        {"top_next_4": "sum", "first_lead": "count", "symbol": "nunique"}
    )
)
print(z.dropna().to_string(index=False))


# Fiscal year net income / diluted shares at the last annual report filed before execution.
def fy(t, d):
    p = Path("cache/sec_" + t + ".gz")
    if not p.exists() or t in ["BRK-B", "XOM"]:
        return
    a = read("sec_" + t)["facts"]["us-gaap"]

    def data(field, unit):
        x = a.get(field, {}).get("units", {}).get(unit, [])
        return {
            (h["end"], h["accn"]): h
            for h in x
            if h.get("form") == "10-K"
            and "start" in h
            and h["filed"] < datestr(d)
            and 350 <= (pd.Timestamp(h["end"]) - pd.Timestamp(h["start"])).days <= 380
        }

    n = data("NetIncomeLoss", "USD")
    b = data("WeightedAverageNumberOfDilutedSharesOutstanding", "shares")
    if not n or not b:
        return
    end = max(k[0] for k in n)
    keys = [k for k in n if k[0] == end and k in b]
    if not keys:
        return
    k = min(keys, key=lambda k: n[k]["filed"])
    y = n[k]
    count = b[k]["val"]
    if y["val"] <= 0 or count <= 0 or (d - pd.Timestamp(end)).days > 550:
        return
    factor = spl.loc[spl.index > pd.Timestamp(y["filed"]), t].prod()
    return y["val"], count * factor, k[1], y["filed"]


fund = []
for h in pd.read_csv(D / "events.csv").itertuples():
    if h.event not in ["first", "left", "gap"]:
        continue
    for m in [4, 12, 20]:
        for i, j in [(h.i - m, h.i), (h.i, h.i + m)]:
            if i < 0 or j >= len(E):
                continue
            t = h.symbol
            a = fy(t, E[i])
            b = fy(t, E[j])
            pr = np.log(px.at[E[j], t] / px.at[E[i], t])
            tot = np.log(mult(i, j)[t])
            x = dict(
                symbol=t,
                event=h.event,
                date=h.date,
                months=m * 3,
                side="pre" if j == h.i else "post",
                log_price=pr,
                log_distributions=tot - pr,
                log_total=tot,
                log_QQQ=np.log(mult(i, j)["QQQ"]),
            )
            if a and b:
                ni = np.log(b[0] / a[0])
                dil = -np.log(b[1] / a[1])
                x.update(
                    log_profit=ni,
                    log_dilution=dil,
                    log_PE=pr - ni - dil,
                    start_filing=a[2],
                    end_filing=b[2],
                    from_filed=a[3],
                    to_filed=b[3],
                )
            fund.append(x)
write(fund, "fundamentals.csv")
print(
    pd.DataFrame(fund)
    .query("event=='first' & months==12 & side=='post'")
    .round(4)
    .to_string(index=False)
)
# Identify a lagged industry, size and momentum control for I as a concentration diagnostic.
c = []
for i in range(4, len(E) - 4):
    g = G[i]
    z = pd.DataFrame({"log": np.log(g.cap), "mom": g.mom_12_1})
    z = (z - z.mean()) / z.std()
    for t in names(i, "I"):
        pool = g[(g.sector == g.loc[t, "sector"]) & (g.cap_rank > 5)]
        dist = ((z.loc[pool.index] - z.loc[t]) ** 2).sum(axis=1, min_count=2).dropna()
        if len(dist):
            u = dist.idxmin()
            c.append(
                dict(
                    decision=q[i],
                    symbol=t,
                    peer=u,
                    distance=dist[u],
                    cap_ratio=g.at[t, "cap"] / g.at[u, "cap"],
                    diff=F * (mult(i, i + 4)[t] - mult(i, i + 4)[u]),
                )
            )
write(c, "I_diagnostic.csv")
print(pd.DataFrame(c).median(numeric_only=True), pd.DataFrame(c)["diff"].mean())
records = []
for row in json.load(open("lineage.json"))["collection_security_links"]:
    k = row["audit_identifier"]
    h = row.get("event_issuer_link") or {}
    records.append(
        dict(
            ticker=k,
            quarters=int((s.member == k).sum()),
            proxy_quarters=int(((s.member == k) & (s.reason == "IN_REPLICA")).sum()),
            **{
                z: h.get(z)
                for z in [
                    "event",
                    "issuer_cik",
                    "event_date",
                    "cash_usd_per_share",
                    "successor_ticker",
                    "successor_shares_per_share",
                    "economic_return_verified",
                    "url",
                ]
            },
        )
    )
write(records, "lineage_audit.csv")
# #434 QQQ verification including cash tax and contribution timing
x = pd.read_csv("434/results/ledger.csv.gz").query(
    "asset=='QQQ' and window=='primary' and strategy=='hold' and scenario=='base'"
)
m = pd.read_csv("434/results/monthly.csv").set_index("exit")
out = []
for f, b in x.groupby("funding"):
    value = basis = wh = 0
    error = []
    for i, r in enumerate(b.itertuples()):
        if i:
            value *= 1 + m.at[r.execution, "QQQ"]
            withheld = r.cumulative_wht_krw - wh
            value -= withheld / r.fx
            basis += withheld * 0.85 / 0.15
            wh = r.cumulative_wht_krw
        value += r.deposit_krw / (r.fx * 1.001) * 0.9992
        basis += r.deposit_krw / 1.001 * 0.9992
        if i < len(b) - 1:
            error.append(value * r.fx - r.post_krw)
        else:
            final = value * 0.9992 * r.fx * 0.999 - 0.22 * max(
                0, value * r.fx - basis - 2500000
            )
    out.append(
        dict(
            funding=f,
            calculated=final,
            reference=r.post_krw,
            diff=final - r.post_krw,
            max_mark_error=max(np.abs(error)),
        )
    )
write(out, "long_434.csv")
