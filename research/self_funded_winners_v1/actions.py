"""Stage 1e: splits and CUSIP successions read from how many shares the same institutions hold a quarter later.

A split is accepted only when share counts and price move by the same ratio in opposite directions. A new CUSIP is
tied to an old one only when the old one stops, the new one starts, and institutions move over at one common ratio.
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(os.environ["SFW_CACHE"])
# a new class of the same issuer (first six CUSIP characters equal) needs three managers instead of five
MIN_MANAGERS, SPLIT_SHARE, LINK_SHARE = 5, 0.04, 0.05
FADED = 0.25  # an ended (or not yet started) CUSIP keeps at most this share of its holders


def agrees(ratio: pd.Series, k: pd.Series) -> pd.Series:
    """Price moved against the share count: within [0.4, 2.5] once adjusted, or clearly nearer to 1 than unadjusted."""
    after, raw = np.log(ratio * k), np.log(ratio)
    return (ratio * k).between(0.4, 2.5) | ((after.abs() < raw.abs()) & (ratio * k).between(0.2, 5.0))


def load(quarter: pd.Timestamp):
    tag = quarter.strftime("%Y%m%d")
    folder = ROOT / "quarters"
    price = pd.read_parquet(folder / f"price-{tag}.parquet").set_index("cusip")
    pos = pd.read_parquet(folder / f"pos-{tag}.parquet").groupby(["cusip", "cik"], as_index=False)["shares"].sum()
    return price, pos


def modal(joint: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """Most common exact share ratio per key, its managers, all joint managers and those at 1.0."""
    r = joint["s1"] / joint["s0"]
    joint = joint.assign(k=np.where(r >= 1, r.round(3), 1 / (1 / r).round(3)))
    total = joint.groupby(keys).size().rename("joint")
    counts = joint.groupby([*keys, "k"]).size().rename("n").reset_index()
    same = counts[(counts["k"] - 1).abs() < 0.002].groupby(keys)["n"].sum().rename("same")
    return counts, total, same


def split_table(p0, x0, p1, x1) -> pd.DataFrame:
    joint = x0.merge(x1, on=["cusip", "cik"], suffixes=("0", "1")).rename(columns={"shares0": "s0", "shares1": "s1"})
    counts, total, same = modal(joint, ["cusip"])
    other = counts[(counts["k"] - 1).abs() > 0.02].sort_values(["cusip", "n", "k"])
    top = other.groupby("cusip").tail(1).set_index("cusip").join(total).join(same).fillna({"same": 0})
    top["price0"], top["price1"] = p0["price"], p1["price"]
    top["check"] = top["price1"] * top["k"] / top["price0"]
    ok = (top["n"] >= MIN_MANAGERS) & (top["n"] >= SPLIT_SHARE * top["joint"]) & (top["n"] > 2 * top["same"]) & agrees(top["price1"] / top["price0"], top["k"])
    out = top[ok].reset_index()
    out["issuer"] = out["cusip"].map(p1["issuer"])
    return out[["cusip", "issuer", "k", "n", "joint", "same", "price0", "price1", "check"]]


def link_table(p0, x0, p1, x1, before) -> pd.DataFrame:
    h0, h1 = x0.groupby("cusip").size(), x1.groupby("cusip").size()
    ended = h0[(h0 >= MIN_MANAGERS) & (h1.reindex(h0.index).fillna(0) <= FADED * h0)]
    unseen = np.minimum(h0.reindex(h1.index).fillna(0), before.reindex(h1.index).fillna(0))  # some filers switch a quarter early
    started = h1[(h1 >= MIN_MANAGERS) & (unseen <= FADED * h1)]
    old = x0[x0["cusip"].isin(ended.index) & x0["cusip"].isin(p0.index[p0["valid"]])]
    new = x1[x1["cusip"].isin(started.index) & x1["cusip"].isin(p1.index[p1["valid"]])]
    joint = old.merge(new, on="cik", suffixes=("0", "1"))
    if joint.empty:
        return pd.DataFrame()
    joint = joint.rename(columns={"shares0": "s0", "shares1": "s1", "cusip0": "old", "cusip1": "cusip"})
    joint = joint[joint["old"] != joint["cusip"]]
    both = old[old["cik"].isin(x1["cik"])].groupby("cusip").size()
    counts, _, _ = modal(joint, ["old", "cusip"])
    counts["same_issuer"] = counts["old"].str[:6] == counts["cusip"].str[:6]
    top = counts[(counts["n"] >= MIN_MANAGERS) | (counts["same_issuer"] & (counts["n"] >= 3))].sort_values(["old", "n"]).groupby("old").tail(1).copy()
    top["joint"] = top["old"].map(both)
    top["price0"], top["price1"] = top["old"].map(p0["price"]), top["cusip"].map(p1["price"])
    top["check"] = top["price1"] * top["k"] / top["price0"]
    top["issuer0"], top["issuer"] = top["old"].map(p0["issuer"]), top["cusip"].map(p1["issuer"])
    return top[(top["n"] >= LINK_SHARE * top["joint"]) & agrees(top["price1"] / top["price0"], top["k"])]


def pair(q0: pd.Timestamp):
    q1 = q0 + pd.offsets.QuarterEnd(1)
    p0, x0 = load(q0)
    p1, x1 = load(q1)
    out = []
    earlier = q0 - pd.offsets.QuarterEnd(1)
    try:
        before = load(earlier)[1].groupby("cusip").size()
    except FileNotFoundError:
        before = x0.groupby("cusip").size()
    for kind, table in (("SPLIT", split_table(p0, x0, p1, x1)), ("LINK", link_table(p0, x0, p1, x1, before))):
        if len(table):
            out.append(table.assign(kind=kind, q0=q0, q1=q1))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


if __name__ == "__main__":
    have = sorted(pd.Timestamp(p.stem[6:]) for p in (ROOT / "quarters").glob("price-*.parquet"))
    starts = [q for q in have if q + pd.offsets.QuarterEnd(1) in have]
    with ProcessPoolExecutor(int(sys.argv[1])) as pool:
        table = pd.concat(pool.map(pair, starts), ignore_index=True)
    table.to_parquet(ROOT / "actions.parquet")
    print(table.groupby([table["q1"].dt.year, "kind"]).size().unstack().to_string())
