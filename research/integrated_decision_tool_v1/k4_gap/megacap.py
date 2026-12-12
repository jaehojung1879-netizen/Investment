"""Descriptive: calendar-year price return of Samsung Electronics and SK hynix from the same KRX ledger the runner reads
(split-adjusted, last session of each year). No policy path is computed."""
import json, sys
import pandas as pd
sys.path.insert(0, sys.argv[1])
import backtest_runner as R
p = R.RealKRProvider("origin/signal-history", "2016-01-01")
out = {}
for t in ("005930.KS", "000660.KS"):
    f = p.frames[t]
    ends = {}
    for y in range(2015, 2027):
        idx = f.index[f.index <= pd.Timestamp(f"{y}-12-31")]
        ends[y] = idx[-1]
    start = f.index[f.index >= pd.Timestamp("2016-04-01")][0]
    out[t] = {"2016(Apr-Dec)": R.BUILD.split_adjusted_return(f, start, ends[2016])}
    for y in range(2017, 2027):
        out[t][str(y)] = R.BUILD.split_adjusted_return(f, ends[y - 1], ends[y])
    out[t]["lastDate"] = ends[2026].strftime("%Y-%m-%d")
json.dump(out, open(sys.argv[2], "w"), indent=1)
print(json.dumps({t: {k: (round(v, 3) if isinstance(v, float) else v) for k, v in d.items()} for t, d in out.items()}))
