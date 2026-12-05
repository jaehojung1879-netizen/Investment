"""Horizon-structure statistics for a rebalanced long-only portfolio against a benchmark (Phase C / F).

Pure functions on numpy arrays. Nothing in this module reads a file; the gated runner hands it series.

Why these statistics and not "annualised excess by horizon":
  For a portfolio that is REBALANCED by its vendor every month, the h-month log excess over the benchmark is the sum
  of h monthly log differences d_t. Its annualised mean, (12/h) * E[sum of h d's], equals 12 * E[d] for every h up to
  window edge effects: annualised log excess cannot rise with horizon by construction. What CAN change with h is
  (1) dispersion relative to the i.i.d. benchmark, measured by the variance ratio VR(h) = Var(D_h) / (h Var(d)),
  (2) the share of h-windows the portfolio wins, compared with the Gaussian i.i.d. value Phi(sqrt(h) mu / sigma), which
  rises with h for any positive-mean series without any long-horizon predictability, and
  (3) the annualised SIMPLE excess, which differs from the log one by a variance (Jensen) term.
  The single-stock fixed-hold estimand (buy the first selection and hold it h months) is NOT_ESTIMABLE from portfolio
  returns and is never reported from this module.
"""
from __future__ import annotations

import math

import numpy as np

HORIZONS = (1, 3, 6, 12, 24, 36, 48, 60, 84, 120)
PRIMARY_HORIZONS = (12, 60, 120)


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def window_sums(d: np.ndarray, h: int) -> np.ndarray:
    """All overlapping h-period sums, aligned on the window's first period."""
    if h > len(d):
        return np.empty(0)
    c = np.concatenate([[0.0], np.cumsum(d)])
    return c[h:] - c[:-h]


def window_products(r: np.ndarray, h: int) -> np.ndarray:
    return np.exp(window_sums(np.log1p(r), h))


def nw_lag(n: int) -> int:
    """Newey-West (1994) plug-in bandwidth floor(4 (n/100)^(2/9)); fixed before any outcome."""
    return int(math.floor(4.0 * (n / 100.0) ** (2.0 / 9.0)))


def nw_se_mean(x: np.ndarray, lag: int) -> float:
    """HAC standard error of the sample mean with Bartlett weights."""
    n = len(x)
    if n < 2:
        return float("nan")
    e = x - x.mean()
    s = float(e @ e) / n
    for k in range(1, min(lag, n - 1) + 1):
        s += 2.0 * (1.0 - k / (lag + 1.0)) * float(e[k:] @ e[:-k]) / n
    return math.sqrt(max(s, 0.0) / n)


def variance_ratio(d: np.ndarray, h: int) -> float:
    w = window_sums(d, h)
    v1 = float(np.var(d, ddof=1))
    if len(w) < 2 or v1 <= 0:
        return float("nan")
    return float(np.var(w, ddof=1)) / (h * v1)


def horizon_point(r_leg: np.ndarray, r_bench: np.ndarray, h: int) -> dict:
    """Point statistics for one leg, one benchmark, one horizon. Inputs are simple monthly returns (decimals)."""
    d = np.log1p(r_leg) - np.log1p(r_bench)
    n = len(d)
    D = window_sums(d, h)
    if len(D) == 0:
        return {"h": h, "status": "NOT_ESTIMABLE_SAMPLE_SHORTER_THAN_HORIZON", "months": n}
    mu, sd = float(d.mean()), float(d.std(ddof=1))
    gl = window_products(r_leg, h) ** (12.0 / h)
    gb = window_products(r_bench, h) ** (12.0 / h)
    lag = max(h - 1, nw_lag(n))
    se_D = nw_se_mean(D, lag)
    implied = norm_cdf(math.sqrt(h) * mu / sd) if sd > 0 else float("nan")
    return {
        "h": h, "status": "OK", "months": n, "overlappingWindows": len(D), "nonOverlappingWindows": n // h,
        "annualisedLogExcess": 12.0 / h * float(D.mean()),
        "annualisedLogExcessNwSe": 12.0 / h * se_D, "nwLag": lag,
        "annualisedGeometricExcessMeanOverWindows": float((gl - gb).mean()),
        "winRate": float((D > 0).mean()),
        "iidGaussianImpliedWinRate": implied,
        "winRateMinusImplied": float((D > 0).mean()) - implied,
        "varianceRatio": variance_ratio(d, h),
    }


def stationary_bootstrap_indices(n: int, mean_block: float, rng: np.random.Generator) -> np.ndarray:
    """Politis-Romano (1994) stationary bootstrap index path with geometric block lengths, wrapping circularly."""
    p = 1.0 / mean_block
    idx = np.empty(n, dtype=np.int64)
    idx[0] = rng.integers(n)
    starts = rng.random(n) < p
    jumps = rng.integers(n, size=n)
    for t in range(1, n):
        idx[t] = jumps[t] if starts[t] else (idx[t - 1] + 1) % n
    return idx


def bootstrap_ci(r_leg, r_bench, h, keys, reps, seed, mean_block=None, level=0.95):
    """Percentile intervals of horizon_point statistics under the stationary bootstrap of the PAIRED monthly series."""
    n = len(r_leg)
    b = float(mean_block or max(h, 12))
    rng = np.random.default_rng(seed)
    draws = {k: [] for k in keys}
    for _ in range(reps):
        i = stationary_bootstrap_indices(n, b, rng)
        p = horizon_point(r_leg[i], r_bench[i], h)
        if p["status"] != "OK":
            continue
        for k in keys:
            draws[k].append(p[k])
    a = (1 - level) / 2
    return {k: [float(np.quantile(v, a)), float(np.quantile(v, 1 - a))] if v else None for k, v in draws.items()}


def iid_null_pvalues(r_leg, r_bench, h, reps, seed):
    """Two-sided Monte Carlo p-values for VR(h)-1 and winRate-implied under an i.i.d. null built by permuting the paired
    monthly observations (marginals kept, serial dependence destroyed). +1 correction in both terms."""
    obs = horizon_point(r_leg, r_bench, h)
    if obs["status"] != "OK":
        return {"varianceRatio": None, "winRateMinusImplied": None}
    if h == 1:  # VR(1) = 1 identically; there is nothing to test
        return {"varianceRatio": None, "winRateMinusImplied": _perm_p(r_leg, r_bench, h, reps, seed, obs, ("winRateMinusImplied",))["winRateMinusImplied"]}
    return _perm_p(r_leg, r_bench, h, reps, seed, obs, ("varianceRatio", "winRateMinusImplied"))


def _perm_p(r_leg, r_bench, h, reps, seed, obs, keys):
    rng = np.random.default_rng(seed)
    ext = {k: 0 for k in keys}
    centre = {"varianceRatio": 1.0, "winRateMinusImplied": 0.0}
    for _ in range(reps):
        i = rng.permutation(len(r_leg))
        p = horizon_point(r_leg[i], r_bench[i], h)
        for k in ext:
            ext[k] += abs(p[k] - centre[k]) >= abs(obs[k] - centre[k])
    return {k: (v + 1) / (reps + 1) for k, v in ext.items()}


def p_from_t(t: float) -> float:
    return 2.0 * (1.0 - norm_cdf(abs(t)))


def holm(pvals: dict) -> dict:
    """Holm step-down adjusted p-values. Missing p (None) is treated as 1, never dropped."""
    items = sorted(((1.0 if p is None else p), k) for k, p in pvals.items())
    m, out, run = len(items), {}, 0.0
    for i, (p, k) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = run
    return out


def benjamini_yekutieli(pvals: dict) -> dict:
    """BY step-up adjusted p-values (valid under arbitrary dependence)."""
    items = sorted(((1.0 if p is None else p), k) for k, p in pvals.items())
    m = len(items)
    c = sum(1.0 / i for i in range(1, m + 1))
    out, run = {}, 1.0
    for i in range(m - 1, -1, -1):
        p, k = items[i]
        run = min(run, min(1.0, p * m * c / (i + 1)))
        out[k] = run
    return out


def mde_annualised(tracking_error: float, years: float, alpha: float = 0.05, power: float = 0.80, tails: int = 2) -> float:
    """Minimum detectable annualised mean difference for a series with given annualised tracking error and length,
    assuming i.i.d. monthly differences: (z_{1-alpha/tails} + z_power) * TE / sqrt(years). Outcome-free."""
    za = _z(1 - alpha / tails)
    zb = _z(power)
    return (za + zb) * tracking_error / math.sqrt(years)


def _z(p: float) -> float:
    lo, hi = -10.0, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2
