"""fundamental-expectation-gap-v1 (Phase 7): MEEF-v1 valuation of eight Korean companies as of 2026-12-07.

  python analysis.py [out.json]

Reads only git objects on origin/signal-history (DART raw statements, KRX prices, KODEX 200 benchmark) and the
frozen protocol.json. Every rule is in protocol.json; this file only executes it.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REF = "origin/signal-history"
TN = 1e12
TAX = 0.24
G = 0.03
RATES = (0.08, 0.10, 0.12)
SC = ("bear", "base", "bull")
LGES, LGES_STAKE = "373220.KS", 0.766
PREF = {"005930.KS": "005935.KS"}
RC = {"11013": 1, "11012": 2, "11014": 3, "11011": 4}
CASH_IDS = {"ifrs-full_CashAndCashEquivalents", "ifrs-full_ShorttermDepositsNotClassifiedAsCashEquivalents", "ifrs-full_CurrentInvestments"}
DEBT_IDS = {"ifrs-full_CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", "ifrs-full_LongtermBorrowings", "ifrs-full_ShorttermBorrowings",
            "ifrs-full_NoncurrentPortionOfNoncurrentBondsIssued", "ifrs-full_CurrentPortionOfNoncurrentBondsIssued", "ifrs-full_BondsIssued",
            "ifrs-full_CurrentLeaseLiabilities", "ifrs-full_NoncurrentLeaseLiabilities", "ifrs-full_LeaseLiabilities"}


def git_bytes(path):
    return subprocess.run(["git", "-C", str(ROOT), "show", f"{REF}:{path}"], capture_output=True, check=True).stdout


def jsonl(path):
    return [json.loads(x) for x in gzip.open(io.BytesIO(git_bytes(path)), "rt").read().split("\n") if x.strip()]


def num(s):
    try:
        return float(str(s).replace(",", ""))
    except (TypeError, ValueError):
        return None


def first(rows, ids, sj, field="thstrm_amount"):
    for r in rows:
        if r["account_id"] in ids and r["sj_div"] in sj:
            v = num(r.get(field))
            if v is not None:
                return v
    return None


def load_statements(tickers):
    out = {}
    for y in range(2019, 2027):
        for r in jsonl(f"ledger/fundamentals/kr-raw/raw-{y}.jsonl.gz"):
            if r["ticker"] not in tickers or r["fsDiv"] != "CFS":
                continue
            R, q = r["rows"], RC[r["reportCode"]]
            IS = ("IS", "CIS")
            d = {"availableFrom": r["availableFrom"], "receipt": r["receiptNos"],
                 "revQ": first(R, {"ifrs-full_Revenue"}, IS), "opQ": first(R, {"dart_OperatingIncomeLoss"}, IS),
                 "revYtd": first(R, {"ifrs-full_Revenue"}, IS, "thstrm_add_amount"), "opYtd": first(R, {"dart_OperatingIncomeLoss"}, IS, "thstrm_add_amount"),
                 "ocf": first(R, {"ifrs-full_CashFlowsFromUsedInOperatingActivities"}, ("CF",)),
                 "capex": first(R, {"ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "ifrs-full_PurchaseOfPropertyPlantAndEquipment"}, ("CF",)),
                 "intang": first(R, {"ifrs-full_PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities"}, ("CF",)),
                 "cash": sum(num(x["thstrm_amount"]) or 0 for x in R if x["sj_div"] == "BS" and x["account_id"] in CASH_IDS),
                 "debt": sum(num(x["thstrm_amount"]) or 0 for x in R if x["sj_div"] == "BS" and x["account_id"] in DEBT_IDS)}
            for key in ("capex", "intang"):      # C1: purchases are outflows; DART stores some years with the opposite sign
                if d[key] is not None:
                    d[key] = abs(d[key])
            if q == 4:
                d["revFY"], d["opFY"] = d["revQ"], d["opQ"]
            out[(r["ticker"], y, q)] = d
    return out


def history(st, t):
    """FY2019-2025 annual rows plus 2026 quarters."""
    fy = {}
    for y in range(2019, 2026):
        d = st.get((t, y, 4))
        if d and d["revFY"] and d["opFY"] is not None:
            fy[y] = {k: d[k] for k in ("revFY", "opFY", "ocf", "capex", "intang")}
    q26 = {q: st[(t, 2026, q)] for q in (1, 2, 3) if (t, 2026, q) in st}
    return fy, q26


def residual(a, b):
    """LG Chem consolidated minus LG Energy Solution, row by row; None where either side is missing."""
    out = {}
    for y in set(a) & set(b):
        out[y] = {k: (a[y][k] - b[y][k]) if (a[y].get(k) is not None and b[y].get(k) is not None) else None for k in a[y]}
    return out


def k_rate(fy):
    ys = [y for y, d in fy.items() if d["ocf"] is not None and d["capex"] is not None]
    rev = sum(fy[y]["revFY"] for y in ys)
    reinv = sum(fy[y]["capex"] + (fy[y]["intang"] or 0) - (fy[y]["ocf"] - (1 - TAX) * fy[y]["opFY"]) for y in ys)
    return max(reinv / rev, 0.01) if rev else None, ys, (reinv / rev if rev else None)


def norm_margins(fy):
    ms = [fy[y]["opFY"] / fy[y]["revFY"] for y in sorted(fy)]
    H, L = float(np.mean(ms)), fy[2025]["opFY"] / fy[2025]["revFY"]
    return {"H": H, "L": L, "years": sorted(fy), "bear": min(H, L), "base": (H + L) / 2, "bull": max(H, L)}


def fcff(op, rev, k):
    return (op * (1 - TAX) if op > 0 else op) - k * rev


def value_path(path, k, r, netcash):
    pv = sum(fcff(p["op"], p["rev"], k) / (1 + r) ** (i + 1) for i, p in enumerate(path))
    f5 = fcff(path[-1]["op"], path[-1]["rev"], k)
    tv = max(0.0, f5 * (1 + G) / (r - G)) / (1 + r) ** 5
    return max(0.0, pv + tv + netcash), {"pvExplicit": pv, "pvTerminal": tv, "fcff2031": f5}


def build_path(R0, sc, i, m_norm, gl):
    rev, path = R0, []
    for y in ("2027", "2028", "2029"):
        rev = rev * (1 + sc["growth"][y][i])
        path.append({"year": int(y), "rev": rev, "margin": sc["margin"][y][i]})
    m30 = (sc["margin"]["2029"][i] + m_norm) / 2
    for y, m in ((2030, m30), (2031, m_norm)):
        rev = rev * (1 + gl)
        path.append({"year": y, "rev": rev, "margin": m})
    for p in path:
        p["op"] = p["rev"] * p["margin"]
    return path


def implied_persistence(mc, fa, fn, netcash, r=0.10):
    def V(D):
        D0 = int(np.floor(D))
        pv = sum(fa / (1 + r) ** t for t in range(1, D0 + 1))
        tail = max(0.0, fn * (1 + G) / (r - G)) / (1 + r) ** D0 if fn * (1 + G) / (r - G) > 0 else 0.0
        return pv + tail + netcash
    v0, v50 = V(0), V(50)
    if fa >= fn:
        if mc < v0:
            return {"status": "BELOW_NORMAL", "years": 0.0, "mcOverValueAtImmediateNormalisation": mc / v0 if v0 else None}
        if mc > v50:
            return {"status": "ABOVE_RUN_RATE", "years": None, "mcOverValueRunRate50y": mc / v50 if v50 else None}
    else:
        if mc > v0:
            return {"status": "ABOVE_NORMAL_REQUIRED", "years": 0.0, "mcOverValueAtImmediateNormalisation": mc / v0 if v0 else None}
        if mc < v50:
            return {"status": "WORSE_THAN_50Y_OF_RUN_RATE", "years": None}
    prev = v0
    for D in range(1, 51):
        cur = V(D)
        if (prev - mc) * (cur - mc) <= 0:
            return {"status": "SOLVED", "years": D - 1 + (mc - prev) / (cur - prev) if cur != prev else D}
        prev = cur
    return {"status": "UNSOLVED", "years": None}


def m_factor(h, r):
    a = (1 + h) / (1 + r)
    return sum(a ** t for t in range(1, 6)) + a ** 5 * (1 + G) / (r - G)


def classify(mc, v, structural=False):
    bear, base, bull = v["bear"], v["base"], v["bull"]
    if structural:
        return "HOLD_STRUCTURAL"
    if bear <= 0 or (bear > 0 and bull / bear > 4):
        wide = True
    else:
        wide = False
    if mc <= 0.80 * base and bear > 0 and not wide:
        return "LONG"
    if mc >= bull:
        return "AVOID"
    if mc >= 1.25 * base and not wide:
        return "UNDERWEIGHT"
    return "HOLD"


def prices():
    rows = []
    for y in (2025, 2026):
        rows += jsonl(f"ledger/prices/kr/krx-prices-{y}.jsonl.gz")
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    return df


def market_proxy(df):
    """Cap-weighted daily return of every KRX common line in the ledger (KODEX 200 proxy past 2026-09-15)."""
    d = df.sort_values(["ticker", "date"]).copy()
    d["cap"] = d["close"] * d["listedShares"]
    d["ret"] = d.groupby("ticker")["close"].pct_change()
    d["w"] = d.groupby("ticker")["cap"].shift(1)
    d = d.dropna(subset=["ret", "w"])
    d = d[d["ret"].abs() < 0.35]
    r = d.groupby("date").apply(lambda x: np.average(x["ret"], weights=x["w"]), include_groups=False)
    return (1 + r).cumprod()


def main(out):
    proto = json.loads((HERE / "protocol.json").read_text())
    tick = [c["ticker"] for c in proto["selection"]["companies"]]
    st = load_statements(set(tick) | {LGES})
    px = prices()
    last = px["date"].max()
    if str(last.date()) != "2026-12-01":
        raise SystemExit(f"PRICE_SESSION_MOVED {last.date()}")
    close = px[px.date == last].set_index("ticker")
    proxy = market_proxy(px)
    bench = pd.DataFrame(jsonl("ledger/benchmarks/069500.KS.jsonl.gz"))
    bench["date"] = pd.to_datetime(bench["date"])
    bench = bench.set_index("date")["close"]
    overlap = pd.concat([proxy.pct_change(), bench.pct_change()], axis=1, join="inner").dropna()
    proxyCheck = {"sessions": len(overlap), "dailyCorrelation": float(overlap.corr().iloc[0, 1]),
                  "cumulativeProxy": float((1 + overlap.iloc[:, 0]).prod() - 1), "cumulativeKodex200": float((1 + overlap.iloc[:, 1]).prod() - 1)}
    rep = {"studyId": proto["studyId"], "asOf": proto["asOf"], "priceSession": str(last.date()),
           "protocolSha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
           "factsSha256": hashlib.sha256((HERE / "inputs/public-facts-20261207.json").read_bytes()).hexdigest(),
           "marketProxyCheck": proxyCheck, "companies": {}}
    fy_lges, q_lges = history(st, LGES)
    for c in proto["selection"]["companies"]:
        t, ind = c["ticker"], c["industry"]
        sc = proto["scenarios"][t]
        fy, q26 = history(st, t)
        q3 = q26[3]
        netcash = q3["cash"] - q3["debt"]
        mc = close.loc[t, "close"] * close.loc[t, "listedShares"]
        if t in PREF:
            mc += close.loc[PREF[t], "close"] * close.loc[PREF[t], "listedShares"]
        structural, sub = False, None
        quarters = {q: {"rev": q26[q]["revQ"], "op": q26[q]["opQ"]} for q in q26}
        if t == "051910.KS":
            fy = residual(fy, fy_lges)
            fy = {y: d for y, d in fy.items() if d["revFY"] and d["opFY"] is not None}
            quarters = {q: {"rev": q26[q]["revQ"] - q_lges[q]["revQ"], "op": q26[q]["opQ"] - q_lges[q]["opQ"]} for q in q26}
            lq = q_lges[3]
            lges_mc = close.loc[LGES, "close"] * close.loc[LGES, "listedShares"]
            stake = LGES_STAKE * lges_mc
            netcash = netcash - (lq["cash"] - lq["debt"])
            structural = stake > mc
            sub = {"lgesMarketCap": lges_mc / TN, "stake": LGES_STAKE, "stakeValue": stake / TN, "parentMarketCap": mc / TN,
                   "netCashExLges": netcash / TN,
                   "impliedResidualEquity": (mc - stake) / TN, "impliedResidualEnterpriseValue": (mc - stake - netcash) / TN,
                   "note": "LGES stake at market; exchangeable bonds and the 2025-26 PRS obligations on LGES shares are not netted (amounts not in the store)."}
        q3r, q3o = quarters[3]["rev"], quarters[3]["op"]
        ytd_rev = sum(quarters[q]["rev"] for q in (1, 2, 3))
        ytd_op = sum(quarters[q]["op"] for q in (1, 2, 3))
        # Q4 rule
        q4 = {}
        for i, s in enumerate(SC):
            if ind == "SEMI":
                share = 1.0 if t == "000660.KS" else 0.6
                rv = q3r * (1 + (0.05, 0.10, 0.15)[i] * share)
                q4[s] = (rv, q3o + rv - q3r)
            elif t == "042660.KS":
                q4[s] = (ytd_rev / 3, ytd_rev / 3 * ytd_op / ytd_rev)
            elif t in ("011780.KS", "051910.KS"):
                q4[s] = (q3r, q3r * ytd_op / ytd_rev)
            else:
                q4[s] = (q3r, q3o)
        nm = norm_margins(fy)
        k, kyears, kraw = k_rate(fy)
        vals, paths = {}, {}
        for i, s in enumerate(SC):
            R0 = ytd_rev + q4[s][0]
            path = build_path(R0, sc, i, nm[s], sc["longRunGrowth"])
            paths[s] = {"fy2026E": {"rev": R0 / TN, "op": (ytd_op + q4[s][1]) / TN},
                        "path": [{"year": p["year"], "rev": p["rev"] / TN, "margin": p["margin"], "op": p["op"] / TN, "fcff": fcff(p["op"], p["rev"], k) / TN} for p in path]}
            for r in RATES:
                v, parts = value_path(path, k, r, netcash)
                if t == "051910.KS":
                    v = v + stake
                vals[(s, r)] = (v, parts)
        V = {f"r{int(r*100)}": {s: vals[(s, r)][0] / TN for s in SC} for r in RATES}
        cls = {rk: classify(mc / TN, V[rk], structural) for rk in V}
        fa = fcff(q3o * 4, q3r * 4, k)
        fn = fcff(paths["base"]["path"][-1]["op"] * TN, paths["base"]["path"][-1]["rev"] * TN, k)
        mc_eq = mc - (stake if t == "051910.KS" else 0.0)
        ip = implied_persistence(mc_eq, fa, fn, netcash)
        fy26 = fcff(paths["base"]["fy2026E"]["op"] * TN, paths["base"]["fy2026E"]["rev"] * TN, k)
        codex = {f"h{int(h*100)}_r{int(r*100)}": mc_eq / m_factor(h, r) / TN for h in (0.10, 0.20) for r in RATES}
        rep["companies"][t] = {
            "name": c["name"], "industry": ind, "marketCap": mc / TN, "close": float(close.loc[t, "close"]), "netCash": netcash / TN,
            "q3_2026": {"rev": q3r / TN, "op": q3o / TN, "margin": q3o / q3r, "availableFrom": q3["availableFrom"], "receipt": q3["receipt"]},
            "nineMonths2026": {"rev": ytd_rev / TN, "op": ytd_op / TN},
            "history": {str(y): {"rev": d["revFY"] / TN, "op": d["opFY"] / TN, "margin": d["opFY"] / d["revFY"]} for y, d in sorted(fy.items())},
            "normalisedMargin": nm, "netReinvestmentRate": {"k": k, "raw": kraw, "years": kyears},
            "scenarios": paths, "value": V, "valueOverMarketCap": {rk: {s: V[rk][s] / (mc / TN) for s in SC} for rk in V},
            "classMEEF": cls, "registeredClass": cls["r10"],
            "runRateFcff": fa / TN, "normalisedFcffBase2031": fn / TN, "fy2026EFcffBase": fy26 / TN,
            "impliedPersistence": ip, "codexRequiredBaseFcfe": codex,
            "subsidiary": sub,
            "_sens": {"fy": fy, "sc": sc, "q4": q4, "ytd": (ytd_rev, ytd_op), "netcash": netcash, "mc": mc, "nm": nm, "k": k,
                      "stake": stake if t == "051910.KS" else 0.0}}
    # POST_COMPUTATION_SENSITIVITY: never changes the registered class
    ks = {}
    for t, c in rep["companies"].items():
        ks.setdefault(c["industry"], []).append(c["_sens"]["k"])
    for t, c in rep["companies"].items():
        x = c.pop("_sens")
        peer_k = float(np.median(ks[c["industry"]]))
        out_s = {}
        for label, kk, norm in (("peerMedianK", peer_k, None), ("normalisedAtFY2025Margin", x["k"], x["nm"]["L"]),
                                ("both", peer_k, x["nm"]["L"])):
            vv = {}
            for i, s_ in enumerate(SC):
                path = build_path(x["ytd"][0] + x["q4"][s_][0], x["sc"], i, x["nm"][s_] if norm is None else norm, x["sc"]["longRunGrowth"])
                vv[s_] = (value_path(path, kk, 0.10, x["netcash"])[0] + x["stake"]) / TN
            out_s[label] = {"k": kk, "value_r10": vv, "classIfApplied": classify(x["mc"] / TN, vv, c["classMEEF"]["r10"] == "HOLD_STRUCTURAL")}
        c["postComputationSensitivity"] = out_s
    # approach B: 12-1 month relative momentum vs the cap-weighted proxy
    out_b = {}
    flags = proto.get("bFlags", {})
    for t in tick:
        s = px[px.ticker == t].set_index("date")["close"]
        a, b = pd.Timestamp("2025-12-01"), pd.Timestamp("2026-11-02")
        sa, sb = s[s.index >= a].iloc[0], s[s.index >= b].iloc[0]
        pa, pb = proxy[proxy.index >= a].iloc[0], proxy[proxy.index >= b].iloc[0]
        rel = (sb / sa) - (pb / pa)
        f = flags.get(t, {})
        neg = f.get("outlookNegative") or f.get("missedConsensus")
        b_cls = "LONG" if rel > 0 and not f.get("outlookNegative") else ("AVOID" if rel < 0 and neg else "HOLD")
        out_b[t] = {"rel12m1": float(rel), "stock12m1": float(sb / sa - 1), "proxy12m1": float(pb / pa - 1), "flags": f, "classB": b_cls}
    rep["approachB"] = out_b
    Path(out).write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=lambda o: o if not isinstance(o, (np.floating, np.integer)) else o.item()))
    return rep


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else HERE / "results" / "result.json")
