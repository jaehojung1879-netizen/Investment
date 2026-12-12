"""Reprice documented investment cases and size a research-only portfolio at whole shares."""

import argparse
import json
from decimal import Decimal
from hashlib import sha256
from math import fsum, isclose, isfinite
from pathlib import Path

from .portfolio import ETFS, State, cost_rates, rebalance


def annual_irr(cash_flows, *, payment_months=None):
    """Annual IRR for a single initial outflow and strictly ordered later cash flows."""
    if len(cash_flows) < 2 or not all(isfinite(v) for v in cash_flows) or cash_flows[0] >= 0 or any(v < 0 for v in cash_flows[1:]):
        raise ValueError("Expected one initial outflow followed by nonnegative inflows")
    if payment_months is None:
        years = range(len(cash_flows))
    else:
        dates = (0, *payment_months)
        if (len(dates) != len(cash_flows) or any(not isfinite(t) for t in dates)
                or any(b <= a for a, b in zip(dates, dates[1:]))):
            raise ValueError("Payment months must be strictly ordered and aligned to the cash flows")
        years = tuple(t / 12 for t in dates)
    if not any(cash_flows[1:]):
        return -1.0
    low, high = -0.99999, 1.0
    while fsum(v / (1 + high) ** n for n, v in zip(years, cash_flows, strict=True)) > 0:
        high = 2 * high + 1
    for _ in range(64):
        rate = (low + high) / 2
        if fsum(v / (1 + rate) ** n for n, v in zip(years, cash_flows, strict=True)) > 0:
            low = rate
        else:
            high = rate
    return (low + high) / 2


def case_flows(case, entry, buy, sell, income_tax, gain_tax):
    """Entry and future cash are on one per-share/firm basis; FX is home per foreign."""
    dividends = case["cash_distributions"]
    fx = case.get("fx_path", [1.0] * len(dividends))
    end = case["terminal_equity"]
    if not dividends or len(fx) != len(dividends):
        raise ValueError("Terminal value, distributions and FX require aligned annual dates")
    if not all(isfinite(x) and x >= 0 for x in (entry, end, *dividends, *fx)) or entry <= 0:
        raise ValueError("Invalid scenario cash or entry amount")
    if any(x <= 0 for x in fx):
        raise ValueError("FX must be strictly positive")
    if any(not isfinite(x) or not 0 <= x < 1 for x in (buy, sell, income_tax, gain_tax)):
        raise ValueError("Invalid cost or tax rate")
    basis = entry * (1 + buy)
    proceeds = end * (1 - sell) * fx[-1]
    distributions = [value * (1 - income_tax) * rate for value, rate in zip(dividends, fx, strict=True)]
    distributions[-1] += proceeds - gain_tax * max(0, proceeds - basis)
    return [-basis, *distributions]


def target_weights(anchors, risk_budget):
    """Split an explicit adverse-loss budget equally across approved distinct risk drivers."""
    if not isfinite(risk_budget) or not 0 <= risk_budget < 1:
        raise ValueError("Risk budget must be a finite fraction")
    if len({r["driver"] for r in anchors}) != len(anchors):
        raise ValueError("Aggregate shared earning drivers before allocating stress budgets")
    if len({r["ticker"] for r in anchors}) != len(anchors):
        raise ValueError("Duplicate portfolio anchor")
    weights = {}
    for anchor in anchors:
        loss = anchor["stress_price_loss"]
        if not isfinite(loss) or not 0 < loss <= 1:
            raise ValueError("Provide a quantified adverse price shock for each anchor")
        weights[anchor["ticker"]] = risk_budget / (len(anchors) * loss)
    if fsum(weights.values()) > 1:
        raise ValueError("Research targets exceed available capital")
    return weights


def whole_share_plan(capital, direct, fallback, prices, fees):
    """Round each active position down; use residual funds for the benchmark."""
    if not isfinite(capital) or capital <= 0 or fallback in direct:
        raise ValueError("Invalid capital or fallback")
    if any(not isfinite(w) or w < 0 for w in direct.values()) or fsum(direct.values()) > 1:
        raise ValueError("Invalid target weights")
    cash = Decimal(str(capital))
    original_cash = cash
    orders = {}
    target = {**dict(sorted(direct.items())), fallback: max(0, 1 - fsum(direct.values()))}
    for ticker, weight in target.items():
        price = Decimal(str(prices[ticker]))
        fee = Decimal(str(fees[ticker]))
        if not price.is_finite() or price <= 0 or not fee.is_finite() or not 0 <= fee < 1:
            raise ValueError("Each order needs a positive quote and a valid fee")
        budget = cash if ticker == fallback else min(cash, original_cash * Decimal(str(weight)))
        qty = int(budget // (price * (1 + fee)))
        gross = price * qty
        expense = gross * fee
        cash -= gross + expense
        orders[ticker] = {
            "quantity": qty, "price": float(price), "targetWeight": weight,
            "executedWeight": float(gross / original_cash), "buyCost": float(expense),
        }
    return {"capital": capital, "orders": orders, "cash": float(cash),
            "buyCost": fsum(line["buyCost"] for line in orders.values())}


def weighted_cases(weights, scenarios):
    """Aggregate cash per dollar of inception capital before taking an IRR."""
    output = {}
    for name in ("bear", "base", "bull"):
        paths = [(w, scenarios[t]["results"][name]["annualCashFlows"]) for t, w in weights.items()]
        if len({len(path) for _, path in paths}) != 1:
            raise ValueError("All comparison cash flows need a common horizon")
        total = [fsum(w * path[i] / -path[0] for w, path in paths) for i in range(len(paths[0][1]))]
        output[name] = annual_irr(total)
    return output


def evaluate(manifest, input_data, prices):
    """Use planned cases and immutable price snapshots; preserve the original #425 outputs."""
    out = {"schema": "codex-investment-policy-v1", "asOf": manifest["asOf"],
           "evidenceClass": "CURRENT_RESEARCH_SCENARIOS_AND_PAPER_SIZING", "scenarios": {}, "portfolios": {}}
    for ticker, asset in input_data["assets"].items():
        if asset.get("priceRef") is not None and not isclose(asset["priceRef"], prices[ticker]["close"]):
            raise ValueError(f"Case and manifest prices disagree for {ticker}")
        region = asset["region"]
        rates = ({"buy": 0, "sell": 0} if asset.get("kind") == "cash"
                 else cost_rates(region, manifest["asOf"], ticker in ETFS or asset.get("kind") == "etf"))
        entry = asset["entryValue"]
        status = asset["status"]
        results = {}
        for name, case in asset.get("cases", {}).items():
            flows = case_flows(case, entry, rates["buy"], rates["sell"],
                               asset["incomeTax"], asset["gainTax"])
            results[name] = {"annualIRR": annual_irr(flows), "annualCashFlows": flows}
        out["scenarios"][ticker] = {"status": status, "results": results}
    for region, policy in input_data["allocation"].items():
        keys = {a["ticker"] for a in policy["anchors"]} | {policy["fallback"]}
        fees = {t: cost_rates(region, manifest["asOf"], t in ETFS)["buy"] for t in keys}
        quotes = {t: prices[t]["close"] for t in keys}
        out["portfolios"][region] = {}
        out.setdefault("aggregateCases", {})[region] = {}
        for budget in policy["riskBudgets"]:
            targets = target_weights(policy["anchors"], budget)
            weights = {**targets, policy["fallback"]: 1 - fsum(targets.values())}
            out["aggregateCases"][region][str(budget)] = weighted_cases(weights, out["scenarios"])
            out["portfolios"][region][str(budget)] = [
                whole_share_plan(capital, targets, policy["fallback"], quotes, fees)
                for capital in policy["capitals"]
            ]
    return out


def rebalance_from_comparator(as_of, prices, policies, snapshots):
    """Keep archived paper positions, or stage a narrowly funded paper comparison."""
    plans = {}
    quotes = {ticker: row["close"] for ticker, row in prices.items()}
    for region, policy in policies.items():
        before = State.from_json(snapshots[region]["stateBefore"])
        value = before.value(quotes)
        if policy["previousAction"] == "KEEP":
            plans[region] = {"action": "KEEP", "orders": [], "valueBefore": value,
                             "valueAfter": value, "stateAfter": before.to_json()}
            continue
        if policy["previousAction"] != "STAGE_COMPARISON":
            raise ValueError("Unknown previous-book action")
        targets = target_weights(policy["anchors"], policy["comparisonRiskBudget"])
        current = before.weights(quotes)
        targets.update({ticker: current[ticker] for ticker in policy["retainCurrent"]})
        targets[policy["fallback"]] = 1 - fsum(targets.values())
        if targets[policy["fallback"]] < 0:
            raise ValueError("Retained positions and proposed research positions exceed NAV")
        plan = rebalance(before, targets, quotes, as_of, band=0, cash_reserve=0)
        after = plan.pop("state")
        plans[region] = {**plan, "action": "STAGE_COMPARISON", "targets": targets,
                         "stateAfter": after.to_json()}
    return plans


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    manifest_bytes, case_bytes = args.manifest.read_bytes(), args.cases.read_bytes()
    manifest = json.loads(manifest_bytes)
    root = Path(__file__).resolve().parents[2]
    source_bytes = (root / manifest["inputs"]["prices"]).read_bytes()
    input_data, prices = json.loads(case_bytes), json.loads(source_bytes)["closes"]
    result = evaluate(manifest, input_data, prices)
    comparator_bytes = (root / manifest["output"] / "model-portfolios.json").read_bytes()
    comparator = json.loads(comparator_bytes)
    if comparator["asOf"] != manifest["asOf"]:
        raise ValueError("Archived comparator and current manifest have different dates")
    result["rebalanceFromPrevious"] = rebalance_from_comparator(
        manifest["asOf"], prices, input_data["allocation"], comparator["rebalanceFromPrevious"])
    result["inputSha256"] = {name: sha256(raw).hexdigest() for name, raw in (
        ("manifest", manifest_bytes), ("cases", case_bytes), ("prices", source_bytes),
        ("comparator", comparator_bytes))}
    with args.out.open("x", encoding="utf-8") as file:
        file.write(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
