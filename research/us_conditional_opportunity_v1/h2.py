"""H2: conditional industry selection with real-time FRED-MD domain factors."""
import numpy as np
import pandas as pd

import states as S

TRAIN_START = pd.Period("1970-01", "M")
BETA_WIN = 120
ALPHAS = (0.01, 0.1, 1.0, 10.0, 100.0, 1000.0)
TOPK = 5
FOLDS = 5


def momentum(ind):
    """MOM at decision s: sum of log returns over s-11..s-1 (month s skipped)."""
    lr = np.log1p(ind)
    return lr.rolling(11).sum().shift(1)


def features(F, ind, mkt):
    """Vintage-consistent feature panel. Index: decision month s (factor data <= s-1).
    Returns dict name -> DataFrame (s x industries), cross-sectionally demeaned."""
    y = ind.sub(mkt, axis=0)
    F = F.reindex(y.index)
    L, Dd = S.level_direction(F)
    L, Dd = L.shift(1), Dd.shift(1)          # known at decision s: data through s-1
    feats = {"MOM": momentum(ind)}
    for k in F.columns:
        f = F[k]
        cov = y.rolling(BETA_WIN, min_periods=BETA_WIN).cov(f)
        var = f.rolling(BETA_WIN, min_periods=BETA_WIN).var()
        beta = cov.div(var, axis=0).shift(1)  # window ends s-1
        feats[f"bL_{k}"] = beta.mul(L[k], axis=0)
        feats[f"bD_{k}"] = beta.mul(Dd[k], axis=0)
    return {n: v.sub(v.mean(axis=1), axis=0) for n, v in feats.items()}


def _ridge(X, y, alpha):
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    ybar = y.mean()
    lam = alpha * len(y)
    b = np.linalg.solve(Z.T @ Z + lam * np.eye(Z.shape[1]), Z.T @ (y - ybar))
    return mu, sd, ybar, b


def _pred(m, X):
    mu, sd, ybar, b = m
    return ybar + ((X - mu) / sd) @ b


def choose_alpha(X, y, dates):
    ud = np.unique(dates)
    blocks = np.array_split(ud, FOLDS)
    best, best_a = np.inf, ALPHAS[-1]
    for a in ALPHAS:
        sse = 0.0
        for blk in blocks:
            test = np.isin(dates, blk)
            lo, hi = blk.min(), blk.max()
            train = ~test & ((dates < lo - 1) | (dates > hi + 1))
            if train.sum() < 50:
                continue
            m = _ridge(X[train], y[train], a)
            sse += np.sum((y[test] - _pred(m, X[test])) ** 2)
        if sse <= best + 1e-12:   # ties -> larger alpha (alphas ascending)
            best, best_a = sse, a
    return best_a


def panel(feats, target, s_from, s_to):
    names = list(feats)
    rows = []
    for s in pd.period_range(s_from, s_to, freq="M"):
        X = np.column_stack([feats[n].loc[s].values for n in names])
        yy = target.loc[s + 1].values if (s + 1) in target.index else np.full(X.shape[0], np.nan)
        rows.append((s, X, yy))
    return names, rows


def forecast_one(t, F, filt, ind, mkt):
    """Forecasts for month t+1 made at decision t from vintage t."""
    y = ind.sub(mkt, axis=0)
    feats = features(F, ind.loc[:t], mkt.loc[:t])
    names, rows = panel(feats, y.loc[:t], TRAIN_START, t)
    Xs, ys, ds = [], [], []
    for s, X, yy in rows[:-1]:
        ok = np.isfinite(X).all(1) & np.isfinite(yy)
        Xs.append(X[ok]), ys.append(yy[ok]), ds.append(np.full(ok.sum(), s.ordinal))
    X = np.vstack(Xs)
    yv = np.concatenate(ys)
    dv = np.concatenate(ds)
    a = choose_alpha(X, yv, dv)
    m = _ridge(X, yv, a)
    Xt = rows[-1][1]
    f2 = _pred(m, np.nan_to_num(Xt))
    f1 = feats["MOM"].loc[t].values
    # M3 regime means: weights pi_j(s-1) for targets y_{s+1}, s in [TRAIN_START, t-1]
    fl = filt.copy()
    fl.index = fl.index + 1                    # prob of obs s-1 known at decision s
    ss = pd.period_range(TRAIN_START, t - 1, freq="M")
    W = fl.reindex(ss).values
    Y = y.reindex(ss + 1).values
    okr = np.isfinite(W).all(1) & np.isfinite(Y).all(1)
    W, Y = W[okr], Y[okr]
    mu = (W.T @ Y) / W.sum(0)[:, None]
    pnow = fl.loc[t].values if t in fl.index else filt.iloc[-1].values
    f3 = pnow @ mu
    return dict(alpha=a, M1=f1, M2=f2, M3=f3)


def topk_return(fc, r_next, k=TOPK):
    ok = np.isfinite(fc) & np.isfinite(r_next)
    idx = np.argsort(-np.where(ok, fc, -np.inf), kind="stable")[:k]
    return float(np.mean(r_next[idx])), idx


def spearman(a, b):
    ok = np.isfinite(a) & np.isfinite(b)
    ra = pd.Series(a[ok]).rank().values
    rb = pd.Series(b[ok]).rank().values
    return float(np.corrcoef(ra, rb)[0, 1])
