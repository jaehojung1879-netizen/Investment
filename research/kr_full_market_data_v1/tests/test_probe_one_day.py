import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import probe_one_day as P  # noqa: E402

KEY = "SECRET-SENTINEL"


def run(fetch):
    lines = []
    code = P.probe(KEY, fetch=fetch, log=lines.append)
    text = "\n".join(lines)
    assert KEY not in text
    return code, text


def test_refusal_reports_krx_words_and_stops():
    def refuse(*_):
        raise P.Refused("HTTP 401 — Unauthorized API Call")
    code, text = run(refuse)
    assert code == 4 and "HTTP 401 — Unauthorized API Call" in text


def test_served_day_prints_counts_but_no_prices():
    row = {"BAS_DD": "20240102", "ISU_CD": "000001", "TDD_CLSPRC": "98765"}
    code, text = run(lambda *_: {"OutBlock_1": [row]})
    assert code == 0 and "1종목" in text and "98765" not in text


def test_empty_or_misdated_answer_is_not_success():
    assert run(lambda *_: {"OutBlock_1": []})[0] == 4
    row = {"BAS_DD": "20240103", "ISU_CD": "000001"}
    assert run(lambda *_: {"OutBlock_1": [row]})[0] == 4
    assert run(lambda *_: {"message": "x"})[0] == 4
