"""SAT-01 scoring: returns, opportunity cost, nulls, breakeven accuracy.

Reads the decision files written (and hashed) before any outcome, plus sealed
prices. Every statistic here is one of the LOCK's; anything else is labelled
descriptive in the report.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.qqq_satellite_evidence_v1 import data as D

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
COST = 0.0008
SLOT, CORE = 0.04, 0.80
RULES = ("I", "C", "P")
FIRST_ORIGIN, LAST_ORIGIN = "2015-03-31", "2025-06-30"
PERIODS = (("2015-19", "2015-01-01", "2019-12-31"), ("2020-22", "2020-01-01", "2022-12-31"),
           ("2023-25Q2", "2023-01-01", "2025-06-30"))
NULL_DRAWS, BOOT_DRAWS, BLOCK, NW_LAG = 2000, 5000, 4, 3


def seed(tag: str) -> int:
    return int.from_bytes(hashlib.sha256(tag.encode()).digest()[:8], "big") % (2 ** 32)


def period_of(d: str) -> str:
    for code, lo, hi in PERIODS:
        if lo <= d <= hi:
            return code
    return "OUT"


# --------------------------------------------------------------------------- #
class Prices:
    def __init__(self, tr: pd.DataFrame):
        self.tr = tr
        self.sessions = tr["QQQ"].dropna().index
        qe = []
        s = pd.Series(self.sessions, index=self.sessions)
        for _, g in s.groupby([self.sessions.year, self.sessions.month]):
            if g.index[0].month in (3, 6, 9, 12):
                qe.append(g.max())
        self.qe = [d.strftime("%Y-%m-%d") for d in qe]

    def exe(self, d: str) -> pd.Timestamp | None:
        pos = self.sessions.searchsorted(pd.Timestamp(d), side="right")
        return self.sessions[pos] if pos < len(self.sessions) else None

    def qplus(self, d: str, k: int) -> str | None:
        i = self.qe.index(d) + k
        return self.qe[i] if i < len(self.qe) else None

    def ret(self, t: str, a: pd.Timestamp, b: pd.Timestamp) -> float:
        x, y = self.tr.at[a, t], self.tr.at[b, t]
        if pd.isna(x) or pd.isna(y):
            return np.nan
        return y / x - 1.0


def net(r: float) -> float:
    """Round trip at COST per side."""
    return (1 + r) * (1 - COST) ** 2 - 1


# --------------------------------------------------------------------------- #
def picks_from_candidates(cand: pd.DataFrame) -> dict:
    out: dict = {}
    c = cand[cand["baseline_slot"].notna() & (cand["baseline_slot"] != "")]
    for r in c.itertuples():
        for s in str(r.baseline_slot).split("|"):
            out.setdefault(r.decision_date, {}).setdefault(s[0], []).append((int(s[1:]), r.security_id))
    return {d: {k: [t for _, t in sorted(v)] for k, v in rr.items()} for d, rr in out.items()}


def candidate_outcomes(P: Prices, dec: pd.DataFrame, cand: pd.DataFrame, ctrl: pd.DataFrame,
                       picks: dict) -> pd.DataFrame:
    """One row per (origin, rule, slot): 12m, first-half and remainder returns."""
    rows = []
    issuer = cand.set_index(["decision_date", "security_id"])["issuer_id"]
    cmap = ctrl.set_index(["origin_date", "slot_id"])["control_id"]
    base = dec[(dec.arm == "X0") & (dec.task == "entry")]
    for r in base.itertuples():
        o = r.origin_date
        re_, ex = P.qplus(o, 2), P.qplus(o, 4)
        a, m, b = P.exe(o), P.exe(re_), P.exe(ex)
        t = r.security_id
        held = picks.get(re_, {}).get(r.baseline_rule, [])
        current = picks[o][r.baseline_rule]
        new_c = next((x for x in held if x not in current), None)
        c = cmap.get((o, r.slot_id))
        row = {"origin_date": o, "baseline_rule": r.baseline_rule, "slot_id": r.slot_id,
               "security_id": t, "issuer_id": issuer.get((o, t), "NO_CIK"),
               "universe_version": D.UNIVERSE_VERSION, "entry_exec": a.date(), "reeval_date": re_,
               "reeval_exec": m.date(), "exit_exec": b.date(), "period": period_of(o),
               "R_12": P.ret(t, a, b), "R_Q12": P.ret("QQQ", a, b), "R_S12": P.ret("SPY", a, b),
               "R_h1": P.ret(t, a, m), "R_Qh1": P.ret("QQQ", a, m),
               "R_h2": P.ret(t, m, b), "R_Qh2": P.ret("QQQ", m, b),
               "new_candidate": new_c, "R_new_h2": P.ret(new_c, m, b) if new_c else np.nan,
               "control_id": c, "R_ctrl12": P.ret(c, a, b) if c else np.nan}
        for k, lab in ((2, "6m"), (12, "36m"), (20, "60m")):
            e = P.qplus(o, k)
            eb = P.exe(e) if e else None
            ok = eb is not None and eb <= P.sessions[-1]
            row["R_" + lab] = P.ret(t, a, eb) if ok else np.nan
            row["R_Q" + lab] = P.ret("QQQ", a, eb) if ok else np.nan
        rows.append(row)
    out = pd.DataFrame(rows)
    out["d12"] = [net(x) - net(y) for x, y in zip(out.R_12, out.R_Q12)]
    return out


# --------------------------------------------------------------------------- #
# Slot-level value of a decision, in units of the origin book (initial value 1)
# --------------------------------------------------------------------------- #
def entry_rel(row) -> float:
    """VETO minus KEEP for one slot: 4% in QQQ instead of the stock (costs cancel)."""
    return SLOT * (net(row.R_Q12) - net(row.R_12))


def hold_rel(row, alt: str = "QQQ") -> tuple[float, float]:
    """EXIT minus HOLD for one slot, net and gross of the switching cost."""
    v_mid = SLOT * (1 - COST) * (1 + row.R_h1) * (1 - COST)   # proceeds if sold at re-eval
    hold = SLOT * (1 - COST) * (1 + row.R_h1) * (1 + row.R_h2) * (1 - COST)
    r_alt = row.R_Qh2 if alt == "QQQ" else row.R_new_h2
    if pd.isna(r_alt):
        return np.nan, np.nan
    exit_ = v_mid * (1 - COST) * (1 + r_alt) * (1 - COST)
    gross = SLOT * (1 - COST) * (1 + row.R_h1) * (r_alt - row.R_h2) * (1 - COST)
    return exit_ - hold, gross


def score_arm(out: pd.DataFrame, dec: pd.DataFrame, arm: str, task: str) -> pd.DataFrame:
    d = dec[(dec.arm == arm) & (dec.task == task)][["origin_date", "baseline_rule", "slot_id",
                                                    "evidence_action", "abstain"]]
    m = out.merge(d, on=["origin_date", "baseline_rule", "slot_id"], how="left")
    changed = m.evidence_action.isin(["VETO", "EXIT_TO_QQQ"])
    if task == "entry":
        m["rel"] = np.where(changed, [entry_rel(r) for r in m.itertuples()], 0.0)
        m["rel_gross"] = m["rel"]
        m["alt_minus_stock"] = [net(r.R_Q12) - net(r.R_12) for r in m.itertuples()]
    else:
        vals = [hold_rel(r) for r in m.itertuples()]
        m["rel"] = np.where(changed, [v[0] for v in vals], 0.0)
        m["rel_gross"] = np.where(changed, [v[1] for v in vals], 0.0)
        m["alt_minus_stock"] = [r.R_Qh2 - r.R_h2 for r in m.itertuples()]
    m["changed"] = changed
    m["arm"], m["task"] = arm, task
    return m


def per_origin(m: pd.DataFrame) -> pd.DataFrame:
    return m.groupby(["baseline_rule", "origin_date"])["rel"].sum().unstack(0)


# --------------------------------------------------------------------------- #
# Inference
# --------------------------------------------------------------------------- #
def nw(x: np.ndarray, lag: int = NW_LAG) -> tuple[float, float]:
    x = np.asarray(x, float)
    n = len(x)
    e = x - x.mean()
    s = e @ e / n
    for k in range(1, lag + 1):
        s += 2 * (1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / n
    se = np.sqrt(max(s, 0) / n)
    return x.mean(), se


def norm_sf(z: float) -> float:
    from math import erfc, sqrt
    return 0.5 * erfc(z / sqrt(2))


def block_boot(x: np.ndarray, tag: str) -> tuple[float, float]:
    rng = np.random.default_rng(seed("SAT-01|boot|" + tag))
    x = np.asarray(x, float)
    n = len(x)
    k = int(np.ceil(n / BLOCK))
    means = np.empty(BOOT_DRAWS)
    for i in range(BOOT_DRAWS):
        starts = rng.integers(0, n - BLOCK + 1, size=k)
        idx = (starts[:, None] + np.arange(BLOCK)).ravel()[:n]
        means[i] = x[idx].mean()
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def by_adjust(p: list[float]) -> list[float]:
    p = np.asarray(p, float)
    m = len(p)
    c = np.sum(1.0 / np.arange(1, m + 1))
    order = np.argsort(p)
    q = np.empty(m)
    prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        prev = min(prev, p[i] * m * c / rank)
        q[i] = prev
    return list(np.minimum(q, 1.0))


def null_p(m: pd.DataFrame, tag: str) -> tuple[float, float, list]:
    """Random choice of the same number of changed slots per origin among its 5."""
    rng = np.random.default_rng(seed("SAT-01|null|" + tag))
    groups = []
    for o, g in m.groupby("origin_date"):
        k = int(g.changed.sum())
        if m.task.iloc[0] == "entry":
            vals = np.array([entry_rel(r) for r in g.itertuples()])
        else:
            vals = np.array([hold_rel(r)[0] for r in g.itertuples()])
        groups.append((k, np.nan_to_num(vals)))
    actual = m.groupby("origin_date")["rel"].sum().mean()
    draws = np.empty(NULL_DRAWS)
    for i in range(NULL_DRAWS):
        tot = 0.0
        for k, vals in groups:
            if k:
                tot += vals[rng.choice(len(vals), size=k, replace=False)].sum()
        draws[i] = tot / len(groups)
    p = (1 + np.sum(draws >= actual)) / (1 + NULL_DRAWS)
    return float(p), float(draws.mean()), [float(np.quantile(draws, q)) for q in (0.05, 0.5, 0.95)]


def summarize(m: pd.DataFrame, rule: str, tag: str, universe_rel: pd.Series) -> dict:
    g = m[m.baseline_rule == rule]
    series = g.groupby("origin_date")["rel"].sum()
    mean, se = nw(series.values)
    lo, hi = block_boot(series.values, tag)
    ch = g[g.changed]
    win = ch[ch.rel > 0]
    lose = ch[ch.rel < 0]
    # "big winner": top decile of the stock's relative outcome among ALL rule candidates
    if g.task.iloc[0] == "entry":
        stock_edge = -g["alt_minus_stock"]
    else:
        stock_edge = -g["alt_minus_stock"]
    cut = universe_rel.quantile(0.9)
    big = ch[(-ch["alt_minus_stock"]) >= cut]
    p_null, null_mean, null_q = null_p(g, tag)
    worst = ch.sort_values("rel").head(1)
    best = ch.sort_values("rel", ascending=False).head(1)
    ex_largest = series.copy()
    if len(best):
        b = best.iloc[0]
        ex_largest.loc[b.origin_date] -= b.rel
    per = {code: float(series[[period_of(d) == code for d in series.index]].mean())
           for code, _, _ in PERIODS}
    hit = float((ch.alt_minus_stock > 0).mean()) if len(ch) else np.nan
    out = {
        "rule": rule, "origins": int(len(series)), "candidates": int(len(g)),
        "changed": int(len(ch)), "changedPct": float(len(ch) / len(g) * 100),
        "meanPerOriginPp": mean * 100, "nwSePp": se * 100,
        "pOneSided": norm_sf(mean / se) if se > 0 else (0.0 if mean > 0 else 1.0),
        "bootCiPp": [lo * 100, hi * 100],
        "avoidedLossPp": float(win.rel.sum() / len(series) * 100),
        "missedGainPp": float(-lose.rel.sum() / len(series) * 100),
        "switchCostPp": float((ch.rel_gross - ch.rel).sum() / len(series) * 100),
        "avoidedCount": int(len(win)), "missedCount": int(len(lose)),
        "hitRate": hit,
        "bigWinnersWronglyRemoved": int(len(big)), "bigWinnersInPool": int((stock_edge >= cut).sum()),
        "worstCase": (worst[["origin_date", "security_id", "rel"]].to_dict("records")[0] if len(worst) else None),
        "bestCase": (best[["origin_date", "security_id", "rel"]].to_dict("records")[0] if len(best) else None),
        "meanExLargestPp": float(ex_largest.mean() * 100),
        "periodMeanPp": {k: v * 100 for k, v in per.items()},
        "nullP": p_null, "nullMeanPp": null_mean * 100, "nullQuantilesPp": [q * 100 for q in null_q],
    }
    if len(ch):
        top_name = ch.groupby("security_id")["rel"].sum().sort_values(ascending=False)
        nm = top_name.index[0]
        out["meanExTopNamePp"] = float((series - g[g.security_id == nm].groupby("origin_date")["rel"].sum()
                                        .reindex(series.index).fillna(0)).mean() * 100)
        out["topName"] = nm
    return out


def breakeven(values: pd.Series) -> dict:
    """h* for a filter whose errors pick average winners and average losers.

    ``values`` is the stock's edge over the alternative (positive = stock better).
    """
    v = values.dropna()
    w, lo = v[v > 0], v[v < 0]
    if not len(w) or not len(lo):
        return {}
    ew, el = w.mean(), lo.mean()
    return {"n": int(len(v)), "baseRateLoser": float((v < 0).mean()),
            "meanWinner": float(ew), "meanLoser": float(el),
            "breakevenHitRate": float(ew / (ew - el)),
            "meanEdge": float(v.mean())}


# --------------------------------------------------------------------------- #
def per_rule_tables(out, dec):
    res, arms = {}, {}
    for arm, task in (("X1", "entry"), ("X1", "hold"), ("X3", "entry"), ("X3", "hold"),
                      ("MECH", "hold")):
        m = score_arm(out, dec, arm, task)
        arms[(arm, task)] = m
        for rule in RULES:
            g = out[out.baseline_rule == rule]
            edge = -(g.R_Q12.map(net) - g.R_12.map(net)) if task == "entry" else -(g.R_Qh2 - g.R_h2)
            res[f"{arm}-{task}-{rule}"] = summarize(m, rule, f"{arm}|{task}|{rule}", edge)
    keys = [f"X1-{t}-{r}" for t in ("entry", "hold") for r in RULES]
    q = by_adjust([res[k]["pOneSided"] for k in keys])
    for k, qq in zip(keys, q):
        res[k]["byQ"] = qq
    return res, arms


def verdict(s: dict, ledger_better: bool | None) -> str:
    if s["changed"] < 4:
        return "TOO_FEW_DECISIONS"
    if s["meanPerOriginPp"] <= 0 or ledger_better is False:
        return "NOT_SUPPORTED"
    if (s.get("byQ", 1) < 0.10 and s["nullP"] <= 0.05 and s["meanExLargestPp"] > 0
            and ledger_better):
        return "SUPPORTED"
    return "INCONCLUSIVE"


def baseline_table(out: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for rule in RULES:
        g = out[out.baseline_rule == rule]
        book = g.groupby("origin_date").apply(
            lambda x: CORE * net(x.R_Q12.iloc[0]) + SLOT * x.R_12.map(net).sum()
            + SLOT * (5 - len(x)) * net(x.R_Q12.iloc[0]), include_groups=False)
        q = g.groupby("origin_date").R_Q12.first().map(net)
        s = g.groupby("origin_date").R_S12.first().map(net)
        ctrl = g.groupby("origin_date").apply(
            lambda x: CORE * net(x.R_Q12.iloc[0]) + SLOT * x.R_ctrl12.map(net).sum(), include_groups=False)
        for name, alt in (("QQQ", q), ("SPY", s), ("matched control book", ctrl)):
            diff = book - alt
            mean, se = nw(diff.values)
            rows.append({"rule": rule, "versus": name, "meanPp": mean * 100, "nwSePp": se * 100,
                         "t": mean / se if se else np.nan, "origins": len(diff),
                         "winShare": float((diff > 0).mean())})
        stock = g.R_12.map(net) - g.R_Q12.map(net)
        rows.append({"rule": rule, "versus": "stock beats QQQ (share)", "meanPp": np.nan, "nwSePp": np.nan,
                     "t": np.nan, "origins": len(g), "winShare": float((stock > 0).mean())})
    return pd.DataFrame(rows)


def horizon_table(out: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for rule in RULES:
        g = out[out.baseline_rule == rule]
        for lab in ("6m", "12", "36m", "60m"):
            col, qc = ("R_12", "R_Q12") if lab == "12" else ("R_" + lab, "R_Q" + lab)
            x = g[[col, qc, "origin_date"]].dropna()
            if not len(x):
                continue
            per = x.groupby("origin_date").apply(lambda y: SLOT * (y[col].map(net) - y[qc].map(net)).sum()
                                                 / (SLOT * 5), include_groups=False)
            rows.append({"rule": rule, "horizon": lab if lab != "12" else "12m", "origins": len(per),
                         "nonOverlapping": len(per) // {"6m": 2, "12": 4, "36m": 12, "60m": 20}[lab] or 1,
                         "satelliteMinusQQQPp": per.mean() * 100, "winShare": float((per > 0).mean())})
    return pd.DataFrame(rows)


def first_entries(cand: pd.DataFrame, P: Prices) -> pd.DataFrame:
    """(가) Was a first entrant into the top 5 picked by C or P in the 4 prior quarters?"""
    support, _ = D.load_support()
    w = D.weekly_ranks(support)
    first_date = w.date.min()
    initial = set(w[(w.date == first_date) & (w.cap_rank <= 5)].priceTicker)
    seen = set(initial)
    rows = []
    picks = picks_from_candidates(cand)
    qdates = sorted(picks)
    for d, g in w[w.cap_rank <= 5].groupby("date"):
        for t in g.priceTicker:
            if t in seen:
                continue
            seen.add(t)
            prior_q = [q for q in qdates if q < d][-4:]
            inC = any(t in picks[q].get("C", []) for q in prior_q)
            inP = any(t in picks[q].get("P", []) for q in prior_q)
            a = P.exe(d)
            b_idx = P.sessions.searchsorted(a) + 252
            b = P.sessions[b_idx] if b_idx < len(P.sessions) else None
            rel = (net(P.ret(t, a, b)) - net(P.ret("QQQ", a, b))) if b is not None else np.nan
            rows.append({"first_entry_week": d, "security_id": t, "pickedByC_prior4Q": inC,
                         "pickedByP_prior4Q": inP, "rel12mVsQQQ": rel})
    return pd.DataFrame(rows)


def weekly_reproduction(P: Prices) -> pd.DataFrame:
    """Prior-seen weekly result, original execution rule (#352 rows, next-day close)."""
    raw = D.git_blob(D.SUPPORT_COMMIT, "research/kr_us_replica_filter_v1/results/US/full-contribution-252.csv.gz")
    fc = pd.read_csv(pd.io.common.BytesIO(raw), compression="gzip")
    co = pd.read_csv(pd.io.common.BytesIO(D.git_blob(
        D.SUPPORT_COMMIT, "research/kr_us_replica_filter_v1/results/US/cohorts-252.csv.gz")), compression="gzip")
    co = co.set_index("date")
    rows = []
    for d, g in fc.groupby("date"):
        if d not in co.index or pd.isna(co.at[d, "exit"]):
            continue
        a, b = pd.Timestamp(co.at[d, "entry"]), pd.Timestamp(co.at[d, "exit"])
        if b not in P.tr.index or a not in P.tr.index:
            continue
        q = (1 + P.ret("QQQ", a, b)) * (1 - 0.0008) * (1 - 0.00083) - 1
        g = g.sort_values(["weight", "ticker"], ascending=[False, True])
        ex = g[~g.ticker.isin(["NVDA", "AAPL", "MSFT"])]
        rows.append({"date": d, "top5": g.netReturn.head(5).mean() - q, "top10": g.netReturn.head(10).mean() - q,
                     "top5_exNVDA_AAPL_MSFT": ex.netReturn.head(5).mean() - q,
                     "stockBeatsQQQShare": float((g.netReturn > q).mean()), "stocks": len(g)})
    return pd.DataFrame(rows)


def judgment_scores(out: pd.DataFrame, P: Prices) -> pd.DataFrame:
    j = pd.read_csv(RES / "decisions_judgment.csv")
    a = pd.read_csv(RES / "contamination_audit.csv")
    j = j[j.arm == "X2"]
    ev = pd.read_csv(RES / "evidence.csv", usecols=["decision_date", "security_id", "flag_count"])
    flags_at = {(d, t): f for d, t, f in ev.itertuples(index=False)}
    dr = pd.read_csv(RES / "decisions_rule.csv")
    dr = dr[(dr.arm == "X1") & (dr.task == "hold")]
    hold_flags = {(o, b, t): f for o, b, t, f in
                  dr[["origin_date", "baseline_rule", "security_id", "flags_reeval"]].itertuples(index=False)}
    rows = []
    for r in j.itertuples():
        o = r.origin_date
        re_, ex = P.qplus(o, 2), P.qplus(o, 4)
        A, M, B = P.exe(o), P.exe(re_), P.exe(ex)
        if r.task == "entry":
            edge = net(P.ret(r.security_id, A, B)) - net(P.ret("QQQ", A, B))
        else:
            edge = P.ret(r.security_id, M, B) - P.ret("QQQ", M, B)
        au = a[(a.packet_id == r.packet_id)].iloc[0]
        rec = au.recalled_entry_direction_vs_QQQ if r.task == "entry" else au.recalled_hold_direction_vs_QQQ
        flags = flags_at.get((o, r.security_id)) if r.task == "entry" else hold_flags.get(
            (o, r.baseline_rule, r.security_id))
        rows.append({"packet_id": r.packet_id, "task": r.task, "bundle_kind": r.bundle_kind,
                     "origin_date": o, "period": r.period, "role": r.baseline_rule,
                     "action": r.evidence_action, "abstain": r.abstain,
                     "stockEdgeVsQQQ": edge, "recalled": rec, "flags": flags,
                     "identified": au.identification_confidence})
    return pd.DataFrame(rows)


def run(tr: pd.DataFrame) -> dict:
    P = Prices(tr)
    cand = pd.read_csv(RES / "candidates.csv", dtype={"issuer_id": str})
    dec = pd.read_csv(RES / "decisions_rule.csv")
    ctrl = pd.read_csv(RES / "controls.csv")
    picks = picks_from_candidates(cand)
    out = candidate_outcomes(P, dec, cand, ctrl, picks)
    res, arms = per_rule_tables(out, dec)
    return {"P": P, "out": out, "res": res, "arms": arms, "dec": dec, "cand": cand, "picks": picks}


__all__ = ["run", "breakeven", "baseline_table", "horizon_table", "first_entries",
           "weekly_reproduction", "judgment_scores", "verdict", "json"]
