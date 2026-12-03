"""Build and evaluate Korea quarterly margin-shift labels, with accounting data only."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import subprocess
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import median

import numpy as np

from pipeline import dart_derive

HERE = Path(__file__).resolve().parent
PROTOCOL = (HERE / "protocol.json").read_bytes()
SPEC = json.loads(PROTOCOL)
MAIN, KR = SPEC["main"], SPEC["krAccounting"]
CODES = ("11013", "11012", "11014", "11011")
ACCOUNTS = {"revenue": "매출액", "ebit": "영업이익", "ocf": "영업활동현금흐름", "capex": "유형자산의취득"}
TAGS = {
    "inventory": ("BS", ("Inventories",)),
    "receivables": ("BS", ("TradeAndOtherCurrentReceivables",)),
    "payables": ("BS", ("TradeAndOtherCurrentPayables",)),
    "cogs": ("IS/CIS", ("CostOfSales",)),
    "cf_inventory": ("CF", ("AdjustmentsForDecreaseIncreaseInInventories",)),
    "cf_receivables": ("CF", ("AdjustmentsForDecreaseIncreaseInTradeAccountReceivable",)),
    "cf_payables": ("CF", ("AdjustmentsForIncreaseDecreaseInTradeAccountPayable",)),
    "acquisition_cash": ("CF", ("CashFlowsFromObtainingControlOfSubsidiariesOrOtherBusinesses",)),
}
NAMES = ("A", "B", "C", "D")
DIRECTIONS = {-1: "decline", 1: "improvement"}
RECEIPTS = {}
FIRST, LAST, TEST = 2017 * 4, 2025 * 4 + 1, 2021 * 4


def git_blob(commit, path):
    ref = f"{commit}:{path}"
    data = subprocess.check_output(["git", "show", ref])
    RECEIPTS[ref] = {
        "sha256": hashlib.sha256(data).hexdigest(),
        "gitBlob": hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest(),
        "size": len(data),
    }
    return gzip.decompress(data) if path.endswith(".gz") else data


def quarter(q):
    return f"{q//4}Q{q%4+1}"


def end_date(q):
    y, i = divmod(q, 4)
    m, d = ((3, 31), (6, 30), (9, 30), (12, 31))[i]
    return date(y, m, d)


def cutoff(q):
    y, i = divmod(q, 4)
    return date(y + int(i == 3), (6, 9, 12, 4)[i], 15 if i == 3 else 1)


def seq(lines):
    return (json.loads(line) for line in lines.splitlines())


def groupby(rows, key):
    result = defaultdict(list)
    for row in rows:
        result[key(row)].append(row)
    return result


def amount(value):
    try:
        return int(str(value).replace(",", ""))
    except ValueError:
        return None


def div(a, b):
    return a / b if a is not None and b is not None and b > 0 else None


def yoy(a, b):
    ratio = div(a, b)
    return ratio - 1 if ratio is not None else None


def industry_at(timeline, ticker, day):
    hits = [x for x in timeline.get(ticker, [])
            if (x["start"] is None or x["start"] <= day) and (x["end"] is None or day < x["end"])]
    if len(hits) == 1 and "PREFERRED" not in hits[0].get("status", ""):
        return hits[0].get("research_industry_id")
    return None


def raw_values(row):
    found = {}
    for field, (sections, tags) in TAGS.items():
        if field == "cogs" and row["reportCode"] != "11011":
            column = "thstrm_add_amount"
        else:
            column = "thstrm_amount"
        entries = {
            value for item in row["rows"]
            if item.get("sj_div") in sections.split("/") and item.get("currency") == "KRW"
            and item.get("account_id", "").rsplit("_", 1)[-1] in tags
            if (value := amount(item.get(column))) is not None
        }
        if len(entries) == 1:
            found[field] = entries.pop()
    return found


def read_data():
    snapshot = json.loads(git_blob(MAIN, "research_specs/kr-repaired-accounting-snapshot-v1.json"))
    timeline = json.loads(git_blob(MAIN, "data/kr-industry-membership-foundation-v4/state/intervals.json.gz"))
    terms = json.loads(git_blob(MAIN, "data/kr-terminal-corporate-actions.json"))["actions"]
    terminals = {x["oldSecurity"]: x["effectiveDate"] or x["lastTradingDate"] for x in terms}
    files = []
    raw = {}
    audits = defaultdict(Counter)
    for year in range(2015, 2027):
        name = f"dart-{year}.jsonl.gz"
        path = f"ledger/fundamentals/kr-candidate-merged/{name}"
        files.extend(seq(git_blob(KR, path)))
        assert RECEIPTS[f"{KR}:{path}"]["sha256"] == snapshot["shards"][name]["fileSha256"]
        for row in seq(git_blob(KR, f"ledger/fundamentals/kr-raw/raw-{year}.jsonl.gz")):
            if row["fsDiv"] != "CFS":
                continue
            key = (row["corpCode"], year, row["reportCode"], row["ticker"], tuple(row["receiptNos"]))
            if key in raw:
                raise ValueError(f"Ambiguous raw receipt identity {key}")
            raw[key] = raw_values(row)

    identities = Counter((r["corpCode"], r["fiscalYear"], r["reportCode"]) for r in files)
    tickers = defaultdict(set)
    for r in files:
        tickers[r["corpCode"]].add(r["ticker"])
    panel = defaultdict(dict)
    for r in files:
        corp, ticker, y, code = r["corpCode"], r["ticker"], r["fiscalYear"], r["reportCode"]
        q = int(y) * 4 + CODES.index(code)
        a = audits[quarter(q)]
        a["candidateRows"] += 1
        rs = r["receiptNos"]
        if r["fsDiv"] != "CFS" or r["currency"] != "KRW":
            a["outsideCfsKrw"] += 1
            continue
        if (len(rs) != 1 or rs[0][:8] != r["availableFrom"].replace("-", "")
                or identities[corp, y, code] != 1 or len(tickers[corp]) != 1):
            a["badReceiptOrIdentity"] += 1
            continue
        filed = date.fromisoformat(r["availableFrom"])
        if not end_date(q) < filed < cutoff(q):
            a["outsideDateWindow"] += 1
            continue
        r = {**r, "accounts": dict(r["accounts"])}
        for field in ("revenue", "ebit"):
            name = ACCOUNTS[field]
            if r["accounts"].get(name, {}).get("statement") not in {"CIS", "IS"}:
                r["accounts"].pop(name, None)
        fields = raw.get((corp, y, code, ticker, tuple(rs)))
        a["eligibleCfs"] += 1
        a["sameReceiptRaw"] += fields is not None
        a.update(f"tag_{k}" for k in fields or {})
        a.update(f"cumulative_{field}" for field, name in ACCOUNTS.items()
                 if dart_derive.cumulative_amount(r, name) is not None)
        panel[corp][q] = {"filing": r, "filed": filed, "raw": fields or {},
                          "sector": industry_at(timeline, ticker, (cutoff(q)-timedelta(days=1)).isoformat())}
    # Ancillary audits use accounting and published source records only.
    previous = json.loads(git_blob(SPEC["priorMission"], "research/xman_mission_04/source-audit.json"))
    release = "research/industry_first_release_v1/data/kr-export-items-by-release.csv"
    exports = list(csv.DictReader(io.StringIO(git_blob("6b1f1d57", release).decode("utf-8-sig"))))
    macro = json.loads(git_blob(MAIN, "data/bok-policy-rates.json"))
    related = {"usPreviousPhysicalAudit": {k: previous["us"][k] for k in
                                          ("forms", "ciks", "annual10K", "preJuneSectorSnapshots")},
               "motieReleaseRows": len(exports), "motieColumns": list(exports[0]),
               "bokMetadataFields": list(macro) if isinstance(macro, dict) else None,
               "bokListRows": len(macro) if isinstance(macro, list) else
               {k: len(v) for k, v in macro.items() if isinstance(v, list)}}
    return panel, terminals, {"quarterAudit": audits, "sourceIssuers": len(panel),
                              "terminalRecords": len(terms), "related": related}


def cum(p, q, field):
    r = p.get(q)
    if not r:
        return None
    if field in ACCOUNTS:
        return dart_derive.cumulative_amount(r["filing"], ACCOUNTS[field])
    return r["raw"].get(field)


def endpoints(q, width):
    prior = q - width
    if prior % 4 == 3:
        return [(q, 1)]
    if prior // 4 == q // 4:
        return [(q, 1), (prior, -1)]
    return [(q, 1), (prior // 4 * 4 + 3, 1), (prior, -1)]


def window(p, q, width, field):
    parts = [(cum(p, k, field), multiplier) for k, multiplier in endpoints(q, width)]
    return sum(v * mult for v, mult in parts) if all(v is not None for v, _ in parts) else None


def receipt_chain(p, q, width):
    return ":".join(p[k]["filing"]["receiptNos"][0] for k, _ in endpoints(q, width))


def midpoint(p, q):
    revenue, ebit = (window(p, q, 2, f) for f in ("revenue", "ebit"))
    margin = div(ebit, revenue)
    if revenue is None or revenue < 500_000_000 or margin is None or abs(margin) > 1:
        return None
    dates = [p[k]["filed"] for k, _ in endpoints(q, 2)]
    return {"margin": margin, "revenue": revenue, "ebit": ebit, "seen": max(dates),
            "receipts": receipt_chain(p, q, 2)}


def states(book):
    out = {}
    for q, r in sorted(book.items()):
        flows = {f: window(book, q, 4, f) for f in (*ACCOUNTS, "cogs")}
        rev = flows["revenue"]
        m = div(flows["ebit"], rev)
        if rev is None or rev < 1_000_000_000 or m is None or abs(m) > 1:
            continue
        out[q] = {**flows, "margin": m, "inventory": r["raw"].get("inventory"),
                  "stock_receivables": r["raw"].get("receivables"), "stock_payables": r["raw"].get("payables"),
                  "assets": dart_derive.level_amount(r["filing"], "자산총계"), "receipt": r["filing"]["receiptNos"][0],
                  "available": r["filed"], "sector": r["sector"], "ticker": r["filing"]["ticker"],
                  "acquisition": r["raw"].get("acquisition_cash")}
    return out


def classify(full, h1, h2, full_cut=0.03, half_cut=0.02):
    if full is None:
        return None
    for k in (1, -1):
        if k*full >= full_cut and min(k*h1, k*h2) >= half_cut:
            return k
    return 0


def label(book, ss, q, row, terminals):
    old1, old2 = (midpoint(book, q+d) for d in (-2, 0))
    new1, new2 = (midpoint(book, q+d) for d in (2, 4))
    f = ss.get(q+4)
    industry4 = book.get(q+4, {}).get("sector")
    action = terminals.get(row["ticker"])
    term = bool(action and cutoff(q).isoformat() <= action < cutoff(q+4).isoformat())
    reason = None
    if not old1 or not old2:
        reason = "BASE_HALVES_MISSING"
    elif not f or not new1 or not new2:
        reason = "TERMINAL_RECORDED" if term else "FUTURE_CHAIN_MISSING"
    flags = [(v["acquisition"], (ss.get(k-4) or {}).get("assets"))
             for k, v in ss.items() if q <= k <= q+4 and v["acquisition"] is not None]
    big = any(abs(a) >= .10*b for a, b in flags if b is not None and b > 0)
    row.update({"terminalInWindow": term, "knownLargeAcquisition": big, "acquisitionTags": len(flags),
                "futureIndustry": industry4, "missingLabel": reason})
    if reason:
        return
    full, h1, h2 = f["margin"]-row["margin"], new1["margin"]-old1["margin"], new2["margin"]-old2["margin"]
    event = classify(full, h1, h2)
    if event:
        subtype = DIRECTIONS[event]
    elif abs(full) < .03 and max(abs(h1), abs(h2)) < .02:
        subtype = "stable"
    elif abs(h1) >= .02 and (full if h1 > 0 else -full) < .03 and (h2 if h1 > 0 else -h2) < .02:
        subtype = "temporary"
    else:
        subtype = "mixed"
    midterm = ss.get(q+8)
    longterm = ss.get(q+12)
    row.update({"delta": full, "h1": h1, "h2": h2, "event": event, "subtype": subtype,
                "earlyHalfPub": new1["seen"].isoformat(), "finalHalfPub": new2["seen"].isoformat(),
                "earlyHalfReceipts": new1["receipts"], "finalHalfReceipts": new2["receipts"],
                "baseFirstHalfMargin": old1["margin"], "baseSecondHalfMargin": old2["margin"],
                "baseFirstHalfReceipts": old1["receipts"], "baseSecondHalfReceipts": old2["receipts"],
                "firstFutureHalfMargin": new1["margin"], "secondFutureHalfMargin": new2["margin"],
                "finalMargin": f["margin"], "finalReceipt": f["receipt"],
                "finalTTMReceipts": receipt_chain(book, q+4, 4),
                "futureSalesGrowth": yoy(f["revenue"], row["revenue"]),
                "leadDays": (new1["seen"]-cutoff(q)).days,
                "daysToFirstFiscalEnd": (end_date(q+1)-cutoff(q)).days,
                "delta2y": midterm["margin"]-row["margin"] if midterm else None,
                "delta3y": longterm["margin"]-row["margin"] if longterm else None})


def construct(panel, terminals):
    origins = []
    screened = defaultdict(Counter)
    for corp, book in sorted(panel.items()):
        ss = states(book)
        for q in range(FIRST, LAST+1):
            a, past, prev = (ss.get(q+d) for d in (0, -4, -1))
            if not all((a, past, prev)):
                continue
            fields = screened[quarter(q)]
            fields["financialTriple"] += 1
            if a["sector"] in (None, "FINANCIALS"):
                fields["outsideDatedNonfinancialIndustry"] += 1
                continue
            g = yoy(a["revenue"], past["revenue"])
            inv, inv0 = div(a["inventory"], a["revenue"]), div(past["inventory"], past["revenue"])
            inventory_jump = inv - inv0 if inv is not None and inv0 is not None and min(inv, inv0) >= 0 else None
            inventory = None
            if inventory_jump is not None:
                inventory = "neutral"
                if inventory_jump >= .02 and g <= 0:
                    inventory = "overhang"
                if inventory_jump <= -.02 and g >= .05:
                    inventory = "release_with_growth"
            pastprev = ss.get(q-5)
            growth0 = yoy(prev["revenue"], pastprev["revenue"]) if pastprev else None
            ocf, ocf0 = (div(v["ocf"], v["revenue"]) for v in (a, prev))
            capex = abs(a["capex"]) if a["capex"] is not None else None
            capex0 = abs(past["capex"]) if past["capex"] is not None else None
            issues = book[q]["raw"]
            row = {
                "corp": corp, "q": q, "origin": quarter(q), "originCutoff": cutoff(q).isoformat(),
                "labelCutoff": cutoff(q+4).isoformat(), "receipt": a["receipt"],
                "filingDay": a["available"].isoformat(), "sector": a["sector"], "ticker": a["ticker"],
                "inventoryState": inventory, "intensityChange": inventory_jump, "salesGrowth": g,
                "inventoryKRW": a["inventory"], "priorInventoryKRW": past["inventory"],
                "priorInventoryReceipt": past["receipt"],
                "originTTMReceipts": receipt_chain(book, q, 4),
                "pastTTMReceipts": receipt_chain(book, q-4, 4),
                "recentPriorTTMReceipts": receipt_chain(book, q-1, 4),
                "margin": a["margin"], "revenue": a["revenue"], "C": .5*(a["margin"]-past["margin"]),
                "A": 0.0, "quarterMarginChange": a["margin"]-prev["margin"],
                "growthAcceleration": g-growth0 if growth0 is not None else None,
                "quarterOcfMarginChange": ocf-ocf0 if ocf is not None and ocf0 is not None else None,
                "inventoryYoY": yoy(a["inventory"], past["inventory"]),
                "capexYoY": yoy(capex, capex0), "ocfMargin": ocf,
                "inventoryDays": div(a["inventory"] * 365 if a["inventory"] is not None else None, a["cogs"]),
                "receivableDays": div(a["stock_receivables"]*365 if a["stock_receivables"] is not None else None,
                                      a["revenue"]),
                "payableDays": div(a["stock_payables"]*365 if a["stock_payables"] is not None else None, a["cogs"]),
                "cashWorkingCapitalTags": sum(f in issues for f in ("cf_inventory", "cf_receivables", "cf_payables")),
            }
            origins.append(row)
    out = []
    for (q, sector), items in groupby(origins, lambda x: (x["q"], x["sector"])).items():
        if len(items) < 8:
            screened[quarter(q)]["smallGroup"] += len(items)
            continue
        peer = median(r["margin"] for r in items)
        for r in items:
            r["B"] = .5*(peer-r["margin"])
            r["industryMedian"] = peer
        out.extend(items)
    # Use future chains only after origin selection and baseline calculation.
    for corp, block in groupby(out, lambda x: x["corp"]).items():
        p = panel[corp]
        ss = states(p)
        for row in block:
            label(p, ss, row["q"], row, terminals)
    return sorted(out, key=lambda x: (x["q"], x["corp"])), screened


def fit_and_score(origins):
    input_ready = [r for r in origins if r["inventoryState"]]
    common = [r for r in input_ready if "event" in r]
    current = groupby([r for r in input_ready if r["q"] >= TEST], lambda r: r["q"])
    fits = []
    kept, held = [], []
    for q, fold in sorted(current.items()):
        trained = [r for r in common if r["q"] + 4 < q]
        if len(trained) < 250:
            continue
        for sector, evaluations in [("all", fold), *groupby(fold, lambda r: r["sector"]).items()]:
            train = [r for r in trained if r["sector"] != sector]
            if len(train) < 250:
                continue
            coeff, support = {}, {}
            for state in ("overhang", "release_with_growth"):
                diff = [r["delta"]-r["C"] for r in train if r["inventoryState"] == state]
                coeff[state] = float(np.clip(sum(diff)/(len(diff)+30), -.10, .10))
                support[state] = len(diff)
            fits.append({"quarter": quarter(q), "heldIndustry": None if sector == "all" else sector,
                         "nTrain": len(train), "nForecast": len(evaluations),
                         "nTest": sum("event" in r for r in evaluations), "statesTrain": support,
                         "pastLabelCutoffMax": max(r["labelCutoff"] for r in train),
                         "coefficients": coeff})
            for r in evaluations:
                value = r["C"] + coeff.get(r["inventoryState"], 0)
                if sector == "all":
                    r["D"] = value
                    if "event" in r:
                        kept.append(r)
                else:
                    r["D_held"] = value
                    if "event" in r:
                        held.append({**r, "D": value})
    return kept, held, fits


def alarm(x, cut=.03):
    return int(x >= cut)-int(x <= -cut)


def episodes(rows):
    groups = []
    for block in groupby(rows, lambda r: r["corp"]).values():
        current = []
        for r in sorted(block, key=lambda r: r["q"]):
            event = r["event"]
            if current and (not event or event != current[-1]["event"] or r["q"] != current[-1]["q"]+1):
                groups.append(current)
                current = []
            if event:
                current.append(r)
        if current:
            groups.append(current)
    return groups


def f1(tp, alerts, n):
    return 2*tp/max(alerts+n, 1)


def counts_metrics(matrix):
    directions = {}
    for i, name in enumerate(("decline", "improvement")):
        tp, alerts, true = (int(x) for x in matrix[i])
        directions[name] = {"support": true, "alerts": alerts, "correct": tp, "precision": div(tp, alerts),
                            "recall": div(tp, true), "f1": f1(tp, alerts, true)}
    return directions


def matrix_metrics(rows, model, cut=.03):
    pred = [alarm(r[model], cut) for r in rows]
    return np.array([(sum(p == d and r["event"] == d for p, r in zip(pred, rows, strict=True)),
                      pred.count(d), sum(r["event"] == d for r in rows)) for d in (-1, 1)])


def macro_f1(matrix):
    return sum(f1(*ct) for ct in matrix)/2


def evaluate(rows, names=NAMES, warn=.03):
    groups = episodes(rows)
    n = len(rows)
    events = sum(r["event"] != 0 for r in rows)
    out = {"n": n, "issuers": len({r["corp"] for r in rows}), "eventRows": events,
           "baseRate": div(events, n), "episodeCount": len(groups),
           "alwaysNoTransitionAccuracy": div(n-events, n), "models": {}}
    if not rows:
        return out
    for m in names:
        pairs = [(alarm(r[m], warn), r) for r in rows]
        deltaerrors = np.array([r[m] - r["delta"] for r in rows])
        matrix = matrix_metrics(rows, m, warn)
        directions = counts_metrics(matrix)
        alerts = sum(p != 0 for p, _ in pairs)
        correct = sum(p != 0 and p == r["event"] for p, r in pairs)
        leads = [r["leadDays"] for p, r in pairs if p != 0 and p == r["event"] and r["leadDays"] > 0]
        lead_to_fiscal_end = [r["daysToFirstFiscalEnd"] for p, r in pairs if p != 0 and p == r["event"]]
        for d, name in DIRECTIONS.items():
            ee = [block for block in groups if block[0]["event"] == d]
            hit = sum(any(alarm(x[m], warn) == d and x["leadDays"] > 0 for x in block) for block in ee)
            directions[name].update({"episodes": len(ee), "detectedEpisodes": hit, "episodeRecall": div(hit, len(ee))})
        out["models"][m] = {"macroF1": macro_f1(matrix), "cohortAlerts": alerts, "correctAlerts": correct,
                            "alertPrecision": div(correct, alerts), "alertRecall": div(correct, events),
                            "noTransitionFalseAlert": div(sum(p != 0 and r["event"] == 0 for p, r in pairs), n-events),
                            "wrongOrFalseAmongAlerts": div(alerts-correct, alerts),
                            "nonpositivePublicationLeadCorrectAlerts": correct-len(leads),
                            "correctAlertLeadDaysMedian": median(leads) if leads else None,
                            "leadToFirstFuturePeriodEndMedian": median(lead_to_fiscal_end) if lead_to_fiscal_end else None,
                            "correctAlertsBeforeFirstFuturePeriodEnd": sum(x > 0 for x in lead_to_fiscal_end),
                            "mae": float(np.abs(deltaerrors).mean()), "rmse": float(np.sqrt(
                                (deltaerrors ** 2).mean())), "directions": directions}
    return out


def paired_ranges(rows, group, repetitions=2000):
    blocks = groupby(rows, lambda r: r[group])
    if len(blocks) < 4:
        return None
    keys = sorted(blocks)
    tables = np.array([[matrix_metrics(blocks[k], m) for m in ("C", "D")] for k in keys])
    err = np.array([(len(blocks[k]), sum(abs(r["D"]-r["delta"])-abs(r["C"]-r["delta"])
                                        for r in blocks[k])) for k in keys])
    rng = np.random.default_rng(4405)
    observations = []
    for _ in range(repetitions):
        index = rng.integers(0, len(keys), size=len(keys))
        c, d = tables[index].sum(axis=0)
        n, err_difference = err[index].sum(axis=0)
        observations.append((macro_f1(d)-macro_f1(c), err_difference/n))
    limits = np.quantile(observations, [.025, .975], axis=0).T.tolist()
    return {"groups": len(keys), "DminusCMacroF1": limits[0], "DminusCMAE": limits[1]}


def leave_one_issuer(rows):
    all_counts = {m: matrix_metrics(rows, m) for m in ("C", "D")}
    deltas = {}
    for company, sub in groupby(rows, lambda x: x["corp"]).items():
        fc, fd = (macro_f1(all_counts[m]-matrix_metrics(sub, m)) for m in ("C", "D"))
        deltas[company] = fd-fc
    if not deltas:
        return None
    lower, higher = min(deltas, key=deltas.get), max(deltas, key=deltas.get)
    return {"min": [lower, deltas[lower]], "max": [higher, deltas[higher]]}


def counterexamples(rows):
    selected = defaultdict(list)
    denominators = Counter()
    for r in rows:
        if "event" not in r:
            continue
        e = r["event"]
        scenarios = [
            ("growth_without_persistent_improvement", r["salesGrowth"] >= .10, e != 1),
            ("brief_profit_after_loss", r["margin"] < 0,
             r["firstFutureHalfMargin"] > 0 > r["secondFutureHalfMargin"] and e != 1),
            ("capex_growth_then_improvement", r["capexYoY"] is not None and r["capexYoY"] >= .25, e == 1),
            ("capex_growth_then_decline", r["capexYoY"] is not None and r["capexYoY"] >= .25, e == -1),
            ("inventory_growth_then_sales_growth", r["inventoryYoY"] is not None and r["inventoryYoY"] >= .10,
             r["futureSalesGrowth"] >= .10),
            ("inventory_growth_then_margin_decline", r["inventoryYoY"] is not None and r["inventoryYoY"] >= .10, e == -1),
            ("poor_margin_then_improvement", r["margin"] <= 0, e == 1),
            ("higher_margin_then_decline", r["margin"]-r["industryMedian"] >= .05, e == -1),
        ]
        for key, base, target in scenarios:
            if base:
                denominators[key] += 1
                if target:
                    selected[key].append(r)
    fields = ("ticker", "corp", "origin", "receipt", "finalReceipt", "sector", "margin", "delta", "h1", "h2",
              "firstFutureHalfMargin", "secondFutureHalfMargin", "salesGrowth", "futureSalesGrowth",
              "inventoryYoY", "capexYoY", "event")
    return {k: {"eligible": n, "count": len(selected[k]),
                "examples": [{f: r.get(f) for f in fields} for r in selected[k][:2]]}
            for k, n in denominators.items()}


def persistence(rows):
    result = {}
    for d, name in DIRECTIONS.items():
        selected = [r for r in rows if r.get("event") == d]
        observed = [r for r in selected if r["delta3y"] is not None]
        joint = [r for r in observed if r["delta2y"] is not None]
        result[name] = {"labeled": len(selected), "threeYearObserved": len(observed),
                        "twoAndThreeYearObserved": len(joint),
                        "sameDirectionThreeYear": sum(d*r["delta3y"] >= .03 for r in observed),
                        "sameDirectionAtBoth": sum(min(d*r["delta2y"], d*r["delta3y"]) >= .03 for r in joint),
                        "calendarMatureBy2026Q2": sum(r["q"]+12 <= 2026*4+1 for r in selected)}
    return result


def describe_state(rows):
    out = {}
    for k, sub in groupby(rows, lambda r: r["inventoryState"] or "missing").items():
        resolved = [r for r in sub if "event" in r]
        out[k] = {"originRows": len(sub), "unresolved": len(sub)-len(resolved),
                  "outcomes": Counter(r["subtype"] for r in resolved),
                  "meanMarginDelta": sum(r["delta"] for r in resolved)/len(resolved) if resolved else None}
    return out


def diagnostics(pred, fits):
    states = {}
    for name, group in groupby(pred, lambda r: r["inventoryState"]).items():
        changes = [(r, alarm(r["C"]), alarm(r["D"])) for r in group
                   if alarm(r["C"]) != alarm(r["D"])]
        residual = [(r["delta"]-r["C"]) for r in group]
        states[name] = {
            "n": len(group), "meanRealizedResidualVersusC": sum(residual)/len(group),
            "changedWarnings": len(changes),
            "changedToCorrect": sum(new != 0 and new == r["event"] for r, _, new in changes),
            "changedFromCorrect": sum(old != 0 and old == r["event"] for r, old, _ in changes),
            "changeInFalseAlarmsAmongTrueNonEvents": sum(
                (new != 0) - (old != 0) for r, old, new in changes if r["event"] == 0),
        }
    for name in ("overhang", "release_with_growth"):
        estimates = [x["coefficients"][name] for x in fits if x["heldIndustry"] is None]
        if name in states and estimates:
            states[name]["fittedCoefficientRange"] = [min(estimates), max(estimates)]
    return states


def summarize(sources, screened, rows):
    core = [r for r in rows if "event" in r]
    pred, held, fits = fit_and_score(rows)
    common = evaluate(pred)
    eval_sectors = {r["sector"] for r in pred}
    eval_qs = {r["q"] for r in pred}
    condition = (len(pred) >= 400 and len(eval_sectors) >= 5 and len(eval_qs) >= 8
                 and min(sum(r["event"] == x for r in pred) for x in (-1, 1)) >= 30)
    value = common["models"]
    if value:
        delta_f1 = value["D"]["macroF1"]-value["C"]["macroF1"]
        delta_mae = value["D"]["mae"]-value["C"]["mae"]
    else:
        delta_f1, delta_mae = None, None
    industry_ranges = paired_ranges(pred, "sector")
    hresults = evaluate(held)
    matched = {(r["corp"], r["q"]) for r in held}
    industry_holdout_matched = evaluate([r for r in pred if (r["corp"], r["q"]) in matched])
    h = hresults["models"]
    h_delta = h["D"]["macroF1"]-h["C"]["macroF1"] if h else None
    strong = (condition and delta_f1 >= .03 and industry_ranges
              and industry_ranges["DminusCMacroF1"][0] > 0 and delta_mae <= .001 and h_delta is not None and h_delta > 0)
    variant = {}
    for th, half in ((.02, .01), (.04, .03)):
        altered = [{**r, "event": classify(r["delta"], r["h1"], r["h2"], th, half)} for r in pred]
        variant[f"{th:.2f}"] = evaluate(altered, warn=th)
    early, late = 2020*4, 2021*4+3
    no_common_shock = [r for r in pred if r["q"] > late or r["q"]+4 < early]
    no_change = [r for r in pred if r["sector"] == r["futureIndustry"] and not r["knownLargeAcquisition"]]
    core_eval = [r for r in core if r["q"] >= TEST]
    test_origins = [r for r in rows if r["q"] >= TEST]
    outcome = {
        "screenByQuarter": screened, "coreOrigins": len(rows), "coreObserved": len(core),
        "coreIssuers": len({r["corp"] for r in rows}), "coreIndustries": sorted({r["sector"] for r in rows}),
        "coreOutcomeSubtypes": Counter(r["subtype"] for r in core),
        "labelMissing": Counter(r["missingLabel"] for r in rows if r["missingLabel"]),
        "testMissingLabels": Counter(r["missingLabel"] for r in test_origins if r["missingLabel"]),
        "testModelForecasts": sum("D" in r for r in test_origins),
        "testForecastsWithoutLabel": sum("D" in r and "event" not in r for r in test_origins),
        "unverifiedTestAlertsD": sum("D" in r and "event" not in r and alarm(r["D"]) != 0 for r in test_origins),
        "selectedKnownTerminal": sum(r["terminalInWindow"] for r in rows),
        "coreByQuarter": {k: {"origins": len(rr), "labeled": sum("event" in r for r in rr),
                             "withInventory": sum(r["inventoryState"] is not None for r in rr)}
                          for k, rr in groupby(rows, lambda r: r["origin"]).items()},
        "inputCoverage": {k: sum(r[k] is not None for r in rows)
                          for k in ("inventoryState", "quarterMarginChange", "quarterOcfMarginChange",
                                    "growthAcceleration", "inventoryDays", "receivableDays", "payableDays",
                                    "ocfMargin", "capexYoY")},
        "allThreeWorkingCapitalCashTags": sum(r["cashWorkingCapitalTags"] == 3 for r in rows),
        "inventoryContextAll": describe_state(rows), "inventoryContextTest": describe_state(pred),
        "inventorySignalDiagnostics": diagnostics(pred, fits),
        "coreTestsBaselines": evaluate(core_eval, names=NAMES[:-1]),
        "fourCommonTests": common, "industryHeldOut": hresults, "sameIndustryHeldOutRowsOrdinaryFit": industry_holdout_matched,
        "fitted": fits, "modelGate": {"passed": condition, "cutoffCount": len(eval_qs), "industries": len(eval_sectors),
                                     "DminusCMacroF1": delta_f1, "DminusCMAE": delta_mae,
                                     "heldOutDminusCMacroF1": h_delta, "keep": bool(strong)},
        "industryBlocks": industry_ranges, "issuerBlocks": paired_ranges(pred, "corp"),
        "leaveOneIssuerDelta": leave_one_issuer(pred),
        "byIndustry": {k: evaluate(v) for k, v in groupby(pred, lambda r: r["sector"]).items()},
        "byYear": {k: evaluate(v) for k, v in groupby(pred, lambda r: r["q"]//4).items()},
        "byPhase": {k: evaluate(v) for k, v in groupby(pred, lambda r: r["q"]%4+1).items()},
        "thresholdSensitivity": variant,
        "exclude2020_2021Windows": evaluate(no_common_shock),
        "noKnownIndustryChangeOrAcquisition": evaluate(no_change),
        "flaggedSource": {"anyAcquisitionTag": sum(r["acquisitionTags"] > 0 for r in pred),
                          "knownLargeAcquisition": sum(r["knownLargeAcquisition"] for r in pred),
                          "unknownFutureIndustry": sum(r["futureIndustry"] is None for r in pred),
                          "changedFromKnownIndustry": sum(r["futureIndustry"] not in (r["sector"], None) for r in pred)},
        "cases": counterexamples(rows), "accountingThreeYearPersistence": persistence(rows),
        "protocolSha256": hashlib.sha256(PROTOCOL).hexdigest(),
    }
    sources["gitBlobs"] = RECEIPTS
    sources["protocolSha256"] = outcome["protocolSha256"]
    return outcome


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)+"\n")


def save_ledger(path, rows):
    ordered = ("corp", "ticker", "sector", "origin", "originCutoff", "labelCutoff", "filingDay", "receipt",
               "inventoryState", "event", "subtype", "missingLabel", "A", "B", "C", "D", "D_held")
    columns = list(ordered)+sorted({k for r in rows for k in r if k not in ordered and k != "q"})
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: v for k, v in r.items() if k != "q"} for r in rows)
    path.write_bytes(gzip.compress(output.getvalue().encode(), mtime=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    book, terminals, sources = read_data()
    rows, screened = construct(book, terminals)
    results = summarize(sources, screened, rows)
    save_json(args.output / "source-audit.json", sources)
    save_json(args.output / "results.json", results)
    save_ledger(args.output / "events.csv.gz", rows)


if __name__ == "__main__":
    main()
