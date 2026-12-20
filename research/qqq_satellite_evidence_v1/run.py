"""SAT-01 single integrated run.

    python -m research.qqq_satellite_evidence_v1.run [--cache DIR] [--decide]

``--decide`` rebuilds the decision files first and refuses to continue if
their hashes differ from those fixed in LOCK §9 before any outcome existed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from research.qqq_satellite_evidence_v1 import data as D
from research.qqq_satellite_evidence_v1 import ledger as L
from research.qqq_satellite_evidence_v1 import merge_check as MC
from research.qqq_satellite_evidence_v1 import outcomes as O

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
TAB = RES / "tables"
FIXED = {  # LOCK §9 note 3 / note 1, written before outcomes
    "decisions_rule.csv": "ab73d45afe878b0d869531df83c21035c16f7b02ef4c418bcca87c6fdc44e809",
    "candidates.csv": "7b88222e58a71f1838ebf6a14d6c837f8255be365db1d8ee03b0369a4f47851c",
    "evidence.csv": "f977938c396a09091b3322181a8193a501ecab75f8879e6b9033ee0c63975f5c",
    "review_packets.md": "bc7431d798022b83700575213796c99b6705cd6500335a2b9255a61f583c4c02",
    "decisions_judgment.csv": "cbf8c2981650991c60cd9955446e3c5b3b886e5b6b5673f7260d32e84da9172b",
    "contamination_audit.csv": "713d6ce02688f26aaca9bc9589102d472db156e8c59825452a76c542e3708ddc",
}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check_fixed() -> dict:
    got = {k: sha(RES / k) for k in FIXED}
    bad = {k: v for k, v in got.items() if v != FIXED[k]}
    if bad:
        raise SystemExit(f"PRE_OUTCOME_FILES_CHANGED: {sorted(bad)}")
    return got


def fx_series(prices: dict, sessions: pd.DatetimeIndex) -> pd.Series:
    raw = pd.Series(prices["fx"], dtype=float)
    raw.index = pd.to_datetime(raw.index)
    raw = raw.sort_index()
    out = raw.reindex(raw.index.union(sessions)).ffill().reindex(sessions)
    last_obs = pd.Series(raw.index, index=raw.index).reindex(raw.index.union(sessions)).ffill().reindex(sessions)
    age = (sessions - pd.DatetimeIndex(last_obs.values)).days
    if (age > 7).any():
        raise ValueError("FX_STALE")
    return out


PARK = "QQQP"   # same QQQ series, separate tax lot (QQQM-like); POST_RESULT sensitivity only


def ledger_runs(O_: dict, tr85: pd.DataFrame, fx: pd.Series, tax_rate: float = L.TAX,
                park: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    P, dec, picks = O_["P"], O_["dec"], O_["picks"]
    ctrl = pd.read_csv(RES / "controls.csv")
    origins = [d for d in P.qe if O.FIRST_ORIGIN <= d <= O.LAST_ORIGIN]
    start, end = P.exe(origins[0]), P.exe(P.qplus(origins[-1], 4))
    rows, paths = [], {}
    specs = [("X0", None, None), ("X1-entry", "X1", "entry"), ("X3-entry", "X3", "entry"),
             ("X1-hold", "X1", "hold"), ("X3-hold", "X3", "hold"), ("MECH-hold", "MECH", "hold"),
             ("matched-control", "CTRL", None)]
    if park:
        tr85 = tr85.assign(**{PARK: tr85["QQQ"]})
        specs = [s_ for s_ in specs if s_[1] in ("X1", "X3", "MECH")]
    for rule in O.RULES:
        for name, arm, task in specs:
            cohorts = []
            for i, o in enumerate(origins):
                names = picks[o][rule]
                d_ = dec[(dec.origin_date == o) & (dec.baseline_rule == rule)]
                exits = []
                if arm == "CTRL":
                    c = ctrl[(ctrl.origin_date == o) & (ctrl.baseline_rule == rule)]
                    stocks = c.sort_values("slot_id").control_id.tolist()
                elif task == "entry":
                    keep = d_[(d_.arm == arm) & (d_.task == "entry") & (d_.evidence_action == "KEEP")]
                    stocks = keep.security_id.tolist()
                    if park:
                        stocks += [PARK] * (len(names) - len(stocks))
                else:
                    stocks = list(names)
                    if task == "hold":
                        ex = d_[(d_.arm == arm) & (d_.task == "hold") & (d_.evidence_action == "EXIT_TO_QQQ")]
                        if len(ex):
                            exits = [(P.exe(P.qplus(o, 2)), ex.security_id.tolist())]
                cohorts.append({"tranche": i % 4, "exec": P.exe(o), "stocks": stocks, "exits": exits,
                                "exit_to": PARK if park else "QQQ"})
            for i, o in enumerate(origins[-4:]):
                k = (len(origins) - 4 + i) % 4
                e = P.exe(P.qplus(o, 4))
                if e < end:
                    cohorts.append({"tranche": k, "exec": e, "stocks": [], "exits": []})
            r = L.simulate(tr85, fx, P.sessions, start, end, cohorts, tax_rate=tax_rate)
            paths[f"{rule}|{name}"] = r.pop("path")
            rows.append(dict(rule=rule, arm=name, **r))
    for t in (() if park else ("QQQ", "SPY")):
        r = L.simulate(tr85, fx, P.sessions, start, end, None, single=t, tax_rate=tax_rate)
        paths[f"-|{t} hold"] = r.pop("path")
        rows.append(dict(rule="-", arm=f"{t} hold", **r))
    led = pd.DataFrame(rows)
    pm = pd.DataFrame(paths)
    pm = pm.groupby([pm.index.year, pm.index.month]).last()
    pm.index = [f"{y}-{m:02d}" for y, m in pm.index]
    return led, pm


def rank_swing(cand: pd.DataFrame) -> pd.DataFrame:
    c = cand[["decision_date", "security_id", "cap_rank"]].sort_values(["security_id", "decision_date"])
    c["prev"] = c.groupby("security_id").cap_rank.shift()
    s = c[(c.prev <= 10) & (c.cap_rank <= 10) & ((c.cap_rank - c.prev).abs() >= 5)]
    return s


def decision_input_diff(prices: dict, cache: Path, tr: pd.DataFrame) -> pd.DataFrame:
    """How many locked decisions the dividend double count changed (diagnostic only)."""
    from research.qqq_satellite_evidence_v1 import decide
    alt = decide.main(out=cache / "decide_corrected_input", panel=tr)
    fixed_dec = pd.read_csv(RES / "decisions_rule.csv")
    fixed_c = pd.read_csv(RES / "candidates.csv")
    rows = []
    for rule in O.RULES:
        a = fixed_c[fixed_c.baseline_slot.fillna("").str.contains(rule)].groupby("decision_date").security_id.apply(set)
        b = alt["cand"][alt["cand"].baseline_slot.fillna("").str.contains(rule)].groupby("decision_date").security_id.apply(set)
        common = a.index.intersection(b.index)
        changed = sum(len(a[d] - b[d]) for d in common)
        rows.append({"what": f"picks {rule}", "changedSlots": int(changed), "of": int(sum(len(a[d]) for d in common))})
    k = ["origin_date", "baseline_rule", "slot_id", "task", "arm"]
    m = fixed_dec.merge(alt["dec"], on=k, suffixes=("", "_alt"))
    for (arm, task), g in m.groupby(["arm", "task"]):
        same_name = g.security_id == g.security_id_alt
        diff = (g.evidence_action != g.evidence_action_alt) & same_name
        rows.append({"what": f"{arm}-{task} action (same name)", "changedSlots": int(diff.sum()),
                     "of": int(same_name.sum())})
    return pd.DataFrame(rows)


def contamination_summary(js: pd.DataFrame) -> pd.DataFrame:
    """How much of the single-session judgment is explained by recalled outcomes.

    Rows are descriptive counts on 24 bundles; nothing here enters a verdict.
    """
    e = js[js.task == "entry"].copy()
    h = js[js.task == "hold"].copy()
    implied = e.recalled.map({"UP": "KEEP", "FLAT": "KEEP", "DOWN": "VETO"})
    known = e.recalled != "UNSURE"
    ud = e.recalled.isin(["UP", "DOWN"])
    recall_right = ((e.recalled == "DOWN") & (e.stockEdgeVsQQQ < 0)) | ((e.recalled == "UP") & (e.stockEdgeVsQQQ > 0))
    x1 = np.where(e["flags"] >= 2, "VETO", "KEEP")
    case = e[e.bundle_kind == "case"]
    rows = [
        ("entryBundles", len(e), ""),
        ("entryVeto", int((e.action == "VETO").sum()), ""),
        ("entryVetoHit", int(((e.action == "VETO") & (e.stockEdgeVsQQQ < 0)).sum()), "VETO and stock lost to QQQ"),
        ("entryKeepCorrect", int(((e.action == "KEEP") & (e.stockEdgeVsQQQ > 0)).sum()), "KEEP and stock beat QQQ"),
        ("entryKeep", int((e.action == "KEEP").sum()), ""),
        ("entryBaseRateLoser", float((e.stockEdgeVsQQQ < 0).mean()), "share of the 24 that lost to QQQ"),
        ("actionEqualsRecallImplied", float((e.action == implied)[known].mean()), f"n={int(known.sum())}"),
        ("actionEqualsX1Rule", float((e.action == x1).mean()), f"n={len(e)}"),
        ("recalledDirectionCorrect", float(recall_right[ud].mean()), f"n={int(ud.sum())} UP/DOWN recalls"),
        ("identifiedHigh", int((e.identified == "HIGH").sum()), ""),
        ("identifiedMedium", int((e.identified == "MEDIUM").sum()), ""),
        ("caseVetoValueBookPct", float((O.SLOT * -case.stockEdgeVsQQQ * (case.action == "VETO")).sum() * 100),
         f"sum over {len(case)} cases, 4% slot"),
        ("caseX1ValueBookPct", float((O.SLOT * -case.stockEdgeVsQQQ * (case["flags"] >= 2)).sum() * 100),
         f"sum over {len(case)} cases, 4% slot"),
        ("holdExit", int((h.action == "EXIT_TO_QQQ").sum()), ""),
        ("holdExitHit", int(((h.action == "EXIT_TO_QQQ") & (h.stockEdgeVsQQQ < 0)).sum()), ""),
        ("holdHoldMissedLoser", int(((h.action == "HOLD") & (h.stockEdgeVsQQQ < -0.2)).sum()),
         "HOLD on a name that then lost >20% to QQQ"),
        ("abstain", int(js.abstain.sum()), ""),
    ]
    return pd.DataFrame(rows, columns=["metric", "value", "note"])


def errors_missing(cand: pd.DataFrame, ev: pd.DataFrame, dec: pd.DataFrame, diff: pd.DataFrame) -> pd.DataFrame:
    """What could not be measured, and which way each gap leans (inputs only)."""
    rows = []
    reasons = cand.missing_reason.fillna("").str.split("|").explode()
    for r, n in reasons[reasons != ""].value_counts().items():
        rows.append(("candidate", r, int(n), len(cand), "candidate rows on quarter ends",
                     {"NO_PRIOR_RANK_12M": "C rule cannot rank the name; it is not a C candidate",
                      "NO_CIK": "issuer unresolved; never joined, kept by ticker inside this study only"}
                     .get(r, "rank-discrepancy window (LOCK §9 note 2); sensitivity drops these origins")))
    inputs = ev.missing_inputs.fillna("").str.split("|").explode()
    for r, n in inputs[inputs != ""].value_counts().items():
        rows.append(("evidence", r, int(n), len(ev), "evidence rows",
                     "STALE or no filing: no flag computed" if r == "STALE_OR_NO_FILING"
                     else "input missing -> its flag is not raised (leans to KEEP/HOLD)"))
    for f in [c for c in ev.columns if re.fullmatch(r"F\d", c)]:
        rows.append(("flag", f, int((ev[f] == 1).sum()), len(ev), "flag raised", ""))
    for col in ("missing_origin", "missing_reeval"):
        n = int(dec[col].fillna("").ne("").sum())
        rows.append(("decision", col, n, len(dec), "decision rows with at least one missing input", ""))
    for r in diff.itertuples():
        rows.append(("defect", "dividend double count in decision input: " + r.what, int(r.changedSlots), int(r.of),
                     "locked decisions differ from a corrected-input rerun",
                     "decisions kept as locked; outcomes use the corrected index (LOCK §9 note 4)"))
    rows += [
        ("universe", "unpriced S&P members are unranked", np.nan, np.nan, "#352 proxy",
         "UTX, RTN, AGN, CELG, ESRX, AET, MON, TWX (to 2020-05), ATVI, XLNX, CTXS, TWTR: survivorship leans "
         "the top-50 toward names that kept trading"),
        ("universe", "AVGO excluded 2016-09..2024-09, TSLA before 2020-12", np.nan, np.nan, "#352 proxy",
         "a mega-cap winner missing from the candidate set cannot be wrongly vetoed; opportunity cost is understated"),
        ("price", "QQQ 2020-09-21 distribution missing from the vendor index", 1, np.nan, "repaired (+$0.38824)",
         "follows #351"),
        ("price", "SPY distributions withheld", 0, np.nan, "no SPY events in the sealed store",
         "SPY ledger slightly favourable to SPY after withholding"),
        ("judgment", "single-session judgment saw outcomes in training", 24, 24, "bundles identified",
         "not evidence of skill; diagnostic only (judgment_contamination.csv)"),
    ]
    return pd.DataFrame(rows, columns=["category", "item", "count", "of", "unit", "effect"])


BIG_WINNER = 0.50   # stock beat QQQ by 50 percentage points or more over the decision horizon (descriptive)


def opportunity_cost(R: dict, js: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Winners an arm vetoed (entry) or sold (hold), what they cost, and how concentrated the cost is.

    ``rel`` < 0 on a changed slot is a wrong removal: the stock then beat the alternative.
    Book pp per year = sum over origins / number of origins, on a 4% slot.
    """
    dec = R["dec"]
    reasons = dec.set_index(["origin_date", "baseline_rule", "slot_id", "arm", "task"]).reason_code
    lists, rows = [], []
    for (arm, task), m in R["arms"].items():
        for rule in O.RULES:
            g = m[m.baseline_rule == rule]
            n_orig = g.origin_date.nunique()
            ch = g[g.changed]
            wrong = ch[ch.rel < 0].copy()
            wrong["stockMinusAlt"] = -wrong.alt_minus_stock
            wrong["bookPp"] = wrong.rel * 100
            wrong["reason"] = [reasons.get((r.origin_date, r.baseline_rule, r.slot_id, arm, task), "")
                               for r in wrong.itertuples()]
            by_name = (-wrong.groupby("security_id").rel.sum()).sort_values(ascending=False)
            missed = -wrong.rel.sum()
            big = wrong[wrong.stockMinusAlt >= BIG_WINNER]
            rows.append({
                "arm": arm, "task": task, "rule": rule, "origins": n_orig, "changed": int(len(ch)),
                "wrongRemovals": int(len(wrong)), "rightRemovals": int((ch.rel > 0).sum()),
                "missedGainPpPerYear": missed / n_orig * 100,
                "avoidedLossPpPerYear": ch[ch.rel > 0].rel.sum() / n_orig * 100,
                "netPpPerYear": ch.rel.sum() / n_orig * 100,
                "bigWinnersRemoved": int(len(big)), "bigWinnerCostPpPerYear": -big.rel.sum() / n_orig * 100,
                "netExBigWinnersPpPerYear": (ch.rel.sum() - big.rel.sum()) / n_orig * 100,
                "largestSingleCostBookPp": float(-wrong.rel.min() * 100) if len(wrong) else 0.0,
                "largestSingle": (f"{wrong.loc[wrong.rel.idxmin(), 'security_id']} "
                                  f"{wrong.loc[wrong.rel.idxmin(), 'origin_date']}") if len(wrong) else "",
                "topNameShareOfMissed": float(by_name.iloc[0] / missed) if missed > 0 else np.nan,
                "topName": by_name.index[0] if len(by_name) else "",
                "top3NamesShareOfMissed": float(by_name.head(3).sum() / missed) if missed > 0 else np.nan,
            })
            lists.append(wrong.assign(rule=rule)[["arm", "task", "rule", "origin_date", "slot_id", "security_id",
                                                  "issuer_id", "stockMinusAlt", "bookPp", "reason"]])
    # contaminated judgment (24 bundles only; descriptive)
    j = js.copy()
    j["wrong"] = j.action.isin(["VETO", "EXIT_TO_QQQ"]) & (j.stockEdgeVsQQQ > 0)
    for task, g in j.groupby("task"):
        w = g[g.wrong]
        rows.append({"arm": "X2s", "task": task, "rule": "24 bundles", "origins": np.nan,
                     "changed": int(g.action.isin(["VETO", "EXIT_TO_QQQ"]).sum()), "wrongRemovals": int(len(w)),
                     "rightRemovals": int((g.action.isin(["VETO", "EXIT_TO_QQQ"]) & (g.stockEdgeVsQQQ < 0)).sum()),
                     "largestSingleCostBookPp": float(O.SLOT * w.stockEdgeVsQQQ.max() * 100) if len(w) else 0.0,
                     "bigWinnersRemoved": int((w.stockEdgeVsQQQ >= BIG_WINNER).sum())})
    return pd.DataFrame(rows), pd.concat(lists).sort_values("bookPp").reset_index(drop=True)


def missed_by_rules(R: dict) -> pd.DataFrame:
    """Every top-50 name that beat QQQ by 50pp over the next 12 months, and which rule held it."""
    P, cand, picks = R["P"], R["cand"], R["picks"]
    rows = []
    for o in sorted(picks):
        if not (O.FIRST_ORIGIN <= o <= O.LAST_ORIGIN):
            continue
        a, b = P.exe(o), P.exe(P.qplus(o, 4))
        q = P.ret("QQQ", a, b)
        c = cand[(cand.decision_date == o)]
        for r in c.itertuples():
            if r.security_id not in P.tr.columns:
                continue
            x = O.net(P.ret(r.security_id, a, b)) - O.net(q)
            if pd.notna(x) and x >= BIG_WINNER:
                rows.append({"origin_date": o, "security_id": r.security_id, "cap_rank": int(r.cap_rank),
                             "stockMinusQQQ12m": x,
                             **{f"held{k}": r.security_id in picks[o].get(k, []) for k in O.RULES}})
    return pd.DataFrame(rows)


def information_stages(led: pd.DataFrame, base: pd.DataFrame, res: dict) -> pd.DataFrame:
    """Each information layer's book-level change against QQQ, before tax (USD) and after (KRW)."""
    qqq = float(led[led.arm == "QQQ hold"].finalKrw.iloc[0])
    rows = []
    for rule in O.RULES:
        x0 = float(base[(base.rule == rule) & (base.versus == "QQQ")].meanPp.iloc[0])
        lk = led[led.rule == rule].set_index("arm").finalKrw
        rows.append({"rule": rule, "stage": "0 QQQ only", "information": "none", "bookPpPerYearVsQQQ": 0.0,
                     "incrementPp": np.nan, "finalKrw": qqq, "finalMinusQQQKrw": 0.0})
        rows.append({"rule": rule, "stage": "1 rule picks (X0)", "information": "price/size rank",
                     "bookPpPerYearVsQQQ": x0, "incrementPp": x0, "finalKrw": float(lk["X0"]),
                     "finalMinusQQQKrw": float(lk["X0"]) - qqq})
        for stage, key, arm, info in (("2 + filings, entry (X1)", f"X1-entry-{rule}", "X1-entry", "filed accounts"),
                                      ("2 + filings, hold (X1)", f"X1-hold-{rule}", "X1-hold", "filed accounts"),
                                      ("3 + state, entry (X3m)", f"X3-entry-{rule}", "X3-entry", "+ #435 state"),
                                      ("3 + state, hold (X3m)", f"X3-hold-{rule}", "X3-hold", "+ #435 state"),
                                      ("R mechanical exit (MECH)", f"MECH-hold-{rule}", "MECH-hold", "re-run the rule")):
            inc = res[key]["meanPerOriginPp"]
            rows.append({"rule": rule, "stage": stage, "information": info, "bookPpPerYearVsQQQ": x0 + inc,
                         "incrementPp": inc, "finalKrw": float(lk[arm]), "finalMinusQQQKrw": float(lk[arm]) - qqq})
        rows.append({"rule": rule, "stage": "4 + AI judgment (X2s)", "information": "contaminated; 24 bundles only",
                     "bookPpPerYearVsQQQ": np.nan, "incrementPp": np.nan, "finalKrw": np.nan,
                     "finalMinusQQQKrw": np.nan})
    return pd.DataFrame(rows)


def hold_vs_new_candidate(R: dict) -> pd.DataFrame:
    """LOCK §4 alternative (b): an EXIT goes to the rule's best unheld new candidate instead of QQQ."""
    rows = []
    for (arm, task), m in R["arms"].items():
        if task != "hold":
            continue
        for rule in O.RULES:
            g = m[m.baseline_rule == rule]
            vals = [O.hold_rel(r, alt="new")[0] if r.changed else 0.0 for r in g.itertuples()]
            g = g.assign(rel_new=vals)
            ch = g[g.changed]
            s_ = g.groupby("origin_date").rel_new.sum()
            mean, se = O.nw(s_.fillna(0).values)
            rows.append({"arm": arm, "rule": rule, "changed": int(len(ch)),
                         "noNewCandidate": int(ch.rel_new.isna().sum()),
                         "meanPpExitToQQQ": float(g.groupby("origin_date").rel.sum().mean() * 100),
                         "meanPpExitToNewCandidate": mean * 100, "nwSePp": se * 100,
                         "hitRateVsNew": float((ch.rel_new > 0).mean()) if len(ch) else np.nan})
    return pd.DataFrame(rows)


def ledger_risk(paths: pd.DataFrame, led: pd.DataFrame) -> pd.DataFrame:
    """Monthly-path volatility and the longest time under a previous high (months)."""
    rows = []
    for col in paths.columns:
        v = paths[col].astype(float)
        r = v.pct_change().dropna()
        under, longest = 0, 0
        peak = -np.inf
        for x in v:
            if x >= peak:
                peak, under = x, 0
            else:
                under += 1
                longest = max(longest, under)
        rule, arm = col.split("|")
        rows.append({"rule": rule, "arm": arm, "annualVolMonthly": float(r.std() * np.sqrt(12)),
                     "longestUnderwaterMonths": int(longest), "mddMonthly": float((v / v.cummax() - 1).min())})
    out = pd.DataFrame(rows)
    return out.merge(led[["rule", "arm", "finalKrw", "cagr", "mdd", "turnoverPerYear", "maxSingleName",
                          "taxPaidKrw"]], on=["rule", "arm"], how="left")


def candidate_slots(cand: pd.DataFrame) -> pd.DataFrame:
    """Link table: one row per candidate key x rule slot (candidates.csv keeps one row per key)."""
    c = cand[cand.baseline_slot.fillna("") != ""][MC.KEYS + ["baseline_slot"]].copy()
    c["slot_id"] = c.baseline_slot.str.split("|")
    c = c.explode("slot_id")
    c["baseline_rule"] = c.slot_id.str[0]
    c["issuer_id"] = c.issuer_id.map(MC.cik)
    return c[MC.KEYS + ["baseline_rule", "slot_id"]].sort_values(MC.KEYS + ["slot_id"]).reset_index(drop=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, default=Path("/tmp/claude-0/s/398978651907/scratchpad/sat"))
    ap.add_argument("--decide", action="store_true")
    a = ap.parse_args(argv)
    if a.decide:
        from research.qqq_satellite_evidence_v1 import decide
        r = decide.main()
        r["dec"].to_csv(RES / "decisions_rule.csv", index=False)
    fixed = check_fixed()
    support, _ = D.load_support()
    w = D.weekly_ranks(support)
    prices = D.extract_prices(set(w[w.cap_rank <= D.TOP_N].priceTicker) | set(D.BENCH),
                              a.cache / "prices.json.gz")
    tr = D.total_return_panel(prices)
    tr85 = D.total_return_panel(prices, withholding=0.15)
    R = O.run(tr)
    P, out, res = R["P"], R["out"], R["res"]
    TAB.mkdir(parents=True, exist_ok=True)
    out.to_csv(RES / "outcomes.csv", index=False)

    fx = fx_series(prices, P.sessions)
    led, paths = ledger_runs(R, tr85, fx)
    led.to_csv(TAB / "ledger_krw.csv", index=False)
    pre, _ = ledger_runs(R, tr85, fx, tax_rate=0.0)      # decomposition only: same trades, no CGT
    pre.to_csv(TAB / "ledger_krw_no_cgt.csv", index=False)
    parked, _ = ledger_runs(R, tr85, fx, park=True)       # POST_RESULT: switches parked in a separate lot
    parked.to_csv(TAB / "ledger_krw_separate_lot.csv", index=False)
    paths.to_csv(TAB / "ledger_paths_monthly_krw.csv")
    ledger_risk(paths, led).to_csv(TAB / "ledger_risk.csv", index=False)
    x0 = led[led.arm == "X0"].set_index("rule").finalKrw

    # primary verdicts
    vrows = []
    for key, s in res.items():
        arm, task, rule = key.split("-")
        lname = {"X1": "X1-", "X3": "X3-", "MECH": "MECH-"}[arm] + task
        lv = led[(led.rule == rule) & (led.arm == lname)].finalKrw
        better = bool(lv.iloc[0] > x0[rule]) if len(lv) else None
        primary = arm == "X1"
        row = {"test": key, "primary": primary, "verdict": O.verdict(s, better) if primary else "SECONDARY",
               "ledgerFinalMinusX0Krw": float(lv.iloc[0] - x0[rule]) if len(lv) else np.nan}
        row.update({k: v for k, v in s.items() if not isinstance(v, (dict, list))})
        row["bootLoPp"], row["bootHiPp"] = s["bootCiPp"]
        for p, v in s["periodMeanPp"].items():
            row["period_" + p] = v
        row["worstCase"] = json.dumps(s["worstCase"], default=str)
        row["bestCase"] = json.dumps(s["bestCase"], default=str)
        vrows.append(row)
    verdicts = pd.DataFrame(vrows)
    verdicts.to_csv(TAB / "verdicts.csv", index=False)

    # breakeven accuracy (contamination-free)
    brows = []
    for rule in O.RULES:
        g = out[out.baseline_rule == rule]
        e_edge = g.R_12.map(O.net) - g.R_Q12.map(O.net)
        h_edge = (g.R_h2 - g.R_Qh2) + 2 * O.COST      # stock edge incl. avoided switch cost
        for task, edge in (("entry", e_edge), ("hold", h_edge)):
            b = O.breakeven(edge)
            m = R["arms"][("X1", task)]
            ch = m[(m.baseline_rule == rule) & m.changed]
            b.update({"rule": rule, "task": task,
                      "x1HitRate": float((ch.alt_minus_stock > 0).mean()) if len(ch) else np.nan,
                      "x1Changed": int(len(ch)),
                      "perfectFilterPpPerYear": float(-edge[edge < 0].sum() * O.SLOT
                                                      / g.origin_date.nunique() * 100)})
            brows.append(b)
    pd.DataFrame(brows).to_csv(TAB / "breakeven.csv", index=False)

    base = O.baseline_table(out)
    base.to_csv(TAB / "baseline_vs_qqq.csv", index=False)
    information_stages(led, base, res).to_csv(TAB / "information_stages.csv", index=False)
    hz = O.horizon_table(out)
    hz.to_csv(TAB / "horizons.csv", index=False)
    fe = O.first_entries(R["cand"], P)
    fe.to_csv(TAB / "first_entries.csv", index=False)
    wk = O.weekly_reproduction(P)
    wk.to_csv(TAB / "weekly_reproduction.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})
    js = O.judgment_scores(out, P)
    js.to_csv(TAB / "judgment_scores.csv", index=False)
    cs = contamination_summary(js)
    oc, wl = opportunity_cost(R, js)
    oc.to_csv(TAB / "opportunity_cost.csv", index=False)
    wl.to_csv(TAB / "wrongly_removed_winners.csv", index=False)
    mbr = missed_by_rules(R)
    mbr.to_csv(TAB / "big_winners_by_rule.csv", index=False)
    cs.to_csv(TAB / "judgment_contamination.csv", index=False)
    diff = decision_input_diff(prices, a.cache, tr)
    diff.to_csv(TAB / "decision_input_diff.csv", index=False)
    errors_missing(R["cand"], pd.read_csv(RES / "evidence.csv"), R["dec"], diff).to_csv(
        TAB / "errors_missing.csv", index=False)
    hold_vs_new_candidate(R).to_csv(TAB / "hold_vs_new_candidate.csv", index=False)
    candidate_slots(R["cand"].astype({"issuer_id": str})).to_csv(RES / "candidate_slots.csv", index=False)
    decisions = MC.build_decisions()
    decisions.to_csv(RES / "decisions.csv", index=False)
    mc = MC.check(decisions, "decisions.csv")
    if mc["duplicateRows"] or mc["pitViolations"] or mc["outcomeColumns"]:
        raise SystemExit(f"DECISIONS_CSV_INVALID: {mc}")
    rs = rank_swing(R["cand"])
    rs.to_csv(TAB / "rank_swing.csv", index=False)

    # sensitivity: drop discrepancy-window origins
    disc = set(R["cand"][R["cand"].missing_reason.fillna("").str.contains("RANK_DISCREPANCY")].decision_date)
    srows = []
    for (arm, task), m in R["arms"].items():
        for rule in O.RULES:
            g = m[(m.baseline_rule == rule)]
            s_all = g.groupby("origin_date").rel.sum()
            s_ex = s_all[~s_all.index.isin(disc)]
            srows.append({"arm": arm, "task": task, "rule": rule, "meanPp": s_all.mean() * 100,
                          "meanExDiscrepancyPp": s_ex.mean() * 100, "originsDropped": int(len(s_all) - len(s_ex))})
    pd.DataFrame(srows).to_csv(TAB / "sensitivity_discrepancy.csv", index=False)

    # slot-level decision ledger for every rule arm (Codex-joinable)
    frames = []
    for (arm, task), m in R["arms"].items():
        frames.append(m[["origin_date", "baseline_rule", "slot_id", "security_id", "issuer_id", "arm",
                         "task", "evidence_action", "changed", "rel", "rel_gross", "alt_minus_stock"]])
    pd.concat(frames).to_csv(TAB / "decision_values.csv", index=False)

    wk_sum = {"dates": int(len(wk)), "top5MeanPp": float(wk.top5.mean() * 100),
              "top10MeanPp": float(wk.top10.mean() * 100),
              "top5ExNvdaAaplMsftPp": float(wk.top5_exNVDA_AAPL_MSFT.mean() * 100),
              "stockBeatsQQQShare": float(wk.stockBeatsQQQShare.mean())}
    summary = {"fixedInputs": fixed, "priceManifest": prices["manifest"],
               "inputs": json.loads((RES / "inputs.json").read_text()),
               "weeklyReproduction": wk_sum,
               "results": res, "rankSwingCount": int(len(rs)),
               "judgmentContamination": dict(zip(cs.metric, cs.value)),
               "decisionsCsv": {"sha256": sha(RES / "decisions.csv"), "check": mc},
               "discrepancyOrigins": sorted(disc)}
    (RES / "results.json").write_text(json.dumps(summary, indent=1, sort_keys=True, default=str))
    from research.qqq_satellite_evidence_v1 import cases
    cases.main()
    print(verdicts[["test", "verdict", "changed", "meanPerOriginPp", "bootLoPp", "bootHiPp", "nullP",
                    "byQ", "ledgerFinalMinusX0Krw"]].to_string())
    return summary


if __name__ == "__main__":
    main()
