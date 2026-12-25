"""Writes the committed extract: inputs for `study.py`, the correction list, the cohort list and the source hashes."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pandas as pd

from panel import FIRST, QQQ, SPY

ROOT = Path(os.environ["SFW_CACHE"])
HERE = Path(__file__).resolve().parent
OUT = HERE / "results"


def inputs() -> None:
    folder = OUT / "inputs"
    (folder / "aux").mkdir(parents=True, exist_ok=True)
    sec = pd.read_parquet(ROOT / "securities.parquet")
    actions = pd.read_parquet(ROOT / "actions.parquet")
    linked = actions[actions["kind"] == "LINK"]
    keep = {*sec["cusip"], SPY, *QQQ}
    while True:  # follow every security to whatever its shares became
        more = set(linked.loc[linked["old"].isin(keep), "cusip"]) - keep
        if not more:
            break
        keep |= more
    parts = []
    for path in sorted((ROOT / "quarters").glob("price-*.parquet")):
        if path.stem[6:] < FIRST:
            continue
        p = pd.read_parquet(path, columns=["cusip", "price", "issuer", "value", "valid", "holders"])
        p = p[p["valid"] & p["cusip"].isin(keep)].drop(columns="valid")
        parts.append(p.assign(quarter=pd.Timestamp(path.stem[6:]), issuer=p["issuer"].str.split().str.join(" ")))
    prices = pd.concat(parts, ignore_index=True)
    prices.to_parquet(folder / "prices.parquet", compression="zstd", compression_level=19)
    used = actions[actions["cusip"].isin(keep) | actions["old"].isin(keep)]
    used.to_parquet(folder / "actions.parquet", compression="zstd")
    sec.to_parquet(folder / "securities.parquet", compression="zstd")
    pd.read_parquet(ROOT / "terminations.parquet").to_parquet(folder / "terminations.parquet", compression="zstd")
    pd.read_parquet(ROOT / "members.parquet").to_parquet(folder / "members.parquet", compression="zstd")
    for name in ("ssga_spy.csv", "yahoo_QQQ.json"):
        shutil.copy(ROOT / "aux" / name, folder / "aux" / name)
    print("prices", len(prices), {p.name: p.stat().st_size for p in folder.glob("*.parquet")})


def corrections() -> None:
    a = pd.read_parquet(ROOT / "actions.parquet")
    keep = set(pd.read_parquet(ROOT / "securities.parquet")["cusip"])
    a = a[a["cusip"].isin(keep) | a["old"].isin(keep)].copy()
    a["evidence"] = [f"{n} of {j} managers at exactly {k:g}; adjusted price ratio {c:.2f}" for n, j, k, c in zip(a["n"], a["joint"].fillna(0).astype(int), a["k"], a["check"])]
    a = a.rename(columns={"q0": "quarterBefore", "q1": "quarter", "old": "oldCusip", "k": "newSharesPerOld", "price0": "priceBefore", "price1": "priceAfter"})
    cols = ["kind", "quarterBefore", "quarter", "oldCusip", "cusip", "issuer", "newSharesPerOld", "priceBefore", "priceAfter", "evidence"]
    a["issuer"] = a["issuer"].str.split().str.join(" ")
    a[cols].sort_values(["quarter", "kind", "cusip"]).round(6).to_csv(OUT / "corrections.csv", index=False)


def cohorts() -> None:
    m = pd.read_parquet(ROOT / "members.parquet")
    m["name"] = m["name"].str.split().str.join(" ")
    cols = {"formation": "quarter", "cusip": "cusip", "name": "name", "sic": "sicCurrent", "momentum": "momentum", "xfin": "financingRate", "broad": "broadFinancingRate",
            "accel": "revenueAcceleration", "group": "group", "accession": "accession", "filed": "filed", "source": "source"}
    m[list(cols)].rename(columns=cols).round(6).to_csv(OUT / "cohort_members.csv", index=False)


def hashes() -> None:
    rows = []
    for p in sorted((ROOT / "feed" / "done").glob("*.json")):
        d = json.loads(p.read_text())
        rows.append((d["source"], d["sha256"]))
    pd.DataFrame(rows, columns=["file", "sha256"]).to_csv(OUT / "source_files.csv", index=False)
    print(len(rows), "source files")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    inputs()
    corrections()
    cohorts()
    hashes()
