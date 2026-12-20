"""Synthetic tests for research/qqq_satellite_evidence_v1 (SAT-01).

No market data is read except the committed decision files, whose hashes were
fixed before any outcome existed.
"""
from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd
import pytest

from pipeline import price_adjustment as PA
from research.qqq_satellite_evidence_v1 import data as D
from research.qqq_satellite_evidence_v1 import decide as DC
from research.qqq_satellite_evidence_v1 import ledger as L
from research.qqq_satellite_evidence_v1 import merge_check as MC
from research.qqq_satellite_evidence_v1 import outcomes as O
from research.qqq_satellite_evidence_v1 import run as RUN

RES = RUN.RES


# --------------------------------------------------------------------------- prices
def _vendor_frame():
    """Split-adjusted, dividend-unadjusted closes with a 2:1 split and two distributions."""
    idx = pd.bdate_range("2020-01-01", periods=12)
    as_traded = np.array([100, 101, 102, 103, 52, 52.5, 53, 53.5, 54, 54.5, 55, 55.5], float)
    split = np.ones(12)
    split[4] = 2.0
    after = PA.future_split_factor(split)
    dividends = np.zeros(12)
    dividends[2], dividends[8] = 1.0, 0.5            # as traded
    frame = pd.DataFrame({"Close": as_traded / after, "Dividends": dividends / after,
                          "Stock Splits": np.where(split != 1.0, split, 0.0)}, index=idx)
    return frame, as_traded


def test_raw_close_inverts_the_sealed_forward_total_return_index():
    frame, as_traded = _vendor_frame()
    tr, events = PA.to_total_return(frame)
    raw, fac = D.raw_close(tr["Close"], D.event_frame(tr.index, events))
    assert np.allclose(raw.to_numpy(), as_traded)
    assert fac[2] == pytest.approx(1 / (1 - 1.0 / 101))          # previous as-traded close
    assert fac[8] == pytest.approx(1 / (1 - 0.5 / 53.5))


def test_total_return_panel_uses_the_stored_index_and_repairs_only_a_missing_distribution():
    idx = pd.bdate_range("2020-09-16", periods=6)          # 2020-09-21 is the 4th session
    closes = dict(zip(idx.strftime("%Y-%m-%d"), [270.0, 271.0, 272.0, 268.0, 269.0, 270.0]))
    panel = D.total_return_panel({"closes": {"QQQ": closes}, "events": {"QQQ": []}})
    r = panel["QQQ"].pct_change()
    f = 1 / (1 - 0.38824 / 272.0)
    assert r.iloc[3] == pytest.approx(268.0 / 272.0 * f - 1)
    assert r.iloc[1] == pytest.approx(271.0 / 270.0 - 1)       # untouched elsewhere
    # vendor already carries it: never applied twice
    ev = [{"date": "2020-09-21", "dividend": 0.38824}]
    carried = 268.0 * f
    closes2 = dict(closes)
    closes2[idx[3].strftime("%Y-%m-%d")] = carried
    closes2.update({d.strftime("%Y-%m-%d"): v * f for d, v in zip(idx[4:], [269.0, 270.0])})
    panel2 = D.total_return_panel({"closes": {"QQQ": closes2}, "events": {"QQQ": ev}})
    assert panel2["QQQ"].iloc[-1] == pytest.approx(closes2[idx[-1].strftime("%Y-%m-%d")])


def test_withholding_reinvests_85_percent_of_each_distribution():
    frame, _ = _vendor_frame()
    tr, events = PA.to_total_return(frame)
    bars = dict(zip(tr.index.strftime("%Y-%m-%d"), tr["Close"]))
    full = D.total_return_panel({"closes": {"X": bars}, "events": {"X": events}}, repairs=False)["X"]
    net = D.total_return_panel({"closes": {"X": bars}, "events": {"X": events}}, withholding=0.15,
                               repairs=False)["X"]
    assert full.iloc[-1] == pytest.approx(tr["Close"].iloc[-1])
    d_full = full.iloc[2] / full.iloc[1]
    d_net = net.iloc[2] / net.iloc[1]
    assert d_full == pytest.approx(102 / 101 / (1 - 1 / 101))
    assert d_net == pytest.approx(102 / 101 / (1 - 0.85 / 101))


# --------------------------------------------------------------------------- statistics
def test_breakeven_hit_rate():
    b = O.breakeven(pd.Series([0.2, 0.2, -0.1, -0.3]))
    assert b["breakevenHitRate"] == pytest.approx(0.2 / (0.2 + 0.2))
    assert b["baseRateLoser"] == pytest.approx(0.5)


def test_benjamini_yekutieli():
    q = O.by_adjust([0.001, 0.5])
    assert q[0] == pytest.approx(0.001 * 2 * 1.5 / 1)
    assert q[1] == pytest.approx(0.5 * 2 * 1.5 / 2)
    assert O.by_adjust([0.9, 0.95]) == [1.0, 1.0]


def _entry_frame(k_changed: int, best: bool) -> pd.DataFrame:
    rows = []
    for o in ("2015-03-31", "2015-06-30", "2015-09-30"):
        stock = [0.30, 0.10, 0.00, -0.10, -0.30]
        for i, s in enumerate(stock):
            ch = (i >= 5 - k_changed) if best else (i < k_changed)
            r = {"origin_date": o, "task": "entry", "R_12": s, "R_Q12": 0.05, "changed": ch}
            r["rel"] = O.entry_rel(pd.Series(r)) if ch else 0.0
            rows.append(r)
    return pd.DataFrame(rows)


def test_null_p_is_plus_one_corrected_and_bounded():
    p_all, _, _ = O.null_p(_entry_frame(5, True), "t-all")
    assert p_all == 1.0                                     # every draw equals the actual
    p_best, mean, _ = O.null_p(_entry_frame(1, True), "t-best")
    assert 1 / (1 + O.NULL_DRAWS) <= p_best < 0.35          # vetoing the worst name beats most draws
    p_worst, _, _ = O.null_p(_entry_frame(1, False), "t-worst")
    assert p_worst > 0.9


# --------------------------------------------------------------------------- decision rule
def test_red_flags_and_missing_inputs():
    frame = pd.DataFrame({"stale": [False] * 20,
                          "shareCountChange": np.linspace(-0.05, 0.10, 20),
                          "assetGrowth": np.linspace(0, 0.4, 20), "accrualsToAssets": np.linspace(-0.1, 0.1, 20),
                          "psExpansion": np.linspace(-0.2, 1.0, 20), "debtToEquity": np.linspace(0, 3, 20),
                          "grossProfitToAssets": np.linspace(0.05, 0.6, 20)})
    th = DC.Thresholds(frame)
    row = {"stale": False, "shareCountChange": 0.10, "assetGrowth": 0.4, "accrualsToAssets": 0.1,
           "revenueGrowth": 0.05, "inventoryGrowth": 0.30, "receivablesGrowth": 0.05,
           "grossProfitToAssets": 0.5, "psExpansion": 0.9, "goodwillGrowth": 0.3, "goodwillToAssetsChange": 0.06}
    f, miss = th.flags(row)
    assert f == {"F1": 1, "F2": 1, "F3": 1, "F4": 1, "F5": 0, "F6": 0, "F7": 1, "F8": 1}
    assert miss == []
    f2, miss2 = th.flags({"stale": False, "assetGrowth": 0.4})
    assert f2["F4"] == 0 and "inventoryGrowth" in miss2           # missing is never a flag
    f3, miss3 = th.flags({"stale": True})
    assert sum(f3.values()) == 0 and miss3 == ["STALE_OR_NO_FILING"]


# --------------------------------------------------------------------------- ledger
def _account(days=5):
    idx = pd.bdate_range("2020-01-02", periods=days)
    px = pd.DataFrame({"QQQ": 100.0, "A": 50.0, "B": 20.0}, index=idx)
    fx = pd.Series(1000.0, index=idx)
    return L.Account(px=px, fx=fx), idx


def test_duplicate_slots_get_two_slots_and_no_cash_is_left_idle():
    acc, idx = _account()
    acc.cash = 1000.0
    acc.buy(0, "QQQ", 1000.0, idx[0])
    L.rebalance_tranche_cash(acc, 0, idx[1], ["A", "A", "B"])
    v = acc.tranche_value(0, idx[1])
    assert acc.cash == pytest.approx(0.0, abs=1e-9)
    assert acc.held(0, "A") * 50 / v == pytest.approx(0.08, abs=2e-4)     # costs fall on the last buy
    assert acc.held(0, "B") * 20 / v == pytest.approx(0.04, abs=2e-4)


def test_capital_gains_tax_above_allowance_paid_by_selling_qqq():
    acc, idx = _account()
    acc.cash = 1_000_000.0
    acc.buy(0, "QQQ", 1_000_000.0, idx[0])
    acc.realized[2019] = 10_000_000.0
    due = acc.pay_tax(2019, idx[1], [0])
    assert due == pytest.approx((10_000_000 - L.ALLOWANCE) * L.TAX)
    assert acc.tax_paid == pytest.approx(due)
    acc2, _ = _account()
    acc2.realized[2019] = 2_000_000.0
    assert acc2.pay_tax(2019, idx[1], [0]) == 0.0


def test_simulate_single_ticker_has_no_tax_without_gains():
    idx = pd.bdate_range("2020-01-02", periods=300)
    px = pd.DataFrame({"QQQ": 100.0}, index=idx)
    fx = pd.Series(1000.0, index=idx)
    r = L.simulate(px, fx, idx, idx[0], idx[-1], None, single="QQQ")
    assert r["taxPaidKrw"] == 0.0
    assert r["finalKrw"] == pytest.approx(L.START_KRW * (1 - L.FX_COST) ** 2 * (1 - L.COST) ** 2, rel=1e-9)


# --------------------------------------------------------------------------- Codex join
def test_merge_check_detects_duplicates_lookahead_bad_ids_and_outcome_columns():
    f = pd.DataFrame({"decision_date": ["2020-03-31", "2020-03-31", "2020-06-30"],
                      "issuer_id": ["0000320193", "0000320193", "320193"],
                      "security_id": ["AAPL", "AAPL", "AAPL"],
                      "universe_version": ["u", "u", "u"],
                      "evidence_cutoff": ["2020-03-31 close", "2020-03-31 close", "2020-07-30 close"],
                      "R_12": [0.1, 0.1, 0.2]})
    c = MC.check(f, "x", extra_keys=[])
    assert c["duplicateRows"] == 2 and c["pitViolations"] == 1
    assert c["malformedIssuerId"] == 1 and c["outcomeColumns"] == ["R_12"]
    assert MC.cik("320193") == "0000320193" and MC.cik("NO_CIK") == MC.UNRESOLVED


def test_ticker_only_collision_is_not_a_match():
    ours = pd.DataFrame({"decision_date": ["2020-03-31"], "issuer_id": ["0000000001"],
                         "security_id": ["FB"], "universe_version": ["u"]})
    theirs = ours.assign(issuer_id="0000000002")
    m = MC.match(ours, theirs)
    assert m["matchedKeys"] == 0 and m["tickerOnlyCollisions"] == 1


def test_committed_decision_files_are_the_pre_outcome_files():
    for name, digest in RUN.FIXED.items():
        assert hashlib.sha256((RES / name).read_bytes()).hexdigest() == digest, name


def test_committed_decisions_csv_is_rebuilt_exactly_and_passes_the_check():
    built = MC.build_decisions()
    committed = pd.read_csv(RES / "decisions.csv", dtype=str).fillna("")
    pd.testing.assert_frame_equal(built.reset_index(drop=True), committed, check_dtype=False)
    c = MC.check(built, "decisions.csv")
    assert c["duplicateRows"] == 0 and c["pitViolations"] == 0 and c["outcomeColumns"] == []
    assert set(built.arm) == {"X0", "X1", "X3m", "MECH", "X2s", "X3s"}
    assert built.issuer_id.str.fullmatch(r"\d{10}|NO_CIK").all()


def test_synthetic_codex_example_finds_every_planted_defect():
    ours = MC.build_decisions()
    theirs, planted = MC.synthetic_codex(pd.read_csv(RES / "candidates.csv", dtype=str), ours)
    r = MC.report(ours, theirs, "synthetic")
    assert r["theirs"]["duplicateRows"] == planted["duplicateRows"]
    assert r["theirs"]["pitViolations"] == planted["pitViolations"]
    assert r["join"]["tickerOnlyCollisions"] == planted["tickerOnlyCollisions"]


# --------------------------------------------------------------------------- contamination
def test_contamination_summary_counts():
    js = pd.DataFrame({"task": ["entry"] * 4 + ["hold"],
                       "action": ["VETO", "KEEP", "KEEP", "VETO", "EXIT_TO_QQQ"],
                       "stockEdgeVsQQQ": [-0.2, 0.1, -0.1, 0.3, -0.1],
                       "recalled": ["DOWN", "UP", "UP", "UNSURE", "DOWN"],
                       "flags": [2, 0, 3, 1, 2], "identified": ["HIGH"] * 5,
                       "bundle_kind": ["case", "case", "control", "control", "case"], "abstain": [0] * 5})
    s = dict(zip(*RUN.contamination_summary(js)[["metric", "value"]].T.values))
    assert s["entryVetoHit"] == 1 and s["entryKeepCorrect"] == 1
    assert s["actionEqualsRecallImplied"] == pytest.approx(1.0)        # n = 3 known recalls
    assert s["recalledDirectionCorrect"] == pytest.approx(2 / 3)
    assert s["actionEqualsX1Rule"] == pytest.approx(0.5)
    assert s["holdExitHit"] == 1
