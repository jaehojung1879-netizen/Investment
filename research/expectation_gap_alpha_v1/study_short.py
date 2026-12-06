"""expectation-gap-alpha-v1 short side -- negative predictability as information. Implements protocol-short-side.json.

  python study_short.py <monthly_attr.pkl> <inputs.pkl> <prelim.jsonl.gz> <out.json> [--states-only]

--states-only builds signals and their counts only (no forward price, no outcome).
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
sys.path.insert(0, str(HERE))
import study as X  # noqa: E402  parent study: PIT states, #408 module S

S, A, E, R = X.S, X.A, X.E, X.R
ROOT = X.ROOT
PROTOCOL = json.loads((HERE / "protocol-short-side.json").read_text())
BT = {t for spec in X.BASKETS.values() for t in spec["tickers"]}
BANS = [(pd.Timestamp("2020-03-16"), pd.Timestamp("2021-05-02")), (pd.Timestamp("2023-11-05"), pd.Timestamp("2025-03-31"))]
FEES = PROTOCOL["implementations"]["shortCosts"]["borrowFeeGridAnnual"]
FEE0 = PROTOCOL["implementations"]["shortCosts"]["borrowFeeHeadline"]
MIN_MEMBERS = 3
H = X.H


def banned(d):
    return any(a <= pd.Timestamp(d) <= b for a, b in BANS)


# --------------------------------------------------------------------------- groups
def group_defs(months):
    inds = sorted({g for _, f in months for g in f.industry.dropna().unique()} - {"FINANCIALS"})
    defs = {}
    for g in inds:
        def fn(f, g=g):
            m = f[(f.industry == g) & ~f.ticker.isin(BT)]
            return m if len(m) >= MIN_MEMBERS else m.iloc[0:0]
        defs[g] = fn
    return defs


def basket_defs():
    return {b: (lambda f, tk=spec["tickers"]: S.members(f, tk)) for b, spec in X.BASKETS.items()}


def capw(m):
    return (m.set_index("ticker").marketCap / m.marketCap.sum()).to_dict() if len(m) else {}


# --------------------------------------------------------------------------- signals
def signals(defs, months, closes, qf, qtab):
    dates = [pd.Timestamp(d) for d, _ in months]
    out = {}
    for g, fn in defs.items():
        st = X.states_series(qf, months, fn)
        rows = []
        for d, f in months:
            mem = fn(f)
            bk = S.window_return(closes, mem, d) if len(mem) else np.nan
            uni = S.window_return(closes, f, d)
            oy, ql, _ = S.opyoy(qtab, mem, d)
            rows.append({"date": d, "p6": bk - uni if np.isfinite(bk) and np.isfinite(uni) else np.nan, "opyoy": oy, "quarter": ql, "x3": np.nan,
                         "members": len(mem)})
        sig = pd.DataFrame(rows).set_index("date")
        n1 = np.zeros(len(dates), bool)
        ev = []
        for d in S.turn_events(sig, "FUND"):
            k = dates.index(pd.Timestamp(d))
            if pd.notna(sig.p6.iloc[k]) and sig.p6.iloc[k] <= 0:
                ev.append(pd.Timestamp(d))
                n1[k:k + 12] = True
        n1 &= (sig.members.to_numpy() > 0)
        num = {c: pd.to_numeric(st[c], errors="coerce") for c in ("margin", "marginMedian", "capexIntensity", "capexMedian", "revGrowth")}
        mg, mgm, cx, cxm, rg = num["margin"], num["marginMedian"], num["capexIntensity"], num["capexMedian"], num["revGrowth"]
        defined2 = mg.notna() & mgm.notna() & cx.notna() & cxm.notna()
        n2 = (defined2 & (mg < mgm) & (cx > cxm)).to_numpy()
        defined3 = (st.gapClass != "UNDEFINED") & rg.notna() & sig.p6.notna().to_numpy()
        n3 = (defined3 & (st.gapClass == "RICH") & (rg < 0) & (sig.p6.to_numpy() < 0)).to_numpy()
        out[g] = {"N1": n1, "N2": n2, "N3": n3, "N1events": ev, "def2": defined2.to_numpy(), "def3": defined3.to_numpy(),
                  "members": sig.members.to_numpy(), "p6": sig.p6.to_numpy()}
    return out


def onsets(active, dates, refractory=12):
    ev, last = [], -10 ** 9
    for k in range(len(active)):
        if active[k] and (k < 3 or not active[max(0, k - 3):k].any()) and k - last >= refractory:
            ev.append(dates[k])
            last = k
    return ev


# --------------------------------------------------------------------------- engines
def group_daily(ctx, months, fn, bound, sessions):
    dec = [(d, capw(fn(f))) for d, f in months]
    sim = A.simulate_attr(ctx.panel, dec, ctx.start, ctx.end, bound)
    return sim["nav"].pct_change().fillna(0.0).reindex(sessions).fillna(0.0)


def relative_value(sessions, dates, flagged, gret, kret, fee):
    """Long 1.0 KODEX + short 1.0 equal-weighted across flagged groups, per unit of capital. Bans: no open/increase."""
    execs = {sessions.searchsorted(d, side="right"): k for k, d in enumerate(dates)}
    nav, L, V = 1.0, 1.0, {}
    navs, active = [], []
    for i, d in enumerate(sessions):
        if i > 0:
            rk = kret.iloc[i]
            pnl = L * rk - sum(v * gret[g].iloc[i] for g, v in V.items()) - sum(V.values()) * fee / 252
            nav += pnl
            L *= 1 + rk
            V = {g: v * (1 + gret[g].iloc[i]) for g, v in V.items()}
        if i in execs:
            k = execs[i]
            want = flagged[k]
            if banned(d):
                tgt = {g: V[g] / nav for g in V if g in want}           # hold existing, never open or increase
            else:
                tgt = {g: 1.0 / len(want) for g in want} if want else {}
            cost = 0.0
            for g in set(tgt) | set(V):
                dv = tgt.get(g, 0.0) * nav - V.get(g, 0.0)
                cost += (dv * (E.SELL_BPS + E.sell_tax_bps(d.date())) if dv > 0 else -dv * E.BUY_BPS) / 1e4
            dl = nav - L
            cost += abs(dl) * (E.BUY_BPS if dl > 0 else E.SELL_BPS) / 1e4
            nav -= cost
            L = nav
            V = {g: w * nav for g, w in tgt.items() if w > 0}
        navs.append(nav)
        active.append(bool(V))
    return pd.Series(navs, index=sessions), float(np.mean(active))


def pure_overlay(sessions, dates, flagged, gret, kret, fee, cash_ret):
    """The pair alone: capital earns cash; while shorts are on, long KODEX and short the flagged groups in equal notional (1.0 each)
    are added on top (zero rebate). Flat (cash only) when nothing is flagged or a ban blocks opening."""
    execs = {sessions.searchsorted(d, side="right"): k for k, d in enumerate(dates)}
    nav, L, V = 1.0, 0.0, {}
    navs = []
    for i, d in enumerate(sessions):
        if i > 0:
            pnl = nav * cash_ret.iloc[i] + L * kret.iloc[i] - sum(v * gret[g].iloc[i] for g, v in V.items()) - sum(V.values()) * fee / 252
            nav += pnl
            L *= 1 + kret.iloc[i]
            V = {g: v * (1 + gret[g].iloc[i]) for g, v in V.items()}
        if i in execs:
            want = flagged[execs[i]]
            tgt = {g: V[g] / nav for g in V if g in want} if banned(d) else ({g: 1.0 / len(want) for g in want} if want else {})
            cost = 0.0
            for g in set(tgt) | set(V):
                dv = tgt.get(g, 0.0) * nav - V.get(g, 0.0)
                cost += (dv * (E.SELL_BPS + E.sell_tax_bps(d.date())) if dv > 0 else -dv * E.BUY_BPS) / 1e4
            lt = sum(tgt.values()) * nav
            dl = lt - L
            cost += abs(dl) * (E.BUY_BPS if dl > 0 else E.SELL_BPS) / 1e4
            nav -= cost
            V = {g: w * nav for g, w in tgt.items() if w > 0}
            L = sum(V.values())
        navs.append(nav)
    return pd.Series(navs, index=sessions)


def underweight(ctx, months, defs, flagged_by_k, bound):
    dec_u, dec_x = [], []
    for k, (d, f) in enumerate(months):
        dec_u.append((d, capw(f)))
        drop = set()
        for g in flagged_by_k[k]:
            drop |= set(defs[g](f).ticker)
        dec_x.append((d, capw(f[~f.ticker.isin(drop)])))
    u = A.simulate_attr(ctx.panel, dec_u, ctx.start, ctx.end, bound)["nav"]
    x = A.simulate_attr(ctx.panel, dec_x, ctx.start, ctx.end, bound)["nav"]
    return u, x


def window(nav, start):
    v = nav[nav.index >= start]
    return v / v.iloc[0]


def absolute(nav, kodex):
    m = E.metrics(nav, kodex, None, None, pd.Series(0.0, nav.index), None, pd.Series(0.0, nav.index))
    r21 = nav / nav.shift(21) - 1
    return {"cagr": m["cagr"], "mdd": m["mdd"], "worst21SessionReturn": float(r21.min()), "kodexCagr": m["benchCagr"], "kodexMdd": m["benchMdd"]}


def ev_summary(rows, lab_key="logExcess"):
    out = {}
    for lab in list(H) + ["toEnd"]:
        x = np.array([r["out"][lab][lab_key] for r in rows if r["out"].get(lab)])
        if not len(x):
            out[lab] = {"n": 0}
            continue
        b = np.random.default_rng(7).choice(x, size=(2000, len(x))).mean(axis=1)
        out[lab] = {"n": int(len(x)), "groups": len({r["group"] for r in rows if r["out"].get(lab)}), "mean": float(x.mean()),
                    "median": float(np.median(x)), "shareNegative": float((x < 0).mean()), "ci95": [float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))]}
    return out


# --------------------------------------------------------------------------- main
def main(src, inp_path, prelim_path, out, states_only=False):
    data = pickle.loads(Path(src).read_bytes())
    inp = pickle.loads(Path(inp_path).read_bytes())
    prices = data["prices"]
    closes = {t: p["Close"] for t, p in prices.items()}
    months = [(d, f) for d, f in R.months_of(data["monthly"])]
    dates = [pd.Timestamp(d) for d, _ in months]
    sessions_all = prices[R.BENCH].index
    qf = X.quarter_fields(inp.accounting)
    corp = {str(r["corpCode"]).zfill(8): t for t, recs in inp.accounting.items() for r in recs}
    formal = S.formal_quarters(inp.accounting)
    prelim = S.prelim_quarters(pd.read_json(prelim_path, lines=True), corp, sessions_all)
    qtab, _ = S.combined_quarters(formal, prelim)
    samples = {"HOLDOUT": group_defs(months), "GENERATING": basket_defs()}
    sig = {s: signals(d, months, closes, qf, qtab) for s, d in samples.items()}
    rep = {"studyId": PROTOCOL["studyId"], "evidenceClass": PROTOCOL["evidenceClass"],
           "protocolSha256": hashlib.sha256((HERE / "protocol-short-side.json").read_bytes()).hexdigest(), "groups": {s: sorted(d) for s, d in samples.items()}}
    starts = {}
    for s in samples:
        for n, key in (("N2", "def2"), ("N3", "def3")):
            cnt = [sum(bool(v[key][k]) for v in sig[s].values()) for k in range(len(dates))]
            k0 = next((k for k, c in enumerate(cnt) if c >= 5), None)
            starts[(s, n)] = k0
        starts[(s, "N1")] = 0
    rep["counts"] = {s: {n: {"activeGroupMonths": int(sum(v[n].sum() for v in sig[s].values())),
                             "groupsEverActive": int(sum(v[n].any() for v in sig[s].values())),
                             "windowStart": None if starts[(s, n)] is None else str(dates[starts[(s, n)]].date()),
                             "n1Events": int(sum(len(v["N1events"]) for v in sig[s].values())) if n == "N1" else None}
                         for n in ("N1", "N2", "N3")} for s in samples}
    if states_only:
        Path(out).write_text(json.dumps(X._clean(rep), ensure_ascii=False, indent=1))
        return rep

    # ---------------- outcomes
    ctx = S.Ctx()
    ctx.panel = E.Panel({t: f for t, f in prices.items() if t != R.BENCH}, sessions_all, "2026-09-14")
    ctx.start, ctx.end = dates[0], pd.Timestamp("2026-09-14")
    sessions = ctx.panel.sessions[(ctx.panel.sessions >= ctx.start) & (ctx.panel.sessions <= ctx.end)]
    off = data["kodexOfficial"].reindex(sessions)
    if off.isna().any():
        raise SystemExit("OFFICIAL_KODEX_MISSING")
    kodex = off / off.iloc[0]
    kret = kodex.pct_change().fillna(0.0)
    fr = dict(months)
    rates = json.loads((ROOT / "data/bok-policy-rates.json").read_text())["events"]
    rs = pd.Series({pd.Timestamp(e["date"]): e["annualRatePct"] / 100 for e in rates}).sort_index()
    cash_ret = rs.reindex(sessions.union(rs.index)).ffill().reindex(sessions).shift(1).fillna(rs.iloc[0]) / 252
    cash_ret.iloc[0] = 0.0
    cash = (1 + cash_ret).cumprod()

    res = {}
    for s, defs in samples.items():
        gret = {b: {g: group_daily(ctx, months, fn, b, sessions) for g, fn in defs.items()} for b in (A.SENS, A.HEAD)}
        res[s] = {}
        for n in ("N1", "N2", "N3"):
            k0 = starts[(s, n)]
            if k0 is None:
                res[s][n] = {"status": "NOT_EVALUABLE_COVERAGE"}
                continue
            flagged = [sorted(g for g in defs if sig[s][g][n][k]) for k in range(len(dates))]
            e0 = sessions[sessions.searchsorted(dates[k0], side="right")]
            kw = window(kodex, e0)
            r = {"windowStart": str(e0.date()), "activeMonthsShare": float(np.mean([bool(x) for x in flagged[k0:]])),
                 "meanFlaggedGroups": float(np.mean([len(x) for x in flagged[k0:]]))}
            # S3 relative value
            s3 = {}
            for fee in FEES:
                nav, act = relative_value(sessions, dates, flagged, gret[A.SENS], kret, fee)
                w = window(nav, e0)
                s3[f"fee{int(fee * 100)}pct"] = {"absolute": absolute(w, kw), "vsKodex": A.splits(w, kw), "vsCash": A.logex(w, window(cash, e0)),
                                                 "shortActiveSessionShare": act}
            for fee in FEES:
                po = window(pure_overlay(sessions, dates, flagged, gret[A.SENS], kret, fee, cash_ret), e0)
                cw = window(cash, e0)
                s3[f"fee{int(fee * 100)}pct"]["pureOverlayVsCash"] = A.splits(po, cw)
                s3[f"fee{int(fee * 100)}pct"]["pureOverlayAbsolute"] = absolute(po, kw)
            nav_h, _ = relative_value(sessions, dates, flagged, gret[A.HEAD], kret, FEE0)
            s3["fee3pct_shortTotalLossSensitivity"] = {"vsKodex": A.logex(window(nav_h, e0), kw)}
            r["S3_relativeValue"] = s3
            # S2 underweight
            u, x = underweight(ctx, months, defs, flagged, A.HEAD)
            uw, xw = window(u.reindex(sessions).ffill(), e0), window(x.reindex(sessions).ffill(), e0)
            r["S2_underweight"] = {"vsTop120CW": A.splits(xw, uw), "vsKodex": A.splits(xw, kw), "top120CWvsKodex": A.logex(uw, kw),
                                   "absolute": absolute(xw, kw)}
            # events
            rows = []
            for g in defs:
                evd = sig[s][g]["N1events"] if n == "N1" else onsets(sig[s][g][n], dates)
                for d in evd:
                    if d < dates[k0]:
                        continue
                    w = capw(defs[g](fr[d]))
                    if not w:
                        continue
                    e = {"group": g, "date": str(d.date()), "_w": w}
                    o = X.event_out(e, closes, kodex, sessions)
                    rows.append({"group": g, "date": e["date"], "out": o})
            r["events"] = {"totalLossBound": ev_summary(rows), "lastPriceBound": ev_summary(rows, "logExcessAtLastPrice"), "list": rows}
            res[s][n] = r
    rep["results"] = res
    rep["cashCagrReference"] = float((cash.iloc[-1] / cash.iloc[0]) ** (252 / (len(cash) - 1)) - 1)

    # decision
    dec = {}
    for n in ("N1", "N2", "N3"):
        h, gsamp = res["HOLDOUT"].get(n, {}), res["GENERATING"].get(n, {})
        if "S3_relativeValue" not in h:
            dec[n] = {"verdict": "NOT_EVALUABLE"}
            continue
        key = "pureOverlayVsCash"
        v = h["S3_relativeValue"]["fee3pct"][key]
        t1 = bool(v["full"]["ci95"][0] > 0)
        pre, post = v["pre2025"], v["from2025"]
        t2 = bool((pre is None or pre["annLogExcess"] > 0) and (post is None or post["annLogExcess"] > 0)
                  and "S3_relativeValue" in gsamp and gsamp["S3_relativeValue"]["fee3pct"][key]["full"]["annLogExcess"] > 0)
        e12 = h["events"]["lastPriceBound"]["12m"]
        t3 = bool(e12.get("n", 0) > 0 and e12["mean"] < 0 and e12["ci95"][1] < 0)
        gen_ok = "S3_relativeValue" in gsamp and gsamp["S3_relativeValue"]["fee3pct"][key]["full"]["annLogExcess"] > 0
        sr1 = h["S3_relativeValue"]["fee3pct"]["vsKodex"]["full"]
        verdict = "SUPPORTED_DEVELOPMENT" if (t1 and t2 and t3) else ("GENERATING_SAMPLE_ONLY" if gen_ok else "NOT_SUPPORTED")
        dec[n] = {"T1_holdoutOverlayLowerBoundAboveZero": t1, "T2_signConsistency": t2, "T3_holdoutEvent12mNegative": t3, "verdict": verdict,
                  "withdrawnSR1Reading_capitalPathVsKodex": {"annLogExcess": sr1["annLogExcess"], "ci95": sr1["ci95"]}}
    rep["decision"] = dec
    Path(out).write_text(json.dumps(X._clean(rep), ensure_ascii=False, indent=1))
    return rep


if __name__ == "__main__":
    main(*sys.argv[1:5], states_only="--states-only" in sys.argv)
