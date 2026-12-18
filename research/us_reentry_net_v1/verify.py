"""Read-only verification of local output against the research snapshot."""

from pathlib import Path
import pandas as pd
import numpy as np
from inputs import OUT, legacy


def verify():
    ref = Path(__file__).parent / "results"
    different = []
    for f in sorted(ref.glob("*.csv")):
        if f.read_bytes() != (OUT / f.name).read_bytes():
            different.append(f.name)
    print("Input hashes match:", "sources.csv" not in different)
    print("Different tables:", [k for k in different if k != "sources.csv"])
    books = pd.read_csv(OUT / "books.csv")
    assert len(books) == 180 and not books.duplicated(["asset", "rule", "scenario"]).any()
    q = pd.read_csv(OUT / "windows.csv")
    assert (q.entry > q.day).all() and (q.exit > q.entry).all() and len(q) == 556
    x = pd.read_csv(OUT / "rebound.csv")
    m = legacy()[0]["metrics"]
    count = 0
    for a in x[(x.asset == "SPY") & x.rule.isin(["base", "fast"])].itertuples():
        policy = "C1_BASE" if a.rule == "base" else "C1_FAST_REENTRY"
        e = next(b for b in m[policy]["episodes"] if b["troughDate"] == a.trough)
        assert a.full == e["sessionsUntilFullExposure"]
        assert abs(a.miss63 - e["reboundMissedH63"]) < 1e-7
        count += 1
    assert count == 10
    print("PASS 5 shared troughs x 2 policies vs saved first-full and missed returns")
    for sym in ["SPY", "QQQ", "SPMO"]:
        h = pd.read_csv(OUT / (sym + "_hold_net.csv.gz")).nav
        for mode in ["now", "wait"]:
            b = pd.read_csv(OUT / (sym + "_" + mode + "_net.csv.gz"))
            assert np.isclose((b.trade / h).sum() * h.iloc[-1], b.nav.iloc[-1], rtol=1e-9)
    if different:
        raise SystemExit("Inspect differences. Do not replace the archived snapshot.")
    print("PASS archived tables and independent accumulation check")


if __name__ == "__main__":
    verify()
