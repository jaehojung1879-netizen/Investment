"""투자 화면 자료: 시장 지표, 시장·산업·거시·기업 변화, 미국 시총 상위 5개 발행사.

    python scripts/build_desk_feed.py <site-data.json> <signal-history의 ledger 폴더>

scripts/update_ledger.py(매일 도는 ledger.yml)가 이 파일을 자식 프로세스로 부른다. 새 예약이나 워크플로가 없다.
표시 자료이며 어떤 점수, 순위 규칙, 비중, 주문도 바꾸지 않는다.

결과: <ledger>/research-strategies/investment-desk-v1/
    site/latest.json              화면이 읽는 자료
    site/publication-status.json  마지막 시도와 마지막 성공, latest.json의 SHA-256
    caps.jsonl                    거래일별 시총 상위 20개와 검산 결과. 추가 전용
    shares.json                   SEC에서 마지막으로 읽은 주식 수. SEC가 막힌 환경에서 검산에 쓴다
    briefing.json                 (선택) 사람이나 주간 점검이 원문을 읽고 쓴 요약. 이 파일은 읽기만 한다
부분 실패는 problems에 적고 나머지를 게시한다. 이전 값을 새 날짜로 다시 쓰지 않는다.
"""
from __future__ import annotations

import csv
import hashlib
import html
import json
import re
import statistics
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import issuer_market_cap as CAP  # noqa: E402

STUDY, SCHEMA = "investment-desk-v1", "investment-desk-feed-v1"
CHILD_TIMEOUT_SECONDS = 420
NY, SEOUL = ZoneInfo("America/New_York"), ZoneInfo("Asia/Seoul")
YAHOO_PAUSE = 0.15
UNIVERSE_MAP = ROOT / "research/top5_free_data_ops_v1/ops/data/universe_map.csv"
SEED_BRIEFING = ROOT / "docs/investment-desk-briefing.json"
SEED_SHARES = ROOT / "docs/investment-desk-shares.json"  # 첫 실행부터 SEC가 막혔을 때 쓰는 신고 주식 수. 200일이 지나면 쓰지 않는다

# (id, 표시 이름, 묶음, 단위)
QUOTES = (
    ("SPY", "SPY", "미국", "USD"), ("QQQ", "QQQ", "미국", "USD"), ("SPMO", "SPMO", "미국", "USD"),
    ("069500.KS", "KODEX 200", "한국", "KRW"),
)
INDUSTRIES = (
    ("SMH", "반도체"), ("IGV", "소프트웨어"), ("XLC", "커뮤니케이션"), ("XLY", "경기소비재"), ("XLF", "금융"), ("KRE", "지역은행"),
    ("XLI", "산업재"), ("ITA", "항공우주·방산"), ("XLE", "에너지"), ("XLV", "헬스케어"), ("XLP", "필수소비재"), ("XLU", "유틸리티"),
    ("XLB", "소재"), ("XLRE", "리츠"),
)
KR_INDUSTRIES = (("091160.KS", "한국 반도체"),)
NAMES = {"AAPL": "애플", "MSFT": "마이크로소프트", "NVDA": "엔비디아", "GOOGL": "알파벳", "AMZN": "아마존", "AVGO": "브로드컴", "META": "메타",
         "TSLA": "테슬라", "BRK-B": "버크셔 해서웨이", "LLY": "일라이 릴리", "WMT": "월마트", "JPM": "JP모건", "MU": "마이크론", "ORCL": "오라클",
         "V": "비자", "XOM": "엑슨모빌", "ADBE": "어도비", "CRM": "세일즈포스", "ANF": "애버크롬비", "ASML": "ASML", "FCNCA": "퍼스트시티즌스",
         "AMD": "AMD", "NFLX": "넷플릭스", "COST": "코스트코", "MA": "마스터카드", "JNJ": "존슨앤드존슨", "PLTR": "팔란티어"}
# 한 발행사의 여러 클래스 중 화면에 쓰는 증권. 시총 순서가 바뀌어도 증권이 날마다 바뀌지 않게 고정한다(#437과 같은 선택)
PRIMARY = {1652044: "GOOGL", 1067983: "BRK-B"}
LINK_HOSTS = {"www.federalreserve.gov", "www.bea.gov", "www.sec.gov", "data.sec.gov", "home.treasury.gov", "www.bls.gov", "www.congress.gov",
              "www.bok.or.kr", "investors.micron.com", "investors.broadcom.com", "nvidianews.nvidia.com", "apnews.com", "www.reuters.com",
              "news.bgov.com", "www.scmp.com", "scmp.com", "www.etoday.co.kr", "www.mt.co.kr", "biz.newdaily.co.kr", "s25.q4cdn.com"}
CAP_TOP, CAP_MIN_NAMES, CAP_TOLERANCE, CAP_MARGIN = 5, 480, 0.05, 0.10
KINDS = ("POLICY", "MACRO", "COMPANY", "INDUSTRY", "MARKET")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def stamp(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def josa(word: str, with_final: str, without: str) -> str:
    c = ord(word[-1])
    return word + (with_final if 0xAC00 <= c <= 0xD7A3 and (c - 0xAC00) % 28 else without)


def pct(v: float, digits: int = 1) -> str:
    return f"{abs(v):.{digits}f}%"


# ---- 가격 ---------------------------------------------------------------

def settled(ticker: str, closes: dict, now: datetime) -> dict:
    """끝나지 않은 오늘 봉과 주말에 찍힌 환율 봉을 뺀다."""
    zone, close = (SEOUL, (15, 45)) if ticker.endswith(".KS") or ticker == "^KS11" else (NY, (16, 15))
    local = now.astimezone(zone)
    today_open = (local.hour, local.minute) < close
    out = {}
    for d, c in sorted(closes.items()):
        day = date.fromisoformat(d)
        if day.weekday() < 5 and (day < local.date() or (day == local.date() and not today_open)):
            out[d] = c
    return out


def change(closes: list[float], sessions: int) -> float | None:
    return (closes[-1] / closes[-1 - sessions] - 1) * 100 if len(closes) > sessions else None


def collect_prices(now: datetime, problems: list, get=CAP.fetch) -> dict:
    out = {}
    for t in [q[0] for q in QUOTES] + [i[0] for i in INDUSTRIES + KR_INDUSTRIES]:
        try:
            r = CAP.yahoo(t, now.date() - timedelta(days=400), now.date(), get)
            c = settled(t, r["closes"], now)
            if len(c) < 30:
                raise CAP.SourceError("TOO_FEW_SESSIONS")
            out[t] = {**r, "closes": c}
        except (CAP.SourceError, ValueError, KeyError) as e:
            problems.append({"item": t, "reason": str(e)[:80]})
        time.sleep(YAHOO_PAUSE)
    return out


def quote_rows(prices: dict) -> list[dict]:
    rows = []
    for t, label, group, unit in QUOTES:
        if t not in prices or prices[t]["currency"] != unit:
            continue
        d, c = list(prices[t]["closes"]), list(prices[t]["closes"].values())
        rows.append({"id": t, "label": label, "group": group, "unit": unit, "value": round(c[-1], 2), "date": d[-1],
                     "weekPct": round(change(c, 5), 2), "monthPct": round(change(c, 21), 2), "source": "Yahoo Finance",
                     "note": "분할 조정 종가 기준이며 배당은 뺀 변화율"})
    return rows


def treasury_rows(now: datetime, get=CAP.fetch) -> list[dict]:
    """미국 재무부 일별 국채 수익률(2년·10년). 1주·1개월 변화는 %p다."""
    rows = {}
    for y in (now.year - 1, now.year):
        raw = get("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
                  f"{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv").decode("utf-8-sig")
        for r in csv.DictReader(raw.splitlines()):
            m, d, yy = r["Date"].split("/")
            rows[f"{yy}-{m}-{d}"] = r
    days = sorted(rows)
    out = []
    for key, label in (("2 Yr", "미국 2년 금리"), ("10 Yr", "미국 10년 금리")):
        v = [float(rows[d][key]) for d in days if rows[d].get(key)]
        if len(v) < 22:
            raise CAP.SourceError("TOO_FEW_SESSIONS")
        out.append({"id": "UST" + key.split()[0], "label": label, "group": "금리", "unit": "PCT", "value": v[-1], "date": days[-1],
                    "weekPp": round(v[-1] - v[-6], 2), "monthPp": round(v[-1] - v[-22], 2), "source": "미국 재무부"})
    return out


def industry_rows(prices: dict) -> list[dict]:
    """SPY 대비 1주 상대수익과, 그 값이 지난 1년의 주간 변동에 비해 얼마나 큰지(z)."""
    if "SPY" not in prices:
        return []
    base, out = prices["SPY"]["closes"], []
    for t, label in INDUSTRIES:
        if t not in prices:
            continue
        both = [d for d in prices[t]["closes"] if d in base]
        a, b = [prices[t]["closes"][d] for d in both], [base[d] for d in both]
        rel = [(a[i] / a[i - 5] - b[i] / b[i - 5]) * 100 for i in range(len(both) - 1, 4, -5)]
        if len(rel) < 20:
            continue
        out.append({"id": t, "label": label, "date": both[-1], "weekPct": round(change(a, 5), 2), "monthPct": round(change(a, 21), 2),
                    "weekVsSpyPp": round(rel[0], 2), "monthVsSpyPp": round(change(a, 21) - change(b, 21), 2),
                    "z": round(rel[0] / (statistics.pstdev(rel[1:]) or 1), 2)})
    return sorted(out, key=lambda r: -r["weekVsSpyPp"])


# ---- 시총 상위 5개 발행사 -------------------------------------------------

def issuers(path: Path = UNIVERSE_MAP) -> dict:
    with path.open(encoding="utf-8") as f:
        return {CAP.symbol(r["ticker"]): (int(r["cik"]), r["name"].split(" - ")[0]) for r in csv.DictReader(f) if r["cik"]}


def cap_table(site: dict, ids: dict) -> list[dict]:
    """매일 산출물의 S&P 500 시총을 발행사 단위로 모은다. 같은 발행사는 더하지 않고 대표 증권 한 줄만 남긴다(각 줄이 이미 발행사 전체 시총이다)."""
    rows = {}
    for r in site["longTerm"]["regions"]["US"]["validationCrossSection"]:
        t, v = CAP.symbol(r["ticker"]), r.get("marketCap")
        if not v or t not in ids:
            continue
        cik, name = ids[t]
        row = {"issuerId": f"CIK{cik:010d}", "ticker": t, "name": NAMES.get(t, name), "sector": r.get("sectorKo") or r.get("sector"), "mcap": float(v)}
        old = rows.get(cik)
        if old is None or t == PRIMARY.get(cik) or (old["ticker"] != PRIMARY.get(cik) and row["mcap"] > old["mcap"]):
            rows[cik] = row
    out = sorted(rows.values(), key=lambda r: -r["mcap"])
    return [{"rank": i + 1, **r} for i, r in enumerate(out)]


def us_session(site: dict) -> str:
    return {x["symbol"]: x for x in site["indices"]}["^GSPC"]["history"][-1]["date"]


def build_cap(site: dict, saved: dict, previous: list[dict], now: datetime, problems: list, get=CAP.fetch, ids: dict | None = None) -> dict:
    """상위 5개와 검산. 확정에 쓸 수 있는 상태는 READY뿐이다.

    READY       상위 5개 모두 SEC 주식 수 x 종가와 5% 안에서 맞고, 검산하지 못한 후보는 5위보다 10% 넘게 작다
    UNVERIFIED  SEC 자료가 없어 검산하지 못했다. 참고로만 보여 준다
    BLOCKED     검산이 어긋나거나, 자료가 모자라거나, 장중 자료다. 명단을 확정에 쓰지 않는다
    """
    as_of, table = us_session(site), cap_table(site, ids or issuers())
    base = {"asOf": as_of, "universe": "S&P 500", "names": len(table), "source": "Yahoo Finance 발행사 시총(매일 산출물)",
            "check": "SEC 신고 주식 수 x 종가", "top": [], "next": [], "reasons": []}
    reasons = base["reasons"]
    made = datetime.fromisoformat(site["generatedAt"].replace("Z", "+00:00")).astimezone(NY)
    if made.date().isoformat() == as_of and (made.hour, made.minute) < (16, 15):
        reasons.append("INTRADAY_SOURCE")
    if (now.date() - date.fromisoformat(as_of)).days > 5:
        reasons.append("STALE_SOURCE")
    if len(table) < CAP_MIN_NAMES:
        reasons.append("TOO_FEW_NAMES")
    present = {r["issuerId"] for r in table}
    if previous and any(i not in present for i in [r["issuerId"] for r in previous[-1]["top"]][:12]):
        reasons.append("LARGE_NAME_MISSING")
    reached = True
    for r in table[:8]:
        cik = int(r["issuerId"][3:])
        facts, basis = saved.get(str(cik)), "SAVED"
        if reached:
            try:
                facts, basis = CAP.share_facts(cik, get), "LIVE"
                facts = [f for f in facts if f["end"] >= (now.date() - timedelta(days=430)).isoformat()]
                saved[str(cik)] = facts
            except CAP.SourceError as e:
                reached = False
                problems.append({"item": "SEC 주식 수", "reason": str(e)})
        r["check"] = None
        try:
            if not facts:
                raise CAP.SourceError("NO_SHARES")
            p = CAP.yahoo(r["ticker"], date.fromisoformat(as_of) - timedelta(days=CAP.MAX_AGE_DAYS + 30), date.fromisoformat(as_of), get)
            c = CAP.issuer_cap(cik, as_of, facts, p)
            r["check"] = {"mcap": round(c["mcap"]), "diffPct": round((r["mcap"] / c["mcap"] - 1) * 100, 2), "shares": round(c["shares"]),
                          "sharesAsOf": c["sharesAsOf"], "filed": c["filed"], "form": c["form"], "accession": c["accession"], "basis": basis}
        except CAP.SourceError as e:
            r["checkNote"] = str(e)
        time.sleep(YAHOO_PAUSE)
    if len(table) >= 8:
        fifth = table[CAP_TOP - 1]["mcap"]
        checked = [r for r in table[:CAP_TOP] if r["check"]]
        if any(abs(r["check"]["diffPct"]) > CAP_TOLERANCE * 100 for r in checked):
            reasons.append("SHARE_COUNT_CONFLICT")
        for r in table[CAP_TOP:8]:
            v = max(r["mcap"], (r["check"] or {}).get("mcap", 0))
            if v > fifth or (r["check"] is None and v > fifth * (1 - CAP_MARGIN)):
                reasons.append("BOUNDARY_NOT_SETTLED")
        base["gapToSixthPct"] = round((fifth / table[CAP_TOP]["mcap"] - 1) * 100, 1)
        base["state"] = "BLOCKED" if reasons else "READY" if len(checked) == CAP_TOP else "UNVERIFIED"
        base["top"], base["next"] = table[:CAP_TOP], table[CAP_TOP:8]
        base["snapshot"] = [{k: r[k] for k in ("rank", "issuerId", "ticker", "mcap")} for r in table[:20]]
    else:
        base["state"] = "BLOCKED"
    base["reasons"] = sorted(set(reasons))
    return base


def append_caps(path: Path, cap: dict, at: str) -> list[dict]:
    """거래일마다 한 줄. 이미 있는 줄은 고치지 않고, 검산 전(UNVERIFIED) 뒤에 검산된 줄(READY)만 덧붙인다."""
    old = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []
    done = {r["state"] for r in old if r["asOf"] == cap["asOf"]}
    if cap["state"] != "BLOCKED" and "READY" not in done and cap["state"] not in done:
        old.append({"asOf": cap["asOf"], "recordedAt": at, "state": cap["state"], "top": cap["snapshot"],
                    "checks": {r["ticker"]: r["check"] for r in cap["top"]}})
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(old[-1], ensure_ascii=False, sort_keys=True) + "\n")
    return old


# ---- 공식 발표와 시장 변화 -------------------------------------------------

def item(kind: str, key: str, title: str, fact: str, meaning: str, counter: str, nxt: str, event: str, published: str | None,
         label: str, url: str | None, weight: float, tickers: list | None = None, origin: str = "AUTO") -> dict:
    return {"id": key, "kind": kind, "title": title, "fact": fact, "meaning": meaning, "counter": counter, "next": nxt, "eventDate": event,
            "publishedAt": published, "source": {"label": label, "url": url}, "importance": weight, "tickers": tickers or [], "origin": origin}


def plain(raw: bytes | str) -> str:
    t = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    t = re.sub(r"(?s)<(script|style).*?</\1>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(t)))).strip()


def rate(s: str) -> str:
    """'4-1/4' -> '4.25'"""
    m = re.fullmatch(r"(\d+)(?:-(\d)/(\d))?", s.strip())
    if not m:
        raise ValueError(s)
    return f"{int(m[1]) + (int(m[2]) / int(m[3]) if m[2] else 0):.2f}"


FOMC = re.compile(r"decided to (raise|lower|maintain|keep) the target range for the federal funds rate (?:by ([\d/]+) percentage points? )?(?:to|at) ([\d/-]+) to ([\d/-]+) percent")


def fed_items(now: datetime, get=CAP.fetch) -> list[dict]:
    out = []
    for i in ET.fromstring(get("https://www.federalreserve.gov/feeds/press_monetary.xml")).iter("item"):
        at = parsedate_to_datetime(i.findtext("pubDate"))
        if i.findtext("title", "").strip() != "Federal Reserve issues FOMC statement" or now - at > timedelta(days=50):
            continue
        url = i.findtext("link").strip()
        t = plain(get(url))
        m = FOMC.search(t)
        if not m:
            raise ValueError("FOMC 문구를 읽지 못함")
        lo, hi = rate(m[3]), rate(m[4])
        verb = {"raise": "올렸습니다", "lower": "내렸습니다"}.get(m[1])
        title = f"연준이 기준금리를 {lo}~{hi}%로 {verb}" if verb else f"연준이 기준금리를 {lo}~{hi}%로 유지했습니다"
        meaning = {"raise": "할인율이 높아져 먼 미래 이익의 비중이 큰 성장주와 차입이 많은 기업에 불리합니다.",
                   "lower": "할인율이 낮아져 성장주와 차입이 많은 기업에 유리합니다."}.get(m[1], "정책금리가 그대로여서 금리 기대는 다음 물가·고용 지표에 따라 움직입니다.")
        d = at.astimezone(NY).date().isoformat()
        out.append(item("POLICY", f"fomc-{d}", title, f"FOMC 성명 기준 목표 범위 {lo}~{hi}%.", meaning,
                        "결정이 이미 가격에 반영됐다면 주가는 다음 회의 전망에 더 크게 반응합니다.", "다음 FOMC 성명", d, stamp(at), "연방준비제도", url, 2.6))
        break
    return out


def bea_items(now: datetime, get=CAP.fetch) -> list[dict]:
    out, seen = [], set()
    months = {m: i + 1 for i, m in enumerate("January February March April May June July August September October November December".split())}
    for i in ET.fromstring(get("https://apps.bea.gov/rss/rss.xml")).iter("item"):
        title, url = i.findtext("title", "").strip(), i.findtext("link", "").strip()
        try:
            at = parsedate_to_datetime(i.findtext("pubDate"))
        except (TypeError, ValueError):
            continue
        if now - at > timedelta(days=45):
            continue
        d = at.astimezone(NY).date().isoformat()
        pce, gdp = re.match(r"Personal Income and Outlays, (\w+) \d{4}", title), re.match(r"GDP.*?(\d)\w\w Quarter (\d{4})", title)
        if pce and "PCE" not in seen:
            t = plain(get(url))
            m = re.search(r"From the same month one year ago, the PCE price index for \w+ increased ([\d.]+) percent ?\. Excluding food and energy, the PCE price index increased ([\d.]+) percent", t)
            n = re.search(r"Next release: (\w+) (\d+), (\d{4})", t)
            if not m:
                raise ValueError("PCE 문구를 읽지 못함")
            seen.add("PCE")
            nxt = f"다음 발표 {int(n[3])}년 {months[n[1]]}월 {int(n[2])}일" if n and n[1] in months else "다음 달 발표"
            gap = float(m[2]) - 2
            out.append(item("MACRO", f"pce-{d}", f"미국 {months.get(pce[1], '')}월 근원 PCE 물가가 1년 전보다 {m[2]}% 올랐습니다",
                            f"전체 PCE 물가 {m[1]}%, 식품·에너지 제외 {m[2]}%. 연준 목표는 2%입니다.",
                            "목표를 1%p 넘게 웃돌아 금리 인하 여지가 작습니다. 장기금리에 민감한 성장주 평가에 부담입니다." if gap > 1 else "목표에 가까워 금리 부담이 줄어드는 방향입니다.",
                            "한 달 수치이며 이후 수정될 수 있습니다.", nxt, d, stamp(at), "미국 경제분석국", url, 2.2))
        elif gdp and "GDP" not in seen:
            m = re.search(r"\(GDP\) (increased|decreased) at an annual rate of ([\d.]+) percent.*?In the \w+ quarter, real GDP (increased|decreased) ([\d.]+) percent", plain(i.findtext("description", "")))
            if not m:
                continue
            seen.add("GDP")
            a, b = [float(v) * (1 if s == "increased" else -1) for s, v in ((m[1], m[2]), (m[3], m[4]))]
            out.append(item("MACRO", f"gdp-{d}", f"미국 {gdp[1]}분기 성장률이 연율 {a:g}%로 {'높아졌습니다' if a > b else '낮아졌습니다'}", f"직전 분기 {b:g}%.",
                            "기업 매출에는 우호적이지만 금리를 높게 유지할 근거도 됩니다." if a > b else "기업 매출 전망에 부담이지만 금리 부담은 줄어듭니다.",
                            "이미 지난 분기의 수치이며 다음 분기 이익을 직접 말해 주지 않습니다.", "다음 GDP 발표", d, stamp(at), "미국 경제분석국", url, 1.6))
    return out


def filing_items(companies: list[tuple[str, int]], now: datetime, get=CAP.fetch) -> list[dict]:
    """명단과 관련 있는 기업의 실적 공시(8-K 2.02). 숫자는 해석하지 않고 원문으로 연결한다."""
    out = []
    for t, cik in companies:
        time.sleep(CAP.SEC_PAUSE)
        p = json.loads(get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))["filings"]["recent"]
        for i, form in enumerate(p["form"]):
            at = datetime.fromisoformat(p["acceptanceDateTime"][i].replace("Z", "+00:00"))
            if now - at > timedelta(days=21):
                break
            if form == "8-K" and "2.02" in p["items"][i].split(",") and at <= now:
                n, d = NAMES.get(t, t), at.astimezone(NY).date().isoformat()
                url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{p['accessionNumber'][i].replace('-', '')}/{p['primaryDocument'][i]}"
                out.append(item("COMPANY", f"8k-{t}-{d}", f"{josa(n, '이', '가')} 새 실적을 발표했습니다", f"{t} 8-K, 항목 2.02.", "명단에 있거나 경계에 있는 기업입니다. 다음 분기 계산에 새 숫자가 들어갑니다.",
                                "발표 직후 주가에는 이미 반영됐을 수 있습니다.", "다음 분기보고서(10-Q)나 연차보고서(10-K)", d, stamp(at), "SEC 8-K", url, 1.4, [t]))
                break
    return out


def move_items(prices: dict, industries: list[dict], rates: list[dict]) -> list[dict]:
    out = []
    src = ("Yahoo Finance 종가", None)
    spy = next((r for r in quote_rows(prices) if r["id"] == "SPY"), None)
    if spy and industries:
        lead, lag = industries[0], industries[-1]
        for pick, other in ((lead, lag), (lag, lead)):
            if abs(pick["weekVsSpyPp"]) < 2 or abs(pick["z"]) < 1:
                continue
            up = pick["weekVsSpyPp"] > 0
            out.append(item("INDUSTRY", f"industry-{pick['id']}-{pick['date']}",
                            f"{josa(pick['label'], '이', '가')} 한 주 동안 S&P 500보다 {abs(pick['weekVsSpyPp']):.1f}%p {'앞섰습니다' if up else '뒤처졌습니다'}",
                            f"{pick['label']} {pick['weekPct']:+.1f}%, S&P 500 {spy['weekPct']:+.1f}%. 반대쪽 끝은 {other['label']} {other['weekPct']:+.1f}%.".replace("-", "−"),
                            f"1개월로는 S&P 500 대비 {pick['monthVsSpyPp']:+.1f}%p입니다. 한 주와 한 달의 방향이 {'같습니다' if pick['monthVsSpyPp'] * pick['weekVsSpyPp'] > 0 else '다릅니다'}.".replace("-", "−"),
                            "한 주의 상대 수익은 다음 주를 예측하지 않습니다.", "다음 주 종가", pick["date"], None, *src, 1.4 + min(abs(pick["weekVsSpyPp"]), 10) / 10))
    ten = next((r for r in rates if r["id"] == "UST10"), None)
    if ten and (abs(ten["weekPp"]) >= 0.12 or abs(ten["monthPp"]) >= 0.25):
        span, v = ("한 주", ten["weekPp"]) if abs(ten["weekPp"]) >= 0.12 else ("한 달", ten["monthPp"])
        out.append(item("MARKET", f"ust10-{ten['date']}", f"미국 10년 금리가 {span} 동안 {abs(v):.2f}%p {'올라' if v > 0 else '내려'} {ten['value']:.2f}%입니다",
                        f"1주 {ten['weekPp']:+.2f}%p, 1개월 {ten['monthPp']:+.2f}%p.".replace("-", "−"), "성장주 평가에 부담이 커지는 방향입니다." if v > 0 else "성장주 평가 부담이 줄어드는 방향입니다.",
                        "성장 기대로 오른 금리라면 이익 전망도 함께 오를 수 있습니다.", "다음 거래일 재무부 고시", ten["date"], None, "미국 재무부",
                        "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve", 1.5))
    kr = next((r for r in quote_rows(prices) if r["id"] == "069500.KS"), None)
    if kr and abs(kr["weekPct"]) >= 3:
        out.append(item("MARKET", f"kodex-{kr['date']}", f"KODEX 200이 한 주 동안 {pct(kr['weekPct'])} {'올랐습니다' if kr['weekPct'] > 0 else '내렸습니다'}",
                        f"1개월 {kr['monthPct']:+.1f}%.".replace("-", "−"), "한국 비중의 기준 지수가 크게 움직였습니다.", "한 주의 움직임이며 추세를 뜻하지 않습니다.", "다음 주 종가", kr["date"], None, *src, 1.4))
    return out


def briefing_items(raw: dict, now: datetime) -> list[dict]:
    """원문을 읽고 쓴 요약. 형식·출처·기한을 어기면 그 항목만 버리지 않고 전체를 거부한다."""
    if raw.get("schema") != "investment-desk-briefing-v1":
        raise ValueError("briefing 형식")
    out = []
    for r in raw["items"]:
        text = [r[k] for k in ("title", "fact", "meaning", "counter", "next")]
        if r["kind"] not in KINDS or not all(isinstance(x, str) and 0 < len(x) <= 240 and not re.search(r"[<>\x00-\x1f]", x) for x in text):
            raise ValueError(f"briefing 항목 {r.get('id')}")
        u = urlsplit(r["source"]["url"])
        if u.scheme != "https" or u.hostname not in LINK_HOSTS:
            raise ValueError(f"briefing 출처 {u.hostname}")
        event, expires = date.fromisoformat(r["eventDate"]), date.fromisoformat(r["expires"])
        if event > now.date() or (expires - event).days > 31:
            raise ValueError(f"briefing 날짜 {r['id']}")
        if expires >= now.date():
            out.append(item(r["kind"], r["id"], *text, r["eventDate"], r.get("publishedAt"), r["source"]["label"], r["source"]["url"],
                            min(float(r["importance"]), 3.0), r.get("tickers"), "BRIEFING"))
    return out


def rank_news(items: list[dict], now: datetime, limit: int = 8) -> list[dict]:
    """중요도에서 하루 0.05씩 뺀다. 같은 id는 사람이 쓴 요약을 남긴다. 같은 종류는 세 건까지."""
    best = {}
    for x in items:
        if x["id"] not in best or x["origin"] == "BRIEFING":
            best[x["id"]] = x
    score = lambda x: x["importance"] - 0.05 * (now.date() - date.fromisoformat(x["eventDate"])).days  # noqa: E731
    out, count = [], {}
    for x in sorted(best.values(), key=lambda x: (-score(x), x["id"])):
        if count.get(x["kind"], 0) < 3:
            count[x["kind"]] = count.get(x["kind"], 0) + 1
            out.append(x)
    return out[:limit]


def score_names(ledger: Path) -> list[tuple[str, int]]:
    """월말 정량 명단의 상위 5개. 공시 확인 대상이며 이 자료에서 점수나 순위를 바꾸지 않는다."""
    f = ledger / "research-strategies/top5-free-data-v1/site/latest.json"
    if not f.exists():
        return []
    d = json.loads(f.read_text(encoding="utf-8"))
    ids = issuers()
    return [(t, ids[t][0]) for t in (CAP.symbol(r["ticker"]) for r in d["candidates"][:5]) if t in ids]


# ---- 묶기 -----------------------------------------------------------------

def admit(site: dict) -> str:
    """살아 있는 시장 산출물인지 외부 호출 전에 확인하고 미국 기준일을 돌려준다."""
    if site.get("seed") or site.get("stale") or site.get("dataMode") in ("seed", "synthetic", "stale"):
        raise ValueError("합성·오래된 산출물로는 만들지 않는다")
    if not site["longTerm"]["regions"]["US"]["validationCrossSection"]:
        raise ValueError("미국 횡단면이 비어 있다")
    return us_session(site)


def build(site: dict, ledger: Path, out: Path, now: datetime | None = None, get=CAP.fetch) -> dict:
    now, session = now or now_utc(), admit(site)
    problems: list = []

    def part(name, f, default):
        try:
            return f()
        except Exception as e:  # noqa: BLE001 - 한 자료원의 실패가 나머지를 막지 않는다
            problems.append({"item": name, "reason": f"{type(e).__name__}: {e}"[:120]})
            return default
    prices = collect_prices(now, problems, get)
    rates = part("미국 국채 금리", lambda: treasury_rows(now, get), [])
    industries = industry_rows(prices)
    shares_file, caps_file = out / "shares.json", out / "caps.jsonl"
    saved = {k: v for f in (SEED_SHARES, shares_file) if f.exists() for k, v in json.loads(f.read_text(encoding="utf-8")).items()}
    previous = [json.loads(x) for x in caps_file.read_text(encoding="utf-8").splitlines() if x.strip()] if caps_file.exists() else []
    cap = part("시총 상위 5개", lambda: build_cap(site, saved, previous, now, problems, get), None)
    watch = [(r["ticker"], int(r["issuerId"][3:])) for r in (cap["top"] + cap["next"] if cap else [])]
    watch += [x for x in part("정량 명단", lambda: score_names(ledger), []) if x not in watch]
    own = out / "briefing.json"
    news = part("연준 성명", lambda: fed_items(now, get), []) + part("미국 경제분석국", lambda: bea_items(now, get), [])
    news += part("실적 공시", lambda: filing_items(watch, now, get), []) + move_items(prices, industries, rates)
    brief = own if own.exists() else SEED_BRIEFING
    if brief.exists():
        news += part("주간 요약", lambda: briefing_items(json.loads(brief.read_text(encoding="utf-8")), now), [])
    if not prices and not rates and not cap:
        raise ValueError("모든 자료원이 실패했다")
    feed = {"schema": SCHEMA, "generatedAt": stamp(now), "marketAsOf": session, "indicators": quote_rows(prices) + rates,
            "industries": industries, "cap": cap and {k: v for k, v in cap.items() if k != "snapshot"}, "news": rank_news(news, now), "problems": problems}
    out.mkdir(parents=True, exist_ok=True)
    if cap:
        append_caps(caps_file, cap, stamp(now))
        shares_file.write_text(json.dumps(saved, sort_keys=True) + "\n", encoding="utf-8")
    return feed


def publish(site_file: Path, ledger: Path, now: datetime | None = None, get=CAP.fetch) -> int:
    out = ledger / "research-strategies" / STUDY
    folder, site = out / "site", json.loads(site_file.read_text(encoding="utf-8"))
    if not folder.exists():  # 다른 모양의 산출물이 첫 폴더를 만들지 않게 한다. 이미 게시 중이면 실패도 상태에 남는다
        try:
            admit(site)
        except (KeyError, IndexError, TypeError, ValueError) as e:
            print(f"investment-desk-v1: 시장 산출물이 아니다 ({type(e).__name__}: {e})")
            return 1
        folder.mkdir(parents=True)
    status_file, at = folder / "publication-status.json", stamp(now or now_utc())
    status = json.loads(status_file.read_text(encoding="utf-8")) if status_file.exists() else {}
    status = {"schema": "investment-desk-status-v1", "lastSuccessAt": status.get("lastSuccessAt"), "latestSha256": status.get("latestSha256"), "lastAttemptAt": at}
    try:
        feed = build(site, ledger, out, now, get)
        raw = (json.dumps(feed, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode()
        (folder / "latest.json").write_bytes(raw)
        status.update(result="PUBLISHED", lastSuccessAt=at, latestSha256=hashlib.sha256(raw).hexdigest(), error=None)
    except Exception as e:  # noqa: BLE001 - 실패도 상태 파일로 남기고 이전 latest.json은 그대로 둔다
        status.update(result="FAILED", error=f"{type(e).__name__}: {e}"[:200])
    status_file.write_text(json.dumps(status, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False))
    return 0 if status["result"] == "PUBLISHED" else 1


def run_isolated(site_file: Path, ledger: Path, timeout: int = CHILD_TIMEOUT_SECONDS) -> int:
    """일일 원장 작업이 부르는 입구. 멈추거나 죽어도 원장 기록에는 영향이 없다."""
    try:
        return subprocess.run([sys.executable, str(Path(__file__).resolve()), str(site_file), str(ledger)], cwd=ROOT, timeout=timeout, check=False).returncode
    except subprocess.TimeoutExpired:
        return 124


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    raise SystemExit(publish(Path(sys.argv[1]), Path(sys.argv[2])))
