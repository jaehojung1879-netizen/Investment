"""kr-industry-inflection-v1 -- can a Korean industry's structural turn be detected from information available at the time, before prices
absorbed it, and does acting on it add net return over the official KODEX 200 and over industry price momentum? Implements protocol.json.

  python study.py <monthly_attr.pkl> <inputs.pkl> <prelim.jsonl.gz> <out.json>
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
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research" / "kr_alpha_attribution_v1"))
import attrib as A  # noqa: E402

E, R = A.E, A.R
PROTOCOL = json.loads((HERE / "protocol.json").read_text())
BASKETS = {k: v for k, v in PROTOCOL["industries"].items() if k != "rule"}
MOTIE = ROOT / "research/industry_alpha_discovery_v1/data/motie-items-by-release.csv"
STAGE_Q = {"11013": 1, "11012": 2, "11014": 3, "11011": 4}
H = {"6m": 126, "12m": 252, "24m": 504}
SPLIT = pd.Timestamp("2025-01-01")
REFRACTORY = 12


# --------------------------------------------------------------------------- quarterly operating income, first visible value
def formal_quarters(accounting):
    rows = []
    for t, recs in accounting.items():
        by = {(int(r["fiscalYear"]), STAGE_Q[str(r["reportCode"])]): r for r in recs}
        for (fy, q), r in by.items():
            op = (r.get("accounts") or {}).get("영업이익")
            if not op:
                continue
            a = op["amounts"]
            if q < 4:
                v = a.get("thstrm_amount")
            else:
                q3 = by.get((fy, 3))
                c3 = (((q3 or {}).get("accounts") or {}).get("영업이익") or {}).get("amounts", {}).get("thstrm_add_amount")
                v = a.get("thstrm_amount") - c3 if (a.get("thstrm_amount") is not None and c3 is not None) else None
            rev = ((r.get("accounts") or {}).get("매출액") or {}).get("amounts", {})
            rv = rev.get("thstrm_amount") if q < 4 else None
            if v is not None:
                rows.append({"ticker": t, "fy": fy, "q": q, "op": float(v), "rev": rv, "visible": pd.Timestamp(r["availableFrom"]), "src": "FORMAL"})
    return pd.DataFrame(rows)


def prelim_quarters(prelim, corp_to_ticker, sessions):
    d = prelim[(prelim.earningsStated == True) & (prelim.periodKind == "QUARTER") & prelim.operatingIncome.notna()].copy()  # noqa: E712
    d["ticker"] = d.corp.astype(int).astype(str).str.zfill(8).map(corp_to_ticker)
    d = d[d.ticker.notna()]
    qe = pd.to_datetime(d.quarter)
    d["fy"], d["q"] = qe.dt.year, (qe.dt.month - 1) // 3 + 1
    rd = pd.to_datetime(d.rcept_dt.astype(str))
    d["visible"] = [sessions[min(sessions.searchsorted(x, side="right"), len(sessions) - 1)] for x in rd]   # the session after receipt
    d = d.sort_values("visible").drop_duplicates(["ticker", "fy", "q"], keep="first")
    return d[["ticker", "fy", "q", "operatingIncome", "operatingIncomePriorYear", "revenue", "visible"]].rename(columns={"operatingIncome": "op"})


def combined_quarters(formal, prelim):
    """First visible value per (ticker, fy, q). A preliminary value is admitted only if its scale is consistent with information visible
    at its own date: its stated prior-year operating income within 0.5-2x of the visible formal q-4 value, or, without a stated prior year,
    its revenue within 0.2-5x of the visible formal q-4 revenue (guards unit mis-parsing; pre-outcome revision R1)."""
    f = formal.set_index(["ticker", "fy", "q"])
    out, used, rejected = [], 0, 0
    for r in prelim.itertuples():
        prior = f.loc[(r.ticker, r.fy - 1, r.q)] if (r.ticker, r.fy - 1, r.q) in f.index else None
        ok = False
        if prior is not None and prior.visible <= r.visible:
            if pd.notna(r.operatingIncomePriorYear) and prior.op != 0:
                ratio = r.operatingIncomePriorYear / prior.op
                ok = 0.5 <= ratio <= 2.0
            elif pd.notna(r.revenue) and prior.rev:
                ratio = r.revenue / prior.rev
                ok = 0.2 <= ratio <= 5.0
        if ok:
            used += 1
            out.append({"ticker": r.ticker, "fy": r.fy, "q": r.q, "op": float(r.op), "visible": r.visible, "src": "PRELIM"})
        else:
            rejected += 1
    allq = pd.concat([formal[["ticker", "fy", "q", "op", "visible", "src"]], pd.DataFrame(out)])
    first = allq.sort_values("visible").drop_duplicates(["ticker", "fy", "q"], keep="first")
    formal_vis = formal.set_index(["ticker", "fy", "q"]).visible
    first["formalVisible"] = [formal_vis.get((a, b, c)) for a, b, c in zip(first.ticker, first.fy, first.q)]
    return first.reset_index(drop=True), {"prelimAdmitted": used, "prelimRejectedOrUncheckable": rejected}


# --------------------------------------------------------------------------- signals
def members(f, tickers):
    return f[f.ticker.isin(tickers)]


def window_return(closes, f, d, n=126):
    num = den = 0.0
    k = 0
    for t, c in zip(f.ticker, f.marketCap.astype(float)):
        s = closes.get(t)
        if s is None:
            continue
        s = s[s.index <= d].dropna()
        if len(s) < n + 1 or s.iloc[-n - 1] <= 0 or s.iloc[-1] <= 0:
            continue
        r = s.iloc[-1] / s.iloc[-n - 1] - 1
        num += c
        den += c / (1 + r)
        k += 1
    return num / den - 1 if k and den > 0 else np.nan


def opyoy(q_tab, mem, d):
    """Latest fiscal quarter with >= 50% of basket cap visible for q and q-4."""
    if mem.empty:
        return np.nan, None, 0
    cap = mem.set_index("ticker").marketCap.astype(float)
    v = q_tab[q_tab.ticker.isin(cap.index) & (q_tab.visible <= d)]
    if v.empty:
        return np.nan, None, 0
    key = v.set_index(["ticker", "fy", "q"]).op
    for fy, q in sorted({(a, b) for a, b in zip(v.fy, v.q)}, reverse=True)[:6]:
        have = [t for t in cap.index if (t, fy, q) in key.index and (t, fy - 1, q) in key.index]
        if cap[have].sum() >= 0.5 * cap.sum() and have:
            cur = sum(key[(t, fy, q)] for t in have)
            pri = sum(key[(t, fy - 1, q)] for t in have)
            den = sum(abs(key[(t, fy - 1, q)]) for t in have)
            return ((cur - pri) / den if den > 0 else np.nan), f"{fy}Q{q}", len(have)
    return np.nan, None, 0


def export_series(items):
    d = pd.read_csv(MOTIE)
    d = d[(d.vintage == "FIRST_RELEASE") & d.item.isin(items) & d.valueMusd.notna() & d.statedGrowthPct.notna()].copy()
    d["published"] = pd.to_datetime(d.published)
    d["vm"] = pd.PeriodIndex(d.valueMonth, freq="M")
    return d.sort_values("published").drop_duplicates("vm", keep="first")


def x3(ex, d):
    if ex is None or ex.empty:
        return np.nan
    v = ex[ex.published < d]
    if v.empty:
        return np.nan
    last = v.vm.max()
    w = v[v.vm > last - 3].sort_values("vm").tail(3)
    if (w.vm > last - 4).sum() < 2:
        return np.nan
    # the reading must be current: the latest reference month at most 2 months before the decision month
    if (pd.Period(d, "M") - last).n > 2:
        return np.nan
    prior = (w.valueMusd / (1 + w.statedGrowthPct / 100)).sum()
    return float(w.valueMusd.sum() / prior - 1)


# --------------------------------------------------------------------------- events
def turn_events(series, kind):
    """series: DataFrame indexed by decision date with value columns; returns list of event dates."""
    ev, last = [], -10 ** 9
    s = series.reset_index(drop=True)
    dates = series.index
    for i in range(len(s)):
        ok = False
        if kind == "FUND":
            cur = s.loc[i]
            if pd.isna(cur.opyoy) or cur.opyoy <= 0 or pd.isna(cur.quarter):
                continue
            prev = s.loc[:i - 1]
            prev = prev[prev.quarter.notna() & (prev.quarter != cur.quarter)].drop_duplicates("quarter", keep="last")
            if len(prev) >= 2 and (prev.opyoy.tail(2) <= 0).all():
                ok = True
        elif kind == "EXPORT":
            if pd.notna(s.loc[i, "x3"]) and s.loc[i, "x3"] > 0:
                p = s.loc[max(0, i - 6):i - 1, "x3"]
                if p.notna().sum() >= 4 and (p.dropna() <= 0).all():
                    ok = True
        elif kind == "MOM":
            if pd.notna(s.loc[i, "p6"]) and s.loc[i, "p6"] > 0:
                p = s.loc[max(0, i - 3):i - 1, "p6"]
                if len(p) == 3 and p.notna().all() and (p <= 0).all():
                    ok = True
        if ok and i - last >= REFRACTORY:
            ev.append(dates[i])
            last = i
    return ev


# --------------------------------------------------------------------------- outcomes
def basket_hold(closes, w, start_i, h, sessions, bound):
    """Net buy-and-hold value multiple of weights w from session start_i over h sessions (or to the end)."""
    end_i = min(start_i + h, len(sessions) - 1) if h else len(sessions) - 1
    d0, d1 = sessions[start_i], sessions[end_i]
    val = 0.0
    for t, wt in w.items():
        s = closes[t]
        s0 = s.get(d0)
        if s0 is None or not np.isfinite(s0) or s0 <= 0:
            s0 = s[s.index <= d0].dropna()
            s0 = s0.iloc[-1] if len(s0) else np.nan
        seg = s[(s.index > d0) & (s.index <= d1)].dropna()
        last_valid = s.dropna().index.max()
        if last_valid < d1 and last_valid < sessions[-1]:
            g = 0.0 if bound == A.HEAD else (seg.iloc[-1] / s0 if len(seg) else 1.0)
        else:
            g = (seg.iloc[-1] / s0) if len(seg) else 1.0
        val += wt * g
    tax = E.sell_tax_bps(d1.date())
    return val * (1 - E.BUY_BPS / 1e4) * (1 - (E.SELL_BPS + tax) / 1e4), d0, d1


def event_outcomes(ctx, ev_rows, closes, kodex, sessions):
    out = []
    for r in ev_rows:
        d = pd.Timestamp(r["date"])
        i = sessions.searchsorted(d, side="right")
        res = dict(r)
        for lab, h in list(H.items()) + [("toEnd", 0)]:
            if h and i + h > len(sessions) - 1:
                res[lab] = None
                continue
            m, d0, d1 = basket_hold(closes, r["_w"], i, h, sessions, A.HEAD)
            mlp, _, _ = basket_hold(closes, r["_w"], i, h, sessions, A.SENS)
            kb = kodex[d1] / kodex[d0]
            res[lab] = {"logExcess": float(np.log(m / kb)), "basketNet": float(m - 1), "kodex": float(kb - 1),
                        "logExcessAtLastPrice": float(np.log(mlp / kb)), "end": str(d1.date())}
        res.pop("_w")
        out.append(res)
    return out


def summarize_events(rows):
    out = {}
    for lab in list(H) + ["toEnd"]:
        x = np.array([r[lab]["logExcess"] for r in rows if r.get(lab)])
        inds = {r["industry"] for r in rows if r.get(lab)}
        if len(x) == 0:
            out[lab] = {"n": 0}
            continue
        rng = np.random.default_rng(7)
        boot = rng.choice(x, size=(2000, len(x))).mean(axis=1)
        out[lab] = {"n": int(len(x)), "industries": len(inds), "mean": float(x.mean()), "median": float(np.median(x)), "hit": float((x > 0).mean()),
                    "ci95_eventBootstrap": [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))], "min": float(x.min()), "max": float(x.max())}
    return out


# --------------------------------------------------------------------------- calendar portfolios
def basket_daily(ctx, months, tickers, bound=A.HEAD):
    dec = []
    for d, f in months:
        m = members(f, tickers)
        w = (m.set_index("ticker").marketCap / m.marketCap.sum()).to_dict() if len(m) else {}
        dec.append((d, w))
    sim = A.simulate_attr(ctx.panel, dec, ctx.start, ctx.end, bound)
    nav = sim["nav"]
    return nav.pct_change().fillna(0.0), dec


def calendar(sessions_idx, active_by_month, bret, kret, months):
    """Equal weight over active baskets each month, KODEX when none; switching cost on weight change."""
    dates = [d for d, _ in months]
    execs = [sessions_idx.searchsorted(pd.Timestamp(d), side="right") for d in dates]
    r = pd.Series(0.0, index=sessions_idx)
    prev = {"KODEX": 1.0}
    nav, cur = 1.0, prev
    navs = []
    seg_of = np.full(len(sessions_idx), -1)
    for k, e in enumerate(execs):
        seg_of[e:] = k
    for i, d in enumerate(sessions_idx):
        k = seg_of[i]
        if k >= 0 and i == execs[k]:
            act = active_by_month[k]
            new = {b: 1 / len(act) for b in act} if act else {"KODEX": 1.0}
            keys = set(new) | set(cur)
            dw = {b: new.get(b, 0) - cur.get(b, 0) for b in keys}
            buys = sum(v for v in dw.values() if v > 0)
            sells = -sum(v for v in dw.values() if v < 0)
            nav *= 1 - (buys * E.BUY_BPS + sells * (E.SELL_BPS + E.sell_tax_bps(d.date()))) / 1e4
            cur = new
        if i > 0:
            g = sum(w * (kret.iloc[i] if b == "KODEX" else bret[b].iloc[i]) for b, w in cur.items())
            nav *= 1 + g
            tot = sum(w * (1 + (kret.iloc[i] if b == "KODEX" else bret[b].iloc[i])) for b, w in cur.items())
            cur = {b: w * (1 + (kret.iloc[i] if b == "KODEX" else bret[b].iloc[i])) / tot for b, w in cur.items()}
        navs.append(nav)
    r = pd.Series(navs, index=sessions_idx)
    return r


# --------------------------------------------------------------------------- main
class Ctx:
    pass


def main(src, inp_path, prelim_path, out):
    data = pickle.loads(Path(src).read_bytes())
    inp = pickle.loads(Path(inp_path).read_bytes())
    prices = data["prices"]
    closes = {t: p["Close"] for t, p in prices.items()}
    sessions_all = prices[R.BENCH].index
    months = [(d, f) for d, f in R.months_of(data["monthly"])]
    ctx = Ctx()
    ctx.panel = E.Panel({t: f for t, f in prices.items() if t != R.BENCH}, sessions_all, "2026-09-14")
    ctx.start, ctx.end = pd.Timestamp(months[0][0]), pd.Timestamp("2026-09-14")
    sessions = ctx.panel.sessions[(ctx.panel.sessions >= ctx.start) & (ctx.panel.sessions <= ctx.end)]
    off = data["kodexOfficial"].reindex(sessions)
    if off.isna().any():
        raise SystemExit("OFFICIAL_KODEX_MISSING")
    kodex = off / off.iloc[0]
    corp_to_ticker = {}
    for t, recs in inp.accounting.items():
        for r in recs:
            corp_to_ticker[str(r["corpCode"]).zfill(8)] = t
    formal = formal_quarters(inp.accounting)
    prelim = prelim_quarters(pd.read_json(prelim_path, lines=True), corp_to_ticker, sessions_all)
    qtab, qmeta = combined_quarters(formal, prelim)
    qtab_formal = formal[["ticker", "fy", "q", "op", "visible", "src"]]

    rep = {"studyId": PROTOCOL["studyId"], "evidenceClass": PROTOCOL["evidenceClass"],
           "protocolSha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
           "window": [str(ctx.start.date()), "2026-09-14"], "quarterSources": qmeta}
    # signals
    sig = {}
    for b, spec in BASKETS.items():
        ex = export_series(spec["export"].split("|")) if spec["export"] else None
        rows = []
        for d, f in months:
            mem = members(f, spec["tickers"])
            uni = window_return(closes, f, d)
            bk = window_return(closes, mem, d) if len(mem) else np.nan
            oy, qlab, nh = opyoy(qtab, mem, d)
            oyf, qlabf, _ = opyoy(qtab_formal, mem, d)
            rows.append({"date": d, "members": len(mem), "p6": bk - uni if np.isfinite(bk) and np.isfinite(uni) else np.nan,
                         "opyoy": oy, "quarter": qlab, "nReporting": nh, "opyoyFormalOnly": oyf, "quarterFormalOnly": qlabf, "x3": x3(ex, d)})
        sig[b] = pd.DataFrame(rows).set_index("date")
    rep["signalCoverage"] = {b: {"monthsWithMembers": int((s.members > 0).sum()), "p6": int(s.p6.notna().sum()), "opyoy": int(s.opyoy.notna().sum()),
                                 "x3": int(s.x3.notna().sum()), "firstOpyoy": str(s.opyoy.first_valid_index().date()) if s.opyoy.notna().any() else None}
                             for b, s in sig.items()}
    # events
    fr = dict(months)
    events = {"FUND": [], "EXPORT": [], "MOM": []}
    for b, s in sig.items():
        for kind in events:
            for d in turn_events(s, kind):
                mem = members(fr[d], BASKETS[b]["tickers"])
                if mem.empty:
                    continue
                w = (mem.set_index("ticker").marketCap / mem.marketCap.sum()).to_dict()
                events[kind].append({"industry": b, "date": str(pd.Timestamp(d).date()), "p6": float(s.loc[d, "p6"]) if pd.notna(s.loc[d, "p6"]) else None,
                                     "opyoy": None if pd.isna(s.loc[d, "opyoy"]) else float(s.loc[d, "opyoy"]), "quarter": s.loc[d, "quarter"],
                                     "x3": None if pd.isna(s.loc[d, "x3"]) else float(s.loc[d, "x3"]), "members": int(len(mem)), "_w": w})
    unpriced = [dict(e, source=k) for k in ("FUND", "EXPORT") for e in events[k] if e["p6"] is not None and e["p6"] <= 0]
    events["UNPRICED"] = unpriced
    evout = {k: event_outcomes(ctx, [dict(e) for e in v], closes, kodex, sessions) for k, v in events.items()}
    rep["events"] = {k: {"summary": summarize_events(v), "exSEMI": summarize_events([r for r in v if r["industry"] != "SEMI"]),
                         "pre2025": summarize_events([r for r in v if pd.Timestamp(r["date"]) < SPLIT]), "list": v} for k, v in evout.items()}
    # information order
    cls = []
    for k in ("FUND", "EXPORT"):
        for e in events[k]:
            cls.append({"source": k, "industry": e["industry"], "date": e["date"], "class": "PRICE_LED" if (e["p6"] or 0) > 0 else "INFORMATION_LED"})
    follow = []
    for e in events["MOM"]:
        d = pd.Timestamp(e["date"])
        later = [x for k in ("FUND", "EXPORT") for x in events[k] if x["industry"] == e["industry"] and d < pd.Timestamp(x["date"]) <= d + pd.DateOffset(months=12)]
        follow.append({"industry": e["industry"], "date": e["date"], "fundamentalTurnFollowedWithin12m": bool(later)})
    rep["informationOrder"] = {"eventClass": {f"{a}|{b}": int(n) for (a, b), n in pd.DataFrame(cls).groupby(["source", "class"]).size().items()} if cls else {},
                               "eventClassList": cls, "momFollowedByFundamentalTurn": follow,
                               "momFollowedShare": float(np.mean([f["fundamentalTurnFollowedWithin12m"] for f in follow])) if follow else None}
    # lead-lag
    ll = {}
    for b, s in sig.items():
        rel12 = s.p6.copy() * np.nan
        # basket 12-month relative return ending at each decision date
        vals = []
        for d, f in months:
            mem = members(f, BASKETS[b]["tickers"])
            bk = window_return(closes, mem, d, 252) if len(mem) else np.nan
            uni = window_return(closes, f, d, 252)
            vals.append(bk - uni if np.isfinite(bk) and np.isfinite(uni) else np.nan)
        rel12 = pd.Series(vals, index=s.index)
        res = {}
        for col in ("opyoy", "x3"):
            x = s[col]
            if x.notna().sum() < 24:
                continue
            cor = {}
            for k in range(-12, 13):
                y = rel12.shift(-k)
                ok = x.notna() & y.notna()
                if ok.sum() >= 24:
                    cor[k] = float(x[ok].rank().corr(y[ok].rank()))
            if cor:
                kmax = max(cor, key=lambda z: cor[z])
                res[col] = {"peakLagMonths": int(kmax), "peakCorr": cor[kmax], "corrAtLag": cor}
        ll[b] = res
    rep["leadLag"] = ll
    # preliminary advantage on FUND events
    adv = []
    for e in events["FUND"]:
        b = e["industry"]
        s = sig[b]
        d = pd.Timestamp(e["date"])
        fq = s[(s.quarterFormalOnly == e["quarter"])]
        if fq.empty:
            continue
        df = fq.index.min()
        if df <= d:
            adv.append({"industry": b, "date": e["date"], "formalOnlyDate": str(df.date()), "monthsEarlier": 0})
            continue
        i0, i1 = sessions.searchsorted(d, side="right"), sessions.searchsorted(df, side="right")
        mem = e["_w"]
        m, _, _ = basket_hold(closes, mem, i0, i1 - i0, sessions, A.HEAD)
        adv.append({"industry": b, "date": e["date"], "formalOnlyDate": str(df.date()), "monthsEarlier": int(round((df - d).days / 30.4)),
                    "logExcessOverGap": float(np.log(m / (kodex.iloc[i1] / kodex.iloc[i0])))})
    rep["preliminaryAdvantage"] = adv
    # calendar portfolios
    bret, bdec = {}, {}
    for b, spec in BASKETS.items():
        bret[b], bdec[b] = basket_daily(ctx, months, spec["tickers"])
        bret[b] = bret[b].reindex(sessions).fillna(0.0)
    kret = kodex.pct_change().fillna(0.0)
    dates = [pd.Timestamp(d) for d, _ in months]
    has = {b: {k for k, (d, w) in enumerate(bdec[b]) if w} for b in BASKETS}

    def active_from(evlist):
        idx = {pd.Timestamp(d): k for k, d in enumerate(dates)}
        act = [set() for _ in dates]
        for e in evlist:
            k0 = idx[pd.Timestamp(e["date"])]
            for k in range(k0, min(k0 + 12, len(dates))):
                if k in has[e["industry"]]:
                    act[k].add(e["industry"])
        return [sorted(a) for a in act]

    actives = {"FUND": active_from(events["FUND"]), "EXPORT": active_from(events["EXPORT"]), "UNPRICED": active_from(unpriced),
               "MOM_EVENT": active_from(events["MOM"]),
               "MOM_STATE": [sorted(b for b in BASKETS if k in has[b] and pd.notna(sig[b].p6.iloc[k]) and sig[b].p6.iloc[k] > 0) for k in range(len(dates))],
               "ALL_BASKETS": [sorted(b for b in BASKETS if k in has[b]) for k in range(len(dates))]}
    navs = {k: calendar(sessions, v, bret, kret, months) for k, v in actives.items()}
    cal = {}
    for k, nav in navs.items():
        m = E.metrics(nav, kodex, None, None, pd.Series(0.0, nav.index), None, pd.Series(0.0, nav.index))
        cal[k] = {"cagr": m["cagr"], "mdd": m["mdd"], "kodexCagr": m["benchCagr"], "kodexMdd": m["benchMdd"],
                  "vsKodexOfficial": A.splits(nav, kodex), "activeMonthsShare": float(np.mean([len(a) > 0 for a in actives[k]])),
                  "meanActiveBaskets": float(np.mean([len(a) for a in actives[k]]))}
    cal["incremental"] = {"UNPRICED_vs_MOM_EVENT": A.splits(navs["UNPRICED"], navs["MOM_EVENT"]), "FUND_vs_MOM_EVENT": A.splits(navs["FUND"], navs["MOM_EVENT"]),
                          "FUND_vs_MOM_STATE": A.splits(navs["FUND"], navs["MOM_STATE"]), "EXPORT_vs_MOM_EVENT": A.splits(navs["EXPORT"], navs["MOM_EVENT"]),
                          "MOM_EVENT_vs_ALL_BASKETS": A.splits(navs["MOM_EVENT"], navs["ALL_BASKETS"])}
    bret_lp = {b: basket_daily(ctx, months, spec["tickers"], A.SENS)[0].reindex(sessions).fillna(0.0) for b, spec in BASKETS.items()}
    navs_lp = {k: calendar(sessions, v, bret_lp, kret, months) for k, v in actives.items()}
    cal["terminalAtLastPriceSensitivity"] = {k: A.splits(v, kodex) for k, v in navs_lp.items()}
    cal["terminalAtLastPriceSensitivity"]["FUND_vs_MOM_EVENT"] = A.splits(navs_lp["FUND"], navs_lp["MOM_EVENT"])
    cal["terminalAtLastPriceSensitivity"]["UNPRICED_vs_MOM_EVENT"] = A.splits(navs_lp["UNPRICED"], navs_lp["MOM_EVENT"])
    rep["calendarPortfolios"] = cal
    rep["basketBuyHoldVsKodex"] = {b: A.logex((1 + bret[b]).cumprod(), kodex) for b in BASKETS}
    # decision rule
    ev = rep["events"]
    tests = {}
    for k in ("UNPRICED", "FUND"):
        c = cal[k]["vsKodexOfficial"]
        inc = cal["incremental"][f"{k}_vs_MOM_EVENT"]
        s12 = ev[k]["summary"]["12m"]
        ex = ev[k]["exSEMI"]["12m"]
        tests[k] = {"vsKodex_full": c["full"]["annLogExcess"] > 0, "vsKodex_pre2025": c["pre2025"]["annLogExcess"] > 0,
                    "vsMom_full": inc["full"]["annLogExcess"] > 0, "vsMom_pre2025": inc["pre2025"]["annLogExcess"] > 0,
                    "events12m": s12.get("n", 0) >= 8 and s12.get("industries", 0) >= 4 and s12.get("mean", -1) > 0,
                    "exSEMI12m": ex.get("n", 0) > 0 and ex.get("mean", -1) > 0}
        tests[k]["investableEvidence"] = all(tests[k].values())
    rep["decision"] = {"tests": tests, "verdict": "INVESTABLE_EVIDENCE_EXPLORATORY" if any(t["investableEvidence"] for t in tests.values())
                       else "NO_EVIDENCE_OF_ADDED_VALUE_OVER_INDUSTRY_MOMENTUM"}
    rep["signals"] = {b: s.reset_index().assign(date=lambda x: x.date.astype(str)).round(4).to_dict("records") for b, s in sig.items()}
    Path(out).write_text(json.dumps(rep, indent=1, default=lambda o: None if o is None or (isinstance(o, float) and not np.isfinite(o)) else (float(o) if isinstance(o, (np.floating, np.integer)) else str(o)), ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:5])
