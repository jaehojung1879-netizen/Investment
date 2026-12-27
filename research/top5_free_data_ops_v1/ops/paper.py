"""전향적 모의투자 원장. 추가만 가능하고, 이미 있는 (선정월, 시작위상)은 다시 쓰지 않는다.

영수증은 신호월 마지막 거래일 종가 이후, 다음 거래일 개장 전에만 만든다. 그 밖의 시각에 만들면 거부한다.
체결 가정은 다음 거래일 종가이고 편도 비용은 0.25%다(백테스트의 월말 종가 체결 가정과 다르므로 차이를 함께 기록한다).
주문을 내는 기능은 없다.
"""
import argparse
import hashlib
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

SCHEMA, FEE = "top5-paper-1", .0025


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


def is_session(d): return d.weekday() < 5 and d not in holidays(d.year)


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


def canon(o): return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(r): return hashlib.sha256(canon({k: v for k, v in r.items() if k != "digest"}).encode()).hexdigest()


def read(ledger):
    p = Path(ledger); rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []; prev = None
    for r in rows:
        if r["digest"] != digest(r) or r["previousDigest"] != prev:
            raise SystemExit("원장이 훼손됐다: 요약값 불일치")
        prev = r["digest"]
    return rows


def receipt(lst, ledger, now=None):
    now = now or datetime.now(timezone.utc); m = lst["signalMonth"]; a, b = window(m); rows = read(ledger)
    if not a <= now < b:
        raise SystemExit(f"기록 가능 시각이 아니다: {a:%Y-%m-%d %H:%M}~{b:%Y-%m-%d %H:%M} UTC")
    if lst["asOf"] != str(last_session(m)):
        raise SystemExit(f"기준일 {lst['asOf']} 이 월말 거래일 {last_session(m)} 과 다르다")
    if any(r["signalMonth"] == m for r in rows):
        raise SystemExit(f"{m} 영수증이 이미 있다")
    blocked = lst["status"] != "APPROXIMATE"
    r = dict(schema=SCHEMA, evidenceClass="PROSPECTIVE_PAPER", signalMonth=m, startPhase=m % 100 % 3, createdAt=now.strftime("%Y-%m-%dT%H:%M:%SZ"), executionSession=str(next_session(last_session(m))), oneWayFee=FEE, listStatus=lst["status"], ruleVersion=lst["ruleVersion"], codeSha256=lst["codeSha256"], coverage=lst["coverage"],
             holdings=None if blocked else {k: [x["ticker"] for x in v] for k, v in lst["lists"].items()}, scores=None if blocked else {x["ticker"]: x["score"] for x in lst["lists"]["top20"]}, previousDigest=rows[-1]["digest"] if rows else None)
    r["digest"] = digest(r); p = Path(ledger); p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(canon(r) + "\n")
    return r


def performance(rows, daily, book="top5", bench="SPY"):
    """daily: 날짜 x 종목 수정종가. 시작위상 3개를 따로 굴리고 평균한다. 가격이 없는 보유 종목이 생기면 그 위상은 미확정으로 둔다"""
    out = {}
    for ph in sorted({r["startPhase"] for r in rows}):
        q = [r for r in rows if r["startPhase"] == ph and r["holdings"]]; nav, prev, path, why = 1., {}, {}, None
        for i, r in enumerate(q):
            s = pd.Timestamp(r["executionSession"]); e = pd.Timestamp(q[i + 1]["executionSession"]) if i + 1 < len(q) else daily.index.max(); ids = r["holdings"][book]
            if s not in daily.index:
                break
            miss = [t for t in ids if t not in daily or pd.isna(daily.at[s, t])]; d = daily.loc[s:e, [t for t in ids if t in daily]]
            if miss or d.isna().any().any():
                why = "PRICE_MISSING:" + ",".join(miss or d.columns[d.isna().any()]); break
            new = {t: 1 / len(ids) for t in ids}; cost = sum(abs(new.get(t, 0) - prev.get(t, 0)) for t in set(new) | set(prev)) * r["oneWayFee"]; g = (d / d.iloc[0]).mean(axis=1) * nav * (1 - cost)
            path.update(g.to_dict()); nav = float(g.iloc[-1]); w = d.iloc[-1] / d.iloc[0]; prev = (w / w.sum()).to_dict()
        if path:
            y = pd.Series(path).sort_index(); b = daily[bench].reindex(y.index); out[str(ph)] = dict(start=str(y.index[0].date()), end=str(y.index[-1].date()), returnPct=round((y.iloc[-1] - 1) * 100, 2), benchmarkPct=round((b.iloc[-1] / b.iloc[0] - 1) * 100, 2), maxDrawdownPct=round(float((y / y.cummax() - 1).min()) * 100, 2), incomplete=why)
    return out


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--list", required=True); a.add_argument("--ledger", required=True); a = a.parse_args(argv)
    r = receipt(json.loads(Path(a.list).read_text(encoding="utf-8")), a.ledger); print("기록", r["signalMonth"], r["digest"][:16]); return 0


if __name__ == "__main__":
    sys.exit(main())
