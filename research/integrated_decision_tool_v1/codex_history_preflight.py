"""Audit a fixed Korean history by quote/turnover presence, without running a return path."""

from argparse import ArgumentParser
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import backtest_runner as runner

ROOT = Path(__file__).resolve().parents[2]


def first_session_after(calendar, snapshot):
    index = bisect_right(calendar, snapshot)
    return calendar[index] if index < len(calendar) else None


def split_candidates(frame, krx):
    """Narrow candidate days vectorially, leaving original split and registry rules intact."""
    if frame is None or not len(frame) or "ListedShares" not in frame:
        return pd.Series(1.0, index=getattr(frame, "index", pd.Index([])))
    share = pd.to_numeric(frame["ListedShares"], errors="coerce").to_numpy(float)
    price = pd.to_numeric(frame["Close"], errors="coerce").to_numpy(float)
    prev_share, curr_share = share[:-1], share[1:]
    moved = np.flatnonzero(np.isfinite(prev_share) & np.isfinite(curr_share)
                          & (prev_share > 0) & (curr_share != prev_share)) + 1
    registry = [(i, share[i] / share[i - 1]) for i in moved]
    n = len(frame)
    dates = np.arange(1, max(1, n - krx.LIQUIDATION_SESSIONS))
    before, after = price[dates - 1], price[dates]
    valid = np.isfinite(before) & np.isfinite(after) & (before > 0) & (after > 0)
    ratios = before[valid] / after[valid]
    wide = (1 + krx.SPLIT_RATIO_TOL) * (1 + 1e-12)
    possible = np.zeros(len(ratios), dtype=bool)
    for factor in krx.CLEAN_SPLIT_RATIOS:
        possible |= (ratios >= factor / wide) & (ratios <= factor * wide)
    output = np.ones(n)
    for i, ratio in zip(dates[valid][possible], ratios[possible], strict=True):
        factor = krx.nearest_clean_ratio(ratio)
        if factor is not None and krx._registry_confirms(registry, frame.index, i, factor):
            output[i] = factor
    return pd.Series(output, index=frame.index)


def longest_run(records):
    best, run = [], []
    for row in records:
        if row["mechanicallyEligible"]:
            run.append(row)
            if len(run) > len(best):
                best = run.copy()
        else:
            run.clear()
    return {"intervals": len(best), "firstSignal": best[0]["signal"] if best else None,
            "lastExecution": best[-1]["exit"] if best else None}


def audit(provider, calendar, has_mark, terminal):
    """List trading and marking gaps. A close with no positive volume is mark-only."""
    available_kr_price = provider.has_bar
    variants = runner.VARIANTS
    status = []
    classes = runner.ROUTES.KR_ACCOUNTING_CLASS
    calendar = sorted(set(calendar))
    for signal, following in zip(provider.months, provider.months[1:]):
        entry, exit_ = (first_session_after(calendar, s) for s in (signal, following))
        formation_error = None
        try:
            chars = provider.chars(signal)
        except (KeyError, ValueError) as exc:
            chars, formation_error = None, str(exc)
        row = {"signal": signal, "nextSignal": following, "entry": entry, "exit": exit_,
               "variants": {}, "accounting": None}
        if chars is not None:
            row["accounting"] = {leg: int(chars.loc[chars.common, leg].notna().sum()) for leg in runner.BUILD.LEGS}
        for variant in variants:
            try:
                # Handle empty input explicitly, before numpy's quantile rejects it.
                if chars is None:
                    raise ValueError(formation_error)
                if variant != "BENCHMARK_KOSPI200_PROXY":
                    checking = (runner.block_invalid_legs(chars, classes)
                                if variant != "QUANT_ONLY_K4" else chars)
                    cutoff = runner.BUILD.NYSE_P20_USD_M * runner.BUILD.USDKRW * 1e6
                    eligible = checking[checking.common & (checking.marketCap >= cutoff)]
                    empty = [leg for leg in runner.BUILD.LEGS if not eligible[leg].notna().any()]
                    if empty:
                        raise ValueError(f"No eligible formation observations: {', '.join(empty)}")
                weights = runner.target_weights(chars, variant, classes)
            except (KeyError, ValueError, IndexError) as exc:
                row["variants"][variant] = {"formationBlock": str(exc)}
                continue
            record = {"names": len(weights)}
            for key, date in (("entry", entry), ("exit", exit_)):
                missing = []
                mark_only = []
                for name in sorted(weights):
                    if date is None or not has_mark(name, date):
                        missing.append(name)
                    elif not available_kr_price(name, date):
                        mark_only.append(name)
                record[key] = {"missingMark": missing, "markOnlyNoTrade": mark_only}
            terminal_missing = sorted(t for t in weights if entry and exit_ and terminal.get(t)
                                      and entry <= terminal[t] <= exit_)
            record["unresolvedTerminal"] = terminal_missing
            row["variants"][variant] = record
        valid = entry is not None and exit_ is not None and all(
            "formationBlock" not in v and not v["unresolvedTerminal"] and
            not any(v[side][label] for side in ("entry", "exit") for label in ("missingMark", "markOnlyNoTrade"))
            for v in row["variants"].values()
        )
        row["mechanicallyEligible"] = bool(valid)
        status.append(row)
    return status


def assess_mark_retention(saved):
    """Coverage sensitivity from the saved diagnostics; it is not a stateful fill simulation."""
    def known_marks(window):
        return bool(window["entry"] and window["exit"]) and all(
            "formationBlock" not in variant and not variant["unresolvedTerminal"]
            and all(not variant[side]["missingMark"] for side in ("entry", "exit"))
            for variant in window["variants"].values()
        )
    windows = saved["windows"]
    possible = [{"signal": row["signal"], "exit": row["exit"], "mechanicallyEligible": known_marks(row)}
                for row in windows]
    missing_marks = {t for row in windows for var in row["variants"].values()
                     for side in ("entry", "exit") for t in var.get(side, {}).get("missingMark", [])
                     if row["entry"] and row["exit"]}
    unresolved = {t for row in windows for var in row["variants"].values() for t in var.get("unresolvedTerminal", [])}
    return {
        "windows": len(windows), "strict": saved["mechanicalCommonIntervals"],
        "conditionalMarkCoverage": sum(row["mechanicallyEligible"] for row in possible),
        "longestConditionalMarkCoverage": longest_run(possible), "codesWithRealSessionMarkGap": sorted(missing_marks),
        "unresolvedTerminalCodes": sorted(unresolved),
        "status": "METADATA_ONLY_BACKTEST_NOT_READY",
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--start", default="2016-01-01")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--marks", type=Path, required=True,
                        help="Pinned as-traded quote-presence JSON with sourceRef and {date:[ticker,...]}")
    args = parser.parse_args()
    marks_bytes = args.marks.read_bytes()
    source = json.loads(marks_bytes)
    provider = runner.RealKRProvider(args.ref, args.start)
    if source["sourceRef"] != provider.commit:
        raise ValueError("Mark coverage source ref does not match the provider")
    days = {day: set(names) for day, names in source["marksByDate"].items()}
    terminal_path = ROOT / "docs/results/kr-terminal-action-reconstruction-v2.json"
    terminal_records = json.loads(terminal_path.read_text())["securities"]
    terminal = {r["code"]: r.get("lastTradingDate") or r.get("lastMembershipDate") for r in terminal_records
                if r["completeness"].get("terminalActionChainResolved") != "READY"}
    krx = runner.BUILD.KP
    original = krx.detect_splits
    try:
        krx.detect_splits = lambda frame: split_candidates(frame, krx)
        windows = audit(provider, source["verifiedSessions"], lambda t, day: t in days.get(day, ()), terminal)
    finally:
        krx.detect_splits = original
    result = {
        "sourceRef": provider.commit, "marksSha256": sha256(marks_bytes).hexdigest(),
        "readValues": "TRADE_AND_MARK_PRESENCE_AND_FORMATION_ONLY",
        "sourceSha256": provider.inputs, "windows": windows,
        "mechanicalCommonIntervals": sum(r["mechanicallyEligible"] for r in windows),
        "longestMechanicalCommon": longest_run(windows),
        "formationFailures": Counter(v for row in windows for v, values in row["variants"].items()
                                     if "formationBlock" in values),
        "status": "DIAGNOSTIC_ONLY_PIT_VINTAGE_AND_TOTAL_RETURN_NOT_CERTIFIED",
    }
    with args.out.open("x", encoding="utf-8") as file:
        file.write(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
