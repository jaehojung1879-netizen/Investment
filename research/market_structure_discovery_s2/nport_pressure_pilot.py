"""Measurability pilot: fund-level outflow, prior holdings, holder overlap and actual selling.

Outcome-free. Reads GCAP N-PORT quarterly parquet files (Cavani-Maggiori-Schreger 2025, built
from SEC Form N-PORT public flat files; academic use, raw files stay OUTSIDE git, as in #347).
No stock price after a report date, no return and no NAV performance is read or computed.

What is measured (per consecutive pair of quarterly reports of the same fund series):
  publicLagDays        filing_date - report_date (when the holdings became public)
  scaledTrade          median over continuing equity positions of balance_t / balance_{t-1} - 1.
                       A RETURN-FREE proxy of the fund's net flow (a fund meeting redemptions
                       sells its positions roughly pro rata; Coval-Stafford "scaled trades").
                       GCAP carries no N-PORT flow fields; the official SEC data set does
                       (FUND_REPORTED_INFO SALES/REINVESTMENT/REDEMPTION_FLOW_MON1-3).
  distressed fund      scaledTrade <= -5% (pre-specified, not tuned).
Per stock (CUSIP) and quarter pair:
  holders, holderHHI   number of reporting funds and concentration of their share holdings at t-1
  expectedForcedSale   sum over distressed funds of -scaledTrade_f * shares_{f,i,t-1}  (an ESTIMATE
                       built from the fund's own pro-rata behaviour and its PRIOR holdings)
  actualDistressedSale sum over distressed funds of max(0, shares_{t-1} - shares_t)  (the realised
                       sale, observable only after the t report is public)
  distressedShare      share of all fund-reported shares at t-1 held by distressed funds
NOTE expectedForcedSale and actualDistressedSale above use the SAME balance changes, so their
correlation is mechanical (contemporaneous, ex post). The EX-ANTE test is in exante(): the fund's
scaledTrade from the PREVIOUS quarter pair (public at the previous filing) times its holdings at
the start of the next quarter predicts the next quarter's realised sales.
Splits: a CUSIP whose median holder balance ratio is >= 1.4 or <= 0.7 is flagged SPLIT_SUSPECT
and excluded (a split moves every holder's balance by the same factor).
Usage: python nport_pressure_pilot.py <gcap_dir> <q_prev> <q_next> [<q_next2> ...]
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

HERE = os.path.dirname(os.path.abspath(__file__))
COLS = ["accession_number", "series_id", "filing_date", "report_date", "net_assets", "issuer_cusip",
        "balance", "unit", "currency_value", "asset_cat", "payoff_profile", "currency_code"]
DISTRESS = -0.05


def load(path: str) -> pd.DataFrame:
    t = pq.read_table(path, columns=COLS).to_pandas()
    t["filing_date"] = pd.to_datetime(t["filing_date"], errors="coerce")
    t["report_date"] = pd.to_datetime(t["report_date"], errors="coerce")
    for c in ("net_assets", "balance", "currency_value"):
        t[c] = pd.to_numeric(t[c], errors="coerce")
    return t


def latest_report_per_series(t: pd.DataFrame) -> pd.DataFrame:
    """One report per series in the file: the latest report_date, then the latest filing (amendment)."""
    acc = (t[["accession_number", "series_id", "filing_date", "report_date", "net_assets"]]
           .drop_duplicates("accession_number").dropna(subset=["series_id", "report_date"]))
    acc = acc.sort_values(["series_id", "report_date", "filing_date"])
    return acc.groupby("series_id").tail(1)


def equity_positions(t: pd.DataFrame, accs: pd.Series) -> pd.DataFrame:
    h = t[t["accession_number"].isin(accs) & (t["asset_cat"] == "EC") & (t["payoff_profile"] == "Long")
          & (t["unit"] == "NS") & (t["currency_code"] == "USD") & (t["balance"] > 0)]
    h = h.dropna(subset=["issuer_cusip"])
    h = h[h["issuer_cusip"].str.len() == 9]
    return h.groupby(["series_id", "issuer_cusip"], as_index=False).agg(
        balance=("balance", "sum"), value=("currency_value", "sum"))


def pair(prev: pd.DataFrame, nxt: pd.DataFrame, qa: str, qb: str) -> tuple[dict, pd.DataFrame]:
    ra, rb = latest_report_per_series(prev), latest_report_per_series(nxt)
    m = ra.merge(rb, on="series_id", suffixes=("_a", "_b"))
    gap = (m["report_date_b"] - m["report_date_a"]).dt.days
    m = m[(gap >= 75) & (gap <= 110)]
    ha = equity_positions(prev, m["accession_number_a"])
    hb = equity_positions(nxt, m["accession_number_b"])
    eq_funds = ha.groupby("series_id")["value"].sum()
    na = m.set_index("series_id")["net_assets_a"]
    share = (eq_funds / na.reindex(eq_funds.index)).dropna()
    equity_series = share[(share >= 0.8) & (share <= 1.05)].index
    ha, hb = ha[ha.series_id.isin(equity_series)], hb[hb.series_id.isin(equity_series)]
    j = ha.merge(hb, on=["series_id", "issuer_cusip"], how="left", suffixes=("_a", "_b"))
    j["balance_b"] = j["balance_b"].fillna(0.0)
    j["ratio"] = j["balance_b"] / j["balance_a"]
    split = j[j["balance_b"] > 0].groupby("issuer_cusip")["ratio"].median()
    split_suspect = set(split[(split >= 1.4) | (split <= 0.7)].index)
    j = j[~j.issuer_cusip.isin(split_suspect)]
    cont = j[j["balance_b"] > 0]
    scaled = cont.groupby("series_id")["ratio"].median() - 1.0
    distressed = set(scaled[scaled <= DISTRESS].index)
    j["distressed"] = j.series_id.isin(distressed)
    j["scaled"] = j.series_id.map(scaled)
    j["sold"] = (j["balance_a"] - j["balance_b"]).clip(lower=0)
    g = j.groupby("issuer_cusip")
    tot = g["balance_a"].sum()
    stock = pd.DataFrame({
        "holders": g["series_id"].nunique(),
        "holderHHI": g["balance_a"].apply(lambda s: float(((s / s.sum()) ** 2).sum())),
        "distressedShare": j[j.distressed].groupby("issuer_cusip")["balance_a"].sum().reindex(tot.index).fillna(0) / tot,
        "expectedForcedSale": (j[j.distressed].assign(e=lambda x: -x["scaled"] * x["balance_a"])
                               .groupby("issuer_cusip")["e"].sum().reindex(tot.index).fillna(0)),
        "actualDistressedSale": j[j.distressed].groupby("issuer_cusip")["sold"].sum().reindex(tot.index).fillna(0),
        "fundSharesPrev": tot,
    })
    hit = stock[stock.expectedForcedSale > 0]
    corr = float(np.corrcoef(np.log1p(hit.expectedForcedSale), np.log1p(hit.actualDistressedSale))[0, 1]) if len(hit) > 2 else None
    lag_b = (rb["filing_date"] - rb["report_date"]).dt.days.dropna()
    summary = {
        "pair": f"{qa}->{qb}",
        "seriesMatched": int(len(m)), "equitySeries": int(len(equity_series)),
        "distressedSeries": int(len(distressed)),
        "distressedSharePct": round(100 * len(distressed) / max(1, len(scaled)), 2),
        "scaledTradeQuantiles": {k: round(float(scaled.quantile(p)), 4) for k, p in
                                 (("p05", .05), ("p25", .25), ("p50", .5), ("p75", .75), ("p95", .95))},
        "stocks": int(len(stock)), "splitSuspectCusipsExcluded": len(split_suspect),
        "stocksWithDistressedHolder": int((stock.distressedShare > 0).sum()),
        "stocksDistressedShareOver10pct": int((stock.distressedShare > 0.10).sum()),
        "holdersMedian": float(stock.holders.median()),
        "holderHHIMedian": round(float(stock.holderHHI.median()), 4),
        "expectedVsActualLogCorr": round(corr, 3) if corr is not None else None,
        "actualOverExpectedMedian": round(float((hit.actualDistressedSale / hit.expectedForcedSale).median()), 3)
        if len(hit) else None,
        "publicLagDaysOfLaterReport": {k: float(lag_b.quantile(p)) for k, p in (("p10", .1), ("p50", .5), ("p90", .9))},
    }
    summary["_scaled"] = scaled
    summary["_holdings"] = j[["series_id", "issuer_cusip", "balance_a", "sold"]]
    return summary, stock


def exante(prev_pair: dict, next_pair: dict) -> dict:
    """Prior-quarter fund outflow (public before the next quarter starts) -> next-quarter sales."""
    s0, s1 = prev_pair["_scaled"], next_pair["_scaled"]
    both = pd.concat([s0.rename("prev"), s1.rename("next")], axis=1).dropna()
    d0, d1 = both["prev"] <= DISTRESS, both["next"] <= DISTRESS
    h = next_pair["_holdings"].copy()
    h["prev_scaled"] = h.series_id.map(s0)
    h = h.dropna(subset=["prev_scaled"])
    h["exp"] = (-h["prev_scaled"]).clip(lower=0) * h["balance_a"]
    g = h.groupby("issuer_cusip")[["exp", "sold", "balance_a"]].sum()
    g = g[g["balance_a"] > 0]
    x, y = g["exp"] / g["balance_a"], g["sold"] / g["balance_a"]
    rank_corr = float(pd.Series(x).rank().corr(pd.Series(y).rank()))
    top = x >= x.quantile(0.9)
    return {"fundsInBoth": int(len(both)),
            "pDistressedNextGivenDistressedPrev": round(float(d1[d0].mean()), 3) if d0.any() else None,
            "pDistressedNextGivenNotPrev": round(float(d1[~d0].mean()), 3),
            "fundScaledTradeRankCorrPrevNext": round(float(both["prev"].rank().corr(both["next"].rank())), 3),
            "stocks": int(len(g)),
            "stockExanteVsRealisedSellFractionRankCorr": round(rank_corr, 3),
            "realisedSellFractionTopDecileExante": round(float(y[top].median()), 4),
            "realisedSellFractionOtherStocks": round(float(y[~top].median()), 4)}


def main() -> None:
    d, qs = sys.argv[1], sys.argv[2:]
    frames = {q: load(os.path.join(d, f"{q}.parquet")) for q in qs}
    inputs = {q: hashlib.sha256(open(os.path.join(d, f"{q}.parquet"), "rb").read()).hexdigest() for q in qs}
    out = {"source": "GCAP N-PORT release (nport.zip, 7,402,820,315 bytes, Drive 1dGUfDF...), read by HTTP range",
           "outcomeFree": True, "distressThreshold": DISTRESS, "inputParquetSha256": inputs,
           "rawDataInGit": False, "pairs": []}
    pairs = []
    for qa, qb in zip(qs, qs[1:]):
        s, _ = pair(frames[qa], frames[qb], qa, qb)
        pairs.append(s)
        clean = {k: v for k, v in s.items() if not k.startswith("_")}
        out["pairs"].append(clean)
        print(json.dumps(clean))
    out["exante"] = []
    for a, b in zip(pairs, pairs[1:]):
        e = {"prev": a["pair"], "next": b["pair"], **exante(a, b)}
        out["exante"].append(e)
        print(json.dumps(e))
    lag = {}
    for q, t in frames.items():
        r = latest_report_per_series(t)
        x = (r["filing_date"] - r["report_date"]).dt.days.dropna()
        lag[q] = {"reports": int(len(r)), "p10": float(x.quantile(.1)), "p50": float(x.quantile(.5)),
                  "p90": float(x.quantile(.9)), "max": float(x.max())}
    out["publicLagByFile"] = lag
    json.dump(out, open(os.path.join(HERE, "results", "nport-pressure-pilot.json"), "w"), indent=1)
    print(json.dumps(lag))


if __name__ == "__main__":
    main()
