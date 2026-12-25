"""Stage 1c: quarter-end price and institutional holding value per CUSIP from decoded 13F rows.

Unit and column order are resolved per filing: of the candidate readings (value in thousands or dollars, value
first or shares first) the one that agrees with the cross-filer consensus on most rows is used, and a filing that
agrees on fewer than half of its checkable rows is discarded. A price is valid only with at least MIN_HOLDERS
institutions and at least MIN_AGREE of them within TOLERANCE of the median (brief section 5).
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(os.environ["SFW_CACHE"])
MIN_HOLDERS, MIN_AGREE, TOLERANCE = 5, 0.60, 0.03
MIN_VALUE = 100_000.0  # dollars: below this the thousand-dollar rounding of the value column dominates


def quarter_rows(quarter_end: pd.Timestamp) -> pd.DataFrame:
    """Original 13F-HR rows of one report quarter filed by the next quarter end; one filing per manager."""
    first, last = quarter_end + pd.Timedelta(days=1), quarter_end + pd.offsets.QuarterEnd(1)
    parts = []
    # filings before 2013 are kept as text and decoded into parsed/; later ones are decoded while streaming
    paths = {p.stem: p for folder in ("feed/holdings", "parsed") for p in (ROOT / folder).glob("*.parquet")}
    for _, path in sorted(paths.items()):
        if first.strftime("%Y%m%d") <= path.stem[:8] <= last.strftime("%Y%m%d"):
            d = pd.read_parquet(path)
            parts.append(d[(d["form"] == "13F-HR")])
    if not parts:
        return pd.DataFrame()
    rows = pd.concat(parts, ignore_index=True)
    period = pd.to_datetime(rows["period"], format="%Y%m%d", errors="coerce")
    rows = rows[(period - quarter_end).abs() <= pd.Timedelta(days=5)]
    sizes = rows.groupby(["cik", "accession"]).size().reset_index(name="k").sort_values(["cik", "k", "accession"])
    keep = set(sizes.groupby("cik").tail(1)["accession"])  # duplicate originals: the fullest table
    return rows[rows["accession"].isin(keep)].reset_index(drop=True)


READINGS = [("a", "b", 1000.0), ("a", "b", 1.0), ("b", "a", 1000.0), ("b", "a", 1.0)]


def resolve(rows: pd.DataFrame, dollars_expected: bool, previous: pd.Series | None = None):
    """Return (rows with `shares`, `price`), consensus price table."""
    rows = rows[(rows["a"] > 0) & (rows["b"] > 0)].copy()
    use = rows["flag"].isin(["", "A"])
    base = rows["a"] / rows["b"] * (1.0 if dollars_expected else 1000.0)
    big = rows["a"] >= (MIN_VALUE if dollars_expected else MIN_VALUE / 1000)
    consensus = base[use & big].groupby(rows.loc[use & big, "cusip"]).median()
    chosen = None
    for _ in range(3):
        ref = rows["cusip"].map(consensus)
        scores = {}
        for i, (v, s, k) in enumerate(READINGS):
            p = rows[v] / rows[s] * k
            checkable = use & (rows[v] * k >= MIN_VALUE) & ref.notna()
            ok = checkable & ((p / ref - 1).abs() <= TOLERANCE)
            g = pd.DataFrame({"acc": rows["accession"], "ok": ok, "n": checkable}).groupby("acc")[["ok", "n"]].sum()
            scores[i] = g["ok"] / g["n"].where(g["n"] >= 3)
        table = pd.DataFrame(scores)
        best = table.max(axis=1)
        chosen = table.fillna(-1).idxmax(axis=1)[best >= 0.5]
        pick = rows["accession"].map(chosen)
        value = np.full(len(rows), np.nan)
        shares = np.full(len(rows), np.nan)
        for i, (v, s, k) in enumerate(READINGS):
            m = (pick == i).to_numpy()
            value[m], shares[m] = (rows[v] * k).to_numpy()[m], rows[s].to_numpy()[m]
        rows["value"], rows["shares"] = value, shares
        rows["price"] = rows["value"] / rows["shares"]
        good = use & (rows["value"] >= MIN_VALUE)
        consensus = rows.loc[good].groupby("cusip")["price"].median()
    good = rows[use & (rows["value"] >= MIN_VALUE)].copy()
    good["mid"] = good["cusip"].map(consensus)
    good["near"] = (good["price"] / good["mid"] - 1).abs() <= TOLERANCE
    table = good.groupby("cusip").agg(price=("mid", "first"), holders=("cik", "nunique"), agree=("near", "mean"),
                                      issuer=("issuer", lambda x: x.value_counts().index[0]))
    held = rows[use & rows["value"].notna()].copy()
    held["mid"] = held["cusip"].map(consensus)
    held = held[(held["price"] / held["mid"] - 1).abs() <= 0.10]
    table["value"] = (held["shares"] * held["mid"]).groupby(held["cusip"]).sum()
    table["adr"] = held.assign(x=held["flag"].eq("A")).groupby("cusip")["x"].mean()
    table["valid"] = (table["holders"] >= MIN_HOLDERS) & (table["agree"] >= MIN_AGREE)
    stats = {"filings": int(rows["accession"].nunique()), "accepted": int(len(chosen)),
             "readings": {str(READINGS[i]): int(n) for i, n in chosen.value_counts().items()}}
    positions = held[["cik", "cusip", "shares"]]
    return table, positions, stats


def build(quarter_end: pd.Timestamp) -> dict:
    out = ROOT / "quarters"
    out.mkdir(exist_ok=True)
    tag = quarter_end.strftime("%Y%m%d")
    rows = quarter_rows(quarter_end)
    if rows.empty:
        return {"quarter": tag, "filings": 0}
    table, positions, stats = resolve(rows, dollars_expected=quarter_end >= pd.Timestamp("2022-12-31"))
    table.reset_index().to_parquet(out / f"price-{tag}.parquet")
    positions.to_parquet(out / f"pos-{tag}.parquet", compression="zstd")
    return {"quarter": tag, **stats, "valid": int(table["valid"].sum())}


if __name__ == "__main__":
    import json
    import sys
    from concurrent.futures import ProcessPoolExecutor

    quarters = [q for q in pd.date_range(sys.argv[1], sys.argv[2], freq="QE")]
    with ProcessPoolExecutor(int(sys.argv[3])) as pool:
        for r in pool.map(build, quarters):
            print(json.dumps(r), flush=True)
