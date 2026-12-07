"""Signal table -> sequence of target books. Every function reads only the decision-date cross-section (and, for the buffer and the
staggered tranches, the book's own earlier targets)."""
from __future__ import annotations

import pandas as pd

SEMIS = ("005930.KS", "000660.KS")


def pct(x):
    """Within-date percentile in (0, 1]; NaN stays NaN (never imputed)."""
    return x.rank(pct=True, method="average")


def signal_frame(month):
    """Add the registered signal percentiles to one decision-date cross-section (eligible rows only)."""
    f = month.copy()
    f["p_bm"], f["p_ep"], f["p_ocfp"] = pct(f.B01_bookToMarket), pct(f.B02_earningsYield), pct(f.B03_ocfYield)
    f["p_value"] = pct(f[["p_bm", "p_ep"]].mean(axis=1, skipna=False))
    f["p_mom"] = pct(f.A07_momentum12_1)
    f["p_ramom"] = pct(f.A07_momentum12_1 / f.F01_totalVolatility63)
    f["p_qual"] = pct(f.C01_returnOnAssets)
    f["p_4f"] = pct(f.alphaPct)
    return f


def top(f, col, q=None, n=None, industry_neutral=False):
    x = f[f[col].notna()]
    if industry_neutral:
        out = []
        for _, g in x.groupby("industry"):
            if len(g) >= 3:
                k = max(1, int(round(q * len(g))))
                out.append(g.nlargest(k, col))
        return pd.concat(out) if out else x.iloc[:0]
    k = n if n is not None else max(1, int(round(q * len(x))))
    return x.nlargest(k, col)


def weights(sel, scheme, col=None):
    if len(sel) == 0:
        return {}
    if scheme == "EW":
        w = pd.Series(1.0, sel.ticker)
    elif scheme == "CW":
        w = pd.Series(sel.marketCap.to_numpy(float), sel.ticker)
    elif scheme == "CWxSCORE":
        w = pd.Series(sel.marketCap.to_numpy(float) * sel[col].to_numpy(float), sel.ticker)
    else:
        raise ValueError(scheme)
    w = w[w > 0]
    return (w / w.sum()).to_dict()


def tilt(f, col, k):
    """Active tilt on the whole eligible universe: cap x (1 - k + 2k x pct); a name without the signal keeps its cap weight (pct 0.5)."""
    p = f[col].fillna(0.5).to_numpy(float)
    w = pd.Series(f.marketCap.to_numpy(float) * (1 - k + 2 * k * p), f.ticker)
    w = w[w > 0]
    return (w / w.sum()).to_dict()


def book(months, rule, every=1, phase=0):
    """months: ordered list of (date, frame). rule(frame, previous_target) -> {ticker: w}. Rebalance every `every` decisions."""
    out, prev = [], {}
    for k, (d, f) in enumerate(months):
        if (k - phase) % every != 0:
            continue
        w = rule(f, prev)
        out.append((d, w))
        prev = w
    return out


def buffered(col, q, scheme="EW"):
    """Enter in the top q; an incumbent stays while its rank is within the top 2q."""
    def rule(f, prev):
        x = f[f[col].notna()]
        r = x[col].rank(ascending=False, method="first")
        k = max(1, int(round(q * len(x))))
        keep = x[(r <= 2 * k) & x.ticker.isin(list(prev))]
        new = x[r <= k]
        sel = pd.concat([keep, new[~new.ticker.isin(keep.ticker)]])
        if len(sel) > k:      # fill to k: incumbents first, then by rank
            sel = pd.concat([keep, new[~new.ticker.isin(keep.ticker)]]).head(max(k, len(keep)))
        return weights(sel, scheme, col)
    return rule


def staggered(months, rule, hold):
    """One tranche per decision held fixed `hold` decisions; the target is the average of the live tranches' original targets.
    (A fixed tranche drifts in reality; using the original target weights each month is the standard overlapping-portfolio
    approximation and is labelled as such.)"""
    tranches, out = [], []
    for d, f in months:
        tranches.append(rule(f, {}))
        tranches = tranches[-hold:]
        agg = {}
        for t in tranches:
            for k, v in t.items():
                agg[k] = agg.get(k, 0.0) + v / hold
        out.append((d, agg))
    return out
