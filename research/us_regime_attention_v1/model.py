"""Expanding-window standardised ridge with an unpenalised intercept.

Everything that is estimated (means, scales, imputation, penalty) is estimated
inside the training rows of each decision month. Nothing outside them is read.
"""
import numpy as np
import pandas as pd

ALPHAS = (0.003, 0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0)
DEFAULT_ALPHA = 1.0
MIN_TRAIN = 60
MIN_INNER = 36
HALF_LIFE = 60


def _weights(n, half_life):
    if half_life is None:
        return np.ones(n)
    age = np.arange(n)[::-1]
    w = 0.5 ** (age / half_life)
    return w / w.mean()


def _standardise(X, w):
    mu = np.nansum(X * w[:, None], axis=0) / np.sum(w[:, None] * ~np.isnan(X), axis=0)
    Xc = np.where(np.isnan(X), mu, X) - mu
    var = np.sum(w[:, None] * Xc ** 2, axis=0) / w.sum()
    sd = np.sqrt(var)
    sd[~np.isfinite(sd) | (sd < 1e-12)] = 1.0
    return Xc / sd, mu, sd


def _path(X, y, w, alphas):
    """Coefficients for every alpha. Returns intercept, mu, sd, list of b."""
    Z, mu, sd = _standardise(X, w)
    ybar = np.sum(w * y) / w.sum()
    yc = y - ybar
    A = Z.T @ (Z * w[:, None])
    S, V = np.linalg.eigh(A)
    c = V.T @ (Z.T @ (w * yc))
    n = len(y)
    bs = [V @ (c / (S + a * n)) for a in alphas]
    return ybar, mu, sd, bs


def _predict(xrow, ybar, mu, sd, b):
    z = np.where(np.isnan(xrow), mu, xrow)
    return ybar + ((z - mu) / sd) @ b


def choose_alpha(X, y, w, h, alphas=ALPHAS, folds=5):
    n = len(y)
    edges = np.array_split(np.arange(n), folds)
    errs = np.zeros(len(alphas))
    used = 0
    for k in range(1, folds):
        val = edges[k]
        tr_end = val[0] - (h - 1)
        if tr_end < MIN_INNER:
            continue
        ybar, mu, sd, bs = _path(X[:tr_end], y[:tr_end], w[:tr_end], alphas)
        Zv = (np.where(np.isnan(X[val]), mu, X[val]) - mu) / sd
        for j, b in enumerate(bs):
            errs[j] += np.mean((y[val] - ybar - Zv @ b) ** 2)
        used += 1
    if used == 0:
        return DEFAULT_ALPHA
    best = np.min(errs)
    # ties -> larger alpha (more shrinkage)
    cand = [a for a, e in zip(alphas, errs) if e <= best * (1 + 1e-12)]
    return max(cand)


def forecast(panel, target, features, h, decisions, train_start, half_life=None,
             xrows=None):
    """Return DataFrame(index=decisions) with one column per model in `features`
    (dict name -> list of columns) plus M0 and the selected alphas.

    Training rows s satisfy train_start <= s <= t - h and a realised target, so a
    label enters only after it has matured. `xrows` (optional DataFrame) replaces
    the prediction row's values where it has a non-missing entry (A-pure
    robustness, LOCK change 3); training rows are never replaced."""
    rows = panel.index
    out = {k: {} for k in ["M0", *features]}
    alph = {k: {} for k in features}
    y_all = panel[target]
    for t in decisions:
        ok = (rows >= pd.Period(train_start, "M")) & (rows <= t - h) & y_all.notna().values
        tr = rows[ok]
        if len(tr) < MIN_TRAIN:
            for k in out:
                out[k][t] = np.nan
            continue
        y = y_all.loc[tr].values
        out["M0"][t] = y.mean()
        w = _weights(len(y), half_life)
        for name, cols in features.items():
            X = panel.loc[tr, cols].values.astype(float)
            xrow = panel.loc[t, cols].values.astype(float)
            if xrows is not None and t in xrows.index:
                alt = xrows.reindex(columns=cols).loc[t].values.astype(float)
                xrow = np.where(np.isnan(alt), xrow, alt)
            a = choose_alpha(X, y, w, h)
            ybar, mu, sd, bs = _path(X, y, w, (a,))
            out[name][t] = _predict(xrow, ybar, mu, sd, bs[0])
            alph[name][t] = a
    f = pd.DataFrame(out)
    for k, v in alph.items():
        f["alpha_" + k] = pd.Series(v)
    return f
