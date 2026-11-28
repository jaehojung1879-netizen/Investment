"""ER-G1 runner: reads the hash-verified official SPF bytes and writes aggregate results.

    python -m research.narrative_intelligence.expectation_revision.run_er_g1 --raw-dir RAW

RAW must hold the four official files named in protocol_er_g1.json; a byte-length or
SHA-256 mismatch stops the run before any value is read. Only per-target aggregates
are written; individual ID-level rows stay outside the repository. No realization,
official median, price or return is read.
"""
from __future__ import annotations

from argparse import ArgumentParser
import csv
from datetime import datetime
from hashlib import sha256
import json
import math
from pathlib import Path
import platform
import re

import numpy as np

from research.narrative_intelligence.expectation_revision import er_core as E

OUT_DEFAULT = E.HERE / "results"
SEEDS = {"block": 20261128, "permWithin": 20261129, "permPooled": 20261130, "gauss": 20261131}
REPS, PERMS, GAUSS = 10000, 2000, 2000
MIN_ID_TARGETS = 8


def file_sha(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def verify_sources(raw: Path, protocol: dict) -> dict:
    out = {}
    for name, meta in protocol["sources"].items():
        if "bytes" not in meta:
            continue
        p = raw / name
        got = file_sha(p)
        if p.stat().st_size != meta["bytes"] or got != meta["sha256"]:
            raise SystemExit(f"SOURCE_HASH_MISMATCH {name}")
        out[name] = {"bytes": meta["bytes"], "sha256": got}
    return out


def read_sheet(path: Path, sheet: str, cols):
    from openpyxl import load_workbook
    with path.open("rb") as fh:
        wb = load_workbook(fh, read_only=True, data_only=True)
        it = wb[sheet].values
        header = next(it)
        pos = [header.index(c) for c in cols]
        rows = [tuple(r[i] for i in pos) for r in it if r[0] is not None]
        wb.close()
    return rows


def read_release_dates(path: Path) -> dict:
    sig = re.compile(r"^\s*(?:(\d{4})\s+)?Q([1-4])\s+(\d+/\d+/\d{2})(\**)[ \t]+(\d+/\d+/\d{2})(\**)\s*$")
    out, year = {}, None
    for line in path.read_text(encoding="ascii").splitlines():
        m = sig.fullmatch(line)
        if not m:
            continue
        if m[1]:
            year = int(m[1])
        out[year * 4 + int(m[2]) - 1] = datetime.strptime(m[5], "%m/%d/%y").date().isoformat()
    return out


def boot(n, block, fn, seed=SEEDS["block"], reps=None):
    idx = E.block_indices(n, block, reps or REPS, seed)
    return [fn(row) for row in idx]


def summarise(obs, dist):
    lo, hi = E.ci(dist)
    return {"estimate": obs, "ci95": [lo, hi]}


def winsorize(values, lo, hi):
    return {k: min(max(v, lo), hi) for k, v in values.items()}


# --------------------------------------------------------------------- analysis

def target_records(vint, recess, releases):
    recs = []
    for T in range(E.TARGET_START, E.TARGET_STOP):
        v0, v1 = vint[T - 3], vint[T - 2]
        d = E.decompose(v0["early"], v1["late"], v0["roster"], v1["roster"])
        prof = E.revision_profile(d["revisions"], v0["early"])
        rc = recess.get(T - 3, [])
        early_all = list(v0["early"].values())
        recs.append({
            "T": T, "target": E.label(T), "earlyVintage": E.label(T - 3), "lateVintage": E.label(T - 2),
            "earlyRelease": releases.get(T - 3), "lateRelease": releases.get(T - 2),
            "decomp": d, "profile": prof, "eligible": E.eligible(d["n"]),
            "recess4Mean": float(np.mean(rc)) if rc else None, "recess4N": len(rc),
            "iqrEarlyAll": E.iqr(early_all), "iqrLateAll": E.iqr(list(v1["late"].values())),
            "turnover": 1 - d["n"]["C"] / d["n"]["union"],
            "shutdown": E.label(T) in E.SHUTDOWN, "covid": E.label(T) in E.COVID,
        })
    return recs


def pooled_rows(recs, revision_override=None):
    """ID x target rows of matched revisions (in memory only)."""
    rows = []
    for k, r in enumerate(recs):
        revs = revision_override[k] if revision_override else r["decomp"]["revisions"]
        mean_r = float(np.mean(list(revs.values())))
        early = {i: g for i, g in r["_early"].items() if i in revs}
        mean_e = float(np.mean(list(early.values())))
        for i in sorted(revs):
            rows.append((k, r["T"], i, revs[i], revs[i] - mean_r, early[i] - mean_e))
    return rows


def code_labels(labels):
    _, inv = np.unique(np.asarray(labels), return_inverse=True)
    return inv


def eta_fast(values, codes):
    values = np.asarray(values, dtype=float)
    cnt = np.bincount(codes)
    s = np.bincount(codes, weights=values)
    grand = values.mean()
    ss_b = float((s * s / np.maximum(cnt, 1)).sum() - len(values) * grand * grand)
    ss_t = float(((values - grand) ** 2).sum())
    return ss_b / ss_t


def within_target_permutations(target_idx, values, reps, seed):
    rng = np.random.Generator(np.random.PCG64(seed))
    groups = [np.flatnonzero(target_idx == t) for t in np.unique(target_idx)]
    for _ in range(reps):
        out = values.copy()
        for g in groups:
            out[g] = values[rng.permutation(g)]
        yield out


def perm_p(obs, null, greater=True):
    null = np.asarray(null)
    hits = (null >= obs).sum() if greater else (null <= obs).sum()
    return float((1 + hits) / (1 + len(null)))


def id_heterogeneity(rows, value_fn, seed):
    """eta-squared of a within-target value across IDs with >= MIN_ID_TARGETS, vs within-target permutation."""
    tk = np.array([r[0] for r in rows])
    ids = np.array([r[2] for r in rows])
    vals = np.array([value_fn(r) for r in rows], dtype=float)
    counts = {i: c for i, c in zip(*np.unique(ids, return_counts=True))}
    keep = np.array([counts[i] >= MIN_ID_TARGETS for i in ids])
    codes = code_labels(ids[keep])
    obs = eta_fast(vals[keep], codes)
    null = [eta_fast(p[keep], codes) for p in within_target_permutations(tk, vals, PERMS, seed)]
    return {"etaSquared": obs, "nullMean": float(np.mean(null)), "nullP95": E.quantile(null, 0.95),
            "pPermutation": perm_p(obs, null), "ids": int(len(np.unique(ids[keep]))), "rows": int(keep.sum())}


def within_rank(rows):
    by = {}
    for j, r in enumerate(rows):
        by.setdefault(r[0], []).append(j)
    out = np.empty(len(rows))
    for idxs in by.values():
        a = np.array([abs(rows[j][3]) for j in idxs])
        out[idxs] = E.rankdata(a) / (len(a) + 1)
    return out


def lag_pairs(rows, lag):
    key = {(r[1], r[2]): r[4] for r in rows}
    pairs = [(r[0], r[4], key[(r[1] + lag, r[2])]) for r in rows if (r[1] + lag, r[2]) in key]
    return np.array(pairs, dtype=float)


def individual_persistence(rows, lag, seed):
    pairs = lag_pairs(rows, lag)
    obs = float(np.corrcoef(pairs[:, 1], pairs[:, 2])[0, 1])
    tk = np.array([r[0] for r in rows])
    dm = np.array([r[4] for r in rows])
    pos = {(r[1], r[2]): j for j, r in enumerate(rows)}
    a_idx = np.array([pos[(r[1], r[2])] for r in rows if (r[1] + lag, r[2]) in pos])
    b_idx = np.array([pos[(r[1] + lag, r[2])] for r in rows if (r[1] + lag, r[2]) in pos])
    null = [float(np.corrcoef(p[a_idx], p[b_idx])[0, 1]) for p in within_target_permutations(tk, dm, PERMS, seed)]
    return {"lag": lag, "pairs": int(len(pairs)), "corr": obs, "nullMean": float(np.mean(null)),
            "nullCi95": E.ci(null), "pTwoSided": float(min(1.0, 2 * min(perm_p(obs, null), perm_p(obs, null, False))))}


def convergence(rows, recs_n, block):
    tk = np.array([r[0] for r in rows])
    x = np.array([r[5] for r in rows])
    y = np.array([r[4] for r in rows])
    ids = np.array([r[2] for r in rows])
    tblock = np.array([r[1] // 4 for r in rows])
    b = E.within_slope(x, y)
    se = E.twoway_cluster_se(x, y, ids, tblock)
    groups = [np.flatnonzero(tk == k) for k in range(recs_n)]

    def fn(sel):
        g = np.concatenate([groups[k] for k in sel])
        return E.within_slope(x[g], y[g])

    return {"slope": b, "blockCi95": E.ci(boot(recs_n, block, fn)), "twoWayClusterSe": se,
            "twoWayCi95": [b - 1.96 * se, b + 1.96 * se], "rows": int(len(rows))}


def key_stats(recs, block, winsor=None):
    n = len(recs)
    tot = np.array([r["decomp"]["total"] for r in recs])
    comp = np.array([r["decomp"]["composition"] for r in recs])
    rev = np.array([r["decomp"]["revision"] for r in recs])
    terms = {k: np.array([r["decomp"][k] for r in recs]) for k in E.TERMS}
    prof = [r["profile"] for r in recs]
    if winsor:
        lo, hi = winsor
        prof = [E.revision_profile(winsorize(r["decomp"]["revisions"], lo, hi), r["_early"]) for r in recs]
    mean_abs = np.array([p["meanAbs"] for p in prof])
    unch = np.array([p["shareUnchanged"] for p in prof])
    mrev = np.array([p["meanRevision"] for p in prof])
    acomp = np.abs(comp)
    return {
        "targets": n,
        "Q1_medianAbsComposition": summarise(float(np.median(acomp)), boot(n, block, lambda s: float(np.median(acomp[s])))),
        "meanAbsComposition": summarise(float(acomp.mean()), boot(n, block, lambda s: float(acomp[s].mean()))),
        "medianAbsTotal": float(np.median(np.abs(tot))),
        "medianAbsRevision": float(np.median(np.abs(rev))),
        "betaRevision": summarise(E.variance_shares(tot, terms)["revision"],
                                  boot(n, block, lambda s: E.variance_shares(tot[s], {k: v[s] for k, v in terms.items()})["revision"])),
        "corrTotalRevision": float(np.corrcoef(tot, rev)[0, 1]),
        "meanOfMeanAbsRevision": summarise(float(mean_abs.mean()), boot(n, block, lambda s: float(mean_abs[s].mean()))),
        "meanShareUnchanged": summarise(float(unch.mean()), boot(n, block, lambda s: float(unch[s].mean()))),
        "meanTargetRevision": summarise(float(mrev.mean()), boot(n, block, lambda s: float(mrev[s].mean()))),
        "autocorrLag1TargetRevision": E.autocorr(rev, 1),
    }


def run(raw: Path, out: Path) -> dict:
    protocol = E.load_protocol()
    proto_sha = file_sha(E.PROTOCOL)
    sources = verify_sources(raw, protocol)
    rows = read_sheet(raw / "Individual_RGDP.xlsx", "RGDP", ("YEAR", "QUARTER", "ID", "RGDP3", "RGDP4", "RGDP5"))
    combined = read_sheet(raw / "SPFmicrodata.xlsx", "RGDP", ("YEAR", "QUARTER", "ID", "RGDP3", "RGDP4", "RGDP5"))
    lo_v, hi_v = E.TARGET_START - 3, E.TARGET_STOP - 3
    span = lambda rs: sorted((r for r in rs if lo_v <= E.qindex(r[0], r[1]) <= hi_v),  # noqa: E731
                             key=lambda r: (r[0], r[1], r[2]))
    a, b = span(rows), span(combined)
    if a != b:
        raise SystemExit("DEDICATED_VS_COMBINED_MISMATCH")
    vint = E.build_vintages(rows)
    recess = {}
    for y, q, _i, r4 in read_sheet(raw / "SPFmicrodata.xlsx", "RECESS", ("YEAR", "QUARTER", "ID", "RECESS4")):
        if type(r4) in (int, float) and math.isfinite(r4) and 0 <= r4 <= 100:
            recess.setdefault(E.qindex(y, q), []).append(float(r4))
    releases = read_release_dates(raw / "SPFReleaseDates.txt")
    recs = target_records(vint, recess, releases)
    for r in recs:
        r["_early"] = vint[r["T"] - 3]["early"]

    # ---- integrity gate
    exact_fail = [r["target"] for r in recs if not r["decomp"]["exactIdentity"] or abs(r["decomp"]["floatResidual"]) > 1e-12]
    elig = [r for r in recs if r["eligible"]]
    integrity = {"targets": len(recs), "eligibleTargets": len(elig), "exactIdentityFailures": exact_fail,
                 "maxAbsFloatResidual": max(abs(r["decomp"]["floatResidual"]) for r in recs),
                 "dedicatedVsCombinedRowsEqual": len(a),
                 "matchedRows": sum(r["decomp"]["n"]["C"] for r in recs)}
    if exact_fail or len(elig) < 108:
        integrity["verdict"] = "STOP_INTEGRITY"
    recs = elig
    n = len(recs)
    rows_all = pooled_rows(recs)
    pooled_r = np.array([x[3] for x in rows_all])

    # ---- A
    prof = [r["profile"] for r in recs]
    mean_over = lambda key: float(np.mean([p[key] for p in prof]))  # noqa: E731
    pooled_up = float((pooled_r >= E.UNCHANGED_PP).mean())
    pooled_down = float((pooled_r <= -E.UNCHANGED_PP).mean())
    ids_all = np.array([x[2] for x in rows_all])
    uniq, cnt = np.unique(ids_all, return_counts=True)
    per_id_unch = []
    for i in uniq[cnt >= MIN_ID_TARGETS]:
        m = ids_all == i
        per_id_unch.append(float((np.abs(pooled_r[m]) < E.UNCHANGED_PP).mean()))
    A = {
        "targetMean": {k: mean_over(k) for k in ("shareUnchanged", "shareUp", "shareDown", "shareExactZero",
                                                  "shareLarge", "meanAbs", "medianAbs", "p90Abs")},
        "pooled": {"rows": int(len(pooled_r)), "shareUp": pooled_up, "shareDown": pooled_down,
                   "shareUnchanged": 1 - pooled_up - pooled_down,
                   "shareExactZero": float((np.abs(pooled_r) < E.EXACT_ZERO_PP).mean()),
                   "shareLarge": float((np.abs(pooled_r) >= E.LARGE_PP).mean()),
                   "quantiles": {str(q): E.quantile(pooled_r, q / 100) for q in (1, 5, 10, 25, 50, 75, 90, 95, 99)},
                   "meanAbs": float(np.abs(pooled_r).mean())},
        "ids": {"distinctIds": int(len(uniq)), "targetsPerIdMedian": float(np.median(cnt)), "idsWith8Plus": int((cnt >= MIN_ID_TARGETS).sum()),
                "perIdShareUnchanged": {"p10": E.quantile(per_id_unch, 0.1), "median": E.quantile(per_id_unch, 0.5),
                                        "p90": E.quantile(per_id_unch, 0.9)}},
        "unchangedHeterogeneityAcrossIds": id_heterogeneity(rows_all, lambda x: float(abs(x[3]) < E.UNCHANGED_PP), SEEDS["permWithin"]),
    }

    # ---- B and G
    tot = np.array([r["decomp"]["total"] for r in recs])
    terms = {k: np.array([r["decomp"][k] for r in recs]) for k in E.TERMS}
    shares = E.variance_shares(tot, terms)
    share_ci = {k: E.ci(boot(n, 4, lambda s, k=k: E.variance_shares(tot[s], {j: v[s] for j, v in terms.items()})[k])) for k in E.TERMS}
    comp = np.array([r["decomp"]["composition"] for r in recs])
    B = {
        "varianceShares": {k: {"estimate": shares[k], "ci95Block4": share_ci[k]} for k in E.TERMS},
        "compositionVarianceShare": float(1 - shares["revision"]),
        "meanAbsTerm": {k: float(np.abs(v).mean()) for k, v in terms.items()} | {"composition": float(np.abs(comp).mean()), "total": float(np.abs(tot).mean())},
        "meanTerm": {k: float(v.mean()) for k, v in terms.items()} | {"composition": float(comp.mean()), "total": float(tot.mean())},
        "sdTerm": {k: float(v.std(ddof=1)) for k, v in terms.items()} | {"composition": float(comp.std(ddof=1)), "total": float(tot.std(ddof=1))},
        "corrTotalRevision": float(np.corrcoef(tot, terms["revision"])[0, 1]),
        "corrRevisionComposition": float(np.corrcoef(terms["revision"], comp)[0, 1]),
        "shareTargetsAbsCompositionGe025": float((np.abs(comp) >= 0.25).mean()),
        "shareTargetsSignDisagree": float((np.sign(tot) != np.sign(terms["revision"])).mean()),
    }
    counts = {k: [r["decomp"]["n"][k] for r in recs] for k in ("A0", "A1", "P0", "P1", "C", "itemNew", "itemDrop", "entrantsValid", "exitsValid")}
    G = {"countsPerTarget": {k: {"mean": float(np.mean(v)), "median": float(np.median(v)), "min": int(min(v)), "max": int(max(v)), "sum": int(sum(v))}
                             for k, v in counts.items()},
         "exactIdentityAllTargets": not exact_fail}

    # ---- C
    diff = np.array([p["diffusion"] for p in prof])
    groups = [np.array(list(r["decomp"]["revisions"].values())) for r in recs]
    bshare = E.between_share(groups)
    rngp = np.random.Generator(np.random.PCG64(SEEDS["permPooled"]))
    sizes = np.cumsum([len(g) for g in groups])[:-1]
    null_b = [E.between_share(np.split(rngp.permutation(pooled_r), sizes)) for _ in range(PERMS)]
    rngg = np.random.Generator(np.random.PCG64(SEEDS["gauss"]))
    ref = {N: E.top20_gaussian_reference(N, GAUSS, rngg) for N in sorted({p["n"] for p in prof})}
    top = np.array([p["top20Share"] for p in prof])
    refv = np.array([ref[p["n"]] for p in prof])
    rank_vals = within_rank(rows_all)
    rows_rank = [x + (rank_vals[j],) for j, x in enumerate(rows_all)]
    C = {
        "diffusion": {"mean": float(diff.mean()), "meanAbs": float(np.abs(diff).mean()),
                      "shareAbsGeThird": float((np.abs(diff) >= 1 / 3).mean()),
                      "quantiles": {str(q): E.quantile(diff, q / 100) for q in (10, 25, 50, 75, 90)}},
        "betweenTargetShare": {"estimate": bshare, "nullExpected": (n - 1) / (len(pooled_r) - 1),
                               "nullPooledPermutationP95": E.quantile(null_b, 0.95), "pPermutation": perm_p(bshare, null_b)},
        "top20Concentration": {"observedMedian": float(np.median(top)), "gaussianReferenceMedian": float(np.median(refv)),
                               "meanExcess": float((top - refv).mean()), "excessCi95Block4": E.ci(boot(n, 4, lambda s: float((top[s] - refv[s]).mean())))},
        "absRankPersistenceAcrossIds": id_heterogeneity(rows_rank, lambda x: x[6], SEEDS["permWithin"] + 1),
    }

    # ---- D
    rev = terms["revision"]
    up_abs = pooled_r[pooled_r >= E.UNCHANGED_PP]
    dn_abs = -pooled_r[pooled_r <= -E.UNCHANGED_PP]
    z = (pooled_r - pooled_r.mean()) / pooled_r.std()
    iqr_e = np.array([p["iqrEarlyMatched"] for p in prof])
    iqr_l = np.array([p["iqrLateMatched"] for p in prof])
    okr = (iqr_e > 0) & (iqr_l > 0)
    lr = np.log(iqr_l[okr] / iqr_e[okr])
    D = {
        "direction": {"meanTargetMatchedRevision": summarise(float(rev.mean()), boot(n, 4, lambda s: float(rev[s].mean()))),
                      "shareTargetsNegative": float((rev < 0).mean()),
                      "pooledMeanAbsUp": float(up_abs.mean()), "pooledMeanAbsDown": float(dn_abs.mean()),
                      "pooledSkewness": float((z ** 3).mean()), "pooledExcessKurtosis": float((z ** 4).mean() - 3)},
        "dispersion": {"medianIqrEarlyMatched": float(np.median(iqr_e)), "medianIqrLateMatched": float(np.median(iqr_l)),
                       "medianLogIqrRatio": summarise(float(np.median(lr)), boot(int(okr.sum()), 4, lambda s: float(np.median(lr[s])))),
                       "shareTargetsLateNarrower": float((lr < 0).mean()), "targetsWithPositiveIqr": int(okr.sum()),
                       "medianIqrRevision": float(np.median([p["iqrRevision"] for p in prof])),
                       "corrIqrEarlyAllWithMeanAbsRevision": E.spearman([r["iqrEarlyAll"] for r in recs], [p["meanAbs"] for p in prof])},
        "aggregatePersistence": {"lag1": E.autocorr(rev, 1), "lag2": E.autocorr(rev, 2), "lag4": E.autocorr(rev, 4),
                                 "whiteNoiseBand95": 1.96 / math.sqrt(n), "lag1Caveat": "lag 1 shares the T-2 vintage of target T with the T-3 vintage of target T+1",
                                 "lag2BlockCi95": E.ci(boot(n, 4, lambda s: E.autocorr(rev[s], 2)))},
        "absMagnitudePersistence": {"lag1": E.autocorr([p["meanAbs"] for p in prof], 1), "lag2": E.autocorr([p["meanAbs"] for p in prof], 2)},
        "individualPersistenceDemeaned": {"lag2_primary": individual_persistence(rows_all, 2, SEEDS["permWithin"] + 2),
                                          "lag1_sharedVintage": individual_persistence(rows_all, 1, SEEDS["permWithin"] + 3)},
        "convergenceSlope": convergence(rows_all, n, 4),
    }

    # ---- E
    m = np.array([p["meanAbs"] for p in prof])
    chars = {"iqrEarlyAll": [r["iqrEarlyAll"] for r in recs], "meanEarlyAll": [r["decomp"]["meanEarlyAll"] for r in recs],
             "recess4Mean": [r["recess4Mean"] if r["recess4Mean"] is not None else float("nan") for r in recs],
             "turnover": [r["turnover"] for r in recs], "absDiffusion": list(np.abs(diff)),
             "earlyValidN": [r["decomp"]["n"]["A0"] for r in recs], "signedMeanRevision": list(rev)}
    q75, q25 = np.quantile(m, 0.75), np.quantile(m, 0.25)
    hi, lo = m >= q75, m <= q25
    Ech = {}
    for k, v in chars.items():
        v = np.asarray(v, dtype=float)
        Ech[k] = {"spearman": E.spearman(m, v), "ci95Block4": E.ci(boot(n, 4, lambda s, v=v: E.spearman(m[s], v[s]))),
                  "topQuartileMean": float(np.nanmean(v[hi])), "bottomQuartileMean": float(np.nanmean(v[lo]))}
    order = np.argsort(-m)[:10]
    E_ = {"magnitudeQuartiles": {"q25": float(q25), "q75": float(q75)}, "characteristics": Ech,
          "shutdownShareTopQuartile": float(np.mean([recs[i]["shutdown"] for i in np.flatnonzero(hi)])),
          "top10": [{"target": recs[i]["target"], "lateRelease": recs[i]["lateRelease"], "meanAbs": float(m[i]),
                     "meanRevision": float(rev[i]), "diffusion": float(diff[i]), "iqrEarlyAll": recs[i]["iqrEarlyAll"]} for i in order]}

    # ---- sensitivities and decision
    w_lo, w_hi = E.quantile(pooled_r, 0.01), E.quantile(pooled_r, 0.99)
    sens = {
        "baseline_block4": key_stats(recs, 4),
        "S4_block8": key_stats(recs, 8),
        "S1_shutdownExcluded_block4": key_stats([r for r in recs if not r["shutdown"]], 4),
        "S2_covidExcluded_block4": key_stats([r for r in recs if not r["covid"]], 4),
        "S3_winsorized_block4": key_stats(recs, 4, winsor=(w_lo, w_hi)),
    }
    sens["S3_winsorized_block4"]["winsorBounds"] = [w_lo, w_hi]
    eff = {"targetRevision": E.effective_n(rev), "total": E.effective_n(tot), "absComposition": E.effective_n(np.abs(comp)),
           "meanAbsRevision": E.effective_n(m)}
    power = {"nTargets": n, "effectiveN": eff,
             "mdeMeanTargetRevision": E.mde(rev), "mdeMeanAbsComposition": E.mde(np.abs(comp)),
             "note": "MDE = 2.8 sd / sqrt(n_eff), AR(1) approximation"}
    q1 = sens["baseline_block4"]["Q1_medianAbsComposition"]
    lo8 = sens["S4_block8"]["Q1_medianAbsComposition"]["ci95"][0]
    lo_s1 = sens["S1_shutdownExcluded_block4"]["Q1_medianAbsComposition"]["ci95"][0]
    if integrity.get("verdict") == "STOP_INTEGRITY":
        verdict = "STOP"
    elif q1["estimate"] >= 0.25 and q1["ci95"][0] > 0.10 and lo8 > 0.10 and lo_s1 > 0.10:
        verdict = "KEEP"
    elif q1["ci95"][1] < 0.25:
        verdict = "STOP"
    else:
        verdict = "INCONCLUSIVE"
    decision = {"Q1": q1, "lower95Block8": lo8, "lower95ShutdownExcluded": lo_s1, "verdict": verdict,
                "rule": protocol["decisionRule"]}

    result = {
        "studyId": protocol["studyId"], "evidenceClass": protocol["evidenceClass"],
        "protocolSha256": proto_sha, "sources": sources,
        "code": {p.name: file_sha(p) for p in (E.HERE / "er_core.py", E.HERE / "run_er_g1.py")},
        "environment": {"python": platform.python_version(), "numpy": np.__version__},
        "readCounters": {"realizationValues": 0, "marketValues": 0, "officialMedianValues": 0},
        "integrity": integrity, "A": A, "B": B, "C": C, "D": D, "E": E_, "F": protocol["analysis"]["F_crossUnitLeadLag"],
        "G": G, "sensitivities": sens, "power": power, "decision": decision,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "er_g1_results.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    write_targets_csv(recs, out / "er_g1_targets.csv")
    figures(recs, out)
    return result


def write_targets_csv(recs, path):
    cols = ["target", "earlyVintage", "lateVintage", "earlyRelease", "lateRelease", "shutdown", "covid",
            "A0", "A1", "P0", "P1", "C", "itemNew_n", "itemDrop_n", "entrantsValid_n", "exitsValid_n",
            "meanEarlyAll", "meanLateAll", "total", "revision", "itemNew", "itemDrop", "entry", "exit", "composition",
            "shareUp", "shareDown", "shareUnchanged", "diffusion", "meanAbs", "medianAbs", "iqrEarlyMatched",
            "iqrLateMatched", "iqrRevision", "iqrEarlyAll", "top20Share", "recess4Mean", "turnover"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(cols)
        for r in recs:
            d, p, nn = r["decomp"], r["profile"], r["decomp"]["n"]
            vals = [r["target"], r["earlyVintage"], r["lateVintage"], r["earlyRelease"], r["lateRelease"], int(r["shutdown"]), int(r["covid"]),
                    nn["A0"], nn["A1"], nn["P0"], nn["P1"], nn["C"], nn["itemNew"], nn["itemDrop"], nn["entrantsValid"], nn["exitsValid"],
                    d["meanEarlyAll"], d["meanLateAll"], d["total"], d["revision"], d["itemNew"], d["itemDrop"], d["entry"], d["exit"], d["composition"],
                    p["shareUp"], p["shareDown"], p["shareUnchanged"], p["diffusion"], p["meanAbs"], p["medianAbs"], p["iqrEarlyMatched"],
                    p["iqrLateMatched"], p["iqrRevision"], r["iqrEarlyAll"], p["top20Share"], r["recess4Mean"], r["turnover"]]
            w.writerow([f"{v:.6f}" if isinstance(v, float) else v for v in vals])


def figures(recs, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["svg.hashsalt"] = "er-g1"
    x = [r["T"] / 4 + 1 / 8 for r in recs]
    d = {k: np.array([r["decomp"][k] for r in recs]) for k in ("total",) + E.TERMS + ("composition",)}
    p = {k: np.array([r["profile"][k] for r in recs]) for k in ("meanAbs", "meanRevision", "diffusion", "iqrEarlyMatched", "iqrLateMatched", "shareUnchanged")}
    shade = [r["T"] / 4 + 1 / 8 for r in recs if r["shutdown"]]
    meta = {"Software": None}

    fig, ax = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    ax[0].plot(x, d["total"], color="#222", lw=1.2, label="total change of mean growth (all valid)")
    ax[0].plot(x, d["revision"], color="#1f77b4", lw=1.0, label="matched-ID revision")
    ax[0].plot(x, d["composition"], color="#d62728", lw=1.0, label="composition (item + entry + exit)")
    ax[0].axhline(0, color="#888", lw=0.5)
    ax[0].set_ylabel("pp, SAAR")
    ax[0].legend(fontsize=8, loc="lower left")
    ax[0].set_title("SPF RGDP same-target change T-3 -> T-2: exact decomposition (target quarter on x)")
    bottom_pos = np.zeros(len(x))
    bottom_neg = np.zeros(len(x))
    colors = {"itemNew": "#9467bd", "itemDrop": "#c5b0d5", "entry": "#2ca02c", "exit": "#ff7f0e"}
    for k in E.COMPOSITION_TERMS:
        v = d[k]
        base = np.where(v >= 0, bottom_pos, bottom_neg)
        ax[1].bar(x, v, width=0.22, bottom=base, color=colors[k], label=k)
        bottom_pos += np.where(v >= 0, v, 0)
        bottom_neg += np.where(v < 0, v, 0)
    for s in shade:
        ax[1].axvline(s, color="#aaa", lw=0.6, ls=":")
    ax[1].axhline(0, color="#888", lw=0.5)
    ax[1].set_ylabel("pp")
    ax[1].legend(fontsize=8, ncol=4, loc="lower left")
    ax[1].set_title("composition terms (dotted: shutdown-flagged targets)")
    fig.tight_layout()
    fig.savefig(out / "fig1_decomposition.png", dpi=110, metadata=meta)
    plt.close(fig)

    fig, ax = plt.subplots(3, 1, figsize=(11, 8), sharex=True)
    ax[0].plot(x, p["meanAbs"], color="#1f77b4")
    ax[0].set_ylabel("mean |r| pp")
    ax[0].set_title("matched-ID revision magnitude, direction and synchronicity")
    ax[1].plot(x, p["meanRevision"], color="#222")
    ax[1].axhline(0, color="#888", lw=0.5)
    ax[1].set_ylabel("mean r pp")
    ax[2].bar(x, p["diffusion"], width=0.22, color=np.where(p["diffusion"] >= 0, "#2ca02c", "#d62728"))
    ax[2].plot(x, p["shareUnchanged"], color="#555", lw=0.8, label="share |r| < 0.05pp")
    ax[2].set_ylabel("diffusion (up-down)/N")
    ax[2].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "fig2_revision_magnitude_direction.png", dpi=110, metadata=meta)
    plt.close(fig)

    fig, ax = plt.subplots(2, 1, figsize=(11, 6), sharex=True)
    ax[0].plot(x, p["iqrEarlyMatched"], label="IQR early (T-3), matched", color="#ff7f0e")
    ax[0].plot(x, p["iqrLateMatched"], label="IQR late (T-2), matched", color="#1f77b4")
    ax[0].set_yscale("log")
    ax[0].set_ylabel("pp (log)")
    ax[0].legend(fontsize=8)
    ax[0].set_title("cross-sectional disagreement and panel flows")
    nn = {k: np.array([r["decomp"]["n"][k] for r in recs]) for k in ("C", "itemNew", "itemDrop", "entrantsValid", "exitsValid")}
    ax[1].plot(x, nn["C"], label="matched C", color="#222")
    ax[1].plot(x, nn["entrantsValid"], label="entrants (valid)", color="#2ca02c")
    ax[1].plot(x, nn["exitsValid"], label="exits (valid)", color="#ff7f0e")
    ax[1].plot(x, nn["itemNew"] + nn["itemDrop"], label="item nonresponse switches", color="#9467bd")
    ax[1].set_ylabel("IDs")
    ax[1].legend(fontsize=8, ncol=4)
    fig.tight_layout()
    fig.savefig(out / "fig3_dispersion_panel_flows.png", dpi=110, metadata=meta)
    plt.close(fig)


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--raw-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=OUT_DEFAULT)
    args = ap.parse_args()
    res = run(args.raw_dir, args.out)
    print(json.dumps({"verdict": res["decision"]["verdict"], "Q1": res["decision"]["Q1"], "integrity": res["integrity"]}, indent=1))


if __name__ == "__main__":
    main()
