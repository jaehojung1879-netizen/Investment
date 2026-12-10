"""Research portfolio state, dated trading costs and the rebalancing step (no orders are ever sent).

State per region: share quantities, average cost, cash, cumulative costs, taxes and dividends. Costs reuse the
repository's realistic retail schedule (pipeline.benchmark_alpha.REALISTIC_COSTS, dated Korean sell tax through
pipeline.portfolio_validation._dated_cost_policy) and the ETF sell-tax table of pipeline.weekly_decision (Korean
ETFs pay no securities transaction tax).

Taxes are research assumptions for a Korean-resident individual who is not a large shareholder: Korean listed
stocks and domestic-equity ETFs pay no capital-gains tax; US stocks and ETFs pay 22% on realised gains (the
annual KRW 2.5m deduction is ignored, which overstates tax); dividends are not modelled in a single-date step.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from math import isfinite
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from pipeline import benchmark_alpha, portfolio_validation, weekly_decision  # noqa: E402

ETFS = {"069500.KS", "114260.KS", "SPY", "QQQ", "SPMO", "VOO", "AVUV", "XLV", "SGOV"}  # ETF sell-tax exemption (KR); US ETFs listed for clarity
US_CAPITAL_GAINS_TAX = 0.22


def cost_rates(region: str, as_of: str, etf: bool) -> dict:
    pol = portfolio_validation._dated_cost_policy(dict(benchmark_alpha.REALISTIC_COSTS[region]), as_of)
    one_way = (pol["commissionBps"] + pol["spreadBps"] / 2) / 1e4
    sell_tax = (weekly_decision.ETF_SELL_TAX_BPS[region] if etf else pol["sellTaxBps"]) / 1e4
    return {"buy": one_way, "sell": one_way + sell_tax, "sellTax": sell_tax}


@dataclass
class Position:
    qty: int
    avg_cost: float


@dataclass
class State:
    region: str
    cash: float
    positions: dict[str, Position] = field(default_factory=dict)
    costs_paid: float = 0.0
    taxes_paid: float = 0.0
    dividends: float = 0.0

    def value(self, prices: dict) -> float:
        missing = [t for t, p in self.positions.items() if p.qty and t not in prices]
        if missing:  # a held name without a price is never valued at zero
            raise KeyError(f"no price for held {missing}")
        invalid = [t for t, p in self.positions.items() if p.qty and (not isfinite(prices[t]) or prices[t] <= 0)]
        if invalid:
            raise ValueError(f"invalid price for held {invalid}")
        return self.cash + sum(p.qty * prices[t] for t, p in self.positions.items())

    def weights(self, prices: dict) -> dict:
        v = self.value(prices)
        return {t: p.qty * prices[t] / v for t, p in self.positions.items() if p.qty}

    def to_json(self) -> dict:
        return {"region": self.region, "cash": round(self.cash, 4), "costsPaid": round(self.costs_paid, 4),
                "taxesPaid": round(self.taxes_paid, 4), "dividends": round(self.dividends, 4),
                "positions": {t: {"qty": p.qty, "avgCost": round(p.avg_cost, 6)} for t, p in sorted(self.positions.items())
                              if p.qty}}

    @classmethod
    def from_json(cls, d: dict) -> "State":
        return cls(region=d["region"], cash=float(d["cash"]), costs_paid=float(d.get("costsPaid", 0)),
                   taxes_paid=float(d.get("taxesPaid", 0)), dividends=float(d.get("dividends", 0)),
                   positions={t: Position(int(p["qty"]), float(p["avgCost"])) for t, p in d["positions"].items()})


def rebalance(state: State, targets: dict, prices: dict, as_of: str, *, band: float, reasons: dict | None = None,
              cash_reserve: float = 0.002, tradable: set[str] | None = None,
              etfs: set[str] | None = None) -> dict:
    """Move `state` toward target weights. Sells first, then buys within available cash.

    A trade smaller than `band` x portfolio value (or one share) is skipped: information is updated monthly,
    trades are not (no-trade band, a stated hypothesis). Names absent from `targets` are sold in full.
    Returns the order list and the new state; the input state is not modified.
    When tradable is supplied, marks are still required for holdings, while pending trades remain documented."""
    reasons = reasons or {}
    etfs = ETFS if etfs is None else etfs
    v = state.value(prices)
    new = State.from_json(state.to_json())
    orders, est_tax = [], 0.0
    tickers = sorted(set(targets) | {t for t, p in state.positions.items() if p.qty})
    want, deferred = {}, []
    for t in tickers:
        w = targets.get(t, 0.0)
        if tradable is not None and t not in tradable:
            have = state.positions.get(t, Position(0, 0.0)).qty
            mark = prices.get(t)
            desired = 0
            if w > 0:
                desired = round(w * v * (1 - cash_reserve) / mark) if mark and isfinite(mark) and mark > 0 else None
            if desired != have:
                deferred.append({"ticker": t, "currentQty": have, "targetQtyAtMark": desired,
                                 "targetWeight": w, "reason": "NOT_TRADABLE"})
            continue
        if w > 0:
            if t not in prices:
                raise KeyError(f"target {t} has no price")
            if not isfinite(prices[t]) or prices[t] <= 0:
                raise ValueError(f"invalid price for target {t}")
        want[t] = round(w * v * (1 - cash_reserve) / prices[t]) if w > 0 else 0  # nearest share; buys stop at cash
    # sells
    for t in want:
        have = new.positions.get(t, Position(0, 0.0)).qty
        dq = want[t] - have
        if dq >= 0:
            continue
        full_exit = want[t] == 0
        if not full_exit and abs(dq) * prices[t] < band * v:
            continue
        q = -dq
        r = cost_rates(state.region, as_of, t in etfs)
        gross = q * prices[t]
        cost = gross * r["sell"]
        gain = (prices[t] - new.positions[t].avg_cost) * q
        tax = US_CAPITAL_GAINS_TAX * max(gain, 0.0) if state.region == "US" else 0.0
        new.cash += gross - cost - tax
        new.costs_paid += cost
        new.taxes_paid += tax
        est_tax += tax
        new.positions[t].qty -= q
        orders.append({"ticker": t, "side": "SELL", "qty": q, "price": prices[t], "gross": round(gross, 2),
                       "cost": round(cost, 2), "realisedGain": round(gain, 2), "taxEstimate": round(tax, 2),
                       "reason": reasons.get(t, "exit" if full_exit else "reduce to target")})
    # buys, largest shortfall first
    buys = sorted(((t, want[t] - new.positions.get(t, Position(0, 0.0)).qty) for t in want),
                  key=lambda x: -x[1] * prices[x[0]])
    for t, dq in buys:
        if dq <= 0 or dq * prices[t] < band * v:
            continue
        r = cost_rates(state.region, as_of, t in etfs)
        q = min(dq, int(new.cash / (prices[t] * (1 + r["buy"]))))
        if tradable is not None and q < dq:
            deferred.append({"ticker": t, "remainingQty": dq - q, "targetWeight": targets[t],
                             "reason": "INSUFFICIENT_CASH"})
        if q <= 0:
            continue
        gross = q * prices[t]
        cost = gross * r["buy"]
        pos = new.positions.setdefault(t, Position(0, 0.0))
        pos.avg_cost = (pos.avg_cost * pos.qty + gross + cost) / (pos.qty + q)
        pos.qty += q
        new.cash -= gross + cost
        new.costs_paid += cost
        orders.append({"ticker": t, "side": "BUY", "qty": q, "price": prices[t], "gross": round(gross, 2),
                       "cost": round(cost, 2), "reason": reasons.get(t, "to target")})
    v_after = new.value(prices)
    realised = new.weights(prices)
    deviation = 0.5 * sum(abs(realised.get(t, 0) - targets.get(t, 0)) for t in set(realised) | set(targets))
    return {**({"deferred": deferred} if tradable is not None else {}),
            "orders": orders, "state": new, "valueBefore": round(v, 2), "valueAfter": round(v_after, 2),
            "tradingCost": round(sum(o["cost"] for o in orders), 2), "taxEstimate": round(est_tax, 2),
            "turnoverOneWay": round(sum(o["gross"] for o in orders) / (2 * v), 6) if v else 0.0,
            "cashAfterPct": round(100 * new.cash / v_after, 4), "targetDeviationOneWay": round(deviation, 6)}


def settle_cash_action(state: State, ticker: str, *, confirmed: bool, cash_per_share: float | None) -> State:
    """Remove a held security only against confirmed cash consideration; do not invent a terminal mark."""
    if not confirmed or cash_per_share is None or not isfinite(cash_per_share) or cash_per_share < 0:
        raise ValueError(f"Unresolved terminal consideration for {ticker}")
    updated = State.from_json(state.to_json())
    holding = updated.positions.get(ticker)
    if holding is None:
        return updated
    gross = cash_per_share * holding.qty
    gain = gross - holding.avg_cost * holding.qty
    tax = US_CAPITAL_GAINS_TAX * max(gain, 0) if state.region == "US" else 0
    updated.cash += gross - tax
    updated.taxes_paid += tax
    del updated.positions[ticker]
    return updated
