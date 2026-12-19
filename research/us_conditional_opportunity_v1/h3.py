"""H3: relative-risk-managed satellite. w = 0.20 * clip(TE*/TE, 0, 2)."""
import math

import numpy as np
import pandas as pd

import stats as ST

BASE = 0.20
CAP = 2.0
WIN = 63
MIN_HIST = 36


def tracking_error(sat_d, mkt_d):
    """Annualised std of daily (S - M) over the last WIN sessions at each month-end."""
    d = (sat_d - mkt_d).dropna()
    sd = d.rolling(WIN, min_periods=WIN).std() * math.sqrt(252)
    return sd.groupby(sd.index.to_period("M")).last().dropna()


def managed_weights(te):
    """TE* = median of TE at earlier month-ends (>= MIN_HIST of them)."""
    w = {}
    vals = te.values
    for i, t in enumerate(te.index):
        if i < MIN_HIST:
            continue
        target = np.median(vals[:i])
        w[t] = BASE * min(max(target / vals[i], 0.0), CAP)
    return pd.Series(w)


def evaluate(w, sat_m, mkt_m, rf_m, bear, cost=0.0):
    """w by decision month t applies to month t+1. Returns monthly frame."""
    wt = w.copy()
    wt.index = wt.index + 1
    idx = wt.index.intersection(sat_m.index).intersection(mkt_m.index)
    wt = wt.reindex(idx)
    tilt = (sat_m - mkt_m).reindex(idx)
    df = pd.DataFrame({"w": wt, "tilt": tilt, "mkt": mkt_m.reindex(idx), "rf": rf_m.reindex(idx)})
    df["fixed"] = df.mkt + BASE * df.tilt
    df["managed"] = df.mkt + df.w * df.tilt - cost * df.w.diff().abs().fillna(0) * 2
    wbar = df.w.mean()
    df["static_e"] = df.mkt + wbar * df.tilt
    df["diff"] = df.managed - df.fixed
    b = bear.copy()
    b.index = b.index + 1
    df["bear"] = b.reindex(idx)
    return df


def summarise(df, label):
    t = ST.mean_test(df["diff"])
    lo, hi = ST.block_boot_ci(df["diff"].values)
    ex_m = df.managed - df.rf
    ex_f = df.fixed - df.rf

    def sharpe(x):
        return float(x.mean() / x.std() * math.sqrt(12))

    d_sh = sharpe(ex_m) - sharpe(ex_f)
    sh_lo, sh_hi = ST.paired_boot_ci(ex_m.values, ex_f.values,
                                     lambda a, b: a.mean() / a.std() - b.mean() / b.std())
    wbar = df.w.mean()
    expo = (wbar - BASE) * df.tilt.mean()
    timing = float(((df.w - wbar) * (df.tilt - df.tilt.mean())).mean())
    # Moreira-Muir spanning regression of scaled tilt on fixed tilt
    y = (df.w / BASE) * df.tilt
    x = df.tilt
    X = np.column_stack([np.ones(len(x)), x.values])
    beta = np.linalg.lstsq(X, y.values, rcond=None)[0]
    resid = y.values - X @ beta
    a_se = ST.nw_se(resid + beta[0], 12)
    bear_gain = df.groupby("bear")["diff"].mean().to_dict()
    return dict(label=label, start=str(df.index[0]), end=str(df.index[-1]), months=len(df),
                mean_diff_pm=t["mean"], t=t["t"], p_one=t["p_one"], ci_lo=lo, ci_hi=hi,
                ann_diff=t["mean"] * 12, sharpe_managed=sharpe(ex_m), sharpe_fixed=sharpe(ex_f),
                sharpe_diff=d_sh, sharpe_diff_lo=sh_lo * math.sqrt(12),
                sharpe_diff_hi=sh_hi * math.sqrt(12), w_mean=wbar, w_min=float(df.w.min()), w_max=float(df.w.max()),
                exposure_pm=float(expo), timing_pm=timing,
                vs_static_e_pm=float((df.managed - df.static_e).mean()),
                mm_alpha_pm=float(beta[0]), mm_alpha_t=float(beta[0] / a_se) if a_se > 0 else np.nan,
                gain_bear_pm=bear_gain.get(1.0, np.nan), gain_nonbear_pm=bear_gain.get(0.0, np.nan),
                bear_months=int((df.bear == 1).sum()))


def bear_indicator(mkt_m):
    """Daniel-Moskowitz: cumulative 24-month market return < 0 at month-end t."""
    c = np.log1p(mkt_m).rolling(24).sum()
    return (c < 0).astype(float).where(c.notna())
