"""Dated closing-price snapshot for the decision tool (network; run once per decision date, then frozen in git).

KR (KRX, incl. KODEX 200): Naver daily chart. US: Yahoo chart API. For an as-of date D in Korea, the
latest complete sessions are KRX D (closes 15:30 KST) and NYSE D-1 (closes 06:00 KST on D). Each close is
stored with its own session date and source; nothing is filled or carried forward, and a ticker that did not
answer is listed under `missing`, never priced at zero.

    python3 -I research/integrated_decision_tool_v1/prices.py --as-of 2026-12-09 \
        --decisions research/integrated_decision_tool_v1/out-20261209/decisions.json --extra SPY,QQQ,SPMO,069500.KS
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import re
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
UA = {"User-Agent": "Mozilla/5.0 (research price snapshot)"}


def _get(url: str, tries: int = 4) -> bytes:
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                return r.read()
        except Exception:  # noqa: BLE001 - network retry, the final failure is reported as missing
            if i == tries - 1:
                raise
            time.sleep(2 ** i)
    raise RuntimeError("unreachable")


def kr_close(ticker: str, last_date: str) -> dict:
    code = ticker.split(".")[0]
    xml = _get(f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count=30&requestType=0").decode("euc-kr", "replace")
    bars = re.findall(r'data="(\d{8})\|[^|]*\|[^|]*\|[^|]*\|([^|]+)\|', xml)
    bars = [(f"{d[:4]}-{d[4:6]}-{d[6:]}", float(c)) for d, c in bars]
    bars = [b for b in bars if b[0] <= last_date and b[1] > 0]
    if not bars:
        raise ValueError("no bar")
    return {"date": bars[-1][0], "close": bars[-1][1], "currency": "KRW", "source": "naver fchart daily"}


def us_close(ticker: str, last_date: str) -> dict:
    js = json.loads(_get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker.replace('.', '-')}?range=1mo&interval=1d"))
    res = js["chart"]["result"][0]
    ts, closes = res["timestamp"], res["indicators"]["quote"][0]["close"]
    tz = dt.timezone(dt.timedelta(seconds=res["meta"].get("gmtoffset", -18000)))
    bars = [(dt.datetime.fromtimestamp(t, tz).date().isoformat(), c) for t, c in zip(ts, closes) if c]
    bars = [b for b in bars if b[0] <= last_date]
    if not bars:
        raise ValueError("no bar")
    return {"date": bars[-1][0], "close": round(float(bars[-1][1]), 4), "currency": "USD", "source": "yahoo chart daily"}


def snapshot(tickers: list[str], as_of: str) -> dict:
    us_last = (dt.date.fromisoformat(as_of) - dt.timedelta(days=1)).isoformat()

    def one(t):
        try:
            return t, (kr_close(t, as_of) if t.endswith(".KS") or t.endswith(".KQ") else us_close(t, us_last)), None
        except Exception as e:  # noqa: BLE001
            return t, None, f"{type(e).__name__}: {e}"[:200]

    closes, missing = {}, {}
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for t, px, err in ex.map(one, sorted(set(tickers))):
            if px:
                closes[t] = px
            else:
                missing[t] = err
    return {"schema": "price-snapshot-v1", "asOf": as_of, "rule": "KRX session <= asOf; NYSE session <= asOf-1",
            "closes": closes, "missing": missing}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--decisions", required=True)
    ap.add_argument("--extra", default="SPY,QQQ,SPMO,069500.KS")
    ap.add_argument("--also", default="", help="json files whose holdings/lines tickers are added (previous books)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    dec = json.loads(Path(a.decisions).read_text())
    tickers = [r["ticker"] for r in dec["rows"]] + [t for t in a.extra.split(",") if t]
    for f in [x for x in a.also.split(",") if x]:
        tickers += re.findall(r'"ticker": "([A-Z0-9.\-]+)"', Path(f).read_text())
    snap = snapshot(tickers, a.as_of)
    out = Path(a.out or HERE / f"prices-{a.as_of.replace('-', '')}.json")
    out.write_text(json.dumps(snap, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print(out, len(snap["closes"]), "priced,", len(snap["missing"]), "missing")


if __name__ == "__main__":
    main()
