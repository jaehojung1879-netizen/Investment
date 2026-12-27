"""미국 자료 공급자가 이 저장소의 키로 무엇을 실제로 주는지 항목별로 확인한다. 저장소에는 아무것도 쓰지 않는다.

`probe_us_pit_fundamentals.py --capabilities`로 실행하므로 새 workflow가 필요 없다.
값은 출력하지 않는다. HTTP 상태, 행 수, 날짜 범위, 필드 이름, 공급자 오류 문장만 남기고 키는 지운다.
키가 없으면 KEY_NOT_INJECTED이며 자료가 없다는 뜻이 아니다.
이익 전망은 필드에 관측일이 있을 때만 과거 시점 자료로 쓸 수 있다. 회계기간 날짜만 있으면 현재 전망이다.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

FMP, FH, PG, SF = "https://financialmodelingprep.com/stable", "https://finnhub.io/api/v1", "https://api.polygon.io", "https://backend.simfin.com/api/v3"
KEYS = {"FMP": "FMP_API_KEY", "FINNHUB": "FINNHUB_API_KEY", "MASSIVE": "POLYGON_API_KEY", "SIMFIN": "SIMFIN_API_KEY", "FRED": "FRED_API_KEY"}
PACE = {"FMP": .5, "FINNHUB": 1.1, "MASSIVE": 12.5, "SIMFIN": .6, "FRED": .6}      # Massive 무료 한도는 분당 5회다
# (공급자, 항목, 주소). LEFT는 상장폐지 표본(트위터)이다
CHECKS = (
    ("FINNHUB", "현재 가격", f"{FH}/quote?symbol=AAPL"), ("FINNHUB", "과거 가격", f"{FH}/stock/candle?symbol=AAPL&resolution=D&from=1262304000&to=1293840000"), ("FINNHUB", "배당", f"{FH}/stock/dividend?symbol=AAPL&from=2010-01-01&to=2026-12-31"), ("FINNHUB", "분할", f"{FH}/stock/split?symbol=AAPL&from=2010-01-01&to=2026-12-31"),
    ("FINNHUB", "과거 시가총액", f"{FH}/stock/historical-market-cap?symbol=AAPL&from=2010-01-01&to=2026-12-31"), ("FINNHUB", "재무제표(신고 원문)", f"{FH}/stock/financials-reported?symbol=AAPL&freq=quarterly"), ("FINNHUB", "재무제표(ASML)", f"{FH}/stock/financials-reported?symbol=ASML&freq=annual"),
    ("FINNHUB", "이익 전망", f"{FH}/stock/eps-estimate?symbol=AAPL&freq=quarterly"), ("FINNHUB", "투자의견 추이", f"{FH}/stock/recommendation?symbol=AAPL"), ("FINNHUB", "실적·서프라이즈", f"{FH}/stock/earnings?symbol=AAPL"), ("FINNHUB", "과거 실적발표 일정", f"{FH}/calendar/earnings?symbol=AAPL&from=2015-01-01&to=2015-12-31"), ("FINNHUB", "최근 실적발표 일정", f"{FH}/calendar/earnings?symbol=AAPL&from=2026-06-01&to=2026-12-31"), ("FINNHUB", "상장폐지 기업 재무", f"{FH}/stock/financials-reported?symbol=TWTR&freq=quarterly"),
    ("FMP", "현재 가격", f"{FMP}/quote?symbol=AAPL"), ("FMP", "과거 가격", f"{FMP}/historical-price-eod/full?symbol=AAPL&from=2010-01-01&to=2010-12-31"), ("FMP", "배당 조정 가격", f"{FMP}/historical-price-eod/dividend-adjusted?symbol=AAPL&from=2010-01-01&to=2010-12-31"), ("FMP", "배당", f"{FMP}/dividends?symbol=AAPL"), ("FMP", "분할", f"{FMP}/splits?symbol=AAPL"),
    ("FMP", "과거 시가총액", f"{FMP}/historical-market-capitalization?symbol=AAPL&from=2010-01-01&to=2010-12-31"), ("FMP", "과거 시가총액(ASML)", f"{FMP}/historical-market-capitalization?symbol=ASML&from=2026-11-01&to=2026-12-24"), ("FMP", "유통 주식 수", f"{FMP}/shares-float?symbol=ASML"), ("FMP", "재무제표", f"{FMP}/income-statement?symbol=AAPL&period=quarter&limit=5"),
    ("FMP", "이익 전망", f"{FMP}/analyst-estimates?symbol=AAPL&period=annual&limit=10"), ("FMP", "실적·서프라이즈", f"{FMP}/earnings?symbol=AAPL"), ("FMP", "목표가 변경 기록", f"{FMP}/price-target-news?symbol=AAPL&limit=10"), ("FMP", "투자의견 변경 기록", f"{FMP}/grades?symbol=AAPL"), ("FMP", "상장폐지 목록", f"{FMP}/delisted-companies?page=0&limit=100"), ("FMP", "상장폐지 기업 가격", f"{FMP}/historical-price-eod/full?symbol=TWTR&from=2020-01-01&to=2020-12-31"), ("FMP", "종목코드 변경", f"{FMP}/symbol-change"),
    ("MASSIVE", "과거 가격", f"{PG}/v2/aggs/ticker/AAPL/range/1/day/2015-01-01/2015-12-31"), ("MASSIVE", "최근 가격", f"{PG}/v2/aggs/ticker/AAPL/range/1/day/2026-01-01/2026-12-24"), ("MASSIVE", "과거 시점 주식 수·시총", f"{PG}/v3/reference/tickers/AAPL?date=2015-06-30"), ("MASSIVE", "주식 수·시총(ASML)", f"{PG}/v3/reference/tickers/ASML?date=2026-12-24"), ("MASSIVE", "배당", f"{PG}/v3/reference/dividends?ticker=AAPL&limit=1000"), ("MASSIVE", "분할", f"{PG}/v3/reference/splits?ticker=AAPL"), ("MASSIVE", "상장폐지 목록", f"{PG}/v3/reference/tickers?active=false&market=stocks&limit=1000"), ("MASSIVE", "상장폐지 기업 정보", f"{PG}/v3/reference/tickers/TWTR?date=2020-06-30"),
    ("SIMFIN", "과거 가격", f"{SF}/companies/prices/compact?ticker=AAPL&start=2015-01-01&end=2015-12-31"), ("SIMFIN", "최근 가격", f"{SF}/companies/prices/compact?ticker=AAPL&start=2026-01-01&end=2026-12-24"), ("SIMFIN", "과거 주식 수", f"{SF}/companies/common-shares-outstanding?ticker=AAPL&start=2010-01-01&end=2026-12-31"), ("SIMFIN", "재무제표", f"{SF}/companies/statements/compact?ticker=AAPL&statements=pl&period=q1,q2,q3,q4&start=2015-01-01&end=2026-12-31"),
    ("FRED", "거시 지표", "https://api.stlouisfed.org/fred/series/observations?series_id=DGS10&file_type=json&observation_start=2026-01-01"), ("FRED", "발표 시점별 값", "https://api.stlouisfed.org/fred/series/vintagedates?series_id=CPIAUCSL&file_type=json"),
)
DATE = re.compile(r"^(?:19|20)\d\d-\d\d-\d\d")
OBSERVED = re.compile(r"publish|updated|observ|asof|created|knowledge|revis", re.I)


def request(vendor, url, key):
    h = {"User-Agent": "Mozilla/5.0 (compatible; research-probe)", "Accept": "application/json"}
    if vendor == "FINNHUB":
        h["X-Finnhub-Token"] = key
    elif vendor == "MASSIVE":
        h["Authorization"] = f"Bearer {key}"
    elif vendor == "SIMFIN":
        h["Authorization"] = f"api-key {key}"
    else:
        url += ("&" if "?" in url else "?") + ("apikey=" if vendor == "FMP" else "api_key=") + key
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=40) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return None, type(e).__name__.encode()


def rows_of(o):
    """응답에서 행 목록을 찾는다. 단일 객체는 한 행이다"""
    if isinstance(o, list):
        return o
    if isinstance(o, dict):
        for k in ("results", "data", "earningsCalendar", "historical", "observations", "vintage_dates"):
            if isinstance(o.get(k), list):
                return o[k]
            if isinstance(o.get(k), dict) and o[k]:
                return [o[k]]
        if o.get("s") == "no_data" or not any(v not in (None, 0, "", [], {}) for v in o.values()):
            return []
        return [o]
    return []


def describe(status, body, key):
    text = body.decode("utf-8", "replace").replace(key, "[KEY]") if key else body.decode("utf-8", "replace")
    if status is None:
        return dict(result="NETWORK_ERROR", http=None, message=text[:120])
    try:
        o = json.loads(text)
    except ValueError:
        return dict(result="NOT_JSON" if status == 200 else "REFUSED", http=status, message=re.sub(r"\s+", " ", text)[:200])
    if status != 200:
        m = next((str(o[k]) for k in ("error", "Error Message", "message", "error_message", "detail") if isinstance(o, dict) and o.get(k)), text)
        return dict(result={401: "KEY_REJECTED", 402: "PLAN_LIMIT", 403: "PLAN_LIMIT", 429: "RATE_LIMIT"}.get(status, "REFUSED"), http=status, message=re.sub(r"\s+", " ", m)[:200])
    if isinstance(o, dict) and (o.get("Error Message") or o.get("error")):
        return dict(result="REFUSED", http=200, message=str(o.get("Error Message") or o["error"])[:200])
    R = rows_of(o); D, F = [], set()

    def walk(v, name="", depth=0):
        if isinstance(v, dict):
            for k, x in v.items():
                if depth < 2:
                    F.add(k)
                walk(x, k, depth + 1)
        elif isinstance(v, list):
            for x in v:
                walk(x, name, depth + 1)
        elif isinstance(v, str) and DATE.match(v):
            D.append(v[:10])
        elif name == "t" and isinstance(v, (int, float)) and v > 1e9:
            D.append(time.strftime("%Y-%m-%d", time.gmtime(v / 1000 if v > 1e11 else v)))
    walk(R)
    return dict(result="SERVED" if R else "EMPTY", http=200, rows=len(R), firstDate=min(D) if D else None, lastDate=max(D) if D else None, fields=sorted(F)[:40], observationDateFields=sorted(f for f in F if OBSERVED.search(f)), more=bool(isinstance(o, dict) and o.get("next_url")))


def probe(env=None, ask=request, sleep=time.sleep, checks=CHECKS):
    env = os.environ if env is None else env; out, last = [], {}
    for v, item, url in checks:
        key = (env.get(KEYS[v]) or "").strip()
        if not key:
            out.append(dict(vendor=v, item=item, result="KEY_NOT_INJECTED", http=None)); continue
        wait = PACE[v] - (time.monotonic() - last.get(v, -1e9))
        if wait > 0:
            sleep(wait)
        s, b = ask(v, url, key); last[v] = time.monotonic(); out.append(dict(vendor=v, item=item, endpoint=url.split("?")[0], **describe(s, b, key)))
    return out


def main(output):
    out = probe()
    for r in out:
        print(f"{r['vendor']:<8} {r['item']:<18} {r['result']:<17} HTTP {r['http']} 행 {r.get('rows', '-')} {r.get('firstDate') or ''}~{r.get('lastDate') or ''} {r.get('message', '')}")
        if r.get("fields"):
            print("         필드:", ", ".join(r["fields"]), "| 관측일 필드:", ", ".join(r["observationDateFields"]) or "없음")
    with open(output, "w", encoding="utf-8") as f:
        json.dump(dict(contract="US_VENDOR_CAPABILITIES_V1", checkedAt=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), checks=out), f, ensure_ascii=False, indent=1)
    return 0 if any(r["result"] != "KEY_NOT_INJECTED" for r in out) else 3
