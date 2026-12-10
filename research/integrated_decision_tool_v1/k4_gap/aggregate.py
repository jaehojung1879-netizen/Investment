"""Merge the outcome-free exposure rows and attach a descriptive yearly reading.

Inputs: exposure-*.json (weights only, from the same provider and K4 code the runner used), megacap.json (calendar-year
price returns of Samsung Electronics and SK hynix from the same ledger), the committed attempt-2 result (yearly path
returns, already read). Nothing here builds or values a policy path.

Yearly two-name underweight reading (approximate, descriptive): with w = the two names' combined proxy weight at the
first snapshot of the year, d = w - (their K4 weight), r2 = the two names' return (each weighted by its proxy weight)
and r_rest = (bench - w*r2)/(1-w), the part of the K4 - proxy gap that the underweight alone would produce is
-d * (r2 - r_rest). Drift within the year, other names and costs are ignored, and the price bases differ slightly
(the runner's monthly execution-close chain vs calendar year-end closes)."""
import glob
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
rows = {}
for f in sorted(glob.glob(str(HERE / "exposure-*.json"))):
    for r in json.load(open(f))["rows"]:
        rows[r["month"]] = r
rows = [rows[k] for k in sorted(rows)]
mega = json.load(open(HERE / "megacap.json"))
res = json.load(open(sys.argv[1]))
v = res["bounds"]["LAST_TRADE"]["variants"]
k4y, by = v["QUANT_ONLY_K4"]["yearly"], v["BENCHMARK_KOSPI200_PROXY"]["yearly"]

years = {}
for y in sorted(k4y):
    first = next(r for r in rows if r["month"][:4] == y)
    ws, wh = first["proxy"]["samsung"], first["proxy"]["hynix"]
    w = ws + wh
    d = w - (first["k4"]["samsung"] + first["k4"]["hynix"])
    key = "2016(Apr-Dec)" if y == "2016" else y
    r2 = (ws * mega["005930.KS"][key] + wh * mega["000660.KS"][key]) / w
    rest = (by[y] - w * r2) / (1 - w)
    years[y] = {"k4": k4y[y], "proxy": by[y], "gap": k4y[y] - by[y], "twoNameProxyWeight": w,
                "twoNameK4Weight": w - d, "twoNameReturn": r2, "restOfProxyReturn": rest,
                "twoNameUnderweightContribution": -d * (r2 - rest), "remainderOfGap": (k4y[y] - by[y]) + d * (r2 - rest)}


def avg(key, sel=lambda r: True):
    xs = [key(r) for r in rows if sel(r)]
    return sum(xs) / len(xs)


summary = {
    "months": len(rows), "first": rows[0]["month"], "last": rows[-1]["month"],
    "twoNameWeight": {"k4Mean": avg(lambda r: r["k4"]["samsung"] + r["k4"]["hynix"]),
                      "proxyMean": avg(lambda r: r["proxy"]["samsung"] + r["proxy"]["hynix"]),
                      "cappedProxyMean": avg(lambda r: r["cappedProxy"]["samsung"] + r["cappedProxy"]["hynix"]),
                      "k4Last": rows[-1]["k4"]["samsung"] + rows[-1]["k4"]["hynix"],
                      "proxyLast": rows[-1]["proxy"]["samsung"] + rows[-1]["proxy"]["hynix"]},
    "activeShareVsProxyMean": avg(lambda r: r["activeShareVsProxy"]),
    "industryActiveShareVsProxyMean": avg(lambda r: r["industryActiveShareVsProxy"]),
    "cappedProxyActiveShareVsProxyMean": avg(lambda r: r["activeShareCappedProxyVsProxy"]),
    "shareOfProxyAboveCapMean": avg(lambda r: r["shareOfProxyAboveCap"]),
    "k4NamesMean": avg(lambda r: r["k4"]["names"]),
    "monthsSamsungInAnyK4Leg": sum(1 for r in rows if any("005930.KS" in v for v in r["legsHolding"].values())),
    "monthsHynixInAnyK4Leg": sum(1 for r in rows if any("000660.KS" in v for v in r["legsHolding"].values())),
}
gap_sum = sum(y["gap"] for y in years.values())
uw_sum = sum(y["twoNameUnderweightContribution"] for y in years.values())
summary["yearlySumOfGaps"] = gap_sum
summary["yearlySumOfTwoNameContribution"] = uw_sum
summary["yearlySumOfRemainder"] = gap_sum - uw_sum
# industry tilt averaged over months (K4 minus proxy), largest absolute
inds = {}
for r in rows:
    for i in set(r["industryK4"]) | set(r["industryProxy"]):
        inds.setdefault(i, []).append(r["industryK4"].get(i, 0) - r["industryProxy"].get(i, 0))
tilt = sorted(((i, sum(x) / len(rows)) for i, x in inds.items()), key=lambda kv: -abs(kv[1]))[:8]
summary["industryTiltMeanTop"] = tilt
out = {"schema": "k4-gap-exposure-v1", "evidenceClass": "OUTCOME_FREE_WEIGHTS_PLUS_DESCRIPTIVE_REAGGREGATION",
       "note": __doc__, "summary": summary, "years": years,
       "rows": [{k: r[k] for k in ("month", "capKrwTn", "namesAboveCap", "shareOfProxyAboveCap", "k4", "proxy",
                                   "cappedProxy", "legsHolding", "activeShareVsProxy", "industryActiveShareVsProxy",
                                   "activeShareCappedProxyVsProxy")} for r in rows]}
Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
print(json.dumps(summary, ensure_ascii=False, indent=1))
for y, d in years.items():
    print(y, {k: round(x, 3) for k, x in d.items()})
