"""Post-diagnostic checks, kept out of signal generation."""

import json
import numpy as np
import pandas as pd
from pathlib import Path
from panel import D, read, spl, write
import re

html = Path("pkg").read_text()
assert re.search(
    r'name="dei:EntityCommonStockSharesOutstanding"[^>]+scale="3"[^>]*>89,932,185<',
    html,
)
sub = json.load(open("sub"))["filings"]["recent"]
i = sub["accessionNumber"].index("0000950170-23-016955")
assert sub["acceptanceDateTime"][i] == "2023-05-03T15:08:48.000Z"
s = pd.read_csv("352/results/US/candidate-support.csv.gz")
pkg = s.query("member=='PKG' & '2023-05-05'<=date<='2023-08-04'")
nv = s.query("member=='NVDA' & '2024-06-14'<=date<='2024-08-23'")
assert len(pkg) == 14 and (pkg.reason == "IN_REPLICA").all()
assert len(nv) == 11 and (nv.capState == "SPLIT_BETWEEN_FILING_AND_OBSERVATION").all()
assert spl.at[pd.Timestamp("2024-06-10"), "NVDA"] == 10
facts = read("sec_PKG")["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"][
    "shares"
]
assert (
    next(h for h in facts if h["accn"] == "0000950170-23-016955")["val"] == 89932185000
)
# Sensitivity to event eras and overlap. No additional inferential tests.
x = pd.read_csv(D / "effects.csv").set_index("decision")
periods = {
    "all": x,
    "before_2020": x[x.index < "2020"],
    "since_2020": x[x.index >= "2020"],
}
for y in ("2020", "2022", "2023", "2025"):
    periods["omit_" + y] = x[~x.index.str.startswith(y)]
for j in range(4):
    periods["offset_" + str(j)] = x.iloc[j::4]
write(
    [dict(segment=k, n=len(y), **y.mean().to_dict()) for k, y in periods.items()],
    "periods.csv",
)
long = []
for k, b in pd.read_csv(D / "ledger.csv").groupby("book"):
    r = b.twr.pct_change().dropna()
    v = np.log1p(r)
    long.append(
        dict(
            book=k,
            arithmetic=12 * r.mean(),
            compound=12 * (v - r).mean(),
            log_annual=12 * v.mean(),
        )
    )
write(long, "compounding.csv")
a = pd.read_csv(D / "cohorts.csv")
assert a.query("months==12").shape[0] == 43
res = []
for h, x in a.groupby("months"):
    for base in ["QQQ", "SPY", "SPMO"]:
        t = x[x[base].notna()]
        for r in ["I", "C", "P", "M"]:
            v = 0.8 * t.QQQ + 0.2 * t[r]
            res.append(
                dict(
                    months=h,
                    benchmark=base,
                    rule=r,
                    n=len(t),
                    nonoverlap=(len(t) + h // 3 - 1) // (h // 3),
                    portfolio=v.mean(),
                    benchmark_return=t[base].mean(),
                    excess=(v - t[base]).mean(),
                    wins=(v > t[base]).sum(),
                )
            )
write(res, "horizons.csv")
u = pd.read_csv(D / "rank_bridge.csv")
print(u.query("mat>0").mat.agg(["min", "max"]))
print(pd.DataFrame(res).query("months==12").round(5).to_string(index=False))
print("PASS SEC, action, session and cohort checks")
