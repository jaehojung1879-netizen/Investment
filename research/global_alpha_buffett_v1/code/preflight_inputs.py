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

HERE = pathlib.Path(__file__).resolve().parents[1]
SPECS = {"E1": HERE / "prereg" / "horizon-structure-v2.json", "E1B": HERE / "prereg" / "horizon-structure-largecap-v1.json"}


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


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 5) or argv[0] != "--study" or argv[1] not in SPECS:
        print(__doc__)
        return 2
    spec = json.loads(SPECS[argv[1]].read_text())
    res = preflight(spec, pathlib.Path(argv[2]))
    text = json.dumps(res, indent=1) + "\n"
    if len(argv) == 5 and argv[3] == "--out":
        pathlib.Path(argv[4]).write_text(text)
    print(text)
    return 0 if res["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
