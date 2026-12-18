import numpy as np
import pandas as pd
from scipy.optimize import brentq
from inputs import save

BUY, SELL = 0.0008, 0.00083


def targets(z):
    base = z.base.to_numpy()
    step = np.diff(base, prepend=1.0).round(5)
    t = pd.DataFrame(dict(hold=1.0, base=z.base, fast=z.fast), index=z.index)
    d = 1.0
    pulse = z.D.shift().gt(0).to_numpy()
    a = []
    for i, x in enumerate(step):
        if x:
            d = base[i]
        if pulse[i] and i and base[i - 1] < 1 and x >= 0:
            d = 1.0
        a.append(d)
    t["flow"] = a
    for h in (1, 21, 42):
        # Separate obligations. A later reduction cannot spend the same equity twice.
        due = np.zeros(len(z) + h)
        cash = 0.0
        w = []
        for i, x in enumerate(step):
            cash = max(0.0, cash - due[i])
            sold = min(max(-x, 0.0), 1.0 - cash)
            due[i + h] = sold
            cash += sold
            w.append(round(1 - cash, 6))
        t["day" + str(h)] = w
    return t


def book(a, z, target, fee=1.0, tax=False, dca=None, weekly=False):
    ix = z.index
    cashrate = z.cash.to_numpy()
    r = a.r.loc[ix].to_numpy()
    inc = a.income.loc[ix].to_numpy()
    buy, sell = fee * BUY, fee * SELL
    it, gt = (0.15, 0.22) if tax else (0.0, 0.0)
    stock = basis = 10000.0 if dca is None else 0.0
    cash = 0.0
    first = ~ix.to_period("M").duplicated()
    reb = z.decision.ne(z.decision.shift()).to_numpy()
    prior = 1.0
    rows = []
    for i, w in enumerate(target):
        nav = stock + cash
        weight = stock / nav if nav else 0.0
        gap = cash * (r[i] - cashrate[i]) if i else 0.0
        dividend = interest = charge = 0.0
        if i:
            dividend = stock * inc[i]
            interest = cash * cashrate[i]
            charge = it * (dividend + interest)
            stock = stock * (1 + r[i]) - dividend * it
            basis += dividend * (1 - it)
            cash += interest * (1 - it)
        deposit = 100.0 if dca is not None and first[i] else 0.0
        cash += deposit
        trade = cost = 0.0
        if dca is not None:
            change = cash if dca[i] else 0.0
        elif w != prior or weekly and reb[i]:
            change = w * (stock + cash) - stock
        else:
            change = 0.0
        if change > 1e-9:
            trade = min(cash / (1 + buy), change / (1 + w * buy))
            cost = trade * buy
            basis += trade + cost
            stock += trade
            cash -= trade + cost
        elif change < -1e-9:
            gainrate = max(0.0, 1 - sell - basis / stock)
            sold = min(stock, -change / (1 - w * (sell + gt * gainrate)))
            trade = -sold
            basis *= 1 - sold / stock
            stock -= sold
            cost = sold * sell
            charge += sold * gt * gainrate
            cash += sold * (1 - sell - gt * gainrate)
        prior = w
        assert cash >= -1e-6 and stock >= -1e-6
        cash = max(0.0, cash)
        end = stock + cash
        ret = (end / (nav + deposit) - 1) if (nav + deposit) > 0 else 0.0
        assert (
            abs(
                end
                - (
                    nav
                    + deposit
                    + (nav * weight * r[i] + (1 - weight) * nav * cashrate[i] if i else 0.0)
                    - cost
                    - charge
                )
            )
            < 1e-6
        )
        rows.append((end, ret, stock, cash, weight, trade, cost, charge, gap, deposit, dividend, interest, basis, w))
    f = pd.DataFrame(
        rows, index=ix, columns="nav ret stock cash weight trade cost tax gap deposit div interest basis target".split()
    )
    f["liquid"] = f.nav - f.stock * sell - gt * (f.stock * (1 - sell) - f.basis).clip(lower=0)
    return f


def irr(f, end):
    q = f.deposit[f.deposit > 0]
    times = (f.index[-1] - q.index).days.to_numpy() / 365.25
    return brentq(lambda x: q.to_numpy() @ ((1 + x) ** times) - end, -0.999, 10)


def metrics(f, final_tax=False):
    n = (f.index[-1] - f.index[0]).days / 365.25
    final = f.liquid.iloc[-1] if final_tax else f.nav.iloc[-1]
    q = f.deposit.sum()
    curve = (1 + f.ret).cumprod()
    mo = (1 + f.ret).groupby(f.index.to_period("M")).prod() - 1
    g = irr(f, final) if q else (final / 10000) ** (1 / n) - 1
    return dict(
        end=final,
        paid=q or 10000,
        growth=g,
        mdd=(curve / curve.cummax() - 1).min(),
        cvar=mo[mo <= mo.quantile(0.05)].mean(),
        exposure=f.weight.iloc[1:].mean(),
        buys=(f.trade > 0).sum(),
        sells=(f.trade < 0).sum(),
        turnover=(f.trade.abs() / f.nav).sum() / (2 * n),
        fees=f.cost.sum(),
        tax=f.tax.sum(),
        liquidation=f.nav.iloc[-1] - final,
        missed=f.gap.sum(),
        positive_gap=f.gap.clip(lower=0).sum(),
        interest=f.interest.sum(),
        distributions=f["div"].sum(),
        annual_arithmetic=f.ret.mean() * 252,
        annual_log=np.log1p(f.ret).mean() * 252,
    )


def simulate(a, z):
    paths = {}
    summary = []
    for sym in ("SPY", "QQQ", "SPMO"):
        date = "2015-11" if sym == "SPMO" else "2003-10"
        v = z.loc[date:]
        t = targets(z).loc[date:].copy()
        for rule in ["base", "flow", "fast"]:
            w = book(a[sym], v, t[rule].values).weight.iloc[1:].mean()
            for _ in range(3):
                trial = book(a[sym], v, np.repeat(w, len(v)), weekly=True)
                w += book(a[sym], v, t[rule].values).weight.iloc[1:].mean() - trial.weight.iloc[1:].mean()
            t["static_" + rule] = w
        t["now"] = t["wait"] = 1.0
        for name in t:
            dca = (
                None
                if name not in ("now", "wait")
                else (~v.index.to_period("M").duplicated() if name == "now" else v.wait.to_numpy())
            )
            for fx, tax, scenario in [
                (0, False, "gross"),
                (1, False, "net"),
                (2, False, "double"),
                (1, True, "tax"),
                (2, True, "tax2"),
            ]:
                f = book(a[sym], v, t[name].values, fx, tax, dca, name.startswith("static"))
                if dca is not None:
                    assert f.deposit.sum() / 100 == (f.trade > 0).sum()
                if scenario in ("net", "tax"):
                    paths[sym, name, scenario] = f
                    f.to_csv(savepath(sym, name, scenario), float_format="%.12g")
                opp = len(v.index.to_period("M").unique()) if dca is not None else (t.base.diff() < 0).sum()
                summary.append(
                    dict(
                        asset=sym,
                        rule=name,
                        scenario=scenario,
                        start=v.index[0],
                        opportunities=opp,
                        positive_D=v.D.gt(0).sum(),
                        **metrics(f, tax),
                    )
                )
    s = pd.DataFrame(summary)
    s["benchmark"] = np.where(s.rule.isin(["now", "wait"]), "now", "hold")
    benchmarks = s.set_index(["asset", "scenario", "rule"])
    for field in ["end", "growth", "annual_arithmetic", "annual_log"]:
        s["gap_" + field] = s[field] - [
            benchmarks.at[(x.asset, x.scenario, x.benchmark), field] for x in s.itertuples()
        ]
    s["compound_gap"] = s.gap_annual_log - s.gap_annual_arithmetic
    save("books", s)
    return paths


def savepath(*args):
    from inputs import OUT

    return OUT / ("_".join(args) + ".csv.gz")
