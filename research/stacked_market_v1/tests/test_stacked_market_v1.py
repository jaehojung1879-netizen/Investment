"""연구 전용 테스트. 원자료 없이 돌아간다(원자료가 필요한 검사는 결과 CSV로 대신한다)."""
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "code"))
en = pytest.importorskip("engine")
import run_d  # noqa: E402
import run_e  # noqa: E402
import run_verdict  # noqa: E402

RES = HERE / "results"


def panel_x(n: int = 120) -> pd.DataFrame:
    g = np.random.default_rng(1)
    return pd.DataFrame(g.normal(0.004, 0.04, (n, 6)), columns=en.ASSETS, index=pd.period_range("1973-01", periods=n, freq="M"))


def test_protocol_is_the_frozen_one():
    assert hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest() == "d728334429213f02178f20c45ee2753167a74413d55ba8e5cbec00ff4b086280"


def test_fund_list_has_closed_funds():
    rows = list(csv.DictReader(open(HERE / "data" / "fund_list.csv")))
    used = [r for r in rows if r["tier"] in ("CORE", "BROAD") and r["series_id"]]
    assert len(used) == 58 and sum(r["status"] == "GONE" for r in used) == 27


def test_trend_weight_uses_past_only():
    x = panel_x()
    _, w = en.trend(x)
    y = x.copy()
    y.iloc[60:] = -y.iloc[60:] * 5
    _, w2 = en.trend(y)
    pd.testing.assert_frame_equal(w.iloc[:61], w2.iloc[:61])
    assert not np.allclose(w.iloc[62:].fillna(0), w2.iloc[62:].fillna(0))


def test_trend_sign_and_first_month():
    x = panel_x()
    r, w = en.trend(x)
    assert r.first_valid_index() == x.index[12]
    assert np.sign(w.iloc[40, 0]) == np.sign(np.log1p(x.iloc[28:40, 0]).sum())


def test_stack_matches_protocol_formula():
    i = pd.period_range("2000-01", periods=2, freq="M")
    s, g, t = pd.Series([0.01, -0.02], i), pd.Series([0.03, 0.0], i), pd.Series([-0.01, 0.02], i)
    want = s + 0.15 * (g - 0.007 / 12) + 0.15 * (t - 0.019 / 12)
    pd.testing.assert_series_equal(en.stack(s, g, t), want)


def test_annual_reset_equals_monthly_in_first_month_and_no_moves():
    i = pd.period_range("2000-01", periods=24, freq="M")
    z = pd.Series(0.0, i)
    np.testing.assert_allclose(en.stack_annual_reset(z, z, z).iloc[0], en.stack(z, z, z).iloc[0])


def test_mdd_and_cagr():
    r = pd.Series([0.1, -0.5, 0.2])
    assert en.mdd(r) == pytest.approx(-0.5)
    assert en.cagr(pd.Series([0.01] * 12)) == pytest.approx(1.01**12 - 1)


def test_tax_single_asset_by_hand():
    n = 24
    flat = np.zeros(n)
    price = flat.copy()
    price[0] = 1.0  # 1억이 2억이 된다
    r = run_d.simulate(1e8, price, flat, np.zeros((n, 1)), np.ones(n), np.array([1.0]))
    assert r["taxPaid"] == pytest.approx(0.22 * (1e8 - 2.5e6))
    assert r["final"] == pytest.approx(2e8 - 0.22 * (1e8 - 2.5e6))


def test_dividend_withholding_raises_basis():
    n = 12
    div = np.zeros(n)
    div[0] = 0.1
    r = run_d.simulate(1e8, np.zeros(n), div, np.zeros((n, 1)), np.ones(n), np.array([1.0]))
    assert r["final"] == pytest.approx(1e8 + 1e7 * 0.85)  # 재투자분은 원가라 양도차익이 없다


def test_fx_gain_is_taxed():
    n = 12
    fx = np.ones(n)
    fx[3] = 1.5
    r = run_d.simulate(1e8, np.zeros(n), np.zeros(n), np.zeros((n, 1)), fx, np.array([1.0]))
    assert r["taxPaid"] == pytest.approx(0.22 * (5e7 - 2.5e6))


def test_tax_sale_gain_is_included():
    x = run_d.tax_due(1e7, 0.5)
    assert x == pytest.approx(0.22 * (1e7 + 0.5 * x - 2.5e6))
    assert run_d.tax_due(2e6, 0.5) == 0


def test_overlay_payout_costs_tax():
    n = 24
    over = np.zeros((n, 1))
    over[0, 0] = 0.1
    a = run_d.simulate(1e8, np.zeros(n), np.zeros(n), over, np.ones(n), np.array([1.0]), payout=1.0)
    assert a["final"] == pytest.approx(1.1e8 - 0.15e7 - 0.22 * max(1e7 - 0.15e7 - 0.85e7 - 2.5e6, 0))


def test_identical_products_without_overlay_beat_nothing():
    """얹은 것이 없으면 세 조각으로 나눠도 S&P500과 같아야 한다."""
    g = np.random.default_rng(2)
    n = 240
    p, d, fx = g.normal(0.006, 0.04, n), np.full(n, 0.002), 1 + g.normal(0, 0.02, n)
    a = run_d.simulate(1e8, p, d, np.zeros((n, 3)), fx, run_d.MIX)
    b = run_d.simulate(1e8, p, d, np.zeros((n, 1)), fx, np.array([1.0]))
    assert a["final"] == pytest.approx(b["final"], rel=1e-9)


def test_leverage_one_is_the_index():
    s = pd.Series([0.01, -0.03])
    pd.testing.assert_series_equal(run_e.lever(s, s * 0, 1.0), s)


@pytest.mark.parametrize(("bad", "want"), [([], "ADOPT_CANDIDATE"), (["3"], "REJECT"), (["5", "1"], "REJECT"), (["1"], "INCONCLUSIVE"), (["7", "2"], "INCONCLUSIVE")])
def test_verdict_rule(bad, want):
    assert run_verdict.verdict({str(i): str(i) not in bad for i in range(1, 8)}) == want


def test_published_verdict_follows_from_published_results():
    v = json.loads((RES / "verdict.json").read_text())
    assert v["verdict"] == run_verdict.verdict(v["passed"])
    m = pd.read_csv(RES / "monthly_main.csv", index_col=0)
    r = en.stack(m.sp500, m.gold_excess, m.trend_excess_gross)
    np.testing.assert_allclose(r, m["stack"], atol=2e-7)
    assert v["values"]["1"]["advantagePp"] == pytest.approx(100 * (en.cagr(r) - en.cagr(m.sp500)), abs=0.01)
    d = pd.read_csv(RES / "d_after_tax_summary.csv")
    assert v["values"]["5"]["medianPp"] == pytest.approx(d[d.case.str.startswith("주 규약")].medianPp.min(), abs=0.001)
    f = pd.read_csv(RES / "c_composite_monthly.csv")
    assert (en.cagr(f.fund_adj) - en.cagr(f.cash) > 0) == v["passed"]["3"]


def test_joint_down_months_all_negative():
    d = pd.read_csv(RES / "e_joint_down_months.csv")
    assert (d.sp500 < 0).all() and (d.gold < 0).all() and (d.trend_excess_gross < 0).all()
