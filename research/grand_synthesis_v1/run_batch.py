"""grand-synthesis-batch-v1: ONE batched historical test for the cells existing results leave open. GATED.

Modes
  synthetic            the block functions on INVENTED series (labels SYN_*); reads no vendor file, takes no lock.
  fetch --inputs DIR   download the GAB-pinned files the protocol names and verify their digests (no return is parsed).
  execute --approval-comment ID --inputs DIR
                       owner-authorized one-shot: authorization pins -> direct owner comment -> digest check ->
                       atomic lock ref -> marker -> blocks A-E -> result JSON + Korean tables.

Every statistic reuses existing code: regime-conditional-alpha-v1 (track_a: tables, regimes, analyse_leg, KR legs) and
global_alpha_buffett_v1 (economics.leg_economics, horizon_stats NW). Nothing here re-estimates a stored single-leg result.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import pathlib
import sys
import urllib.request

import numpy as np
import pandas as pd

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "research" / "regime_conditional_alpha_v1"))
sys.path.insert(0, str(REPO / "research" / "global_alpha_buffett_v1" / "code"))
sys.path.insert(0, str(REPO / "scripts"))
import economics as ec  # noqa: E402
import horizon_stats as hs  # noqa: E402
import track_a as ta  # noqa: E402
from sources import jkp_rows  # noqa: E402

PROTOCOL_PATH = HERE / "protocol.json"
PROTOCOL = json.loads(PROTOCOL_PATH.read_text())
B = PROTOCOL["blocks"]
AUTH_PATH = REPO / "docs" / "research-program" / "authorizations" / "grand-synthesis-batch-v1.json"
RESULTS = HERE / "results"
LOCK_REF = "refs/tags/grand-synthesis-batch-v1-execution-lock"
ACKNOWLEDGMENTS = ("oneShotBatch", "anyFailureAfterTheLockConsumesTheBatch", "developmentEvidenceNotValidation",
                   "noProductionLedgerOrWeightChange")
HARNESS = ("research/grand_synthesis_v1/run_batch.py", "research/grand_synthesis_v1/protocol.json")


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ------------------------------------------------------------------ statistics (pure; synthetic-testable)
def nw(x: np.ndarray) -> dict:
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 24:
        return {"months": int(len(x)), "annPct": None, "t": None, "p": None}
    se = hs.nw_se_mean(x, hs.nw_lag(len(x)))
    t = float(x.mean() / se) if se > 0 else None
    p = None if t is None else float(math.erfc(abs(t) / math.sqrt(2)))
    return {"months": int(len(x)), "annPct": round(1200 * x.mean(), 3), "t": None if t is None else round(t, 3),
            "p": p}


def window(s: pd.Series, start: str | None, end: str | None) -> pd.Series:
    s = s.dropna()
    if start:
        s = s[s.index >= pd.Period(start, "M")]
    if end:
        s = s[s.index <= pd.Period(end, "M")]
    return s


def describe(r: pd.Series, mkt: pd.Series, rf: pd.Series, reg, rt, reg2=None) -> dict:
    """Economics + regime/horizon table for one simple-return series against its market."""
    idx = r.dropna().index.intersection(mkt.dropna().index).intersection(rf.dropna().index)
    r, m, f = r.reindex(idx), mkt.reindex(idx), rf.reindex(idx)
    x = np.log1p(r) - np.log1p(m)
    out = {"economics": ec.leg_economics(r.to_numpy(), m.to_numpy(), f.to_numpy()),
           "regime": ta.analyse_leg(x, reg, rt, reg2), "full": nw(x.to_numpy()),
           "recent2013": nw(window(x, "2013-01", None).to_numpy()),
           "since2000": nw(window(x, "2000-01", None).to_numpy())}
    out["label"] = label(out)
    return out


def label(d: dict) -> str:
    """Descriptive label of the protocol's decisionLanguage (never a decision by itself)."""
    full, rec = d["full"]["annPct"], d["recent2013"]["annPct"]
    if full is None:
        return "NOT_TESTED"
    blocks = d["regime"].get("blocks", {})
    pos = sum(1 for v in blocks.values() if v.get("months") and v.get("annExcessPct", 0) > 0)
    be = d["economics"]["costSensitivity"].get("breakEvenAnnualCost")
    be_ok = be is not None and be >= 0.01
    if full > 0 and rec is not None and rec > 0 and pos >= 3 and be_ok:
        return "ECONOMICALLY_PROMISING_EXPLORATORY"
    return "NOT_SUPPORTED"


def mix(series: dict[str, pd.Series], names: list[str]) -> pd.Series:
    df = pd.concat([series[n] for n in names], axis=1, keys=names).dropna()
    return df.mean(axis=1)


def corr(series: dict[str, pd.Series], mkt: pd.Series, start: str | None, end: str | None) -> dict:
    df = pd.concat({k: window(np.log1p(v) - np.log1p(mkt), start, end) for k, v in series.items()}, axis=1).dropna()
    return {"months": int(len(df)), "matrix": df.corr().round(3).to_dict()}


def diversification(series: dict[str, pd.Series], names: list[str], mkt: pd.Series) -> dict:
    comp = {n: np.log1p(series[n]) - np.log1p(mkt) for n in names}
    df = pd.concat(comp, axis=1).dropna()
    mx = np.log1p(mix(series, names).reindex(df.index)) - np.log1p(mkt.reindex(df.index))
    te = {k: float(v.std() * math.sqrt(12)) for k, v in df.items()}
    ir = {k: float(v.mean() * 12 / te[k]) if te[k] > 0 else None for k, v in df.items()}
    mte = float(mx.std() * math.sqrt(12))
    return {"months": int(len(df)), "mixTePct": round(100 * mte, 2),
            "meanComponentTePct": round(100 * float(np.mean(list(te.values()))), 2),
            "mixIr": round(float(mx.mean() * 12 / mte), 3) if mte > 0 else None,
            "meanComponentIr": round(float(np.mean([v for v in ir.values() if v is not None])), 3)}


def block_a(legs: dict[str, pd.Series], corners: dict[str, pd.Series], mkt, rf, reg, rt, reg2) -> dict:
    out = {}
    for cid, spec in B["A_US_JOINT_VS_MIX"]["cells"].items():
        if cid not in corners:
            out[cid] = {"class": "NOT_TESTED", "reason": "CORNER_SERIES_MISSING"}
            continue
        pool = {**legs, "MARKET": mkt}
        m = mix(pool, spec["components"])
        c = corners[cid]
        d = (np.log1p(c) - np.log1p(m)).dropna()
        d = window(d, *PROTOCOL["samples"]["US_COMMON"])
        out[cid] = {"cornerMinusMix": nw(d.to_numpy()),
                    "cornerMinusMixRecent2013": nw(window(d, "2013-01", None).to_numpy()),
                    "corner": describe(c, mkt, rf, reg, rt, reg2), "mix": describe(m, mkt, rf, reg, rt, reg2)}
    return out


def block_b(legs: dict[str, pd.Series], ls: dict[str, pd.Series], mkt, rf, reg, rt, reg2) -> dict:
    spec = B["B_US_CORRELATION_AND_MIXES"]
    have = {k: legs[k] for k in spec["legs"] if k in legs}
    common = PROTOCOL["samples"]["US_COMMON"]
    out = {"correlationLongOnlyExcess": corr(have, mkt, *common),
           "correlationLongShort": {"months": None, "matrix": None}, "mixes": {}}
    if ls:
        lsdf = pd.concat({k: window(np.log1p(v), *common) for k, v in ls.items()}, axis=1).dropna()
        out["correlationLongShort"] = {"months": int(len(lsdf)), "matrix": lsdf.corr().round(3).to_dict()}
    for mid, names in spec["mixes"].items():
        if any(n not in have for n in names):
            out["mixes"][mid] = {"class": "NOT_TESTED", "reason": "COMPONENT_MISSING"}
            continue
        m = mix(have, names)
        out["mixes"][mid] = {"describe": describe(m, mkt, rf, reg, rt, reg2),
                             "primarySample": nw(window(np.log1p(m) - np.log1p(mkt), *common).to_numpy()),
                             "diversification": diversification(have, names, mkt)}
    return out


def block_c(regions: dict[str, dict]) -> dict:
    """regions[name] = {"legs": {leg: series}, "mkt": series, "rf": series} or {"error": reason}."""
    out, positive = {}, {}
    for name, r in regions.items():
        if "error" in r:
            out[name] = {"class": "NOT_TESTED", "reason": r["error"]}
            continue
        mkt, rf = r["mkt"], r["rf"]
        reg, _ = ta.expost_regimes(mkt.dropna())
        rt = ta.realtime_states(mkt.dropna())
        res = {}
        for leg, s in r["legs"].items():
            res[leg] = describe(s, mkt, rf, reg, rt)
            if res[leg]["full"]["annPct"] is not None:
                positive.setdefault(leg, []).append(res[leg]["full"]["annPct"] > 0)
        if len(r["legs"]) == 4:
            res["MIX4"] = describe(mix(r["legs"], list(r["legs"])), mkt, rf, reg, rt)
        out[name] = res
    out["_signCount"] = {k: {"positive": int(sum(v)), "regions": len(v)} for k, v in positive.items()}
    return out


def block_d(legs: dict[str, pd.Series], mkt, rf, reg, rt, reg2) -> dict:
    spec = B["D_KR_CORRELATION_AND_MIXES"]
    out = {"correlationLongOnlyExcess": corr(legs, mkt, None, None), "mixes": {}}
    for mid, names in spec["mixes"].items():
        if any(n not in legs for n in names):
            out["mixes"][mid] = {"class": "NOT_TESTED", "reason": "COMPONENT_MISSING"}
            continue
        m = mix(legs, names)
        out["mixes"][mid] = {"describe": describe(m, mkt, rf, reg, rt, reg2),
                             "primarySample": nw((np.log1p(m) - np.log1p(mkt)).dropna().to_numpy()),
                             "diversification": diversification(legs, names, mkt)}
    return out


# ------------------------------------------------------------------ block E: OSAP long-only publication decay
def long_port(df: pd.DataFrame) -> str | None:
    """'10' or '01' from the vendor's own LS identity; None if neither matches."""
    w = df.pivot_table(index="date", columns="port", values="ret").dropna(subset=["01", "10", "LS"])
    if w.empty:
        return None
    if np.max(np.abs(w["LS"] - (w["10"] - w["01"]))) <= 1e-6:
        return "10"
    if np.max(np.abs(w["LS"] - (w["01"] - w["10"]))) <= 1e-6:
        return "01"
    return None


def clustered_mean(y: np.ndarray, cluster: np.ndarray) -> dict:
    n = len(y)
    if n < 24:
        return {"obs": int(n), "annPct": None, "t": None, "p": None}
    u = y - y.mean()
    s = pd.Series(u).groupby(cluster).sum().to_numpy()
    se = math.sqrt(float(s @ s)) / n
    t = float(y.mean() / se) if se > 0 else None
    return {"obs": int(n), "months": int(len(np.unique(cluster))), "annPct": round(1200 * float(y.mean()), 3),
            "t": None if t is None else round(t, 3), "p": None if t is None else float(math.erfc(abs(t) / math.sqrt(2)))}


def within_ols(panel: pd.DataFrame) -> dict:
    """y on POST_SAMPLE and POST_PUB dummies with signal fixed effects (within), SE clustered by month."""
    p = panel.copy()
    p["ps"] = (p["period"] == "POST_SAMPLE_PRE_PUB").astype(float)
    p["pp"] = (p["period"] == "POST_PUB").astype(float)
    g = p.groupby("signal")
    Y = (p["y"] - g["y"].transform("mean")).to_numpy()
    X = np.column_stack([(p[c] - g[c].transform("mean")).to_numpy() for c in ("ps", "pp")])
    xtx = X.T @ X
    if np.linalg.matrix_rank(xtx) < 2:
        return {"status": "NOT_ESTIMABLE"}
    beta = np.linalg.solve(xtx, X.T @ Y)
    e = Y - X @ beta
    meat = np.zeros((2, 2))
    for _, idx in pd.Series(range(len(p))).groupby(p["date"].to_numpy()):
        sc = X[idx.to_numpy()].T @ e[idx.to_numpy()]
        meat += np.outer(sc, sc)
    inv = np.linalg.inv(xtx)
    cov = inv @ meat @ inv
    se = np.sqrt(np.diag(cov))
    ins = p.loc[p["period"] == "IN_SAMPLE", "y"].mean()
    res = {"status": "OK", "signals": int(p["signal"].nunique()), "obs": int(len(p))}
    for i, k in enumerate(("POST_SAMPLE_PRE_PUB", "POST_PUB")):
        res[k] = {"coefAnnPct": round(1200 * beta[i], 3), "t": round(float(beta[i] / se[i]), 3) if se[i] > 0 else None,
                  "ratioToInSampleMean": round(float(beta[i] / ins), 3) if ins and ins > 0 else None}
    res["inSampleMeanAnnPct"] = round(1200 * float(ins), 3)
    return res


def osap_panel(ports: pd.DataFrame, timeline: pd.DataFrame, mkt: pd.Series) -> tuple[pd.DataFrame, dict]:
    tl = timeline.set_index("acronym")
    rows, excluded = [], {"NOT_IN_TIMELINE": 0, "LS_IDENTITY_UNMATCHED": 0}
    lm = np.log1p(mkt)
    for sig, df in ports.groupby("signalname"):
        if sig not in tl.index:
            excluded["NOT_IN_TIMELINE"] += 1
            continue
        lp = long_port(df)
        if lp is None:
            excluded["LS_IDENTITY_UNMATCHED"] += 1
            continue
        s = df[df["port"] == lp].set_index("date")["ret"] / 100.0
        s.index = pd.PeriodIndex(pd.to_datetime(s.index), freq="M")
        y = (np.log1p(s) - lm.reindex(s.index)).dropna()
        t = tl.loc[sig]
        yr = y.index.year
        per = np.where(yr <= int(t["sampleEndYear"]), "IN_SAMPLE",
                       np.where(yr <= int(t["publicationYear"]), "POST_SAMPLE_PRE_PUB", "POST_PUB"))
        keep = yr >= int(t["sampleStartYear"])
        rows.append(pd.DataFrame({"signal": sig, "date": y.index[keep].astype(str), "y": y.to_numpy()[keep],
                                  "period": per[keep], "category": t["categoryEconomic"]}))
    panel = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(
        columns=["signal", "date", "y", "period", "category"])
    return panel, excluded


def block_e(variants: dict[str, pd.DataFrame | str], timeline: pd.DataFrame, mkt: pd.Series) -> dict:
    out = {}
    for name, ports in variants.items():
        if isinstance(ports, str):
            out[name] = {"class": "NOT_TESTED", "reason": ports}
            continue
        panel, excluded = osap_panel(ports, timeline, mkt)
        res = {"excluded": excluded, "pooled": {}, "byCategoryPostPub": {}}
        for per in ("IN_SAMPLE", "POST_SAMPLE_PRE_PUB", "POST_PUB"):
            q = panel[panel["period"] == per]
            res["pooled"][per] = clustered_mean(q["y"].to_numpy(), q["date"].to_numpy())
        res["decay"] = within_ols(panel) if len(panel) else {"status": "NOT_ESTIMABLE"}
        for cat, q in panel[panel["period"] == "POST_PUB"].groupby("category"):
            res["byCategoryPostPub"][cat] = clustered_mean(q["y"].to_numpy(), q["date"].to_numpy())
        res["signalsPositivePostPub"] = {
            "positive": int((panel[panel.period == "POST_PUB"].groupby("signal")["y"].mean() > 0).sum()),
            "signals": int(panel[panel.period == "POST_PUB"]["signal"].nunique())}
        out[name] = res
    return out


# ------------------------------------------------------------------ multiplicity and decisions
def primary_slots(res: dict) -> dict:
    def g(path):
        cur = res
        for k in path:
            if not isinstance(cur, dict) or k not in cur:
                return None
            cur = cur[k]
        return cur
    slots = {c: g(["A", c, "cornerMinusMix"]) for c in B["A_US_JOINT_VS_MIX"]["cells"]}
    slots["B_M4"] = g(["B", "mixes", "M4_VALUE_MOMENTUM_PROFIT", "primarySample"])
    slots["D_K4"] = g(["D", "mixes", "K4_VALUE_MOMENTUM_PROFIT", "primarySample"])
    slots["E_POST_PUB"] = g(["E", "DecilesVW", "pooled", "POST_PUB"])
    pvals = {k: (v or {}).get("p") for k, v in slots.items()}
    adj = hs.holm(pvals)
    out = {}
    for k, v in slots.items():
        est = (v or {}).get("annPct")
        a = adj.get(k)
        cls = "NOT_TESTED" if est is None else (
            "STATISTICALLY_SUPPORTED" if a is not None and a < 0.05 else "NOT_SUPPORTED")
        out[k] = {"annPct": est, "t": (v or {}).get("t"), "p": pvals[k], "holmP": a, "class": cls,
                  "sign": None if est is None else ("+" if est > 0 else "-")}
    return out


# ------------------------------------------------------------------ inputs
def manifest() -> dict:
    rows = {}
    for rel in PROTOCOL["inputs"]["manifests"]:
        for line in (REPO / rel).read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                rows[r["localName"]] = r
    return rows


def needed_files() -> dict[str, list[str]]:
    """{block: [localName]} — exact files each block needs."""
    us_large = [v[0] for v in ta.US_LARGE.values()]
    a = sorted({c["corner"][0] for c in B["A_US_JOINT_VS_MIX"]["cells"].values()} | set(us_large) |
               {"F-F_Research_Data_Factors_CSV.zip"})
    b = sorted(set(us_large) | {"F-F_Research_Data_Factors_CSV.zip", "F-F_Research_Data_5_Factors_2x3_CSV.zip",
                                "F-F_Momentum_Factor_CSV.zip"})
    c = {}
    for key, pre in B["C_INTERNATIONAL_REPLICATION"]["regions"].items():
        c[key] = [f"{key}_5_Factors_CSV.zip"] + [f"{pre}_{v[0]}" for v in B["C_INTERNATIONAL_REPLICATION"]["legs"].values()]
    d = ["[kor]_[mkt]_[monthly]_[vw_cap].zip", "portfolios_[kor]_[all_factors]_[monthly]_[vw_cap].zip",
         "F-F_Research_Data_Factors_CSV.zip"]
    e = B["E_OSAP_LONG_ONLY_PUBLICATION_DECAY"]["files"] + ["F-F_Research_Data_Factors_CSV.zip"]
    return {"A": a, "B": b, **{f"C:{k}": v for k, v in c.items()}, "D": d, "E": e}


def fetch(inp: pathlib.Path, opener=urllib.request.urlopen) -> dict:
    inp.mkdir(parents=True, exist_ok=True)
    man = manifest()
    status = {}
    for name in sorted({f for fs in needed_files().values() for f in fs}):
        if name not in man:
            status[name] = "NOT_IN_MANIFEST"
            continue
        p = inp / name
        if not p.exists() or sha(p) != man[name]["sha256"]:
            try:
                p.write_bytes(opener(man[name]["url"], timeout=180).read())
            except Exception as error:  # noqa: BLE001 - recorded, isolates the block
                status[name] = f"FETCH_FAILED: {type(error).__name__}"
                continue
        status[name] = "OK" if sha(p) == man[name]["sha256"] else "SOURCE_DIGEST_MISMATCH"
    return status


def block_ready(status: dict) -> dict:
    return {blk: next((f"{f}:{status.get(f, 'MISSING')}" for f in files if status.get(f) != "OK"), None)
            for blk, files in needed_files().items()}


# ------------------------------------------------------------------ real run (only after the gate)
def run_real(inp: pathlib.Path, ready: dict) -> dict:
    res: dict = {"blockStatus": {k: ("OK" if v is None else f"NOT_TESTED: {v}") for k, v in ready.items()}}
    ff = ta.table(inp, "F-F_Research_Data_Factors_CSV.zip", "")
    rf, mkt = ff["RF"], ff["Mkt-RF"] + ff["RF"]
    reg, _ = ta.expost_regimes(mkt)
    reg2, _ = ta.expost_regimes(mkt, 36)
    rt = ta.realtime_states(mkt)
    legs = {}
    if ready["A"] is None or ready["B"] is None:
        legs = {k: ta.table(inp, f, p)[c] for k, (f, p, c) in ta.US_LARGE.items()}
    for key, fn in (("A", lambda: block_a(legs, {cid: ta.table(inp, *spec["corner"][:2])[spec["corner"][2]]
                                                  for cid, spec in B["A_US_JOINT_VS_MIX"]["cells"].items()},
                                          mkt, rf, reg, rt, reg2)),
                    ("B", lambda: block_b(legs, _us_ls(inp, ff), mkt, rf, reg, rt, reg2))):
        res[key] = _isolated(fn) if ready[key] is None else {"class": "NOT_TESTED", "reason": ready[key]}
    regions = {}
    for key, pre in B["C_INTERNATIONAL_REPLICATION"]["regions"].items():
        if ready[f"C:{key}"] is not None:
            regions[key] = {"error": ready[f"C:{key}"]}
            continue
        try:
            f5 = ta.table(inp, f"{key}_5_Factors_CSV.zip", "")
            regions[key] = {"mkt": f5["Mkt-RF"] + f5["RF"], "rf": f5["RF"],
                            "legs": {leg: ta.table(inp, f"{pre}_{v[0]}", "Average Value Weight")[v[1]]
                                     for leg, v in B["C_INTERNATIONAL_REPLICATION"]["legs"].items()}}
        except Exception as error:  # noqa: BLE001 - one region never blocks another
            regions[key] = {"error": f"PARSE_FAILED: {type(error).__name__}: {error}"}
    res["C"] = _isolated(lambda: block_c(regions))
    res["D"] = _isolated(lambda: _kr(inp, rf)) if ready["D"] is None else {"class": "NOT_TESTED", "reason": ready["D"]}
    res["E"] = _isolated(lambda: _osap(inp, mkt)) if ready["E"] is None else {"class": "NOT_TESTED",
                                                                                "reason": ready["E"]}
    res["primary"] = primary_slots(res)
    return res


def _isolated(fn) -> dict:
    try:
        return fn()
    except Exception as error:  # noqa: BLE001 - a failing block is recorded, the others run
        return {"class": "NOT_TESTED", "reason": f"BLOCK_FAILED_IN_ISOLATION: {type(error).__name__}: {error}"}


def _us_ls(inp, ff) -> dict:
    f5 = ta.table(inp, "F-F_Research_Data_5_Factors_2x3_CSV.zip", "")
    mom = ta.table(inp, "F-F_Momentum_Factor_CSV.zip", "")["Mom"]
    return {"UMD": mom, "HML": ff["HML"], "RMW": f5["RMW"], "CMA": f5["CMA"]}


def _kr(inp, rf) -> dict:
    """Same construction as regime-conditional-alpha-v1 track_a.main (GAB E2 rule: >= 5 stocks, longest valid run)."""
    mk = pd.Series({pd.Period(r["date"][:7], "M"): float(r["ret"])
                    for r in jkp_rows(inp / "[kor]_[mkt]_[monthly]_[vw_cap].zip")}).sort_index()
    mkt = (mk + rf.reindex(mk.index)).dropna()
    by: dict = {}
    for r in jkp_rows(inp / "portfolios_[kor]_[all_factors]_[monthly]_[vw_cap].zip"):
        by.setdefault((r["name"], r["pf"]), {})[pd.Period(r["date"][:7], "M")] = (
            float(r["ret"]), float(r["n"]) if r["n"] not in ("", "NA") else 0)
    legs = {}
    for name, (char, pf) in ta.KR_LEGS.items():
        s = pd.Series({m: v[0] for m, v in by[(char, pf)].items() if v[1] >= 5}).sort_index()
        s = s[s.index.isin(mkt.index)]
        idx, keep = list(s.index), [s.index[-1]]
        for m in reversed(idx[:-1]):
            if m + 1 != keep[0]:
                break
            keep.insert(0, m)
        legs[name] = s.loc[keep] + rf.reindex(keep)
    reg, _ = ta.expost_regimes(mkt)
    reg2, _ = ta.expost_regimes(mkt, 36)
    return block_d(legs, mkt, rf, reg, ta.realtime_states(mkt), reg2)


def _osap(inp, mkt) -> dict:
    import pyarrow.parquet as pq  # only the OSAP block needs it
    tl = pd.read_csv(REPO / "research" / "global_alpha_buffett_v1" / "theory" / "publication-timeline.csv")
    variants = {}
    for name, f in zip(("DecilesVW", "LiqScreen_ME_gt_NYSE20pct"), B["E_OSAP_LONG_ONLY_PUBLICATION_DECAY"]["files"]):
        variants[name] = pq.read_table(inp / f, columns=["signalname", "port", "date", "ret"]).to_pandas()
    return block_e(variants, tl, mkt)


# ------------------------------------------------------------------ gate
def gh(method: str, path: str, payload: dict | None = None):
    """`path` is a FULL REST path ("repos/<owner>/<repo>/..."). The first version passed it to regime-policy-v1's `gh_api`, which
    prefixes "repos/<repository>" again, so every call went to "repos/<repo>repos/<repo>/..." and the gate refused before the lock."""
    from run_regime_policy_v1 import gh_call  # same tested `gh api -i` wrapper as regime-policy-v1, without the repository prefix
    return gh_call(method, path, payload)


def branch_lock(marker: pathlib.Path, document: dict, head: str, branch: str) -> dict:
    """regime-policy-v1's `claim_branch_lock`: exclusive marker committed alone on HEAD, one compare-and-swap push to the branch."""
    from run_regime_policy_v1 import claim_branch_lock
    return claim_branch_lock(marker, document, head, branch, repo=REPO)


def authorize(comment_id: str, git, api) -> dict:
    if not AUTH_PATH.exists():
        raise SystemExit("NO_AUTHORIZATION_FILE")
    auth = json.loads(AUTH_PATH.read_text())
    if auth.get("protocolSha256") != sha(PROTOCOL_PATH):
        raise SystemExit("AUTHORIZATION_PINS_A_DIFFERENT_PROTOCOL")
    for rel in HARNESS:
        if auth.get("harnessSha256", {}).get(rel) != sha(REPO / rel):
            raise SystemExit(f"AUTHORIZATION_PINS_DIFFERENT_CODE: {rel}")
    if any(auth.get("acknowledgments", {}).get(a) is not True for a in ACKNOWLEDGMENTS):
        raise SystemExit("ACKNOWLEDGMENTS_INCOMPLETE")
    if not isinstance(auth.get("executionBranch"), str) or not auth["executionBranch"]:
        raise SystemExit("AUTHORIZATION_NAMES_NO_EXECUTION_BRANCH")
    for rel in (str(AUTH_PATH), *HARNESS):
        if git("status", "--porcelain", "--", rel).strip():
            raise SystemExit(f"UNCOMMITTED_CHANGE: {rel}")
    if any(RESULTS.glob("grand-synthesis-batch-v1-*.json")):
        raise SystemExit("BATCH_ALREADY_STARTED_OR_FINISHED")
    repo = auth["repository"]
    st, owner = api("GET", f"repos/{repo}")
    st2, c = api("GET", f"repos/{repo}/issues/comments/{comment_id}")
    if st != 200 or st2 != 200:
        raise SystemExit("GITHUB_READ_FAILED_NOTHING_SPENT")
    login = owner["owner"]["login"]
    if c["user"]["login"] != login or c.get("author_association") != "OWNER" or auth.get("ownerLogin") != login:
        raise SystemExit("APPROVAL_COMMENT_NOT_BY_THE_REPOSITORY_OWNER")
    if c.get("performed_via_github_app") is not None:
        raise SystemExit("APPROVAL_COMMENT_POSTED_THROUGH_AN_APP_NOT_BY_THE_OWNER")
    if sha(AUTH_PATH) not in c.get("body", ""):
        raise SystemExit("APPROVAL_COMMENT_DOES_NOT_QUOTE_THE_AUTHORIZATION_SHA256")
    st3, refs = api("GET", f"repos/{repo}/git/matching-refs/{LOCK_REF[5:]}")
    if st3 != 200 or refs:
        raise SystemExit("EXECUTION_LOCK_ALREADY_EXISTS_OR_UNREADABLE")
    return auth


def execute(comment_id: str, inp: pathlib.Path, git, api, fetcher=fetch, lock=branch_lock) -> pathlib.Path:
    auth = authorize(comment_id, git, api)
    status = fetcher(inp)
    ready = block_ready(status)
    if all(v is not None for v in ready.values()):
        raise SystemExit("NO_BLOCK_HAS_ITS_INPUTS_NOTHING_SPENT")
    head = git("rev-parse", "HEAD").strip()
    marker = RESULTS / "grand-synthesis-batch-v1-execution-started.json"
    lock_info = lock(marker, {"head": head, "inputs": status, "valuesReadBeforeMarker": 0,
                              "at": datetime.datetime.now(datetime.timezone.utc).isoformat()}, head, auth["executionBranch"])
    try:
        res = run_real(inp, ready)
    except (Exception, SystemExit) as error:
        (RESULTS / "grand-synthesis-batch-v1-failure.json").write_text(json.dumps(
            {"error": f"{type(error).__name__}: {error}", "head": head, "lock": lock_info, "consumed": True}, indent=1))
        raise SystemExit("FAILED_AFTER_LOCK_BATCH_CONSUMED") from error
    res |= {"protocolSha256": sha(PROTOCOL_PATH), "head": head, "inputs": status, "lock": lock_info,
            "evidenceClass": PROTOCOL["evidenceClass"], "investabilityLabel": PROTOCOL["investabilityLabel"]}
    out = RESULTS / "grand-synthesis-batch-v1-result.json"
    out.write_text(json.dumps(res, indent=1, default=str))
    return out


# ------------------------------------------------------------------ synthetic world
def synthetic_world(seed: int = 7) -> dict:
    rng = np.random.default_rng(seed)
    idx = pd.period_range("1960-01", "2026-09", freq="M")
    n = len(idx)
    mkt = pd.Series(0.007 + 0.045 * rng.standard_normal(n), idx)
    rf = pd.Series(0.003, idx)

    def leg(tilt, te):
        return mkt + tilt / 12 + te * rng.standard_normal(n)
    legs = {k: leg(0.01, 0.02) for k in B["B_US_CORRELATION_AND_MIXES"]["legs"]}
    corners = {k: leg(0.015, 0.03) for k in B["A_US_JOINT_VS_MIX"]["cells"]}
    ls = {k: pd.Series(0.002 + 0.03 * rng.standard_normal(n), idx) for k in ("UMD", "HML", "RMW", "CMA")}
    kr = {k: leg(0.02, 0.04) for k in ta.KR_LEGS}
    regions = {k: {"mkt": mkt, "rf": rf, "legs": {lg: leg(0.005, 0.02) for lg in
                                                 B["C_INTERNATIONAL_REPLICATION"]["legs"]}}
               for k in B["C_INTERNATIONAL_REPLICATION"]["regions"]}
    regions["Emerging"] = {"error": "SYN_SOURCE_DIGEST_MISMATCH"}
    sigs, rows = [f"SYN_{i}" for i in range(6)], []
    dates = pd.date_range("1970-01-31", "2020-12-31", freq="ME")
    for i, s in enumerate(sigs):
        for d in dates:
            p01, p10 = rng.normal(0.6, 4), rng.normal(0.9, 4)
            ls_ = (p10 - p01) if i % 2 == 0 else (p01 - p10)
            rows += [(s, "01", d, p01), (s, "10", d, p10), (s, "LS", d, ls_)]
    ports = pd.DataFrame(rows, columns=["signalname", "port", "date", "ret"])
    tl = pd.DataFrame({"acronym": sigs, "sampleStartYear": 1970, "sampleEndYear": 1995, "publicationYear": 2000,
                       "categoryEconomic": ["valuation", "momentum"] * 3})
    return {"mkt": mkt, "rf": rf, "legs": legs, "corners": corners, "ls": ls, "kr": kr, "regions": regions,
            "ports": ports, "timeline": tl}


def run_synthetic(w: dict) -> dict:
    mkt, rf = w["mkt"], w["rf"]
    reg, _ = ta.expost_regimes(mkt)
    reg2, _ = ta.expost_regimes(mkt, 36)
    rt = ta.realtime_states(mkt)
    res = {"label": "SYNTHETIC_ONLY", "A": block_a(w["legs"], w["corners"], mkt, rf, reg, rt, reg2),
           "B": block_b(w["legs"], w["ls"], mkt, rf, reg, rt, reg2), "C": block_c(w["regions"]),
           "D": block_d(w["kr"], mkt, rf, reg, rt, reg2),
           "E": block_e({"DecilesVW": w["ports"], "LiqScreen_ME_gt_NYSE20pct": "SYN_FETCH_FAILED"}, w["timeline"],
                        mkt)}
    res["primary"] = primary_slots(res)
    return res


def main(argv: list[str]) -> None:
    import argparse
    import subprocess
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["synthetic", "fetch", "execute"])
    ap.add_argument("--inputs", type=pathlib.Path)
    ap.add_argument("--approval-comment")
    a = ap.parse_args(argv)
    if a.mode == "synthetic":
        print(json.dumps(run_synthetic(synthetic_world())["primary"], indent=1))
        return
    if a.inputs is None or REPO in a.inputs.resolve().parents:
        raise SystemExit("INPUTS_MUST_BE_A_DIRECTORY_OUTSIDE_THE_REPOSITORY")
    if a.mode == "fetch":
        st = fetch(a.inputs)
        print(json.dumps({"files": st, "blocks": block_ready(st)}, indent=1))
        return

    def git(*args):
        return subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True, text=True).stdout
    print(execute(a.approval_comment, a.inputs, git, gh))


if __name__ == "__main__":
    main(sys.argv[1:])
