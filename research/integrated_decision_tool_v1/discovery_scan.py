"""Population scan and independent discovery routes (policy v4).

The scan re-exports what the existing producers already compute, for EVERY name they see, not only the names a group
book selected:
  KR  the K4 producer's own `characteristics` over the whole KOSPI Top300 snapshot (research/kr_vmp_model_portfolio_v1),
      plus earnings yield, book-to-market and ROE from the same DART filing index (pipeline.dart_derive), at the signal
      date and six months earlier (the change).
  US  the measured S&P 500 / NDX names of research/active_alpha_portfolio_v1/us-book (the PRIMARY book carries every
      metric; SPMO-replica-only names carry membership only). The full S&P 500 cross-section needs the raw vendor
      inputs that are not in the repository (Codex task); the US scan is published as PARTIAL.

A route is ONE piece of information with its own ordering metric. Each name keeps its metric value, its percentile in
the market and inside its industry, and the route's evidence level. Nothing is summed across routes: the review queue
takes names route by route (round robin), so a name found by one route is a candidate without the others, and no
composite score exists. A route on exploratory evidence is labelled so and is taken after the ones with stronger
evidence. Missing values are missing: a name without a filing is not ranked on a filing route and is not ineligible on
the others.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIN_RE = re.compile(r"FINANC|BANK|INSUR|HOLDING")
HOLDCO_NAME = re.compile(r"홀딩스|지주")
# Group parents whose consolidated statements carry listed subsidiaries but whose names say neither 홀딩스 nor 지주
# and which #424's explicit list does not name (found when DL and 한화 led the OCF/P route at 1.07 and 0.95).
HOLDCO_EXTRA = {"000150.KS": "두산", "000210.KS": "DL", "000880.KS": "한화", "028260.KS": "삼성물산"}
PROFIT_ON_BOOK_MAX = 2.0  # above this the book is depleted (buybacks, write-offs): OP/BE stops measuring profitability


def accounting_class(ticker: str, name: str) -> str | None:
    """#424 explicit classes (INTEGRATED-POLICY §3.3), plus holding-company names; an operating company is None."""
    spec = importlib.util.spec_from_file_location("air_for_discovery", ROOT / "research/investment_opportunities_v1/apply_research_routes.py")
    if "air_for_discovery" not in sys.modules:
        mod = importlib.util.module_from_spec(spec)
        sys.modules["air_for_discovery"] = mod
        spec.loader.exec_module(mod)
    cls = sys.modules["air_for_discovery"].KR_ACCOUNTING_CLASS.get(ticker)
    return cls or ("HOLDCO" if HOLDCO_NAME.search(name or "") or ticker in HOLDCO_EXTRA else None)

ROUTES = {
    # id: (market, metric, direction, evidence level, economic meaning, ledger entry, eligibility note)
    "KR_VALUE": ("KR", "valueMetric", 1, "ACADEMIC",
                 "price low relative to industry-appropriate shareholder earnings: OCF/P for operating companies, "
                 "book-to-market for banks, insurers and brokers", "VALUE_PRICE_VS_CASH_EARNINGS_BOOK",
                 "market-wide rank (#406: the edge was industry allocation, so the rank is not industry-neutralised); "
                 "holding companies have no value metric (consolidated numerator against the holdco's own market cap)"),
    "KR_MOMENTUM": ("KR", "ret_12_1", 1, "ACADEMIC", "12-1 price return: information the price already carries",
                    "PRICE_MOMENTUM_12_1", "all common shares with a 13-month price history"),
    "KR_PROFITABILITY": ("KR", "profitMetric", 1, "ACADEMIC",
                         "operating profit on book equity (ROE for financials)", "PROFITABILITY_LEVEL_AND_PERSISTENCE",
                         "positive book equity, OP/BE <= 2 (a depleted book does not measure profitability); no holdcos"),
    "KR_EARNINGS_CHANGE": ("KR", "opChangeToPrice", 1, "OWN_EXPLORATORY",
                           "operating income TTM now minus six months ago, per unit of market cap: how much the earnings "
                           "path moved against the price (a growth rate on a small base would rank noise first)",
                           "STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS",
                           "both TTMs measured; no holdcos; fundamental-acceleration (v2.22) found no IC, so exploratory"),
    "KR_CONTRARIAN": ("KR", "ocf_me", 1, "OWN_EXPLORATORY",
                      "cash-generative, profitable companies in the bottom quintile of 12-1: possible excess concern",
                      "VALUE_PRICE_VS_CASH_EARNINGS_BOOK",
                      "12-1 bottom quintile AND OCF/P > 0 AND OP/BE > 0, operating companies only; #409 CHEAP lost: "
                      "exploratory"),
    "US_VALUE": ("US", "ocfMe", 1, "ACADEMIC", "OCF/P (non-financial)", "VALUE_PRICE_VS_CASH_EARNINGS_BOOK",
                 "measured PRIMARY names only (PARTIAL)"),
    "US_MOMENTUM": ("US", "mom121", 1, "ACADEMIC_AND_LIVE_PRODUCT", "12-1 price return (SPMO evidence)",
                    "PRICE_MOMENTUM_12_1", "measured PRIMARY names only (PARTIAL)"),
    "US_PROFITABILITY": ("US", "opBeMeaningful", 1, "ACADEMIC", "operating profit on book equity",
                         "PROFITABILITY_LEVEL_AND_PERSISTENCE",
                         "measured PRIMARY names only (PARTIAL); OP/BE <= 2 (a depleted book does not measure profitability)"),
}
EVIDENCE_ORDER = {"ACADEMIC_AND_LIVE_PRODUCT": 0, "ACADEMIC": 1, "OWN_EXPLORATORY": 2}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------------------------------------ KR scan
def kr_accounting_ext(build, records, as_of):
    """Net income TTM and operating income TTM from the same filing index and TTM rule as the K4 producer."""
    DD = build.DD
    visible = build.visible_filings(records, as_of, "KR")
    index = DD.index_filings(visible)
    if not index:
        return None
    year, stage = max(index, key=lambda k: (k[0], build.STAGE[k[1]]))
    if not build._compatible(index, [(year, stage)]):
        return None
    keys = [(year, stage)] if stage == DD.ANNUAL else [(year, stage), (year - 1, DD.ANNUAL), (year - 1, stage)]
    ok = build._compatible(index, keys)

    def ttm(account):
        return DD.trailing_twelve_months(index, year, stage, account)[0] if ok else None
    cur = index[(year, stage)]
    assets, liabilities = DD.level_amount(cur, "자산총계"), DD.level_amount(cur, "부채총계")
    book = assets - liabilities if assets is not None and liabilities is not None else None
    return {"niTtm": ttm("당기순이익"), "opTtm": ttm("영업이익"), "book": book}


def kr_scan(as_of: str, prior: str, ref: str = "origin/signal-history") -> pd.DataFrame:
    runner = _load("idt_runner_scan", HERE / "backtest_runner.py")
    build = runner.BUILD
    p = runner.RealKRProvider(ref, "2016-01-01")
    ind = build.industry_map()
    out = {}
    for d in (as_of, prior):
        ch, _ = build.characteristics(d, p.universe, p.frames, p.filings, p.calendar)
        ext = {t: kr_accounting_ext(build, p.filings.get(t, []), d) for t in ch.ticker}
        ch["niTtm"] = [((ext.get(t) or {}).get("niTtm")) for t in ch.ticker]
        ch["opTtm"] = [((ext.get(t) or {}).get("opTtm")) for t in ch.ticker]
        ch["book"] = [((ext.get(t) or {}).get("book")) for t in ch.ticker]
        out[d] = ch
    cur, old = out[as_of].set_index("ticker"), out[prior].set_index("ticker")
    rows = []
    for t, r in cur.iterrows():
        if not r.common:
            continue
        industry = ind.get(t, "UNCLASSIFIED")
        acls = accounting_class(t, r["name"])
        fin = acls in ("BANK", "INSURANCE", "SECURITIES")
        hold = acls == "HOLDCO"
        book = r.book if r.book is not None and pd.notna(r.book) and r.book > 0 else None
        ep = r.niTtm / r.marketCap if r.niTtm is not None and r.marketCap > 0 else None
        bm = book / r.marketCap if book and r.marketCap > 0 else None
        roe = r.niTtm / book if book and r.niTtm is not None else None
        prev_op = old.opTtm.get(t) if t in old.index else None
        g = (r.opTtm / prev_op - 1) if r.opTtm is not None and prev_op is not None and prev_op > 0 else None
        dop = ((r.opTtm - prev_op) / r.marketCap
               if r.opTtm is not None and prev_op is not None and pd.notna(prev_op) and r.marketCap > 0 else None)
        rows.append({"ticker": t, "name": r["name"], "industry": industry, "accountingClass": acls, "financial": fin,
                     "marketCap": r.marketCap,
                     "close": r.close, "adv60": r.adv60, "ocf_me": r.ocf_me, "ope_be": r.ope_be, "ret_12_1": r.ret_12_1,
                     "ep": ep, "bm": bm, "roe": roe, "opGrowth6m": g, "opChangeToPrice": None if hold else dop,
                     "valueMetric": None if hold else (bm if fin else r.ocf_me),
                     "valueMetricName": "NONE_HOLDCO" if hold else ("B/M" if fin else "OCF/P"),
                     "profitMetric": (None if hold else roe if fin else
                                      (r.ope_be if r.ope_be is not None and r.ope_be <= PROFIT_ON_BOOK_MAX else None)),
                     "profitMetricName": "NONE_HOLDCO" if hold else ("ROE" if fin else "OP/BE"),
                     "filing": r.filing if isinstance(r.filing, dict) else None})
    return pd.DataFrame(rows)


def us_scan(book_path: Path) -> pd.DataFrame:
    txt = re.sub(r":\s*(NaN|-?Infinity)(?=\s*[,}])", ": null", book_path.read_text())
    u = json.loads(txt)
    sp = u["books"]["SPMO_REPLICA_SP500"]["weights"]
    spy = u["books"]["SP500_CAPWEIGHT_PROXY(SPY)"]["weights"]
    rows = []
    for h in u["holdings"]:
        rows.append({"ticker": h["ticker"], "name": h["name"], "industry": h.get("gics") or h.get("sector"),
                     "financial": (h.get("gics") in ("Financials", "Real Estate")), "marketCap": h.get("me"),
                     "close": h.get("close"), "ocfMe": h.get("ocfMe") if h.get("gics") not in ("Financials", "Real Estate") else None,
                     "opBe": h.get("opBe"), "epTtm": h.get("epTtm"),
                     "opBeMeaningful": h.get("opBe") if h.get("opBe") is not None and h["opBe"] <= PROFIT_ON_BOOK_MAX else None, "fcfMe": h.get("fcfMe"), "mom121": h.get("mom121"),
                     "families": h.get("families"), "spmoReplicaWeight": sp.get(h["ticker"]), "spyWeight": spy.get(h["ticker"]),
                     "filing": h.get("filing")})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------------------------------ routes
def percentiles(df: pd.DataFrame, col: str, group: str | None = None) -> pd.Series:
    s = pd.to_numeric(df[col], errors="coerce")
    if group is None:
        return s.rank(pct=True)
    return s.groupby(df[group]).rank(pct=True)


def route_members(df: pd.DataFrame, route: str, top_share: float = 1 / 3) -> pd.DataFrame:
    """Names a route finds, strongest first, with the information's own value and percentiles. top_share = the top
    tercile, the same cut the academic legs use; it bounds the list, it does not weight anything."""
    market, col, _, level, meaning, ledger, note = ROUTES[route]
    d = df.copy()
    d["mktPct"] = percentiles(d, col)
    d["indPct"] = percentiles(d, col, "industry")
    if route == "KR_CONTRARIAN":
        d["momPct"] = percentiles(d, "ret_12_1")
        d = d[(d.momPct <= 0.2) & (d.ocf_me > 0) & (d.ope_be > 0) & d.accountingClass.isna()]
        d = d.sort_values("ocf_me", ascending=False)
    else:
        d = d[d[col].notna() & (d.mktPct >= 1 - top_share)].sort_values(col, ascending=False)
    cols = ["ticker", "name", "industry", col, "mktPct", "indPct"]
    return d[cols].rename(columns={col: "value"}).assign(route=route, evidenceLevel=level)


def review_queue(df: pd.DataFrame, market: str, analysed: set, size: int) -> list[dict]:
    """Round robin across this market's routes, strongest evidence first; skip names that already carry a thesis."""
    routes = sorted((r for r, v in ROUTES.items() if v[0] == market), key=lambda r: (EVIDENCE_ORDER[ROUTES[r][3]], r))
    lists = {r: route_members(df, r) for r in routes}
    member = {}
    for r, m in lists.items():
        for x in m.itertuples():
            member.setdefault(x.ticker, []).append({"route": r, "value": x.value, "mktPct": round(x.mktPct, 4),
                                                    "indPct": round(x.indPct, 4) if pd.notna(x.indPct) else None,
                                                    "evidenceLevel": x.evidenceLevel})
    queue, seen, pos = [], set(), {r: 0 for r in routes}
    while len(queue) < size and any(pos[r] < len(lists[r]) for r in routes):
        for r in routes:
            m = lists[r]
            while pos[r] < len(m):
                t = m.iloc[pos[r]]["ticker"]
                pos[r] += 1
                if t in seen or t in analysed:
                    continue
                seen.add(t)
                row = df.set_index("ticker").loc[t]
                queue.append({"ticker": t, "name": row["name"], "industry": row["industry"], "foundBy": r,
                              "routes": member[t]})
                break
            if len(queue) >= size:
                break
    return queue


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default="2026-12-01")
    ap.add_argument("--prior", default="2026-06-01")
    ap.add_argument("--us-book", default=str(ROOT / "research/active_alpha_portfolio_v1/us-book-20261207.json"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    kr = kr_scan(a.as_of, a.prior)
    us = us_scan(Path(a.us_book))
    out = {"schema": "discovery-scan-v1", "asOf": {"KR": a.as_of, "US": "2026-12-07"}, "changeFrom": {"KR": a.prior},
           "evidenceClass": "CURRENT_CROSS_SECTION_NO_RETURNS_READ",
           "coverage": {"KR": {"names": int(len(kr)), "scope": "KOSPI Top300 common shares (K4 producer universe)",
                               "withValue": int(kr.valueMetric.notna().sum()),
                               "withMomentum": int(kr.ret_12_1.notna().sum()),
                               "withProfit": int(kr.profitMetric.notna().sum()),
                               "withOpChange": int(kr.opChangeToPrice.notna().sum()),
                               "holdcos": int((kr.accountingClass == "HOLDCO").sum()),
                               "financials": int(kr.financial.sum())},
                        "US": {"names": int(len(us)), "scope": "PARTIAL: us-book PRIMARY names with metrics; full S&P 500 "
                               "cross-section needs vendor inputs outside the repository (Codex)"}},
           "routes": {r: {"market": v[0], "metric": v[1], "evidenceLevel": v[3], "meaning": v[4], "ledgerEntry": v[5],
                          "eligibility": v[6]} for r, v in ROUTES.items()},
           "rows": {"KR": json.loads(kr.to_json(orient="records")), "US": json.loads(us.to_json(orient="records"))}}
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(out["coverage"], ensure_ascii=False))


if __name__ == "__main__":
    main()
