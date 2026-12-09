"""Apply the repository's existing research rules to the evidence-linked candidate rows (#423).

No new factor, score, weight, threshold or backtest. Every rule below is a lookup taken from an existing result:

  route validity   INTEGRATED-POLICY §3.3 (bank/insurance/securities OCF and operating income are not comparable;
                   holding-company numerators are consolidated over one issue's cap, ISSUE_CAP_ACCOUNTING_PROXY).
  value leg        #406: industry allocation +3.35%p [+0.2, +6.7], within-industry selection -0.20%p [-4.0, +2.3].
                   A value-leg member is an industry-allocation carrier, never an individually selected name.
  momentum leg     #405 C: survives a 6-month hold. Sign of the same 12-1 return is read, nothing else.
  price route      #408: earnings turns not yet in price, 12m vs KODEX 200 -15.3% [-26.0, -4.2] (industry level).
  expectation gap  #409: expectation filter -7.04%p vs B0; CHEAP -24.7% vs RICH -13.3% inside momentum baskets.
  economic status  #423 integration-inputs (GPT + Codex reviews), used as given.

Inputs are the committed #423 join and the #416 producer output; KRX prices are optional and only fill the 12-1
return of names the producer did not hold (same window as the producer). Output is a decision record per name.
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

# INTEGRATED-POLICY §3.3 accounting classes for KR names the industry map files under FINANCIALS (explicit, no inference).
KR_ACCOUNTING_CLASS = {
    **dict.fromkeys(["105560.KS", "055550.KS", "086790.KS", "316140.KS", "139130.KS", "323410.KS"], "BANK"),
    **dict.fromkeys(["000810.KS", "001450.KS", "005830.KS", "032830.KS", "088350.KS"], "INSURANCE"),
    **dict.fromkeys(["005940.KS", "006800.KS", "016360.KS", "039490.KS", "071050.KS"], "SECURITIES"),
    **dict.fromkeys(["001040.KS", "001800.KS", "003550.KS", "004800.KS", "004990.KS", "005440.KS", "006040.KS",
                     "006120.KS", "006260.KS", "007700.KS", "009540.KS", "010060.KS", "012630.KS", "034730.KS",
                     "078930.KS", "180640.KS", "267250.KS", "402340.KS"], "HOLDCO"),
}
LEG_VALIDITY = {  # leg -> class -> (valid?, reason)
    "ocf_me": {"BANK": (False, "예대·투자영업 흐름이 OCF에 섞임(§3.3)"), "INSURANCE": (False, "투자영업 현금 혼재(§3.3)"),
               "SECURITIES": (False, "상품자산 증감이 OCF에 들어감(§3.3)"), "HOLDCO": (False, "연결 분자/지주사 시총 과대(§3.3)")},
    "ope_be": {"BANK": (False, "영업이익 정의 상이(§3.3)"), "INSURANCE": (False, "영업이익 정의 상이(§3.3)"),
               "SECURITIES": (False, "영업이익 정의 상이(§3.3)"), "HOLDCO": (False, "연결 분자/지주사 시총 과대(§3.3)")},
    "ret_12_1": {},
}
LEG_MEANING = {"ocf_me": "업종 배분 운반체(#406, 업종 내 선택 근거 없음)", "ope_be": "학술 그룹 다리(K4)",
               "ret_12_1": "그룹 추세 다리(6개월 보유 견딤, #405)"}
# Economic duplication clusters (#406/#407 SK Square = Hynix beta 0.96; Codex/GPT reviews). Reported, never netted.
CLUSTER = {
    "AI_MEMORY": ["000660.KS", "005930.KS", "402340.KS", "MU", "SNDK", "WDC"],
    "POWER_EQUIPMENT": ["267260.KS", "010120.KS", "298040.KS"],
    "SHIPBUILDING": ["010140.KS", "329180.KS", "042660.KS", "009540.KS"],
    "KR_BANKS": ["105560.KS", "055550.KS", "086790.KS", "316140.KS", "139130.KS", "323410.KS"],
    "REFINING": ["MPC", "VLO", "010950.KS"],
}
CLUSTER_OF = {t: c for c, ts in CLUSTER.items() for t in ts}
POSITIVE_THESIS = {"CONDITIONAL", "THESIS_ONLY"}

VERDICT = {  # user's five levels
    1: "현재 투자 논거 충분", 2: "특정 조건 확인 후 투자 가능", 3: "관찰", 4: "현재 가격에서 매력 부족", 5: "회피",
}


def parse(path: Path) -> dict:
    return json.loads(re.sub(r":\s*(NaN|-?Infinity)(?=\s*[,}])", ": null", path.read_text()))


def kr_momentum(prices_dir: Path | None, window: dict, tickers: set) -> dict:
    """12-1 return over the producer's own window from as-traded closes (split check: listed shares unchanged)."""
    if not prices_dir or not tickers:
        return {}
    rows: dict = {}
    for f in sorted(prices_dir.glob("krx-prices-*.jsonl.gz")):
        with gzip.open(f, "rt") as fh:
            for line in fh:
                r = json.loads(line)
                if r["ticker"] in tickers:
                    rows.setdefault(r["ticker"], {})[r["date"]] = r
    out = {}
    for t, by_d in rows.items():
        a = [d for d in by_d if d <= window["momentumStart"]]
        b = [d for d in by_d if d <= window["momentumEnd"]]
        if not a or not b:
            continue
        ra, rb = by_d[max(a)], by_d[max(b)]
        sh = (ra.get("listedShares") or 0, rb.get("listedShares") or 0)
        split_like = sh[0] and sh[1] and not 0.6 < sh[1] / sh[0] < 1.6
        out[t] = None if split_like else rb["close"] / ra["close"] - 1
    return out


def kr_record(r: dict, mom_extra: dict, mom_breakpoint: float) -> dict:
    t, legs = r["ticker"], r.get("sourceLegs") or []
    cls = KR_ACCOUNTING_CLASS.get(t, "NONFIN")
    valid, invalid = [], []
    for leg in legs:
        ok, why = LEG_VALIDITY[leg].get(cls, (True, ""))
        (valid if ok else invalid).append(leg if ok else f"{leg}: {why}")
    mom = (r.get("metrics") or {}).get("mom121")
    if mom is None:
        mom = mom_extra.get(t)
    econ = (r.get("economicReview") or {}).get("status")
    rec = {"ticker": t, "name": r["name"], "region": "KR", "industry": r.get("industry"), "accountingClass": cls,
           "groupMember": bool(r.get("sourceMember")), "groupWeight": r.get("sourceWeight") or 0.0,
           "legs": legs, "validLegs": valid, "invalidLegs": invalid,
           "routeMeaning": [LEG_MEANING[x] for x in valid], "mom121": mom,
           "inMomentumLeg": "ret_12_1" in legs, "momentumBreakpoint": mom_breakpoint,
           "economicStatus": econ, "cluster": CLUSTER_OF.get(t)}
    return decide(rec)


def us_record(r: dict) -> dict:
    sp, nd = r.get("sp500MomentumProxyWeight"), r.get("ndxMomentumProxyWeight")
    routes = (["U_MOM(S&P500 대용)"] if sp else []) + (["U_MOM(NDX 대용, 별도 미검증)"] if nd else [])
    econ = (r.get("economicReview") or {}).get("status")
    rec = {"ticker": r["ticker"], "name": r.get("name") or r["ticker"], "region": "US",
           "groupMember": bool(sp or nd), "groupWeight": sp or 0.0, "ndxMomentumWeight": nd or 0.0,
           "spyWeight": r.get("sp500MarketProxyWeight"), "qqqWeight": r.get("ndxMarketProxyWeight"),
           "legs": routes, "validLegs": [x for x in routes if "S&P500" in x],
           "invalidLegs": ([f"{f}: 개발 전용(#416 2-of-3 압축, 독립 알파 장부 불가)" for f in r.get("sourceFamilies") or []
                            if f != "MOMENTUM"]), "mom121": (r.get("metrics") or {}).get("mom121"),
           "inMomentumLeg": bool(sp or nd), "economicStatus": econ, "cluster": CLUSTER_OF.get(r["ticker"])}
    return decide(rec)


def decide(rec: dict) -> dict:
    """Lookup over (valid research route, price sign, economic status). Individual direct holding only."""
    econ, has_route = rec["economicStatus"], bool(rec["validLegs"])
    mom = rec["mom121"]
    counter = []
    if mom is not None and mom < 0 and econ in POSITIVE_THESIS | {"OBSERVE"}:
        counter.append("#408: 가격 미반영 이익 전환 12개월 −15.3%[−26.0,−4.2](산업 수준)")
    if econ in POSITIVE_THESIS and not has_route:
        counter.append("#409: 가격 역산 기대 대비 저평가 판정(같은 방식)의 추가가치 미지지(−7.04%p)")
    if any(x.startswith("ocf_me") for x in rec["validLegs"]) and len(rec["validLegs"]) == 1:
        counter.append("#406: 가치 다리 단독 = 업종 노출, 업종 내 종목 우위 −0.20%p")
    notes = []
    if rec["cluster"] in ("AI_MEMORY", "SHIPBUILDING", "POWER_EQUIPMENT"):
        notes.append("#410: 과거 마진 상한 기준 '가격 과다' 판정은 구조 변화를 배제(조선·방산 이후 상승, 사례 증거)")
    support = ("RESEARCH_ROUTE" if has_route and (mom is None or mom > 0) else
               "RESEARCH_ROUTE_PRICE_AGAINST" if has_route else "NO_VALID_ROUTE")
    if econ == "DATA_REVIEW":
        level, why = 5, "공시 원문 재확인 전 판단 불가"
    elif econ == "CAUTION":
        level, why = 4 if support == "RESEARCH_ROUTE" else 5, ("경제 검토가 반대; 그룹 장부 안에서는 유지(#409: 기대 필터로 제거 시 열위)"
                                                 if rec["groupMember"] else "경제 검토가 반대")
    elif econ is None:
        level, why = None, "개별 검토 미실시: 그룹 장부 구성원으로만 보유"
    elif support == "RESEARCH_ROUTE" and econ in POSITIVE_THESIS:
        level, why = 2, "유효 연구 경로와 가격 방향, 독립 경제 논거가 같은 방향. 논거의 관측 조건 확인 필요"
    elif support == "RESEARCH_ROUTE" and econ == "OBSERVE":
        level, why = 3, "연구 경로는 지지하나 개별 경제 논거 미완"
    elif support == "RESEARCH_ROUTE_PRICE_AGAINST":
        level, why = 3, "연구 경로는 있으나 가격 방향이 반대(#408 반대 증거)"
    elif econ in POSITIVE_THESIS and (mom is None or mom > 0):
        level, why = 3, "독립 가설: 연구 경로 없음, 가격 반대 증거 없음. 전향 기록 후 재판정"
    elif econ in POSITIVE_THESIS:
        level, why = 3, "독립 가설: 연구 경로 없음, 가격 방향 반대"
    else:
        level, why = 3, "관찰"
    rec.update({"researchSupport": support, "counterEvidence": counter, "againstNormalizationBearCase": notes, "level": level,
                "verdict": VERDICT.get(level, "그룹 보유만"), "reason": why,
                "decisionScope": "RESEARCH_DECISION_NOT_TARGET_WEIGHT"})
    return rec


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", default=str(HERE / "evidence-linked-candidates-20261209.json"))
    ap.add_argument("--kr-book", default=str(ROOT / "research/kr_vmp_model_portfolio_v1/model-portfolio-20261201.json"))
    ap.add_argument("--kr-prices", default=None, help="dir with signal-history krx-prices-YYYY.jsonl.gz (optional)")
    ap.add_argument("--out", default=str(HERE / "research-decisions-20261209.json"))
    a = ap.parse_args()
    cand, book = parse(Path(a.candidates)), parse(Path(a.kr_book))
    need = {r["ticker"] for r in cand["kr"] if not (r.get("metrics") or {}).get("mom121")}
    extra = kr_momentum(Path(a.kr_prices) if a.kr_prices else None, book["momentumWindow"], need)
    bp = book["legBreakpoints"]["ret_12_1"]["top_tercile_breakpoint"]
    kr = [kr_record(r, extra, bp) for r in cand["kr"]]
    us = [us_record(r) for r in cand["us"]]
    k4_ind, k200_ind = book["concentration"]["byIndustry"], book["concentration"]["kospi200ProxyByIndustry"]
    invalid_w = sum(r["sourceLegWeights"].get(leg, 0) for r in cand["kr"] if r.get("sourceLegWeights")
                    for leg in ("ocf_me", "ope_be") if KR_ACCOUNTING_CLASS.get(r["ticker"], "NONFIN") != "NONFIN")
    out = {
        "asOf": {"krSignal": book["signalDate"], "usSignal": cand["snapshot"]["us"], "economic": cand["snapshot"]["economic"]},
        "evidenceClass": "RESEARCH_RULES_APPLIED_TO_CURRENT_CANDIDATES_NOT_A_BACKTEST",
        "groupRoutes": {
            "KR_K4": {"names": book["names"], "industryTiltVsKospi200Proxy": {
                k: k4_ind.get(k, 0) - k200_ind.get(k, 0) for k in sorted(set(k4_ind) | set(k200_ind))},
                "samsungHynix": book["versusKospi200Proxy"]["samsungHynix"],
                "activeShare": book["versusKospi200Proxy"]["activeShare"],
                "weightOnAccountingInvalidLegs": invalid_w},
            "US_MOM": {"implementation": "SPMO (product); replica names are not individual selections"},
        },
        # Economic review order for research-selected names nobody has reviewed: more valid routes first, then weight.
        "reviewQueue": [{"ticker": x["ticker"], "name": x["name"], "validLegs": x["validLegs"],
                         "groupWeight": x["groupWeight"], "mom121": x["mom121"]}
                        for x in sorted([x for x in kr if x["groupMember"] and x["economicStatus"] is None and x["validLegs"]],
                                        key=lambda x: (-len(x["validLegs"]), -x["groupWeight"]))[:15]],
        "kr": kr, "us": us,
        "sources": {"candidates": Path(a.candidates).name, "krBook": Path(a.kr_book).name,
                    "rules": "research/grand_synthesis_v1/INTEGRATED-POLICY-ko.md, EVIDENCE-MAP-ko.md #405-#410"},
    }
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    for rec in sorted([x for x in kr + us if x["level"]], key=lambda x: (x["level"], x["region"], -x["groupWeight"])):
        print(rec["level"], rec["region"], rec["ticker"], rec["name"], rec["researchSupport"], rec["validLegs"],
              rec["invalidLegs"], None if rec["mom121"] is None else round(rec["mom121"], 3), rec["economicStatus"],
              rec["cluster"], rec["counterEvidence"], sep=" | ")
    print("invalid-leg weight", round(invalid_w, 4))
    for q in out["reviewQueue"]:
        print("queue", q["ticker"], q["name"], q["validLegs"], round(q["groupWeight"], 4), q["mom121"] and round(q["mom121"], 3))


if __name__ == "__main__":
    main()
