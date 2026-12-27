"""Quarterly paper list: python -m research.quarterly_paper_v1.run <ledger folder of a signal-history checkout>

Called once a day by scripts/update_ledger.py after the desk feed. It writes the three site files into that
checkout and nothing else; the ledger workflow commits and pushes them. No order, account or sealed ledger is touched.

  before the quarter's last close   WAITING
  close +30 min to next open        PREVIEW until the month-end receipt exists, BLOCKED or STALE on bad material,
                                    RECORDED once both lists pass. A recorded quarter is never rewritten.
  after that                        MISSED. Nothing is filled in later.
"""

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .model import build, quarter, targets
from .publication import assemble, extends, published, show, verify, write
from .sources import CAP, CFG, capital, financial, paper, require, sha, snapshot, utc

CAPS = "research-strategies/investment-desk-v1/caps.jsonl"
MISSED_DAYS = 14  # how long a missed quarter stays the headline before the next one is announced
CODES = {
    "HASH_MISMATCH", "CAP_NOT_READY", "CAP_UNVERIFIED", "CAP_TIME", "CAP_RANK", "CAP_CONFLICT", "CAP_FILING", "CAP_HISTORY",
    "MONTHLY_STATUS", "CLASS_AMBIGUOUS", "STALE_MONTH", "FILING_TIME_UNPROVEN", "CHAIN_OR_FORBIDDEN_FIELD",
    "SOURCE_MISSING", "LEDGER_PIN", "E_RULE",
}  # fmt: skip


def current(now):
    """The latest quarter whose recording window has opened."""
    m = now.year * 100 + (now.month + 2) // 3 * 3
    return m if paper.window(m)[0] <= now else paper._add(m, -3)


def attempt(m, now, history, load):
    """One try inside the window. Returns a payload; bad material becomes a state, never a guess."""
    try:
        ref, files, caps = load(m)
        p, r = financial(files, m, now)
        if not r:
            return build(m, now, "PREVIEW", history, "NO_RECEIPT", asof=p["asOf"])
        cap, pin = capital(caps, m, now)
        refs = [
            dict(id="CAP", ruleVersion=CAP, asOf=r["asOf"], sha256=pin, supportSha256=sha(caps)),
            dict(
                id="E",
                ruleVersion=p["ruleVersion"],
                asOf=r["asOf"],
                sha256=r["digest"],
                commit=ref,
                ledgerSha256=sha(files["ledger.jsonl"]),
                latestSha256=sha(files["site/latest.json"]),
                statusSha256=sha(files[f"status/{m}.json"]),
                codeSha256=p["codeSha256"],
            ),
        ]
        return build(m, now, "RECORDED", history, positions=targets(cap, r), refs=refs)
    except (ValueError, KeyError, TypeError, ArithmeticError, OSError, IndexError, AttributeError) as exc:
        code = str(exc) if str(exc) in CODES else "INVALID_SOURCE"
        print(f"quarterly: {code} ({type(exc).__name__}: {exc})", file=sys.stderr)
        return build(m, now, "STALE" if code == "STALE_MONTH" else "BLOCKED", history, code)


def step(old, now, load, clock=None, synthetic=False):
    """Files to publish, or None when what is published still stands."""
    history, receipts, status = verify(old, synthetic) if old else ([], [], None)
    last = status["lastAttempt"] if status else None
    require(not last or now >= utc(last["generatedAt"]), "ROLLBACK")
    m = current(now)
    q, end = quarter(m), paper.window(m)[1]
    if any(p["quarter"] == q for p in history):
        return None
    if now < end:
        payload = attempt(m, now, history, load)
        done = clock() if clock else now
        if done >= end:  # the material arrived too late to have been decided before the open
            payload = build(m, done, "MISSED", history, "WINDOW_CLOSED")
    elif last and last["quarter"] <= q and (last["quarter"], last["state"]) != (q, "MISSED"):
        payload = build(m, now, "MISSED", history, "WINDOW_CLOSED")
    elif last and last["quarter"] == q and now < end + timedelta(days=MISSED_DAYS):
        return None
    else:
        payload = build(paper._add(m, 3), now, "WAITING", history, "NO_RECEIPT")
    files = assemble(payload, receipts, old, paper.stamp(clock() if clock else now), synthetic)
    if old:
        extends(old, files)
    return files


def run(ledger, clock=lambda: datetime.now(timezone.utc)):
    ledger = Path(ledger).resolve()

    def git(*args):
        return subprocess.run(["git", "-C", str(ledger), *args], capture_output=True, text=True)

    top, head = git("rev-parse", "--show-prefix"), git("rev-parse", "HEAD")
    if top.returncode or head.returncode:
        return "NOT_A_LEDGER_CHECKOUT"
    commit, prefix = head.stdout.strip(), top.stdout.strip().rstrip("/")
    if prefix != "ledger" or not show(ledger, commit, CFG["path"] + "/ledger.jsonl"):
        return "NOT_A_LEDGER_CHECKOUT"

    def load(m):
        raw = (ledger / CAPS).read_bytes() if (ledger / CAPS).exists() else b""
        require(raw.startswith(show(ledger, commit, f"ledger/{CAPS}") or b""), "CAP_HISTORY")
        return commit, snapshot(commit, m, ledger), raw

    files = step(published(ledger, commit), clock(), load, clock)
    if files is None:
        return "UNCHANGED"
    write(ledger, files)
    last = json.loads(files["publication-status.json"])["lastAttempt"]
    return f"{last['quarter']} {last['state']} {','.join(last['warnings'])}".strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ledger")
    print("quarterly:", run(ap.parse_args().ledger))


if __name__ == "__main__":
    main()
