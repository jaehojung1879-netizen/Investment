"""Write only aggregate research estimates and source identifiers to a fresh directory."""

from pathlib import Path
import sys, hashlib
import pandas as pd

root = Path(sys.argv[1])
tab = root.parent / "tables"
dest = Path(sys.argv[2])
dest.mkdir(parents=True, exist_ok=True)


def read(n):
    return pd.read_csv(tab / (n + ".csv"))


def keep(d, n):
    d.to_csv(dest / (n + ".csv"), index=False, float_format="%.8g")


for n in ("paths", "summary", "comparisons", "filings", "replacement"):
    keep(read(n), n)
keep(read("timing").drop(columns=["rx", "ex"]), "timing_sources")
keep(read("membership")[["t", "y", "status", "acc", "filed"]], "coverage")
keep(read("strata").query("group=='A' and part!='year'"), "subsets")
s = read("sales")
res = []
for k, g in s.groupby("rule"):
    res.append(
        dict(
            rule=k,
            n=len(g),
            sold=g.when.count(),
            won=(g.delta > 0).sum(),
            lost=(g.delta < 0).sum(),
            meanHeld=g.hold.mean(),
            meanSwitched=g.etf.mean(),
            meanCash=g.cash.mean(),
            avoided=g.delta.clip(lower=0).mean(),
            missed=g.delta.clip(upper=0).mean(),
            yearBalanced=g.groupby("y").delta.mean().mean(),
        )
    )
keep(pd.DataFrame(res), "exits")
with (dest / "sources.sha256").open("w") as f:
    for path in sorted(root.iterdir()):
        if path.suffix in [".sec", ".px", ".8k", ".sub", ".old", ".json"] or (
            path.suffix == ".txt" and path.stem[0].isdigit()
        ):
            f.write(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name + "\n")
