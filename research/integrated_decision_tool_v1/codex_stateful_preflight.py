"""Exercise portfolio transitions with synthetic marks and archived market-status metadata."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from . import backtest_runner as legacy
from . import codex_history_preflight as checks
from .codex_stateful_replay import Event, Ledger, Quote, Session, SourceGap, advance
from .portfolio import State

ROOT = Path(__file__).resolve().parents[2]
FIRST_CAPITAL = 100_000_000


def load_presence(provider, calendar):
    """Only date, identity and existence/volume flags leave this reader."""
    allowed = set(calendar)
    presence = defaultdict(dict)
    source = {}
    for name, digest in provider.inputs.items():
        if "/prices/" not in name:
            continue
        raw = subprocess.check_output(["git", "-C", str(ROOT), "show", f"{provider.commit}:{name}"])
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"Presence input changed: {name}")
        source[name] = digest
        for line in gzip.decompress(raw).splitlines():
            row = json.loads(line)
            day = row["date"]
            if day in allowed and (row.get("close") or 0) > 0:
                t = row["ticker"]
                trade = (row.get("volume") or 0) > 0
                if t in presence[day] and presence[day][t] != trade:
                    raise ValueError(f"Conflicting venue rows: {t} {day}")
                presence[day][t] = trade
    return presence, source


def formations(provider, calendar):
    """Reuse the frozen four-policy constructor and the official session ordering."""
    dates = {}
    skipped = {}
    krx = legacy.BUILD.KP
    original = krx.detect_splits
    krx.detect_splits = lambda frame: checks.split_candidates(frame, krx)
    try:
        for month in provider.months:
            fill = checks.first_session_after(calendar, month)
            if fill is None:
                skipped[month] = "NEXT_SESSION_MISSING"
                continue
            try:
                chars = provider.chars(month)
                rows = {v: legacy.target_weights(chars, v, legacy.ROUTES.KR_ACCOUNTING_CLASS)
                        for v in legacy.VARIANTS}
                if not all(rows.values()):
                    raise ValueError("Empty formation")
            except (IndexError, KeyError, ValueError) as e:
                skipped[month] = type(e).__name__
                continue
            if fill in dates:
                raise ValueError(f"Two formations mapped to {fill}")
            dates[fill] = rows
    finally:
        krx.detect_splits = original
    return dates, skipped


def _fake_quote(ticker, ordinal, tradable):
    key = sum((i + 1) * ord(c) for i, c in enumerate(ticker))
    return Quote(5000 + key % 200 * 100 + (ordinal + key) % 23 * 10, tradable)


def run_path(calendar, presence, dates, variant, *, repair_missing, injected):
    ledger = Ledger(State("KR", FIRST_CAPITAL))
    fills = Counter()
    observed_gaps = defaultdict(list)
    first_strict_failure = None
    for ordinal, day in enumerate(calendar):
        weights = dates.get(day, {}).get(variant)
        # A stale universe can propose a retired security; inject exactly one such order at
        # the first review after the invented event, without changing the strict lane.
        if repair_missing and weights is not None and day == "2016-11-02":
            weights = {t: .995 * w for t, w in weights.items()}
            weights["003450.KS"] = .005
        needed = set(ledger.account.positions) | (weights.keys() if weights else set())
        status = presence.get(day, {})
        held = set(ledger.account.positions)
        if missing := held - status.keys():
            for t in sorted(missing):
                observed_gaps[t].append(day)
        quotes = {t: _fake_quote(t, ordinal, bool(status[t])) for t in needed & status.keys()}
        if repair_missing:
            quotes.update({t: _fake_quote(t, ordinal, False) for t in held - status.keys()})
        try:
            ledger, plan = advance(ledger, Session(day, quotes, injected.get(day, ()), weights), total_return=False)
        except SourceGap as exc:
            first_strict_failure = {"date": exc.day, "reason": exc.reason, "securities": exc.securities}
            break
        fills["sessions"] += int(plan["revalued"])
        fills["reviews"] += int(weights is not None)
        fills["orders"] += len(plan["orders"])
        fills["deferred"] += len(plan["deferred"])
        fills["retiredIntentRejected"] += plan["retiredTargets"]
        fills["markOnlyHoldingDays"] += sum(t in status and not status[t] for t in held)
    gaps = {t: {"first": d[0], "last": d[-1], "sessions": len(d)} for t, d in sorted(observed_gaps.items())}
    return {"counts": dict(fills), "firstStrictFailure": first_strict_failure, "markGaps": gaps}


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--ref", required=True)
    p.add_argument("--marks", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    raw_marks = args.marks.read_bytes()
    mark_contract = json.loads(raw_marks)
    provider = legacy.RealKRProvider(args.ref)
    if provider.commit != mark_contract["sourceRef"]:
        raise ValueError("Selected session source is pinned to a different price ref")
    sessions = sorted(set(mark_contract["verifiedSessions"]))
    dates, skipped = formations(provider, sessions)
    if not dates:
        raise ValueError("No common formation")
    # Stay within the common formation calendar endpoint, rather than append a differently timed stub.
    calendar = [day for day in sessions if min(dates) <= day <= max(dates)]
    presence, source = load_presence(provider, calendar)
    # This fixture models retirement, not a real corporate-event inference. It never enables the source-real lane.
    injected = {"2016-11-01": (Event("synthetic-stale-membership", "003450.KS", "2016-10-31",
                                    "2016-11-01", "2016-11-01", "TERMINATE", 1370),)}
    result = {
        "status": "BLOCKED_NOT_READY_FOR_APPROVAL",
        "actualHistoricalReturnsReadOrComputed": False,
        "sourceRef": provider.commit, "sourcePriceSha256": source, "allFormationSourcesSha256": provider.inputs,
        "sessionSourceSha256": sha256(raw_marks).hexdigest(), "sessionBasis": mark_contract["calendarBasis"],
        "formationStart": min(dates), "latestVerifiedFormation": max(dates),
        "formations": len(dates), "sessions": len(calendar), "skippedFormation": skipped,
        "strict": {v: run_path(calendar, presence, dates, v, repair_missing=False, injected={})
                   for v in legacy.VARIANTS},
        "syntheticContinuation": {v: run_path(calendar, presence, dates, v, repair_missing=True, injected=injected)
                                  for v in legacy.VARIANTS},
        "limits": ["No authentic dividends, successor settlements or events are admitted in this preflight.",
                   "Official quote existence and volume drive the strict lane; marks are always invented.",
                   "Continuation injects fabricated valuation on gaps and an artificial terminal event. "
                   "A stale-membership buy intent is injected at the next review. Its counts describe a behavioral test, not executable historical periods."],
    }
    with args.out.open("x") as output:
        json.dump(result, output, indent=2, ensure_ascii=False, allow_nan=False)
        output.write("\n")


if __name__ == "__main__":
    main()
