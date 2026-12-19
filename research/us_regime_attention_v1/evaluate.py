"""Out-of-sample statistics. numpy only."""
import math

import numpy as np

SEED = 20261219
BOOT = 5000
BLOCK = 12


def ncdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2))


def nw_se(x, lags):
    x = np.asarray(x, float)
    x = x - x.mean()
    n = len(x)
    g0 = np.dot(x, x) / n
    s = g0
    for k in range(1, min(lags, n - 1) + 1):
        gk = np.dot(x[k:], x[:-k]) / n
        s += 2 * (1 - k / (lags + 1)) * gk
    return math.sqrt(max(s, 0) / n)


def block_boot_mean(x, block=BLOCK, B=BOOT, seed=SEED):
    x = np.asarray(x, float)
    n = len(x)
    rng = np.random.default_rng(seed)
    nb = int(math.ceil(n / block))
    starts = rng.integers(0, n - block + 1, size=(B, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(B, -1)[:, :n]
    m = x[idx].mean(axis=1)
    return float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975))


def compare(y, f_model, f_base, h=1):
    """Loss comparison of a model against a nested base (positive = model better)."""
    y, fm, fb = (np.asarray(a, float) for a in (y, f_model, f_base))
    ok = ~(np.isnan(y) | np.isnan(fm) | np.isnan(fb))
    y, fm, fb = y[ok], fm[ok], fb[ok]
    em, eb = y - fm, y - fb
    d = eb ** 2 - em ** 2
    lags = max(12, 2 * h)
    se = nw_se(d, lags)
    cw = eb ** 2 - (em ** 2 - (fb - fm) ** 2)
    cw_se = nw_se(cw, lags)
    cw_t = cw.mean() / cw_se if cw_se > 0 else float("nan")
    lo, hi = block_boot_mean(d)
    return {
        "n": int(ok.sum()),
        "oos_r2": 1 - np.sum(em ** 2) / np.sum(eb ** 2),
        "mse_gain": d.mean(),
        "mse_gain_lo": lo,
        "mse_gain_hi": hi,
        "dm_t": d.mean() / se if se > 0 else float("nan"),
        "cw_t": cw_t,
        "cw_p": 1 - ncdf(cw_t) if np.isfinite(cw_t) else float("nan"),
    }


def direction(y, f, f_base):
    y, f, fb = (np.asarray(a, float) for a in (y, f, f_base))
    ok = ~(np.isnan(y) | np.isnan(f) | np.isnan(fb))
    y, f, fb = y[ok], f[ok], fb[ok]
    hit = np.mean(np.sign(f) == np.sign(y))
    base = np.mean(np.sign(fb) == np.sign(y))
    flips = np.mean(np.sign(f) != np.sign(fb))
    x = f - f.mean()
    slope = np.dot(x, y - y.mean()) / np.dot(x, x) if np.dot(x, x) > 0 else float("nan")
    return {"hit": hit, "hit_majority": base, "sign_differs_from_M0": flips, "mz_slope": slope}


def by_adjust(p):
    """Benjamini-Yekutieli adjusted q-values."""
    p = np.asarray(p, float)
    m = np.sum(~np.isnan(p))
    out = np.full_like(p, np.nan)
    if m == 0:
        return out
    c = np.sum(1.0 / np.arange(1, m + 1))
    idx = np.where(~np.isnan(p))[0]
    order = idx[np.argsort(p[idx])]
    q = np.empty(m)
    for r, i in enumerate(order, start=1):
        q[r - 1] = p[i] * m * c / r
    q = np.minimum.accumulate(q[::-1])[::-1]
    out[order] = np.minimum(q, 1.0)
    return out
