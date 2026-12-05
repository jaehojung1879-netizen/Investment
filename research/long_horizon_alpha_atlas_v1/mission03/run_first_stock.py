"""One-run H504 evaluator for the frozen KR 4 Factor K1 packet."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import platform
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
PACKET = HERE / "execution-packet.json"
COHORT_FILE = HERE.parent / "mission02/first-4factor-h504-cohorts.csv"
ETF = "069500.KS"
HORIZON = 504
EXPECTED_DATES = 241
LOCK_NAME = "LHA-20261203-M03-4F-H504"
TOP_THREE = ("088980.KS", "024110.KS", "097950.KS")
STOCK_BUY_BPS = 5.5
ETF_BPS = 2.5
SELL_TAX = (
    ("1900-01-01", 30), ("2019-06-03", 25), ("2021-01-01", 23),
    ("2023-01-01", 20), ("2024-01-01", 18), ("2025-01-01", 15),
    ("2026-01-01", 20),
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read_verified(path: Path, digest: str) -> bytes:
    data = path.read_bytes()
    if sha(data) != digest:
        raise ValueError(f"SHA-256 mismatch: {path}")
    return data


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def csv_rows(data: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"))))


def load_cohorts(data: bytes, sessions: list[str]) -> list[dict]:
    all_rows = csv_rows(data)
    if len(all_rows) != 454 or len({row["decision"] for row in all_rows}) != 454:
        raise ValueError("Original 454 decisions differ")
    if sessions != sorted(set(sessions)):
        raise ValueError("Calendar must be strictly increasing")
    position = {date: index for index, date in enumerate(sessions)}
    rows = [row for row in all_rows if row["primary_era_2020_onward"] == "1"]
    if len(rows) != EXPECTED_DATES or len({row["selected_stock"] for row in rows}) != 17:
        raise ValueError("Primary cohort population differs")
    expected = [row for row in all_rows if row["entry"] and row["decision"] >= "2020-01-01"]
    if rows != expected or rows != sorted(rows, key=lambda row: row["decision"]):
        raise ValueError("Primary date filter or ordering differs")
    for row in rows:
        i = position[row["decision"]] + 1
        if (
            sessions[i] != row["entry"] or sessions[i + HORIZON] != row["exit_H504"]
            or row["cash_etf"] != ETF or row["stock_weight"] != "0.2"
            or row["etf_weight"] != "0.8" or row["selected_stock"] == ETF
            or not re.fullmatch(r"[0-9]{6}\.KS", row["selected_stock"])
        ):
            raise ValueError(f"Invalid dates or frozen holdings: {row['decision']}")
    return rows


def stock_sell_bps(date: str) -> float:
    return STOCK_BUY_BPS + next(tax for start, tax in reversed(SELL_TAX) if start <= date)


def metrics(levels: list[list[float]], weights: tuple[float, ...],
            buys: tuple[float, ...], sells: tuple[float, ...]) -> dict:
    if (
        not levels or len(levels) != len(weights) or len(buys) != len(weights)
        or len(sells) != len(weights) or any(len(path) != len(levels[0]) for path in levels)
        or len(levels[0]) < 2 or not math.isclose(math.fsum(weights), 1)
        or any(not math.isfinite(weight) or weight < 0 for weight in weights)
        or any(not math.isfinite(bp) or not 0 <= bp < 10000 for bp in (*buys, *sells))
        or any(not math.isfinite(p) or p <= 0 for path in levels for p in path)
    ):
        raise ValueError("Invalid total-return levels, weights or costs")
    # Solve cash = investment notional + buy fees on that notional.
    investable = 1 / (1 + math.fsum(w * b / 10000 for w, b in zip(weights, buys)))
    units = [investable * w / path[0] for w, path in zip(weights, levels)]
    sold = [q * path[-1] for q, path in zip(units, levels)]
    sale_fee = math.fsum(amount * b / 10000 for amount, b in zip(sold, sells))
    gross = math.fsum(w * path[-1] / path[0] for w, path in zip(weights, levels))
    net = math.fsum(sold) - sale_fee
    peak, drawdown = 1.0, 0.0
    for index, prices in enumerate(zip(*levels)):
        wealth = math.fsum(q * p for q, p in zip(units, prices))
        if index == len(levels[0]) - 1:
            wealth -= sale_fee
        peak = max(peak, wealth)
        drawdown = min(drawdown, wealth / peak - 1)
    if net <= 0:
        raise ValueError("Non-positive final wealth")
    return dict(gross_wealth=gross, net_wealth=net, buy_fee=1 - investable,
                invested=investable, sale_fee=sale_fee, max_drawdown=drawdown)


def paired(stock: list[float], etf: list[float], date: str, multiplier: int) -> tuple:
    etf_fee = ETF_BPS * multiplier
    stock_buy = STOCK_BUY_BPS * multiplier
    stock_sell = stock_sell_bps(date) * multiplier
    mix = metrics([stock, etf], (.2, .8), (stock_buy, etf_fee), (stock_sell, etf_fee))
    base = metrics([etf], (1.0,), (etf_fee,), (etf_fee,))
    only = metrics([stock], (1.0,), (stock_buy,), (stock_sell,))
    return mix, base, only


def annual_spread(active: dict, base: dict) -> float:
    return 100 * (math.sqrt(active["net_wealth"]) - math.sqrt(base["net_wealth"]))


def quantile(values: list[float], q: float) -> float:
    values = sorted(values)
    x = (len(values) - 1) * q
    i = math.floor(x)
    if i == len(values) - 1:
        return values[i]
    return values[i] + (x - i) * (values[i + 1] - values[i])


def summarize(rows: list[dict], key: str = "strategy_excess_pp") -> dict | None:
    if not rows:
        return None
    values = [row[key] for row in rows]
    return dict(n=len(rows), mean_pp=statistics.fmean(values), median_pp=statistics.median(values),
                worst_pp=min(values), quantiles_pp={str(q): quantile(values, q) for q in (.05, .25, .75, .95)},
                beat_count=sum(x > 0 for x in values), tie_count=sum(x == 0 for x in values))


def diagnostics(rows: list[dict]) -> dict:
    by_stock, by_sector, by_episode, by_market = (defaultdict(list) for _ in range(4))
    previous, episode = None, 0
    for row in rows:
        ticker = row["ticker"]
        if ticker != previous:
            episode += 1
            previous = ticker
        by_stock[ticker].append(row)
        by_sector[row["sector"]].append(row)
        by_episode[episode].append(row)
        benchmark = row["benchmark"]["gross_wealth"]
        state = "UP" if benchmark > 1 else "DOWN" if benchmark < 1 else "FLAT"
        by_market[state].append(row)
    by_contribution = {
        k: math.fsum(r["strategy_excess_pp"] for r in group) / len(rows)
        for k, group in by_stock.items()
    }
    highest = sorted(by_contribution, key=lambda t: (-by_contribution[t], t))
    total = math.fsum(by_contribution.values())
    return dict(
        date_equal=summarize(rows), stock_standalone=summarize(rows, "stock_excess_pp"),
        stock_equal_mean_pp=statistics.fmean(summarize(v)["mean_pp"] for v in by_stock.values()),
        stock_equal_standalone_mean_pp=statistics.fmean(summarize(v, "stock_excess_pp")["mean_pp"] for v in by_stock.values()),
        stock={k: dict(strategy=summarize(v), standalone=summarize(v, "stock_excess_pp"),
                       contribution_pp=by_contribution[k]) for k, v in sorted(by_stock.items())},
        leave_one_stock_out={k: summarize([r for r in rows if r["ticker"] != k]) for k in sorted(by_stock)},
        exclude_mkif=summarize([r for r in rows if r["ticker"] != TOP_THREE[0]]),
        exclude_top_three=summarize([r for r in rows if r["ticker"] not in TOP_THREE]),
        sectors={k: dict(summary=summarize(v), selection_share=len(v) / len(rows))
                 for k, v in sorted(by_sector.items())},
        finance_excluding_mkif=summarize([r for r in by_sector["FINANCIALS"] if r["ticker"] != TOP_THREE[0]]),
        selection_hhi=math.fsum((len(v) / len(rows)) ** 2 for v in by_stock.values()),
        market_states={k: summarize(by_market[k]) for k in ("UP", "DOWN", "FLAT")},
        episodes=[dict(ticker=v[0]["ticker"], first=v[0]["decision"], last=v[-1]["decision"],
                       summary=summarize(v)) for v in by_episode.values()],
        episode_equal_mean_pp=statistics.fmean(summarize(v)["mean_pp"] for v in by_episode.values()),
        top_realized_contributions=[dict(ticker=k, contribution_pp=by_contribution[k],
                                         share_of_net=by_contribution[k] / total if total > 0 else None)
                                    for k in highest[:5]],
        contribution_total_pp=total,
    )


def evaluate(rows: list[dict], calendar: list[str], prices: dict, sectors: dict) -> dict:
    indices = {date: i for i, date in enumerate(calendar)}
    results = []
    for row in rows:
        decision, ticker = row["decision"], row["selected_stock"]
        dates = calendar[indices[row["entry"]]:indices[row["exit_H504"]] + 1]
        if len(dates) != HORIZON + 1:
            raise ValueError("Incomplete cohort horizon")
        stock = [prices[ticker][date] for date in dates]
        etf = [prices[ETF][date] for date in dates]
        mix, base, only = paired(stock, etf, dates[-1], 1)
        sensitivity = {}
        for multiple in (2, 3):
            m, b, _ = paired(stock, etf, dates[-1], multiple)
            sensitivity[str(multiple)] = annual_spread(m, b)
        results.append(dict(decision=decision, ticker=ticker, entry=dates[0], exit=dates[-1],
                            sector=sectors[(decision, ticker)], strategy=mix, benchmark=base, stock=only,
                            strategy_excess_pp=annual_spread(mix, base), stock_excess_pp=annual_spread(only, base),
                            cost_sensitivity_pp=sensitivity))
    return dict(horizon_sessions=HORIZON, inference="DESCRIPTIVE_ONLY_MAX_THREE_NONOVERLAPPING",
                cohorts=results, diagnostics=diagnostics(results))


def runtime() -> dict:
    return dict(implementation=platform.python_implementation(), version=platform.python_version(),
                system=platform.system(), machine=platform.machine(),
                executable_sha256=file_sha(Path(sys.executable).resolve()))


def pinned_packet(expected_sha: str) -> dict:
    packet = json.loads(read_verified(PACKET, expected_sha))
    for rel, digest in packet["local_files"].items():
        read_verified(HERE / rel, digest)
    return packet


def profile(packet: dict) -> tuple[list[str], list[dict], dict]:
    sessions = (HERE / "krx-calendar.txt").read_text().splitlines()
    rows = load_cohorts(COHORT_FILE.read_bytes(), sessions)
    sector_rows = csv_rows((HERE / "frozen-sector-mapping.csv").read_bytes())
    sectors = {(r["decision"], r["ticker"]): r["industry"] for r in sector_rows}
    if len(sector_rows) != len(rows) or set(sectors) != {(r["decision"], r["selected_stock"]) for r in rows}:
        raise ValueError("Sector input does not cover exactly the primary books")
    return sessions, rows, sectors


def authorizations(packet: dict, digest: str, review: Path, owner: Path) -> None:
    if packet["state"] != "READY_FOR_OWNER_AUTHORIZATION" or packet["unresolved_material_events"]:
        raise ValueError("Input basis is blocked. An approved replacement packet is required.")
    reviewer, approval = read_json(review), read_json(owner)
    if (
        reviewer.get("verdict") != "ACCEPT" or reviewer.get("packet_sha256") != digest
        or not reviewer.get("reviewer") or reviewer["reviewer"] == packet["preparer"]
        or not reviewer.get("record_url") or approval.get("owner") != packet["owner"]
        or approval.get("decision") != "AUTHORIZE_ONE_HISTORICAL_EXECUTION"
        or approval.get("packet_sha256") != digest or not approval.get("record_url")
        or approval.get("review_sha256") != file_sha(review)
    ):
        raise ValueError("Independent review or owner approval does not match this exact packet")


def load_levels(packet: dict, archive_path: Path, source_dir: Path, rows: list[dict],
                sessions: list[str]) -> dict:
    needed = defaultdict(set)
    positions = {date: i for i, date in enumerate(sessions)}
    for row in rows:
        window = sessions[positions[row["entry"]]:positions[row["exit_H504"]] + 1]
        needed[row["selected_stock"]].update(window)
        needed[ETF].update(window)
    levels = {ticker: {} for ticker in needed}
    # A separately approved full-ticker series replaces replay for that ticker.
    # No additive corporate-action ledger is consumed with already adjusted data.
    overrides = packet["total_return_replacements"]
    corrected_ref = packet["sources"]["corrected_inputs"]
    corrected = json.loads(read_verified(source_dir / corrected_ref["filename"], corrected_ref["sha256"]))
    with archive_path.open("rb") as archive:
        if hashlib.file_digest(archive, "sha256").hexdigest() != packet["sources"]["archive"]["sha256"]:
            raise ValueError("Frozen archive SHA-256 mismatch")
        archive.seek(0)
        with ZipFile(archive) as zipped:
            for key, digest in packet["replay_price_objects"].items():
                source = f"ledger/replay-inputs/objects/{digest}.json.gz"
                raw = gzip.decompress(zipped.read(source))
                if sha(raw) != digest:
                    raise ValueError(f"Replay monthly object mismatch: {key}")
                for row in json.loads(raw):
                    ticker, date = row["ticker"], row["date"]
                    if ticker != ETF and ticker not in overrides and date in needed.get(ticker, ()):
                        if date in levels[ticker]:
                            raise ValueError(f"Duplicate replay observation: {ticker} {date}")
                        levels[ticker][date] = row["Close"]
    for mark in corrected["finalSessionQuotes"]:
        ticker, date = mark["ticker"], mark["date"]
        if ticker != ETF and ticker not in overrides and date in needed.get(ticker, ()):
            levels[ticker][date] = mark["Close"]
    for row in corrected["benchmarkQuotes"]:
        date = row["date"]
        if date in needed[ETF]:
            if date in levels[ETF]:
                raise ValueError(f"Duplicate benchmark observation: {date}")
            levels[ETF][date] = row["Close"]
    for ticker, source in overrides.items():
        if ticker == ETF or ticker not in needed or source["basis"] != "INDEPENDENTLY_VERIFIED_COMPLETE_TOTAL_RETURN":
            raise ValueError(f"Invalid full replacement: {ticker}")
        for row in csv_rows(read_verified(source_dir / source["filename"], source["sha256"])):
            date = row["date"]
            if date in levels[ticker]:
                raise ValueError(f"Duplicate replacement observation: {ticker} {date}")
            levels[ticker][date] = float(row["total_return_level"])
    for ticker, dates in needed.items():
        if not dates <= levels[ticker].keys() or any(
            not math.isfinite(levels[ticker][d]) or levels[ticker][d] <= 0 for d in dates
        ):
            raise ValueError(f"Missing or invalid total return session for {ticker}")
    return levels


def atomic_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    with temporary.open("x", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, allow_nan=False, indent=2)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())
    temporary.replace(path)


def run_once(destination: Path, receipt: dict, calculate) -> None:
    # Same study-wide path for all packet versions, on one pinned persistent host.
    destination.mkdir(exist_ok=False)
    atomic_json(destination / "STARTED.json", receipt)
    try:
        result = calculate()
        atomic_json(destination / "result.json", result)
    except Exception as error:
        atomic_json(destination / "FAILED.json", dict(reason=type(error).__name__))
        raise


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("verify", "execute"))
    parser.add_argument("--expected-packet-sha", required=True)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--source-dir", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--owner-approval", type=Path)
    args = parser.parse_args()
    packet = pinned_packet(args.expected_packet_sha)
    sessions, rows, sectors = profile(packet)
    if args.mode == "verify":
        print(json.dumps(dict(cohorts=len(rows), state=packet["state"], runtime=runtime())))
        return
    if not all((args.archive, args.source_dir, args.review, args.owner_approval)):
        parser.error("execute requires archive, source directory, review and owner approval files")
    authorizations(packet, args.expected_packet_sha, args.review, args.owner_approval)
    if runtime() != packet["environment"]:
        raise ValueError("Execution environment differs")
    destination = Path(packet["output_root"]) / LOCK_NAME
    receipt = dict(packet_sha256=args.expected_packet_sha, review_sha256=file_sha(args.review),
                   owner_sha256=file_sha(args.owner_approval), at_runtime=runtime())
    run_once(destination, receipt, lambda: evaluate(
        rows, sessions, load_levels(packet, args.archive, args.source_dir, rows, sessions), sectors))


if __name__ == "__main__":
    main()
