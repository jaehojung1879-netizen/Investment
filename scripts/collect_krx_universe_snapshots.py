"""Collect dated KOSPI market-cap cross-sections, so Korea stops being survivors-only.

WHAT THIS BUYS. `dataIntegrity` reports KR `membershipCoveragePct` 0.0 —
not because the measurement failed but because `build_universe_history.py`
writes no Korean rows at all, having refused two earlier sources that both
described a cross-section they had invented. The consequence is not cosmetic:
with Korea undescribed, the survivorship stress test has to assume the whole
Korean sleeve could be wrong, and replay-v15's `survivorshipBound` came back
`REVERSES_UNDER_MEASURED_GAP` with KR stressed at 100%.

WHY A SOURCE EXISTS NOW. Probes run #4, under a subscribed key, measured
`sto/stk_bydd_trd` (유가증권 일별매매정보) as POINT_IN_TIME: 77.42% overlap
between 2013-01-02 and 2026-09-01, 210 issues departed, and it reached the
oldest date asked for. Below-100% overlap WITH departed names is the pair that
separates dated history from one cross-section wearing many date stamps.

WHAT IT WRITES, AND WHAT IT REFUSES TO DECIDE. Raw ranked issues under
`<store>/krx-universe-YYYY.jsonl.gz`, one row per issue per date, carrying what
KRX said — code, name, market cap, listed shares — and the rank market cap put
that issue at that day. No universe rule is applied here. A rule baked into a
collected artifact cannot be changed without re-collecting it, so the rule
lives in `krx_universe.members_on_date` where a different one is a
re-derivation rather than a re-fetch.

`--top` is the one number that bounds the artifact, and it is a ceiling on the
ranking, not a universe size: 300 against a Korean universe of 68 leaves room
for any plausible widening, while keeping a decade of monthly cross-sections
small enough to carry in the ledger. Raising it is a re-collection of the dates
already done, which is why the done-set records the `top` each date was
collected at and re-collects a date that was taken at a lower one.

BUDGETED AND RESUMABLE, like the two fundamentals collectors, because an
unknown daily quota should cost a resumed run and not a lost one. A call that
is refused does not mark its date done, so tomorrow starts where today stopped.

Usage:
    KRX_API_KEY=... python scripts/collect_krx_universe_snapshots.py <store>
        [--start 2013-01-01] [--end today] [--frequency monthly|weekly]
        [--top 300] [--max-calls 400] [--max-minutes 60] [--pace 0.4]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import historical_store as HS  # noqa: E402
from pipeline import krx_universe as KU  # noqa: E402
from pipeline import replay_calendar as RC  # noqa: E402

# The service root and the one endpoint probes run #4 proved. Both overridable,
# because a wrong base is the single thing that would make a working endpoint
# look dead.
DEFAULT_BASE = "https://data-dbg.krx.co.kr/svc/apis"
ENDPOINT = "sto/stk_bydd_trd"

# The transport run #4 was served under. The probe varied this across five
# candidates precisely so the collector would not have to guess.
AUTH_HEADER = "AUTH_KEY"

DONE_NAME = "krx-universe-done.json"

# A requested date that falls on a market holiday is answered with no rows.
# Rather than dropping that month, step forward a few days to the next open
# session — and record the date KRX says it served, so the snapshot is dated by
# the session that happened and not by the holiday we asked about.
HOLIDAY_STEPS = 7


class Refused(RuntimeError):
    """The service declined. Not a fact about the data, so nothing is marked done."""


# A DONE MARKER IS A CLAIM ABOUT THE CALENDAR, SO IT NEEDS A CALENDAR. An empty
# answer was read as "the exchange was shut" with nothing to check it against,
# so an empty answer for an open session, or for a session that had not closed
# yet, was marked done and never asked again. The pinned XKRX calendar the
# replay already uses is the independent witness. A date is final only once
# its KST day has ended.
def calendar_session(day: str) -> bool:
    return bool(len(RC.sessions(day, day, "KR")))


def kst_today() -> str:
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)).date().isoformat()


def row_dates(payload: dict) -> set:
    """Every `BAS_DD` the rows carry, as ISO dates.

    A missing stamp is None, and so is a row that is not an object at all: the
    shared parsers skip such a row silently, so without this a response with a
    malformed row would still read as one cleanly dated session.
    """
    key = next((k for k in KU.ROWS_KEYS if k in (payload or {})), None)
    rows = (payload or {}).get(key) if key else None
    out: set = set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            out.add(None)
            continue
        stamp = KU._first(row, KU.DATE_KEYS)
        ok = bool(stamp) and len(stamp) == 8 and stamp.isdigit()
        out.add(f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}" if ok else None)
    return out


def malformed_rows(payload: dict) -> int:
    """Rows the shared parsers would drop without saying so.

    A row that is not an object, a row with no issue code, and a second row for
    a code already seen. `parse_issues`/`parse_bars` skip all three, so a
    response that lost rows this way would otherwise be certified exactly like a
    clean one. A row whose figures read as "-" is NOT counted: that is KRX
    stating it has no figure (a suspended issue), not a broken row.
    """
    key = next((k for k in KU.ROWS_KEYS if k in (payload or {})), None)
    rows = (payload or {}).get(key) if key else None
    bad, seen = 0, set()
    for row in rows if isinstance(rows, list) else []:
        code = KU._first(row, KU.CODE_KEYS) if isinstance(row, dict) else None
        if not code or code in seen:
            bad += 1
        else:
            seen.add(code)
    return bad


def atomic_bytes(path: Path, payload: bytes) -> bool:
    """Replace a file whole or not at all. True if the bytes changed."""
    if path.exists() and path.read_bytes() == payload:
        return False
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, path)
    return True


def atomic_shard(path: Path, rows: list[dict]) -> bool:
    """`HS.write_shard` into a temporary file, then one rename.

    An interrupted write leaves the previous complete shard in place instead of
    a truncated one, so already valid observations cannot be lost.
    """
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    HS.write_shard(tmp, rows)
    if not tmp.exists():
        return False
    payload = tmp.read_bytes()
    tmp.unlink()
    return atomic_bytes(path, payload)


def call(base: str, path: str, params: dict, auth_key: str,
         timeout: int = 40) -> dict:
    query = urllib.parse.urlencode(params)
    url = f"{base.rstrip('/')}/{path}?{query}"
    request = urllib.request.Request(url, headers={
        "Accept": "application/json",
        AUTH_HEADER: auth_key,
        "User-Agent": "InvestmentResearchDashboard/1.0",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read()[:400].decode("utf-8", "replace")
        message = None
        try:
            parsed = json.loads(body)
            message = parsed.get("respMsg") if isinstance(parsed, dict) else None
        except ValueError:
            pass
        # Carry KRX's own words. "Unauthorized Key" (the key is not recognised)
        # and "Unauthorized API Call" (the key is, this endpoint is not
        # subscribed) send whoever reads the log to different places, and a
        # label of our own would overwrite the distinction.
        raise Refused(f"HTTP {exc.code}"
                      + (f" — {message}" if message else f": {body[:160]}")) from None
    except ValueError as exc:
        raise Refused(f"response was not JSON: {exc}") from None
    except Exception as exc:  # pragma: no cover - network dependent
        raise Refused(f"{type(exc).__name__}: {exc}") from None


def load_done(store: Path) -> dict[str, int]:
    """Requested date -> the `--top` it was collected at.

    Kept beside the shards rather than inferred from them, for the same reason
    the fundamentals collectors keep one: a requested date that resolved
    forward to the next open session leaves no row under the date we asked
    about, and re-probing it every run would spend the budget on holidays.
    """
    path = store / DONE_NAME
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, int] = {}
    for date, top in raw.items():
        try:
            out[str(date)] = int(top)
        except (TypeError, ValueError):
            continue
    return out


def save_done(store: Path, done: dict[str, int]) -> None:
    atomic_bytes(store / DONE_NAME, (json.dumps(
        dict(sorted(done.items())), indent=0) + "\n").encode("utf-8"))


def pending_dates(targets: list[str], done: dict[str, int], top: int) -> list[str]:
    """Dates still owed, including ones taken at a shallower ranking than asked.

    A date collected at `--top 100` holds no rank-150 issue, so a later run at
    300 has to ask again or the ranking would be a decade of two different
    depths spliced together.
    """
    return [date for date in targets if done.get(date, 0) < top]


def window(requested: str) -> list[str]:
    """The requested date and the days the holiday walk may step forward to."""
    first = dt.date.fromisoformat(requested)
    return [(first + dt.timedelta(days=k)).isoformat() for k in range(HOLIDAY_STEPS + 1)]


def first_session(requested: str, is_session) -> str | None:
    """The one session a request may be answered with, or None if the window is shut.

    The holiday walk exists to date a snapshot by the session that actually
    followed the day asked about. That is the FIRST open day in the window,
    never a later one: accepting any later session would let a source failure
    on the first one be papered over by the next, and the month would be
    certified with a snapshot from the wrong day.
    """
    return next((d for d in window(requested) if is_session(d)), None)


def unsupported_done(done: dict[str, int], targets: list[str], shards: dict,
                     is_session, today: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """(reopened, conflicts): done markers no stored snapshot supports.

    A marker is supported only by rows dated the window's FIRST calendar
    session. A shut window stays done. A first session that has not ended yet
    cannot have been collected, so its marker is premature and is reopened. A
    final first session with no row of its own is reopened even when rows of
    some other day in the window are stored. Those other rows are reported as
    a conflict and left byte for byte as they are: this function never edits
    the store.
    """
    dated = {row.get("date") for rows in shards.values() for row in rows}
    wanted = set(targets)
    reopened, conflicts = [], []
    for requested in sorted(done):
        if requested not in wanted:
            continue
        first = first_session(requested, is_session)
        if first is None:
            continue
        if first >= today or first not in dated:
            reopened.append(requested)
            others = [d for d in window(requested) if d != first and d in dated]
            if others:
                conflicts.append((requested, others))
    return reopened, conflicts


def collect(store: Path, targets: list[str], *, auth_key: str, base: str,
            top: int, max_calls: int, max_minutes: float, pace: float,
            log=print, is_session=None, today: str | None = None) -> dict:
    store.mkdir(parents=True, exist_ok=True)
    is_session = is_session or calendar_session
    today = today or kst_today()
    done = load_done(store)

    shards: dict[int, list[dict]] = {}
    for path in sorted(store.glob("krx-universe-*.jsonl.gz")):
        try:
            year = int(path.stem.split("-")[-1].split(".")[0])
        except ValueError:
            continue
        shards[year] = HS.read_jsonl(path)

    reopened, conflicts = unsupported_done(done, targets, shards, is_session, today)
    for requested in reopened:
        done.pop(requested)
    pending = pending_dates(targets, done, top)
    # Retryable, never done: (requested, reason). A reason other than
    # NOT_YET_FINAL is the source failing to answer for a session that happened.
    deferred: list[tuple[str, str]] = []
    if reopened:
        log(f"근거 없는 완료 표시 {len(reopened)}건을 다시 요청: {', '.join(reopened)}")
    for requested, others in conflicts:
        log(f"  {requested}: 첫 거래일이 아닌 날짜의 행 {', '.join(others)} — 보존, 수정하지 않음")

    log(f"수집 대상 {len(targets)}일 · 이미 완료 {len(targets) - len(pending)}일 "
        f"· 남은 {len(pending)}일")
    log(f"이번 예산 {max_calls}콜 / {max_minutes}분 · 간격 {pace}s · 상위 {top}종목\n")

    started = time.monotonic()
    calls = 0
    fresh: dict[int, list[dict]] = {}
    collected: list[str] = []
    holidays: list[str] = []
    stopped: str | None = None

    for requested in pending:
        if calls >= max_calls:
            stopped = f"콜 예산 {max_calls} 소진"
            break
        if (time.monotonic() - started) / 60.0 >= max_minutes:
            stopped = f"시간 예산 {max_minutes}분 소진"
            break

        rows: list[dict] = []
        served = requested
        reason: str | None = None
        walked = 0
        # Walk forward over closed sessions. Each step is a call and is charged
        # to the budget, because a holiday costs the quota exactly as a trading
        # day does.
        for probe in window(requested):
            if calls >= max_calls:
                break
            if probe >= today:
                # Not final yet. An empty answer for it says nothing about
                # whether the exchange opened.
                reason = "NOT_YET_FINAL"
                break
            if pace and calls:
                time.sleep(pace)
            try:
                payload = call(base, ENDPOINT,
                               {"basDd": probe.replace("-", "")}, auth_key)
            except Refused as exc:
                # The service, not the data. Stop the run with nothing marked
                # done rather than recording a refusal as an empty exchange.
                log(f"  {probe}: 거절됨 — {exc}")
                stopped = f"{probe}에서 거절: {exc}"
                payload = None
                break
            calls += 1
            issues, error = KU.parse_issues(payload)
            if error:
                log(f"  {probe}: 응답을 읽을 수 없음 — {error}")
                stopped = f"{probe}: {error}"
                break
            if issues:
                served = KU.served_date(payload, probe)
                # KRX may answer a shut day with the next open session. That is
                # the holiday walk working, and it is accepted only when the
                # calendar agrees: the asked day closed, the served day a final
                # session inside the same window, every row on that one day.
                # The served day must be the window's FIRST session, whether
                # KRX was asked for it directly or for a shut day before it.
                first = first_session(requested, is_session)
                consistent = (row_dates(payload) == {served}
                              and served == first and served < today
                              and (served == probe or not is_session(probe)))
                if not consistent:
                    reason = f"RESPONSE_DATE_MISMATCH:{probe}->{served}"
                    break
                if malformed_rows(payload):
                    reason = f"MALFORMED_ROWS:{served}:{malformed_rows(payload)}"
                    break
                rows = KU.snapshot_rows(served, KU.rank_issues(issues, top))
                if not rows:
                    reason = f"ZERO_RANKED_ROWS:{served}"
                break
            if is_session(probe):
                reason = f"EMPTY_RESPONSE_ON_EXPECTED_SESSION:{probe}"
                break
            holidays.append(probe)
            walked += 1
        if stopped:
            break
        if reason or (not rows and walked < len(window(requested))):
            # Budget ran out inside the walk, or the answer certifies nothing.
            if not reason:
                stopped = f"콜 예산 {max_calls} 소진"
                break
            deferred.append((requested, reason))
            log(f"  {requested}: 완료 표시하지 않음 — {reason}")
            continue
        if not rows:
            log(f"  {requested}: {HOLIDAY_STEPS}일을 내다봐도 거래일이 없음 — 건너뜀")
            # Marked done: the exchange was shut, which is a fact about the
            # calendar and will not change on a retry.
            done[requested] = top
            continue

        fresh.setdefault(KU.shard_year(served), []).extend(rows)
        done[requested] = top
        collected.append(served)
        if len(collected) % 12 == 0 or len(collected) == 1:
            log(f"  {served}: {len(rows)}종목 (누적 {len(collected)}일, {calls}콜)")

    written: list[str] = []
    for year, rows in sorted(fresh.items()):
        merged = shards.get(year, []) + rows
        path = store / f"krx-universe-{year}.jsonl.gz"
        # Byte-deterministic: an unchanged shard returns False and is not
        # re-committed, so a re-run that collects nothing new is a no-op diff.
        if atomic_shard(path, merged):
            written.append(path.name)
    # Done is written after the shards, so an interrupted run never certifies
    # rows it did not keep.
    save_done(store, done)

    remaining = len(pending_dates(targets, done, top))
    log(f"\n{len(collected)}일 수집 · {calls}콜 · 휴장 {len(holidays)}건 "
        f"· 샤드 {len(written)}개 기록 · 보류 {len(deferred)}일 · 남은 {remaining}일")
    if stopped:
        log(f"중단: {stopped}")
    return {"collected": collected, "calls": calls, "holidays": holidays,
            "written": written, "remaining": remaining, "stopped": stopped,
            "deferred": deferred, "reopened": reopened, "conflicts": conflicts}


def exit_code(result: dict, kept) -> int:
    """Non-zero only when this run kept nothing and the source failed.

    A refusal, or an expected session the source would not answer, with zero
    rows kept must not read as a finished collection. Dates that are merely not
    final yet are an ordinary wait. Rows kept before a failure are real, so that
    run still exits 0 and its commit step keeps them.
    """
    source_failed = bool(result["stopped"]) or any(
        reason != "NOT_YET_FINAL" for _, reason in result.get("deferred", []))
    return 1 if source_failed and not kept else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", help="어디에 샤드를 쓸지")
    parser.add_argument("--start", default="2013-01-01")
    parser.add_argument("--end", default=None, help="기본값: 오늘")
    parser.add_argument("--frequency", default="monthly",
                        choices=sorted(KU.FREQUENCIES))
    parser.add_argument("--top", type=int, default=300)
    parser.add_argument("--max-calls", type=int, default=400)
    parser.add_argument("--max-minutes", type=float, default=60.0)
    parser.add_argument("--pace", type=float, default=0.4)
    parser.add_argument("--base", default=DEFAULT_BASE)
    args = parser.parse_args(argv)

    auth_key = (os.environ.get("KRX_API_KEY") or "").strip()
    if not auth_key:
        print("KRX_API_KEY가 없습니다. 키 없이 수집하면 서비스 거절을 "
              "'거래 없음'으로 기록하게 되므로 중단합니다.")
        return 2

    end = args.end or dt.date.today().isoformat()
    targets = KU.target_dates(args.start, end, args.frequency)
    result = collect(Path(args.store), targets, auth_key=auth_key,
                     base=args.base, top=args.top, max_calls=args.max_calls,
                     max_minutes=args.max_minutes, pace=args.pace)
    # A refusal is not a broken run — the store keeps everything collected
    # before it and the next run resumes — but it must not read as success
    # either, or an unsubscribed key would look like a finished backfill.
    return exit_code(result, result["collected"])


if __name__ == "__main__":
    raise SystemExit(main())
