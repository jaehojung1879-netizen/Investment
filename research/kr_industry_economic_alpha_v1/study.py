"""kr-industry-economic-alpha-v1 -- industry allocation as an investment policy. Implements protocol.json; imports #405/#406 code unchanged.

  python study.py <monthly_attr.pkl> <attribution result.json> <out.json>
"""
from __future__ import annotations

import hashlib
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kr_alpha_attribution_v1"))
import attrib as A  # noqa: E402

S, E = A.S, A.E
HEAD, SENS, SPLIT = A.HEAD, A.SENS, A.SPLIT
NEUTRAL = {"FINANCIALS", "UNKNOWN"}
TOPN = 4
SKSQ, SK = "402340.KS", "034730.KS"
HYNIX = A.HYNIX


# --------------------------------------------------------------------------- industry aggregates (decision-date information only)
def ind_label(f):
    return f.industry.fillna("UNKNOWN").astype(str)


def aggregate_yield(f, col):
    ind = ind_label(f)
    cap = f.marketCap.astype(float)
    m = f[col].notna()
    out = {}
    for i, idx in f.groupby(ind).groups.items():
        g = f.loc[idx]
        mm = m.loc[idx]
        if mm.sum() < 3 or cap.loc[idx][mm].sum() < 0.5 * cap.loc[idx].sum():
            out[i] = np.nan
            continue
        out[i] = float((g[col][mm] * cap.loc[idx][mm]).sum() / cap.loc[idx][mm].sum())
    return pd.Series(out)


def relative_strength(f, d, closes):
    ind = ind_label(f)
    out = {}
    for i, idx in f.groupby(ind).groups.items():
        num = den = 0.0
        n = 0
        for t, c in zip(f.loc[idx].ticker, f.loc[idx].marketCap.astype(float)):
            s = closes.get(t)
            if s is None:
                continue
            s = s[s.index <= d].dropna()
            if len(s) < 127 or not (s.iloc[-127] > 0 and s.iloc[-1] > 0):
                continue
            r = s.iloc[-1] / s.iloc[-127] - 1.0
            num += c
            den += c / (1.0 + r)
            n += 1
        out[i] = num / den - 1.0 if n >= 3 and den > 0 else np.nan
    return pd.Series(out)


def cash_flow_change(f, f_prev):
    if f_prev is None:
        return pd.Series(dtype=float)
    a = f[f.B03_ocfYield.notna()].assign(ocf=lambda x: x.B03_ocfYield * x.marketCap, ind=lambda x: ind_label(x))
    b = f_prev[f_prev.B03_ocfYield.notna()].assign(ocf0=lambda x: x.B03_ocfYield * x.marketCap)[["ticker", "ocf0"]]
    j = a.merge(b, on="ticker")
    out = {}
    for i, g in j.groupby("ind"):
        out[i] = float(g.ocf.sum() / g.ocf0.sum() - 1.0) if len(g) >= 3 and g.ocf0.sum() > 0 else np.nan
    return pd.Series(out)


def industry_table(months, closes):
    tab = []
    for k, (d, f) in enumerate(months):
        prev = months[k - 12][1] if k >= 12 else None
        t = pd.DataFrame({"ocfY": aggregate_yield(f, "B03_ocfYield"), "epY": aggregate_yield(f, "B02_earningsYield"),
                          "rs126": relative_strength(f, d, closes)})
        t["cfChg"] = cash_flow_change(f, prev)
        t["cap"] = f.groupby(ind_label(f)).marketCap.sum()
        t["members"] = f.groupby(ind_label(f)).size()
        t["date"] = d
        tab.append(t)
    return tab


# --------------------------------------------------------------------------- industry weights -> name weights
def spread(f, iw):
    """Industry weights -> name weights, cap-weighted inside each industry; an industry absent on the date is dropped and the rest renormalised."""
    ind = ind_label(f)
    cap = pd.Series(f.marketCap.to_numpy(float), index=f.ticker.to_numpy())
    lab = pd.Series(ind.to_numpy(), index=f.ticker.to_numpy())
    tot = cap.groupby(lab).sum()
    out = {}
    for i, w in iw.items():
        if w <= 0 or i not in tot.index or tot[i] <= 0:
            continue
        mem = cap[lab == i]
        for t, v in (mem / tot[i] * w).items():
            out[t] = out.get(t, 0.0) + float(v)
    s = sum(out.values())
    return {t: v / s for t, v in out.items()} if s > 0 else {}


def market_iw(f):
    c = f.groupby(ind_label(f)).marketCap.sum().astype(float)
    return c / c.sum()


def rotate(f, chosen_iw):
    """Neutral industries at market weight; the rotatable share distributed by chosen_iw (relative weights over rotatable industries)."""
    m = market_iw(f)
    neutral = m[m.index.isin(NEUTRAL)]
    rot_share = 1.0 - neutral.sum()
    cw = pd.Series(chosen_iw, dtype=float)
    cw = cw[cw > 0]
    if cw.sum() <= 0:
        return neutral / neutral.sum()
    iw = cw / cw.sum() * rot_share
    return pd.concat([neutral, iw])


def select_rule(score_fn):
    def rule_iw(f, t):
        sc = score_fn(t)
        sc = sc[~sc.index.isin(NEUTRAL)].dropna()
        top = sc.sort_values(ascending=False).head(TOPN).index
        return rotate(f, t.cap.reindex(top))
    return rule_iw


def pct_of(s):
    return s[~s.index.isin(NEUTRAL)].rank(pct=True)


def tilt_iw(f, t):
    rot = t[~t.index.isin(NEUTRAL)]
    p = pct_of(t.ocfY).reindex(rot.index).fillna(0.5)
    return rotate(f, rot.cap * p * 2.0)


def ew_iw(f, t):
    rot = t[~t.index.isin(NEUTRAL)]
    return rotate(f, pd.Series(1.0, rot.index))


RULES_B = {
    "IND_EW": ew_iw,
    "B_OCFP_SELECT": select_rule(lambda t: t.ocfY),
    "B_OCFP_TILT": tilt_iw,
    "B_EP_SELECT": select_rule(lambda t: t.epY),
    "MOM_SELECT": select_rule(lambda t: t.rs126),
    "HIER_OCFP_MOM": select_rule(lambda t: (pct_of(t.ocfY) + pct_of(t.rs126)) / 2),
    "MOM_CFCHG": select_rule(lambda t: (pct_of(t.rs126) + pct_of(t.cfChg)) / 2),
}


def a_mirror_iw(f, t):
    w = A.top_cw("p_ocfp")(f, {})
    lab = pd.Series(ind_label(f).to_numpy(), index=f.ticker.to_numpy())
    return pd.Series(w, dtype=float).groupby(lab.reindex(list(w))).sum()


# --------------------------------------------------------------------------- schedules
def iw_schedule(months, tab, rule_iw, every=1, phase=0):
    out = []
    for k, ((d, f), t) in enumerate(zip(months, tab)):
        if (k - phase) % every:
            continue
        out.append((d, rule_iw(f, t)))
    return out


def to_decisions(months, sched):
    fr = dict(months)
    return [(d, spread(fr[d], iw)) for d, iw in sched]


def fixed_expost(months, sched):
    avg = pd.DataFrame([iw for _, iw in sched]).fillna(0.0).mean()
    fr = dict(months)
    return [(d, spread(fr[d], avg)) for d, _ in sched]


def fixed_exante(months, sched):
    fr = dict(months)
    rows, out = [], []
    for d, iw in sched:
        rows.append(iw)
        avg = pd.DataFrame(rows).fillna(0.0).mean()
        out.append((d, spread(fr[d], avg)))
    return out


# --------------------------------------------------------------------------- measurements
def rolling_excess(nav, bench):
    rel = nav / bench.reindex(nav.index)
    out = {}
    for lab, h in (("6m", 126), ("12m", 252)):
        r = (rel / rel.shift(h) - 1).dropna()
        out[lab] = {"median": float(r.median()), "shareAbove0": float((r > 0).mean()), "p10": float(r.quantile(0.1)), "min": float(r.min())}
    return out


def industry_contribution(ctx, decisions, sim):
    """Gross price contribution per industry in NAV units, using each decision-date label for the interval it governs."""
    s, idx = ctx.panel.sessions, sim["idx"]
    G = sim["gains"]
    fr = dict(ctx.months)
    starts = [s.searchsorted(pd.Timestamp(d), side="right") for d, _ in decisions]
    i0 = s.searchsorted(idx[0])
    out = {}
    for n, (d, _) in enumerate(decisions):
        a = max(starts[n] - i0 + 1, 0)
        b = (starts[n + 1] - i0 + 1) if n + 1 < len(starts) else len(idx)
        if a >= len(idx):
            break
        g = pd.Series(G[a:b].sum(axis=0), index=ctx.panel.tickers)
        lab = pd.Series(ind_label(fr[d]).to_numpy(), index=fr[d].ticker.to_numpy())
        g = g[g != 0]
        for i, v in g.groupby(lab.reindex(g.index).fillna("NOT_ELIGIBLE_AT_DECISION")).sum().items():
            out[i] = out.get(i, 0.0) + float(v)
    return {k: round(v, 4) for k, v in sorted(out.items(), key=lambda kv: -kv[1])}


def mean_iw(sched):
    return {k: round(float(v), 4) for k, v in pd.DataFrame([iw for _, iw in sched]).fillna(0.0).mean().sort_values(ascending=False).items() if v >= 0.005}


class Study:
    def __init__(self, data):
        self.ctx = A.Ctx(data, False)
        self.closes = {t: p["Close"] for t, p in data["prices"].items()}
        self.tab = industry_table(self.ctx.months, self.closes)
        self.u = self.ctx.books["U_CW"]

    def nav(self, name, decisions, keep=False, cost=True):
        return self.ctx.add(name, decisions, cost_paths=cost, keep=keep)

    def summary(self, b, decisions):
        c = self.ctx
        m = b.metrics(c)
        return {"metrics": {k: m[k] for k in ("cagr", "mdd", "sharpe", "annualTurnover", "annualCostDrag", "trackingError")},
                "vsKodexOfficial": A.splits(b.nav[HEAD], c.kodex_official), "vsKodexReplay": A.splits(b.nav[HEAD], c.kodex),
                "vsUniverseCW": A.splits(b.nav[HEAD], self.u.nav[HEAD]),
                "vsUniverseCW_atLastPrice": A.logex(b.nav[SENS], self.u.nav[SENS]),
                "rollingExcessVsKodexOfficial": rolling_excess(b.nav[HEAD], c.kodex_official),
                "breakEvenVsUniverseCW": A.break_even(b, self.u), "breakEvenVsKodexOfficial": A.break_even(b, c.kodex_official, True),
                "terminalEventsHeld": b.sims[HEAD]["terminal"]}

    def run_rule(self, name, rule_iw):
        c = self.ctx
        sched = iw_schedule(c.months, self.tab, rule_iw)
        dec = to_decisions(c.months, sched)
        b = self.nav(name, dec, keep=True)
        out = self.summary(b, dec)
        out["meanIndustryWeight"] = mean_iw(sched)
        out["industryContribution"] = industry_contribution(c, dec, b.sims[HEAD])
        b.sims[HEAD].pop("P"), b.sims[HEAD].pop("gains")
        xp = self.nav(name + "__FIXED_EXPOST", fixed_expost(c.months, sched))
        xa = self.nav(name + "__FIXED_EXANTE", fixed_exante(c.months, sched))
        out["fixedExpost"] = {"vsUniverseCW": A.splits(xp.nav[HEAD], self.u.nav[HEAD]), "ruleVsFixed": A.splits(b.nav[HEAD], xp.nav[HEAD]),
                              "label": "ATTRIBUTION_ONLY_USES_FUTURE_DECISIONS"}
        out["fixedExante"] = {"vsUniverseCW": A.splits(xa.nav[HEAD], self.u.nav[HEAD]), "ruleVsFixed": A.splits(b.nav[HEAD], xa.nav[HEAD]),
                              "vsKodexOfficial": A.splits(xa.nav[HEAD], c.kodex_official), "metrics": {k: xa.metrics(c)[k] for k in ("cagr", "mdd")}}
        ph = {}
        for p in range(3):
            q = to_decisions(c.months, iw_schedule(c.months, self.tab, rule_iw, 3, p))
            qb = self.nav(f"{name}__Q{p}", q, cost=False)
            ph[str(p)] = {"vsUniverseCW": A.logex(qb.nav[HEAD], self.u.nav[HEAD]), "vsKodexOfficial": A.logex(qb.nav[HEAD], c.kodex_official),
                          "cagr": qb.metrics(c)["cagr"]}
        out["quarterlyPhases"] = ph
        out["_nav"] = b.nav[HEAD]
        return out


# --------------------------------------------------------------------------- SK chain test
def lookthrough_cap(w, cap=0.10):
    if not w:
        return {}
    s = pd.Series(w, dtype=float)
    s = s / s.sum()
    pair = [t for t in (HYNIX, SKSQ) if t in s.index and s[t] > 0]
    if len(pair) < 2:
        return A.capped(s.to_dict(), cap)
    share = s[pair] / s[pair].sum()
    merged = s.drop(pair)
    merged["__HYNIX_SKSQ__"] = s[pair].sum()
    c = pd.Series(A.capped(merged.to_dict(), cap))
    v = c.pop("__HYNIX_SKSQ__")
    for t in pair:
        c[t] = v * share[t]
    return c.to_dict()


def sk_test(st):
    c = st.ctx
    names = c.names
    out = {}
    sig = []
    for d, f in c.months:
        fi = f.set_index("ticker")
        q = A.R.screened(f, A.QV).ticker.tolist()
        w = A.b5_cap(0.10)(f, {})
        row = {"date": str(pd.Timestamp(d).date())}
        for t, lab in ((SKSQ, "skSquare"), (SK, "sk"), (HYNIX, "hynix")):
            if t in fi.index:
                r = fi.loc[t]
                row[lab] = {k: (None if pd.isna(r[k]) else round(float(r[k]), 3)) for k in ("p_ep", "p_ocfp", "p_bm", "p_qual", "p_ramom")}
                row[lab]["industry"] = r.industry
                row[lab]["passesQV"] = t in q
                row[lab]["weightB5Cap10"] = round(float(w.get(t, 0.0)), 4)
        sig.append(row)
    out["signatureMonthly"] = sig
    held = [r for r in sig if "skSquare" in r and r["skSquare"]["passesQV"]]
    out["skSquareMonthsPassingQV"] = len(held)
    out["skSquareMonthsInUniverse"] = sum("skSquare" in r for r in sig)
    if held:
        out["skSquareWhenHeldMeanPct"] = {k: float(np.nanmean([r["skSquare"][k] if r["skSquare"][k] is not None else np.nan for r in held]))
                                          for k in ("p_ep", "p_ocfp", "p_bm", "p_qual")}
    # past-only beta on Hynix
    rh = st.closes[HYNIX].pct_change()
    betas = {}
    for t in (SKSQ, SK):
        r = pd.concat([st.closes[t].pct_change().rename("x"), rh.rename("h")], axis=1).dropna()
        cov = r.x.rolling(252).cov(r.h)
        var = r.h.rolling(252).var()
        betas[t] = (cov / var)
    lt = []
    base_dec = S.book(c.months, A.b5_cap(0.10))
    for d, w in base_dec:
        b = {t: (float(betas[t][betas[t].index <= d].iloc[-1]) if (betas[t].index <= d).any() and np.isfinite(betas[t][betas[t].index <= d].iloc[-1]) else 0.0)
             for t in (SKSQ, SK)}
        lt.append({"date": str(pd.Timestamp(d).date()), "hynix": w.get(HYNIX, 0.0), "skSquare": w.get(SKSQ, 0.0), "sk": w.get(SK, 0.0),
                   "betaSkSquare": b[SKSQ], "betaSk": b[SK],
                   "lookThroughHynix": w.get(HYNIX, 0.0) + b[SKSQ] * w.get(SKSQ, 0.0) + b[SK] * w.get(SK, 0.0)})
    lt = pd.DataFrame(lt)
    pre = pd.to_datetime(lt.date) < SPLIT
    out["lookThrough"] = {"meanDirectHynix": {"full": float(lt.hynix.mean()), "from2025": float(lt.hynix[~pre].mean())},
                          "meanLookThroughHynix": {"full": float(lt.lookThroughHynix.mean()), "from2025": float(lt.lookThroughHynix[~pre].mean())},
                          "maxLookThroughHynix": float(lt.lookThroughHynix.max()),
                          "meanBetaSkSquareFrom2025": float(lt.betaSkSquare[~pre & (lt.skSquare > 0)].mean()) if (~pre & (lt.skSquare > 0)).any() else None,
                          "monthly": lt.round(4).to_dict("records")}
    books = {"B5_CAP10": base_dec}

    def excl(f, prev):
        return A.b5_cap(0.10)(f[~f.ticker.isin([SKSQ, SK])], prev)

    books["D1_EXCLUDE_SK_HOLDCOS"] = S.book(c.months, excl)
    books["D2_LOOKTHROUGH_CAP"] = S.book(c.months, lambda f, prev: lookthrough_cap(A.b5(f, prev), 0.10))
    navs = {}
    for n, dec in books.items():
        b = st.nav("SK__" + n, dec)
        navs[n] = b.nav[HEAD]
        out[n] = st.summary(b, dec)
    out["D1vsB5_CAP10"] = A.splits(navs["D1_EXCLUDE_SK_HOLDCOS"], navs["B5_CAP10"])
    out["D2vsB5_CAP10"] = A.splits(navs["D2_LOOKTHROUGH_CAP"], navs["B5_CAP10"])
    return out


def policy_tests(name, r):
    t = {"T1_vsU_full": r["vsUniverseCW"]["full"]["annLogExcess"] > 0, "T2_vsU_pre2025": r["vsUniverseCW"]["pre2025"]["annLogExcess"] > 0,
         "T3_vsFixedExante_full": r["fixedExante"]["ruleVsFixed"]["full"]["annLogExcess"] > 0,
         "T4_allQuarterlyPhases": all(p["vsUniverseCW"]["annLogExcess"] > 0 for p in r["quarterlyPhases"].values()),
         "T5_breakEvenVsU_ge2": r["breakEvenVsUniverseCW"] is not None and r["breakEvenVsUniverseCW"] >= 2,
         "T6_vsKodexOfficial_full": r["vsKodexOfficial"]["full"]["annLogExcess"] > 0}
    return {"tests": t, "policyCandidate": all(t.values())}


def main(src, attr_result, out):
    data = pickle.loads(Path(src).read_bytes())
    st = Study(data)
    c = st.ctx
    rep = {"studyId": "kr-industry-economic-alpha-v1", "evidenceClass": "POST_OUTCOME_EXPLORATORY_INDUSTRY_ALLOCATION_ON_EXPOSED_KR_HISTORY",
           "protocolSha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(), "window": [str(c.start.date()), "2026-09-14"]}
    cov = pd.DataFrame([{"date": t.date.iloc[0], **{k: int(t.loc[~t.index.isin(NEUTRAL), k].notna().sum()) for k in ("ocfY", "epY", "rs126", "cfChg")}} for t in st.tab])
    rep["industryScoreCoverage"] = {"rotatableIndustries": 12, "scorableMin": cov.drop(columns="date").min().to_dict(),
                                    "scorableMedian": cov.drop(columns="date").median().to_dict(),
                                    "byYearMedian": {str(y): g.drop(columns="date").median().to_dict() for y, g in cov.groupby(pd.to_datetime(cov.date).dt.year)}}
    last = st.tab[-1].copy()
    rep["latestIndustryTable"] = {"date": str(pd.Timestamp(last.date.iloc[0]).date()),
                                  "rows": last.drop(columns="date").round(4).reset_index().rename(columns={"index": "industry"}).to_dict("records")}
    u = st.u
    rep["universe"] = st.summary(u, u.decisions)
    rep["kodexOfficialMetrics"] = {"cagr": float(c.kodex_official.iloc[-1] ** (252 / (len(c.kodex_official) - 1)) - 1),
                                   "mdd": float((c.kodex_official / c.kodex_official.cummax() - 1).min())}
    rules = {"A_MIRROR": a_mirror_iw, **RULES_B}
    res = {n: st.run_rule(n, r) for n, r in rules.items()}
    navs = {n: v.pop("_nav") for n, v in res.items()}
    # method (a) three-way split
    c1 = st.nav("C1_OCFP_TOP30_CW", S.book(c.months, A.top_cw("p_ocfp")))
    res["A_MIRROR"]["c1VsMirror_companyChoice"] = A.splits(c1.nav[HEAD], navs["A_MIRROR"])
    res["A_MIRROR"]["c1VsUniverse"] = A.splits(c1.nav[HEAD], u.nav[HEAD])
    rep["rules"] = res
    rep["valueAddsToMomentum"] = {"HIER_OCFP_MOM_vs_MOM_SELECT": A.splits(navs["HIER_OCFP_MOM"], navs["MOM_SELECT"]),
                                  "MOM_CFCHG_vs_MOM_SELECT": A.splits(navs["MOM_CFCHG"], navs["MOM_SELECT"]),
                                  "B_OCFP_SELECT_vs_B_EP_SELECT": A.splits(navs["B_OCFP_SELECT"], navs["B_EP_SELECT"])}
    rep["policyTests"] = {n: policy_tests(n, res[n]) for n in ("A_MIRROR", "B_OCFP_SELECT", "B_OCFP_TILT", "B_EP_SELECT", "MOM_SELECT", "HIER_OCFP_MOM", "MOM_CFCHG")}
    rep["skChain"] = sk_test(st)
    prior = json.loads(Path(attr_result).read_text())
    rep["reproductionCheck"] = {"B5_CAP10_vsKodexOfficial_406": prior["b5Variants"]["B5_CAP10"]["comparisons"][HEAD]["vsKodexOfficial"]["full"]["annLogExcess"],
                                "B5_CAP10_vsKodexOfficial_here": rep["skChain"]["B5_CAP10"]["vsKodexOfficial"]["full"]["annLogExcess"],
                                "A_MIRROR_vsU_here": res["A_MIRROR"]["vsUniverseCW"]["full"]["annLogExcess"],
                                "C1_IMvsUniverse_406": prior["candidates"]["C1_OCFP_TOP30_CW"]["comparisons"][HEAD]["IMvsUniverse"]["full"]["annLogExcess"]}
    rep["booksSimulated"] = len(c.books)
    Path(out).write_text(json.dumps(rep, indent=1, default=float, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
