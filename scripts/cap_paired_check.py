"""Post-hoc sensitivity only. Run from the archived lab folder with blend/ and EXPECTATIONS-01-handoff/.
No price files are published. Inputs and estimator are fixed, with no search over weights.
"""
from pathlib import Path
import sys

import numpy as np
import pandas as pd


def monthly(folder):
    handoff = folder / "EXPECTATIONS-01-handoff"
    sys.path.insert(0, str(handoff / "code"))
    from osap_returns import restore

    crosswalk = pd.read_csv(handoff / "tables/id-crosswalk.csv").set_index("ticker").permno
    a = pd.read_csv(folder / "blend/members.csv")
    a = a[a.cap].copy()
    a["id"] = a.ticker.replace({"FB": "META", "BRK-B": "BRK.B"}).map(crosswalk).astype(int)
    b = pd.read_csv(folder / "blend/monthly.csv", index_col=0).loc[201404:202511, ["QQQ", "SPY"]]
    d = pd.read_parquet(handoff / "data/osap_return_inputs_1999_2025.parquet")
    r = restore(d[d.permno.isin(a.id)]).pivot(index="yyyymm", columns="permno", values="ret")
    weights = pd.Series(dtype=float)
    returns = {}
    for signal, group in a.groupby("t"):
        if len(group) != 5 or group.id.nunique() != 5:
            raise ValueError("five distinct issuers required")
        target = pd.Series(.2, index=group.id.tolist())
        cost = .0025 * target.sub(weights, fill_value=0).abs().sum()
        for month in b.index[b.index > signal][:3]:
            change = r.loc[month, target.index]
            if change.isna().any() or month in returns:
                raise ValueError("invalid month")
            value = target * (1 + change)
            returns[month] = value.sum() - 1 - cost
            cost = 0
            weights = target = value / value.sum()
    b["cap"] = pd.Series(returns)
    if len(b) != 140 or b.isna().any().any():
        raise ValueError("incomplete history")
    return np.log1p(b[["cap", "QQQ", "SPY"]].values)


def check(v):
    for x in (v, v[:70], v[70:]):
        print("cap, QQQ, SPY CAGR (%)", 100 * np.expm1(x.mean(axis=0) * 12))
    for k in (6, 12, 24):
        rng = np.random.default_rng(20270102)
        starts = rng.integers(len(v), size=(10000, 144 // k, 1))
        idx = (starts + np.arange(k)).reshape(10000, -1)[:, :len(v)] % len(v)
        w = np.expm1(v[idx].mean(axis=1) * 12)
        print(k, "months, 95% intervals (pp)", 100 * np.percentile(w[:, :1] - w[:, 1:], [2.5, 97.5], axis=0))


if __name__ == "__main__":
    check(monthly(Path.cwd()))
