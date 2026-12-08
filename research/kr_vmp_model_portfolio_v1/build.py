"""KR value + momentum + profitability model portfolio (implementation of GS-B1 K4, no new score).

K4 in GS-B1 is the equal-weight monthly mix of three JKP Korean tercile legs:
  KR_VALUE_CFP_T3  ocf_me   top tercile
  KR_MOM_12_1_T3   ret_12_1 top tercile
  KR_PROFIT_OPE_T3 ope_be   top tercile
each capped value-weighted (market equity winsorised at the NYSE 80th percentile), breakpoints from non-micro stocks
(market equity >= NYSE 20th percentile), one-month holding. This script applies exactly that construction to the
stocks this repository can price and read filings for today. It reads NO forward return and computes no performance.

Inputs are the signal-history shards named in INPUTS (extracted with `git show <commit>:<path>`), the French NYSE ME
breakpoints (latest month) and FRED DEXKOUS. Every deviation from JKP that the data force is listed in DEVIATIONS.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pipeline import dart_derive as DD  # noqa: E402
from pipeline import krx_prices as KP  # noqa: E402
from pipeline.alpha_opportunity_features import visible_filings  # noqa: E402
from pipeline.kr_continuing_dividend_sample import is_likely_common_share  # noqa: E402
from pipeline.kr_value_quality_catalyst import STAGE, _compatible  # noqa: E402

SIGNAL_HISTORY_COMMIT = "f58f732f9c7f3edf927e71fd2615935943fb131a"
INPUTS = {
    "prices": [f"ledger/prices/kr/krx-prices-{y}.jsonl.gz" for y in (2024, 2025, 2026)],
    "universe": [f"ledger/universe/kr/krx-universe-{y}.jsonl.gz" for y in (2025, 2026)],
    "fundamentals": [f"ledger/fundamentals/kr-candidate-merged/dart-{y}.jsonl.gz" for y in (2023, 2024, 2025, 2026)],
}
# French ME_Breakpoints.csv, latest month published (202609), $ millions; FRED DEXKOUS latest print (2026-11-23).
NYSE_P20_USD_M = 1085.76
NYSE_P80_USD_M = 24484.63
NYSE_BREAKPOINT_MONTH = "2026-09"
USDKRW = 1343.12
USDKRW_DATE = "2026-11-23"
LEGS = ("ocf_me", "ret_12_1", "ope_be")
NON_COMMON_NAME_MARKERS = ("리츠", "인프라", "스팩")  # JKP common-stock screen: REITs, infrastructure funds, SPACs are not common equity
SELL_TAX = 0.0020          # KOSPI 2026: securities transaction tax 0.05% + special rural tax 0.15%, on sells
COMMISSION = 0.00015       # one way, a typical online brokerage rate (assumption, stated as one)
CAPITALS = (10_000_000, 30_000_000, 100_000_000, 300_000_000, 1_000_000_000)
DEVIATIONS = [
    "UNIVERSE: KOSPI market-cap top 300 monthly snapshot (KOSDAQ and smaller KOSPI names are not collected); JKP uses all Korean common stocks",
    "FUNDAMENTALS: DART filings only for the names this repository collects (ever-top-120 plus repairs); a name without a visible filing has no ocf_me/ope_be and is not ranked on those legs",
    "OPE_BE: DART 영업이익 (revenue - COGS - SG&A) over book equity; JKP/Fama-French subtract interest expense, which the store does not carry",
    "BOOK EQUITY: total assets - total liabilities of the SAME filing (includes non-controlling interest); JKP uses common book equity",
    "MARKET EQUITY: the issue's market cap from the KRX snapshot; whole-entity numerators over one issue's cap (preferred shares excluded from the universe)",
    "RET_12_1: split-adjusted as-traded closes, dividends EXCLUDED; JKP uses total returns",
    "CAP AND BREAKPOINTS: NYSE 80th/20th percentile ME from the latest French breakpoint month converted at the latest FRED USD/KRW print, not the same-month value",
]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_jsonl_gz(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def load(input_dir):
    d = Path(input_dir)
    files = {k: [d / Path(p).name if (d / Path(p).name).exists() else d / p for p in v] for k, v in INPUTS.items()}
    prices, universe, filings = defaultdict(list), defaultdict(list), defaultdict(list)
    for p in files["prices"]:
        for r in read_jsonl_gz(p):
            prices[r["ticker"]].append(r)
    for p in files["universe"]:
        for r in read_jsonl_gz(p):
            universe[r["date"]].append(r)
    for p in files["fundamentals"]:
        for r in read_jsonl_gz(p):
            filings[r["ticker"]].append(r)
    frames = {t: KP.frame_from_rows(rows) for t, rows in prices.items()}
    digests = {str(p.name): sha256(p) for v in files.values() for p in v}
    return frames, universe, filings, digests


def month_end_session(frames_calendar, year, month):
    days = frames_calendar[(frames_calendar.year == year) & (frames_calendar.month == month)]
    return days.max() if len(days) else None


def accounting(records, as_of):
    """ocfTtm, operating-income TTM and total book equity from the latest visible filing (same rules as kr_value_quality_catalyst)."""
    visible = visible_filings(records, as_of, "KR")
    index = DD.index_filings(visible)
    if not index:
        return None
    year, stage = max(index, key=lambda k: (k[0], STAGE[k[1]]))
    if not _compatible(index, [(year, stage)]):
        return None

    def ttm(account):
        keys = [(year, stage)] if stage == DD.ANNUAL else [(year, stage), (year - 1, DD.ANNUAL), (year - 1, stage)]
        return DD.trailing_twelve_months(index, year, stage, account)[0] if _compatible(index, keys) else None

    current = index[(year, stage)]
    assets, liabilities = DD.level_amount(current, "자산총계"), DD.level_amount(current, "부채총계")
    book = assets - liabilities if assets is not None and liabilities is not None else None
    return {"ocfTtm": ttm("영업활동현금흐름"), "opIncomeTtm": ttm("영업이익"), "bookEquity": book,
            "period": f"{year}-{stage}", "availableFrom": current["availableFrom"], "basis": current["fsDiv"]}


def split_adjusted_return(frame, start, end):
    window = frame[(frame.index >= start) & (frame.index <= end)]
    if window.empty or window.index[0] != start or window.index[-1] != end:
        return None
    ratios = KP.detect_splits(frame[frame.index <= end]).reindex(window.index).fillna(1.0)
    factor = float(np.prod(ratios.iloc[1:].to_numpy(float)))
    c0, c1 = float(window.Close.iloc[0]), float(window.Close.iloc[-1])
    if not (c0 > 0 and c1 > 0):
        return None
    return c1 * factor / c0 - 1


def characteristics(snapshot_date, universe, frames, filings, calendar):
    d = pd.Timestamp(snapshot_date)
    m_minus_2 = (d - pd.DateOffset(months=2))
    m_minus_13 = (d - pd.DateOffset(months=13))
    t1 = month_end_session(calendar, m_minus_2.year, m_minus_2.month)
    t12 = month_end_session(calendar, m_minus_13.year, m_minus_13.month)
    rows = []
    for u in universe[snapshot_date]:
        name = u.get("name") or ""
        common = is_likely_common_share(name) and not any(m in name for m in NON_COMMON_NAME_MARKERS)
        acc = accounting(filings.get(u["ticker"], []), snapshot_date)
        me = float(u["marketCap"])
        frame = frames.get(u["ticker"])
        mom = split_adjusted_return(frame, t12, t1) if frame is not None and not frame.empty and t1 is not None and t12 is not None else None
        ocf_me = acc["ocfTtm"] / me if acc and acc["ocfTtm"] is not None and me > 0 else None
        ope_be = (acc["opIncomeTtm"] / acc["bookEquity"]
                  if acc and acc["opIncomeTtm"] is not None and acc["bookEquity"] is not None and acc["bookEquity"] > 0 else None)
        close = adv60 = None
        if frame is not None and not frame.empty:
            upto = frame[frame.index <= d]
            if len(upto) and upto.index[-1] == d:
                close = float(upto.Close.iloc[-1])
            tail = upto.tail(60)
            if len(tail) == 60:
                adv60 = float((tail.Close * tail.Volume).mean())
        rows.append({"ticker": u["ticker"], "name": name, "rank": u["rank"], "marketCap": me, "common": common,
                     "ocf_me": ocf_me, "ope_be": ope_be, "ret_12_1": mom, "close": close, "adv60": adv60,
                     "filing": acc and {k: acc[k] for k in ("period", "availableFrom", "basis")}})
    frame = pd.DataFrame(rows)
    return frame, {"momentumStart": str(t12.date()) if t12 is not None else None, "momentumEnd": str(t1.date()) if t1 is not None else None}


def jkp_k4(chars):
    """Top-tercile capped-VW legs (non-micro breakpoints) and their equal-weight mix."""
    p20 = NYSE_P20_USD_M * 1e6 * USDKRW
    cap = NYSE_P80_USD_M * 1e6 * USDKRW
    pool = chars[chars.common].copy()
    pool["cappedMe"] = pool.marketCap.clip(upper=cap)
    legs, breakpoints = {}, {}
    for leg in LEGS:
        valid = pool[pool[leg].notna()]
        nonmicro = valid[valid.marketCap >= p20]
        bp = float(np.quantile(nonmicro[leg], 2 / 3))
        top = valid[valid[leg] >= bp]
        legs[leg] = (top.set_index("ticker").cappedMe / top.cappedMe.sum()).to_dict()
        breakpoints[leg] = {"top_tercile_breakpoint": bp, "valid": int(len(valid)), "nonMicroForBreakpoints": int(len(nonmicro)),
                            "names": int(len(top))}
    mix = defaultdict(float)
    for leg in LEGS:
        for t, w in legs[leg].items():
            mix[t] += w / len(LEGS)
    return dict(mix), legs, breakpoints, {"microThresholdKrw": p20, "capKrw": cap}


def kospi200_proxy(chars):
    pool = chars[chars.common].sort_values("marketCap", ascending=False).head(200)
    return (pool.set_index("ticker").marketCap / pool.marketCap.sum()).to_dict()


def turnover(prev, cur):
    names = set(prev) | set(cur)
    return 0.5 * sum(abs(cur.get(t, 0.0) - prev.get(t, 0.0)) for t in names)


def share_plan(weights, chars, capital):
    px = chars.set_index("ticker").close
    lines, invested = [], 0.0
    for t, w in sorted(weights.items(), key=lambda kv: -kv[1]):
        price = px.get(t)
        qty = int(math.floor(w * capital / price)) if price and price > 0 else 0
        invested += qty * (price or 0)
        lines.append({"ticker": t, "targetWeight": w, "price": price, "shares": qty, "amount": qty * (price or 0)})
    held = [ln for ln in lines if ln["shares"] > 0]
    realised = {ln["ticker"]: ln["amount"] / capital for ln in lines}
    return {"capital": capital, "namesHeld": len(held), "namesTargeted": len(lines), "invested": invested, "cash": capital - invested,
            "cashPct": 100 * (capital - invested) / capital,
            "weightDeviationOneWay": 0.5 * sum(abs(realised[t] - w) for t, w in weights.items()) + 0.5 * (capital - invested) / capital,
            "lines": lines}


def share_plan_nearest(weights, chars, capital):
    """Round each target to the NEAREST share, then, while over budget, take one share from the name most over its target.

    An integer-allocation step only: it moves no name in or out of the model and changes no target weight."""
    px = chars.set_index("ticker").close
    prices = {t: float(px.get(t)) for t in weights if px.get(t) and px.get(t) > 0}
    qty = {t: int(round(weights[t] * capital / p)) for t, p in prices.items()}
    spent = sum(qty[t] * prices[t] for t in qty)
    while spent > capital:
        t = max((t for t in qty if qty[t] > 0), key=lambda t: qty[t] * prices[t] / capital - weights[t])
        qty[t] -= 1
        spent -= prices[t]
    realised = {t: qty.get(t, 0) * prices.get(t, 0) / capital for t in weights}
    return {"capital": capital, "namesHeld": sum(1 for q in qty.values() if q > 0), "invested": spent, "cash": capital - spent,
            "cashPct": 100 * (capital - spent) / capital,
            "weightDeviationOneWay": 0.5 * sum(abs(realised[t] - w) for t, w in weights.items()) + 0.5 * (capital - spent) / capital,
            "lines": [{"ticker": t, "targetWeight": weights[t], "price": prices.get(t), "shares": qty.get(t, 0),
                       "amount": qty.get(t, 0) * prices.get(t, 0)} for t in sorted(weights, key=lambda t: -weights[t])]}


def industry_map():
    data = json.load(gzip.open(ROOT / "data/kr-industry-membership-foundation-v4/state/intervals.json.gz"))
    return {t: (v[-1].get("research_industry_id") or "UNCLASSIFIED") for t, v in data.items() if v}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", required=True, help="directory holding the signal-history shards named in INPUTS")
    ap.add_argument("--out", default=str(Path(__file__).with_name("model-portfolio-20261201.json")))
    args = ap.parse_args()
    frames, universe, filings, digests = load(args.inputs)
    calendar = pd.DatetimeIndex(sorted({d for f in frames.values() for d in f.index}))
    dates = sorted(d for d in universe if d >= "2026-01-01")
    books, meta = {}, {}
    for d in dates:
        chars, mom = characteristics(d, universe, frames, filings, calendar)
        mix, legs, bps, thresholds = jkp_k4(chars)
        books[d] = mix
        meta[d] = {"chars": chars, "legs": legs, "bps": bps, "mom": mom, "thresholds": thresholds}
    latest = dates[-1]
    chars, legs, bps = meta[latest]["chars"], meta[latest]["legs"], meta[latest]["bps"]
    mix = books[latest]
    k200 = kospi200_proxy(chars)
    ind = industry_map()
    c = chars.set_index("ticker")

    def exposure(weights, col):
        vals = [(w, c.at[t, col]) for t, w in weights.items() if pd.notna(c.at[t, col])]
        tot = sum(w for w, _ in vals)
        return {"weightedMean": sum(w * v for w, v in vals) / tot if tot else None, "coveredWeight": tot}

    turnovers = [{"from": a, "to": b, "oneWay": turnover(books[a], books[b])} for a, b in zip(dates, dates[1:])]
    avg_turn = float(np.mean([x["oneWay"] for x in turnovers]))
    by_industry = defaultdict(float)
    for t, w in mix.items():
        by_industry[ind.get(t, "UNCLASSIFIED_OUTSIDE_TOP120_FOUNDATION")] += w
    by_industry_k200 = defaultdict(float)
    for t, w in k200.items():
        by_industry_k200[ind.get(t, "UNCLASSIFIED_OUTSIDE_TOP120_FOUNDATION")] += w
    holdings = []
    for t, w in sorted(mix.items(), key=lambda kv: -kv[1]):
        r = c.loc[t]
        holdings.append({"ticker": t, "name": r["name"], "weight": w, "kospi200ProxyWeight": k200.get(t, 0.0),
                         "legs": [leg for leg in LEGS if t in legs[leg]],
                         "legWeights": {leg: legs[leg].get(t, 0.0) / len(LEGS) for leg in LEGS if t in legs[leg]},
                         "ocf_me": r.ocf_me, "ope_be": r.ope_be, "ret_12_1": r.ret_12_1, "marketCap": r.marketCap,
                         "close": r.close, "adv60": r.adv60, "industry": ind.get(t, "UNCLASSIFIED_OUTSIDE_TOP120_FOUNDATION"),
                         "filing": r.filing})
    coverage = {"universe": int(len(chars)), "common": int(chars.common.sum()),
                **{f"{leg}Valid": int(chars[chars.common][leg].notna().sum()) for leg in LEGS},
                "allThreeValid": int(chars[chars.common][list(LEGS)].notna().all(axis=1).sum())}
    plans = {str(cap): {"floor": share_plan(mix, chars, cap), "nearest": share_plan_nearest(mix, chars, cap)} for cap in CAPITALS}
    cost_one_way_buy = COMMISSION
    cost_round_trip = 2 * COMMISSION + SELL_TAX
    out = {
        "study": "kr-vmp-model-portfolio-v1",
        "evidenceClass": "IMPLEMENTATION_OF_DEVELOPMENT_EVIDENCE_NOT_A_BACKTEST",
        "construction": "GS-B1 K4: equal-weight mix of JKP-style top-tercile capped-VW legs ocf_me, ret_12_1, ope_be; non-micro breakpoints; monthly",
        "signalDate": latest, "momentumWindow": meta[latest]["mom"], "thresholds": meta[latest]["thresholds"],
        "nyseBreakpointMonth": NYSE_BREAKPOINT_MONTH, "usdkrw": {"rate": USDKRW, "date": USDKRW_DATE, "source": "FRED DEXKOUS"},
        "inputs": {"signalHistoryCommit": SIGNAL_HISTORY_COMMIT, "files": INPUTS, "sha256": digests},
        "deviationsFromJkp": DEVIATIONS, "coverage": coverage, "legBreakpoints": bps,
        "holdings": holdings, "names": len(holdings),
        "concentration": {"top1": holdings[0]["weight"], "top5": sum(h["weight"] for h in holdings[:5]),
                          "top10": sum(h["weight"] for h in holdings[:10]),
                          "effectiveNames": 1 / sum(h["weight"] ** 2 for h in holdings),
                          "byIndustry": dict(sorted(by_industry.items(), key=lambda kv: -kv[1])),
                          "kospi200ProxyByIndustry": dict(sorted(by_industry_k200.items(), key=lambda kv: -kv[1]))},
        "versusKospi200Proxy": {
            "proxy": "cap-weighted top 200 common stocks of the same KOSPI snapshot (KODEX 200 holdings are not in this repository)",
            "activeShare": turnover(k200, mix),
            "overlapNames": len(set(mix) & set(k200)),
            "exposures": {col: {"model": exposure(mix, col), "kospi200Proxy": exposure(k200, col)} for col in LEGS},
            "samsungHynix": {"model": mix.get("005930.KS", 0) + mix.get("000660.KS", 0),
                             "kospi200Proxy": k200.get("005930.KS", 0) + k200.get("000660.KS", 0)}},
        "turnover2026": {"monthly": turnovers, "averageOneWay": avg_turn, "annualisedOneWay": 12 * avg_turn},
        "costs": {"commissionOneWay": COMMISSION, "sellTax": SELL_TAX, "roundTrip": cost_round_trip,
                  "annualCostAtMeasuredTurnover": 12 * avg_turn * cost_round_trip, "buyOneWay": cost_one_way_buy,
                  "note": "spread and market impact excluded; see liquidity"},
        "liquidity": {"minAdv60Held": min(h["adv60"] for h in holdings if h["adv60"]),
                      "positionPctOfAdv60At1bn": max(h["weight"] * 1e9 / h["adv60"] * 100 for h in holdings if h["adv60"])},
        "sharePlans": plans,
    }
    from pipeline import prospective_receipt_core as PRC
    paper = {"study": out["study"], "evidenceClass": "PAPER_PORTFOLIO_CANDIDATE_NOT_A_PROSPECTIVE_RECEIPT",
             "signalDate": latest, "buildCodeSha256": sha256(__file__), "inputsSha256": digests,
             "weights": {h["ticker"]: round(h["weight"], 8) for h in holdings},
             "why": "the receipt window for this signal date (after its 18:00 KST close, before the next session's open) has passed, so it can "
                    "only be the first paper snapshot; a prospective receipt needs a registered authorization and a write inside the window"}
    PRC.scan_for_outcome_keys(paper)
    paper["receiptSha256"] = PRC.receipt_digest(paper)
    Path(args.out).with_name(f"paper-portfolio-{latest.replace('-', '')}.json").write_bytes(PRC.canonical(paper) + b"\n")
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1, default=lambda o: None if o is None or (isinstance(o, float) and math.isnan(o)) else str(o)) + "\n")
    print(json.dumps({k: out[k] for k in ("signalDate", "momentumWindow", "coverage", "legBreakpoints", "names", "concentration", "turnover2026")},
                     ensure_ascii=False, default=str)[:3000])


if __name__ == "__main__":
    main()
