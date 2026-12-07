"""kr-investable-alpha-construction-v1 -- daily self-financing portfolio ledger and metrics.

A decision dated d (a signal close) is executed at the close of the next KR session. Between executions the book drifts with the
replay-v16 Close. A name with zero volume on an execution session cannot be traded and keeps its drifted weight; the rest of the
target is scaled into the remaining capital. A name whose price series ends before the panel end is converted at its last priced
close: to cash at that close (TERMINAL_AT_LAST_PRICE) or to nothing (TERMINAL_TOTAL_LOSS). Costs: buy 5.5bp, sell 5.5bp plus the
dated KR sell tax. Cash earns zero.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

BUY_BPS = 5.5
SELL_BPS = 5.5
SELL_TAX = [("1900-01-01", 30.0), ("2019-06-03", 25.0), ("2021-01-01", 23.0), ("2023-01-01", 20.0), ("2024-01-01", 18.0),
            ("2025-01-01", 15.0), ("2026-01-01", 20.0)]
BOUNDS = ("TERMINAL_AT_LAST_PRICE", "TERMINAL_TOTAL_LOSS")


def sell_tax_bps(day):
    out = SELL_TAX[0][1]
    for eff, bps in SELL_TAX:
        if str(day)[:10] >= eff:
            out = bps
    return out


class Panel:
    """Sessions x tickers close/volume arrays plus each ticker's terminal session (or None)."""

    def __init__(self, prices, sessions, panel_end):
        self.sessions = pd.DatetimeIndex(sessions)
        self.tickers = sorted(prices)
        self.col = {t: i for i, t in enumerate(self.tickers)}
        n, m = len(self.sessions), len(self.tickers)
        self.close = np.full((n, m), np.nan)
        self.volume = np.full((n, m), np.nan)
        self.terminal = np.full(m, -1)
        end = pd.Timestamp(panel_end)
        for t, f in prices.items():
            j = self.col[t]
            f = f[~f.index.duplicated()]
            c = f["Close"].reindex(self.sessions)
            self.close[:, j] = c.to_numpy(float)
            if "Volume" in f:
                self.volume[:, j] = f["Volume"].reindex(self.sessions).to_numpy(float)
            last = f.index.max()
            if last < end and last >= self.sessions[0]:
                self.terminal[j] = int(self.sessions.searchsorted(last))
        # carry a mid-series gap forward (none observed 2018+ by the sealed model-free scan); never past a terminal session
        filled = pd.DataFrame(self.close).ffill().to_numpy()
        for j in range(m):
            if self.terminal[j] >= 0:
                filled[self.terminal[j] + 1:, j] = np.nan
        self.close = filled
        with np.errstate(invalid="ignore", divide="ignore"):
            self.ret = np.vstack([np.zeros(m), self.close[1:] / self.close[:-1] - 1.0])
        self.ret[~np.isfinite(self.ret)] = 0.0

    def tradable(self, i, j):
        v = self.volume[i, j]
        return np.isfinite(self.close[i, j]) and (not np.isfinite(v) or v > 0)


def simulate(panel, decisions, start, end, bound="TERMINAL_AT_LAST_PRICE", cost_mult=1.0):
    """decisions: ordered list of (decision_date, {ticker: weight}) with weights summing to <= 1.
    Returns dict(nav=Series, gross=Series, cost=Series, turnover=Series, replaced=int count)."""
    s = panel.sessions
    i0, i1 = s.searchsorted(pd.Timestamp(start)), s.searchsorted(pd.Timestamp(end), side="right") - 1
    exec_at = {}
    for d, w in decisions:
        k = s.searchsorted(pd.Timestamp(d), side="right")
        if i0 <= k <= i1:
            exec_at[k] = w
    m = len(panel.tickers)
    pos = np.zeros(m)          # value held per ticker (NAV units)
    cash = 1.0
    nav, gross_nav, costs, turns = [], [], [], []
    replaced = 0
    gross_cum = 1.0
    held_prev = set()
    for i in range(i0, i1 + 1):
        if i > i0:
            before = pos.sum() + cash
            pos = pos * (1.0 + panel.ret[i])
            after = pos.sum() + cash
            gross_cum *= after / before if before > 0 else 1.0
        # terminal conversion at the last priced close
        for j in np.nonzero((panel.terminal == i) & (pos != 0))[0]:
            if bound == "TERMINAL_AT_LAST_PRICE":
                cash += pos[j]
            pos[j] = 0.0
        cost = 0.0
        turn = 0.0
        if i in exec_at:
            total = pos.sum() + cash
            target = exec_at[i]
            cur_w = pos / total if total > 0 else pos * 0
            tw = np.zeros(m)
            for t, w in target.items():
                tw[panel.col[t]] = w
            frozen = np.array([not panel.tradable(i, j) for j in range(m)]) & ((cur_w > 0) | (tw > 0))
            tw[frozen] = cur_w[frozen]
            free_target = tw[~frozen].sum()
            free_cap = 1.0 - cur_w[frozen].sum()
            want = min(free_target, max(free_cap, 0.0))
            if free_target > 0:
                tw[~frozen] *= want / free_target
            d = tw - cur_w
            buys, sells = d[d > 0].sum(), -d[d < 0].sum()
            cost = cost_mult * (buys * BUY_BPS + sells * (SELL_BPS + sell_tax_bps(s[i].date()))) / 1e4
            turn = (buys + sells) / 2.0
            new_total = total * (1.0 - cost)
            pos = tw * new_total
            cash = new_total - pos.sum()
            held = {j for j in np.nonzero(pos > 0)[0]}
            replaced += len(held - held_prev) if held_prev else 0
            held_prev = held
        nav.append(pos.sum() + cash)
        gross_nav.append(gross_cum)
        costs.append(cost)
        turns.append(turn)
    idx = s[i0:i1 + 1]
    return {"nav": pd.Series(nav, idx), "gross": pd.Series(gross_nav, idx), "cost": pd.Series(costs, idx),
            "turnover": pd.Series(turns, idx), "replaced": replaced}


# ------------------------------------------------------------------ metrics
def _ann(x, days):
    return (x ** (252.0 / days) - 1.0) if days > 0 and x > 0 else np.nan


def max_dd(nav):
    return float((nav / nav.cummax() - 1.0).min())


def metrics(nav, bench, ref=None, gross=None, turnover=None, replaced=None, cost=None):
    """nav, bench (and ref): daily wealth series on the same index, starting at the first session."""
    nav = nav / nav.iloc[0]
    bench = bench.reindex(nav.index).ffill() / bench.reindex(nav.index).ffill().iloc[0]
    days = len(nav) - 1
    years = days / 252.0
    r, rb = nav.pct_change().dropna(), bench.pct_change().dropna()
    ex = np.log1p(r) - np.log1p(rb)
    cagr, cagr_b = _ann(nav.iloc[-1], days), _ann(bench.iloc[-1], days)
    me, mb = nav.resample("ME").last(), bench.resample("ME").last()
    mex = np.log(me / me.shift(1)) - np.log(mb / mb.shift(1))
    mex = mex.dropna()
    roll = {}
    for h in (6, 12):
        rr = mex.rolling(h).sum().dropna()
        roll[h] = {"beatRate": float((rr > 0).mean()) if len(rr) else None, "meanWin": float(np.expm1(rr[rr > 0]).mean()) if (rr > 0).any() else None,
                   "meanLoss": float(np.expm1(rr[rr <= 0]).mean()) if (rr <= 0).any() else None, "worst": float(np.expm1(rr.min())) if len(rr) else None}
    rel = np.exp(ex.cumsum())
    under = rel < rel.cummax()
    longest, run = 0, 0
    for u in under.to_numpy():
        run = run + 1 if u else 0
        longest = max(longest, run)
    down = r[r < 0]
    out = {
        "years": round(years, 2), "cagr": cagr, "benchCagr": cagr_b, "excessCagr": cagr - cagr_b,
        "wealth": float(nav.iloc[-1]), "benchWealth": float(bench.iloc[-1]), "mdd": max_dd(nav), "benchMdd": max_dd(bench),
        "sharpe": float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else None,
        "sortino": float(r.mean() / np.sqrt((down ** 2).sum() / len(r)) * np.sqrt(252)) if len(down) else None,
        "trackingError": float(ex.std() * np.sqrt(252)), "ir": float(ex.mean() / ex.std() * np.sqrt(252)) if ex.std() > 0 else None,
        "relMdd": max_dd(rel), "longestRelUnderwaterYears": round(longest / 252.0, 2),
        "rolling6m": roll[6], "rolling12m": roll[12],
    }
    if ref is not None:
        rf = ref.reindex(nav.index).ffill()
        rf = rf / rf.iloc[0]
        out["excessCagrVsRef"] = cagr - _ann(rf.iloc[-1], days)
        exr = np.log1p(r) - np.log1p(rf.pct_change().dropna())
        out["irVsRef"] = float(exr.mean() / exr.std() * np.sqrt(252)) if exr.std() > 0 else None
        out["teVsRef"] = float(exr.std() * np.sqrt(252))
    if gross is not None:
        out["grossCagr"] = _ann(float(gross.iloc[-1] / gross.iloc[0]), days)
    if turnover is not None:
        out["annualTurnover"] = float(turnover.sum() / years)
    if cost is not None:
        out["annualCostDrag"] = float(cost.sum() / years)
    if replaced is not None:
        out["namesReplacedPerYear"] = replaced / years
    return out


def block_bootstrap_excess(nav, bench, block=12, n=2000, seed=7):
    """95% interval of annualized mean monthly log excess by a 12-month moving-block bootstrap."""
    me, mb = nav.resample("ME").last(), bench.reindex(nav.index).ffill().resample("ME").last()
    x = (np.log(me / me.shift(1)) - np.log(mb / mb.shift(1))).dropna().to_numpy()
    if len(x) < 2 * block:
        return None
    rng = np.random.default_rng(seed)
    k = int(np.ceil(len(x) / block))
    starts = np.arange(len(x) - block + 1)
    means = []
    for _ in range(n):
        idx = np.concatenate([np.arange(b, b + block) for b in rng.choice(starts, k)])[:len(x)]
        means.append(x[idx].mean() * 12)
    return [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)), float(x.mean() * 12)]
