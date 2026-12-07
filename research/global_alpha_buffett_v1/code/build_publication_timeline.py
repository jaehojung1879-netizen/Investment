"""Publication timeline for the Phase D decay design, from OSAP SignalDoc (CC BY 4.0).

Outcome-free: uses only dates, categories and the ORIGINAL PAPERS' published t-statistics as
documented by Chen & Zimmermann. No return series is read.

Writes theory/publication-timeline.csv and theory/publication-timeline-summary.json.
"""
from __future__ import annotations

import collections
import csv
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parents[1]
DATA_LAST_YEAR = 2025  # last full year of the captured OSAP portfolios (2026.10 release)

# Pre-registered era boundaries (Phase D). Fixed before any outcome.
ERAS = [("E1_1926_1962", 1926, 1962), ("E2_1963_1989", 1963, 1989), ("E3_1990_2009", 1990, 2009),
        ("E4_2010_2019", 2010, 2019), ("E5_2020_PLUS", 2020, 2100)]

# Hypothesis LABELS for the economic mechanism a category is usually argued to reflect.
# A = risk compensation, B = behavioural/slow information diffusion, C = institutional/structural
# constraint, D = statistical artefact candidate. Labels are the literature's leading
# explanation, never evidence; MIXED means the literature is genuinely split.
MECHANISM = {
    "valuation": "MIXED_A_B", "profitability": "MIXED_A_B", "profitability alt": "MIXED_A_B",
    "investment": "MIXED_A_B", "investment alt": "MIXED_A_B", "investment growth": "MIXED_A_B",
    "momentum": "B", "long term reversal": "B", "short-term reversal": "C", "earnings event": "B",
    "earnings growth": "B", "earnings forecast": "B", "recommendation": "B", "lead lag": "B",
    "accruals": "B", "external financing": "B", "composite accounting": "B", "sales growth": "B",
    "R&D": "MIXED_A_B", "asset composition": "MIXED_A_B", "risk": "A", "default risk": "MIXED_A_B",
    "volatility": "C", "market risk": "A", "liquidity": "A", "turnover": "MIXED_A_C", "volume": "MIXED_A_C",
    "short sale constraints": "C", "ownership": "C", "informed trading": "B", "info proxy": "B",
    "optionrisk": "MIXED_A_B", "cash flow risk": "A", "leverage": "MIXED_A_C", "payout indicator": "B",
    "size": "MIXED_A_C", "other": "UNCLASSIFIED",
}


def era_of(year: int) -> str:
    return next(name for name, lo, hi in ERAS if lo <= year <= hi)


def main() -> int:
    src = HERE / "sources" / "osap" / "SignalDoc.csv"
    rows = list(csv.DictReader(src.open(encoding="utf-8-sig")))
    out = []
    for r in rows:
        if r["Cat.Signal"] != "Predictor":
            continue
        y, s0, s1 = int(r["Year"]), int(r["SampleStartYear"]), int(r["SampleEndYear"])
        t = float(r["T-Stat"]) if r["T-Stat"] not in ("", "NA") else None
        cat = r["Cat.Economic"].strip().lower()
        out.append({
            "acronym": r["Acronym"], "authors": r["Authors"], "publicationYear": y, "journal": r["Journal"],
            "sampleStartYear": s0, "sampleEndYear": s1,
            "sampleEndToPublicationYears": y - s1,
            "inSampleYears": s1 - s0 + 1,
            "postSamplePrePublicationYears": max(0, y - s1 - 1),
            "postPublicationYearsInCapturedData": max(0, DATA_LAST_YEAR - y),
            "postPublicationEligibleH120": DATA_LAST_YEAR - y >= 10,
            "sampleStartEra": era_of(s0), "sampleEndEra": era_of(s1), "publicationEra": era_of(y),
            "categoryEconomic": cat, "mechanismHypothesisLabel": MECHANISM.get(cat, "UNCLASSIFIED"),
            "predictabilityInOriginalPaper": r["Predictability in OP"], "originalPaperTStat": t,
            "originalStockWeight": r["Stock Weight"], "originalHoldingMonths": r["Portfolio Period"],
            "dateGranularity": "YEAR_ONLY (SSRN first-posting date not recorded)",
        })
    out.sort(key=lambda x: (x["publicationYear"], x["acronym"]))
    keys = list(out[0])
    with (HERE / "theory" / "publication-timeline.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys, lineterminator="\n")
        w.writeheader()
        w.writerows(out)

    ts = [x["originalPaperTStat"] for x in out if x["originalPaperTStat"] is not None]
    summary = {
        "predictors": len(out),
        "publicationYearRange": [out[0]["publicationYear"], out[-1]["publicationYear"]],
        "byPublicationEra": dict(collections.Counter(x["publicationEra"] for x in out)),
        "bySampleEndEra": dict(collections.Counter(x["sampleEndEra"] for x in out)),
        "byMechanismLabel": dict(collections.Counter(x["mechanismHypothesisLabel"] for x in out)),
        "predictabilityInOriginalPaper": dict(collections.Counter(x["predictabilityInOriginalPaper"] for x in out)),
        "sampleEndToPublicationYears": {
            "min": min(x["sampleEndToPublicationYears"] for x in out),
            "median": sorted(x["sampleEndToPublicationYears"] for x in out)[len(out) // 2],
            "max": max(x["sampleEndToPublicationYears"] for x in out)},
        "postPublicationEligibleH120": sum(x["postPublicationEligibleH120"] for x in out),
        "publishedTStat": {
            "reported": len(ts), "missing": len(out) - len(ts),
            "below2": sum(t < 2 for t in ts), "from2to3": sum(2 <= t < 3 for t in ts), "atLeast3": sum(t >= 3 for t in ts),
            "note": "Published original-paper t-statistics as documented in SignalDoc; mixed test types (sorts, regressions, size-adjusted). Counts of published facts, not a new estimate.",
        },
    }
    (HERE / "theory" / "publication-timeline-summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
