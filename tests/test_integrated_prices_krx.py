"""Price snapshot: KRX official closes first, Naver only as a labelled fallback and a cross-check."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("idt_prices_krx_test", ROOT / "research/integrated_decision_tool_v1/prices.py")
PR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PR)

# 2026-12-11 closes: KRX regular session vs the Naver chart figure seen in the 2026-12-12 snapshot
TABLES = {"2026-12-11": {
    "sto/stk_bydd_trd": {"OutBlock_1": [{"ISU_SRT_CD": "005930", "TDD_CLSPRC": "175,900"},
                                        {"ISU_SRT_CD": "000660", "TDD_CLSPRC": "1,165,000"}]},
    "sto/ksq_bydd_trd": {"OutBlock_1": [{"ISU_SRT_CD": "247540", "TDD_CLSPRC": "98,000"}]},
    "etp/etf_bydd_trd": {"OutBlock_1": [{"ISU_SRT_CD": "069500", "TDD_CLSPRC": "61,000"}]}}}


def fake_call(base, path, params, key):
    day = f"{params['basDd'][:4]}-{params['basDd'][4:6]}-{params['basDd'][6:]}"
    return TABLES.get(day, {}).get(path, {"OutBlock_1": []})


def test_krx_closes_step_back_to_the_last_session_and_find_etfs():
    closes, errors = PR.krx_closes(["005930.KS", "247540.KQ", "069500.KS"], "2026-12-13", "k", fake_call, "b")
    assert errors == {}
    assert closes["005930.KS"]["close"] == 175900 and closes["005930.KS"]["date"] == "2026-12-11"
    assert closes["005930.KS"]["official"] is True and "stk_bydd_trd" in closes["005930.KS"]["source"]
    assert closes["247540.KQ"]["close"] == 98000
    assert closes["069500.KS"]["close"] == 61000 and "etf_bydd_trd" in closes["069500.KS"]["source"]


def test_all_tables_refused_is_a_failure_not_a_holiday():
    def refused(base, path, params, key):
        raise RuntimeError("HTTP 401 - Unauthorized Key")
    closes, errors = PR.krx_closes(["005930.KS"], "2026-12-11", "bad", refused, "b")
    assert closes == {} and set(errors) == {"KS", "KQ", "ETF"}


def test_snapshot_prefers_krx_and_lists_the_naver_gap():
    naver = {"005930.KS": 179500.0, "000660.KS": 1165000.0, "035720.KS": 40000.0}

    def nav(t, last):
        if t not in naver:
            raise ValueError("no bar")
        return {"date": "2026-12-11", "close": naver[t], "currency": "KRW", "source": "naver fchart daily",
                "official": False}

    def us(t, last):
        return {"date": "2026-12-11", "close": 600.0, "currency": "USD", "source": "yahoo chart daily"}

    snap = PR.snapshot(["005930.KS", "000660.KS", "035720.KS", "SPY"], "2026-12-11", "k", fake_call, nav, us)
    assert snap["closes"]["005930.KS"]["close"] == 175900 and snap["closes"]["005930.KS"]["official"]
    assert snap["crossCheck"] == {"005930.KS": {"krx": 175900.0, "naver": 179500.0, "gap": 0.0205}}
    assert snap["unofficialKr"] == ["035720.KS"]  # KRX did not list it: Naver figure kept, labelled
    assert snap["closes"]["SPY"]["close"] == 600.0


def test_without_a_key_kr_closes_are_labelled_unofficial():
    def nav(t, last):
        return {"date": "2026-12-11", "close": 179500.0, "currency": "KRW", "source": "naver fchart daily",
                "official": False}
    snap = PR.snapshot(["005930.KS"], "2026-12-11", "", None, nav, None)
    assert snap["unofficialKr"] == ["005930.KS"] and snap["krxErrors"] == {"ALL": "KRX_API_KEY not set"}
