"""Track A: regime-conditional factor atlas (EXPLORATORY_DESCRIPTIVE_ON_EXPOSED_PUBLIC_HISTORY).

Implements protocol.json (committed before any outcome). Inputs are the GAB-pinned vendor files, re-fetched and
hash-verified into a directory outside git. Run: python track_a.py <input_dir> <out_json>
"""
from __future__ import annotations

import json
import pathlib
import sys

import numpy as np
import pandas as pd

from sources import french_tables, jkp_rows, sha256

HERE = pathlib.Path(__file__).resolve().parent
PROTOCOL = json.loads((HERE / "protocol.json").read_text())

EXPOST = ["STRONG_UP", "MODERATE_UP", "SIDEWAYS", "CORRECTION", "GRINDING_BEAR", "CRASH", "EARLY_REBOUND", "RECOVERY"]
BLOCKS = {"UP": ["STRONG_UP", "MODERATE_UP"], "SIDEWAYS": ["SIDEWAYS"],
          "DOWN": ["CORRECTION", "GRINDING_BEAR", "CRASH"], "REBOUND": ["EARLY_REBOUND", "RECOVERY"]}
REALTIME = ["RT_UPTREND", "RT_WEAK", "RT_CORRECTION", "RT_BEAR", "RT_REBOUND"]
HORIZONS = PROTOCOL["trackA"]["horizons"]["months"]

US_ALLCAP = {  # GAB E1 legs: (file, table-title prefix, column)
    "VALUE_BM_D10": ("Portfolios_Formed_on_BE-ME_CSV.zip", "Value Weight", "Hi 10"),
    "VALUE_EP_D10": ("Portfolios_Formed_on_E-P_CSV.zip", "Value Weight", "Hi 10"),
    "VALUE_CFP_D10": ("Portfolios_Formed_on_CF-P_CSV.zip", "Value Weight", "Hi 10"),
    "YIELD_DP_D10": ("Portfolios_Formed_on_D-P_CSV.zip", "Value Weight", "Hi 10"),
    "PROFIT_OP_D10": ("Portfolios_Formed_on_OP_CSV.zip", "Average Value Weight", "Hi 10"),
    "INVEST_CONS_D1": ("Portfolios_Formed_on_INV_CSV.zip", "Average Value Weight", "Lo 10"),
    "MOM_12_2_D10": ("10_Portfolios_Prior_12_2_CSV.zip", "Value Weight", "Hi PRIOR"),
    "LTREV_60_13_D1": ("10_Portfolios_Prior_60_13_CSV.zip", "Value Weight", "Lo PRIOR"),
    "LOWBETA_D1": ("Portfolios_Formed_on_BETA_CSV.zip", "Value Weighted", "Lo 10"),
    "LOWVAR_D1": ("Portfolios_Formed_on_VAR_CSV.zip", "Value Weighted", "Lo 10"),
    "LOWRESVAR_D1": ("Portfolios_Formed_on_RESVAR_CSV.zip", "Value Weighted", "Lo 10"),
    "LOWACCRUAL_D1": ("Portfolios_Formed_on_AC_CSV.zip", "Value Weighted", "Lo 10"),
    "REPURCHASER_NI_NEG": ("Portfolios_Formed_on_NI_CSV.zip", "Value Weighted", "< 0"),
    "SMALL_ME_D1": ("Portfolios_Formed_on_ME_CSV.zip", "Average Value Weight", "Lo 10"),
}
US_LARGE = {
    "L_MOM_BIG_HiPRIOR": ("6_Portfolios_ME_Prior_12_2_CSV.zip", "Average Value Weighted", "BIG HiPRIOR"),
    "L_VALUE_BIG_HiBM": ("6_Portfolios_2x3_CSV.zip", "Average Value Weighted", "BIG HiBM"),
    "L_VALUE_BIG_HiCFP": ("6_Portfolios_ME_CFP_2x3_CSV.zip", "Value Weight", "BIG HiCFP"),
    "L_YIELD_BIG_HiDP": ("6_Portfolios_ME_DP_2x3_CSV.zip", "Value Weight", "BIG HiDP"),
    "L_VALUE_BIG_HiEP": ("6_Portfolios_ME_EP_2x3_CSV.zip", "Value Weight", "BIG HiEP"),
    "L_PROFIT_BIG_HiOP": ("6_Portfolios_ME_OP_2x3_CSV.zip", "Average Value Weighted", "BIG HiOP"),
    "L_INVEST_BIG_LoINV": ("6_Portfolios_ME_INV_2x3_CSV.zip", "Average Value Weighted", "BIG LoINV"),
    "L_LOWVAR_ME5_VAR1": ("25_Portfolios_ME_VAR_5x5_CSV.zip", "Average Value Weighted", "BIG LoVAR"),
    "L_LOWBETA_ME5_BETA1": ("25_Portfolios_ME_BETA_5x5_CSV.zip", "Average Value Weighted", "BIG LoBETA"),
}
KR_LEGS = {  # GAB E2 legs: (characteristic, pf)
    "KR_VALUE_BM_T3": ("be_me", "3.0"), "KR_VALUE_EP_T3": ("ni_me", "3.0"), "KR_VALUE_CFP_T3": ("ocf_me", "3.0"),
    "KR_YIELD_DP_T3": ("div12m_me", "3.0"), "KR_PROFIT_OPE_T3": ("ope_be", "3.0"), "KR_INVEST_CONS_T1": ("at_gr1", "1.0"),
    "KR_MOM_12_1_T3": ("ret_12_1", "3.0"), "KR_LTREV_60_12_T1": ("ret_60_12", "1.0"), "KR_LOWBETA_T1": ("betabab_1260d", "1.0"),
    "KR_LOWVOL21_T1": ("rvol_21d", "1.0"), "KR_LOWIVOL_T1": ("ivol_capm_252d", "1.0"), "KR_LOWACCRUAL_T1": ("oaccruals_at", "1.0"),
    "KR_LOWISSUANCE_T1": ("chcsho_12m", "1.0"), "KR_SMALL_T1": ("market_equity", "1.0"),
}


def table(inp, file, prefix):
    if prefix == "":  # factor files: the first table is the monthly one
        return next(iter(french_tables(inp / file).values()))
    for title, df in french_tables(inp / file).items():
        if title.startswith(prefix) and "Monthly" in title:
            return df
    raise KeyError(f"{file}: no table starting {prefix!r}")


# ---------------------------------------------------------------- regimes
def level(ret: pd.Series) -> pd.Series:
    return (1.0 + ret).cumprod()


def episodes(lv: pd.Series, window: int | None = None) -> list[dict]:
    """Running-peak drawdown spells. With `window` (REVISION_1 secondary), a peak older than `window` months expires:
    the open spell closes at that month and a new peak is set at the highest level of the trailing `window` months."""
    v = lv.to_numpy()
    out, pk, tr, inside = [], -1, -1, False
    pk_v, tr_v = 1.0, 1.0  # level before the first month is 1
    for i, x in enumerate(v):
        if x >= pk_v:
            if inside:
                out.append({"peak": pk, "trough": tr, "recover": i, "depth": tr_v / pk_v - 1})
                inside = False
            pk, pk_v, tr, tr_v = i, x, i, x
            continue
        if window is not None and i - pk > window:
            if inside:
                out.append({"peak": pk, "trough": tr, "recover": i, "depth": tr_v / pk_v - 1, "expired": True})
            lo = i - window + 1
            pk = lo + int(np.argmax(v[lo:i + 1]))
            pk_v = v[pk]
            seg = v[pk:i + 1]
            tr = pk + int(np.argmin(seg))
            tr_v = v[tr]
            inside = tr > pk
            continue
        inside = True
        if x < tr_v:
            tr, tr_v = i, x
    if inside:
        out.append({"peak": pk, "trough": tr, "recover": None, "depth": tr_v / pk_v - 1})
    return out


def centred12(lv: pd.Series) -> pd.Series:
    v = np.concatenate([[1.0], lv.to_numpy()])
    n = len(lv)
    out = np.empty(n)
    for t in range(n):  # returns of months t-5..t+6 (0-based month t is v[t+1])
        a, b = max(0, t - 5), min(n - 1, t + 6)
        out[t] = (v[b + 1] / v[a]) ** (12.0 / (b - a + 1)) - 1
    return pd.Series(out, index=lv.index)


def expost_regimes(ret: pd.Series, window: int | None = None) -> tuple[pd.Series, list[dict]]:
    lv = level(ret)
    n = len(lv)
    lab = np.array([None] * n, dtype=object)
    eps = episodes(lv, window)
    for e in eps:
        if e["depth"] > -0.10:
            continue
        rec = n - 1 if e["recover"] is None else e["recover"]
        dec = range(max(e["peak"] + 1, 0), e["trough"] + 1)
        if e["depth"] <= -0.20:
            kind = "CRASH" if e["trough"] - e["peak"] <= 6 else "GRINDING_BEAR"
            for i in dec:
                lab[i] = kind
            for i in range(e["trough"] + 1, rec + 1):
                lab[i] = "EARLY_REBOUND" if i <= e["trough"] + 6 else "RECOVERY"
        else:
            for i in dec:
                lab[i] = "CORRECTION"
    c12 = centred12(lv).to_numpy()
    for i in range(n):
        if lab[i] is None:
            lab[i] = "STRONG_UP" if c12[i] >= 0.20 else "MODERATE_UP" if c12[i] >= 0.05 else "SIDEWAYS"
    for e in eps:
        e["peakMonth"] = str(lv.index[e["peak"]]) if e["peak"] >= 0 else None
        e["troughMonth"] = str(lv.index[e["trough"]])
        e["recoverMonth"] = None if e["recover"] is None else str(lv.index[e["recover"]])
        e["declineMonths"] = e["trough"] - e["peak"]
    big = [{k: e[k] for k in ("peakMonth", "troughMonth", "recoverMonth", "declineMonths")} | {"depth": round(e["depth"], 4)}
           for e in eps if e["depth"] <= -0.10]
    return pd.Series(lab, index=lv.index), big


def realtime_states(ret: pd.Series) -> pd.Series:
    """State known at the END of month t, re-indexed to month t+1 (the month it is applied to)."""
    lv = level(ret)
    dd = 1 - lv / lv.cummax()
    sma = lv.rolling(10).mean()
    st = pd.Series(None, index=lv.index, dtype=object)
    for t in lv.index:
        if np.isnan(sma[t]):
            continue
        d, up = dd[t], lv[t] >= sma[t]
        st[t] = ("RT_REBOUND" if up else "RT_BEAR") if d >= 0.20 else "RT_CORRECTION" if d >= 0.10 else (
            "RT_UPTREND" if up else "RT_WEAK")
    return st.shift(1)


def narrow_overlay(big: pd.Series, avg: pd.Series, mkt: pd.Series) -> pd.Series:
    gap = centred12(level(big)) - centred12(level(avg))
    return (gap >= 0.10) & (centred12(level(mkt)) > 0)


# ---------------------------------------------------------------- statistics
def nw_t(x: np.ndarray, lags: int = 3) -> float | None:
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 12:
        return None
    u = x - x.mean()
    s = u @ u / n
    for k in range(1, lags + 1):
        s += 2 * (1 - k / (lags + 1)) * (u[k:] @ u[:-k]) / n
    return float(x.mean() / np.sqrt(s / n)) if s > 0 else None


def runs(mask: pd.Series) -> list[pd.Index]:
    out, cur = [], []
    for t, m in mask.items():
        if m:
            cur.append(t)
        elif cur:
            out.append(pd.Index(cur))
            cur = []
    if cur:
        out.append(pd.Index(cur))
    return out


def cell(x: pd.Series, mask: pd.Series, total: float) -> dict:
    xs = x[mask]
    if len(xs) == 0:
        return {"months": 0}
    rs = runs(mask)
    sums = np.array([x[r].sum() for r in rs])
    win, loss = xs[xs > 0], xs[xs <= 0]
    return {
        "months": int(len(xs)), "episodes": len(rs),
        "annExcessPct": round(100 * 12 * xs.mean(), 2),
        "beatRateMonthsPct": round(100 * (xs > 0).mean(), 1),
        "meanWinPct": round(100 * win.mean(), 2) if len(win) else None,
        "meanLossPct": round(100 * loss.mean(), 2) if len(loss) else None,
        "payoffRatio": round(win.mean() / -loss.mean(), 2) if len(win) and len(loss) and loss.mean() < 0 else None,
        "episodeBeatRatePct": round(100 * (sums > 0).mean(), 1),
        "sumLogExcessPct": round(100 * xs.sum(), 1),
        "shareOfTotal": round(xs.sum() / total, 2) if total > 0 else None,
        "nwT": None if (t := nw_t(xs.to_numpy())) is None else round(t, 2),
    }


def horizons(x: pd.Series, rt: pd.Series) -> dict:
    out = {}
    for h in HORIZONS:
        roll = x.rolling(h).sum().shift(-(h - 1)).dropna()  # window starting at month t
        start_state = rt.reindex(roll.index)
        row = {"windows": int(len(roll)), "nonOverlapping": int(len(x) // h),
               "beatRatePct": round(100 * (roll > 0).mean(), 1),
               "medianExcessPct": round(100 * roll.median(), 1), "worstExcessPct": round(100 * roll.min(), 1),
               "byStartState": {}}
        for s in REALTIME:
            r = roll[start_state == s]
            if len(r):
                row["byStartState"][s] = {"windows": int(len(r)), "beatRatePct": round(100 * (r > 0).mean(), 1),
                                          "medianExcessPct": round(100 * r.median(), 1)}
        out[str(h)] = row
    return out


def analyse_leg(x: pd.Series, reg: pd.Series, rt: pd.Series, reg2: pd.Series | None = None) -> dict:
    x = x.dropna()
    reg, rt = reg.reindex(x.index), rt.reindex(x.index)
    total = float(x.sum())
    res = {"start": str(x.index[0]), "end": str(x.index[-1]), "months": int(len(x)),
           "annExcessPct": round(100 * 12 * x.mean(), 2), "nwT": nw_t(x.to_numpy()),
           "expost": {s: cell(x, reg == s, total) for s in EXPOST},
           "blocks": {b: cell(x, reg.isin(ss), total) for b, ss in BLOCKS.items()},
           "realtime": {s: cell(x, rt == s, total) for s in REALTIME}}
    res["nwT"] = None if res["nwT"] is None else round(res["nwT"], 2)
    # concentration: three largest contiguous regime runs
    run_sums = []
    for s in EXPOST:
        run_sums += [float(x[r].sum()) for r in runs(reg == s)]
    top3 = sorted(run_sums, reverse=True)[:3]
    res["top3RunShare"] = round(sum(top3) / total, 2) if total > 0 else None
    bigbear = reg.isin(["GRINDING_BEAR", "CRASH", "EARLY_REBOUND", "RECOVERY"])
    res["annExcessExBigBearCyclesPct"] = round(100 * 12 * x[~bigbear].mean(), 2)
    res["signPattern"] = {b: (None if res["blocks"][b]["months"] == 0 else
                              ("+" if res["blocks"][b]["annExcessPct"] > 0 else "-")) for b in BLOCKS}
    if reg2 is not None:
        r2 = reg2.reindex(x.index)
        res["expostRolling36"] = {s: cell(x, r2 == s, total) for s in EXPOST}
        res["blocksRolling36"] = {b: cell(x, r2.isin(ss), total) for b, ss in BLOCKS.items()}
    res["horizons"] = horizons(x, rt)
    return res


def sub(x: pd.Series, a: str, b: str | None) -> dict:
    y = x.dropna()
    y = y[(y.index >= pd.Period(a, "M")) & ((y.index <= pd.Period(b, "M")) if b else True)]
    return {"months": int(len(y)), "annExcessPct": round(100 * 12 * y.mean(), 2) if len(y) else None}


# ---------------------------------------------------------------- main
def main(inp: pathlib.Path, out: pathlib.Path) -> None:
    ff = table(inp, "F-F_Research_Data_Factors_CSV.zip", "")
    rf = ff["RF"]
    mkt_us = ff["Mkt-RF"] + rf
    lmkt_us = np.log1p(mkt_us)
    reg_us, eps_us = expost_regimes(mkt_us)
    reg2_us, eps2_us = expost_regimes(mkt_us, 36)
    rt_us = realtime_states(mkt_us)
    me = table(inp, "Portfolios_Formed_on_ME_CSV.zip", "Average Value Weight")
    dec = ["Lo 10"] + [f"{k}-Dec" for k in range(2, 10)] + ["Hi 10"]
    narrow_us = narrow_overlay(me["Hi 10"], me[dec].mean(axis=1), mkt_us)

    result = {"protocolSha256": sha256(HERE / "protocol.json"), "evidenceClass": PROTOCOL["evidenceClass"],
              "investabilityLabel": PROTOCOL["trackA"]["investabilityLabel"], "US": {}, "KR": {}}
    us = result["US"]
    us["regimeCalendar"] = {"months": {s: int((reg_us == s).sum()) for s in EXPOST},
                            "runs": {s: len(runs(reg_us == s)) for s in EXPOST},
                            "drawdownEpisodes": eps_us,
                            "narrowLeadershipMonths": int(narrow_us.sum())}
    us["regimeCalendarRolling36"] = {"months": {s: int((reg2_us == s).sum()) for s in EXPOST},
                                     "runs": {s: len(runs(reg2_us == s)) for s in EXPOST}, "drawdownEpisodes": eps2_us}
    us["realtimeCalendar"] = {s: int((rt_us == s).sum()) for s in REALTIME}
    legs = {}
    for name, spec in {**US_ALLCAP, **US_LARGE}.items():
        leg = table(inp, spec[0], spec[1])[spec[2]]
        x = (np.log1p(leg) - lmkt_us).dropna()
        r = analyse_leg(x, reg_us, rt_us, reg2_us)
        r["narrowLeadership"] = cell(x, narrow_us.reindex(x.index).fillna(False), float(x.sum()))
        r["subperiods"] = {p: sub(x, *rng) for p, rng in
                           {"1926-1962": ("1926-07", "1962-12"), "1963-1999": ("1963-01", "1999-12"),
                            "2000-end": ("2000-01", None)}.items()}
        legs[name] = r
    us["legsLongOnly"] = legs
    f5 = table(inp, "F-F_Research_Data_5_Factors_2x3_CSV.zip", "")
    mom = table(inp, "F-F_Momentum_Factor_CSV.zip", "")["Mom"]
    ls = {"UMD": mom, "HML": ff["HML"], "SMB": ff["SMB"], "RMW": f5["RMW"], "CMA": f5["CMA"]}
    us["longShort"] = {k: analyse_leg(np.log1p(v).dropna(), reg_us, rt_us, reg2_us) for k, v in ls.items()}

    # ---------------- Korea (JKP, USD)
    mrows = jkp_rows(inp / "[kor]_[mkt]_[monthly]_[vw_cap].zip")
    mk = pd.Series({pd.Period(r["date"][:7], "M"): float(r["ret"]) for r in mrows}).sort_index()
    mkt_kr = (mk + rf.reindex(mk.index)).dropna()
    reg_kr, eps_kr = expost_regimes(mkt_kr)
    reg2_kr, eps2_kr = expost_regimes(mkt_kr, 36)
    rt_kr = realtime_states(mkt_kr)
    prow = jkp_rows(inp / "portfolios_[kor]_[all_factors]_[monthly]_[vw_cap].zip")
    byname: dict = {}
    for r in prow:
        byname.setdefault((r["name"], r["pf"]), {})[pd.Period(r["date"][:7], "M")] = (float(r["ret"]), float(r["n"]) if r["n"] not in ("", "NA") else 0)

    def kr_leg(char, pf):
        d = byname[(char, pf)]
        s = pd.Series({m: v[0] for m, v in d.items() if v[1] >= 5}).sort_index()
        s = s[s.index.isin(mkt_kr.index)]
        # longest consecutive run ending at the last valid month (GAB E2 rule)
        idx = list(s.index)
        keep = [idx[-1]]
        for m in reversed(idx[:-1]):
            if m + 1 != keep[0]:
                break
            keep.insert(0, m)
        return s.loc[keep]

    size = [kr_leg("market_equity", p) for p in ("1.0", "2.0", "3.0")]
    common = size[0].index.intersection(size[1].index).intersection(size[2].index)
    narrow_kr = narrow_overlay(size[2].reindex(common), sum(s.reindex(common) for s in size) / 3, mk.reindex(common))
    kr = result["KR"]
    kr["regimeCalendar"] = {"months": {s: int((reg_kr == s).sum()) for s in EXPOST},
                            "runs": {s: len(runs(reg_kr == s)) for s in EXPOST},
                            "drawdownEpisodes": eps_kr, "narrowLeadershipMonths": int(narrow_kr.sum()),
                            "marketStart": str(mkt_kr.index[0]), "currency": "USD"}
    kr["regimeCalendarRolling36"] = {"months": {s: int((reg2_kr == s).sum()) for s in EXPOST},
                                     "runs": {s: len(runs(reg2_kr == s)) for s in EXPOST}, "drawdownEpisodes": eps2_kr}
    kr["realtimeCalendar"] = {s: int((rt_kr == s).sum()) for s in REALTIME}
    klegs = {}
    for name, (char, pf) in KR_LEGS.items():
        leg = kr_leg(char, pf)
        x = (np.log1p(leg + rf.reindex(leg.index)) - np.log1p(mkt_kr.reindex(leg.index))).dropna()
        r = analyse_leg(x, reg_kr, rt_kr, reg2_kr)
        r["narrowLeadership"] = cell(x, narrow_kr.reindex(x.index).fillna(False), float(x.sum()))
        r["subperiods"] = {"full": sub(x, str(x.index[0]), None), "2013-end": sub(x, "2013-01", None)}
        klegs[name] = r
    kr["legsLongOnly"] = klegs
    out.write_text(json.dumps(result, indent=1, default=str))
    print("written", out)


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]))
