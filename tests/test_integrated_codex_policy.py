from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from research.integrated_decision_tool_v1 import codex_history_preflight as history
from research.integrated_decision_tool_v1.codex_investment_policy import (
    annual_irr, case_flows, target_weights, whole_share_plan,
)
from research.integrated_decision_tool_v1.codex_k4_size import current_comparison


def test_cost_and_fx_are_applied_before_realized_gain_tax():
    case = {"terminal_equity": 120, "cash_distributions": [5], "fx_path": [1.1]}
    flows = case_flows(case, 100, .01, .01, .15, .22)
    assert flows == pytest.approx([-101, 130.68 - .22 * (130.68 - 101) + 4.675])
    assert annual_irr(flows) == pytest.approx(flows[1] / 101 - 1)


def test_sizing_charges_whole_share_cost_and_preserves_hard_cash_budget():
    w = target_weights([{"ticker": "A", "driver": "A", "stress_price_loss": .4},
                        {"ticker": "B", "driver": "B", "stress_price_loss": .2}], .03)
    plan = whole_share_plan(1000, w, "ETF", {"A": 17, "B": 23, "ETF": 90},
                            {"A": .001, "B": .001, "ETF": .001})
    assert w == pytest.approx({"A": .0375, "B": .075})
    totals = sum(row["quantity"] * row["price"] for row in plan["orders"].values())
    assert totals + plan["buyCost"] + plan["cash"] == pytest.approx(1000)
    with pytest.raises(ValueError, match="shared earning"):
        target_weights([{"ticker": "A", "driver": "BANK", "stress_price_loss": .2},
                        {"ticker": "B", "driver": "BANK", "stress_price_loss": .25}], .03)


def test_preflight_distinguishes_valuation_only_and_skips_terminal_formation(monkeypatch):
    variant = "BENCHMARK_KOSPI200_PROXY"
    monkeypatch.setattr(history.runner, "VARIANTS", (variant,))
    monkeypatch.setattr(history.runner, "target_weights", lambda *_: {"A": 1.0})
    called = []

    def form(signal):
        called.append(signal)
        return pd.DataFrame([{"ticker": "A", "common": True, "marketCap": 1e12,
                              "ocf_me": .1, "ope_be": .2, "ret_12_1": .3}])

    p = SimpleNamespace(months=["2026-01-02", "2026-02-02"], chars=form,
                        has_bar=lambda name, day: day == "2026-01-05")
    windows = history.audit(p, ["2026-01-02", "2026-01-05", "2026-02-02", "2026-02-03"],
                            lambda *args: True, {})
    assert called == ["2026-01-02"]
    assert windows[0]["entry"] == "2026-01-05"
    assert windows[0]["variants"][variant]["exit"]["markOnlyNoTrade"] == ["A"]
    assert not windows[0]["mechanicallyEligible"]


def test_fast_split_scan_keeps_the_original_registry_and_tail_rules():
    krx = history.runner.BUILD.KP
    p = np.r_[np.full(10, 200.), np.full(40, 100.), np.full(5, 50.)]
    shares = np.r_[np.full(12, 1000), np.full(38, 2000), np.full(5, 4000)]
    sample = pd.DataFrame({"Close": p, "ListedShares": shares}, index=pd.bdate_range("2024-01-01", periods=len(p)))
    for length in (5, 21, len(p)):
        frame = sample.iloc[:length]
        pd.testing.assert_series_equal(history.split_candidates(frame, krx), krx.detect_splits(frame))


def test_k4_never_places_unfunded_whole_shares():
    rows = [{"ticker": t, "industry": sector, "marketCap": cap, "weight": weight,
             "legWeights": {"ocf_me": weight / 3, "ret_12_1": weight / 3, "ope_be": weight / 3}}
            for t, sector, cap, weight in (("A", "S1", 10, .5), ("B", "S1", 30, .3), ("C", "S2", 40, .2))]
    prices = {"A": 57, "B": 32, "C": 222}
    results = current_comparison(rows, prices, 100, .01)
    for plan in results.values():
        assert plan["cash"] >= -1e-6
        assert "C" not in plan["orders"]
        assert sum(prices[t] * n for t, n in plan["orders"].items()) + plan["cash"] + plan["buyCost"] == pytest.approx(100)
