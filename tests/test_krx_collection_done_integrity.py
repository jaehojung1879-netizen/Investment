"""A done marker must never certify data the store does not hold.

Both KRX collectors used to read any empty answer as "the exchange was shut"
and mark the date done for good. That covered an open session the source did
not answer, a session not yet final, a wrongly dated answer and a filter that
kept nothing (#292 7257152699, LAB-O-KRX-COLLECTOR-FIX-20261130). These
tests use the real pinned XKRX calendar, so dates are real sessions and real
closures. The network is never touched: `call` is replaced.

Arguments the old code did not have (`is_session`, `today`) are passed only when
the function accepts them, so this file also runs against the pre-fix scripts
and shows which cases failed there.
"""
from __future__ import annotations

import inspect
import json
import pathlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import collect_krx_daily_prices as CP  # noqa: E402
import collect_krx_universe_snapshots as CC  # noqa: E402
from pipeline import historical_store as HS  # noqa: E402

TODAY = "2026-12-01"  # the scheduled monthly run's KST date (Tuesday, a session)


def _bars(codes, date, close="1000"):
    return {"OutBlock_1": [
        {"ISU_CD": c, "BAS_DD": date.replace("-", ""), "TDD_CLSPRC": close,
         "TDD_OPNPRC": close, "TDD_HGPRC": close, "TDD_LWPRC": close,
         "ACC_TRDVOL": "10", "LIST_SHRS": "1000"} for c in codes]}


def _market(codes, date, cap="1000"):
    return {"OutBlock_1": [
        {"ISU_CD": c, "ISU_NM": f"이름{c}", "BAS_DD": date.replace("-", ""),
         "MKTCAP": cap, "LIST_SHRS": "100"} for c in codes]}


def _fake(responses):
    asked = []

    def call(base, path, params, auth_key, timeout=40):
        asked.append(params["basDd"])
        return responses.get(params["basDd"], {"OutBlock_1": []})

    call.asked = asked
    return call


def _supported(fn, **extra):
    names = inspect.signature(fn).parameters
    return {k: v for k, v in extra.items() if k in names}


def _prices(tmp_path, targets, responses, monkeypatch, keep=None, today=TODAY):
    call = _fake(responses)
    monkeypatch.setattr(CP, "call", call)
    result = CP.collect(tmp_path, targets, auth_key="k", base="b", keep=keep,
                        max_calls=100, max_minutes=10, pace=0.0,
                        log=lambda *a: None, **_supported(CP.collect, today=today))
    result["asked"] = call.asked
    return result


def _members(tmp_path, targets, responses, monkeypatch, today=TODAY):
    call = _fake(responses)
    monkeypatch.setattr(CC, "call", call)
    result = CC.collect(tmp_path, targets, auth_key="k", base="b", top=10,
                        max_calls=100, max_minutes=10, pace=0.0,
                        log=lambda *a: None, **_supported(CC.collect, today=today))
    result["asked"] = call.asked
    return result


def _price_dates(store):
    return {r["date"] for p in store.glob("krx-prices-*.jsonl.gz")
            for r in HS.read_jsonl(p)}


# ------------------------------------------------------------ price collector

def test_price_empty_answer_on_an_open_session_is_retried_not_done(tmp_path, monkeypatch):
    first = _prices(tmp_path, ["2026-11-27"], {}, monkeypatch)
    assert "2026-11-27" not in CP.load_done(tmp_path)
    assert first["closed"] == []
    # The next run asks again and keeps the bars once they are served.
    second = _prices(tmp_path, ["2026-11-27"],
                     {"20261127": _bars(["000001"], "2026-11-27")}, monkeypatch)
    assert second["asked"] == ["20261127"]
    assert _price_dates(tmp_path) == {"2026-11-27"}
    assert "2026-11-27" in CP.load_done(tmp_path)


def test_price_answer_dated_another_session_is_neither_stored_nor_done(tmp_path, monkeypatch):
    _prices(tmp_path, ["2026-11-27"], {"20261127": _bars(["000001"], "2026-11-26")}, monkeypatch)
    assert CP.load_done(tmp_path) == set()
    assert _price_dates(tmp_path) == set()


def test_price_answer_with_mixed_dates_is_not_done(tmp_path, monkeypatch):
    mixed = _bars(["000001"], "2026-11-27")
    mixed["OutBlock_1"] += _bars(["000002"], "2026-11-26")["OutBlock_1"]
    _prices(tmp_path, ["2026-11-27"], {"20261127": mixed}, monkeypatch)
    assert CP.load_done(tmp_path) == set()
    assert _price_dates(tmp_path) == set()


def test_price_zero_retained_rows_is_not_done(tmp_path, monkeypatch):
    _prices(tmp_path, ["2026-11-27"], {"20261127": _bars(["999999"], "2026-11-27")},
            monkeypatch, keep={"000001.KS"})
    assert CP.load_done(tmp_path) == set()


def test_price_session_not_yet_final_is_not_even_asked(tmp_path, monkeypatch):
    result = _prices(tmp_path, ["2026-11-30", "2026-12-01", "2026-12-02"],
                     {"20261130": _bars(["000001"], "2026-11-30"),
                      "20261201": _bars(["000001"], "2026-12-01")}, monkeypatch)
    # 11-30 ended in KST; 12-01 is still today; 12-02 is the future.
    assert result["asked"] == ["20261130"]
    assert CP.load_done(tmp_path) == {"2026-11-30"}


def test_price_genuinely_closed_day_is_done_and_never_asked_again(tmp_path, monkeypatch):
    first = _prices(tmp_path, ["2026-12-31"], {}, monkeypatch, today="2027-01-05")
    assert first["closed"] == ["2026-12-31"]
    second = _prices(tmp_path, ["2026-12-31"], {}, monkeypatch, today="2027-01-05")
    assert second["asked"] == []


def test_price_legacy_done_marker_without_bars_is_reopened(tmp_path, monkeypatch):
    (tmp_path / CP.DONE_NAME).write_text(json.dumps(["2026-10-01", "2026-11-01"]))
    result = _prices(tmp_path, ["2026-10-01", "2026-11-01"],
                     {"20261001": _bars(["000001"], "2026-10-01")}, monkeypatch)
    # 10-01 was a session with nothing stored; 11-01 was a Sunday and stays done.
    assert result["asked"] == ["20261001"]
    assert _price_dates(tmp_path) == {"2026-10-01"}
    assert CP.load_done(tmp_path) == {"2026-10-01", "2026-11-01"}


def test_price_existing_observation_is_never_replaced(tmp_path, monkeypatch):
    _prices(tmp_path, ["2026-11-27"], {"20261127": _bars(["000001"], "2026-11-27", "1000")},
            monkeypatch)
    (tmp_path / CP.DONE_NAME).unlink()  # the marker is lost; the bars are not
    _prices(tmp_path, ["2026-11-27"], {"20261127": _bars(["000001"], "2026-11-27", "2000")},
            monkeypatch)
    rows = HS.read_jsonl(tmp_path / "krx-prices-2026.jsonl.gz")
    assert [r["close"] for r in rows] == [1000.0]


def test_price_interrupted_shard_write_keeps_the_previous_shard_and_done(
        tmp_path, monkeypatch):
    _prices(tmp_path, ["2026-11-26"], {"20261126": _bars(["000001"], "2026-11-26")}, monkeypatch)
    shard = tmp_path / "krx-prices-2026.jsonl.gz"
    before, done_before = shard.read_bytes(), (tmp_path / CP.DONE_NAME).read_bytes()
    real = pathlib.Path.write_bytes

    def torn(self, data):
        if "krx-prices-2026" in self.name:
            real(self, data[:10])
            raise OSError("disk full")
        return real(self, data)

    monkeypatch.setattr(pathlib.Path, "write_bytes", torn)
    with pytest.raises(OSError):
        _prices(tmp_path, ["2026-11-26", "2026-11-27"],
                {"20261127": _bars(["000001"], "2026-11-27")}, monkeypatch)
    monkeypatch.setattr(pathlib.Path, "write_bytes", real)
    assert shard.read_bytes() == before
    assert (tmp_path / CP.DONE_NAME).read_bytes() == done_before


def test_price_exit_code_fails_only_a_run_that_kept_nothing_from_a_failing_source():
    assert CP.exit_code({"stopped": None, "deferred": [("d", "EMPTY_RESPONSE_ON_EXPECTED_SESSION")]}, []) == 1
    assert CP.exit_code({"stopped": None, "deferred": [("d", "NOT_YET_FINAL")]}, []) == 0
    assert CP.exit_code({"stopped": None, "deferred": [("d", "ZERO_RETAINED_ROWS")]}, ["x"]) == 0


# ------------------------------------------------------- membership collector

def test_membership_request_for_today_is_not_asked_and_not_done(tmp_path, monkeypatch):
    """The 2026-12-01 04:20 UTC scheduled run asks for 2026-12-01 itself."""
    result = _members(tmp_path, ["2026-12-01"], {}, monkeypatch)
    assert result["asked"] == []
    assert CC.load_done(tmp_path) == {}


def test_membership_window_running_into_the_unfinished_future_is_not_done(
        tmp_path, monkeypatch):
    # Sat, Sun shut; Mon 11-30 a session but today is 11-30, so not final.
    result = _members(tmp_path, ["2026-11-28"], {}, monkeypatch, today="2026-11-30")
    assert result["asked"] == ["20261128", "20261129"]
    assert CC.load_done(tmp_path) == {}


def test_membership_empty_answer_on_an_open_session_is_not_done(tmp_path, monkeypatch):
    _members(tmp_path, ["2026-10-01"], {}, monkeypatch)
    assert CC.load_done(tmp_path) == {}


def test_membership_holiday_still_steps_to_the_next_open_session(tmp_path, monkeypatch):
    result = _members(tmp_path, ["2026-11-01"],
                      {"20261102": _market(["000001"], "2026-11-02")}, monkeypatch)
    assert result["collected"] == ["2026-11-02"]
    assert result["asked"] == ["20261101", "20261102"]
    assert CC.load_done(tmp_path) == {"2026-11-01": 10}


def test_membership_shut_day_answered_with_the_next_session_is_accepted(tmp_path, monkeypatch):
    result = _members(tmp_path, ["2026-11-01"],
                      {"20261101": _market(["000001"], "2026-11-02")}, monkeypatch)
    assert result["collected"] == ["2026-11-02"]
    rows = HS.read_jsonl(tmp_path / "krx-universe-2026.jsonl.gz")
    assert {r["date"] for r in rows} == {"2026-11-02"}


def test_membership_open_session_answered_with_another_date_is_not_done(tmp_path, monkeypatch):
    _members(tmp_path, ["2026-10-01"], {"20261001": _market(["000001"], "2026-09-30")},
             monkeypatch)
    assert CC.load_done(tmp_path) == {}
    assert not list(tmp_path.glob("krx-universe-*.jsonl.gz"))


def test_membership_answer_with_no_rankable_issue_is_not_done(tmp_path, monkeypatch):
    _members(tmp_path, ["2026-10-01"], {"20261001": _market(["000001"], "2026-10-01", cap="-")},
             monkeypatch)
    assert CC.load_done(tmp_path) == {}


def test_membership_genuinely_closed_window_is_still_done(tmp_path, monkeypatch):
    # 2017-09-30 .. 2017-10-07: the Chuseok closure, eight shut days in a row.
    result = _members(tmp_path, ["2017-09-30"], {}, monkeypatch)
    assert len(result["asked"]) == 8
    assert CC.load_done(tmp_path) == {"2017-09-30": 10}


def test_membership_legacy_done_marker_without_rows_is_reopened(tmp_path, monkeypatch):
    (tmp_path / CC.DONE_NAME).write_text(json.dumps({"2026-11-01": 10, "2017-09-30": 10}))
    result = _members(tmp_path, ["2017-09-30", "2026-11-01"],
                      {"20261101": _market(["000001"], "2026-11-02")}, monkeypatch)
    assert result["asked"] == ["20261101"]
    assert result["collected"] == ["2026-11-02"]
    assert CC.load_done(tmp_path) == {"2017-09-30": 10, "2026-11-01": 10}


def test_membership_budget_running_out_inside_the_walk_is_not_done(tmp_path, monkeypatch):
    call = _fake({})
    monkeypatch.setattr(CC, "call", call)
    CC.collect(tmp_path, ["2017-09-30"], auth_key="k", base="b", top=10, max_calls=3,
               max_minutes=10, pace=0.0, log=lambda *a: None,
               **_supported(CC.collect, today=TODAY))
    assert CC.load_done(tmp_path) == {}


# ------------------------------------------- round 2 (#292 7275808719, GPT REVISE)
#
# The holiday walk may date a snapshot only by the window's FIRST session, a
# legacy marker is supported only by rows of that session, and rows the shared
# parsers would drop silently, or a retained bar with an unusable close, keep a
# date retryable.

def test_membership_shut_day_answered_with_a_later_session_than_the_first_is_not_done(
        tmp_path, monkeypatch):
    # Sun 11-01 asked; 11-02 is the first session, KRX answered with 11-03.
    result = _members(tmp_path, ["2026-11-01"],
                      {"20261101": _market(["000001"], "2026-11-03")}, monkeypatch)
    assert result["collected"] == []
    assert CC.load_done(tmp_path) == {}
    assert not list(tmp_path.glob("krx-universe-*.jsonl.gz"))


def test_membership_legacy_marker_supported_only_by_a_later_session_is_reopened(
        tmp_path, monkeypatch):
    # A legacy run stored 11-03 rows under the 11-01 request. They are kept
    # byte for byte; the request is asked again for 11-02.
    CC.atomic_shard(tmp_path / "krx-universe-2026.jsonl.gz",
                    CC.KU.snapshot_rows("2026-11-03", CC.KU.rank_issues(
                        CC.KU.parse_issues(_market(["000009"], "2026-11-03"))[0], 10)))
    (tmp_path / CC.DONE_NAME).write_text(json.dumps({"2026-11-01": 10}))
    before = {json.dumps(r, sort_keys=True)
              for r in HS.read_jsonl(tmp_path / "krx-universe-2026.jsonl.gz")}
    result = _members(tmp_path, ["2026-11-01"],
                      {"20261101": _market(["000001"], "2026-11-02")}, monkeypatch)
    assert result["reopened"] == ["2026-11-01"]
    assert result["conflicts"] == [("2026-11-01", ["2026-11-03"])]
    assert result["collected"] == ["2026-11-02"]
    after = {json.dumps(r, sort_keys=True)
             for r in HS.read_jsonl(tmp_path / "krx-universe-2026.jsonl.gz")}
    assert before <= after
    assert {json.loads(r)["date"] for r in after} == {"2026-11-02", "2026-11-03"}


def test_membership_legacy_marker_whose_first_session_has_not_ended_is_reopened(
        tmp_path, monkeypatch):
    (tmp_path / CC.DONE_NAME).write_text(json.dumps({"2026-11-28": 10}))
    result = _members(tmp_path, ["2026-11-28"], {}, monkeypatch, today="2026-11-30")
    assert result["reopened"] == ["2026-11-28"]
    assert CC.load_done(tmp_path) == {}


def test_membership_legacy_marker_with_first_session_rows_stays_done(tmp_path, monkeypatch):
    CC.atomic_shard(tmp_path / "krx-universe-2026.jsonl.gz",
                    CC.KU.snapshot_rows("2026-11-02", CC.KU.rank_issues(
                        CC.KU.parse_issues(_market(["000001"], "2026-11-02"))[0], 10)))
    (tmp_path / CC.DONE_NAME).write_text(json.dumps({"2026-11-01": 10}))
    result = _members(tmp_path, ["2026-11-01"], {}, monkeypatch)
    assert result["reopened"] == [] and result["asked"] == []


@pytest.mark.parametrize("extra", [
    ["not-an-object"],
    [{"ISU_NM": "코드없음", "BAS_DD": "20261001", "MKTCAP": "5", "LIST_SHRS": "1"}],
    [{"ISU_CD": "000001", "ISU_NM": "중복", "BAS_DD": "20261001", "MKTCAP": "9",
      "LIST_SHRS": "1"}],
], ids=["non-object", "no-code", "duplicate-code"])
def test_membership_response_with_rows_the_parser_would_drop_is_not_done(
        tmp_path, monkeypatch, extra):
    payload = _market(["000001", "000002"], "2026-10-01")
    payload["OutBlock_1"] += extra
    _members(tmp_path, ["2026-10-01"], {"20261001": payload}, monkeypatch)
    assert CC.load_done(tmp_path) == {}


def test_membership_issue_with_no_market_cap_is_not_a_malformed_row(tmp_path, monkeypatch):
    payload = _market(["000001"], "2026-10-01")
    payload["OutBlock_1"] += _market(["000002"], "2026-10-01", cap="-")["OutBlock_1"]
    result = _members(tmp_path, ["2026-10-01"], {"20261001": payload}, monkeypatch)
    assert result["collected"] == ["2026-10-01"]


@pytest.mark.parametrize("close", ["nan", "inf", "-5", "0"])
def test_price_retained_bar_with_an_unusable_close_is_not_done(tmp_path, monkeypatch, close):
    payload = _bars(["000001"], "2026-11-27")
    payload["OutBlock_1"] += _bars(["000002"], "2026-11-27", close=close)["OutBlock_1"]
    _prices(tmp_path, ["2026-11-27"], {"20261127": payload}, monkeypatch)
    assert CP.load_done(tmp_path) == set()
    assert _price_dates(tmp_path) == set()


def test_price_response_with_rows_the_parser_would_drop_is_not_done(tmp_path, monkeypatch):
    payload = _bars(["000001"], "2026-11-27")
    payload["OutBlock_1"] += ["not-an-object"]
    _prices(tmp_path, ["2026-11-27"], {"20261127": payload}, monkeypatch)
    assert CP.load_done(tmp_path) == set()


def test_price_legacy_marker_supported_only_by_an_unusable_close_is_reopened(
        tmp_path, monkeypatch):
    rows = CP.KP.bar_rows("2026-11-27", CP.KP.parse_bars(
        _bars(["000001"], "2026-11-27", close="-5"))[0])
    CP.atomic_shard(tmp_path / "krx-prices-2026.jsonl.gz", rows)
    (tmp_path / CP.DONE_NAME).write_text(json.dumps(["2026-11-27"]))
    result = _prices(tmp_path, ["2026-11-27"], {}, monkeypatch)
    assert result["reopened"] == ["2026-11-27"]
    assert CP.load_done(tmp_path) == set()


def _stored_bar_bytes(store):
    return (store / "krx-prices-2026.jsonl.gz").read_bytes()


def test_price_successful_retry_shadowed_by_a_stored_invalid_close_is_not_done(
        tmp_path, monkeypatch):
    # GPT LAB_REVIEW 7279752606 P0: the store keeps the first row of an id, so
    # a valid fresh bar under the id of a stored -5 row would persist as -5
    # under a fresh done marker, and reopen on every later run.
    rows = CP.KP.bar_rows("2026-11-27", CP.KP.parse_bars(
        _bars(["000001"], "2026-11-27", close="-5"))[0])
    CP.atomic_shard(tmp_path / "krx-prices-2026.jsonl.gz", rows)
    (tmp_path / CP.DONE_NAME).write_text(json.dumps(["2026-11-27"]))
    before = _stored_bar_bytes(tmp_path)
    result = _prices(tmp_path, ["2026-11-27"],
                     {"20261127": _bars(["000001"], "2026-11-27")}, monkeypatch)
    assert result["reopened"] == ["2026-11-27"]
    assert CP.load_done(tmp_path) == set()
    assert result["sessions"] == []
    assert [r for _, r in result["deferred"]] == [
        "STORED_INVALID_CLOSE_CONFLICT:1"]
    assert result["conflicts"] == [("2026-11-27", ["000001.KS"])]
    # The stored observation is preserved byte for byte, never replaced.
    assert _stored_bar_bytes(tmp_path) == before


def test_price_stored_valid_row_with_the_same_id_is_preserved_and_done(
        tmp_path, monkeypatch):
    # Control: a stored USABLE row under the same id is kept (first write
    # wins) and does supply the date, so the date may be done.
    rows = CP.KP.bar_rows("2026-11-27", CP.KP.parse_bars(
        _bars(["000001"], "2026-11-27", close="900"))[0])
    CP.atomic_shard(tmp_path / "krx-prices-2026.jsonl.gz", rows)
    before = _stored_bar_bytes(tmp_path)
    result = _prices(tmp_path, ["2026-11-27"],
                     {"20261127": _bars(["000001"], "2026-11-27")}, monkeypatch)
    assert CP.load_done(tmp_path) == {"2026-11-27"}
    assert result["conflicts"] == []
    assert _stored_bar_bytes(tmp_path) == before
    stored = HS.read_jsonl(tmp_path / "krx-prices-2026.jsonl.gz")
    assert [r["close"] for r in stored] == [900.0]


def test_price_done_dates_always_have_a_usable_persisted_close(tmp_path, monkeypatch):
    # Post-dedupe invariant across a mixed store: every date this run marks
    # done has at least one usable close in what was actually persisted.
    bad = CP.KP.bar_rows("2026-11-26", CP.KP.parse_bars(
        _bars(["000001"], "2026-11-26", close="nan"))[0])
    CP.atomic_shard(tmp_path / "krx-prices-2026.jsonl.gz", bad)
    _prices(tmp_path, ["2026-11-26", "2026-11-27"],
            {"20261126": _bars(["000001"], "2026-11-26"),
             "20261127": _bars(["000001"], "2026-11-27")}, monkeypatch)
    usable = {r["date"] for r in HS.read_jsonl(tmp_path / "krx-prices-2026.jsonl.gz")
              if CP.valid_close(r.get("close"))}
    assert CP.load_done(tmp_path) == {"2026-11-27"}
    assert CP.load_done(tmp_path) <= usable
