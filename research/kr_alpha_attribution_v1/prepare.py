"""Add the columns this study needs to the #405 monthly cross-sections, and extract the issuer-official KODEX 200 series.

  python prepare.py <inputs.pkl> <monthly.pkl> <out.pkl>

* dpProxy: DP_PROXY_REPLAY_MINUS_KRX_PRICE (protocol.ocfpPeers.dpProxy). Daily gap g = (1 + r_replay) / (1 + r_krx_as_traded) - 1 on sessions
  where both closes exist on both days; gaps in (0.0005, 0.15) are summed over the trailing 240 sessions ending on the decision date. Reads no
  later session. Partial distributions in the replay make it a lower bound of what was paid, and a name the vendor never served reads 0.
* dpEvents: number of such gaps in the window (0 = no distribution observed).
* sizeTercile: 1 (small) .. 3 (large) by marketCap rank among the date's eligible names.
* names: Korean names from the pinned identity table.
* kodexOfficial: correctedBenchmarkQuotes from the committed issuer-source reconciliation (gross ETF market-price total return).
"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OFFICIAL = ROOT / "docs/audits/kr-alpha-atlas-phase-c-integrity/benchmark-reconciliation-corrected.json"
LO, HI, WINDOW = 0.0005, 0.15, 240


def gap_series(replay_close, krx_close):
    df = pd.concat([replay_close.rename("r"), krx_close.rename("k")], axis=1).sort_index()
    ok = df.notna().all(axis=1) & (df > 0).all(axis=1)
    both = ok & ok.shift(1, fill_value=False)
    g = (df.r / df.r.shift(1)) / (df.k / df.k.shift(1)) - 1.0
    return g.where(both)


def dp_proxy(monthly, prices, bars):
    out_dp, out_n = {}, {}
    for t in monthly.ticker.unique():
        if t not in prices or t not in bars or getattr(bars[t], "empty", True):
            continue
        g = gap_series(prices[t]["Close"], bars[t].asts["Close"])
        hit = g.where((g > LO) & (g < HI))
        dp = hit.fillna(0.0).rolling(WINDOW, min_periods=WINDOW).sum()
        n = hit.notna().astype(float).rolling(WINDOW, min_periods=WINDOW).sum()
        out_dp[t], out_n[t] = dp, n
    dps, ns = [], []
    for d, t in zip(monthly.date, monthly.ticker):
        s = out_dp.get(t)
        if s is None:
            dps.append(np.nan)
            ns.append(np.nan)
            continue
        s = s[s.index <= d]
        dps.append(float(s.iloc[-1]) if len(s) and np.isfinite(s.iloc[-1]) else np.nan)
        n = out_n[t][out_n[t].index <= d]
        ns.append(float(n.iloc[-1]) if len(n) and np.isfinite(n.iloc[-1]) else np.nan)
    return dps, ns


def main(inp_path, monthly_path, out_path):
    inp = pickle.loads(Path(inp_path).read_bytes())
    data = pickle.loads(Path(monthly_path).read_bytes())
    m = data["monthly"].copy()
    m["dpProxy"], m["dpEvents"] = dp_proxy(m, data["prices"], inp.bars)
    m["sizeTercile"] = np.nan
    e = m.eligible
    m.loc[e, "sizeTercile"] = m[e].groupby("date").marketCap.transform(lambda s: np.ceil(3 * s.rank(method="first") / len(s)))
    q = json.loads(OFFICIAL.read_text())
    official = pd.Series({pd.Timestamp(r["date"]): float(r["Close"]) for r in q["correctedBenchmarkQuotes"]}).sort_index()
    data["monthly"] = m
    data["names"] = dict(inp.names)
    data["kodexOfficial"] = official
    data["kodexOfficialDefinition"] = q["annualComparisons"][0]["definition"]
    data["kodexOfficialDistributions"] = q["distributions"]
    Path(out_path).write_bytes(pickle.dumps(data))
    x = m[m.eligible]
    print(x.groupby(x.date.dt.year).agg(n=("ticker", "size"), dp=("dpProxy", "count"), dp_pos=("dpProxy", lambda s: float((s > 0).mean())),
                                        dp_med=("dpProxy", "median"), ocf=("B03_ocfYield", "count")))
    print("official", official.index.min().date(), official.index.max().date(), len(official))


if __name__ == "__main__":
    main(*sys.argv[1:4])
