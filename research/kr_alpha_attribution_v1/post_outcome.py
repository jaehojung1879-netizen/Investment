"""POST_OUTCOME additions to kr-alpha-attribution-v1, written after result.json was read. Each one is labelled and changes no frozen number.

  python post_outcome.py <monthly_attr.pkl> <result.json> <out.json>

P1 SK Square (402340.KS). It was the largest single contributor of every B5-family book, larger than Samsung Electronics and SK Hynix together
   in C2. SK Square is a holding company whose main listed asset is an SK Hynix stake, so it carries SK Hynix exposure that the two-name
   control does not match. Measured here: its daily return correlation with SK Hynix, its weight in each book, and an XM3 control that matches
   Samsung, Hynix AND SK Square as their own cells (the rest as XM). The name was chosen after the contribution table was read.
P2 Active attribution against XM and XM3: sum over sessions of (candidate weight - control weight) at the previous close x the name's return.
   Arithmetic, before costs; it tells which names the within-cell excess came from, not a compounded figure.
P3 Industry vs size inside XM's allocation term: SIM = Samsung and Hynix own cells, every other name by industry only. XM - SIM is the size
   term and SIM - SM the industry term (log-additive). Added after reading C1's large allocation term.
R4 Break-even correction. When raising the cost multiple shrinks the CONTROL's wealth faster than the candidate's, the excess never reaches
   zero and the frozen code returned None, which the retention test read as a failure. The multiple is then unbounded; it is reported as
   "UNBOUNDED" and counts as >= 2. The frozen retention rule is otherwise unchanged and both readings are published.
"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import attrib as A  # noqa: E402

SKSQ = "402340.KS"
BOOKS = {"C1_OCFP_TOP30_CW": A.top_cw("p_ocfp"), "C2_B5_QV_RAMOM_TILT": A.b5, "C3_EP_TILT_K1": A.ep_tilt, "K1_QV_HALF_CW": A.k1,
         "B5_CAP10": A.b5_cap(0.10), "B5_CAP20": A.b5_cap(0.20), "PEER_EP_TOP30_CW": A.top_cw("p_ep"), "PEER_BM_TOP30_CW": A.top_cw("p_bm")}


def xm3(f, target):
    """XM with SK Square as a third own cell."""
    if not target:
        return {}
    w = pd.Series(target, dtype=float)
    own = {t: float(w.get(t, 0.0)) for t in (A.SAMSUNG, A.HYNIX, SKSQ)}
    rest = f[~f.ticker.isin(list(own))]
    base = A.matched("XM", rest, {t: v for t, v in target.items() if t not in own})
    for t, v in own.items():
        if v > 0:
            base[t] = base.get(t, 0.0) + v
    return base


def sim_cells(f, target):
    """Samsung and Hynix own cells, everything else by industry only."""
    if not target:
        return {}
    own = {t: float(target.get(t, 0.0)) for t in (A.SAMSUNG, A.HYNIX)}
    base = A.matched("IM", f[~f.ticker.isin(list(own))], {t: v for t, v in target.items() if t not in own})
    for t, v in own.items():
        if v > 0:
            base[t] = base.get(t, 0.0) + v
    return base


def weights_path(sim):
    nav = sim["nav"].to_numpy()
    return sim["P"] / nav[:, None]


def active(ctx, a, b, names, mask):
    wa, wb = weights_path(a), weights_path(b)
    r = ctx.panel.ret[ctx.panel.sessions.searchsorted(a["idx"][0]):][:len(a["idx"])]
    contrib = ((wa[:-1] - wb[:-1]) * r[1:])[mask[1:]].sum(axis=0)
    s = pd.Series(contrib, index=ctx.panel.tickers)
    return {"sum": float(s.sum()), "top": [{"name": names.get(t, t), "ticker": t, "c": float(v)} for t, v in s.sort_values(ascending=False).head(8).items()],
            "bottom": [{"name": names.get(t, t), "ticker": t, "c": float(v)} for t, v in s.sort_values().head(5).items()],
            "sksq": float(s.get(SKSQ, 0.0))}


def break_even_r4(e1, e2):
    slope = e1 - e2
    if e1 <= 0:
        return 0.0
    return "UNBOUNDED" if slope <= 0 else 1 + e1 / slope


def main(src, res_path, out):
    data = pickle.loads(Path(src).read_bytes())
    res = json.loads(Path(res_path).read_text())
    ctx = A.Ctx(data, False)
    names = data["names"]
    rep = {"evidenceClass": "POST_OUTCOME_EXPLORATORY", "note": "written after result.json was read; changes no frozen number"}
    px = data["prices"]
    r = pd.concat([px[A.HYNIX]["Close"].pct_change().rename("h"), px[SKSQ]["Close"].pct_change().rename("s"),
                   px[A.SAMSUNG]["Close"].pct_change().rename("e")], axis=1).dropna()
    rep["skSquareLinkage"] = {"firstSession": str(px[SKSQ].index.min().date()),
                              "corrWithHynixDaily": {str(y): round(float(g.s.corr(g.h)), 3) for y, g in r.groupby(r.index.year)},
                              "corrWithSamsungDaily": {str(y): round(float(g.s.corr(g.e)), 3) for y, g in r.groupby(r.index.year)},
                              "betaOnHynix2025plus": float(np.polyfit(r[r.index >= A.SPLIT].h, r[r.index >= A.SPLIT].s, 1)[0]),
                              "cumulativeReturnFrom2025": {"skSquare": float(px[SKSQ]["Close"].iloc[-1] / px[SKSQ]["Close"][px[SKSQ].index < A.SPLIT].iloc[-1] - 1),
                                                           "hynix": float(px[A.HYNIX]["Close"].iloc[-1] / px[A.HYNIX]["Close"][px[A.HYNIX].index < A.SPLIT].iloc[-1] - 1)}}
    fr = dict(ctx.months)
    rep["books"] = {}
    for n, rule in BOOKS.items():
        dec = A.S.book(ctx.months, rule)
        c = A.simulate_attr(ctx.panel, dec, ctx.start, ctx.end, A.HEAD)
        x = A.simulate_attr(ctx.panel, A.control_decisions("XM", ctx.months, dec), ctx.start, ctx.end, A.HEAD)
        sim_ = A.simulate_attr(ctx.panel, [(d, sim_cells(fr[d], w)) for d, w in dec], ctx.start, ctx.end, A.HEAD)
        sm = A.simulate_attr(ctx.panel, A.control_decisions("SM", ctx.months, dec), ctx.start, ctx.end, A.HEAD)
        x3dec = [(d, xm3(fr[d], w)) for d, w in dec]
        x3 = A.simulate_attr(ctx.panel, x3dec, ctx.start, ctx.end, A.HEAD)
        c2 = A.simulate_attr(ctx.panel, dec, ctx.start, ctx.end, A.HEAD, 2.0)
        x3c2 = A.simulate_attr(ctx.panel, x3dec, ctx.start, ctx.end, A.HEAD, 2.0)
        idx = c["idx"]
        masks = {"full": np.ones(len(idx), bool), "pre2025": idx < A.SPLIT, "from2025": idx >= A.SPLIT}
        sk = [w.get(SKSQ, 0.0) for _, w in dec]
        dts = [pd.Timestamp(d) for d, _ in dec]
        l1, l2 = A.logex(c["nav"], x3["nav"]), A.logex(c2["nav"], x3c2["nav"])
        rep["books"][n] = {
            "skSquareWeight": {"meanFrom2022": float(np.mean([v for d, v in zip(dts, sk) if d.year >= 2022])),
                               "meanFrom2025": float(np.mean([v for d, v in zip(dts, sk) if d >= A.SPLIT])), "max": float(max(sk)),
                               "heldShareFrom2022": float(np.mean([v > 0 for d, v in zip(dts, sk) if d.year >= 2022]))},
            "industryTerm_SIMvsSM": A.splits(sim_["nav"], sm["nav"]), "sizeTerm_XMvsSIM": A.splits(x["nav"], sim_["nav"]),
            "vsXM3": A.splits(c["nav"], x3["nav"]), "XM3vsXM": A.splits(x3["nav"], x["nav"]),
            "breakEvenVsXM3_R4": break_even_r4(l1["annLogExcess"], l2["annLogExcess"]),
            "activeVsXM": {k: active(ctx, c, x, names, m) for k, m in masks.items()},
            "activeVsXM3": {k: active(ctx, c, x3, names, m) for k, m in masks.items()}}
    rep["retentionR4"] = {}
    for n, v in res["retention"].items():
        be = v["values"]["breakEvenVsXM"]
        src = res["candidates"].get(n) or res["b5Variants"][n]
        c = src["comparisons"][A.HEAD]["vsXM"]["full"]["annLogExcess"]
        be4 = be if be is not None else ("UNBOUNDED" if c > 0 else 0.0)
        tests = dict(v["tests"])
        tests["breakEvenVsXM_ge2"] = be4 == "UNBOUNDED" or (be4 is not None and be4 >= 2)
        b = rep["books"].get(n)
        rep["retentionR4"][n] = {"tests": tests, "breakEvenVsXM": be4, "retained": all(tests.values()),
                                 "postOutcomeSkSquareCheck": None if b is None else {
                                     "vsXM3full": b["vsXM3"]["full"]["annLogExcess"], "vsXM3pre2025": b["vsXM3"]["pre2025"]["annLogExcess"],
                                     "breakEvenVsXM3": b["breakEvenVsXM3_R4"]}}
    Path(out).write_text(json.dumps(rep, indent=1, ensure_ascii=False, default=float))


if __name__ == "__main__":
    main(*sys.argv[1:4])
