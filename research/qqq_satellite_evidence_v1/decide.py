"""SAT-01 decision layer: candidates, filing flags, rule decisions, packets.

Reads only information visible at each decision close. No return after a
decision date is computed here; ``outcomes.py`` scores what this file writes.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.qqq_satellite_evidence_v1 import data as D

HERE = Path(__file__).resolve().parent
STATES_DIR = D.ROOT / "research/us_conditional_opportunity_v1/results/tables"
FIRST_ORIGIN, LAST_ORIGIN = "2015-03-31", "2025-06-30"
FIRST_DATE, LAST_DATE = "2014-03-31", "2025-12-31"
SLOTS = 5
STALE_DAYS = 270
FLAGS = ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8")
PERIODS = (("P1", "2015-01-01", "2019-12-31"), ("P2", "2020-01-01", "2022-12-31"),
           ("P3", "2023-01-01", "2025-06-30"))


def period_of(date: str) -> str:
    for code, lo, hi in PERIODS:
        if lo <= date <= hi:
            return code
    return "OUT"


# --------------------------------------------------------------------------- #
def sessions_from(tr: pd.DataFrame) -> pd.DatetimeIndex:
    return tr["QQQ"].dropna().index


def next_session(sessions: pd.DatetimeIndex, when: pd.Timestamp) -> pd.Timestamp | None:
    pos = sessions.searchsorted(when, side="right")
    return sessions[pos] if pos < len(sessions) else None


def load_states() -> tuple[pd.DataFrame, dict]:
    files = {"states_realtime.csv": None, "states_flags_realtime.csv": None}
    for name in files:
        files[name] = D.sha256_bytes((STATES_DIR / name).read_bytes())
    s = pd.read_csv(STATES_DIR / "states_realtime.csv", usecols=["decision", "rec_prob"])
    f = pd.read_csv(STATES_DIR / "states_flags_realtime.csv")
    st = s.merge(f, on="decision", how="outer").set_index("decision")
    st["bad"] = ((st["rec_prob"] > 0.5) | (st["credit_stress"] == 1)).astype(int)
    return st, files


def issuer_id(rows: list[dict], when: pd.Timestamp) -> str:
    """Mode CIK among filings visible in the 730 days before ``when``; ties -> latest."""
    vis = [r for r in rows if pd.Timestamp(r["availableFrom"]) <= when
           and pd.Timestamp(r["availableFrom"]) > when - pd.Timedelta(days=730)]
    if not vis:
        return "NO_CIK"
    vis.sort(key=lambda r: r["availableFrom"])
    counts: dict[str, int] = {}
    for r in vis:
        counts[r["cik"]] = counts.get(r["cik"], 0) + 1
    best = max(counts.values())
    for r in reversed(vis):
        if counts[r["cik"]] == best:
            return r["cik"]
    return "NO_CIK"


class Thresholds:
    """Quintile cut-offs from one decision date's rank 1-50 universe."""

    def __init__(self, frame: pd.DataFrame):
        live = frame[~frame["stale"]]
        q = {}
        for col in ("shareCountChange", "assetGrowth", "accrualsToAssets", "psExpansion",
                    "debtToEquity"):
            v = pd.to_numeric(live[col], errors="coerce").dropna()
            q[col + "_hi"] = float(v.quantile(0.8)) if len(v) >= 10 else np.nan
        v = pd.to_numeric(live["grossProfitToAssets"], errors="coerce").dropna()
        q["grossProfitToAssets_lo"] = float(v.quantile(0.2)) if len(v) >= 10 else np.nan
        self.q = q

    def flags(self, row: dict) -> tuple[dict, list[str]]:
        """Flag bits and the inputs that were missing (missing is never a flag)."""
        f, missing = {}, []
        if row.get("stale", True):
            return {k: 0 for k in FLAGS}, ["STALE_OR_NO_FILING"]

        def val(col):
            x = row.get(col)
            if x is None or (isinstance(x, float) and np.isnan(x)):
                missing.append(col)
                return None
            return float(x)

        def hi(col):
            x = val(col)
            t = self.q.get(col + "_hi", np.nan)
            return x is not None and not np.isnan(t) and x >= t

        x = val("shareCountChange")
        f["F1"] = int(hi("shareCountChange") and x is not None and x > 0) if x is not None else 0
        f["F2"] = int(hi("assetGrowth"))
        f["F3"] = int(hi("accrualsToAssets"))
        rg = val("revenueGrowth")
        ig = val("inventoryGrowth")
        f["F4"] = int(rg is not None and ig is not None and ig - rg > 0.10)
        cg = val("receivablesGrowth")
        f["F5"] = int(rg is not None and cg is not None and cg - rg > 0.10)
        gp = val("grossProfitToAssets")
        t = self.q.get("grossProfitToAssets_lo", np.nan)
        f["F6"] = int(gp is not None and not np.isnan(t) and gp <= t)
        ps = val("psExpansion")
        f["F7"] = int(ps is not None and hi("psExpansion") and ps > 0.5)
        gw, gwc = val("goodwillGrowth"), val("goodwillToAssetsChange")
        f["F8"] = int(gw is not None and gwc is not None and gw > 0.25 and gwc > 0.05)
        return f, sorted(set(missing))

    def refinancing(self, row: dict) -> bool:
        if row.get("stale", True):
            return False
        de, fcf = row.get("debtToEquity"), row.get("fcfTtm")
        t = self.q.get("debtToEquity_hi", np.nan)
        high_lev = de is not None and not np.isnan(t) and de >= t
        neg_fcf = fcf is not None and fcf < 0
        return bool(high_lev or neg_fcf)


def feature_row(feat_rows: list[dict], when: pd.Timestamp, ps: float | None) -> dict:
    vis = D.visible_row(feat_rows, when)
    if vis is None:
        return {"stale": True, "missing": "NO_VISIBLE_FILING"}
    age = (when - pd.Timestamp(vis["periodEnd"])).days
    out = dict(vis)
    out["stale"] = age > STALE_DAYS
    out["filingAgeDays"] = age
    rg = vis.get("revenueGrowth")
    out["psExpansion"] = ((1 + ps) / (1 + rg) - 1) if ps is not None and rg is not None and rg > -1 else None
    out["price12m"] = ps
    return out


# --------------------------------------------------------------------------- #
def build(tr: pd.DataFrame, support: pd.DataFrame, feats: dict, states: pd.DataFrame) -> dict:
    sessions = sessions_from(tr)
    weekly = D.weekly_ranks(support)
    weekly_dates = sorted(weekly["date"].unique())
    by_date = {d: g.set_index("priceTicker") for d, g in weekly.groupby("date")}
    dates = D.quarter_ends(sessions, FIRST_DATE, LAST_DATE)
    universe, picks = {}, {}
    for d in dates:
        ds = d.strftime("%Y-%m-%d")
        snap = D.snapshot_for(weekly_dates, d)
        prior_snap = D.snapshot_for(weekly_dates, d - pd.Timedelta(days=365))
        ranks = by_date[snap]
        prior = by_date[prior_snap]["cap_rank"] if prior_snap and prior_snap < snap else None
        exe = next_session(sessions, d)
        mom = D.momentum_12_1(tr, d)
        idx = tr.index[tr.index <= d]
        p12 = tr.loc[idx[-1]] / tr.loc[idx[-253]] - 1.0
        u = ranks[ranks["cap_rank"] <= D.TOP_N].copy()
        rows = []
        for t, r in u.iterrows():
            priced = (t in tr and pd.notna(tr.at[d, t]) if d in tr.index else False) and \
                exe is not None and pd.notna(tr.at[exe, t])
            fr = feature_row(feats.get(t, []), d, float(p12[t]) if pd.notna(p12.get(t)) else None)
            rows.append({
                "decision_date": ds, "security_id": t, "ticker": t,
                "issuer_id": issuer_id(feats.get(t, []), d), "sector": r["industry"],
                "cap_rank": int(r["cap_rank"]), "proxyWeight": float(r["proxyWeight"]),
                "prior_rank_12m": (int(prior[t]) if prior is not None and t in prior.index else None),
                "mom_12_1": float(mom[t]) if t in mom and pd.notna(mom[t]) else None,
                "snapshot": snap, "execution_date": exe.strftime("%Y-%m-%d") if exe is not None else None,
                "eligible": bool(priced),
                "discrepancy_flag": D.in_discrepancy(snap),
                "_feature": fr})
        frame = pd.DataFrame(rows)
        feat_frame = pd.DataFrame([dict(r["_feature"], ticker=r["ticker"]) for r in rows])
        for col in ("shareCountChange", "assetGrowth", "accrualsToAssets", "psExpansion",
                    "debtToEquity", "grossProfitToAssets"):
            if col not in feat_frame:
                feat_frame[col] = np.nan
        feat_frame["stale"] = feat_frame["stale"].fillna(True).astype(bool)
        th = Thresholds(feat_frame)
        universe[ds] = {"frame": frame, "th": th, "exe": exe, "snap": snap,
                        "p12": p12, "state": state_row(states, d)}
        picks[ds] = select(frame)
    return {"universe": universe, "picks": picks, "dates": [d.strftime("%Y-%m-%d") for d in dates],
            "sessions": sessions}


def state_row(states: pd.DataFrame, d: pd.Timestamp) -> dict:
    key = d.strftime("%Y-%m")
    if key not in states.index:
        return {"state_month": key, "bad": None}
    r = states.loc[key]
    return {"state_month": key, "bad": int(r["bad"]), "rec_prob": float(r["rec_prob"]),
            "credit_stress": int(r["credit_stress"])}


def select(frame: pd.DataFrame) -> dict[str, list[str]]:
    e = frame[frame["eligible"]]
    out = {"I": e.sort_values(["cap_rank", "security_id"])["security_id"].head(SLOTS).tolist()}
    pool = e[(e["cap_rank"] >= 6) & (e["cap_rank"] <= 50)].copy()
    c = pool[pool["prior_rank_12m"].notna()].copy()
    c["improve"] = c["prior_rank_12m"] - c["cap_rank"]
    out["C"] = c.sort_values(["improve", "cap_rank", "security_id"],
                             ascending=[False, True, True])["security_id"].head(SLOTS).tolist()
    p = pool[pool["mom_12_1"].notna()]
    out["P"] = p.sort_values(["mom_12_1", "cap_rank", "security_id"],
                             ascending=[False, True, True])["security_id"].head(SLOTS).tolist()
    return out


def quarter_plus(dates: list[str], d: str, k: int) -> str | None:
    i = dates.index(d)
    return dates[i + k] if i + k < len(dates) else None


def row_of(U: dict, ds: str, t: str, feats: dict, tr: pd.DataFrame) -> dict:
    """Feature row for ``t`` at ``ds`` even if ``t`` left the top 50 by then."""
    f = U[ds]["frame"]
    hit = f[f["security_id"] == t]
    if len(hit):
        return hit.iloc[0]["_feature"]
    d = pd.Timestamp(ds)
    p12 = U[ds]["p12"].get(t)
    return feature_row(feats.get(t, []), d, float(p12) if pd.notna(p12) else None)


def decisions(B: dict, feats: dict, tr: pd.DataFrame) -> pd.DataFrame:
    U, picks, dates = B["universe"], B["picks"], B["dates"]
    out = []
    origins = [d for d in dates if FIRST_ORIGIN <= d <= LAST_ORIGIN]
    for o in origins:
        r_ = quarter_plus(dates, o, 2)
        so, sr = U[o]["state"], U[r_]["state"]
        for rule in ("I", "C", "P"):
            names = picks[o][rule]
            for k, t in enumerate(names, start=1):
                fo = row_of(U, o, t, feats, tr)
                flo, miss_o = U[o]["th"].flags(fo)
                nf_o = sum(flo.values())
                fr = row_of(U, r_, t, feats, tr)
                flr, miss_r = U[r_]["th"].flags(fr)
                nf_r = sum(flr.values())
                base = {"origin_date": o, "baseline_rule": rule, "slot_id": f"{rule}{k}",
                        "security_id": t}
                src_o = fo.get("accession") or ""
                src_r = fr.get("accession") or ""
                x1_entry = "VETO" if nf_o >= 2 else "KEEP"
                x3_entry = "VETO" if (x1_entry == "VETO" or (so.get("bad") == 1 and
                                                            U[o]["th"].refinancing(fo))) else "KEEP"
                x1_hold = "EXIT_TO_QQQ" if (nf_r >= 2 and nf_r > nf_o) else "HOLD"
                x3_hold = "EXIT_TO_QQQ" if (x1_hold == "EXIT_TO_QQQ" or (sr.get("bad") == 1 and
                                                                     U[r_]["th"].refinancing(fr))) else "HOLD"
                mech = "HOLD" if t in picks[r_][rule] else "EXIT_TO_QQQ"
                reasons_o = "|".join(k_ for k_, v in flo.items() if v) or "NONE"
                reasons_r = "|".join(k_ for k_, v in flr.items() if v) or "NONE"
                for arm, task, dd, act, why, src, mv in (
                        ("X0", "entry", o, "KEEP", "BASELINE", "", "rule:X0"),
                        ("X1", "entry", o, x1_entry, reasons_o, src_o, "rule:X1-v1"),
                        ("X3", "entry", o, x3_entry, reasons_o + ("|STATE_REFI" if x3_entry != x1_entry else ""),
                         src_o, "rule:X3m-v1"),
                        ("X0", "hold", r_, "HOLD", "BASELINE", "", "rule:X0"),
                        ("X1", "hold", r_, x1_hold, reasons_r, src_r, "rule:X1-v1"),
                        ("X3", "hold", r_, x3_hold, reasons_r + ("|STATE_REFI" if x3_hold != x1_hold else ""),
                         src_r, "rule:X3m-v1"),
                        ("MECH", "hold", r_, mech, "RULE_RESELECT" if mech != "HOLD" else "STILL_SELECTED",
                         "", "rule:MECH-v1")):
                    cut = dd
                    out.append(dict(base, decision_date=dd, task=task, arm=arm,
                                    baseline_action="KEEP" if task == "entry" else "HOLD",
                                    evidence_action=act, reason_code=why, source_ids=src,
                                    evidence_cutoff=cut + "T16:00:00-04:00/05:00 close",
                                    abstain=int(why.startswith("STALE")), model_version=mv,
                                    prompt_hash="", judgment_type="RULE",
                                    flags_origin=nf_o, flags_reeval=nf_r,
                                    missing_origin="|".join(miss_o), missing_reeval="|".join(miss_r),
                                    state_bad_origin=so.get("bad"), state_bad_reeval=sr.get("bad")))
    return pd.DataFrame(out)


def candidates_table(B: dict) -> pd.DataFrame:
    rows = []
    for ds in B["dates"]:
        U = B["universe"][ds]
        f = U["frame"]
        slot = {}
        for rule, names in B["picks"][ds].items():
            for k, t in enumerate(names, start=1):
                slot.setdefault(t, []).append(f"{rule}{k}")
        for _, r in f.iterrows():
            miss = []
            if not r["eligible"]:
                miss.append("NO_DECISION_OR_EXECUTION_PRICE")
            if r["issuer_id"] == "NO_CIK":
                miss.append("NO_CIK")
            if r["prior_rank_12m"] is None or pd.isna(r["prior_rank_12m"]):
                miss.append("NO_PRIOR_RANK_12M")
            if r["discrepancy_flag"]:
                miss.append("RANK_DISCREPANCY:" + r["discrepancy_flag"])
            rows.append({
                "decision_date": ds, "issuer_id": r["issuer_id"], "security_id": r["security_id"],
                "universe_version": D.UNIVERSE_VERSION, "ticker": r["ticker"], "sector": r["sector"],
                "available_at": r["snapshot"], "cap_rank": r["cap_rank"],
                "prior_rank_12m": r["prior_rank_12m"], "mom_12_1": r["mom_12_1"],
                "baseline_slot": "|".join(slot.get(r["security_id"], [])),
                "candidate_role": "incumbent" if r["cap_rank"] <= 5 else "challenger",
                "state_month": U["state"]["state_month"], "eligible": bool(r["eligible"]),
                "missing_reason": "|".join(miss)})
    return pd.DataFrame(rows)


def evidence_table(B: dict) -> pd.DataFrame:
    rows = []
    keep = ("accession", "form", "period", "periodEnd", "availableFrom", "acceptedDate",
            "filingAgeDays", "stale", "revenueTtm", "revenueGrowth", "netIncomeTtm", "ocfTtm",
            "fcfTtm", "grossProfitToAssets", "accrualsToAssets", "assetGrowth", "inventoryGrowth",
            "receivablesGrowth", "goodwillGrowth", "goodwillToAssetsChange", "shareCountChange",
            "operatingMargin", "debtToEquity", "roe", "price12m", "psExpansion")
    for ds in B["dates"]:
        U = B["universe"][ds]
        for _, r in U["frame"].iterrows():
            fr = r["_feature"]
            fl, miss = U["th"].flags(fr)
            row = {"decision_date": ds, "issuer_id": r["issuer_id"], "security_id": r["security_id"],
                   "universe_version": D.UNIVERSE_VERSION}
            row.update({k: fr.get(k) for k in keep})
            row.update(fl)
            row["flag_count"] = sum(fl.values())
            row["refinancing_need"] = int(U["th"].refinancing(fr))
            row["missing_inputs"] = "|".join(miss)
            rows.append(row)
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Deep-review sample (brief B / LOCK 6)
# --------------------------------------------------------------------------- #
def review_sample(B: dict) -> pd.DataFrame:
    U, picks = B["universe"], B["picks"]
    origins = [d for d in B["dates"] if FIRST_ORIGIN <= d <= LAST_ORIGIN]
    chosen = []
    for code, lo, hi in PERIODS:
        for rule in ("I", "C"):
            pool = []
            for o in origins:
                if not (lo <= o <= hi):
                    continue
                f = U[o]["frame"].set_index("security_id")
                for t in picks[o][rule]:
                    iid = f.at[t, "issuer_id"]
                    h = hashlib.sha256(f"SAT-01|{o}|{iid}".encode()).hexdigest()
                    pool.append((h, o, t, iid))
            pool.sort()
            seen = set()
            n = 0
            for h, o, t, iid in pool:
                if (o, iid) in seen:
                    continue
                seen.add((o, iid))
                chosen.append({"period": code, "role": rule, "origin_date": o, "security_id": t,
                               "issuer_id": iid, "sha": h, "bundle_kind": "case"})
                n += 1
                if n == 2:
                    break
    out = []
    for c in chosen:
        out.append(c)
        ctrl = matched_control(U[c["origin_date"]]["frame"], picks[c["origin_date"]], c["security_id"])
        f = U[c["origin_date"]]["frame"].set_index("security_id")
        out.append(dict(c, security_id=ctrl, issuer_id=f.at[ctrl, "issuer_id"], bundle_kind="control"))
    df = pd.DataFrame(out)
    df["packet_id"] = [hashlib.sha256(f"SAT-01|packet|{r.origin_date}|{r.issuer_id}|{r.bundle_kind}".encode()
                                      ).hexdigest()[:10] for r in df.itertuples()]
    return df


def matched_control(frame: pd.DataFrame, picks_d: dict, t: str) -> str:
    """Same industry first; then nearest cap rank and momentum rank among non-picks."""
    used = {x for names in picks_d.values() for x in names}
    e = frame[frame["eligible"]].copy()
    e["mom_pct"] = e["mom_12_1"].rank(pct=True)
    me = e[e["security_id"] == t].iloc[0]
    pool = e[~e["security_id"].isin(used)].copy()
    same = pool[pool["sector"] == me["sector"]]
    use = same if len(same) else pool
    use = use.assign(dist=(use["cap_rank"] - me["cap_rank"]).abs() / 50.0
                     + (use["mom_pct"] - me["mom_pct"]).abs().fillna(1.0))
    return use.sort_values(["dist", "security_id"]).iloc[0]["security_id"]


def controls_table(B: dict) -> pd.DataFrame:
    rows = []
    for o in [d for d in B["dates"] if FIRST_ORIGIN <= d <= LAST_ORIGIN]:
        f = B["universe"][o]["frame"]
        for rule in ("I", "C", "P"):
            for k, t in enumerate(B["picks"][o][rule], start=1):
                c = matched_control(f, B["picks"][o], t)
                same = f.set_index("security_id").at[c, "sector"] == f.set_index("security_id").at[t, "sector"]
                rows.append({"origin_date": o, "baseline_rule": rule, "slot_id": f"{rule}{k}",
                             "security_id": t, "control_id": c, "same_industry": bool(same)})
    return pd.DataFrame(rows)


def fmt(x, pct=False, nd=1):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    return f"{x * 100:.{nd}f}%" if pct else f"{x:.{nd}f}"


def packet_text(B: dict, feats: dict, tr: pd.DataFrame, row, when: str, task: str) -> str:
    U = B["universe"]
    f = U[when]["frame"].set_index("security_id")
    t = row.security_id
    fr = row_of(U, when, t, feats, tr)
    fl, miss = U[when]["th"].flags(fr)
    st = U[when]["state"]
    rank_hist = []
    for k in (-4, -2, 0):
        d = quarter_plus(B["dates"], when, k) if k >= 0 else B["dates"][max(0, B["dates"].index(when) + k)]
        if d and t in U[d]["frame"]["security_id"].values:
            rank_hist.append(f"{d}: {int(U[d]['frame'].set_index('security_id').at[t, 'cap_rank'])}")
        elif d:
            rank_hist.append(f"{d}: >50")
    rev = fr.get("revenueTtm")
    fcf = fr.get("fcfTtm")
    fcf_txt = "n/a" if fcf is None else f"{fcf / 1e9:,.1f}bn"
    lines = [
        f"## packet {row.packet_id} · task={task} · cutoff={when} close",
        f"- industry: {f.at[t, 'sector'] if t in f.index else row_of_sector(U, row)}",
        f"- cap rank history (1=largest, #352 proxy): {', '.join(rank_hist)}",
        f"- 12-1 momentum: {fmt(f.at[t, 'mom_12_1'], pct=True) if t in f.index else 'n/a'}",
        f"- latest visible filing: {fr.get('form')} period {fr.get('period')} (end {fr.get('periodEnd')}), "
        f"available {fr.get('availableFrom')}, age {fr.get('filingAgeDays')} days",
        f"- revenue TTM: {'n/a' if rev is None else f'{rev/1e9:,.0f}bn USD'}; growth {fmt(fr.get('revenueGrowth'), True)}",
        f"- operating margin {fmt(fr.get('operatingMargin'), True)}; ROE {fmt(fr.get('roe'), True)}; "
        f"debt/equity {fmt(fr.get('debtToEquity'), nd=2)}",
        f"- FCF TTM {fcf_txt}; "
        f"accruals/assets {fmt(fr.get('accrualsToAssets'), True)}; gross profit/assets {fmt(fr.get('grossProfitToAssets'), True)}",
        f"- asset growth {fmt(fr.get('assetGrowth'), True)}; share count change {fmt(fr.get('shareCountChange'), True)}; "
        f"inventory growth {fmt(fr.get('inventoryGrowth'), True)}; receivables growth {fmt(fr.get('receivablesGrowth'), True)}; "
        f"goodwill growth {fmt(fr.get('goodwillGrowth'), True)}",
        f"- 12m price return {fmt(fr.get('price12m'), True)}; implied P/S expansion {fmt(fr.get('psExpansion'), True)}",
        f"- X1 flags: {', '.join(k for k, v in fl.items() if v) or 'none'}; missing: {', '.join(miss) or 'none'}",
        f"- economic state ({st['state_month']}): recession prob {fmt(st.get('rec_prob'), nd=3)}, "
        f"credit stress {st.get('credit_stress')}",
    ]
    return "\n".join(lines)


def row_of_sector(U, row):
    return "n/a"


def write_packets(B: dict, feats: dict, tr: pd.DataFrame, sample: pd.DataFrame, path: Path) -> str:
    parts = ["# SAT-01 review packets (anonymized; no outcomes)\n",
             "Identities are withheld. Numbers are those visible at each cutoff.\n"]
    for r in sample.itertuples():
        parts.append(packet_text(B, feats, tr, r, r.origin_date, "entry"))
        if r.bundle_kind == "case":
            re_ = quarter_plus(B["dates"], r.origin_date, 2)
            parts.append(packet_text(B, feats, tr, r, re_, "hold (bought at origin "
                                     f"{r.origin_date}; re-evaluation)"))
    text = "\n\n".join(parts) + "\n"
    path.write_text(text)
    return D.sha256_bytes(text.encode())


def main(out: Path = HERE / "results", panel: pd.DataFrame | None = None) -> dict:
    import pickle
    scratch = Path("/tmp/claude-0/s/398978651907/scratchpad/sat")
    prices = D.extract_prices(set(), scratch / "prices.json.gz") if (scratch / "prices.json.gz").exists() else None
    support, support_sha = D.load_support()
    if prices is None:
        weekly = D.weekly_ranks(support)
        prices = D.extract_prices(set(weekly[weekly.cap_rank <= D.TOP_N].priceTicker) | set(D.BENCH),
                                  scratch / "prices.json.gz")
    tr = D.decision_panel_v1(prices) if panel is None else panel
    weekly = D.weekly_ranks(support)
    tick = set(weekly[weekly.cap_rank <= D.TOP_N].priceTicker)
    recs, fund_hashes = D.load_filings(tick)
    feats = {t: D.filing_features(recs[t]) for t in tick}
    states, state_hashes = load_states()
    B = build(tr, support, feats, states)
    out.mkdir(parents=True, exist_ok=True)
    cand = candidates_table(B)
    cand.to_csv(out / "candidates.csv", index=False)
    ev = evidence_table(B)
    ev.to_csv(out / "evidence.csv", index=False)
    dec = decisions(B, feats, tr)
    ctrl = controls_table(B)
    ctrl.to_csv(out / "controls.csv", index=False)
    sample = review_sample(B)
    sample.to_csv(out / "review_sample.csv", index=False)
    packet_sha = write_packets(B, feats, tr, sample, out / "review_packets.md")
    meta = {"supportSha256": support_sha, "fundamentalsSha256": fund_hashes,
            "statesSha256": state_hashes, "priceManifest": prices["manifest"],
            "packetSha256": packet_sha}
    (out / "inputs.json").write_text(json.dumps(meta, indent=1, sort_keys=True))
    with open(scratch / "B.pkl", "wb") as fh:
        pickle.dump({"picks": B["picks"], "dates": B["dates"],
                     "exe": {d: B["universe"][d]["exe"] for d in B["dates"]}}, fh)
    return {"B": B, "dec": dec, "cand": cand, "ev": ev, "ctrl": ctrl, "sample": sample,
            "tr": tr, "feats": feats, "meta": meta}


if __name__ == "__main__":
    r = main()
    r["dec"].to_csv(HERE / "results" / "decisions_rule.csv", index=False)
    print(json.dumps(r["meta"], indent=1)[:800])
