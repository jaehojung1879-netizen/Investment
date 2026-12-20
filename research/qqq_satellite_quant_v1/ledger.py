import numpy as np
import pandas as pd
from panel import datestr, dv, px, tr, write
from study import G, names, pairs
from scipy.optimize import brentq
import re

fund = pd.read_csv("qqq.csv")
pattern = dict(
    AAPL="^Apple",
    MSFT="^Microsoft",
    AMZN="^Amazon",
    GOOGL="^Alphabet",
    NVDA="^NVIDIA",
    META="^Facebook|^Meta Platforms",
    TSLA="^Tesla",
    AVGO="^Broadcom",
    MU="^Micron Tech",
    AMD="^Advanced Micro",
    WMT="^Walmart",
    NFLX="^Netflix",
    INTC="^Intel Corp",
    COST="^Costco",
    CSCO="^Cisco",
    PYPL="^PayPal",
    AMAT="^Applied Materials",
    LRCX="^Lam Research",
    PLTR="^Palantir",
    ADBE="^Adobe",
    KLAC="^KLA",
    AMGN="^Amgen",
    QCOM="^QUALCOMM",
    SNDK="^Sandisk",
    TXN="^Texas Instruments",
    INTU="^Intuit",
    BIIB="^Biogen",
    BKNG="^Booking",
    GILD="^Gilead",
    HON="^Honeywell",
    ISRG="^Intuitive Surg",
    KHC="^Kraft Heinz|^The Kraft Heinz",
    MRNA="^Moderna",
    SBUX="^Starbucks",
    V="^Visa Inc",
    GE="^General Electric",
    ORCL="^Oracle",
    DELL="^Dell Tech",
    IBM="^International Business Machines",
)
fund["symbol"] = fund.name.map(
    lambda t: next(
        (k for k, p in pattern.items() if re.search(p, str(t), re.I)), str(t)
    )
)
qq = fund.groupby(["public", "symbol"]).weight.sum().unstack().fillna(0)
fx0 = (
    pd.read_csv("434/results/ledger.csv.gz", parse_dates=["execution"])
    .groupby("execution")
    .fx.first()
)
monthly = pd.read_csv(
    "434/results/monthly.csv", parse_dates=["entry", "exit"]
).set_index("exit")
dates = fx0.index[(fx0.index >= "2015-04") & (fx0.index <= "2026-11-30")].append(
    pd.DatetimeIndex(["2026-11-30"])
)
fx = fx0.reindex(dates)
fx.iloc[-1] = float(
    re.search("30-NOV-26 *</th>\\s*<td[^>]*>\\s*([.0-9]+)", open("fed").read()).group(1)
)
assets = ["QQQ", "SPY", "SPMO"] + sorted(
    set(pairs.peer)
    | set(
        t
        for i in range(4, len(G))
        for r in "ICP"
        for t in names(i, r, 10)
        + names(i, r, 5, ("NVDA", "MSFT", "AAPL"))
        + names(i, r, 5, ("WAT",))
    )
)
idx = {t: i for i, t in enumerate(assets)}
R = tr[assets].reindex(dates).pct_change(fill_method=None)
for t in assets[:3]:
    R.loc[dates[1:-1], t] = monthly.loc[dates[1:-1], t]
Y = (
    (dv[assets] / (px[assets] + dv[assets]))
    .fillna(0)
    .cumsum()
    .loc[dates]
    .diff()
    .fillna(0)
    .values
)
R = 1 + R.values
Q = np.zeros(len(assets))
Q[0] = 1


def look(d):
    z = qq[qq.index < datestr(d)]
    if not len(z):
        return None, None
    return z.index[-1], z.iloc[-1].to_dict()


lookup = [look(d) for d in dates]
logs = []
exposure = []
wealth = []


def simulate(
    rule, mode="reset", funding="lump", case="base", extra=0.0, log=True, start=0
):
    fee, spread = np.array([0.0008, 0.001]) * (2 if case == "double" else 1)
    lag = int(case == "delay")
    omit = {
        "no3": ("NVDA", "AAPL", "MSFT"),
        "noNV": ("NVDA",),
        "noWAT": ("WAT",),
        "noMU": ("MU",),
        "noMS": ("MSFT",),
        "noAA": ("AAPL",),
    }.get(case, ())
    groups = 4 if mode in ["hold4", "swap4"] else 1
    val = np.zeros((groups, len(Q)))
    basis = val.copy()
    prev = [()] * groups
    target = np.tile(Q, (groups, 1))
    total = turn = tax = withheld = real = peakwt = peakall = 0.0
    gains = {}
    nav = []
    flows = []
    twr = 1
    prior = None
    tag = "/".join([rule, mode, funding, case])

    def due(y):
        return 0.22 * max(0, gains.get(y, 0) - 2500000)

    for l, d in enumerate(dates):
        if l < start:
            continue
        last = l == len(dates) - 1
        ex = fx.iloc[l]
        paid = real = sold = buy = 0.0
        if l > start:
            g = R[l].copy()
            g[3:] *= (1 + extra) ** ((d - dates[l - 1]).days / 365.25)
            assert np.isfinite(g[val.sum(0) > 0]).all(), (
                tag,
                d,
                [assets[j] for j in np.where((val.sum(0) > 0) & ~np.isfinite(g))[0]],
            )
            val *= np.nan_to_num(g)
            div = val * Y[l]
            val -= 0.15 * div
            basis += 0.85 * div * ex
            withheld += 0.15 * div.sum() * ex
        pre = val.sum()

        def sell(a):
            nonlocal real, sold
            part = basis * np.divide(a, val, out=np.zeros_like(a), where=val > 0)
            real += a.sum() * ex - part.sum()
            sold += a.sum()
            basis[:] -= part
            val[:] -= a

        if d.month == 5 and due(d.year - 1) > 0:
            paid = due(d.year - 1)
            sell(val / pre * paid / (ex * (1 - spread) * (1 - fee)))
        add = 0 if last else (1e6 if funding == "monthly" else 1e8 * (l == start))
        flows.append(add)
        total += add
        deposit = add / ex / (1 + spread)
        k = (l - lag) // 3 + 4
        reb = (l - lag) % 3 == 0 and 4 <= k < len(G)
        before = val.sum() * ex
        if last:
            marked = before
            sell(val.copy())
            gains[d.year] = gains.get(d.year, 0) + real
            paid += due(d.year)
            final = sold * (1 - fee) * ex * (1 - spread) - paid
        else:
            sales = np.zeros_like(val)
            buys = np.zeros_like(val)
            for u in range(groups):
                b = val[u]
                dep = deposit / groups
                active = reb and (groups == 1 or (k - 4) % 4 == u)
                if rule in ["QQQ", "SPY", "SPMO"]:
                    target[u] = 0
                    target[u, idx[rule]] = 1
                elif reb and (active or (prev[u] and mode == "swap4")):
                    syms = names(k, rule, 5, omit)
                    w = 0.8 * Q.copy()
                    for t in syms:
                        w[
                            idx[t]
                            if not (case == "QQQ3" and t in ["NVDA", "AAPL", "MSFT"])
                            else 0
                        ] += 0.04
                    if active:
                        target[u] = w
                    elif mode == "swap4":
                        new = sorted(set(syms) - set(prev[u]))
                        out = sorted(set(prev[u]) - set(syms))
                        if new:
                            for t in out:
                                sales[u, idx[t]] = b[idx[t]]
                            for t in new:
                                buys[u, idx[t]] = (
                                    sales[u].sum() * (1 - fee) ** 2 / len(new)
                                )
                        target[u] = w
                    prev[u] = syms
                if mode != "new" and active and rule not in assets[:3]:
                    a = b.sum() + dep * (1 - fee)
                    n = a
                    for _ in range(7):
                        sales[u] = np.maximum(0, b - n * target[u])
                        n = a - sales[u].sum() * (2 * fee - fee**2)
                    buys[u] = np.maximum(0, n * target[u] - b)
                else:
                    buys[u] += dep * (1 - fee) * target[u]
            assert (
                abs(buys.sum() - (deposit + sales.sum() * (1 - fee)) * (1 - fee)) < 1e-5
            )
            sell(sales)
            val += buys
            basis += buys * ex
            buy = buys.sum()
            gains[d.year] = gains.get(d.year, 0) + real
            marked = val.sum() * ex
            turn += sold / (pre + deposit)
            v = val.sum(0) / val.sum()
            peakwt = max(peakwt, v[3:].max())
            pub, weights = lookup[l]
            if weights is not None and rule not in ["SPY", "SPMO"]:
                peakall = max(
                    peakall,
                    max(
                        v[idx.get(t, 0)] * (t in idx) + w * v[0]
                        for t, w in weights.items()
                    ),
                    v[3:].max(),
                )
            if (
                log
                and case == "base"
                and mode == "reset"
                and rule in ("I", "C", "P", "M")
            ):
                for j in np.where(v[3:] > 0)[0] + 3:
                    t = assets[j]
                    w = weights.get(t, 0.0) if pub else np.nan
                    exposure.append(
                        dict(
                            book=tag,
                            date=d,
                            symbol=t,
                            direct=v[j],
                            qqq=v[0],
                            published=pub,
                            reported=w,
                            combined=v[j] + v[0] * w,
                            increment=v[j] - (1 - v[0]) * w,
                            grade="B_lagged"
                            if pub and t in pattern
                            else ("C_unmatched" if pub else "U"),
                        )
                    )
        tax += paid
        if l > start:
            twr *= pre * ex / prior
        twr *= marked / (pre * ex + add)
        nav.append(twr)
        prior = marked
        if log:
            logs.append(
                dict(
                    book=tag,
                    date=d,
                    deposit=add,
                    fx=ex,
                    sales_usd=sold,
                    buys_usd=buy,
                    realized=real,
                    cgt=paid,
                    cum_wht=withheld,
                    basis=basis.sum(),
                    mark=marked,
                    twr=twr,
                    liquidation=final if last else None,
                )
            )
    if not log:
        return final
    dt = dates[start:]
    yr = (dt[-1] - dt).days.to_numpy() / 365.25
    irr = brentq(lambda r: (np.array(flows) * (1 + r) ** yr).sum() - final, -0.99, 5)
    n = np.array(nav)
    dd = n / np.maximum.accumulate(n) - 1
    bottom = dd.argmin()
    peak = n[: bottom + 1].argmax()
    rec = np.where(n[bottom:] >= n[peak])[0]
    rr = n[1:] / n[:-1] - 1
    wealth.append(
        dict(
            book=tag,
            rule=rule,
            mode=mode,
            funding=funding,
            case=case,
            start=dt[0],
            paid_in=total,
            final=final,
            mark=marked,
            xirr=irr,
            mark_cagr=twr ** (1 / yr[0]) - 1,
            vol=rr.std(ddof=1) * np.sqrt(12),
            mdd=dd.min(),
            peak=dt[peak],
            bottom=dt[bottom],
            recovery_months=bottom + rec[0] - peak if len(rec) else None,
            sales_pa=turn / yr[0],
            cgt=tax,
            wht=withheld,
            max_direct=peakwt,
            max_lookthrough=peakall or None,
        )
    )
    return final


if __name__ == "__main__":
    for funding in ["lump", "monthly"]:
        for case in [
            "base",
            "double",
            "delay",
            "no3",
            "noNV",
            "noAA",
            "noMS",
            "noWAT",
            "noMU",
            "QQQ3",
        ]:
            for r in (
                ["QQQ", "SPY", "I", "C", "P", "M"]
                if case == "base"
                else (
                    ["QQQ", "I", "C", "P"]
                    if case in ["double", "delay"]
                    else ["I", "C", "P"]
                )
            ):
                simulate(r, "reset", funding, case)
        for mode in ["new", "hold4", "swap4"]:
            for r in "IC":
                simulate(r, mode, funding)
        for r in ["SPMO", "QQQ", "I", "C", "P"]:
            simulate(r, "reset", funding, "common", start=33)
    for row in wealth:
        if row["mode"] == "reset" and row["case"] == "base" and row["rule"] in "ICP":
            goal = next(
                x["final"]
                for x in wealth
                if x["book"] == "QQQ/reset/" + row["funding"] + "/base"
            )
            row["annual_stock_shift_to_tie"] = brentq(
                lambda x: (
                    simulate(row["rule"], funding=row["funding"], extra=x, log=False)
                    - goal
                ),
                -0.75,
                1,
            )
    write(wealth, "wealth.csv")
    write(logs, "ledger.csv")
    write(exposure, "exposure.csv")
    print(pd.DataFrame(wealth).query("case=='base'").round(4).to_string(index=False))
