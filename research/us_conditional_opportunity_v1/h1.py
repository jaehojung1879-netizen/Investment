"""H1: drawdown episodes, real-time cause classification, forward outcomes, P1."""
import numpy as np
import pandas as pd

import stats as ST

HORIZONS = (3, 6, 12, 24, 36, 60)
THRESH = -0.10
CREDIT_Q = 0.80
RATE_UP = 1.00
DEF_W = 0.5


def market_daily(ff_d):
    r = ff_d["Mkt-RF"] + ff_d["RF"]
    return (1 + r).cumprod()


def month_end(daily):
    return daily.groupby(daily.index.to_period("M")).last()


def credit_flag(baa, gs10):
    """C at month t: 6-month change of BAA-GS10 >= expanding 80th percentile of
    earlier changes (from 1953-10). Before GS10 exists: 6-month BAA change against
    its own earlier distribution (grade B)."""
    spread = (baa - gs10).dropna()
    ds = spread - spread.shift(6)
    db = baa - baa.shift(6)
    out = {}
    for t in baa.index:
        if t in ds.index and np.isfinite(ds.get(t, np.nan)):
            hist = ds.loc[:t].iloc[:-1].dropna()
            x = ds[t]
            src = "spread"
        else:
            hist = db.loc[:t].iloc[:-1].dropna()
            x = db.get(t, np.nan)
            src = "baa_only"
        if len(hist) < 24 or not np.isfinite(x):
            out[t] = (np.nan, src, x)
        else:
            out[t] = (float(x >= np.quantile(hist, CREDIT_Q)), src, x)
    return pd.DataFrame(out, index=["C", "C_src", "C_x"]).T


def payroll_flag(employ):
    """R at month t: vintage t's 3-month log change of payrolls ending at its last
    observation is <= 0."""
    out = {}
    for v in employ.columns:
        col = employ[v].dropna()
        if len(col) < 4:
            continue
        out[v] = (float(np.log(col.iloc[-1] / col.iloc[-4]) <= 0), np.log(col.iloc[-1] / col.iloc[-4]),
                  str(col.index[-1]))
    return pd.DataFrame(out, index=["R", "R_x", "R_last"]).T


def episodes(I_d):
    """Month-end triggers at a drawdown <= THRESH from the daily all-time high.
    An episode ends at the first month-end at or above the trigger-time peak."""
    peak_d = I_d.cummax()
    me = month_end(I_d)
    pk = month_end(peak_d)
    rows, in_ep, cur = [], False, None
    for t in me.index:
        if not in_ep:
            dd = me[t] / pk[t] - 1
            if dd <= THRESH:
                in_ep, cur = True, dict(trigger=t, peak=pk[t], dd_trigger=dd)
        elif me[t] >= cur["peak"]:
            cur["end"] = t
            rows.append(cur)
            in_ep = False
    if in_ep:
        cur["end"] = None
        rows.append(cur)
    ep = pd.DataFrame(rows)
    depth = []
    for _, e in ep.iterrows():
        a = e["trigger"].start_time
        b = e["end"].end_time if pd.notna(e["end"]) else I_d.index[-1]
        seg = I_d[(I_d.index >= a) & (I_d.index <= b)]
        depth.append(float(seg.min() / e["peak"] - 1))
    ep["depth"] = depth
    return ep


def classify(ep, cflag, rflag, gs10):
    d12 = gs10 - gs10.shift(12)
    out = ep.copy()
    out["C"] = [cflag["C"].get(t, np.nan) for t in ep.trigger]
    out["C_src"] = [cflag["C_src"].get(t, None) for t in ep.trigger]
    out["R"] = [rflag["R"].get(t, np.nan) for t in ep.trigger]
    out["D"] = [float(d12.get(t, np.nan) >= RATE_UP) if np.isfinite(d12.get(t, np.nan))
                else np.nan for t in ep.trigger]
    out["gs10_d12"] = [d12.get(t, np.nan) for t in ep.trigger]
    out["realtime"] = out["R"].notna() & out["D"].notna() & (out["C_src"] == "spread")
    c = out["C"].fillna(0) > 0
    r = out["R"].fillna(0) > 0
    d = out["D"].fillna(0) > 0
    out["M"] = (c | r).astype(int)
    out["cls"] = np.where(c, "C", np.where(r, "R", np.where(d, "D", "O")))
    return out


def forward(ep, ff, I_d):
    ex = np.log1p(ff["Mkt-RF"] + ff["RF"]) - np.log1p(ff["RF"])
    out = ep.copy()
    last = ff.index[-1]
    me = month_end(I_d)
    for h in HORIZONS:
        vals = []
        for t in ep.trigger:
            if t + h > last:
                vals.append(np.nan)
            else:
                vals.append(float(ex.loc[t + 1:t + h].sum()))
        out[f"fx{h}"] = vals
    mdd = []
    for t in ep.trigger:
        if t + 12 > last:
            mdd.append(np.nan)
            continue
        seg = I_d[(I_d.index > t.end_time) & (I_d.index <= (t + 12).end_time)]
        mdd.append(float(seg.min() / me[t] - 1))
    out["further_mdd12"] = mdd
    return out


def tests(ev, primary_start):
    s = ev[(ev.trigger >= primary_start)]
    M, N = s[s.M == 1], s[s.M == 0]
    rows = []
    a = ST.perm_diff(N["fx12"], M["fx12"])
    rows.append(dict(test="H1a_N_minus_M_fx12", **a, primary=True))
    b = ST.perm_diff(M["fx60"], N["fx60"])
    rows.append(dict(test="H1b_M_minus_N_fx60", **b, primary=True))
    for h in (3, 6, 24, 36):
        rows.append(dict(test=f"H1_N_minus_M_fx{h}", **ST.perm_diff(N[f"fx{h}"], M[f"fx{h}"]),
                         primary=False))
    rows.append(dict(test="H1_N_minus_M_further_mdd12",
                     **ST.perm_diff(N["further_mdd12"], M["further_mdd12"]), primary=False))
    return pd.DataFrame(rows)


def policy_weights(I_d, ev, months, mode):
    """Equity weight held in month t+1, indexed by decision month t.
    mode: 'B0', 'P1' (M triggers), 'P1price' (all triggers), 'SMA'."""
    me = month_end(I_d)
    sma = me.rolling(10).mean()
    trig = {r.trigger: r for r in ev.itertuples()}
    ends = {r.end: r for r in ev.itertuples() if pd.notna(r.end)}
    w, defensive = {}, False
    for t in months:
        if mode == "B0":
            w[t] = 1.0
            continue
        if mode == "SMA":
            w[t] = DEF_W if (np.isfinite(sma.get(t, np.nan)) and me[t] < sma[t]) else 1.0
            continue
        if defensive and (me[t] > sma[t] or t in ends):
            defensive = False
        if t in trig and (mode == "P1price" or trig[t].M == 1):
            defensive = True
        w[t] = DEF_W if defensive else 1.0
    return pd.Series(w)


def policy_returns(w, ff, cost=0.0):
    """w indexed by decision month t applies to month t+1 returns."""
    mkt = ff["Mkt-RF"] + ff["RF"]
    rf = ff["RF"]
    wt = w.copy()
    wt.index = wt.index + 1
    wt = wt.reindex(ff.index).dropna()
    r = wt * mkt.reindex(wt.index) + (1 - wt) * rf.reindex(wt.index)
    turn = wt.diff().abs().fillna(0)
    return r - cost * turn, wt
