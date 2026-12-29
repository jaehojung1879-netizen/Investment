"""Semiconductor transmission-chain eligibility: source-only measurements and a synthetic demo.

Reads no equity price, return, NAV or forward label. Two real inputs are used:

* ECOS semiconductor export price / value / volume indices committed on the
  unmerged #383 branch (pinned commit and blob below), read with ``git show``;
* the #355 descriptive Samsung/SK hynix quarterly fundamentals table on main
  (``kr-semis-case-quarters.csv``), which carries no price column.

Usage (from the repository root)::

    git fetch origin claude/cool-einstein-dx3ref   # makes the pinned commit reachable
    python -m research.reasoning_primitives_v1.semiconductor_source_only

Writes ``results/semiconductor-source-only.json`` and ``results/synthetic-demo.json``.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import math
import subprocess
from pathlib import Path

from research.reasoning_primitives_v1 import reasoning as R

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
ECOS_COMMIT = "ab8d420bdf4d3b35a8f4840eb07f5dc28b6ae458"
ECOS_PATH = "research/next_alpha_source_admission_v1/results/ecos-semiconductor-export-indices.json"
ECOS_BLOB = "c744a9ccbafd269bcf43f08aa0c361b03fbb62d1"
CASE_PATH = ROOT / "research/investment_decision_alpha_v1/results/kr-semis-case-quarters.csv"
CASE_BLOB = "6b3fee81fc04c16c2241cde03242cc31623c2819"
QUARTER_END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}


def git_blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def load_ecos() -> dict:
    raw = subprocess.run(["git", "show", f"{ECOS_COMMIT}:{ECOS_PATH}"], cwd=ROOT, capture_output=True, check=True).stdout
    if git_blob_id(raw) != ECOS_BLOB:
        raise RuntimeError("ECOS_BLOB_MISMATCH")
    return json.loads(raw)


def ecos_measurements(doc: dict) -> dict:
    s = doc["series"]
    p, v, q = s["price_usd"], s["value"], s["volume"]
    months = sorted(set(p) & set(v) & set(q))
    resid = [R.value_identity_residual(v[m], p[m], q[m])["value"] for m in months]
    dv, dp, dq, yoy_months = [], [], [], []
    for m in months:
        prev = f"{int(m[:4]) - 1}{m[4:]}"
        if prev in v and prev in p and prev in q:
            yoy_months.append(m)
            dv.append(math.log(v[m] / v[prev]))
            dp.append(math.log(p[m] / p[prev]))
            dq.append(math.log(q[m] / q[prev]))
    shares = R.variance_shares(dv, dp, dq)["value"]
    upturns = [yoy_months[i] for i in range(1, len(dp)) if dp[i - 1] < 0 <= dp[i]]
    mean = sum(resid) / len(resid)
    sd = math.sqrt(sum((r - mean) ** 2 for r in resid) / len(resid))
    return {
        "source": {"commit": ECOS_COMMIT, "path": ECOS_PATH, "blob": ECOS_BLOB, "retrieved": doc["retrieved"], "vintage": "CURRENT_REVISED_VALUES_NO_VINTAGE"},
        "months": len(months), "first": months[0], "last": months[-1],
        "identity": {"form": "ln V - ln(P*Q/100)", "meanLogResidual": round(mean, 6), "sdLogResidual": round(sd, 6),
                     "maxAbsLogResidual": round(max(abs(r) for r in resid), 6),
                     "note": "잔차 평균이 0이 아니다. 통화·연쇄 기준 차이로 추정하나 대사하지 않았다. #383 identity_residual_sd 0.0097과 정의가 다르다"},
        "yoyVarianceShares": {"n": shares["n"], "price": round(shares["priceShare"], 4), "volume": round(shares["volumeShare"], 4),
                              "matches383": [round(shares["priceShare"], 3), round(shares["volumeShare"], 3)] == [0.877, 0.124]},
        "priceYoYSignUpturnsRawRule": {"rule": "전년비 로그 가격 변화가 음->비음으로 바뀐 달, 지속성 필터 없음", "months": upturns, "count": len(upturns),
                                       "list383": ["2017-02", "2021-04", "2024-01", "2025-10"]},
    }


def company_measurements() -> dict:
    raw = CASE_PATH.read_bytes()
    if git_blob_id(raw) != CASE_BLOB:
        raise RuntimeError("CASE_BLOB_MISMATCH")
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    if any("return" in k.lower() or "price" in k.lower() for k in rows[0]):
        raise RuntimeError("PRICE_COLUMN_PRESENT")
    out = {}
    for t in sorted({r["ticker"] for r in rows}):
        rs = [r for r in rows if r["ticker"] == t]
        lags = []
        for r in rs:
            m, d = QUARTER_END[int(r["q"])]
            lags.append(((dt.date.fromisoformat(r["available"]) - dt.date(int(r["fyear"]), m, d)).days, f"{r['fyear']}Q{r['q']}"))
        lags_sorted = sorted(x[0] for x in lags)
        out[t] = {
            "name": rs[0]["name"], "quarters": len(rs), "first": f"{rs[0]['fyear']}Q{rs[0]['q']}", "last": f"{rs[-1]['fyear']}Q{rs[-1]['q']}",
            "coverage": {c: sum(1 for r in rs if r[c]) for c in ("opIncomeTTM", "revenueTTMyoy", "opIncomeTTMyoy", "capexTTMyoy", "opMarginTTM")},
            "publicationLagDays": {"min": lags_sorted[0], "median": lags_sorted[len(lags_sorted) // 2], "max": lags_sorted[-1],
                                   "over100": sorted(q for d, q in lags if d > 100)},
            "segmentFields": "NONE (연결 전사 TTM만. 메모리 부문 매출·비트 출하·ASP 열 없음)",
        }
    return {"source": {"path": str(CASE_PATH.relative_to(ROOT)), "blob": CASE_BLOB, "label": "DESCRIPTIVE_CASE_NOT_A_TEST"}, "firms": out}


CHAIN = [
    # link, needed data, status, lag, competing explanations, ledger
    {"link": "최종 제품 수요 -> 메모리 수요", "data": "서버·PC·모바일 출하, 하이퍼스케일러 CAPEX", "status": "PARTIAL",
     "have": "#383: META CAPEX 가이던스 27건(SEC 8-K), 고객사 가이던스 연결 230건(10개사). 물량 단위 아님", "lag": "분기(발표 시각)",
     "competing": ["재고 축적/소진이 최종 수요와 출하를 분리", "AI 서버 믹스 변화"], "cards": []},
    {"link": "공급능력(웨이퍼·비트 증설)", "data": "업체별 웨이퍼 투입·비트 성장·CAPEX", "status": "SOURCE_BLOCKED",
     "have": "#355 사례표 capexTTMyoy(연결 전사, 반도체 분리 아님). G.17 NAICS3344 생산·용량(미국 업종, #388)", "lag": "45일(공시)",
     "competing": ["CAPEX는 메모리 외(파운드리·디스플레이) 포함", "#355 S1 BOOM은 모멘텀 혼입"], "cards": ["RP-005"]},
    {"link": "판매량 x 가격 = 산업 수출 금액", "data": "ECOS 수출 금액·가격·물량지수", "status": "IDENTITY_AVAILABLE_NO_VINTAGE",
     "have": "ECOS 166개월, 금액 YoY 분산 가격 87.7%·물량 12.4%(본 브랜치 재현)", "lag": "익월 중순(최초 공표 미보존)",
     "competing": ["물량지수는 디플레이트 산출(독립 관측 아님)", "가격지수는 USD 기본분류(DRAM 품목 없음)·환율 포함"], "cards": ["RP-016", "RP-006"]},
    {"link": "산업 수출 -> 기업 메모리 매출", "data": "기업별 메모리 비트 출하·ASP·세그먼트 매출", "status": "PARTIAL_LOCATED_ONE_FIRM",
     "have": "SK하이닉스 SEC 원문 제품별(DRAM/NAND/기타) 원화 매출: 분기 6개(2025Q1-Q3, 2026Q1-Q3)·연간 3개, 해시·접수시각·대사는 "
             "results/skhynix-product-revenue-sec.json. SEC 최초 가시 2026, DART 원본 미확인이라 과거 PIT 미적격. 비트 출하·ASP는 서술 구간뿐. 삼성 DS는 메모리 전용 아님",
     "superseded": {"asOf": "2026-11-29", "status": "SOURCE_BLOCKED", "have": "없음(DART 구조화 재무는 연결 전사). 사업보고서 본문 서술만",
                    "correctedBy": "GPT relay #292 7278146892; verified on served SEC bytes 2026-11-30T22:08Z"},
     "lag": "45일",
     "competing": ["수출에는 해외 생산분 제외·국내 타사 포함", "삼성 비메모리·세트 사업"], "cards": ["RP-007", "RP-025"]},
    {"link": "매출 -> 영업이익", "data": "변동비율·고정비(감가상각)·재고평가", "status": "IDENTITY_UNPARAMETERISED",
     "have": "연결 TTM 영업이익·이익률(#355 사례표). 비용 구조 분해 없음", "lag": "45일",
     "competing": ["재고평가손실·환입", "가동률 변화로 고정비 흡수 변화"], "cards": ["RP-023"]},
    {"link": "영업이익 -> FCF·재투자", "data": "CAPEX·감가상각·운전자본", "status": "PARTIAL",
     "have": "capexTTMyoy(성장률만). KR capex 의미 미검증(DEFERRED_SOURCE_OR_SEMANTICS)", "lag": "45일",
     "competing": ["사이클 전환점에서 ROC가 안정적이지 않음(RP-021 조건 위반)"], "cards": ["RP-019", "RP-021"]},
    {"link": "FCF -> 기업가치 -> 가격 내재 기대", "data": "주식수·순부채·할인율·말기성장, 당시 컨센서스", "status": "SCENARIO_ONLY",
     "have": "역DCF 격자 계산 가능(합성). 당시 컨센서스 SOURCE_BLOCKED", "lag": "일",
     "competing": ["가정 격자의 폭이 내재 성장의 비식별성", "가격은 할인율 변화로도 움직임"], "cards": ["RP-015", "RP-018", "RP-024"]},
]


def plans(ledger: R.Ledger) -> list[dict]:
    qs = [
        ("국가 수출 금액만으로 기업 영업이익", {"target": "firm.operating_income", "givens": ["semis.export_value_kr"], "market": "KR", "industry": "semiconductor"}),
        ("메모리 계약가로 기업 매출", {"target": "firm.revenue", "givens": ["semis.memory_contract_price"], "market": "KR", "industry": "semiconductor"}),
        ("기업 물량·ASP·비용구조가 주어질 때 영업이익", {"target": "firm.operating_income", "givens": ["firm.volume", "firm.asp", "firm.cost_structure"], "market": "KR", "industry": "semiconductor"}),
        ("영업이익 예측에서 종목 초과수익", {"target": "equity.stock_excess_return", "givens": ["firm.operating_income"], "market": "KR", "industry": "semiconductor"}),
        ("수출 가속도로 업종 초과수익", {"target": "equity.industry_excess_return", "givens": ["semis.export_accel_kr"], "market": "KR", "industry": "semiconductor"}),
        ("EV와 FCF 경로로 내재 성장", {"target": "market.implied_growth", "givens": ["firm.enterprise_value", "firm.fcf_path"], "market": "KR", "industry": "semiconductor"}),
        ("해자 -> ROC (반도체)", {"target": "firm.return_on_capital", "givens": ["firm.moat_durability"], "market": "KR", "industry": "semiconductor"}),
    ]
    out = []
    for label, q in qs:
        r = ledger and R.plan(ledger, q)
        out.append({"question": label, "spec": q, "status": r["status"], "used": r["trace"]["used"],
                    "constraintsApplied": r["trace"]["constraintsApplied"], "missing": r["trace"]["missing"],
                    "rejected": r["trace"]["rejected"]})
    return out


def synthetic_demo() -> dict:
    """Invented numbers only. Demonstrates exact vs scenario vs unknown; not a forecast of any company."""
    rev = R.revenue_from_volume_price(base_volume=100.0, base_price=1.0, volume_growth=0.10, price_growth=-0.05)
    oi_unknown = R.operating_income(rev["value"]["revenue"], None, None)
    oi_a = R.operating_income(rev["value"]["revenue"], 0.45, 30.0)
    oi_base = R.operating_income(rev["value"]["baseRevenue"], 0.45, 30.0)
    growth_ok = R.expected_ebit_growth(0.40, 0.20, roc_stable=True)
    growth_cycle = R.expected_ebit_growth(0.40, 0.20, roc_stable=False)
    grid = R.implied_growth_grid(enterprise_value=1000.0, fcf0=40.0, years_set=[5, 10], discount_rates=[0.08, 0.10], terminal_growths=[0.0, 0.02])
    bad = R.implied_growth(enterprise_value=1000.0, fcf0=-5.0, years=5, discount_rate=0.09, terminal_growth=0.02)
    out = {
        "label": "SYNTHETIC_INVENTED_NUMBERS_NOT_A_FORECAST",
        "revenue": rev, "operatingIncomeWithoutCostStructure": oi_unknown,
        "operatingIncomeWithInventedCostStructure": oi_a,
        "operatingIncomeGrowthInvented": (oi_a["value"] / oi_base["value"] - 1) if oi_base["value"] else None,
        "ebitGrowthStableRoc": growth_ok, "ebitGrowthCycleTurn": growth_cycle,
        "impliedGrowthGrid": grid, "impliedGrowthNegativeFcf": bad,
        "buffett2007FlightSafety": R.incremental_return(270 - 111, 509),
    }
    R.assert_no_forbidden_keys(out)
    return out


def main() -> None:
    ledger = R.Ledger.load()
    problems = R.validate_ledger(ledger)
    if problems:
        raise SystemExit("LEDGER_INVALID:" + ";".join(problems))
    result = {
        "evidenceClass": "SOURCE_ONLY_NO_PRICE_RETURN_NAV_OR_LABEL",
        "ecos": ecos_measurements(load_ecos()),
        "companies": company_measurements(),
        "chain": CHAIN,
        "plans": plans(ledger),
        "forecastProduced": False,
    }
    R.assert_no_forbidden_keys(result)
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results/semiconductor-source-only.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (HERE / "results/synthetic-demo.json").write_text(json.dumps(synthetic_demo(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"ecosShares": result["ecos"]["yoyVarianceShares"], "plans": [(p["question"], p["status"]) for p in result["plans"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
