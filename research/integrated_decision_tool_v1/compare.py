"""Peer and cross-industry comparison of analysed candidates on one common basis (research; no score, no weight).

Every analysed thesis carries its own horizon. For comparison each scenario is restated as an annual rate
(r_a = (1 + r_H)^(12/H) - 1) after re-pricing it at today's close, so a 12-month and a 24-month thesis sit in one
column without extending a cyclical 12-month path to a second year. That is arithmetic on the analyst's own
scenario, not a forecast; the native horizon and return are printed beside it. Costs and taxes are not in these
columns: allocate.py charges them in the ETF hurdle, the same for every name of a market.

    python3 -I research/integrated_decision_tool_v1/compare.py \
        --manifest research/integrated_decision_tool_v1/manifest-20261210-v5.json

Groups are economic peer sets fixed in PEERS (same profit driver), not industry ranks: #406 found no
within-industry selection edge, so a group's order here is only the order the economics are read in.
The ETF of the same market is in every group's comparison line.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from math import isclose, isfinite
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COMMON_MONTHS = 12  # restated as an annual rate

PEERS = {
    "KR_BANKS": ("KR", ["105560.KS", "055550.KS", "086790.KS", "139130.KS", "316140.KS"],
                 "common-equity ROE vs cost of equity, CET1 surplus that can be returned, credit cost"),
    "MEMORY": ("ALL", ["000660.KS", "005930.KS", "MU", "SNDK"],
               "DRAM/HBM/NAND price x volume, capacity additions, duration of excess margin"),
    "AI_COMPONENTS_KR": ("KR", ["009150.KS", "042700.KS", "066570.KS"],
                         "AI server demand reaching component makers: MLCC, substrates, equipment"),
    "SHIPBUILDING_MARINE": ("KR", ["071970.KS", "443060.KS", "042660.KS", "267260.KS", "028670.KS"],
                            "backlog to revenue, margin and cash; ship cycle; power equipment as the other order book"),
    "KR_CONSUMER": ("KR", ["278470.KS", "003230.KS", "271560.KS", "017670.KS"],
                    "volume, price and brand; export growth; reinvestment and cash conversion"),
    "KR_AUTO_CONSTRUCTION": ("KR", ["000270.KS", "005380.KS", "000720.KS"],
                             "unit margins, tariffs, order intake; net cash and return policy"),
    "US_PLATFORMS": ("US", ["GOOGL", "MSFT", "AMZN", "META", "AAPL", "BKNG", "CHTR"],
                     "recurring revenue, AI capex against free cash flow, pricing power, disruption risk"),
    "US_HEALTH_INSURERS": ("US", ["CNC", "CVS", "UNH", "ELV"],
                           "medical cost ratio reset, membership mix, statutory capital"),
    "US_ENERGY_POWER": ("US", ["EOG", "VST", "APA", "PSX"],
                        "commodity price deck, data-center power demand vs supply additions"),
    "US_INDUSTRIAL_HW": ("US", ["SWK", "HPE", "HAS", "QCOM", "TTWO"],
                         "margin repair and cash normalisation; product cycles"),
}
ETF = {"KR": ["069500.KS"], "US": ["SPY", "QQQ", "SPMO"]}
CASES = ("bear", "base", "bull")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def restate(r: float, months: float) -> float | None:
    if r is None or months in (None, 0) or r <= -1:
        return None
    return (1 + r) ** (COMMON_MONTHS / months) - 1


COMMON_HORIZON = 24
DEC = None  # decide module, set by run() so the facts ledger decides which fact checks are still open


def at_common(r: float, months: float | None, target: int) -> dict | None:
    """A scenario on the common horizon. At the native horizon it is the analyst's own number. Otherwise there is no
    single honest restatement, so two are given: the path continued at the same annual rate, and the price held flat
    after the native horizon (no return, no dividend) for a shorter thesis. Read the gap between them as the cost of
    not having a scenario for that horizon, not as information."""
    if r is None or not months or r <= -1:
        return None
    if months == target:
        return {"native": round(r, 4)}
    cont = (1 + r) ** (target / months) - 1
    out = {"continued": round(cont, 4)}
    if months < target:
        out["flatAfter"] = round(r, 4)
    return out


EPS_WORDS = ("EPS", "순이익", "P/E", "PER", "earnings per share")


def valuation_flags(grid: dict) -> list[str]:
    """Arithmetic checks on the analyst's own scenario. An equity multiple on EPS already prices interest; subtracting
    net debt per share again counts the debt twice (EV metrics such as EBITDA or FCF before interest are exempt)."""
    flags = []
    for k, g in grid.items():
        metric, ncs = str(g.get("metric") or ""), g.get("netCashPerShare")
        if isinstance(ncs, (int, float)) and ncs < 0 and any(w in metric for w in EPS_WORDS) \
                and not any(w in metric for w in ("EBITDA", "FCFbG", "EV")):
            flags.append(f"{k}: NET_DEBT_SUBTRACTED_AFTER_EQUITY_MULTIPLE ({metric[:40]}, {ncs:+.2f}/share)")
    return flags


def look_through(etf: str, etf_summary: dict, idx: dict, rows: dict, closes: dict, funds: dict) -> dict | None:
    """Is the ETF's own scenario consistent with the analysed constituents' scenarios? Weight x constituent base
    (annual) over the analysed share, and the annual return the unanalysed remainder must then earn for the ETF base
    to hold. A remainder far outside the ETF's own bear/bull is an inconsistency between two analyses, reported."""
    f = (funds.get("funds") or {}).get(etf) or {}
    w = f.get("issuerWeights") or {}
    if not w or not etf_summary.get("analysed"):
        return None
    covered, contrib, parts = 0.0, 0.0, []
    for t, wt in sorted(w.items(), key=lambda x: -x[1]):
        s = summary(t, idx.get(t), rows.get(t), closes)
        b = (s.get("base") or {}).get("annual") if s.get("analysed") else None
        if b is None:
            continue
        covered += wt
        contrib += wt * b
        parts.append({"ticker": t, "weight": round(wt, 4), "baseAnnual": b})
    eb = etf_summary["base"]["annual"]
    rem = None if covered >= 0.999 else (eb - contrib) / (1 - covered)
    lo, hi = etf_summary["bear"]["annual"], etf_summary["bull"]["annual"]
    return {"etf": etf, "holdingsDate": f.get("holdingsDate"), "analysedWeight": round(covered, 4),
            "analysedContribution": round(contrib, 4), "etfBaseAnnual": eb,
            "impliedRemainderAnnual": None if rem is None else round(rem, 4),
            "consistent": None if rem is None else (lo <= rem <= hi), "constituents": parts}


def summary(ticker: str, th: dict | None, row: dict | None, closes: dict) -> dict:
    px = (closes.get(ticker) or {})
    out = {"ticker": ticker, "name": (th or {}).get("name") or (row or {}).get("name") or ticker,
           "price": px.get("close"), "priceDate": px.get("date"), "analysed": bool(th and th.get("scenarioGrid")),
           "status": (th or {}).get("status"), "reviewDepth": (th or {}).get("reviewDepth"),
           "level": ((row or {}).get("directBook") or {}).get("level"),
           "action": ((row or {}).get("directBook") or {}).get("action")}
    if not out["analysed"]:
        return out
    grid = {g["name"]: g for g in th["scenarioGrid"]}
    ref = (th.get("referencePrice") or {}).get("value")
    scale = (ref / px["close"]) if ref and px.get("close") else 1.0  # re-price the analyst's scenario at today's close
    for k in ("bear", "base", "bull"):
        g = grid.get(k) or {}
        native = g.get("impliedTotalReturn")
        if native is not None and scale != 1.0:
            native = (1 + native) * scale - 1
        h = g.get("horizonMonths")
        out[k] = {"native": None if native is None else round(native, 4), "months": h,
                  "annual": None if native is None else round(restate(native, h), 4),
                  "at24": None if native is None else at_common(native, h, COMMON_HORIZON)}
    ci = th.get("currentImplied") or {}
    out["priceImplies"] = {k: ci.get(k) for k in ("metric", "metricPeriod", "metricValue", "impliedMultiple")} or None
    out["cyclePosition"] = th.get("cyclePosition")
    out["evidence"] = th.get("evidenceSufficiency")
    states = DEC.condition_states(th) if DEC is not None else []
    out["openFactChecks"] = (sum(1 for c in states if c["state"] in ("OPEN", "PARTIAL", "CONTRADICTED")) if states
                             else sum(1 for t in th.get("conditionTypes") or [] if t == "FACT_VERIFICATION"))
    out["valuationFlags"] = valuation_flags(grid)
    out["noRerating"] = th.get("valueWithoutRerating")
    out["referencePriceDate"] = (th.get("referencePrice") or {}).get("date")
    out["repriced"] = round(scale - 1, 4) if scale != 1.0 else 0.0
    return out


def equity_values(thesis: dict, grid: dict, method: str | None) -> tuple[dict, list]:
    """Apply the reviewed valuation basis to terminal marks, preserving the original calculation."""
    if method is None:
        return grid, []
    out, corrections = {}, []
    for name, case in grid.items():
        metric, multiple, reported = (case.get(k) for k in ("metricValue", "multiple", "impliedPrice"))
        adjustments = case.get("netCashPerShare") or 0
        if not all(isinstance(x, (int, float)) and isfinite(x) for x in (metric, multiple, reported, adjustments)):
            raise ValueError(f"Missing valuation arithmetic: {thesis['ticker']} {name}")
        if not isclose(metric * multiple + adjustments, reported, rel_tol=.003, abs_tol=.05):
            raise ValueError(f"Valuation arithmetic mismatch: {thesis['ticker']} {name}")
        if method not in {"COMMON_EPS_PE", "COMMON_FCF_PER_SHARE", "EV_PER_SHARE_TO_COMMON"}:
            raise ValueError(f"Unknown valuation method: {method}")
        terminal = metric * multiple if method != "EV_PER_SHARE_TO_COMMON" else reported
        corrections.append({"case": name, "original": reported, "corrected": terminal,
                            "method": method, "originalAdjustment": adjustments})
        out[name] = {**case, "impliedPrice": terminal,
                     "netCashPerShare": adjustments if method == "EV_PER_SHARE_TO_COMMON" else 0.0}
    return out, corrections


def payment_schedule(case: dict, horizon: int) -> tuple[list, list]:
    """Honor recorded payout months. Otherwise prorate the cumulative amount to each interval."""
    full = case["cumulativeDistributionsPerShare"]
    if "distributionSchedule" in case:
        explicit = case["distributionSchedule"]
        months, amounts = [p["month"] for p in explicit], [p["amount"] for p in explicit]
        if (any(not isfinite(x) or x < 0 for x in amounts)
                or any(not isinstance(t, (int, float)) or not 0 < t <= horizon for t in months)
                or any(b <= a for a, b in zip(months, months[1:]))
                or not isclose(sum(amounts), full, abs_tol=1e-8)):
            raise ValueError("Distribution schedule conflicts with declared horizon or amount")
        if not months or months[-1] < horizon:
            months.append(horizon)
            amounts.append(0.0)
        return months, amounts
    months = [*range(12, horizon, 12), horizon]
    return months, [full * (end - start) / horizon for start, end in zip([0, *months[:-1]], months, strict=True)]


def price_for_hurdle(ticker, price, end, payouts, as_of, months, hurdle):
    """Entry price equating this dated cash-flow path to a same-horizon after-tax return."""
    from research.integrated_decision_tool_v1.codex_paired_review import net

    if not isfinite(hurdle) or hurdle <= -1:
        raise ValueError("Hurdle must be a finite return above total loss")
    low, high = 0.0, price + end + sum(payouts)
    if end == 0 and not any(payouts):
        return 0.0
    while net(ticker, high, end, payouts, as_of, payment_months=months) >= hurdle:
        high *= 2
    for _ in range(48):
        middle = (high + low) / 2
        if net(ticker, middle, end, payouts, as_of, payment_months=months) >= hurdle:
            low = middle
        else:
            high = middle
    return round(low, 4)


def stress_paths(matched: dict, event: dict, as_of: str, *, price_only: bool = False) -> dict:
    """Reprice one dated, hypothetical joint event, applying revisions to the original base once."""
    from research.integrated_decision_tool_v1.codex_paired_review import net

    out = {**matched, "assets": {}}
    for ticker, revision in event["assets"].items():
        original = matched["assets"][ticker]
        move = revision["quoteMove"]
        if not isfinite(move) or move <= -1:
            raise ValueError(f"{ticker}: invalid stressed quote")
        entry = original["price"] * (1 + move)
        paths = {}
        for horizon, path in original["paths"].items():
            if path["basis"] == "DIAGNOSTIC_FLAT_EXTENSION" or "base" not in path.get("cashFlows", {}):
                continue
            end, payouts = path["cashFlows"]["base"]
            months = (path.get("paymentMonths", {}).get("base")
                      or [*range(12, int(horizon), 12), int(horizon)])
            flows, irr, value_change = {}, {}, {}
            old_return = path["netAnnualIRR"]["base"]
            for case in CASES:
                row = revision["revisions"][case]
                metric, multiple, payout = (row[k] for k in ("metric", "multiple", "payout"))
                if any(not isfinite(x) or x <= -1 for x in (metric, multiple, payout)):
                    raise ValueError(f"{ticker}: invalid stressed revision")
                if price_only:
                    metric = multiple = payout = 0
                changed = [end * (1 + metric) * (1 + multiple), [x * (1 + payout) for x in payouts]]
                flows[case] = changed
                irr[case] = net(ticker, entry, *changed, as_of, payment_months=months)
                value_change[case] = (price_for_hurdle(ticker, original["price"], *changed, as_of, months, old_return)
                                      / original["price"] - 1)
            if not irr["bear"] <= irr["base"] <= irr["bull"] or revision["review"] not in {"SCOPED", "UNRESOLVED"}:
                raise ValueError(f"{ticker}: joint cash-flow cases must be ordered and review status explicit")
            lo, hi = value_change["bear"], value_change["bull"]
            if revision["review"] == "UNRESOLVED":
                classification = "UNRESOLVED"
            elif move >= 0:
                classification = "NOT_A_PRICE_DECLINE"
            elif lo >= -1e-8:
                classification = "VALUE_MAINTAINED_OR_UP"
            elif lo > move:
                classification = "PRICE_FELL_MORE"
            elif hi < move:
                classification = "VALUE_FELL_MORE"
            else:
                classification = "UNRESOLVED"
            paths[horizon] = {"basis": "HYPOTHETICAL_EVENT", "cashFlows": flows,
                              "paymentMonths": dict.fromkeys(CASES, months), "netAnnualIRR": irr,
                              "entryValueChangeAtOriginalHurdle": value_change, "priceValueState": classification}
        if not paths:
            raise ValueError(f"{ticker}: event requires an eligible starting valuation path")
        out["assets"][ticker] = {**original, "price": entry, "paths": paths}
    for ticker, changes in event["cashRateChange"].items():
        original = matched["assets"][ticker]
        if ticker not in {"CASH_KRW", "CASH_USD"} or set(changes) != set(CASES) or not all(map(isfinite, changes.values())):
            raise ValueError("Invalid event cash rate revisions")
        out["assets"][ticker] = {**original, "paths": {
            h: {**path, "netAnnualIRR": {
                c: path["netAnnualIRR"]["base"] + (0 if price_only else changes[c]) for c in CASES}}
            for h, path in original["paths"].items()
        }}
    return out


def matched_cases(m: dict, theses: dict, closes: dict) -> dict:
    """Price the retained cash-flow paths on shared dates and portfolio.py's research cost basis."""
    spec = m["integratedReview"]
    with (ROOT / m["inputs"]["commonValuations"]).open() as f:
        archive = json.load(f)
    if archive["asOf"] > m["asOf"]:
        raise ValueError("Future common valuation assumptions")
    sys_path = str(ROOT)
    import sys
    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    from research.integrated_decision_tool_v1.codex_paired_review import net
    from research.integrated_decision_tool_v1.discovery import market_region
    result = {}
    for t in sorted(theses.keys() | archive["netAnnualIRR24m"].keys()):
        market = market_region(t)
        quote = closes.get(t) or {}
        quote_day = spec["quoteDates"][market]
        row = {"price": quote.get("close"), "priceDate": quote.get("date"), "currency": "KRW" if market == "KR" else "USD",
               "market": market, "paths": {}}
        result[t] = row
        if t in {"CASH_KRW", "CASH_USD"}:
            cash_horizons = (6, 12, 18, 24, 36, 48, 60) if spec.get("economicReview") else (24,)
            for horizon in cash_horizons:
                row["paths"][str(horizon)] = {"basis": "RETAINED_AFTER_TAX_CASH_RATE",
                                             "netAnnualIRR": archive["netAnnualIRR24m"][t]}
            continue
        if quote.get("date") != quote_day or not quote.get("close") or quote.get("currency") != row["currency"]:
            row["unavailable"] = "NO_MATCHING_QUOTE"
            continue
        th = theses.get(t) or {}
        method = spec.get("valuationMethods", {}).get(t)
        grid, corrections = equity_values(th, {s["name"]: s for s in th.get("scenarioGrid") or []}, method)
        if corrections:
            row["valuationCorrections"] = corrections
        for months in (6, 12, 18, 24, 36, 48, 60):
            extra = th.get("additionalHorizonScenarios", {}).get(str(months))
            current_grid = grid
            current_method = method
            current_multiple = (th.get("currentImplied") or {}).get("impliedMultiple")
            if extra and not any(case.get("horizonMonths") == months for case in grid.values()):
                basis = th.get("additionalHorizonBases", {}).get(str(months), {})
                current_method = basis.get("valuationMethod", method)
                current_multiple = basis.get("currentMultiple", current_multiple)
                current_grid, extra_corrections = equity_values(th, {s["name"]: s for s in extra}, current_method)
                if extra_corrections:
                    row.setdefault("valuationCorrections", []).extend(extra_corrections)
            valid = all(s in current_grid and current_grid[s].get("horizonMonths") == months
                        and isinstance(current_grid[s].get("impliedPrice"), (float, int))
                        and current_grid[s]["impliedPrice"] >= 0
                        and isinstance(current_grid[s].get("cumulativeDistributionsPerShare"), (float, int))
                        and current_grid[s]["cumulativeDistributionsPerShare"] >= 0 for s in CASES)
            if valid:
                schedules = {s: payment_schedule(current_grid[s], months) for s in CASES}
                flows = {s: [current_grid[s]["impliedPrice"], schedules[s][1]] for s in CASES}
                if current_method and isinstance(current_multiple, (float, int)) and current_multiple > 0:
                    base = current_grid["base"]
                    unchanged = base["metricValue"] * min(current_multiple, base["multiple"]) + base["netCashPerShare"]
                    if unchanged >= 0:
                        flows["noRerating"] = [unchanged, flows["base"][1]]
                        schedules["noRerating"] = schedules["base"]
                row["paths"][str(months)] = {"basis": "NATIVE_HORIZON" if current_grid is grid else "UNDERWRITTEN_INTERIM",
                                              "cashFlows": flows,
                                              "paymentMonths": {s: v[0] for s, v in schedules.items()}}
        for months, path in (archive.get("horizonPaths", {}).get(t) or {}).items():
            if months in row["paths"]:
                continue
            row["paths"][months] = path
        archive_case = archive["caseInputs"].get(t)
        if archive_case:
            basis = archive["basis"][t]
            bridge = basis.get("horizonBridge", "")
            quality = ("DIAGNOSTIC_FLAT_EXTENSION" if bridge.startswith("Held the old 12-month") else
                       "RECONCILED_MATCHED_PATH" if not bridge or bridge == "Original 24-month path" else "EXPLICIT_BRIDGE")
            kept = {"basis": quality, "provenance": basis,
                    "cashFlows": {s: v for s, v in archive_case.items() if len(v[1]) == 2 and v[0] >= 0}}
            use_archive = (not spec.get("canonical") or not row["paths"].get("24")
                           or t in spec.get("acceptedArchivePaths", []))
            if use_archive:
                if spec.get("canonical") and "24" in row["paths"]:
                    row["other24mPath"] = row["paths"]["24"]
                row["paths"]["24"] = kept
            else:
                row["other24mPath"] = kept
                if t == "BKNG" and "alternativeEPSDenominator" in kept["cashFlows"]:
                    term = grid["base"]["metricValue"] * 12.6
                    row["paths"]["24"]["cashFlows"]["alternativeEPSDenominator"] = [term, kept["cashFlows"]["base"][1]]
        cases_by_period = list(row["paths"].items())
        if "other24mPath" in row:
            cases_by_period.append(("24", row["other24mPath"]))
        for period, path in cases_by_period:
            payment = path.get("paymentMonths", {})
            path["netAnnualIRR"] = {
                s: net(t, quote["close"], end, payouts, m["asOf"], payment_months=payment.get(s) or
                       [*range(12, int(period), 12), int(period)]) for s, (end, payouts) in path["cashFlows"].items()}
    for ticker, row in result.items():
        alternatives = [*ETF[row["market"]], "CASH_KRW" if row["market"] == "KR" else "CASH_USD"]
        if ticker in alternatives:
            continue
        for months, path in row["paths"].items():
            flows = path.get("cashFlows", {})
            if not flows or path["basis"] == "DIAGNOSTIC_FLAT_EXTENSION":
                continue
            period = int(months)
            hurdle = max((result.get(symbol, {}).get("paths", {}).get(months, {})
                          .get("netAnnualIRR", {}).get("base", -1) for symbol in alternatives), default=-1)
            if hurdle <= -1 or (not spec.get("economicReview") and period != spec["comparisonMonths"]):
                continue
            path["breakEvenVsBestAlternative"] = {}
            for case in ("base", "noRerating", "alternativeEPSDenominator"):
                if case not in flows:
                    continue
                exit_value, payouts = flows[case]
                payments = path.get("paymentMonths", {}).get(case) or [*range(12, period, 12), period]
                path["breakEvenVsBestAlternative"][case] = price_for_hurdle(
                    ticker, row["price"], exit_value, payouts, m["asOf"], payments, hurdle)
    return {"evidence": "AFTER_TAX_SCENARIOS_NOT_PROBABILITY_WEIGHTED", "quoteDates": spec["quoteDates"],
            "fx": "local currency; constant FX within a market; no diversification benefit assumed across KRW/USD",
            "tax": {"KR": {"capitalGains": 0, "income": .154}, "US": {"capitalGains": .22, "income": .15},
                    "note": "research marginal rates; no exemptions or loss offset; dated costs from portfolio.cost_rates"},
            "commonMonths": spec["comparisonMonths"], "assets": result}


def matched_etf_consistency(matched: dict, funds: dict) -> list[dict]:
    """Compare pre-investor-tax, same-period total wealth under each common scenario label."""
    months = str(matched["commonMonths"])
    assets = matched["assets"]
    aliases = funds.get("issuerAliases", {})

    def eligible(ticker):
        issuer = aliases.get(ticker, ticker)
        asset = assets.get(ticker) or assets.get(issuer) or {}
        path = asset.get("paths", {}).get(months, {})
        if not asset.get("price") or path.get("basis") == "DIAGNOSTIC_FLAT_EXTENSION":
            return None
        flows = path.get("cashFlows", {})
        return ({case: (flows[case][0] + sum(flows[case][1])) / asset["price"] - 1 for case in CASES}
                if all(case in flows for case in CASES) else None)

    out = []
    for ticker in (*ETF["KR"], *ETF["US"]):
        fund = funds.get("funds", {}).get(ticker, {})
        reference = eligible(ticker)
        if not reference:
            continue
        holdings = [{"ticker": t, "weight": w, "return": path}
                    for t, w in sorted(fund.get("issuerWeights", {}).items()) if (path := eligible(t))]
        coverage = sum(line["weight"] for line in holdings)
        contributions = {case: sum(line["weight"] * line["return"][case] for line in holdings) for case in CASES}
        out.append({"ticker": ticker, "months": int(months), "holdingsDate": fund.get("holdingsDate"),
                    "coveredWeight": coverage, "fundReturns": reference, "coveredContributions": contributions,
                    "unmodeledWeight": 1 - coverage, "constituents": holdings,
                    "requiredRemainderReturn": ({c: (reference[c] - contributions[c]) / (1 - coverage) for c in CASES}
                                                if coverage and coverage < 1 else None),
                    "fundAnnualisedIfRemainder": {str(rate): (1 + contributions["base"] +
                        (1 - coverage) * ((1 + rate) ** (int(months) / 12) - 1)) ** (12 / int(months)) - 1
                        for rate in (0, .06, .12)} if coverage else None,
                    "method": "initial weights, gross terminal wealth plus distributions held in cash; "
                              "unknown composition and future index changes remain in the remainder"})
    return out


# ---------------------------------------------------------------- common valuation basis and arm attribution
# Observable inputs are fixed once (valuation-basis-*.json); every arm's view of the future is its own. A multiple is
# computed from the basis, never restated by an analysis, so "today's multiple" cannot differ between two arms.
MATERIAL_RETURN = 0.02  # 2pp of horizon total return: below this a component difference is not a driver
FACTORS = ("metric", "multiple", "other")


def basis_company(basis: dict, ticker: str) -> dict | None:
    return (basis or {}).get("companies", {}).get(ticker)


def net_cash_per_share(company: dict) -> float | None:
    nc, shares = company.get("netCash", {}), company.get("netCash", {}).get("perShareShares") or company.get("shares", {})
    if nc.get("status") != "VERIFIED" or not isinstance(nc.get("value"), (int, float)) or not shares.get("value"):
        return None
    return nc["value"] / shares["value"]


def basis_multiples(company: dict) -> dict:
    """Today's multiples on each VERIFIED basis metric: P/E on the price, and ex-cash P/E on price less net cash."""
    price = company["price"]["close"]
    ncps = net_cash_per_share(company)
    out = {}
    for m in company.get("metrics", []):
        if m.get("status") != "VERIFIED" or not isinstance(m.get("value"), (int, float)) or m["value"] <= 0:
            out[m["id"]] = {"status": m.get("status"), "pe": None, "exCashPe": None, "period": m.get("period")}
            continue
        out[m["id"]] = {"status": "VERIFIED", "metricValue": m["value"], "period": m["period"],
                        "pe": price / m["value"],
                        "exCashPe": (price - ncps) / m["value"] if ncps is not None else None,
                        "netCashPerShare": ncps}
    return out


def case_other(case: dict) -> float:
    """Everything in a scenario's terminal value that is not metric x multiple: bridge plus distributions."""
    return (case["impliedPrice"] - case["metricValue"] * case["multiple"]
            + (case.get("cumulativeDistributionsPerShare") or 0))


def case_return(metric: float, multiple: float, other: float, price: float) -> float:
    return (metric * multiple + other) / price - 1


def hold_multiple_return(case: dict, company: dict) -> dict:
    """The case's own terminal metric at TODAY's multiple on the same definition (no re-rating), plus its
    distributions. Requires the case to name a VERIFIED basis metric; anything else is not comparable."""
    mid = case.get("basisMetric")
    today = basis_multiples(company).get(mid) if mid else None
    if not today or today.get("pe") is None:
        return {"status": "NOT_COMPARABLE", "basisMetric": mid,
                "reason": "no VERIFIED basis metric named" if not today else f"basis metric {today.get('status')}"}
    price = company["price"]["close"]
    dist = case.get("cumulativeDistributionsPerShare") or 0
    bridge = case["impliedPrice"] - case["metricValue"] * case["multiple"]
    # A case that adds terminal net cash to metric x multiple is using an ex-cash multiple; holding "today's
    # multiple" then means today's EX-CASH multiple. Adding net cash to a plain P/E would count the cash twice.
    if abs(bridge) > 1e-9 * max(1.0, abs(case["impliedPrice"])):
        ref, kind = today.get("exCashPe"), "EX_CASH_PE"
        if ref is None:
            return {"status": "NOT_COMPARABLE", "basisMetric": mid, "reason": "case adds net cash but the basis has "
                    "no verified net cash for an ex-cash multiple"}
        hold = (case["metricValue"] * ref + bridge + dist) / price - 1
        nc = (company.get("netCash") or {}).get("value")
        if isinstance(nc, (int, float)) and nc <= 0 < bridge:
            kind = "EX_CASH_PE_BRIDGE_SIGN_CONFLICT"  # adds net cash to a company that has net debt
    else:
        ref, kind = today["pe"], "PE"
        hold = (case["metricValue"] * ref + dist) / price - 1
    full = case_return(case["metricValue"], case["multiple"], case_other(case), price)
    return {"status": "COMPUTED", "basisMetric": mid, "todayMultipleKind": kind, "todayMultiple": ref,
            "multipleChangeVsToday": case["multiple"] / ref - 1, "terminalBridge": bridge,
            "holdMultipleReturn": hold, "caseReturn": full, "reratingReturn": full - hold}


def shapley(g: dict, k: dict, price: float) -> dict:
    """Exact Shapley split of r(K) - r(G) over metric, multiple and other (bridge + distributions)."""
    from itertools import permutations
    contrib = dict.fromkeys(FACTORS, 0.0)
    orders = list(permutations(FACTORS))
    for order in orders:
        cur = dict(g)
        before = case_return(cur["metric"], cur["multiple"], cur["other"], price)
        for f in order:
            cur[f] = k[f]
            after = case_return(cur["metric"], cur["multiple"], cur["other"], price)
            contrib[f] += (after - before) / len(orders)
            before = after
    return contrib


def _cases(analysis: dict) -> dict:
    return {c["name"]: c for c in analysis.get("scenarioGrid") or [] if isinstance(c, dict) and "name" in c}


def _definition(case: dict) -> tuple:
    """Same basis metric over the 12 months ending at the same horizon end. The contract fixes the period, so the
    horizon is compared, not the wording of metricPeriod (which is kept beside the result for review)."""
    if case.get("basisMetricBy") == "REVIEWER":
        return (case.get("basisMetric"),)
    return (case.get("basisMetric"), case.get("horizonMonths"))


def explain_pair(g: dict, k: dict, company: dict | None = None, repeats: dict | None = None,
                 reviewed_basis: dict | None = None) -> dict:
    """Why two arms differ, split into the causes STEP 2 separates. Figures, not the arms' own account of them.

    g, k: analysis dicts of the same ticker, date and price. repeats: optional {"G": [base returns], "K": [...]} from
    repeated runs of the same arm; without them run variance is UNMEASURED and no difference is attributed to research.
    """
    price = (k.get("priceRef") or {}).get("close")
    if price is None or price != (g.get("priceRef") or {}).get("close"):
        raise ValueError("arms must be priced on the same close")
    gc, kc = _cases(g), _cases(k)
    if reviewed_basis:  # records written before basisMetric existed: a reviewer reads the definition from the text
        for cases in (gc, kc):
            for name, case in cases.items():
                if name in reviewed_basis and case.get("basisMetric") is None:
                    cases[name] = {**case, "basisMetric": reviewed_basis[name], "basisMetricBy": "REVIEWER"}
    out = {"ticker": k.get("ticker"), "status": {"G": g.get("status"), "K": k.get("status")},
           "statusDiffers": g.get("status") != k.get("status"), "cases": {}, "drivers": []}
    for name in ("bear", "base", "bull"):
        if name not in gc or name not in kc:
            continue
        a, b = gc[name], kc[name]
        rg = case_return(a["metricValue"], a["multiple"], case_other(a), price)
        rk = case_return(b["metricValue"], b["multiple"], case_other(b), price)
        same_def = _definition(a) == _definition(b) and a.get("basisMetric") is not None
        row = {"returnG": rg, "returnK": rk, "difference": rk - rg,
               "definition": "SAME_BASIS_METRIC" if same_def else (
                   "DIFFERENT_BASIS_METRIC" if a.get("basisMetric") and b.get("basisMetric") else "UNDECLARED"),
               "definitionG": _definition(a), "definitionK": _definition(b),
               "periodText": {"G": a.get("metricPeriod"), "K": b.get("metricPeriod")}}
        if same_def:
            row["components"] = shapley({"metric": a["metricValue"], "multiple": a["multiple"], "other": case_other(a)},
                                        {"metric": b["metricValue"], "multiple": b["multiple"], "other": case_other(b)},
                                        price)
        if company:
            row["holdMultiple"] = {"G": hold_multiple_return(a, company), "K": hold_multiple_return(b, company)}
        out["cases"][name] = row
    base = out["cases"].get("base")
    drivers = out["drivers"]
    if base:
        if base["definition"] != "SAME_BASIS_METRIC":
            drivers.append({"cause": "DEFINITION_MISMATCH", "detail": "terminal metrics are not on one declared basis "
                            "metric; the return gap cannot be split into earnings and multiple"})
        else:
            comp = base["components"]
            if abs(comp["metric"]) >= MATERIAL_RETURN:
                drivers.append({"cause": "EARNINGS_OUTLOOK", "return": comp["metric"]})
            if abs(comp["multiple"]) >= MATERIAL_RETURN:
                drivers.append({"cause": "VALUATION_MULTIPLE", "return": comp["multiple"]})
            if abs(comp["other"]) >= MATERIAL_RETURN:
                drivers.append({"cause": "CASH_BRIDGE_AND_DISTRIBUTIONS", "return": comp["other"]})
    bear = out["cases"].get("bear")
    if bear and abs(bear["difference"]) >= MATERIAL_RETURN:
        drivers.append({"cause": "DOWNSIDE_RISK_VIEW", "return": bear["difference"]})
    if (g.get("bestHorizonMonths") != k.get("bestHorizonMonths")
            or g.get("cyclePosition") != k.get("cyclePosition")):
        drivers.append({"cause": "DURATION_OR_CYCLE_VIEW",
                        "detail": {"bestHorizonMonths": [g.get("bestHorizonMonths"), k.get("bestHorizonMonths")],
                                   "cyclePosition": [g.get("cyclePosition"), k.get("cyclePosition")]}})
    src = {arm: {s.get("url") for s in a.get("sources") or [] if isinstance(s, dict) and s.get("url")}
           for arm, a in (("G", g), ("K", k))}
    out["facts"] = {"sourcesOnlyG": len(src["G"] - src["K"]), "sourcesOnlyK": len(src["K"] - src["G"]),
                    "sharedSources": len(src["G"] & src["K"])}
    if src["G"] ^ src["K"]:
        drivers.append({"cause": "DIFFERENT_FACTS_READ", "detail": out["facts"],
                        "note": "a source read by one arm only; whether it moved a number is read from the components"})
    fal = {arm: len(a.get("falsifiers") or []) for arm, a in (("G", g), ("K", k))}
    out["falsifiers"] = fal
    if repeats and all(len(repeats.get(arm) or []) >= 2 for arm in ("G", "K")):
        spread = max(max(v) - min(v) for v in (repeats["G"], repeats["K"]))
        out["runVariance"] = {"status": "MEASURED", "maxWithinArmRange": spread}
        if base and abs(base["difference"]) <= spread:
            drivers.append({"cause": "WITHIN_RUN_VARIANCE", "detail": "the G-K gap is inside the spread of repeated "
                            "runs of one arm; no cause is assigned"})
    else:
        out["runVariance"] = {"status": "UNMEASURED", "detail": "one run per arm; a difference may be run variance"}
    return out


def run_state(record: dict | None) -> dict:
    """NOT_RUN (no record), RUN_FAILED (unparsed, invalid or erroring record) or VALID; never a judgment."""
    if record is None:
        return {"state": "NOT_RUN"}
    a = record.get("analysis") or {}
    if "parseError" in a or record.get("errors") or not record.get("valid", False):
        return {"state": "RUN_FAILED", "errors": (record.get("errors") or [a.get("parseError")])[:5]}
    return {"state": "VALID"}


def _packet_without_knowledge(record: dict) -> str:
    pkt = {k: v for k, v in (record.get("packet") or {}).items() if k != "applicableKnowledge"}
    return json.dumps(pkt, sort_keys=True, ensure_ascii=False)


def pair_eligibility(g: dict | None, k: dict | None) -> dict:
    """A pair enters the research-knowledge comparison only if both runs are valid and were made on the same date,
    common facts, prompt, model, budget and price, with the research cards as the only packet difference."""
    reasons = []
    states = {"G": run_state(g)["state"], "K": run_state(k)["state"]}
    for arm, st in states.items():
        if st != "VALID":
            reasons.append(f"{arm}_{st}")
    if reasons:
        return {"eligible": False, "reasons": reasons, "runStates": states}
    checks = {
        "asOf": (g.get("asOf"), k.get("asOf")),
        "commonFactsSha256": (g.get("commonFactsSha256"), k.get("commonFactsSha256")),
        "promptSha256": (g.get("promptSha256"), k.get("promptSha256")),
        "promptVersion": (g.get("promptVersion"), k.get("promptVersion")),
        "model": (g.get("model"), k.get("model")),
        "budget": tuple(json.dumps(((r.get("packet") or {}).get("commonFacts") or {}).get("comparativeBudget"),
                                   sort_keys=True) for r in (g, k)),
        "price": tuple(((r.get("analysis") or {}).get("priceRef") or {}).get("close") for r in (g, k)),
    }
    for name, (a, b) in checks.items():
        if a is None or b is None:
            reasons.append(f"{name.upper()}_UNRECORDED")
        elif a != b:
            reasons.append(f"{name.upper()}_DIFFERS")
    if _packet_without_knowledge(g) != _packet_without_knowledge(k):
        reasons.append("PACKET_DIFFERS_BEYOND_RESEARCH_CARDS")
    if (g.get("packet") or {}).get("applicableKnowledge"):
        reasons.append("G_PACKET_CARRIES_RESEARCH_CARDS")
    if not (k.get("packet") or {}).get("applicableKnowledge"):
        reasons.append("K_PACKET_HAS_NO_RESEARCH_CARDS")
    return {"eligible": not reasons, "reasons": reasons, "runStates": states}


def forecast_accuracy(g_case: dict, k_case: dict, realised: float | None) -> dict:
    """Accuracy is scored only against a realised basis metric for the scenario's own period, never against the
    other arm. Until the period closes the answer is UNSCORED_UNTIL_REALISED."""
    if realised is None:
        return {"status": "UNSCORED_UNTIL_REALISED"}
    if g_case.get("basisMetric") != k_case.get("basisMetric") or g_case.get("basisMetric") is None:
        return {"status": "NOT_SCORABLE", "reason": "arms forecast different basis metrics"}
    eg, ek = abs(g_case["metricValue"] - realised), abs(k_case["metricValue"] - realised)
    return {"status": "SCORED", "realised": realised, "absErrorG": eg, "absErrorK": ek,
            "closer": "K" if ek < eg else "G" if eg < ek else "TIE"}


def repeat_sample(tickers: list[str], fraction: float, salt: str) -> list[str]:
    """A fixed subset for repeated runs, chosen by a salted hash before any result is seen (not by disagreement)."""
    import hashlib
    if not 0 < fraction <= 1:
        raise ValueError("fraction must lie in (0, 1]")
    ranked = sorted(tickers, key=lambda t: hashlib.sha256(f"{salt}:{t}".encode()).hexdigest())
    n = max(1, round(len(ranked) * fraction)) if ranked else 0
    return sorted(ranked[:n])


def collect_repeats(records: dict, ticker: str, n: int) -> dict:
    """Base-case returns of the main run and of repeat folders <dir>-r1..rn, valid runs only."""
    out = {}
    for arm, d in records.items():
        vals = []
        for folder in [d] + [d.parent / f"{d.name}-r{i}" for i in range(1, n + 1)]:
            f = folder / f"{ticker}.json"
            if not f.exists():
                continue
            rec = json.loads(f.read_text())
            if run_state(rec)["state"] != "VALID":
                continue
            base = _cases(rec["analysis"]).get("base")
            price = (rec["analysis"].get("priceRef") or {}).get("close")
            if base and price:
                vals.append(case_return(base["metricValue"], base["multiple"], case_other(base), price))
        out[arm] = vals
    return out


def _arm_view(a: dict, company: dict | None) -> dict:
    price = (a.get("priceRef") or {}).get("close")
    cases = {}
    for name, c in _cases(a).items():
        try:
            row = {"return": case_return(c["metricValue"], c["multiple"], case_other(c), price),
                   "metricValue": c["metricValue"], "multiple": c["multiple"], "basisMetric": c.get("basisMetric"),
                   "metricPeriod": c.get("metricPeriod")}
        except (KeyError, TypeError):
            row = {"return": None}
        if company:
            row["holdMultiple"] = hold_multiple_return(c, company)
        cases[name] = row
    conds = a.get("conditions") or []
    base_hold = (cases.get("base") or {}).get("holdMultiple") or {}
    comparable = base_hold.get("status") == "COMPUTED" and not base_hold.get("todayMultipleKind", "").endswith(
        "CONFLICT")
    if not comparable:  # the analyst's own scenario numbers stay, labelled; no common-basis return is produced
        for row in cases.values():
            row["returnLabel"] = "ANALYST_SCENARIO_ONLY_NOT_ON_COMMON_BASIS"
    return {"runState": "VALID", "comparableOnCommonBasis": comparable,
            "status": a.get("status"), "horizon": a.get("horizon"), "bestHorizonMonths": a.get("bestHorizonMonths"),
            "cyclePosition": a.get("cyclePosition"), "cases": cases,
            "openFactChecks": sum(1 for c in conds if isinstance(c, dict) and c.get("type") == "FACT_VERIFICATION"),
            "futureEvents": sum(1 for c in conds if isinstance(c, dict) and c.get("type") == "FUTURE_EVENT"),
            "falsifiers": a.get("falsifiers"), "nextEvent": a.get("nextEvent"),
            "economicForecasts": (a.get("economicReasoning") or {}).get("forecasts")}


def qgk_report(cfg: dict) -> dict:
    """Per-name Q/G/K decisions, the cause of every G-K difference, research credit by channel, and the three
    books under one fixed allocation rule. cfg is the manifest's "qgk" block with paths resolved from ROOT.

    Only ELIGIBLE pairs (both runs valid, same date, facts, prompt, model, budget and price, research cards the only
    packet difference) enter the research-knowledge comparison. A name whose AI run is missing or failed keeps the
    quant decision in that arm and is reported as AI_NOT_AVAILABLE, never as a judgment."""
    alloc = _load("idt_allocate_for_qgk", HERE / "allocate.py")
    know = _load("idt_knowledge_for_qgk", HERE / "knowledge.py")
    basis = json.loads((ROOT / cfg["valuationBasis"]).read_text()) if cfg.get("valuationBasis") else None
    quant = json.loads((ROOT / cfg["quantCandidates"]).read_text())
    rec_dir = {arm: ROOT / cfg["records"][arm] for arm in ("G", "K")}
    plan = cfg.get("repeatPlan") or {}
    sample = repeat_sample([c["ticker"] for c in quant["candidates"]], plan["fraction"], plan["salt"]) \
        if plan.get("fraction") else []
    names, books_in, industries = [], {}, {}
    for c in quant["candidates"]:
        t = c["ticker"]
        industries[t] = c.get("industry")
        recs = {}
        for arm, d in rec_dir.items():
            f = d / f"{t}.json"
            recs[arm] = json.loads(f.read_text()) if f.exists() else None
        company = basis_company(basis, t)
        verified = company and any(v.get("pe") for v in basis_multiples(company).values())
        row = {"ticker": t, "region": "KR" if t.endswith(".KS") else "US", "quant": c,
               "valuationBasis": "VERIFIED" if verified else ("NO_VERIFIED_METRIC" if company else "ABSENT")}
        gates = {}
        for arm in ("G", "K"):
            st = run_state(recs[arm])
            row[arm] = (_arm_view(recs[arm]["analysis"], company) if st["state"] == "VALID"
                        else {"runState": st["state"], **({"errors": st["errors"]} if "errors" in st else {})})
            gates[arm] = alloc.inclusion_gate(row[arm])
        row["actions"] = {"Q": alloc.qgk_action(c["status"], None)}
        for arm in ("G", "K"):
            row["actions"][arm] = alloc.qgk_action(c["status"], row[arm].get("status"),
                                                   run_state=row[arm]["runState"], gate=gates[arm])
        elig = pair_eligibility(recs["G"], recs["K"])
        row["pair"] = elig
        if elig["eligible"]:
            reps = collect_repeats(rec_dir, t, plan.get("repeats", 0)) if t in sample else None
            ex = explain_pair(recs["G"]["analysis"], recs["K"]["analysis"], company, reps)
            row["difference"] = ex
            row["knowledgeEffect"] = {
                "outlookChange": know.credit(recs["K"]["analysis"].get("knowledgeApplied"), ex),
                "accuracy": {name: forecast_accuracy(*(_cases(recs[a]["analysis"]).get(name, {}) for a in ("G", "K")),
                                                     None) for name in ("bear", "base", "bull")},
                "note": "outlookChange says which research channel moved the forecast; accuracy is scored only when "
                        "the forecast period has a realised basis metric"}
        names.append(row)
        books_in.setdefault(row["region"], []).append(
            {"ticker": t, "quantStatus": c["status"],
             **{arm: row[arm].get("status") for arm in ("G", "K")},
             **{arm + "Run": row[arm]["runState"] for arm in ("G", "K")},
             **{arm + "Gate": gates[arm] for arm in ("G", "K")}})
    prices = {t: v["close"] for t, v in json.loads((ROOT / cfg["prices"]).read_text())["closes"].items()}
    funds = json.loads((ROOT / cfg["fundWeights"]).read_text()) if cfg.get("fundWeights") else None
    if funds and "funds" in funds:  # the shared reference-fund file: issuer weights of the known holdings
        funds = {etf: v.get("issuerWeights") or {} for etf, v in funds["funds"].items()}
    cov = json.loads((ROOT / cfg["covariance"]).read_text()) if cfg.get("covariance") else None
    books = {reg: alloc.qgk_books(rows, etf=cfg["etf"][reg], active_share=cfg["activeShare"][reg],
                                  capital=cfg["capital"][reg], prices=prices, as_of=cfg["asOf"], region=reg,
                                  industries=industries, fund_weights=funds, cov=(cov or {}).get(reg))
             for reg, rows in books_in.items() if cfg.get("activeShare", {}).get(reg) is not None}
    count = {"names": len(names), "eligiblePairs": sum(r["pair"]["eligible"] for r in names),
             "runStates": {arm: {st: sum(r[arm]["runState"] == st for r in names)
                                 for st in ("VALID", "RUN_FAILED", "NOT_RUN")} for arm in ("G", "K")},
             "withoutVerifiedValuationBasis": sorted(r["ticker"] for r in names if r["valuationBasis"] != "VERIFIED")}
    return {"schema": "qgk-report-v2", "asOf": cfg["asOf"], "quantModel": quant.get("model"),
            "quantSource": quant.get("source"), "summary": count, "repeatSample": sample, "names": names,
            "books": books,
            "rule": "Q follows the quant model; G and K revise it only on a decisive verdict (allocate.qgk_action); "
                    "a SUPPORT outside the quant selection is held only when allocate.inclusion_gate passes; "
                    "DATA_BLOCKED holds the name back as a data issue, not an economic exclusion; one fixed "
                    "ETF/direct split per region for all arms; research is credited only where its channel moved, "
                    "only on eligible pairs, and only as a candidate until run variance is measured"}


def run(manifest: Path) -> dict:
    m = json.loads(manifest.read_text())
    global DEC
    dec = _load("idt_decide_cmp", HERE / "decide.py")
    DEC = dec
    dec.FACTS.clear()
    facts_day = m["asOf"] if m.get("integratedReview", {}).get("canonical") else None
    dec.FACTS.update(dec.load_facts(ROOT / m["inputs"]["factChecks"] if m["inputs"].get("factChecks") else None, facts_day))
    idx = dec.load_theses(m)
    rows = {r["ticker"]: r for r in json.loads((ROOT / m["output"] / "decisions.json").read_text())["rows"]}
    closes = json.loads((ROOT / m["inputs"]["prices"]).read_text())["closes"]
    groups = {}
    for g, (region, members, driver) in PEERS.items():
        regions = ("KR", "US") if region == "ALL" else (region,)
        etfs = [summary(t, idx.get(t), rows.get(t), closes) for r in regions for t in ETF[r]]
        groups[g] = {"driver": driver, "members": [summary(t, idx.get(t), rows.get(t), closes) for t in members],
                     "etf": etfs}
    funds = json.loads((ROOT / m["inputs"]["referenceFunds"]).read_text()) if m["inputs"].get("referenceFunds") else {}
    lt = [x for e in ("069500.KS", "SPY", "QQQ", "SPMO")
          if (x := look_through(e, summary(e, idx.get(e), rows.get(e), closes), idx, rows, closes, funds))]
    flags = {t: f for t, th in idx.items() if th.get("scenarioGrid")
             and (f := valuation_flags({g["name"]: g for g in th["scenarioGrid"]}))}
    matched = matched_cases(m, idx, closes) if m.get("integratedReview") else None
    return {"schema": "peer-comparison-v2", "asOf": m["asOf"], "unit": "ANNUAL_RATE",
            "commonHorizonMonths": COMMON_HORIZON,
            "evidenceClass": "ANALYST_SCENARIOS_RESTATED_NOT_EXPECTED_RETURNS", "groups": groups,
            "etfLookThroughConsistency": lt, "valuationFlags": flags,
            **({"matched": matched} if matched else {}),
            **({"matchedEtfConsistency": matched_etf_consistency(matched, funds)} if facts_day else {})}


def report(out: dict) -> str:
    def pct(x):
        return "" if x is None else f"{x:+.0%}"

    def h24(a):
        if not a:
            return ""
        if "native" in a:
            return pct(a["native"])
        return f"연장 {pct(a['continued'])}" + (f" / 정체 {pct(a['flatAfter'])}" if "flatAfter" in a else "")
    L = [f"# 동종·대안 비교 ({out['asOf']}, 연환산 공통 단위)", "",
         "시나리오는 분석자 경로를 오늘 종가로 재가격한 뒤 연율로 환산한 값이다. 기대수익률이 아니다. "
         "비용·세금은 allocate.py의 ETF 기준선에서 시장별로 같게 차감한다.", ""]
    for g, x in out["groups"].items():
        L += [f"## {g}", "", f"이익 동인: {x['driver']}", "",
              "| 종목 | 판정 | 수준 | 약세 연 | 기준 연 | 강세 연 | 원 기간·기준 | 기준 24M | 가격이 요구하는 것 | 사이클 | 원문 확인 미결 |",
              "|---|---|---:|---:|---:|---:|---:|---|---|---|---:|"]
        for s in x["members"] + x["etf"]:
            if not s["analysed"]:
                L.append(f"| {s['name']} ({s['ticker']}) | 미분석 | {s['level'] or ''} |  |  |  |  |  |  |  |  |")
                continue
            pi = s.get("priceImplies") or {}
            req = f"{pi.get('metric') or ''} {pi.get('metricValue') or ''} x{pi.get('impliedMultiple') or ''}".strip()
            L.append(f"| {s['name']} ({s['ticker']}) | {s['status']} | {s['level'] or ''} | {pct(s['bear']['annual'])} | "
                     f"{pct(s['base']['annual'])} | {pct(s['bull']['annual'])} | {s['base']['months']}M {pct(s['base']['native'])} | "
                     f"{h24(s['base'].get('at24'))} | {req[:60]} | "
                     f"{s.get('cyclePosition') or ''} | {s.get('openFactChecks') or 0} |")
        L.append("")
    if "matched" in out:
        m = out["matched"]
        L += [f"## {m['commonMonths']}개월 공통 세후 시나리오", "",
              "| 종목 | 종가 | 경로 | 약세 | 기준 | 강세 | 배수 확대 제외 |",
              "|---|---:|---|---:|---:|---:|---:|"]
        for ticker, asset in m["assets"].items():
            path = asset["paths"].get(str(m["commonMonths"]))
            if path is None:
                continue
            rr = path["netAnnualIRR"]
            L.append(f"| {ticker} | {asset['price'] or ''} | {path['basis']} | "
                     f"{pct(rr.get('bear'))} | {pct(rr.get('base'))} | {pct(rr.get('bull'))} | {pct(rr.get('noRerating'))} |")
    L += ["## ETF와 구성 종목 분석의 일관성", "",
          "ETF 기준 시나리오(연) = Σ 구성 비중 × 분석된 구성 종목 기준(연) + 나머지 비중 × 나머지가 내야 하는 수익. "
          "나머지 수익이 ETF 자신의 약세~강세 범위를 벗어나면 두 분석이 서로 맞지 않는다.", "",
          "| ETF | 보유일 | 분석된 비중 | 분석분 기여 | ETF 기준 | 나머지에 필요한 수익 | 범위 내 |", "|---|---|---:|---:|---:|---:|---|"]
    for x in out.get("etfLookThroughConsistency", []):
        L.append(f"| {x['etf']} | {x['holdingsDate']} | {x['analysedWeight']:.1%} | {pct(x['analysedContribution'])} | "
                 f"{pct(x['etfBaseAnnual'])} | {pct(x['impliedRemainderAnnual'])} | {x['consistent']} |")
    L += ["", "## 가치평가 산술 점검", ""]
    L += [f"- {t}: " + "; ".join(f) for t, f in sorted(out.get("valuationFlags", {}).items())] or ["- 없음"]
    return "\n".join(L) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--qgk", action="store_true", help="STEP 2 Q/G/K report from the manifest's qgk block")
    a = ap.parse_args(argv)
    if a.qgk:
        m = json.loads(Path(a.manifest).read_text())
        out = qgk_report({**m["qgk"], "asOf": m["asOf"]})
        od = ROOT / m["output"]
        od.mkdir(parents=True, exist_ok=True)
        (od / "qgk-report.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str) + "\n")
        print(od / "qgk-report.json")
        return
    out = run(Path(a.manifest).resolve())
    od = ROOT / json.loads(Path(a.manifest).read_text())["output"]
    od.mkdir(parents=True, exist_ok=True)
    (od / "peer-comparison.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    (od / "PEER-COMPARISON-ko.md").write_text(report(out))
    pub = json.loads(Path(a.manifest).read_text()).get("publicOutput")
    if pub:  # analyst scenarios and fund weights only: nothing here comes from the private snapshot
        (ROOT / pub).mkdir(parents=True, exist_ok=True)
        (ROOT / pub / "peer-comparison.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
        (ROOT / pub / "PEER-COMPARISON-ko.md").write_text(report(out))
    print(od / "PEER-COMPARISON-ko.md")


if __name__ == "__main__":
    main()
