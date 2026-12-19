import numpy as np, pandas as pd
from scipy.optimize import brentq
from data_io import funds, read, Path

out = Path("results")
out.mkdir(exist_ok=True)


def save(k, rows):
    pd.DataFrame(rows).to_csv(out / (k + ".csv"), index=False, float_format="%.8g")


def longest(a):
    n = m = 0
    for x in a:
        n = n + 1 if x else 0
        m = max(m, n)
    return m


def risk(r):
    w = np.r_[1, (1 + r).cumprod()]
    dd = w / np.maximum.accumulate(w) - 1
    t = dd.argmin()
    re = np.flatnonzero(dd[t:] >= 0)
    return dict(
        n=len(r),
        cagr=w[-1] ** (12 / len(r)) - 1,
        vol=r.std(ddof=1) * 12**0.5,
        mdd=dd.min(),
        underwater_m=longest(dd < 0),
        trough_recovery_m=re[0] if len(re) else None,
    )


def compare(r, b):
    a = r - b
    n = len(a)
    diff = risk(r)["cagr"] - risk(b)["cagr"]
    w = np.r_[1, np.cumprod((1 + r) / (1 + b))]
    if n < 24:
        return dict(
            gap=diff,
            arithmetic=a.mean() * 12,
            compounding=diff - a.mean() * 12,
            te=a.std(ddof=1) * 12**0.5,
            lag_m=longest(w < np.maximum.accumulate(w)),
            lower=None,
            upper=None,
            p=None,
        )
    rng = np.random.default_rng(292)
    start = rng.integers(n, size=(5000, (n + 11) // 12))
    ix = ((start[:, :, None] + np.arange(12)) % n).reshape(5000, -1)[:, :n]
    d = a[ix].mean(1) * 12
    lo, hi = np.quantile(d, [0.025, 0.975])
    am = a.mean() * 12
    return dict(
        gap=diff,
        arithmetic=am,
        compounding=diff - am,
        te=a.std(ddof=1) * 12**0.5,
        lag_m=longest(w < np.maximum.accumulate(w)),
        lower=lo,
        upper=hi,
        p=(1 + (abs(d - am) >= abs(am)).sum()) / 5001,
    )


def holm(rows):
    prev = 0
    rows = [x for x in rows if x["p"] is not None]
    for i, row in enumerate(sorted(rows, key=lambda x: x["p"])):
        prev = max(prev, min(1, row["p"] * (len(rows) - i)))
        row["holm"] = prev


def irr(dt, pay, wealth):
    t = (dt[-1] - dt[:-1]).days.to_numpy() / 365.25
    return brentq(lambda x: pay @ ((1 + x) ** t) - wealth, -0.999, 100)


def etf_account(g, income, fx, dt, dca, mult):
    # USD reinvestment net of withholding, KRW weighted book cost.
    fee = 0.0003 * mult
    spread = 0.001 * mult
    n = len(dt) - 1
    pay = np.full(n, 1e6) if dca else np.r_[1e8, np.zeros(n - 1)]
    v = basis = 0
    for i, x in enumerate(pay):
        v += x * (1 - spread) / (1 + fee) / fx[i]
        basis += x * (1 - spread)
        basis += v * income[i] * fx[i + 1]
        v *= g[i]
    sale = v * fx[-1] * (1 - fee)
    tax = max(0, sale - basis - 2.5e6) * 0.22
    net = sale * (1 - spread) - tax
    return net, irr(dt, pay, net)


def etfs():
    data = {k: read(Path("px", k)) for k in funds + ["KRW=X"]}
    qa = []
    stats = []
    pairs = []
    windows = []
    fx = data["KRW=X"].p.dropna()
    for k in funds:
        x = data[k]
        y = (x.p + x.d) / x.p.shift()
        adj = x.a / x.a.shift()
        err = (adj - y).abs()
        qa.append(
            dict(
                etf=k,
                start=x.index[0].date(),
                end=x.index[-1].date(),
                sessions=len(x),
                missing=x.p.isna().sum(),
                divs=(x.d > 0).sum(),
                max_abs_daily_bp=err.max() * 1e4,
                annual_diff_bp=(np.log(adj).sum() - np.log(y).sum()) * 252 / len(x) * 1e4,
                extreme=err.idxmax().date(),
            )
        )
        assert x.p.notna().all() and x.a.notna().all()
        x["tot"] = y.fillna(1).cumprod()
        x["net"] = ((x.p + 0.85 * x.d) / x.p.shift()).fillna(1).cumprod()
        x["income"] = (0.85 * x.d / x.p.shift() * x.net.shift()).fillna(0).cumsum()
    save("etf_check", qa)
    periods = [
        ("large", ["SPY", "RSP"]),
        ("tech", ["QQQ", "QQQE"]),
        ("momentum", ["SPMO", "QQQA"]),
        ("opportunity", ["SPMO", "SPY", "QQQ"]),
        ("six", funds),
        ("calendar10", funds[:-1]),
        ("fx_large", funds[:2]),
        ("2021_22", funds[:-1]),
    ]
    for label, names in periods:
        start = max(data[k].index[0] for k in names)
        end = data["SPY"].index[-1]
        if label == "calendar10":
            start, end = pd.Timestamp("2015-12-31"), pd.Timestamp("2025-12-31")
        if label == "2021_22":
            start, end = pd.Timestamp("2020-12-31"), pd.Timestamp("2022-12-31")
        if label == "fx_large":
            start = pd.Timestamp("2003-12-31")
        dates = data["SPY"].loc[start:end].index
        month = dates.to_series().groupby(dates.to_period("M")).last().to_list()
        dt = pd.DatetimeIndex(sorted(set([start] + month)))
        fxv = fx.reindex(dt, method="ffill").values
        rets = {}
        for k in names:
            x = data[k].loc[dt]
            r = x.tot.pct_change().values[1:]
            assert np.isfinite(r).all()
            years = (dt[-1] - dt[0]).days / 365.25
            rets[k] = r
            rec = dict(period=label, etf=k, start=start.date(), end=end.date(), **risk(r), usd_growth=(1 + r).prod())
            rec["cagr_exact"] = rec["usd_growth"] ** (1 / years) - 1
            for m in [1, 2]:
                fee = 0.0003 * m
                rec[f"usd_net{m}"] = (rec["usd_growth"] * (1 - fee) / (1 + fee)) ** (1 / years) - 1
                if np.isfinite(fxv).all():
                    for dca in [False, True]:
                        z = "dca" if dca else "lump"
                        rec[f"{z}_krw{m}"], rec[f"{z}_irr{m}"] = etf_account(
                            x.net.pct_change().values[1:] + 1,
                            (x.income.diff() / x.net.shift()).values[1:],
                            fxv,
                            dt,
                            dca,
                            m,
                        )
            stats.append(rec)
        for k, r in rets.items():
            for base, b in rets.items():
                if base == k or (base not in ["SPY", "QQQ", "SPMO"] and label != "momentum"):
                    continue
                meta = dict(period=label, etf=k, base=base)
                pairs.append(dict(**meta, **compare(r, b)))
                for size in [36, 60]:
                    # month ends only
                    j = int(start != month[0])
                    if len(r) - j < size:
                        continue

                    def roll(v):
                        return (
                            np.prod(1 + np.lib.stride_tricks.sliding_window_view(v[j:], size), axis=1) ** (12 / size)
                            - 1
                        )

                    a = roll(r)
                    diff = a - roll(b)
                    windows.append(
                        dict(
                            **meta,
                            months=size,
                            count=len(a),
                            nonoverlap=len(r[j:]) // size,
                            win=(diff > 0).mean(),
                            median=np.median(a),
                            min_gap=diff.min(),
                            median_gap=np.median(diff),
                            max_gap=diff.max(),
                        )
                    )
    holm(pairs)
    save("etf", stats)
    save("rolling", windows)
    save("paired", pairs)


if __name__ == "__main__":
    etfs()
