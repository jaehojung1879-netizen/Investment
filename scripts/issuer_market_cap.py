"""미국 발행사 시가총액을 SEC 신고 주식 수와 종가로 다시 계산한다. 매일 산출물의 시총을 검산하는 용도다.

- 주식 수: 기준일까지 접수된 가장 최근 값. 표지 주식 수(dei)를 먼저 쓰고, 클래스가 여럿이라 표지 합계가 없는 회사는
  재무상태표의 발행사 전체 보통주 수(us-gaap)를 쓴다. 클래스가 여럿이면 대표 클래스의 종가를 전체 주식에 곱한다.
- 분할: 주식 수 기준일 뒤의 분할을 반영한다. Yahoo 종가는 이미 분할 조정값이라 과거 기준일에도 같은 식이 맞는다.
- 읽지 못한 회사는 None이다. 다른 날짜나 다른 회사의 값으로 채우지 않는다.
data.sec.gov만 순차로 부른다. SEC 원문 서버(www.sec.gov)는 동시 요청을 제한한다.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

UA = "investment-desk-client/1.0"
YAHOO_UA = "Mozilla/5.0"      # 기존 월말 수집기(collect.py)와 같은 값
SEC_PAUSE = 0.25
MAX_AGE_DAYS = 200
CONCEPTS = (("dei", "EntityCommonStockSharesOutstanding"), ("us-gaap", "CommonStockSharesOutstanding"))
# 클래스마다 경제적 지분이 달라 주식 수를 더할 수 없는 발행사(버크셔 A 1주 = B 1,500주)
UNEQUAL_CLASSES = {1067983}


class SourceError(RuntimeError):
    """자료원이 답하지 않았거나 읽을 수 없는 답을 했다."""


def fetch(url: str, tries: int = 3, timeout: int = 20) -> bytes:
    ua = YAHOO_UA if url.startswith("https://query1.finance.yahoo.com/") else UA
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua}), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:      # 거절과 속도 제한은 되풀이하지 않는다
            if e.code < 500 or i == tries - 1:
                raise SourceError(f"HTTP_{e.code}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if i == tries - 1:
                raise SourceError(f"NETWORK_{type(e).__name__}") from e
        time.sleep(1.5 * (i + 1))
    raise SourceError("NO_RESPONSE")


def symbol(s: str | None) -> str:
    return re.sub(r"[./ ]", "-", (s or "").strip().upper())


def yahoo(ticker: str, start: date, end: date, get=fetch) -> dict:
    """분할 조정 종가(배당 미조정)와 분할 이력, 통화."""
    p = [int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp()) for d in (start, end + timedelta(days=1))]
    r = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}"
                       f"?period1={p[0]}&period2={p[1]}&interval=1d&events=split"))
    r = (r["chart"].get("result") or [None])[0]
    if not r or not r.get("timestamp"):
        raise SourceError("NO_PRICE")
    off = r["meta"].get("gmtoffset", 0)

    def day(t):
        return datetime.fromtimestamp(t + off, timezone.utc).date().isoformat()
    closes = {day(t): c for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c is not None}
    splits = {day(s["date"]): s["numerator"] / s["denominator"]
              for s in ((r.get("events") or {}).get("splits") or {}).values()}
    return {"closes": closes, "splits": splits, "currency": r["meta"].get("currency")}


def share_facts(cik: int, get=fetch) -> list[dict]:
    out = []
    for taxonomy, name in CONCEPTS:
        time.sleep(SEC_PAUSE)
        try:
            d = json.loads(get(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/{taxonomy}/{name}.json"))
        except SourceError as e:
            if str(e) == "HTTP_404":
                continue
            raise
        out += [{**{k: x[k] for k in ("end", "val", "filed", "form", "accn")}, "concept": name} for x in d["units"].get("shares", [])]
    return out


def shares_at(facts: list[dict], as_of: str) -> dict:
    """기준일까지 접수된 값 가운데 가장 최근 것. 같은 날짜면 표지 값을 먼저 쓴다."""
    floor = (date.fromisoformat(as_of) - timedelta(days=MAX_AGE_DAYS)).isoformat()
    order = [c[1] for c in CONCEPTS]
    ok = [f for f in facts if f["filed"] <= as_of and floor <= f["end"] <= as_of and f["val"] > 0]
    if not ok:
        raise SourceError("NO_RECENT_SHARES")
    return max(ok, key=lambda f: (f["end"], -order.index(f["concept"]), f["filed"]))


def issuer_cap(cik: int, as_of: str, facts: list[dict], price: dict) -> dict:
    if cik in UNEQUAL_CLASSES:
        raise SourceError("UNEQUAL_CLASSES")
    if price["currency"] != "USD" or as_of not in price["closes"]:
        raise SourceError("NO_USD_CLOSE")
    f = shares_at(facts, as_of)
    n = f["val"]
    for d, k in price["splits"].items():
        if d > f["end"]:
            n *= k
    return {"mcap": n * price["closes"][as_of], "shares": n, "sharesAsOf": f["end"], "filed": f["filed"], "form": f["form"],
            "accession": f["accn"], "concept": f["concept"], "close": price["closes"][as_of]}
