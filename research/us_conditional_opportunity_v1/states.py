"""Real-time macro states from FRED-MD vintages.

For vintage v (decision month v): transform each series with the vintage's own
tcode, keep 1960-01..v-1, drop McCracken-Ng outliers (|x - median| > 10 IQR),
standardise, fill missing values by iterated rank-1 PCA within each of the eight
McCracken-Ng groups and take the first principal component as the domain factor.
A Gaussian Markov-switching model (switching mean and variance, 1-3 states by
BIC) is fitted to the group-1 (output and income) factor; only filtered
probabilities are returned.
"""
import numpy as np
import pandas as pd

import io_data as D

GROUPS = {1: "output", 2: "labor", 3: "housing", 4: "consumption", 5: "money_credit",
          6: "rates_fx", 7: "prices", 8: "stock_market"}
REFERENCE = {1: "INDPRO", 2: "PAYEMS", 3: "HOUST", 4: "DPCERA3M086SBEA", 5: "BUSLOANS",
             6: "GS10", 7: "CPIAUCSL", 8: "S&P 500"}
START = pd.Period("1960-01", "M")
EM_ITER = 10


def transform(x, tcode):
    out = {}
    for c in x.columns:
        s = x[c].astype(float)
        t = int(tcode.get(c, 1))
        if t in (4, 5, 6) and (s <= 0).any():
            s = s.where(s > 0)
        if t == 1:
            y = s
        elif t == 2:
            y = s.diff()
        elif t == 3:
            y = s.diff().diff()
        elif t == 4:
            y = np.log(s)
        elif t == 5:
            y = np.log(s).diff()
        elif t == 6:
            y = np.log(s).diff().diff()
        else:
            y = (s / s.shift(1) - 1).diff()
        out[c] = y
    return pd.DataFrame(out, index=x.index)


def drop_outliers(x):
    med = x.median()
    iqr = x.quantile(0.75) - x.quantile(0.25)
    bad = (x - med).abs() > 10 * iqr
    return x.mask(bad)


def first_pc(x, iters=EM_ITER):
    """x: T x N with NaN. Returns standardised first-PC series (len T) and loadings."""
    obs = x.notna().values
    mu = x.mean().values
    sd = x.std().values.copy()
    sd[~np.isfinite(sd) | (sd == 0)] = 1.0
    z = (x.values - mu) / sd
    z = np.where(obs, z, 0.0)
    for _ in range(iters):
        u, s, vt = np.linalg.svd(z, full_matrices=False)
        fit = s[0] * np.outer(u[:, 0], vt[0])
        z = np.where(obs, z, fit)
    u, s, vt = np.linalg.svd(z, full_matrices=False)
    f = u[:, 0] * s[0]
    f = (f - f.mean()) / f.std()
    return f, vt[0]


def vintage_factors(text, groups, vintage):
    x, tc = D.parse_fredmd(text)
    y = transform(x, tc)
    y = y.loc[(y.index >= START) & (y.index <= vintage - 1)]
    y = drop_outliers(y)
    out = {}
    for g, name in GROUPS.items():
        cols = [c for c in y.columns if groups.get(c) == g and y[c].notna().mean() >= 0.5]
        if not cols:
            continue
        sub = y[cols]
        sub = sub.loc[:, sub.notna().sum() >= 60]
        f, _ = first_pc(sub)
        ref = REFERENCE[g]
        if ref in sub.columns:
            r = sub[ref]
            m = r.notna()
            if np.corrcoef(f[m.values], r[m].values)[0, 1] < 0:
                f = -f
        out[name] = f
    return pd.DataFrame(out, index=y.index)


def level_direction(F):
    """L = mean of the last 3 months, D = L minus the 3-month mean before it."""
    L = F.rolling(3).mean()
    Dd = L - L.shift(3)
    return L, Dd


# ---------------- Markov switching (Hamilton filter, EM) ----------------

def _filter(y, mu, var, P, pi0):
    T, k = len(y), len(mu)
    dens = np.exp(-0.5 * (y[:, None] - mu) ** 2 / var) / np.sqrt(2 * np.pi * var)
    dens = np.maximum(dens, 1e-300)
    filt = np.zeros((T, k))
    pred = np.zeros((T, k))
    ll = 0.0
    p = pi0
    for t in range(T):
        pred[t] = p
        a = p * dens[t]
        c = a.sum()
        ll += np.log(c)
        filt[t] = a / c
        p = filt[t] @ P
    return filt, pred, ll


def _smooth(filt, pred, P):
    T, k = filt.shape
    sm = np.zeros_like(filt)
    sm[-1] = filt[-1]
    for t in range(T - 2, -1, -1):
        ratio = sm[t + 1] / np.maximum(pred[t + 1], 1e-300)
        sm[t] = filt[t] * (P @ ratio)
    return sm


def fit_ms(y, k, iters=300, tol=1e-7):
    """EM estimation on y (data up to the vintage only). Smoothed probabilities are
    used inside estimation only; callers receive filtered probabilities."""
    y = np.asarray(y, float)
    T = len(y)
    if k == 1:
        mu, var = np.array([y.mean()]), np.array([y.var()])
        ll = float(np.sum(-0.5 * (y - mu[0]) ** 2 / var[0] - 0.5 * np.log(2 * np.pi * var[0])))
        return dict(mu=mu, var=var, P=np.ones((1, 1)), ll=ll, filt=np.ones((T, 1)))
    qs = np.quantile(y, np.linspace(0.15, 0.85, k))
    mu, var = qs.copy(), np.full(k, y.var())
    P = np.full((k, k), 0.05 / (k - 1))
    np.fill_diagonal(P, 0.95)
    pi0 = np.full(k, 1.0 / k)
    last = -np.inf
    for _ in range(iters):
        filt, pred, ll = _filter(y, mu, var, P, pi0)
        sm = _smooth(filt, pred, P)
        # expected transitions: filt_t(i) P(i,j) sm_{t+1}(j) / pred_{t+1}(j)
        ratio = sm[1:] / np.maximum(pred[1:], 1e-300)
        xi = P * (filt[:-1].T @ ratio)
        P = xi / xi.sum(axis=1, keepdims=True)
        w = sm.sum(axis=0)
        mu = (sm * y[:, None]).sum(axis=0) / w
        var = np.maximum((sm * (y[:, None] - mu) ** 2).sum(axis=0) / w, 1e-4 * y.var())
        pi0 = sm[0]
        if ll - last < tol:
            break
        last = ll
    filt, _, ll = _filter(y, mu, var, P, pi0)
    order = np.argsort(mu)
    return dict(mu=mu[order], var=var[order], P=P[np.ix_(order, order)], ll=ll,
                filt=filt[:, order])


def ms_select(y, kmax=3):
    T = len(y)
    best = None
    for k in range(1, kmax + 1):
        r = fit_ms(y, k)
        npar = 2 * k + k * (k - 1)
        r["bic"] = -2 * r["ll"] + npar * np.log(T)
        r["k"] = k
        if best is None or r["bic"] < best["bic"]:
            best = r
    return best


def realtime_states(vintages, groups, decisions):
    """For each decision month t use vintage t (2026-08: the 2026-07 vintage).
    Returns (per-decision state table, dict t -> (F, filtered probabilities of all
    states ordered by mean))."""
    rows, store = [], {}
    keys = sorted(vintages)
    for t in decisions:
        v = t if t in vintages else max(k for k in keys if k < t)
        F = vintage_factors(vintages[v], groups, v)
        ms = ms_select(F["output"].values)
        filt = pd.DataFrame(ms["filt"], index=F.index)
        prob = filt[0] if ms["k"] > 1 else pd.Series(0.0, index=F.index)
        L, Dd = level_direction(F)
        row = {"decision": str(t), "vintage": str(v), "last_obs": str(F.index[-1]),
               "ms_k": ms["k"], "rec_prob": float(prob.iloc[-1])}
        lp = L["prices"].dropna()
        row["infl_hi"] = float(lp.iloc[-1] > lp.iloc[-121:-1].median())
        for c in F.columns:
            row[f"L_{c}"] = float(L[c].iloc[-1])
            row[f"D_{c}"] = float(Dd[c].iloc[-1])
        rows.append(row)
        store[t] = (F, filt)
    return pd.DataFrame(rows), store
