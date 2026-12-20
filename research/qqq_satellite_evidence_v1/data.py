"""SAT-01 inputs: sealed prices, #352 PIT cap ranks, Finnhub PIT filings.

Nothing in this module reads a return after a decision date. It builds the
panels the decision layer needs (prices up to each decision close, ranks,
filing features) and caches them; outcome arithmetic lives in ``outcomes.py``.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import accounting_quality as AQ
from pipeline import finnhub_derive as FD
from pipeline.us_dual_benchmark_data import (BASIS_RAW, SealedReader,
                                             apply_distributions, event_frame)

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
UNIVERSE_VERSION = "SAT01-claude-pilot-352proxy-v1"
SUPPORT_COMMIT = "e950496e"          # #352 candidate-support.csv.gz
SUPPORT_PATH = "research/kr_us_replica_filter_v1/results/US/candidate-support.csv.gz"
FUNDAMENTALS_REF = "origin/signal-history"
FUNDAMENTALS_DIR = "ledger/fundamentals/us/"
TOP_N = 50
BENCH = ("QQQ", "SPY")
# Windows where #344 and #352 cap ranks disagree (brief B). Rows are flagged, never dropped.
DISCREPANCY_WINDOWS = (("2023-05-05", "2023-08-04", "MATERIALS_NAME_IN_TOP_SLOT"),
                       ("2024-06-14", "2024-08-23", "NVDA_MISSING_FROM_RANK"))


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def git_blob(ref: str, path: str) -> bytes:
    return subprocess.check_output(["git", "show", f"{ref}:{path}"], cwd=ROOT)


# --------------------------------------------------------------------------- #
# Ranks
# --------------------------------------------------------------------------- #
def load_support() -> tuple[pd.DataFrame, str]:
    raw = git_blob(SUPPORT_COMMIT, SUPPORT_PATH)
    frame = pd.read_csv(pd.io.common.BytesIO(raw), compression="gzip")
    return frame, sha256_bytes(raw)


def weekly_ranks(support: pd.DataFrame) -> pd.DataFrame:
    """Rank every capped member on every weekly date (1 = largest proxy cap)."""
    s = support[support["proxyWeight"].notna() & (support["proxyWeight"] > 0)].copy()
    s = s.sort_values(["date", "proxyWeight", "priceTicker"], ascending=[True, False, True])
    s["cap_rank"] = s.groupby("date").cumcount() + 1
    return s[["date", "priceTicker", "member", "industry", "proxyWeight", "cap_rank"]]


def quarter_ends(sessions: pd.DatetimeIndex, start: str, end: str) -> list[pd.Timestamp]:
    out = []
    for (y, m), grp in pd.Series(sessions, index=sessions).groupby([sessions.year, sessions.month]):
        if m in (3, 6, 9, 12):
            out.append(grp.max())
    return [d for d in out if pd.Timestamp(start) <= d <= pd.Timestamp(end)]


def snapshot_for(weekly_dates: list[str], when: pd.Timestamp) -> str | None:
    eligible = [d for d in weekly_dates if pd.Timestamp(d) <= when]
    return eligible[-1] if eligible else None


# --------------------------------------------------------------------------- #
# Prices
# --------------------------------------------------------------------------- #
def extract_prices(tickers: set[str], cache: Path) -> dict:
    """Close and events for ``tickers`` from the sealed replay-v16 manifest."""
    if cache.exists():
        return json.loads(gzip.decompress(cache.read_bytes()))
    reader = SealedReader(ROOT)
    manifest = reader.manifest()
    comps = manifest["components"]
    closes: dict[str, dict[str, float]] = {t: {} for t in tickers}
    events: dict[str, list[dict]] = {t: [] for t in tickers}
    used = []
    for name in sorted(comps):
        is_price = name.startswith("price/") and name[6:8] in ("19", "20")
        is_bench = name.startswith("benchmark/") and name[10:12] in ("19", "20")
        is_event = name.startswith("corporate-events/") and name[17:19] in ("19", "20")
        if not (is_price or is_bench or is_event):
            continue
        for ref in comps[name]:
            rows = [r for r in reader.component(ref) if r.get("ticker") in tickers]
            if not rows:
                continue
            used.append([name, ref, len(rows)])
            for row in rows:
                t = row["ticker"]
                if is_event:
                    events[t].append({k: row.get(k) for k in ("date", "dividend", "split")})
                elif is_bench and t != "SPY":
                    continue
                elif row.get("Close") is not None:
                    if row["date"] in closes[t]:
                        raise ValueError(f"DUPLICATE_SESSION {t} {row['date']}")
                    closes[t][row["date"]] = float(row["Close"])
    fx = {}
    for ref in comps["fx/observations"]:
        for row in reader.component(ref):
            fx[row["date"]] = row["value"]
    out = {"closes": closes, "events": events, "fx": fx, "componentsUsed": used,
           "manifest": {"sha256": manifest["sha256"], "through": manifest["through"],
                        "replayVersion": manifest["replayVersion"]}}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(gzip.compress(json.dumps(out, sort_keys=True).encode(), mtime=0))
    return out


# Input repairs inherited from earlier studies, applied to every arm alike.
# #351 (US-INVENTORY-ko.md): the vendor index omits QQQ's 2020-09-21 $0.38824 distribution.
EVENT_REPAIRS = {"QQQ": [{"date": "2020-09-21", "dividend": 0.38824, "split": 1.0}]}


def raw_close(tr: pd.Series, ev: pd.DataFrame) -> tuple[pd.Series, np.ndarray]:
    """As-traded close behind the stored forward total-return index, and each
    session's distribution factor 1 / (1 - dividend / previous raw close).

    The sealed ``price/`` Close IS the forward-anchored total-return index
    (``price_adjustment.to_total_return``): it equals the as-traded close at
    the first session and compounds splits and distributions forward.
    """
    values = tr.to_numpy(float)
    div = ev["dividend"].reindex(tr.index).fillna(0.0).to_numpy(float)
    split = ev["split"].reindex(tr.index).fillna(1.0).to_numpy(float)
    raw = np.empty_like(values)
    fac = np.ones_like(values)
    level = 1.0                       # split ratio x distribution factor, cumulative
    raw[0] = values[0]
    for i in range(1, len(values)):
        if split[i] > 0 and split[i] != 1.0:
            level *= split[i]
        if div[i] > 0:
            prev = raw[i - 1] / (split[i] if split[i] > 0 else 1.0)
            fac[i] = 1.0 / (1.0 - div[i] / prev)
            level *= fac[i]
        raw[i] = values[i] / level
    return pd.Series(raw, index=tr.index), fac


def total_return_panel(prices: dict, withholding: float = 0.0, repairs: bool = True) -> pd.DataFrame:
    """Sealed total-return index per ticker (used as stored).

    ``withholding`` re-scales each distribution to (1 - withholding) of its
    amount; ``repairs`` adds the inherited missing distributions above.
    """
    series = {}
    for t, bars in prices["closes"].items():
        if not bars:
            continue
        tr = pd.Series(bars, dtype=float)
        tr.index = pd.to_datetime(tr.index)
        tr = tr.sort_index()
        ev = event_frame(tr.index, prices["events"].get(t, []))
        raw, fac = raw_close(tr, ev)
        adj = np.ones(len(tr))
        if repairs and t in EVENT_REPAIRS:
            for e in EVENT_REPAIRS[t]:
                pos = tr.index.searchsorted(pd.Timestamp(e["date"]))
                if fac[pos] == 1.0:          # the vendor index really lacks it
                    f = 1.0 / (1.0 - e["dividend"] / raw.iloc[pos - 1])
                    adj[pos] *= f
                    fac[pos] = f
        if withholding:
            div_ex = fac > 1.0
            keep = 1.0 / (1.0 - (1.0 - withholding) * (1.0 - 1.0 / fac[div_ex]))
            adj[div_ex] *= keep / fac[div_ex]
        series[t] = tr * np.cumprod(adj)
    return pd.DataFrame(series).sort_index()


def decision_panel_v1(prices: dict) -> pd.DataFrame:
    """The input the LOCKED decision layer used (kept to reproduce it byte for byte).

    DEFECT, found after the decisions were fixed: it applies distributions to the
    sealed index, which already carries them, so dividends are counted twice. It
    feeds only 12-1 momentum, the 12-month price change in F7 and the price-exists
    check. Scoring never uses it; ``run.decision_input_diff`` counts what it changed.
    """
    series = {}
    for t, bars in prices["closes"].items():
        if not bars:
            continue
        close = pd.Series(bars, dtype=float)
        close.index = pd.to_datetime(close.index)
        close = close.sort_index()
        ev = event_frame(close.index, prices["events"].get(t, []))
        series[t] = apply_distributions(close, ev, basis=BASIS_RAW)
    return pd.DataFrame(series).sort_index()


# --------------------------------------------------------------------------- #
# Filings
# --------------------------------------------------------------------------- #
INVENTORY = ("InventoryNet", "InventoryFinishedGoodsNetOfReserves", "InventoryGross")
RECEIVABLES = ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent",
               "AccountsNotesAndLoansReceivableNetCurrent")
GOODWILL = ("Goodwill",)
GROSS_PROFIT_FLOW = ("ic", ("GrossProfit",))
COST_OF_REVENUE = ("ic", ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold",
                          "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization"))


def load_filings(tickers: set[str]) -> tuple[dict[str, list[dict]], dict]:
    by_ticker: dict[str, list[dict]] = {t: [] for t in tickers}
    hashes = {}
    names = subprocess.check_output(["git", "ls-tree", "--name-only", FUNDAMENTALS_REF,
                                     FUNDAMENTALS_DIR], cwd=ROOT).decode().split()
    for name in sorted(n for n in names if n.endswith(".jsonl.gz") and "finnhub-" in n):
        raw = git_blob(FUNDAMENTALS_REF, name)
        hashes[name] = sha256_bytes(raw)
        for line in gzip.decompress(raw).splitlines():
            rec = json.loads(line)
            if rec.get("ticker") in tickers:
                by_ticker[rec["ticker"]].append(rec)
    return by_ticker, hashes


def _ttm_extra(by_key, year, stage, key, chain):
    """TTM for a flow the shared derive module does not name (gross profit, COGS)."""
    saved = FD.FLOWS.get(key)
    FD.FLOWS[key] = chain
    try:
        return FD.trailing_twelve_months(by_key, year, stage, key)[0]
    finally:
        if saved is None:
            del FD.FLOWS[key]
        else:
            FD.FLOWS[key] = saved


def _growth(cur, prior):
    if cur is None or prior is None or prior <= 0:
        return None
    return cur / prior - 1.0


def filing_features(records: list[dict]) -> list[dict]:
    """One feature row per filing, keyed by its own availableFrom.

    Reuses ``finnhub_derive`` (TTM rollforward, margins, ROE, leverage) and
    ``accounting_quality`` (cash conversion, asset/debt/share growth) and adds
    only the balance-sheet growth items the brief names: inventory,
    receivables, goodwill, and TTM gross profit.
    """
    if not records:
        return []
    by_key = FD.index_filings(records)
    base = {r["reportPeriod"]: r for r in FD.build_for_ticker(records)}
    quality = {(r["reportDate"], r["availableFrom"]): r for r in AQ.build_us_for_ticker(records)}
    rows = []
    for (year, stage), filing in sorted(by_key.items(), key=lambda kv: (kv[0][0], FD.STAGE_ORDER[kv[0][1]])):
        period = f"{year}-{stage}"
        resolved = FD.FF.resolve_units(filing)
        prior = by_key.get((year - 1, stage))
        prior_resolved = FD.FF.resolve_units(prior) if prior is not None else None

        def bs(rec, res, chain):
            return FD.amount(rec, "bs", chain, res) if rec is not None else None

        revenue, _ = FD.trailing_twelve_months(by_key, year, stage, "revenue")
        prior_revenue, _ = FD.trailing_twelve_months(by_key, year - 1, stage, "revenue")
        ni, _ = FD.trailing_twelve_months(by_key, year, stage, "netIncome")
        ocf, _ = FD.trailing_twelve_months(by_key, year, stage, "operatingCashFlow")
        capex, _ = FD.trailing_twelve_months(by_key, year, stage, "capex")
        gp = _ttm_extra(by_key, year, stage, "_grossProfit", GROSS_PROFIT_FLOW)
        if gp is None and revenue is not None:
            cogs = _ttm_extra(by_key, year, stage, "_costOfRevenue", COST_OF_REVENUE)
            gp = revenue - cogs if cogs is not None else None
        assets = bs(filing, resolved, FD.ASSETS)
        prior_assets = bs(prior, prior_resolved, FD.ASSETS)
        inv, prior_inv = bs(filing, resolved, INVENTORY), bs(prior, prior_resolved, INVENTORY)
        rec_, prior_rec = bs(filing, resolved, RECEIVABLES), bs(prior, prior_resolved, RECEIVABLES)
        gw, prior_gw = bs(filing, resolved, GOODWILL), bs(prior, prior_resolved, GOODWILL)
        b = base.get(period, {}).get("fields", {})
        q = quality.get((filing["periodEnd"], filing["availableFrom"]), {}).get("fields", {})
        fcf = ocf - abs(capex) if ocf is not None and capex is not None else None
        rows.append({
            "ticker": filing["ticker"], "cik": str(filing.get("cik") or "").zfill(10),
            "accession": filing.get("accession"), "form": filing.get("form"),
            "period": period, "periodEnd": filing["periodEnd"],
            "availableFrom": filing["availableFrom"], "acceptedDate": filing.get("acceptedDate"),
            "revenueTtm": revenue, "revenueGrowth": _growth(revenue, prior_revenue),
            "netIncomeTtm": ni, "ocfTtm": ocf, "fcfTtm": fcf,
            "grossProfitToAssets": gp / assets if gp is not None and assets else None,
            "accrualsToAssets": (ni - ocf) / assets if ni is not None and ocf is not None and assets else None,
            "assetGrowth": _growth(assets, prior_assets),
            "inventoryGrowth": _growth(inv, prior_inv),
            "receivablesGrowth": _growth(rec_, prior_rec),
            "goodwillGrowth": _growth(gw, prior_gw),
            "goodwillToAssetsChange": (gw / assets - prior_gw / prior_assets
                                       if None not in (gw, assets, prior_gw, prior_assets)
                                       and assets and prior_assets else None),
            "shareCountChange": (q.get("shareCountChangePct") / 100.0
                                 if q.get("shareCountChangePct") is not None else None),
            "operatingMargin": b.get("operatingMargin"), "debtToEquity": b.get("debtToEquity"),
            "roe": b.get("roe"),
        })
    return rows


def visible_row(rows: list[dict], when: pd.Timestamp) -> dict | None:
    """Newest filing whose availableFrom is on or before the decision session."""
    best = None
    for r in rows:
        if pd.Timestamp(r["availableFrom"]) <= when:
            if best is None or (r["availableFrom"], r["periodEnd"]) >= (best["availableFrom"], best["periodEnd"]):
                best = r
    return best


def in_discrepancy(snapshot: str) -> str | None:
    for lo, hi, code in DISCREPANCY_WINDOWS:
        if lo <= snapshot <= hi:
            return code
    return None


def pct_rank(values: pd.Series) -> pd.Series:
    return values.rank(pct=True, method="average")


def momentum_12_1(tr: pd.DataFrame, when: pd.Timestamp) -> pd.Series:
    """Total return from 252 to 21 sessions before ``when`` (QQQ session calendar)."""
    idx = tr.index[tr.index <= when]
    if len(idx) < 253:
        return pd.Series(dtype=float)
    a, b = idx[-253], idx[-22]
    return tr.loc[b] / tr.loc[a] - 1.0


def implied_ps_expansion(tr: pd.DataFrame, when: pd.Timestamp, rev_growth: pd.Series) -> pd.Series:
    idx = tr.index[tr.index <= when]
    if len(idx) < 253:
        return pd.Series(dtype=float)
    p12 = tr.loc[idx[-1]] / tr.loc[idx[-253]] - 1.0
    return (1.0 + p12) / (1.0 + rev_growth) - 1.0


__all__ = ["UNIVERSE_VERSION", "TOP_N", "BENCH", "np"]
