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
