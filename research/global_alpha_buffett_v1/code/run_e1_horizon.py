"""E1: horizon structure of US long-only VW sort legs against the market (French Data Library). GATED.

Modes
  --synthetic OUT     run the whole pipeline on an INVENTED series set (labels SYN_*); reads no real file.
  --execute OUT       real run. Refuses unless an owner authorization exists whose digests match the spec, this code,
                      the input files and the command, and no earlier result exists. This change ships NO authorization.

Nothing here writes outside OUT. Usage:
  python -I code/run_e1_horizon.py --synthetic /tmp/e1-syn
  python -I code/run_e1_horizon.py --execute results/e1 --raw RAW_DIR --authorization approval/authorization-e1.json
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import french_monthly as fm  # noqa: E402
import horizon_stats as hs  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parents[1]
SPEC = HERE / "prereg" / "horizon-structure-v1.json"
CODE_FILES = ("code/run_e1_horizon.py", "code/horizon_stats.py", "code/french_monthly.py")


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def month_index(yyyymm: str) -> int:
    return int(yyyymm[:4]) * 12 + int(yyyymm[4:]) - 1


def slice_sample(months: list[str], start: str, end: str) -> slice:
    a = months.index(start) if start in months else None
    b = months.index(end) if end in months else None
    if a is None or b is None:
        return None
    return slice(a, b + 1)


def analyse(series: dict, spec: dict) -> dict:
    """series: {'__months__': [...], 'MKT': array, 'RF': array, legId: array} in decimals on ONE common calendar per leg
    (each leg carries its own months list in series['__legmonths__'][legId])."""
    cfg = spec["statistics"]
    out = {"legs": {}}
    pvals_primary = {"MEAN": {}, "WINGAP": {}, "VR": {}}
    all_p = {}
    for leg in spec["legs"]:
        lid = leg["legId"]
        months = series["__legmonths__"][lid]
        r_leg, r_m, r_f = series[lid], series["MKT@" + lid], series["RF@" + lid]
        res = {"samples": {}}
        samples = {"MAXIMAL": (months[0], months[-1])}
        samples.update({k: tuple(v) for k, v in spec["samples"]["fixed"].items()})
        for sname, (s0, s1) in samples.items():
            s0 = max(s0, months[0]) if sname.startswith("ERA_") else s0
            s1 = min(s1, months[-1]) if sname.startswith("ERA_") else s1
            sl = slice_sample(months, s0, s1) if s0 <= s1 else None
            if sl is None:
                res["samples"][sname] = {"status": "NOT_AVAILABLE_FOR_LEG", "requested": [s0, s1]}
                continue
            a, m, f = r_leg[sl], r_m[sl], r_f[sl]
            full = sname in spec["samples"]["inferenceSamples"]
            hrows = []
            for h in hs.HORIZONS:
                p = hs.horizon_point(a, m, h)
                p["vsRiskFree"] = {k: v for k, v in hs.horizon_point(a, f, h).items()
                                   if k in ("annualisedLogExcess", "winRate", "varianceRatio", "status")}
                if p["status"] == "OK" and p["nonOverlappingWindows"] >= cfg["minNonOverlappingWindows"]:
                    t = p["annualisedLogExcess"] / p["annualisedLogExcessNwSe"] if p["annualisedLogExcessNwSe"] > 0 else 0.0
                    p["meanPValueNw"] = hs.p_from_t(t)
                    if full:
                        seed = cfg["seedBase"] + hash_int(lid, sname, h)
                        p["bootstrapCi95"] = hs.bootstrap_ci(a, m, h, ["annualisedLogExcess", "winRate", "varianceRatio",
                                                                       "annualisedGeometricExcessMeanOverWindows"],
                                                             cfg["bootstrapReps"], seed)
                        p["iidNullPValues"] = hs.iid_null_pvalues(a, m, h, cfg["iidNullReps"], seed + 1)
                        key = f"{lid}|{sname}|H{h}"
                        all_p[key + "|MEAN"] = p["meanPValueNw"]
                        all_p[key + "|WINGAP"] = p["iidNullPValues"]["winRateMinusImplied"]
                        if h > 1:
                            all_p[key + "|VR"] = p["iidNullPValues"]["varianceRatio"]
                        if sname == spec["samples"]["primary"] and h in hs.PRIMARY_HORIZONS:
                            pvals_primary["MEAN"][key] = p["meanPValueNw"]
                            pvals_primary["WINGAP"][key] = p["iidNullPValues"]["winRateMinusImplied"]
                            pvals_primary["VR"][key] = p["iidNullPValues"]["varianceRatio"]
                elif p["status"] == "OK":
                    p["inference"] = "NOT_REPORTED_BELOW_MIN_NONOVERLAPPING_WINDOWS"
                hrows.append(p)
            res["samples"][sname] = {"range": [s0, s1], "months": sl.stop - sl.start, "horizons": hrows}
        res["recentWindowRank"] = recent_rank(r_leg, r_m, months, spec["samples"]["recentWindow"])
        out["legs"][lid] = res
    out["multiplicity"] = {
        "holmWithinPrimaryFamilies": {fam: hs.holm(p) for fam, p in pvals_primary.items()},
        "byAcrossAllInferenceTests": hs.benjamini_yekutieli(all_p),
        "familySizes": {fam: len(p) for fam, p in pvals_primary.items()}, "allTests": len(all_p),
    }
    return out


def recent_rank(r_leg, r_m, months, window):
    """Where the fixed recent window's annualised log excess sits among ALL rolling windows of the same length."""
    sl = slice_sample(months, window[0], window[1])
    if sl is None:
        return {"status": "NOT_AVAILABLE_FOR_LEG"}
    L = sl.stop - sl.start
    d = np.log1p(r_leg) - np.log1p(r_m)
    w = hs.window_sums(d, L) * 12.0 / L
    obs = w[sl.start]
    return {"windowMonths": L, "rollingWindows": int(len(w)), "value": float(obs),
            "percentileAmongRollingWindows": float((w <= obs).mean()),
            "note": "rolling windows overlap heavily; a percentile, not a test"}


def hash_int(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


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


def real_series(spec: dict, raw: pathlib.Path) -> dict:
    inputs = {i["file"]: i for i in spec["inputs"]}
    ff = spec["benchmark"]
    t = fm.verified_text(raw / ff["file"], inputs[ff["file"]]["sha256"])
    fac = fm.monthly_table(t, None, ["Mkt-RF", "RF"])
    fac_m = fac["__months__"]
    mkt = {m: (a + b) / 100.0 for m, a, b in zip(fac_m, fac["Mkt-RF"], fac["RF"])}
    rf = {m: b / 100.0 for m, b in zip(fac_m, fac["RF"])}
    s = {"__legmonths__": {}}
    for leg in spec["legs"]:
        txt = fm.verified_text(raw / leg["file"], inputs[leg["file"]]["sha256"])
        tb = fm.monthly_table(txt, leg["table"], [leg["column"]])
        months = [m for m in tb["__months__"] if m in mkt]
        if months != tb["__months__"][-len(months):] or not months:
            raise fm.InputRefused(f"CALENDAR_MISMATCH {leg['legId']}")
        vals = dict(zip(tb["__months__"], tb[leg["column"]]))
        s[leg["legId"]] = np.array([vals[m] / 100.0 for m in months])
        s["MKT@" + leg["legId"]] = np.array([mkt[m] for m in months])
        s["RF@" + leg["legId"]] = np.array([rf[m] for m in months])
        s["__legmonths__"][leg["legId"]] = months
    return s


def check_authorization(spec_bytes: bytes, raw: pathlib.Path, auth_path: pathlib.Path, argv: list[str]) -> None:
    if not auth_path.exists():
        raise SystemExit("REFUSED: NO_OWNER_AUTHORIZATION (this change ships none)")
    auth = json.loads(auth_path.read_text())
    if auth.get("historicalExecutionAuthorized") is not True or not auth.get("ownerApproval"):
        raise SystemExit("REFUSED: AUTHORIZATION_NOT_GRANTED")
    if auth.get("specSha256") != hashlib.sha256(spec_bytes).hexdigest():
        raise SystemExit("REFUSED: SPEC_DIGEST_MISMATCH")
    for f in CODE_FILES:
        if auth.get("codeSha256", {}).get(f) != sha(HERE / f):
            raise SystemExit(f"REFUSED: CODE_DIGEST_MISMATCH {f}")
    spec = json.loads(spec_bytes)
    for i in spec["inputs"]:
        if sha(raw / i["file"]) != i["sha256"]:
            raise SystemExit(f"REFUSED: INPUT_DIGEST_MISMATCH {i['file']}")
    if auth.get("command") != spec["execution"]["command"]:
        raise SystemExit("REFUSED: COMMAND_MISMATCH")


def main(argv: list[str]) -> int:
    spec_bytes = SPEC.read_bytes()
    spec = json.loads(spec_bytes)
    if "--synthetic" in argv:
        out = pathlib.Path(argv[argv.index("--synthetic") + 1])
        syn = dict(spec)
        syn["legs"] = [{**leg, "legId": "SYN_" + leg["legId"]} for leg in spec["legs"][:3]]
        syn["statistics"] = {**spec["statistics"], "bootstrapReps": 50, "iidNullReps": 50}
        syn["samples"] = {**spec["samples"], "fixed": {"COMMON": ["199001", "202012"], "ERA_E4_2010_2019": ["201001", "201912"]},
                          "inferenceSamples": ["COMMON"], "primary": "COMMON", "recentWindow": ["201301", "202012"]}
        res = analyse(synthetic_series(syn), syn)
        res["evidenceClass"] = "SYNTHETIC_FIXTURE_NOT_EVIDENCE"
    elif "--execute" in argv:
        out = pathlib.Path(argv[argv.index("--execute") + 1])
        raw = pathlib.Path(argv[argv.index("--raw") + 1])
        auth = pathlib.Path(argv[argv.index("--authorization") + 1])
        if (out / "e1-result.json").exists():
            raise SystemExit("REFUSED: RESULT_ALREADY_EXISTS (one-shot)")
        check_authorization(spec_bytes, raw, auth, argv)
        res = analyse(real_series(spec, raw), spec)
        res["evidenceClass"] = spec["evidenceClass"]
        res["specSha256"] = hashlib.sha256(spec_bytes).hexdigest()
    else:
        print(__doc__)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    (out / "e1-result.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
    print(out / "e1-result.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
