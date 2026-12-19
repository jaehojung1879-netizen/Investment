"""Execution clocks for the KRW ledgers (first trading day of each month)."""
import numpy as np
import pandas as pd

import ledger as LG


def firsts(index, first, last):
    s = pd.Series(index, index=index)
    f = s.groupby(index.to_period("M")).first()
    f = f[(f.index >= pd.Period(first, "M")) & (f.index <= pd.Period(last, "M"))]
    return pd.DatetimeIndex(f.values)


def cash_level(dtb3, dates):
    """T-bill accrual: each calendar day earns the latest DTB3 discount rate / 360."""
    days = pd.date_range(dates[0] - pd.Timedelta(days=10), dates[-1], freq="D")
    y = dtb3.reindex(days, method="ffill") / 100.0
    lvl = (1 + y.shift(1).fillna(y.iloc[0]) / 360).cumprod()
    return lvl.reindex(dates)


def etf_clock(etf, spy_nav, dtb3, first="2011-02", last="2026-09"):
    tr_d = etf["totalReturnClose"][["QQQ", "SPY"]].dropna()
    dates = firsts(tr_d.index, first, last)
    raw, div = etf["rawClose"]["QQQ"], etf["dividend"]["QQQ"].fillna(0)
    qy = (div / raw.shift(1)).where(div > 0, 0.0)
    nav = spy_nav.reindex(tr_d.index, method="ffill")
    cash = cash_level(dtb3, dates)
    rows = []
    for a, b in zip(dates[:-1], dates[1:]):
        q = qy[(qy.index > a) & (qy.index <= b)].sum()
        s = 0.0
        if a.month in (3, 6, 9, 12):
            s = max(tr_d["SPY"][b] / tr_d["SPY"][a] - nav[b] / nav[a], 0.0)
        rows.append((b, q, s, cash[b] / cash[a] - 1))
    divy = pd.DataFrame(rows, columns=["date", "QQQ", "SPY", "CASH"]).set_index("date")
    tr = tr_d.loc[dates, ["QQQ", "SPY"]].copy()
    tr["CASH"] = cash.values
    return LG.Clock(dates=dates, tr=tr[["SPY", "QQQ", "CASH"]], divy=divy[["SPY", "QQQ", "CASH"]],
                    fx=etf["usdKrw"].reindex(dates))


def proxy_clock(ff_d, ind12_d, mom10_d, krw, divyield, first="1990-02", last="2026-09"):
    """French daily total-return proxies. Equity income yield = S&P dividend yield
    (percent, previous month) / 12 per period; cash income = its whole return."""
    lv = pd.DataFrame({
        "MKT": (1 + ff_d["Mkt-RF"] + ff_d["RF"]).cumprod(),
        "TECH": (1 + ind12_d["BusEq"]).cumprod(),
        "MOM": (1 + mom10_d["Hi PRIOR"].reindex(ff_d.index)).cumprod(),
        "CASH": (1 + ff_d["RF"]).cumprod(),
    })
    dates = firsts(lv.index, first, last)
    tr = lv.loc[dates]
    fx = krw.reindex(pd.date_range(krw.index[0], dates[-1]), method="ffill").reindex(dates)
    rows = []
    for a, b in zip(dates[:-1], dates[1:]):
        dy = float(divyield.get(pd.Period(a, "M") - 1, np.nan)) / 100 / 12
        rows.append((b, dy, dy, dy, tr["CASH"][b] / tr["CASH"][a] - 1))
    divy = pd.DataFrame(rows, columns=["date", "MKT", "TECH", "MOM", "CASH"]).set_index("date")
    return LG.Clock(dates=dates, tr=tr, divy=divy, fx=fx)


def to_exec(w_decision, dates):
    """Map weights by decision month t to the execution date in month t+1."""
    m = {pd.Period(d, "M"): d for d in dates}
    out = {}
    for t, v in w_decision.items():
        d = m.get(t + 1)
        if d is not None:
            out[d] = v
    return out
