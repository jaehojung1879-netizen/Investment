"""사이트가 읽는 자료(latest.json)와 게시 상태(publication-status.json)를 만든다.

근사 명단이라는 표시와 원장 상태를 항상 함께 싣고, 주문·비중·목표가는 넣지 않는다. 막힌 달에는 종목을 하나도 싣지 않는다.
확장 연구(EXPECTATIONS-01 등)는 extensions에 따로 싣는다. 점수에 영향을 준다고 적힌 확장은 거부한다.
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper                                   # noqa: E402

SCHEMA = "top5-site-2"
LABEL = "무료 자료 근사 명단 · 모의투자 전용 · 매수·매도 추천 아님"
SIGNALS = {"GP": "매출총이익/자산", "RoE": "자기자본이익률", "OperProfRD": "영업이익(연구비 가산)/자산", "CashProd": "현금 생산성", "AssetGrowth": "자산 증가 억제", "Accruals": "발생액(이익의 현금화)", "ShareIss1Y": "주식 수 감소",
           "NetEquityFinance": "순주주환원", "BM": "장부가/시가", "CF": "현금흐름/시가", "RevenueSurprise": "매출 서프라이즈", "EarningsSurprise": "이익 서프라이즈", "DelCOA": "운전자산 증가 억제"}
HIT = ((.9, 1), (.9, 2), (.8, 3), (.8, 4), (.7, 5), (.5, 6))      # results/hit-rate-by-rank.csv: 과거 10개 월에서 이 순위가 원본 Top 5에 든 비율
FORBIDDEN = ("weight", "targetPrice", "order", "recommendation", "positionSize", "buyPrice", "sellPrice")


def is_tech(sic):
    """프렌치 12업종의 BusEq SIC 구간"""
    try:
        c = int(float(sic))
    except (TypeError, ValueError):
        return None
    return any(a <= c <= b for a, b in ((3570, 3579), (3660, 3692), (3694, 3699), (3810, 3829), (7370, 7379)))


def warnings_for(x, rank, company, asof):
    W = []
    def add(code, level, text): W.append(dict(code=code, level=level, text=text))
    c = x.get("shareBasisConflict"); b = x.get("companyBasis") or {}
    if c and c.get("companyShares") and c.get("usedShares") and abs(c["usedShares"] / c["companyShares"] - 1) > .05:
        share = c["usedShares"] / c["companyShares"] * 100; moved = (b.get("rank") is None and "순위 밖") or f"{b['rank']}위"
        add("SHARE_DENOMINATOR", "HIGH" if b.get("rank") is None or (rank <= 5) != (b["rank"] <= 5) else "INFO", f"시가총액에 회사 전체 주식의 {share:.0f}%만 쓴 원전 방식이다. 전체 주식으로 계산하면 {b.get('score')}점, {moved}")
    if is_tech(x.get("sic")) is False:
        add("SECTOR_BY_RETURNS", "INFO", f"실제 업종은 {(company or {}).get('sicDescription') or 'SIC ' + str(x['sic'])}다. 이 규칙은 36개월 주가 움직임으로 기술 업종을 가린다")
    if x.get("nearMcapCut"):
        add("NEAR_MCAP_CUT", "WATCH", "시가총액이 기준선의 10% 안이다. 다음 계산에서 빠질 수 있다")
    if x["signals"] <= 10:
        add("FEW_SIGNALS", "WATCH", f"13개 신호 중 {x['signals']}개만 계산됐다")
    filed = max(d for d in (x.get("annualFiled"), x.get("quarterFiled")) if d); age = (pd.Timestamp(asof) - pd.Timestamp(filed)).days
    if age > 135:
        add("OLD_FILING", "WATCH", f"마지막으로 쓴 재무 공시가 {age}일 전이다")
    ev = (company or {}).get("events", [])
    if any(e["level"] == "RESULTS" for e in ev):
        add("NEWER_RESULTS", "WATCH", "점수에 쓴 공시 뒤에 새 실적이 나왔다. 점수에는 아직 들어 있지 않다")
    if any(e["level"] == "HIGH" for e in ev):
        add("SERIOUS_FILING", "HIGH", "점수에 쓴 공시 뒤에 확인이 필요한 공시가 있다: " + ", ".join(sorted({e["label"] for e in ev if e["level"] == "HIGH"})))
    if any(e["form"] == "6-K" for e in ev):
        add("FOREIGN_6K", "WATCH", "외국기업의 수시공시(6-K)는 실적 발표인지 자동으로 구분하지 못한다. 원문을 확인한다")
    if company is None:
        add("EVENTS_UNCHECKED", "WATCH", "점수 이후 공시를 확인하지 못했다")
    return W


def confidence(x, W):
    """점검 여섯 가지를 몇 개 통과했는지만 센다. 수익 가능성이 아니다"""
    codes = {w["code"] for w in W}; T = {"신호 11개 이상": x["signals"] >= 11, "기준일 가격": bool(x.get("priceDate")), "시총 분모 일치": "SHARE_DENOMINATOR" not in codes, "시총 기준선에서 떨어짐": "NEAR_MCAP_CUT" not in codes, "최근 재무 공시 반영": not codes & {"OLD_FILING", "NEWER_RESULTS"}, "점수 이후 공시 확인": "EVENTS_UNCHECKED" not in codes}
    return dict(passed=sum(T.values()), total=len(T), failed=[k for k, v in T.items() if not v])


def candidate(x, rank, events):
    company = (events or {}).get("companies", {}).get(x["ticker"]); W = warnings_for(x, rank, company, x["_asof"]); C = sorted(x["contributions"].items(), key=lambda kv: -kv[1]); show = lambda kv: dict(signal=kv[0], label=SIGNALS[kv[0]], points=kv[1], percentile=x["percentiles"][kv[0]])
    return dict(rank=rank, ticker=x["ticker"], name=x.get("name"), industry=(company or {}).get("sicDescription"), score=x["score"], signals=x["signals"], strengths=[show(k) for k in C[:3] if k[1] > 0], weaknesses=[show(k) for k in C[::-1][:3] if k[1] < 0], allSignals=[show(k) for k in C], missingSignals=[SIGNALS[k] for k in SIGNALS if k not in x["contributions"]],
                filings=dict(fiscalYearEnd=x.get("fiscalYearEnd"), annualFiled=x.get("annualFiled"), annualAccession=x.get("annualAccession"), quarterEnd=x.get("quarterEnd"), quarterFiled=x.get("quarterFiled")), price=dict(date=x.get("priceDate"), close=x.get("price")), marketCapBn=x.get("mcapBn"), companyBasis=x.get("companyBasis"),
                eventsAfterScore=(company or {}).get("events", []), warnings=W, dataConfidence=confidence(x, W), pastTop5Match=next((h for h, r in HIT if r == rank), None))


def changes(top, prev):
    now = [x["ticker"] for x in top]; return {f"top{n}": dict(added=[t for t in now[:n] if t not in prev[f"top{n}"]], removed=[t for t in prev[f"top{n}"] if t not in now[:n]]) for n in (5, 10, 20) if prev.get(f"top{n}")}


def extensions(folder):
    """아직 검증되지 않은 연구를 점수와 분리해 싣는 자리. 파일 하나가 연구 하나다"""
    out = []
    for f in sorted(Path(folder).glob("*.json")) if folder else []:
        e = json.loads(f.read_text(encoding="utf-8"))
        if e.get("affectsScore") is not False or not {"id", "title", "status", "asOf", "items"} <= set(e):
            raise SystemExit(f"확장 자료 형식 오류: {f.name} (affectsScore는 false여야 한다)")
        out.append(e)
    if not any(e["id"] == "EXPECTATIONS-01" for e in out):
        out.append(dict(id="EXPECTATIONS-01", title="기대이익 변화·모멘텀 연구", status="NOT_CONNECTED", affectsScore=False, asOf=None, items=[]))
    return out


def scan(o, path=""):
    for k, v in o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ():
        if isinstance(k, str) and k in FORBIDDEN:
            raise SystemExit(f"추천·주문으로 읽힐 수 있는 항목: {path}/{k}")
        scan(v, f"{path}/{k}")


def build(lst, ledger, daily=None, events=None, prev=None, ext=None, now=None):
    now = now or datetime.now(timezone.utc); rows = paper.read(ledger); blocked = lst["status"] != "APPROXIMATE"; top = [] if blocked else [{**x, "_asof": lst["asOf"]} for x in lst["lists"]["top20"]]; m = [r for r in rows if paper.kind(r) == "MONTHLY"]; done = next((r for r in m if r["signalMonth"] == lst["signalMonth"]), None)
    old = m[-1] if m and m[-1]["signalMonth"] != lst["signalMonth"] else m[-2] if len(m) > 1 else None; ref = dict(kind="PREVIOUS_RECEIPT", signalMonth=old["signalMonth"], lists=old["holdings"]) if old and old["holdings"] else prev
    p = dict(schema=SCHEMA, id="top5-free-data-v1", generatedAt=paper.stamp(now), label=LABEL, approximate=True, status=lst["status"], recordState="RECORDED" if done else "PREVIEW_NOT_RECORDED", asOf=lst["asOf"], signalMonth=lst["signalMonth"], ruleVersion=lst["ruleVersion"], codeSha256=lst["codeSha256"], shareBasis=lst.get("shareBasis", "REPLICA"), coverage=lst["coverage"], inputs=lst.get("inputs"),
             candidates=[candidate(x, i + 1, events) for i, x in enumerate(top)], companyBasisLists=None if blocked else lst.get("companyBasisLists"), changes=None if blocked or not ref else dict(against={k: v for k, v in ref.items() if k != "lists"}, **changes(top, ref["lists"])),
             eventsCheckedAt=(events or {}).get("checkedAt"), eventsFailed=(events or {}).get("failed"), reproduction=dict(top5AverageMatch=4.1, top10AverageMatch=9.0, top20AverageMatch=18.3, months=10, top5TrackingErrorPct=21.5, note="원본 자료 명단과 겹친 평균 종목 수(과거 10개 월)와 연 추적오차"),
             paper=dict(records=len(rows), monthlyReceipts=len(m), firstReceipt=m[0]["createdAt"] if m else None, lastDigest=rows[-1]["digest"] if rows else None, bookNames=paper.BOOKS, evaluation=paper.evaluate(rows, daily, now) if daily is not None and m else None, aiEdge01="APPROVED" if any(paper.kind(r) == "AI_APPROVAL" for r in rows) else "CANDIDATE_AWAITING_USER_APPROVAL"), extensions=extensions(ext))
    scan(p); return p


def write(p, ledger, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); b = (json.dumps(p, ensure_ascii=False, indent=1, allow_nan=False) + "\n").encode(); (out / "latest.json").write_bytes(b); led = Path(ledger).read_bytes() if Path(ledger).exists() else b""
    (out / "publication-status.json").write_text(json.dumps(dict(schema="top5-publication-1", status="PUBLISHED" if p["status"] == "APPROXIMATE" else "BLOCKED", generatedAt=p["generatedAt"], latestSha256=hashlib.sha256(b).hexdigest(), ledgerSha256=hashlib.sha256(led).hexdigest(), ledgerRecords=p["paper"]["records"]), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--list", required=True); a.add_argument("--ledger", required=True); a.add_argument("--daily"); a.add_argument("--events"); a.add_argument("--previous", help="원장 기록이 없을 때 비교할 이전 명단 JSON"); a.add_argument("--extensions"); a.add_argument("--out", required=True, help="폴더"); a = a.parse_args(argv)
    load = lambda f: json.loads(Path(f).read_text(encoding="utf-8")) if f else None
    write(build(load(a.list), a.ledger, pd.read_parquet(a.daily) if a.daily else None, load(a.events), load(a.previous), a.extensions), a.ledger, a.out); return 0


if __name__ == "__main__":
    sys.exit(main())
