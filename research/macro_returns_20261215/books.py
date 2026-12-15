"""Research implementation at monthly close. Independent of production strategies."""

import sys

from scipy.optimize import brentq
from study import O, R, dd, ff, fwd, month, np, pd, save

sys.path.insert(0, str(R.resolve()))
import bil_total_return as bil


def series(t):
    prices, splits = bil.load_chart(next(R.glob("yahoo-" + t + "*")))
    dist = (
        bil.restate_per_current_share(
            bil.load_issuer(R / "ssga-BIL-distributions.csv"), splits
        )
        if t == "BIL"
        else pd.read_csv(R / "ssga-SPY-distributions.csv", index_col=0).amount.to_dict()
    )
    p = pd.Series(prices).sort_index()
    assert not [
        i
        for i, x in dist.items()
        if x and i not in p and p.index[0] <= i <= p.index[-1]
    ]
    v = pd.Series(dist).reindex(p.index, fill_value=0)
    return pd.DataFrame({t: p, t + "div": v})


def assets():
    a = series("SPY")
    b = series("BIL")
    assert a.loc[b.index[0] :].index.equals(b.index)
    u = a.join(b, how="inner")
    u.index = pd.to_datetime(u.index)
    u = u.loc[:"2026-10"]
    mon = {}
    for t in ["SPY", "BIL"]:
        g = (u[t] + u[t + "div"]) / u[t].shift()
        net = (u[t] + 0.85 * u[t + "div"]) / u[t].shift()
        key = u.index.to_period("M")
        mon[t] = g.groupby(key).prod() - 1
        mon[t + "net"] = net.groupby(key).prod() - 1
        mon[t + "price"] = u[t].groupby(key).last().pct_change(fill_method=None)
    return pd.DataFrame(mon).iloc[1:]


def tv():
    d = ff.loc["1960":]
    r = d.stock
    v = r.rolling(6).std()
    nav = (1 + r).cumprod()
    code = 2 * (nav < nav.rolling(10).mean()).astype(int) + (
        v > v.shift().expanding(60).median()
    ).astype(int)
    y = (fwd(r, 12) - fwd(d.RF, 12) <= -0.1).astype(float).loc["1970":]
    n = (y * 0 + 1).cumsum().shift(12)
    b = y.cumsum().shift(12) / n
    w = {}
    for j in y.index[y.index.year >= 1990]:
        z = code.reindex(y.index) == code[j]
        ph = ((z * y).cumsum().shift(12)[j] + 24 * b[j]) / (
            z.cumsum().shift(12)[j] + 24
        )
        w[j] = 1 if ph < b[j] else 0.8 if ph < 2 * b[j] else 0.6
    return pd.Series(w)


def runbook(s, weights, gain_tax=0.22, fee=0.0008, terminal=False):
    # Split-adjusted quotes, fractional notional. Maintain consolidated cost per ETF.
    W = np.asarray(weights)
    v = np.zeros(2)
    basis = np.zeros(2)
    out = []
    for i, row in enumerate(s.itertuples()):
        w = np.array([W[i], 1 - W[i]])
        start = v.sum() if i else 1
        diff = w * start - v
        sales = np.maximum(0, -diff)
        sold_basis = basis * np.divide(sales, v, out=np.zeros(2), where=v > 0)
        cap = gain_tax * np.maximum(0, sales - sold_basis).sum()
        cost = fee * abs(diff).sum() + 0.00003 * sales.sum()
        # Charge costs pro rata on wealth after the target rebalance, adjust book basis in the same proportion.
        shrink = 1 - (cap + cost) / start
        v = w * start * shrink
        basis = (basis - sold_basis + np.maximum(diff, 0)) * shrink
        rr = np.array([row.SPYnet, row.BILnet])
        px = np.array([row.SPYprice, row.BILprice])
        basis += v * (rr - px)
        v *= 1 + rr
        out.append(
            [v.sum() / start - 1, cost / start, cap / start, sales.sum() / start]
        )
    if terminal:
        liquidation = (fee + 0.00003) * v.sum() + gain_tax * np.maximum(
            0, v - basis
        ).sum()
        out[-1][0] -= liquidation / start
    return np.array(out).T


def report(s, tag, name, w):
    x = s.SPY.to_numpy()
    y = s.BIL.to_numpy()
    w = np.array(w)
    n = len(x)
    r = y + w * (x - y)
    net, c, t, turn = runbook(s, w)
    nosale = runbook(s, w, 0)[0]

    def cagr(z):
        return np.expm1(np.log1p(z).mean() * 12)

    A = 12 * ((w.mean() - 1) * (x - y).mean())
    B = 12 * ((w - w.mean()) * (x - y)).mean()
    friction = 12 * (r - net).mean()
    assert abs(12 * (net - x).mean() - (A + B - friction)) < 1e-10
    # upside/downside refer to excess over bills. Arithmetic sum, annualized.
    return dict(
        window=tag,
        start=s.index[0],
        end=s.index[-1],
        n=n,
        policy=name,
        w=w.mean(),
        gross=cagr(r),
        liquidated=cagr(runbook(s, w, terminal=True)[0]),
        gross_sd=r.std(ddof=1) * np.sqrt(12),
        after_div_fees=cagr(nosale),
        net=cagr(net),
        cumulative=np.prod(1 + net) - 1,
        sd=net.std(ddof=1) * np.sqrt(12),
        sharpe=(net - s.BILnet).mean() / (net - s.BILnet).std() * np.sqrt(12)
        if (net - s.BILnet).std() > 1e-8
        else np.nan,
        mdd=dd(net),
        sales=turn.mean() * 12,
        level=A,
        timing=B,
        drag=friction,
        fees=c.mean() * 12,
        tax=t.mean() * 12,
        saved=12 * np.mean((1 - w) * np.maximum(y - x, 0)),
        missed=12 * np.mean((1 - w) * np.maximum(x - y, 0)),
    )


def run():
    q = pd.read_csv(O / "private_q.csv", index_col=0)
    q.index = pd.PeriodIndex(q.index, freq="Q")
    d = pd.read_csv(O / "private_ms.csv", index_col=0)
    d.index = pd.PeriodIndex(d.index, freq="M")
    s = assets()
    # Return month m: signal through m-2. Only last completed quarter at that point.
    ix = s.index - 2
    signalq = ix.asfreq("Q") - (ix.month % 3 != 0).astype(int)
    s["ES"] = q.wnt.reindex(signalq).values
    s["MS"] = d.ms.reindex(ix).values
    s["PM"] = d["mean"].reindex(ix).values
    s["TV"] = tv().reindex(ix).values
    s["Hold"] = 1.0
    s.to_csv(O / "private_assets.csv")
    common = s.loc[:"2025-12"].dropna()
    assert len(common) == len(pd.period_range(common.index[0], "2025-12", freq="M"))
    results = []
    episodes = []
    for tag, a in (
        [
            ("common", common),
            ("postES", common.loc["2019":]),
            ("postMS", common.loc["2021":]),
            ("latest", s),
        ]
        + [(str(k) + "y", common.tail(k * 12)) for k in [3, 5, 10]]
        + [(str(k) + "y_latest", s.tail(k * 12)) for k in [3, 5, 10]]
    ):
        for key in ["Hold", "ES", "MS", "PM", "TV"]:
            if a[key].isna().any():
                continue
            w = a[key].values
            results.append(report(a, tag, key, w))
            if key in ["Hold", "PM"]:
                continue
            same = np.full(len(a), w.mean())
            target = (a.BIL + (a.SPY - a.BIL) * w).std()

            def fun(b):
                return (a.BIL + (a.SPY - a.BIL) * b).std() - target

            results.append(report(a, tag, key + "_avg", same))
            if fun(0) <= 0 <= fun(1):
                results.append(
                    report(a, tag, key + "_risk", np.full(len(a), brentq(fun, 0, 1)))
                )
            target_net = runbook(a, w)[0].std()

            def err(b):
                return runbook(a, np.full(len(a), b))[0].std() - target_net

            if err(0) <= 0 <= err(1):
                results.append(
                    report(a, tag, key + "_netrisk", np.full(len(a), brentq(err, 0, 1)))
                )
            if tag == "common":
                for yr, g in a.groupby(a.index.year):
                    episodes.append(
                        dict(
                            policy=key,
                            year=yr,
                            n=len(g),
                            w=g[key].mean(),
                            timing=((g[key] - w.mean()) * (g.SPY - g.BIL)).sum(),
                            relative=((g[key] - 1) * (g.SPY - g.BIL)).sum(),
                        )
                    )
    save("implementation", results)
    save("year", episodes)
    extra = pd.read_csv(
        R / "spy-qqq-total-return.csv.gz", index_col="date", parse_dates=["date"]
    ).pivot(columns="ticker", values="totalReturnClose")
    if (R / "spmo.csv").exists():
        extra["SPMO"] = pd.read_csv(R / "spmo.csv", index_col=0, parse_dates=True).SPMO
    data = extra.resample("ME").last().loc[:"2026-08"].pct_change(fill_method=None)
    data = month(data)
    summary = []
    for n in [36, 60, 120]:
        for k in data:
            v = data[k].tail(n)
            if v.isna().any():
                continue
            summary.append(
                dict(
                    asset=k,
                    n=n,
                    start=v.index[0],
                    end=v.index[-1],
                    gross=np.expm1(np.log1p(v).mean() * 12),
                    mdd=dd(v),
                )
            )
    save("secondary", summary)


if __name__ == "__main__":
    run()
