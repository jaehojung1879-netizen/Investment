"""전향적 모의투자 원장. 추가만 가능하고, 이미 있는 선정월은 다시 쓰지 않는다. 주문을 내는 기능은 없다.

기록 종류
- REGISTRATION: 장부 정의와 AI-EDGE-01 원본 식별값. AI 장부는 사용자 승인 전까지 후보 상태다.
- MONTHLY(종류 표시가 없는 옛 기록 포함): 신호월 마지막 거래일 종가 이후, 다음 거래일 개장 전에만 만든다.
- AI_APPROVAL: 원장에 등록한 뒤 처음 열리는 거래일의 종가로만 진입한다. 승인 시각과 등록 시각을 따로 남기고, 진입일은 등록 시각으로 정한다.
체결 가정은 다음 거래일 종가, 편도 비용은 주식 0.25%, ETF 0.10%다(백테스트의 월말 종가 체결 가정과 다르다).
"""
import argparse
import calendar
import csv
import hashlib
import io
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

SCHEMA, FEE, ETF_FEE = "top5-paper-2", .0025, .0010
ETFS = ("SPY", "QQQ", "XLK", "SPMO")
LISTS = {"NEW_QUANT_TOP5": "top5", "NEW_QUANT_TOP10": "top10", "NEW_QUANT_TOP20": "top20"}
OLD5 = ("ADBE", "FCNCA", "CRM", "ANF", "BSY")          # AI-EDGE-01의 A. 2026-12-24 옛 근사 명단이며 새 정량 명단과 다른 집합이다
AI5 = ("FCNCA", "MSFT", "ADBE", "META", "CRM")         # AI-EDGE-01의 B. 옛 후보 20개에서 AI가 고른 5개
BOOKS = {
    "OLD_QUANT_TOP5": "기존 정량 Top 5 (고정 보유)", "NEW_QUANT_TOP5": "신규 정량 Top 5", "NEW_QUANT_TOP10": "신규 정량 Top 10", "NEW_QUANT_TOP20": "신규 정량 Top 20",
    "AI_EDGE_01_TOP5": "AI-EDGE-01 AI 선정 5개", "SPY": "SPY", "QQQ": "QQQ", "XLK": "XLK", "SPMO": "SPMO"}
MIN_COVERAGE, UNIVERSE = .90, 1000
# 임시 휴장(국가 애도일 등)이 생기면 공지 뒤 여기에 추가한다. 넣지 않으면 그날은 '거래일 누락'으로 멈춘다
EXTRA_CLOSED = set()


def _easter(y):
    a, b, c = y % 19, y // 100, y % 100; d, e = divmod(b, 4); g = (8 * b + 13) // 25; h = (19 * a + b - d - g + 15) % 30; i, k = divmod(c, 4); m = (32 + 2 * e + 2 * i - h - k) % 7; n = (a + 11 * h + 22 * m) // 451
    mo, da = divmod(h + m - 7 * n + 114, 31); return date(y, mo, da + 1)


def holidays(y):
    """뉴욕증시 정기 휴장일. 임시 휴장(국장 등)은 반영하지 못한다"""
    def nth(m, wd, n):
        d = date(y, m, 1); d += timedelta((wd - d.weekday()) % 7); return d + timedelta(7 * (n - 1))
    last_may = max(date(y, 5, k) for k in range(25, 32) if date(y, 5, k).weekday() == 0); H = {nth(1, 0, 3), nth(2, 0, 3), _easter(y) - timedelta(2), last_may, nth(9, 0, 1), nth(11, 3, 4)}
    for m, d in ((1, 1), (6, 19), (7, 4), (12, 25)):
        x = date(y, m, d)
        if x.weekday() == 5:
            if m != 1:
                H.add(x - timedelta(1))
        else:
            H.add(x + timedelta(1) if x.weekday() == 6 else x)
    return H


def is_session(d): return d.weekday() < 5 and d not in holidays(d.year) and d not in EXTRA_CLOSED


def last_session(month):
    d = date(month // 100 + (month % 100 == 12), month % 100 % 12 + 1, 1) - timedelta(1)
    while not is_session(d):
        d -= timedelta(1)
    return d


def next_session(d):
    d += timedelta(1)
    while not is_session(d):
        d += timedelta(1)
    return d


def window(month):
    """영수증을 만들 수 있는 UTC 구간. 종가 확정 여유로 21:30 UTC부터, 다음 거래일 13:30 UTC(서머타임 기준 개장) 전까지"""
    e = last_session(month); n = next_session(e)
    return datetime(e.year, e.month, e.day, 21, 30, tzinfo=timezone.utc), datetime(n.year, n.month, n.day, 13, 30, tzinfo=timezone.utc)


def sessions(a, b):
    """a부터 b까지(양끝 포함) 거래일"""
    d, out = a, []
    while d <= b:
        if is_session(d):
            out.append(d)
        d += timedelta(1)
    return out


def closed_through(now):
    """now 시각에 종가가 확정된 마지막 거래일"""
    d = now.date()
    while not is_session(d) or now < datetime(d.year, d.month, d.day, 21, 30, tzinfo=timezone.utc):
        d -= timedelta(1); now = datetime(d.year, d.month, d.day, 23, 59, tzinfo=timezone.utc)
    return d


def canon(o): return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(r): return hashlib.sha256(canon({k: v for k, v in r.items() if k != "digest"}).encode()).hexdigest()


def kind(r): return r.get("recordType", "MONTHLY")


def head_path(ledger): return Path(str(ledger) + ".head.json")


def read(ledger, require_head=True):
    """사슬과 머리 기록을 함께 확인한다. 사슬만으로는 마지막 기록이 통째로 사라진 것을 알 수 없다"""
    p, h = Path(ledger), head_path(ledger); rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []; prev = None
    for r in rows:
        if r["digest"] != digest(r) or r["previousDigest"] != prev:
            raise SystemExit("원장이 훼손됐다: 요약값 불일치")
        prev = r["digest"]
    if h.exists():
        x = json.loads(h.read_text(encoding="utf-8"))
        if x["records"] != len(rows) or x["lastDigest"] != prev:
            raise SystemExit(f"원장 끝부분이 사라졌거나 머리 기록과 다르다: 머리 {x['records']}건, 원장 {len(rows)}건")
    elif rows and require_head:
        raise SystemExit("원장 머리 기록이 없다. 저장소에서 복원한다(store.py restore)")
    return rows


def append(ledger, r, rows):
    r["previousDigest"] = rows[-1]["digest"] if rows else None; r["digest"] = digest(r); p = Path(ledger); p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(canon(r) + "\n")
    head_path(ledger).write_text(json.dumps(dict(records=len(rows) + 1, lastDigest=r["digest"], lastCreatedAt=r["createdAt"]), ensure_ascii=False), encoding="utf-8")
    if read(ledger)[-1]["digest"] != r["digest"]:
        raise SystemExit("기록 직후 확인에 실패했다")
    return r


def stamp(now): return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def check_list(lst, strict=True):
    """명단이 기록 조건을 만족하는지 본다. strict면 종목별 가격일·공시일까지 요구한다"""
    cov = lst["coverage"]
    if cov["universe"] != UNIVERSE or not MIN_COVERAGE * UNIVERSE <= cov["eightSignals"] <= UNIVERSE:
        raise ValueError("coverage")
    if str(pd.Timestamp(lst["lastPrice"]).date()) != lst["asOf"]:
        raise ValueError("stale price")
    top = lst["lists"]["top20"]
    if len(top) != 20 or len({x["ticker"] for x in top}) != 20 or any(not x["ticker"] or x["signals"] < 8 or not math.isfinite(x["score"]) for x in top):
        raise ValueError("invalid top20")
    if any(lst["lists"][f"top{n}"] != top[:n] for n in (5, 10)):
        raise ValueError("inconsistent lists")
    if any(a["score"] < b["score"] for a, b in zip(top, top[1:])):
        raise ValueError("scores not sorted")
    if not strict:
        return
    for x in top:
        if x.get("priceDate") != lst["asOf"] or not (isinstance(x.get("price"), (int, float)) and math.isfinite(x["price"]) and x["price"] > 0):
            raise ValueError(f"stale or missing price: {x['ticker']}")
        filed = [d for d in (x.get("annualFiled"), x.get("quarterFiled")) if d]
        if not filed or max(filed) > lst["asOf"]:
            raise ValueError(f"filing date: {x['ticker']}")
    if len({x["issuer"] for x in top}) != 20:
        raise ValueError("duplicate issuer")


def reasons(prev, cur, n, ranking):
    """직전 같은 시작위상 명단과 비교한 매수·보유·교체·탈락 사유"""
    out = {t: "HOLD" if t in prev else ("NEW" if not prev else "REPLACE_IN") for t in cur}
    for t in prev:
        if t in cur:
            continue
        q = (ranking or {}).get(t)
        out[t] = "DROP:NOT_IN_UNIVERSE" if q is None else f"DROP:{q['excluded']}" if q.get("excluded") else f"DROP:RANK_{q['rank']}_BELOW_{n}"
    return out


def register(ledger, ai_hashes=None, now=None):
    """장부 정의를 원장 첫 기록으로 남긴다. 보유는 없다"""
    now = now or datetime.now(timezone.utc); rows = read(ledger)
    if any(kind(r) == "REGISTRATION" for r in rows):
        raise SystemExit("장부 등록 기록이 이미 있다")
    if rows:
        raise SystemExit("등록은 첫 기록이어야 한다")
    return append(ledger, dict(schema=SCHEMA, recordType="REGISTRATION", evidenceClass="PROSPECTIVE_PAPER", createdAt=stamp(now), books=BOOKS, stockOneWayFee=FEE, etfOneWayFee=ETF_FEE,
                               fixedMembers=dict(OLD_QUANT_TOP5=list(OLD5), AI_EDGE_01_TOP5=list(AI5)), aiEdge01=dict(status="CANDIDATE_NOT_SEALED", predictions=60, sourceSha256=ai_hashes or {}, note="원본은 사용자가 보관한 묶음에 있다. 승인 전에는 진입하지 않는다"),
                               rules=dict(execution="다음 거래일 종가", quantRebalance="분기 교체, 시작위상 3개", backfill="FORBIDDEN")), rows)


def horizon_end(entry, months):
    """진입일에서 n개월 뒤 같은 날. 휴장이면 다음 거래일이다(AI-EDGE-01 원안의 평가 종료일과 같은 규칙)"""
    k = entry.year * 12 + entry.month - 1 + months; y, m = k // 12, k % 12 + 1; d = date(y, m, min(entry.day, calendar.monthrange(y, m)[1])); return d if is_session(d) else next_session(d)


def ai_predictions(files, reg):
    """원본 파일이 등록 때의 해시와 같은지 확인하고 예측의 개수·기간만 돌려준다. 예측 내용은 원장에 넣지 않는다"""
    want = reg["aiEdge01"]["sourceSha256"]; have = {Path(f).name: Path(f).read_bytes() for f in files}
    if not want or {k: hashlib.sha256(v).hexdigest() for k, v in have.items()} != want:
        raise SystemExit("AI-EDGE-01 원본이 등록된 해시와 다르거나 빠졌다")
    name = next(k for k in have if k.endswith(".csv")); q = list(csv.DictReader(io.StringIO(have[name].decode("utf-8-sig")))); H = {}
    for r in q:
        H.setdefault(int(r["horizon_m"]), set()).add((r["entry_rule"].split()[0], r["end_date"]))
    names = {r["ticker"] for r in q}
    if len(q) != reg["aiEdge01"]["predictions"] or len({(r["ticker"], r["horizon_m"]) for r in q}) != len(names) * len(H) != len(q) or any(len(v) != 1 for v in H.values()):
        raise SystemExit("예측 묶음의 구성이 다르다")
    return dict(file=name, sha256=want[name], count=len(q), companies=len(names), createdAt=min(r["created_utc"] for r in q), horizons=[dict(months=h, count=sum(int(r["horizon_m"]) == h for r in q), originalEntry=e, originalEnd=x) for h, v in sorted(H.items()) for e, x in v])


def approve_ai(ledger, approver, now=None, approved_at=None, predictions=None):
    """사용자가 AI-EDGE-01을 확정 승인했을 때만 실행한다. 등록 시각 뒤에 처음 열리는 거래일 종가로 진입하고, 비교 상대인 기존 정량 5개와 ETF도 같은 날 진입시킨다"""
    now = now or datetime.now(timezone.utc); rows = read(ledger); reg = next((r for r in rows if kind(r) == "REGISTRATION"), None)
    if reg is None or not approver.strip():
        raise SystemExit("장부 등록과 승인자 표시가 먼저 필요하다")
    if any(kind(r) == "AI_APPROVAL" for r in rows):
        raise SystemExit("이미 승인됐다")
    if approved_at and datetime.fromisoformat(approved_at.replace("Z", "+00:00")) > now:
        raise SystemExit("승인 시각이 등록 시각보다 늦다")
    d = now.date(); opened = datetime(d.year, d.month, d.day, 13, 30, tzinfo=timezone.utc); s = d if is_session(d) and now < opened else next_session(d)
    P = None if predictions is None else dict(predictions, horizons=[dict(h, end=str(horizon_end(s, h["months"]))) for h in predictions["horizons"]]); same = P is None or all(h["originalEntry"] == str(s) for h in P["horizons"])
    if P and same and any(h["end"] != h["originalEnd"] for h in P["horizons"]):
        raise SystemExit("진입일이 원안과 같은데 평가 종료일이 다르다")
    return append(ledger, dict(schema=SCHEMA, recordType="AI_APPROVAL", evidenceClass="PROSPECTIVE_PAPER", createdAt=stamp(now), approvedAt=approved_at, approver=approver.strip(), executionSession=str(s), oneWayFee=FEE, etfOneWayFee=ETF_FEE,
                               holdings=dict(AI_EDGE_01_TOP5=reg["fixedMembers"]["AI_EDGE_01_TOP5"], OLD_QUANT_TOP5=reg["fixedMembers"]["OLD_QUANT_TOP5"]), etfComparators=list(ETFS), sourceSha256=reg["aiEdge01"]["sourceSha256"], predictions=P, realAccount=False,
                               note=None if same and str(s) == "2026-12-28" else "원안의 2026-12-28 종가 진입과 다르다. 평가 종료일은 실제 진입일에서 다시 계산했고 예측값은 바꾸지 않았다"), rows)


def receipt(lst, ledger, now=None, context=None):
    """context: ranking(종목별 순위·제외 사유), inputs(입력 식별값), commit(코드 커밋), alternate(전사 시총 경로 명단). 주어지면 종목별 최신성까지 검사한다"""
    now = now or datetime.now(timezone.utc); m = lst["signalMonth"]; a, b = window(m); rows = read(ledger); context = context or {}
    if not a <= now < b:
        raise SystemExit(f"기록 가능 시각이 아니다: {a:%Y-%m-%d %H:%M}~{b:%Y-%m-%d %H:%M} UTC")
    if lst["asOf"] != str(last_session(m)):
        raise SystemExit(f"기준일 {lst['asOf']} 이 월말 거래일 {last_session(m)} 과 다르다")
    done = [r for r in rows if kind(r) == "MONTHLY"]
    if any(r["signalMonth"] == m for r in done):
        raise SystemExit(f"{m} 영수증이 이미 있다")
    blocked = lst["status"] != "APPROXIMATE"
    if not blocked:
        check_list(lst, strict=bool(context))
    same = [r for r in done if r["startPhase"] == m % 100 % 3 and r["holdings"]]; before = same[-1]["holdings"] if same else {}
    H = None if blocked else {k: [x["ticker"] for x in v] for k, v in lst["lists"].items()}
    r = dict(schema=SCHEMA, recordType="MONTHLY", evidenceClass="PROSPECTIVE_PAPER", signalMonth=m, startPhase=m % 100 % 3, createdAt=stamp(now), asOf=lst["asOf"], executionSession=str(next_session(last_session(m))), oneWayFee=FEE, etfOneWayFee=ETF_FEE, listStatus=lst["status"], ruleVersion=lst["ruleVersion"], shareBasis=lst.get("shareBasis", "REPLICA"),
             codeSha256=lst["codeSha256"], codeCommit=context.get("commit"), inputs=context.get("inputs"), coverage=lst["coverage"], holdings=H, benchmarks=list(ETFS), scores=None if blocked else {x["ticker"]: x["score"] for x in lst["lists"]["top20"]},
             reasons=None if blocked else {k: reasons(before.get(k, []), H[k], int(k[3:]), context.get("ranking")) for k in H}, evidence=None if blocked or not context else {x["ticker"]: {k: v for k, v in x.items() if k != "ticker"} for x in lst["lists"]["top20"]},
             alternate=context.get("alternate"), missing=context.get("missing"), unresolved="LOW_COVERAGE" if blocked else None)
    return append(ledger, r, rows)


def instruments(rows):
    out = set()
    for r in rows:
        for v in [*(r.get("holdings") or {}).values(), *((r.get("alternate") or {}).get("lists") or {}).values()]:
            out |= set(v)
    return out | (set(OLD5) if any(kind(r) == "MONTHLY" for r in rows) else set())


def _good(d): return d.map(lambda x: pd.notna(x) and math.isfinite(x) and x > 0)


def _walk(segments, daily, fee, end):
    """segments: [(진입일, 종목들)]. 반환 (자산 경로, 미확정 사유). 거래일이 하루라도 비거나 가격이 이상하면 수치를 내지 않는다"""
    nav, prev, path = 1., {}, {}
    for i, (s, ids) in enumerate(segments):
        e = segments[i + 1][0] if i + 1 < len(segments) else end
        need = [pd.Timestamp(x) for x in sessions(s, e)]; lost = [str(x.date()) for x in need if x not in daily.index]
        if e < s or lost or not need:
            return {}, "SESSION_MISSING", lost[:5]
        d = daily.reindex(columns=ids).loc[need]; bad = [t for t in ids if not _good(d[t]).all()]
        if bad:
            return {}, "INVALID_PRICE", bad
        new = {t: 1 / len(ids) for t in ids}; cost = sum(abs(new.get(t, 0) - prev.get(t, 0)) for t in set(new) | set(prev)) * fee
        g = (d / d.iloc[0]).mean(axis=1) * nav * (1 - cost); path.update(g.to_dict()); nav = float(g.iloc[-1]); w = d.iloc[-1] / d.iloc[0]; prev = (w / w.sum()).to_dict()
    return path, None, []


def _summary(path):
    y = pd.Series(path).sort_index(); peak = y.cummax().clip(lower=1.)
    return dict(start=str(y.index[0].date()), end=str(y.index[-1].date()), sessions=len(y), returnPct=round((y.iloc[-1] - 1) * 100, 2), maxDrawdownPct=round(float((y / peak - 1).min()) * 100, 2))


def _check_daily(daily):
    if not daily.index.is_unique or not daily.index.is_monotonic_increasing or not daily.columns.is_unique:
        raise ValueError("invalid daily index")


def performance(rows, daily, book="top5", bench="SPY", through=None):
    """정량 명단의 시작위상별 성과. 막힌 달·빠진 달·빠진 거래일·이상 가격이 있으면 그 위상은 수치 없이 사유만 낸다"""
    _check_daily(daily); rows = [r for r in rows if kind(r) == "MONTHLY"]; out = {}; end = through or (daily.index.max().date() if len(daily) else None)
    for ph in sorted({r["startPhase"] for r in rows}):
        q = sorted((r for r in rows if r["startPhase"] == ph), key=lambda r: r["signalMonth"])
        months = [r["signalMonth"] for r in q]; gap = [_add(a, 3) for a, b in zip(months, months[1:]) if _add(a, 3) != b]
        if any(not r["holdings"] for r in q):
            out[str(ph)] = dict(incomplete="BLOCKED_RECEIPT", detail=[r["signalMonth"] for r in q if not r["holdings"]]); continue
        if gap or (end and window(_add(months[-1], 3))[1].date() <= end):
            out[str(ph)] = dict(incomplete="RECEIPT_MISSING", detail=gap or [_add(months[-1], 3)]); continue
        segs = [(date.fromisoformat(r["executionSession"]), r["holdings"][book]) for r in q]
        if end is None or end < segs[0][0]:
            out[str(ph)] = dict(incomplete="NOT_STARTED", detail=[str(segs[0][0])]); continue
        segs = [x for x in segs if x[0] <= end]; path, why, detail = _walk(segs, daily, q[0]["oneWayFee"], end)
        if why:
            out[str(ph)] = dict(incomplete=why, detail=detail); continue
        o = _summary(path); B = {}
        for t in dict.fromkeys((bench,) + ETFS):
            p, w, x = _walk([(segs[0][0], [t])], daily, q[0].get("etfOneWayFee", 0.), end); B[t] = dict(incomplete=w) if w else {k: _summary(p)[k] for k in ("returnPct", "maxDrawdownPct")}
        if "returnPct" not in B[bench]:
            out[str(ph)] = dict(incomplete="INVALID_PRICE", detail=[bench]); continue
        b = daily[bench]; o.update(benchmarkPct=round((b[pd.Timestamp(o["end"])] / b[pd.Timestamp(o["start"])] - 1) * 100, 2), benchmarksNet=B, incomplete=None); out[str(ph)] = o
    return out


def _add(m, n):
    q = m // 100 * 12 + m % 100 - 1 + n; return q // 12 * 100 + q % 12 + 1


def evaluate(rows, daily, now=None):
    """아홉 장부 전체. 수치가 없는 장부는 사유를 낸다. AI 장부는 승인 기록이 있어야만 계산한다"""
    now = now or datetime.now(timezone.utc); end = closed_through(now); monthly = [r for r in rows if kind(r) == "MONTHLY"]; ok = next((r for r in rows if kind(r) == "AI_APPROVAL"), None); out = {}
    first = date.fromisoformat(monthly[0]["executionSession"]) if monthly else None

    def fixed(s, ids, fee):
        if s is None or end < s:
            return dict(incomplete="NOT_STARTED", detail=[str(s)] if s else [])
        path, why, detail = _walk([(s, list(ids))], daily, fee, end); return dict(incomplete=why, detail=detail) if why else dict(_summary(path), incomplete=None)
    _check_daily(daily)
    for b in BOOKS:
        if b in LISTS:
            P = performance(monthly, daily, LISTS[b], through=end); good = [x for x in P.values() if x["incomplete"] is None]
            out[b] = dict(phases=P, startedPhases=len(good), averageReturnPct=round(sum(x["returnPct"] for x in good) / len(good), 2) if good and len(good) == len(P) else None, incomplete=None if good and len(good) == len(P) else "SEE_PHASES" if P else "NOT_STARTED")
        elif b in ETFS:
            out[b] = fixed(first, [b], ETF_FEE)
        elif b == "OLD_QUANT_TOP5":
            out[b] = fixed(first, OLD5, FEE)
        elif ok is None:
            out[b] = dict(incomplete="CANDIDATE_AWAITING_USER_APPROVAL")
        else:
            s = date.fromisoformat(ok["executionSession"]); out[b] = dict(fixed(s, ok["holdings"][b], FEE), pairedOldQuantTop5=fixed(s, ok["holdings"]["OLD_QUANT_TOP5"], FEE), pairedEtf={t: fixed(s, [t], ETF_FEE) for t in ETFS})
    other = [{**r, "holdings": (r.get("alternate") or {}).get("lists") or None} for r in monthly]      # 회사 전체 시총 경로. 아홉 장부와 섞지 않는 참고값이다
    return dict(asOf=str(end), books=out, reference={f"COMPANY_BASIS_TOP{n}": performance(other, daily, f"top{n}", through=end) for n in (5, 10, 20)})


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--ledger", required=True); a.add_argument("--list"); a.add_argument("--register", action="store_true"); a.add_argument("--ai-source", action="append", default=[], help="해시만 기록할 AI-EDGE-01 원본 파일"); a.add_argument("--approve-ai", metavar="승인자"); a.add_argument("--approved-at", help="사용자가 승인한 UTC 시각"); a = a.parse_args(argv)
    if a.register:
        r = register(a.ledger, {Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in a.ai_source})
    elif a.approve_ai:
        if not a.ai_source:
            raise SystemExit("--ai-source로 AI-EDGE-01 원본 파일을 모두 지정한다")
        r = approve_ai(a.ledger, a.approve_ai, approved_at=a.approved_at, predictions=ai_predictions(a.ai_source, next(x for x in read(a.ledger) if kind(x) == "REGISTRATION")))
    elif a.list:
        r = receipt(json.loads(Path(a.list).read_text(encoding="utf-8")), a.ledger)
    else:
        raise SystemExit("--register, --approve-ai, --list 중 하나가 필요하다")
    print("기록", kind(r), r.get("signalMonth", ""), r["digest"][:16]); return 0


if __name__ == "__main__":
    sys.exit(main())
