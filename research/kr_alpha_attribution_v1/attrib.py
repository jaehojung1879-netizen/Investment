"""kr-alpha-attribution-v1 -- concentration, return attribution and exposure-matched controls for the three #405 candidates.

  python attrib.py <monthly_attr.pkl> <out.json>

Imports the #405 engine, signal and rule code unchanged. The only new ledger code is `simulate_attr`, the #405 daily loop with per-name gain,
cost and terminal write-off records added; `check_ledger` requires its NAV to equal engine.simulate to 1e-12 and the gain identity to close.
"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kr_investable_alpha_construction_v1"))
import engine as E  # noqa: E402
import run as R  # noqa: E402
import strategies as S  # noqa: E402

SAMSUNG, HYNIX = S.SEMIS
SPLIT = pd.Timestamp("2025-01-01")
HEAD, SENS = "TERMINAL_TOTAL_LOSS", "TERMINAL_AT_LAST_PRICE"
QV = [("p_qual", 0.5), ("p_value", 0.5)]


# --------------------------------------------------------------------------- signals added by this study
def frame(f):
    f = f.copy()
    f["p_dp"] = S.pct(f.dpProxy)
    return f


# --------------------------------------------------------------------------- rules
def top_cw(col, q=0.3, scheme="CW"):
    def rule(f, prev):
        return S.weights(S.top(f, col, q=q), scheme, col)
    return rule


def b5(f, prev):
    x = R.screened(f, QV)
    return S.tilt(x, "p_ramom", 1.0) if len(x) else {}


def k1(f, prev):
    x = R.screened(f, QV)
    return S.weights(x, "CW") if len(x) else {}


def capped(w, cap):
    """Water-fill to at most `cap` per name, excess pro rata over names below the cap; cap becomes 1/n when n x cap < 1."""
    if not w:
        return {}
    s = pd.Series(w, dtype=float)
    s = s / s.sum()
    cap = max(cap, 1.0 / len(s))
    for _ in range(100):
        over = s > cap + 1e-15
        if not over.any():
            break
        excess = (s[over] - cap).sum()
        s[over] = cap
        under = ~over & (s < cap)
        s[under] += excess * s[under] / s[under].sum()
    return s.to_dict()


def b5_cap(cap):
    return lambda f, prev: capped(b5(f, prev), cap)


def ep_tilt(f, prev):
    return S.tilt(f, "p_ep", 1.0)


def universe_cw(f, prev):
    return S.weights(f, "CW")


# --------------------------------------------------------------------------- matched controls
def cell_of(kind, f):
    t = f.ticker.to_numpy()
    ind = f.industry.fillna("UNKNOWN").astype(str).to_numpy()
    size = f.sizeTercile.fillna(0).astype(int).astype(str).to_numpy()
    semi = np.where(t == SAMSUNG, "S:SAMSUNG", np.where(t == HYNIX, "S:HYNIX", ""))
    if kind == "SM":
        cells = np.where(semi != "", semi, "REST")
    elif kind == "IM":
        cells = ind
    elif kind == "XM":
        cells = np.where(semi != "", semi, np.char.add(np.char.add(ind.astype(str), "|"), size))
    else:
        raise ValueError(kind)
    return pd.Series(cells, index=t)


def matched(kind, f, target):
    """Candidate's weight per cell, spread over every eligible member of the cell by cap weight."""
    if not target:
        return {}
    cells = cell_of(kind, f)
    cap = pd.Series(f.marketCap.to_numpy(float), index=f.ticker.to_numpy())
    w = pd.Series(target, dtype=float)
    cw = w.groupby(cells.reindex(w.index).fillna("OUTSIDE")).sum()
    out = {}
    for c, wc in cw.items():
        members = cells.index[cells.to_numpy() == c]
        if not len(members):
            continue
        m = cap.reindex(members)
        m = m[m > 0]
        for t, v in (m / m.sum() * wc).items():
            out[t] = out.get(t, 0.0) + float(v)
    return out


def control_decisions(kind, months, decisions):
    fr = dict(months)
    return [(d, matched(kind, fr[d], w)) for d, w in decisions]


# --------------------------------------------------------------------------- ledger with attribution
def simulate_attr(panel, decisions, start, end, bound, cost_mult=1.0):
    """engine.simulate plus: P (end-of-day positions, NAV units), cost (NAV units), writeoff (NAV units per ticker), terminal events."""
    s = panel.sessions
    i0, i1 = s.searchsorted(pd.Timestamp(start)), s.searchsorted(pd.Timestamp(end), side="right") - 1
    exec_at = {}
    for d, w in decisions:
        k = s.searchsorted(pd.Timestamp(d), side="right")
        if i0 <= k <= i1:
            exec_at[k] = w
    m = len(panel.tickers)
    pos, cash = np.zeros(m), 1.0
    n = i1 - i0 + 1
    P = np.zeros((n, m))
    nav, costs_nav, turns = np.zeros(n), np.zeros(n), np.zeros(n)
    writeoff = np.zeros(m)
    terminal = []
    for r, i in enumerate(range(i0, i1 + 1)):
        if i > i0:
            pos = pos * (1.0 + panel.ret[i])
        for j in np.nonzero((panel.terminal == i) & (pos != 0))[0]:
            total = pos.sum() + cash
            terminal.append({"ticker": panel.tickers[j], "date": str(s[i].date()), "weight": float(pos[j] / total)})
            if bound == "TERMINAL_AT_LAST_PRICE":
                cash += pos[j]
            else:
                writeoff[j] += pos[j]
            pos[j] = 0.0
        if i in exec_at:
            total = pos.sum() + cash
            cur_w = pos / total if total > 0 else pos * 0
            tw = np.zeros(m)
            for t, w in exec_at[i].items():
                tw[panel.col[t]] = w
            frozen = np.array([not panel.tradable(i, j) for j in range(m)]) & ((cur_w > 0) | (tw > 0))
            tw[frozen] = cur_w[frozen]
            free_target, free_cap = tw[~frozen].sum(), 1.0 - cur_w[frozen].sum()
            want = min(free_target, max(free_cap, 0.0))
            if free_target > 0:
                tw[~frozen] *= want / free_target
            d = tw - cur_w
            buys, sells = d[d > 0].sum(), -d[d < 0].sum()
            cost = cost_mult * (buys * E.BUY_BPS + sells * (E.SELL_BPS + E.sell_tax_bps(s[i].date()))) / 1e4
            turns[r] = (buys + sells) / 2.0
            costs_nav[r] = total * cost
            new_total = total * (1.0 - cost)
            pos = tw * new_total
            cash = new_total - pos.sum()
        P[r] = pos
        nav[r] = pos.sum() + cash
    idx = s[i0:i1 + 1]
    gains = np.zeros((n, m))
    gains[1:] = P[:-1] * panel.ret[i0 + 1:i1 + 1]
    return {"nav": pd.Series(nav, idx), "P": P, "gains": gains, "costNav": pd.Series(costs_nav, idx), "writeoff": writeoff,
            "terminal": terminal, "turnover": pd.Series(turns, idx), "idx": idx}


def check_ledger(panel, decisions, start, end, bound, sim):
    ref = E.simulate(panel, decisions, start, end, bound)["nav"]
    gap = float(np.max(np.abs(ref.to_numpy() - sim["nav"].to_numpy())))
    ident = float(sim["nav"].iloc[-1] - 1.0 - (sim["gains"].sum() - sim["costNav"].sum() - sim["writeoff"].sum()))
    if gap > 1e-12 or abs(ident) > 1e-9:
        raise SystemExit(f"LEDGER_MISMATCH navGap={gap} identity={ident}")
    return {"maxNavGapVsEngine": gap, "gainIdentityResidual": ident}


# --------------------------------------------------------------------------- statistics
def logex(a, b, block=252, n=2000, seed=7):
    """Annualised log excess of wealth path a over b on their common sessions, with a daily moving-block bootstrap interval."""
    ix = a.index.intersection(b.index)
    a, b = a.reindex(ix), b.reindex(ix)
    x = (np.log(a / a.shift(1)) - np.log(b / b.shift(1))).dropna().to_numpy()
    days = len(x)
    if days < 2 * block:
        return None
    L = float(x.mean() * 252)
    rng = np.random.default_rng(seed)
    k = int(np.ceil(days / block))
    starts = rng.integers(0, days - block + 1, size=(n, k))
    idx = (starts[:, :, None] + np.arange(block)).reshape(n, -1)[:, :days]
    boot = x[idx].mean(axis=1) * 252
    lo, hi = np.percentile(boot, [2.5, 97.5])
    ca = (a.iloc[-1] / a.iloc[0]) ** (252 / days) - 1
    cb = (b.iloc[-1] / b.iloc[0]) ** (252 / days) - 1
    return {"annLogExcess": L, "ci95": [float(lo), float(hi)], "relativeCagr": float(np.expm1(L)), "relativeCagrCi95": [float(np.expm1(lo)), float(np.expm1(hi))],
            "cagrDifferenceReference": float(ca - cb), "sessions": days, "check_relCagrEqualsRatio": float(abs(np.expm1(L) - ((1 + ca) / (1 + cb) - 1)))}


def sub(nav, a=None, b=None):
    x = nav
    if a is not None:
        x = x[x.index >= a]
    if b is not None:
        x = x[x.index < b]
    return x / x.iloc[0]


def splits(a, b):
    return {"full": logex(a, b), "pre2025": logex(sub(a, b=SPLIT), sub(b, b=SPLIT)), "from2025": logex(sub(a, SPLIT), sub(b, SPLIT), block=63)}


# --------------------------------------------------------------------------- descriptions
def concentration(decisions, months, names):
    fr = dict(months)
    rows = []
    for d, w in decisions:
        f = fr[d]
        ws = pd.Series(w, dtype=float)
        size = f.set_index("ticker").sizeTercile
        rows.append({"date": str(pd.Timestamp(d).date()), "samsung": float(w.get(SAMSUNG, 0.0)), "hynix": float(w.get(HYNIX, 0.0)),
                     "samsungHeld": SAMSUNG in w and w[SAMSUNG] > 0, "hynixHeld": HYNIX in w and w[HYNIX] > 0, "names": int((ws > 0).sum()),
                     "maxWeight": float(ws.max()) if len(ws) else 0.0, "maxName": names.get(ws.idxmax(), ws.idxmax()) if len(ws) else None,
                     "effectiveNames": float(1 / (ws ** 2).sum()) if len(ws) else 0.0,
                     "weightedSizeTercile": float((ws * size.reindex(ws.index)).sum() / ws.sum()) if len(ws) else None})
    df = pd.DataFrame(rows)
    df["semis"] = df.samsung + df.hynix
    pre = pd.to_datetime(df.date) < SPLIT

    def agg(x):
        return {"meanSemis": float(x.semis.mean()), "maxSemis": float(x.semis.max()), "meanSamsung": float(x.samsung.mean()), "meanHynix": float(x.hynix.mean()),
                "samsungHeldShare": float(x.samsungHeld.mean()), "hynixHeldShare": float(x.hynixHeld.mean()), "meanNames": float(x.names.mean()),
                "meanEffectiveNames": float(x.effectiveNames.mean()), "meanMaxWeight": float(x.maxWeight.mean()), "maxMaxWeight": float(x.maxWeight.max()),
                "meanWeightedSizeTercile": float(x.weightedSizeTercile.mean())}
    return {"full": agg(df), "pre2025": agg(df[pre]), "from2025": agg(df[~pre]), "monthly": df.to_dict("records")}


def contribution(sim, panel, names, top=10):
    """Gross price contribution per name in NAV units, and as a share of each period's starting NAV."""
    idx, G = sim["idx"], sim["gains"]
    out = {}
    for label, mask in (("full", np.ones(len(idx), bool)), ("pre2025", idx < SPLIT), ("from2025", idx >= SPLIT)):
        if not mask.any():
            continue
        first = np.argmax(mask)
        nav0 = sim["nav"].iloc[first - 1] if first > 0 else 1.0
        g = G[mask].sum(axis=0) / nav0
        s = pd.Series(g, index=panel.tickers)
        total = float(s.sum())
        cost = float(sim["costNav"][mask].sum() / nav0)
        out[label] = {"grossPriceReturnFromNames": total, "costs": cost, "samsung": float(s[SAMSUNG]), "hynix": float(s[HYNIX]),
                      "semisShareOfGross": float((s[SAMSUNG] + s[HYNIX]) / total) if total else None,
                      "top": [{"ticker": t, "name": names.get(t, t), "contribution": float(v)} for t, v in s.sort_values(ascending=False).head(top).items()],
                      "bottom": [{"ticker": t, "name": names.get(t, t), "contribution": float(v)} for t, v in s.sort_values().head(5).items()]}
    out["writeoffNav"] = float(sim["writeoff"].sum())
    return out


def industry_active(decisions, ref_decisions, months):
    fr = dict(months)
    rows = []
    for (d, w), (_, wu) in zip(decisions, ref_decisions):
        ind = fr[d].set_index("ticker").industry.fillna("UNKNOWN")
        a = pd.Series(w, dtype=float).groupby(ind).sum()
        u = pd.Series(wu, dtype=float).groupby(ind).sum()
        rows.append(a.sub(u, fill_value=0))
    df = pd.DataFrame(rows).fillna(0).mean()
    return {k: round(float(v), 4) for k, v in df.sort_values().items() if abs(v) >= 0.01}


# --------------------------------------------------------------------------- study
class Book:
    def __init__(self, ctx, name, decisions, cost_paths=True, keep=False):
        self.name, self.decisions = name, decisions
        self.sims = {b: simulate_attr(ctx.panel, decisions, ctx.start, ctx.end, b) for b in (HEAD, SENS)}
        for b, sim in self.sims.items():
            if not (keep and b == HEAD):
                sim.pop("P"), sim.pop("gains")
        self.nav = {b: s["nav"] for b, s in self.sims.items()}
        if cost_paths:
            self.nav2 = simulate_attr(ctx.panel, decisions, ctx.start, ctx.end, HEAD, 2.0)["nav"]

    def metrics(self, ctx):
        s = self.sims[HEAD]
        m = E.metrics(s["nav"], ctx.kodex, None, None, s["turnover"], None, s["costNav"] / s["nav"].shift(1).fillna(1.0))
        keep = ("cagr", "benchCagr", "wealth", "mdd", "benchMdd", "sharpe", "sortino", "trackingError", "relMdd", "longestRelUnderwaterYears",
                "rolling12m", "annualTurnover", "annualCostDrag")
        return {k: m[k] for k in keep}


def break_even(cand, comp, kodex=False):
    l1 = logex(cand.nav[HEAD], comp if kodex else comp.nav[HEAD])
    l2 = logex(cand.nav2, comp if kodex else comp.nav2)
    if l1 is None or l2 is None:
        return None
    e1, e2 = l1["annLogExcess"], l2["annLogExcess"]
    slope = e1 - e2
    return (1 + e1 / slope) if slope > 0 and e1 > 0 else (0.0 if e1 <= 0 else None)


class Ctx:
    def __init__(self, data, ex_semis):
        self.monthly, self.prices, self.names = data["monthly"], data["prices"], data["names"]
        months = [(d, frame(f)) for d, f in R.months_of(self.monthly, ex_semis)]
        sessions = self.prices[R.BENCH].index
        self.panel = E.Panel({t: f for t, f in self.prices.items() if t != R.BENCH}, sessions, "2026-09-14")
        self.start, self.end = R.primary_start(months), pd.Timestamp("2026-09-14")
        self.months = [(d, f) for d, f in months if d >= self.start]
        self.books = {}
        u = self.add("U_CW", S.book(self.months, universe_cw))
        idx = u.nav[HEAD].index
        k = self.prices[R.BENCH]["Close"].reindex(idx)
        self.kodex = k / k.iloc[0]
        o = data["kodexOfficial"].reindex(idx)
        if o.isna().any():
            raise SystemExit(f"OFFICIAL_KODEX_MISSING_SESSIONS {int(o.isna().sum())}")
        self.kodex_official = o / o.iloc[0]

    def add(self, name, decisions, cost_paths=True, keep=False):
        b = Book(self, name, decisions, cost_paths, keep)
        self.books[name] = b
        return b

    def full(self, name, rule):
        """A candidate plus its SM, IM and XM controls and every comparison the protocol registers."""
        dec = S.book(self.months, rule)
        c = self.add(name, dec, keep=True)
        ctrl = {k: self.add(f"{name}__{k}", control_decisions(k, self.months, dec)) for k in ("SM", "IM", "XM")}
        u = self.books["U_CW"]
        out = {"metrics": c.metrics(self), "ledgerCheck": check_ledger(self.panel, dec, self.start, self.end, HEAD, c.sims[HEAD]),
               "concentration": concentration(dec, self.months, self.names),
               "contribution": contribution(c.sims[HEAD], self.panel, self.names),
               "terminalEventsHeld": c.sims[HEAD]["terminal"],
               "industryActiveVsUniverse": industry_active(dec, u.decisions, self.months),
               "controlConcentration": {k: concentration(b.decisions, self.months, self.names)["full"] for k, b in ctrl.items()}}
        cmp_ = {}
        for bound in (HEAD, SENS):
            a = c.nav[bound]
            cmp_[bound] = {"vsKodexReplay": splits(a, self.kodex), "vsKodexOfficial": splits(a, self.kodex_official), "vsUniverseCW": splits(a, u.nav[bound]),
                           "vsSM": splits(a, ctrl["SM"].nav[bound]), "vsIM": splits(a, ctrl["IM"].nav[bound]), "vsXM": splits(a, ctrl["XM"].nav[bound]),
                           "SMvsUniverse": splits(ctrl["SM"].nav[bound], u.nav[bound]), "XMvsSM": splits(ctrl["XM"].nav[bound], ctrl["SM"].nav[bound]),
                           "IMvsUniverse": splits(ctrl["IM"].nav[bound], u.nav[bound])}
        out["comparisons"] = cmp_
        out["breakEvenCostMultiple"] = {"vsKodexReplay": break_even(c, self.kodex, True), "vsKodexOfficial": break_even(c, self.kodex_official, True),
                                        "vsUniverseCW": break_even(c, u), "vsXM": break_even(c, ctrl["XM"])}
        out["controlMetrics"] = {k: b.metrics(self) for k, b in ctrl.items()}
        c.sims[HEAD].pop("P"), c.sims[HEAD].pop("gains")
        return out

    def simple(self, name, rule):
        dec = S.book(self.months, rule)
        c = self.add(name, dec, cost_paths=False)
        u = self.books["U_CW"]
        return {"metrics": c.metrics(self), "vsUniverseCW": {b: splits(c.nav[b], u.nav[b]) for b in (HEAD, SENS)},
                "vsKodexReplay": splits(c.nav[HEAD], self.kodex), "vsKodexOfficial": splits(c.nav[HEAD], self.kodex_official),
                "concentration": concentration(dec, self.months, self.names)["full"], "terminalEventsHeld": c.sims[HEAD]["terminal"]}


CANDIDATES = {"C1_OCFP_TOP30_CW": top_cw("p_ocfp"), "C2_B5_QV_RAMOM_TILT": b5, "C3_EP_TILT_K1": ep_tilt}
B5_VARIANTS = {"K1_QV_HALF_CW": k1, "B5_CAP10": b5_cap(0.10), "B5_CAP20": b5_cap(0.20)}
PEERS = {"PEER_BM_TOP30_CW": top_cw("p_bm"), "PEER_EP_TOP30_CW": top_cw("p_ep"), "PEER_DP_PROXY_TOP30_CW": top_cw("p_dp"),
         "PEER_ROA_TOP30_CW": top_cw("p_qual")}
OCFP_WEIGHTING = {"OCFP_TOP30_EW": top_cw("p_ocfp", 0.3, "EW"), "OCFP_TOP10_EW": top_cw("p_ocfp", 0.1, "EW"), "OCFP_TOP10_CW": top_cw("p_ocfp", 0.1, "CW")}


def target_book(ctx, rule, name):
    d, f = ctx.months[-1]
    w = rule(f, {})
    fi = f.set_index("ticker")
    rows = [{"ticker": t, "name": ctx.names.get(t, t), "weight": round(float(v), 4), "industry": fi.industry.get(t),
             "ocfpPct": None if pd.isna(fi.p_ocfp.get(t)) else round(float(fi.p_ocfp.get(t)), 3),
             "valuePct": None if pd.isna(fi.p_value.get(t)) else round(float(fi.p_value.get(t)), 3),
             "roaPct": None if pd.isna(fi.p_qual.get(t)) else round(float(fi.p_qual.get(t)), 3),
             "raMomPct": None if pd.isna(fi.p_ramom.get(t)) else round(float(fi.p_ramom.get(t)), 3),
             "epPct": None if pd.isna(fi.p_ep.get(t)) else round(float(fi.p_ep.get(t)), 3)} for t, v in sorted(w.items(), key=lambda kv: -kv[1])]
    return {"book": name, "decisionDate": str(pd.Timestamp(d).date()), "executionRule": "next KR session close", "names": len(rows),
            "semisWeight": round(float(w.get(SAMSUNG, 0) + w.get(HYNIX, 0)), 4), "holdings": rows}


def main(src, out):
    data = pickle.loads(Path(src).read_bytes())
    rep = {"studyId": "kr-alpha-attribution-v1", "evidenceClass": "POST_OUTCOME_EXPLORATORY_ATTRIBUTION_ON_EXPOSED_KR_HISTORY",
           "protocolSha256": __import__("hashlib").sha256((HERE / "protocol.json").read_bytes()).hexdigest(), "headlineBound": HEAD}
    ctx = Ctx(data, False)
    rep["window"] = [str(ctx.start.date()), "2026-09-14"]
    u = ctx.books["U_CW"]
    rep["universe"] = {"metrics": u.metrics(ctx), "vsKodexReplay": splits(u.nav[HEAD], ctx.kodex), "vsKodexOfficial": splits(u.nav[HEAD], ctx.kodex_official),
                       "concentration": concentration(u.decisions, ctx.months, ctx.names)["full"]}
    rep["kodexReconciliation"] = {"replayVsOfficial": splits(ctx.kodex, ctx.kodex_official),
                                  "annual": {str(y): {"replay": float(g.iloc[-1] / g.iloc[0] - 1), "official": float(o.iloc[-1] / o.iloc[0] - 1)}
                                             for (y, g), (_, o) in zip(ctx.kodex.groupby(ctx.kodex.index.year), ctx.kodex_official.groupby(ctx.kodex_official.index.year))},
                                  "officialDefinition": data["kodexOfficialDefinition"]}
    rep["candidates"] = {n: ctx.full(n, r) for n, r in CANDIDATES.items()}
    rep["b5Variants"] = {n: ctx.full(n, r) for n, r in B5_VARIANTS.items()}
    rep["ocfpPeers"] = {n: ctx.full(n, r) for n, r in PEERS.items()}
    rep["ocfpWeighting"] = {n: ctx.simple(n, r) for n, r in OCFP_WEIGHTING.items()}
    rep["targets"] = {n: target_book(ctx, r, n) for n, r in {**CANDIDATES, "B5_CAP10": B5_VARIANTS["B5_CAP10"], "K1_QV_HALF_CW": k1}.items()}
    ex = Ctx(data, True)
    ue = ex.books["U_CW"]
    rep["exSemis"] = {"universeVsKodexReplay": splits(ue.nav[HEAD], ex.kodex)}
    for n, r in {**CANDIDATES, **B5_VARIANTS, **PEERS}.items():
        b = ex.add(n, S.book(ex.months, r), cost_paths=False)
        rep["exSemis"][n] = {"vsUniverseCWexSemis": {bd: splits(b.nav[bd], ue.nav[bd]) for bd in (HEAD, SENS)},
                             "vsKodexReplay": splits(b.nav[HEAD], ex.kodex), "vsKodexOfficial": splits(b.nav[HEAD], ex.kodex_official),
                             "metrics": b.metrics(ex)}
    rep["retention"] = retention(rep)
    rep["booksSimulated"] = len(ctx.books) + len(ex.books)
    Path(out).write_text(json.dumps(rep, indent=1, default=float, ensure_ascii=False))


def retention(rep):
    out = {}
    for n, v in {**rep["candidates"], **rep["b5Variants"]}.items():
        c = v["comparisons"][HEAD]
        xm, pre = c["vsXM"]["full"]["annLogExcess"], c["vsXM"]["pre2025"]["annLogExcess"]
        exs = rep["exSemis"][n]["vsUniverseCWexSemis"][HEAD]["full"]["annLogExcess"]
        be = v["breakEvenCostMultiple"]["vsXM"]
        tests = {"vsXM_full_gt0": xm > 0, "vsXM_pre2025_gt0": pre > 0, "exSemis_vsUniverse_gt0": exs > 0, "breakEvenVsXM_ge2": be is not None and be >= 2}
        out[n] = {"tests": tests, "values": {"vsXM": xm, "vsXMpre2025": pre, "exSemisVsUniverse": exs, "breakEvenVsXM": be}, "retained": all(tests.values())}
    return out


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
