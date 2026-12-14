"""Dated closing-price snapshot for the decision tool (network; run once per decision date, then frozen in git).

KR (KOSPI, KOSDAQ, ETFs incl. KODEX 200): the KRX Open API daily trade tables (sto/stk_bydd_trd,
sto/ksq_bydd_trd, etp/etf_bydd_trd, TDD_CLSPRC), which carry the exchange's official regular-session close; it
needs the same free KRX_API_KEY the price collectors use. Naver's daily chart is a fallback only, used per
ticker when KRX did not answer, stored with official=false: on 2026-12-11 it printed 179,500 for 005930 against
the KRX close of 175,900 (SPEC: likely the integrated NXT session). When both answer, the Naver figure is kept
as a cross-check and a gap over 0.5% is listed under `crossCheck`.
US: Yahoo chart API. For an as-of date D in Korea, the latest complete sessions are KRX D (closes 15:30 KST)
and NYSE D-1 (closes 06:00 KST on D). Each close is stored with its own session date and source; nothing is
filled or carried forward, and a ticker that did not answer is listed under `missing`, never priced at zero.

    python3 -I research/integrated_decision_tool_v1/prices.py --as-of 2026-12-09 \
        --decisions research/integrated_decision_tool_v1/out-20261209/decisions.json --extra SPY,QQQ,SPMO,069500.KS
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import importlib.util
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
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
    return {"date": bars[-1][0], "close": bars[-1][1], "currency": "KRW", "source": "naver fchart daily",
            "official": False}


KRX_TABLES = {"KS": "sto/stk_bydd_trd", "KQ": "sto/ksq_bydd_trd", "ETF": "etp/etf_bydd_trd"}
CROSS_CHECK_TOLERANCE = 0.005


def _krx_call():
    """The KRX Open API transport already used by scripts/collect_krx_universe_snapshots.py (AUTH_KEY header)."""
    sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location("idt_krx_snap", ROOT / "scripts/collect_krx_universe_snapshots.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.call, mod.DEFAULT_BASE


def krx_session(day: str, key: str, call, base: str) -> tuple[dict, dict]:
    """{code: close} from the three daily tables for one calendar day, and {table: error}. An empty answer from
    every table that answered is a day the exchange was closed."""
    from pipeline.krx_prices import parse_bars  # the collectors' row parser (TDD_CLSPRC, "1,234" strings)
    out, errors = {}, {}
    for kind, path in KRX_TABLES.items():
        try:
            bars, err = parse_bars(call(base, path, {"basDd": day.replace("-", "")}, key))
        except Exception as e:  # noqa: BLE001 - one refused table (e.g. not subscribed) must not stop the others
            errors[kind] = f"{type(e).__name__}: {e}"[:200]
            continue
        if err:
            errors[kind] = err
            continue
        out[kind] = {b["code"]: b["close"] for b in bars if b.get("close")}
    return out, errors


def krx_closes(tickers: list[str], last_date: str, key: str, call=None, base: str | None = None,
               max_back: int = 7) -> tuple[dict, dict]:
    """Official closes for KR tickers from the latest KRX session <= last_date (looks back up to max_back days)."""
    if call is None:
        call, default = _krx_call()
        base = base or os.environ.get("KRX_API_BASE") or default
    day = dt.date.fromisoformat(last_date)
    errors: dict = {}
    for _ in range(max_back + 1):
        tables, errs = krx_session(day.isoformat(), key, call, base)
        errors = errs
        if any(tables.values()):
            closes = {}
            for t in tickers:
                code, suffix = t.split(".")[0], t.split(".")[-1]
                for kind in (suffix, "ETF"):
                    px = tables.get(kind, {}).get(code)
                    if px:
                        closes[t] = {"date": day.isoformat(), "close": float(px), "currency": "KRW",
                                     "source": f"KRX Open API {KRX_TABLES[kind]} TDD_CLSPRC", "official": True}
                        break
            return closes, errors
        if errs and len(errs) == len(KRX_TABLES):
            return {}, errs  # every table refused: not a holiday, a failed source
        day -= dt.timedelta(days=1)
    return {}, errors or {"ALL": f"no KRX session within {max_back} days of {last_date}"}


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


def snapshot(tickers: list[str], as_of: str, krx_key: str | None = None, krx_call=None, naver=None, us=None) -> dict:
    us_last = (dt.date.fromisoformat(as_of) - dt.timedelta(days=1)).isoformat()
    naver, us = naver or kr_close, us or us_close
    if krx_key is None:  # callers that predate the KRX source (shadow_paths) get it from the environment too
        krx_key = (os.environ.get("KRX_API_KEY") or "").strip() or None
    tickers = sorted(set(tickers))
    kr = [t for t in tickers if t.endswith((".KS", ".KQ"))]
    official, krx_errors = (krx_closes(kr, as_of, krx_key, krx_call) if krx_key and kr
                            else ({}, {"ALL": "KRX_API_KEY not set"} if kr else {}))

    def one(t):
        try:
            if t in kr:
                try:
                    alt = naver(t, as_of)
                except Exception:  # noqa: BLE001 - the cross-check is optional when KRX answered
                    if t in official:
                        return t, official[t], None
                    raise
                return t, (official.get(t) or alt), alt
            return t, us(t, us_last), None
        except Exception as e:  # noqa: BLE001
            return t, None, f"{type(e).__name__}: {e}"[:200]

    closes, missing, cross = {}, {}, {}
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for t, px, extra in ex.map(one, tickers):
            if not px:
                missing[t] = extra
                continue
            closes[t] = px
            if isinstance(extra, dict) and px.get("official") and extra.get("date") == px["date"]:
                gap = extra["close"] / px["close"] - 1
                if abs(gap) > CROSS_CHECK_TOLERANCE:
                    cross[t] = {"krx": px["close"], "naver": extra["close"], "gap": round(gap, 4)}
    unofficial = sorted(t for t in kr if t in closes and not closes[t].get("official"))
    return {"schema": "price-snapshot-v2", "asOf": as_of, "rule": "KRX session <= asOf; NYSE session <= asOf-1",
            "krSource": "KRX Open API (official close); naver only where KRX did not answer",
            "closes": closes, "missing": missing, "unofficialKr": unofficial, "krxErrors": krx_errors,
            "crossCheck": cross}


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
    print(out, len(snap["closes"]), "priced,", len(snap["missing"]), "missing,",
          len(snap["unofficialKr"]), "KR closes not from KRX,", len(snap["crossCheck"]), "KRX/naver gaps > 0.5%")


if __name__ == "__main__":
    main()
