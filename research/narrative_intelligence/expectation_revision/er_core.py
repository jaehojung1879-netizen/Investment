"""ER-G1 core: same-target SPF RGDP revisions, exact decomposition and inference helpers.

Pure functions only. No file, network, realization or market access. The frozen
protocol is ``protocol_er_g1.json`` in this directory; every constant below is
copied from it and ``check_protocol_constants`` fails if they drift apart.
"""
from __future__ import annotations

from fractions import Fraction
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PROTOCOL = HERE / "protocol_er_g1.json"

UNCHANGED_PP = 0.05
EXACT_ZERO_PP = 1e-9
LARGE_PP = 1.0
TARGET_START = 1993 * 4  # 1993Q1
TARGET_STOP = 2026 * 4 + 2  # exclusive; last target 2026Q2
MIN_MATCHED = 20
MIN_MATCH_SHARE = 0.5
TERMS = ("revision", "itemNew", "itemDrop", "entry", "exit")
COMPOSITION_TERMS = ("itemNew", "itemDrop", "entry", "exit")
SHUTDOWN = ("1996Q3", "1996Q4", "2014Q2", "2014Q3", "2019Q3", "2019Q4", "2026Q2")
COVID = ("2020Q3", "2020Q4", "2021Q1", "2021Q2")


def label(q: int) -> str:
    year, offset = divmod(q, 4)
    return f"{year}Q{offset + 1}"


def qindex(year: int, quarter: int) -> int:
    return int(year) * 4 + int(quarter) - 1


def check_protocol_constants(protocol: dict) -> None:
    d = protocol["definitions"]
    s = protocol["sample"]
    ok = (
        d["unchangedBandPp"] == UNCHANGED_PP
        and d["exactZeroTolerancePp"] == EXACT_ZERO_PP
        and d["largeRevisionPp"] == LARGE_PP
        and s["targets"] == [label(TARGET_START), label(TARGET_STOP - 1)]
        and s["targetCount"] == TARGET_STOP - TARGET_START
        and s["earlyColumns"] == {"target": "RGDP5", "preceding": "RGDP4"}
        and s["lateColumns"] == {"target": "RGDP4", "preceding": "RGDP3"}
        and tuple(protocol["sensitivities"]["S1_shutdown"]["excludeTargets"]) == SHUTDOWN
        and tuple(protocol["sensitivities"]["S2_covidWindows"]["excludeTargets"]) == COVID
        and tuple(d["decomposition"]["terms"]) == TERMS
    )
    if not ok:
        raise ValueError("PROTOCOL_CONSTANT_DRIFT")


def load_protocol() -> dict:
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    check_protocol_constants(protocol)
    return protocol


def positive(x) -> bool:
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def growth(target, preceding):
    """Annualized quarter-over-quarter growth in percent from two levels of one vintage."""
    if not (positive(target) and positive(preceding)):
        return None
    return 100.0 * ((float(target) / float(preceding)) ** 4 - 1.0)


def build_vintages(rows):
    """rows: iterable of (year, quarter, id, rgdp3, rgdp4, rgdp5).

    Returns {vintage: {"roster": set, "early": {id: g}, "late": {id: g}}} where
    ``early`` is the RGDP5/RGDP4 growth (a T-3 vintage's view of T) and ``late``
    is the RGDP4/RGDP3 growth (a T-2 vintage's view of T).
    """
    out = {}
    for year, quarter, ident, r3, r4, r5 in rows:
        if year is None:
            continue
        v = qindex(year, quarter)
        slot = out.setdefault(v, {"roster": set(), "early": {}, "late": {}})
        ident = int(ident)
        if ident in slot["roster"]:
            raise ValueError("DUPLICATE_ID_IN_VINTAGE")
        slot["roster"].add(ident)
        ge = growth(r5, r4)
        gl = growth(r4, r3)
        if ge is not None:
            slot["early"][ident] = ge
        if gl is not None:
            slot["late"][ident] = gl
    return out


def _mean(values):
    values = list(values)
    return sum(values) / len(values) if values else None


def _fmean(values):
    values = list(values)
    return sum(values, Fraction(0)) / len(values) if values else None


def decompose(early: dict, late: dict, roster0: set, roster1: set) -> dict:
    """Exact five-term decomposition of the change in the equal-weight mean growth."""
    a0, a1 = set(early), set(late)
    if not a0 <= roster0 or not a1 <= roster1:
        raise ValueError("VALID_OUTSIDE_ROSTER")
    cont = roster0 & roster1
    s0, s1, c = a0 & cont, a1 & cont, a0 & a1
    if not c:
        raise ValueError("EMPTY_MATCHED_SET")

    def means(get):
        t0 = lambda x: get(early[i] for i in sorted(x))  # noqa: E731
        t1 = lambda x: get(late[i] for i in sorted(x))  # noqa: E731
        terms = {
            "revision": t1(c) - t0(c),
            "itemNew": t1(s1) - t1(c),
            "itemDrop": -(t0(s0) - t0(c)),
            "entry": t1(a1) - t1(s1),
            "exit": -(t0(a0) - t0(s0)),
        }
        total = t1(a1) - t0(a0)
        return total, terms

    total, terms = means(_mean)
    early_f = {k: Fraction(v) for k, v in early.items()}
    late_f = {k: Fraction(v) for k, v in late.items()}
    t0f = lambda x: _fmean(early_f[i] for i in x)  # noqa: E731
    t1f = lambda x: _fmean(late_f[i] for i in x)  # noqa: E731
    exact_terms = [t1f(c) - t0f(c), t1f(s1) - t1f(c), -(t0f(s0) - t0f(c)),
                   t1f(a1) - t1f(s1), -(t0f(a0) - t0f(s0))]
    exact_total = t1f(a1) - t0f(a0)
    exact_ok = sum(exact_terms, Fraction(0)) == exact_total
    residual = total - sum(terms.values())
    revisions = {i: late[i] - early[i] for i in c}
    return {
        "total": total,
        **terms,
        "composition": sum(terms[k] for k in COMPOSITION_TERMS),
        "exactIdentity": exact_ok,
        "floatResidual": residual,
        "n": {"A0": len(a0), "A1": len(a1), "P0": len(roster0), "P1": len(roster1),
              "C": len(c), "itemNew": len(s1 - c), "itemDrop": len(s0 - c),
              "entrantsValid": len(a1 - s1), "exitsValid": len(a0 - s0),
              "union": len(a0 | a1)},
        "meanEarlyAll": _mean(early.values()),
        "meanLateAll": _mean(late.values()),
        "revisions": revisions,
    }


def eligible(n: dict) -> bool:
    return (n["C"] >= MIN_MATCHED and n["C"] / n["A0"] >= MIN_MATCH_SHARE
            and n["C"] / n["A1"] >= MIN_MATCH_SHARE)


def quantile(values, q):
    return float(np.quantile(np.asarray(values, dtype=float), q, method="linear"))


def iqr(values):
    return quantile(values, 0.75) - quantile(values, 0.25)


def revision_profile(revisions: dict, early: dict) -> dict:
    r = np.array([revisions[i] for i in sorted(revisions)], dtype=float)
    a = np.abs(r)
    up = int((r >= UNCHANGED_PP).sum())
    down = int((r <= -UNCHANGED_PP).sum())
    n = len(r)
    ge = np.array([early[i] for i in sorted(revisions)], dtype=float)
    gl = ge + r
    k = max(1, math.ceil(0.2 * n))
    top = np.sort(a)[::-1][:k].sum()
    return {
        "n": n,
        "shareUp": up / n,
        "shareDown": down / n,
        "shareUnchanged": (n - up - down) / n,
        "shareExactZero": float((a < EXACT_ZERO_PP).mean()),
        "shareLarge": float((a >= LARGE_PP).mean()),
        "meanRevision": float(r.mean()),
        "meanAbs": float(a.mean()),
        "medianAbs": quantile(a, 0.5),
        "p90Abs": quantile(a, 0.9),
        "diffusion": (up - down) / n,
        "iqrEarlyMatched": iqr(ge),
        "iqrLateMatched": iqr(gl),
        "iqrRevision": iqr(r),
        "top20Share": float(top / a.sum()) if a.sum() > 0 else None,
    }


def top20_gaussian_reference(n: int, draws: int, rng) -> float:
    k = max(1, math.ceil(0.2 * n))
    x = np.abs(rng.standard_normal((draws, n)))
    x.sort(axis=1)
    return float((x[:, -k:].sum(axis=1) / x.sum(axis=1)).mean())


# ---------------------------------------------------------------- inference

def block_indices(n: int, block: int, reps: int, seed: int):
    rng = np.random.Generator(np.random.PCG64(seed))
    k = math.ceil(n / block)
    starts = rng.integers(0, n - block + 1, size=(reps, k))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(reps, -1)[:, :n]
    return idx


def ci(dist):
    d = np.asarray([x for x in dist if x is not None and math.isfinite(x)], dtype=float)
    if len(d) == 0:
        return [None, None]
    return [quantile(d, 0.025), quantile(d, 0.975)]


def autocorr(x, lag: int):
    x = np.asarray(x, dtype=float)
    if len(x) <= lag + 2:
        return None
    a, b = x[:-lag], x[lag:]
    return float(np.corrcoef(a, b)[0, 1])


def effective_n(x) -> float:
    n = len(x)
    rho = autocorr(x, 1)
    if rho is None:
        return float(n)
    return float(min(n, max(1.0, n * (1 - rho) / (1 + rho))))


def mde(x) -> float:
    return float(2.8 * np.std(x, ddof=1) / math.sqrt(effective_n(x)))


def rankdata(x):
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x), dtype=float)
    sx = x[order]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and sx[j + 1] == sx[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return ranks


def spearman(x, y):
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3:
        return None
    return float(np.corrcoef(rankdata(x[ok]), rankdata(y[ok]))[0, 1])


def variance_shares(total, terms: dict) -> dict:
    t = np.asarray(total, dtype=float)
    v = np.var(t)
    return {k: float(np.mean((t - t.mean()) * (np.asarray(x) - np.mean(x))) / v) for k, x in terms.items()}


def between_share(groups):
    """groups: list of 1-D arrays. Share of pooled sum of squares explained by group means."""
    allv = np.concatenate(groups)
    grand = allv.mean()
    ss_t = float(((allv - grand) ** 2).sum())
    ss_b = float(sum(len(g) * (g.mean() - grand) ** 2 for g in groups))
    return ss_b / ss_t


def eta_squared(values, labels):
    values = np.asarray(values, dtype=float)
    labels = np.asarray(labels)
    grand = values.mean()
    ss_t = float(((values - grand) ** 2).sum())
    ss_b = 0.0
    for lab in np.unique(labels):
        m = labels == lab
        ss_b += m.sum() * (values[m].mean() - grand) ** 2
    return float(ss_b / ss_t) if ss_t > 0 else None


def within_slope(x, y):
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    return float((x * y).sum() / (x * x).sum())


def twoway_cluster_se(x, y, g1, g2):
    """SE of a no-intercept slope on pre-demeaned data, two-way clustered (CGM)."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    b = within_slope(x, y)
    s = x * (y - b * x)
    sxx = (x * x).sum()

    def v(groups):
        groups = np.asarray(groups)
        tot = 0.0
        for lab in np.unique(groups):
            tot += s[groups == lab].sum() ** 2
        return tot / sxx ** 2

    inter = np.array([f"{a}|{c}" for a, c in zip(g1, g2)])
    var = v(g1) + v(g2) - v(inter)
    return float(math.sqrt(max(var, 0.0)))
