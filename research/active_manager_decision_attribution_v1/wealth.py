from study import setup, company, norm, BUY, SELL, P, BASE
import pandas as pd
import numpy as np


def simulate(f, q, px, tr, clock, book, exclude=()):
    days = list(f[clock])
    fund = book in BASE[3:]
    fixed = book not in ("P2", "P3", "P4")
    if book == "P4":
        days = days[1:]
    if fixed:
        days = days[:1]
    days.append(tr.index[-1])
    wealth = 1.0
    prev = pd.Series(dtype=float)
    nav = []
    stats = []
    parts = []
    for i, (a, b) in enumerate(zip(days, days[1:])):
        if book in ("P2", "P3", "P4", "freeze"):
            v = q.iloc[i] * px.loc[a, q.columns]
            assert v[q.iloc[i] > 0].notna().all()
            v = v[(v > 0) & ~v.index.map(company).isin(exclude)]
            w = norm(v if book != "P3" else v**0)
        else:
            w = pd.Series({book: 1.0})
        delta = w.subtract(prev, fill_value=0)
        buy = delta.clip(lower=0).sum()
        sell = -delta.clip(upper=0).sum()
        replaced = w[~w.index.isin(prev.index)].sum()
        cost = 0 if fund else buy * BUY + sell * SELL
        x = tr.loc[a:b, w.index]
        assert x.iloc[[0, -1]].notna().all().all(), (a, b, x.columns[x.iloc[-1].isna()])
        v = x.ffill().div(x.iloc[0]).mul(w)
        last = v.iloc[-1]
        path = v.sum(axis=1) * (1 - cost)
        exitcost = SELL if b == days[-1] and not fund else 0
        path.iloc[-1] *= 1 - exitcost
        prev = norm(last)
        c = last * (1 - cost) * (1 - exitcost) - w
        piece = pd.DataFrame(dict(t=w.index, date=a, w=w, contribution=wealth * c))
        for benchmark in BASE[:3]:
            price = tr[benchmark]
            bf = price[b] / price[a] * (1 - BUY if i == 0 else 1) * (1 - SELL if b == days[-1] else 1)
            forward = price[days[-1]] / price[b] * (1 - SELL if b != days[-1] else 1)
            piece[benchmark] = wealth * (c - w * (bf - 1)) * forward
        parts.append(piece)
        stats.append(
            dict(
                date=a,
                growth=path.iloc[-1],
                turnover=sell,
                new=replaced if i else 0,
                fee=cost + exitcost,
                top5=w.groupby(company).sum().nlargest(5).sum(),
            )
        )
        nav.append(path * wealth)
        wealth *= path.iloc[-1]
    n = pd.concat(nav)
    z = pd.DataFrame(stats)
    years = (days[-1] - days[0]).days / 365.25
    ann = n.groupby(n.index.year).last()
    growth = ann / ann.shift(fill_value=1.0)
    draw = n / n.cummax().clip(lower=1) - 1
    out = dict(
        book=book,
        clock=clock,
        start=days[0],
        wealth=wealth,
        cagr=wealth ** (1 / years) - 1,
        annualTax=(growth - 0.2 * (growth - 1).clip(lower=0)).prod() ** (1 / years) - 1,
        exitTax=(wealth - 0.2 * max(wealth - 1, 0)) ** (1 / years) - 1,
        dd=draw.min(),
        turn=z.turnover.sum() / years,
        replacement=z.new.sum() / years,
        fee=z.fee.sum() / years,
        top5=z.top5.mean(),
        arithmetic=z.growth.mean() - 1,
    )
    return out, pd.concat(parts), n


if __name__ == "__main__":
    f, q, px, tr = setup()
    rows = []
    for clock in ["public", "end"]:
        for b in ["P2", "P3", "freeze", "P4"] + BASE + ["VUG", "XLK"]:
            out, parts, n = simulate(f, q, px, tr, clock, b)
            rows.append(out)
            if b == "P2":
                parts["company"] = parts.t.map(company)
                parts.to_csv(P / (clock + "parts.csv"), index=False)
                c = parts.groupby("company")[["contribution"] + BASE[:3]].sum()
                assert np.isclose(c.contribution.sum(), out["wealth"] - 1)
                for bench in BASE[:3]:
                    assert np.isclose(c[bench].sum(), out["wealth"] - simulate(f, q, px, tr, clock, bench)[0]["wealth"])
                print(clock, c.nlargest(6, "contribution"))
                for k in [1, 3]:
                    o = simulate(f, q, px, tr, clock, b, c.nlargest(k, "contribution").index)[0]
                    rows.append(dict(o, book="remove" + str(k)))
                o = simulate(f.iloc[1:], q.iloc[1:], px, tr, clock, b)[0]
                rows.append(dict(o, book="aligned"))
    result = pd.DataFrame(rows)
    result.to_csv(P / "wealth.csv", index=False)
    print(result.round(5).to_string(index=False))
