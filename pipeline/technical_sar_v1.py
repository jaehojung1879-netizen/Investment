"""technical-sar-v1 — Wilder's original Parabolic SAR: signal construction, outcome-free readiness and pre-outcome power.

PREREGISTRATION_ONLY. This module computes NO forward return, NO conditional return and NO strategy NAV on real prices. It contains:

* `wilder_sar`: the original Parabolic SAR (Wilder 1978) with acceleration start 0.02, step 0.02, maximum 0.20, vectorised over columns. The value
  for bar t is computed from bars <= t-1 only (it is the stop level known before bar t trades); a reversal on bar t is decided by bar t's own low
  (long) or high (short) against that level. Everything before the first reversal is WARM-UP and carries no state, because the initial direction is
  an arbitrary convention and the indicator is path dependent until its first reversal.
* `readiness`: signal-only counts on real OHLC (reversals per year, spell lengths, share of sessions in the long state). No price after a signal
  date is read relative to that signal; the counts feed the cost arithmetic and the power analysis.
* `cost_drag`: the deterministic annual cost of a long/cash switch rule given its round trips per year.
* `null_power_time_series` / `null_power_cross_section`: the minimum detectable effect (80% power, two-sided 5%) of the registered primary
  statistics, simulated on SYNTHETIC random-walk OHLC whose SAR states are computed exactly as on real data. iid Gaussian increments understate the
  variance of real returns (volatility clustering, fat tails), so these MDEs are LOWER bounds on the real ones.

Pure: no I/O, no network.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

STUDY = "technical-sar-v1"
AF_START = 0.02
AF_STEP = 0.02
AF_MAX = 0.20
ANNUALISATION = 252
EVENT_HORIZONS = (1, 3, 5, 10, 20, 60)
PRIMARY_HORIZON = 20
LONG, SHORT, WARMUP = 1, -1, 0
FORBIDDEN_OUTPUT_FRAGMENTS = ("forwardReturn", "conditionalReturn", "nav", "cagr", "sharpe", "excess")


# =======================================================================================================================================
# Wilder's Parabolic SAR
# =======================================================================================================================================
def wilder_sar(high, low, af_start=AF_START, af_step=AF_STEP, af_max=AF_MAX):
    """Original Parabolic SAR on (sessions x series) arrays. Returns dict of arrays: `sar` (the stop level in force DURING bar t, known at the
    close of t-1), `state` (+1 long / -1 short / 0 warm-up, the state AFTER bar t), `reversal` (+1 bar t turned the state long, -1 short, 0 none),
    `af`, `ep`.

    Convention (Wilder): initial direction long if bar 1's close-free proxy (high[1] > high[0]) else short; SAR starts at the extreme of bar 0 on the
    opposite side and EP at bar 1's extreme. Long update: SAR_t = SAR_{t-1} + AF (EP - SAR_{t-1}), never above the lows of bars t-1 and t-2. If
    low_t < SAR_t the position reverses on bar t: the new short SAR is the prior EP (applied from bar t+1), EP = low_t, AF = start. Otherwise a new
    high raises EP and AF by one step up to the maximum. Short is symmetric. A missing bar (NaN) stops the series: later bars are left NaN/0 and
    the series is flagged; the caller must not bridge a gap."""
    h = np.asarray(high, dtype=float)
    lo = np.asarray(low, dtype=float)
    if h.ndim == 1:
        h, lo = h[:, None], lo[:, None]
    n, k = h.shape
    if np.any(h + 1e-12 < lo):
        raise ValueError("HIGH_BELOW_LOW")
    sar = np.full((n, k), np.nan)
    state = np.zeros((n, k), dtype=int)
    rev = np.zeros((n, k), dtype=int)
    afa = np.full((n, k), np.nan)
    epa = np.full((n, k), np.nan)
    if n < 3:
        return {"sar": sar, "state": state, "reversal": rev, "af": afa, "ep": epa}
    trend = np.where(h[1] > h[0], LONG, SHORT)
    s = np.where(trend == LONG, np.minimum(lo[0], lo[1]), np.maximum(h[0], h[1]))
    ep = np.where(trend == LONG, h[1], lo[1])
    af = np.full(k, af_start)
    started = np.zeros(k, dtype=bool)          # becomes True at the first reversal: warm-up ends
    alive = np.isfinite(h[0]) & np.isfinite(h[1]) & np.isfinite(lo[0]) & np.isfinite(lo[1])
    for t in range(2, n):
        alive &= np.isfinite(h[t]) & np.isfinite(lo[t])
        cand = s + af * (ep - s)
        cand = np.where(trend == LONG, np.minimum(cand, np.minimum(lo[t - 1], lo[t - 2])),
                        np.maximum(cand, np.maximum(h[t - 1], h[t - 2])))
        sar[t] = np.where(alive, cand, np.nan)
        flip_down = alive & (trend == LONG) & (lo[t] < cand)
        flip_up = alive & (trend == SHORT) & (h[t] > cand)
        flip = flip_down | flip_up
        new_ep_long = (trend == LONG) & (h[t] > ep)
        new_ep_short = (trend == SHORT) & (lo[t] < ep)
        grow = alive & ~flip & (new_ep_long | new_ep_short)
        ep_next = np.where(grow & (trend == LONG), h[t], np.where(grow & (trend == SHORT), lo[t], ep))
        af_next = np.where(grow, np.minimum(af + af_step, af_max), af)
        # reversal: SAR becomes the prior extreme point, EP the bar's extreme on the new side, AF restarts
        s_next = np.where(flip, ep, cand)
        ep_next = np.where(flip_down, lo[t], np.where(flip_up, h[t], ep_next))
        af_next = np.where(flip, af_start, af_next)
        trend = np.where(flip_down, SHORT, np.where(flip_up, LONG, trend))
        started |= flip
        # the first reversal itself is a valid event: it was decided by data, not by the initial convention
        rev[t] = np.where(flip_up, LONG, np.where(flip_down, SHORT, 0))
        state[t] = np.where(alive & started, trend, WARMUP)
        afa[t] = np.where(alive, af_next, np.nan)
        epa[t] = np.where(alive, ep_next, np.nan)
        s, ep, af = np.where(alive, s_next, s), np.where(alive, ep_next, ep), np.where(alive, af_next, af)
    return {"sar": sar, "state": state, "reversal": rev, "af": afa, "ep": epa}


def sar_frame(ohlc):
    """Single-series convenience: DataFrame with sar/state/reversal for an OHLC frame (columns High, Low)."""
    out = wilder_sar(ohlc["High"].to_numpy(), ohlc["Low"].to_numpy())
    return pd.DataFrame({"sar": out["sar"][:, 0], "state": out["state"][:, 0], "reversal": out["reversal"][:, 0]}, index=ohlc.index)


# =======================================================================================================================================
# Outcome-free readiness
# =======================================================================================================================================
def spells(state):
    """Lengths (sessions) of completed long and short spells after warm-up; the last, still-open spell is excluded."""
    s = pd.Series(state)
    s = s[s != WARMUP]
    if s.empty:
        return {LONG: [], SHORT: []}
    block = (s != s.shift()).cumsum()
    runs = s.groupby(block).agg(["first", "size"])
    runs = runs.iloc[:-1]
    return {LONG: runs.loc[runs["first"] == LONG, "size"].tolist(), SHORT: runs.loc[runs["first"] == SHORT, "size"].tolist()}


def readiness(frame):
    """Signal-only description of one instrument's SAR history. Reads High/Low only through `sar_frame`; never a forward price."""
    f = sar_frame(frame)
    live = f[f["state"] != WARMUP]
    sp = spells(f["state"].to_numpy())
    years = live.index.year
    per_year = (live.assign(up=(live["reversal"] == LONG), down=(live["reversal"] == SHORT)).groupby(years)[["up", "down"]].sum()
                .astype(int))
    full_years = per_year.loc[[y for y in per_year.index if (live.index.year == y).sum() >= 240]]
    span_years = len(live) / ANNUALISATION

    def q(x, p):
        return float(np.percentile(x, p)) if len(x) else None
    return {
        "firstSession": str(frame.index[0].date()), "lastSession": str(frame.index[-1].date()), "sessions": int(len(frame)),
        "warmupSessions": int((f["state"] == WARMUP).sum()),
        "upReversals": int((live["reversal"] == LONG).sum()), "downReversals": int((live["reversal"] == SHORT).sum()),
        "roundTripsPerYear": round(float((live["reversal"] == SHORT).sum()) / span_years, 2),
        "reversalsPerFullYear": {"median": float(np.median(full_years.sum(axis=1))) if len(full_years) else None,
                                 "min": int(full_years.sum(axis=1).min()) if len(full_years) else None,
                                 "max": int(full_years.sum(axis=1).max()) if len(full_years) else None},
        "longShareOfSessions": round(float((live["state"] == LONG).mean()), 4),
        "longSpellSessions": {"median": q(sp[LONG], 50), "p25": q(sp[LONG], 25), "p75": q(sp[LONG], 75), "count": len(sp[LONG])},
        "shortSpellSessions": {"median": q(sp[SHORT], 50), "p25": q(sp[SHORT], 25), "p75": q(sp[SHORT], 75), "count": len(sp[SHORT])},
        "shortSpellsOfAtMost5Sessions": round(float(np.mean(np.array(sp[SHORT]) <= 5)), 4) if sp[SHORT] else None,
        "eventsByYear": {str(y): {"up": int(r["up"]), "down": int(r["down"])} for y, r in per_year.iterrows()},
    }


def cost_drag(round_trips_per_year, buy_cost, sell_cost, stress=1.0):
    """Annual cost (fraction of NAV) of switching fully in and out `round_trips_per_year` times at one-way costs `buy_cost`/`sell_cost`."""
    return float(round_trips_per_year * (buy_cost + sell_cost) * stress)


# =======================================================================================================================================
# Pre-outcome power on synthetic random walks
# =======================================================================================================================================
def synthetic_ohlc(rng, sessions, series, annual_vol, substeps=8, market_share=None):
    """Random-walk OHLC (no drift, no dependence). Each session is `substeps` Gaussian increments; High/Low are the extremes of the intraday path
    including the open. With `market_share` = rho, increments are rho * common + sqrt(1-rho^2) * idiosyncratic (one-factor cross-section)."""
    sd = annual_vol / math.sqrt(ANNUALISATION * substeps)
    z = rng.standard_normal((sessions, substeps, series))
    if market_share is not None:
        common = rng.standard_normal((sessions, substeps, 1))
        z = market_share * common + math.sqrt(1.0 - market_share ** 2) * z
    inc = sd * z
    path = np.cumsum(inc.reshape(sessions * substeps, series), axis=0).reshape(sessions, substeps, series)
    opens = np.vstack([np.zeros((1, series)), path[:-1, -1, :]])
    close = path[:, -1, :]
    high = np.maximum(path.max(axis=1), opens)
    low = np.minimum(path.min(axis=1), opens)
    return np.exp(opens), np.exp(high), np.exp(low), np.exp(close)


def state_spread_statistic(close, state, lag=2):
    """Annualised mean daily log return in sessions held LONG minus sessions held SHORT/flat, the state decided at close t and the position earning
    from close t+1 (signal at close, execution at the next close: the return of session t+2 is the first one earned). Linear in returns."""
    r = np.diff(np.log(close), axis=0)                    # r[i] = return of session i+1
    held = state[:-lag]                                   # state decided at close t ...
    earned = r[lag - 1:]                                  # ... earns r of session t+lag
    m = min(len(held), len(earned))
    held, earned = held[:m], earned[:m]
    out = []
    for j in range(close.shape[1]):
        a, b = earned[held[:, j] == LONG, j], earned[held[:, j] == SHORT, j]
        out.append((a.mean() - b.mean()) * ANNUALISATION if len(a) and len(b) else np.nan)
    return np.array(out)


def null_power_time_series(sessions, annual_vol, sims=400, seed=20261209):
    """MDE (80% power, two-sided 5%) of the single-instrument state-spread statistic: 2.80 x its null standard deviation."""
    rng = np.random.default_rng(seed)
    vals = []
    batch = 50
    for _ in range(sims // batch):
        _, h, lo, c = synthetic_ohlc(rng, sessions, batch, annual_vol)
        st = wilder_sar(h, lo)["state"]
        vals.extend(state_spread_statistic(c, st).tolist())
    v = np.array(vals)
    v = v[np.isfinite(v)]
    sd = float(v.std(ddof=1))
    return {"sessions": sessions, "annualVol": annual_vol, "sims": int(len(v)), "nullMean": round(float(v.mean()), 5),
            "nullSd": round(sd, 5), "mde80": round(2.80 * sd, 5)}


def cross_section_statistic(close, state, horizon=PRIMARY_HORIZON, stride=5, lag=1):
    """Date-equal-weighted mean of (mean forward `horizon`-session log excess return over the equal-weight universe of names in the LONG state
    minus that of names in the SHORT state), decided at close t, measured from close t+lag. Annualised by 252/horizon."""
    lc = np.log(close)
    vals = []
    for t in range(2, close.shape[0] - horizon - lag, stride):
        fwd = lc[t + lag + horizon] - lc[t + lag]
        ex = fwd - fwd.mean()
        s = state[t]
        a, b = ex[s == LONG], ex[s == SHORT]
        if len(a) >= 5 and len(b) >= 5:
            vals.append(a.mean() - b.mean())
    return float(np.mean(vals) * ANNUALISATION / horizon) if vals else float("nan")


def null_power_cross_section(names, sessions, annual_vol, market_share, sims=60, seed=20261210):
    """MDE of the cross-sectional state-spread statistic on a one-factor random walk (no momentum, no reversal)."""
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(sims):
        _, h, lo, c = synthetic_ohlc(rng, sessions, names, annual_vol, market_share=market_share)
        st = wilder_sar(h, lo)["state"]
        vals.append(cross_section_statistic(c, st))
    v = np.array(vals)
    v = v[np.isfinite(v)]
    sd = float(v.std(ddof=1))
    return {"names": names, "sessions": sessions, "annualVol": annual_vol, "marketShare": market_share, "sims": int(len(v)),
            "nullMean": round(float(v.mean()), 5), "nullSd": round(sd, 5), "mde80": round(2.80 * sd, 5)}


def assert_outcome_free(obj, path=""):
    """Refuse any output key that names a forward/conditional return or a strategy performance figure."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if any(f.lower() in str(key).lower() for f in FORBIDDEN_OUTPUT_FRAGMENTS):
                raise ValueError("OUTCOME_KEY_IN_READINESS_OUTPUT: " + path + "/" + str(key))
            assert_outcome_free(value, path + "/" + str(key))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            assert_outcome_free(value, f"{path}[{i}]")
    return obj
