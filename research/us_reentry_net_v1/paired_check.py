"""Secondary paired checks requested by the decision question. No rule selection."""

import numpy as np
import pandas as pd
from inputs import OUT, save
from signals import adjust


def check():
    rng = np.random.default_rng(4028)
    sales = pd.read_csv(OUT / "sales.csv")
    out = []
    for sym in ("SPY", "QQQ", "SPMO"):
        groups = sales[(sales.asset == sym) & sales.complete].set_index("sale").cluster
        for table, field in [("events", "return63"), ("cash_cases", "net")]:
            f = pd.read_csv(OUT / (table + ".csv"))
            m = f[f.asset == sym].pivot(index="sale", columns="rule", values=field)
            assert m.index.equals(groups.index)
            for ref in ("day1", "base", "hold"):
                if ref not in m:
                    continue
                d = m.flow - m[ref]
                s = d.groupby(groups).agg(["sum", "size"])
                idx = rng.integers(len(s), size=(4999, len(s)))
                sim = s["sum"].values[idx].sum(axis=1) / s["size"].values[idx].sum(axis=1)
                lo, hi = np.quantile(sim, [0.025, 0.975])
                out.append(
                    dict(
                        asset=sym,
                        source=table,
                        comparison=ref,
                        n=len(d),
                        clusters=len(s),
                        mean=d.mean(),
                        wins=(d > 0).sum(),
                        lo=lo,
                        hi=hi,
                        p=(1 + (abs(sim - d.mean()) >= abs(d.mean())).sum()) / 5000,
                    )
                )
    save("cash_paired", adjust(pd.DataFrame(out)))


if __name__ == "__main__":
    check()
