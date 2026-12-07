"""kr-investable-alpha-construction-v1 runner: studies A, B, C and the semiconductor-concentration splits.

  python run.py <monthly.pkl> <out.json>

Everything is POST_OUTCOME_EXPLORATORY_ON_EXPOSED_KR_HISTORY. Rung choices that read an outcome are recorded in `choices`.
"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine as E  # noqa: E402
import strategies as S  # noqa: E402

BENCH = "069500.KS"
SIGNALS = {"VALUE": "p_value", "VALUE_BM": "p_bm", "VALUE_EP": "p_ep", "VALUE_OCFP": "p_ocfp", "MOM_12_1": "p_mom",
           "MOM_RISKADJ": "p_ramom", "QUALITY_PROFIT": "p_qual", "EXISTING_4F": "p_4f"}
BREADTHS = {"TOP5": ("n", 5), "TOP10PCT": ("q", 0.10), "TOP20PCT": ("q", 0.20), "TOP30PCT": ("q", 0.30)}
PRE_POST_SPLIT = "2025-01-01"


def months_of(monthly, ex_semis=False):
    out = []
    for d, g in monthly[monthly.eligible].groupby("date"):
        if ex_semis:
            g = g[~g.ticker.isin(S.SEMIS)]
        out.append((d, S.signal_frame(g)))
    return out


def primary_start(months):
    for d, f in months:
        n = len(f)
        if all(f[c].notna().sum() >= 0.6 * n for c in ("B01_bookToMarket", "B02_earningsYield", "A07_momentum12_1", "C01_returnOnAssets")):
            return d
    raise SystemExit("NO_PRIMARY_WINDOW")


def momentum_start(months):
    for d, f in months:
        if f.A07_momentum12_1.notna().sum() >= 0.6 * len(f):
            return d


def rule_top(col, kind, val, scheme="EW", neutral=False):
    def rule(f, prev):
        sel = S.top(f, col, q=val if kind == "q" else None, n=val if kind == "n" else None, industry_neutral=neutral)
        return S.weights(sel, scheme, col)
    return rule


def rule_universe(scheme):
    def rule(f, prev):
        return S.weights(f, scheme)
    return rule


def rule_tilt(col, k):
    return lambda f, prev: S.tilt(f, col, k)


class Lab:
    def __init__(self, panel, bench, months, start, end):
        self.panel, self.bench, self.months, self.start, self.end = panel, bench, months, start, end
        self.window_months = [(d, f) for d, f in months if d >= start]
        self.ref = {}
        self.runs = {}

    def run(self, name, rule, every=1, phase=0, decisions=None, cost_stress=True):
        dec = decisions if decisions is not None else S.book(self.window_months, rule, every, phase)
        res = {}
        for bound in E.BOUNDS:
            sim = E.simulate(self.panel, dec, self.start, self.end, bound)
            res[bound] = sim
        self.runs[name] = {"decisions": dec, "sims": res}
        if cost_stress:
            for mult in (2.0, 3.0):
                res[f"COSTx{int(mult)}"] = E.simulate(self.panel, dec, self.start, self.end, "TERMINAL_AT_LAST_PRICE", mult)
        return res


def split_metrics(nav, bench, ref):
    out = {}
    for label, a, b in (("pre2025", None, PRE_POST_SPLIT), ("from2025", PRE_POST_SPLIT, None)):
        n = nav[(nav.index >= a) if a else slice(None)]
        n = n[n.index < b] if b else n
        if len(n) < 60:
            out[label] = None
            continue
        m = E.metrics(n, bench.reindex(n.index), ref.reindex(n.index))
        out[label] = {k: m[k] for k in ("cagr", "benchCagr", "excessCagr", "excessCagrVsRef", "mdd", "ir", "irVsRef")}
    return out


def states(bench):
    """Ex-post benchmark phase and a real-time state, monthly. Ex-post: DOWN = >=10% below running peak and falling that month,
    RECOVERY = >=10% below peak and rising, UP otherwise. Real-time (known at the previous month end): KODEX above/below its 10-month SMA."""
    m = bench.resample("ME").last()
    dd = m / m.cummax() - 1.0
    chg = m.pct_change()
    expost = pd.Series(np.where((dd <= -0.10) & (chg < 0), "DOWN", np.where(dd <= -0.10, "RECOVERY", "UP")), m.index)
    rt = pd.Series(np.where(m >= m.rolling(10).mean(), "RT_ABOVE_SMA10", "RT_BELOW_SMA10"), m.index).shift(1)
    return expost, rt


def by_state(nav, bench, labels):
    me, mb = nav.resample("ME").last(), bench.reindex(nav.index).ffill().resample("ME").last()
    ex = (np.log(me / me.shift(1)) - np.log(mb / mb.shift(1))).dropna()
    lab = labels.reindex(ex.index)
    out = {}
    for s, g in ex.groupby(lab):
        out[str(s)] = {"months": int(len(g)), "annExcessPct": round(1200 * g.mean(), 2), "beatRate": round(float((g > 0).mean()), 3)}
    return out


def summarize(lab, name, full=True):
    r = lab.runs[name]["sims"]
    bench, ref = lab.bench, lab.ref_nav
    out = {}
    for bound in E.BOUNDS:
        s = r[bound]
        m = E.metrics(s["nav"], bench, ref, s["gross"], s["turnover"], s["replaced"], s["cost"])
        if full:
            m["split"] = split_metrics(s["nav"], bench, ref)
            m["bootstrapAnnExcessVsKodex"] = E.block_bootstrap_excess(s["nav"], bench)
            m["bootstrapAnnExcessVsUniverseCW"] = E.block_bootstrap_excess(s["nav"], ref)
        out[bound] = m
    if "COSTx2" in r:
        base = out["TERMINAL_AT_LAST_PRICE"]
        c2 = E.metrics(r["COSTx2"]["nav"], bench)["excessCagr"]
        c3 = E.metrics(r["COSTx3"]["nav"], bench)["excessCagr"]
        e1 = base["excessCagr"]
        slope = (e1 - c2)            # excess lost per extra 1x of the cost assumption
        out["costStress"] = {"x1": e1, "x2": c2, "x3": c3,
                             "breakEvenMultipleVsKodex": (1 + e1 / slope) if slope > 0 and e1 > 0 else (0.0 if e1 <= 0 else None)}
        ex_ref = base.get("excessCagrVsRef")
        c2r = E.metrics(r["COSTx2"]["nav"], bench, lab.ref_nav)["excessCagrVsRef"]
        slr = ex_ref - c2r
        out["costStress"]["breakEvenMultipleVsUniverseCW"] = (1 + ex_ref / slr) if slr > 0 and ex_ref > 0 else (0.0 if ex_ref <= 0 else None)
    if full:
        nav = r["TERMINAL_AT_LAST_PRICE"]["nav"]
        out["expostPhase"] = by_state(nav, bench, lab.expost)
        out["realtimeState"] = by_state(nav, bench, lab.rt)
    out["avgNames"] = float(np.mean([len(w) for _, w in lab.runs[name]["decisions"]])) if lab.runs[name]["decisions"] else 0
    return out


def build_lab(monthly, prices, ex_semis, window):
    months = months_of(monthly, ex_semis)
    sessions = prices[BENCH].index
    panel = E.Panel({t: f for t, f in prices.items() if t != BENCH}, sessions, "2026-09-14")
    bench = prices[BENCH]["Close"]
    start = primary_start(months) if window == "primary" else momentum_start(months)
    lab = Lab(panel, bench, months, start, "2026-09-14")
    lab.run("A1_UNIVERSE_CW", rule_universe("CW"))
    lab.run("A1_UNIVERSE_EW", rule_universe("EW"))
    lab.ref_nav = lab.runs["A1_UNIVERSE_CW"]["sims"]["TERMINAL_AT_LAST_PRICE"]["nav"]
    b = bench.reindex(lab.ref_nav.index)
    lab.bench = b / b.iloc[0]
    lab.expost, lab.rt = states(lab.bench)
    return lab


def study_a(lab, signals, choices, fixed=None):
    res = {}
    for nm in ("A1_UNIVERSE_CW", "A1_UNIVERSE_EW"):
        res[nm] = summarize(lab, nm)
    chosen = {}
    for sig, col in signals.items():
        irs = {}
        for bn, (kind, val) in BREADTHS.items():
            name = f"A3_{sig}_{bn}_EW_M1" if bn != "TOP5" else f"A2_{sig}_TOP5_EW_M1"
            lab.run(name, rule_top(col, kind, val))
            res[name] = summarize(lab, name)
            if bn != "TOP5":
                irs[bn] = res[name]["TERMINAL_AT_LAST_PRICE"]["irVsRef"]
        if fixed:
            best = (fixed[sig], irs[fixed[sig]])
        else:
            top_ir = max(v for v in irs.values() if v is not None)
            bn = [b for b in irs if irs[b] is not None and irs[b] >= top_ir - 0.02][-1]
            best = (bn, irs[bn])
            choices.append({"axis": "A3_BREADTH", "signal": sig, "chosen": bn, "netIrVsUniverseCW": irs,
                            "rule": "highest net IR vs universe CW; within 0.02 the broader rung"})
        chosen[sig] = best[0]
        kind, val = BREADTHS[best[0]]
        for scheme in ("CW", "CWxSCORE"):
            name = f"A4_{sig}_{best[0]}_{scheme}_M1"
            lab.run(name, rule_top(col, kind, val, scheme))
            res[name] = summarize(lab, name)
        for every in (3, 6):
            name = f"A5_{sig}_{best[0]}_EW_M{every}"
            lab.run(name, rule_top(col, kind, val), every=every)
            res[name] = summarize(lab, name)
            phases = []
            for ph in range(1, every):
                pn = f"{name}_PHASE{ph}"
                lab.run(pn, rule_top(col, kind, val), every=every, phase=ph, cost_stress=False)
                phases.append(summarize(lab, pn, full=False)["TERMINAL_AT_LAST_PRICE"]["excessCagr"])
            res[name]["phaseSensitivityExcessCagr"] = [res[name]["TERMINAL_AT_LAST_PRICE"]["excessCagr"]] + phases
        name = f"A6_{sig}_{best[0]}_EW_BUFFER2Q"
        lab.run(name, S.buffered(col, val if kind == "q" else 5 / 115))
        res[name] = summarize(lab, name)
        for k in (0.5, 1.0):
            name = f"A7_{sig}_TILT_K{k}"
            lab.run(name, rule_tilt(col, k))
            res[name] = summarize(lab, name)
        name = f"IND_{sig}_{best[0]}_EW_INDUSTRY_NEUTRAL"
        lab.run(name, rule_top(col, "q", val if kind == "q" else 0.2, neutral=True))
        res[name] = summarize(lab, name)
    return res, chosen


def industry_exposure(lab, name, monthly):
    """Mean active weight by matrix industry vs universe cap weight, over the decisions."""
    ind = monthly.set_index(["date", "ticker"]).industry
    rows = []
    for (d, w), (_, wu) in zip(lab.runs[name]["decisions"], lab.runs["A1_UNIVERSE_CW"]["decisions"]):
        a = pd.Series(w).groupby(lambda t: ind.get((d, t), "UNKNOWN")).sum()
        u = pd.Series(wu).groupby(lambda t: ind.get((d, t), "UNKNOWN")).sum()
        rows.append(a.sub(u, fill_value=0))
    df = pd.DataFrame(rows).fillna(0).mean()
    return {k: round(float(v), 4) for k, v in df.sort_values().items() if abs(v) >= 0.01}


def main(src, out):
    data = pickle.loads(Path(src).read_bytes())
    monthly, prices = data["monthly"], data["prices"]
    report = {"studyId": "kr-investable-alpha-construction-v1", "evidenceClass": "POST_OUTCOME_EXPLORATORY_ON_EXPOSED_KR_HISTORY",
              "choices": [], "strategiesEvaluated": 0}
    for variant, ex in (("withSemis", False), ("exSemis", True)):
        lab = build_lab(monthly, prices, ex, "primary")
        res, chosen = study_a(lab, SIGNALS, report["choices"], report["withSemis"]["chosenBreadth"] if ex else None)
        report[variant] = {"window": [str(lab.start.date()), "2026-09-14"], "studyA": res, "chosenBreadth": chosen}
        if not ex:
            report["industryExposure"] = {s: industry_exposure(lab, f"A3_{s}_{b}_EW_M1", monthly) for s, b in chosen.items()}
            report["studyB"], report["studyC"] = study_b(lab, chosen, report["choices"]), study_c(lab, chosen)
        else:
            report[variant]["studyB"] = study_b(lab, report["withSemis"]["chosenBreadth"], [])
        report["strategiesEvaluated"] += len(lab.runs)
    mlab = build_lab(monthly, prices, False, "momentum")
    mres = {}
    for nm in ("A1_UNIVERSE_CW", "A1_UNIVERSE_EW"):
        mres[nm] = summarize(mlab, nm)
    for sig in ("MOM_12_1", "MOM_RISKADJ", "EXISTING_4F"):
        for bn, (kind, val) in BREADTHS.items():
            name = f"{sig}_{bn}_EW_M1"
            mlab.run(name, rule_top(SIGNALS[sig], kind, val))
            mres[name] = summarize(mlab, name)
    report["momentumWindow"] = {"window": [str(mlab.start.date()), "2026-09-14"], "results": mres}
    report["strategiesEvaluated"] += len(mlab.runs)
    Path(out).write_text(json.dumps(report, indent=1, default=float))


# --------------------------------------------------------------------------- study B
def screened(f, screens):
    x = f
    for col, q in screens:
        x = x[x[col].notna() & (x[col] > 1 - q)]
    return x


def rule_hier(screens, rank_col=None, rank_cols=None, kind="q", val=0.2, tilt_col=None):
    def rule(f, prev):
        x = screened(f, screens)
        if tilt_col is not None:
            return S.tilt(x, tilt_col, 1.0) if len(x) else {}
        if rank_cols:
            x = x.assign(_s=x[rank_cols].mean(axis=1, skipna=False))
            col = "_s"
        else:
            col = rank_col
        x = x[x[col].notna()]
        k = val if kind == "n" else max(1, int(round(val * len(f))))
        return S.weights(x.nlargest(k, col), "EW")
    return rule


def study_b(lab, chosen, choices):
    res = {}
    breadth = 0.2  # common breadth for structure comparison, so that structure and breadth do not move together
    choices.append({"axis": "B_COMMON_BREADTH", "chosen": "TOP20PCT of the eligible universe for every B rung",
                    "rule": "structure is compared at one breadth; per-family A3 choices are reported in studyA"})
    specs = {
        "B0_EXISTING_4F": rule_hier([], "p_4f", val=breadth),
        "B1_VALUE": rule_hier([], "p_value", val=breadth),
        "B2_MOM_RISKADJ": rule_hier([], "p_ramom", val=breadth),
        "B3_VALUE_HALF_THEN_MOM": rule_hier([("p_value", 0.5)], "p_ramom", val=breadth),
        "B3s_VALUE_THIRD_THEN_MOM": rule_hier([("p_value", 1 / 3)], "p_ramom", val=breadth),
        "B4_QUAL_HALF_THEN_VALUE_MOM": rule_hier([("p_qual", 0.5)], rank_cols=["p_value", "p_ramom"], val=breadth),
        "B4s_QUAL_THIRD_THEN_VALUE_MOM": rule_hier([("p_qual", 1 / 3)], rank_cols=["p_value", "p_ramom"], val=breadth),
        "B5_QUAL_VALUE_HALF_MOM_TILT": rule_hier([("p_qual", 0.5), ("p_value", 0.5)], tilt_col="p_ramom"),
        "B5e_QUAL_VALUE_HALF_EW": rule_hier([("p_qual", 0.5), ("p_value", 0.5)], rank_cols=["p_qual"], val=1.0),
        "Bx_SUM_VALUE_MOM_QUAL": rule_hier([], rank_cols=["p_value", "p_ramom", "p_qual"], val=breadth),
    }
    for name, rule in specs.items():
        lab.run(name, rule)
        res[name] = summarize(lab, name)
        res[name]["avgNames"] = float(np.mean([len(w) for _, w in lab.runs[name]["decisions"]]))
    return res


# --------------------------------------------------------------------------- study C
def study_c(lab, chosen):
    """Staggered fixed holds: `hold` books, each rebalanced every `hold` months at a different phase, equal initial capital, never
    rebalanced across books (the exact overlapping-cohort portfolio)."""
    res = {}
    plans = {"VALUE": rule_top("p_value", "q", 0.2), "QUALITY_PROFIT": rule_top("p_qual", "q", 0.2), "MOM_RISKADJ": rule_top("p_ramom", "q", 0.2),
             "MOM_12_1": rule_top("p_mom", "q", 0.2)}
    for sig, rule in plans.items():
        for hold in (1, 6, 12):
            name = f"C_{sig}_TOP20PCT_HOLD{hold}"
            if hold == 1:
                lab.run(name, rule)
                res[name] = summarize(lab, name, full=False)
                continue
            out = {}
            for bound in E.BOUNDS:
                navs, gross, turns, costs, rep = [], [], [], [], 0
                for ph in range(hold):
                    dec = S.book(lab.window_months, rule, hold, ph)
                    s = E.simulate(lab.panel, dec, lab.start, lab.end, bound)
                    navs.append(s["nav"])
                    gross.append(s["gross"])
                    turns.append(s["turnover"] / hold)
                    costs.append(s["cost"] / hold)
                    rep += s["replaced"]
                nav = sum(navs) / hold
                m = E.metrics(nav, lab.bench, lab.ref_nav, sum(gross) / hold, sum(turns), rep / hold, sum(costs))
                out[bound] = m
            res[name] = out
    # separated refresh: value+quality eligibility refreshed every 6 months, momentum re-ranked monthly within it
    for sig_mom in ("p_ramom",):
        state = {"elig": None, "k": 0}

        def rule(f, prev, state=state):
            if state["k"] % 6 == 0 or state["elig"] is None:
                state["elig"] = set(screened(f, [("p_qual", 0.5), ("p_value", 0.5)]).ticker)
            state["k"] += 1
            x = f[f.ticker.isin(state["elig"])]
            x = x[x[sig_mom].notna()]
            return S.weights(x.nlargest(max(1, int(round(0.2 * len(f)))), sig_mom), "EW") if len(x) else {}
        lab.run("C_SEPARATED_QV6M_MOM1M_TOP20PCT", rule)
        res["C_SEPARATED_QV6M_MOM1M_TOP20PCT"] = summarize(lab, "C_SEPARATED_QV6M_MOM1M_TOP20PCT")
        lab.run("C_QV_MONTHLY_MOM1M_TOP20PCT", rule_hier([("p_qual", 0.5), ("p_value", 0.5)], "p_ramom", val=0.2))
        res["C_QV_MONTHLY_MOM1M_TOP20PCT"] = summarize(lab, "C_QV_MONTHLY_MOM1M_TOP20PCT")
    return res


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
