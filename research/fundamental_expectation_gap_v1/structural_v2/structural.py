"""fundamental-expectation-gap-v1 / structural-v2: post-outcome structural reverse valuation (SK hynix, Samsung Heavy).

  python structural.py [--kodex-dir DIR] [out.json]

Reads ledger bytes only through `git show <pinned commit>:<path>` and checks every blob SHA against registration.json.
The official KODEX 200 issuer files are optional (not redistributed); without them the A-benchmark section reads
DATA_UNAVAILABLE_IN_THIS_ENVIRONMENT. MEEF-v1 files are read, never written.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import math
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
V1 = HERE.parent
ROOT = HERE.parents[2]
REG = json.loads((HERE / "registration.json").read_text())
PIN = REG["source"]["signalHistoryCommit"]
TN = 1e12
TAX = 0.24
HORIZON = 60          # explicit years before the terminal value


# ---------------------------------------------------------------- pinned source
def blob(path: str) -> bytes:
    sha = subprocess.run(["git", "-C", str(ROOT), "rev-parse", f"{PIN}:{path}"], capture_output=True, text=True, check=True).stdout.strip()
    if sha != REG["source"]["blobs"].get(path):
        raise SystemExit(f"SOURCE_BLOB_MOVED {path} {sha}")
    return subprocess.run(["git", "-C", str(ROOT), "show", f"{PIN}:{path}"], capture_output=True, check=True).stdout


def jsonl(path: str) -> list[dict]:
    return [json.loads(x) for x in gzip.open(io.BytesIO(blob(path)), "rt").read().split("\n") if x.strip()]


def num(s):
    try:
        return float(str(s).replace(",", ""))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- valuation primitives (tested in check_structural.py)
def nopat(op: float) -> float:
    return op * (1 - TAX) if op > 0 else op


def fcff(rev: float, margin: float, k: float) -> float:
    return nopat(rev * margin) - k * rev


def pv(flows: list[float], tv: float, r: float) -> float:
    """Value at t=0 of flows at t=1..n plus a terminal value stated at t=n."""
    n = len(flows)
    return sum(f / (1 + r) ** (t + 1) for t, f in enumerate(flows)) + tv / (1 + r) ** n


def value_at(flows: list[float], tv: float, r: float, h: int) -> float:
    """Value at t=h of the flows after h (h <= len(flows))."""
    return pv(flows[h:], tv, r)


def terminal(last_flow: float, r: float, g: float) -> float:
    return max(0.0, last_flow * (1 + g) / (r - g))


def breakeven_duration(ev: float, f_high: float, f_norm: float, r: float, g: float) -> dict:
    """Discounted break-even T: f_high for T years, then a perpetuity whose first flow f_norm arrives at T+1 and grows g.

    V(T) = A + (B - A) x, A = f_high/r, B = f_norm/(r-g), x = (1+r)^-T. V rises with T iff A > B, i.e. f_high > r*f_norm/(r-g).
    """
    A, B = f_high / r, max(0.0, f_norm / (r - g))
    out = {"increasingInT": A > B, "valueImmediateNormal": B, "valuePerpetualRunRate": A}
    if abs(A - B) < 1e-12:
        return {**out, "status": "FLAT", "years": None}
    x = (ev - A) / (B - A)
    if 0 < x <= 1:
        return {**out, "status": "SOLVED", "years": -math.log(x) / math.log(1 + r)}
    if A > B:
        return {**out, "status": "BELOW_IMMEDIATE_NORMAL" if ev < B else "ABOVE_PERPETUAL_RUN_RATE", "years": 0.0 if ev < B else None}
    return {**out, "status": "ABOVE_IMMEDIATE_NORMAL" if ev > B else "BELOW_PERPETUAL_RUN_RATE", "years": 0.0 if ev > B else None}


def bisect(fn, lo: float, hi: float, target: float, it: int = 200) -> float:
    flo, fhi = fn(lo) - target, fn(hi) - target
    if flo * fhi > 0:
        raise ValueError("NOT_BRACKETED")
    for _ in range(it):
        mid = (lo + hi) / 2
        fm = fn(mid) - target
        if flo * fm <= 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


def required_margin_immediate(ev: float, rev_level: float, k: float, r: float, g: float) -> float:
    """Normal margin such that a perpetuity starting at t=1 at a STATED time-zero revenue level equals ev (positive-OP branch)."""
    return (ev * (r - g) / rev_level + k) / (1 - TAX)


# ---------------------------------------------------------------- SK hynix: price x volume x cost
def hynix_flows(R0, m0, T: int, h, d, k, g):
    """High phase T years at margin m0, revenue +h a year; then price per bit -d against cost: m_n = 1-(1-m0)/(1-d)."""
    mn = 1 - (1 - m0) / (1 - d)
    flows, rev = [], R0
    for t in range(1, HORIZON + 1):
        if t <= T:
            rev = rev * (1 + h)
            flows.append(fcff(rev, m0, k))
        else:
            rev = rev * (1 + h) * (1 - d) if t == T + 1 else rev * (1 + g)
            flows.append(fcff(rev, mn, k))
    return flows, mn


def hynix_ev(R0, m0, T: float, h, d, k, r, g) -> float:
    lo, hi = math.floor(T), math.ceil(T)
    def at(n):
        fl, _ = hynix_flows(R0, m0, n, h, d, k, g)
        return pv(fl, terminal(fl[-1], r, g), r)
    return at(lo) if lo == hi else at(lo) + (T - lo) * (at(hi) - at(lo))


def hynix_breakeven_d(ev, R0, m0, T, h, k, r, g) -> dict:
    f = lambda d: hynix_ev(R0, m0, T, h, d, k, r, g)
    v0, v1 = f(0.0), f(0.98)
    if v0 < ev:
        return {"status": "NEEDS_PRICE_ABOVE_CURRENT_AFTER_T", "d": None, "m_n": None}
    if v1 > ev:
        return {"status": "ANY_DECLINE_TOLERATED", "d": 0.98, "m_n": 1 - (1 - m0) / 0.02}
    d = bisect(f, 0.0, 0.98, ev)
    return {"status": "SOLVED", "d": d, "m_n": 1 - (1 - m0) / (1 - d)}


# ---------------------------------------------------------------- Samsung Heavy: backlog conversion
def shi_flows(R0, backlog, m_b, Rn_mult, p, c, k, g):
    mn = 1 - (1 - m_b) * (1 + c) / (1 + p)
    Rn = Rn_mult * R0
    flows, left, rows = [], backlog, []
    for t in range(1, HORIZON + 1):
        if left > 0:
            fb = min(R0, left) / R0                 # share of the year still served from backlog
            left -= R0
            rev_b, rev_n = fb * R0, (1 - fb) * Rn
            f = fcff(rev_b, m_b, k) + fcff(rev_n, mn, k) if rev_n > 0 else fcff(rev_b, m_b, k)
            rev, op = rev_b + rev_n, rev_b * m_b + rev_n * mn
        else:
            rev = Rn * (1 + g) ** max(0, t - 1 - math.ceil(backlog / R0))
            f, op = fcff(rev, mn, k), rev * mn
        flows.append(f)
        rows.append({"year": t, "rev": rev, "op": op, "fcff": f})
    return flows, mn, rows


def shi_ev(R0, backlog, m_b, Rn_mult, p, c, k, r, g) -> float:
    fl, _, _ = shi_flows(R0, backlog, m_b, Rn_mult, p, c, k, g)
    return pv(fl, terminal(fl[-1], r, g), r)


# ---------------------------------------------------------------- holding scenarios
def holding_return(flows, tv, r, net_cash, equity0, h: int) -> dict:
    """Price converges to the scenario value at h; all FCFF to h is paid out or held as cash (no reinvestment return)."""
    wealth = value_at(flows, tv, r, h) + net_cash + sum(flows[:h])
    ann = (wealth / equity0) ** (1 / h) - 1 if wealth > 0 else -1.0
    return {"years": h, "annualised": ann, "wealthOverEquity0": wealth / equity0, "assumption": "CONVERGENCE_TO_SCENARIO_VALUE_AT_H"}


# ---------------------------------------------------------------- underweight accounting (scorecard proposal)
def underweight_excess(w_index: float, scale: float, r_stock: float, r_rest: float, cost_rate: float) -> float:
    """Excess return vs the index of a direct-holding book that keeps `scale` x the stock's index weight and moves the
    rest pro rata into the other constituents. cost_rate is charged on the traded notional (both legs)."""
    moved = w_index * (1 - scale)
    return moved * (r_rest - r_stock) - cost_rate * 2 * moved


# ---------------------------------------------------------------- data
RC = {"11013": 1, "11012": 2, "11014": 3, "11011": 4}


def statements(tickers):
    out = {}
    for y in range(2019, 2027):
        for r in jsonl(f"ledger/fundamentals/kr-raw/raw-{y}.jsonl.gz"):
            if r["ticker"] in tickers and r["fsDiv"] == "CFS":
                out[(r["ticker"], y, RC[r["reportCode"]])] = r
    return out


def acct(rec, ids, sj=("BS",), field="thstrm_amount"):
    ids = {ids} if isinstance(ids, str) else set(ids)
    vals = [num(x.get(field)) for x in rec["rows"] if x["account_id"] in ids and x["sj_div"] in sj]
    vals = [v for v in vals if v is not None]
    return vals[0] if vals else 0.0


def latest_shares(ticker):
    rows = [r for r in jsonl("ledger/fundamentals/kr/shares.jsonl.gz") if r["ticker"] == ticker]
    rows.sort(key=lambda r: (r["fiscalYear"], {"11013": 1, "11012": 2, "11014": 3, "11011": 4}[r["reportCode"]]))
    return rows[-1]


def price_rows(ticker):
    rows = []
    for y in range(2019, 2027):
        rows += [x for x in jsonl(f"ledger/prices/kr/krx-prices-{y}.jsonl.gz") if x["ticker"] == ticker]
    return sorted(rows, key=lambda x: x["date"])


def empirical_downside(rows):
    """Worst trailing-252-session return and max drawdown on as-traded closes, skipping windows that span a
    listed-share change above 5% (rights issues / reductions make as-traded closes non-comparable)."""
    closes = [x["close"] for x in rows]
    shares = [x["listedShares"] for x in rows]
    breaks = {i for i in range(1, len(rows)) if shares[i - 1] and abs(shares[i] / shares[i - 1] - 1) > 0.05}
    worst, wd = None, None
    for i in range(252, len(rows)):
        if any(j in breaks for j in range(i - 251, i + 1)):
            continue
        ret = closes[i] / closes[i - 252] - 1
        if worst is None or ret < worst:
            worst, wd = ret, rows[i]["date"]
    peak, mdd = closes[0], 0.0
    for i, c in enumerate(closes):
        if i in breaks:
            peak = c
        peak = max(peak, c)
        mdd = min(mdd, c / peak - 1)
    return {"worstTrailing252": worst, "worstWindowEnd": wd, "maxDrawdown": mdd, "from": rows[0]["date"], "to": rows[-1]["date"],
            "shareChangeBreaks": [rows[i]["date"] for i in sorted(breaks)]}


# ---------------------------------------------------------------- official KODEX 200 (optional, not redistributed)
def kodex_official(kdir: Path | None):
    reg = REG["source"]["officialKodex200"]["files"]
    if kdir is None or not (kdir / "prices.xls").exists():
        return {"status": "DATA_UNAVAILABLE_IN_THIS_ENVIRONMENT"}
    for name, f in (("prices", "prices.xls"), ("distributions", "dist.xls")):
        if hashlib.sha256((kdir / f).read_bytes()).hexdigest() != reg[name]["sha256"]:
            return {"status": "ISSUER_FILE_HASH_MISMATCH", "file": f}
    import xlrd  # noqa: PLC0415  (optional dependency, not in requirements)
    s = xlrd.open_workbook(str(kdir / "prices.xls")).sheet_by_index(0)
    px = {}
    for i in range(4, s.nrows):
        v = s.row_values(i)
        if str(v[0]).isdigit() and v[1] and v[5]:
            d = f"{v[0][:4]}-{v[0][4:6]}-{v[0][6:]}"
            px[d] = (float(v[1]), float(v[5]))
    t = xlrd.open_workbook(str(kdir / "dist.xls")).sheet_by_index(0)
    by_record = {}
    for i in range(3, t.nrows):
        v = t.row_values(i)
        if str(v[0]).isdigit():
            rec = f"{v[0][:4]}-{v[0][4:6]}-{v[0][6:]}"
            by_record[rec] = by_record.get(rec, 0.0) + float(v[3])
    close, n = total_return_index({d: x[0] for d, x in px.items()}, by_record)
    nav, _ = total_return_index({d: x[1] for d, x in px.items()}, by_record)
    return {"status": "OK", "close": close, "nav": nav, "sessions": sorted(px), "distributions": n}


def total_return_index(level: dict, cash_by_record_date: dict):
    """Price level with cash reinvested at the close of the ex-date = the last session strictly before the record date."""
    sessions = sorted(level)
    ex = {}
    for rec, cash in cash_by_record_date.items():
        prior = [x for x in sessions if x < rec]
        if prior:
            ex[prior[-1]] = ex.get(prior[-1], 0.0) + cash
    idx, lv, prev = {}, 1.0, None
    for d in sessions:
        if prev is not None:
            lv *= (level[d] + ex.get(d, 0.0)) / prev
        idx[d], prev = lv, level[d]
    return idx, len(ex)


def window(idx: dict, a: str, b: str):
    ks = sorted(idx)
    sa = [k for k in ks if k >= a][0]
    sb = [k for k in ks if k <= b][-1]
    return idx[sb] / idx[sa] - 1, sa, sb


# ---------------------------------------------------------------- main
def main(out: Path, kdir: Path | None):
    v1 = json.loads((V1 / "results" / "result.json").read_text())
    hx, sh = REG["skHynix"], REG["samsungHeavy"]
    st = statements({"000660.KS", "010140.KS"})
    res = {"studyId": REG["studyId"], "evidenceClass": REG["evidenceClass"], "sourceCommit": PIN,
           "registrationSha256": hashlib.sha256((HERE / "registration.json").read_bytes()).hexdigest(),
           "factsSha256": hashlib.sha256((HERE / "inputs" / "structural-facts-20261201.json").read_bytes()).hexdigest(),
           "v1ResultSha256": hashlib.sha256((V1 / "results" / "result.json").read_bytes()).hexdigest(),
           "priceSession": REG["timestamps"]["priceSession"], "firms": {}}

    # ---------- bridges
    bridges = {}
    for t in ("000660.KS", "010140.KS"):
        q3 = st[(t, 2026, 3)]
        prow = [x for x in price_rows(t) if x["date"] == res["priceSession"]][0]
        sh_rec = latest_shares(t)
        cash = sum(acct(q3, i) for i in ("ifrs-full_CashAndCashEquivalents", "ifrs-full_ShorttermDepositsNotClassifiedAsCashEquivalents", "ifrs-full_CurrentInvestments"))
        debt_ids = ("ifrs-full_CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", "ifrs-full_ShorttermBorrowings", "ifrs-full_CurrentPortionOfLongtermBorrowings",
                    "ifrs-full_LongtermBorrowings", "ifrs-full_NoncurrentPortionOfNoncurrentLoansReceived", "ifrs-full_NoncurrentPortionOfNoncurrentBondsIssued",
                    "ifrs-full_CurrentPortionOfNoncurrentBondsIssued", "ifrs-full_CurrentLeaseLiabilities", "ifrs-full_NoncurrentLeaseLiabilities")
        debt = sum(acct(q3, i) for i in debt_ids)
        v1_debt_missed = acct(q3, "ifrs-full_CurrentPortionOfLongtermBorrowings") + acct(q3, "ifrs-full_NoncurrentPortionOfNoncurrentLoansReceived")
        nci = acct(q3, "ifrs-full_NoncontrollingInterests")
        eq = prow["close"] * sh_rec["sharesOutstanding"]
        b = {"close": prow["close"], "listedShares": prow["listedShares"], "sharesOutstanding": sh_rec["sharesOutstanding"],
             "sharesSource": sh_rec["id"], "marketEquityListed": prow["close"] * prow["listedShares"] / TN, "marketEquity": eq / TN,
             "cash": cash / TN, "debt": debt / TN, "nci": nci / TN, "v1DebtItemsMissed": v1_debt_missed / TN,
             "ev": (eq + debt + nci - cash) / TN, "netCash": (cash - debt - nci) / TN,
             "v1": {"marketCap": v1["companies"][t]["marketCap"], "netCash": v1["companies"][t]["netCash"]}}
        if t == "000660.KS":
            b["nonOperating"] = {"longTermInvestments": acct(q3, "ifrs-full_NoncurrentInvestmentsOtherThanInvestmentsAccountedForUsingEquityMethod") / TN,
                                 "equityMethod": acct(q3, "ifrs-full_InvestmentAccountedForUsingEquityMethod") / TN,
                                 "note": "includes the Kioxia position (HX-6); fair value UNKNOWN; enters only the sensitivity"}
            b["declaredQ3Dividend"] = 20000 * sh_rec["sharesOutstanding"] / TN
            b["dividendNote"] = "20,000 KRW/share declared 2026-10-28 (HX-5); record/payment date not verified, so it is deducted only in the sensitivity"
            ocf = acct(q3, "ifrs-full_CashFlowsFromUsedInOperatingActivities", ("CF",))
            divrec = acct(q3, "ifrs-full_DividendsReceivedClassifiedAsOperatingActivities", ("CF",))
            capex = abs(acct(q3, ("ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",), ("CF",)))
            intang = abs(acct(q3, ("ifrs-full_PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities",), ("CF",)))
            rev9 = v1["companies"][t]["nineMonths2026"]["rev"] * TN
            op9 = v1["companies"][t]["nineMonths2026"]["op"] * TN
            b["reinvestment9M2026"] = {"capex": capex / TN, "intangibles": intang / TN, "ocf": ocf / TN, "dividendsReceivedInOcf": divrec / TN,
                                       "k_v1Method": (capex + intang - (ocf - (1 - TAX) * op9)) / rev9,
                                       "k_exDividendsReceived": (capex + intang - (ocf - divrec - (1 - TAX) * op9)) / rev9,
                                       "grossCapexIntensity": (capex + intang) / rev9}
        else:
            cl, ca = acct(q3, "ifrs-full_CurrentContractLiabilities"), acct(q3, "ifrs-full_CurrentContractAssets")
            b["contract"] = {"liabilities": cl / TN, "assets": ca / TN, "netLiability": (cl - ca) / TN,
                             "firmCommitmentAssets": (acct(q3, "dart_CurrentFirmCommitmentAsset") + acct(q3, "dart_NonCurrentFirmCommitmentAsset")) / TN,
                             "firmCommitmentLiabilities": (acct(q3, "dart_CurrentFirmCommitmentLiabilities") + acct(q3, "dart_NonCurrentFirmCommitmentLiabilities")) / TN}
            b["otherCurrentFinancialAssets"] = acct(q3, "ifrs-full_OtherCurrentFinancialAssets") / TN
            b["preferredCapital"] = acct(q3, "dart_IssuedCapitalOfPreferredStock") / TN
        bridges[t] = b

    # ---------- SK hynix
    t = "000660.KS"
    b = bridges[t]
    c1 = v1["companies"][t]
    R0, m0 = 4 * c1["q3_2026"]["rev"] * TN, c1["q3_2026"]["margin"]
    EV = b["ev"] * TN
    rng = hx["economicRange"]
    k0 = rng["k"]["base"]
    grid = {}
    for r in hx["grids"]["r"]:
        for g in hx["grids"]["g"]:
            grid[f"r{int(r*100)}_g{int(g*100)}"] = {
                f"T{T}": {f"h{int(h*100)}": hynix_breakeven_d(EV, R0, m0, T, h, k0, r, g) for h in hx["grids"]["h"]} for T in hx["grids"]["T"]}
    combo = {f"r{int(r*100)}_g{int(g*100)}": {f"R{m}": required_margin_immediate(EV, m * R0, k0, r, g) for m in hx["grids"]["revenueMultiple"]}
             for r in hx["grids"]["r"] for g in hx["grids"]["g"]}
    reinv = {}
    for k in hx["grids"]["k"]:
        reinv[f"k{k}"] = {"evBase": hynix_ev(R0, m0, rng["T"]["base"], rng["h"]["base"], 1 - (1 - m0) / (1 - rng["m_n"]["base"]), k, 0.10, 0.03) / TN,
                          "breakeven_d_T2_h7": hynix_breakeven_d(EV, R0, m0, 2, 0.07, k, 0.10, 0.03)}
    d_of = lambda mn: 1 - (1 - m0) / (1 - mn)
    def bear_base_k(T, h, mn):
        fl, _ = hynix_flows(R0, m0, int(T), h, d_of(mn), rng["k"]["base"], 0.03)
        return (pv(fl, terminal(fl[-1], 0.10, 0.03), 0.10) + b["netCash"] * TN) / TN
    # economic range -> value range (corners)
    corners = {}
    for name, (T, h, mn, k) in {"bear": (rng["T"]["low"], rng["h"]["low"], rng["m_n"]["low"], rng["k"]["high"]),
                                "base": (rng["T"]["base"], rng["h"]["base"], rng["m_n"]["base"], rng["k"]["base"]),
                                "bull": (rng["T"]["high"], rng["h"]["high"], rng["m_n"]["high"], rng["k"]["low"])}.items():
        fl, _ = hynix_flows(R0, m0, int(T), h, d_of(mn), k, 0.03)
        tv = terminal(fl[-1], 0.10, 0.03)
        corners[name] = {"T": T, "h": h, "m_n": mn, "d": d_of(mn), "k": k, "ev": pv(fl, tv, 0.10) / TN,
                         "equity": (pv(fl, tv, 0.10) + b["netCash"] * TN) / TN,
                         "normalFcffNegative": fl[-1] < 0,
                         "postRegistrationBearWithBaseK": bear_base_k(T, h, mn) if name == "bear" else None,
                         "holding": [holding_return(fl, tv, 0.10, b["netCash"] * TN, b["marketEquity"] * TN, H) for H in (1, 2, 3, 5)],
                         "fcff1to5": [f / TN for f in fl[:5]]}
    req_T = {}
    for mn in (0.19, 0.34, 0.49):
        f_high, f_norm = fcff(R0, m0, k0), fcff(R0 * (1 - d_of(mn)), mn, k0)
        req_T[f"m_n{mn}"] = breakeven_duration(EV, f_high, f_norm, 0.10, 0.03)
    sens = {"withNonOperatingAtCarrying": hynix_breakeven_d(EV - (b["nonOperating"]["longTermInvestments"] + b["nonOperating"]["equityMethod"]) * TN, R0, m0, 2, 0.07, k0, 0.10, 0.03),
            "deductDeclaredQ3Dividend": hynix_breakeven_d(EV + b["declaredQ3Dividend"] * TN, R0, m0, 2, 0.07, k0, 0.10, 0.03),
            "v1ListedSharesBridge": hynix_breakeven_d((b["marketEquityListed"] - b["netCash"]) * TN, R0, m0, 2, 0.07, k0, 0.10, 0.03)}
    res["firms"][t] = {"name": "SK hynix", "bridge": b, "timeZero": {"R0": R0 / TN, "m0": m0, "costRatio": 1 - m0, "runRateFcff_k0": fcff(R0, m0, k0) / TN,
                                                                    "evOverRunRateFcff_multiple": EV / fcff(R0, m0, k0)},
                       "requiredPriceDecline": grid, "requiredNormalMarginImmediate": combo, "reinvestmentBurden": reinv,
                       "requiredDurationAtMn": req_T, "economicCorners": corners, "bridgeSensitivity": sens,
                       "empiricalDownside": empirical_downside(price_rows(t))}

    # ---------- Samsung Heavy
    t = "010140.KS"
    b = bridges[t]
    c1 = v1["companies"][t]
    R0 = 4 * c1["q3_2026"]["rev"] * TN
    EV = b["ev"] * TN
    rng = sh["economicRange"]
    fx0 = sh["observable"]["krwPerUsd"]
    Bk = lambda fx: sh["observable"]["backlogUsd"] * 1e9 * fx
    kk = rng["k"]["base"]
    req_mn = {}
    for r in sh["grids"]["r"]:
        for g in sh["grids"]["g"]:
            row = {}
            for Rm in sh["grids"]["R_n"]:
                f = lambda mn, Rm=Rm, r=r, g=g: shi_ev(R0, Bk(fx0), rng["m_b"]["base"], Rm, 1 / (1 - mn) * (1 - rng["m_b"]["base"]) - 1, 0.0, kk, r, g)
                try:
                    row[f"R{Rm}"] = bisect(f, -0.5, 0.6, EV)
                except ValueError:
                    row[f"R{Rm}"] = None
            req_mn[f"r{int(r*100)}_g{int(g*100)}"] = row
    allowed_p = {}
    for mb in sh["grids"]["m_b"]:
        for c in sh["grids"]["c"]:
            for Rm in (0.8, 1.0, 1.3):
                f = lambda p, mb=mb, c=c, Rm=Rm: shi_ev(R0, Bk(fx0), mb, Rm, p, c, kk, 0.10, 0.03)
                try:
                    p_star = bisect(f, -0.5, 1.0, EV)
                except ValueError:
                    p_star = None
                allowed_p[f"mb{mb}_c{c}_R{Rm}"] = {"p": p_star, "m_n": None if p_star is None else 1 - (1 - mb) * (1 + c) / (1 + p_star)}
    unwind = {}
    for label, ev in (("persistentAdvances", EV), ("advancesUnwindDebtLike", EV + b["contract"]["netLiability"] * TN),
                      ("addOtherCurrentFinancialAssets", EV - b["otherCurrentFinancialAssets"] * TN)):
        f = lambda mn: shi_ev(R0, Bk(fx0), rng["m_b"]["base"], 1.0, 1 / (1 - mn) * (1 - rng["m_b"]["base"]) - 1, 0.0, kk, 0.10, 0.03)
        unwind[label] = {"ev": ev / TN, "requiredNormalMargin_Rn1": bisect(f, -0.5, 0.6, ev)}
    fxs = {}
    for fx in sh["grids"]["fx"]:
        f = lambda mn, fx=fx: shi_ev(R0, Bk(fx), rng["m_b"]["base"], 1.0, 1 / (1 - mn) * (1 - rng["m_b"]["base"]) - 1, 0.0, kk, 0.10, 0.03)
        fxs[str(fx)] = {"backlogKrw": Bk(fx) / TN, "backlogYears": Bk(fx) / R0, "requiredNormalMargin_Rn1": bisect(f, -0.5, 0.6, EV)}
    corners = {}
    for name, sel in (("bear", "low"), ("base", "base"), ("bull", "high")):
        mb, p, c, Rm, k = (rng[x][sel] for x in ("m_b", "p", "c", "R_n", "k"))
        fl, mn, rows = shi_flows(R0, Bk(fx0), mb, Rm, p, c, k, 0.03)
        tv = terminal(fl[-1], 0.10, 0.03)
        nb = math.ceil(Bk(fx0) / R0)
        corners[name] = {"m_b": mb, "p": p, "c": c, "R_n": Rm, "k": k, "m_n": mn, "ev": pv(fl, tv, 0.10) / TN,
                         "equity": (pv(fl, tv, 0.10) + b["netCash"] * TN) / TN,
                         "equityLimitedLiability": max(0.0, pv(fl, tv, 0.10) + b["netCash"] * TN) / TN,
                         "postRegistrationBacklogOnlyEquity": (pv(fl[:nb], 0.0, 0.10) + b["netCash"] * TN) / TN,
                         "holding": [holding_return(fl, tv, 0.10, b["netCash"] * TN, b["marketEquity"] * TN, H) for H in (1, 2, 3, 5)],
                         "path": [{**x, "rev": x["rev"] / TN, "op": x["op"] / TN, "fcff": x["fcff"] / TN} for x in rows[:7]]}
    f_high = fcff(R0, c1["q3_2026"]["margin"], kk)
    res["firms"][t] = {"name": "Samsung Heavy Industries", "bridge": b,
                       "timeZero": {"R0": R0 / TN, "m0": c1["q3_2026"]["margin"], "backlogKrw": Bk(fx0) / TN, "backlogYears": Bk(fx0) / R0,
                                    "runRateFcff": f_high / TN, "evOverRunRateFcff_multiple": EV / f_high},
                       "requiredNormalMargin": req_mn, "allowedNewbuildPriceChange": allowed_p, "workingCapital": unwind, "fxSensitivity": fxs,
                       "economicCorners": corners, "empiricalDownside": empirical_downside(price_rows(t))}

    # ---------- v1 implied-duration definition check for all eight firms (no class change)
    dur = {}
    for tk, c in v1["companies"].items():
        k = c["netReinvestmentRate"]["k"]
        ev = c["marketCap"] - c["netCash"] - ((c["subsidiary"] or {}).get("stakeValue") or 0.0)
        fa = c["runRateFcff"]
        fn31 = c["normalisedFcffBase2031"]
        fn0 = fcff(4 * c["q3_2026"]["rev"], c["normalisedMargin"]["base"], k)
        dur[tk] = {"v1": c["impliedPersistence"], "v1MonotonicityConditionHeld": fa >= fn31,
                   "trueIncreasingCondition_fa_gt_r_x_TV": fa > 0.10 * max(0.0, fn31 * 1.03 / 0.07),
                   "fixedConditionSameNormalLevel": breakeven_duration(ev, fa, fn31 * 1.03, 0.10, 0.03),
                   "fixedConditionTimeZeroNormalLevel": breakeven_duration(ev, fa, fn0, 0.10, 0.03),
                   "evOverRunRateFcff_multiple": ev / fa if fa > 0 else None, "registeredClass": c["registeredClass"]}
    res["v1DurationAudit"] = dur

    # ---------- A benchmark: official KODEX 200 total return vs v1 proxy and ledger series
    ko = kodex_official(kdir)
    if ko["status"] == "OK":
        bench = {x["date"]: x["close"] for x in jsonl("ledger/benchmarks/069500.KS.jsonl.gz")}
        a0, a1 = "2025-01-02", "2026-09-15"
        res["kodex200"] = {"status": "OK", "distributionsMatched": ko["distributions"],
                           "officialCloseTR_v1ProxyWindow": window(ko["close"], a0, a1), "officialNavTR_v1ProxyWindow": window(ko["nav"], a0, a1),
                           "ledgerSeries_v1ProxyWindow": window(bench, a0, a1),
                           "v1ProxyReported": v1["marketProxyCheck"],
                           "officialCloseTR_B_window": window(ko["close"], "2025-12-01", "2026-11-02"),
                           "officialCloseTR_T0_to_20261204_postCutoff": window(ko["close"], "2026-12-01", "2026-12-04")}
        bb = {}
        for tk, x in v1["approachB"].items():
            rel = x["stock12m1"] - res["kodex200"]["officialCloseTR_B_window"][0]
            f = x["flags"]
            neg = f.get("outlookNegative") or f.get("missedConsensus")
            cls = "LONG" if rel > 0 and not f.get("outlookNegative") else ("AVOID" if rel < 0 and neg else "HOLD")
            bb[tk] = {"relV1Proxy": x["rel12m1"], "relOfficialTR": rel, "classV1": x["classB"], "classIfOfficialTR": cls,
                      "note": "stock leg is as-traded price return, as in v1; diagnostic only"}
        res["kodex200"]["approachBRecheck"] = bb
    else:
        res["kodex200"] = ko
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=str(HERE / "results" / "structural-result.json"))
    ap.add_argument("--kodex-dir", default=None)
    a = ap.parse_args()
    main(Path(a.out), Path(a.kodex_dir) if a.kodex_dir else None)
