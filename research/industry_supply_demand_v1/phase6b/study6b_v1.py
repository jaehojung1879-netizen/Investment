"""Phase 6B, input version v1: Codex packet (PR #410 comment 7467446200) through the mapping registered in protocol.json inputVersionV1.

  python study6b_v1.py <monthly_attr.pkl> <inputs.pkl> <codex-phase6b-cases-v1.json> <result-v0.json> <out.json>

Proxy ranges, market caps and realized values are taken from the v0 run (same code, same PIT data); only the economic input changes.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import pickle
import sys
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("study6b", HERE / "study6b.py")
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)
P, Q, R = B.P, B.Q, B.R
TICKER = {"nvda": "NVDA", "mu": "MU", "ship": "010140.KS", "defense": "047810.KS", "battery": "373220.KS", "petro": "011170.KS"}


def ebit_range(si):
    s = si["structure"]
    if s == "revenue*GAAP_gross_margin-GAAP_opex":
        rv, gm, ox = si["revenue"], si["gross_margin"], si["operating_expense"]
        return {"low": rv[0] * gm[0] - max(ox), "mid": rv[1] * gm[1] - ox[1], "high": rv[2] * gm[2] - min(ox)}
    if s == "revenue*operating_margin":
        rv = si["revenue"]
        mg = si.get("operating_margin") or si.get("operating_margin_including_ira")
    elif s == "(base_sales+first_batch_recognition_stress)*operating_margin":
        rv = [a + b for a, b in zip(si["base_sales"], si["first_batch_recognition_stress"])]
        mg = si["operating_margin"]
    else:
        raise KeyError(s)
    corners = [a * b for a, b in product((rv[0], rv[2]), (mg[0], mg[2]))]
    return {"low": min(corners), "mid": rv[1] * mg[1], "high": max(corners)}


def obs(case):
    cols = ["available_date", "source_key", "status", "metric", "value", "unit", "scope_period", "financial_bridge", "availability_limit"]
    return [dict(zip(cols, o)) for o in case["observations"] if o[0] <= case["information_cutoff_date"]]


def state_v1(case, last_rev):
    o = obs(case)
    demand = False
    overhang, core_loss = False, False
    for x in o:
        v = x["value"]
        if x["status"] == "issuer_guidance" and isinstance(v, dict):
            g = v.get("revenue") or v.get("revenue_krw_tn")
            if g is not None and last_rev is not None and g > last_rev:
                demand = True
        if x["status"] == "executed_contract" and x["metric"] in ("signed_quantity_delivery_schedule", "lng_carriers_package"):
            demand = True
        if x["status"] == "capacity_operational":
            overhang = True
        if x["metric"] == "cell_capacity_and_increment" and isinstance(v, dict):
            dem = [y for y in o if y["metric"] == "ev_battery_demand"]
            if dem and v["increase_twh"] / (v["total_twh"] - v["increase_twh"]) >= dem[0]["value"]["yoy_pct"] / 100:
                overhang = True
        if isinstance(v, dict):
            e = v.get("ebit_excluding_credit", v.get("ebit") if x["status"] in ("reported", "reported_preliminary") else None)
            if e is not None and e < 0:
                core_loss = True
    if overhang or core_loss:
        return "OVERSUPPLY_RISK", {"overhang": overhang, "coreLoss": core_loss}
    return ("DEMAND_LEADS" if demand else "NEUTRAL"), {"demandQuantified": demand}


def valuation(mc, mid, annualize, tax):
    if mc is None:
        return None
    out = {}
    for h, r in product((0.10, 0.20), (0.08, 0.10, 0.12)):
        m = sum(((1 + h) / (1 + r)) ** t for t in range(1, 6)) + ((1 + h) / (1 + r)) ** 5 * 1.03 / (r - 0.03)
        out[f"h{h:.2f}_r{r:.2f}"] = mc / m
    sup = {str(c): mid * annualize * (1 - tax) * c for c in (0.6, 0.8, 1.0)}
    return {"requiredBaseFcfe": out, "requiredMin": min(out.values()), "requiredMax": max(out.values()), "suppliedFcfeAtMid": sup}


def cal_returns(stock, bench, entry):
    s, b = stock.dropna(), bench.dropna()
    common = s.index.intersection(b.index)
    e = pd.Timestamp(entry)
    if e not in common:
        return None
    out = {}
    for lab, mo in (("6m", 6), ("12m", 12), ("24m", 24)):
        tgt = e + pd.DateOffset(months=mo)
        ex = common[common >= tgt]
        if not len(ex):
            out[lab] = None
            continue
        x = ex[0]
        rs, rb = s[x] / s[e] - 1, b[x] / b[e] - 1
        out[lab] = {"exit": str(x.date()), "stockMinusBenchmark": float(rs - rb), "logRatio": float(np.log((1 + rs) / (1 + rb)))}
    return out


def main(src, inp_path, v1_path, v0_path, out):
    data = pickle.loads(Path(src).read_bytes())
    inp = pickle.loads(Path(inp_path).read_bytes())
    v1 = json.loads(Path(v1_path).read_text())
    v0 = json.loads(Path(v0_path).read_text())
    p410 = json.loads((B.ROOT / "research/industry_supply_demand_v1/results/result.json").read_text())
    kr_qf = P.quarter_fields(inp.accounting)
    us_px, spy, _ = B.us_prices(["NVDA", "MU"])
    kodex = data["kodexOfficial"].dropna()
    rep = {"studyId": "industry-supply-demand-v1/phase6b", "inputVersion": "v1", "inputSha256": hashlib.sha256(Path(v1_path).read_bytes()).hexdigest(),
           "protocolSha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(), "proxyHead": v1["proxy_head"], "cases": {}}
    for c in v1["cases"]:
        t = TICKER[c["case_id"]]
        base = v0["cases"][t]
        us = base["region"] == "US"
        scale = 1e9 if us else B.TN
        d = pd.Timestamp(base["informationDate"])
        qf = B.us_quarter_fields(B.us_records(t)) if us else {k: kr_qf.get(t, {}).get(k, {}) for k in ("rev", "op")}
        if us:
            last_rev = (B.last_quarter(qf, "rev", d)[1] or 0) / 1e9
            rep_obs = [x for x in obs(c) if x["status"] == "reported" and isinstance(x["value"], dict) and "revenue" in x["value"]]
            if rep_obs:                    # the issuer's same-day reported quarter (press release) is the comparable base
                last_rev = rep_obs[-1]["value"]["revenue"]
        else:
            ttm = B.ttm(qf, "rev", d)
            last_rev = ttm / B.TN if ttm else None
        rng = {k: v * scale for k, v in ebit_range(c["scenario_input"]).items()}
        st, why = state_v1(c, last_rev)
        ann = 4.0 if us else 1.0
        mc = base["marketCap"]
        pv, req = B.price_class(rng, mc, ann)
        dec = B.decide(st, pv, d, base["region"])
        realized = base["realizedTargetEbit"]
        basket = None
        if t in B.KR_BASKET:
            bs = pd.DataFrame(p410["states"][B.KR_BASKET[t]])
            bs["date"] = pd.to_datetime(bs["date"])
            r0 = bs[bs.date <= pd.Timestamp(c["event_date"])].iloc[-1]
            basket = {"date": str(r0.date.date()), "economicState": r0.economicState, "priceVsEconomics": r0.priceVsEconomics, "decision": r0.decision}
        stock = us_px[t] if us else data["prices"][t]["Close"]
        bench = spy if us else kodex
        rep["cases"][t] = {
            "caseId": c["case_id"], "eventDate": c["event_date"], "entryDate": c["entry_date"], "financialTarget": c["financial_target"],
            "proxy": {k: base["proxy"][k] for k in ("state", "priceVsEconomics", "decision", "relativeWidth", "coversRealized")},
            "proxyRange": base["proxy"]["range"],
            "basket410AtEventDate": basket,
            "economicV0": {k: base["economic"][k] for k in ("state", "priceVsEconomics", "decision", "relativeWidth", "coversRealized")},
            "economicV1": {"range": rng, "state": st, "stateBasis": why, "lastComparableRevenue": last_rev, "priceVsEconomics": pv, "decision": dec,
                           "relativeWidth": B.width(rng), "coversRealized": B.covers(rng, realized)},
            "marketCap": mc, "marketCapBasis": base["marketCapBasis"], "requiredAnnualNetEarnings": mc / B.REQ_MULT if mc else None,
            "valuationReading": valuation(mc, rng["mid"], ann, 0.14 if t == "NVDA" else 0.25),
            "realizedTargetEbit": realized, "realizedSource": base["realizedSource"],
            "returnsSessions": base["returns"], "returnsCalendar": cal_returns(stock, bench, c["entry_date"]),
            "unknown": c["unknown"]}
    Path(out).write_text(json.dumps(P._clean(rep), ensure_ascii=False, indent=1, default=str))
    return rep


if __name__ == "__main__":
    main(*sys.argv[1:6])
