"""Investor-facing economics of one LONG-ONLY, UNLEVERED leg against its benchmark. Pure functions on monthly simple
returns (decimals). Called only by the gated runners; nothing here reads a file.

Every number is GROSS of trading costs and taxes (the vendor reports none). Cost sensitivity deducts an assumed annual
drag because no turnover is observed; the break-even cost is the drag that sets the CAGR difference to zero.
Long-short factors and levered portfolios are never passed to this module and never mixed with its output.
"""
from __future__ import annotations

import math

import numpy as np

import horizon_stats as hs

PORTFOLIO_TYPE = "LONG_ONLY_UNLEVERED_SORT_LEG"
WORST_WINDOWS_MONTHS = (36, 60, 120)
COST_GRID_ANNUAL = (0.0, 0.0025, 0.005, 0.01, 0.02)


def cagr(r: np.ndarray) -> float:
    return float(np.exp(np.log1p(r).sum() * 12.0 / len(r)) - 1.0)


def drawdown(r: np.ndarray) -> dict:
    """Maximum drawdown of the compounded path, and the longest spell (months) below a previous peak."""
    w = np.exp(np.cumsum(np.log1p(r)))
    peak = np.maximum.accumulate(np.concatenate([[1.0], w]))[1:]
    dd = w / peak - 1.0
    longest, run = 0, 0
    for x in dd:
        run = run + 1 if x < 0 else 0
        longest = max(longest, run)
    return {"maxDrawdown": float(dd.min()), "longestMonthsBelowPeak": int(longest), "endsBelowPeak": bool(dd[-1] < 0)}


def sharpe(r: np.ndarray, rf: np.ndarray) -> float:
    x = r - rf
    sd = x.std(ddof=1)
    return float(x.mean() / sd * math.sqrt(12)) if sd > 0 else float("nan")


def capm(r: np.ndarray, rm: np.ndarray, rf: np.ndarray) -> dict:
    """OLS of leg excess on market excess; alpha annualised x12 with a Newey-West t."""
    y, x = r - rf, rm - rf
    X = np.column_stack([np.ones_like(x), x])
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    n, lag = len(y), hs.nw_lag(len(y))
    XtX_inv = np.linalg.inv(X.T @ X)
    S = (X * e[:, None]).T @ (X * e[:, None])
    for k in range(1, lag + 1):
        G = (X[k:] * e[k:, None]).T @ (X[:-k] * e[:-k, None])
        S += (1 - k / (lag + 1)) * (G + G.T)
    V = XtX_inv @ S @ XtX_inv
    se_a = math.sqrt(V[0, 0])
    resid_sd = float(e.std(ddof=2) * math.sqrt(12))
    return {"beta": float(b[1]), "alphaAnnual": float(b[0] * 12), "alphaNwT": float(b[0] / se_a) if se_a > 0 else None,
            "residualVolAnnual": resid_sd, "appraisalRatio": float(b[0] * 12 / resid_sd) if resid_sd > 0 else None,
            "nwLag": lag, "months": n}


def worst_windows(r: np.ndarray, rm: np.ndarray, months: int) -> dict:
    if len(r) < months:
        return {"status": "NOT_ESTIMABLE_SAMPLE_SHORTER_THAN_WINDOW", "months": months}
    leg = hs.window_products(r, months) ** (12.0 / months) - 1
    mkt = hs.window_products(rm, months) ** (12.0 / months) - 1
    ex = leg - mkt
    return {"status": "OK", "months": months, "windows": int(len(ex)),
            "worstLegAnnualised": float(leg.min()), "worstExcessAnnualised": float(ex.min()),
            "medianExcessAnnualised": float(np.median(ex)), "shareWindowsExcessNegative": float((ex < 0).mean()),
            "note": "overlapping windows; extremes of overlapping windows are not independent observations"}


def break_even_cost(r: np.ndarray, rm: np.ndarray) -> float | None:
    """Annual cost drag that makes the leg's CAGR equal the market's (None if the leg already trails at zero cost)."""
    target = cagr(rm)
    if cagr(r) <= target:
        return None
    lo, hi = 0.0, 0.5
    for _ in range(80):
        mid = (lo + hi) / 2
        if cagr(r - mid / 12) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def leg_economics(r: np.ndarray, rm: np.ndarray, rf: np.ndarray) -> dict:
    a = r - rm
    te = float(a.std(ddof=1) * math.sqrt(12))
    rel = np.log1p(r) - np.log1p(rm)
    return {
        "portfolioType": PORTFOLIO_TYPE, "costBasis": "GROSS_OF_COSTS_AND_TAXES", "months": len(r),
        "cagrLeg": cagr(r), "cagrMarket": cagr(rm), "cagrDifference": cagr(r) - cagr(rm),
        "volatilityLeg": float(r.std(ddof=1) * math.sqrt(12)), "volatilityMarket": float(rm.std(ddof=1) * math.sqrt(12)),
        "sharpeLeg": sharpe(r, rf), "sharpeMarket": sharpe(rm, rf),
        "trackingError": te, "informationRatio": float(a.mean() * 12 / te) if te > 0 else None,
        "drawdownLeg": drawdown(r), "drawdownMarket": drawdown(rm),
        "relativeToMarket": {**drawdown(np.expm1(rel)), "meaning": "path of leg wealth / market wealth: depth and longest spell of underperformance"},
        "capm": capm(r, rm, rf),
        "worstHoldingWindows": {f"{m // 12}y": worst_windows(r, rm, m) for m in WORST_WINDOWS_MONTHS},
        "costSensitivity": {"assumption": "annual drag deducted monthly; turnover is not observed in vendor data",
                            "cagrDifferenceAfterAnnualCost": {f"{c:.4f}": cagr(r - c / 12) - cagr(rm) for c in COST_GRID_ANNUAL},
                            "breakEvenAnnualCost": break_even_cost(r, rm)},
    }
