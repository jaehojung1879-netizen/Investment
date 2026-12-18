import numpy as np
import pandas as pd
from inputs import legacy, save, OUT
from books import BUY, SELL
from signals import adjust


def audit(z):
    j, old = legacy()
    orig = z.loc["1993-02-01":"2026-09-17"]
    alerts = orig[orig.base.lt(1) & orig.base.shift().eq(1)]
    assert list(alerts.index.strftime("%Y-%m-%d")) == list(old.date) and np.allclose(alerts.base, old.target)
    rows = []
    for key in ["C1_BASE", "C1_FAST_REENTRY", "C0_BASE", "C0_FAST_REENTRY"]:
        m = j["metrics"][key]
        down = up = 1.0
        for e, l, b in zip(m["episodes"], m["episodePnl"], j["metrics"]["PASSIVE"]["episodes"], strict=True):
            assert all(e[k] == b[k] for k in ("peakDate", "troughDate", "referenceRecoveryDate"))
            assert e["peakDate"] == l["peakDate"] and e["referenceRecoveryDate"] == l["endDate"]
            a = 1 + e["candidatePeakToTrough"]
            r = 1 + e["referenceDepth"]
            d = l["policyMinusPassive"]
            v = (d + a * e["recoveryOpportunityCost"]) / (a / r - 1)
            down *= a / r
            up *= (1 + d / v) / (a / r)
        total = m["terminalWealth"] / j["metrics"]["PASSIVE"]["terminalWealth"]
        x = j["arms"][key]["leaveOneEpisodeOut"]
        rows.append(
            dict(
                policy=key,
                down=down,
                recovery=up,
                outside=total / down / up,
                total=total,
                loggap=x["fullSample"],
                without2000=next(l["difference"] for l in x["removed"] if l["peakDate"] == "2000-03-24"),
            )
        )
    save("audit", rows)


def interval(q, sale, level, mode):
    assert q.index[0] == sale
    # 64 = pending at the horizon. A future cut never reopens an isolated lot.
    if mode == "hold":
        return 0
    if mode == "cash":
        return 64
    if mode.startswith("day"):
        return int(mode[3:])
    seq = q["fast" if mode == "fast" else "base"].to_numpy()
    hit = np.flatnonzero(seq[1:] >= level - 1e-8) + 1
    when = int(hit[0]) if len(hit) else 64
    if mode == "flow":
        pos = np.flatnonzero(q.D.to_numpy()[:-1] > 0) + 1
        if len(pos):
            when = min(when, int(pos[0]))
    return when


def value(stock, cash, times, fee=1.0):
    # Each slice has unit pre-sale market value. A delayed purchase at close h earns h+1 onward.
    times = np.asarray(times)
    h = np.arange(64)
    k = np.minimum(times, 63)
    shares = np.where(
        times == 0, 1.0, np.where(times <= 63, (1 - SELL * fee) * cash[k] / (1 + BUY * fee) / stock[k], 0)
    )
    equity = ((h >= times[:, None]) * shares[:, None]).mean(0) * stock
    idle = ((h < times[:, None]) * (1 - SELL * fee)).mean(0) * cash
    return equity, idle


def compare(a, z, paths):
    audit(z)
    rng = np.random.default_rng(1583)
    rows = []
    dates = []
    randoms = []
    summ = []
    logs = []
    fills = []
    rebound = []
    eps = legacy()[0]["metrics"]["PASSIVE"]["episodes"]
    for sym in ["SPY", "QQQ", "SPMO"]:
        f = paths[sym, "base", "net"]
        ix = f.index
        for name in ["base", "fast", "flow", "day1", "day21", "day42"]:
            g = paths[sym, name, "net"]
            for d, line in g[g.trade != 0].iterrows():
                fills.append(
                    dict(
                        asset=sym,
                        rule=name,
                        day=d,
                        decision=z.at[d, "decision"],
                        D_prev=z.D.shift().at[d],
                        target=line.target,
                        amount=line.trade,
                        units=line.trade / a[sym].at[d, "close"],
                        cost=line.cost,
                        weight_start=line.weight,
                        weight_end=line.stock / line.nav,
                    )
                )
        cl = 0
        last = -100
        permutations = []
        for i in np.flatnonzero(f.trade.values < 0):
            day = ix[i]
            if i > last:
                cl += 1
            last = i + 63
            seq = ix[i : i + 64]
            q = z.loc[seq]
            active = q.D.gt(0) & q.base.lt(1)
            signal = active[active].index.min()
            dates.append(
                dict(
                    asset=sym,
                    sale=day,
                    usd=-f.trade.iloc[i],
                    units=-f.trade.iloc[i] / a[sym].at[day, "close"],
                    cluster=cl,
                    complete=len(seq) == 64,
                    signal=signal,
                )
            )
            if len(seq) != 64:
                continue
            prev = f.target.iloc[i - 1]
            target = f.target.iloc[i]
            levels = [w for w in (0.7, 1.0) if target < w <= prev]
            stock = a[sym].tr.loc[seq].values.copy()
            stock /= stock[0]
            cash = (1 + q.cash.to_numpy()).cumprod()
            cash /= cash[0]
            assert levels and stock[0] == cash[0] == 1.0
            phase = "other"
            for ep in eps:
                if pd.Timestamp(ep["peakDate"]) <= day <= pd.Timestamp(ep["troughDate"]):
                    phase = "decline"
                elif pd.Timestamp(ep["troughDate"]) < day <= pd.Timestamp(ep["referenceRecoveryDate"]):
                    phase = "recovery"
            pre = 1 - a[sym].tr.iloc[a[sym].index.get_loc(day) - 21] / a[sym].tr.at[day]
            for mode in ("base", "fast", "day1", "day21", "day42", "flow", "cash", "hold"):
                times = [interval(q, day, w, mode) for w in levels]
                eq, idle = value(stock, cash, times)
                nav = eq + idle
                wgt = (eq / nav)[:-1]
                missed = idle[:-1] * (stock[1:] / stock[:-1] - cash[1:] / cash[:-1])
                draw = (nav / np.maximum.accumulate(np.maximum(nav, 1)) - 1).min()
                ret = nav[-1] - 1
                gross = sum(x[-1] for x in value(stock, cash, times, 0))
                dbl = sum(x[-1] for x in value(stock, cash, times, 2))
                if mode == "flow":
                    permutations.append((stock, cash, times, tuple(levels)))
                fees = (0 if mode == "hold" else SELL) + sum(
                    (1 - SELL) * cash[h] * BUY / (1 + BUY) for h in times if 0 < h <= 63
                ) / len(times)
                rows.append(
                    dict(
                        asset=sym,
                        sale=day,
                        phase=phase,
                        cluster=cl,
                        rule=mode,
                        pre21=1 / (1 - pre) - 1,
                        full=max(times) if max(times) <= 63 else np.nan,
                        first=min(times) if min(times) <= 63 else np.nan,
                        exp5=wgt[:5].mean(),
                        exp21=wgt[:21].mean(),
                        exp63=wgt.mean(),
                        missed=missed.sum(),
                        fees=fees,
                        return63=ret,
                        gross=gross - 1,
                        double=dbl - 1,
                        vs_hold=nav[-1] / stock[-1] - 1,
                        draw=draw,
                        extra_draw=draw - (stock / np.maximum.accumulate(stock) - 1).min(),
                        repeat_base=(q.base.diff() < 0).sum(),
                        buys=len(set(t for t in times if 0 < t <= 63)),
                    )
                )
                if sym == "SPY":
                    for k in range(1, 64):
                        logs.append((day, mode, seq[k], wgt[k - 1], missed[k - 1], nav[k]))
        # Matrix diagonal = observed. Permute entire schedules within initial-slice type.
        n = len(permutations)
        grid = np.zeros((n, n))
        expo = np.zeros_like(grid)
        groups = {}
        for i, (s, c, t, kind) in enumerate(permutations):
            groups.setdefault(kind, []).append(i)
            for j, (_, _, when, typ) in enumerate(permutations):
                if kind != typ:
                    continue
                eq, idle = value(s, c, when)
                grid[i, j] = eq[-1] + idle[-1]
                expo[i, j] = (eq / (eq + idle))[:-1].mean()
        base = np.arange(n)
        draws = []
        exps = []
        for _ in range(4999):
            order = base.copy()
            for ids in groups.values():
                order[ids] = rng.permutation(ids)
            draws.append(grid[base, order].mean())
            exps.append(expo[base, order].mean())
        obs = grid.diagonal().mean()
        randoms.append(
            dict(
                asset=sym,
                n=n,
                actual=obs,
                random=np.mean(draws),
                lo=np.quantile(draws, 0.025),
                hi=np.quantile(draws, 0.975),
                actual_exposure=expo.diagonal().mean(),
                random_exposure=np.mean(exps),
                p=(1 + sum(x >= obs for x in draws)) / 5000,
            )
        )
        for ep in eps:
            day = pd.Timestamp(ep["troughDate"])
            if day not in ix:
                continue
            i = ix.get_loc(day)
            end = pd.Timestamp(ep["referenceRecoveryDate"])
            for name in ("hold", "base", "fast", "flow", "day1", "day21", "day42"):
                g = paths[sym, name, "net"]
                r = g.iloc[i : i + 64]
                full = np.flatnonzero(g.target.iloc[i:].values == 1)
                gain = r.nav.iloc[-1] / r.nav.iloc[0] - 1
                hold = paths[sym, "hold", "net"].nav
                rebound.append(
                    dict(
                        asset=sym,
                        trough=day,
                        rule=name,
                        full=full[0] if len(full) else None,
                        first=ix[i + full[0]] if len(full) else None,
                        exp5=r.weight.iloc[1:6].mean(),
                        exp21=r.weight.iloc[1:22].mean(),
                        exp63=r.weight.iloc[1:].mean(),
                        recuts=(r.trade.iloc[1:] < 0).sum(),
                        gap=r.gap.iloc[1:].sum(),
                        fees=r.cost.iloc[1:].sum(),
                        ret63=gain,
                        miss63=hold.iloc[i + 63] / hold.iloc[i] - 1 - gain,
                        recovery=g.nav.at[end] / g.nav.at[day] - 1,
                    )
                )
    ev = save("events", rows)
    save("sales", dates)
    save("permutation", adjust(pd.DataFrame(randoms)))
    save("rebound", rebound)
    save("fills", fills)
    pd.DataFrame(logs, columns=["sale", "rule", "day", "exposure", "gap", "nav"]).to_csv(
        OUT / "event_daily.csv.gz", index=False
    )
    for (sym, rule), part in ev.groupby(["asset", "rule"]):
        ref = ev[(ev.asset == sym) & (ev.rule == "base")]
        delta = part.return63.values - ref.return63.values
        groups = part.cluster.values
        ids = np.unique(groups)
        totals = np.array([delta[groups == i].sum() for i in ids])
        counts = np.array([(groups == i).sum() for i in ids])
        trials = rng.integers(len(ids), size=(4999, len(ids)))
        boot = totals[trials].sum(axis=1) / counts[trials].sum(axis=1)
        summ.append(
            dict(
                asset=sym,
                rule=rule,
                n=len(part),
                clusters=len(ids),
                fully=part.full.count(),
                buys=part.buys.sum(),
                q05=part.return63.quantile(0.05),
                delta=delta.mean(),
                lo=np.quantile(boot, 0.025),
                hi=np.quantile(boot, 0.975),
                p=(1 + sum(abs(boot - delta.mean()) >= abs(delta.mean()))) / 5000 if rule != "base" else np.nan,
                **part.drop(columns=["cluster", "buys"]).mean(numeric_only=True).to_dict(),
            )
        )
    save("event_summary", adjust(pd.DataFrame(summ)))
