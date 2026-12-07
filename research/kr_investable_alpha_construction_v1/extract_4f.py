"""replay-v16 KR signals (existing 4-factor alphaPercentile) at the pinned commit.

  python extract_4f.py <out.parquet>
"""
import gzip
import json
import subprocess
import sys

import pandas as pd
C = "4ea107ed0cde289f0a049a65ff13d2441a786710"
files = subprocess.check_output(["git", "ls-tree", "--name-only", C, "ledger/historical/replay-v16/"], text=True).split()
rows = []
for f in files:
    if "/signals-" not in f:
        continue
    raw = gzip.decompress(subprocess.check_output(["git", "cat-file", "blob", f"{C}:{f}"]))
    for l in raw.splitlines():
        r = json.loads(l)
        if r.get("region") != "KR":
            continue
        fp = r.get("factorPercentiles") or {}
        rows.append({"date": r["date"], "ticker": r["ticker"], "alphaPct": r.get("alphaPercentile"),
                     "mom": fp.get("momentum"), "val": fp.get("value"), "qual": fp.get("quality"), "lowvol": fp.get("lowvol"),
                     "pit": (r.get("factorAvailability") or {}).get("pitFundamentalsUsed")})
df = pd.DataFrame(rows)
df.to_parquet(sys.argv[1])  # outside the repository
print(len(df), df.date.min(), df.date.max(), df.ticker.nunique()); print(df.groupby(df.date.str[:4])[["alphaPct","val","qual"]].count())
