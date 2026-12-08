"""US candidate books for Active Alpha Portfolio v1 (current-state construction, NOT a backtest).

Two rules, each fixed before the output was read, plus the listed ETF controls:

  SPMO_REPLICA_SP500 / SPMO_REPLICA_NDX
      The published S&P Momentum methodology applied to today's S&P 500 and Nasdaq-100 members:
      momentum = price change over the 12 months ending one month ago / std of daily returns over the same window;
      z-score, winsorised at +-3, top 100 (S&P 500) or top 30 (Nasdaq-100, the same ~20% share);
      weight = market cap x (1+z if z>0 else 1/(1-z)), single name <= 9%, redistributed pro rata.
      It is a replica for comparison only: the index's own data, buffers and rebalance dates are not reproduced.

  PRIMARY_MULTI_EVIDENCE (the KR primary rule, unchanged)
      Families: VALUE = TTM operating cash flow / market cap, PROFIT = TTM operating income / book equity,
      MOMENTUM = 12-1 price return; a family supports a name in the top tercile of the S&P 500 u NDX universe.
      VALUE credit is withheld from Financials and Real Estate (operating cash flow is not an earnings measure there).
      Held: >= 2 families. Weight = min(ME, NYSE p80) x families, single name <= 10%.

Fundamentals: the PIT Finnhub filings on signal-history bfe92092 (availableFrom <= 2026-12-07), TTM by
`finnhub_derive.trailing_twelve_months` (rollforward, never annualised). Market caps: Nasdaq screener, close 2026-12-07.
Prices: Yahoo chart API daily closes (adjusted for splits; momentum uses adjclose).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from pipeline import finnhub_derive as FD

AS_OF = "2026-12-07"
NYSE_P80_MUSD = 24484.63  # same constant the KR book uses (#416, 202609)
PRIMARY_CAP = 0.10
SPMO_CAP = 0.09
NO_VALUE_CREDIT_SECTORS = {"Finance", "Real Estate"}
ETFS = ("SPY", "QQQ", "SPMO", "QQQM")


def cap_weights(raw: dict, cap: float) -> dict:
    w = {k: v for k, v in raw.items() if v > 0}
    tot = sum(w.values())
    w = {k: v / tot for k, v in w.items()}
    fixed: dict = {}
    while True:
        over = [k for k, v in w.items() if k not in fixed and v > cap + 1e-12]
        if not over:
            break
        for k in over:
            fixed[k] = cap
        free = {k: v for k, v in w.items() if k not in fixed}
        rem = 1 - cap * len(fixed)
        s = sum(free.values())
        w = {**{k: v / s * rem for k, v in free.items()}, **fixed}
    return w


def load_prices(px_dir: Path) -> dict:
    out = {}
    for f in sorted(px_dir.glob("*.json")):
        try:
            r = json.loads(f.read_text())["chart"]["result"][0]
            ts = r["timestamp"]
            adj = r["indicators"]["adjclose"][0]["adjclose"]
            close = r["indicators"]["quote"][0]["close"]
        except Exception:
            continue
        rows = [(datetime.fromtimestamp(t, timezone.utc).date().isoformat(), a, c)
                for t, a, c in zip(ts, adj, close) if a is not None and c is not None]
        out[f.stem] = rows
    return out


def momentum(rows: list, as_of: str) -> dict | None:
    rows = [r for r in rows if r[0] <= as_of]
    if len(rows) < 260:
        return None
    end = len(rows) - 1 - 21           # one month (21 sessions) skipped
    start = end - 231                  # eleven further months -> 12-1 window of ~252 sessions
    if start < 0:
        return None
    p0, p1 = rows[start][1], rows[end][1]
    rets = [rows[i][1] / rows[i - 1][1] - 1 for i in range(start + 1, end + 1)]
    sd = statistics.pstdev(rets)
    full = [rows[i][1] / rows[i - 1][1] - 1 for i in range(len(rows) - 252, len(rows))]
    return {"mom121": p1 / p0 - 1, "vol": sd * math.sqrt(252), "riskAdj": (p1 / p0 - 1) / sd if sd > 0 else None,
            "vol252": statistics.pstdev(full) * math.sqrt(252), "close": rows[-1][2], "closeDate": rows[-1][0],
            "window": [rows[start][0], rows[end][0]]}


def fundamentals(paths: list[Path], as_of: str) -> dict:
    by_t = defaultdict(list)
    for p in paths:
        with gzip.open(p, "rt") as fh:
            for line in fh:
                r = json.loads(line)
                if str(r.get("availableFrom") or "") <= as_of:
                    by_t[r["ticker"]].append(r)
    out = {}
    for t, recs in by_t.items():
        by_key = FD.index_filings(recs)
        if not by_key:
            continue
        latest = max(by_key, key=lambda k: (str(by_key[k]["availableFrom"]), k[0], FD.STAGE_ORDER[k[1]]))
        y, s = latest
        cur = by_key[latest]
        ocf, ocf_b = FD.trailing_twelve_months(by_key, y, s, "operatingCashFlow")
        op, op_b = FD.trailing_twelve_months(by_key, y, s, "operatingIncome")
        ni, _ = FD.trailing_twelve_months(by_key, y, s, "netIncome")
        rev, _ = FD.trailing_twelve_months(by_key, y, s, "revenue")
        capex, _ = FD.trailing_twelve_months(by_key, y, s, "capex")
        # 2026-Q2/Q3/FY filings on bfe92092 mostly carry no balance sheet (481/600 Q2, 491/568 Q3, 77/110 FY:
        # a collection gap, measured). Equity is a LEVEL, so the newest visible filing that states it is used and
        # named; it is PIT-safe and up to two quarters stale.
        eq, eq_from = None, None
        for k in sorted(by_key, key=lambda k: (str(by_key[k]["availableFrom"]), k[0], FD.STAGE_ORDER[k[1]]),
                        reverse=True):
            v = FD.amount(by_key[k], "bs", FD.EQUITY, FD.FF.resolve_units(by_key[k]))
            if v is not None:
                eq, eq_from = v, f"{k[0]}-{k[1]}"
                break
        out[t] = {"filing": f"{y}-{s}", "periodEnd": cur.get("periodEnd"), "availableFrom": cur["availableFrom"],
                  "form": cur.get("form"), "ocfTtm": ocf, "ocfBasis": ocf_b, "opTtm": op, "opBasis": op_b,
                  "niTtm": ni, "revTtm": rev, "capexTtm": capex, "equity": eq, "equityFrom": eq_from}
    return out


def tercile_top(vals: dict) -> set:
    xs = sorted(v for v in vals.values() if v is not None and math.isfinite(v))
    if len(xs) < 30:
        return set()
    cut = xs[int(math.floor(len(xs) * 2 / 3))]
    return {k for k, v in vals.items() if v is not None and math.isfinite(v) and v >= cut}


def spmo_replica(names: list, chars: dict, top_n: int) -> dict:
    ra = {t: chars[t]["riskAdj"] for t in names if chars[t].get("riskAdj") is not None and chars[t].get("me")}
    mu, sd = statistics.mean(ra.values()), statistics.pstdev(ra.values())
    z = {t: max(-3.0, min(3.0, (v - mu) / sd)) for t, v in ra.items()}
    top = sorted(z, key=lambda t: (-z[t], t))[:top_n]
    raw = {t: chars[t]["me"] * ((1 + z[t]) if z[t] > 0 else 1 / (1 - z[t])) for t in top}
    return cap_weights(raw, SPMO_CAP), z


def stats(w: dict, chars: dict) -> dict:
    by_sec = defaultdict(float)
    for t, v in w.items():
        by_sec[chars[t].get("sector") or "UNKNOWN"] += v
    ws = sorted(w.values(), reverse=True)
    return {"names": len(w), "effectiveNames": 1 / sum(v * v for v in ws), "top1": ws[0], "top10": sum(ws[:10]),
            "sectors": dict(sorted(by_sec.items(), key=lambda kv: -kv[1])),
            "wAvgVol252": sum(v * chars[t]["vol252"] for t, v in w.items()),
            "wAvgMom121": sum(v * chars[t]["mom121"] for t, v in w.items())}


def overlap(a: dict, b: dict) -> float:
    return sum(min(a.get(k, 0), b.get(k, 0)) for k in sorted(set(a) | set(b)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--us", required=True, help="dir with sp500.csv, ndx.json, screener.json, px/")
    ap.add_argument("--fund", required=True, help="dir with finnhub-YYYY.jsonl.gz")
    ap.add_argument("--out", default=str(Path(__file__).with_name("us-book-20261207.json")))
    a = ap.parse_args()
    us = Path(a.us)
    sp = {r["Symbol"].replace(".", "-"): r for r in csv.DictReader(open(us / "sp500.csv"))}
    ndx = {r["symbol"].replace(".", "-"): r for r in json.load(open(us / "ndx.json"))["data"]["data"]["rows"]}
    scr = {r["symbol"].replace("/", "-").replace(".", "-"): r for r in json.load(open(us / "screener.json"))["data"]["rows"]}
    px = load_prices(us / "px")
    fund = fundamentals(sorted(Path(a.fund).glob("finnhub-*.jsonl.gz")), AS_OF)

    universe = sorted(set(sp) | set(ndx))
    chars, missing = {}, defaultdict(list)
    for t in universe:
        m = momentum(px.get(t, []), AS_OF)
        if m is None:
            missing["NO_PRICE_HISTORY"].append(t)
            continue
        s = scr.get(t)
        me = None
        if s and s.get("marketCap"):
            me = float(s["marketCap"]) / 1e6
        if not me and t in ndx:
            me = float(ndx[t]["marketCap"].replace(",", "")) / 1e6
        if not me:
            missing["NO_MARKET_CAP"].append(t)
            continue
        sector = (s or {}).get("sector") or sp.get(t, {}).get("GICS Sector")
        c = {"ticker": t, "name": (sp.get(t) or {}).get("Security") or (s or {}).get("name"), "sector": sector,
             "gics": (sp.get(t) or {}).get("GICS Sector"), "inSP500": t in sp, "inNDX": t in ndx, "me": me,
             "cappedMe": min(me, NYSE_P80_MUSD), **m}
        f = fund.get(t)
        if f:
            c["filing"] = {k: f[k] for k in ("filing", "periodEnd", "availableFrom", "form", "equityFrom",
                                               "ocfBasis", "opBasis")}
            c["ocfMe"] = f["ocfTtm"] / (me * 1e6) if f["ocfTtm"] is not None else None
            c["opBe"] = f["opTtm"] / f["equity"] if f["opTtm"] is not None and f["equity"] and f["equity"] > 0 else None
            c["epTtm"] = f["niTtm"] / (me * 1e6) if f["niTtm"] is not None else None
            c["fcfMe"] = ((f["ocfTtm"] - abs(f["capexTtm"])) / (me * 1e6)
                          if f["ocfTtm"] is not None and f["capexTtm"] is not None else None)
            c["opMargin"] = f["opTtm"] / f["revTtm"] if f["opTtm"] is not None and f["revTtm"] else None
        else:
            missing["NO_PIT_FILING"].append(t)
        chars[t] = c

    names = sorted(chars)
    value_ok = {t: chars[t].get("ocfMe") for t in names
                if (chars[t].get("sector") not in NO_VALUE_CREDIT_SECTORS and chars[t].get("gics") != "Financials"
                    and chars[t].get("gics") != "Real Estate")}
    fam = {"VALUE": tercile_top(value_ok),
           "PROFIT": tercile_top({t: chars[t].get("opBe") for t in names}),
           "MOMENTUM": tercile_top({t: chars[t].get("mom121") for t in names})}
    for t in names:
        chars[t]["families"] = [k for k in ("VALUE", "PROFIT", "MOMENTUM") if t in fam[k]]
    held = [t for t in names if len(chars[t]["families"]) >= 2]
    primary = cap_weights({t: chars[t]["cappedMe"] * len(chars[t]["families"]) for t in held}, PRIMARY_CAP)

    sp_names = [t for t in names if chars[t]["inSP500"]]
    nd_names = [t for t in names if chars[t]["inNDX"]]
    spmo_sp, z_sp = spmo_replica(sp_names, chars, 100)
    spmo_nd, _ = spmo_replica(nd_names, chars, 30)
    capw_sp = cap_weights({t: chars[t]["me"] for t in sp_names}, 1.0)
    capw_nd = cap_weights({t: chars[t]["me"] for t in nd_names}, 1.0)

    books = {"PRIMARY_MULTI_EVIDENCE": primary, "SPMO_REPLICA_SP500": spmo_sp, "SPMO_REPLICA_NDX": spmo_nd,
             "SP500_CAPWEIGHT_PROXY(SPY)": capw_sp, "NDX_CAPWEIGHT_PROXY(QQQ)": capw_nd}
    out_books = {}
    for b, w in books.items():
        st = stats(w, chars)
        st["overlapWithPrimary"] = overlap(w, primary)
        st["overlapWithSpmoReplica"] = overlap(w, spmo_sp)
        out_books[b] = {"stats": st, "weights": dict(sorted(w.items(), key=lambda kv: -kv[1]))}

    type_of = {frozenset(["VALUE", "PROFIT", "MOMENTUM"]): "ALL_THREE",
               frozenset(["PROFIT", "MOMENTUM"]): "A_GROWTH_MOMENTUM",
               frozenset(["VALUE", "PROFIT"]): "B_VALUE_PROFIT",
               frozenset(["VALUE", "MOMENTUM"]): "D_RECOVERY"}
    holdings = []
    for t, w in sorted(primary.items(), key=lambda kv: -kv[1]):
        c = chars[t]
        holdings.append({**{k: c.get(k) for k in ("ticker", "name", "sector", "gics", "me", "close", "closeDate",
                                                  "mom121", "vol252", "ocfMe", "opBe", "epTtm", "fcfMe", "opMargin",
                                                  "filing", "families")},
                         "type": type_of[frozenset(c["families"])], "weight": w,
                         "spmoReplicaWeight": spmo_sp.get(t, 0.0), "spmoZ": z_sp.get(t),
                         "sp500ProxyWeight": capw_sp.get(t, 0.0)})
    etf = {e: momentum(px.get(e, []), AS_OF) for e in ETFS}
    doc = {"asOf": AS_OF, "evidenceClass": "CURRENT_STATE_CONSTRUCTION_NOT_A_BACKTEST",
           "universe": {"sp500": len(sp), "ndx": len(ndx), "union": len(universe), "measured": len(names),
                        "missing": {k: v for k, v in missing.items()}},
           "familyCounts": {k: len(v) for k, v in fam.items()}, "books": out_books, "holdings": holdings,
           "etfs": etf, "momentumWindow": next(iter(chars.values()))["window"]}
    Path(a.out).write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=float))
    print(json.dumps({b: {k: v for k, v in x["stats"].items() if k != "sectors"} for b, x in out_books.items()}, indent=1))


if __name__ == "__main__":
    main()
