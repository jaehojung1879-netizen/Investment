"""Two-asset ledgers. Holdings are USD values, moving-average bases are KRW."""

import numpy as np
import pandas as pd
from scipy.optimize import brentq


def simulate(dates, ret, div, fx, w, nm, lump, cost=1, kind="tax"):
    fee = 0.0008 * cost if kind != "gross" else 0
    spread = 0.001 * cost if kind in ["tax", "defer"] else 0
    tax_rate = 0.22 if kind in ["tax", "defer"] else 0
    wh = 0.15 if kind != "gross" else 0
    val = np.zeros(2)
    basis = np.zeros(2)
    gains = {}
    log = []
    tax = withheld = turn = debt = 0.0
    nav = [1.0]

    def due(year):
        return max(0, gains.get(year, 0) - 2500000) * tax_rate

    for i, t in enumerate(dates):
        last = i == len(w)
        ex = fx[i]
        start = val.sum()
        paid = realized = 0.0
        sold = np.zeros(2)
        buy = np.zeros(2)
        if i:
            val *= 1 + ret[i - 1]
            cash = val * div[i - 1]
            val -= cash * wh
            basis += cash * (1 - wh) * ex
            withheld += cash.sum() * wh * ex
        pre = val.sum()

        def sell(usd):
            nonlocal realized
            part = basis * np.divide(usd, val, out=np.zeros(2), where=val > 0)
            realized += usd.sum() * ex - part.sum()
            basis[:] -= part
            val[:] -= usd
            sold[:] += usd

        if t.month == 5 and due(t.year - 1) > 0:
            bill = due(t.year - 1)
            if kind == "defer":
                debt += bill
            else:
                sell(val / pre * bill / (ex * (1 - spread) * (1 - fee)))
                paid += bill
        add = 0 if last else (1e8 * (i == 0) if lump else 1e6)
        deposit = add / (ex * (1 + spread))
        if last:
            sell(val.copy())
            gains[t.year] = gains.get(t.year, 0) + realized
            paid += due(t.year) + debt
            if t.month < 5:
                paid += due(t.year - 1)
            final = sold.sum() * (1 - fee) * ex * (1 - spread) - paid
            post = final / ex
        else:
            target = np.array([w[i], 1 - w[i]])
            available = val.sum() + deposit
            if nm:
                buy = deposit * (1 - fee) * target
            else:
                # Solve net portfolio value after sale and purchase fees.
                net = available - deposit * fee
                for _ in range(7):
                    sales = np.maximum(0, val - net * target)
                    net = available - deposit * fee - sales.sum() * (2 * fee - fee**2)
                sell(sales)
                buy = np.maximum(0, net * target - val)
                assert abs(buy.sum() - (deposit + sales.sum() * (1 - fee)) * (1 - fee)) < 1e-6
            val += buy
            basis += buy * ex
            gains[t.year] = gains.get(t.year, 0) + realized
            post = val.sum()
            turn += sold.sum() / (pre + deposit)
        tax += paid
        assert post > 0 and val.min() > -1e-6
        if i:
            nav.append(nav[-1] * pre * ex / (start * fx[i - 1]) * post / (pre + add / ex))
        else:
            nav[-1] = post * ex / add
        log.append(
            [
                t,
                add,
                ex,
                *sold,
                *buy,
                *basis,
                realized,
                paid,
                withheld,
                post * ex,
                val[0] / post if not last else np.nan,
            ]
        )
    dt = (dates[-1] - dates).days.to_numpy() / 365.25
    flows = np.array([row[1] for row in log])
    irr = brentq(lambda x: flows @ ((1 + x) ** dt) - final, -0.99, 10)
    track = np.r_[1, nav]
    high = np.maximum.accumulate(track)
    dd = track / high - 1
    trough = dd.argmin()
    recovery = np.flatnonzero(track[trough:] >= high[trough])
    return dict(
        final=final,
        xirr=irr,
        paid=tax,
        wht=withheld,
        turnover=turn * 12 / len(w),
        mdd=dd.min(),
        recovery=recovery[0] if len(recovery) else None,
        usd_multiple=final / (flows @ (1 / fx)) / fx[-1],
    ), log


def accounts(p, d, f, states, clock, r):
    from analyze import contiguous, csv

    pred = pd.read_csv("results/forecasts.csv", index_col=0)
    pred.index = pd.PeriodIndex(pred.index, freq="M")
    results = []
    logs = []
    for asset, window, start, end in [
        ("QQQ", "primary", "1999-12", "2026-10"),
        ("SPMO", "primary", "1999-12", "2026-10"),
        ("QQQ", "active", "2004-04", "2026-10"),
        ("QQQ", "legacy", "2011-01", "2026-07"),
    ]:
        cols = [asset, "SPY"]
        g = contiguous(r[cols]).loc[start:end]
        periods = g.index
        dates = pd.DatetimeIndex([*clock.entry[periods], clock.exit[periods[-1]]])
        assert dates[-1].to_period("M") == pd.Period(end, "M") + 2
        # Approximate ex-dividend value as fraction of reinvested end wealth.
        dx = d[cols] / (1 + d[cols])
        dy = dx.cumsum().loc[dates].diff().iloc[1:].values
        fx = f.loc[dates].values
        signals = {"trend": states[asset.lower() + "12"], "cap": states.cap12}
        if asset == "QQQ":
            signals.update({s: pred[s] for s in ["C_M4", "C_M3", "AB_M4"]})
        for scenario, mult, lag in [("base", 1, 0), ("double", 2, 0), ("delay", 1, 1)]:
            if window != "primary" and scenario != "base":
                continue
            policies = {"hold": (np.ones(len(g)), True), "spy": (np.zeros(len(g)), True)}
            for label, signal in signals.items():
                if window != "primary" and label in ["trend", "cap"]:
                    continue
                v = signal.reindex(periods).shift(lag)
                weights = np.sign(v.fillna(0)).values * 0.25 + 0.5
                policies[label + "_NM"] = (weights, True)
                policies[label + "_RB"] = (weights, False)
                policies[label + "_fixed"] = (np.full(len(g), weights.mean()), False)
                policies[label + "_fixedNM"] = (np.full(len(g), weights.mean()), True)
            for name, (w, nm) in policies.items():
                for lump in [True, False]:
                    key = [asset, window, scenario, name, "lump" if lump else "monthly"]
                    args = (dates, g.values, dy, fx, w, nm, lump, mult)
                    main, log = simulate(*args)
                    alt = simulate(*args, "defer")[0]
                    usd = [simulate(*args, k)[0]["usd_multiple"] for k in ["gross", "net"]]
                    results.append(
                        key
                        + [
                            dates[0],
                            dates[-1],
                            len(g),
                            w.mean(),
                            *usd,
                            main["final"],
                            main["xirr"],
                            main["mdd"],
                            main["recovery"],
                            main["turnover"],
                            main["paid"],
                            main["wht"],
                            alt["final"] - main["final"],
                        ]
                    )
                    if scenario == "base":
                        for j, row in enumerate(log):
                            logs.append(key + [dates[j].to_period("M") - 1, w[j] if j < len(w) else None, *row])
    keys = "asset window scenario strategy funding "
    csv(
        pd.DataFrame(
            results,
            columns=(
                keys
                + "start end n avg_target usd_gross_multiple usd_net_multiple krw xirr mdd recovery_months sales_pa cgt_krw wht_krw deferral_benefit_krw"
            ).split(),
        ),
        "wealth",
    )
    ledger = pd.DataFrame(
        logs,
        columns=(
            keys
            + "decision target execution deposit_krw fx sale_usd spy_sale_usd buy_net_usd spy_buy_net_usd basis spy_basis gain_krw paid_krw cumulative_wht_krw post_krw actual_weight"
        ).split(),
    )
    ledger.to_csv(
        "results/ledger.csv.gz", index=False, float_format="%.12g", compression={"method": "gzip", "mtime": 0}
    )
