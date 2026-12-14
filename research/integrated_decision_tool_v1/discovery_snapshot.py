"""Build current opportunity inputs from the retained KR and US research sources."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import median

import pandas as pd

from pipeline import dart_derive as dd
from pipeline import finnhub_derive as fd
from pipeline.alpha_opportunity_features import visible_filings
from pipeline.kr_value_quality_catalyst import STAGE, _compatible
from research.active_alpha_portfolio_v1 import kr_book, us_book
from research.kr_vmp_model_portfolio_v1 import build as kr
from . import discovery as d
from .codex_replay_cache import PrefixPrices

ROOT = Path(__file__).resolve().parents[2]
KR_CLASS = ROOT / "data/kr-industry-membership-foundation-v4/state/intervals.json.gz"
US_CLASS = ROOT / "data/research/us-capital-allocation-alpha-v1/sp500-snapshot-sectors.json.gz"
US_BOOK = ROOT / "research/active_alpha_portfolio_v1/us-book-20261207.json"
KR_REF = "1ca604a8b7c95dd5185a26ef652c61e3c0d9ff76"
KR_DATE = "2026-12-01"
# Hold capitalization ratios when the archive does not reconcile issuer capital and the observed share line.
US_CLASS_REVIEW = {"GOOG", "GOOGL", "FOX", "FOXA", "NWS", "NWSA", "BRK-B", "BF-B", "HEI", "HEI-A",
                   "LEN", "LEN-B", "FWONK", "FWONA", "CRWV", "META", "SNAP", "Z", "ZG"}


def read(path):
    with (gzip.open(path, "rt") if path.suffix == ".gz" else path.open()) as f:
        return json.load(f)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metric(value, basis, as_of, source, *, comparable=True, reason=None, prior=None):
    value = float(value) if d.finite(value) else None
    out = {"value": value, "basis": basis, "asOf": as_of, "source": source,
           "comparable": comparable and value is not None, "qualification": reason}
    if prior and value is not None and d.finite(prior["value"]):
        out.update(prior=prior, change=value - prior["value"])
    return out


def ratio(n, den):
    return n / den if d.finite(n) and d.finite(den) and den > 0 else None


def new_row(t, name, region, as_of, cap, sector, *, eligible=True, identity=None):
    return {"ticker": t, "name": name or t, "region": region, "snapshot": as_of, "eligible": eligible,
            "industry": sector, "marketCap": float(cap) if cap else None,
            "currency": "KRW" if region == "KR" else "USD", "identity": identity, "metrics": {}}


def recover_kr(target):
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    for names in kr.INPUTS.values():
        for name in names:
            dest = target / Path(name).name
            contents = subprocess.check_output(["git", "show", f"{KR_REF}:{name}"], cwd=ROOT)
            if dest.exists() and dest.read_bytes() != contents:
                raise ValueError(f"Conflicting archived shard {name}")
            if not dest.exists():
                dest.write_bytes(contents)


def kr_facts(records, day):
    index = dd.index_filings(visible_filings(records, day, "KR"))
    if not index:
        return {}, None
    yr, stage = max(index, key=lambda k: (k[0], STAGE[k[1]]))
    latest = index[yr, stage]

    def ttm(year, account):
        keys = [(year, stage)] if stage == dd.ANNUAL else [(year, stage), (year - 1, dd.ANNUAL), (year - 1, stage)]
        if _compatible(index, keys) and index[year, stage]["fsDiv"] == latest["fsDiv"]:
            return dd.trailing_twelve_months(index, year, stage, account)[0]
        return None

    owner = "지배기업의 소유주에게 귀속되는 당기순이익"
    key = owner if ttm(yr, owner) is not None else "당기순이익"
    acc = kr.accounting(records, day) or {}
    return {**acc, "ni": ttm(yr, key), "priorNi": ttm(yr - 1, key), "owner": key == owner,
            "capex": ttm(yr, "유형자산의취득"), "sales": ttm(yr, "매출액"),
            "assets": dd.level_amount(latest, "자산총계")}, {
                "availableFrom": latest["availableFrom"], "period": f"{yr}-{stage}", "basis": latest["fsDiv"],
                "source": "DART", "receipts": latest.get("receiptNos")}


def industry_kr(entries, day):
    visible = [r for r in entries if (not r.get("start") or r["start"] <= day)
               and (not r.get("end") or day < r["end"])]
    return visible[-1].get("research_industry_id") if visible else None


def accounting_metrics(facts, *, day, cap, source, basis, comparable, yield_ok, book_ok=True):
    ni, prior, ocf, capex, op, sales, book, assets = (facts.get(k) for k in (
        "ni", "priorNi", "ocfTtm", "capex", "opIncomeTtm", "sales", "bookEquity", "assets"))
    free = ocf - abs(capex) if ocf is not None and capex is not None else None
    delta = ni - prior if ni is not None and prior is not None else None
    detail = "issuer capital, accounting scope or currency must be reconciled before using a rank"
    measures = {
        "earningsYield": (ratio(ni, cap), f"{basis}_NET_INCOME_YIELD", yield_ok, None if yield_ok else detail),
        "operatingCashYield": (ratio(ocf, cap), f"{basis}_OCF_YIELD", comparable, None if comparable else detail),
        "freeCashYield": (ratio(free, cap), f"{basis}_OCF_LESS_CAPEX_YIELD", comparable,
                          "before stock compensation, minorities, financing and other owner-cash adjustments"),
        "operatingProfitToBook": (ratio(op, book), f"{basis}_OP_OVER_REPORTED_BOOK", comparable and book_ok,
                                  None if book_ok else "balance sheet and TTM vintage differ"),
        "operatingMargin": (ratio(op, sales), f"{basis}_OPERATING_MARGIN", comparable, None),
        "returnOnAssets": (ratio(ni, assets), f"{basis}_ROA", comparable, None),
        "earningsChangeToCap": (ratio(delta, cap), f"{basis}_YOY_TTM_INCOME_CHANGE_OVER_CAP", comparable, None),
    }
    return {k: metric(v, b, day, source, comparable=ok, reason=why)
            for k, (v, b, ok, why) in measures.items()}


def kr_rows(directory):
    frames, universe, filings, digests = kr.load(directory)
    classes = read(KR_CLASS)
    roster = universe[KR_DATE]
    names = {r["name"] for r in roster}
    calendar = pd.DatetimeIndex(sorted({x for f in frames.values() for x in f.index}))
    day = pd.Timestamp(KR_DATE)
    prev_start, start, prev_end, end = [
        kr.month_end_session(calendar, m.year, m.month) for m in
        [day - pd.DateOffset(months=i) for i in (14, 13, 3, 2)]
    ]
    rows = []
    for item in roster:
        t, name, cap = item["ticker"], item["name"], item["marketCap"]
        sector = industry_kr(classes.get(t, ()), KR_DATE)
        holding = kr_book.is_holding(name)
        dual = any(name + s in names for s in ("우", "우B", "우C", "1우", "2우", "3우", "2우B", "3우B"))
        eligible = kr.is_likely_common_share(name) and not any(s in name for s in kr.NON_COMMON_NAME_MARKERS)
        r = new_row(t, name, "KR", KR_DATE, cap, sector, eligible=eligible, identity=item["code"])
        r.update(universe=["KOSPI_TOP300"], accountingClass="HOLDING" if holding else sector,
                 classificationSource="KR industry intervals v4",
                 eligibilityReason=None if eligible else "NON_COMMON_OR_FUND")
        f, r["filing"] = kr_facts(filings.get(t, ()), KR_DATE)
        f["bookEquity"] = f.get("bookEquity") if f.get("basis") == "CFS" else None
        r["accountingFacts"] = f
        comparable = bool(sector) and sector != "FINANCIALS" and not holding and not dual
        r["metrics"] = accounting_metrics(f, day=KR_DATE, cap=cap, source="DART+KRX",
                                          basis="KR_PARENT" if f.get("owner") else "KR_NET_INCOME_PROXY",
                                          comparable=comparable, yield_ok=not dual and not holding)
        raw = frames.get(t)
        if raw is not None:
            prefix = PrefixPrices(raw.loc[:day])
            if day in raw.index:
                r["snapshotPrice"] = {"close": float(raw.loc[day, "Close"]), "date": KR_DATE, "currency": "KRW",
                                      "source": "KRX as-traded close"}
            r["metrics"]["momentum121"] = metric(prefix.period(start, end), "KR_SPLIT_ADJUSTED_12_1_PRICE",
                str(end.date()), "KRX", prior={"asOf": str(prev_end.date()), "value": prefix.period(prev_start, prev_end)})
        rows.append(r)
    return rows, {**digests, KR_CLASS.name: digest(KR_CLASS)}


def us_caps(book):
    anchors = {r["ticker"]: r["me"] * 1e6 for r in book["holdings"]}
    caps, membership = {}, defaultdict(list)
    for label, name in (("SP500", "SP500_CAPWEIGHT_PROXY(SPY)"), ("NASDAQ_100", "NDX_CAPWEIGHT_PROXY(QQQ)")):
        weights = book["books"][name]["weights"]
        bases = [anchors[t] / w for t, w in weights.items() if t in anchors and w > 0]
        scale = median(bases)
        if any(abs(x / scale - 1) > 1e-8 for x in bases):
            raise ValueError(f"{label} normalization disagrees with archived absolute caps")
        for t, w in weights.items():
            membership[t].append(label)
            value = w * scale
            if t in caps and abs(caps[t] / value - 1) > 1e-8:
                raise ValueError(f"Overlapping capitalization disagrees for {t}")
            caps[t] = value
    for group in book["universe"]["missing"].values():
        for t in group:
            if t not in membership:
                membership[t] = ["ORIGINAL_UNION_MISSING_CAP_OR_PRICE"]
    if len(membership) != book["universe"]["union"]:
        raise ValueError("Original US union does not reconcile")
    return caps, membership


def us_previous_facts(paths, day):
    all_rows = defaultdict(list)
    for p in paths:
        with gzip.open(p, "rt") as f:
            for line in f:
                r = json.loads(line)
                if r.get("availableFrom") and r["availableFrom"] < day:
                    all_rows[r["ticker"]].append(r)
    prior = {}
    for t, rows in all_rows.items():
        idx = fd.index_filings(rows)
        if not idx:
            continue
        yr, stage = max(idx, key=lambda k: (str(idx[k]["availableFrom"]), k[0], fd.STAGE_ORDER[k[1]]))
        r = idx[yr, stage]
        old, _ = fd.trailing_twelve_months(idx, yr - 1, stage, "netIncome")
        assets = fd.amount(r, "bs", ("Assets",), fd.FF.resolve_units(r))
        usd = any(str(x.get("unit", "")).upper() == "USD" for x in r["statements"].get("ic", []))
        prior[t] = {"priorNi": old, "assets": assets, "cik": r["cik"], "usd": usd, "accession": r["accession"]}
    return prior, Counter(x["cik"] for x in prior.values())


def us_rows(paths, windows_dir=None, book_path=US_BOOK):
    book = read(book_path)
    day = book["asOf"]
    caps, membership = us_caps(book)
    sector_snapshot = max((s for s in read(US_CLASS)["snapshots"] if s["date"] <= day), key=lambda r: r["date"])
    snapshots = sector_snapshot["rows"]
    saved = {x["ticker"]: x for x in book["holdings"]}
    fund = us_book.fundamentals(paths, str(date.fromisoformat(day) - timedelta(days=1)))
    priors, ciks = us_previous_facts(paths, day)
    windows = us_book.load_prices(windows_dir) if windows_dir else {}
    names = {}
    if windows_dir:
        for ticker in windows:
            chart = read(windows_dir / f"{ticker}.json")["chart"]["result"][0]["meta"]
            if chart.get("symbol") == ticker:
                names[ticker] = chart.get("longName") or chart.get("shortName")
    calculated = {t: us_book.momentum(series, day) for t, series in windows.items() if t in membership}
    priced = sum(bool(calculated.get(t) and calculated[t]["closeDate"] == day)
                 or bool(saved.get(t, {}).get("mom121") is not None and saved[t]["closeDate"] == day)
                 for t in membership)
    comparable_coverage = priced / len(membership) >= 0.80
    rows = []
    for t, indices in sorted(membership.items()):
        s, previous, f = saved.get(t, {}), priors.get(t, {}), fund.get(t, {})
        sector = s.get("gics") or (snapshots.get(t) or {}).get("sector") or s.get("sector")
        cap = caps.get(t)
        r = new_row(t, s.get("name") or names.get(t), "US", day, cap, sector, identity=previous.get("cik"))
        r.update(universe=indices, classificationSource=f"US book or sector snapshot {sector_snapshot['date']}",
                 accountingClass=sector, filing=None)
        if previous:
            r["filing"] = {**{k: f[k] for k in ("periodEnd", "availableFrom", "form", "equityFrom")},
                           "accession": previous["accession"], "source": "Finnhub report archive"}
        if s.get("close"):
            r["snapshotPrice"] = {"close": s["close"], "date": s["closeDate"], "currency": "USD",
                                  "source": "US book frozen Yahoo chart"}
        usd = previous.get("usd", False)
        dual = t in US_CLASS_REVIEW or ciks[previous.get("cik")] > 1
        facts = {"ni": f.get("niTtm"), "priorNi": previous.get("priorNi"), "ocfTtm": f.get("ocfTtm"),
                 "capex": f.get("capexTtm"), "opIncomeTtm": f.get("opTtm"), "sales": f.get("revTtm"),
                 "bookEquity": f.get("equity"), "assets": previous.get("assets")} if usd else {}
        r["accountingFacts"] = facts
        comparable = usd and bool(sector) and not dual and sector not in {"Financials", "Finance", "Real Estate"}
        r["metrics"] = accounting_metrics(facts, day=day, cap=cap, source="Vendor + archived cap normalization",
                                          basis="US_VISIBLE_USD", comparable=comparable, yield_ok=usd and not dual,
                                          book_ok=f.get("equityFrom") == f.get("filing"))
        measurement = calculated.get(t) or s
        r["metrics"]["momentum121"] = metric(measurement.get("mom121"), "US_12_1_VENDOR_ADJUSTED", day,
            "Yahoo chart window" if t in windows else "Archived US book holdings",
            comparable=comparable_coverage and measurement.get("closeDate") == day,
            reason=None if comparable_coverage else "selected archive subset; universe rank unavailable")
        if calculated.get(t) and measurement.get("closeDate") == day:
            r["snapshotPrice"] = {"close": measurement["close"], "date": day, "currency": "USD",
                                  "source": "Yahoo as-traded close"}
            series = [x for x in windows[t] if x[0] <= day]
            if len(series) >= 281:
                previous_mom = us_book.momentum(series[:-21], series[-22][0])
                r["metrics"]["momentum121"]["prior"] = {"asOf": series[-22][0], "value": previous_mom["mom121"]}
                r["metrics"]["momentum121"]["change"] = measurement["mom121"] - previous_mom["mom121"]
        rows.append(r)
    receipts = {p.name: digest(p) for p in [book_path, US_CLASS, *paths]}
    if windows_dir:
        hashes = {p.name: digest(p) for p in sorted(windows_dir.glob("*.json"))}
        receipts["usWindowSHA256"] = d.stamp(hashes)
    return rows, receipts


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source-dir", required=True, type=Path)
    cli.add_argument("--us", nargs="+", required=True, type=Path)
    cli.add_argument("--us-book", type=Path, default=US_BOOK)
    cli.add_argument("--us-windows", type=Path)
    cli.add_argument("--as-of", default="2026-12-09")
    cli.add_argument("--events", type=Path)
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    recover_kr(args.source_dir)
    krows, ksha = kr_rows(args.source_dir)
    urows, usha = us_rows(args.us, args.us_windows, args.us_book)
    rows = krows + urows
    if args.as_of < max(r["snapshot"] for r in rows):
        raise ValueError("Decision date precedes a universe snapshot")
    events = d.admissible_events(read(args.events) if args.events else [], args.as_of, {r["ticker"] for r in rows})
    for r in rows:
        r["events"] = events.get(r["ticker"], [])
    result = {"schema": "independent-opportunity-snapshot-v4", "asOf": args.as_of,
              "evidenceClass": "CURRENT_SNAPSHOT_NOT_HISTORICAL_PERFORMANCE",
              "sourceRefKR": KR_REF, "sources": {**ksha, **usha}, "rows": d.build_snapshot(rows)}
    if args.events:
        result["sources"][args.events.name] = digest(args.events)
    with args.out.open("x") as f:
        json.dump(result, f, ensure_ascii=False, indent=1, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    main()
