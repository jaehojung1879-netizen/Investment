"""OCF/P source audit and the single-stock partial-distribution check. Reads no forward price and no outcome.

  python ocfp_audit.py <inputs.pkl> <monthly_attr.pkl> <out.json>

1. Filings: lag from fiscal period end to DART availableFrom, by report code; consolidated vs separate basis; whether the operating cash flow
   line is present. Period end is the calendar quarter end the report code names (Dec fiscal year assumed; a non-December filer is counted
   in `nonDecemberSuspect` when its annual report arrives before February).
2. B03_ocfYield coverage among eligible names per year, and why a name is missing it: no DART record for the ticker at all, or records exist
   but no TTM was computable on that date.
3. Partial distributions: cap-weighted D/P proxy of the eligible universe at each year end against KODEX 200's own official distribution
   yield over the same calendar year (official gross cash per unit / official raw close at the previous year end).
"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
NAVER = ROOT / "docs/audits/kr-alpha-atlas-phase-c-integrity/sources/naver-benchmark.json"
PERIOD_END = {"11013": (3, 31), "11012": (6, 30), "11014": (9, 30), "11011": (12, 31)}
STAGE = {"11013": "Q1", "11012": "H1", "11014": "Q3", "11011": "FY"}


def filings(accounting):
    rows = []
    for t, recs in accounting.items():
        for r in recs:
            mo, dy = PERIOD_END[str(r["reportCode"])]
            end = pd.Timestamp(int(r["fiscalYear"]), mo, dy)
            avail = pd.Timestamp(r["availableFrom"])
            rows.append({"ticker": t, "year": int(r["fiscalYear"]), "stage": STAGE[str(r["reportCode"])], "lag": (avail - end).days,
                         "basis": r.get("fsDiv"), "ocf": "영업활동현금흐름" in (r.get("accounts") or {}), "ni": "당기순이익" in (r.get("accounts") or {})})
    df = pd.DataFrame(rows)
    out = {"filings": len(df), "tickers": int(df.ticker.nunique())}
    out["lagDaysByStage"] = {s: {"median": float(g.lag.median()), "p90": float(g.lag.quantile(0.9)), "max": int(g.lag.max()),
                                 "negative": int((g.lag < 0).sum())} for s, g in df.groupby("stage")}
    out["basisShare"] = {str(k): round(float(v), 4) for k, v in df.basis.value_counts(normalize=True).items()}
    out["ocfLinePresentByYear"] = {str(y): round(float(g.ocf.mean()), 4) for y, g in df.groupby("year")}
    out["netIncomeLinePresentByYear"] = {str(y): round(float(g.ni.mean()), 4) for y, g in df.groupby("year")}
    out["nonDecemberSuspect"] = int(((df.stage == "FY") & (df.lag < 31)).sum())
    return out


def coverage(monthly, accounting):
    e = monthly[monthly.eligible]
    has = e.ticker.isin(set(t for t, r in accounting.items() if r))
    out = {}
    for y, g in e.groupby(e.date.dt.year):
        h = has.loc[g.index]
        out[str(y)] = {"eligibleNameMonths": int(len(g)), "measured": round(float(g.B03_ocfYield.notna().mean()), 4),
                       "missingNoDartRecord": round(float((~h).mean()), 4),
                       "missingWithRecords": round(float((h & g.B03_ocfYield.isna()).mean()), 4),
                       "capWeightMeasured": round(float(g.marketCap[g.B03_ocfYield.notna()].sum() / g.marketCap.sum()), 4),
                       "negativeOcfShare": round(float((g.B03_ocfYield < 0).mean()), 4)}
    return out


def partial_distributions(monthly, distributions):
    e = monthly[monthly.eligible]
    raw = json.loads(NAVER.read_text().replace("'", '"'))
    px = pd.Series({pd.Timestamp(r[0]): float(r[4]) for r in raw[1:]}).sort_index()
    cash = pd.DataFrame(distributions)
    cash["exDate"] = pd.to_datetime(cash.exDate)
    out = {}
    for y in range(2014, 2026):
        g = e[e.date == e[(e.date.dt.year == y) & (e.date.dt.month == 11)].date.max()]
        w = g.marketCap / g.marketCap.sum()
        univ = float((w * g.dpProxy.fillna(0)).sum())
        observed = float((g.dpEvents > 0).mean())
        cap_observed = float(w[g.dpEvents > 0].sum())
        prev = px[px.index < pd.Timestamp(y, 1, 1)]
        k = float(cash[cash.exDate.dt.year == y].cashKrwPerUnit.sum() / prev.iloc[-1]) if len(prev) else None
        out[str(y)] = {"universeCapWeightedDpProxy": round(univ, 4), "namesWithAnyObservedDistribution": round(observed, 3),
                       "capShareWithObservedDistribution": round(cap_observed, 3), "kodexOfficialDistributionYield": round(k, 4) if k else None}
    return out


def main(inp_path, monthly_path, out_path):
    inp = pickle.loads(Path(inp_path).read_bytes())
    data = pickle.loads(Path(monthly_path).read_bytes())
    rep = {"evidenceClass": "SOURCE_AUDIT_NO_OUTCOME", "ocfpDefinition": {
        "feature": "B03_ocfYield = TTM operating cash flow (영업활동현금흐름) / signal-date market cap of the issue",
        "ttm": "dart_derive.trailing_twelve_months roll-forward: FY(y-1) - cum(y-1, stage) + cum(y, stage); never annualised; None if a leg is missing",
        "visibility": "latest report period whose DART receipt-dated availableFrom precedes the signal date; the Phase B matrix makes a filing visible the session after receipt",
        "marketCap": "KRX as-traded close x listed shares of THAT issue on the signal date (BarsMarket); whole-entity numerator including NCI over one issue's cap (ISSUE_CAP_ACCOUNTING_PROXY)",
        "basis": "consolidated preferred, separate only where it is the filer's only statement; a TTM spanning mixed bases is dropped"},
        "filings": filings(inp.accounting), "coverageAmongEligible": coverage(data["monthly"], inp.accounting),
        "partialDistributions": partial_distributions(data["monthly"], data["kodexOfficialDistributions"])}
    Path(out_path).write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    print(json.dumps(rep, indent=1, ensure_ascii=False)[:6000])


if __name__ == "__main__":
    main(*sys.argv[1:4])
