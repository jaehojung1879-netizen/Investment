"""industry-supply-demand-v1 -- could public information at the time tell whether an industry's demand would outgrow its supply
(or that oversupply was forming), and did a decision built on that plus the price's required earnings help over 6/12/24 months?
Implements protocol.json.

  python study.py <monthly_attr.pkl> <inputs.pkl> <out.json> [--states-only]

--states-only computes point-in-time states, ranges and decisions only (no forward price, no realized accounting).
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
_spec = importlib.util.spec_from_file_location("expectation_gap_study", ROOT / "research/expectation_gap_alpha_v1/study.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)          # unmodified #409 code (which loads unmodified #408 code)
S, A, E, R = P.S, P.A, P.E, P.R

from pipeline.kr_short_selling import _BAN_WINDOWS  # noqa: E402

PROTOCOL = json.loads((HERE / "protocol.json").read_text())
INDUSTRIES = PROTOCOL["industries"]
DATA = ROOT / "research/industry_alpha_discovery_v1/data"
END = pd.Timestamp("2026-09-14")
NET = 0.75
REQ_MULT = 10.0
MIN_RANGE_OBS = 8
MIN_MED_OBS = 24
H = {"6m": 126, "12m": 252, "24m": 504}
CASES = {"SEMI": ["2022-06-30", "2023-06-30", "2024-06-30"], "SHIP": ["2021-06-30", "2022-12-31"], "DEFENSE": ["2022-09-30"],
         "BATTERY": ["2021-06-30", "2023-06-30"], "PETROCHEM": ["2021-06-30", "2022-10-31"]}
FCFE_REQ = {"growth20": 3.42, "growth10": 5.07}


# --------------------------------------------------------------------------- point-in-time inputs
def ocf_fields(accounting):
    """Operating cash flow, stated year-to-date at every report: Qk = cum k - cum k-1 (same rule as capex)."""
    out = {}
    for t, recs in accounting.items():
        by = {(int(r["fiscalYear"]), P.STAGE_Q[str(r["reportCode"])]): r for r in recs}
        vis = {k: pd.Timestamp(r["availableFrom"]) for k, r in by.items()}
        f = {}
        for (fy, q), r in by.items():
            v = P._amt(r, "영업활동현금흐름", "thstrm_amount")
            if v is None:
                continue
            if q == 1:
                f[(fy, q)] = (float(v), vis[(fy, q)])
            else:
                prv = P._amt(by.get((fy, q - 1)), "영업활동현금흐름", "thstrm_amount")
                if prv is not None:
                    f[(fy, q)] = (float(v) - float(prv), max(vis[(fy, q)], vis[(fy, q - 1)]))
        out[t] = f
    return out


def snapshot(qf, mem, d):
    """Covered set: members with rev, op, capex now and rev, capex 12 months earlier, carrying >= 50% of basket cap."""
    cap = mem.set_index("ticker").marketCap.astype(float)
    tot = cap.sum()
    rows = {}
    d1 = d - pd.DateOffset(months=12)
    for t in cap.index:
        r = {k: P.ttm(qf, t, k, d)[0] for k in ("rev", "op", "capex", "ocf")}
        r["rev1y"], r["capex1y"] = P.ttm(qf, t, "rev", d1)[0], P.ttm(qf, t, "capex", d1)[0]
        rows[t] = r
    alt = [t for t, r in rows.items() if r["capex"] is not None and r["capex1y"] is not None]
    calt = float(sum(cap[t] for t in alt))
    capex_yoy_alt = None
    if alt and tot > 0 and calt >= 0.5 * tot:
        c1 = sum(rows[t]["capex1y"] for t in alt)
        capex_yoy_alt = sum(rows[t]["capex"] for t in alt) / c1 - 1 if c1 > 0 else None
    need = ("rev", "op", "capex", "rev1y", "capex1y")
    ts = [t for t, r in rows.items() if all(r[k] is not None for k in need)]
    c = float(sum(cap[t] for t in ts))
    if not ts or tot <= 0 or c < 0.5 * tot:
        return {"capTotal": float(tot), "covered": None, "capexYoyAlt": capex_yoy_alt}
    sm = {k: float(sum(rows[t][k] for t in ts)) for k in need}
    out = {"capTotal": float(tot), "covered": c / tot, "mc": c, "capexYoyAlt": capex_yoy_alt, **sm}
    out["margin"] = sm["op"] / sm["rev"] if sm["rev"] > 0 else None
    out["capexIntensity"] = sm["capex"] / sm["rev"] if sm["rev"] > 0 else None
    out["revYoy"] = sm["rev"] / sm["rev1y"] - 1 if sm["rev1y"] > 0 else None
    out["capexYoy"] = sm["capex"] / sm["capex1y"] - 1 if sm["capex1y"] > 0 else None
    if all(rows[t]["ocf"] is not None for t in ts):
        out["fcfePer100"] = 100 * (sum(rows[t]["ocf"] for t in ts) - sm["capex"]) / c
    return out


def export_table():
    d = pd.read_csv(DATA / "motie-items-by-release.csv")
    d = d[d.vintage == "FIRST_RELEASE"].copy()
    d["published"] = pd.to_datetime(d.published)
    return d


def export_growth(ex, pattern, d):
    if not pattern:
        return None, []
    items = pattern.split("|")
    x = ex[ex.item.isin(items) & (ex.published <= d)].copy()
    if x.empty:
        return None, []
    x["pref"] = x.item.map({it: k for k, it in enumerate(items)})          # first-named item preferred when both exist
    x = x.sort_values(["valueMonth", "pref", "published"]).drop_duplicates("valueMonth", keep="first")
    x = x.sort_values("valueMonth").tail(3)
    if len(x) < 3 or x.statedGrowthPct.isna().any():
        return None, []
    return float(x.statedGrowthPct.mean() / 100), x.valueMonth.tolist()


def iip_table():
    d = pd.read_csv(DATA / "iip-industry-yoy.csv")
    d["published"] = pd.to_datetime(d.published)
    return d


def iip_state(iip, ind, d):
    if not ind:
        return None
    x = iip[(iip.industry == ind) & (iip.published <= d)].sort_values("refMonth")
    if x.empty:
        return None
    r = x.iloc[-1]
    if (d - r.published).days > 62:
        return None
    return {"refMonth": r.refMonth, "shipmentYoy": r.shipmentYoy, "inventoryYoy": r.inventoryYoy,
            "shipmentMinusInventory": (r.shipmentYoy - r.inventoryYoy) if pd.notna(r.shipmentYoy) and pd.notna(r.inventoryYoy) else None}


def banned(d):
    s = str(pd.Timestamp(d).date())
    return any(a <= s <= b for a, b, _ in _BAN_WINDOWS)


# --------------------------------------------------------------------------- states, ranges, decisions
def economic_state(D, Sg, buildup):
    if D is None or Sg is None:
        return "UNDEFINED"
    if D > 0 and D - Sg > 0:
        return "DEMAND_LEADS"
    if D - Sg < 0 and buildup is True:
        return "OVERSUPPLY_RISK"
    return "NEUTRAL"


def earnings_range(s, D, mg_hist):
    if s.get("covered") is None or D is None or s.get("margin") is None or len(mg_hist) < MIN_RANGE_OBS or s["rev"] <= 0:
        return None
    g = min(max(D, -0.50), 1.00)
    lo = s["rev"] * (1 + min(g, 0)) ** 2 * min(mg_hist) * NET
    mid = s["rev"] * (1 + g / 2) ** 2 * float(np.median(mg_hist)) * NET
    hi = s["rev"] * (1 + max(g, 0)) ** 2 * max(mg_hist) * NET
    req = s["mc"] / REQ_MULT
    if hi <= 0:
        cls = "UNDEFINED"
    elif req > hi:
        cls = "RICH_VS_ECON"
    elif req > mid:
        cls = "HIGH_HALF"
    elif req >= lo:
        cls = "LOW_HALF"
    else:
        cls = "CHEAP_VS_ECON"
    return {"low": lo, "mid": mid, "high": hi, "required": req, "requiredOverMid": req / mid if mid > 0 else None, "class": cls}


def decide(state, pv, d):
    if state == "DEMAND_LEADS" and pv in ("CHEAP_VS_ECON", "LOW_HALF"):
        return "LONG"
    if state == "OVERSUPPLY_RISK" and pv in ("RICH_VS_ECON", "HIGH_HALF"):
        return "UNDERWEIGHT" if banned(d) else "RELATIVE_SHORT"
    return "HOLD"


def direction(dec):
    return {"LONG": "LONG", "RELATIVE_SHORT": "BEARISH", "UNDERWEIGHT": "BEARISH"}.get(dec, "HOLD")


def basket_states(qf, months, tickers, spec, ex, iip):
    rows, mg_h, cx_h = [], [], []
    for d, f in months:
        d = pd.Timestamp(d)
        mem = S.members(f, tickers)
        s = snapshot(qf, mem, d) if len(mem) else {"covered": None}
        if s.get("margin") is not None:
            mg_h.append(s["margin"])
        if s.get("capexIntensity") is not None:
            cx_h.append(s["capexIntensity"])
        D, months_used = export_growth(ex, spec["exportItem"], d)
        src = "TRADE"
        if D is None:
            D, months_used, src = s.get("revYoy"), [], "ACCOUNTING_REVENUE" if s.get("revYoy") is not None else None
        Sg = s.get("capexYoy")
        cxm = float(np.median(cx_h)) if (s.get("capexIntensity") is not None and len(cx_h) >= MIN_MED_OBS) else None
        buildup = None if cxm is None else bool(s["capexIntensity"] > cxm)
        st = economic_state(D, Sg, buildup)
        Dt, _ = export_growth(ex, spec["exportItem"], d)
        Da = Dt if Dt is not None else s.get("revYoy")
        Sa = s.get("capexYoyAlt")
        alt = None if (Da is None or Sa is None) else ("DEMAND_LEADS" if (Da > 0 and Da - Sa > 0) else ("SUPPLY_LEADS" if Da - Sa < 0 else "NEUTRAL"))
        rng = earnings_range(s, D, list(mg_h))
        pv = rng["class"] if rng else "UNDEFINED"
        dec = decide(st, pv, d)
        rows.append({"date": d, "members": int(len(mem)), "covered": s.get("covered"), "demandGrowth": D, "demandSource": src,
                     "exportMonths": months_used, "supplyGrowth": Sg, "gap": (D - Sg) if (D is not None and Sg is not None) else None,
                     "capexIntensity": s.get("capexIntensity"), "capexMedian": cxm, "supplyBuildup": buildup, "margin": s.get("margin"),
                     "revYoy": s.get("revYoy"), "economicState": st, "range": rng, "priceVsEconomics": pv,
                     "fcfePer100": s.get("fcfePer100"), "supplyGrowthCapexOnly": Sa, "gapSignCapexOnly": alt, "shortBan": banned(d), "decision": dec, "iip": iip_state(iip, spec["iip"], d)})
    df = pd.DataFrame(rows).set_index("date")
    m = df.margin.astype(float)
    df["marginTrend12m"] = m - m.shift(12)
    return df


def onsets(df):
    out, last = [], {}
    dirs = df.decision.map(direction).tolist()
    for k, d in enumerate(df.index):
        dr = dirs[k]
        if dr == "HOLD" and k and dirs[k - 1] == "HOLD":
            continue
        prev = dirs[max(0, k - 3):k]
        if len(prev) < 3 or any(p == dr for p in prev):
            continue
        if dr in last and (d - last[dr]).days < 365:
            continue
        last[dr] = d
        out.append((d, dr))
    return out


# --------------------------------------------------------------------------- helpers
def boot_mean(x, n=5000, seed=20261206):
    x = np.asarray(x, float)
    if len(x) < 2:
        return None
    rng = np.random.default_rng(seed)
    b = rng.choice(x, size=(n, len(x)), replace=True).mean(1)
    return [float(np.quantile(b, 0.025)), float(np.quantile(b, 0.975))]


def classify(rows, sign):
    def xs(lab):
        return [r["out"][lab]["logExcess"] for r in rows if r["out"].get(lab)]
    x12 = xs("12m")
    if not x12:
        return "NOT_EVALUABLE"
    m12 = float(np.mean(x12)) * sign
    hit = float(np.mean([v * sign > 0 for v in x12]))
    m6 = np.mean(xs("6m")) * sign if xs("6m") else np.nan
    m24 = np.mean(xs("24m")) * sign if xs("24m") else np.nan
    if m12 > 0 and hit >= 0.60 and m6 > 0 and m24 > 0:
        return "CONSISTENT"
    if m12 < 0 and hit <= 0.40:
        return "CONTRARY"
    return "MIXED"


def summarize(rows, sign):
    res = {}
    for lab in list(H) + ["toEnd"]:
        x = [r["out"][lab]["logExcess"] for r in rows if r["out"].get(lab)]
        xl = [r["out"][lab]["logExcessAtLastPrice"] for r in rows if r["out"].get(lab)]
        res[lab] = {"n": len(x), "industries": len({r["industry"] for r in rows if r["out"].get(lab)}),
                    "mean": float(np.mean(x)) if x else None, "median": float(np.median(x)) if x else None,
                    "meanAtLastPrice": float(np.mean(xl)) if xl else None,
                    "hitPredictedSign": float(np.mean([v * sign > 0 for v in x])) if x else None}
    n12, i12 = res["12m"]["n"], res["12m"]["industries"]
    stat = n12 >= 12 and i12 >= 3
    x12 = [r["out"]["12m"]["logExcess"] for r in rows if r["out"].get("12m")]
    res["reading"] = "STATISTICAL" if stat else "CASE_EVIDENCE_ONLY"
    res["ci12m"] = boot_mean(x12) if stat else None
    res["classification"] = classify(rows, sign)
    return res


def realized_accounting(qf, mem, d):
    """Outcome, never a decision input: margin and revenue as visible 15 months later on the same members."""
    d2 = d + pd.DateOffset(months=15)
    if d2 > END:
        return None
    a, b = snapshot(qf, mem, d), snapshot(qf, mem, d2)
    if a.get("margin") is None or b.get("margin") is None:
        return None
    return {"marginChange": b["margin"] - a["margin"], "revYoyLater": b.get("revYoy")}


# --------------------------------------------------------------------------- main
def main(src, inp_path, out, states_only=False):
    data = pickle.loads(Path(src).read_bytes())
    inp = pickle.loads(Path(inp_path).read_bytes())
    prices = data["prices"]
    months = [(d, f) for d, f in R.months_of(data["monthly"])]
    qf = P.quarter_fields(inp.accounting)
    for t, f in ocf_fields(inp.accounting).items():
        qf.setdefault(t, {})["ocf"] = f
    ex, iip = export_table(), iip_table()
    rep = {"studyId": PROTOCOL["studyId"], "evidenceClass": PROTOCOL["evidenceClass"],
           "protocolSha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest()}
    st = {b: basket_states(qf, months, S.BASKETS[b]["tickers"], spec, ex, iip) for b, spec in INDUSTRIES.items()}
    rep["coverage"] = {b: {"stateCounts": s.economicState.value_counts().to_dict(), "priceVsEconomicsCounts": s.priceVsEconomics.value_counts().to_dict(),
                           "decisionCounts": s.decision.value_counts().to_dict(), "demandSourceCounts": s.demandSource.value_counts(dropna=False).astype(int).to_dict(),
                           "firstDefinedState": str(s.economicState.ne("UNDEFINED").idxmax().date()) if s.economicState.ne("UNDEFINED").any() else None}
                       for b, s in st.items()}
    cases = {}
    for b, ds in CASES.items():
        for c in ds:
            idx = st[b].index[st[b].index <= pd.Timestamp(c)]
            if len(idx):
                cases[f"{b}:{c[:7]}"] = {"decisionDate": str(idx[-1].date()), **st[b].loc[idx[-1]].to_dict()}
    rep["caseStates"] = cases
    ons = {b: onsets(s) for b, s in st.items()}
    rep["onsets"] = {b: [(str(d.date()), dr) for d, dr in v] for b, v in ons.items()}
    if states_only:
        rep["states"] = {b: s.reset_index().to_dict("records") for b, s in st.items()}
        Path(out).write_text(json.dumps(P._clean(rep), ensure_ascii=False, indent=1, default=str))
        return rep

    # ---------------- outcomes start here
    ctx = S.Ctx()
    sessions_all = prices[R.BENCH].index
    ctx.panel = E.Panel({t: f for t, f in prices.items() if t != R.BENCH}, sessions_all, "2026-09-14")
    ctx.start, ctx.end = pd.Timestamp(months[0][0]), END
    sessions = ctx.panel.sessions[(ctx.panel.sessions >= ctx.start) & (ctx.panel.sessions <= ctx.end)]
    off = data["kodexOfficial"].reindex(sessions)
    if off.isna().any():
        raise SystemExit("OFFICIAL_KODEX_MISSING")
    kodex = off / off.iloc[0]
    closes = {t: p["Close"] for t, p in prices.items()}
    fr = {pd.Timestamp(d): f for d, f in months}
    evs = []
    for b, v in ons.items():
        for d, dr in v:
            mem = S.members(fr[d], S.BASKETS[b]["tickers"])
            if mem.empty:
                continue
            w = (mem.set_index("ticker").marketCap / mem.marketCap.sum()).to_dict()
            row = st[b].loc[d]
            e = {"industry": b, "date": str(d.date()), "_w": w, "direction": dr, "decision": row.decision, "economicState": row.economicState,
                 "priceVsEconomics": row.priceVsEconomics, "requiredOverMid": (row.range or {}).get("requiredOverMid"),
                 "demandGrowth": row.demandGrowth, "supplyGrowth": row.supplyGrowth, "demandSource": row.demandSource}
            e["out"] = P.event_out(e, closes, kodex, sessions)
            e["realizedAccounting"] = realized_accounting(qf, mem, d)
            evs.append(e)
    for e in evs:
        e.pop("_w")
    rep["events"] = evs
    rep["byDirection"] = {
        "LONG": summarize([e for e in evs if e["direction"] == "LONG"], +1),
        "BEARISH": summarize([e for e in evs if e["direction"] == "BEARISH"], -1),
        "HOLD_reference": summarize([e for e in evs if e["direction"] == "HOLD"], +1)}
    # economic mechanism: every state month (realized margin change 15 months later), pooled over baskets
    mech = {}
    for b, s in st.items():
        for d, row in s.iterrows():
            ra = realized_accounting(qf, S.members(fr[d], S.BASKETS[b]["tickers"]), d)
            if ra is None:
                continue
            mech.setdefault(row.economicState, []).append({"industry": b, **ra})
    rep["mechanism"] = {k: {"months": len(v), "industries": len({x["industry"] for x in v}),
                            "meanMarginChangePp": 100 * float(np.mean([x["marginChange"] for x in v])),
                            "shareMarginUp": float(np.mean([x["marginChange"] > 0 for x in v])),
                            "byIndustryMeanMarginChangePp": {i: 100 * float(np.mean([x["marginChange"] for x in v if x["industry"] == i]))
                                                             for i in sorted({x["industry"] for x in v})}}
                        for k, v in mech.items()}
    # same, split by priceVsEconomics among DEMAND_LEADS (did the price already require the good outcome?)
    rep["states"] = {b: s.reset_index().to_dict("records") for b, s in st.items()}
    Path(out).write_text(json.dumps(P._clean(rep), ensure_ascii=False, indent=1, default=str))
    return rep


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    main(a[0], a[1], a[2], states_only="--states-only" in sys.argv)
