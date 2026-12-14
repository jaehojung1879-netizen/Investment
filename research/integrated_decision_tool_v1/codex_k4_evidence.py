"""Summarize sealed results and reaggregate preserved published portfolio series only."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from math import log1p, prod
from pathlib import Path

import pandas as pd

from research.grand_synthesis_v1.run_batch import jkp_rows, ta

HERE = Path(__file__).resolve().parent
RESULT = HERE / "out-20261210/backtest-result-v1-attempt2.json"
K4 = "QUANT_ONLY_K4"
MARKET = "BENCHMARK_KOSPI200_PROXY"
JKP_MARKET = "JKP_KR_CAPPED_MARKET"
BLEND = "INTEGRATED_POLICY_MACHINE_READABLE"
LEG_NAMES = ("KR_VALUE_CFP_T3", "KR_MOM_12_1_T3", "KR_PROFIT_OPE_T3")


def compound(returns, yearly_count):
    return prod(1 + v for v in returns) ** (1 / yearly_count) - 1


def monthly_summary(series):
    return {k: compound(series[k], len(series) / 12) for k in series}


def academic(input_dir):
    files = [input_dir / name for name in ("[kor]_[mkt]_[monthly]_[vw_cap].zip",
             "portfolios_[kor]_[all_factors]_[monthly]_[vw_cap].zip", "F-F_Research_Data_Factors_CSV.zip")]
    rf = ta.table(input_dir, files[2].name, "")["RF"]
    market_x = pd.Series({pd.Period(r["date"][:7], "M"): float(r["ret"]) for r in jkp_rows(files[0])})
    market = (market_x + rf.reindex(market_x.index)).dropna().sort_index()
    names = {ta.KR_LEGS[n]: n for n in LEG_NAMES}
    rows = {n: {} for n in LEG_NAMES}
    for r in jkp_rows(files[1]):
        key = (r["name"], r["pf"])
        if key in names and r["n"] not in {"", "NA"} and float(r["n"]) >= 5:
            rows[names[key]][pd.Period(r["date"][:7], "M")] = float(r["ret"])
    legs = {}
    for n, values in rows.items():
        seq = pd.Series(values, dtype=float).sort_index()
        seq = seq.loc[seq.index.isin(market.index)]
        run = [seq.index[-1]]
        for previous in reversed(seq.index[:-1]):
            if previous + 1 != run[-1]:
                break
            run.append(previous)
        legs[n] = seq.loc[sorted(run)] + rf.reindex(sorted(run))
    common = pd.concat({JKP_MARKET: market, **legs}, axis=1, join="inner").dropna()
    common[K4] = common[list(LEG_NAMES)].mean(axis=1)
    return common, {f.name: sha256(f.read_bytes()).hexdigest() for f in files}


def paired_years(jkp, comparison):
    years = [str(y) for y in sorted(set(jkp.index.year)) if (jkp.index.year == y).sum() == 12
             and str(y) in comparison[MARKET]["yearly"] and 2017 <= y <= 2025]
    subset = jkp.loc[jkp.index.year.astype(str).isin(years)]
    aud = {k: compound([v["yearly"][yr] for yr in years], len(years)) for k, v in comparison.items()}
    return {"fullCalendarYears": years, "jkp": monthly_summary(subset), "r5": aud}


def summarize(jkp, stored):
    b = stored["bounds"]
    last = b["LAST_TRADE"]["variants"]
    full = last[MARKET]["full"]
    ky = last[K4]["yearly"]
    my = last[MARKET]["yearly"]
    diag = {rule: {k: v["full"] for k,v in variant["variants"].items()} for rule, variant in b.items()}
    event_rows = b["LAST_TRADE"]["terminalEvents"]
    events = Counter(t["ticker"] for t in event_rows)
    overlap = jkp.loc["2016-05":"2026-11"]
    data = {
      "evidenceClass": "PRESERVED_RESULT_REAGGREGATION_AND_ACADEMIC_PUBLISHED_SERIES",
      "academicSpan": [str(jkp.index[0]), str(jkp.index[-1]), len(jkp)],
      "academicFull": monthly_summary(jkp),
      "academicAvailableFromR5": {"period": [str(overlap.index[0]), str(overlap.index[-1]),len(overlap)],
                                  "cagr": monthly_summary(overlap)},
      "academicFromFirstSignalMonth": {"months":len(jkp.loc["2016-04":"2026-11"]),
                                  "cagr":monthly_summary(jkp.loc["2016-04":"2026-11"])},
      "sameFullYears": paired_years(jkp, last),
      "preservedR5": diag,
      "annualK4vsMarket": {yr: {"netCagrPointDifference":ky[yr]-my[yr],
                                "additiveRelativeLog": log1p(ky[yr])-log1p(my[yr])} for yr in ky},
      "grossNetCagrGap": {k: {"net":v["full"]["cagr"] - full["cagr"],
          "gross":v["full"]["cagrBeforeCost"]-full["cagrBeforeCost"]} for k,v in last.items()},
      "terminalTrace": {"loggedRowsIncludingUnheld": len(event_rows),
                        "uniqueTickerIntervals": len({(x["ticker"],*x["period"]) for x in event_rows}),
                        "codes":len(events)},
      "requiredDifferentialTotalReturnAnnual": {
          k:(1+full["cagr"])/(1+last[k]["full"]["cagr"])-1 for k in (K4, BLEND)},
    }
    return data


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--academic", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    jkp, receipts = academic(a.academic)
    doc = summarize(jkp, json.loads(RESULT.read_text()))
    doc["sourceSHA256"] = {**receipts, RESULT.name: sha256(RESULT.read_bytes()).hexdigest()}
    with a.out.open("x") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2, allow_nan=False)
        fh.write("\n")


if __name__ == "__main__":
    main()
