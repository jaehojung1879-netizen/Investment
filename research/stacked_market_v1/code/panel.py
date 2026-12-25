"""월말 입력 패널. 모든 수익은 월간 소수, 색인은 월(Period)."""
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1]
RAW = HERE / "data" / "raw"
LAST = pd.Period("2026-11", "M")


def monthly(s: pd.Series) -> pd.Series:
    """일간 -> 그 달 마지막 관측값. 2026-12는 끝나지 않은 달이라 버린다."""
    s = s.dropna()
    s = s.groupby(pd.DatetimeIndex(s.index).to_period("M")).last()
    return s[s.index <= LAST]


def fred(sid: str) -> pd.Series:
    d = pd.read_csv(RAW / f"fred_{sid}.csv")
    return pd.Series(pd.to_numeric(d.iloc[:, 1], errors="coerce").values, index=pd.to_datetime(d.iloc[:, 0])).dropna()


def yahoo(ticker: str, adjusted: bool = True) -> pd.Series:
    """일간 종가. 자료가 없으면 빈 시계열을 돌려준다."""
    f = RAW / "yahoo" / f"{ticker.replace('^', '_').replace('=', '-')}.json"
    if not f.exists():
        return pd.Series(dtype=float)
    res = (json.loads(f.read_text())["chart"]["result"] or [{}])[0]
    if "timestamp" not in res:
        return pd.Series(dtype=float)
    ind = res["indicators"]
    v = ind["adjclose"][0]["adjclose"] if adjusted and "adjclose" in ind else ind["quote"][0]["close"]
    idx = pd.to_datetime(np.array(res["timestamp"]) + res["meta"].get("gmtoffset", 0), unit="s").normalize()
    s = pd.Series(v, index=idx, dtype=float).dropna()
    return s[~s.index.duplicated(keep="last")]


def yahoo_meta(ticker: str) -> dict:
    f = RAW / "yahoo" / f"{ticker.replace('^', '_').replace('=', '-')}.json"
    return json.loads(f.read_text())["chart"]["result"][0]["meta"] if f.exists() else {}


def shiller() -> pd.DataFrame:
    d = pd.read_excel(RAW / "shiller.xls", sheet_name="Data", header=None, skiprows=8)
    d = d[pd.to_numeric(d[0], errors="coerce").notna()]
    idx = [pd.Period(year=int(float(x)), month=int(round((float(x) % 1) * 100)), freq="M") for x in d[0]]
    return pd.DataFrame({"P": pd.to_numeric(d[1]).values, "D": pd.to_numeric(d[2], errors="coerce").values,
                         "GS10": pd.to_numeric(d[6], errors="coerce").values}, index=idx)


def cash() -> pd.Series:
    with zipfile.ZipFile(RAW / "ff_factors.zip") as z:
        lines = z.read(z.namelist()[0]).decode("latin1").splitlines()
    rows = [ln.split(",") for ln in lines if len(ln.split(",")) == 5 and len(ln.split(",")[0].strip()) == 6]
    rows = [r for r in rows if r[0].strip().isdigit()]
    rf = pd.Series([float(r[4]) / 100 for r in rows], index=[pd.Period(r[0].strip(), "M") for r in rows])
    tb = monthly(fred("TB3MS")) / 1200
    return pd.concat([rf, tb[tb.index > rf.index[-1]]]).rename("cash")


def sp500() -> tuple[pd.Series, pd.Series, dict]:
    """총수익과 가격수익. 1988년 전은 ^GSPC + Shiller 배당, 뒤는 ^SP500TR."""
    px = monthly(yahoo("^GSPC", adjusted=False))
    pr = px.pct_change().dropna()
    div = shiller()["D"].shift(1)
    built = pr + (div / 12 / px.shift(1)).reindex(pr.index)
    tr = monthly(yahoo("^SP500TR", adjusted=False)).pct_change().dropna()
    both = pd.concat([built, tr], axis=1).dropna()
    check = {"overlapMonths": len(both), "builtMinusOfficialAnnualPct": float((both.iloc[:, 0] - both.iloc[:, 1]).mean() * 1200),
             "monthlyCorr": float(both.corr().iloc[0, 1])}
    total = pd.concat([built[built.index < tr.index[0]], tr]).dropna()
    return total.rename("sp500"), pr.rename("sp500_price"), check


def bis(code: str) -> pd.Series:
    d = pd.read_csv(RAW / "bis_fx.csv", header=None)
    d = d[d[1].str.startswith(code)]
    s = pd.Series(pd.to_numeric(d[5], errors="coerce").values, index=[pd.Period(x, "M") for x in d[4]]).dropna()
    return s[~s.index.duplicated()].sort_index()


def gold_level() -> tuple[pd.Series, dict]:
    d = pd.read_csv(RAW / "gold_frankfurt.csv", header=None, names=["d", "v", "f"], skiprows=10)
    f = pd.Series(pd.to_numeric(d.v, errors="coerce").values, index=pd.to_datetime(d.d, errors="coerce")).dropna()
    f = f[f.index.notna()]
    # BIS의 독일 환율은 유로 기준(1유로=1.95583마르크)으로 소급되어 있다
    dem = bis("DE") * 1.95583
    fr = (monthly(f) / 32.1507466 / dem).dropna()
    b = pd.read_csv(RAW / "gold_boe.csv")
    boe = monthly(pd.Series(b.iloc[:, 1].astype(float).values, index=pd.to_datetime(b.iloc[:, 0], format="%d %b %Y")))
    boe = boe[boe.index <= pd.Period("2017-04", "M")]
    fut = monthly(yahoo("GC=F", adjusted=False))
    ov1 = pd.concat([fr.pct_change(), boe.pct_change()], axis=1).dropna()
    ov2 = pd.concat([boe.pct_change(), fut.pct_change()], axis=1).dropna()
    chk = {"frankfurtVsLondonRatio": float((fr / boe).dropna().median()), "frankfurtVsLondonCorr": float(ov1.corr().iloc[0, 1]),
           "futuresVsLondonCorr": float(ov2.corr().iloc[0, 1]), "futuresVsLondonLevel": float((fut / boe).dropna().median())}
    # 이음새의 수준 차이가 수익으로 새지 않도록 수익률로 잇는다
    ret = pd.concat([fr.pct_change()[lambda x: x.index <= pd.Period("1979-01", "M")],
                     boe.pct_change()[lambda x: x.index > pd.Period("1979-01", "M")],
                     fut.pct_change()[lambda x: x.index > pd.Period("2017-04", "M")]]).dropna()
    return ret.rename("gold"), chk


def bond_return(y: pd.Series, years: float = 10.0) -> pd.Series:
    """만기 고정 액면채의 한 달 수익. y는 월말 금리(퍼센트)."""
    y = y / 100
    y0, y1 = y.shift(1), y
    n = 2 * (years - 1 / 12)
    price = y0 / y1 * (1 - (1 + y1 / 2) ** -n) + (1 + y1 / 2) ** -n
    return (price - 1 + y0 / 12).dropna()


def commodity() -> pd.Series:
    d = pd.read_excel(RAW / "aqr_comm.xlsx", sheet_name=0, header=None, skiprows=11, usecols=[0, 1])
    s = pd.Series(pd.to_numeric(d[1], errors="coerce").values, index=pd.to_datetime(d[0])).dropna()
    s.index = s.index.to_period("M")
    late = monthly(yahoo("^BCOM", adjusted=False)).pct_change().dropna()
    return pd.concat([s, late[late.index > s.index[-1]]]).rename("commodity")


def fx_excess(c: pd.Series) -> pd.Series:
    de = bis("DE")  # 유로 기준으로 이어진 달러당 가격
    jp = bis("JP")
    rate_de = monthly(fred("IR3TIB01DEM156N"))
    call = monthly(fred("IRSTCI01JPM156N"))
    disc = monthly(fred("INTDSRJPM193N"))
    rate_jp = pd.concat([disc[disc.index < call.index[0]], call])
    out = []
    for px, r in ((de, rate_de), (jp, rate_jp)):
        spot = (1 / px).pct_change()
        carry = (r.shift(1) / 1200).reindex(spot.index) - c.reindex(spot.index)
        out.append(spot + carry)
    return pd.concat(out, axis=1).dropna().mean(axis=1).rename("fx")


def build() -> tuple[pd.DataFrame, dict]:
    """자산별 현금 대비 초과수익과 S&P500·금·현금 수익."""
    c = cash()
    s, pr, chk_s = sp500()
    g, chk_g = gold_level()
    g = g[g.index >= pd.Period("1971-09", "M")]
    b = bond_return(monthly(fred("DGS10")))
    n = monthly(yahoo("^N225", adjusted=False)).pct_change().dropna()
    p = pd.DataFrame({"S": s, "S_price": pr, "C": c, "G": g})
    p["x_sp500"], p["x_bond"], p["x_gold"] = s - c, b - c, g - c
    p["x_commodity"], p["x_foreignEquity"], p["x_fx"] = commodity(), n, fx_excess(c)
    return p[p.index <= LAST].sort_index(), {"sp500": chk_s, "gold": chk_g}
