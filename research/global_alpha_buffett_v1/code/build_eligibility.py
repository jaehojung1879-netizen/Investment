"""Aggregate sources/table-coverage.csv into a country x period x construction eligibility map.

Outcome-free: reads only first/last dates, row counts and missing-cell counts.
Writes sources/eligibility-map.csv and sources/eligibility-summary.json.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import pathlib
import statistics

HERE = pathlib.Path(__file__).resolve().parents[1]
HORIZONS_M = [1, 3, 6, 12, 24, 36, 48, 60, 84, 120]

# Construction facts per dataset family, read from the vendors' own file notes and documentation.
CONSTRUCTION = {
    "french_us": dict(source="Kenneth French Data Library", currency="USD", dividends="INCLUDED (Wout_Div files: price only)",
                      universe="CRSP NYSE/AMEX/NASDAQ common stock; NYSE breakpoints", rebalance="annual (June) for accounting sorts; monthly for prior-return sorts",
                      costs="NONE", shortSelling="paper long-short factors; long legs available as sorted portfolios", leverage="NONE",
                      vintage="file header 'created using the 202609 CRSP database'; full history re-computed each update"),
    "french_intl": dict(source="Kenneth French Data Library", currency="USD", dividends="INCLUDED", universe="Bloomberg; 23 developed + emerging regions",
                        rebalance="annual (June) for accounting sorts; monthly for momentum", costs="NONE", shortSelling="paper long-short; long legs as portfolios",
                        leverage="NONE", vintage="file header 'created using the 202610 Bloomberg database'; full history re-computed"),
    "aqr": dict(source="AQR Data Sets", currency="USD (global/country files)", dividends="INCLUDED (excess returns over T-bill)",
                universe="CRSP/XpressFeed; 24 developed countries + aggregates; KOREA NOT INCLUDED", rebalance="monthly (QMJ, BAB, HML Devil); per paper",
                costs="NONE", shortSelling="self-financing long-short; BAB is beta-scaled and levered", leverage="BAB legs scaled to beta 1",
                vintage="'AQR reconstructs the full history each time the portfolios are updated'"),
    "jkp": dict(source="Jensen-Kelly-Pedersen Global Factor Data", currency="USD excess returns", dividends="INCLUDED (excess over 1m T-bill)",
                universe="CRSP/Compustat (WRDS); 93 countries; KOREA INCLUDED from 1988", rebalance="monthly; tercile sorts with NYSE-type breakpoints",
                costs="NONE", shortSelling="long-short factor = pf3 - pf1 (signed by direction); long legs pf1/pf2/pf3 available", leverage="NONE",
                vintage="CSV member date 2026-04-14 inside the captured zips"),
    "osap": dict(source="Open Source Asset Pricing (Chen-Zimmermann)", currency="USD", dividends="INCLUDED (CRSP returns)",
                 universe="CRSP/Compustat US; 200+ predictors replicated from published papers", rebalance="per original paper; alt sets with holding periods 1/3/6/12m",
                 costs="NONE", shortSelling="paper long-short; decile/quintile long legs available", leverage="NONE",
                 vintage="Hugging Face revision ad1dfba5 (2026-10-28 release)"),
}


def months(first: str, last: str) -> int:
    y1, m1 = int(first[:4]), int(first[5:7]) if len(first) >= 7 else 1
    y2, m2 = int(last[:4]), int(last[5:7]) if len(last) >= 7 else 12
    return (y2 - y1) * 12 + (m2 - m1) + 1


def horizon_capacity(n_months: int) -> dict:
    """Non-overlapping windows available at each horizon (the effective sample of a long-horizon claim)."""
    return {f"H{h}": n_months // h for h in HORIZONS_M}


def main() -> int:
    with gzip.open(HERE / "sources" / "table-coverage.csv.gz", "rt", newline="") as fh:
        cov = list(csv.DictReader(fh))
    rows = []

    # French: monthly return tables only.
    for r in cov:
        if r["family"] != "french" or r["frequency"] != "monthly":
            continue
        t = r["table"].lower()
        if "firm" in t or "size" in t and "average firm" in t or "number of" in t or "sum of" in t or "breakpoint" in r["file"].lower():
            continue
        if "daily" in r["file"].lower():
            continue
        fam = "french_intl" if any(r["file"].startswith(p) for p in (
            "Developed", "Europe", "Japan", "Asia", "North_America", "Emerging")) else "french_us"
        n = int(r["rows"])
        rows.append({"family": fam, "file": r["file"], "series": r["table"], "region": next((p for p in ("Asia_Pacific_ex_Japan", "Developed_ex_US", "Developed", "Europe", "Japan",
                                                    "North_America", "Emerging") if r["file"].startswith(p)), "US"),
                     "first": r["first"], "last": r["last"], "months": n, "missingCells": r["missingSentinelCells"],
                     "longOnlyLegsAvailable": "Portfolios" in r["file"] or "Portfolios" in r["file"].replace("_", " "),
                     **horizon_capacity(n)})

    # AQR monthly series.
    for r in cov:
        if r["family"] != "aqr" or "Daily" in r["file"]:
            continue
        n = int(r["rows"])
        rows.append({"family": "aqr", "file": r["file"], "series": f"{r['member']}:{r['table']}", "region": r["table"],
                     "first": r["first"], "last": r["last"], "months": n, "missingCells": "",
                     "longOnlyLegsAvailable": "Portfolios" in r["file"], **horizon_capacity(n)})

    # JKP: one row per location x factor (long-short) with leg availability.
    legs = {}
    for r in cov:
        if r["family"] == "jkp" and r["file"].startswith("portfolios_"):
            loc, name, pf = r["table"].split(":")
            legs.setdefault((loc, name), set()).add(pf)
    for r in cov:
        if r["family"] != "jkp" or r["file"].startswith("portfolios_") or "all_themes" in r["file"]:
            continue
        loc, name = r["table"].split(":")[:2]
        n = int(r["rows"])
        rows.append({"family": "jkp", "file": r["file"], "series": name, "region": loc, "first": r["first"], "last": r["last"],
                     "months": n, "missingCells": r["missingSentinelCells"],
                     "longOnlyLegsAvailable": {"pf1", "pf3"} <= {p.replace(".0", "") for p in legs.get((loc, name), set())},
                     "minStocksInPortfolio": r.get("minStocksInPortfolio", ""), **horizon_capacity(n)})

    # OSAP: long-short predictor series (port LS) from the OP full set.
    for r in cov:
        if r["family"] != "osap" or "PredictorPortsFull" not in r["file"]:
            continue
        sig, port = r["table"].rsplit(":", 1)
        if port != "LS":
            continue
        n = int(r["rows"])
        rows.append({"family": "osap", "file": r["file"], "series": sig, "region": "US", "first": r["first"], "last": r["last"],
                     "months": n, "missingCells": "", "longOnlyLegsAvailable": True, **horizon_capacity(n)})

    keys = ["family", "file", "series", "region", "first", "last", "months", "missingCells", "longOnlyLegsAvailable",
            "minStocksInPortfolio"] + [f"H{h}" for h in HORIZONS_M]
    with (HERE / "sources" / "eligibility-map.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for row in sorted(rows, key=lambda x: (x["family"], x["region"], x["series"], x["file"])):
            w.writerow(row)

    summary = {"construction": CONSTRUCTION, "byFamilyRegion": {}}
    groups = {}
    for row in rows:
        groups.setdefault((row["family"], row["region"]), []).append(row)
    for (fam, reg), g in sorted(groups.items()):
        firsts = sorted(x["first"][:7] for x in g)
        summary["byFamilyRegion"][f"{fam}|{reg}"] = {
            "series": len(g), "earliestFirst": firsts[0], "medianFirst": firsts[len(firsts) // 2],
            "latestLast": max(x["last"][:7] for x in g), "medianMonths": statistics.median(x["months"] for x in g),
            "withLongOnlyLegs": sum(bool(x["longOnlyLegsAvailable"]) for x in g),
            "medianNonOverlappingH120": statistics.median(x["H120"] for x in g),
        }
    (HERE / "sources" / "eligibility-summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({"rows": len(rows), "groups": len(groups)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
