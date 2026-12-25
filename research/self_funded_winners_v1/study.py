"""Stage 3: the fixed rules of protocol.json applied once to the stored panel. No parameter is searched here.

`python3 study.py` rebuilds every result file from the cached panel, signals and benchmark files.
"""
from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
import pandas as pd

from panel import QE, Panel

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("SFW_CACHE", HERE / "cache"))
COST, HOLD, LAGS = 0.0025, 4, 4
SPLIT_YEAR = pd.Timestamp("2012-12-31")


# ---------------------------------------------------------------- statistics
def newey_west(x, lags: int = LAGS) -> dict:
    x = np.asarray([v for v in x if v is not None and not np.isnan(v)], float)
    n = len(x)
    if n < 8:
        return {"n": n, "annual": None, "se": None, "t": None, "low": None, "high": None, "trackingErrorAnnual": None}
    e = x - x.mean()
    v = e @ e / n
    for k in range(1, min(lags, n - 1) + 1):
        v += 2 * (1 - k / (lags + 1)) * (e[k:] @ e[:-k]) / n
    se = math.sqrt(max(v, 0) / n)
    mean = x.mean()
    return {"n": n, "annual": 4 * mean, "se": 4 * se, "t": mean / se if se else None, "low": 4 * (mean - 1.959964 * se),
            "high": 4 * (mean + 1.959964 * se), "trackingErrorAnnual": float(x.std(ddof=1) * 2)}


def cagr(r: pd.Series) -> float | None:
    r = r.dropna()
    return None if r.empty else float((1 + r).prod() ** (4 / len(r)) - 1)


def drawdown(r: pd.Series) -> float:
    w = np.concatenate([[1.0], (1 + r.dropna()).cumprod()])
    return float((w / np.maximum.accumulate(w) - 1).min())


# ---------------------------------------------------------------- cohorts
def buy_and_hold(panel: Panel, names: list[str], start: pd.Timestamp, periods: int = HOLD, unknown: float = -0.30,
                 weights: list[float] | None = None, cost: float = COST) -> tuple[pd.Series, dict]:
    """Quarterly net returns of one cohort bought at `start` and sold after `periods` quarters, and each name's contribution.

    A name that ends pays its termination value, which is then spread over the remaining names in proportion to value.
    """
    available = [q for q in panel.quarters if q > start][:periods]
    if not names or not available:
        return pd.Series(dtype=float), {}
    w = np.asarray(weights if weights is not None else [1.0] * len(names), float)
    w = w / w.sum() * (1 - cost)
    paths = {c: panel.path(c, start, periods, unknown) for c in names}
    value = dict(zip(names, w))
    worth = {c: 1.0 for c in names}
    dead: set = set()
    total, out, gain = 1.0, {}, dict.fromkeys(names, 0.0)
    for i, q in enumerate(available):
        cash = 0.0
        for c in names:
            if c in dead:
                continue
            step = paths[c][i]
            grown = value[c] * (step[2] / worth[c] if worth[c] > 0 else 0.0)
            gain[c] += (grown - value[c]) / total
            value[c], worth[c] = grown, step[2]
            if step[1].startswith("END"):
                cash += grown
                value[c] = 0.0
                dead.add(c)
        alive = sum(value[c] for c in names if c not in dead)
        if cash and alive > 0:
            for c in names:
                if c not in dead:
                    value[c] *= 1 + cash / alive
            cash = 0.0
        new = sum(value.values()) + cash
        if i == periods - 1:
            new *= 1 - cost
        out[q] = new / total - 1
        total = new
        if cash and alive <= 0:  # every name ended: the proceeds stay in cash to the end of the cohort
            for later in available[i + 1:]:
                out[later] = 0.0
            break
    return pd.Series(out), gain


def overlay(cohorts: dict[pd.Timestamp, pd.Series], quarters: list[pd.Timestamp]) -> pd.Series:
    """Equal mix of the cohorts that are live in each quarter."""
    out = {}
    for q in quarters:
        live = [r[q] for r in cohorts.values() if q in r.index]
        if live:
            out[q] = float(np.mean(live))
    return pd.Series(out, dtype=float)


def label(members: pd.DataFrame, column: str = "xfin") -> pd.Series:
    known = members[column].dropna()
    if known.empty:
        return pd.Series("UNCLASSIFIED", index=members.index)
    cut = float(known.median())
    return members[column].map(lambda v: "UNCLASSIFIED" if v is None or pd.isna(v) else "SELF" if v <= cut else "EXTERNAL")


def groups(members: pd.DataFrame) -> dict[str, list[str]]:
    acc = members["accel"].dropna()
    fast = members["accel"] >= acc.median() if len(acc) else pd.Series(False, index=members.index)
    fast = fast & members["accel"].notna()
    self_ = members["group"] == "SELF"
    return {"A": list(members["cusip"]), "B": list(members.loc[self_, "cusip"]), "C": list(members.loc[fast, "cusip"]),
            "D": list(members.loc[self_ & fast, "cusip"]), "EXTERNAL": list(members.loc[members["group"] == "EXTERNAL", "cusip"]),
            "UNCLASSIFIED": list(members.loc[members["group"] == "UNCLASSIFIED", "cusip"])}


def run(panel: Panel, members: pd.DataFrame, names: tuple[str, ...] = ("A", "B", "C", "D", "EXTERNAL", "UNCLASSIFIED"), periods: int = HOLD,
        unknown: float = -0.30, delay: int = 0, value_weight: bool = False, drop: frozenset = frozenset(), cost: float = COST):
    """Overlapping-cohort return series per group, plus each security's summed contribution."""
    cohorts: dict = {g: {} for g in names}
    contribution: dict = {g: {} for g in names}
    for t, m in members.groupby("formation"):
        picks = groups(m)
        size = dict(zip(m["cusip"], m["value"]))
        for g in names:
            start, chosen = t, [c for c in picks[g] if c not in drop]
            if delay:
                start = t + delay * QE
                moved = [carry(panel, c, t, delay) for c in chosen]
                size |= {b: size[a] for a, b in zip(chosen, moved) if b}
                chosen = list(dict.fromkeys(c for c in moved if c))
            if start not in panel.price:
                continue
            w = [size[c] for c in chosen] if value_weight else None
            r, gain = buy_and_hold(panel, chosen, start, periods, unknown, w, cost)
            if len(r):
                cohorts[g][t] = r
                for c, v in gain.items():
                    contribution[g][c] = contribution[g].get(c, 0.0) + v / periods
    return {g: overlay(cohorts[g], panel.quarters) for g in names}, contribution


def carry(panel: Panel, cusip: str, t: pd.Timestamp, delay: int) -> str | None:
    """The security to buy `delay` quarters later, or None when it can no longer be bought."""
    q = t
    for _ in range(delay):
        q = q + QE
        if (cusip, q) in panel.link:
            cusip = panel.link[cusip, q][0]
    return cusip if q in panel.price and cusip in panel.price[q] else None


# ---------------------------------------------------------------- benchmark
def distributions(path: Path) -> pd.Series:
    d = pd.read_csv(path)
    d["exDate"] = pd.to_datetime(d["exDate"])
    return d.set_index("exDate")["amount"].astype(float)


def fund_returns(panel: Panel, cusips: tuple[str, ...], paid: pd.Series, first: pd.Timestamp | None = None) -> pd.Series:
    """13F price change of a fund plus the distributions that went ex in the quarter, over the opening price."""
    out = {}
    for a, b in zip(panel.quarters, panel.quarters[1:]):
        p0 = next((panel.price[a][c] for c in cusips if c in panel.price[a]), None)
        p1 = next((panel.price[b][c] for c in cusips if c in panel.price[b]), None)
        if p0 is None or p1 is None or (first is not None and a < first):
            continue
        k = next((panel.split[c, b] for c in cusips if (c, b) in panel.split), 1.0)
        out[b] = p1 * k / p0 - 1 + float(paid[(paid.index > a) & (paid.index <= b)].sum()) / p0
    return pd.Series(out)


# ---------------------------------------------------------------- leaders
def leader3(panel: Panel, cost: float = COST) -> tuple[pd.Series, dict]:
    out, picks, held, total = {}, {}, {}, 1.0
    for t in panel.quarters[4:-1]:
        top = panel.winners(t, financials=True, count=30, share=1.0).sort_values(["momentum", "cusip"], ascending=[False, True]).head(3)
        chosen = list(top["cusip"])
        target = {c: total / 3 for c in chosen}
        traded = sum(abs(target.get(c, 0.0) - held.get(c, 0.0)) for c in {*target, *held})
        invested = total - cost * traded
        value = {}
        for c in chosen:
            name, status, worth = panel.path(c, t, 1)[0]
            value[name] = value.get(name, 0.0) + invested / 3 * worth
        new = sum(value.values())
        out[t + QE] = new / total - 1
        picks[t] = chosen
        held, total = value, new
    return pd.Series(out), picks


def recovery(r: pd.Series) -> dict:
    """Quarters from the worst peak until the peak value is regained (None: not regained in the sample)."""
    w = pd.concat([pd.Series([1.0]), (1 + r).cumprod()])
    peak = w.cummax()
    low = int((w / peak - 1).to_numpy().argmin())
    top = int(w.to_numpy()[: low + 1].argmax())
    after = [i for i in range(low, len(w)) if w.iloc[i] >= w.iloc[top]]
    under = 0
    run_ = 0
    for x in (w < 1).to_numpy():
        run_ = run_ + 1 if x else 0
        under = max(under, run_)
    return {"peakToRecoveryQuarters": after[0] - top if after else None, "longestBelowInitialCapitalQuarters": under}


# ---------------------------------------------------------------- decomposition (selection_value.decompose_edge principle)
def decompose(book: pd.Series, benchmark: pd.Series) -> dict:
    """Annual geometric gap = arithmetic gap + difference in compounding (volatility) drag."""
    j = pd.concat([book, benchmark], axis=1).dropna()
    b, m = j.iloc[:, 0], j.iloc[:, 1]
    geometric = 4 * (np.log1p(b).mean() - np.log1p(m).mean())
    arithmetic = 4 * (b.mean() - m.mean())
    return {"geometricLog": float(geometric), "arithmetic": float(arithmetic), "compounding": float(geometric - arithmetic),
            "volatilityRatio": float(b.std(ddof=1) / m.std(ddof=1))}


def detectable(tracking_error: float, years: float) -> float:
    """Annual edge found with 80% probability by a two-sided 5% test."""
    return (1.959964 + 0.841621) * tracking_error / math.sqrt(years)


def decide(x: dict) -> tuple[str, dict]:
    c = {"1": x["selfMinusExternal"]["annual"] >= 0.03 and x["selfMinusExternal"]["t"] >= 2.0,
         "2": x["selfMinusSpy"]["annual"] >= 0.02 and x["selfMinusSpy"]["t"] >= 1.65,
         "3": x["selfMinusAll"]["annual"] > 0,
         "4": all(x["periods"][p][k] > 0 for p in ("first", "second") for k in ("selfMinusExternal", "selfMinusSpy")),
         "5": x["withoutTop10MinusSpy"] > 0,
         "6": x["delayedMinusSpy"] > 0,
         "7": all(v > 0 for v in x["unknownSensitivity"].values()),
         "8": x["broadSplit"] > 0}
    c = {k: bool(v) for k, v in c.items()}
    if all(c.values()):
        return "ADOPT_CANDIDATE", c
    if x["selfMinusExternal"]["high"] < 0.03:
        return "REJECT", c
    return "INCONCLUSIVE", c
