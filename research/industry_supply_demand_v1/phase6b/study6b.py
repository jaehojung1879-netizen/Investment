"""Phase 6B -- join Codex's Phase 6 economic facts with #410's proxy procedure on the same six known cases. Implements protocol.json.

  python study6b.py <monthly_attr.pkl> <inputs.pkl> <inputs-version.json> <out.json>

Reads US PIT fundamentals and replay-v16 US prices from the signal-history branch through git (read only).
"""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import pickle
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
_spec = importlib.util.spec_from_file_location("isd_study", ROOT / "research/industry_supply_demand_v1/study.py")
Q = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(Q)          # unmodified #410 code
P, S, R = Q.P, Q.S, Q.R

PROTOCOL = json.loads((HERE / "protocol.json").read_text())
BRANCH = "origin/signal-history"
H = {"6m": 126, "12m": 252, "24m": 504}
NET, REQ_MULT = 0.75, 10.0
KR_BASKET = {"010140.KS": "SHIP", "047810.KS": "DEFENSE", "373220.KS": "BATTERY", "011170.KS": "PETROCHEM"}
TN = 1e12


def git_bytes(path):
    return subprocess.check_output(["git", "-C", str(ROOT), "show", f"{BRANCH}:{path}"])


# --------------------------------------------------------------------------- US PIT quarters (Finnhub financials-reported)
REV = ("us-gaap_Revenues", "us-gaap_RevenueFromContractWithCustomerExcludingAssessedTax")
OPI = ("us-gaap_OperatingIncomeLoss",)
GP = ("us-gaap_GrossProfit",)
CAPEX = ("us-gaap_PaymentsToAcquirePropertyPlantAndEquipment", "us-gaap_PaymentsToAcquireProductiveAssets")
SHARES = ("us-gaap_WeightedAverageNumberOfDilutedSharesOutstanding",)


def _pick(stmt, concepts):
    for c in concepts:
        for row in stmt or []:
            if row.get("concept") == c and row.get("value") is not None:
                return float(row["value"])
    return None


def us_records(ticker):
    out = []
    for y in range(2011, 2027):
        try:
            raw = gzip.decompress(git_bytes(f"ledger/fundamentals/us/finnhub-{y}.jsonl.gz")).decode()
        except subprocess.CalledProcessError:
            continue
        for line in raw.split("\n"):
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("ticker") == ticker:
                out.append(r)
    return out


def us_quarter_fields(recs):
    """{key: {(fy, q): (value, visible)}}. Income statement durations vary by filer (NVDA reports year-to-date in each 10-Q, MU the
    quarter), so each value is first turned into a fiscal-year-to-date figure using periodDays; cash flow is always year-to-date.
    The quarter is the difference of consecutive year-to-date figures; the 10-K is the full-year figure (q = 4)."""
    by = {}
    for r in recs:
        q = 4 if r.get("form", "").startswith("10-K") else int(r.get("fiscalQuarter") or 0)
        if q:
            by[(int(r["fiscalYear"]), q)] = r
    f = {k: {} for k in ("rev", "op", "gp", "capex", "shares")}
    vis = {k: pd.Timestamp(r["availableFrom"]) for k, r in by.items()}
    for key, stmt, cs, always_ytd in (("rev", "ic", REV, False), ("op", "ic", OPI, False), ("gp", "ic", GP, False), ("capex", "cf", CAPEX, True)):
        cum = {}
        for (fy, q) in sorted(by):
            r = by[(fy, q)]
            v = _pick((r.get("statements") or {}).get(stmt), cs)
            if v is None:
                continue
            v = abs(v) if key == "capex" else v
            ytd = always_ytd or q == 4 or q == 1 or float(r.get("periodDays") or 0) > 120
            if ytd:
                cum[(fy, q)] = (v, vis[(fy, q)])
            elif (fy, q - 1) in cum:
                cum[(fy, q)] = (cum[(fy, q - 1)][0] + v, max(vis[(fy, q)], cum[(fy, q - 1)][1]))
        for (fy, q), (v, s) in cum.items():
            if q == 1:
                f[key][(fy, 1)] = (v, s)
            elif (fy, q - 1) in cum:
                f[key][(fy, q)] = (v - cum[(fy, q - 1)][0], max(s, cum[(fy, q - 1)][1]))
    for (fy, q), r in by.items():
        sh = _pick((r.get("statements") or {}).get("ic"), SHARES)
        if sh is not None and q < 4:
            f["shares"][(fy, q)] = (sh, vis[(fy, q)])
    return f


# --------------------------------------------------------------------------- generic PIT helpers on {key: {(fy,q): (v, vis)}}
def visible(series, d):
    return sorted(((k, v) for k, (v, s) in series.items() if s <= d), key=lambda z: z[0])


def last_quarter(qf, key, d):
    v = visible(qf.get(key) or {}, d)
    return (v[-1][0], v[-1][1]) if v else (None, None)


def ttm(qf, key, d, lag_q=0):
    src = qf.get(key) or {}
    vis = sorted((k for k, (v, s) in src.items() if s <= d), reverse=True)
    if not vis:
        return None
    fy, q = vis[0]
    end = P._prev(fy, q, lag_q) if lag_q else (fy, q)
    ks = [end] + [P._prev(*end, j) for j in (1, 2, 3)]
    if all(k in src and src[k][1] <= d for k in ks):
        return sum(src[k][0] for k in ks)
    return None


def margin_history(qf, d):
    rev, op = dict(visible(qf.get("rev") or {}, d)), dict(visible(qf.get("op") or {}, d))
    return [op[k] / rev[k] for k in sorted(rev) if k in op and rev[k] > 0]


def capex_intensity_history(qf, d):
    rev, cx = dict(visible(qf.get("rev") or {}, d)), dict(visible(qf.get("capex") or {}, d))
    return [cx[k] / rev[k] for k in sorted(rev) if k in cx and rev[k] > 0]


# --------------------------------------------------------------------------- ranges, states, decisions
def proxy(qf, d, quarter_target):
    rev_t, rev_t1 = ttm(qf, "rev", d), ttm(qf, "rev", d, lag_q=4)
    cx_t, cx_t1 = ttm(qf, "capex", d), ttm(qf, "capex", d, lag_q=4)
    D = None if not (rev_t and rev_t1 and rev_t1 > 0) else min(max(rev_t / rev_t1 - 1, -0.5), 1.0)
    Sg = None if not (cx_t and cx_t1 and cx_t1 > 0) else cx_t / cx_t1 - 1
    mh = margin_history(qf, d)
    cih = capex_intensity_history(qf, d)
    out = {"demandGrowth": D, "supplyGrowth": Sg, "marginObs": len(mh)}
    if D is None or len(mh) < 8:
        out["range"] = None
    else:
        lq = last_quarter(qf, "rev", d)[1] if quarter_target else rev_t
        L = 0.25 if quarter_target else 1.0
        rv = [lq * (1 + min(D, 0)) ** L, lq * (1 + D / 2) ** L, lq * (1 + max(D, 0)) ** L]
        mg = [min(mh), float(np.median(mh)), max(mh)]
        out["range"] = {"low": rv[0] * mg[0], "mid": rv[1] * mg[1], "high": rv[2] * mg[2], "margins": mg, "revenue": rv}
    buildup = None
    if cx_t and rev_t and len(cih) >= 8:
        buildup = bool(cx_t / rev_t > float(np.median(cih)))
    out["supplyBuildup"] = buildup
    out["state"] = Q.economic_state(D, Sg, buildup)
    return out


def economic(case, qf, d, fx, prx):
    f = case["facts"]
    t = case["_ticker"]
    if t in ("NVDA", "MU"):
        if t == "NVDA":
            rv = [f["guidedRevenueUsdBn"] * (1 - f["guidedRevenueBandPct"] / 100), f["guidedRevenueUsdBn"], f["guidedRevenueUsdBn"] * (1 + f["guidedRevenueBandPct"] / 100)]
        else:
            rv = [f["guidedRevenueUsdBn"] - f["guidedRevenueBandUsdBn"], f["guidedRevenueUsdBn"], f["guidedRevenueUsdBn"] + f["guidedRevenueBandUsdBn"]]
        gm = [(f["guidedGrossMarginPct"] - f["guidedGrossMarginBandPp"]) / 100, f["guidedGrossMarginPct"] / 100, (f["guidedGrossMarginPct"] + f["guidedGrossMarginBandPp"]) / 100]
        (k_gp, gp), (k_op, op) = last_quarter(qf, "gp", d), last_quarter(qf, "op", d)
        if gp is None or op is None or k_gp != k_op:
            return None
        opex = (gp - op) / 1e9
        lo = rv[0] * gm[0] - opex * 1.10
        mid = rv[1] * gm[1] - opex * 1.05
        hi = rv[2] * gm[2] - opex * 1.00
        last_rev = last_quarter(qf, "rev", d)[1] / 1e9
        return {"low": lo * 1e9, "mid": mid * 1e9, "high": hi * 1e9, "opexQuarterUsdBn": opex, "opexQuarter": f"{k_op}",
                "growthQuantified": rv[1] > last_rev, "lastQuarterRevenueUsdBn": last_rev, "capacityOverhang": False, "coreLoss": False}
    if t == "010140.KS":
        rv = [f["targetRevenueKrwTn2024"] * x for x in (0.95, 1.0, 1.05)]
        m0 = f["targetOperatingProfitKrwTn2024"] / f["targetRevenueKrwTn2024"]
        mg = [m0 - 0.02, m0, m0 + 0.02]
        rev_t = ttm(qf, "rev", d)
        return {"low": rv[0] * mg[0] * TN, "mid": rv[1] * mg[1] * TN, "high": rv[2] * mg[2] * TN, "targetMargin": m0,
                "growthQuantified": rev_t is not None and f["targetRevenueKrwTn2024"] * TN > rev_t, "ttmRevenueKrwTn": (rev_t or 0) / TN,
                "capacityOverhang": False, "coreLoss": False}
    if t == "047810.KS":
        rev_t = ttm(qf, "rev", d)
        if rev_t is None or not prx.get("range"):
            return None
        add = f["firstDeliveryAircraft"] / f["executiveContractAircraft"] * f["executiveContractUsdBn"] * 1e9 * fx
        mg = prx["range"]["margins"]
        rv = [rev_t, rev_t + add / 2, rev_t + add]
        return {"low": rv[0] * mg[0], "mid": rv[1] * mg[1], "high": rv[2] * mg[2], "addedRevenueKrwTn": add / TN, "fx": fx,
                "growthQuantified": True, "capacityOverhang": False, "coreLoss": False}
    if t == "373220.KS":
        run = 4 * f["q1EbitKrwTn"] * TN
        core = 4 * (f["q1EbitKrwTn"] - f["q1IraCreditKrwTn"]) * TN
        cap_growth = f["cellCapacityIncreaseTwh2023"] / (f["cellCapacityTwh2023"] - f["cellCapacityIncreaseTwh2023"])
        return {"low": run * 0.75, "mid": run, "high": run * 1.25, "coreExIraAnnualKrwTn": core / TN, "capacityGrowth": cap_growth,
                "demandGrowth": f["globalEvBatteryDemandGrowth2023Pct"] / 100, "growthQuantified": False,
                "capacityOverhang": cap_growth >= f["globalEvBatteryDemandGrowth2023Pct"] / 100, "coreLoss": core < 0}
    if t == "011170.KS":
        rev_t = ttm(qf, "rev", d)
        if rev_t is None or not prx.get("range") or prx["demandGrowth"] is None:
            return None
        mg = prx["range"]["margins"]
        D = prx["demandGrowth"]
        rv = [rev_t * (1 + min(D, 0)), rev_t * (1 + min(D, 0) / 2), rev_t]
        m = [mg[0], (mg[0] + mg[1]) / 2, mg[1]]
        return {"low": rv[0] * m[0], "mid": rv[1] * m[1], "high": rv[2] * m[2], "growthQuantified": False,
                "capacityOverhang": f["competitorCapacityStartedMtEthylene"] > 0 and f["companyReportsFallingDemandAndPrices"], "coreLoss": False}
    raise KeyError(t)


def econ_state(e):
    if e is None:
        return "UNDEFINED"
    if e["capacityOverhang"] or e["coreLoss"]:
        return "OVERSUPPLY_RISK"
    if e["growthQuantified"]:
        return "DEMAND_LEADS"
    return "NEUTRAL"


def price_class(rng, mc, annualize):
    if rng is None or mc is None:
        return "UNDEFINED", None
    lo, mid, hi = (rng[k] * annualize * NET for k in ("low", "mid", "high"))
    req = mc / REQ_MULT
    if hi <= 0:
        return "UNDEFINED", req
    if req > hi:
        return "RICH_VS_ECON", req
    if req > mid:
        return "HIGH_HALF", req
    if req >= lo:
        return "LOW_HALF", req
    return "CHEAP_VS_ECON", req


def decide(state, pv, d, region):
    if state == "DEMAND_LEADS" and pv in ("CHEAP_VS_ECON", "LOW_HALF"):
        return "LONG"
    if state == "OVERSUPPLY_RISK" and pv in ("RICH_VS_ECON", "HIGH_HALF"):
        return "UNDERWEIGHT" if (region == "KR" and Q.banned(d)) else "RELATIVE_SHORT"
    return "HOLD"


def width(r):
    return None if (r is None or r["mid"] == 0) else (r["high"] - r["low"]) / abs(r["mid"])


def covers(r, x):
    return None if (r is None or x is None) else bool(r["low"] <= x <= r["high"])


# --------------------------------------------------------------------------- prices
def us_prices(tickers, start="2023-01", end="2026-09"):
    man = json.loads(git_bytes("ledger/historical/replay-v16/inputs.json"))
    rows, bench = [], []
    for m in pd.period_range(start, end, freq="M").astype(str):
        for ref in man["components"].get(f"price/{m}", []):
            rows += [r for r in json.loads(gzip.decompress(git_bytes(f"ledger/replay-inputs/objects/{ref}.json.gz"))) if r["ticker"] in tickers]
        for ref in man["components"].get(f"benchmark/{m}", []):
            bench += [r for r in json.loads(gzip.decompress(git_bytes(f"ledger/replay-inputs/objects/{ref}.json.gz"))) if r["ticker"] == "SPY"]
    px = {t: pd.Series({pd.Timestamp(r["date"]): r["Close"] for r in rows if r["ticker"] == t}).sort_index() for t in tickers}
    spy = pd.Series({pd.Timestamp(r["date"]): r["Close"] for r in bench}).sort_index()
    fx = []
    for ref in man["components"].get("fx/USD_KRW", []):
        fx += json.loads(gzip.decompress(git_bytes(f"ledger/replay-inputs/objects/{ref}.json.gz")))
    fxs = pd.Series({pd.Timestamp(r["date"]): r["value"] for r in fx}).sort_index()
    return px, spy, fxs


def rel_returns(stock, bench, d):
    s, b = stock.dropna(), bench.dropna()
    sess = s.index[s.index >= d]
    if not len(sess) or sess[0] not in b.index:
        return {}
    i0 = s.index.get_loc(sess[0])
    out = {"entry": str(sess[0].date())}
    for lab, h in H.items():
        if i0 + h >= len(s):
            out[lab] = None
            continue
        d1 = s.index[i0 + h]
        if d1 not in b.index:
            out[lab] = None
            continue
        out[lab] = {"logExcess": float(np.log(s.iloc[i0 + h] / s.iloc[i0]) - np.log(b[d1] / b[sess[0]])),
                    "stockLog": float(np.log(s.iloc[i0 + h] / s.iloc[i0])), "end": str(d1.date())}
    return out


# --------------------------------------------------------------------------- main
def main(src, inp_path, case_path, out):
    data = pickle.loads(Path(src).read_bytes())
    inp = pickle.loads(Path(inp_path).read_bytes())
    cases = json.loads(Path(case_path).read_text())
    kr_qf = P.quarter_fields(inp.accounting)
    for t, f in Q.ocf_fields(inp.accounting).items():
        kr_qf.setdefault(t, {})["ocf"] = f
    months = [(pd.Timestamp(d), f) for d, f in R.months_of(data["monthly"])]
    us_px, spy, fxs = us_prices(["NVDA", "MU"])
    kodex = data["kodexOfficial"].dropna()
    p410 = json.loads((ROOT / "research/industry_supply_demand_v1/results/result.json").read_text())
    rep = {"studyId": PROTOCOL["studyId"], "evidenceClass": PROTOCOL["evidenceClass"], "inputVersion": cases["version"],
           "protocolSha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
           "inputSha256": hashlib.sha256(Path(case_path).read_bytes()).hexdigest(), "cases": {}}
    for t, c in cases["cases"].items():
        c = {**c, "_ticker": t}
        d = pd.Timestamp(c["informationDate"])
        quarter_target = t in ("NVDA", "MU")
        if c["region"] == "US":
            qf = us_quarter_fields(us_records(t))
            stock, bench = us_px[t], spy
        else:
            qf = {k: kr_qf.get(t, {}).get(k, {}) for k in ("rev", "op", "capex")}
            stock, bench = data["prices"][t]["Close"], kodex
        prx = proxy(qf, d, quarter_target)
        fx = float(fxs[fxs.index <= d].iloc[-1])
        eco = economic(c, qf, d, fx, prx)
        # market cap
        mc, mc_basis = None, "UNRESOLVED"
        if c["region"] == "KR":
            fd, fr = [(m, f) for m, f in months if m <= d][-1]
            row = fr[fr.ticker == t]
            if len(row):
                s = stock.dropna()
                mc = float(row.marketCap.iloc[0]) * float(s[s.index <= d].iloc[-1] / s[s.index <= fd].iloc[-1])
                mc_basis = f"PIT_FRAME_{fd.date()}_SCALED_BY_CLOSE_RATIO"
        elif t == "MU":
            sh = last_quarter(qf, "shares", d)[1]
            s = stock.dropna()
            if sh:
                mc, mc_basis = float(s[s.index <= d].iloc[-1]) * sh, "APPROXIMATE_REPLAY_CLOSE_X_DILUTED_SHARES"
        ann = 4.0 if quarter_target else 1.0
        pv_p, _ = price_class(prx["range"], mc, ann)
        req = mc / REQ_MULT if mc else None
        pv_e, _ = price_class(eco, mc, ann)
        st_e = econ_state(eco)
        dec_p, dec_e = decide(prx["state"], pv_p, d, c["region"]), decide(st_e, pv_e, d, c["region"])
        basket = None
        if t in KR_BASKET:
            bs = pd.DataFrame(p410["states"][KR_BASKET[t]])
            bs["date"] = pd.to_datetime(bs["date"])
            r0 = bs[bs.date <= d].iloc[-1]
            basket = {"date": str(r0.date.date()), "economicState": r0.economicState, "priceVsEconomics": r0.priceVsEconomics, "decision": r0.decision}
        # realized (scoring only)
        rz = cases["realizedForScoringOnly"][t]
        scale = 1e9 if c["region"] == "US" else TN
        realized = rz.get("targetEbitUsdBn", rz.get("targetEbitKrwTn"))
        realized_src = rz["source"]
        if realized is None and t == "373220.KS":
            ops = kr_qf[t]["op"]
            if all((2024, q) in ops for q in (1, 2, 3, 4)):
                realized = sum(ops[(2024, q)][0] for q in (1, 2, 3, 4)) / TN
                realized_src = "PIT DART store FY2024 quarters (Q4 = FY - Q3 YTD), visible " + str(max(ops[(2024, q)][1] for q in (1, 2, 3, 4)).date())
        realized_abs = realized * scale if realized is not None else None
        fcfe = None
        if eco and mc:
            fcfe = {str(cc): 100 * eco["mid"] * ann * NET * cc / mc for cc in (0.6, 0.8, 1.0)}
        rep["cases"][t] = {
            "industry": c["industry"], "region": c["region"], "eventDate": c["eventDate"], "informationDate": c["informationDate"],
            "proxy": {**prx, "priceVsEconomics": pv_p, "decision": dec_p, "relativeWidth": width(prx["range"]), "coversRealized": covers(prx["range"], realized_abs)},
            "basket410": basket,
            "economic": {"range": eco, "state": st_e, "priceVsEconomics": pv_e, "decision": dec_e, "relativeWidth": width(eco), "coversRealized": covers(eco, realized_abs)},
            "marketCap": mc, "marketCapBasis": mc_basis, "requiredAnnualNetEarnings": req, "fcfePer100AtEconomicMid": fcfe,
            "mission07RequiredFcfePer100": {"growth20": 3.42, "growth10": 5.07},
            "realizedTargetEbit": realized_abs, "realizedSource": realized_src,
            "returns": rel_returns(stock, bench, d)}
    Path(out).write_text(json.dumps(P._clean(rep), ensure_ascii=False, indent=1, default=str))
    return rep


if __name__ == "__main__":
    main(*sys.argv[1:5])
