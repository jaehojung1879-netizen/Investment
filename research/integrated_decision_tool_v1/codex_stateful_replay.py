"""Event-dated Korean research ledger. The preflight has no real-performance entry point."""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Mapping

from . import portfolio
from .codex_replay_math import _weights


class SourceGap(ValueError):
    def __init__(self, reason, day, securities):
        self.reason, self.day, self.securities = reason, day, tuple(sorted(securities))
        super().__init__(f"{reason} on {day}: {', '.join(self.securities)}")


@dataclass(frozen=True)
class Quote:
    mark: float
    can_trade: bool


@dataclass(frozen=True)
class Delivery:
    security: str
    ratio: float
    cash_in_lieu_per_fractional_share: float | None = None
    payable: str | None = None


@dataclass(frozen=True)
class Event:
    id: str
    security: str
    visible: str
    effective: str
    payable: str
    kind: str
    cash_per_share: float | None = None
    deliveries: tuple[Delivery, ...] = ()
    dividend_tax: float = 0.0


@dataclass(frozen=True)
class Receivable:
    payable: str
    cash: float
    shares: tuple[tuple[str, int, float], ...] = ()
    dividend_gross: float = 0.0
    withholding: float = 0.0


@dataclass
class Ledger:
    account: portfolio.State
    retired: set[str] = field(default_factory=set)
    applied_events: set[str] = field(default_factory=set)
    receivables: list[Receivable] = field(default_factory=list)
    targets: Mapping[str, float] | None = None
    last_day: str = ""
    pending_orders: tuple[dict, ...] = ()


@dataclass(frozen=True)
class Session:
    date: str
    quotes: Mapping[str, Quote]
    events: tuple[Event, ...] = ()
    targets: Mapping[str, float] | None = None
    is_session: bool = True
    price_basis: str = "AS_TRADED_RAW"


def _finite_nonnegative(value):
    return value is not None and isfinite(value) and value >= 0


def _deliver(account, security, quantity, allocated_basis):
    if quantity:
        old = account.positions.setdefault(security, portfolio.Position(0, 0))
        old.avg_cost = (old.avg_cost * old.qty + allocated_basis) / (old.qty + quantity)
        old.qty += quantity


def _apply_event(ledger, event, day, total_return):
    t = event.security
    old = ledger.account.positions.get(t)
    qty = old.qty if old else 0
    if event.id in ledger.applied_events or event.visible > day or event.effective != day or event.payable < day:
        raise ValueError(f"Non-causal, duplicate, or misdated event {event.id}")
    if event.kind == "DIVIDEND":
        # Entitlement is based on the position immediately before ex-date trading.
        if qty and total_return:
            if not _finite_nonnegative(event.cash_per_share) or not 0 <= event.dividend_tax < 1:
                raise SourceGap("DIVIDEND_TERMS", day, [t])
            gross = qty * event.cash_per_share
            withholding = gross * event.dividend_tax
            ledger.receivables.append(Receivable(event.payable, gross - withholding,
                                                 dividend_gross=gross, withholding=withholding))
    elif event.kind in {"TERMINATE", "SPLIT"}:
        if t in ledger.retired:
            raise ValueError(f"Action after retirement: {t} on {day}")
        if event.kind == "SPLIT" and (len(event.deliveries) != 1 or event.deliveries[0].security != t
                                       or event.payable != day):
            raise ValueError("Split must transform the same security before session trading")
        if event.kind == "TERMINATE":
            ledger.retired.add(t)
        if qty:
            if not _finite_nonnegative(event.cash_per_share):
                raise SourceGap("TERMINAL_OR_SPLIT_CASH_UNRESOLVED", day, [t])
            cash = qty * event.cash_per_share
            for line in event.deliveries:
                if line.security in ledger.retired or not _finite_nonnegative(line.ratio) or line.ratio == 0:
                    raise SourceGap("SUCCESSOR_TERMS", day, [t, line.security])
                units = qty * line.ratio
                whole = int(units + 1e-10)
                fraction = max(0.0, units - whole)
                if fraction > 1e-9:
                    if not _finite_nonnegative(line.cash_in_lieu_per_fractional_share):
                        raise SourceGap("CASH_IN_LIEU_UNRESOLVED", day, [t, line.security])
                    cash += fraction * line.cash_in_lieu_per_fractional_share
                if whole:
                    due = line.payable or event.payable
                    if due < day or (event.kind == "SPLIT" and due != day):
                        raise ValueError(f"Invalid share delivery date: {event.id}")
                    # This adapter is for the KR small-shareholder assumption. A split retains
                    # proportional book basis; taxes on successor share transactions are outside it.
                    basis = old.avg_cost * qty * whole / units if event.kind == "SPLIT" else 0
                    ledger.receivables.append(Receivable(due, 0, ((line.security, whole, basis),)))
            del ledger.account.positions[t]
            if cash:
                ledger.receivables.append(Receivable(event.payable, cash))
    else:
        raise ValueError(f"Unknown event kind: {event.kind}")
    ledger.applied_events.add(event.id)


def advance(prior: Ledger, session: Session, *, total_return: bool) -> tuple[Ledger, dict]:
    """Carry positions, apply known events, settle entitlements, then trade at the session close.

    Quotes are raw as-traded marks. An official closed-position mark may value but never trade.
    A ready-to-pay cash claim is not buying power before its payment date. The input ledger is untouched on failure.
    """
    day = session.date
    if session.price_basis != "AS_TRADED_RAW" or prior.account.region != "KR":
        raise ValueError("Requires raw as-traded Korean quotes and the KR small-shareholder ledger")
    if day <= prior.last_day:
        raise ValueError("Ledger must advance in strictly increasing date order")
    ledger = Ledger(portfolio.State.from_json(prior.account.to_json()), set(prior.retired),
                    set(prior.applied_events), list(prior.receivables), prior.targets, day, prior.pending_orders)
    # Dividend entitlement follows pre-ex-date ownership even when a capital event follows on the same date.
    # An event whose security did not yet exist cannot establish a claim in its own right.
    for event in sorted(session.events, key=lambda e: (e.kind != "DIVIDEND", e.id)):
        _apply_event(ledger, event, day, total_return)
    outstanding = []
    for claim in ledger.receivables:
        if claim.payable <= day:
            ledger.account.cash += claim.cash
            ledger.account.dividends += claim.dividend_gross
            ledger.account.taxes_paid += claim.withholding
            for security, quantity, basis in claim.shares:
                if security in ledger.retired:
                    raise SourceGap("SUCCESSOR_RETIRED_BEFORE_DELIVERY", day, [security])
                _deliver(ledger.account, security, quantity, basis)
        else:
            outstanding.append(claim)
    ledger.receivables = outstanding
    if not session.is_session:
        if session.targets is not None or session.quotes:
            raise ValueError("An event-only day cannot trade or value a book")
        return ledger, {"orders": [], "deferred": [], "retiredTargets": 0, "revalued": False}
    prices = {t: q.mark for t, q in session.quotes.items() if isfinite(q.mark) and q.mark > 0}
    held = {t for t, p in ledger.account.positions.items() if p.qty}
    pending_shares = {t for c in outstanding for t, q, _ in c.shares if q}
    if missing := (held | pending_shares) - prices.keys():
        raise SourceGap("MISSING_HELD_OR_DELIVERABLE_MARK", day, missing)
    if session.targets is not None:
        _weights(session.targets)
        ledger.targets = session.targets
    target = ledger.targets if session.targets is not None else None
    retired_targets = 0
    if target is not None:
        retired_targets = len(ledger.retired & target.keys())
        eligible = {t: w for t, w in target.items() if t not in ledger.retired}
        if ledger.account.value(prices) > 0:
            plan = portfolio.rebalance(ledger.account, eligible, prices, day, band=0, cash_reserve=0,
                                       tradable={t for t, q in session.quotes.items() if q.can_trade and t in prices})
            ledger.account = plan.pop("state")
            ledger.account.positions = {ticker: pos for ticker, pos in ledger.account.positions.items() if pos.qty}
        else:
            plan = {"orders": [], "deferred": [], "targetDeviationOneWay": None}
        ledger.pending_orders = tuple(plan["deferred"])
    else:
        plan = {"orders": [], "deferred": []}
    if ledger.account.cash < -1e-7 or ledger.retired & ledger.account.positions.keys():
        raise ValueError("Ledger violates cash availability or retired-security exclusion")
    plan["retiredTargets"] = retired_targets
    plan["revalued"] = True
    return ledger, plan


def mark(ledger: Ledger, quotes: Mapping[str, Quote]) -> float:
    """Certified raw-price interface for a future separately authorized outcomes path."""
    prices = {t: q.mark for t, q in quotes.items()}
    return ledger.account.value(prices) + sum(claim.cash + sum(q * prices[t] for t, q, _ in claim.shares)
                                             for claim in ledger.receivables)
