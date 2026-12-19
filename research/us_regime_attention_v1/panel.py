"""Monthly point-in-time panel. Row t = decision at the last US close of month t.

Every feature in row t uses only information published by that close (vintage
rules in LOCK-ko.md section 3). Every target in row t is realised strictly after t.
"""
import numpy as np
import pandas as pd

M1 = ["rel12", "dd", "rv", "ddrv"]
MACRO = ["g_emp", "dg_emp", "infl", "dinfl", "profit_yoy",
         "tbill", "d2y", "term", "baa", "dbaa", "vix", "rel1"]
ATT = ["a_infl", "a_pol", "a_grow", "emv_log"]
INTER = ["i_infl", "i_pol", "i_grow"]
MODELS = {
    "M1": M1,
    "M2": M1 + MACRO,
    "M3": M1 + MACRO + ATT,
    "M4": M1 + MACRO + ATT + INTER,
}
def feature_sets(target):
    """Model -> columns for a target. LOCK changes 1 and 2: the momentum target uses
    its own trend and last return; the risk target adds current relative volatility
    to the price baseline."""
    swap = {}
    m1 = list(M1)
    if target.startswith("y_mom"):
        swap = {"rel12": "rel12_mom", "rel1": "rel1_mom"}
    if target.startswith("y_risk"):
        m1 = m1 + ["rv_rel"]
    out = {}
    for name, cols in MODELS.items():
        cols = m1 + [c for c in cols if c not in M1]
        out[name] = [swap.get(c, c) for c in cols]
    return out


GRADE = {
    "rel12": "B-price", "dd": "B-price", "rv": "B-price", "ddrv": "B-price", "rel1": "B-price",
    "g_emp": "A", "dg_emp": "A", "infl": "A", "dinfl": "A", "profit_yoy": "A",
    "tbill": "A", "d2y": "A", "term": "A", "baa": "A", "dbaa": "A", "vix": "A",
    "a_infl": "B", "a_pol": "B", "a_grow": "B", "emv_log": "B",
    "i_infl": "B", "i_pol": "B", "i_grow": "B",
}


def month_last(s):
    """Last observation within each calendar month (no carry across months)."""
    s = s.dropna()
    return s.groupby(s.index.to_period("M")).last()


def vintage_growth(vint, months, how="growth"):
    """For each vintage column v: annualised 3-month log growth of the latest
    observation, and its change versus the 3-month growth ending three months
    earlier, both read from the same vintage."""
    rows = {}
    for v in vint.columns:
        col = vint[v].dropna()
        if len(col) < 7:
            continue
        x = np.log(col.values)
        g_now = 4.0 * (x[-1] - x[-4])
        g_prev = 4.0 * (x[-4] - x[-7])
        rows[v] = (g_now, g_now - g_prev)
    out = pd.DataFrame(rows, index=["g", "dg"]).T.sort_index()
    return out.reindex(months, method="ffill")


def vintage_yoy_quarterly(vint, months):
    rows = {}
    for v in vint.columns:
        col = vint[v].dropna()
        if len(col) < 5 or (col <= 0).any():
            continue
        rows[v] = np.log(col.values[-1] / col.values[-5])
    return pd.Series(rows).sort_index().reindex(months, method="ffill")


def build(data, start="1985-01", end="2026-11"):
    months = pd.period_range(start, end, freq="M")
    ff, ind, mom10 = data["ff"], data["ind"], data["mom10"]
    mkt = ff["Mkt-RF"] + ff["RF"]
    bus = ind["BusEq"]
    hi = mom10["Hi PRIOR"]
    lo = mom10["Lo PRIOR"]
    p = pd.DataFrame(index=months)

    # --- daily market (CRSP VW total return) for drawdown and volatility
    d = data["ff_d"]
    mkt_d = (d["Mkt-RF"] + d["RF"]).dropna()
    idx = (1 + mkt_d).cumprod()
    dd_d = idx / idx.cummax() - 1
    rv_d = mkt_d.rolling(63).std() * np.sqrt(252)
    p["dd"] = month_last(dd_d).reindex(months)
    p["rv"] = month_last(rv_d).reindex(months)
    p["ddrv"] = p["dd"] * p["rv"]

    # --- relative return series (proxy basis)
    lr_bm = (np.log1p(bus) - np.log1p(mkt)).reindex(months)
    lr_mm = (np.log1p(hi) - np.log1p(mkt)).reindex(months)
    p["rel12"] = lr_bm.rolling(12).sum()
    p["rel12_mom"] = lr_mm.rolling(12).sum()
    p["rel1"] = (bus - mkt).reindex(months)
    p["rel1_mom"] = (hi - mkt).reindex(months)

    # --- macro, real-time vintages
    emp = vintage_growth(data["employ"], months)
    p["g_emp"], p["dg_emp"] = emp["g"], emp["dg"]
    cpi = data["CPIAUCNS"]
    cpi_m = cpi.groupby(cpi.index.to_period("M")).last()
    yoy = np.log(cpi_m / cpi_m.shift(12))
    p["infl"] = yoy.shift(1).reindex(months)          # month t-1 CPI, released during month t
    p["dinfl"] = (yoy - yoy.shift(3)).shift(1).reindex(months)
    p["profit_yoy"] = vintage_yoy_quarterly(data["profit"], months)
    tb = month_last(data["DTB3"]).reindex(months)
    y2 = month_last(data["DGS2"]).reindex(months)
    y10 = month_last(data["DGS10"]).reindex(months)
    if "DBAA" in data:
        baa = month_last(data["DBAA"]).reindex(months)
        y10_for_baa = y10
        data["_credit_basis"] = "DBAA month-end minus DGS10 month-end"
    else:  # LOCK change 4: monthly Moody's BAA average minus same-month DGS10 average
        b = data["BAA"]
        baa = b.groupby(b.index.to_period("M")).last().reindex(months)
        g = data["DGS10"]
        y10_for_baa = g.groupby(g.index.to_period("M")).mean().reindex(months)
        data["_credit_basis"] = "BAA monthly average minus DGS10 monthly average"
    p["tbill"] = tb
    p["d2y"] = y2 - y2.shift(3)
    p["term"] = y10 - tb
    p["baa"] = baa - y10_for_baa
    p["dbaa"] = p["baa"] - p["baa"].shift(3)
    p["vix"] = month_last(data["VIXCLS"]).reindex(months)

    # --- attention (EMV), lagged one month; same-month kept for description only
    e = data["emv"]
    tot = e["Overall EMV Tracker"].where(lambda s: s > 0)
    share = pd.DataFrame({
        "a_infl": e["Macro – Inflation EMV Indicator"] / tot,
        "a_pol": e["Monetary Policy EMV Tracker"] / tot,
        "a_grow": (e["Macro – Broad Quantity Indicators EMV Tracker"]
                   + e["Macro – Labor Markets EMV Tracker"]) / tot,
        "a_trade": e["Trade Policy EMV Tracker"] / tot,
        "emv_log": np.log(tot),
    })
    for c in share:
        p[c] = share[c].shift(1).reindex(months)
        p[c + "0"] = share[c].reindex(months)
    p["i_infl"] = p["a_infl"] * p["dinfl"]
    p["i_pol"] = p["a_pol"] * p["d2y"]
    p["i_grow"] = p["a_grow"] * p["dg_emp"]

    # --- targets (realised after t)
    p["y_proxy_h1"] = (bus - mkt).reindex(months).shift(-1)
    p["y_mom_h1"] = (hi - mkt).reindex(months).shift(-1)
    for h in (3, 6, 12):
        fwd = pd.concat([lr_bm.shift(-k) for k in range(1, h + 1)], axis=1)
        p[f"y_proxy_h{h}"] = fwd.sum(axis=1, min_count=h)
        path = fwd.cumsum(axis=1)
        p[f"y_down_h{h}"] = np.minimum(path.min(axis=1), 0).where(fwd.notna().all(axis=1))
    bd = data["ind_d"]["BusEq"] - (d["Mkt-RF"] + d["RF"])
    rvrel = bd.groupby(bd.index.to_period("M")).std()
    p["rv_rel"] = np.log(rvrel.reindex(months))
    p["y_risk_h1"] = p["rv_rel"].shift(-1)
    # raw components kept for ledgers and diagnostics
    p["r_mkt"] = mkt.reindex(months)
    p["r_bus"] = bus.reindex(months)
    p["r_hi"] = hi.reindex(months)
    p["r_lo"] = lo.reindex(months)
    p["r_umd"] = data["umd"].iloc[:, 0].reindex(months)
    p["r_smb"] = ff["SMB"].reindex(months)
    p["r_hml"] = ff["HML"].reindex(months)
    p["rf"] = ff["RF"].reindex(months)
    p["d10y"] = y10 - y10.shift(1)
    return p


def etf_schedule(etf, first="2011-02", last="2026-09"):
    """First trading day of each month and the total-return level on it."""
    tr = etf["totalReturnClose"][["QQQ", "SPY"]].dropna()
    firsts = tr.groupby(tr.index.to_period("M")).head(1)
    firsts.index = firsts.index.to_period("M")
    return firsts.loc[first:last]


def actual_targets(etf):
    """Row t (decision at end of month t) -> QQQ-SPY total return from the first
    trading day of t+1 to the first trading day of t+2 (execution clock)."""
    lv = etf_schedule(etf)
    r = lv.shift(-1) / lv - 1
    r.index = r.index - 1  # executed in month t+1 => decided in month t
    out = pd.DataFrame({"r_qqq": r["QQQ"], "r_spy": r["SPY"]})
    out["y_actual_h1"] = out.r_qqq - out.r_spy
    return out.dropna()


def actual_features(etf):
    """A-pure price block from actual SPY/QQQ (robustness), at each month-end."""
    tr = etf["totalReturnClose"][["QQQ", "SPY"]].dropna()
    spy = tr["SPY"]
    dd = spy / spy.cummax() - 1
    rv = spy.pct_change().rolling(63).std() * np.sqrt(252)
    me = tr.groupby(tr.index.to_period("M")).last()
    lr = np.log(me["QQQ"] / me["QQQ"].shift(1)) - np.log(me["SPY"] / me["SPY"].shift(1))
    f = pd.DataFrame({
        "rel12": lr.rolling(12).sum(),
        "dd": month_last(dd),
        "rv": month_last(rv),
        "rel1": me["QQQ"].pct_change() - me["SPY"].pct_change(),
    })
    f["ddrv"] = f.dd * f.rv
    return f
