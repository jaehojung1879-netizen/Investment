"""Rights-price sensitivity on supplied inputs. No historical readers."""
from fractions import Fraction
from math import ceil, fsum, sqrt


def continuous_rights_per_unit_cash(entry_price, prior_share_multiplier, rights_per_share):
    """Fractional-share illustration. A real tender may require contract rounding."""
    investable = 1 / (1 + (.2 * 5.5 + .8 * 2.5) / 10000)
    return investable * .2 * prior_share_multiplier * rights_per_share / entry_price


def right_sale_loading(rights, proportional_fee, cash_growth, initial_cash):
    return rights * (1 - proportional_fee) * cash_growth / initial_cash


def annualized_h504_sensitivity(base_wealth, benchmark, loadings, prices):
    """Shared columns represent the same disposition price wherever applicable."""
    n = len(base_wealth)
    if not n or len(benchmark) != n or len(loadings) != n:
        raise ValueError("Inconsistent cohort dimensions")
    if any(len(row) != len(prices) for row in loadings):
        raise ValueError("Inconsistent rights dimensions")
    terminal = [
        base + fsum(a * price for a, price in zip(row, prices))
        for base, row in zip(base_wealth, loadings)
    ]
    if any(w <= 0 for w in (*terminal, *benchmark)):
        raise ValueError("Positive wealth is required for the gradient")
    estimate = 100 / n * fsum(sqrt(w) - sqrt(b) for w, b in zip(terminal, benchmark))
    gradient = [
        50 / n * fsum(row[j] / sqrt(w) for row, w in zip(loadings, terminal))
        for j in range(len(prices))
    ]
    return terminal, estimate, gradient


def rights_to_sell_for_self_funded_exercise(
    rights, net_sale_per_right, subscription_per_right, *, settles_by_subscription=True,
):
    """Whole certificates, no fixed fees or starting cash. Selling all leaves no exercise."""
    if rights < 0 or net_sale_per_right < 0 or subscription_per_right <= 0:
        raise ValueError("Invalid rights, proceeds or subscription cost")
    if not settles_by_subscription:
        return rights
    net = Fraction(str(net_sale_per_right))
    strike = Fraction(str(subscription_per_right))
    return ceil(rights * strike / (net + strike))
