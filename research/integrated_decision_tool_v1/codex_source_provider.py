"""Read pinned, entitled research inputs. These readers grant no execution authorization."""

import csv
import gzip
import json
from collections import defaultdict
from datetime import date
from hashlib import file_digest
from math import isfinite
from pathlib import Path


def verify_sha256(path: Path, expected: str) -> None:
    with path.open("rb") as source:
        if file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError(f"SHA-256 mismatch: {path.name}")


def _session(value):
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError(f"Noncanonical session: {value}")
    return value


def _value(raw, *, minimum=0, strictly_positive=True):
    value = float(raw)
    if not isfinite(value) or value < minimum or (strictly_positive and value == minimum):
        raise ValueError(f"Invalid source value: {raw!r}")
    return value


def _check_sessions(sessions):
    if not sessions or list(sessions) != sorted(set(sessions)):
        raise ValueError("Empty, duplicated, or unordered sessions")


def read_etf_parts(levels, cash, *, levels_sha256, cash_sha256, basis):
    """Return ex-distribution levels and dated gross payouts as separate inputs."""
    if basis not in {"nav_ex_cash", "market_close"}:
        raise ValueError("ETF basis must explicitly be NAV or market close")
    verify_sha256(levels, levels_sha256)
    verify_sha256(cash, cash_sha256)
    prices = {}
    with levels.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            session = _session(row["session"])
            if session in prices:
                raise ValueError("Duplicate ETF session")
            prices[session] = _value(row[basis])
    _check_sessions(prices)
    payouts = defaultdict(float)
    with cash.open(encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source)
        if not {"ex_date", "gross_cash_per_share"} <= set(reader.fieldnames or []):
            raise ValueError("Invalid ETF cash headers")
        for row in reader:
            session = _session(row["ex_date"])
            if session not in prices:
                raise ValueError(f"Distribution has no price session: {session}")
            payouts[session] += _value(row["gross_cash_per_share"], strictly_positive=False)
    return prices, dict(payouts)


def gross_etf_index(prices, payouts):
    """Reinvest gross distributions once at the ex-date level; first level is 1."""
    _check_sessions(prices)
    if payouts.keys() - prices.keys():
        raise ValueError("Distribution has no price session")
    total = {}
    previous = None
    value = 1.0
    for session, price in prices.items():
        if previous is not None:
            value *= (price + payouts.get(session, 0)) / previous
        total[session] = value
        previous = price
    return total


def read_corrected_kodex_market_tr(path, *, sha256, basis):
    """The pinned corrected KODEX field is already a gross cash-reinvested market series."""
    verify_sha256(path, sha256)
    raw = json.loads(path.read_text(encoding="utf-8"))
    prefix = "OFFICIAL_KODEX_200_RAW_MARKET_QUOTES_WITH_COMPLETE_GROSS_CASH_REINVESTMENT_ONCE;"
    if not basis.startswith(prefix) or raw["basis"] != basis:
        raise ValueError("Expected corrected KODEX market total return")
    result = {}
    for row in raw["benchmarkQuotes"]:
        session = _session(row["date"])
        if session in result:
            raise ValueError("Duplicate KODEX session")
        result[session] = _value(row["Close"])
    _check_sessions(result)
    return result


def read_krx_prices(path, *, sha256, sessions, tickers):
    """KRX as-traded closing quotes with listed shares, before action adjustments."""
    verify_sha256(path, sha256)
    rows = {}
    with gzip.open(path, "rt", encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            if row["date"] not in sessions or row["ticker"] not in tickers:
                continue
            key = (_session(row["date"]), row["ticker"])
            if row["region"] != "KR" or key in rows:
                raise ValueError(f"Invalid or duplicate KRX record: {key}")
            rows[key] = (_value(row["close"]), _value(row["listedShares"]))
    return rows


def krx_price_returns(rows, sessions, tickers, *, share_factors):
    """As-traded price return only; use a pinned new-shares-per-old-share action map.

    Sessions must be the consecutive actual sessions for the interval. A change in
    listed shares is deliberately inconclusive until the issuer action is reconciled.
    Use factor 1 for a verified change with no adjustment to existing shares.
    Cash dividends, merger consideration and delisting recoveries need separate data.
    """
    _check_sessions(sessions)
    if len(sessions) < 2:
        raise ValueError("A return interval needs two or more sessions")
    output = {}
    for ticker in sorted(tickers):
        try:
            previous, previous_shares = rows[sessions[0], ticker]
            gross = 1.0
            for session in sessions[1:]:
                close, shares = rows[session, ticker]
                factor = share_factors.get((session, ticker))
                if factor is None and shares != previous_shares:
                    raise ValueError(f"Unreconciled listed-share change: {ticker} {session}")
                gross *= close * (_value(factor) if factor is not None else 1) / previous
                previous, previous_shares = close, shares
            output[ticker] = gross - 1
        except KeyError as error:
            raise ValueError(f"Missing held quote: {error.args[0]}") from error
    return output
