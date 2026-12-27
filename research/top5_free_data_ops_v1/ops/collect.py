"""수집: 가격(Yahoo 월봉, 인증 없음), SEC companyfacts(인증 없음), Finnhub 부족분(기존 저장소 수집기 재사용).

키는 환경변수로만 읽고 출력하지 않는다. 결과는 전부 --out 폴더에만 쓴다.
"""
import argparse
import gzip
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
HERE = Path(__file__).resolve().parent
UA = "top5-research-client/1.0"


class Pace:
    def __init__(self, gap):
        self.gap, self.lock, self.next = gap, threading.Lock(), time.time()

    def wait(self):
        with self.lock:
            d = max(0., self.next - time.time())
            self.next = max(self.next, time.time()) + self.gap
        time.sleep(d)


def fetch(url, pace, tries=4, ua=UA):
    """반환 (본문 또는 None, 상태). 상태는 SERVED / HTTP_코드 / NETWORK_ERROR"""
    status = "NETWORK_ERROR"
    for i in range(tries):
        pace.wait()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip"}), timeout=60) as r:
                b = r.read()
            return (gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b), "SERVED"
        except urllib.error.HTTPError as e:
            status = f"HTTP_{e.code}"
            if e.code in (403, 404):
                return None, status
            time.sleep(2 * (i + 1))
        except Exception:
            time.sleep(1 + i)
    return None, status


def sec_reachable():
    """SEC가 이 실행 환경에 응답하는지 한 건으로 확인한다. GitHub Actions 주소는 2026-09 실측에서 모두 거부됐다"""
    b, s = fetch("https://data.sec.gov/api/xbrl/companyconcept/CIK0000320193/us-gaap/Assets.json", Pace(0), 1)
    return b is not None and b[:1] == b"{", s


def sec(ciks, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); pace = Pace(.13)

    def one(c):
        b, s = fetch(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(c):010d}.json", pace)
        if b is not None:
            try:
                json.loads(b)
            except ValueError:
                return c, "NON_JSON"
            f = out / f"{int(c):010d}.json.gz"; t = f.with_suffix(".tmp"); t.write_bytes(gzip.compress(b, mtime=0)); os.replace(t, f)
        return c, s
    with ThreadPoolExecutor(8) as p:
        return dict(p.map(one, ciks))


QUOTE = ["t", "lastTrade", "price", "currency", "exchange", "name"]


def quote(t, j):
    """종목별 마지막 체결 시각과 가격. 월봉 시각은 달이 끝나면 월초로 바뀔 수 있어 최신성 판정에 쓰지 않는다"""
    m = j.get("meta", {}); k = m.get("regularMarketTime")
    return (t, pd.to_datetime(k, unit="s") if k else pd.NaT, m.get("regularMarketPrice"), m.get("currency"), m.get("exchangeName"), m.get("longName") or m.get("shortName"))


def prices(tickers, out, start=1569888000):
    out = Path(out); out.mkdir(parents=True, exist_ok=True); pace = Pace(.05); end = int(time.time()) + 86400

    def one(t):
        b, s = fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{t.replace('.', '-')}?period1={start}&period2={end}&interval=1mo&events=split", pace, ua="Mozilla/5.0")
        if b is None:
            return t, None, [], s, None
        try:
            j = json.loads(b)["chart"]["result"][0]; q = j["indicators"]["quote"][0]; a = j["indicators"].get("adjclose", [{}])[0].get("adjclose") or q["close"]
            x = pd.DataFrame({"t": t, "ts": pd.to_datetime(j["timestamp"], unit="s"), "c": q["close"], "v": q["volume"], "adj": a})
            return t, x, [(t, pd.to_datetime(e["date"], unit="s"), e["numerator"] / e["denominator"]) for e in j.get("events", {}).get("splits", {}).values()], s, quote(t, j)
        except Exception:
            return t, None, [], "PARSE_ERROR", None
    with ThreadPoolExecutor(12) as p:
        rows = list(p.map(one, tickers))
    ok = [r[1] for r in rows if r[1] is not None]
    if len(ok) < .95 * len(tickers):
        raise SystemExit(f"가격 수집 실패: {len(ok)}/{len(tickers)} — 부분 자료로 순위를 만들지 않는다")
    x = pd.concat(ok); x["ym"] = x.ts.dt.year * 100 + x.ts.dt.month
    x.to_parquet(out / "px.parquet"); pd.DataFrame([s for r in rows for s in r[2]], columns=["t", "d", "k"]).to_parquet(out / "splits.parquet")
    pd.DataFrame([r[4] for r in rows if r[4]], columns=QUOTE).to_parquet(out / "quotes.parquet")
    (out / "collected.json").write_text(json.dumps(dict(collectedAt=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), source="Yahoo chart v8 (인증 없음)", requested=len(tickers), served=len(ok)), ensure_ascii=False), encoding="utf-8")
    return {r[0]: r[3] for r in rows}


def daily(ledger, out, extra=()):
    """원장에 적힌 종목과 비교 ETF의 일별 수정종가. 아직 마감되지 않은 날의 봉은 버린다. 받지 못한 종목은 이름을 돌려준다"""
    import paper
    rows = paper.read(ledger); names = sorted(paper.instruments(rows) | set(paper.ETFS) | set(extra)); now = pd.Timestamp.now(tz="UTC").tz_localize(None); pace = Pace(.1); C, failed = {}, {}
    start = int(pd.Timestamp(min([r["executionSession"] for r in rows if r.get("executionSession")], default=str(now.date() - pd.Timedelta(days=10)))).timestamp()) - 5 * 86400; end = int(time.time()) + 86400
    for t in names:
        b, s = fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{t.replace('.', '-')}?period1={start}&period2={end}&interval=1d", pace, ua="Mozilla/5.0")
        try:
            j = json.loads(b)["chart"]["result"][0]; q = j["indicators"].get("adjclose", [{}])[0].get("adjclose") or []; x = pd.to_datetime(j.get("timestamp") or [], unit="s")
            C[t] = pd.Series(q, x.normalize(), dtype=float).groupby(level=0).last()
        except (TypeError, ValueError, KeyError, IndexError):
            failed[t] = s
    d = pd.DataFrame(C).sort_index(); d = d[[now >= x + pd.Timedelta(hours=21, minutes=30) for x in d.index]]
    Path(out).parent.mkdir(parents=True, exist_ok=True); d.to_parquet(out); return dict(requested=len(names), served=len(C), failed=failed, sessions=len(d), last=str(d.index.max().date()) if len(d) else None)


def french(out):
    """업종 분류용 프렌치 자료 두 개(연 1회)"""
    import sector
    Path(out).mkdir(parents=True, exist_ok=True); S = {}
    for k, n in sector.FILES.items():
        b, S[k] = fetch(sector.URL + n, Pace(0))
        if b is not None:
            (Path(out) / f"{k}.zip").write_bytes(b)
    return S


def finnhub_gap(repo, out, tickers, through, from_year=2020, max_calls=5000, max_minutes=230):
    """기존 저장소의 수집기를 격리 폴더에 실행한다. signal-history는 건드리지 않는다"""
    if not os.environ.get("FINNHUB_API_KEY", "").strip():
        return "KEY_NOT_INJECTED"
    out = Path(out).resolve(); repo = Path(repo).resolve()
    if repo == out or repo in out.parents and (repo / ".git").exists() and "ledger" in out.parts:
        raise SystemExit("출력 폴더가 저장소 원장 안이다")
    r = subprocess.run([sys.executable, "scripts/collect_finnhub_fundamentals.py", str(out), "--tickers", ",".join(tickers), "--from-year", str(from_year),
                        "--through", through, "--pace", "1.3", "--max-calls", str(max_calls), "--max-minutes", str(max_minutes)], cwd=repo,
                       env={**os.environ, "PYTHONPATH": str(repo), "PYTHONDONTWRITEBYTECODE": "1"})
    return "OK" if r.returncode == 0 else f"EXIT_{r.returncode}"


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("what", choices=["prices", "sec", "finnhub-gap", "daily", "french", "check"]); a.add_argument("--out", default="work")
    a.add_argument("--repo", default="."); a.add_argument("--through"); a.add_argument("--tickers", default=""); a.add_argument("--store", default=""); a.add_argument("--ledger", default=""); a.add_argument("--max-calls", type=int, default=5000); a = a.parse_args(argv)
    m = pd.read_csv(HERE / "data/universe_map.csv", dtype={"cik": "Int64"}); from collections import Counter
    if a.what == "check":
        print(json.dumps({"SEC": sec_reachable()[1], **{k: ("INJECTED" if os.environ.get(k, "").strip() else "KEY_NOT_INJECTED") for k in ("FINNHUB_API_KEY", "MASSIVE_API_KEY", "FMP_API_KEY", "SIMFIN_API_KEY")}}, ensure_ascii=False))
    elif a.what == "prices":
        print(Counter(prices(a.tickers.split(",") if a.tickers else m.ticker.tolist(), a.out).values()))
    elif a.what == "daily":
        r = daily(a.ledger, a.out); print(json.dumps(r, ensure_ascii=False)); return 5 if r["failed"] else 0
    elif a.what == "french":
        print(french(a.out))
    elif a.what == "sec":
        q = m[m.ticker.isin(a.tickers.split(","))] if a.tickers else m; ok, s = sec_reachable()
        if not ok:
            print(f"SEC 접근 불가({s}) — Finnhub 경로를 쓴다"); return 3
        print(Counter(sec(sorted(set(q.cik.dropna().astype(int))), a.out).values()))
    else:
        t = [x for x in a.tickers.split(",") if x]; have = set()
        for f in Path(a.store).glob("finnhub-*.jsonl.gz") if a.store else []:
            with gzip.open(f) as g:
                have |= {json.loads(x)["ticker"] for x in g}
        t = [x for x in t if x not in have]; print("부족 종목", len(t)); s = finnhub_gap(a.repo, a.out, t, a.through, max_calls=a.max_calls); print("Finnhub", s); return 0 if s == "OK" else 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
