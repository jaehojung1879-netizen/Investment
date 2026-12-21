"""kr-structural-edge-v1: 합성 자료 단위 시험 (실제 가격·결과를 읽지 않는다)."""
import numpy as np
import pandas as pd
import pytest

from research.kr_structural_edge_v1 import stats as ST
from research.kr_structural_edge_v1 import study_ipo as A
from research.kr_structural_edge_v1 import study_pairs as B

ROW = {"sample": "KR", "pref": "999995.KS", "common": "999990.KS", "issuer": "999990", "min_value": 1e9, "note": ""}


def frame(p, c, value=2e9):
    ix = pd.bdate_range("2015-01-01", periods=len(p))
    f = pd.DataFrame({"p": p, "c": c}, index=ix, dtype=float)
    f["pr"], f["cr"] = f["p"].pct_change().fillna(0), f["c"].pct_change().fillna(0)
    f["pv"] = f["cv"] = 1e5
    f["pm"] = f["cm"] = float(value)
    return f


def test_signal_uses_only_past_and_executes_next_session():
    rng = np.random.default_rng(1)
    p, c = (100 * np.exp(np.cumsum(rng.normal(0, .01, 900))) for _ in range(2))
    full = B.pair_months(ROW, frame(p, c))
    q = p.copy()
    q[700:] *= 3                                         # 미래만 바꾼다
    cut = B.pair_months(ROW, frame(q, c))
    day = frame(p, c).index[700]
    a, b = (x[x["exec"] < day - pd.Timedelta(days=35)].reset_index(drop=True) for x in (full, cut))
    pd.testing.assert_frame_equal(a, b)
    assert (full["exec"] > full["signal"]).all()


def test_states_costs_and_liquidity_gate():
    n = 900
    c = np.full(n, 100.0)
    p = 60 + 5 * np.sin(np.arange(n) / 60)               # 완만한 왕복
    m = B.pair_months(ROW, frame(p, c))
    assert set(m["w"]) <= {0.0, 0.5, 1.0} and {0.0, 1.0} <= set(m["w"])
    turn = np.abs(np.diff(np.r_[0.5, m["w"]]))
    assert np.allclose(m["cost"] > 0, turn > 0)
    assert m.loc[turn == 1.0, "cost"].min() == pytest.approx((40 + 25) / 1e4, abs=6e-4)   # 양쪽 20bp + 매도세
    assert B.pair_months(ROW, frame(p, c, value=5e8)).empty


def test_tick_and_limit_rules():
    assert A.on_tick(79900, "2024-07-11", True) and not A.on_tick(15987.4, "2024-07-11", False)
    assert A.tick(30000, "2022-01-05", False) == 50 and A.tick(60000, "2022-01-05", False) == 100
    assert A.limits("2022-01-05", 10000)[1] < 26200 < A.limits("2024-01-05", 10000)[1]


def test_equal_allotment_is_capped_and_charged():
    t = pd.DataFrame({"offer_price": [10000.0, 10000.0], "eq_q": [50000.0, 500000.0], "sub_n": [100000.0, 5000.0],
                      "list_date": ["2024-05-02", "2024-05-02"], "sub_start": ["2024-04-22"] * 2, "exit_open": [20000.0, 6000.0]})
    pnl = A.equal_pnl(t)
    sell = 1 - (5.5 + 18) / 1e4
    assert pnl[0] == pytest.approx(0.5 * (20000 * sell - 10000) - 2000)
    assert pnl[1] == pytest.approx(10 * (6000 * sell - 10000) - 2000)            # 비인기 공모주는 10주 모두 배정


def test_missing_year_scaling_and_zero_fill():
    y = np.array([2021, 2021, 2022])
    p = np.array([100.0, np.nan, 50.0])
    span = sum(A.years_span().values())
    assert A.annual_total(y, p, {2021: 2, 2022: 1}) == pytest.approx((200 + 50) / span)


def test_proportional_locks_cash_and_caps_requests():
    base = dict(offer_price=10000.0, al_q=1e6, sub_n=1e5, sub_q=1e9, eq_q=5e5, pr_q=5e5, band_state="TOP", list_date="2024-05-10",
                sub_start="2024-04-30", exit_open=20000.0, year=2024, cluster="2024-04")
    t = pd.DataFrame([dict(base, corp_code="a", sub_end="2024-05-02", pay_date="2024-05-07"),
                      dict(base, corp_code="b", sub_end="2024-05-03", pay_date="2024-05-08"),
                      dict(base, corp_code="c", sub_end="2024-05-20", pay_date="2024-05-22", band_state="BELOW")])
    u = A.proportional(t, lambda d: 0.03)
    assert list(u["corp_code"]) == ["a", "b"]
    assert u["request"].iloc[0] == 20000 and u["request"].iloc[1] == 0          # 첫 청약이 1억원을 묶는다


def test_bootstrap_is_deterministic_and_bonferroni():
    x = np.arange(60.0)
    assert np.array_equal(ST.block_bootstrap_mean(x, draws=50), ST.block_bootstrap_mean(x, draws=50))
    assert ST.ALPHA == 0.0125


def test_yahoo_factor_is_not_applied_twice_after_a_pre_event_break():
    ix = pd.bdate_range("2023-09-01", periods=200)
    raw = pd.DataFrame({"close": np.full(200, 1000.0)}, index=ix)
    event = pd.Series({ix[150]: 2.0})
    adjusted = raw.copy()
    adjusted.loc[ix[:150], "close"] = 500.0                      # 정상: 이벤트 전체를 소급 조정 → 단절 없음
    adjusted.loc[ix[150:], "close"] = 500.0
    assert A.basis(adjusted, event, ix[0])[0] == 2.0
    broken = raw.copy()
    broken.loc[ix[143:], "close"] = 500.0                        # 이벤트 7세션 전에 절반으로 끊김 → 이미 원 체결가
    assert A.basis(broken, event, ix[0])[0] == 1.0


def test_listing_open_band_before_june_2023_is_90_to_200_percent():
    assert A.limits("2022-01-05", 10000, "open") == pytest.approx((8955, 20100))
    assert A.limits("2023-06-26", 10000, "open") == A.limits("2023-06-26", 10000)


def test_pair_months_near_an_unadjusted_break_are_dropped():
    n = 900
    p = 60 + 5 * np.sin(np.arange(n) / 60)
    f = frame(p, np.full(n, 100.0))
    f["brk"] = False
    whole = B.pair_months(ROW, f)
    f.iloc[500, f.columns.get_loc("brk")] = True
    cut = B.pair_months(ROW, f)
    lost = whole[~whole["signal"].isin(cut["signal"])]
    assert 11 <= len(lost) <= 14


def test_published_decisions_match_the_locked_gates():
    import json
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    before = (root / "research/kr_structural_edge_v1/results/decisions.json").read_text()
    done = subprocess.run([sys.executable, str(root / "research/kr_structural_edge_v1/verify.py")], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout
    assert (root / "research/kr_structural_edge_v1/results/decisions.json").read_text() == before      # 검산은 파일을 고치지 않는다
    d = json.loads(before)
    assert {k: d[k]["verdict"] for k in ("A1", "A2", "B1", "B2")} == {"A1": "CANDIDATE", "A2": "NOT_SUPPORTED", "B1": "NOT_SUPPORTED", "B2": "NOT_SUPPORTED"}
    assert d["promotionEligible"] is False
