"""KRW after-tax ledger for N assets including a USD T-bill cash asset.

Generalises the us-regime-attention-v1 two-asset ledger: execution on the first
trading day of each month, holdings in total-return units, income credited per
period with withholding removed, KRW moving-average basis, 22% tax on yearly net
realised gains above the deduction, paid in May from the account. The cash asset
is treated like a T-bill ETF: its whole return is income (withholding applies)
and its KRW gain from FX moves is a taxable capital gain on sale.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Costs:
    trade: float = 0.0008
    fx: float = 0.0010
    wht: float = 0.15
    cgt: float = 0.22
    deduction: float = 2_500_000.0
    tax_in_account: bool = True
    pay_month: int = 5


NO_COST = Costs(trade=0.0, fx=0.0, wht=0.0, cgt=0.0)


@dataclass
class Clock:
    dates: pd.DatetimeIndex
    tr: pd.DataFrame      # total-return level per asset on execution dates
    divy: pd.DataFrame    # income yield credited in the period ending at row
    fx: pd.Series         # KRW per USD


@dataclass
class State:
    assets: tuple
    units: dict = field(default_factory=dict)
    basis: dict = field(default_factory=dict)
    realised: dict = field(default_factory=dict)
    tax_due: dict = field(default_factory=dict)
    tax_paid: float = 0.0
    tax_deferred: float = 0.0
    trade_cost: float = 0.0
    fx_cost: float = 0.0
    sells_usd: float = 0.0
    buys_usd: float = 0.0

    def __post_init__(self):
        self.units = {a: 0.0 for a in self.assets}
        self.basis = {a: 0.0 for a in self.assets}


def _value(st, px):
    return {a: st.units[a] * px[a] for a in st.assets}


def _sell(st, a, usd, px, fx, year, c):
    if usd <= 0 or st.units[a] <= 0:
        return 0.0
    u = min(usd / px[a], st.units[a])
    usd = u * px[a]
    frac = u / st.units[a]
    cb = st.basis[a] * frac
    st.realised[year] = st.realised.get(year, 0.0) + usd * fx - cb
    st.basis[a] -= cb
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
    st.units[a] += (usd - fee) / px[a]
    st.basis[a] += (usd - fee) * fx
    st.buys_usd += usd


def _tax_for(st, year, c):
    return max(st.realised.get(year, 0.0) - c.deduction, 0.0) * c.cgt


def weights_policy(weights, mode):
    """weights: DataFrame (execution date x assets) of target shares.
    mode 'NM': only new money follows the target; 'RB': rebalance everything."""
    def pol(i, d, vals, add_usd):
        w = weights.loc[d]
        if mode == "NM":
            return {a: vals[a] + add_usd * float(w.get(a, 0.0)) for a in vals}
        tot = sum(vals.values()) + add_usd
        return {a: tot * float(w.get(a, 0.0)) for a in vals}
    return pol


def run(clock, policy, contrib_krw, initial_krw, c=Costs()):
    assets = tuple(clock.tr.columns)
    st = State(assets=assets)
    log, flows = [], []
    dates = clock.dates
    for i, d in enumerate(dates):
        px = clock.tr.loc[d]
        fx = float(clock.fx.loc[d])
        year = d.year
        if i > 0:
            for a in assets:
                y = float(clock.divy.loc[d, a])
                if y > 0 and st.units[a] > 0:
                    v = st.units[a] * px[a]
                    gross = v * y / (1 + y)
                    wht = gross * c.wht
                    st.units[a] -= wht / px[a]
                    st.basis[a] += (gross - wht) * fx
        pre_val = sum(_value(st, px).values())
        last = i == len(dates) - 1
        if i > 0 and d.month == c.pay_month and (year - 1) not in st.tax_due:
            due = _tax_for(st, year - 1, c)
            st.tax_due[year - 1] = due
            if due > 0:
                if c.tax_in_account:
                    need = due / (fx * (1 - c.fx))
                    st.fx_cost += need * fx * c.fx
                    vals = _value(st, px)
                    tot = sum(vals.values())
                    for a in assets:
                        share = vals[a] / tot if tot > 0 else 1.0 / len(assets)
                        _sell(st, a, need * share / (1 - c.trade), px, fx, year, c)
                    st.tax_paid += due
                else:
                    st.tax_deferred += due
        if last:
            usd = sum(_sell(st, a, st.units[a] * px[a], px, fx, year, c) for a in assets)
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
            log.append(dict(date=d, pre_val_usd=pre_val, post_val_usd=0.0, fx=fx,
                            contrib_krw=0.0, final_krw=krw, **{f"w_{a}": np.nan for a in assets}))
            break
        add_krw = (initial_krw if i == 0 else 0.0) + contrib_krw
        add_usd = add_krw / (fx * (1 + c.fx))
        st.fx_cost += add_krw - add_usd * fx
        if add_krw > 0:
            flows.append((d, -add_krw))
        vals = _value(st, px)
        tgt = policy(i, d, vals, add_usd)
        cash = add_usd
        for a in assets:
            if vals[a] > tgt[a] + 1e-9:
                cash += _sell(st, a, vals[a] - tgt[a], px, fx, year, c)
        gaps = {a: max(tgt[a] - vals[a], 0.0) for a in assets}
        gsum = sum(gaps.values())
        for a in assets:
            if gsum > 0:
                _buy(st, a, cash * gaps[a] / gsum, px, fx, c)
        post = _value(st, px)
        ptot = sum(post.values())
        log.append(dict(date=d, pre_val_usd=pre_val, post_val_usd=ptot, fx=fx,
                        contrib_krw=add_krw, final_krw=np.nan,
                        **{f"w_{a}": post[a] / ptot if ptot > 0 else np.nan for a in assets}))
    df = pd.DataFrame(log).set_index("date")
    return summarise(df, flows, st, initial_krw, contrib_krw), df


def xirr(flows):
    t0 = flows[0][0]
    ts = np.array([(d - t0).days / 365.25 for d, _ in flows])
    cf = np.array([v for _, v in flows])
    lo, hi = -0.99, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if np.sum(cf / (1 + mid) ** ts) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def summarise(df, flows, st, initial, contrib):
    pre = df["pre_val_usd"] * df["fx"]
    post = df["post_val_usd"] * df["fx"]
    r = (pre.shift(-1) / post).iloc[:-1] - 1
    r = r.replace([np.inf, -np.inf], np.nan).dropna()
    idx = (1 + r).cumprod()
    dd = idx / idx.cummax() - 1
    years = (df.index[-1] - df.index[0]).days / 365.25
    final = df["final_krw"].iloc[-1]
    paid_in = initial + contrib * (len(df) - 1)
    avg_val = df["post_val_usd"].iloc[:-1].mean()
    out = {
        "final_krw": final,
        "paid_in_krw": paid_in,
        "after_tax_gain_krw": final - paid_in,
        "years": years,
        "twr_krw_cagr": idx.iloc[-1] ** (1 / years) - 1 if len(idx) else np.nan,
        "vol_krw": r.std() * np.sqrt(12),
        "mdd_krw": dd.min(),
        "sell_turnover_pa": st.sells_usd / avg_val / years if avg_val > 0 else np.nan,
        "tax_paid_krw": st.tax_paid + st.tax_deferred,
        "trade_cost_usd": st.trade_cost,
    }
    for col in df.columns:
        if col.startswith("w_"):
            out["avg_" + col] = df[col].iloc[:-1].mean()
    if contrib == 0 and initial > 0:
        out["net_cagr_krw"] = (final / initial) ** (1 / years) - 1
    if contrib > 0:
        out["xirr_krw"] = xirr(flows)
    return out
