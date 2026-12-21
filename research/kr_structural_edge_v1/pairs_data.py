"""우선주·보통주 쌍의 일별 가격 자료.

기준: KRX 원장(원 체결가)이 있으면 그 종가에 Yahoo/KRX 비율의 21세션 중앙값(권리락·액면변경 계수)을 곱한다.
중앙값은 계단형 계수는 보존하고 며칠짜리 Yahoo 표시 오류는 제거한다. KRX 원장이 없는 종목은 Yahoo 종가를 그대로 쓴다.
수정 종가에는 배당이 들어 있지 않다. 배당은 Yahoo 배당락일 금액(같은 수정 기준)을 따로 둔다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def yahoo(path):
    j = json.loads(Path(path).read_text())["chart"]["result"][0]
    if "timestamp" not in j:
        return None
    off = pd.Timedelta(seconds=j["meta"].get("gmtoffset", 0))
    day = lambda x: (pd.to_datetime(x, unit="s") + off).normalize()
    q = j["indicators"]["quote"][0]
    f = pd.DataFrame({k: q[k] for k in ("open", "high", "low", "close", "volume")}, index=day(j["timestamp"]), dtype=float)
    f = f[~f.index.duplicated(keep="last")].dropna(subset=["close"])
    ev = j.get("events", {})
    div = pd.Series({day(v["date"]): float(v["amount"]) for v in ev.get("dividends", {}).values()}, dtype=float).sort_index()
    spl = pd.Series({day(v["date"]): v["numerator"] / v["denominator"] for v in ev.get("splits", {}).values()}, dtype=float).sort_index()
    return f, div, spl


def krx_panel(pickle_path):
    p = pd.read_pickle(pickle_path)
    p["date"] = pd.to_datetime(p["date"])
    p["code"] = p["ticker"].str[:6]
    return {c: g.set_index("date").sort_index()[["close", "volume", "listedShares"]].astype(float) for c, g in p.groupby("code")}


def series(code, ydir, krx):
    """close(수정, 배당 제외), value(원 거래대금), div(수정 기준), source."""
    path = Path(ydir) / f"{code}.KS.json"
    y = yahoo(path) if path.exists() else None
    k = krx.get(code)
    if y is None and k is None:
        return None
    if k is not None:
        k = k[k["close"] > 0]
    if y is None:
        out = pd.DataFrame({"close": k["close"], "value": k["close"] * k["volume"], "volume": k["volume"], "src": "KRX_RAW_ONLY"})
        return out, pd.Series(dtype=float)
    f, div, _ = y
    out = pd.DataFrame({"close": f["close"], "value": f["close"] * f["volume"], "volume": f["volume"], "src": "YAHOO"})
    if k is not None:
        j = f.index.intersection(k.index)
        ratio = (f["close"].reindex(j) / k["close"].reindex(j))
        fac = ratio.rolling(21, center=True, min_periods=8).median()
        kk = k.copy()
        kk["fac"] = fac.reindex(kk.index).ffill().bfill() if fac.notna().any() else 1.0
        # 거래정지 표시(거래량 0) 세션은 종가 이월로 남긴다
        ledger = pd.DataFrame({"close": kk["close"] * kk["fac"], "value": kk["close"] * kk["volume"], "volume": kk["volume"], "src": "KRX_X_FACTOR"})
        out = pd.concat([out[~out.index.isin(ledger.index) & ((out.index < ledger.index[0]) | (out.index > ledger.index[-1]))], ledger]).sort_index()
    return out, div
