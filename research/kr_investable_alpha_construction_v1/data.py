"""Monthly decision cross-sections from the Phase B PIT matrix, plus the replay-v16 price panel.

Usage (development caches live outside the repository):
  python data.py <inputs.pkl> <matrix.pkl> <sig4f.parquet> <out.pkl>
"""
from __future__ import annotations

import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pipeline.kr_alpha_atlas_matrix import BarsMarket  # noqa: E402

COLUMNS = ["B01_bookToMarket", "B02_earningsYield", "B03_ocfYield", "A07_momentum12_1", "F01_totalVolatility63", "C01_returnOnAssets",
           "E04_tradabilityGuard20"]
PANEL_END = "2026-09-14"


def monthly(inputs, matrix, sig4f):
    rows = matrix.rows.reset_index(drop=True)
    vals = matrix.values.reset_index(drop=True)[COLUMNS]
    df = pd.concat([rows[["date", "ticker", "industry"]], vals], axis=1)
    df["date"] = pd.to_datetime(df["date"])
    last = df.groupby(df.date.dt.to_period("M")).date.max()
    df = df[df.date.isin(set(last))]
    market = BarsMarket(inputs.bars)
    caps = []
    for d, t in zip(df.date, df.ticker):
        q = market.at(t, d.strftime("%Y-%m-%d"))
        caps.append(q["marketCap"] if q else np.nan)
    df["marketCap"] = caps
    s4 = sig4f.assign(date=pd.to_datetime(sig4f.date))[["date", "ticker", "alphaPct"]]
    df = df.merge(s4, on=["date", "ticker"], how="left")
    df["preferred"] = [inputs.is_preferred(t) for t in df.ticker]
    df["priced"] = [t in inputs.prices and pd.Timestamp(d) in inputs.prices[t].index for d, t in zip(df.date, df.ticker)]
    df["eligible"] = (df.preferred == False) & df.priced & (df.E04_tradabilityGuard20 == 20) & (df.marketCap > 0)  # noqa: E712
    return df


if __name__ == "__main__":
    inp = pickle.loads(Path(sys.argv[1]).read_bytes())
    mat = pickle.loads(Path(sys.argv[2]).read_bytes())
    sig = pd.read_parquet(sys.argv[3])
    df = monthly(inp, mat, sig)
    prices = {t: f for t, f in inp.prices.items()}
    Path(sys.argv[4]).write_bytes(pickle.dumps({"monthly": df, "prices": prices, "calendar": inp.calendar}))
    e = df[df.eligible]
    print(len(df), len(e), e.date.min(), e.date.max())
    print(e.groupby(e.date.dt.year).agg(n=("ticker", "size"), bm=("B01_bookToMarket", "count"), ep=("B02_earningsYield", "count"),
                                        ocf=("B03_ocfYield", "count"), mom=("A07_momentum12_1", "count"), roa=("C01_returnOnAssets", "count"),
                                        f4=("alphaPct", "count")))
