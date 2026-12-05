"""Approved-once evaluation of the complete pre-2020 KR 4 Factor K1 H126 era."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "mission03"))
import run_first_stock as base  # noqa: E402

STUDY = "LHA-20261203-M05-4F-PRE2020-H126"
HORIZON = 126


def pinned_packet(digest):
    packet = json.loads(base.read_verified(HERE / "execution-packet.json", digest))
    if packet["id"] != STUDY or packet["scope"]["horizon_sessions"] != HORIZON:
        raise ValueError("Packet is for a different study")
    files = {
        key: base.read_verified(HERE / ref["path"], ref["sha256"])
        for key, ref in packet["local_files"].items()
    }
    return packet, files


def profile(files):
    sessions = files["calendar"].decode("utf-8").splitlines()
    if sessions != sorted(set(sessions)):
        raise ValueError("Calendar must be strictly increasing")
    positions = {date: i for i, date in enumerate(sessions)}
    original = base.csv_rows(files["original_cohorts"])
    decisions = [r["decision"] for r in original]
    if len(decisions) != 454 or decisions != sorted(set(decisions)):
        raise ValueError("Frozen decision population differs")
    rows = []
    for r in original:
        if not r["entry"] or r["decision"] >= "2020-01-01":
            continue
        i = positions[r["decision"]] + 1
        if sessions[i] != r["entry"] or r["cash_etf"] != base.ETF:
            raise ValueError("Original entry or benchmark differs")
        exit_at = sessions[i + HORIZON]
        if exit_at < "2020-01-01":
            rows.append((r["decision"], r["entry"], exit_at, r["selected_stock"],
                         r["stock_weight"], r["etf_weight"]))
    recorded = [r for r in base.csv_rows(files["readiness"]) if r["horizon"] == str(HORIZON)]
    keys = ("decision", "entry", "exit", "ticker", "stock_weight", "etf_weight")
    missing = ("krx_nontrading_or_missing", "replay_missing", "etf_missing")
    if (
        rows != [tuple(r[key] for key in keys) for r in recorded]
        or len(rows) != 77 or len({r[3] for r in rows}) != 8
        or any(r["known_flags"] or any(r[col] != "0" for col in missing) for r in recorded)
        or any((r[4], r[5]) != ("0.2", "0.8") for r in rows)
        or len(disjoint(recorded)) != 3
    ):
        raise ValueError("H126 eligibility or the frozen population differs")
    return sessions, recorded


def disjoint(rows):
    # Earliest compatible exit maximizes the number of disjoint return intervals.
    chosen = []
    for r in sorted(rows, key=lambda r: (r["exit"], r["entry"], r["decision"])):
        if not chosen or r["entry"] >= chosen[-1]["exit"]:
            chosen.append(r)
    return chosen


def annualized_spread(active, comparator):
    exponent = 252 / HORIZON
    return 100 * (active["net_wealth"] ** exponent - comparator["net_wealth"] ** exponent)


def evaluate(rows, sessions, levels):
    positions = {date: i for i, date in enumerate(sessions)}
    results = []
    for r in rows:
        window = sessions[positions[r["entry"]]: positions[r["exit"]] + 1]
        stock = [levels[r["ticker"]][d] for d in window]
        etf = [levels[base.ETF][d] for d in window]
        mix, benchmark, only = base.paired(stock, etf, r["exit"], 1)
        results.append({
            "decision": r["decision"], "entry": r["entry"], "exit": r["exit"],
            "ticker": r["ticker"], "strategy": mix, "benchmark": benchmark,
            "selected_stock": only, "strategy_excess_pp": annualized_spread(mix, benchmark),
            "selected_stock_excess_pp": annualized_spread(only, benchmark),
        })
    tickers = sorted({r["ticker"] for r in results})
    by_stock = {
        t: base.summarize([r for r in results if r["ticker"] == t]) for t in tickers
    }
    horizon_spread_pp = 100 * statistics.fmean(
        r["strategy"]["net_wealth"] - r["benchmark"]["net_wealth"] for r in results
    )
    primary = base.summarize(results)
    return {
        "study": STUDY, "evidence": "EXPLORATORY_PREVIOUSLY_EXPOSED_ERA",
        "primary": primary,
        "selected_stock": base.summarize(results, "selected_stock_excess_pp"),
        "date_equal_net_horizon_spread_pp": horizon_spread_pp,
        "annualization_components_pp": {
            "linear": 2 * horizon_spread_pp,
            "squared_holding_period_returns": primary["mean_pp"] - 2 * horizon_spread_pp,
        },
        "by_stock": by_stock,
        "stock_equal_mean_pp": statistics.fmean(value["mean_pp"] for value in by_stock.values()),
        "leave_one_stock_out": {
            t: base.summarize([r for r in results if r["ticker"] != t]) for t in tickers
        },
        "earliest_exit_disjoint": disjoint(results),
        "cohorts": results,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("verify", "execute"))
    parser.add_argument("--expected-packet-sha", required=True)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--owner-approval", type=Path)
    args = parser.parse_args()
    packet, files = pinned_packet(args.expected_packet_sha)
    sessions, rows = profile(files)
    runtime = base.runtime()
    if args.mode == "verify":
        print(json.dumps({
            "cohorts": len(rows), "by_stock": dict(Counter(r["ticker"] for r in rows)),
            "max_disjoint": len(disjoint(rows)), "runtime_matches": runtime == packet["environment"],
            "state": packet["state"],
        }))
        return
    if not args.review or not args.owner_approval:
        parser.error("execute requires independent review and owner authorization receipts")
    base.authorizations(packet, args.expected_packet_sha, args.review, args.owner_approval)
    if runtime != packet["environment"]:
        raise ValueError("Execution environment differs")
    staging = Path(packet["input_staging"])
    archive = staging / packet["sources"]["archive"]["filename"]
    destination = Path(packet["output_root"]) / STUDY
    receipt = {
        "packet_sha256": args.expected_packet_sha, "review_sha256": base.file_sha(args.review),
        "owner_sha256": base.file_sha(args.owner_approval), "at_runtime": runtime,
    }

    def calculate():
        # The shared loader uses this legacy column for the caller's validated terminal date.
        windows = [
            {"entry": r["entry"], "exit_H504": r["exit"], "selected_stock": r["ticker"]}
            for r in rows
        ]
        levels = base.load_levels(packet, archive, staging, windows, sessions)
        return evaluate(rows, sessions, levels)

    base.run_once(destination, receipt, calculate)


if __name__ == "__main__":
    main()
