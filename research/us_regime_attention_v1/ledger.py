"""Monthly execution ledger for a Korean resident holding SPY and QQQ.

Clock: execution on the first trading day close of each month (the decision was
taken at the previous month-end close). Holdings are tracked in total-return
units; dividends are reinvested inside the total-return series, and the US
withholding tax on them is removed from the holding when the period's dividend
is credited. Capital gains are taxed in KRW on a moving-average basis.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

ASSETS = ("QQQ", "SPY")


@dataclass
class Costs:
    trade: float = 0.0008      # one-way, on traded USD value
    fx: float = 0.0010         # one-way KRW<->USD
    div_wht: float = 0.15
    cgt: float = 0.22
    deduction: float = 2_500_000.0
    tax_in_account: bool = True  # False: tax summed and deducted at the end
    pay_month: int = 5


NO_COST = Costs(trade=0.0, fx=0.0, div_wht=0.0, cgt=0.0)


@dataclass
class Clock:
    dates: pd.DatetimeIndex     # execution dates, last one is the liquidation date
    tr: pd.DataFrame            # total-return level on execution dates (QQQ, SPY)
    divy: pd.DataFrame          # dividend yield credited in the period ending at row
    fx: pd.Series               # KRW per USD on execution dates


def build_clock(etf, spy_nav, first="2011-02", last="2026-09"):
    tr_d = etf["totalReturnClose"][list(ASSETS)].dropna()
    firsts = tr_d.groupby(tr_d.index.to_period("M")).head(1)
    firsts = firsts[(firsts.index.to_period("M") >= pd.Period(first, "M"))
                    & (firsts.index.to_period("M") <= pd.Period(last, "M"))]
    dates = firsts.index
    fx = etf["usdKrw"].reindex(dates)
    # QQQ: recorded cash distributions / previous raw close
    raw = etf["rawClose"]["QQQ"]
    div = etf["dividend"]["QQQ"].fillna(0)
    prev = raw.shift(1)
    qy = (div / prev).where(div > 0, 0.0)
    # SPY: total-return change minus official NAV price change, only in periods
    # that contain a quarterly ex-date (periods starting in Mar/Jun/Sep/Dec)
    nav = spy_nav.reindex(tr_d.index, method="ffill")
    rows = []
    for a, b in zip(dates[:-1], dates[1:]):
        q = qy[(qy.index > a) & (qy.index <= b)].sum()
        s = 0.0
        if a.month in (3, 6, 9, 12):
            s = max(tr_d["SPY"][b] / tr_d["SPY"][a] - nav[b] / nav[a], 0.0)
        rows.append((b, q, s))
    divy = pd.DataFrame(rows, columns=["date", "QQQ", "SPY"]).set_index("date")
    return Clock(dates=dates, tr=firsts.loc[dates, list(ASSETS)], divy=divy, fx=fx)


@dataclass
class State:
    units: dict = field(default_factory=lambda: {a: 0.0 for a in ASSETS})
    basis: dict = field(default_factory=lambda: {a: 0.0 for a in ASSETS})  # KRW
    realised: dict = field(default_factory=dict)  # year -> KRW
    tax_due: dict = field(default_factory=dict)   # year -> KRW
    tax_paid: float = 0.0
    tax_deferred: float = 0.0
    trade_cost: float = 0.0
    fx_cost: float = 0.0
    sells_usd: float = 0.0
    buys_usd: float = 0.0


def _value(st, px):
    return {a: st.units[a] * px[a] for a in ASSETS}


def _sell(st, a, usd, px, fx, year, c):
    if usd <= 0:
        return 0.0
    u = usd / px[a]
    frac = min(u / st.units[a], 1.0) if st.units[a] > 0 else 0.0
    cost_basis = st.basis[a] * frac
    proceeds_krw = usd * fx
    st.realised[year] = st.realised.get(year, 0.0) + proceeds_krw - cost_basis
    st.basis[a] -= cost_basis
    st.units[a] -= u
    st.sells_usd += usd
    fee = usd * c.trade
    st.trade_cost += fee
    return usd - fee


def _buy(st, a, usd, px, fx, c):
    if usd <= 0:
        return
    fee = usd * c.trade
    st.trade_cost += fee
    net = usd - fee
    st.units[a] += net / px[a]
    st.basis[a] += net * fx
    st.buys_usd += usd


def _tax_for(st, year, c):
    g = st.realised.get(year, 0.0)
    return max(g - c.deduction, 0.0) * c.cgt


def run(clock, weights, contrib_krw, initial_krw, mode, c=Costs()):
    """weights: Series of QQQ target share indexed by execution date (len = dates-1).
    mode: 'NM' (only new money follows the target) or 'RB' (rebalance all to target).
    Returns (summary dict, per-period DataFrame)."""
    st = State()
    dates = clock.dates
    log = []
    cash_usd = 0.0
    flows = []  # (date, KRW) investor perspective: contributions negative
    for i, d in enumerate(dates):
        px = clock.tr.loc[d]
        fx = clock.fx.loc[d]
        year = d.year
        # 1. credit dividends of the period that ended today (withholding removed)
        if i > 0:
            for a in ASSETS:
                y = clock.divy.loc[d, a]
                if y > 0 and st.units[a] > 0:
                    v = st.units[a] * px[a]
                    gross_div = v * y / (1 + y)
                    wht = gross_div * c.div_wht
                    st.units[a] -= wht / px[a]
                    st.basis[a] += (gross_div - wht) * fx  # net dividend reinvested
        pre_val = sum(_value(st, px).values()) + cash_usd
        last = i == len(dates) - 1
        # 2. tax for the previous year, paid on the first execution in the pay month
        if i > 0 and d.month == c.pay_month and (year - 1) not in st.tax_due:
            due = _tax_for(st, year - 1, c)
            st.tax_due[year - 1] = due
            if due > 0:
                if c.tax_in_account:
                    need_usd = due / (fx * (1 - c.fx))
                    st.fx_cost += need_usd * fx * c.fx
                    vals = _value(st, px)
                    tot = sum(vals.values())
                    for a in ASSETS:
                        share = vals[a] / tot if tot > 0 else 0.5
                        gross = need_usd * share / (1 - c.trade)
                        _sell(st, a, gross, px, fx, year, c)
                    st.tax_paid += due
                else:
                    st.tax_deferred += due
        if last:
            vals = _value(st, px)
            usd = 0.0
            for a in ASSETS:
                usd += _sell(st, a, vals[a], px, fx, year, c)
            usd += cash_usd
            krw = usd * fx * (1 - c.fx)
            st.fx_cost += usd * fx * c.fx
            final_tax = _tax_for(st, year, c)
            st.tax_due[year] = final_tax
            if c.tax_in_account:
                st.tax_paid += final_tax
                krw -= final_tax
            else:
                st.tax_deferred += final_tax
                krw -= st.tax_deferred
            flows.append((d, krw))
            log.append(dict(date=d, pre_val_usd=pre_val, post_val_usd=0.0, fx=fx, w=np.nan,
                            contrib_krw=0.0, final_krw=krw))
            break
        # 3. new money
        add_krw = initial_krw if i == 0 else 0.0
        add_krw += contrib_krw
        add_usd = add_krw / (fx * (1 + c.fx))
        st.fx_cost += add_krw - add_usd * fx
        if add_krw > 0:
            flows.append((d, -add_krw))
        w = float(weights.loc[d])
        if mode == "NM":
            _buy(st, "QQQ", add_usd * w, px, fx, c)
            _buy(st, "SPY", add_usd * (1 - w), px, fx, c)
        else:
            vals = _value(st, px)
            tot = sum(vals.values()) + add_usd
            tgt = {"QQQ": tot * w, "SPY": tot * (1 - w)}
            cash = add_usd
            for a in ASSETS:  # sells first
                if vals[a] > tgt[a] + 1e-9:
                    cash += _sell(st, a, vals[a] - tgt[a], px, fx, year, c)
            gaps = {a: max(tgt[a] - vals[a], 0.0) for a in ASSETS}
            gsum = sum(gaps.values())
            for a in ASSETS:
                if gsum > 0:
                    _buy(st, a, cash * gaps[a] / gsum, px, fx, c)
        post = sum(_value(st, px).values())
        log.append(dict(date=d, pre_val_usd=pre_val, post_val_usd=post, fx=fx, w=w,
                        contrib_krw=add_krw, final_krw=np.nan))
    df = pd.DataFrame(log).set_index("date")
    return summarise(df, flows, st, initial_krw, contrib_krw), df


def xirr(flows):
    t0 = flows[0][0]
    ts = np.array([(d - t0).days / 365.25 for d, _ in flows])
    cf = np.array([v for _, v in flows])
    lo, hi = -0.99, 1.0
    f = lambda r: np.sum(cf / (1 + r) ** ts)  # noqa: E731
    for _ in range(200):
        mid = (lo + hi) / 2
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def summarise(df, flows, st, initial, contrib):
    pre = df["pre_val_usd"] * df["fx"]
    post = df["post_val_usd"] * df["fx"]
    r = (pre.shift(-1) / post).iloc[:-1] - 1  # KRW time-weighted, gross of flows
    r_usd = (df["pre_val_usd"].shift(-1) / df["post_val_usd"]).iloc[:-1] - 1
    idx = (1 + r).cumprod()
    mdd = (idx / idx.cummax() - 1).min()
    trough = (idx / idx.cummax() - 1).idxmin()
    peak_val = idx.cummax().loc[trough]
    after = idx.loc[trough:]
    rec = after[after >= peak_val]
    recovery = (len(idx.loc[trough:rec.index[0]]) - 1) if len(rec) else np.nan
    years = (df.index[-1] - df.index[0]).days / 365.25
    final = df["final_krw"].iloc[-1]
    paid_in = initial + contrib * (len(df) - 1)
    avg_val = df["post_val_usd"].iloc[:-1].mean()
    out = {
        "final_krw": final,
        "paid_in_krw": paid_in,
        "years": years,
        "twr_krw_cagr": idx.iloc[-1] ** (1 / years) - 1,
        "twr_usd_cagr": (1 + r_usd).prod() ** (1 / years) - 1,
        "vol_krw": r.std() * np.sqrt(12),
        "mdd_krw": mdd,
        "recovery_months": recovery,
        "worst12_krw": (idx / idx.shift(12) - 1).min(),
        "sell_turnover_pa": st.sells_usd / avg_val / years if avg_val > 0 else np.nan,
        "tax_paid_krw": st.tax_paid + st.tax_deferred,
        "trade_cost_usd": st.trade_cost,
        "avg_w_qqq": df["w"].iloc[:-1].mean(),
    }
    if contrib == 0 and initial > 0:
        out["net_cagr_krw"] = (final / initial) ** (1 / years) - 1
    if contrib > 0:
        out["xirr_krw"] = xirr(flows)
    return out
