"""Pre-lock STRUCTURE check of a gated study's input zips. Outcome-free by construction: it verifies each zip's SHA-256,
then runs the production parser (french_monthly.monthly_table) on every registered table/column and keeps ONLY the month
calendar. No return value leaves the parser frame; the output is months, first/last month and pass/fail.

Why: the gate parses nothing before taking the one-shot lock, so a missing column, a sentinel cell or a calendar gap would
otherwise surface AFTER the lock and consume the study. Run this during review on the pinned bytes.

Usage: python -I code/preflight_inputs.py --study E1|E1B <dir with the zips> [--out FILE]
"""
from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import french_monthly as fm  # noqa: E402
import aqr_monthly as aq  # noqa: E402
import jkp_monthly as jm  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parents[1]
SPECS = {"E1": HERE / "prereg" / "horizon-structure-v2.json", "E1B": HERE / "prereg" / "horizon-structure-largecap-v1.json",
         "E2": HERE / "prereg" / "korea-jkp-horizon-v1.json", "E4": HERE / "prereg" / "buffett-annual-v2.json"}


def calendar(path: pathlib.Path, sha256: str, table, columns, start=None) -> list[str]:
    return fm.monthly_table(fm.verified_text(path, sha256), table, columns, start)["__months__"]


def preflight(spec: dict, in_dir: pathlib.Path) -> dict:
    digests = {i["file"]: i["sha256"] for i in spec["inputs"]}
    rows, ok = [], True
    try:
        bench = set(calendar(in_dir / spec["benchmark"]["file"], digests[spec["benchmark"]["file"]], None, ["Mkt-RF", "RF"]))
        rows.append({"what": "benchmark", "file": spec["benchmark"]["file"], "months": len(bench), "status": "OK"})
    except (fm.InputRefused, OSError) as e:
        return {"status": "FAIL", "rows": [{"what": "benchmark", "status": "FAIL", "reason": str(e)}]}
    for leg in spec["legs"]:
        row = {"legId": leg["legId"], "file": leg["file"], "table": leg["table"], "column": leg["column"]}
        try:
            m = calendar(in_dir / leg["file"], digests[leg["file"]], leg["table"], [leg["column"]], leg.get("startMonth"))
            outside = [x for x in m if x not in bench]
            row.update({"first": m[0], "last": m[-1], "months": len(m), "monthsOutsideBenchmark": len(outside),
                        "status": "OK" if not outside else "FAIL"})
        except (fm.InputRefused, OSError) as e:
            row.update({"status": "FAIL", "reason": str(e)})
        ok &= row["status"] == "OK"
        rows.append(row)
    return {"status": "OK" if ok else "FAIL", "evidenceClass": "INPUT_STRUCTURE_ONLY_NO_RETURNS", "studyId": spec["studyId"], "rows": rows}


def preflight_jkp(spec: dict, in_dir: pathlib.Path) -> dict:
    """E2: digests, vendor direction of every characteristic, and each leg's valid run (months and stock counts only)."""
    dg = {i["file"]: i["sha256"] for i in spec["inputs"]}
    src, rule, rows, ok = spec["sources"], spec["validity"], [], True
    try:
        pf = jm.verified_csv(in_dir / src["portfolios"], dg[src["portfolios"]])
        market = jm.series(jm.verified_csv(in_dir / src["market"], dg[src["market"]]), "mkt", None, "n_stocks")
        rf = set(calendar(in_dir / src["riskFree"], dg[src["riskFree"]], None, ["RF"]))
        prov = spec["directionProvenance"]
        fac = jm.verified_csv(in_dir / prov["file"], prov["sha256"])
    except (jm.InputRefused, fm.InputRefused, OSError) as e:
        return {"status": "FAIL", "rows": [{"what": "inputs", "status": "FAIL", "reason": str(e)}]}
    c0, c1 = spec["samples"]["fixed"]["COMMON"]
    for leg in spec["legs"]:
        row = {"legId": leg["legId"], "characteristic": leg["characteristic"], "pf": leg["pf"]}
        try:
            d = jm.direction(fac, leg["characteristic"])
            run = jm.valid_run(jm.series(pf, leg["characteristic"], leg["pf"], "n"), market, rf, rule["minStocksPerMonth"])
            row.update({"vendorDirection": d, "directionMatchesSpec": d == leg["vendorDirection"],
                        "first": run[0] if run else None, "last": run[-1] if run else None, "months": len(run),
                        "coversCommon": bool(run) and run[0] <= c0 and run[-1] >= c1})
            good = row["directionMatchesSpec"] and len(run) >= rule["minRunMonths"] and row["coversCommon"]
            row["status"] = "OK" if good else "FAIL"
        except jm.InputRefused as e:
            row.update({"status": "FAIL", "reason": str(e)})
        ok &= row["status"] == "OK"
        rows.append(row)
    return {"status": "OK" if ok else "FAIL", "evidenceClass": "INPUT_STRUCTURE_ONLY_NO_RETURNS", "studyId": spec["studyId"],
            "market": {"first": min(market), "last": max(market), "months": len(market)}, "rows": rows}


def preflight_annual(spec: dict, in_dir: pathlib.Path) -> dict:
    """E4: every factor's calendar-year coverage (years only) and whether each model covers each registered sample."""
    dg = {i["file"]: i["sha256"] for i in spec["inputs"]}
    years, rows = {}, []
    for f in spec["factors"]:
        try:
            if f["kind"] == "FRENCH_ANNUAL":
                ys = fm.annual_table(fm.verified_text(in_dir / f["file"], dg[f["file"]]), f["table"], [f["column"]])["__years__"]
            else:
                ys = aq.complete_years(aq.monthly_column(in_dir / f["file"], dg[f["file"]], f["sheet"], f["column"]).keys())
            years[f["name"]] = {int(y) for y in ys}
            rows.append({"factor": f["name"], "first": min(years[f["name"]]), "last": max(years[f["name"]]), "years": len(ys), "status": "OK"})
        except (fm.InputRefused, aq.InputRefused, OSError) as e:
            rows.append({"factor": f["name"], "status": "FAIL", "reason": str(e)})
    ok = all(r["status"] == "OK" for r in rows)
    cover = {}
    if ok:
        for s_name, (a, b) in spec["samples"].items():
            need = set(range(a, b + 1))
            cover[s_name] = {m: need <= set.intersection(years["RF"], *(years[r] for r in regs)) for m, regs in spec["models"].items()}
        ok = all(all(v.values()) for v in cover.values())
    return {"status": "OK" if ok else "FAIL", "evidenceClass": "INPUT_STRUCTURE_ONLY_NO_RETURNS", "studyId": spec["studyId"],
            "rows": rows, "modelCoversSample": cover}


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 5) or argv[0] != "--study" or argv[1] not in SPECS:
        print(__doc__)
        return 2
    spec = json.loads(SPECS[argv[1]].read_text())
    fn = preflight_jkp if "validity" in spec else preflight_annual if "models" in spec else preflight
    res = fn(spec, pathlib.Path(argv[2]))
    text = json.dumps(res, indent=1) + "\n"
    if len(argv) == 5 and argv[3] == "--out":
        pathlib.Path(argv[4]).write_text(text)
    print(text)
    return 0 if res["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
