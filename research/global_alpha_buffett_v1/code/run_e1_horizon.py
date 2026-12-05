"""E1 / E1B: horizon structure AND investor economics of US long-only VW sort legs against the CRSP VW market. GATED.

  E1   decile (and NI '< 0') legs, all sizes            spec prereg/horizon-structure-v2.json
  E1B  the same characteristics inside the BIG size group (5x5 top quintile / 2x3 big half)
                                                         spec prereg/horizon-structure-largecap-v1.json

Modes
  --synthetic OUT                 the whole pipeline on INVENTED series (labels SYN_*); reads no real file, takes no lock.
  --execute --study E1|E1B        real run; argv must equal the spec's argv exactly. Every input, code file, the spec, the
                                  environment and the git history are verified by code/exec_gate.py; then a lock tag is
                                  pushed (non-force) BEFORE any input is parsed; then the fixed result path is written.
This change ships NO authorization.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import sys
import traceback

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import economics as ec  # noqa: E402
import exec_gate as gate  # noqa: E402
import french_monthly as fm  # noqa: E402
import horizon_stats as hs  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]
STUDIES = {"E1": HERE / "prereg" / "horizon-structure-v2.json",
           "E1B": HERE / "prereg" / "horizon-structure-largecap-v1.json"}
# The lock prefix belongs to the STUDY, not to a spec version: a later spec of the same study must reuse it, so a study
# that has run once is refused even under a new spec file or a new result path.
LOCK_PREFIX = {"E1": "refs/tags/global-alpha-buffett-v1-e1-", "E1B": "refs/tags/global-alpha-buffett-v1-e1b-"}
TESTS = ("MEAN", "VR")


def slice_sample(months: list[str], start: str, end: str):
    if start > end or start not in months or end not in months:
        return None
    return slice(months.index(start), months.index(end) + 1)


def hash_int(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def test_keys(spec: dict) -> tuple[dict, dict]:
    """Every registered test key BEFORE any statistic exists. A test that cannot be computed keeps its slot with p=None,
    which Holm and BY treat as 1: the denominator is the registered one, never the count of tests that happened to run.

    MEAN is ONE test per leg and sample: annualised log excess is horizon-invariant, so a per-horizon mean test repeats one
    hypothesis, and its overlapping-window HAC t was measured oversized (prereg/null-calibration-v1-n759.json).
    VR is tested at h > 1 with the heteroskedasticity-robust Lo-MacKinlay z2. The win rate is DESCRIPTIVE (no test)."""
    legs = [leg["legId"] for leg in spec["legs"]]
    hz = spec["statistics"]
    pri = spec["samples"]["primary"]
    primary = {"MEAN": {f"{lid}|{pri}": None for lid in legs},
               "VR": {f"{lid}|{pri}|H{h}": None for lid in legs for h in hz["primaryHorizons"]}}
    every = {}
    for lid in legs:
        for s in spec["samples"]["inferenceSamples"]:
            every[f"{lid}|{s}|MEAN"] = None
            every.update({f"{lid}|{s}|H{h}|VR": None for h in hz["horizonsMonths"] if h > 1})
    return primary, every


def analyse(series: dict, spec: dict) -> dict:
    cfg = spec["statistics"]
    primary, every = test_keys(spec)
    out = {"legs": {}, "portfolioType": ec.PORTFOLIO_TYPE}
    for leg in spec["legs"]:
        lid = leg["legId"]
        months = series["__legmonths__"][lid]
        r_leg, r_m, r_f = series[lid], series["MKT@" + lid], series["RF@" + lid]
        res = {"samples": {}}
        samples = {"MAXIMAL": (months[0], months[-1])}
        samples.update({k: tuple(v) for k, v in spec["samples"]["fixed"].items()})
        for sname, (s0, s1) in samples.items():
            if sname.startswith("ERA_"):
                s0, s1 = max(s0, months[0]), min(s1, months[-1])
            sl = slice_sample(months, s0, s1)
            if sl is None:
                res["samples"][sname] = {"status": "NOT_AVAILABLE_FOR_LEG", "requested": [s0, s1]}
                continue
            a, m, f = r_leg[sl], r_m[sl], r_f[sl]
            d = np.log1p(a) - np.log1p(m)
            infer = sname in spec["samples"]["inferenceSamples"]
            hrows = []
            for h in hs.HORIZONS:
                p = hs.horizon_point(a, m, h)
                if p["status"] == "OK":
                    p["vsRiskFree"] = {k: v for k, v in hs.horizon_point(a, f, h).items()
                                       if k in ("annualisedLogExcess", "winRate", "varianceRatio")}
                if p["status"] == "OK":
                    p["annualisedLogExcessNwSeNote"] = "overlapping-window HAC; measured oversized, descriptive only"
                if p["status"] == "OK" and p["nonOverlappingWindows"] >= cfg["minNonOverlappingWindows"] and infer:
                    seed = cfg["seedBase"] + hash_int(lid, sname, h)
                    p["bootstrapCi95"] = hs.bootstrap_ci(a, m, h, ["annualisedLogExcess", "winRate", "varianceRatio",
                                                                   "annualisedGeometricExcessMeanOverWindows"],
                                                         cfg["bootstrapReps"], seed)
                    perm = hs.iid_null_pvalues(a, m, h, cfg["iidNullReps"], seed + 1)
                    p["permutationNullDescriptive"] = perm
                    p["permutationExpectedWinRate"] = (perm["expected"] or {}).get("winRate")
                    if h > 1:
                        z, lm_p = hs.lo_mackinlay_z2(d, h)
                        p["varianceRatioLoMacKinlayZ2"] = {"z": z, "p": lm_p}
                        every[f"{lid}|{sname}|H{h}|VR"] = lm_p
                        if sname == spec["samples"]["primary"] and h in cfg["primaryHorizons"]:
                            primary["VR"][f"{lid}|{sname}|H{h}"] = lm_p
                elif p["status"] == "OK":
                    p["inference"] = "NOT_REPORTED" if not infer else "NOT_REPORTED_BELOW_MIN_NONOVERLAPPING_WINDOWS"
                hrows.append(p)
            se = hs.nw_se_mean(d, hs.nw_lag(len(d)))
            mean_test = {"annualisedLogExcess": 12.0 * float(d.mean()), "nwSeAnnual": 12.0 * se, "nwLag": hs.nw_lag(len(d)),
                         "p": hs.p_from_t(float(d.mean()) / se) if se > 0 else None}
            if infer:
                every[f"{lid}|{sname}|MEAN"] = mean_test["p"]
                if sname == spec["samples"]["primary"]:
                    primary["MEAN"][f"{lid}|{sname}"] = mean_test["p"]
            res["samples"][sname] = {"range": [s0, s1], "months": sl.stop - sl.start, "meanTest": mean_test, "horizons": hrows,
                                     "diagnostics": hs.series_diagnostics(d), "economics": ec.leg_economics(a, m, f)}
        res["recentWindowRank"] = recent_rank(r_leg, r_m, months, spec["samples"]["recentWindow"])
        out["legs"][lid] = res
    out["multiplicity"] = {
        "holmWithinPrimaryFamilies": {t: hs.holm(primary[t]) for t in TESTS},
        "primaryFamilySizes": {t: len(primary[t]) for t in TESTS},
        "primaryUnmeasured": {t: sorted(k for k, v in primary[t].items() if v is None) for t in TESTS},
        "byAcrossAllRegisteredTests": hs.benjamini_yekutieli(every), "allRegisteredTests": len(every),
        "unmeasuredRegisteredTests": sum(v is None for v in every.values()),
        "vrPrimaryTest": "LO_MACKINLAY_Z2_HETEROSKEDASTICITY_ROBUST", "winRate": "DESCRIPTIVE_NO_TEST",
    }
    return out


def recent_rank(r_leg, r_m, months, window):
    """Where the fixed recent window sits among ALL rolling windows of the same length (descriptive, overlapping)."""
    sl = slice_sample(months, window[0], window[1])
    if sl is None:
        return {"status": "NOT_AVAILABLE_FOR_LEG"}
    L = sl.stop - sl.start
    d = np.log1p(r_leg) - np.log1p(r_m)
    w = hs.window_sums(d, L) * 12.0 / L
    cg = hs.window_products(r_leg, L) ** (12.0 / L) - hs.window_products(r_m, L) ** (12.0 / L)
    return {"windowMonths": L, "rollingWindows": int(len(w)),
            "annualisedLogExcess": float(w[sl.start]), "percentileAnnualisedLogExcess": float((w <= w[sl.start]).mean()),
            "cagrDifference": float(cg[sl.start]), "percentileCagrDifference": float((cg <= cg[sl.start]).mean()),
            "note": "rolling windows overlap heavily; a position in history, not a test"}


def synthetic_series(spec: dict) -> dict:
    rng = np.random.default_rng(20261205)
    months = [f"{y}{m:02d}" for y in range(1990, 2021) for m in range(1, 13)]
    n = len(months)
    mkt = rng.normal(0.007, 0.045, n)
    s = {"__legmonths__": {}}
    for k, leg in enumerate(spec["legs"]):
        lid = leg["legId"]
        s[lid] = 0.9 * mkt + rng.normal(0.0005 * (k % 3 - 1), 0.02, n)
        s["MKT@" + lid] = mkt
        s["RF@" + lid] = np.full(n, 0.002)
        s["__legmonths__"][lid] = months
    return s


def real_series(spec: dict, in_dir: pathlib.Path) -> dict:
    digests = {i["file"]: i["sha256"] for i in spec["inputs"]}
    ff = spec["benchmark"]
    fac = fm.monthly_table(fm.verified_text(in_dir / ff["file"], digests[ff["file"]]), None, ["Mkt-RF", "RF"])
    mkt = {m: (a + b) / 100.0 for m, a, b in zip(fac["__months__"], fac["Mkt-RF"], fac["RF"])}
    rf = {m: b / 100.0 for m, b in zip(fac["__months__"], fac["RF"])}
    s = {"__legmonths__": {}}
    for leg in spec["legs"]:
        tb = fm.monthly_table(fm.verified_text(in_dir / leg["file"], digests[leg["file"]]), leg["table"], [leg["column"]],
                              leg.get("startMonth"))
        months = tb["__months__"]
        if any(m not in mkt for m in months):
            raise fm.InputRefused(f"CALENDAR_MISMATCH {leg['legId']}")
        vals = dict(zip(months, tb[leg["column"]]))
        s[leg["legId"]] = np.array([vals[m] / 100.0 for m in months])
        s["MKT@" + leg["legId"]] = np.array([mkt[m] for m in months])
        s["RF@" + leg["legId"]] = np.array([rf[m] for m in months])
        s["__legmonths__"][leg["legId"]] = months
    return s


def execute(argv: list[str]) -> int:
    study = argv[argv.index("--study") + 1] if "--study" in argv else None
    if study not in STUDIES:
        raise gate.Refused("UNKNOWN_STUDY", str(study))
    spec_path = STUDIES[study]
    ok = gate.verify(REPO, spec_path, argv, pathlib.Path(sys.argv[0]), pathlib.Path(os.getcwd()))
    spec = ok["spec"]
    if spec["execution"]["lockRefPrefix"] != LOCK_PREFIX[study]:
        raise gate.Refused("LOCK_PREFIX_NOT_THE_STUDY_PREFIX", spec["execution"]["lockRefPrefix"])
    lock = gate.take_lock(REPO, spec)  # from here on, any failure consumes the study
    result = REPO / spec["execution"]["resultPath"]
    result.parent.mkdir(parents=True, exist_ok=True)
    try:
        res = analyse(real_series(spec, REPO / spec["execution"]["inputDir"]), spec)
    except Exception:
        (result.parent / "FAILED_AFTER_LOCK.json").write_text(json.dumps(
            {"lockRef": lock, "head": ok["head"], "error": traceback.format_exc(limit=5)}, indent=1) + "\n")
        raise
    res.update({"evidenceClass": spec["evidenceClass"], "studyId": spec["studyId"], "specSha256": ok["auth"]["specSha256"],
                "authorizationSha256": ok["authSha256"], "head": ok["head"], "lockRef": lock,
                "environment": gate.runtime_environment()})
    tmp = result.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, result)
    print(result)
    return 0


def synthetic(out: pathlib.Path) -> int:
    if (HERE / "results") in out.resolve().parents or out.resolve() == HERE / "results":
        raise gate.Refused("SYNTHETIC_OUTPUT_INSIDE_RESULTS")
    spec = json.loads(STUDIES["E1"].read_text())
    syn = dict(spec)
    syn["legs"] = [{**leg, "legId": "SYN_" + leg["legId"]} for leg in spec["legs"][:3]]
    syn["statistics"] = {**spec["statistics"], "bootstrapReps": 50, "iidNullReps": 50}
    syn["samples"] = {**spec["samples"], "fixed": {"COMMON": ["199001", "202012"], "ERA_E4_2010_2019": ["201001", "201912"]},
                      "inferenceSamples": ["COMMON"], "primary": "COMMON", "recentWindow": ["201301", "202012"]}
    res = analyse(synthetic_series(syn), syn)
    res["evidenceClass"] = "SYNTHETIC_FIXTURE_NOT_EVIDENCE"
    out.mkdir(parents=True, exist_ok=True)
    (out / "e1-result.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
    print(out / "e1-result.json")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["--synthetic"] and len(argv) == 2:
        return synthetic(pathlib.Path(argv[1]))
    if argv[:1] == ["--execute"]:
        return execute(argv)
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
