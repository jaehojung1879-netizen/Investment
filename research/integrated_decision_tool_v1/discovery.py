"""Independent, current-state discovery routes and analysis packet inputs."""
from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent

RULES = {
    "VALUE": ("earningsYield", "operatingCashYield", "freeCashYield"),
    "MOMENTUM": ("momentum121",),
    "PROFITABILITY": ("operatingMargin", "operatingProfitToBook", "returnOnAssets"),
    "EARNINGS_CHANGE": ("earningsChangeToCap",),
    "INDUSTRY_SUPPLY": (),
    "RECOVERY": ("earningsChangeToCap",),
    "ECONOMIC_LINK": (),
    "CAPITAL_RETURN": (),
}
DATED_ROUTES = {"INDUSTRY_SUPPLY", "ECONOMIC_LINK", "EARNINGS_CHANGE", "CAPITAL_RETURN"}
ROUTE_LEDGER = {
    "VALUE": ("VALUE_PRICE_VS_CASH_EARNINGS_BOOK", "INDUSTRY_ALLOCATION_VS_WITHIN_INDUSTRY_SELECTION"),
    "MOMENTUM": ("PRICE_MOMENTUM_12_1",),
    "PROFITABILITY": ("PROFITABILITY_LEVEL_AND_PERSISTENCE",),
    "EARNINGS_CHANGE": ("STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS",),
    "INDUSTRY_SUPPLY": ("STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS",),
    "RECOVERY": ("VALUE_PRICE_VS_CASH_EARNINGS_BOOK", "STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS"),
    "ECONOMIC_LINK": ("STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS", "DATA_RELIABILITY_AND_SOURCES"),
    "CAPITAL_RETURN": ("VALUE_PRICE_VS_CASH_EARNINGS_BOOK", "DATA_RELIABILITY_AND_SOURCES"),
}
INDUSTRY_QUESTIONS = {
    "BANK": ("보통주 귀속 이익과 ROE", "CET1·대손비용·환원 가능 자본", "현재 P/B를 정당화할 지속 ROE"),
    "INSURANCE": ("보험손익·준비금과 투자손익의 분리", "감독 자본과 계리 가정", "보험료 인상과 손해율 경로"),
    "FINANCIALS": ("은행·보험·증권·지주 회계 구분", "이익 중 처분·평가 손익", "환원 가능 자본"),
    "MEMORY": ("HBM과 범용의 ASP·제품 믹스", "확정 물량·공급능력·증설", "가격에 필요한 초과마진 지속기간"),
    "SHIPBUILDING": ("확정 수주·선가·인도 일정", "수주가 매출·공정 마진과 수금으로 전환되는 시점"),
    "PLATFORM_SOFTWARE": ("반복 매출·고객 이탈·가격 결정력", "주식보상과 AI 투자 이후 주주 현금"),
    "CONSUMER": ("판매량·가격·브랜드의 기여", "재고·유지 및 성장 재투자"),
    "SEMICONDUCTORS": ("메모리·로직·장비·패키징의 수익 동인 분리", "계약 물량과 고객의 실제 설치 속도"),
    "HOLDING": ("지분·순부채·소수주주의 권리", "개별 사업의 배당과 지주사 가용현금"),
}
REVIEW_LIMIT = 6


def market_region(ticker: str) -> str:
    """Market convention for the supported Korean and US symbols, including cash."""
    return "KR" if ticker == "CASH_KRW" or ticker.endswith((".KS", ".KQ")) else "US"


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def stamp(doc):
    data = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def rank(rows):
    """Rank each value on its published comparability basis, retaining ties and denominators."""
    buckets = defaultdict(list)
    for r in rows:
        if not r["eligible"] or not r.get("rankRepresentative", True):
            continue
        for key, metric in r["metrics"].items():
            if not finite(metric["value"]) or not metric["comparable"]:
                continue
            for scope, group in (("market", r["region"]), ("industry", r.get("industry"))):
                if group:
                    buckets[scope, group, key, metric["basis"]].append((metric["value"], metric))
    for (scope, _, _, _), pairs in buckets.items():
        size = len(pairs)
        values = defaultdict(list)
        for value, metric in pairs:
            values[value].append(metric)
        higher = 0
        for val in sorted(values, reverse=True):
            ties = values[val]
            middle = higher + (len(ties) - 1) / 2
            pct = 100 * (1 - middle / (size - 1)) if size > 1 else None
            for metric in ties:
                metric[scope] = {"rank": higher + 1, "n": size, "percentile": pct, "tied": len(ties)}
            higher += len(ties)


def qualifying_rank(metric):
    # Prefer industry comparability when there is a meaningful peer set. Each input keeps both ranks.
    if not metric:
        return None
    industry = metric.get("industry")
    if industry and industry["n"] >= 5:
        return industry["percentile"], "industry", industry["n"]
    market = metric.get("market")
    if market and market["n"] >= 5:
        return market["percentile"], "market", market["n"]
    return None


def routes(row, top_share=0.20):
    if not row["eligible"]:
        return {}
    signals = {}
    for route, fields in RULES.items():
        hits = []
        for field in fields:
            metric = row["metrics"].get(field)
            ranked = qualifying_rank(metric)
            if not ranked:
                continue
            pct, scope, n = ranked
            if pct >= 100 * (1 - top_share) and metric["value"] > 0:
                hits.append({"metric": field, "percentile": pct, "scope": scope, "n": n})
        if route == "RECOVERY":
            mom = (row["metrics"].get("momentum121") or {}).get("value")
            if not finite(mom) or mom >= 0:
                continue
        facts = [x for x in row.get("events", []) if x["route"] == route]
        if hits or facts:
            signals[route] = {
                "triggers": sorted(hits, key=lambda h: (-h["percentile"], -h["n"], h["metric"])),
                "events": facts,
                "status": "EXPLORATORY" if route in DATED_ROUTES | {"RECOVERY"}
                else "REVIEW_SIGNAL",
            }
    return signals


def build_snapshot(rows):
    for r in rows:
        cap = r.get("marketCap")
        r["metrics"]["securityMarketCap"] = {"value": cap, "basis": r.get("currency", r["region"]),
                                             "asOf": r["snapshot"], "comparable": finite(cap),
                                             "qualification": "security snapshot; share classes may share an issuer"}
    rank(rows)
    for r in rows:
        r["discovery"] = routes(r)
    return rows


def review_order(rows, reviewed, limit=REVIEW_LIMIT):
    """Cycle across independent routes. Prioritize within each route, never across a weighted blend."""
    pending = {}
    for route in RULES:
        def order(r):
            match = r["discovery"][route]
            top = next(iter(match["triggers"]), None)
            latest = max((e["availableOn"] for e in match["events"]), default="0001-01-01")
            return (-int(latest.replace("-", "")), -(top["percentile"] if top else 0),
                    -(top["n"] if top else 0), r["ticker"])
        pending[route] = iter(sorted((r for r in rows if r["ticker"] not in reviewed and route in r["discovery"]),
                                     key=order))
    seen = set()
    selected = []
    while len(selected) < limit:
        before = len(selected)
        for route, iterator in pending.items():
            row = next((r for r in iterator if r["ticker"] not in seen), None)
            if row is None:
                continue
            seen.add(row["ticker"])
            signals = row["discovery"][route]
            selected.append({"ticker": row["ticker"], "name": row["name"], "route": route,
                             "triggers": signals["triggers"], "candidateStatus": signals["status"]})
            if len(selected) == limit:
                break
        if len(selected) == before:
            break
    return selected


def admissible_events(notes, as_of, allowed):
    """A structured fact may enter the queue at its proven availability, even without metrics."""
    out = defaultdict(list)
    required = ("ticker", "route", "availableOn", "source", "observation")
    for event in notes:
        if any(not isinstance(event.get(k), str) or not event[k].strip() for k in required):
            raise ValueError("discovery event requires ticker, route, availability, official source and observation")
        date.fromisoformat(event["availableOn"])
        if (event["ticker"] in allowed and event["route"] in DATED_ROUTES
                and event["availableOn"] <= as_of):
            out[event["ticker"]].append({k: event[k] for k in required})
    return out


def economic_context(row, method):
    ledger = json.loads((HERE / "information-ledger-v1.json").read_text())["entries"]
    codex = json.loads((HERE / "codex_decision_evidence_20261210.json").read_text())["information"]
    ids = {"SCENARIO_VALUATION_BY_AGENT", "ETF_PRODUCT_RECORDS"}
    for route in row["discovery"]:
        ids.update(ROUTE_LEDGER[route])
    if method in INDUSTRY_QUESTIONS:
        ids.add("PROFITABILITY_LEVEL_AND_PERSISTENCE")
    fields = ("id", "information", "basis", "ownEvidence", "netInvestableValidated", "conditions", "failureConditions")
    return {"discovery": row["discovery"],
            "evidence": [{k: v[k] for k in fields} for v in ledger if v["id"] in ids],
            "mechanisms": [v for v in codex if ids.intersection(v["claudeLedgerEntries"])],
            "industryQuestions": INDUSTRY_QUESTIONS.get(method, ())}


def peer_facts(row, rows, prior):
    """Observable within-industry alternatives. Use size proximity for a stable comparator set."""
    peers = [r for r in rows if r["ticker"] != row["ticker"] and r["eligible"] and r.get("industry")
             and r["industry"] == row.get("industry") and r["region"] == row["region"] and r.get("marketCap")]
    if not peers:
        return []
    cap = row.get("marketCap") or mean(p["marketCap"] for p in peers)
    peers.sort(key=lambda r: (abs(math.log(r["marketCap"] / cap)), r["ticker"]))
    return [{"ticker": p["ticker"], "metrics": {k: p["metrics"][k]["value"] for k in
             ("earningsYield", "momentum121") if k in p["metrics"]}, "hasPriorAnalysis": p["ticker"] in prior}
            for p in peers[:3]]

def analysis_method(row, fallback):
    group = row.get("accountingClass") or row.get("industry") or ""
    if group == "HOLDING":
        return "HOLDING"
    if group in {"FINANCIALS", "Financials", "Finance"}:
        name = row["name"].lower()
        if "insurance" in name or "보험" in name:
            return "INSURANCE"
        return fallback if fallback in {"BANK", "INSURANCE"} and any(
            k in name for k in ("금융", "은행", "bank", "jpmorgan")) else "FINANCIALS"
    return fallback
