"""Read verified targets. Publish only derived USD indices, never holdings or orders."""
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

START = "2027-01-04"
ETFS = ("SPY", "QQQ", "SPMO", "XLK")
LEGS = {"official": ("targetBps", 10000), "cap": ("capBps", 7000), "financial": ("eBps", 3000)}


def targets(record):
    result = {}
    for key, (field, total) in LEGS.items():
        weights = {p["label"]: p[field] / total for p in record["positions"] if p[field]}
        if not math.isclose(sum(weights.values()), 1) or min(weights.values()) < 0:
            raise ValueError("weights")
        result[key] = weights
    return dict(result, **{ticker: {ticker: 1} for ticker in ETFS})


def measure(records, days, prices):
    if not days or days[0] != START or days != sorted(set(days)):
        raise ValueError("sessions")
    if not records or records[0]["executionSession"] != START:
        raise ValueError("missing first receipt")
    for prev, cur in zip(records, records[1:]):
        if prev["nextReview"] != cur["asOf"] or prev["executionSession"] >= cur["executionSession"]:
            raise ValueError("quarter gap")
    if days[-1] > records[-1]["nextReview"]:
        raise ValueError("new receipt required")
    rebalance = {r["executionSession"]: targets(r) for r in records}
    if any(d <= days[-1] and d not in days for d in rebalance):
        raise ValueError("missing execution day")
    series, holdings = [], {}
    for i, day in enumerate(days):
        row = {"day": day}
        for key in (*LEGS, *ETFS):
            old = holdings.get(key, {})
            values = {t: v * prices[t][day] / prices[t][days[i-1]] for t, v in old.items()}
            nav = sum(values.values()) if old else 100
            if day in rebalance:
                weight = rebalance[day][key]
                for t in weight:
                    if not 0 < prices[t][day] < math.inf:
                        raise ValueError("entry quote")
                traded = sum(abs(values.get(t, 0) - nav * weight.get(t, 0)) for t in values.keys() | weight.keys())
                nav -= traded * (0.001 if key in ETFS else 0.0025)
                values = {t: nav * w for t, w in weight.items()}
            if not 0 < nav < math.inf:
                raise ValueError("invalid NAV")
            holdings[key] = values
            row[key] = round(nav, 8)
        series.append(row)
    return series


def quotes(ticker, end):
    from scripts.issuer_market_cap import fetch

    begin = int(datetime.fromisoformat(START).replace(tzinfo=timezone.utc).timestamp())
    until = int(datetime.combine(end + timedelta(days=1), datetime.min.time(), timezone.utc).timestamp())
    symbol = quote(ticker.replace(".", "-"), safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?period1={begin}&period2={until}&interval=1d"
    data = json.loads(fetch(url, tries=2, timeout=8))["chart"]["result"][0]
    if data["meta"]["currency"] != "USD" or data["meta"]["symbol"] != symbol:
        raise ValueError("quote identity")
    out = {}
    for stamp, price in zip(data["timestamp"], data["indicators"]["adjclose"][0]["adjclose"], strict=True):
        day = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
        if day in out or not isinstance(price, (int, float)) or not 0 < price < math.inf:
            raise ValueError("invalid adjusted quote")
        out[day] = price
    return out


def run(root):
    from research.quarterly_paper_v1.publication import FILES, FOLDER, verify
    from research.top5_free_data_ops_v1.ops import paper

    end = paper.closed_through(datetime.now(timezone.utc))
    if end.isoformat() < START:
        return
    records, _, status = verify({n: (root / FOLDER / n).read_bytes() for n in FILES})
    days = [d.isoformat() for d in paper.sessions(date.fromisoformat(START), end)]
    tickers = set(ETFS) | {p["label"] for r in records if r["executionSession"] <= days[-1] for p in r["positions"]}
    prices = {t: quotes(t, end) for t in sorted(tickers)}
    panel = {"schema": "forward-v1", "digest": status["lastDigest"], "series": measure(records, days, prices)}
    path = root / "research-strategies/forward-panel-v1/site/latest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(panel, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(path)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
