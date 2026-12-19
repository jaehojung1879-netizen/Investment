"""Inference helpers (numpy only)."""
import math

import numpy as np

SEED = 20261219


def ncdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2))


def nw_se(x, lags):
    x = np.asarray(x, float)
    x = x - x.mean()
    n = len(x)
    s = np.dot(x, x) / n
    for k in range(1, min(lags, n - 1) + 1):
        s += 2 * (1 - k / (lags + 1)) * np.dot(x[k:], x[:-k]) / n
    return math.sqrt(max(s, 0) / n)


def mean_test(d, lags=12):
    """Mean of d with NW t and one-sided p (H: mean > 0)."""
    d = np.asarray(d, float)
    d = d[np.isfinite(d)]
    se = nw_se(d, lags)
    t = d.mean() / se if se > 0 else float("nan")
    return dict(n=len(d), mean=float(d.mean()), se=se, t=t,
                p_one=1 - ncdf(t) if np.isfinite(t) else float("nan"),
                p_two=2 * (1 - ncdf(abs(t))) if np.isfinite(t) else float("nan"))


def block_boot_ci(d, block=12, B=5000, seed=SEED, stat=np.mean):
    d = np.asarray(d, float)
    d = d[np.isfinite(d)]
    n = len(d)
    rng = np.random.default_rng(seed)
    nb = int(math.ceil(n / block))
    starts = rng.integers(0, max(n - block + 1, 1), size=(B, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(B, -1)[:, :n]
    idx = np.minimum(idx, n - 1)
    m = np.array([stat(d[i]) for i in idx])
    return float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975))


def perm_diff(a, b, B=10000, seed=SEED):
    """One-sided permutation p for mean(a) - mean(b) > 0 (labels exchanged)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    if len(a) == 0 or len(b) == 0:
        return dict(n_a=len(a), n_b=len(b), diff=float("nan"), p_one=float("nan"),
                    p_two=float("nan"))
    x = np.concatenate([a, b])
    obs = a.mean() - b.mean()
    rng = np.random.default_rng(seed)
    cnt = cnt2 = 0
    for _ in range(B):
        p = rng.permutation(x)
        d = p[:len(a)].mean() - p[len(a):].mean()
        cnt += d >= obs - 1e-15
        cnt2 += abs(d) >= abs(obs) - 1e-15
    return dict(n_a=len(a), n_b=len(b), diff=float(obs), p_one=(cnt + 1) / (B + 1),
                p_two=(cnt2 + 1) / (B + 1))


def by_adjust(p):
    p = np.asarray(p, float)
    q = np.full_like(p, np.nan)
    ok = np.isfinite(p)
    m = ok.sum()
    if m == 0:
        return q
    pv = p[ok]
    c = np.sum(1.0 / np.arange(1, m + 1))
    order = np.argsort(pv)
    ranked = pv[order] * m * c / np.arange(1, m + 1)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    out = np.empty(m)
    out[order] = np.minimum(ranked, 1.0)
    q[ok] = out
    return q


def perf(r, periods=12):
    """Monthly simple returns -> CAGR, vol, MDD, Sharpe-like (excess not removed)."""
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    w = np.cumprod(1 + r)
    peak = np.maximum.accumulate(np.concatenate([[1.0], w]))[1:]
    mdd = float((w / peak - 1).min())
    cagr = float(w[-1] ** (periods / len(r)) - 1)
    vol = float(r.std(ddof=1) * math.sqrt(periods))
    return dict(months=len(r), cagr=cagr, vol=vol, mdd=mdd, final=float(w[-1]))


def paired_boot_ci(a, b, f, block=12, B=2000, seed=SEED):
    """Moving-block bootstrap CI of f(a, b) resampling the same months for both."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    n = len(a)
    rng = np.random.default_rng(seed)
    nb = int(math.ceil(n / block))
    vals = []
    for _ in range(B):
        st = rng.integers(0, n - block + 1, size=nb)
        idx = (st[:, None] + np.arange(block)[None, :]).ravel()[:n]
        vals.append(f(a[idx], b[idx]))
    return float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975))
