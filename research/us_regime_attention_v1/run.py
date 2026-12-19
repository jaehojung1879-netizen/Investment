"""Run the locked study end to end.

    python3 run.py <raw_dir> [--out results]

Every choice below is fixed in LOCK-ko.md. Outputs: results/tables/*.csv and
results/results.json. Nothing is written outside --out.
"""
import argparse
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import diagnostics as D  # noqa: E402
import evaluate as E  # noqa: E402
import io_raw  # noqa: E402
import ledger as L  # noqa: E402
import model as M  # noqa: E402
import panel as P  # noqa: E402

TRAIN_START = "1990-01"
FIRST_DEC, LAST_DEC = "1999-12", "2026-10"   # 2026-10 = latest decision (target unrealised)
WEIGHTINGS = {"EQ": None, "EW60": M.HALF_LIFE}
PAIRS = [("M1", "M0"), ("M2", "M1"), ("M3", "M2"), ("M4", "M3"), ("M4", "M1")]
TARGETS = [("y_proxy_h1", 1), ("y_mom_h1", 1), ("y_risk_h1", 1),
           ("y_proxy_h3", 3), ("y_proxy_h6", 6), ("y_proxy_h12", 12),
           ("y_down_h3", 3), ("y_down_h6", 6), ("y_down_h12", 12)]
CRISES = {"2000-02": ("2000-01", "2002-12"), "2008-09": ("2008-01", "2009-12"),
          "2020": ("2020-02", "2020-12"), "2022": ("2022-01", "2022-12")}
EASINGS = {"2001": "2001-01-03", "2007-08": "2007-09-18", "2019": "2019-07-31",
           "2020": "2020-03-03", "2024": "2024-09-18"}
MODELS = ["M0", "M1", "M2", "M3", "M4"]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tilt(f):
    """Forecast -> QQQ share. Positive 0.75, negative 0.25, zero/missing 0.5."""
    w = pd.Series(0.5, index=f.index)
    w[f > 0] = 0.75
    w[f < 0] = 0.25
    return w


def target_month_slice(idx, a, b):
    """Decisions whose target month (t+1) lies in [a, b]."""
    tm = idx + 1
    return (tm >= pd.Period(a, "M")) & (tm <= pd.Period(b, "M"))


# ---------------------------------------------------------------- forecasts
def run_forecasts(p, act_feat):
    dec = pd.period_range(FIRST_DEC, LAST_DEC, freq="M")
    out = {}
    for tgt, h in TARGETS:
        for wn, hl in WEIGHTINGS.items():
            out[(tgt, wn, "proxy_rows")] = M.forecast(p, tgt, P.feature_sets(tgt), h, dec,
                                                      TRAIN_START, hl)
    # A-pure robustness (LOCK change 3): prediction rows from 2012-01 use the actual
    # SPY/QQQ price block; training rows unchanged.
    xr = act_feat.loc["2012-01":]
    dec_a = pd.period_range("2012-01", LAST_DEC, freq="M")
    for wn, hl in WEIGHTINGS.items():
        out[("y_proxy_h1", wn, "apure_rows")] = M.forecast(
            p, "y_proxy_h1", P.feature_sets("y_proxy_h1"), 1, dec_a, TRAIN_START, hl, xrows=xr)
    return out


def compare_rows(y, f, h, meta, direction=True):
    rows = []
    for a, b in PAIRS:
        r = dict(meta, pair=f"{a}-{b}")
        r.update(E.compare(y, f[a], f[b], h))
        r["r2_model_vs_M0"] = E.compare(y, f[a], f["M0"], h)["oos_r2"]
        if direction:
            r.update(E.direction(y, f[a], f["M0"]))
            ok = ~(np.isnan(np.asarray(y, float)) | f[a].isna().values)
            r["share_y_positive"] = float(np.mean(np.asarray(y, float)[ok] > 0))
        rows.append(r)
    return rows


def run_tests(p, act, fc):
    rows = []
    for (tgt, wn, var), f in fc.items():
        if var != "proxy_rows":
            continue
        h = dict(TARGETS)[tgt]
        y = p[tgt].reindex(f.index).values
        rows += compare_rows(y, f, h, dict(target=tgt, weighting=wn, variant="proxy_rows",
                                           horizon=h), direction=(h == 1 and tgt != "y_risk_h1"))
    for var in ("proxy_rows", "apure_rows"):
        for wn in WEIGHTINGS:
            f = fc[("y_proxy_h1", wn, var)]
            idx = act.index.intersection(f.index)
            if var == "proxy_rows":
                idx_main = idx
                rows += compare_rows(act.loc[idx_main, "y_actual_h1"].values, f.loc[idx_main], 1,
                                     dict(target="y_actual_h1", weighting=wn, variant=var,
                                          horizon=1, sample="2011-01..2026-07 decisions"))
            idx12 = idx[idx >= pd.Period("2012-01", "M")]
            rows += compare_rows(act.loc[idx12, "y_actual_h1"].values, f.loc[idx12], 1,
                                 dict(target="y_actual_h1", weighting=wn, variant=var,
                                      horizon=1, sample="2012-01..2026-07 decisions"))
    t = pd.DataFrame(rows)
    t["by_q"] = E.by_adjust(t["cw_p"].values)
    return t


def run_subperiods(p, act, fc):
    rows = []
    windows = {"2000s": ("2000-01", "2009-12"), "2010s": ("2010-01", "2019-12"),
               "2020s": ("2020-01", "2026-10"), "pre2020": ("2000-01", "2019-12"),
               "post2020": ("2020-01", "2026-10")}
    for wn in WEIGHTINGS:
        f = fc[("y_proxy_h1", wn, "proxy_rows")]
        y = p["y_proxy_h1"].reindex(f.index)
        fa = f.loc[act.index.intersection(f.index)]
        ya = act["y_actual_h1"].reindex(fa.index)
        for tname, ff, yy in (("y_proxy_h1", f, y), ("y_actual_h1", fa, ya)):
            sets = {k: target_month_slice(ff.index, *v) for k, v in windows.items()}
            for k, (a, b) in CRISES.items():
                sets["ex_" + k] = ~target_month_slice(ff.index, a, b)
            for name, m in sets.items():
                if m.sum() < 24:
                    continue
                for a_, b_ in PAIRS:
                    c = E.compare(yy[m].values, ff.loc[m, a_].values, ff.loc[m, b_].values, 1)
                    rows.append(dict(target=tname, weighting=wn, window=name, pair=f"{a_}-{b_}",
                                     n=c["n"], oos_r2=c["oos_r2"], mse_gain=c["mse_gain"],
                                     mse_gain_lo=c["mse_gain_lo"], mse_gain_hi=c["mse_gain_hi"],
                                     cw_p=c["cw_p"]))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- P&L and controls
def ols_nw(y, X, lags=12):
    X = np.column_stack([np.ones(len(y)), X])
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b
    n, k = X.shape
    XtXi = np.linalg.inv(X.T @ X)
    S = (X * e[:, None]).T @ (X * e[:, None]) / n
    for L_ in range(1, lags + 1):
        w = 1 - L_ / (lags + 1)
        G = (X[L_:] * e[L_:, None]).T @ (X[:-L_] * e[:-L_, None]) / n
        S += w * (G + G.T)
    V = n * XtXi @ S @ XtXi
    se = np.sqrt(np.diag(V))
    return b, se


def tilt_pnl(p, act, fc):
    rows, series = [], {}
    nxt = p.shift(-1)  # target-month raw returns aligned to decision row
    ctrl = pd.DataFrame({"mkt_rf": nxt.r_mkt - nxt.rf, "tech_mkt": nxt.r_bus - nxt.r_mkt,
                         "umd": nxt.r_umd, "d10y": nxt.d10y, "smb": nxt.r_smb})
    for wn in WEIGHTINGS:
        f = fc[("y_proxy_h1", wn, "proxy_rows")]
        for basis in ("proxy", "actual"):
            if basis == "proxy":
                rel = (nxt.r_bus - nxt.r_mkt).reindex(f.index)
            else:
                rel = act["r_qqq"] - act["r_spy"]
            for k in MODELS:
                s = np.sign(f[k]).reindex(rel.index)
                pnl = (0.25 * s * rel).dropna()
                series[(wn, basis, k)] = pnl
                x = pnl.values
                lo, hi = E.block_boot_mean(x)
                c = ctrl.reindex(pnl.index).dropna()
                pc = pnl.reindex(c.index).values
                b, se = ols_nw(pc, c.values)
                rows.append(dict(weighting=wn, basis=basis, model=k, n=len(x),
                                 mean_m=x.mean(), ann=x.mean() * 12, nw_t=x.mean() / E.nw_se(x, 12),
                                 boot_lo=lo, boot_hi=hi, share_qqq=float((s.reindex(pnl.index) > 0).mean()),
                                 ctrl_alpha_m=b[0], ctrl_alpha_t=b[0] / se[0], ctrl_n=len(pc),
                                 beta_tech_mkt=b[2], beta_umd=b[3], beta_d10y=b[4]))
    return pd.DataFrame(rows), series


# ---------------------------------------------------------------- ledgers
def weights_for(clock, f, delay=0):
    """QQQ share at each execution date (all but the liquidation date)."""
    ex = clock.dates[:-1]
    dec = ex.to_period("M") - 1 - delay
    w = tilt(f.reindex(dec))
    w.index = ex
    return w


def const(clock, v):
    return pd.Series(v, index=clock.dates[:-1])


def upside(df, clock):
    r = (df["pre_val_usd"].shift(-1) / df["post_val_usd"]).iloc[:-1] - 1
    spy = (clock.tr["SPY"].shift(-1) / clock.tr["SPY"]).iloc[:-1] - 1
    r, spy = r.reindex(spy.index), spy
    up = spy > 0
    return float(r[up].mean() / spy[up].mean()), float(r[~up].mean() / spy[~up].mean())


def run_ledgers(clock, fc):
    f = fc[("y_proxy_h1", "EQ", "proxy_rows")]
    cfgs = {"S100": ("NM", const(clock, 0.0)), "Q100": ("NM", const(clock, 1.0)),
            "NM50": ("NM", const(clock, 0.5)), "RB50": ("RB", const(clock, 0.5))}
    for k in MODELS:
        for mode in ("NM", "RB"):
            cfgs[f"{k}_{mode}"] = (mode, weights_for(clock, f[k], 0))
    for k in MODELS:
        for mode in ("NM", "RB"):
            avg = cfgs[f"{k}_{mode}"][1].mean()
            cfgs[f"static_{k}_{mode}"] = (mode, const(clock, avg))
    scen = {"base": L.Costs(), "gross": L.NO_COST,
            "cost_no_tax": L.Costs(cgt=0.0, div_wht=0.0),
            "tax_terminal": L.Costs(tax_in_account=False),
            "cost_x2": L.Costs(trade=0.0016, fx=0.0020)}
    fund = {"lump": (1e8, 0.0), "dca": (0.0, 1e6)}
    rows, logs = [], {}
    for name, (mode, w) in cfgs.items():
        for fn, (ini, con) in fund.items():
            for sn, c in scen.items():
                s, df = L.run(clock, w, con, ini, mode, c)
                s.update(config=name, mode=mode, funding=fn, scenario=sn)
                s["upside_capture"], s["downside_capture"] = upside(df, clock)
                rows.append(s)
                logs[(name, fn, sn)] = df
            if name.startswith("M"):  # one-month execution delay
                k = name.split("_")[0]
                s, df = L.run(clock, weights_for(clock, f[k], 1), con, ini, mode, L.Costs())
                s.update(config=name, mode=mode, funding=fn, scenario="delay_1m")
                s["upside_capture"], s["downside_capture"] = upside(df, clock)
                rows.append(s)
                assert k in MODELS
    t = pd.DataFrame(rows)
    return t, logs, cfgs


def decompose(t):
    """Relative final KRW wealth of each signal policy against the 50/50 control of
    the same mode, split exactly into exposure, timing, cost and tax."""
    v = t.set_index(["config", "funding", "scenario"])["final_krw"]
    rows = []
    for k in MODELS:
        for mode in ("NM", "RB"):
            base, sig, st = f"{mode}50", f"{k}_{mode}", f"static_{k}_{mode}"
            for fn in ("lump", "dca"):
                g = lambda c, s: v[(c, fn, s)]  # noqa: E731
                exposure = g(st, "gross") - g(base, "gross")
                timing = g(sig, "gross") - g(st, "gross")
                cost = (g(sig, "cost_no_tax") - g(sig, "gross")) - (g(base, "cost_no_tax") - g(base, "gross"))
                tax = (g(sig, "base") - g(sig, "cost_no_tax")) - (g(base, "base") - g(base, "cost_no_tax"))
                total = g(sig, "base") - g(base, "base")
                rows.append(dict(model=k, mode=mode, funding=fn, total=total, exposure=exposure,
                                 timing=timing, cost=cost, tax=tax,
                                 check=total - (exposure + timing + cost + tax)))
    return pd.DataFrame(rows)


def money_months(clock, logs, cfgs, f, act):
    """Largest monthly money contributions of the tilt (gross, lump sum, RB)."""
    rows = []
    rq = (clock.tr["QQQ"].shift(-1) / clock.tr["QQQ"] - 1)
    rs = (clock.tr["SPY"].shift(-1) / clock.tr["SPY"] - 1)
    fx1 = clock.fx.shift(-1)
    for k in ("M0", "M1", "M2", "M3", "M4"):
        df = logs[(f"{k}_RB", "lump", "gross")]
        w = cfgs[f"{k}_RB"][1]
        contrib = (df["post_val_usd"].iloc[:-1] * (w - 0.5) * (rq - rs).reindex(w.index)
                   * fx1.reindex(w.index))
        for d, v in pd.concat([contrib.nlargest(5), contrib.nsmallest(5)]).items():
            dec = d.to_period("M") - 1
            rows.append(dict(model=k, exec_date=str(d.date()), decision=str(dec), w_qqq=w[d],
                             forecast=f.loc[dec, k], qqq_minus_spy=float(rq[d] - rs[d]), krw=v))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- descriptive
def holding_distribution(p, act_sched):
    rows = []
    series = {"tech_minus_mkt_proxy": (np.log1p(p.r_bus) - np.log1p(p.r_mkt)).loc["2000-01":"2026-10"],
              "mom_minus_mkt_proxy": (np.log1p(p.r_hi) - np.log1p(p.r_mkt)).loc["2000-01":"2026-10"],
              "mkt_proxy": np.log1p(p.r_mkt).loc["2000-01":"2026-10"],
              "qqq_minus_spy_actual": act_sched}
    for name, s in series.items():
        s = s.dropna()
        for h in (3, 6, 12, 24, 36, 48, 60):
            r = s.rolling(h).sum().dropna()
            if not len(r):
                continue
            q = np.quantile(r, [0.05, 0.25, 0.5, 0.75, 0.95])
            rows.append(dict(series=name, horizon=h, start_months=len(r), nonoverlapping=len(s) // h,
                             share_positive=float((r > 0).mean()), p05=q[0], p25=q[1], p50=q[2],
                             p75=q[3], p95=q[4], min=r.min(), max=r.max()))
    return pd.DataFrame(rows)


def static_proxy(p):
    """Descriptive, added after results (LOCK change 6): gross USD monthly-rebalanced
    mixes of the BusEq proxy and the market over long windows. Not a test."""
    rows = []
    wins = {"2000-01..2026-10": ("2000-01", "2026-10"), "2000-01..2010-12": ("2000-01", "2010-12"),
            "2011-02..2026-08": ("2011-02", "2026-08"), "1990-01..1999-12": ("1990-01", "1999-12")}
    for name, (a, b) in wins.items():
        s = p.loc[a:b]
        for w in (0.0, 0.25, 0.5, 0.75, 1.0):
            r = w * s.r_bus + (1 - w) * s.r_mkt
            idx = (1 + r).cumprod()
            yrs = len(r) / 12
            rows.append(dict(window=name, w_tech=w, months=len(r), cagr=idx.iloc[-1] ** (1 / yrs) - 1,
                             vol=r.std() * np.sqrt(12), mdd=(idx / idx.cummax() - 1).min(),
                             worst12=(idx / idx.shift(12) - 1).min()))
    return pd.DataFrame(rows)


def easing_table(p, fc):
    f = fc[("y_proxy_h1", "EQ", "proxy_rows")]
    rows = []
    for name, d in EASINGS.items():
        t = pd.Period(d, "M") - 1  # month-end before the first cut
        r = dict(episode=name, first_cut=d, state_month=str(t))
        for c in ["g_emp", "infl", "tbill", "term", "baa", "dbaa", "vix", "dd", "rel12",
                  "a_infl", "a_pol", "a_grow"]:
            r[c] = p.loc[t, c]
        for k in ("M0", "M1", "M2", "M4"):
            r[f"f_{k}"] = f[k].get(t, np.nan)
        for h in (6, 12, 24):
            seg = p.loc[t + 1:t + h]
            if len(seg) == h:
                r[f"mkt_{h}m"] = np.prod(1 + seg.r_mkt) - 1
                r[f"tech_minus_mkt_{h}m"] = np.exp((np.log1p(seg.r_bus) - np.log1p(seg.r_mkt)).sum()) - 1
                r[f"mom_minus_mkt_{h}m"] = np.exp((np.log1p(seg.r_hi) - np.log1p(seg.r_mkt)).sum()) - 1
        rows.append(r)
    return pd.DataFrame(rows)


def confusion(p, fc):
    f = fc[("y_proxy_h1", "EQ", "proxy_rows")]
    y = p["y_proxy_h1"].reindex(f.index)
    rows, ext = [], []
    for k in MODELS:
        ok = y.notna() & f[k].notna()
        s, r = np.sign(f[k][ok]), np.sign(y[ok])
        rows.append(dict(model=k, sig_qqq_real_up=int(((s > 0) & (r > 0)).sum()),
                         sig_qqq_real_down=int(((s > 0) & (r < 0)).sum()),
                         sig_spy_real_up=int(((s < 0) & (r > 0)).sum()),
                         sig_spy_real_down=int(((s < 0) & (r < 0)).sum())))
        for side in (1, -1):
            m = ok & (np.sign(f[k]) == side) & (np.sign(y) == -side)
            worst = (y[m] * side).nsmallest(3)
            for t, v in worst.items():
                ext.append(dict(model=k, signal="QQQ" if side > 0 else "SPY", decision=str(t),
                                forecast=f.loc[t, k], realised=y[t], loss_vs_signal=v))
    return pd.DataFrame(rows), pd.DataFrame(ext)


def revision_check(raw, p, data):
    """How far is current-vintage history from what was published? Employment
    3-month growth: first-release (RTDSM vintage t) versus latest vintage."""
    emp = data["employ"]
    latest = emp[emp.columns.max()].dropna()
    x = np.log(latest)
    g_latest = 4 * (x - x.shift(3))
    g_latest.index = pd.PeriodIndex([pd.Period(str(i).replace(":", "-"), "M") for i in g_latest.index])
    # vintage t reports data through t-1
    rt = p["g_emp"].loc["1990-01":"2026-11"]
    lat = g_latest.reindex(rt.index - 1)
    lat.index = rt.index
    d = pd.DataFrame({"realtime": rt, "latest": lat}).dropna()
    flips = float((np.sign(d.realtime) != np.sign(d.latest)).mean())
    return dict(n=len(d), corr=float(d.corr().iloc[0, 1]), sd_diff=float((d.realtime - d.latest).std()),
                sign_flip_share=flips, first=str(d.index[0]), last=str(d.index[-1]))


# ---------------------------------------------------------------- inventory
FREDMD_GROUP = {
    "output_income": "RPI W875RX1 INDPRO IPFPNSS IPFINAL IPCONGD IPDCONGD IPNCONGD IPBUSEQ IPMAT IPDMAT IPNMAT IPMANSICS IPB51222S IPFUELS CUMFNS",
    "labor": "HWI HWIURATIO CLF16OV CE16OV UNRATE UEMPMEAN UEMPLT5 UEMP5TO14 UEMP15OV UEMP15T26 UEMP27OV CLAIMSx PAYEMS USGOOD CES1021000001 USCONS MANEMP DMANEMP NDMANEMP SRVPRD USTPU USWTRADE USTRADE USFIRE USGOVT CES0600000007 AWOTMAN AWHMAN CES0600000008 CES2000000008 CES3000000008",
    "housing": "HOUST HOUSTNE HOUSTMW HOUSTS HOUSTW PERMIT PERMITNE PERMITMW PERMITS PERMITW",
    "consumption_orders": "DPCERA3M086SBEA CMRMTSPLx RETAILx ACOGNO AMDMNOx ANDENOx AMDMUOx BUSINVx ISRATIOx UMCSENTx",
    "money_credit": "M1SL M2SL M2REAL BOGMBASE TOTRESNS NONBORRES BUSLOANS REALLN NONREVSL CONSPI DTCOLNVHFNM DTCTHFNM INVEST",
    "rates_fx": "FEDFUNDS CP3Mx TB3MS TB6MS GS1 GS5 GS10 AAA BAA COMPAPFFx TB3SMFFM TB6SMFFM T1YFFM T5YFFM T10YFFM AAAFFM BAAFFM TWEXAFEGSMTHx EXSZUSx EXJPUSx EXUSUKx EXCAUSx",
    "prices": "WPSFD49207 WPSFD49502 WPSID61 WPSID62 OILPRICEx PPICMM CPIAUCSL CPIAPPSL CPITRNSL CPIMEDSL CUSR0000SAC CUSR0000SAD CUSR0000SAS CPIULFSL CUSR0000SA0L2 CUSR0000SA0L5 PCEPI DDURRG3M086SBEA DNDGRG3M086SBEA DSERRG3M086SBEA",
    "stock_market": "S&P 500 S&P div yield S&P PE ratio VIXCLSx",
}
DOMAIN_OF_GROUP = {"output_income": "growth", "labor": "employment", "housing": "growth",
                   "consumption_orders": "growth", "money_credit": "repo_liquidity_credit",
                   "rates_fx": "policy_rates_curve_fx", "prices": "prices_wages",
                   "stock_market": "earnings_valuation_volatility"}
MARKET_PRICE = set("FEDFUNDS CP3Mx TB3MS TB6MS GS1 GS5 GS10 AAA BAA COMPAPFFx TB3SMFFM TB6SMFFM T1YFFM "
                   "T5YFFM T10YFFM AAAFFM BAAFFM TWEXAFEGSMTHx EXSZUSx EXJPUSx EXUSUKx EXCAUSx OILPRICEx "
                   "VIXCLSx".split())
USED = {"PAYEMS": "M2 g_emp/dg_emp (RTDSM vintage, not FRED-MD)", "CPIAUCSL": "M2 infl via CPIAUCNS (unrevised NSA)",
        "TB3MS": "M2 tbill via daily DTB3", "GS10": "M2 term/baa via daily DGS10",
        "BAA": "M2 baa (LOCK change 4)", "VIXCLSx": "M2 vix via daily VIXCLS"}


def inventory(raw, data):
    rows = []
    cur = pd.read_csv(Path(raw) / "fredmd" / "current.csv")
    tcode = cur.iloc[0, 1:]
    lookup = {}
    for g, s in FREDMD_GROUP.items():
        for c in (s.replace("S&P 500", "S&P_500").replace("S&P div yield", "S&P_div_yield")
                  .replace("S&P PE ratio", "S&P_PE_ratio").split()):
            lookup[c.replace("_", " ")] = g
    for c in cur.columns[1:]:
        g = lookup.get(c, "unclassified")
        mp = c in MARKET_PRICE
        rows.append(dict(indicator=c, source="FRED-MD current vintage", group=g,
                         domain=DOMAIN_OF_GROUP.get(g, "other"), transform_code=tcode[c],
                         first_release="monthly, ~1-2 month lag (series-specific)",
                         vintage="current vintage only downloaded; archive start not verified in this run",
                         usable_rule="as-published only via ALFRED, RTDSM or a FRED-MD vintage archive",
                         grade="A" if mp else "B",
                         used=USED.get(c, "no: revised history, B grade, or outside the locked model")))
    emv = data["emv"]
    for c in emv.columns:
        rows.append(dict(indicator=c, source="Baker-Bloom-Davis-Kost EMV (current file)",
                         group="news_attention", domain="news_attention", transform_code="share of overall",
                         first_release="monthly, published with lag", vintage="single current file",
                         usable_rule="lag one month; B (later reconstruction)", grade="B",
                         used=("M3/M4" if c in ("Macro – Inflation EMV Indicator", "Monetary Policy EMV Tracker",
                                                "Macro – Broad Quantity Indicators EMV Tracker",
                                                "Macro – Labor Markets EMV Tracker", "Overall EMV Tracker")
                               else ("description only" if c == "Trade Policy EMV Tracker" else "no"))))
    extra = [
        ("EMPLOY (RTDSM vintages)", "Philadelphia Fed RTDSM", "employment", "monthly vintages", "A", "M2"),
        ("IPT (RTDSM vintages)", "Philadelphia Fed RTDSM", "growth", "monthly vintages", "A", "no: kept out of locked M2"),
        ("NCPROFATW (RTDSM vintages)", "Philadelphia Fed RTDSM", "earnings_valuation_volatility",
         "monthly vintages of quarterly data", "A", "M2 profit_yoy (level only, no consensus)"),
        ("DTB3", "FRED", "policy_rates_curve_fx", "unrevised daily", "A", "M2"),
        ("DGS2", "FRED", "policy_rates_curve_fx", "unrevised daily", "A", "M2"),
        ("DGS10", "FRED", "policy_rates_curve_fx", "unrevised daily", "A", "M2"),
        ("DFII10", "FRED", "policy_rates_curve_fx", "unrevised daily from 2003", "A", "no: starts 2003"),
        ("VIXCLS", "FRED", "earnings_valuation_volatility", "unrevised daily", "A", "M2"),
        ("CPIAUCNS", "FRED/BLS", "prices_wages", "NSA, not revised", "A", "M2"),
        ("Moody's BAA monthly", "FRED (repo cache)", "credit_banks", "unrevised", "A", "M2"),
        ("DBAA daily", "FRED", "credit_banks", "unrevised daily", "A", "no: refused by FRED in this run"),
        ("ICE BofA HY OAS", "FRED", "credit_banks", "licensed history; 2023+ only in repo", "A", "no: short history"),
        ("Excess bond premium (Gilchrist-Zakrajsek)", "FRB", "credit_banks", "revised (re-estimated)", "B",
         "no: re-estimated history"),
        ("Near-term forward spread (Engstrom-Sharpe)", "FRED/derived", "policy_rates_curve_fx", "daily", "A",
         "no: tested in #428, not re-optimised"),
        ("SOFR-IORB, repo rates", "FRED", "repo_liquidity_credit", "2018+", "A", "no: short history"),
        ("Broad dollar index", "FRED", "policy_rates_curve_fx", "2006+ (H.10 broad)", "A", "no: tested in #428"),
        ("WTI spot", "FRED", "commodities_supply", "daily", "A", "no: outside locked model"),
        ("GSCPI supply chain pressure", "NY Fed", "commodities_supply", "re-estimated", "B", "no"),
        ("BEA corporate profits (current vintage)", "BEA", "earnings_valuation_volatility", "revised", "B",
         "no: RTDSM vintages used instead"),
        ("I/B/E/S consensus, revisions, surprises", "LSEG (paid)", "earnings_valuation_volatility",
         "point-in-time with license", "A", "no: paid, not purchased"),
        ("CPI/NFP/FOMC consensus surprises", "Bloomberg/MMS (paid)", "prices_wages", "survey medians",
         "A", "no: paid, not purchased"),
        ("SPF median forecasts", "Philadelphia Fed", "growth", "quarterly, as published", "A",
         "no: quarterly, outside locked model"),
        ("S&P 500 breadth / concentration", "constituent data (paid or survivorship-biased)",
         "earnings_valuation_volatility", "requires PIT constituents", "C", "no: no PIT constituents"),
        ("French daily market (CRSP)", "Kenneth French", "earnings_valuation_volatility",
         "later distribution", "B", "M1 dd/rv"),
        ("French 12 industries BusEq", "Kenneth French", "earnings_valuation_volatility",
         "later distribution", "B", "M1 rel12/rel1, target proxy"),
        ("French 10 prior-return deciles", "Kenneth French", "earnings_valuation_volatility",
         "later distribution", "B", "momentum target"),
        ("NBER recession dates", "NBER", "growth", "announced months later", "C", "never in prediction"),
    ]
    for name, src, dom, vint, gr, used in extra:
        rows.append(dict(indicator=name, source=src, group="core", domain=dom, transform_code="",
                         first_release="", vintage=vint, usable_rule="", grade=gr, used=used))
    return pd.DataFrame(rows)


def coverage(p):
    rows = []
    cols = sorted(set(sum(P.MODELS.values(), [])) | {"rel12_mom", "rel1_mom", "rv_rel"})
    for c in cols:
        s = p.loc["1990-01":"2026-11", c]
        nn = s.dropna()
        rows.append(dict(feature=c, grade=P.GRADE.get(c, "B-price"), first=str(nn.index[0]),
                         last=str(nn.index[-1]), missing_1990_2026_11=int(s.isna().sum()),
                         missing_2000_2026_10=int(p.loc["1999-12":"2026-10", c].isna().sum())))
    return pd.DataFrame(rows)


def latest_case(p, fc):
    rows = []
    for t in ("2026-10", "2026-11"):
        t = pd.Period(t, "M")
        r = dict(decision=str(t))
        for c in P.MODELS["M4"]:
            r[c] = p.loc[t, c] if t in p.index else np.nan
        for (tgt, wn, var), f in fc.items():
            if var == "proxy_rows" and tgt in ("y_proxy_h1", "y_proxy_h12", "y_down_h12") and t in f.index:
                for k in MODELS:
                    r[f"{tgt}_{wn}_{k}"] = f.loc[t, k]
        rows.append(r)
    return pd.DataFrame(rows)


def era432(p):
    try:
        txt = subprocess.run(["git", "show", "pr/432:research/us_431_history_v1/result/eras.csv"],
                             cwd=HERE, capture_output=True, text=True, check=True).stdout
    except Exception as e:  # noqa: BLE001
        return pd.DataFrame([{"status": f"unavailable: {e}"}])
    from io import StringIO
    e = pd.read_csv(StringIO(txt))
    keep = {("cap0", "eligible"), ("cap1", "cap0"), ("score1", "cap1"), ("score1", "limit1")}
    e = e[e.scope.eq("history") & e.n.gt(0)]
    e = e[[(a, b) in keep for a, b in zip(e.left, e.right)]].copy()
    rows = []
    for _, r in e.iterrows():
        a, b = pd.Period(r.start_month, "M"), pd.Period(r.end_month, "M")
        s = p.loc[a:b]
        rows.append(dict(book=r.book, pair=f"{r.left}-{r.right}", era=r.era, months=int(r.n),
                         net_log_pa_432=r.net_log_pa,
                         tech_minus_mkt_log_pa=float((np.log1p(s.r_bus) - np.log1p(s.r_mkt)).mean() * 12),
                         mom_minus_mkt_log_pa=float((np.log1p(s.r_hi) - np.log1p(s.r_mkt)).mean() * 12),
                         mean_vix=float(s.vix.mean()), mean_dbaa=float(s.dbaa.mean()),
                         mean_a_infl=float(s.a_infl0.mean()), mean_a_pol=float(s.a_pol0.mean())))
    return pd.DataFrame(rows)


def market_daily(data):
    d = data["ff_d"]
    fr = (d["Mkt-RF"] + d["RF"]).dropna()
    spy = data["etf"]["totalReturnClose"]["SPY"].dropna().pct_change().dropna()
    s = pd.concat([fr[fr.index <= "2010-12-31"], spy, fr[fr.index > spy.index[-1]]])
    return s[~s.index.duplicated()].sort_index()


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raw")
    ap.add_argument("--out", default=str(HERE / "results"))
    a = ap.parse_args()
    out = Path(a.out)
    tab = out / "tables"
    tab.mkdir(parents=True, exist_ok=True)
    data = io_raw.load_all(a.raw)
    p = P.build(data)
    etf = data["etf"]
    act = P.actual_targets(etf)
    act_feat = P.actual_features(etf)
    clock = L.build_clock(etf, data["spy_nav"])

    coverage(p).to_csv(tab / "coverage.csv", index=False)
    fc = run_forecasts(p, act_feat)
    allf = []
    for (tgt, wn, var), f in fc.items():
        g = f.copy()
        g.insert(0, "decision", g.index.astype(str))
        g.insert(1, "target", tgt)
        g.insert(2, "weighting", wn)
        g.insert(3, "variant", var)
        g["realised"] = (p[tgt].reindex(f.index).values if tgt in p else np.nan)
        allf.append(g)
    pd.concat(allf).to_csv(tab / "forecasts.csv", index=False)

    tests = run_tests(p, act, fc)
    tests.to_csv(tab / "tests.csv", index=False)
    sub = run_subperiods(p, act, fc)
    sub.to_csv(tab / "subperiods.csv", index=False)
    pnl, pnl_series = tilt_pnl(p, act, fc)
    pnl.to_csv(tab / "tilt_pnl.csv", index=False)

    led, logs, cfgs = run_ledgers(clock, fc)
    led.to_csv(tab / "ledgers.csv", index=False)
    dec = decompose(led)
    dec.to_csv(tab / "decomposition.csv", index=False)
    mm = money_months(clock, logs, cfgs, fc[("y_proxy_h1", "EQ", "proxy_rows")], act)
    mm.to_csv(tab / "money_months.csv", index=False)

    D.comovement(p).loc["1990-01":].to_csv(tab / "comovement.csv")
    D.sensitivities(p.loc["1990-01":"2026-10"]).to_csv(tab / "sensitivities.csv", index=False)
    D.era_table(p, fc[("y_proxy_h1", "EQ", "proxy_rows")], act).to_csv(tab / "eras.csv", index=False)
    md = market_daily(data)
    ev = pd.concat([D.drawdown_events(md, p, ref="hi252"), D.drawdown_events(md, p, ref="ath")])
    ev = ev[ev.event_month >= "1990-01"]
    ev.to_csv(tab / "drawdown_events.csv", index=False)
    easing_table(p, fc).to_csv(tab / "easings.csv", index=False)
    static_proxy(p).to_csv(tab / "static_proxy.csv", index=False)
    conf, ext = confusion(p, fc)
    conf.to_csv(tab / "confusion.csv", index=False)
    ext.to_csv(tab / "opposite_outcomes.csv", index=False)
    sched = P.etf_schedule(etf)
    act_log = np.log(sched.QQQ / sched.QQQ.shift(1)) - np.log(sched.SPY / sched.SPY.shift(1))
    holding_distribution(p, act_log).to_csv(tab / "holding_distribution.csv", index=False)
    era432(p).to_csv(tab / "eras_432_construction.csv", index=False)
    inv = inventory(a.raw, data)
    inv.to_csv(tab / "inventory.csv", index=False)
    latest_case(p, fc).to_csv(tab / "latest_case.csv", index=False)
    rev = revision_check(a.raw, p, data)

    raw = Path(a.raw)
    files = sorted(x for x in raw.rglob("*") if x.is_file() and x.suffix in (".zip", ".xlsx", ".csv"))
    meta = {
        "lock_sha256": sha(HERE / "LOCK-ko.md"),
        "credit_basis": data.get("_credit_basis"),
        "python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__,
        "seed": E.SEED, "bootstrap": E.BOOT, "block": E.BLOCK,
        "sources": {str(x.relative_to(raw)): sha(x) for x in files},
        "etf_file_sha256": sha(io_raw.ETF_FILE),
        "employment_revision_check": rev,
        "inventory_rows": int(len(inv)),
        "alpha_choice": {f"{t}|{w}|{v}": {k: float(fc[(t, w, v)][f"alpha_{k}"].mean())
                                           for k in ("M1", "M2", "M3", "M4")}
                         for (t, w, v) in fc},
        "alpha_at_grid_max_share": {f"{t}|{w}|{v}": {k: float((fc[(t, w, v)][f"alpha_{k}"] == max(M.ALPHAS)).mean())
                                                     for k in ("M1", "M2", "M3", "M4")}
                                    for (t, w, v) in fc},
    }
    (out / "results.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False, default=float))
    print("done", out)


if __name__ == "__main__":
    main()
