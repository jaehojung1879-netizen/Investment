"""Read-only checks of the frozen SAT-01 results. No strategy fitting or data retrieval."""

from pathlib import Path
import argparse
import hashlib
import numpy as np
import pandas as pd
from merge import D, K, J, csv, validate, check


def compare(left, right, keys, label):
    check(set(keys).issubset(right.columns), f"{label}: missing key columns")
    check(right[keys].ne("").all().all(), f"{label}: empty keys")
    check(not right.duplicated(keys).any(), f"{label}: duplicates")
    paired = left.merge(right, on=keys, how="outer", validate="one_to_one", suffixes=("", "_external"), indicator=True)
    print(label, paired._merge.value_counts().to_dict())
    common = paired[paired._merge == "both"]
    ok = len(left) == len(right) == len(common) and len(common) > 0
    for col in set(left.columns).difference(keys):
        if col not in right:
            print(label, "unverified field", col)
            ok = False
            continue
        mismatches = (common[col] != common[col + "_external"]).sum()
        if mismatches:
            print(label, col, "differences", mismatches)
            ok = False
    return ok


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--evidence", type=Path, default=D.parent / "qqq_satellite_evidence_v1")
    args = p.parse_args()
    for line in (D / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        check(hashlib.sha256((D / name).read_bytes()).hexdigest() == digest, "modified artifact " + name)
    c, s = csv(D / "candidates.csv"), csv(D / "slots.csv")
    validate(c, s)
    check(s.groupby([k for k in J if k != "arm"]).arm.apply(lambda a: set(a) == {"X0", "X1", "X2", "X3"}).all(), "arms")
    check(s.groupby(["arm", "task", "baseline_rule", "origin_date"]).size().eq(5).all(), "slot count")
    check(set(c.columns).isdisjoint(set(csv(D / "returns.csv").columns) - set(K)), "outcome columns")
    print("internal keys", len(c), len(s), s.groupby(["task", "arm"]).size().to_dict())
    b = pd.read_csv(D / "rank_bridge.csv")
    assert len(b[b.group == "PKG14"]) == 14 and len(b[b.group == "other24"]) == 24
    assert b[b.group == "PKG14"].fit344.str.contains("PKG").all()
    assert b[b.group == "PKG14"].top352.str.contains("NVDA").all()
    assert b.date.between("2024-06-14", "2024-08-23").sum() == 11
    assert not b.loc[b.date.between("2024-06-14", "2024-08-23"), "top352"].str.contains("NVDA").any()
    a = pd.read_csv(D / "cohorts.csv").query("months == 12").set_index("decision")
    t = pd.read_csv(D / "tests.csv").set_index("test")
    e = pd.read_csv(D / "effects.csv").set_index("decision")
    assert len(a) == 43 and a.index.equals(e.index)
    for k in e:
        l, r = k.split("-")
        np.testing.assert_allclose(0.2 * (a[l] - a[r]), e[k], atol=1e-10)
        assert np.isclose(e[k].mean(), t.loc[k, "mean"])
    for r in pd.read_csv(D / "states.csv").itertuples():
        z = e.loc[a[r.flag] == r.value, r.test]
        assert len(z) == r.n and np.isclose(z.mean(), r.effect)
    w = pd.read_csv(D / "wealth.csv").set_index(["funding", "rule", "mode", "case"])
    for f in ["lump", "monthly"]:
        for r in "ICP":
            for case in ["base", "no3", "noNV", "noMU", "double", "delay"]:
                v = w.loc[(f, r, "reset", case)]
                q = w.loc[(f, "QQQ", "reset", "double" if case == "double" else "base")]
                assert v.paid_in == q.paid_in and v.start == q.start
                print(f, r, case, round(v.final - q.final))
    modes = {}
    for fn, frame, keys in [("candidates.csv", c, K), ("slots.csv", s, J), ("decisions.csv", s, J)]:
        file = args.evidence / fn
        modes[fn] = compare(frame, csv(file), keys, fn) if file.is_file() and file.stat().st_size else None
    print("external coverage", modes)
    if not all(modes.values()):
        print("No full comparison. No AI effect estimated.")
    else:
        print("Keys and fields match. Review packet masks and release timestamps before merge.py.")


if __name__ == "__main__":
    main()
