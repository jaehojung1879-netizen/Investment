"""Quarterly 70/30 paper list. Issuers, prices and ledgers are invented; the #441 serializer and receipt code is real."""

import json
import re
import subprocess
import sys
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

import pytest

from research.quarterly_paper_v1 import publication as P
from research.quarterly_paper_v1 import run as R
from research.quarterly_paper_v1 import shape
from research.quarterly_paper_v1.demo import STATES, denied, identity, inputs, scene, simulate
from research.quarterly_paper_v1.model import validate
from research.quarterly_paper_v1.sources import CAL, CFG, capital, paper, period, sha, utc

M = 202612
A, B = paper.window(M)
HERE = Path(R.__file__).parent


def latest(files):
    return json.loads(files["latest.json"])


def state(files):
    p = latest(files)
    return p["quarter"], p["state"], p["warnings"]


def test_calendar():
    assert period(M) == ("2026-12-31", "2026-12-31T21:00:00Z", "2027-01-04")
    assert period(202403) == ("2024-03-28", "2024-03-28T20:00:00Z", "2024-04-01")
    assert CAL.session_close("2026-12-24") == utc("2026-12-24T18:00:00Z")
    assert [R.current(utc(t)) for t in ("2026-12-27T06:00:00Z", "2026-12-31T21:29:59Z", "2026-12-31T21:30:00Z", "2027-02-01T00:00:00Z")] == [202609, 202609, 202612, 202612]


def test_a_year_of_daily_runs():
    """The daily job: announce, record inside the window, then leave the record alone until the next close."""
    files, seen, now = None, [], utc("2026-12-27T06:00:00Z")
    while now < utc("2027-04-20T06:00:00Z"):
        new = simulate(files, M, lambda m: inputs(m, range(m % 5, m % 5 + 5), 6), now)
        if new:
            seen.append((now.strftime("%m-%d"), *state(new)[:2]))
            files = new
        now += timedelta(days=1)
    assert seen == [(f"12-{d}", "2026Q4", "WAITING") for d in (27, 28, 29, 30, 31)] + [("01-01", "2026Q4", "RECORDED"), ("04-01", "2027Q1", "RECORDED")]
    assert [p["quarter"] for p in P.verify(files, True)[0]] == ["2026Q4", "2027Q1"]


def test_a_missed_quarter_is_said_once_and_never_filled_in():
    files, seen, now = None, [], utc("2026-12-30T06:00:00Z")
    while now < utc("2027-02-01T00:00:00Z"):
        new = simulate(files, M, denied, now)
        if new and state(new) != (seen[-1] if seen else None):
            seen.append(state(new))
        files, now = new or files, now + timedelta(days=1)
    assert seen == [("2026Q4", "WAITING", ["NO_RECEIPT"]), ("2026Q4", "BLOCKED", ["INVALID_SOURCE"]), ("2026Q4", "MISSED", ["WINDOW_CLOSED"]), ("2027Q1", "WAITING", ["NO_RECEIPT"])]
    after = simulate(files, 202703, inputs)
    assert state(after) == ("2027Q1", "RECORDED", ["FIRST_RECORD"]) and not latest(after)["changes"]


def test_the_window_closes_at_the_next_open():
    assert state(simulate(None, M, inputs, B - timedelta(seconds=1)))[1] == "RECORDED"
    first = scene("WAITING")
    assert state(simulate(first, M, inputs, B))[1] == "MISSED"
    from unittest.mock import patch
    with patch.dict(CFG, pins=[]):
        late = R.step(first, B - timedelta(seconds=5), inputs, clock=lambda: B, synthetic=True)
    assert state(late) == ("2026Q4", "MISSED", ["WINDOW_CLOSED"]) and not P.verify(late, True)[0]


def test_overlaps_and_changes():
    one = simulate(None, 202112, inputs)
    p = latest(one)
    assert len(p["positions"]) == 7 and sum(x["targetBps"] for x in p["positions"]) == 10000 and not p["changes"]
    files, moves = None, []
    for m, i, j in [(202603, 1, 6), (202606, 1, 1), (202609, 6, 1), (M, 22, 27)]:
        files = simulate(files, m, lambda m: inputs(m, range(i, i + 5), j))
        moves += [(c["beforeBps"], c["afterBps"], c["deltaBps"]) for c in latest(files)["changes"] if c["issuerId"] == identity(1)]
    assert moves == [(1400, 2000, 600), (2000, 600, -1400), (600, 0, -600)] and len(latest(files)["changes"]) == 20


def test_share_classes_of_one_issuer():
    ref, files, caps = inputs(M)
    r = json.loads(files["ledger.jsonl"].splitlines()[-1])
    from research.quarterly_paper_v1.model import targets
    r["evidence"]["BRK.B"] = r["evidence"].pop("DEMO3")
    r["holdings"]["top5"][0] = "BRK.B"
    cap = {identity(i): f"DEMO{i}" for i in (1, 2, 4, 5)} | {identity(3): "BRK-B"}
    assert next(x for x in targets(cap, r) if x["issuerId"] == identity(3))["targetBps"] == 2000
    cap[identity(3)] = "BRK-A"
    with pytest.raises(ValueError, match="CLASS_AMBIGUOUS"):
        targets(cap, r)


CAP_FAULTS = {
    "CAP_NOT_READY": lambda r: r.update(asOf="2026-12-30"),
    "CAP_UNVERIFIED": lambda r: r.update(state="UNVERIFIED"),
    "CAP_TIME": lambda r: r.update(recordedAt="2026-12-31T20:59:00Z"),
    "CAP_RANK": lambda r: r["top"][1].update(issuerId=r["top"][0]["issuerId"]),
    "CAP_CONFLICT": lambda r: r["checks"]["DEMO5"].update(mcap=1e12),
    "CAP_FILING": lambda r: r["checks"]["DEMO1"].update(sharesAsOf="2026-05-01"),
}


@pytest.mark.parametrize("code", CAP_FAULTS)
def test_a_doubtful_cap_list_blocks_the_quarter(code):
    ref, files, caps = inputs(M)
    r = json.loads(caps)
    CAP_FAULTS[code](r)
    done = simulate(None, M, lambda m: (ref, files, P.encode(r)))
    assert state(done) == ("2026Q4", "BLOCKED", [code]) and not latest(done)["positions"]
    again = simulate(done, M, inputs, A + timedelta(days=1))
    assert state(again)[1] == "RECORDED"  # the next daily run may still record it inside the window


def test_a_later_verified_row_replaces_an_unverified_one():
    _, _, caps = inputs(M)
    first = P.encode(dict(json.loads(caps), state="UNVERIFIED", checks={}))
    assert capital(first + caps, M, A)[1] == sha(caps.strip())


@pytest.mark.parametrize("case", ["duplicate", "hash", "truncation", "price", "forbidden", "coverage", "signals", "basis", "status", "html", "rule", "403"])
def test_a_broken_month_end_ledger_blocks_the_quarter(case):
    ref, f, caps = inputs(M)
    site, lst = json.loads(f["site/latest.json"]), json.loads(f[f"runs/{M}/list.json"])
    p = site["candidates"][0]
    if case == "duplicate":
        lst["lists"]["top20"][1]["issuer"] = identity(3)
    elif case == "hash":
        f["ledger.jsonl"] += b" "
    elif case == "truncation":
        f["ledger.jsonl.head.json"] = b"{}"
    elif case == "price":
        p["price"]["date"] = "2026-12-30"
    elif case == "forbidden":
        p["extra"] = [{"recommendation": "x"}]
    elif case == "coverage":
        site["coverage"]["eightSignals"] = 899
    elif case == "signals":
        p["signals"] = 7
    elif case == "basis":
        site["shareBasis"] = "COMPANY"
    elif case == "status":
        del f[f"status/{M}.json"]
    elif case == "html":
        p["ticker"] = "<img>"
    elif case == "rule":
        site["codeSha256"] = "0" * 64
    elif case == "403":
        f["ledger.jsonl"] = b"HTTP 403"
    f[f"runs/{M}/list.json"], f["site/latest.json"] = P.encode(lst), P.encode(site)
    f["site/publication-status.json"] = P.encode(dict(json.loads(f["site/publication-status.json"]), latestSha256=sha(P.encode(site))))
    done = simulate(None, M, lambda m: (ref, f, caps))
    assert state(done)[1] == "BLOCKED" and not latest(done)["positions"] and not P.verify(done, True)[0]


def test_the_real_ledger_pins_refuse_an_invented_ledger():
    done = R.step(None, A, inputs, synthetic=True)
    assert state(done) == ("2026Q4", "BLOCKED", ["LEDGER_PIN"])


def test_a_publication_is_refused_whole():
    files = scene("NEXT")
    assert len(P.verify(files, True)[0]) == 2
    with pytest.raises(ValueError, match="MODE"):
        P.verify(files)  # an invented publication never passes for a real one
    for name in P.FILES:
        with pytest.raises(ValueError):
            P.verify({**files, name: files[name].replace(b"2027Q1", b"2027Q2", 1)}, True)
    book, status = json.loads(files["history.json"]), json.loads(files["publication-status.json"])
    book["receipts"][0]["payload"]["positions"][0]["score"] = 1
    edited = P.encode(book)
    with pytest.raises(ValueError, match="CHAIN"):
        P.verify({**files, "history.json": edited, "publication-status.json": P.encode(dict(status, historySha256=sha(edited)))}, True)
    bad = deepcopy(latest(files))
    bad["positions"][0]["targetBps"] = 0
    with pytest.raises(ValueError):
        validate(bad, P.verify(files, True)[0][:1])


def test_history_only_grows_by_one():
    one, two = scene("RECORDED"), scene("NEXT")
    P.extends(one, two)
    P.extends(one, one)
    for old, new in ((two, one), (one, {"history.json": simulate(None, M, lambda m: inputs(m, start=4))["history.json"]}), ({"history.json": b'{"receipts":[]}'}, two)):
        with pytest.raises(ValueError, match="HISTORY_CONFLICT"):
            P.extends(old, new)


def test_a_failure_keeps_the_earlier_record():
    one = scene("RECORDED")
    a = paper.window(202703)[0]
    blocked = simulate(one, 202703, denied)
    assert state(blocked)[1] == "BLOCKED" and P.verify(blocked, True)[2]["lastSuccess"] == "2026Q4"
    stale = simulate(blocked, 202703, lambda m: inputs(M), a + timedelta(hours=1))
    assert state(stale) == ("2027Q1", "STALE", ["STALE_MONTH"]) and json.loads(stale["history.json"]) == json.loads(one["history.json"])
    with pytest.raises(ValueError, match="ROLLBACK"):
        simulate(blocked, 202703, inputs, a - timedelta(days=1))


def test_the_committed_fixtures_are_what_the_code_makes():
    for name in STATES:
        assert {n: (HERE / "fixtures" / name / n).read_bytes() for n in P.FILES} == scene(name), name


def test_the_built_in_schema_check():
    root = {"$defs": {}, "type": "object"}
    ok = lambda v, rule: shape.matches(v, rule, root)  # noqa: E731
    assert not ok(True, {"enum": [1]}) and not ok(1, {"enum": [True]}) and not ok(True, {"type": "integer"})
    assert not ok("2026Q4x", {"pattern": "^20[0-9]{2}Q[1-4]$"}) and not ok("2026Q4\n", {"pattern": "^20[0-9]{2}Q[1-4]$"})
    assert not ok([1], {"minItems": 2}) and not ok({"a": 1}, {"additionalProperties": False, "properties": {}}) and not ok({}, {"required": ["a"]})
    with pytest.raises(ValueError, match="SCHEMA_KEYWORD"):
        ok(1, {"maximum": 0})


def test_the_built_in_schema_check_agrees_with_jsonschema():
    lib = pytest.importorskip("jsonschema").Draft202012Validator(P.SCHEMA)
    p = latest(scene("NEXT"))
    trials = [p, {}, dict(p, state="WAITING"), dict(p, extra=1), dict(p, positions=[]), dict(p, asOf=None), dict(p, warnings=["<b>"])]
    trials += [dict(p, **{k: v}) for k in p for v in (None, True, 1, "x", [], {})]
    for t in trials:
        assert shape.matches(t, P.SCHEMA, P.SCHEMA) == lib.is_valid(t), t


# ---- the daily job itself, on a real git checkout ----------------------------------------------------

@pytest.fixture
def checkout(tmp_path, monkeypatch):
    """A signal-history checkout holding an invented month-end ledger."""
    monkeypatch.setitem(CFG, "pins", [])
    ledger = tmp_path / "work/ledger"

    def git(*a):
        return subprocess.run(["git", "-C", str(tmp_path / "work"), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()

    def put(m, commit=True, **k):
        _, files, caps = inputs(m, **k)
        for n, data in files.items():
            f = tmp_path / "work" / CFG["path"] / n
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
        (ledger / R.CAPS).parent.mkdir(parents=True, exist_ok=True)
        if commit:
            git("add", ".")
            git("commit", "-qm", "ledger")
        with (ledger / R.CAPS).open("ab") as f:  # written by the same job, not committed yet
            f.write(caps)

    (tmp_path / "work").mkdir()
    git("init", "-q")
    return ledger, put, git


def test_the_daily_job_writes_only_its_three_files(checkout):
    ledger, put, git = checkout
    put(M, preview=True)
    assert R.run(ledger, lambda: A - timedelta(days=4)) == "2026Q4 WAITING NO_RECEIPT"
    assert R.run(ledger, lambda: A) == "2026Q4 PREVIEW NO_RECEIPT"
    git("checkout", "-q", "--", ".")
    git("add", ".")
    git("commit", "-qm", "day")
    (ledger / R.CAPS).unlink()
    put(M)
    assert R.run(ledger, lambda: A + timedelta(hours=9)) == "2026Q4 RECORDED FIRST_RECORD"
    changed = {x.split()[-1] for x in git("status", "--porcelain", "-uall").splitlines()}
    assert changed <= {f"ledger/{P.FOLDER}/{n}" for n in P.FILES} | {"ledger/" + R.CAPS}
    files = {n: (ledger / P.FOLDER / n).read_bytes() for n in P.FILES}
    history, _, status = P.verify(files)
    assert status["status"] == "PUBLISHED" and status["publishedAt"] and not status["synthetic"]
    ref = history[0]["sourceRefs"][1]["commit"]
    assert ref == git("rev-parse", "HEAD")
    git("add", ".")
    git("commit", "-qm", "recorded")
    assert R.run(ledger, lambda: A + timedelta(days=1)) == "UNCHANGED"


def test_an_edited_cap_history_is_refused(checkout):
    ledger, put, git = checkout
    put(M)
    git("add", ".")
    git("commit", "-qm", "caps")
    f = ledger / R.CAPS
    f.write_bytes(f.read_bytes().replace(b"DEMO1", b"DEMO9"))
    assert R.run(ledger, lambda: A + timedelta(hours=9)) == "2026Q4 BLOCKED CAP_HISTORY"


def test_any_other_folder_is_left_alone(tmp_path, checkout):
    assert R.run(tmp_path) == "NOT_A_LEDGER_CHECKOUT" and not list(tmp_path.glob("research-strategies"))
    ledger, _, git = checkout
    ledger.mkdir()
    (ledger / "x").write_text("1")
    git("add", ".")
    git("commit", "-qm", "x")
    assert R.run(ledger) == "NOT_A_LEDGER_CHECKOUT" and [p.name for p in ledger.iterdir()] == ["x"]
    done = subprocess.run([sys.executable, "-m", "research.quarterly_paper_v1.run", str(tmp_path)], cwd=HERE.parents[1], capture_output=True, text=True)
    assert done.returncode == 0 and "NOT_A_LEDGER_CHECKOUT" in done.stdout


def test_there_is_no_order_or_push_in_the_package():
    text = "\n".join(p.read_text(encoding="utf-8") for p in HERE.glob("*.py"))
    assert not re.search(r'"(push|commit|fetch)"|requests|urllib|broker|place_order|getActualPositions', text)
