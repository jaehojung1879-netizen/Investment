"""Attribution only. No date in the legacy summary enters strategy decisions."""

import numpy as np
import pandas as pd
from inputs import OUT, save, legacy
from events import interval, value


def extra(a, z, paths):
    spy = a["SPY"]
    old = legacy()[0]["metrics"]["PASSIVE"]["episodes"]
    # Additional pre-AGG cuts. No synthetic AGG, no full historical policy replay.
    ix = z.loc["1993-02":"2003-09"].index
    prior = []
    for j in np.flatnonzero(z.base.loc[ix].diff().lt(0)):
        day = ix[j]
        seq = z.loc[day:].iloc[:64]
        c = (1 + seq.cash).cumprod().values.copy()
        c /= c[0]
        s = spy.tr.loc[seq.index].values.copy()
        s /= s[0]
        levels = [w for w in (0.7, 1.0) if z.base.at[day] < w <= z.base.at[ix[j - 1]]]
        for mode in ["hold", "cash", "day1", "day21", "day42", "base", "fast"]:
            t = [interval(seq, day, w, mode) for w in levels]
            e, m = value(s, c, t)
            prior.append(
                dict(
                    day=day,
                    from_weight=z.base.at[ix[j - 1]],
                    to_weight=z.base.at[day],
                    mode=mode,
                    ret=e[-1] + m[-1] - 1,
                )
            )
    save("pre_AGG", prior)
    e = pd.read_csv(OUT / "events.csv", parse_dates=["sale"])
    e = e[e.asset.eq("SPY")].copy()
    e["entry"] = [z.index[z.index.get_loc(s) + int(t)] if pd.notna(t) else pd.NaT for s, t in zip(e.sale, e["first"])]
    e["during_drop"] = False
    e["to_trough"] = np.nan
    for ep in old:
        low = pd.Timestamp(ep["troughDate"])
        mask = e.entry.between(pd.Timestamp(ep["peakDate"]), low) & e.rule.ne("hold")
        e.loc[mask, "during_drop"] = True
        e.loc[mask, "to_trough"] = spy.tr.at[low] / e.loc[mask, "entry"].map(spy.tr) - 1
    save(
        "phases",
        e.groupby(["phase", "rule"])
        .agg(n=("rule", "size"), pre=("pre21", "mean"), ret=("return63", "mean"), vs_hold=("vs_hold", "mean"))
        .reset_index(),
    )
    save(
        "early",
        e[e.during_drop]
        .groupby("rule")
        .agg(n=("rule", "size"), mean_price_TR_to_bottom=("to_trough", "mean"), ret63=("return63", "mean"))
        .reset_index(),
    )
    base = e[e.rule == "base"].set_index("sale")
    flow = e[e.rule == "flow"].set_index("sale")
    # D triggered earlier than fallback, censoring means the lot was still in cash.
    earlier = flow.full < base.full.fillna(64)
    spread = flow.return63 - base.return63
    save(
        "paired",
        pd.DataFrame(
            dict(sale=flow.index, base=base.full, flow=flow.full, earlier=earlier, delta=spread, entry=flow.entry)
        ).reset_index(drop=True),
    )
    robust = []
    for sym in ["SPY", "QQQ", "SPMO"]:
        h = paths[sym, "hold", "net"]
        for rule in ("now", "wait"):
            p = paths[sym, rule, "net"]
            assert abs((p.trade / h.nav * h.nav.iloc[-1]).sum() - p.nav.iloc[-1]) < 1e-5
        for rule in ["base", "fast", "flow"]:
            p = paths[sym, rule, "net"]
            static = paths[sym, "static_" + rule, "net"]
            assert abs(p.weight.iloc[1:].mean() - static.weight.iloc[1:].mean()) < 1e-6
            q = p.loc[p.target.ne(p.target.shift())]
            assert np.max(abs(q.stock / q.nav - q.target)) < 1e-8
            totnav = p.nav.iloc[-1] / p.nav.iloc[0]
            assert np.isclose((1 + p.ret).prod(), totnav)
            for ep in old:
                lo, hi, end = ep["peakDate"], ep["troughDate"], ep["referenceRecoveryDate"]
                if pd.Timestamp(lo) < p.index[0]:
                    continue
                for start, stop, phase in [(lo, hi, "fall"), (hi, end, "rise")]:
                    gap = (p.nav.at[pd.Timestamp(stop)] / p.nav.at[pd.Timestamp(start)]) / (
                        h.nav.at[pd.Timestamp(stop)] / h.nav.at[pd.Timestamp(start)]
                    ) - 1
                    robust.append(dict(asset=sym, rule=rule, peak=lo, phase=phase, relative=gap))
    save("cycles", robust)
    print("PASS direct contribution reconciliation, static matching, target weights, wealth identity")


def cash_check(a, z, paths):
    """Supplementary diagnostics, not new selection arms. Start after any exit tax."""
    from books import book, metrics, BUY, SELL
    from events import interval

    checks = []
    cases = []
    for sym in ["SPY", "QQQ", "SPMO"]:
        price = a[sym]
        f = paths[sym, "base", "net"]
        v = z.loc[f.index]
        # Disallow a new sale solely because the BASE target has partially recovered.
        state = 1.0
        alt = []
        for step, b, d in zip(v.base.diff().fillna(0), v.base, v.D.shift().gt(0)):
            if step < 0:
                state = b
            else:
                state = 1.0 if d else max(state, b)
            alt.append(state)
        for tax in (False, True):
            checks.append(dict(asset=sym, taxed=tax, **metrics(book(price, v, alt, tax=tax), tax)))
        for i in np.flatnonzero(f.trade.values < 0):
            days = v.index[i : i + 64]
            if len(days) != 64:
                continue
            q = v.loc[days]
            levels = [w for w in (0.7, 1.0) if f.target.iloc[i] < w <= f.target.iloc[i - 1]]
            # USD 1 in cash at the reduction close. Net income reinvested, common day-63 sale.
            for rule in ["base", "fast", "day1", "day21", "day42", "flow", "cash"]:
                times = [interval(q, days[0], w, rule) for w in levels]
                cash = 1.0
                equity = basis = 0.0
                for k in range(1, 64):
                    interest = cash * q.cash.iloc[k]
                    cash += interest * 0.85
                    inc = equity * price.at[days[k], "income"]
                    equity *= 1 + price.at[days[k], "r"]
                    equity -= inc * 0.15
                    basis += inc * 0.85
                    if k in times:
                        deploy = cash * times.count(k) / sum(h >= k for h in times)
                        cash -= deploy
                        equity += deploy / (1 + BUY)
                        basis += deploy
                proceeds = equity * (1 - SELL)
                cases.append(
                    dict(
                        asset=sym, rule=rule, sale=days[0], net=cash + proceeds - 0.22 * max(0.0, proceeds - basis) - 1
                    )
                )
    save("implementation_check", checks)
    x = save("cash_cases", cases)
    save("cash_tax", x.groupby(["asset", "rule"]).net.agg(["size", "mean", "median"]).reset_index())
