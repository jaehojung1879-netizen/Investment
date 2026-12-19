"""One integrated run of us-conditional-opportunity-v1.

Usage: python3 run.py <raw_dir> [--out results]
"""
import argparse
import hashlib
import json
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import atlas as AT
import clocks as CK
import h1 as H1
import h2 as H2
import h3 as H3
import io_data as D
import ledger as LG
import states as S
import stats as ST

HERE = Path(__file__).resolve().parent
CRISES = {"2000_02": ("2000-03", "2002-10"), "2008_09": ("2007-10", "2009-06"),
          "2020": ("2020-02", "2020-12"), "2022": ("2022-01", "2022-12")}
DEC_FIRST, DEC_LAST = pd.Period("2000-01", "M"), pd.Period("2026-10", "M")


def in_crisis(months):
    m = pd.PeriodIndex(months)
    out = {}
    for k, (a, b) in CRISES.items():
        out[k] = (m >= pd.Period(a, "M")) & (m <= pd.Period(b, "M"))
    return out


def hashes(raw):
    raw = Path(raw)
    return {str(p.relative_to(raw)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(raw.rglob("*")) if p.is_file()}


# ---------------------------------------------------------------- H1
def run_h1(d, tab):
    I_d = H1.market_daily(d["ff_d"])
    ep = H1.episodes(I_d)
    cf = H1.credit_flag(d["baa"], d["gs10"])
    rf = H1.payroll_flag(d["employ"])
    ev = H1.classify(ep, cf, rf, d["gs10"])
    ev = H1.forward(ev, d["ff"], I_d)
    primary_start = ev.loc[ev.realtime, "trigger"].min()
    t = H1.tests(ev, primary_start)
    # crisis-excluded signs for the two primaries
    for k, (a, b) in CRISES.items():
        s = ev[(ev.trigger >= primary_start)
               & ~((ev.trigger >= pd.Period(a, "M")) & (ev.trigger <= pd.Period(b, "M")))]
        t.loc[t.test == "H1a_N_minus_M_fx12", f"ex_{k}"] = (
            s[s.M == 0].fx12.mean() - s[s.M == 1].fx12.mean())
        t.loc[t.test == "H1b_M_minus_N_fx60", f"ex_{k}"] = (
            s[s.M == 1].fx60.mean() - s[s.M == 0].fx60.mean())
    out = ev.copy()
    for c in ("trigger", "end"):
        out[c] = out[c].astype(str)
    out.to_csv(tab / "h1_episodes.csv", index=False)
    # class summary
    rows = []
    for (samp, cond) in (("primary", ev.trigger >= primary_start), ("all_1926", ev.trigger >= ev.trigger.min())):
        for cl, g in ev[cond].groupby("cls"):
            rows.append(dict(sample=samp, cls=cl, n=len(g), depth=g.depth.mean(),
                             **{f"fx{h}": g[f"fx{h}"].mean() for h in H1.HORIZONS},
                             further_mdd12=g.further_mdd12.mean()))
        for m, g in ev[cond].groupby("M"):
            rows.append(dict(sample=samp, cls="M" if m == 1 else "N", n=len(g), depth=g.depth.mean(),
                             **{f"fx{h}": g[f"fx{h}"].mean() for h in H1.HORIZONS},
                             further_mdd12=g.further_mdd12.mean()))
    pd.DataFrame(rows).to_csv(tab / "h1_class_summary.csv", index=False)
    # policies
    months = pd.period_range(d["ff"].index[0] + 12, d["ff"].index[-2], freq="M")
    W = {m: H1.policy_weights(I_d, ev, months, m) for m in ("B0", "P1", "P1price", "SMA")}
    pstart = pd.Period(primary_start, "M")
    prow, series = [], {}
    for cost in (0.0, 0.001):
        R = {k: H1.policy_returns(w, d["ff"], cost)[0] for k, w in W.items()}
        wp = H1.policy_returns(W["P1"], d["ff"])[1]
        for samp, a in (("primary", pstart + 1), ("long_1928", R["B0"].index[0])):
            sel = {k: v[v.index >= a] for k, v in R.items()}
            wbar = float(wp[wp.index >= a].mean())
            mk = (d["ff"]["Mkt-RF"] + d["ff"]["RF"]).reindex(sel["B0"].index)
            rfm = d["ff"]["RF"].reindex(sel["B0"].index)
            sel["STATIC_E"] = wbar * mk + (1 - wbar) * rfm
            vol_p1 = sel["P1"].std()
            wv = vol_p1 / mk.std()
            sel["STATIC_V"] = wv * mk + (1 - wv) * rfm
            for k, r in sel.items():
                prow.append(dict(sample=samp, cost=cost, policy=k, w_mean=wbar if k == "STATIC_E" else
                                 (wv if k == "STATIC_V" else np.nan), **ST.perf(r.values)))
            dd = (sel["P1"] - sel["P1price"]).values
            tt = ST.mean_test(dd)
            share = np.max(dd) / dd.sum() if dd.sum() > 0 else np.nan
            prow.append(dict(sample=samp, cost=cost, policy="DIFF_P1_minus_P1price",
                             mean_pm=tt["mean"], t=tt["t"], p_one=tt["p_one"],
                             top_month_share=share,
                             **{f"ex_{k}": float(dd[~m].mean()) for k, m in in_crisis(sel["P1"].index).items()}))
            ds = (sel["P1"] - sel["STATIC_E"]).values
            ts = ST.mean_test(ds)
            prow.append(dict(sample=samp, cost=cost, policy="DIFF_P1_minus_STATIC_E",
                             mean_pm=ts["mean"], t=ts["t"], p_one=ts["p_one"]))
            if samp == "primary" and cost == 0.0:
                series = sel
    sr = pd.DataFrame(series)
    sr.index = sr.index.astype(str)
    sr.to_csv(tab / "h1_policy_returns.csv", index_label="month")
    # delay: weights one month later
    Wd = {k: v.shift(1).fillna(1.0) for k, v in W.items()}
    Rd = {k: H1.policy_returns(w, d["ff"])[0] for k, w in Wd.items()}
    dd = (Rd["P1"] - Rd["P1price"])[lambda x: x.index >= pstart + 1].values
    tt = ST.mean_test(dd)
    prow.append(dict(sample="primary_delay1", cost=0.0, policy="DIFF_P1_minus_P1price",
                     mean_pm=tt["mean"], t=tt["t"], p_one=tt["p_one"]))
    pol = pd.DataFrame(prow)
    pol.to_csv(tab / "h1_policies.csv", index=False)
    wt = pd.DataFrame({k: v for k, v in W.items()})
    wt.index = wt.index.astype(str)
    wt.to_csv(tab / "h1_policy_weights.csv", index_label="decision")
    return dict(ev=ev, tests=t, policies=pol, weights=W, primary_start=str(primary_start),
                I_d=I_d, cflag=cf)


# ---------------------------------------------------------------- H2
def run_h2(d, store, store_rev, tab):
    ind = d["ind30"]
    mkt = d["ff"]["Mkt-RF"] + d["ff"]["RF"]
    names = np.array(ind.columns)
    decisions = pd.period_range(DEC_FIRST, ind.index[-2], freq="M")
    rows = []
    fcs = {}
    for label, st in (("realtime", store), ("revised", store_rev)):
        for t in decisions:
            F, filt = st[t]
            r = H2.forecast_one(t, F, filt, ind, mkt)
            fcs[(label, t)] = r
            if label == "realtime":
                y = (ind.loc[t + 1] - mkt.loc[t + 1]).values
                for i, n in enumerate(names):
                    rows.append(dict(decision=str(t), industry=n, M1=r["M1"][i], M2=r["M2"][i],
                                     M3=r["M3"][i], realised_rel=y[i], alpha=r["alpha"]))
    pd.DataFrame(rows).to_csv(tab / "h2_forecasts.csv", index=False)

    def evaluate(label, lag=0, drop=None):
        out = []
        prev = {}
        for t in decisions:
            src = t - lag
            if (label, src) not in fcs:
                continue
            r = fcs[(label, src)]
            rn = ind.loc[t + 1].values.astype(float)
            yrel = rn - mkt.loc[t + 1]
            row = dict(decision=t, EW30=float(np.mean(rn)), MKT=float(mkt.loc[t + 1]))
            for m in ("M1", "M2", "M3"):
                fc = np.array(r[m], float)
                if drop is not None:
                    fc = np.where(names == drop, -np.inf, fc)
                ret, idx = H2.topk_return(fc, rn)
                row[m] = ret
                row[m + "_ic"] = H2.spearman(np.array(r[m], float), yrel)
                sel = set(names[idx])
                row[m + "_turn"] = 1 - len(sel & prev.get(m, set())) / H2.TOPK if m in prev else 1.0
                prev[m] = sel
                row[m + "_sel"] = "|".join(sorted(sel))
                # 12-month hold of the same selection
                if t + 12 <= ind.index[-1]:
                    cum = (1 + ind.loc[t + 1:t + 12]).prod().values - 1
                    row[m + "_h12"] = float(np.mean(cum[idx]))
                    row["EW30_h12"] = float(np.mean(cum))
            out.append(row)
        return pd.DataFrame(out).set_index("decision")

    E = evaluate("realtime")
    Eo = E.copy()
    Eo.index = Eo.index.astype(str)
    Eo.to_csv(tab / "h2_portfolios.csv")
    tests = []

    def add(name, x, lags=12, primary=False, **kw):
        tt = ST.mean_test(x, lags)
        tests.append(dict(test=name, primary=primary, **tt, **kw))

    d21 = (E.M2 - E.M1).values
    ex = {f"ex_{k}": float(d21[~m].mean()) for k, m in in_crisis(E.index + 1).items()}
    contrib = pd.Series(d21, index=E.index)
    add("H2_M2top5_minus_M1top5", d21, primary=True,
        top_month_share=float(contrib.max() / contrib.sum()) if contrib.sum() > 0 else np.nan, **ex)
    add("H2_M3top5_minus_M1top5", (E.M3 - E.M1).values)
    add("H2_M2top5_minus_EW30", (E.M2 - E.EW30).values)
    add("H2_M1top5_minus_EW30", (E.M1 - E.EW30).values)
    add("H2_IC_M2_minus_M1", (E.M2_ic - E.M1_ic).values)
    h12 = E.dropna(subset=["M2_h12"])
    add("H2_h12_M2_minus_M1", (h12.M2_h12 - h12.M1_h12).values, lags=24)
    cost = 0.001 * 2
    add("H2_net_M2_minus_M1", (E.M2 - cost * E.M2_turn - E.M1 + cost * E.M1_turn).values)
    add("H2_net_M2_minus_EW30", (E.M2 - cost * E.M2_turn - E.EW30).values)
    Ed = evaluate("realtime", lag=1)
    add("H2_delay1_M2_minus_M1", (Ed.M2 - Ed.M1).values)
    Er = evaluate("revised")
    add("H2_revised_M2_minus_M1", (Er.M2 - Er.M1).values)
    # top industry dependence: industry contributing most to M2-M1
    contrib_ind = {}
    for t, row in E.iterrows():
        rn = ind.loc[t + 1]
        for n in row.M2_sel.split("|"):
            contrib_ind[n] = contrib_ind.get(n, 0) + rn[n] / H2.TOPK
        for n in row.M1_sel.split("|"):
            contrib_ind[n] = contrib_ind.get(n, 0) - rn[n] / H2.TOPK
    top = max(contrib_ind, key=contrib_ind.get)
    Ex = evaluate("realtime", drop=top)
    add(f"H2_drop_{top}_M2_minus_M1", (Ex.M2 - Ex.M1).values)
    T = pd.DataFrame(tests)
    T.to_csv(tab / "h2_tests.csv", index=False)
    perf = []
    for c in ("M1", "M2", "M3", "EW30", "MKT"):
        perf.append(dict(portfolio=c, **ST.perf(E[c].values),
                         turnover=float(E[c + "_turn"].mean()) if c + "_turn" in E else np.nan,
                         ic_mean=float(E[c + "_ic"].mean()) if c + "_ic" in E else np.nan))
    pd.DataFrame(perf).to_csv(tab / "h2_performance.csv", index=False)
    pd.Series([fcs[("realtime", t)]["alpha"] for t in decisions]).value_counts().to_csv(
        tab / "h2_alpha_choice.csv")
    return dict(E=E, tests=T)


# ---------------------------------------------------------------- H3
def run_h3(d, tab):
    mkt_d = d["ff_d"]["Mkt-RF"] + d["ff_d"]["RF"]
    mkt_m = d["ff"]["Mkt-RF"] + d["ff"]["RF"]
    rf_m = d["ff"]["RF"]
    bear = H3.bear_indicator(mkt_m)
    sats = {"TECH": (d["ind12_d"]["BusEq"], d["ind12"]["BusEq"]),
            "MOM": (d["mom10_d"]["Hi PRIOR"], d["mom10"]["Hi PRIOR"])}
    rows, frames, W = [], {}, {}
    for k, (sd, sm) in sats.items():
        te = H3.tracking_error(sd, mkt_d.reindex(sd.index))
        w = H3.managed_weights(te)
        W[k] = w
        for cost in (0.0, 0.001):
            df = H3.evaluate(w, sm, mkt_m, rf_m, bear, cost)
            df = df[(df.index >= pd.Period("1930-01", "M")) & (df.index <= DEC_LAST)]
            if cost == 0.0:
                frames[k] = df
            samples = {"full": df, "1930_1999": df[df.index <= pd.Period("1999-12", "M")],
                       "2000_2026": df[df.index >= pd.Period("2000-01", "M")]}
            for kk, m in in_crisis(df.index).items():
                samples["ex_" + kk] = df[~m]
            for sname, sdf in samples.items():
                rows.append(dict(satellite=k, cost=cost, sample=sname, **H3.summarise(sdf, k)))
        # delay
        wd = w.shift(1).dropna()
        df = H3.evaluate(wd, sm, mkt_m, rf_m, bear)
        df = df[(df.index >= pd.Period("1930-01", "M")) & (df.index <= DEC_LAST)]
        rows.append(dict(satellite=k, cost=0.0, sample="delay1", **H3.summarise(df, k)))
    T = pd.DataFrame(rows)
    T.to_csv(tab / "h3_results.csv", index=False)
    for k, df in frames.items():
        o = df.copy()
        o.index = o.index.astype(str)
        o.to_csv(tab / f"h3_monthly_{k}.csv", index_label="month")
    return dict(T=T, W=W, frames=frames)


# ---------------------------------------------------------------- atlas
def run_atlas(d, st_tab, cflag, tab, store_rev):
    R, mkt, rf = AT.strategies(d)
    rel = AT.relative(R, mkt, rf)
    gs10 = d["gs10"]
    rate_up = ((gs10 - gs10.shift(12)) > 0).astype(float)
    cfl = pd.to_numeric(cflag["C"], errors="coerce")
    s = st_tab.set_index(pd.PeriodIndex(st_tab.decision, freq="M"))
    flags = pd.DataFrame({
        "growth_up": (s.L_output > 0).astype(float),
        "infl_high": s.infl_hi,
        "credit_stress": cfl.reindex(s.index),
        "rates_rising": rate_up.reindex(s.index),
        "rec_prob_gt_half": (s.rec_prob > 0.5).astype(float),
    })
    A = AT.table(rel, R, mkt, flags, s.index)
    A.insert(0, "sample", "realtime_2000_2026")
    # long descriptive sample on the 2026-11 vintage (revised, grade B)
    F, filt = store_rev["full"]
    L, _ = S.level_direction(F)
    lp = L["prices"]
    months = pd.period_range("1961-01", "1999-12", freq="M")
    Lm = L.shift(1)
    infl = (Lm["prices"] > lp.shift(1).rolling(120, min_periods=60).median()).astype(float)
    p = filt.iloc[:, 0] if filt.shape[1] > 1 else pd.Series(0.0, index=filt.index)
    flags_b = pd.DataFrame({
        "growth_up": (Lm["output"] > 0).astype(float),
        "infl_high": infl,
        "credit_stress": cfl,
        "rates_rising": rate_up,
        "rec_prob_gt_half": (p.shift(1) > 0.5).astype(float),
    }).reindex(months)
    B = AT.table(rel, R, mkt, flags_b, months)
    B.insert(0, "sample", "revised_1961_1999")
    out = AT.add_by(pd.concat([A, B], ignore_index=True))
    out.to_csv(tab / "atlas.csv", index=False)
    fl = flags.copy()
    fl.index = fl.index.astype(str)
    fl.to_csv(tab / "states_flags_realtime.csv", index_label="decision")
    return out


# ---------------------------------------------------------------- ledgers
def run_ledgers(d, h1r, h3r, tab):
    rows = []
    etf = d["etf"]
    nav = pd.read_excel(d["raw"] / "issuer" / "spy_navhist.xlsx", header=None, skiprows=4).iloc[:, :2]
    nav.columns = ["date", "nav"]
    nav["date"] = pd.to_datetime(nav["date"], format="%d-%b-%Y", errors="coerce")
    nav["nav"] = pd.to_numeric(nav["nav"], errors="coerce")
    nav = nav.dropna().set_index("date")["nav"].sort_index()
    ce = CK.etf_clock(etf, nav, d["dtb3"])
    divy = d["sp_divyield"]
    cp = CK.proxy_clock(d["ff_d"], d["ind12_d"], d["mom10_d"], d["krw"], divy)
    w1 = h1r["weights"]
    w3 = h3r["W"]

    def frame(clock, spec):
        """spec: dict asset -> Series by decision month or constant."""
        out = pd.DataFrame(0.0, index=clock.dates[:-1], columns=clock.tr.columns)
        for a, v in spec.items():
            if isinstance(v, pd.Series):
                m = CK.to_exec(v, clock.dates)
                out[a] = pd.Series(m).reindex(out.index)
            else:
                out[a] = v
        return out.ffill().fillna(0.0)

    def p1_spec(eq, cash, key):
        w = w1[key]
        return {eq: w, cash: 1 - w}

    def build(clock, eq, sat, satkey):
        pol = {
            "EQ100": {eq: 1.0},
            "FIX80_20": {eq: 0.8, sat: 0.2},
            "H3_MANAGED": {eq: 1 - w3[satkey], sat: w3[satkey]},
            "P1": p1_spec(eq, "CASH", "P1"),
            "P1price": p1_spec(eq, "CASH", "P1price"),
            "SMA": p1_spec(eq, "CASH", "SMA"),
        }
        if sat == "QQQ":
            pol["SAT100"] = {sat: 1.0}
        frames = {k: frame(clock, v) for k, v in pol.items()}
        wbar3 = frames["H3_MANAGED"][sat].mean()
        frames["H3_STATIC_E"] = frame(clock, {eq: 1 - wbar3, sat: wbar3})
        wbar1 = frames["P1"][eq].mean()
        frames["P1_STATIC_E"] = frame(clock, {eq: wbar1, "CASH": 1 - wbar1})
        return frames

    def p2_policy(clock, ev, kind):
        trig = {pd.Period(r.trigger, "M"): r for r in ev.itertuples()}
        exitm = set()
        wp1 = w1["P1"]
        for t in wp1.index[1:]:
            if wp1.get(t - 1, 1.0) < 1.0 and wp1[t] == 1.0:
                exitm.add(t)
        pending = {"on": False}

        def pol(i, dte, vals, add_usd):
            t = pd.Period(dte, "M") - 1
            tgt = dict(vals)
            tgt["MKT"] += add_usd * 0.8
            tgt["CASH"] += add_usd * 0.2
            deploy = False
            if t in trig:
                if kind == "RES20" or trig[t].M == 0:
                    deploy = True
                else:
                    pending["on"] = True
            if kind == "RES_C" and pending["on"] and t in exitm:
                deploy, pending["on"] = True, False
            if deploy:
                tgt["MKT"] += tgt["CASH"]
                tgt["CASH"] = 0.0
            for a in ("TECH", "MOM"):
                tgt[a] = vals[a]
            return tgt
        return pol

    paths = []

    def _path(lg, cname, pname, mode, inv):
        v = (lg["post_val_usd"] * lg["fx"]).where(lg["final_krw"].isna(), lg["final_krw"])
        out = pd.DataFrame({"clock": cname, "policy": pname, "mode": mode, "investor": inv,
                            "date": lg.index.strftime("%Y-%m-%d"), "value_krw": v.round(0).values,
                            "contrib_krw": lg["contrib_krw"].round(0).values})
        for col in [c for c in lg.columns if c.startswith("w_")]:
            out[col] = lg[col].round(4).values
        return out

    clocks = {"ETF_2011_2026": (ce, "SPY", "QQQ", "TECH"),
              "PROXY_1990_2026_TECH": (cp, "MKT", "TECH", "TECH"),
              "PROXY_1990_2026_MOM": (cp, "MKT", "MOM", "MOM")}
    for cname, (clock, eq, sat, satkey) in clocks.items():
        fr = build(clock, eq, sat, satkey)
        for pname, wf in fr.items():
            for mode in ("RB", "NM"):
                for inv, (ini, con) in {"lump_1e8": (1e8, 0.0), "dca_1e6": (0.0, 1e6)}.items():
                    for tax in ("annual", "terminal"):
                        c = LG.Costs(tax_in_account=(tax == "annual"))
                        sm, lg = LG.run(clock, LG.weights_policy(wf, mode), con, ini, c)
                        rows.append(dict(clock=cname, policy=pname, mode=mode, investor=inv, tax=tax, **sm))
                        if tax == "annual":
                            paths.append(_path(lg, cname, pname, mode, inv))
    for kind in ("DCA", "RES20", "RES_C"):
        for tax in ("annual", "terminal"):
            c = LG.Costs(tax_in_account=(tax == "annual"))
            if kind == "DCA":
                wf = pd.DataFrame({"MKT": 1.0, "TECH": 0.0, "MOM": 0.0, "CASH": 0.0}, index=cp.dates[:-1])
                pol = LG.weights_policy(wf, "NM")
            else:
                pol = p2_policy(cp, h1r["ev"], kind)
            sm, lg = LG.run(cp, pol, 1e6, 0.0, c)
            rows.append(dict(clock="PROXY_1990_2026_TECH", policy="P2_" + kind, mode="custom",
                             investor="dca_1e6", tax=tax, **sm))
            if tax == "annual":
                paths.append(_path(lg, "PROXY_1990_2026_TECH", "P2_" + kind, "custom", "dca_1e6"))
    out = pd.DataFrame(rows)
    out.to_csv(tab / "ledgers.csv", index=False)
    pd.concat(paths, ignore_index=True).to_csv(tab / "ledger_paths_annual_tax.csv.gz", index=False,
                                               compression={"method": "gzip", "mtime": 0})
    return out


# ---------------------------------------------------------------- verdict
def verdict(h1r, h2r, h3r, led, tab):
    prim = []
    t1 = h1r["tests"]
    for name in ("H1a_N_minus_M_fx12", "H1b_M_minus_N_fx60"):
        r = t1[t1.test == name].iloc[0]
        prim.append(dict(hyp=name, stat=r["diff"], p_one=r["p_one"], n_a=r["n_a"], n_b=r["n_b"],
                         crisis_same_sign=all(np.sign(r[f"ex_{k}"]) == np.sign(r["diff"]) for k in CRISES)))
    t2 = h2r["tests"]
    r = t2[t2.test == "H2_M2top5_minus_M1top5"].iloc[0]
    prim.append(dict(hyp="H2", stat=r["mean"], p_one=r["p_one"],
                     crisis_same_sign=all(np.sign(r[f"ex_{k}"]) == np.sign(r["mean"]) for k in CRISES)))
    t3 = h3r["T"]
    for k in ("TECH", "MOM"):
        f = t3[(t3.satellite == k) & (t3.cost == 0.0)]
        r = f[f["sample"] == "full"].iloc[0]
        exs = [f[f["sample"] == "ex_" + kk].iloc[0]["mean_diff_pm"] for kk in CRISES]
        prim.append(dict(hyp=f"H3_{k}", stat=r["mean_diff_pm"], p_one=r["p_one"],
                         crisis_same_sign=all(np.sign(x) == np.sign(r["mean_diff_pm"]) for x in exs)))
    V = pd.DataFrame(prim)
    V["by_q"] = ST.by_adjust(V.p_one.values)

    def led_better(clock, pol, base):
        s = led[(led.clock == clock) & (led["mode"] == "RB") & (led.investor == "lump_1e8")
                & (led.tax == "annual")].set_index("policy")
        return bool(s.loc[pol, "final_krw"] > s.loc[base, "final_krw"])

    ledger_ok = {
        "H1a_N_minus_M_fx12": led_better("ETF_2011_2026", "P1", "P1_STATIC_E")
        and led_better("PROXY_1990_2026_TECH", "P1", "P1_STATIC_E"),
        "H1b_M_minus_N_fx60": led_better("ETF_2011_2026", "P1", "P1_STATIC_E")
        and led_better("PROXY_1990_2026_TECH", "P1", "P1_STATIC_E"),
        "H2": bool(t2[t2.test == "H2_net_M2_minus_EW30"].iloc[0]["mean"] > 0
                   and t2[t2.test == "H2_net_M2_minus_M1"].iloc[0]["mean"] > 0),
        "H3_TECH": led_better("ETF_2011_2026", "H3_MANAGED", "H3_STATIC_E")
        and led_better("PROXY_1990_2026_TECH", "H3_MANAGED", "H3_STATIC_E"),
        "H3_MOM": led_better("PROXY_1990_2026_MOM", "H3_MANAGED", "H3_STATIC_E"),
    }
    V["ledger_ok"] = V.hyp.map(ledger_ok)
    ev = h1r["ev"]
    ps = pd.Period(h1r["primary_start"], "M")
    nM = int(((ev.trigger >= ps) & (ev.M == 1)).sum())
    nN = int(((ev.trigger >= ps) & (ev.M == 0)).sum())

    def judge(r):
        if r.hyp.startswith("H1") and min(nM, nN) < 8:
            return "INCONCLUSIVE"
        ok = (r.p_one < 0.05) and (r.by_q < 0.10) and r.crisis_same_sign and r.ledger_ok
        return "SUPPORTED" if ok else "NOT_SUPPORTED"
    V["verdict"] = V.apply(judge, axis=1)
    V.to_csv(tab / "verdict.csv", index=False)
    return V


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raw")
    ap.add_argument("--out", default=str(HERE / "results"))
    a = ap.parse_args()
    out = Path(a.out)
    tab = out / "tables"
    tab.mkdir(parents=True, exist_ok=True)
    raw = Path(a.raw)
    d = D.load_all(raw)
    d["raw"] = raw
    V = D.fredmd_vintages(raw / "fredmd")
    G = D.fredmd_groups(raw / "fredmd")
    decisions = list(pd.period_range(DEC_FIRST, DEC_LAST, freq="M"))
    st_tab, store = S.realtime_states(V, G, decisions)
    st_tab.to_csv(tab / "states_realtime.csv", index=False)
    # revised (2026-11 vintage) factors and MS fit on the full revised sample
    vlast = max(V)
    Ffull = S.vintage_factors(V[vlast], G, vlast)
    ms = S.ms_select(Ffull["output"].values)
    filt_full = pd.DataFrame(ms["filt"], index=Ffull.index)
    store_rev = {t: (Ffull.loc[:t - 1], filt_full.loc[:t - 1]) for t in decisions}
    store_rev["full"] = (Ffull, filt_full)
    x, _ = D.parse_fredmd(V[vlast])
    d["sp_divyield"] = x["S&P div yield"]
    fo = Ffull.copy()
    fo["rec_prob_revised_filtered"] = filt_full.iloc[:, 0] if ms["k"] > 1 else 0.0
    fo.index = fo.index.astype(str)
    fo.to_csv(tab / "factors_revised_2026_11.csv", index_label="month")
    h1r = run_h1(d, tab)
    h1r["tests"].to_csv(tab / "h1_tests.csv", index=False)
    h2r = run_h2(d, store, store_rev, tab)
    h3r = run_h3(d, tab)
    run_atlas(d, st_tab, h1r["cflag"], tab, store_rev)
    led = run_ledgers(d, h1r, h3r, tab)
    Vd = verdict(h1r, h2r, h3r, led, tab)
    res = {
        "study": "us-conditional-opportunity-v1",
        "python": sys.version.split()[0], "platform": platform.platform(),
        "numpy": np.__version__, "pandas": pd.__version__, "seed": ST.SEED,
        "fredmd_vintages": [str(min(V)), str(max(V)), len(V)],
        "ms_k_revised": int(ms["k"]),
        "h1_primary_start": h1r["primary_start"],
        "verdict": Vd.to_dict(orient="records"),
        "source_sha256": hashes(raw),
    }
    (out / "results.json").write_text(json.dumps(res, indent=1, default=str, ensure_ascii=False))
    print(Vd.to_string())


if __name__ == "__main__":
    main()
