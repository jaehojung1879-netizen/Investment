"""KRW after-tax continuous ledger for the satellite books (LOCK 7).

Four overlapping 12-month tranches, each QQQ 80% + five 4% slots, re-formed one
tranche per quarter. Korean overseas-equity tax: 22% on the calendar year's net
realised KRW gain above 2.5m, paid at the end of May the following year by
selling QQQ; moving-average cost per ticker across the account. Dividends are
reinvested at 85% (15% US withholding). Trades cost 8bp; FX conversion 10bp.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

COST, FX_COST, TAX, ALLOWANCE = 0.0008, 0.0010, 0.22, 2_500_000.0
START_KRW = 100_000_000.0
CORE, SLOT = 0.80, 0.04


@dataclass
class Account:
    px: pd.DataFrame                    # TR index (85% dividends), USD
    fx: pd.Series                       # KRW per USD on sessions
    cash: float = 0.0                   # USD
    units: dict = field(default_factory=dict)      # (tranche, ticker) -> units
    avg_cost: dict = field(default_factory=dict)   # ticker -> KRW per unit
    realized: dict = field(default_factory=dict)   # year -> KRW
    traded_usd: float = 0.0
    tax_paid: float = 0.0
    fx_cost_krw: float = 0.0
    tax_rate: float = TAX

    def price(self, t, d):
        return float(self.px.at[d, t])

    def held(self, tranche, t):
        return self.units.get((tranche, t), 0.0)

    def buy(self, tranche, t, usd, d):
        if usd <= 0:
            return
        p = self.price(t, d)
        u = usd * (1 - COST) / p
        total = sum(v for (k, tt), v in self.units.items() if tt == t)
        krw = usd * self.fx.at[d]
        self.avg_cost[t] = (self.avg_cost.get(t, 0.0) * total + krw) / (total + u)
        self.units[(tranche, t)] = self.held(tranche, t) + u
        self.cash -= usd
        self.traded_usd += usd

    def sell(self, tranche, t, usd, d, all_=False):
        p = self.price(t, d)
        have = self.held(tranche, t)
        u = have if all_ else min(have, usd / p)
        if u <= 0:
            return 0.0
        gross = u * p
        proceeds = gross * (1 - COST)
        gain = proceeds * self.fx.at[d] - u * self.avg_cost[t]
        self.realized[d.year] = self.realized.get(d.year, 0.0) + gain
        self.units[(tranche, t)] = have - u
        if self.units[(tranche, t)] <= 1e-12:
            del self.units[(tranche, t)]
        self.cash += proceeds
        self.traded_usd += gross
        return proceeds

    def tranche_value(self, tranche, d):
        return sum(v * self.price(t, d) for (k, t), v in self.units.items() if k == tranche)

    def value_usd(self, d):
        return sum(v * self.price(t, d) for (k, t), v in self.units.items()) + self.cash

    def single_name_max(self, d, etfs=("QQQ", "SPY", "QQQP")):
        tot = self.value_usd(d)
        by = {}
        for (k, t), v in self.units.items():
            if t not in etfs:
                by[t] = by.get(t, 0.0) + v * self.price(t, d)
        return max(by.values()) / tot if by and tot > 0 else 0.0

    def pay_tax(self, year, d, tranches):
        g = self.realized.get(year, 0.0)
        due = max(0.0, g - ALLOWANCE) * self.tax_rate
        if due <= 0:
            return 0.0
        usd = due / self.fx.at[d] / (1 - FX_COST)
        self.fx_cost_krw += usd * self.fx.at[d] * FX_COST
        # sell QQQ pro rata to tranche QQQ value (QQQ is the only asset every tranche holds)
        vals = {k: self.held(k, "QQQ") * self.price("QQQ", d) for k in tranches}
        tot = sum(vals.values())
        for k, v in vals.items():
            self.sell(k, "QQQ", usd / (1 - COST) * v / tot, d)
        self.cash -= usd
        self.tax_paid += due
        return due


def simulate(px: pd.DataFrame, fx: pd.Series, sessions: pd.DatetimeIndex, start, end,
             cohorts: list[dict] | None, single: str | None = None, tax_rate: float = TAX) -> dict:
    """``cohorts``: [{tranche, exec, stocks, exits: [(exec_date, [tickers])]}]."""
    acc = Account(px=px, fx=fx, tax_rate=tax_rate)
    days = sessions[(sessions >= start) & (sessions <= end)]
    usd0 = START_KRW / fx.at[start] * (1 - FX_COST)
    acc.fx_cost_krw += START_KRW * FX_COST
    acc.cash = usd0
    tranches = [0] if single else [0, 1, 2, 3]
    if single:
        acc.buy(0, single, acc.cash, start)
    else:
        per = acc.cash / 4
        for k in tranches:
            acc.buy(k, "QQQ", per, start)
    events: dict = {}
    for c in cohorts or []:
        events.setdefault(c["exec"], []).append(("form", c))
        for ex_date, names in c.get("exits", []):
            events.setdefault(ex_date, []).append(("exit", c["tranche"], names, c.get("exit_to", "QQQ")))
    may_last = {}
    for d in days:
        if d.month == 5:
            may_last[d.year] = d
    path, maxname = [], 0.0
    paid_years = set()
    for d in days:
        for ev in sorted(events.get(d, []), key=lambda e: 0 if e[0] == "exit" else 1):
            if ev[0] == "form":
                c = ev[1]
                rebalance_tranche_cash(acc, c["tranche"], d, c["stocks"])
            else:
                _, k, names, to = ev
                for t in names:
                    proceeds = acc.sell(k, t, 0, d, all_=True)
                    if proceeds:
                        acc.buy(k, to, proceeds, d)
        if d.month == 5 and may_last.get(d.year) == d and (d.year - 1) not in paid_years:
            acc.pay_tax(d.year - 1, d, tranches if not single else [0]) if not single else \
                pay_tax_single(acc, d.year - 1, d, single)
            paid_years.add(d.year - 1)
        val = acc.value_usd(d) * fx.at[d]
        path.append((d, val))
        maxname = max(maxname, acc.single_name_max(d))
    # liquidation
    for (k, t) in list(acc.units):
        acc.sell(k, t, 0, end, all_=True)
    final_tax = max(0.0, acc.realized.get(end.year, 0.0) - ALLOWANCE) * acc.tax_rate
    acc.tax_paid += final_tax
    krw = acc.cash * fx.at[end] * (1 - FX_COST) - final_tax
    acc.fx_cost_krw += acc.cash * fx.at[end] * FX_COST
    series = pd.Series(dict(path))
    years = (end - start).days / 365.25
    dd = series / series.cummax() - 1
    avg_usd = (series / fx.reindex(series.index)).mean()
    return {"finalKrw": krw, "cagr": (krw / START_KRW) ** (1 / years) - 1, "mdd": float(dd.min()),
            "taxPaidKrw": acc.tax_paid, "fxCostKrw": acc.fx_cost_krw,
            "turnoverPerYear": acc.traded_usd / avg_usd / years,
            "maxSingleName": maxname, "afterTaxProfitKrw": krw - START_KRW,
            "path": series}


def pay_tax_single(acc: Account, year, d, ticker):
    g = acc.realized.get(year, 0.0)
    due = max(0.0, g - ALLOWANCE) * acc.tax_rate
    if due <= 0:
        return 0.0
    usd = due / acc.fx.at[d] / (1 - FX_COST)
    acc.sell(0, ticker, usd / (1 - COST), d)
    acc.cash -= usd
    acc.tax_paid += due
    return due


def rebalance_tranche_cash(acc: Account, k: int, d, stocks: list[str]):
    """Re-form tranche ``k``: value = its holdings; target QQQ 80% + 4% per stock."""
    before_cash = acc.cash
    for (kk, t) in list(acc.units):
        if kk == k and t != "QQQ" and t not in stocks:
            acc.sell(k, t, 0, d, all_=True)
    freed = acc.cash - before_cash
    v = acc.tranche_value(k, d) + freed
    target: dict = {}
    for t in stocks:                       # a name matched to two slots gets two slots
        target[t] = target.get(t, 0.0) + SLOT * v
    target["QQQ"] = v - SLOT * v * len(stocks)
    for t, tv in target.items():
        cur = acc.held(k, t) * acc.price(t, d)
        if cur > tv * 1.0001:
            acc.sell(k, t, cur - tv, d)
    budget = acc.cash - before_cash
    for t, tv in target.items():
        cur = acc.held(k, t) * acc.price(t, d)
        if tv > cur and budget > 0:
            amt = min(tv - cur, budget)
            acc.buy(k, t, amt, d)
            budget -= amt
    if budget > 1e-9:                      # never leave cash idle: residual goes to QQQ
        acc.buy(k, "QQQ", budget, d)
