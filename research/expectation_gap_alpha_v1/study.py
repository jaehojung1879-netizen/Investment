"""expectation-gap-alpha-v1 -- does a point-in-time judgement of the expectation embedded in an industry basket's price (against its
through-cycle earnings) and of whether the industry is building supply add net value to #408's industry-momentum policy, with the
official KODEX 200 held when nothing qualifies? Implements protocol.json.

  python study.py <monthly_attr.pkl> <inputs.pkl> <prelim.jsonl.gz> <out.json> [--states-only]

--states-only computes only point-in-time states and their coverage (no forward price, no outcome) for the pre-outcome check.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
_spec = importlib.util.spec_from_file_location("inflection_study", ROOT / "research/kr_industry_inflection_v1/study.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)          # unmodified #408 code: baskets, events, momentum, costs, calendar engine
A, E, R = S.A, S.E, S.R

PROTOCOL = json.loads((HERE / "protocol.json").read_text())
BASKETS = S.BASKETS
STAGE_Q = S.STAGE_Q
H = {"6m": 126, "12m": 252, "24m": 504, "36m": 756}
SCEN = [(r, m) for r in (0.08, 0.10, 0.12) for m in (8, 10, 12)]
MIN_HIST = 24
SPLIT = pd.Timestamp("2025-01-01")


def kmult(r, m, g=0.0):
    return sum((1 + g) ** t / (1 + r) ** t for t in range(1, 6)) + m * (1 + g) ** 5 / (1 + r) ** 5


K_LOW, K_MID, K_HIGH = kmult(0.12, 8), kmult(0.10, 10), kmult(0.08, 12)


# --------------------------------------------------------------------------- point-in-time quarterly fields
def _amt(rec, acct, col):
    return (((rec or {}).get("accounts") or {}).get(acct) or {}).get("amounts", {}).get(col)


def quarter_fields(accounting):
    """Per ticker, per field: {(fy, q): (value, visible)}. Income-statement items: Q1-Q3 stated quarter, Q4 = FY - Q3 YTD.
    Cash-flow capex is year-to-date at every report: Qk = cum k - cum k-1. Equity is a level."""
    out = {}
    for t, recs in accounting.items():
        by = {(int(r["fiscalYear"]), STAGE_Q[str(r["reportCode"])]): r for r in recs}
        vis = {k: pd.Timestamp(r["availableFrom"]) for k, r in by.items()}
        f = {"ni": {}, "op": {}, "rev": {}, "capex": {}, "equity": {}}
        for (fy, q), r in by.items():
            for key, acct in (("ni", "당기순이익"), ("op", "영업이익"), ("rev", "매출액")):
                v = _amt(r, acct, "thstrm_amount")
                if v is None:
                    continue
                if q < 4:
                    f[key][(fy, q)] = (float(v), vis[(fy, q)])
                else:
                    c3 = _amt(by.get((fy, 3)), acct, "thstrm_add_amount")
                    if c3 is not None:
                        f[key][(fy, q)] = (float(v) - float(c3), max(vis[(fy, q)], vis[(fy, 3)]))
            cx = _amt(r, "유형자산의취득", "thstrm_amount")
            if cx is not None:
                if q == 1:
                    f["capex"][(fy, q)] = (abs(float(cx)), vis[(fy, q)])
                else:
                    prv = _amt(by.get((fy, q - 1)), "유형자산의취득", "thstrm_amount")
                    if prv is not None:
                        f["capex"][(fy, q)] = (abs(float(cx)) - abs(float(prv)), max(vis[(fy, q)], vis[(fy, q - 1)]))
            eq = _amt(r, "자본총계", "thstrm_amount")
            if eq is not None:
                f["equity"][(fy, q)] = (float(eq), vis[(fy, q)])
        out[t] = f
    return out


def _prev(fy, q, k=1):
    i = fy * 4 + (q - 1) - k
    return i // 4, i % 4 + 1


def ttm(qf, t, key, d):
    """Sum of the latest four consecutive quarters all visible at d."""
    src = (qf.get(t) or {}).get(key) or {}
    vis = sorted((k for k, (v, s) in src.items() if s <= d), reverse=True)
    for fy, q in vis[:4]:
        ks = [(fy, q)] + [_prev(fy, q, j) for j in (1, 2, 3)]
        if all(k in src and src[k][1] <= d for k in ks):
            return sum(src[k][0] for k in ks), (fy, q)
    return None, None


def level(qf, t, key, d):
    src = (qf.get(t) or {}).get(key) or {}
    vis = [(s, k, v) for k, (v, s) in src.items() if s <= d]
    if not vis:
        return None
    return max(vis, key=lambda z: (z[1], z[0]))[2]


# --------------------------------------------------------------------------- basket states
def basket_snapshot(qf, mem, d):
    """Raw covered sums at d. Each ratio is formed on the members having all of its inputs, and only if they carry >= 50% of cap."""
    cap = mem.set_index("ticker").marketCap.astype(float)
    tot = cap.sum()
    rows = {}
    for t in cap.index:
        ni, _ = ttm(qf, t, "ni", d)
        op, _ = ttm(qf, t, "op", d)
        rev, _ = ttm(qf, t, "rev", d)
        cx, _ = ttm(qf, t, "capex", d)
        rev_1y, _ = ttm(qf, t, "rev", d - pd.DateOffset(months=12))
        rows[t] = {"ni": ni, "op": op, "rev": rev, "capex": cx, "eq": level(qf, t, "equity", d), "rev1y": rev_1y, "cap": cap[t]}

    def cov(keys):
        ts = [t for t, r in rows.items() if all(r[k] is not None for k in keys)]
        c = sum(rows[t]["cap"] for t in ts)
        return (ts, c) if tot > 0 and c >= 0.5 * tot and ts else (None, None)

    out = {"capTotal": tot}
    ts, c = cov(["ni", "eq"])
    if ts:
        eq = sum(rows[t]["eq"] for t in ts)
        out.update({"niTtm": sum(rows[t]["ni"] for t in ts), "equity": eq, "capNi": c, "coverNi": c / tot,
                    "roe": sum(rows[t]["ni"] for t in ts) / eq if eq > 0 else None})
    ts, c = cov(["capex", "rev"])
    if ts:
        rv = sum(rows[t]["rev"] for t in ts)
        out["capexIntensity"] = sum(rows[t]["capex"] for t in ts) / rv if rv > 0 else None
    ts, c = cov(["op", "rev"])
    if ts:
        rv = sum(rows[t]["rev"] for t in ts)
        out["margin"] = sum(rows[t]["op"] for t in ts) / rv if rv > 0 else None
        out["revTtm"] = rv
    ts, c = cov(["rev", "rev1y"])
    if ts:
        r0 = sum(rows[t]["rev1y"] for t in ts)
        out["revGrowth"] = sum(rows[t]["rev"] for t in ts) / r0 - 1 if r0 > 0 else None
    return out


def implied_growth(e0, mc):
    if not e0 or e0 <= 0 or not mc or mc <= 0:
        return None
    gs = []
    for r, m in SCEN:
        f = lambda g: e0 * kmult(r, m, g) - mc  # noqa: E731
        try:
            gs.append(brentq(f, -0.95, 3.0))
        except ValueError:
            gs.append(None)
    v = [g for g in gs if g is not None]
    return {"min": float(min(v)), "median": float(np.median(v)), "max": float(max(v))} if v else None


def states_series(qf, months, tickers_of):
    """Monthly states per basket. tickers_of(f) -> members frame. Expanding statistics use only earlier-or-equal dates."""
    rows, roe_h, cx_h, mg_h = [], [], [], []
    for d, f in months:
        d = pd.Timestamp(d)
        mem = tickers_of(f)
        s = basket_snapshot(qf, mem, d) if len(mem) else {}
        roe, cxi, mg = s.get("roe"), s.get("capexIntensity"), s.get("margin")
        if roe is not None:
            roe_h.append(roe)
        if cxi is not None:
            cx_h.append(cxi)
        if mg is not None:
            mg_h.append(mg)
        e_norm = float(np.mean(roe_h)) * s["equity"] if (roe is not None and len(roe_h) >= MIN_HIST and s.get("equity", 0) > 0) else None
        mc = s.get("capNi")
        gap = {}
        if e_norm is not None and e_norm > 0 and mc:
            gap = {"low": float(np.log(e_norm * K_LOW / mc)), "mid": float(np.log(e_norm * K_MID / mc)), "high": float(np.log(e_norm * K_HIGH / mc))}
            gcls = "CHEAP" if gap["low"] >= 0 else ("RICH" if gap["high"] < 0 else "NEUTRAL")
        elif e_norm is not None and mc:
            gcls = "RICH"          # R1: non-positive through-cycle earnings against a positive price
        else:
            gcls = "UNDEFINED"
        cx_med = float(np.median(cx_h)) if (cxi is not None and len(cx_h) >= MIN_HIST) else None
        mg_med = float(np.median(mg_h)) if (mg is not None and len(mg_h) >= MIN_HIST) else None
        disc = None if cx_med is None else bool(cxi <= cx_med)
        rg = s.get("revGrowth")
        if disc is None or mg_med is None or rg is None:
            mech = "UNDEFINED"
        elif not disc:
            mech = "SUPPLY_BUILDUP"
        elif mg < mg_med:
            mech = "CYCLICAL_REBOUND"
        elif rg >= 0.10:
            mech = "STRUCTURAL_DEMAND_CANDIDATE"
        else:
            mech = "SUPPLY_TIGHT_OR_MATURE"
        ig = implied_growth(s.get("niTtm"), mc)
        rows.append({"date": d, "members": int(len(mem)), "coverNi": s.get("coverNi"), "roe": roe, "roeNorm": float(np.mean(roe_h)) if len(roe_h) >= MIN_HIST else None,
                     "pe": (mc / s["niTtm"]) if (mc and s.get("niTtm") and s["niTtm"] > 0) else None,
                     "gapLow": gap.get("low"), "gapMid": gap.get("mid"), "gapHigh": gap.get("high"), "gapClass": gcls,
                     "requiredY5OverNorm": (mc / K_MID / e_norm) if (e_norm and e_norm > 0 and mc) else None,
                     "impliedGrowth": ig, "capexIntensity": cxi, "capexMedian": cx_med, "supplyDiscipline": disc,
                     "margin": mg, "marginMedian": mg_med, "revGrowth": rg, "mechanism": mech})
    return pd.DataFrame(rows).set_index("date")


# --------------------------------------------------------------------------- outcomes
def event_out(e, closes, kodex, sessions):
    d = pd.Timestamp(e["date"])
    i = sessions.searchsorted(d, side="right")
    res = {}
    for lab, h in list(H.items()) + [("toEnd", 0)]:
        if h and i + h > len(sessions) - 1:
            res[lab] = None
            continue
        m, d0, d1 = S.basket_hold(closes, e["_w"], i, h, sessions, A.HEAD)
        mlp, _, _ = S.basket_hold(closes, e["_w"], i, h, sessions, A.SENS)
        kb = kodex[d1] / kodex[d0]
        res[lab] = {"logExcess": float(np.log(m / kb)), "logExcessAtLastPrice": float(np.log(mlp / kb)), "end": str(d1.date())}
    return res


def group_summary(rows, key):
    out = {}
    for g in sorted({r[key] for r in rows}, key=str):
        sel = [r for r in rows if r[key] == g]
        out[str(g)] = {}
        for lab in list(H) + ["toEnd"]:
            x = np.array([r["out"][lab]["logExcess"] for r in sel if r["out"].get(lab)])
            out[str(g)][lab] = {"n": int(len(x)), "industries": len({r["industry"] for r in sel if r["out"].get(lab)}),
                                "mean": float(x.mean()) if len(x) else None, "median": float(np.median(x)) if len(x) else None,
                                "hit": float((x > 0).mean()) if len(x) else None}
    return out


def _clean(x):
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (np.floating, float)):
        return None if not np.isfinite(x) else float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, pd.Timestamp):
        return str(x.date())
    return x


# --------------------------------------------------------------------------- main
def main(src, inp_path, prelim_path, out, states_only=False):
    data = pickle.loads(Path(src).read_bytes())
    inp = pickle.loads(Path(inp_path).read_bytes())
    prices = data["prices"]
    closes = {t: p["Close"] for t, p in prices.items()}
    months = [(d, f) for d, f in R.months_of(data["monthly"])]
    qf = quarter_fields(inp.accounting)
    rep = {"studyId": PROTOCOL["studyId"], "evidenceClass": PROTOCOL["evidenceClass"],
           "protocolSha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
           "scenarioMultiples": {"low": K_LOW, "mid": K_MID, "high": K_HIGH}}

    # point-in-time states (no forward information)
    st = {b: states_series(qf, months, lambda f, tk=spec["tickers"]: S.members(f, tk)) for b, spec in BASKETS.items()}
    st["TOP120"] = states_series(qf, months, lambda f: f)
    mom = {}
    for b, spec in BASKETS.items():
        v = []
        for d, f in months:
            mem = S.members(f, spec["tickers"])
            bk = S.window_return(closes, mem, d) if len(mem) else np.nan
            uni = S.window_return(closes, f, d)
            v.append(bk - uni if np.isfinite(bk) and np.isfinite(uni) else np.nan)
        mom[b] = pd.Series(v, index=[pd.Timestamp(d) for d, _ in months])
    dates = [pd.Timestamp(d) for d, _ in months]
    both = [sum(1 for b in BASKETS if st[b].gapClass.iloc[k] != "UNDEFINED" and st[b].supplyDiscipline.iloc[k] is not None
                and pd.notna(st[b].supplyDiscipline.iloc[k])) for k in range(len(dates))]
    k0 = next((k for k, n in enumerate(both) if n >= 7), None)
    rep["coverage"] = {
        "evaluationStart": str(dates[k0].date()) if k0 is not None else None,
        "monthsInWindow": (len(dates) - k0) if k0 is not None else 0,
        "basketsWithBothFiltersByYear": {str(y): float(np.mean([n for d, n in zip(dates, both) if d.year == y])) for y in sorted({d.year for d in dates})},
        "perBasket": {b: {"gapDefined": int((s.gapClass != "UNDEFINED").sum()), "firstGap": str(s.gapClass.ne("UNDEFINED").idxmax().date()) if (s.gapClass != "UNDEFINED").any() else None,
                          "supplyDefined": int(s.supplyDiscipline.notna().sum()), "mechanismDefined": int((s.mechanism != "UNDEFINED").sum()),
                          "gapClassCounts": s.gapClass.value_counts().to_dict(), "mechanismCounts": s.mechanism.value_counts().to_dict()}
                      for b, s in st.items()}}
    rep["states"] = {b: s.reset_index().to_dict("records") for b, s in st.items()}
    if states_only or k0 is None or rep["coverage"]["monthsInWindow"] < 36:
        rep["decision"] = None if states_only else {"verdict": "INSUFFICIENT_COVERAGE"}
        Path(out).write_text(json.dumps(_clean(rep), ensure_ascii=False, indent=1))
        return rep

    # ---------------- outcomes start here
    ctx = S.Ctx()
    sessions_all = prices[R.BENCH].index
    ctx.panel = E.Panel({t: f for t, f in prices.items() if t != R.BENCH}, sessions_all, "2026-09-14")
    ctx.start, ctx.end = pd.Timestamp(months[0][0]), pd.Timestamp("2026-09-14")
    sessions = ctx.panel.sessions[(ctx.panel.sessions >= ctx.start) & (ctx.panel.sessions <= ctx.end)]
    off = data["kodexOfficial"].reindex(sessions)
    if off.isna().any():
        raise SystemExit("OFFICIAL_KODEX_MISSING")
    kodex = off / off.iloc[0]

    # #408 events, re-derived with its own functions (FUND uses its formal+preliminary quarter table, MOM its p6 series)
    corp_to_ticker = {str(r["corpCode"]).zfill(8): t for t, recs in inp.accounting.items() for r in recs}
    formal = S.formal_quarters(inp.accounting)
    prelim = S.prelim_quarters(pd.read_json(prelim_path, lines=True), corp_to_ticker, sessions_all)
    qtab, _ = S.combined_quarters(formal, prelim)
    fr = dict(months)
    evs = {"FUND": [], "MOM": []}
    for b, spec in BASKETS.items():
        sig = []
        for d, f in months:
            mem = S.members(f, spec["tickers"])
            oy, qlab, _ = S.opyoy(qtab, mem, d)
            sig.append({"date": d, "p6": mom[b].loc[pd.Timestamp(d)], "opyoy": oy, "quarter": qlab, "x3": np.nan})
        sig = pd.DataFrame(sig).set_index("date")
        for kind in evs:
            for d in S.turn_events(sig, kind):
                mem = S.members(fr[d], spec["tickers"])
                if mem.empty:
                    continue
                w = (mem.set_index("ticker").marketCap / mem.marketCap.sum()).to_dict()
                srow = st[b].loc[pd.Timestamp(d)]
                e = {"industry": b, "date": str(pd.Timestamp(d).date()), "_w": w, "gapClass": srow.gapClass,
                     "supplyDiscipline": None if pd.isna(srow.supplyDiscipline) else bool(srow.supplyDiscipline), "mechanism": srow.mechanism,
                     "gapMid": srow.gapMid, "pe": srow.pe, "requiredY5OverNorm": srow.requiredY5OverNorm, "impliedGrowth": srow.impliedGrowth,
                     "p6": None if pd.isna(sig.loc[d, "p6"]) else float(sig.loc[d, "p6"])}
                e["out"] = event_out(e, closes, kodex, sessions)
                e.pop("_w")
                evs[kind].append(e)
    for kind, rows in evs.items():
        for r in rows:
            f1 = "UNDEFINED" if r["gapClass"] == "UNDEFINED" else r["gapClass"] in ("CHEAP", "NEUTRAL")
            f2 = "UNDEFINED" if r["supplyDiscipline"] is None else r["supplyDiscipline"]
            r["passP1"], r["passP2"] = f1, f2
            r["passP3"] = "UNDEFINED" if "UNDEFINED" in (f1, f2) else (f1 and f2)
    ref = json.loads((ROOT / "research/kr_industry_inflection_v1/results/result.json").read_text())
    rep["eventReproduction"] = {k: {"thisStudy": len(evs[k]), "pr408": len(ref["events"][k]["list"])} for k in evs}
    rep["events"] = {k: {"byGapClass": group_summary(v, "gapClass"), "bySupplyDiscipline": group_summary(v, "supplyDiscipline"),
                         "byMechanism": group_summary(v, "mechanism"), "byPassP1": group_summary(v, "passP1"), "byPassP2": group_summary(v, "passP2"),
                         "byPassP3": group_summary(v, "passP3"), "list": v} for k, v in evs.items()}

    # calendar policies
    bret, bdec = {}, {}
    for b, spec in BASKETS.items():
        bret[b], bdec[b] = S.basket_daily(ctx, months, spec["tickers"])
        bret[b] = bret[b].reindex(sessions).fillna(0.0)
    kret = kodex.pct_change().fillna(0.0)
    has = {b: {k for k, (d, w) in enumerate(bdec[b]) if w} for b in BASKETS}

    def act(rule):
        return [sorted(b for b in BASKETS if k in has[b] and pd.notna(mom[b].iloc[k]) and mom[b].iloc[k] > 0 and rule(st[b].iloc[k])) for k in range(len(dates))]

    p1 = lambda s: s.gapClass != "RICH"  # noqa: E731 -- R2: UNDEFINED passes
    p2 = lambda s: pd.isna(s.supplyDiscipline) or bool(s.supplyDiscipline)  # noqa: E731
    actives = {"B0_MOM_STATE": act(lambda s: True), "P1_GAP": act(p1), "P2_SUPPLY": act(p2), "P3_BOTH": act(lambda s: p1(s) and p2(s))}
    navs = {k: S.calendar(sessions, v, bret, kret, months) for k, v in actives.items()}
    e0 = sessions[sessions.searchsorted(dates[k0], side="right")]
    win = {k: v[v.index >= e0] / v[v.index >= e0].iloc[0] for k, v in navs.items()}
    kw = kodex[kodex.index >= e0] / kodex[kodex.index >= e0].iloc[0]
    cal = {}
    for k, nav in win.items():
        m = E.metrics(nav, kw, None, None, pd.Series(0.0, nav.index), None, pd.Series(0.0, nav.index))
        a = actives[k][k0:]
        cal[k] = {"cagr": m["cagr"], "mdd": m["mdd"], "kodexCagr": m["benchCagr"], "kodexMdd": m["benchMdd"], "vsKodexOfficial": A.splits(nav, kw),
                  "activeMonthsShare": float(np.mean([len(x) > 0 for x in a])), "meanActiveBaskets": float(np.mean([len(x) for x in a])),
                  "basketMonths": {b: int(sum(b in x for x in a)) for b in BASKETS}}
    cal["incrementalVsB0"] = {k: A.splits(win[k], win["B0_MOM_STATE"]) for k in ("P1_GAP", "P2_SUPPLY", "P3_BOTH")}
    m_full = E.metrics(navs["B0_MOM_STATE"], kodex, None, None, pd.Series(0.0, sessions), None, pd.Series(0.0, sessions))
    cal["B0_fullWindowReference"] = {"cagr": m_full["cagr"], "vsKodexOfficial": A.splits(navs["B0_MOM_STATE"], kodex)}
    bret_lp = {b: S.basket_daily(ctx, months, spec["tickers"], A.SENS)[0].reindex(sessions).fillna(0.0) for b, spec in BASKETS.items()}
    lp = {k: S.calendar(sessions, v, bret_lp, kret, months) for k, v in actives.items()}
    lpw = {k: v[v.index >= e0] / v[v.index >= e0].iloc[0] for k, v in lp.items()}
    cal["terminalAtLastPriceSensitivity"] = {k: A.logex(lpw[k], lpw["B0_MOM_STATE"]) for k in ("P1_GAP", "P2_SUPPLY", "P3_BOTH")}
    undefined = {"gap": 0, "supply": 0, "momBasketMonths": 0}
    for k in range(k0, len(dates)):
        for b in actives["B0_MOM_STATE"][k]:
            undefined["momBasketMonths"] += 1
            undefined["gap"] += st[b].gapClass.iloc[k] == "UNDEFINED"
            undefined["supply"] += pd.isna(st[b].supplyDiscipline.iloc[k])
    cal["undefinedJudgementInWindow"] = undefined
    cal["actives"] = {k: [{"date": str(dates[i].date()), "baskets": v[i]} for i in range(k0, len(dates))] for k, v in actives.items()}
    rep["calendarPolicies"] = cal

    # decision rule
    tests = {}
    for k, key in (("P1_GAP", "byPassP1"), ("P2_SUPPLY", "byPassP2"), ("P3_BOTH", "byPassP3")):
        inc = cal["incrementalVsB0"][k]
        g = rep["events"]["MOM"][key]
        ev_ok = all((g.get("True", {}).get(h, {}).get("mean") is not None and g.get("False", {}).get(h, {}).get("mean") is not None
                     and g["True"][h]["mean"] > g["False"][h]["mean"]) for h in ("12m", "24m"))
        t = {"T1_vsB0_lowerBoundAboveZero": bool(inc["full"]["ci95"][0] > 0),
             "T2_sameSignBothRegimes": bool(inc["pre2025"] and inc["from2025"] and inc["pre2025"]["annLogExcess"] > 0 and inc["from2025"]["annLogExcess"] > 0),
             "T3_vsKodexPositive": bool(cal[k]["vsKodexOfficial"]["full"]["annLogExcess"] > 0),
             "T4_eventPassBeatsFail12mAnd24m": bool(ev_ok)}
        t["all"] = all(t.values())
        tests[k] = t
    rep["decision"] = {"tests": tests, "verdict": "ADDED_VALUE_DEVELOPMENT_SUPPORTED" if any(t["all"] for t in tests.values()) else "NO_EVIDENCE_OF_ADDED_VALUE"}
    Path(out).write_text(json.dumps(_clean(rep), ensure_ascii=False, indent=1))
    return rep


if __name__ == "__main__":
    main(*sys.argv[1:5], states_only="--states-only" in sys.argv)
