"""E2: horizon structure and investor economics of KOREAN long-only tercile legs (JKP, capped value weight) against the
JKP Korean capped value-weighted market. GATED; same gate, statistics and economics as E1.

Return basis (fixed before any outcome, spec block `returnBasis`): JKP returns are USD, in excess of the US 30-day
T-bill (CRSP T30RET, French RF as fallback). Both legs and the market get the SAME French RF added back (Ibbotson through
2024-05, ICE BofA 1-month T-bill from 2024-06), an approximation of the vendor's USD total return. The bill gap cancels
exactly in R_leg - R_mkt and in the excess-return metrics (Sharpe, CAPM, IR); d = ln(1+R_leg) - ln(1+R_mkt), the CAGR
difference and the underperformance spells carry a first-order approximation error, and d equals its KRW counterpart only
up to that approximation. Levels (CAGR, drawdown) are approximate USD. Spec block `returnBasis` (revision K4) is binding.

Modes
  --synthetic OUT          invented JKP-shaped zips written to a scratch dir, read through the real reader; SYN_* labels
  --execute --study E2     real run; argv exact; gate, absent-only lock, fixed result path (code/exec_gate.py)
This change ships NO authorization.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import pathlib
import sys
import zipfile

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import exec_gate as gate  # noqa: E402
import french_monthly as fm  # noqa: E402
import jkp_monthly as jm  # noqa: E402
import run_e1_horizon as e1  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]
STUDIES = {"E2": HERE / "prereg" / "korea-jkp-horizon-v1.json"}
LOCK_PREFIX = {"E2": "refs/tags/global-alpha-buffett-v1-e2-"}


def load(spec: dict, in_dir: pathlib.Path) -> tuple[dict, dict, set, dict]:
    dg = {i["file"]: i["sha256"] for i in spec["inputs"]}
    src = spec["sources"]
    pf_rows = jm.verified_csv(in_dir / src["portfolios"], dg[src["portfolios"]])
    market = jm.series(jm.verified_csv(in_dir / src["market"], dg[src["market"]]), "mkt", None, "n_stocks")
    ff = fm.monthly_table(fm.verified_text(in_dir / src["riskFree"], dg[src["riskFree"]]), None, ["RF"])
    rf = {m: v / 100.0 for m, v in zip(ff["__months__"], ff["RF"])}
    legs = {leg["legId"]: jm.series(pf_rows, leg["characteristic"], leg["pf"], "n") for leg in spec["legs"]}
    return legs, market, set(rf), rf


def build_series(spec: dict, in_dir: pathlib.Path) -> dict:
    legs, market, rf_months, rf = load(spec, in_dir)
    rule = spec["validity"]
    s = {"__legmonths__": {}, "__notEvaluable__": {}, "__validRuns__": {}}
    for leg in spec["legs"]:
        lid = leg["legId"]
        run = jm.valid_run(legs[lid], market, rf_months, rule["minStocksPerMonth"])
        s["__validRuns__"][lid] = {"first": run[0] if run else None, "last": run[-1] if run else None, "months": len(run),
                                   "vendorMonthsExcluded": len(legs[lid]) - len(run)}
        if len(run) < rule["minRunMonths"]:
            s["__notEvaluable__"][lid] = f"VALID_RUN_{len(run)}_BELOW_{rule['minRunMonths']}"
            continue
        s[lid] = np.array([legs[lid][m][0] + rf[m] for m in run])
        s["MKT@" + lid] = np.array([market[m][0] + rf[m] for m in run])
        s["RF@" + lid] = np.array([rf[m] for m in run])
        s["__legmonths__"][lid] = run
    return s


def compute(spec: dict, in_dir: pathlib.Path) -> dict:
    s = build_series(spec, in_dir)
    res = e1.analyse(s, spec)
    hz = set(spec["statistics"]["horizonsMonths"])  # horizon rows only for the spec's horizons (revision K5); the 10-year
    for leg in res["legs"].values():                # worst-window economics are a separate registered descriptive block
        for smp in leg.get("samples", {}).values():
            if "horizons" in smp:
                smp["horizons"] = [r for r in smp["horizons"] if r["h"] in hz]
    res["validRuns"] = s["__validRuns__"]
    res["currency"] = spec["returnBasis"]["levels"]
    return res


def execute(argv: list[str]) -> int:
    study = argv[argv.index("--study") + 1] if "--study" in argv else None
    if study not in STUDIES:
        raise gate.Refused("UNKNOWN_STUDY", str(study))
    print(gate.execute_study(REPO, STUDIES[study], argv, pathlib.Path(sys.argv[0]), pathlib.Path(os.getcwd()),
                             LOCK_PREFIX[study], compute))
    return 0


def _zip(name: str, rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr(name, buf.getvalue())
    return out.getvalue()


def synthetic_inputs(spec: dict, d: pathlib.Path) -> dict:
    """Invented JKP-shaped files (same columns, decimal USD excess returns) and a French-shaped RF file."""
    rng = np.random.default_rng(20261206)
    months = [f"{y}-{m:02d}-28" for y in range(1990, 2026) for m in range(1, 13)]
    mk = rng.normal(0.006, 0.07, len(months))
    pf_rows, mk_rows = [], []
    for k, leg in enumerate(spec["legs"]):
        for i, m in enumerate(months):
            n = 3 if (k == 1 and i < 40) else 20  # leg 2 is thin early: the validity rule must cut it, never fill it
            pf_rows.append({"location": "kor", "name": leg["characteristic"], "pf": leg["pf"], "n": n, "freq": "monthly",
                            "weighting": "vw_cap", "date": m, "ret": 0.95 * mk[i] + rng.normal(0.0005 * (k - 1), 0.03)})
    for i, m in enumerate(months):
        mk_rows.append({"location": "kor", "name": "mkt", "freq": "monthly", "weighting": "vw_cap", "direction": "na",
                        "n_stocks": 300, "n_stocks_min": "na", "date": m, "ret": mk[i]})
    ff = ",Mkt-RF,SMB,HML,RF\n" + "".join(f"{m[:4]}{m[5:7]},0,0,0,0.20\n" for m in months) + "\n"
    files = {spec["sources"]["portfolios"]: _zip("p.csv", pf_rows), spec["sources"]["market"]: _zip("m.csv", mk_rows)}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr("F.csv", ff)
    files[spec["sources"]["riskFree"]] = out.getvalue()
    for name, b in files.items():
        (d / name).write_bytes(b)
    return {name: hashlib.sha256(b).hexdigest() for name, b in files.items()}


def synthetic(out: pathlib.Path) -> int:
    if (HERE / "results") in out.resolve().parents or out.resolve() == HERE / "results":
        raise gate.Refused("SYNTHETIC_OUTPUT_INSIDE_RESULTS")
    spec = json.loads(STUDIES["E2"].read_text())
    syn = dict(spec)
    syn["legs"] = [{**leg, "legId": "SYN_" + leg["legId"]} for leg in spec["legs"][:3]]
    syn["statistics"] = {**spec["statistics"], "bootstrapReps": 50, "iidNullReps": 50}
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "inputs"
    raw.mkdir(exist_ok=True)
    digests = synthetic_inputs(syn, raw)
    syn["inputs"] = [{"file": f, "sha256": h} for f, h in digests.items()]
    res = compute(syn, raw)
    res["evidenceClass"] = "SYNTHETIC_FIXTURE_NOT_EVIDENCE"
    (out / "e2-result.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
    print(out / "e2-result.json")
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
