"""Descriptive map: strategy outcomes by real-time macro state (question 1).
Descriptive only. Differences carry NW t with lag max(12, 2h)."""
import numpy as np
import pandas as pd

import stats as ST

FWD = (1, 3, 6, 12)
HOLD = (24, 36, 60)
LONG_SHORT = ("SMB", "HML", "RMW", "CMA", "UMD")


def strategies(d):
    ff, ff5 = d["ff"], d["ff5"]
    mkt = ff["Mkt-RF"] + ff["RF"]
    s = {"MKT": mkt, "SMB": ff["SMB"], "HML": ff["HML"], "RMW": ff5["RMW"], "CMA": ff5["CMA"],
         "UMD": d["umd"].iloc[:, 0], "HiPRIOR": d["mom10"]["Hi PRIOR"],
         "BusEq": d["ind12"]["BusEq"], "LoVAR": d["var5"]["Lo 20"]}
    for c in d["ind30"].columns:
        s["IND_" + c] = d["ind30"][c]
    return pd.DataFrame(s), mkt, ff["RF"]


def relative(R, mkt, rf):
    """Monthly log relative return: long-only legs vs market, long-short own return,
    market vs T-bill."""
    out = {}
    for c in R.columns:
        if c == "MKT":
            out[c] = np.log1p(R[c]) - np.log1p(rf)
        elif c in LONG_SHORT:
            out[c] = np.log1p(R[c])
        else:
            out[c] = np.log1p(R[c]) - np.log1p(mkt)
    return pd.DataFrame(out)


def _mdd(r):
    w = np.cumprod(1 + np.asarray(r))
    return float((w / np.maximum.accumulate(w) - 1).min()) if len(w) else np.nan


def table(rel, R, mkt, flags, months):
    rows = []
    for st in flags.columns:
        f = flags[st].reindex(months)
        on = f == 1
        runs = (on != on.shift()).cumsum()[on]
        persist = float(runs.value_counts().mean()) if on.any() else np.nan
        for c in rel.columns:
            base = dict(state=st, strategy=c, months_on=int(on.sum()),
                        months_off=int((f == 0).sum()), mean_run=persist)
            for h in FWD + HOLD:
                fwd = rel[c].rolling(h).sum().shift(-h).reindex(months)
                ok = fwd.notna() & f.notna()
                if ok.sum() < 24 or on[ok].sum() < 6:
                    continue
                x = fwd[ok].values
                z = f[ok].values.astype(float)
                d_on, d_off = x[z == 1].mean(), x[z == 0].mean()
                X = np.column_stack([np.ones(len(z)), z])
                b = np.linalg.lstsq(X, x, rcond=None)[0]
                e = x - X @ b
                se = ST.nw_se((z - z.mean()) * e / np.var(z), max(12, 2 * h))
                base[f"on_{h}"] = d_on
                base[f"off_{h}"] = d_off
                base[f"t_{h}"] = b[1] / se if se > 0 else np.nan
            nxt = R[c].shift(-1).reindex(months)[on]
            mk = mkt.shift(-1).reindex(months)[on]
            okp = nxt.notna() & mk.notna()
            nxt, mk = nxt[okp], mk[okp]
            if len(nxt) >= 12:
                cov = np.cov(nxt.values, mk.values)
                base["beta_on"] = cov[0, 1] / cov[1, 1]
                base["corr_on"] = float(np.corrcoef(nxt.values, mk.values)[0, 1])
                base["mdd_on_path"] = _mdd(nxt.values)
            rows.append(base)
    return pd.DataFrame(rows)


def add_by(tab):
    """POST_RESULT (descriptive): BY q over every state x strategy x horizon t in
    each sample, two-sided normal p from the NW t."""
    out = tab.copy()
    for samp, g in out.groupby("sample"):
        cells = [(i, h) for i in g.index for h in FWD + HOLD
                 if f"t_{h}" in g and np.isfinite(g.at[i, f"t_{h}"])]
        p = np.array([2 * (1 - ST.ncdf(abs(g.at[i, f"t_{h}"]))) for i, h in cells])
        q = ST.by_adjust(p)
        for (i, h), qq in zip(cells, q):
            out.at[i, f"q_{h}"] = qq
    return out
