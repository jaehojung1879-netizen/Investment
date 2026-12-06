"""Assemble IAR Stage A levels and cash-event inputs; never compute returns.

Source names and SHA-256 are fixed by source-manifest.json. Keep both inputs and
outputs in an access-controlled cloud directory. Requires xlrd, openpyxl, lxml.
"""
import argparse
import bisect
import csv
from datetime import date, datetime
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path

from lxml import etree, html
import openpyxl
import xlrd


HORIZONS = (6, 12, 24, 36, 48, 60)
FIRST = {
    "161510": "2012-08-29", "279530": "2017-10-17", "069500": "2012-01-02",
    "MTUM": "2013-04-18", "SPMO": "2015-10-09", "XMMO": "2019-06-24",
    "SPY": "2013-04-18", "QQQ": "2013-04-18", "MDY": "2019-06-24",
    "IWB": "2013-04-18",
}
BENCHMARKS = {"161510": "069500", "279530": "069500", "MTUM": "SPY", "SPMO": "SPY", "XMMO": "SPY"}
CUTOFF = "2026-11-30"
SS = "urn:schemas-microsoft-com:office:spreadsheet"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path):
    return json.loads(path.read_bytes())


def iso(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()[:10]
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%Y.%m.%d", "%m/%d/%Y", "%b %d, %Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"unexpected source date: {value!r}")


def number(value):
    return Decimal(str(value).strip().replace(",", "").replace("$", ""))


def positive(value):
    if value is None or str(value).strip() in {"", "-", "--", "N/A"}:
        return None
    n = number(value)
    return n if n.is_finite() and n > 0 else None


def put(mapping, key, value):
    if key in mapping and mapping[key] != value:
        raise ValueError(f"conflicting source rows at {key}")
    mapping[key] = value


def samsung_levels(path):
    sheet = xlrd.open_workbook(str(path)).sheet_by_index(0)
    if sheet.cell_value(3, 1) != "종가" or sheet.cell_value(3, 5) != "기준가격":
        raise ValueError("Samsung price/NAV columns changed")
    rows = {}
    for i in range(4, sheet.nrows):
        r = sheet.row_values(i)
        put(rows, iso(r[0]), (positive(r[5]), positive(r[1])))
    return rows


def samsung_cash(path):
    sheet = xlrd.open_workbook(str(path)).sheet_by_index(0)
    if sheet.row_values(2)[:2] != ["지급기준일", "실지급일"]:
        raise ValueError("Samsung cash columns changed")
    return {iso(r[0]): (iso(r[1]), number(r[3]))
            for r in (sheet.row_values(i) for i in range(3, sheet.nrows)) if r[0]}


def ksd_cash_mirror(path):
    # Investor-facing mirror of KSD payment records. Confirm amounts against
    # fund sources before using them. Website payload is never distributed.
    doc = html.parse(str(path), html.HTMLParser(encoding="utf-8"))
    rows = {}
    for tr in doc.xpath("//table//tbody/tr"):
        fields = ["".join(td.itertext()).strip() for td in tr.xpath("./td")]
        if fields[4] != "이익분배":
            raise ValueError(f"unclassified KSD cash category at {fields[0]}")
        put(rows, iso(fields[0]), (iso(fields[1]), number(fields[2].replace("원", ""))))
    return rows


def archived_samsung_cash(raw):
    # Official historical fact-sheet tables, separately checked against
    # actual-payment records. Do not treat the rolling XLS as since-inception.
    import re
    import subprocess

    rows = {}
    for name in ("codex_202002_pdf", "codex_202103_pdf", "codex_202303_pdf"):
        data = subprocess.check_output(
            ["pdftotext", "-layout", str(raw / name), "-"], text=True,
        )
        _, _, tail = data.partition("투자분배금 지급현황")
        for d, amount in re.findall(r"(?<!\d)(20\d{2}\.\d{2}\.\d{2})\s+(\d{1,3}(?:,\d{3})*)(?![\d.])", tail):
            put(rows, iso(d), number(amount))
    return rows


def kr_ex_date(days, record):
    # T+2. The last trading session on/before the record day can settle
    # trades executed two sessions earlier. The session after that is ex.
    idx = bisect.bisect_right(days, record) - 2
    if idx < 0:
        raise ValueError(f"no KRX settlement calendar before {record}")
    return days[idx]


def blackrock_sheet(path, name, required_header):
    # The official Excel download uses SpreadsheetML, despite the .xls MIME
    # type. Some text cells in unrelated sheets have unescaped characters.
    root = etree.parse(str(path), etree.XMLParser(recover=True, no_network=True, resolve_entities=False))
    ws = next(el for el in root.findall(f"{{{SS}}}Worksheet") if el.get(f"{{{SS}}}Name") == name)
    queue = [[el.text for el in row.findall(f"{{{SS}}}Cell/{{{SS}}}Data")]
             for row in ws.findall(f"{{{SS}}}Table/{{{SS}}}Row")]
    if queue[0] != required_header or any(len(r) != len(required_header) for r in queue):
        raise ValueError(f"unexpected BlackRock {name} worksheet schema")
    return queue[1:]


def blackrock_sources(path):
    nav_rows = blackrock_sheet(path, "Historical", ["As Of", "NAV per Share", "Ex-Dividends", "Shares Outstanding"])
    cash_rows = blackrock_sheet(path, "Distributions", [
        "Record Date", "Ex-Date", "Payable Date", "Total Distribution", "Income",
        "ST Cap Gains", "LT Cap Gains", "Return of Capital",
    ])
    levels = {iso(r[0]): (positive(r[1]), None) for r in nav_rows}
    events = [(iso(r[1]), iso(r[0]), iso(r[2]), number(r[3])) for r in cash_rows]
    from_nav = {iso(r[0]): x for r in nav_rows if (x := positive(r[2])) is not None}
    from_cash = dict(sum_events(events))
    matched = {d for d in from_cash if d in from_nav and abs(from_nav[d] - from_cash[d]) <= Decimal("0.00001")}
    return levels, events, {"historical_ex_cash_rows": len(from_nav), "cash_sheet_rows": len(from_cash),
                            "matched_ex_cash_rows": len(matched),
                            "unmatched_cash_event_dates": sorted(set(from_cash)-matched),
                            "unmatched_historical_event_dates": sorted(set(from_nav)-matched)}


def sum_events(events):
    cash = {}
    for ex, _, _, amount in events:
        cash[ex] = cash.get(ex, Decimal(0)) + amount
    return cash.items()


def xlsx_rows(path):
    with path.open("rb") as source:
        w = openpyxl.load_workbook(source, read_only=True, data_only=True)
        try:
            yield from w.worksheets[0].values
        finally:
            w.close()


def state_street_levels(path):
    rows = iter(xlsx_rows(path))
    for row in rows:
        if row[:2] == ("Date", "NAV"):
            break
    else:
        raise ValueError("SSGA NAV columns changed")
    return {iso(r[0]): (positive(r[1]), None) for r in rows if r[0] and r[1]}


def state_street_events(path):
    rows = iter(xlsx_rows(path))
    header = next(rows)
    if header[:7] != ("FUND NAME", "TICKER", "CUSIP", "EX-DATE", "RECORD DATE", "PAYABLE DATE", "DIVIDEND ($)"):
        raise ValueError("SSGA distribution columns changed")
    out = {"SPY": [], "MDY": []}
    for row in rows:
        if row[1] in out:
            amount = sum((positive(v) or Decimal(0) for v in row[6:9]), Decimal(0))
            out[row[1]].append((iso(row[3]), iso(row[4]), iso(row[5]), amount))
    return out


def invesco_sources(nav, cash):
    level = load_json(nav)
    dist = load_json(cash)
    if level["currency"] != "USD" or dist["currencyCode"] != "USD" or level["cusip"] != dist["cusip"]:
        raise ValueError("Invesco currency or fund identity changed")
    data = next(i["data"] for i in level["lineChartData"] if i["type"] == "NAV")
    levels = {iso(r["date"]): (positive(r["value"]), None) for r in data}
    events = [(iso(r["exDate"]), iso(r["recordDate"]), iso(r["payDate"]), number(r["distributionAmountPerUnit"]))
              for r in dist["distributions"] if positive(r["distributionAmountPerUnit"]) is not None]
    return levels, events


def pinned_market_prices(path):
    prices = {"SPY": {}, "QQQ": {}}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["ticker"] in prices and (x := positive(row["rawClose"])) is not None:
                put(prices[row["ticker"]], iso(row["date"]), x)
    return prices


def attach_market(rows, quotes):
    return {d: (nav, quotes.get(d)) for d, (nav, _) in rows.items()}


def monthly_endpoints(days):
    return {d[:7]: d for d in sorted(days)}


def continuous_months(keys):
    ordinals = [int(k[:4]) * 12 + int(k[5:]) for k in keys]
    return all(a + 1 == b for a, b in zip(ordinals, ordinals[1:]))


def date_window(a, b, *, market=False):
    index = 2 if market else 1
    aa = monthly_endpoints(r[0] for r in a if r[index] is not None)
    bb = monthly_endpoints(r[0] for r in b if r[index] is not None)
    dates = [aa[k] for k in sorted(aa.keys() & bb.keys()) if aa[k] == bb[k]]
    if not dates:
        return None
    benchmark_calendar = monthly_endpoints(r[0] for r in b)
    common = [d for d in dates if d == benchmark_calendar[d[:7]]]
    if not common:
        return None
    steps = len(common) - 1
    return {"first_month_end": common[0], "last_month_end": common[-1], "endpoints": len(common),
            "continuous": continuous_months([d[:7] for d in common]), "return_month_slots": steps,
            "maximum_disjoint_periods": {str(h): steps // h for h in HORIZONS}}


def write_rows(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)
    return digest(path)


def prepare(raw, out):
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    levels, events, checks = {}, {}, {}
    levels["069500"] = samsung_levels(raw / "069500_issuer_prices")
    levels["279530"] = samsung_levels(raw / "kodex_excel")
    levels["161510"] = {iso(x["gijunYmd"]): (positive(x["fp"]), positive(x["clsp"]))
                       for x in load_json(raw / "plus_fun_daily")}
    kr_days = sorted(d for d, (_, px) in levels["069500"].items() if px is not None)
    pinned_kr = load_json(raw / "pinned_069500")
    official_pay = samsung_cash(raw / "069500_issuer_dist")
    pay_mirror = ksd_cash_mirror(raw / "069500_ksd_cross")
    by_record_069 = {r["recordDate"]: (r["exDate"], number(r["cashKrwPerUnit"])) for r in pinned_kr["distributions"]}
    checks["069500"] = {"pinned_gross_benchmark_dates": len(pinned_kr["correctedBenchmarkQuotes"]),
                       "pinned_record_events": len(by_record_069),
                       "live_and_pinned_calendar_overlap": sum(
                           d["date"] in levels["069500"] for d in pinned_kr["correctedBenchmarkQuotes"]),
                       "pinned_ex_date_reconstructed_equal": sum(
                           kr_ex_date(kr_days, r) == ex for r, (ex, _) in by_record_069.items())}
    for record, (pay, value) in official_pay.items():
        if pay_mirror.get(record) != (pay, value):
            raise ValueError(f"069500 cash mirrors disagree at {record}")
        put(by_record_069, record, (kr_ex_date(kr_days, record), value))
    events["069500"] = [(ex, r, pay_mirror[r][0] if r in pay_mirror else None, c)
                         for r, (ex, c) in by_record_069.items()]
    if any(r in pay_mirror and pay_mirror[r][1] != c for _, r, _, c in events["069500"]):
        raise ValueError("069500 pinned and payment records disagree")
    cash_279 = samsung_cash(raw / "kodex_div_excel")
    mirror_279 = ksd_cash_mirror(raw / "kodex_ksd_cross")
    old_kodex = archived_samsung_cash(raw)
    if any(mirror_279[r] != v for r, v in cash_279.items()):
        raise ValueError("279530 current issuer and KSD mirror disagree")
    if any(r not in cash_279 and old_kodex.get(r) != v[1]
           for r, v in mirror_279.items()):
        raise ValueError("279530 older event lacks an issuer amount match")
    events["279530"] = [(kr_ex_date(kr_days, r), r, p, c) for r, (p, c) in mirror_279.items()]
    checks["279530"] = {"issuer_and_payment_agree": len(cash_279), "archived_issuer_events_added": len(mirror_279)-len(cash_279)}
    cash_161 = {iso(r["gijunYmd"]): number(r["divAmt"]) for r in load_json(raw / "plus_fun_cash")}
    mirror_161 = ksd_cash_mirror(raw / "plus_seibro_cross")
    events["161510"] = [(kr_ex_date(kr_days, r), r, p, c) for r, (p, c) in mirror_161.items()]
    checks["161510"] = {"fund_portal_and_ksd_cash_match": sum(cash_161.get(ex) == c for ex, _, _, c in events["161510"]),
                       "fund_portal_ex_events": len(cash_161),
                       "record_pay_events": len(mirror_161),
                       "ex_date_or_amount_mismatch_dates": sorted(ex for ex, _, _, c in events["161510"] if cash_161.get(ex) != c)}
    for sym, dataset in (("MTUM", "mtum_download"), ("IWB", "iwb_download")):
        levels[sym], events[sym], checks[sym] = blackrock_sources(raw / dataset)
    ssga_events = state_street_events(raw / "ssga_dist_xls")
    for sym in ("SPY", "MDY"):
        levels[sym] = state_street_levels(raw / f"{sym.lower()}_navhist")
        events[sym] = ssga_events[sym]
    for sym in ("SPMO", "XMMO", "QQQ"):
        levels[sym], events[sym] = invesco_sources(raw / f"{sym.lower()}_navs", raw / f"{sym.lower()}_distribution")
    price_refs = pinned_market_prices(raw / "pinned_spy_dual")
    for sym, prices in price_refs.items():
        levels[sym] = attach_market(levels[sym], prices)
        checks.setdefault(sym, {})["pinned_as_traded_close_rows"] = len(prices)
    last_pinned_us_session = max(price_refs["SPY"])
    us_days = sorted(set(price_refs["SPY"]) | {
        d for d, (nav, _) in levels["SPY"].items() if d > last_pinned_us_session and nav is not None
    })
    checks["SPY"]["nav_dates_not_in_overlapping_exchange_calendar"] = sorted(
        d for d in levels["SPY"] if FIRST["SPY"] <= d <= last_pinned_us_session and d not in price_refs["SPY"]
    )
    stat, ready = {}, {}
    for sym, source in levels.items():
        days = kr_days if sym.isdigit() else us_days
        available = sorted(d for d, (nav, _) in source.items() if nav is not None and FIRST[sym] <= d <= CUTOFF)
        calendar = [d for d in days if available[0] <= d <= available[-1]]
        aligned = [d for d in calendar if source.get(d, (None, None))[0] is not None]
        ready[sym] = [(d, *source[d]) for d in aligned]
        observed = [r for r in events[sym] if aligned[0] <= r[0] <= aligned[-1]]
        if any(ex not in aligned for ex, _, _, _ in observed):
            raise ValueError(f"{sym}: cash ex dates off the evidenced calendar")
        nav_file = out / f"{sym}-levels.csv"
        cash_file = out / f"{sym}-cash.csv"
        stat[sym] = {
            "currency": "KRW" if sym.isdigit() else "USD",
            "nav_observations": len(aligned), "missing_nav_sessions_inside_span": sorted(set(calendar)-set(aligned)),
            "first_session": aligned[0], "last_session": aligned[-1],
            "market_close_observations": sum(r[2] is not None for r in ready[sym]),
            "cash_rows": len(observed), "cash_missing_pay_date": sum(p is None for _, _, p, _ in observed),
            "cash_first_ex": min((r[0] for r in observed), default=None),
            "cash_last_ex": max((r[0] for r in observed), default=None),
            "source_comparisons": checks.get(sym, {}),
            "levels_sha256": write_rows(nav_file, ["session", "nav_ex_cash", "market_close"], ready[sym]),
            "cash_sha256": write_rows(cash_file, ["ex_date", "record_date", "pay_date", "gross_cash_per_share"],
                                      sorted(observed)),
        }
    pair = {sym: {"benchmark": bm, "nav_cash": date_window(ready[sym], ready[bm]),
                  "market_cash": date_window(ready[sym], ready[bm], market=True)}
            for sym, bm in BENCHMARKS.items()}
    for sym, bm in [("XMMO", "MDY"), ("MTUM", "IWB"), ("MTUM", "QQQ"), ("SPMO", "QQQ"), ("XMMO", "QQQ")]:
        pair[sym + "/" + bm] = {"benchmark": bm, "nav_cash": date_window(ready[sym], ready[bm])}
    common = {}
    for region, benchmark in (("KR", "069500"), ("US", "SPY")):
        dates = set.intersection(*(
            {r[0] for r in ready[sym]} for sym, bm in BENCHMARKS.items() if bm == benchmark
        ))
        common[region] = date_window([r for r in ready[benchmark] if r[0] in dates], ready[benchmark])
    segments = {
        "MTUM_current": date_window([r for r in ready["MTUM"] if r[0] >= "2024-02-29"], ready["SPY"]),
        "279530_current": date_window([r for r in ready["279530"] if r[0] >= "2026-05-27"], ready["069500"]),
    }
    out_stat = {"funds": stat, "pairs": pair, "family_common_nav_cash": common,
                "current_method_later_segments": segments, "complete_month_cutoff": CUTOFF,
                "historical_performance_computed": 0}
    (out / "coverage.json").write_text(json.dumps(out_stat, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out_stat


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.source_dir.resolve() == args.out.resolve():
        parser.error("use a separate private output directory")
    manifest = load_json(args.manifest)
    for name, receipt in manifest["files"].items():
        path = args.source_dir / name
        if not path.is_file() or digest(path) != receipt["sha256"]:
            raise SystemExit(f"source missing or sha256 mismatch: {name}")
    prepare(args.source_dir, args.out)


if __name__ == "__main__":
    main()
