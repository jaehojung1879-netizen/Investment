"""Descriptive diagnostics: rolling co-movement, conditional sensitivities,
era tables and drawdown events. Nothing here feeds a forecast."""
import numpy as np
import pandas as pd

ERAS = [("2000-02", "2000-01", "2002-12"), ("2003-07", "2003-01", "2007-12"),
        ("2008-09", "2008-01", "2009-12"), ("2010-15", "2010-01", "2015-12"),
        ("2016-19", "2016-01", "2019-12"), ("2020-21", "2020-01", "2021-12"),
        ("2022", "2022-01", "2022-12"), ("2023-last", "2023-01", "2026-11")]


def rolling_corr(a, b, win=36):
    return a.rolling(win, min_periods=win).corr(b)


def rolling_resid(y, x, win=36):
    """Residual of y on x (with intercept) using trailing window betas (ex post within window)."""
    cov = y.rolling(win, min_periods=win).cov(x)
    var = x.rolling(win, min_periods=win).var()
    beta = cov / var
    alpha = y.rolling(win).mean() - beta * x.rolling(win).mean()
    return y - alpha - beta * x


def comovement(p):
    mkt, bus, hi = p["r_mkt"], p["r_bus"], p["r_hi"]
    ex_b, ex_h = bus - mkt, hi - mkt
    rb, rh = rolling_resid(bus, mkt), rolling_resid(hi, mkt)
    out = pd.DataFrame({
        "corr_total_tech_mom": rolling_corr(bus, hi),
        "corr_total_tech_mkt": rolling_corr(bus, mkt),
        "corr_excess_tech_mom": rolling_corr(ex_b, ex_h),
        "corr_resid_tech_mom": rolling_corr(rb, rh),
    })
    return out


def sensitivities(p, win=60):
    """Rolling 60-month betas of the excess series on macro changes and attention,
    one regressor at a time (univariate, descriptive), with OLS standard errors."""
    ys = {"tech_minus_mkt": p["r_bus"] - p["r_mkt"], "mom_minus_mkt": p["r_hi"] - p["r_mkt"]}
    xs = {"dg_emp": p["dg_emp"], "dinfl": p["dinfl"], "d2y": p["d2y"], "dbaa": p["dbaa"],
          "a_infl0": p["a_infl0"], "a_pol0": p["a_pol0"], "a_grow0": p["a_grow0"]}
    rows = []
    for yn, y in ys.items():
        for xn, x in xs.items():
            d = pd.concat([y, x], axis=1, keys=["y", "x"]).dropna()
            for end in range(win, len(d) + 1, 12):
                w = d.iloc[end - win:end]
                xc = w.x - w.x.mean()
                b = np.dot(xc, w.y - w.y.mean()) / np.dot(xc, xc)
                e = w.y - w.y.mean() - b * xc
                se = np.sqrt(np.dot(e, e) / (win - 2) / np.dot(xc, xc))
                rows.append(dict(series=yn, driver=xn, end=str(w.index[-1]), beta_per_sd=b * x.std(),
                                 se_per_sd=se * x.std(), t=b / se))
    return pd.DataFrame(rows)


def era_table(p, f, act=None):
    rows = []
    for name, a, b in ERAS:
        s = p.loc[a:b]
        r = dict(era=name, months=len(s))
        for c in ["g_emp", "infl", "tbill", "term", "baa", "vix", "a_infl0", "a_pol0", "a_grow0", "a_trade0"]:
            r[c] = s[c].mean()
        rel = (np.log1p(s.r_bus) - np.log1p(s.r_mkt)).sum()
        r["tech_minus_mkt_logsum"] = rel
        r["mom_minus_mkt_logsum"] = (np.log1p(s.r_hi) - np.log1p(s.r_mkt)).sum()
        r["mkt_logsum"] = np.log1p(s.r_mkt).sum()
        # forecasts made at t for month t+1 belong to the era of the target month
        ff = f.copy()
        ff.index = ff.index + 1
        fs = ff.loc[a:b]
        y = (s.r_bus - s.r_mkt).reindex(fs.index)
        for k in ["M0", "M1", "M2", "M3", "M4"]:
            if k in fs and fs[k].notna().any():
                r[f"{k}_share_qqq"] = (fs[k] > 0).mean()
                r[f"{k}_hit"] = (np.sign(fs[k]) == np.sign(y)).mean()
        if act is not None:
            aa = act.copy()
            aa.index = aa.index + 1
            sub = aa.loc[a:b]
            if len(sub):
                r["actual_qqq_minus_spy_logsum"] = (np.log1p(sub.r_qqq) - np.log1p(sub.r_spy)).sum()
                r["actual_months"] = len(sub)
        rows.append(r)
    return pd.DataFrame(rows)


def drawdown_events(mkt_daily, p, thresh=-0.10, win=252, ref="hi252"):
    """First month-end at least 10% below the trailing 252-session high; later
    month-ends before the reference high is regained are merged into the first.
    ref="hi252": the 252-session high that defined the event (LOCK wording);
    ref="ath": the running all-time high (stricter merge, reported alongside)."""
    idx = (1 + mkt_daily).cumprod()
    hi252 = idx.rolling(win, min_periods=win).max()
    me = idx.groupby(idx.index.to_period("M")).last()
    me_hi = hi252.groupby(hi252.index.to_period("M")).last()
    gap = me / me_hi - 1
    events, active_peak = [], None
    for t in gap.index:
        if active_peak is not None and me[t] >= active_peak:
            active_peak = None
        if gap[t] <= thresh and active_peak is None and np.isfinite(gap[t]):
            if ref == "ath":
                active_peak = idx[: idx.index[idx.index.to_period("M") <= t][-1]].max()
            else:
                active_peak = me_hi[t]
            events.append(t)
    rows = []
    for t in events:
        r = dict(event_month=str(t), merge_ref=ref, gap=gap[t], dbaa_3m=p["dbaa"].get(t, np.nan),
                 credit_dir=("widening" if p["dbaa"].get(t, 0) > 0 else "narrowing"))
        for h in (1, 3, 6, 12):
            seg = p.loc[t + 1:t + h]
            if len(seg) == h:
                r[f"mkt_{h}m"] = np.prod(1 + seg.r_mkt) - 1
                r[f"winners_{h}m"] = np.prod(1 + seg.r_hi) - 1
                r[f"losers_{h}m"] = np.prod(1 + seg.r_lo) - 1
                r[f"tech_{h}m"] = np.prod(1 + seg.r_bus) - 1
        seg = idx[(idx.index.to_period("M") > t) & (idx.index.to_period("M") <= t + 12)]
        if len(seg):
            start = me[t]
            r["further_max_dd_12m"] = min(seg.min() / start - 1, 0.0)
        rows.append(r)
    return pd.DataFrame(rows)
