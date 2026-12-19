"""Post-result audits. Only fixed pre-2020 books and pre-2020 overlapping observations."""

import json
from pathlib import Path
import pandas as pd
import numpy as np
from guards import digest, manifest
from history import Book, ETFS, save


def verify_raw(m):
    rows = []
    for x in ETFS + ["DEXKOUS"]:
        if x == "DEXKOUS":
            src = Path("../ix/dex")
            a = pd.Series(json.loads(src.read_text())["daily"], dtype=float)
            a.index = pd.to_datetime(a.index)
            b = m.fx
        else:
            src = Path("../raw", x + ".px")
            c = json.loads(src.read_text())["chart"]["result"][0]
            a = pd.Series(
                c["indicators"]["quote"][0]["close"], index=pd.to_datetime(c["timestamp"], unit="s").normalize()
            )
            b = m.p[x]
        pair = pd.concat([a.loc[:"2019"], b], axis=1).dropna()
        diff = (pair.iloc[:, 0] - pair.iloc[:, 1]).abs()
        rows.append(
            dict(
                series=x,
                file=str(src),
                sha256=digest(src),
                first=pair.index.min(),
                last=pair.index.max(),
                n=len(pair),
                different_over_1e_5=(diff > 1e-5).sum(),
                max_abs=diff.max(),
            )
        )
    save("crosscheck", rows)


def ledger(m, book, t, k, month):
    # Independent value ledger. Hold shares between dates, mark to the total return series.
    fee = 0.0003 if k in ETFS else 0.001
    trades = m.plan(k if k in ETFS else book, k, t)
    calendar = sorted(set(month).union(trades))
    basis = 1 / (1 + fee)
    values = trades[t] * basis
    path = {t: 1.0}
    for i, d in enumerate(calendar[1:]):
        values[: len(m.p.columns)] *= (m.t.loc[d] / m.t.loc[calendar[i]]).values
        capital = values.sum()
        path[d] = capital
        if d in trades:
            target = trades[d] * capital
            cost = fee * np.abs(target - values).sum()
            values = trades[d] * (capital - cost)
    path[calendar[-1]] *= 1 - fee
    return pd.Series(path).reindex(month).pct_change(fill_method=None).iloc[1:]


def main():
    if manifest() != Path("INPUTS-SHA256").read_text():
        raise ValueError("input mismatch")
    m = Book()
    verify_raw(m)
    out = []
    tests = pd.read_csv("result/tests.csv")
    for (book, start), pairs in tests.groupby(["book", "start"]):
        t = pd.Timestamp(start)
        month = sorted({t, *m.me[m.me > t]})
        series = {k: ledger(m, book, t, k, month) for k in set(pairs.left) | set(pairs.right)}
        for row in pairs.itertuples():
            x, y = series[row.left], series[row.right]
            ar = 12 * (x - y).mean()
            geo = 12 * (np.log1p(x) - np.log1p(y)).mean()
            assert abs(geo - row.net_log_pa) < 1e-9
            out.append(
                dict(
                    book=book,
                    start=start,
                    scope=row.scope,
                    left=row.left,
                    right=row.right,
                    arithmetic_pa=ar,
                    compounding_pa=geo - ar,
                    log_pa=geo,
                )
            )
    save("arithmetic", out)


if __name__ == "__main__":
    main()
