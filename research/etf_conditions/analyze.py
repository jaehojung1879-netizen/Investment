import sys
from pathlib import Path
import numpy as np
import pandas as pd
from sources import collect, AUX
from predict import schedule, returns, predict


def csv(frame, name):
    frame.to_csv("results/" + name + ".csv", index=False, float_format="%.10g")


def hac(u):
    u = np.asarray(u) - np.mean(u)
    return np.sqrt(u @ u + 2 * sum((1 - k / 13) * (u[k:] @ u[:-k]) for k in range(1, 13))) / len(u)


def contiguous(d):
    ok = d.notna().all(axis=1)
    b = d.loc[: ok[ok].index[-1]]
    out = b.loc[ok.loc[b.index][::-1].cummin()[::-1]]
    assert out.notna().all().all()
    return out


def attach(x, clock):
    return clock.reindex(x.index).join(x).rename_axis("decision").reset_index()


def analyze(p, clock, r):
    months = p.index.to_period("M")
    me = p.groupby(months).nth(-1)
    me.index = me.index.to_period("M")
    cal = me.pct_change(fill_method=None)
    tr = me / me.shift(12)
    sectors = cal["XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()]
    states = pd.DataFrame(
        dict(
            qqq12=tr.QQQ / tr.SPY - 1,
            spmo12=tr.SPMO / tr.SPY - 1,
            cap12=tr.SPY / tr.RSP - 1,
            spy_dd=me.SPY / me.SPY.cummax() - 1,
            spy1=cal.SPY,
            spy_rv=p.SPY.pct_change().rolling(63).std().groupby(months).last() * np.sqrt(252),
            sectors=sectors.count(axis=1),
            dispersion=sectors.std(axis=1).where(sectors.count(axis=1) == 9),
            breadth=sectors.gt(0).mean(axis=1).where(sectors.count(axis=1) == 9),
        )
    )
    csv(attach(states.loc[r.index], clock), "states")
    csv(attach(r, clock), "monthly")
    csv(attach(cal.loc[r.index + 1].set_axis(r.index), clock), "calendar_entry_month")
    pairs = [
        ("QQQ", "SPY"),
        ("QQQ", "QQQE"),
        ("SPY", "RSP"),
        ("SPMO", "SPY"),
        ("SPMO", "QQQ"),
        ("MTUM", "SPY"),
        ("XMMO", "IJH"),
        ("IVV", "SPY"),
        ("OMFL", "SPY"),
    ] + [(k, "SPY") for k in AUX if k in r]
    summary = []
    rel = []
    groups = []
    tests = []
    for a, b in pairs:
        key = a + "-" + b
        z = r[[a, b]]
        raw = z.dropna()
        if len(raw) < 12:
            continue
        g = contiguous(z)
        if len(g) < 12:
            continue
        dif = z[a] - z[b]
        l = np.log1p(z[a]) - np.log1p(z[b])
        v = l.loc[g.index]
        w = pd.DataFrame(dict(pair=key, spread=dif, log_ratio=l, continuous=l.index.isin(g.index)))
        for h in [6, 12, 24, 36, 48, 60]:
            w["ratio" + str(h)] = np.expm1(l.rolling(h).sum())
        rel.append(attach(w.loc[raw.index], clock))
        n = len(g)
        x, y = g[a], g[b]
        wealth = v.cumsum()
        s = dict(
            pair=key,
            start=clock.entry[g.index[0]],
            end=clock.exit[g.index[-1]],
            n=n,
            other_valid=len(raw) - n,
            left_cagr=np.expm1(np.log1p(x).mean() * 12),
            right_cagr=np.expm1(np.log1p(y).mean() * 12),
            log_pa=v.mean() * 12,
            relative_mdd=np.expm1((wealth - wealth.cummax().clip(lower=0)).min()),
            up=x[y > 0].mean() / y[y > 0].mean(),
            down=x[y < 0].mean() / y[y < 0].mean(),
            left_vol=x.std() * np.sqrt(12),
            right_vol=y.std() * np.sqrt(12),
            te=(x - y).std() * np.sqrt(12),
            corr=x.corr(y),
            wins=(v > 0).sum(),
            log_total=v.sum(),
        )
        for h in [5, 10]:
            s["positive_share" + str(h)] = v.nlargest(h).sum() / v[v > 0].sum()
            s["without" + str(h) + "_ratio"] = np.expm1(v.sum() - v.nlargest(h).sum())
        summary.append(s)
        yr = (g.index + 1).year
        for typ, category in [
            ("year", yr),
            ("era", pd.cut(yr, [0, 1999, 2002, 2009, 2019, 2030], labels=["pre00", "00-02", "03-09", "10-19", "20+"])),
        ]:
            for k, t in g.groupby(category, observed=True):
                u = (1 + t).prod() - 1
                groups.append([key, typ, k, len(t), u[a], u[b], u[a] - u[b], 12 * v.loc[t.index].mean()])
        if key not in ["QQQ-SPY", "SPMO-SPY"]:
            continue
        for signal in [a.lower() + "12", "cap12"]:
            sig = states.loc[g.index, signal].dropna()
            y = dif.loc[sig.index]
            hi = sig > 0
            effect = y[hi].mean() - y[~hi].mean()
            influence = (y - y[hi].mean()).where(hi, 0) / hi.mean() - (y - y[~hi].mean()).where(~hi, 0) / (~hi).mean()
            se = hac(influence)
            tests.append(
                [
                    key,
                    signal,
                    len(y),
                    hi.sum(),
                    y[hi].mean(),
                    y[~hi].mean(),
                    effect,
                    se,
                    effect / se,
                    (~hi[v.loc[y.index].nlargest(10).index]).sum(),
                ]
            )
    csv(pd.DataFrame(summary), "pairs")
    csv(pd.concat(rel), "relative")
    csv(pd.DataFrame(groups, columns="pair type group n left right difference log_pa".split()), "years")
    csv(pd.DataFrame(tests, columns="pair signal n positive on off gap se t top10_low".split()), "signals")
    return states


def anchors(p):
    rows = []
    for a, b in [("SPMO", "SPY"), ("SPMO", "QQQ"), ("QQQ", "SPY"), ("QQQ", "QQQE"), ("SPY", "RSP")]:
        z = p[[a, b]].loc[:"2026-11-30"].dropna()
        for t in [z.index[0], pd.Timestamp("2000-01-03"), pd.Timestamp("2021-05-20")]:
            if t not in z.index:
                continue
            val = z.iloc[-1] / z.loc[t]
            years = (z.index[-1] - t).days / 365.25
            rows.append([a, b, t, z.index[-1], *val, *(val ** (1 / years) - 1)])
    csv(
        pd.DataFrame(rows, columns="left right start end left_multiple right_multiple left_cagr right_cagr".split()),
        "anchors",
    )


if __name__ == "__main__":
    from account import accounts

    p, d, f = collect(Path(sys.argv[1]))
    anchors(p)
    clock = schedule(p.index).loc["1993-01":"2026-10"]
    r = returns(p, clock)
    predict(Path(sys.argv[1]), Path(sys.argv[2]), r, clock)
    states = analyze(p, clock, r)
    accounts(p, d, f, states, clock, r)
