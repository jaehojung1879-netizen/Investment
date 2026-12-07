"""Read-only extraction of stored GAB E1/E1B/E2 aggregates + design-arithmetic power table.

No return series is read or recomputed. Inputs are the preserved result JSON files:
  git show origin/results/global-alpha-buffett-v1-{e1,e1b,e2}:research/global_alpha_buffett_v1/results/{e1,e1b,e2}/{e1,e1b,e2}-result.json
The originals contain non-standard NaN tokens (42/39/3); they are read as null and the originals are untouched.
Usage: python -I extract_stored.py E1.json E1B.json E2.json OUT.csv
"""
import csv
import json
import math
import re
import sys

LEGS = {
    "e1": ["MOM_12_2_D10"],
    "e1b": ["BIG_MOM_12_2_Q5"],
    "e2": ["KR_VALUE_CFP_T3", "KR_YIELD_DP_T3", "KR_VALUE_BM_T3", "KR_VALUE_EP_T3"],
}
SAMPLES = ["COMMON", "MAXIMAL", "ERA_KR_2000_2009", "ERA_KR_2010_2019", "ERA_KR_2020_2025", "RECENT_2013_PLUS"]
COLS = ["study", "leg", "sample", "range", "months", "cagrDifferencePct", "capmAlphaPct", "capmAlphaNwT", "beta",
        "trackingErrorPct", "informationRatio", "breakEvenAnnualCostPct", "relativeMaxDrawdownPct",
        "relativeLongestMonthsBelowPeak", "worst3yExcessPct", "worst5yExcessPct", "share5yWindowsNegativePct"]


def load(path):
    return json.loads(re.sub(r"\bNaN\b", "null", open(path, encoding="utf-8").read()))


def pct(x, nd=2):
    return "" if x is None else round(x * 100, nd)


def rows(study, doc):
    for leg in LEGS[study]:
        for sample in SAMPLES:
            s = doc["legs"][leg]["samples"].get(sample)
            if not s or "economics" not in s:
                continue
            e, w = s["economics"], s["economics"].get("worstHoldingWindows") or {}
            c = e.get("capm") or {}
            yield [study, leg, sample, "-".join(s["range"]), s["months"], pct(e["cagrDifference"]), pct(c.get("alphaAnnual")),
                   None if c.get("alphaNwT") is None else round(c["alphaNwT"], 2), None if c.get("beta") is None else round(c["beta"], 2),
                   pct(e.get("trackingError"), 1), None if e.get("informationRatio") is None else round(e["informationRatio"], 2),
                   pct((e.get("costSensitivity") or {}).get("breakEvenAnnualCost")),
                   pct((e.get("relativeToMarket") or {}).get("maxDrawdown"), 1),
                   (e.get("relativeToMarket") or {}).get("longestMonthsBelowPeak"),
                   pct((w.get("3y") or {}).get("worstExcessAnnualised"), 1), pct((w.get("5y") or {}).get("worstExcessAnnualised"), 1),
                   pct((w.get("5y") or {}).get("shareWindowsExcessNegative"), 0)]


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def power_row(te_pct, years, effect_pct):
    """Design arithmetic only: SE = TE/sqrt(T); one-sided alpha .05; iid-normal annual-mean approximation."""
    se = te_pct / math.sqrt(years)
    return {"se": se, "mde80": (1.645 + 0.8416) * se, "power": 1 - phi(1.645 - effect_pct / se),
            "yearsFor80": ((1.645 + 0.8416) * te_pct / effect_pct) ** 2}


if __name__ == "__main__":
    e1, e1b, e2, out = sys.argv[1:5]
    with open(out, "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(COLS)
        for study, p in (("e1", e1), ("e1b", e1b), ("e2", e2)):
            wr.writerows(rows(study, load(p)))
    print("design arithmetic (TE %/yr, years, effect pp/yr -> SE, MDE80, power, years for 80%)")
    for name, te, yrs, eff in [("KR D/P recent gross", 8.6, 13.0, 4.05), ("KR D/P 50% of recent", 8.6, 13.0, 2.0),
                               ("KR OCF/P recent gross", 6.9, 13.0, 3.08), ("US E1B momentum recent gross", 9.0, 13.75, 1.52),
                               ("US E1 momentum recent gross", 14.1, 13.75, 4.29), ("KR D/P at MEC 1.0pp", 8.6, 13.0, 1.0)]:
        r = power_row(te, yrs, eff)
        print(f"{name:32s} TE={te} T={yrs} d={eff} SE={r['se']:.2f} MDE80={r['mde80']:.2f} power={r['power']:.2f} years80={r['yearsFor80']:.0f}")
