"""Reproduce Mission 04 using only pinned accounting and classification blobs."""
import argparse
import gzip
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import numpy as np

STUDY_DIR = Path(__file__).resolve().parent
PROTOCOL_PATH = STUDY_DIR / "protocol.json"
P = json.loads(PROTOCOL_PATH.read_text())
KR = P["krAccounting"]
US = P["usAccounting"]
MAIN = P["main"]
YEARS = range(2015, 2027)
BLOB_RECEIPTS = {}
CANON = {
    "revenue": "매출액", "ebit": "영업이익", "assets": "자산총계",
    "liabilities": "부채총계", "equity": "자본총계", "net_income": "당기순이익",
    "ocf": "영업활동현금흐름", "capex": "유형자산의취득",
}
RAW = {
    "d_and_a": ("CF", ("DepreciationAndAmortisationExpense", "DepreciationAndAmortisation",
                        "AdjustmentsForDepreciationAndAmortisationExpense"),
                 ("감가상각비및무형자산상각비", "감가상각및무형자산상각비")),
    "depreciation": ("CF", ("AdjustmentsForDepreciationExpense", "DepreciationExpense"),
                     ("감가상각비",)),
    "goodwill": ("BS", ("Goodwill",), ("영업권",)),
    "intangibles_ex_goodwill": ("BS", ("IntangibleAssetsOtherThanGoodwill",), ("영업권이외의무형자산",)),
    "acquisition_cash": ("CF", ("CashFlowsFromObtainingControlOfSubsidiariesOrOtherBusinesses",),
                         ("종속기업의취득", "사업결합으로인한순현금유출", "사업결합으로인한현금유출")),
    "cash": ("BS", ("CashAndCashEquivalents",), ("현금및현금성자산",)),
    "current_leases": ("BS", ("CurrentLeaseLiabilities",), ("유동리스부채",)),
    "noncurrent_leases": ("BS", ("NoncurrentLeaseLiabilities",), ("비유동리스부채",)),
    "rd": ("IS/CIS", ("ResearchAndDevelopmentExpense",), ("연구개발비",)),
    "book_tax": ("IS/CIS", ("IncomeTaxExpenseContinuingOperations",), ("법인세비용",)),
}
US_TAGS = {
    "revenue": ("ic", ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                       "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
                       "SalesRevenueGoodsNet", "SalesRevenueServicesNet", "TotalRevenuesAndOtherIncome",
                       "RegulatedAndUnregulatedOperatingRevenue")),
    "ebit": ("ic", ("OperatingIncomeLoss",)), "assets": ("bs", ("Assets",)),
    "liabilities": ("bs", ("Liabilities",)),
    "equity": ("bs", ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest")),
    "net_income": ("ic", ("NetIncomeLoss", "ProfitLoss")),
    "ocf": ("cf", ("NetCashProvidedByUsedInOperatingActivities",
                   "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations")),
    "capex": ("cf", ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
                    "PaymentsForCapitalImprovements", "PaymentsToAcquireOtherPropertyPlantAndEquipment")),
    "d_and_a": ("cf", ("DepreciationDepletionAndAmortization", "DepreciationDepletionAndAmortizationPropertyPlantAndEquipment",
                       "DepreciationAndAmortization")),
    "goodwill": ("bs", ("Goodwill",)),
    "intangibles_ex_goodwill": ("bs", ("IntangibleAssetsNetExcludingGoodwill", "FiniteLivedIntangibleAssetsNet")),
    "acquisition_cash": ("cf", ("PaymentsToAcquireBusinessesNetOfCashAcquired", "PaymentsToAcquireBusinessesGross")),
    "cash": ("bs", ("CashAndCashEquivalentsAtCarryingValue",)),
    "rd": ("ic", ("ResearchAndDevelopmentExpense",)),
    "tax": ("ic", ("IncomeTaxExpenseBenefit",)),
    "long_debt": ("bs", ("LongTermDebt", "LongTermDebtNoncurrent")),
    "operating_leases": ("bs", ("OperatingLeaseLiabilityNoncurrent",)),
}


def blob(commit, path):
    ref = f"{commit}:{path}"
    raw = subprocess.check_output(["git", "show", ref])
    if ref not in BLOB_RECEIPTS:
        BLOB_RECEIPTS[ref] = {
            "gitBlob": hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest(),
            "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
        }
    return gzip.decompress(raw) if path.endswith(".gz") else raw


def records(commit, path):
    return [json.loads(line) for line in blob(commit, path).splitlines()]


def number(value):
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def industry_at(intervals, ticker, stamp):
    active = [
        it for it in intervals.get(ticker, [])
        if (it["start"] is None or it["start"] <= stamp) and (it["end"] is None or stamp < it["end"])
    ]
    if len(active) != 1:
        return None
    item = active[0]
    if "PREFERRED" in item.get("status", ""):
        return None
    return item.get("research_industry_id")


def annual_fields(row):
    values = {}
    for field, key in CANON.items():
        account = row["accounts"].get(key, {})
        if field in ("revenue", "ebit") and account.get("statement") not in ("IS", "CIS"):
            continue
        value = number(account.get("amounts", {}).get("thstrm_amount"))
        if value is not None:
            values[field] = value
    return values


def raw_fields(row):
    values = {}
    for field, (sections, tags, names) in RAW.items():
        stated = {
            value for item in row["rows"]
            if item.get("sj_div") in sections.split("/") and item.get("currency") == "KRW"
            and (item["account_id"].rsplit("_", 1)[-1] in tags
                 or item["account_nm"].replace(" ", "") in names)
            if (value := number(item.get("thstrm_amount"))) is not None
        }
        if len(stated) == 1:
            values[field] = stated.pop()
    return values


def counts(rows):
    return {
        "rows": len(rows), "issuers": len({r["corpCode"] for r in rows}),
        "tickers": len({r["ticker"] for r in rows}),
        "byYear": dict(sorted(Counter(r["fiscalYear"] for r in rows).items())),
    }


def read_kr():
    intervals = json.loads(blob(MAIN, "data/kr-industry-membership-foundation-v4/state/intervals.json.gz"))
    terminal_data = json.loads(blob(MAIN, "data/kr-terminal-corporate-actions.json"))["actions"]
    terminal = {v["oldSecurity"]: v["effectiveDate"] or v["lastTradingDate"] for v in terminal_data}
    snap = json.loads(blob(MAIN, "research_specs/kr-repaired-accounting-snapshot-v1.json"))
    candidate = []
    annual = []
    raw_annual = {}
    for year in YEARS:
        name = f"dart-{year}.jsonl.gz"
        path = f"ledger/fundamentals/kr-candidate-merged/{name}"
        rows = records(KR, path)
        assert BLOB_RECEIPTS[f"{KR}:{path}"]["sha256"] == snap["shards"][name]["fileSha256"]
        candidate.extend(rows)
        annual.extend(r for r in rows if r["reportCode"] == "11011")
        raw_rows = records(KR, f"ledger/fundamentals/kr-raw/raw-{year}.jsonl.gz")
        for row in raw_rows:
            if row["reportCode"] == "11011" and row["fsDiv"] == "CFS":
                key = (row["corpCode"], year, row["ticker"], tuple(row["receiptNos"]))
                if key in raw_annual:
                    raise ValueError(f"Duplicate raw annual identity {key}")
                raw_annual[key] = raw_fields(row)

    lookup = {}
    excluded = Counter()
    canonical_coverage = Counter()
    raw_coverage = Counter()
    tickers = defaultdict(set)
    annual_ids = Counter((r["corpCode"], r["fiscalYear"]) for r in annual)
    by_year = defaultdict(Counter)
    for r in annual:
        tickers[r["corpCode"]].add(r["ticker"])
    for r in annual:
        year, corp, ticker = r["fiscalYear"], r["corpCode"], r["ticker"]
        vals = annual_fields(r)
        canonical_coverage.update(vals.keys())
        receipts = r["receiptNos"]
        supplements = raw_annual.get((corp, year, ticker, tuple(receipts)))
        if supplements is not None:
            raw_coverage["same_receipt_join"] += 1
            raw_coverage.update(supplements.keys())
        available = r["availableFrom"]
        group = industry_at(intervals, ticker, f"{year+1}-05-31")
        row = {"year": year, "corp": corp, "ticker": ticker, "group": group,
               "receipt": receipts[0] if receipts else None, "available": available,
               "values": vals, "raw": supplements or {}}
        reason = None
        if r["fsDiv"] != "CFS" or r["currency"] != "KRW":
            reason = "not CFS KRW"
        elif len(receipts) != 1 or receipts[0][:8] != available.replace("-", ""):
            reason = "receipt date mismatch"
        elif not f"{year+1}-01-01" <= available < f"{year+1}-06-01":
            reason = "receipt outside window"
        elif annual_ids[(corp, year)] != 1 or len(tickers[corp]) != 1:
            reason = "ambiguous issuer-year or ticker"
        if reason:
            excluded[reason] += 1
            by_year[year][reason] += 1
            continue
        lookup[corp, year] = row
        by_year[year]["dated CFS"] += 1
        by_year[year]["nonfinancial classification"] += bool(group and group != "FINANCIALS")
    industry_counts = Counter(item.get("status") for items in intervals.values() for item in items)
    chrono = Counter(r["fiscalYear"] for r in annual
                     if r["availableFrom"] >= f'{r["fiscalYear"]+1}-06-01')
    membership = {}
    for year in range(2013, 2027):
        rows = records(US, f"ledger/universe/kr/krx-universe-{year}.jsonl.gz")
        # Only membership identifiers and row grain are consumed.
        candidate_keys = ("ticker", "symbol", "code", "stockCode")
        key = next((k for k in candidate_keys if rows and k in rows[0]), None)
        membership[year] = {"rows": len(rows), "identifierField": key,
                            "distinctSecurities": len({r.get(key) for r in rows}) if key else None,
                            "schema": list(rows[0]) if rows else []}
    audit = {
        "candidate": counts(candidate), "annual": counts(annual),
        "annualFieldCoverage": canonical_coverage, "annualRawCoverage": raw_coverage,
        "rawCfsAnnualRows": len(raw_annual), "annualAtOrAfterJune1": chrono,
        "datedAccountingExclusions": excluded, "annualScreenByYear": by_year,
        "industry": {"securities": len(intervals), "intervalStatuses": industry_counts,
                     "groups": sorted({x["research_industry_id"] for xs in intervals.values()
                                       for x in xs if x.get("research_industry_id")}),
                     "terminalActions": len(terminal),
                     "terminalIdentifiers": sorted(terminal)},
        "krUniverseMembership": membership,
    }
    return lookup, terminal, audit


def read_us():
    shards = {}
    annual_count = 0
    annual_ciks = set()
    all_ciks = set()
    all_tickers = set()
    availability = []
    forms = Counter()
    duplicates = Counter()
    coverage = Counter()
    coverage_by_year = {}
    for year in range(2011, 2028):
        rows = records(US, f"ledger/fundamentals/us/finnhub-{year}.jsonl.gz")
        shards[year] = len(rows)
        all_ciks.update(r["cik"] for r in rows if r.get("cik"))
        all_tickers.update(r["ticker"] for r in rows)
        forms.update(r["form"] for r in rows)
        year_coverage = Counter()
        for r in rows:
            if r["form"] != "10-K" or r["requestedFreq"] != "annual":
                continue
            annual_count += 1
            if r.get("cik"):
                annual_ciks.add(r["cik"])
            duplicates[r["cik"], r["periodEnd"]] += 1
            if r.get("availableFrom"):
                availability.append(r["availableFrom"])
            year_coverage["dated_annual"] += bool(
                r.get("accession") and r.get("acceptedDate") and r.get("availableFrom")
                and r["periodEnd"] < r["availableFrom"])
            for field, (statement, tags) in US_TAGS.items():
                year_coverage[field] += any(
                    x["concept"].split("_")[-1] in tags and str(x.get("unit", "")).lower() == "usd"
                    and isinstance(x.get("value"), (int, float)) for x in r["statements"].get(statement) or []
                )
        coverage.update(year_coverage)
        coverage_by_year[year] = year_coverage
    data = json.loads(blob(MAIN, "data/research/us-capital-allocation-alpha-v1/sp500-snapshot-sectors.json.gz"))
    dates = {}
    for year in range(2014, 2027):
        snapshot = max((x for x in data["snapshots"] if x["date"] < f"{year}-06-01"),
                       key=lambda x: x["date"])
        sectors = {v["sector"] for v in snapshot["rows"].values() if v.get("sector")}
        dates[year] = {"snapshot": snapshot["date"], "rows": len(snapshot["rows"]),
                       "rowsWithCik": sum(bool(v["cik"]) for v in snapshot["rows"].values()),
                       "sectors": len(sectors)}
    patches = records(MAIN, "research/us_sec_fundamentals_v1/assets.jsonl")
    return {
        "shardRows": shards, "forms": forms, "ciks": len(all_ciks), "tickers": len(all_tickers),
        "annual10K": annual_count, "annualCiks": len(annual_ciks), "annualAvailability": [min(availability), max(availability)],
        "annualDuplicateCikPeriods": sum(v > 1 for v in duplicates.values()),
        "annualUsdFieldCoverage": coverage, "annualCoverageByShard": coverage_by_year,
        "secAssetPatchRows": len(patches), "sectorSnapshotCount": len(data["snapshots"]),
        "preJuneSectorSnapshots": dates,
    }


def grouped(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return groups


def quartiles(items):
    order = sorted(items.values())
    positions = grouped(enumerate(order), lambda x: x[1])
    rank = {v: min(4, 1 + int(4 * (sum(i for i, _ in obs) / len(obs) + 0.5) / len(order)))
            for v, obs in positions.items()}
    return {key: rank[v] for key, v in items.items()}


def level(numerator, denominator):
    return numerator / denominator if numerator is not None and denominator and denominator > 0 else None


def construct(lookup, revenue_floor):
    usable = {}
    rejected = Counter()
    for (corp, year), row in lookup.items():
        values = row["values"]
        revenue = values.get("revenue", 0)
        margin = level(values.get("ebit"), revenue)
        if revenue < revenue_floor or margin is None or abs(margin) > P["universe"]["maximumAbsMargin"]:
            rejected["invalid revenue or margin"] += 1
            continue
        prev = lookup.get((corp, year - 1), {}).get("values", {})
        assets, prev_assets = values.get("assets"), prev.get("assets")
        avg_assets = (assets + prev_assets) / 2 if assets and prev_assets and min(assets, prev_assets) > 0 else None
        yoy = level(revenue, prev.get("revenue", 0))
        cash = values.get("ocf")
        capex = values.get("capex")
        usable[corp, year] = {
            **row, "margin": margin, "revenue": revenue, "ebit": values["ebit"],
            "growth": yoy - 1 if yoy is not None else None, "turnover": level(revenue, avg_assets),
            "cash_margin": level(cash, revenue),
            "capex": abs(capex) if capex is not None else None,
            "capex_intensity": level(abs(capex), revenue) if capex is not None else None,
            "ocf": cash, "avg_assets": avg_assets, "roa_proxy": level(values["ebit"], avg_assets),
            "prior_assets": prev_assets,
        }
    candidates = [r for r in usable.values() if r["group"] and r["group"] != "FINANCIALS"]
    eligible = {}
    cells = grouped(candidates, lambda r: (r["year"], r["group"]))
    for rows in cells.values():
        if len(rows) < P["universe"]["minimumEligibleGroup"]:
            rejected["small group"] += len(rows)
            continue
        mid = median(r["margin"] for r in rows)
        ranks = quartiles({r["corp"]: r["margin"] for r in rows})
        for r in rows:
            eligible[r["corp"], r["year"]] = {**r, "median": mid, "rank": ranks[r["corp"]]}
    rejected["unknown or financial group"] = len(usable) - len(candidates)
    return usable, eligible, rejected


def pairs(horizon, usable, eligible, terminal):
    lo, hi = P["universe"]["origins"][str(horizon)]
    output = []
    for (corp, year), origin in sorted(eligible.items()):
        if not lo <= year <= hi:
            continue
        future = usable.get((corp, year + horizon))
        peer_future = eligible.get((corp, year + horizon))
        terminal_date = terminal.get(origin["ticker"])
        terminal_in_window = bool(terminal_date and f"{year+1}-06-01" <= terminal_date
                                  <= f"{year+horizon+1}-05-31")
        reason = None
        if future is None:
            reason = "recorded terminal action" if terminal_in_window else "no usable future account"
        elif future["group"] != origin["group"]:
            reason = "different or unknown future classification"
        elif peer_future is None:
            reason = "small future group"
        output.append({"origin": origin, "future": future,
                       "peer": peer_future if reason is None else None, "missingRankReason": reason})
    return output


def bootstrap(groups, metric, seed=4404):
    keys = sorted(groups)
    if len(keys) < 3:
        return None
    rng = np.random.default_rng(seed)
    sims = sorted(metric([groups[keys[i]] for i in rng.integers(0, len(keys), size=len(keys))])
                  for _ in range(2000))
    return [sims[50], sims[1949]]


def summarize_transitions(rows):
    table = [[0] * 4 for _ in range(4)]
    missing = Counter()
    missing_top = Counter()
    initial_top = 0
    peaks = []
    all_changes = []
    observed_margins = []
    for pair in rows:
        a, p, f = pair["origin"], pair["peer"], pair["future"]
        initial_top += a["rank"] == 4
        if f:
            observed_margins.append((a["margin"], f["margin"]))
        if p is None:
            reason = pair["missingRankReason"]
            missing[reason] += 1
            if a["rank"] == 4:
                missing_top[reason] += 1
            continue
        table[a["rank"] - 1][p["rank"] - 1] += 1
        start_gap = a["margin"] - a["median"]
        end_gap = p["margin"] - p["median"]
        all_changes.append(abs(end_gap) - abs(start_gap))
        if a["rank"] == 4:
            peaks.append((start_gap, end_gap, a["margin"], p["margin"]))
    top_observed = sum(table[3])
    misses = initial_top - top_observed
    if peaks:
        gaps = {k: median(row[i] for row in peaks) for i, k in enumerate(
            ("initialGap", "futureGap", "initialMargin", "futureMargin"))}
        gaps["medianPairedGapChange"] = median(row[1] - row[0] for row in peaks)
    else:
        gaps = None
    corr = None
    if len(observed_margins) > 1 and all(np.std(col) > 0 for col in zip(*observed_margins, strict=True)):
        corr = float(np.corrcoef(np.array(observed_margins).T)[0, 1])
    return {
        "originRows": len(rows), "issuers": len({r["origin"]["corp"] for r in rows}),
        "absoluteObserved": len(observed_margins), "absoluteMarginCorrelation": corr,
        "rankObserved": sum(map(sum, table)), "matrixRowsQ1ToQ4": table,
        "rankMissing": missing, "topMissing": missing_top,
        "initialTop": initial_top, "observedTop": top_observed,
        "topRetention": level(table[3][3], top_observed),
        "topMissingBounds": [level(table[3][3], initial_top), level(table[3][3] + misses, initial_top)],
        "topGap": gaps, "medianAbsGapChange": median(all_changes) if all_changes else None,
    }


def stable_peers(rows):
    output = []
    survivors = [r for r in rows if r["peer"]]
    for peers in grouped(survivors, lambda r: (r["origin"]["year"], r["origin"]["group"])).values():
        if len(peers) < P["universe"]["minimumEligibleGroup"]:
            continue
        a = {r["origin"]["corp"]: r["origin"]["margin"] for r in peers}
        b = {r["origin"]["corp"]: r["peer"]["margin"] for r in peers}
        rank_a, rank_b = quartiles(a), quartiles(b)
        median_a, median_b = median(a.values()), median(b.values())
        for row in peers:
            corp = row["origin"]["corp"]
            origin = dict(row["origin"], rank=rank_a[corp], median=median_a)
            peer = dict(row["peer"], rank=rank_b[corp], median=median_b)
            output.append({**row, "origin": origin, "peer": peer})
    return output


def known_large_acquisition(r):
    cash = r["raw"].get("acquisition_cash")
    prior = r["prior_assets"]
    return cash is not None and prior and prior > 0 and abs(cash) / prior >= 0.10


def describe(rows):
    by_group = {k: summarize_transitions(v) for k, v in grouped(rows, lambda r: r["origin"]["group"]).items()}
    yearly = {k: summarize_transitions(v) for k, v in grouped(rows, lambda r: r["origin"]["year"]).items()}
    counts_by_industry = {
        key: (stats["matrixRowsQ1ToQ4"][3][3], stats["observedTop"])
        for key, stats in by_group.items() if stats["observedTop"]
    }
    result = summarize_transitions(rows)
    result["sectorClusterInterval"] = bootstrap(
        counts_by_industry, lambda data: sum(a for a, _ in data) / sum(b for _, b in data))
    result["byIndustry"] = by_group
    result["byOrigin"] = yearly
    result["nonoverlapByOriginResidue"] = {
        residue: summarize_transitions([r for r in rows if r["origin"]["year"] % 3 == residue])
        for residue in range(3)
    }
    result["matchedPeerRanks"] = summarize_transitions(stable_peers(rows))
    result["unchangedIndustryAndPairedMargins"] = summarize_transitions([r for r in rows if r["peer"]])
    known = [r for r in rows if known_large_acquisition(r["origin"])
             or (r["future"] and known_large_acquisition(r["future"]))]
    sensitivity = [r for r in rows if not known_large_acquisition(r["origin"])
                   and not (r["future"] and known_large_acquisition(r["future"]))]
    result["taggedAcquisitionSensitivity"] = summarize_transitions(sensitivity)
    result["taggedAcquisitionSensitivity"]["removedRows"] = len(known)
    result["taggedAcquisitionSensitivity"]["bothEndpointTags"] = sum(
        r["future"] is not None and r["origin"]["raw"].get("acquisition_cash") is not None
        and r["future"]["raw"].get("acquisition_cash") is not None for r in rows
    )
    return result


FEATURES = (("growth", -0.50, 1.00), ("capex_intensity", 0, 1),
            ("turnover", 0, 5), ("cash_margin", -0.50, 0.50))
MODELS = ("last", "industry", "partial", "extended")


def design(rows, complete=False):
    columns = []
    for row in rows:
        a = row["origin"]
        base = [1, a["margin"], a["median"]]
        if complete:
            base.extend(min(hi, max(lo, a[field])) for field, lo, hi in FEATURES)
        columns.append(base)
    return np.array(columns)


def forecasts(rows, horizon, complete, leave_group_out=False):
    data = [r for r in rows if r["future"] and (
        not complete or all(r["origin"][field] is not None for field, _, _ in FEATURES))]
    years = sorted({r["origin"]["year"] for r in data if r["origin"]["year"] >= P["universe"]["validationStart"]})
    scored = []
    fits = []
    names = MODELS if complete else MODELS[:-1]
    for year in years:
        tests = [r for r in data if r["origin"]["year"] == year]
        past = [r for r in data if r["origin"]["year"] + horizon < year]
        for sector, test in grouped(tests, lambda r: r["origin"]["group"] if leave_group_out else "").items():
            train = [r for r in past if not leave_group_out or r["origin"]["group"] != sector]
            if len(train) < 100:
                continue
            target = np.array([r["future"]["margin"] for r in train])
            train_x = design(train, complete)
            test_x = design(test, complete)
            partial = np.linalg.lstsq(train_x[:, :3], target, rcond=None)[0]
            estimates = [test_x[:, 1], test_x[:, 2], test_x[:, :3] @ partial]
            if complete:
                beta = np.linalg.lstsq(train_x, target, rcond=None)[0]
                estimates.append(test_x @ beta)
            for row, pred in zip(test, zip(*estimates, strict=True), strict=True):
                errors = [float(p - row["future"]["margin"]) for p in pred]
                scored.append((row["origin"]["year"], row["origin"]["group"], errors))
            fits.append({"nTrain": len(train), "nTest": len(test), "origin": year, "heldIndustry": sector,
                         "trainedThroughOrigin": max(r["origin"]["year"] for r in train),
                         "partialCoefficients": partial.tolist(),
                         "extendedCoefficients": beta.tolist() if complete else None})
    if not scored:
        return {"scoredRows": 0, "fits": fits}
    cells = grouped(scored, lambda r: r[:2])
    cell_errors = {k: np.abs([r[2] for r in seq]).mean(axis=0) for k, seq in cells.items()}
    cells_by_sector = defaultdict(list)
    cells_by_year = defaultdict(list)
    for (stamp, group), errors in cell_errors.items():
        cells_by_sector[group].append(errors)
        cells_by_year[stamp].append(errors)
    all_errors = np.array([r[2] for r in scored])
    balanced = np.array(list(cell_errors.values())).mean(axis=0)
    comparison = (3, 2) if complete else (2, 0)
    i, j = comparison
    delta_samples = {k: [float(row[i] - row[j]) for row in v] for k, v in cells_by_sector.items()}
    return {
        "scoredRows": len(scored), "cells": len(cells), "fits": fits,
        "industryYearBalancedMAE": dict(zip(names, balanced.tolist(), strict=True)),
        "rowMAE": dict(zip(names, np.abs(all_errors).mean(axis=0).tolist(), strict=True)),
        "rowRMSE": dict(zip(names, np.sqrt((all_errors ** 2).mean(axis=0)).tolist(), strict=True)),
        "balancedMAEByOrigin": {k: dict(zip(names, np.mean(v, axis=0).tolist(), strict=True))
                                for k, v in cells_by_year.items()},
        "balancedMAEByIndustry": {k: dict(zip(names, np.mean(v, axis=0).tolist(), strict=True))
                                  for k, v in cells_by_sector.items()},
        "pairedContrast": f"{names[i]} minus {names[j]}",
        "pairedSectorClusterInterval": bootstrap(delta_samples, lambda x: float(np.mean([z for v in x for z in v]))),
    }


def case_snapshot(a):
    return {
        key: a[key] for key in ("ticker", "corp", "year", "group", "receipt", "available", "margin",
                                "revenue", "ocf", "avg_assets", "ebit", "roa_proxy", "capex")
    }


def asset_rank_and_goodwill(eligible):
    asset_rank = {}
    goodwill_cases = []
    goodwill_rows = 0
    goodwill_changes = 0
    for cell in grouped(eligible.values(), lambda r: (r["year"], r["group"])).values():
        proxy = {r["corp"]: r["roa_proxy"] for r in cell if r["roa_proxy"] is not None}
        if len(proxy) >= P["universe"]["minimumEligibleGroup"]:
            for corp, rank in quartiles(proxy).items():
                asset_rank[corp, cell[0]["year"]] = rank
        covered = [r for r in cell if r["roa_proxy"] is not None and r.get("avg_goodwill") is not None
                   and 0 <= r["avg_goodwill"] < r["avg_assets"]]
        if len(covered) < P["universe"]["minimumEligibleGroup"]:
            continue
        inc = quartiles({r["corp"]: r["roa_proxy"] for r in covered})
        exc = quartiles({r["corp"]: r["ebit"] / (r["avg_assets"] - r["avg_goodwill"]) for r in covered})
        goodwill_rows += len(covered)
        for r in covered:
            i, j = inc[r["corp"]], exc[r["corp"]]
            goodwill_changes += i != j
            if abs(i - j) >= 2:
                goodwill_cases.append({**case_snapshot(r), "groupRows": len(covered),
                                       "quartileInc": i, "quartileExc": j, "avgGoodwill": r["avg_goodwill"],
                                       "exGoodwillProxy": r["ebit"] / (r["avg_assets"] - r["avg_goodwill"])})
    goodwill_cases.sort(key=lambda r: (r["year"], r["corp"]))
    return asset_rank, {
        "rows": goodwill_rows, "anyQuartileChange": goodwill_changes,
        "atLeastTwoQuartiles": len(goodwill_cases), "examples": goodwill_cases[:3],
    }


def case_study(study_rows, usable, asset_rank):
    cases = defaultdict(list)
    support = Counter()
    for row in study_rows:
        a, b, peer = row["origin"], row["future"], row["peer"]
        if not b:
            continue
        info = {"origin": case_snapshot(a), "target": case_snapshot(b)}
        sales_growth = (b["revenue"] / a["revenue"]) ** (1 / 3) - 1
        if a["rank"] == 4 and peer and peer["rank"] == 4:
            support["stagnant_sales"] += 1
            if sales_growth <= 0:
                cases["stagnant_sales"].append({**info, "revenueCagr": sales_growth})
        if a["ocf"] is not None and b["ocf"] is not None:
            support["faster_growth_worse_ocf"] += 1
            if sales_growth >= 0.10 and b["ocf"] < a["ocf"] and b["cash_margin"] < a["cash_margin"]:
                cases["faster_growth_worse_ocf"].append({**info, "revenueCagr": sales_growth})
        if a["rank"] == 1 and peer:
            interim = [usable.get((a["corp"], a["year"] + lag)) for lag in (1, 2)]
            if all(interim):
                support["sustained_margin_recovery"] += 1
                if (peer["rank"] == 4 and b["margin"] > 0 and b["margin"] - a["margin"] >= 0.05
                        and all(x["margin"] > a["margin"] for x in interim)):
                    cases["sustained_margin_recovery"].append(
                        {**info, "interimMargins": [x["margin"] for x in interim],
                         "interimReceipts": [x["receipt"] for x in interim]})
        if asset_rank.get((a["corp"], a["year"])) == 4 and b["avg_assets"]:
            asset_change = b["avg_assets"] - a["avg_assets"]
            if asset_change >= 0.10 * a["avg_assets"]:
                support["low_added_asset_profit"] += 1
                ratio = (b["ebit"] - a["ebit"]) / asset_change
                if ratio < 0.05:
                    cases["low_added_asset_profit"].append({**info, "changeEbitPerChangeAvgAssets": ratio,
                                                           "avgAssetGrowth": asset_change / a["avg_assets"]})
    output = {}
    for name, n in support.items():
        selected = sorted(cases[name], key=lambda r: (r["origin"]["year"], r["origin"]["corp"]))
        output[name] = {"eligible": n, "count": len(selected), "examples": selected[:3]}
    return output


def group_and_growth_descriptors(rows):
    with_capex = [r for r in rows if r["peer"] and r["origin"]["capex"] is not None
                  and r["peer"]["capex"] is not None]
    by_cell = grouped(with_capex, lambda r: (r["origin"]["year"], r["origin"]["group"]))
    industry_cases = []
    for (year, industry), rr in sorted(by_cell.items()):
        if len(rr) < P["universe"]["minimumEligibleGroup"]:
            continue
        profiles = []
        for side in ("origin", "peer"):
            profiles.append({key: median(r[side][key] for r in rr) for key in ("capex", "margin")})
        a, b = profiles
        growth = b["capex"] / a["capex"] - 1 if a["capex"] > 0 else None
        if growth is not None:
            industry_cases.append({"origin": year, "industry": industry, "n": len(rr), "capexChange": growth,
                                   "marginChange": b["margin"] - a["margin"], "initialMargin": a["margin"]})
    rising = [r for r in industry_cases if r["capexChange"] >= 0.25 and r["marginChange"] >= -0.01]
    flat = []
    for cells in grouped(industry_cases, lambda r: r["origin"]).values():
        if len(cells) < 4:
            continue
        ranks = quartiles({r["industry"]: r["initialMargin"] for r in cells})
        flat.extend(r for r in cells if ranks[r["industry"]] == 4 and r["capexChange"] <= 0)

    features = []
    for row in rows:
        a, b = row["origin"], row["future"]
        if not b or any(x[key] is None for x in (a, b) for key in ("capex", "ocf", "turnover")):
            continue
        growth = (b["revenue"] / a["revenue"]) ** (1 / 3) - 1
        if growth < 0.10:
            continue
        features.append({"salesCagr": growth, "marginChange": b["margin"] - a["margin"],
                         "cashMarginChange": b["cash_margin"] - a["cash_margin"],
                         "capexIntensityChange": b["capex_intensity"] - a["capex_intensity"],
                         "turnoverChange": b["turnover"] - a["turnover"],
                         "cashResidualMarginChange": (b["ocf"] - b["capex"]) / b["revenue"]
                         - (a["ocf"] - a["capex"]) / a["revenue"]})
    distribution = {}
    for key in features[0] if features else []:
        xs = [r[key] for r in features]
        distribution[key] = {"q25MedianQ75": np.quantile(xs, [0.25, 0.50, 0.75]).tolist(),
                             "negative": sum(x < 0 for x in xs)}
    return {
        "completeMatchedCapexIndustryCells": len(industry_cases),
        "capexRises25MarginNoWorseThan1pp": {"count": len(rising), "examples": rising[:3]},
        "highMarginIndustryNonpositiveCapex": {"count": len(flat), "examples": flat[:3]},
        "fastGrowersCompleteRows": len(features), "fastGrowersDistribution": distribution,
    }


def run(lookup, terminal):
    for (corp, year), r in lookup.items():
        before = lookup.get((corp, year - 1), {}).get("raw", {}).get("goodwill")
        now = r["raw"].get("goodwill")
        r["avg_goodwill"] = (before + now) / 2 if before is not None and now is not None else None

    usable, eligible, excluded = construct(lookup, P["universe"]["minimumRevenueKRW"])
    robust_usable, robust_eligible, _ = construct(lookup, P["universe"]["robustRevenueKRW"])
    out = {}
    eligible_groups = grouped(eligible.values(), lambda r: r["group"])
    sample = {
        key: {"rows": len(rows), "issuers": len({r["corp"] for r in rows}),
              "years": sorted({r["year"] for r in rows})} for key, rows in eligible_groups.items()
    }
    sample_issuers = {}
    for corp, rr in grouped(eligible.values(), lambda r: r["corp"]).items():
        sample_issuers[corp] = {"ticker": rr[0]["ticker"], "years": sorted(r["year"] for r in rr),
                                "industries": sorted({r["group"] for r in rr})}
    asset_ranks, goodwill = asset_rank_and_goodwill(eligible)
    roa_top = [(r["rank"] == 4, asset_ranks[k] == 4) for k, r in eligible.items() if k in asset_ranks]
    for h in (1, 3):
        rows = pairs(h, usable, eligible, terminal)
        observed = [r for r in rows if r["peer"]]
        main = describe(rows)
        main["revenueFloorSensitivity"] = summarize_transitions(
            pairs(h, robust_usable, robust_eligible, terminal))
        main["forecastCommonExtended"] = forecasts(rows, h, complete=True)
        main["forecastFullCore"] = forecasts(rows, h, complete=False)
        main["forecastIndustryHoldout"] = forecasts(rows, h, complete=True, leave_group_out=True)
        main["terminalInSourceIssuerSet"] = sorted({a["ticker"] for a in usable.values()
                                                    if a["ticker"] in terminal})
        if h == 3:
            main["primaryEligible"] = (len(observed) >= 250
                                       and len({r["origin"]["group"] for r in observed}) >= 5)
            main["examples"] = case_study(rows, usable, asset_ranks)
            main["groupCapexAndGrowth"] = group_and_growth_descriptors(rows)
        out[h] = main
    return {
        "panelExclusions": excluded, "panelObservations": len(eligible),
        "byIndustry": sample, "byIssuer": sample_issuers,
        "assetProxy": {"coverage": len(roa_top), "marginTop": sum(a for a, _ in roa_top),
                       "assetTop": sum(b for _, b in roa_top), "bothTop": sum(a and b for a, b in roa_top),
                       "constantTaxScalingRankUnchanged": [0.20, 0.30],
                       "goodwillSensitivity": goodwill},
        "horizons": out,
    }


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2, sort_keys=True) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=STUDY_DIR)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    lookup, terminal, kr_audit = read_kr()
    us_audit = read_us()
    digest = hashlib.sha256(PROTOCOL_PATH.read_bytes()).hexdigest()
    write_json(args.output / "source-audit.json", {"protocolSha256": digest, "sources": BLOB_RECEIPTS,
                                                  "kr": kr_audit, "us": us_audit})
    write_json(args.output / "results.json", {"protocolSha256": digest, **run(lookup, terminal)})


if __name__ == "__main__":
    main()
