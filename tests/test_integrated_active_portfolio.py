import pytest

from research.integrated_decision_tool_v1 import codex_active_portfolio as active
from research.integrated_decision_tool_v1.codex_history_preflight import assess_mark_retention
from research.integrated_decision_tool_v1.portfolio import Position, State, rebalance, settle_cash_action


def test_halt_remains_marked_and_buys_are_limited_to_funded_tradable_orders():
    state = State("KR", 250, {"HALT": Position(4, 85)})
    plan = rebalance(state, {"BUY": .65, "UNPRICED": .35}, {"HALT": 100, "BUY": 100}, "2026-12-09",
                     band=0, cash_reserve=0, tradable={"BUY"})
    assert state.positions["HALT"].qty == 4
    assert plan["state"].positions["HALT"].qty == 4
    assert plan["state"].positions["BUY"].qty == 2
    assert [o["ticker"] for o in plan["orders"]] == ["BUY"]
    assert {r["ticker"]: r["reason"] for r in plan["deferred"]} == {
        "HALT": "NOT_TRADABLE", "UNPRICED": "NOT_TRADABLE", "BUY": "INSUFFICIENT_CASH",
    }
    assert plan["state"].cash > 0
    with pytest.raises(KeyError, match="no price for held"):
        rebalance(state, {}, {}, "2026-12-09", band=0, tradable=set())
    with pytest.raises(ValueError, match="invalid price for held"):
        rebalance(state, {}, {"HALT": 0}, "2026-12-09", band=0, tradable=set())


def test_halted_position_cannot_be_removed_without_verified_terminal_cash():
    state = State("US", 20, {"DEAD": Position(2, 10)})
    with pytest.raises(ValueError, match="Unresolved terminal"):
        settle_cash_action(state, "DEAD", confirmed=False, cash_per_share=0)
    result = settle_cash_action(state, "DEAD", confirmed=True, cash_per_share=15)
    assert "DEAD" in state.positions and "DEAD" not in result.positions
    assert result.cash == pytest.approx(47.8)
    assert result.taxes_paid == pytest.approx(2.2)
    assert settle_cash_action(state, "DEAD", confirmed=True, cash_per_share=0).cash == 20


def test_rerating_and_regulatory_payout_are_separate_from_operating_growth():
    rules = {"normalCashAnchors": {"X": 10}, "currentPB": {"B": 1},
             "primaryPolicyRule": {"directPayoutHaircut": .25}}
    standard = {"normalCash": 10, "growth": .05, "exitMultiple": 14,
                "cash_distributions": [3] * 3, "terminal_equity": 14 * 10 * 1.05**3}
    revised = active.case_at(standard, {"entryValue": 105}, rules, "X", "noRerating")
    assert revised["terminal_equity"] == pytest.approx(105 * 1.05**3)
    bank = {"roe": .12, "exitPB": 1, "payout": .5, "cash_distributions": [6, 6.36, 6.7416],
            "terminal_equity": 100 * 1.06**3}
    lower = active.case_at(bank, {"entryValue": 100}, rules, "B", "payoutCut")
    assert lower["terminal_equity"] == pytest.approx(bank["terminal_equity"])
    assert lower["cash_distributions"] == pytest.approx([4.5, 4.77, 5.0562])


def test_strategy_share_prefers_smallest_size_to_underwriting_objective():
    def row(alpha, risk, mem):
        return {"cases": {"base": {"annualIRR": alpha}, "recession": {"undiscountedNet": risk}},
                "risk": {"riskBuckets": {"MEMORY": mem}}}
    ladder = {0: row(.07, -.3, .60), .2: row(.08, -.32, .51),
              .6: row(.071, -.29, .30), 1: row(.10, -.4, .10)}
    main = active.choose_share("KR", ladder, {"memoryRelativeLimit": .55, "recessionIncrementalLossLimit": .02})
    assert main == .6


def test_mark_coverage_abstains_on_unknown_terminal_value_or_missing_valuation():
    def row(signal, entry, *, missing=False, terminal=False):
        return {"signal": signal, "entry": entry, "exit": "2030-06-01",
                "variants": {"A": {"entry": {"missingMark": [], "markOnlyNoTrade": ["HALT"]},
                                    "exit": {"missingMark": ["X"] if missing else []},
                                    "unresolvedTerminal": ["DEAD"] if terminal else []}}}
    saved = {"mechanicalCommonIntervals": 0,
             "windows": [row("2030-01-01", "2030-01-02"), row("2030-02-01", "2030-02-02", terminal=True),
                         row("2030-03-01", "2030-03-02", missing=True)]}
    checked = assess_mark_retention(saved)
    assert checked["conditionalMarkCoverage"] == 1
    assert checked["codesWithRealSessionMarkGap"] == ["X"]
    assert checked["unresolvedTerminalCodes"] == ["DEAD"]
