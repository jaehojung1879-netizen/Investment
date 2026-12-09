"""Cash-conserving research accounting. Personal taxes require a separate lot ledger."""

from math import fsum, isfinite, prod, sqrt
from statistics import mean, stdev


def _weights(weights):
    if any(not isfinite(w) or w < 0 for w in weights.values()) or fsum(weights.values()) > 1 + 1e-12:
        raise ValueError("Expected finite long-only weights with total at most 1")


def _period_return(value):
    if not isfinite(value) or value < -1:
        raise ValueError("Expected a finite simple return of at least -1")
    return value


def period_step(held, target, returns, *, buy_rate, sell_rate, cash_return):
    """Trade from drifted weights, pay fees from NAV, and mark the subsequent period.

    Rates include any commissions, half-spread and applicable transaction tax.
    Turnover is half the total traded notional relative to pre-trade NAV.
    """
    _weights(held)
    _weights(target)
    _period_return(cash_return)
    if any(not isfinite(rate) or not 0 <= rate < 1 for rate in (buy_rate, sell_rate)):
        raise ValueError("Invalid side-specific trading rate")
    target = {ticker: weight for ticker, weight in target.items() if weight > 0}
    missing = target.keys() - returns.keys()
    if missing:
        raise ValueError(f"Missing held returns: {', '.join(sorted(missing))}")
    names = sorted(held.keys() | target.keys())

    def trades(nav):
        deltas = [target.get(ticker, 0) * nav - held.get(ticker, 0) for ticker in names]
        return fsum(d for d in deltas if d > 0), fsum(-d for d in deltas if d < 0)

    # Post-fee NAV satisfies nav + fees(nav) = 1 in units of starting NAV.
    lo, hi = 0.0, 1.0
    for _ in range(53):
        mid = (lo + hi) / 2
        buys, sells = trades(mid)
        if mid + buys * buy_rate + sells * sell_rate > 1:
            hi = mid
        else:
            lo = mid
    nav = (lo + hi) / 2
    buys, sells = trades(nav)
    marked = {ticker: weight * (1 + _period_return(returns[ticker])) for ticker, weight in target.items()}
    cash = max(0.0, 1 - fsum(target.values())) * (1 + cash_return)
    gross = fsum(marked.values()) + cash
    return {
        "return": nav * gross - 1,
        "gross_return": gross - 1,
        "ending_weights": {ticker: value / gross for ticker, value in marked.items()} if gross else None,
        "ending_cash_weight": cash / gross if gross else None,
        "buy_notional": buys,
        "sell_notional": sells,
        "one_way_turnover": (buys + sells) / 2,
        "trading_cost": buys * buy_rate + sells * sell_rate,
    }


def performance(returns, *, periods_per_year, risk_free_annual):
    """Use starting NAV in MDD and full-sample downside deviation for Sortino."""
    if not isfinite(periods_per_year) or periods_per_year <= 0:
        raise ValueError("Invalid annualization frequency")
    if _period_return(risk_free_annual) == -1:
        raise ValueError("Invalid annual risk-free rate")
    series = [_period_return(value) for value in returns]
    if not series:
        raise ValueError("No observations")
    periodic_rf = (1 + risk_free_annual) ** (1 / periods_per_year) - 1
    excess = [value - periodic_rf for value in series]
    sd = stdev(series) if len(series) > 1 else None
    downside = sqrt(mean(min(0, value) ** 2 for value in excess))
    nav, peak, mdd = 1.0, 1.0, 0.0
    for value in series:
        nav *= 1 + value
        peak = max(peak, nav)
        mdd = min(mdd, nav / peak - 1)
    scale = sqrt(periods_per_year)
    return {
        "observations": len(series),
        "cagr": prod(1 + value for value in series) ** (periods_per_year / len(series)) - 1,
        "mdd": mdd,
        "volatility": sd * scale if sd is not None else None,
        "sharpe": mean(excess) / sd * scale if sd else None,
        "sortino": mean(excess) / downside * scale if downside else None,
    }
