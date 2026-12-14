import pytest

from research.integrated_decision_tool_v1.codex_paired_review import refresh_reasons, spy_bridge
from research.integrated_decision_tool_v1.codex_stateful_replay import (
    Delivery, Event, Ledger, Quote, Session, SourceGap, advance, mark,
)
from research.integrated_decision_tool_v1.portfolio import Position, State


def test_halted_holding_mark_does_not_fund_orders_and_carries_the_intent():
    ledger = Ledger(State("KR", 100, {"HALT": Position(5, 100)}))
    q = {"HALT": Quote(100, False), "B": Quote(80, True)}
    new, plan = advance(ledger, Session("2026-01-05", q, targets={"B": 1}), total_return=False)
    assert new.account.positions["HALT"].qty == 5 and new.account.positions["B"].qty == 1
    assert {p["reason"] for p in new.pending_orders} == {"NOT_TRADABLE", "INSUFFICIENT_CASH"}
    assert plan["deferred"]
    with pytest.raises(SourceGap, match="MISSING_HELD_OR_DELIVERABLE_MARK"):
        advance(new, Session("2026-01-06", {"B": Quote(80, True)}), total_return=False)


def test_retirement_settles_cash_and_successor_only_on_separate_due_days():
    ledger = Ledger(State("KR", 10, {"OLD": Position(3, 100)}))
    merger = Event("merger", "OLD", "2026-01-01", "2026-01-06", "2026-01-08", "TERMINATE", 20,
                   (Delivery("NEW", 1.5, 80, "2026-01-09"),))
    price = {"NEW": Quote(80, True)}
    later, plan = advance(ledger, Session("2026-01-06", price, (merger,), {"OLD": .5, "NEW": .5}),
                          total_return=False)
    assert "OLD" in later.retired and "OLD" not in later.account.positions
    assert plan["retiredTargets"] == 1 and not plan["orders"]
    assert later.account.cash == 10 and mark(later, price) == 430
    paid, _ = advance(later, Session("2026-01-08", price), total_return=False)
    assert paid.account.cash == 110 and "NEW" not in paid.account.positions
    complete, _ = advance(paid, Session("2026-01-09", price), total_return=False)
    assert complete.account.positions["NEW"].qty == 4
    assert mark(complete, price) == 430
    assert ledger.account.positions["OLD"].qty == 3


def test_split_and_dividend_independently_use_raw_marks_and_pretrade_entitlement():
    start = Ledger(State("KR", 0, {"STOCK": Position(2, 100)}))
    a = Event("split", "STOCK", "2026-01-01", "2026-01-05", "2026-01-05", "SPLIT",
              0, (Delivery("STOCK", 2),))
    d = Event("dividend", "STOCK", "2026-01-06", "2026-01-08", "2026-01-12", "DIVIDEND", 10, dividend_tax=.154)
    raw = {"STOCK": Quote(50, True)}
    fresh, _ = advance(start, Session("2026-01-05", raw, (a,)), total_return=True)
    assert fresh.account.positions["STOCK"] == Position(4, 50)
    sold, _ = advance(fresh, Session("2026-01-08", raw, (d,), {}), total_return=True)
    assert not sold.account.positions and len(sold.receivables) == 1
    assert sold.receivables[0].cash == pytest.approx(33.84)
    paid, _ = advance(sold, Session("2026-01-12", {}), total_return=True)
    assert paid.account.cash == pytest.approx(sold.account.cash + 33.84)
    assert paid.account.dividends == 40
    assert paid.account.taxes_paid == pytest.approx(6.16)
    price_only, _ = advance(fresh, Session("2026-01-08", raw, (d,)), total_return=False)
    assert not price_only.receivables
    with pytest.raises(ValueError, match="raw as-traded"):
        advance(start, Session("2026-01-05", raw, (a,), price_basis="ADJUSTED"), total_return=True)


def test_uncertain_or_late_terminal_action_cannot_credit_a_price_or_cash():
    start = Ledger(State("KR", 7, {"A": Position(1, 100)}))
    unknown = Event("x", "A", "2026-01-01", "2026-01-05", "2026-01-05", "TERMINATE")
    with pytest.raises(SourceGap, match="TERMINAL_OR_SPLIT_CASH_UNRESOLVED"):
        advance(start, Session("2026-01-05", {}, (unknown,)), total_return=False)
    future = Event("y", "A", "2026-01-06", "2026-01-05", "2026-01-05", "TERMINATE", 50)
    with pytest.raises(ValueError, match="Non-causal"):
        advance(start, Session("2026-01-05", {}, (future,)), total_return=False)
    assert start.account.cash == 7 and "A" not in start.retired


def test_cached_research_invalidates_only_on_a_material_change():
    assert refresh_reasons("A", "A", due_falsifier=False, invalid_source=False, crossed_price_threshold=False) == []
    assert refresh_reasons("A", "B", due_falsifier=False, invalid_source=False, crossed_price_threshold=True) == [
        "PUBLIC_FACTS_CHANGED", "DECISION_PRICE_CROSSED",
    ]
    steps = spy_bridge()["orderedBridge"]
    assert steps[0]["netAnnualIRR"] == pytest.approx(.055108, abs=1e-6)
    assert steps[-1]["netAnnualIRR"] == pytest.approx(.084223, abs=1e-6)
