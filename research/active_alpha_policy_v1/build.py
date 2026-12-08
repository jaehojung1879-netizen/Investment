"""Active Alpha Portfolio allocation policy v1: the current KR and US model portfolios (research, not an account policy).

One rule sizes every position: each THESIS is sized the way its evidence was measured, and a name's weight is the sum of
the theses it carries. No intersection is forced, no score is invented, and company analysis can only REMOVE credit
(a subtract-only overlay cannot launder a result). Nothing here reads a forward return or computes performance.

KR  theses = the three JKP K4 legs exactly as kr_vmp_model_portfolio_v1 built them (VALUE ocf_me, PROFIT ope_be,
            MOMENTUM ret_12_1; top tercile of non-micro, capped value weight, 1/3 each). A name removed from a leg
            returns its credit to that leg (renormalised inside it), so every thesis keeps its 1/3 budget.
    overlays (subtract only):
      O1 accounting  - no VALUE credit for financials and holding companies (operating cash flow is not owner cash there)
      O2 normalised  - VALUE credit needs the 5-fiscal-year (FY2021-25) median OCF / today's market cap above the leg
                       breakpoint; PROFIT credit needs the median of the five annual operating income / same-filing
                       equity ratios above its breakpoint. A thesis that holds only at this year's cash flow is a cycle reading, not a price one.
                       Fewer than 3 annual years: credit kept and flagged (absence is not evidence of failure).
      O3 thesis break - THESIS_BREAKS below; empty for KR on 2026-12-08.
      R1 group cap   - a holding company and its listed controlled subsidiary share one 10% cap (kr_book.group_capped).
US  thesis  = S&P 500 risk-adjusted momentum, SPMO construction (market cap x score, 9% index cap), as us_book built it.
    overlays: O3 thesis break only (a price signal needs no earnings forecast).
Orderability: at a stated research capital, a name whose target buys under half a share is dropped and the rest are
renormalised; integer shares by orders.plan. Prices are the last verified closes in this repository (dates per line).
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE.parent
sys.path.insert(0, str(RES.parents[0]))
sys.path.insert(0, str(RES / "active_alpha_portfolio_v1"))
from pipeline import dart_derive as DD  # noqa: E402
from kr_book import cap_weights, group_capped, is_holding  # noqa: E402
from orders import plan  # noqa: E402

AS_OF = "2026-12-08"
KR_CAPITAL = 100_000_000          # research assumption (recipe fidelity holds from about here, #416 sharePlans)
KR_CAPITAL_SMALL = 30_000_000
US_CAPITAL = 30_000               # research assumption, USD
USDKRW, USDKRW_DATE = 1343.12, "2026-11-23"   # the rate kr_vmp used (FRED DEXKOUS); a stated assumption
SPMO_CAP = 0.09                   # the index's own single-name cap (us_book.SPMO_CAP), not a uniform cap of ours
R_KR = 0.09                       # required return used only to read market-implied growth, never as a forecast
NORM_YEARS = (2021, 2022, 2023, 2024, 2025)
LEG_LABEL = {"ocf_me": "VALUE", "ope_be": "PROFIT", "ret_12_1": "MOMENTUM"}
THESIS_BREAKS = {
    # ticker: reason. Source-verified events only (Codex/Claude filing review); applies at the next session.
    "NVDA": "NT 10-Q filed 2026-12-04 (investigation, material weakness) - Codex 7514481423; not in the current US book",
}
MEMORY = {"005930.KS", "000660.KS", "402340.KS", "MU", "SNDK", "WDC", "STX"}
KR_COARSE = {"ELECTRONICS_ELECTRICAL": "Tech hardware & semis", "COMMUNICATION_MEDIA_SOFTWARE": "Telecom, media & software",
             "FINANCIALS": "Financials", "CHEMICALS": "Materials & chemicals", "BASIC_MATERIALS": "Materials & chemicals",
             "ENERGY_UTILITIES": "Energy & utilities", "CAPITAL_GOODS_DEFENSE": "Industrials & transport",
             "TRANSPORT_LOGISTICS": "Industrials & transport", "CONSTRUCTION_ENGINEERING": "Industrials & transport",
             "CONSUMER_RETAIL_SERVICES": "Consumer", "FOOD_BEVERAGE_TOBACCO": "Consumer", "AUTOS": "Consumer",
             "HEALTHCARE": "Health care", "HOLDINGS_BUSINESS_SERVICES": "Holding companies",
             "UNCLASSIFIED_OUTSIDE_TOP120_FOUNDATION": "Unclassified"}
US_COARSE = {"Technology": "Tech hardware & semis", "Telecommunications": "Telecom, media & software",
             "Finance": "Financials", "Financials": "Financials", "Basic Materials": "Materials & chemicals",
             "Energy": "Energy & utilities", "Utilities": "Energy & utilities", "Industrials": "Industrials & transport",
             "Consumer Discretionary": "Consumer", "Consumer Staples": "Consumer", "Health Care": "Health care",
             "Real Estate": "Real estate", "Financial Services": "Financials", "Healthcare": "Health care",
             "Consumer Cyclical": "Consumer", "Consumer Defensive": "Consumer",
             "Communication Services": "Telecom, media & software"}


def num(x):
    """A missing measurement is None, never NaN (the K4 source stores NaN for names without a visible filing)."""
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x


def load_dart(dart_dir: Path, tickers: set) -> dict:
    by = defaultdict(list)
    for f in sorted(dart_dir.glob("dart-*.jsonl.gz")):
        for line in gzip.open(f, "rt"):
            r = json.loads(line)
            if r["ticker"] in tickers and r.get("availableFrom", "9999") < "2026-12-01":
                by[r["ticker"]].append(r)
    return by


def normalised(records: list) -> dict:
    annual = {}
    for r in records:
        if str(r["reportCode"]) != DD.ANNUAL or int(r["fiscalYear"]) not in NORM_YEARS:
            continue
        fy = int(r["fiscalYear"])
        if fy not in annual or (annual[fy].get("fsDiv") != "CFS" and r.get("fsDiv") == "CFS"):
            annual[fy] = r
    ocf = [v for fy in NORM_YEARS if fy in annual and (v := DD.cumulative_amount(annual[fy], "영업활동현금흐름")) is not None]
    roe = []
    for fy in NORM_YEARS:
        if fy in annual:
            o, e = DD.cumulative_amount(annual[fy], "영업이익"), DD.level_amount(annual[fy], "자본총계")
            if o is not None and e and e > 0:
                roe.append(o / e)
    capex = [v for fy in NORM_YEARS if fy in annual and (v := DD.cumulative_amount(annual[fy], "유형자산의취득")) is not None]
    capex = [abs(v) for v in capex]  # some filers state the outflow negative (dart_derive applies abs() the same way)
    return {"ocfYears": len(ocf), "ocfMedian": statistics.median(ocf) if len(ocf) >= 3 else None,
            "ocfSeries": ocf, "opeBeYears": len(roe), "opeBeMedian": statistics.median(roe) if len(roe) >= 3 else None,
            "capexMedian": statistics.median(capex) if len(capex) >= 3 else None}


def price_stats(rows: list) -> dict:
    """63-session volatility and 2026 max drawdown from as-traded KRX closes; moves beyond the 30% daily limit are
    corporate actions and are dropped rather than read as returns."""
    rows = sorted(rows)
    rets = [b[1] / a[1] - 1 for a, b in zip(rows, rows[1:]) if a[1] and b[1] and abs(b[1] / a[1] - 1) <= 0.30]
    if len(rets) < 40:
        return {"vol63": None, "mdd2026": None}
    vol = statistics.pstdev(rets[-63:]) * math.sqrt(252)
    peak, mdd, level = 1.0, 0.0, 1.0
    for x in rets:
        level *= 1 + x
        peak = max(peak, level)
        mdd = min(mdd, level / peak - 1)
    return {"vol63": vol, "mdd2026": mdd}


def drop_unorderable(w: dict, px: dict, capital: float, recap) -> tuple[dict, list]:
    """Drop names a capital cannot buy half a share of, renormalise, and re-apply the book's own cap rule."""
    w, dropped = dict(w), []
    while True:
        small = [t for t in w if px.get(t) and w[t] * capital < 0.5 * px[t]]
        if not small:
            return recap(w), dropped
        t = min(small, key=lambda t: w[t] * capital / px[t])
        dropped.append(t)
        del w[t]
        s = sum(w.values())
        w = {k: v / s for k, v in w.items()}


def build_kr(a) -> dict:
    k4 = json.loads((RES / "kr_vmp_model_portfolio_v1" / "model-portfolio-20261201.json").read_text())
    old = json.loads((RES / "active_alpha_portfolio_v1" / "kr-book-20261201.json").read_text())
    orders = json.loads((RES / "active_alpha_portfolio_v1" / "orders-20261208.json").read_text())
    bp = {leg: k4["legBreakpoints"][leg]["top_tercile_breakpoint"] for leg in LEG_LABEL}
    hold = {h["ticker"]: h for h in k4["holdings"]}
    dart = load_dart(Path(a.dart), set(hold))
    px_rows = defaultdict(list)
    for line in gzip.open(a.krx, "rt"):
        r = json.loads(line)
        if r["ticker"] in hold and r.get("close"):
            px_rows[r["ticker"]].append((r["date"], r["close"]))
    close08 = {c["ticker"]: c["close20261208"] for c in orders["cardsKR"] if c.get("close20261208")}
    leg_kept, cards = defaultdict(dict), {}
    for t, h in hold.items():
        n = normalised(dart.get(t, []))
        fin, holdco = h["industry"] == "FINANCIALS", is_holding(h["name"])
        norm_ocf_me = n["ocfMedian"] / h["marketCap"] if n["ocfMedian"] is not None else None
        norm_fcf_me = ((n["ocfMedian"] - n["capexMedian"]) / h["marketCap"]
                       if n["ocfMedian"] is not None and n["capexMedian"] is not None else None)
        norm_ope_be = n["opeBeMedian"]
        ser = n["ocfSeries"]
        rising = len(ser) >= 4 and all(b > a for a, b in zip(ser, ser[1:]))
        kept, removed = {}, {}
        for leg, lw in h["legWeights"].items():
            if t in THESIS_BREAKS:
                removed[leg] = "O3_THESIS_BREAK"
            elif leg == "ocf_me" and (fin or holdco):
                removed[leg] = "O1_ACCOUNTING_FINANCIAL" if fin else "O1_ACCOUNTING_HOLDING_COMPANY"
            elif leg == "ocf_me" and norm_ocf_me is not None and norm_ocf_me < bp["ocf_me"]:
                removed[leg] = "O2_NORMALISED_OCF_BELOW_BREAKPOINT"
            elif leg == "ope_be" and norm_ope_be is not None and norm_ope_be < bp["ope_be"]:
                removed[leg] = "O2_NORMALISED_PROFIT_BELOW_BREAKPOINT"
            else:
                kept[leg] = lw
        for leg, lw in kept.items():
            leg_kept[leg][t] = lw
        ps = price_stats(px_rows.get(t, []))
        price, pdate = (close08[t], "2026-12-08") if t in close08 else (h["close"], "2026-12-01")
        g = R_KR - norm_fcf_me if norm_fcf_me is not None else None
        cards[t] = {"ticker": t, "name": h["name"], "industry": h["industry"], "coarse": KR_COARSE[h["industry"]],
                    "financial": fin, "holdingCompany": holdco, "marketCapKrwTrn": h["marketCap"] / 1e12,
                    "price": price, "priceDate": pdate, "legsK4": [LEG_LABEL[x] for x in h["legs"]],
                    "thesesKept": [LEG_LABEL[x] for x in kept], "thesesRemoved": {LEG_LABEL[x]: v for x, v in removed.items()},
                    "ocfMeTtm": num(h["ocf_me"]), "ocfMeNormalised": norm_ocf_me, "fcfMeNormalised": norm_fcf_me,
                    "opeBeTtm": num(h["ope_be"]), "opeBeNormalised": norm_ope_be, "normYears": n["ocfYears"],
                    "ocfRisingEveryYear": rising,
                    "mom121": num(h["ret_12_1"]), "impliedGrowthAtR9": g, **ps,
                    "oneMonthLoss95NormalApprox": -1.645 * ps["vol63"] / math.sqrt(12) if ps["vol63"] else None,
                    "k4Weight": h["weight"], "kospi200ProxyWeight": h["kospi200ProxyWeight"],
                    "weight416": old["books"]["PRIMARY_MULTI_EVIDENCE"]["weights"].get(t, 0.0)}
    # each leg keeps its 1/3 budget: a removed name's credit goes back to its own leg, never to another thesis
    raw = defaultdict(float)
    for leg, members in leg_kept.items():
        tot = sum(members.values())
        for t, lw in members.items():
            raw[t] += lw / tot / 3
    target = group_capped(dict(raw))
    mix = defaultdict(float)
    for leg, members in leg_kept.items():
        tot = sum(members.values())
        for t, lw in members.items():
            mix[LEG_LABEL[leg]] += target[t] * (lw / tot / 3) / raw[t]
    px = {t: cards[t]["price"] for t in cards}
    out = {"breakpoints": bp, "targetFull": target, "thesisMix": mix, "legNames": {LEG_LABEL[k]: len(v) for k, v in leg_kept.items()},
           "cards": cards, "plans": {}}
    for cap in (KR_CAPITAL, KR_CAPITAL_SMALL):
        w, dropped = drop_unorderable(target, px, cap, group_capped)
        out["plans"][str(cap)] = {"weights": w, "droppedUnorderable": dropped, "plan": plan(w, px, cap)}
    return out


def build_us(a) -> dict:
    us = json.loads((RES / "active_alpha_portfolio_v1" / "us-book-20261207.json").read_text())
    hold = {h["ticker"]: h for h in us["holdings"]}
    extra = json.loads(Path(a.us_prices).read_text()) if a.us_prices else {}
    w0 = us["books"]["SPMO_REPLICA_SP500"]["weights"]
    w = {t: v for t, v in w0.items() if t not in THESIS_BREAKS}
    s = sum(w.values())
    w = {t: v / s for t, v in w.items()}
    px, pdate = {}, {}
    for t in w:
        if t in hold and hold[t].get("close"):
            px[t], pdate[t] = hold[t]["close"], hold[t]["closeDate"]
        elif t in extra:
            px[t], pdate[t] = extra[t]["close"], extra[t]["date"]
    priced = {t: v for t, v in w.items() if t in px}
    wo, dropped = drop_unorderable(w, px, US_CAPITAL, lambda x: cap_weights(x, SPMO_CAP))
    p = plan({t: v for t, v in wo.items() if t in px}, px, US_CAPITAL * sum(v for t, v in wo.items() if t in px))
    return {"target": w, "pricedWeight": sum(priced.values()), "unpriced": sorted(t for t in w if t not in px),
            "prices": {t: [px[t], pdate[t]] for t in px},
            "sector": {t: extra.get(t, {}).get("sector") or hold.get(t, {}).get("sector") for t in w},
            "orderable": wo, "droppedUnorderable": dropped, "plan": p,
            "ndxOnlyCandidates": sorted(set(us["books"]["SPMO_REPLICA_NDX"]["weights"]) - set(w0)),
            "allThreeWatch": [h["ticker"] for h in us["holdings"] if h["type"] == "ALL_THREE"],
            "etfs": us["etfs"]}


def active_share(w: dict, b: dict) -> float:
    return 0.5 * sum(abs(w.get(t, 0.0) - b.get(t, 0.0)) for t in set(w) | set(b))


def diff_vs_416(new: dict, old: dict, cards: dict, band: float = 0.0025) -> list:
    rows = []
    for t in sorted(set(new) | set(old), key=lambda t: -(new.get(t, 0) + old.get(t, 0))):
        n, o = new.get(t, 0.0), old.get(t, 0.0)
        action = ("NEW" if o == 0 else "EXCLUDE" if n == 0 else "INCREASE" if n - o > band
                  else "REDUCE" if o - n > band else "HOLD")
        c = cards.get(t, {})
        rows.append({"ticker": t, "name": c.get("name"), "weight416": o, "weightNew": n, "action": action,
                     "thesesKept": c.get("thesesKept"), "thesesRemoved": c.get("thesesRemoved")})
    return rows


def combined(kr_w: dict, kr_cards: dict, us_w: dict, us_sector: dict, kr_krw: float, us_krw: float) -> dict:
    total = kr_krw + us_krw
    out = defaultdict(float)
    mem = 0.0
    for t, v in kr_w.items():
        out[kr_cards[t]["coarse"]] += v * kr_krw / total
        mem += v * kr_krw / total if t in MEMORY else 0
    for t, v in us_w.items():
        out[US_COARSE.get(us_sector.get(t) or "", "Unclassified")] += v * us_krw / total
        mem += v * us_krw / total if t in MEMORY else 0
    return {"krShare": kr_krw / total, "byExposure": dict(sorted(out.items(), key=lambda x: -x[1])), "memoryComplex": mem}


REASON_KO = {"O1_ACCOUNTING_FINANCIAL": "O1 금융", "O1_ACCOUNTING_HOLDING_COMPANY": "O1 지주",
             "O2_NORMALISED_OCF_BELOW_BREAKPOINT": "O2 정상OCF<문턱", "O2_NORMALISED_PROFIT_BELOW_BREAKPOINT": "O2 정상수익성<문턱",
             "O3_THESIS_BREAK": "O3 논거훼손"}
ACTION_KO = {"NEW": "신규", "INCREASE": "증가", "HOLD": "유지", "REDUCE": "축소", "EXCLUDE": "제외"}


def pct(x, d=1):
    return "-" if x is None else f"{100 * x:.{d}f}"


def render_holdings(res: dict) -> str:
    kr, us = res["kr"], res["us"]
    bp = kr["breakpoints"]
    lines = ["# Active Alpha 정책 v1 — 종목 카드 (자동 생성)", "",
             f"생성: `build.py` · 기준 {res['asOf']} · 연구용 목표 비중이며 실제 비중이 아니다. 수정은 build.py에서만 한다.", "",
             f"- 다리 문턱(상위 1/3): VALUE OCF/P {pct(bp['ocf_me'])}%, PROFIT OP/BE {pct(bp['ope_be'])}%, "
             f"MOMENTUM 12-1 {pct(bp['ret_12_1'])}%.",
             "- 경제성 열: OCF/P와 OP/BE는 'TTM→5년 중앙'이다. g는 r=9%에서 정상 FCF 수익률이 함의하는 영구성장률(예측 아님).",
             "- 하방: 1개월 95% 손실(63일 변동성의 정규 근사)과 2026년 고점 대비 최대 낙폭.",
             "- 반증 코드: V·P·M = 해당 다리 문턱 이탈(월초 갱신), N = O2 정상화 실패, T = 논거 훼손 사건(정책 §4.3).", "",
             f"## 한국 — {len(kr['plans'][str(100_000_000)]['weights'])}종목 (연구 자본 1억 원)", "",
             "| # | 종목 | 티커 | 기준가(일자) | 목표% | 수량 | #416% | 변화 | 유지 논거 | 제거 논거 | OCF/P | OP/BE | 12-1 | g | 1M 95% | 2026 MDD | 반증 |",
             "|---:|---|---|---:|---:|---:|---:|---|---|---|---|---|---:|---:|---:|---:|---|"]
    plan_kr = {x["ticker"]: x for x in kr["plans"][str(100_000_000)]["plan"]["lines"]}
    act = {d["ticker"]: d["action"] for d in kr["diffVs416"]}
    w = kr["plans"][str(100_000_000)]["weights"]
    for i, t in enumerate(sorted(w, key=lambda t: -w[t]), 1):
        c, ln = kr["cards"][t], plan_kr[t]
        fals = "".join(x[0] for x in c["thesesKept"]) + ("N" if any(x in ("VALUE", "PROFIT") for x in c["thesesKept"]) else "") + "T"
        lines.append(f"| {i} | {c['name']} | {t[:6]} | {c['price']:,.0f} ({c['priceDate'][5:]}) | {pct(w[t], 2)} | {ln['shares']} | "
                     f"{pct(c['weight416'], 2) if c['weight416'] else '-'} | {ACTION_KO[act[t]]} | {'+'.join(c['thesesKept'])} | "
                     f"{', '.join(f'{k} {REASON_KO[v]}' for k, v in c['thesesRemoved'].items()) or '-'} | "
                     f"{pct(c['ocfMeTtm'])}→{pct(c['ocfMeNormalised'])} | {pct(c['opeBeTtm'])}→{pct(c['opeBeNormalised'])} | "
                     f"{pct(c['mom121'], 0)} | {pct(c['impliedGrowthAtR9'])} | {pct(c['oneMonthLoss95NormalApprox'])} | {pct(c['mdd2026'], 0)} | {fals} |")
    gone = [d for d in kr["diffVs416"] if d["action"] == "EXCLUDE"]
    dropped = kr["plans"][str(100_000_000)]["droppedUnorderable"]
    lines += ["", "**#416에서 제외된 종목**", ""] + [
        f"- {d['name']}({d['ticker'][:6]}): #416 {pct(d['weight416'], 2)}% → 0. "
        + ", ".join(f"{k} {REASON_KO[v]}" for k, v in (d["thesesRemoved"] or {}).items()) for d in gone]
    lines += ["", f"**1억 원에서 1주 미만이라 뺀 종목:** {', '.join(kr['cards'][t]['name'] for t in dropped) or '없음'}", "",
              f"## 미국 — {len(us['orderable'])}종목 (연구 자본 ${30_000:,}, 모멘텀 단일 논거)", "",
              "| # | 티커 | 섹터 | 기준가(12-07) | 목표% | 수량 | 논거 | 반증 |", "|---:|---|---|---:|---:|---:|---|---|"]
    plan_us = {x["ticker"]: x for x in us["plan"]["lines"]}
    for i, t in enumerate(sorted(us["orderable"], key=lambda t: -us["orderable"][t]), 1):
        lines.append(f"| {i} | {t} | {us['sector'].get(t) or '-'} | {us['prices'][t][0]:,.2f} | {pct(us['orderable'][t], 2)} | "
                     f"{plan_us[t]['shares']} | MOMENTUM (S&P 500 위험조정 12-1, SPMO 방식) | M·T |")
    lines += ["", f"**${30_000:,}에서 1주 미만이라 뺀 종목({len(us['droppedUnorderable'])}):** {', '.join(us['droppedUnorderable'])}", ""]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dart", required=True, help="dir of signal-history kr-candidate-merged dart-YYYY.jsonl.gz (f58f732f)")
    ap.add_argument("--krx", required=True, help="signal-history ledger/prices/kr/krx-prices-2026.jsonl.gz")
    ap.add_argument("--us-prices", default=None, help="optional json {ticker: {close, date}} for names us_book did not price")
    ap.add_argument("--out", default=str(HERE / "model-portfolios-20261208.json"))
    ap.add_argument("--holdings-md", default=str(HERE / "HOLDINGS-ko.md"))
    a = ap.parse_args()
    res = {"study": "active-alpha-policy-v1", "evidenceClass": "CURRENT_STATE_CONSTRUCTION_NOT_A_BACKTEST", "asOf": AS_OF,
           "assumptions": {"krCapitalKrw": KR_CAPITAL, "usCapitalUsd": US_CAPITAL, "usdkrw": USDKRW, "usdkrwDate": USDKRW_DATE,
                           "requiredReturnKR": R_KR, "normalisationYears": NORM_YEARS},
           "thesisBreaks": THESIS_BREAKS, "kr": build_kr(a), "us": build_us(a)}
    old = json.loads((RES / "active_alpha_portfolio_v1" / "kr-book-20261201.json").read_text())
    kr_w = res["kr"]["plans"][str(KR_CAPITAL)]["weights"]
    res["kr"]["diffVs416"] = diff_vs_416(kr_w, old["books"]["PRIMARY_MULTI_EVIDENCE"]["weights"], res["kr"]["cards"])
    us_books = json.loads((RES / "active_alpha_portfolio_v1" / "us-book-20261207.json").read_text())["books"]
    us_w = res["us"]["orderable"]
    kp = old["books"]["KOSPI200_PROXY"]["weights"]
    res["versus"] = {
        "KR_vs_KOSPI200_PROXY": {"activeShare": active_share(kr_w, kp),
                                 "memoryBook": sum(kr_w.get(t, 0) for t in MEMORY),
                                 "memoryProxy": sum(kp.get(t, 0) for t in MEMORY),
                                 "samsungHynixBook": kr_w.get("005930.KS", 0) + kr_w.get("000660.KS", 0),
                                 "samsungHynixProxy": kp.get("005930.KS", 0) + kp.get("000660.KS", 0)},
        **{f"US_vs_{k}": {"activeShare": active_share(us_w, us_books[k]["weights"]),
                          "memoryBook": sum(us_w.get(t, 0) for t in MEMORY),
                          "memoryBenchmark": sum(us_books[k]["weights"].get(t, 0) for t in MEMORY)}
           for k in ("SP500_CAPWEIGHT_PROXY(SPY)", "NDX_CAPWEIGHT_PROXY(QQQ)", "SPMO_REPLICA_SP500")}}
    res["combined"] = combined(kr_w, res["kr"]["cards"], res["us"]["orderable"], res["us"]["sector"],
                               KR_CAPITAL, US_CAPITAL * USDKRW)
    Path(a.holdings_md).write_text(render_holdings(res))
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True, default=float, allow_nan=False) + "\n")
    print(a.out)


if __name__ == "__main__":
    main()
