"""Current A–E comparison on #425's frozen prices. This module has no historical execution entry point."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np

from . import analyze, portfolio, shadow_paths
from .codex_investment_policy import annual_irr, case_flows, target_weights
from .codex_k4_size import solve

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CAPITALS = {"KR": (10_000_000, 50_000_000, 100_000_000, 300_000_000), "US": (10_000, 30_000, 100_000)}
SCENARIOS = ("bear", "base", "bull", "recession", "memoryBust", "rateShock", "valuationError", "usdWeakness")
MARKET = "A_MARKET_ETF"
STRATEGY = "B_STRATEGY_ETF"
QUANT = "C_QUANT_ONLY"
AI_ONLY = "D_GENERAL_AI"
INTEGRATED = "E_INTEGRATED"


def read(path):
    return json.loads(path.read_text())


def merge(parts):
    out = defaultdict(float)
    for share, weights in parts:
        for ticker, weight in weights.items():
            out[ticker] += share * weight
    return {t: w for t, w in sorted(out.items()) if w > 1e-12}


def fund(ticker, assumptions):
    item = assumptions["funds"].get(ticker)
    return assumptions["funds"][item["proxy"]] if item and "proxy" in item else item


def risk_buckets(ticker, assumptions):
    item = fund(ticker, assumptions)
    if item is not None:
        return item["riskBuckets"]
    return {assumptions["tickerBucket"].get(ticker, "OTHER"): 1.0}


def exposure(weights, assumptions):
    issuer, coverage = defaultdict(float), 0.0
    buckets = merge([(w, risk_buckets(t, assumptions)) for t, w in weights.items()] +
                    [(max(0, 1 - sum(weights.values())), {"CASH": 1.0})])
    for t, w in weights.items():
        item = fund(t, assumptions)
        if item is None:
            issuer[assumptions["issuerAliases"].get(t, t)] += w
            coverage += w
        else:
            seen = item.get("issuerWeights", {})
            coverage += w * sum(seen.values())
            for name, amount in seen.items():
                issuer[name] += w * amount
    top = dict(sorted(issuer.items(), key=lambda kv: (-kv[1], kv[0]))[:10])
    return {"riskBuckets": buckets, "knownIssuerWeight": coverage, "knownTopIssuers": top,
            "knownTopFiveLowerBound": sum(list(top.values())[:5]),
            "skSquareSeparate": issuer["402340.KS"] if "402340.KS" in issuer else 0.0}


def case_at(base, asset, assumptions, ticker, variant, years=3):
    """Explicit underwriting changes; share count and cash convention follow the frozen case source."""
    c = dict(base)
    a = asset["entryValue"]
    payouts = list(base["cash_distributions"])
    if "normalCash" in base:
        v, g, m = base["normalCash"], base["growth"], base["exitMultiple"]
        now = a / assumptions["normalCashAnchors"].get(ticker, v)
        if variant in {"noRerating", "payoutCut", "joint"}:
            m = min(m, now)
        if variant in {"lowerMultiple", "joint"}:
            m *= .85
        if variant in {"cashDown", "joint"}:
            v *= .9
        if variant in {"growthDown", "joint"}:
            g -= .02
        if variant in {"payoutCut", "joint"}:
            payouts = [x * (1 - assumptions["primaryPolicyRule"]["directPayoutHaircut"]) for x in payouts]
        c["terminal_equity"] = v * (1 + g) ** years * m
    elif "roe" in base:
        roe, payout, m = base["roe"], base["payout"], base["exitPB"]
        equity = base["cash_distributions"][0] / (roe * payout)
        if variant in {"noRerating", "payoutCut", "joint"}:
            m = min(m, assumptions["currentPB"].get(ticker, m))
        if variant in {"lowerMultiple", "joint"}:
            m *= .85
        if variant in {"cashDown", "growthDown", "joint"}:
            roe -= .02
        if variant in {"payoutCut", "joint"}:
            payout *= 1 - assumptions["primaryPolicyRule"]["directPayoutHaircut"]
        # Regulatory cash retained by a payout cut need not earn the common shareholder ROE.
        # Keep the original reinvestment contribution and withhold the extra distribution.
        retained = 1 + roe * (1 - base["payout"])
        c["terminal_equity"] = equity * retained ** years * m
        payouts = [equity * retained ** i * roe * payout for i in range(years)]
    else:
        raise ValueError(f"Unsupported economic sensitivity: {ticker}")
    c["cash_distributions"] = [payouts[min(i, len(payouts) - 1)] for i in range(years)]
    return c


def normalize_flows(t, region, asset, case, assumptions, as_of, *, taxed=True):
    income = asset.get("incomeTax", .154 if region == "KR" else .15)
    gain = asset.get("gainTax", .22 if region == "US" else 0)
    rates = portfolio.cost_rates(region, as_of, t in assumptions["funds"])
    flows = case_flows(case, asset["entryValue"], rates["buy"], rates["sell"], income if taxed else 0, gain if taxed else 0)
    return [x / -flows[0] for x in flows]


def normalized_asset_case(t, region, name, assets, assumptions, as_of, *, taxed=True):
    held = assets.get(t)
    matched = bool(held and held.get("cases") and held["status"] != "AFTER_CLOSE_SENSITIVITY_MAX_NO_TRADE")
    if matched and name in {"bear", "base", "bull", "usdWeakness"}:
        case = dict(held["cases"]["base" if name == "usdWeakness" else name])
        if name == "usdWeakness" and region == "US":
            case["fx_path"] = [1, .95, .90]
        return normalize_flows(t, region, held, case, assumptions, as_of, taxed=taxed)
    if name == "valuationError" and matched:
        case = dict(held["cases"]["base"])
        case["terminal_equity"] *= .85
        case["cash_distributions"] = [x * .75 for x in case["cash_distributions"]]
        return normalize_flows(t, region, held, case, assumptions, as_of, taxed=taxed)
    buckets = risk_buckets(t, assumptions)
    price = "base" if name in {"valuationError", "usdWeakness"} else name
    end = 1 + sum(w * assumptions["buckets"][b][price] for b, w in buckets.items())
    payout = sum(w * assumptions["buckets"][b]["annualPayout"] for b, w in buckets.items())
    if t == "SGOV":
        payout = assumptions["cashRate"]["US"]
    if name in {"recession", "memoryBust", "rateShock", "valuationError"}:
        equity = 1 - buckets.get("CASH", 0) - buckets.get("BOND", 0)
        payout *= 1 - .25 * equity
        if name == "valuationError":
            end *= 1 - .15 * equity
    case = {"terminal_equity": end, "cash_distributions": [payout] * 3}
    if name == "usdWeakness" and region == "US":
        case["fx_path"] = [1, .95, .90]
    return normalize_flows(t, region, {"entryValue": 1.0}, case, assumptions, as_of, taxed=taxed)


def portfolio_cases(weights, region, flow_by_ticker, rotation, assumptions):
    cash = max(0, 1 - sum(weights.values()))
    annual_drag = rotation * assumptions["holdingTurnoverAnnualCost"][region]
    income = assumptions["cashRate"][region] * (.846 if region == "KR" else .85)
    outcomes = {}
    for name in SCENARIOS:
        cash_fx = [1, .95, .90] if name == "usdWeakness" and region == "US" else [1, 1, 1]
        path = [-1.0]
        for year in range(1, 4):
            flow = sum(w * flow_by_ticker[t][name][year] for t, w in weights.items())
            flow += cash * (income + (1 if year == 3 else 0)) * cash_fx[year - 1]
            if year == 3:
                # Drags are charged once against ending wealth; display a separate sensitivity.
                flow = max(0, flow - (1 - (1 - annual_drag) ** 3))
            path.append(flow)
        outcomes[name] = {"annualIRR": annual_irr(path), "cashFlows": path, "undiscountedNet": sum(path)}
    return outcomes


def candidate_screen(region, assets, rows, packets, comparator, assumptions, as_of):
    # Review order and the group's starting weights are recorded. Final eligibility is computed below.
    result = {}
    rules = assumptions["primaryPolicyRule"]
    variants = ("noRerating", "cashDown", "growthDown", "lowerMultiple", "payoutCut", "joint")
    ranks = sorted((r["groupWeight"] for r in rows.values() if r["region"] == region and r["groupMember"]))
    for t, asset in assets.items():
        if asset["region"] != region or t not in rows or t in assumptions["funds"] or not asset.get("cases"):
            continue
        row = rows[t]
        base = asset["cases"]["base"]
        if not {"normalCash", "roe"}.intersection(base):
            continue
        verdict = {"discovery": row["groupBook"]["route"] if row["groupMember"] else "INDEPENDENT_ECONOMICS",
                   "legs": row.get("validLegs", []), "sourceGroupWeight": row["groupWeight"],
                   "momentum": row.get("mom121"), "momentumBreakpoint": row.get("momentumBreakpoint"),
                   "memberWeightRank": (1 + sum(w > row["groupWeight"] for w in ranks)) if row["groupMember"] else None,
                   "groupMembersRanked": len(ranks), "opposition": asset["falsifier"], "thesis": asset["thesis"],
                   "source": asset["source"], "reviewQueue": packets.get(t),
                   "currentMultiple": (assumptions["currentPB"].get(t, base.get("exitPB")) if "roe" in base
                                       else asset["entryValue"] / assumptions["normalCashAnchors"].get(t, base["normalCash"])),
                   "comparator": comparator}
        verdict["registeredCounterEvidence"] = row.get("counterEvidence", [])
        falsifiers = row["directBook"].get("falsifiers", [])
        withdrawn = any(f.get("state") == "TRIGGERED" and f.get("onCross") in {"WITHDRAW", "EXIT"} for f in falsifiers)
        verdict["triggeredFalsifiers"] = [f["id"] for f in falsifiers if f.get("state") == "TRIGGERED"]
        if withdrawn:
            verdict.update(selected=False, reason="REGISTERED_WITHDRAWAL_TRIGGERED")
            result[t] = verdict
            continue
        if asset["status"] == "AFTER_CLOSE_SENSITIVITY_MAX_NO_TRADE":
            verdict.update(selected=False, reason="PUBLICATION_AFTER_COMMON_PRICE_CUTOFF")
            result[t] = verdict
            continue
        net = lambda case: annual_irr(normalize_flows(t, region, asset, case, assumptions, as_of))
        v = {key: net(case_at(base, asset, assumptions, t, key)) for key in variants}
        v.update({key:net(case) for key, case in asset["cases"].items()})
        v["twoYears"] = net(case_at(base, asset, assumptions, t, "base", 2))
        v["fiveYears"] = net(case_at(base, asset, assumptions, t, "base", 5))
        edge = min(v["base"], v["noRerating"], v["payoutCut"]) - comparator
        pass_ = edge > rules["directRequiredEdgeAnnualized"]
        verdict.update(selected=pass_, reason="CLEARS_NO_RERATING_AND_PAYOUT_TEST" if pass_ else "ROBUST_RETURN_BELOW_COMPETING_ALLOCATION",
                       sensitivity=v, robustEdge=edge,
                       bearPriceLoss=max(.10, 1 - min(asset["cases"]["bear"]["terminal_equity"],
                                                      case_at(base, asset, assumptions, t, "joint")["terminal_equity"])
                                               / asset["entryValue"]))
        result[t] = verdict
    return result


def active_weights(group, screen, loss_budget):
    # Share the budget across qualified earnings exposures; keep the rest of the group at original relative weights.
    accepted = {t: row for t, row in screen.items() if row["selected"]}
    if not accepted:
        return group, {}
    direct = {t: loss_budget / (len(accepted) * row["bearPriceLoss"]) for t, row in accepted.items()}
    if sum(direct.values()) > 1:
        raise ValueError("Direct budget exceeds the active allocation")
    return merge([(1 - sum(direct.values()), group), (1, direct)]), direct


def choose_share(region, ladder, rules):
    baseline = ladder[0]
    ace = baseline["cases"]
    def deterioration(row, field):
        return ace[field]["undiscountedNet"] - row["cases"][field]["undiscountedNet"]
    for share, row in ladder.items():
        if not share:
            continue
        if region == "KR":
            pass_ = (row["risk"]["riskBuckets"]["MEMORY"] <= baseline["risk"]["riskBuckets"]["MEMORY"] * rules["memoryRelativeLimit"]
                     and deterioration(row, "recession") <= rules["recessionIncrementalLossLimit"])
        else:
            edge = row["cases"]["base"]["annualIRR"] - ace["base"]["annualIRR"]
            pass_ = (edge >= rules["minimumAnnualizedBaseEdge"]
                     and deterioration(row, "recession") <= rules["maximumRecessionIncrementalLoss"]
                     and deterioration(row, "memoryBust") <= rules["maximumMemoryIncrementalLoss"])
        if pass_:
            return share
    return 0


def make_book(region, cap, targets, prices, date, assumptions, *, integer_k4=False):
    etfs = set(assumptions["funds"])
    if integer_k4 and len(targets) > 1:
        names = sorted(targets)
        original = np.array([targets[t] for t in names])
        lot_size = np.array([prices[t] / cap for t in names])
        fee = portfolio.cost_rates(region, date, False)["buy"]
        q, diag = solve("full", original, original, lot_size, {}, np.ones(len(names), dtype=bool), fee, 8)
        if q is None:
            raise ValueError(f"No executable integer allocation at {cap}: {diag}")
        # Execute the feasible solver vector at the original marks, then calculate realised deviation separately.
        exact = {t: int(n) * prices[t] / cap for t, n in zip(names, q, strict=True) if n > 0}
    else:
        exact, diag = targets, None
    res = portfolio.rebalance(portfolio.State(region, cap), exact, prices, date,
                              band=0, cash_reserve=0, etfs=etfs)
    st = res.pop("state")
    w = {t: p.qty * prices[t] / cap for t, p in st.positions.items() if p.qty}
    deviation = (sum(abs(w.get(t, 0) - targets.get(t, 0)) for t in w.keys() | targets.keys())
                 + abs(st.cash / cap - (1 - sum(targets.values())))) / 2
    opening_basis = {t: p.avg_cost * p.qty / cap for t, p in st.positions.items() if p.qty}
    return {"capital": cap, "positions": st.to_json(), "orders": res["orders"], "tradingCost": st.costs_paid,
            "namesHeld": len(w), "initialCapitalWeights": w, "openingCostBasisWeights": opening_basis,
            "navWeightsAfterTrade": st.weights(prices), "targetDeviation": deviation, "solver": diag}


def run(manifest_path, asset_path, assumption_path):
    manifest, inputs, assumptions = map(read, (manifest_path, asset_path, assumption_path))
    date = manifest["asOf"]
    if date != inputs["asOf"] or date != assumptions["asOf"]:
        raise ValueError("Current snapshot dates must agree")
    assets = inputs["assets"]
    ctx = shadow_paths.AL.context(manifest_path)
    analysis_ctx = analyze.context(manifest_path)
    queue = {r["ticker"]: r for r in analyze.queue(analysis_ctx)}
    folder = ROOT / manifest["output"]
    archived = read(folder / f"shadow-paths-{date.replace('-', '')}.json")
    prices = {**archived["pricesUsed"], "337120.KS": assets["337120.KS"]["entryValue"]}
    previous = read(folder / "model-portfolios.json")["rebalanceFromPrevious"]
    out = {"asOf": date, "evidenceClass": "CURRENT_SCENARIOS_AND_PROSPECTIVE_PAPER", "regions": {},
           "primaryRule": assumptions["primaryPolicyRule"], "candidateUniverseCount": len(ctx["rows"]),
           "candidateUniverseByRegion": {r: sum(x["region"] == r for x in ctx["rows"].values()) for r in CAPITALS},
           "hashes": {p.name: sha256(p.read_bytes()).hexdigest() for p in (
               manifest_path, asset_path, assumption_path, folder / "decisions.json",
               folder / "model-portfolios.json", folder / f"shadow-paths-{date.replace('-', '')}.json")}}
    for region in CAPITALS:
        paths = {MARKET: shadow_paths.path_a(region), STRATEGY: shadow_paths.path_b(region) or {"337120.KS":1},
                 QUANT: shadow_paths.path_c(region, ctx), AI_ONLY: archived["paths"][region][AI_ONLY]["targets"]}
        tickers = set().union(*paths.values()) | {t for t, a in assets.items() if a["region"] == region and t in prices}
        flows = {t: {s: normalized_asset_case(t, region, s, assets, assumptions, date) for s in SCENARIOS} for t in tickers}
        get_cases = lambda weight, rotation: portfolio_cases(weight, region, flows, rotation, assumptions)
        tax_base = {t: sum(normalized_asset_case(t, region, "base", assets, assumptions, date, taxed=False))
                       - sum(flows[t]["base"]) for t in tickers}
        def friction(weight, rotation):
            cash = max(0, 1 - sum(weight.values()))
            return {"buyCostShare": sum(w * portfolio.cost_rates(region, date, t in assumptions["funds"])["buy"]
                                       for t, w in weight.items()),
                    "baseNetTaxCashShare": sum(w * tax_base[t] for t, w in weight.items())
                    + cash * 3 * assumptions["cashRate"][region] * (.154 if region == "KR" else .15),
                    "annualGroupTradingCostShare": rotation * assumptions["holdingTurnoverAnnualCost"][region]}
        rules = assumptions["primaryPolicyRule"]
        group_id = rules["groupSource"][region]
        group = paths[group_id]
        quant_used = group_id == QUANT
        ref_candidates = (MARKET, group_id) if region == "KR" else (MARKET, STRATEGY)
        benchmark = max(get_cases(paths[k], k == QUANT)["base"]["annualIRR"] for k in ref_candidates)
        screen = candidate_screen(region, assets, ctx["rows"], queue, benchmark, assumptions, date)
        sleeve, direct = active_weights(group, screen, rules[region]["directSleeveLossBudget"])
        group_fraction = 1 - sum(direct.values())
        ladder = {}
        for share in rules["grid"]:
            weight = merge([(1 - share, paths[MARKET]), (share, sleeve)])
            rotation = share * group_fraction if quant_used else 0
            ladder[share] = {"targets": weight, "cases": get_cases(weight, rotation),
                             "risk": exposure(weight, assumptions), "friction": friction(weight, rotation)}
        picked = choose_share(region, ladder, rules[region])
        paths[INTEGRATED] = ladder[picked]["targets"]
        reports = {}
        for key, weights in paths.items():
            rotation = 1 if key == QUANT else picked * group_fraction if key == INTEGRATED and quant_used else 0
            reports[key] = {"targets": weights, "cases": get_cases(weights, rotation), "risk": exposure(weights, assumptions),
                            "friction": friction(weights, rotation),
                            "books": [make_book(region, cap, weights, prices, date, assumptions,
                                               integer_k4=region=="KR" and key in (QUANT, INTEGRATED)) for cap in CAPITALS[region]]}
            for book in reports[key]["books"]:
                book["realizedRisk"] = exposure(book["navWeightsAfterTrade"], assumptions)
                book["roundedCases"] = get_cases(book["openingCostBasisWeights"], rotation)
        old = portfolio.State.from_json(previous[region]["stateBefore"])
        changed = portfolio.rebalance(old, paths[INTEGRATED], prices, date, band=0, cash_reserve=0,
                                      etfs=set(assumptions["funds"]))
        changed["state"] = changed["state"].to_json()
        prior = inputs["allocation"][region]
        prior_direct = target_weights(prior["anchors"], {"KR": .035, "US": .025}[region])
        prior_targets = {**prior_direct, prior["fallback"]: 1 - sum(prior_direct.values())}
        out["regions"][region] = {"paths": reports, "activeShare":picked, "activeLadder":ladder, "screen":screen,
                                  "fromOldPaperBook":changed, "unmodifiedGroupShareInActive":group_fraction,
                                  "oldPaperRisk":exposure(old.weights(prices), assumptions),
                                  "selectedSleeveWeights": {"marketETF": 1 - picked,
                                        "originalFactorGroup": picked * group_fraction if quant_used else 0,
                                        "strategyETF": picked * group_fraction if not quant_used else 0,
                                        "directTheses": {t: picked * w for t, w in direct.items()}},
                                  "priorSmallOverlayDiagnostic": {"targets":prior_targets, "risk":exposure(prior_targets, assumptions),
                                        "cases":get_cases(prior_targets, 0), "friction":friction(prior_targets, 0)}}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--assumptions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.manifest, args.cases, args.assumptions)
    with args.out.open("x", encoding="utf-8") as out:
        out.write(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
