"""공급자 점검: 키 유출 금지, 키 없음과 자료 없음의 구분, 현재 전망과 과거 전망의 구분"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import probe_us_pit_fundamentals as H
import probe_us_vendor_capabilities as C

ENV = {v: "SECRETKEY123" for v in C.KEYS.values()}


def one(status, body, vendor="FMP"):
    b = body if isinstance(body, bytes) else json.dumps(body).encode()
    return C.probe(ENV, lambda *a: (status, b), lambda s: None, [(vendor, "x", "https://e.invalid/a?b=1")])[0]


def test_missing_key_is_not_a_statement_about_the_data(tmp_path):
    r = C.probe({}, lambda *a: 1 / 0)
    assert len(r) == len(C.CHECKS) and {x["result"] for x in r} == {"KEY_NOT_INJECTED"}


def test_key_never_reaches_the_output():
    r = one(403, {"error": "key SECRETKEY123 has no access"})
    assert r["result"] == "PLAN_LIMIT" and "SECRETKEY123" not in json.dumps(r) and "[KEY]" in r["message"]
    assert "SECRETKEY123" not in json.dumps(one(500, b"<html>SECRETKEY123"))


def test_outcomes_are_kept_apart():
    assert [one(s, {})["result"] for s in (401, 402, 403, 429, 500, 200)] == ["KEY_REJECTED", "PLAN_LIMIT", "PLAN_LIMIT", "RATE_LIMIT", "REFUSED", "EMPTY"]
    assert one(None, b"TimeoutError")["result"] == "NETWORK_ERROR" and one(200, {"Error Message": "no"})["result"] == "REFUSED" and one(200, {"s": "no_data"})["result"] == "EMPTY"


def test_values_are_not_published_but_dates_and_fields_are():
    r = one(200, [{"date": "2027-09-30", "epsAvg": 98.7654}, {"date": "2026-09-30", "epsAvg": 1.0}])
    assert (r["rows"], r["firstDate"], r["lastDate"]) == (2, "2026-09-30", "2027-09-30") and "98.7654" not in json.dumps(r)
    assert r["observationDateFields"] == []          # 회계기간 날짜만 있는 전망은 과거 시점 전망이 아니다
    assert one(200, [{"publishedDate": "2020-01-02"}])["observationDateFields"] == ["publishedDate"]


def test_entry_point_runs_the_check_without_keys(tmp_path, monkeypatch):
    for k in C.KEYS.values():
        monkeypatch.delenv(k, raising=False)
    f = tmp_path / "o.json"
    assert H.main(["--output", str(f), "--capabilities"]) == 3 and json.loads(f.read_text())["contract"] == "US_VENDOR_CAPABILITIES_V1"
