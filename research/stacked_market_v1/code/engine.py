"""추세 모형, 얹기 수익, 통계. protocol.json의 숫자만 쓴다."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]
PROTOCOL = json.loads((HERE / "protocol.json").read_text())
W = PROTOCOL["primary"]["weights"]
COST = PROTOCOL["primary"]["costsAnnual"]
FIN, GOLD_FEE, TREND_FEE = COST["extraFinancingOnOverlayNotional"], COST["goldFee"], COST["trendFee"]
ASSETS = ["sp500", "bond", "gold", "commodity", "foreignEquity", "fx"]
CLASS = {"sp500": "equity", "foreignEquity": "equity", "bond": "bond", "gold": "commodity", "commodity": "commodity", "fx": "fx"}
BPS = PROTOCOL["trendModel"]["tradingCostSensitivityBpsPerUnitTurnover"]


def trend(x: pd.DataFrame, lag: int = 0, target: float = 0.10, cap: float = 4.0) -> tuple[pd.Series, pd.DataFrame]:
    """초과수익 표 -> 추세 초과수익(보수 전)과 그달 보유 비중. 비중은 직전 달 말까지의 자료로만 정한다."""
    log = np.log1p(x)
    sign = np.sign(log.rolling(12, min_periods=12).sum())
    vol = x.rolling(36, min_periods=12).std() * np.sqrt(12)
    raw = (sign / vol).shift(1 + lag)
    raw = raw.where(x.notna())  # 그달 수익이 없는 자산은 보유하지 않은 것으로 본다
    n = raw.notna().sum(axis=1)
    w = raw.mul(target / np.sqrt(n.where(n > 0)), axis=0).clip(-cap, cap)
    return (w * x).sum(axis=1, min_count=1).rename("trend"), w


def trading_cost(w: pd.DataFrame) -> pd.Series:
    turn = w.fillna(0).diff().abs()
    out = pd.Series(0.0, index=w.index)
    for col in w:
        k = CLASS[col]
        rate = pd.Series(BPS["2003~"][k], index=w.index, dtype=float)
        rate[w.index.year <= 2002] = BPS["1993~2002"][k]
        rate[w.index.year <= 1992] = BPS["~1992"][k]
        out += turn[col].fillna(0) * rate / 1e4
    return out


def stack(s: pd.Series, gold_x: pd.Series | None, trend_x: pd.Series | None, wg: float = W["goldOverlay"], wt: float = W["trendOverlay"],
          fin: float = FIN, gold_fee: float = GOLD_FEE, trend_fee: float = TREND_FEE) -> pd.Series:
    """S&P500 위에 현금 대비 초과수익만 더한다."""
    r = s.copy()
    if gold_x is not None:
        r = r + wg * (gold_x - (fin + gold_fee) / 12)
    if trend_x is not None:
        r = r + wt * (trend_x - (fin + trend_fee) / 12)
    return r


def stack_annual_reset(s: pd.Series, gold_x: pd.Series, trend_x: pd.Series) -> pd.Series:
    """해마다 12월 말에만 비중을 되돌린다. 얹은 명목은 해가 바뀔 때의 순자산에 고정된다."""
    out, nav, base, eq, ng, nt = [], 1.0, 1.0, 1.0, 0.0, 0.0
    for m in s.index:
        if m.month == 1 or not out:
            base = eq = nav
            ng, nt = W["goldOverlay"] * base, W["trendOverlay"] * base
        pnl = eq * s[m] + ng * (gold_x[m] - (FIN + GOLD_FEE) / 12) + nt * (trend_x[m] - (FIN + TREND_FEE) / 12)
        eq *= 1 + s[m]
        ng *= 1 + gold_x[m]
        nt *= 1 + trend_x[m]
        out.append(pnl / nav)
        nav += pnl
    return pd.Series(out, index=s.index)


def cagr(r: pd.Series) -> float:
    return float(np.exp(np.log1p(r).mean() * 12) - 1)


def mdd(r: pd.Series) -> float:
    n = np.concatenate([[1.0], np.cumprod(1 + r.values)])
    return float((n / np.maximum.accumulate(n) - 1).min())


def nw_t(d: pd.Series, lags: int = 6) -> float:
    e = (d - d.mean()).values
    n = len(e)
    v = e @ e / n + 2 * sum((1 - k / (lags + 1)) * (e[k:] @ e[:-k]) / n for k in range(1, lags + 1))
    return float(d.mean() / np.sqrt(v / n))


def compare(r: pd.Series, b: pd.Series) -> dict:
    d = pd.concat([r, b], axis=1).dropna()
    r, b = d.iloc[:, 0], d.iloc[:, 1]
    diff = np.log1p(r) - np.log1p(b)
    return {"start": str(d.index[0]), "end": str(d.index[-1]), "months": len(d), "cagrPct": 100 * cagr(r), "benchCagrPct": 100 * cagr(b),
            "advantagePp": 100 * (cagr(r) - cagr(b)), "t": nw_t(diff), "volPct": float(r.std() * 12**0.5 * 100),
            "benchVolPct": float(b.std() * 12**0.5 * 100), "mddPct": 100 * mdd(r), "benchMddPct": 100 * mdd(b)}


def cut(s: pd.Series, a: str, b: str) -> pd.Series:
    return s[(s.index >= pd.Period(a, "M")) & (s.index <= pd.Period(b, "M"))]
