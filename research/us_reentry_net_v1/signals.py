import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests
from scipy.spatial.distance import cdist
from scipy.stats import binomtest, norm
from inputs import timing, imbalance, save, legacy

B = 1999


def blocks(n):
    rng = np.random.default_rng(7701)
    start = rng.integers(n, size=(B, (n + 5) // 6))
    return ((start[:, :, None] + np.arange(6)) % n).reshape(B, -1)[:, :n]


def cuts(days):
    d = pd.DatetimeIndex(days)
    yield "all", np.ones(len(d), bool)
    yield "first", np.arange(len(d)) < len(d) // 2
    yield "last", np.arange(len(d)) >= len(d) // 2
    for date in ["2025-03-10", "2025-11-24"]:
        yield "pre" + date, d < date
        yield "post" + date, d >= date
    for ep in legacy()[0]["metrics"]["PASSIVE"]["episodes"]:
        p, r = ep["peakDate"], ep["referenceRecoveryDate"]
        mask = (d.to_period("M") < p[:7]) | (d.to_period("M") > r[:7])
        if not mask.all():
            yield "exclude" + p, mask


def adjust(df):
    df["holm"] = np.nan
    valid = df.p.notna()
    if valid.any():
        df.loc[valid, "holm"] = multipletests(df.loc[valid, "p"], method="holm")[1]
    return df


def observations(a, z):
    ix = z.index
    c = a["SPY"].close.reindex(ix)
    high = c / c.rolling(252).max() - 1
    vol = c.pct_change().rolling(21).std() * np.sqrt(252)
    sp, ag = [a[k].tr.reindex(ix).values for k in ["SPY", "AGG"]]
    cash = (1 + z.cash.fillna(0)).cumprod().values

    def excess(i, j):
        return sp[j] / sp[i] - cash[j] / cash[i] if j < len(ix) else np.nan

    rows = []
    for u, t, b, e, p in timing(ix):
        if ix[u] < pd.Timestamp("2003-10-01"):
            continue
        s, h = sp[t] / sp[u - 1], ag[t] / ag[u - 1]
        d = imbalance(s, h)
        rows.append(
            dict(
                day=ix[t],
                entry=ix[b],
                exit=ix[e],
                end=int(p == 0),
                pos=max(d, 0),
                neg=min(d, 0),
                rp=max(h - s, 0),
                rn=min(h - s, 0),
                stock=s - 1,
                dd=high.iloc[t],
                vol=vol.iloc[t],
                oas=z.oas.iloc[t],
                before=excess(t, b),
                y=excess(b, e),
                after5=excess(e, e + 5),
                after21=excess(e, e + 21),
            )
        )
    return save("windows", rows)


def fit(data, cols, y="y", label="primary", var="pos", boot=False):
    q = data.dropna(subset=cols + [y])
    out = dict(test=label, n=len(q), positive=(q.pos > 0).sum(), slope=np.nan, p=np.nan)
    X = sm.add_constant(q[cols].to_numpy(), has_constant="add")
    Y = q[y].to_numpy()
    if len(q) < X.shape[1] + 4 or np.linalg.matrix_rank(X) < X.shape[1]:
        return out
    k = 1 + cols.index(var)
    model = sm.OLS(Y, X).fit(cov_type="HAC", cov_kwds={"maxlags": 5, "use_correction": True})
    out.update(
        slope=model.params[k],
        p=model.pvalues[k],
        se=model.bse[k],
        r2=model.rsquared,
        neg=model.params[2],
        cond=np.linalg.cond((X[:, 1:] - X[:, 1:].mean(0)) / X[:, 1:].std(0)),
    )
    if boot:
        idx = blocks(len(q))
        vals = [np.linalg.lstsq(X[i], Y[i], rcond=None)[0][k] for i in idx]
        out["lo"], out["hi"] = np.quantile(vals, [0.025, 0.975])
    return out


def inference(a, z):
    q = observations(a, z)
    m = q[q.end == 1].copy()
    basis = ["pos", "neg"]
    controls = ["stock", "dd", "vol"]
    x = basis + controls
    rows = [
        fit(m, basis, label="raw", boot=True),
        fit(m, x + ["oas"], label="OAS_proxy"),
        fit(m.dropna(subset=["oas"]), x, label="same_short"),
        fit(m, ["rp", "rn"] + controls, label="relative", var="rp"),
        fit(m, x + ["rp", "rn"], label="collinear"),
    ]
    for label, ok in cuts(m.day):
        rows.append(fit(m[ok], x, label=label, boot=label == "all"))
    save("regression", rows)
    # Endpoint by signal interaction. Fully interacted slopes, paired month scores.
    early = q[q.end == 0].reset_index(drop=True)
    mm = m.reset_index(drop=True)

    def partial(frame):
        X = sm.add_constant(frame[x].to_numpy())
        y = frame.y.to_numpy()
        pinv = np.linalg.pinv(X)
        params = pinv @ y
        scores = pinv[1] * (y - X @ params)
        estimates = np.array([np.linalg.lstsq(X[k], y[k], rcond=None)[0][1] for k in blocks(len(y))])
        return params[1], scores, estimates

    beta, scores, samples = partial(mm)
    b0, s0, a0 = partial(early)
    psi = scores - s0
    var = psi @ psi + 2 * sum((1 - j / 6) * (psi[j:] @ psi[:-j]) for j in range(1, 6))
    se = np.sqrt(var * len(psi) / (len(psi) - len(x) - 1))
    lo, hi = np.quantile(samples - a0, [0.025, 0.975])
    joint = dict(
        test="end_interaction",
        n=len(psi),
        positive=(mm.pos > 0).sum(),
        slope=beta - b0,
        se=se,
        p=2 * norm.sf(abs((beta - b0) / se)),
        lo=lo,
        hi=hi,
    )
    aux = [fit(early, x, label="placebo", boot=True), joint]
    for y in ["before", "after5", "after21"]:
        aux.append(fit(m, x, y, label=y, boot=True))
    save("secondary", adjust(pd.DataFrame(aux)))
    save(
        "window_means", m.groupby(m.pos > 0)[["before", "y", "after5", "after21"]].agg(["mean", "count"]).reset_index()
    )


def crossing(a):
    q = a["SPY"].loc[:"2026-11-30"]
    c = q.close
    dollar = c * q.volume
    base = dollar.shift(1).rolling(21).mean()
    f = pd.DataFrame(
        dict(
            trend=c.pct_change(63),
            vol=c.pct_change().rolling(21).std(),
            dd=c / c.rolling(252).max() - 1,
            pre=dollar.shift() / base - 1,
            abnormal=dollar / base - 1,
            post=dollar.shift(-1) / base - 1,
            gap=q.open.shift(-1) / c - 1,
            intra=c.shift(-1) / q.open.shift(-1) - 1,
        )
    )
    for h in (190, 200, 210):
        d = c - c.rolling(h).mean()
        f[h] = (d < 0) & (d.shift() >= 0)
    f["many"] = f[[190, 200, 210]].sum(axis=1) > 1
    records = []
    for h in (190, 200, 210):
        f["repeat"] = f[h].shift().rolling(21).sum() > 0
        part = f[f[h] & (f.index >= "2003-10")].dropna().copy()
        part["line"] = h
        records.append(part)
    s = save("crossings", pd.concat(records).reset_index(names="day"))
    keys = ["trend", "vol", "dd"]
    measures = ["pre", "abnormal", "post", "gap", "intra"]
    clean = s[~s.many & ~s.repeat]
    save("cross_groups", s.groupby(["line", "many", "repeat"])[measures].agg(["count", "mean"]).reset_index())
    u = clean[clean.line == 200]
    rows = []
    for h in (190, 210):
        v = clean[clean.line == h]
        dist = cdist(u[keys] / clean[keys].std(), v[keys] / clean[keys].std())
        near = v.iloc[dist.argmin(1)]
        for metric in measures:
            delta = u[metric].to_numpy() - near[metric].to_numpy()
            # Collapse pairs sharing the same matched control using cluster robust SE.
            r = sm.OLS(delta, np.ones(len(delta))).fit(cov_type="cluster", cov_kwds={"groups": near.index.values})
            sign = binomtest(int((delta > 0).sum()), int((delta != 0).sum())).pvalue
            rows.append(
                dict(
                    line=h,
                    n=len(delta),
                    pool=len(v),
                    unique=near.index.nunique(),
                    distance=dist.min(1).mean(),
                    metric=metric,
                    mean200=u[metric].mean(),
                    control=near[metric].mean(),
                    delta=delta.mean(),
                    asymptotic_p=r.pvalues[0],
                    p=sign,
                )
            )
    save("cross_match", adjust(pd.DataFrame(rows)))


def robustness(paths):
    rows = []
    for sym in ("SPY", "QQQ", "SPMO"):
        for rule, other in [
            ("base", "hold"),
            ("fast", "hold"),
            ("flow", "hold"),
            ("day1", "hold"),
            ("day21", "hold"),
            ("day42", "hold"),
            ("flow", "base"),
            ("fast", "base"),
            ("base", "static_base"),
            ("flow", "static_flow"),
            ("fast", "static_fast"),
            ("wait", "now"),
        ]:
            f = paths[sym, rule, "net"]
            g = paths[sym, other, "net"]
            diff = np.log1p(f.ret) - np.log1p(g.ret)
            if rule == "wait":
                # Ratio of capital bought using this month's deposit. All existing shares cancel.
                diff = np.log(f.trade.where(f.trade > 0).groupby(f.index.to_period("M")).sum() / 100) - np.log(
                    g.trade.where(g.trade > 0).groupby(g.index.to_period("M")).sum() / 100
                )
                # Price ratio from return of immediate purchase during delay, including dividends.
                # g.ret includes variable contribution dilution. Use lump-sum hold path for undiluted returns.
                hold = paths[sym, "hold", "net"]
                waitdays = (f.trade > 0).groupby(f.index.to_period("M")).cumsum().shift(fill_value=0)
                first = ~f.index.to_period("M").duplicated()
                r = hold.ret.where((waitdays == 0) & ~first, 0.0)
                diff -= np.log1p(r).groupby(f.index.to_period("M")).sum()
                factor = 1
            else:
                diff = diff.groupby(diff.index.to_period("M")).sum()
                factor = 12
            for cut, mask in cuts(diff.index.to_timestamp("M")):
                x = diff.to_numpy()[mask] * factor
                d = dict(asset=sym, rule=rule, other=other, cut=cut, n=len(x), log_gap=x.mean())
                if cut == "all":
                    boot = x[blocks(len(x))].mean(1)
                    d["lo"], d["hi"] = np.quantile(boot, [0.025, 0.975])
                    d["p"] = (1 + (abs(boot - x.mean()) >= abs(x.mean())).sum()) / (1 + B)
                    if rule == "wait":
                        d["wins"] = (x > 0).sum()
                rows.append(d)
    save("sensitivity", adjust(pd.DataFrame(rows)))
