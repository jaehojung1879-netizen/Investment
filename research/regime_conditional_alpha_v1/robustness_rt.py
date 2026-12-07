"""POST_OUTCOME_ROBUSTNESS (added after Track A results were read): does the real-time-state reading hold in each
sub-period? Same series, same states as track_a; one split, no new state definition."""
import json
import pathlib
import sys

import numpy as np
import pandas as pd

import track_a as A

inp, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
ff = A.table(inp, "F-F_Research_Data_Factors_CSV.zip", "")
mkt = ff["Mkt-RF"] + ff["RF"]
lm = np.log1p(mkt)
rt = A.realtime_states(mkt)
mom = A.table(inp, "F-F_Momentum_Factor_CSV.zip", "")["Mom"]
legs = {k: np.log1p(A.table(inp, *v[:2])[v[2]]) - lm for k, v in {**A.US_ALLCAP, **A.US_LARGE}.items()}
legs["UMD"] = np.log1p(mom)
groups = {"STRESS (RT_BEAR+RT_REBOUND+RT_CORRECTION)": ["RT_BEAR", "RT_REBOUND", "RT_CORRECTION"],
          "CALM (RT_UPTREND)": ["RT_UPTREND"], "RT_BEAR": ["RT_BEAR"]}
splits = {"..1962": ("1926-07", "1962-12"), "1963-1999": ("1963-01", "1999-12"), "2000..": ("2000-01", "2026-12")}
res = {}
for k, x in legs.items():
    x = x.dropna()
    s = rt.reindex(x.index)
    row = {}
    for g, ss in groups.items():
        for p, (a, b) in splits.items():
            m = s.isin(ss) & (x.index >= pd.Period(a, "M")) & (x.index <= pd.Period(b, "M"))
            row[f"{g} {p}"] = None if m.sum() < 12 else {"months": int(m.sum()), "episodes": len(A.runs(m)),
                                                          "annExcessPct": round(1200 * x[m].mean(), 1)}
    res[k] = row
out.write_text(json.dumps({"evidenceClass": "POST_OUTCOME_ROBUSTNESS", "results": res}, indent=1))
for k, row in res.items():
    print(f"{k:22s} " + " | ".join(f"{c.split(' (')[0][:6]} {c.split()[-1]}: " + ("n/a" if v is None else f"{v['annExcessPct']:+.1f}({v['episodes']})") for c, v in row.items()))
