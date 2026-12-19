from pathlib import Path
import pandas as pd, numpy as np

ix = pd.read_pickle("raw.pkl").index
days = ix.to_series().groupby(ix.to_period("M")).last()
dt = set(days.dt.strftime("%Y-%m-%d"))
Path("W").mkdir(exist_ok=True)
pack = []
seen = set()
for b in pd.read_csv(
    "kag0",
    compression="zip",
    chunksize=200000,
    usecols=["date", "ticker", "close", "split_ratio", "ex-dividend", "adj_close"],
    na_values=[""],
    keep_default_na=False,
):
    b = b[b.date >= "1993-01-01"]
    pack.append(b[b.date.isin(dt)][["ticker", "date", "close"]])
    for k, g in b.groupby("ticker", sort=False):
        z = Path("W", k + ".bin")
        v = np.zeros((len(g), 5), dtype="float64")
        v[:, 0] = ix.get_indexer(pd.to_datetime(g.date))
        v[:, 1:] = g[["close", "split_ratio", "ex-dividend", "adj_close"]]
        with z.open("ab" if k in seen else "wb") as f:
            f.write(v.tobytes())
        seen.add(k)
d = pd.concat(pack).pivot_table(index="date", columns="ticker", values="close", aggfunc="last")
d.index = pd.to_datetime(d.index)
d.to_pickle("w.pkl")
print(d.shape)
