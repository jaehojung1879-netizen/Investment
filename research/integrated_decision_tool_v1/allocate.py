"""Capital allocation and rebalancing for the Integrated Investment Decision Tool (research model portfolios).

One allocation method, declared before any outcome and labelled a hypothesis (policy-v1.json "allocation"):

  core      the region's market ETF (KODEX 200 / SPY): the default home of capital with no established edge
  strategy  the validated group strategy as its original evidence built it: K4 group book (KR, 165 names, #416)
            and SPMO (US, the strategy ETF IAR tested); a sleeve that cannot be built within the deviation
            limit at a given capital is not built and its budget stays in the core
  direct    level-1 names only (decide.py), each one passing the ETF comparison gate on its own computed
            scenarios; equal weight (alpha-reliability: calibrated alphas do not separate names), capped per
            name, one name per economic cluster, and capped on look-through exposure (ETF + sleeve + direct)
  cash      only the cost reserve and integer-share residue: de-risking on market signals did not pay (#415)

No Kelly fraction: expected returns are not calibrated (stated in policy). Level-2 names are a watch list with
their conditions, never bought. A held direct name is kept unless its level moves to 4 (reduce) or 5 (exit);
a new candidate alone never displaces it (#355, switch-hurdle, alpha-reliability).

    python3 -I research/integrated_decision_tool_v1/allocate.py --manifest research/integrated_decision_tool_v1/manifest-20261209.json
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses resolve their module through sys.modules
    spec.loader.exec_module(mod)
    return mod


PF = _load("idt_portfolio", HERE / "portfolio.py")
DECIDE = _load("idt_decide_alloc", HERE / "decide.py")


def parse(p: Path) -> dict:
    return json.loads(re.sub(r":\s*(NaN|-?Infinity)(?=\s*[,}])", ": null", p.read_text()))


# ------------------------------------------------------------------------------------------ ETF gate
def annualised(total_return: float, months: float) -> float:
    return (1 + total_return) ** (12 / months) - 1 if total_return > -1 else -1.0


def repriced(th: dict | None, closes: dict | None) -> tuple[dict | None, str]:
    """The thesis with each scenario's total return recomputed at today's close instead of the analysis-date
    priceRef.close: (impliedPrice + distributions) / close - 1, the same identity analyze.py validates.
    The target prices are unchanged; only the entry price moves. Without a close the thesis is returned as is."""
    close = (closes or {}).get((th or {}).get("ticker"))
    grid = (th or {}).get("scenarioGrid") or []
    if not close or not grid or any(s.get("impliedPrice") is None for s in grid):
        return th, "ANALYSIS_DATE_PRICE"
    new = [{**s, "impliedTotalReturn": (s["impliedPrice"] + (s.get("cumulativeDistributionsPerShare") or 0)) / close - 1}
           for s in grid]
    return {**th, "scenarioGrid": new, "repricedFrom": (th.get("priceRef") or {}).get("close"), "repricedAt": close}, \
        "CURRENT_CLOSE"


def gate_closes(ctx: dict) -> dict | None:
    """Current closes for the ETF gate when the policy asks for it (allocation.priceBasis = CURRENT_CLOSE);
    older policies keep the analysis-date gate so their recorded outputs replay unchanged."""
    return ctx.get("prices") if ctx["alloc"].get("priceBasis") == "CURRENT_CLOSE" else None


def scenario_annualised(th: dict | None, closes: dict | None = None) -> dict | None:
    th, _ = repriced(th, closes)
    grid = {s["name"]: s for s in (th or {}).get("scenarioGrid") or []}
    if not {"bear", "base", "bull"} <= set(grid):
        return None
    return {k: annualised(grid[k]["impliedTotalReturn"], grid[k]["horizonMonths"]) for k in ("bear", "base", "bull")} | {
        "horizonMonths": grid["base"]["horizonMonths"]}


def etf_reference(region: str, alloc: dict, theses: dict | None, closes: dict | None = None) -> tuple[float, str]:
    """v2: the core ETF's own analysed base case (annualised); v1 or no ETF analysis: the stated assumption."""
    if "etfReference" in alloc:
        if alloc["etfReference"].get("forceFixed"):
            return alloc["etfReference"]["fallback"][region], "fixed (sensitivity)"
        core = alloc["core"][region]
        sa = scenario_annualised((theses or {}).get(core), closes)
        if sa is not None:
            return sa["base"], f"{core} agent analysis base case"
        return alloc["etfReference"]["fallback"][region], "fallback assumption"
    return alloc["etfReferenceReturn"][region], "fixed assumption (v1)"


def etf_comparison(th: dict | None, region: str, as_of: str, alloc: dict, theses: dict | None = None,
                   closes: dict | None = None) -> dict:
    """Base-case annualised return from the thesis's own computed scenarios against the ETF reference.
    A thesis without computed scenarios cannot pass (text scenarios are not arithmetic).
    With closes, the candidate and the ETF are both repriced at those closes, so both sides share one date."""
    ref, ref_src = etf_reference(region, alloc, theses, closes)
    th, basis = repriced(th, closes)
    grid = {s["name"]: s for s in (th or {}).get("scenarioGrid") or []}
    if not {"bear", "base", "bull"} <= set(grid):
        return {"passes": False, "reason": "no computed scenario grid", "etfReference": ref, "etfReferenceSource": ref_src}
    h = grid["base"]["horizonMonths"]
    rt = PF.cost_rates(region, as_of, False)
    cost_pa = (rt["buy"] + rt["sell"]) / (h / 12)
    base = annualised(grid["base"]["impliedTotalReturn"], h)
    bear = annualised(grid["bear"]["impliedTotalReturn"], grid["bear"]["horizonMonths"])
    bull = annualised(grid["bull"]["impliedTotalReturn"], grid["bull"]["horizonMonths"])
    hurdle = ref + alloc["evidenceMargin"] + cost_pa
    return {"passes": base >= hurdle, "priceBasis": basis, "etfReferenceSource": ref_src, "baseAnnualised": round(base, 4), "bearAnnualised": round(bear, 4),
            "bullAnnualised": round(bull, 4), "horizonMonths": h, "etfReference": ref, "hurdle": round(hurdle, 4),
            "excessOverHurdle": round(base - hurdle, 4),
            "reason": "base case clears ETF reference + margin + amortised round trip" if base >= hurdle
            else "base case does not clear ETF reference + margin + amortised round trip"}


# ------------------------------------------------------------------------------------------ targets
def integer_deviation(weights: dict, prices: dict, capital: float) -> float:
    if capital <= 0:
        return 1.0
    qty = {t: round(w * capital / prices[t]) for t, w in weights.items()}  # nearest share, as #419 orders.plan
    real = {t: qty[t] * prices[t] / capital for t in weights}
    return 0.5 * sum(abs(real[t] - w) for t, w in weights.items()) + 0.5 * (1 - sum(real.values()))


def look_through(t: str, row: dict | None, region: str, core_w: float, strat_w: float, k4: dict) -> float:
    row = row or {}
    if region == "KR":
        etf = (k4.get(t) or {}).get("kospi200ProxyWeight") or 0.0
        sleeve = (k4.get(t) or {}).get("weight") or 0.0
    else:
        etf = row.get("spyWeight") or 0.0
        sleeve = row.get("groupWeight") or 0.0 if (row.get("groupBook") or {}).get("member") else 0.0
    return core_w * etf + strat_w * sleeve


_k4c_spec = importlib.util.spec_from_file_location("k4_compact", HERE / "k4_compact.py")
K4C = importlib.util.module_from_spec(_k4c_spec)
_k4c_spec.loader.exec_module(K4C)


FACT_CHECKS: dict = {}  # ticker -> [check]; filled by context() from the manifest's factChecks input


def open_conditions(th: dict) -> list[tuple[str | None, str, dict | None]]:
    """(type, text, check) for every condition. A Codex fact-reconciliation bundle (factReconciliation on the
    thesis) is used when present; otherwise decide.condition_states over the common facts ledger: a FACT_VERIFICATION
    condition is closed (type None) only when its linked fact units are all VERIFIED or a legacy dated check verified
    it; one the ledger reclassified as not yet disclosed is priced as a FUTURE_EVENT; a contradicted one is reported
    through its check."""
    reconciled = (th.get("factReconciliation") or {}).get("conditions")
    if reconciled is not None:
        return [(None if c["state"] == "VERIFIED" else c["kind"], c["text"],
                 {"status": c["state"], "factIds": c["factIds"]}) for c in reconciled]
    out = []
    facts = {**DECIDE.FACTS, "checks": FACT_CHECKS}  # FACT_CHECKS == DECIDE.FACTS["checks"] after context()
    facts.setdefault("facts", {})
    facts.setdefault("settles", {})
    for st in DECIDE.condition_states(th, facts):
        chk = {"status": "CONTRADICTED"} if st["state"] == "CONTRADICTED" else (
            {"status": "VERIFIED"} if st["state"] == "SETTLED" else None)
        ty = {"SETTLED": None, "RECLASSIFIED_FUTURE": "FUTURE_EVENT"}.get(st["state"], st["type"])
        out.append((ty, st["text"], chk))
    return out


def rerating(th: dict | None) -> dict | None:
    """Split the base case into earnings path and multiple change: the base recomputed at TODAY's implied multiple.
    None when the analysis values on a different metric than it states for today (e.g. P/B scenarios vs P/E now)."""
    th = th or {}
    ci, grid = th.get("currentImplied") or {}, {s["name"]: s for s in th.get("scenarioGrid") or []}
    b, m0, px = grid.get("base"), ci.get("impliedMultiple"), (th.get("referencePrice") or {}).get("value")
    if not b or not isinstance(m0, (int, float)) or not px or not b.get("multiple") or m0 <= 0:
        return None
    if not 1 / 3 <= b["multiple"] / m0 <= 3:
        return None
    h = b["horizonMonths"]
    const = (b["metricValue"] * m0 + (b.get("netCashPerShare") or 0) + (b.get("cumulativeDistributionsPerShare") or 0)) / px - 1
    base_a, const_a = annualised(b["impliedTotalReturn"], h), annualised(const, h)
    return {"baseAnnualised": round(base_a, 4), "atTodaysMultipleAnnualised": round(const_a, 4),
            "multipleNow": m0, "multipleBase": b["multiple"],
            "dependent": base_a > 0 and const_a < 0.5 * base_a}


def sizing_tier(th: dict | None, row: dict | None) -> str:
    """Evidence tier that sets a direct position's size (v2). Uncertainty about FUTURE events does not block a buy;
    unverified PUBLIC facts do (they are a research task, not a risk) until a sourced check closes them."""
    d = (row or {}).get("directBook") or {}
    if not th or d.get("reviewRequired") or d.get("level") == 5:
        return "OTHER"
    st, suff = th.get("status"), th.get("evidenceSufficiency")
    oc = open_conditions(th)
    if any(c and c["status"] == "CONTRADICTED" for _, _, c in oc):
        return "OTHER"
    types = [ty if ty is not None or c is None else "VERIFIED" for ty, _, c in oc]
    facts_open = "FACT_VERIFICATION" in types
    if facts_open and ("factReconciliation" in th or d.get("strictCommonFacts")):
        return "OTHER"
    typed = all(types)
    if st == "CONDITIONAL" and typed and not facts_open and not any(t == "FUTURE_EVENT" for t in types):
        return "SUPPORT_PARTIAL"  # every stated condition was a public fact and every one is verified
    if st == "SUPPORT":
        return "SUPPORT_SUFFICIENT" if suff == "SUFFICIENT" else "SUPPORT_PARTIAL"
    if st == "CONDITIONAL" and typed and not facts_open:
        return "CONDITIONAL_FUTURE_EVENTS_ONLY"
    return "OTHER"


def investment_comparison(t: str, region: str, ctx: dict) -> dict:
    if "matched" not in ctx:
        return etf_comparison(ctx["theses"].get(t), region, ctx["asOf"], ctx["alloc"], ctx["theses"], gate_closes(ctx))
    matched = ctx["matched"]
    months = matched["commonMonths"]
    experiment = ctx.get("economics", {})
    if experiment.get("nativeHorizon"):
        thesis = ctx["theses"].get(t, {})
        base_term = next((s.get("horizonMonths") for s in thesis.get("scenarioGrid", []) if s["name"] == "base"), None)
        months = thesis.get("bestHorizonMonths") or base_term or months
    keys = [ctx["alloc"]["core"][region], "CASH_KRW" if region == "KR" else "CASH_USD"]
    if region == "US":
        keys += ["QQQ", "SPMO"]
    assets = matched["assets"]
    cases = {symbol: assets.get(symbol, {}).get("paths", {}).get(str(months), {}) for symbol in [t, *keys]}
    alternatives = {symbol: cases[symbol].get("netAnnualIRR", {}).get("base") for symbol in keys}
    eligible = {symbol: value for symbol, value in alternatives.items() if value is not None}
    core = keys[0]
    path = cases[t]
    returns = path.get("netAnnualIRR", {})
    base = returns.get("base")
    eligible_path = path.get("basis") != "DIAGNOSTIC_FLAT_EXTENSION"
    if base is None or core not in eligible or not eligible_path:
        return {"passes": False, "horizonMonths": months, "alternatives": alternatives,
                "basis": path.get("basis"), "reason": "no decision-eligible matched scenario"}
    best = max(eligible, key=eligible.get)
    reference = core if experiment.get("fundingEtf") else best
    hurdle = eligible[reference] + ctx["alloc"]["evidenceMargin"]
    core_bear = cases[core].get("netAnnualIRR", {}).get("bear")
    if (experiment.get("fundingEtf") and base < eligible[best]
            and (core_bear is None or returns.get("bear", float("-inf")) < core_bear)):
        hurdle = eligible[best] + ctx["alloc"]["evidenceMargin"]
        reference = best
    competing = cases[reference].get("netAnnualIRR", {})
    relative = {k: returns[k] - competing[k] for k in ("bear", "base", "bull")
                if returns.get(k) is not None and competing.get(k) is not None}
    # Two-endpoint wealth sensitivity; no assigned outcome probabilities or short-term reinvestment.
    gap = {k: (1 + returns[k]) ** (months / 12) - (1 + competing[k]) ** (months / 12)
           for k in ("bear", "bull") if k in relative}
    break_even = (-gap["bear"] / (gap["bull"] - gap["bear"])
                  if gap.get("bear", 0) * gap.get("bull", 0) < 0 else None)
    return {"passes": base >= hurdle, "horizonMonths": months, "alternatives": alternatives,
            "etfReference": eligible[reference], "etfReferenceSource": reference, "hurdle": hurdle,
            "baseAnnualised": base, "bearAnnualised": returns.get("bear"), "bullAnnualised": returns.get("bull"),
            "noReratingAnnualised": returns.get("noRerating"), "excessOverHurdle": base - hurdle, "basis": path["basis"],
            "relativeScenarioIRR": relative, "highestBaseAlternative": best, "fundingEtf": core,
            "bullProbabilityIfOnlyBearOrBull": break_even,
            "breakEvenDirection": ("ABOVE" if gap["bull"] > gap["bear"] else "BELOW")
            if break_even is not None else None,
            "reason": "matched after-tax scenario clears comparison hurdle" if base >= hurdle
            else "matched after-tax scenario below comparison hurdle"}


def build_targets_v2(region: str, capital: float, ctx: dict, held_direct: dict, held_group: dict | None = None,
                     promote: frozenset = frozenset()) -> dict:
    """Policy v2: core ETF + strategy sleeve + active overweights sized by evidence tier; a name enters only if its
    own base case beats the core ETF's analysed base case after round-trip cost; per-name and per-cluster active caps."""
    alloc, rows, theses, prices, k4 = ctx["alloc"], ctx["rows"], ctx["theses"], ctx["prices"], ctx["k4"]
    core, reserve = alloc["core"][region], alloc["cashReserve"]
    notes, direct, watch, rejected = [], {}, [], []
    s_w = alloc["strategySleeve"][region]["weight"]
    if region == "KR" and s_w == 0 and alloc["strategySleeve"][region].get("heldMemberRule") == "RUN_OFF":
        # policy v3: no capital is ASSIGNED to the K4 book. Members already held stay at their drifted weight while
        # the current K4 signal still holds them and leave when it drops them: the evidence that K4 trails the core
        # is not distinguishable from zero (attempt 2, CI contains 0), so it does not clear the switch rule, and
        # the book's own turnover (1.53x/yr) empties it without an extra sale.
        kept = {t: w for t, w in (held_group or {}).items() if t in k4 and w > 0}
        cap = alloc["strategySleeve"][region]["runOffCap"]  # the last policy weight that ASSIGNED capital to K4
        k = min(1.0, cap / sum(kept.values())) if kept else 1.0
        strat, dev = {t: w * k for t, w in kept.items()}, 0.0
        s_w = sum(strat.values())
        if kept:
            notes.append(f"K4 run-off: {len(kept)} held K4 members kept at {s_w:.1%} (current weight x{k:.2f}; run-off "
                         f"is limited to the {cap:.0%} the previous policy assigned to K4, the excess moves now); no "
                         f"new K4 purchases; each leaves when the monthly K4 signal drops it")
    elif region == "KR":
        sleeve = {t: h["weight"] for t, h in k4.items()}
        dev = integer_deviation(sleeve, prices, s_w * capital)
        kept = {t: w for t, w in (held_group or {}).items() if t in k4 and w > 0}
        if dev > alloc["sleeveMaxDeviation"] and kept:
            # #355 / Codex 7550900870: an integer-share limit on BUILDING the full book is not a reason to SELL members
            # already held; they stay at their drifted weight (scaled down only if above the sleeve budget).
            tot = sum(kept.values())
            k = min(1.0, s_w / tot)
            notes.append(f"K4 sleeve not implementable in full at {capital:,.0f} (deviation {dev:.1%}); {len(kept)} held "
                         f"K4 members kept at current weight (x{k:.2f}), no switch to {core} for an implementation limit")
            strat = {t: w * k for t, w in kept.items()}
            s_w = sum(strat.values())
        elif dev > alloc["sleeveMaxDeviation"]:
            cmp_ = K4C.compact({"holdings": list(k4.values())}, s_w * capital, alloc["sleeveMaxDeviation"])["topN"]
            if cmp_.get("implementable") and cmp_["activeShareVsK4"] <= alloc.get("compactMaxActiveShare", 0.0):
                notes.append(f"K4 full book not implementable at {capital:,.0f} (deviation {dev:.1%}); compact top-"
                             f"{cmp_['names']} K4 used (active share vs K4 {cmp_['activeShareVsK4']:.1%} <= "
                             f"{alloc['compactMaxActiveShare']:.0%}); K4 evidence is NOT attributed to it")
                tot = sum(h["targetWeight"] for h in cmp_["holdings"])
                strat = {h["ticker"]: s_w * h["targetWeight"] / tot for h in cmp_["holdings"]}
            else:
                notes.append(f"K4 group sleeve not implementable at {capital:,.0f} (integer-share deviation {dev:.1%} > "
                             f"{alloc['sleeveMaxDeviation']:.0%}; compact book active share "
                             f"{cmp_.get('activeShareVsK4', 1.0):.1%} too far from K4); its {s_w:.0%} stays in {core}")
                s_w, strat = 0.0, {}
        else:
            strat = {t: s_w * w for t, w in sleeve.items()}
    else:
        strat, dev = {"SPMO": s_w}, integer_deviation({"SPMO": 1.0}, prices, s_w * capital)
    for t, w_now in sorted(held_direct.items()):
        r = rows.get(t) or {}
        if (r.get("directBook") or {}).get("level") == 5:
            rejected.append({"ticker": t, "action": "EXIT", "why": "level 5 / withdrawn"})
            continue
        direct[t] = min(w_now, alloc["activeNameMax"])
    cands = []
    for t, th in theses.items():
        r = rows.get(t) or {}
        if t in direct or t in ETF_SET or (r.get("region") or th.get("market")) != region:
            continue
        tier = sizing_tier(th, r)
        if tier == "OTHER" and t in promote:  # what-if: the open facts verified as the thesis states them
            tier = "CONDITIONAL_FUTURE_EVENTS_ONLY"
        cmp = investment_comparison(t, region, ctx)
        if tier == "OTHER":
            if (r.get("directBook") or {}).get("level") == 2:
                watch.append({"ticker": t, "name": r.get("name") or th.get("name"), "conditions": th.get("conditions"),
                              "nextEvent": th.get("nextEvent"), "validUntil": th.get("validUntil")})
            continue
        if not cmp["passes"]:
            rejected.append({"ticker": t, "action": "NOT_BOUGHT", "why": cmp["reason"], "tier": tier, "etfComparison": cmp})
            continue
        if price_of(prices, t) is None:
            rejected.append({"ticker": t, "action": "NOT_BOUGHT", "why": "no snapshot price", "tier": tier})
            continue
        cands.append((t, r, th, tier, cmp))
    cands.sort(key=lambda x: (-x[4]["excessOverHurdle"], x[0]))
    budget = alloc["activeBudget"] - sum(direct.values())
    cluster_w = {}
    for t, w in direct.items():
        cl = (rows.get(t) or {}).get("cluster") or (theses.get(t) or {}).get("cluster")
        if cl:
            cluster_w[cl] = cluster_w.get(cl, 0.0) + w
    for t, r, th, tier, cmp in cands:
        w = alloc["activeNameMax"] * alloc["sizing"][tier]
        if ctx.get("economics", {}).get("correctedSizing"):
            base, same = cmp.get("baseAnnualised"), cmp.get("noReratingAnnualised")
            penalty = same is not None and base is not None and base > 0 and same < .5 * base
        else:
            rr = rerating(th)
            penalty = rr and rr["dependent"]
        if alloc.get("reratingDependentFactor") is not None and penalty:
            w *= alloc["reratingDependentFactor"]
            notes.append(f"{t}: more than half of the base case is multiple expansion; "
                         f"size x{alloc['reratingDependentFactor']}")
        cl = r.get("cluster") or th.get("cluster")
        if cl:
            w = min(w, alloc["activeClusterMax"] - cluster_w.get(cl, 0.0))
        w = min(w, budget)
        if w <= 1e-9:
            rejected.append({"ticker": t, "action": "NOT_BOUGHT", "why": "active budget or cluster cap exhausted",
                             "tier": tier, "etfComparison": cmp})
            continue
        if price_of(prices, t) > 1.5 * w * capital:  # one share overshoots the target by more than half
            rejected.append({"ticker": t, "action": "NOT_BOUGHT", "tier": tier, "etfComparison": cmp,
                             "why": f"one share ({price_of(prices, t):,.0f}) exceeds 1.5x the {w:.2%} target at this "
                                    f"capital; the weight stays in {core}"})
            continue
        direct[t] = w
        budget -= w
        if cl:
            cluster_w[cl] = cluster_w.get(cl, 0.0) + w
    core_w = 1 - s_w - sum(direct.values()) - reserve
    targets = dict(strat)
    for t, w in direct.items():
        targets[t] = targets.get(t, 0.0) + w
    targets[core] = targets.get(core, 0.0) + core_w
    return {"targets": targets, "core": core, "coreWeight": core_w, "strategyWeight": s_w,
            "strategySleeveDeviation": round(dev, 4), "direct": direct, "watch": watch, "rejected": rejected,
            "notes": notes, "tiers": {t: sizing_tier(theses.get(t), rows.get(t)) for t in direct}}


ETF_SET = {"069500.KS", "SPY", "QQQ", "SPMO"}


def price_of(prices: dict, t: str):
    return prices.get(t)


def build_targets(region: str, capital: float, ctx: dict, held_direct: dict, promote: frozenset = frozenset(),
                  held_group: dict | None = None) -> dict:
    if "activeBudget" in ctx["alloc"]:
        return build_targets_v2(region, capital, ctx, held_direct, held_group, promote)
    """v1 target weights for one region and capital. held_direct: {ticker: current weight} of direct holdings.
    promote: level-2 tickers treated as level 1 (what-if: their stated conditions confirmed)."""
    alloc, rows, theses, prices, k4 = ctx["alloc"], ctx["rows"], ctx["theses"], ctx["prices"], ctx["k4"]
    core = alloc["core"][region]
    notes, direct, watch, rejected = [], {}, [], []
    reserve = alloc["cashReserve"]

    # strategy sleeve, implementable or not at this capital
    s_w = alloc["strategySleeve"][region]["weight"]
    if region == "KR" and s_w == 0 and alloc["strategySleeve"][region].get("heldMemberRule") == "RUN_OFF":
        # policy v3: no capital is ASSIGNED to the K4 book. Members already held stay at their drifted weight while
        # the current K4 signal still holds them and leave when it drops them: the evidence that K4 trails the core
        # is not distinguishable from zero (attempt 2, CI contains 0), so it does not clear the switch rule, and
        # the book's own turnover (1.53x/yr) empties it without an extra sale.
        kept = {t: w for t, w in (held_group or {}).items() if t in k4 and w > 0}
        cap = alloc["strategySleeve"][region]["runOffCap"]  # the last policy weight that ASSIGNED capital to K4
        k = min(1.0, cap / sum(kept.values())) if kept else 1.0
        strat, dev = {t: w * k for t, w in kept.items()}, 0.0
        s_w = sum(strat.values())
        if kept:
            notes.append(f"K4 run-off: {len(kept)} held K4 members kept at {s_w:.1%} (current weight x{k:.2f}; run-off "
                         f"is limited to the {cap:.0%} the previous policy assigned to K4, the excess moves now); no "
                         f"new K4 purchases; each leaves when the monthly K4 signal drops it")
    elif region == "KR":
        sleeve = {t: h["weight"] for t, h in k4.items()}
        dev = integer_deviation(sleeve, prices, s_w * capital)
        kept = {t: w for t, w in (held_group or {}).items() if t in k4 and w > 0}
        if dev > alloc["sleeveMaxDeviation"] and kept:
            # #355 / Codex 7550900870: an integer-share limit on BUILDING the full book is not a reason to SELL members
            # already held; they stay at their drifted weight (scaled down only if above the sleeve budget).
            tot = sum(kept.values())
            k = min(1.0, s_w / tot)
            notes.append(f"K4 sleeve not implementable in full at {capital:,.0f} (deviation {dev:.1%}); {len(kept)} held "
                         f"K4 members kept at current weight (x{k:.2f}), no switch to {core} for an implementation limit")
            strat = {t: w * k for t, w in kept.items()}
            s_w = sum(strat.values())
        elif dev > alloc["sleeveMaxDeviation"]:
            cmp_ = K4C.compact({"holdings": list(k4.values())}, s_w * capital, alloc["sleeveMaxDeviation"])["topN"]
            if cmp_.get("implementable") and cmp_["activeShareVsK4"] <= alloc.get("compactMaxActiveShare", 0.0):
                notes.append(f"K4 full book not implementable at {capital:,.0f} (deviation {dev:.1%}); compact top-"
                             f"{cmp_['names']} K4 used (active share vs K4 {cmp_['activeShareVsK4']:.1%} <= "
                             f"{alloc['compactMaxActiveShare']:.0%}); K4 evidence is NOT attributed to it")
                tot = sum(h["targetWeight"] for h in cmp_["holdings"])
                strat = {h["ticker"]: s_w * h["targetWeight"] / tot for h in cmp_["holdings"]}
            else:
                notes.append(f"K4 group sleeve not implementable at {capital:,.0f} (integer-share deviation {dev:.1%} > "
                             f"{alloc['sleeveMaxDeviation']:.0%}; compact book active share "
                             f"{cmp_.get('activeShareVsK4', 1.0):.1%} too far from K4); its {s_w:.0%} stays in {core}")
                s_w, strat = 0.0, {}
        else:
            strat = {t: s_w * w for t, w in sleeve.items()}
        sleeve_dev = dev
    else:
        strat = {"SPMO": s_w}
        sleeve_dev = integer_deviation({"SPMO": 1.0}, prices, s_w * capital)
    core_w_guess = 1 - s_w - reserve

    # direct sleeve: held names first (kept unless level 4/5), then new level-1 names that pass the gate
    clusters = {}
    for t, w_now in sorted(held_direct.items()):
        r = rows.get(t)
        lvl = (r or {}).get("directBook", {}).get("level")
        if lvl == 5 or (r and r["directBook"].get("action") == "EXIT"):
            rejected.append({"ticker": t, "action": "EXIT", "why": "level 5 / withdrawn"})
            continue
        keep = min(w_now, alloc["directNameMax"])
        if lvl == 4:
            keep = w_now * alloc["reduceFraction"]
        direct[t] = keep
        cl = (r or {}).get("cluster")
        if cl:
            clusters[cl] = t
    cands = []
    for t, r in rows.items():
        if r["region"] != region or t in direct:
            continue
        d = r["directBook"]
        if d.get("level") == 2:
            watch.append({"ticker": t, "name": r["name"], "conditions": d.get("conditions", []),
                          "nextEvent": d.get("nextEvent"), "validUntil": d.get("validUntil")})
        promoted = t in promote and d.get("level") == 2
        if not promoted and (d.get("level") != 1 or d.get("action") not in ("BUY_ADD", "REENTER")):
            continue
        cmp = etf_comparison(theses.get(t), region, ctx["asOf"], alloc, theses, gate_closes(ctx))
        if not cmp["passes"]:
            rejected.append({"ticker": t, "action": "NOT_BOUGHT", "why": cmp["reason"], "etfComparison": cmp})
            continue
        cands.append((t, r, cmp))
    cands.sort(key=lambda x: (-x[2]["excessOverHurdle"], x[0]))
    for t, r, cmp in cands:
        cl = r.get("cluster") or (theses.get(t) or {}).get("cluster")
        if cl and cl in clusters:
            rejected.append({"ticker": t, "action": "NOT_BOUGHT", "why": f"cluster {cl} already held via {clusters[cl]} "
                             "(one name per cluster, hypothesis)", "etfComparison": cmp})
            continue
        direct[t] = None
        if cl:
            clusters[cl] = t
    new = [t for t, w in direct.items() if w is None]
    room = alloc["directSleeveMax"] - sum(w for w in direct.values() if w is not None)
    each = min(alloc["directNameMax"], room / len(new)) if new else 0.0
    for t in new:
        direct[t] = max(each, 0.0)
    # look-through cap
    for t in list(direct):
        lt = look_through(t, rows.get(t), region, core_w_guess - sum(direct.values()), s_w, k4)
        cap = alloc["lookThroughNameMax"] - lt
        if direct[t] > cap:
            notes.append(f"{t}: direct weight cut {direct[t]:.2%} -> {max(cap, 0):.2%} by look-through cap "
                         f"({lt:.2%} already via ETF/sleeve)")
            direct[t] = max(cap, 0.0)
    direct = {t: w for t, w in direct.items() if w > 0}

    core_w = 1 - s_w - sum(direct.values()) - reserve
    targets = dict(strat)
    for t, w in direct.items():
        targets[t] = targets.get(t, 0.0) + w
    targets[core] = targets.get(core, 0.0) + core_w
    return {"targets": targets, "core": core, "coreWeight": core_w, "strategyWeight": s_w,
            "strategySleeveDeviation": round(sleeve_dev, 4), "direct": direct, "watch": watch,
            "rejected": rejected, "notes": notes}


# ------------------------------------------------------------------------------------------ context & outputs
def context(manifest_path: Path) -> dict:
    m = json.loads(manifest_path.read_text())
    policy = json.loads(DECIDE.resolve(m["inputs"]["policy"]).read_text())
    dec = json.loads((ROOT / m["output"] / "decisions.json").read_text())
    prices = {t: v["close"] for t, v in json.loads(DECIDE.resolve(m["inputs"]["prices"]).read_text())["closes"].items()}
    k4 = {h["ticker"]: h for h in parse(DECIDE.resolve(m["inputs"]["krGroupBook"]))["holdings"]}
    FACT_CHECKS.clear()
    DECIDE.FACTS.clear()
    facts_day = m["asOf"] if m.get("integratedReview", {}).get("canonical") else None
    DECIDE.FACTS.update(DECIDE.load_facts(DECIDE.resolve(m["inputs"]["factChecks"]) if m["inputs"].get("factChecks") else None, facts_day))
    FACT_CHECKS.update(DECIDE.FACTS["checks"])
    matched = {}
    if m.get("integratedReview"):
        od = ROOT / m["output"]
        compare = _load("idt_matched_alloc", HERE / "compare.py")
        closes = parse(DECIDE.resolve(m["inputs"]["prices"]))["closes"]
        comparison = parse(od / "peer-comparison.json")
        if comparison["matched"] != compare.matched_cases(m, DECIDE.load_theses(m), closes):
            raise ValueError("Comparison output does not match the current input manifest")
        matched["matched"] = comparison["matched"]
    return {"manifest": m, "asOf": m["asOf"], "alloc": policy["allocation"], "policy": policy,
            "rows": {r["ticker"]: r for r in dec["rows"]}, "theses": DECIDE.load_theses(m), "prices": prices,
            "k4": k4, "decisionsSha": DECIDE.sha256(ROOT / m["output"] / "decisions.json"),
            "economics": m.get("integratedReview", {}).get("economicReview") or {}, **matched}


def line_detail(t: str, ctx: dict, region: str) -> dict:
    r, th = ctx["rows"].get(t) or {}, ctx["theses"].get(t) or {}
    d = r.get("directBook") or {}
    return {"name": r.get("name") or th.get("name") or t, "level": d.get("level"), "mechanism": th.get("mechanism"),
            "risks": th.get("risks"), "horizon": th.get("horizon"), "nextEvent": th.get("nextEvent"),
            "validUntil": th.get("validUntil"), "falsifiers": d.get("falsifiers"),
            "etfComparison": investment_comparison(t, region, ctx),
            "analysisRecord": th.get("analysisRecord")}


def model_portfolio(region: str, capital: float, ctx: dict) -> dict:
    tg = build_targets(region, capital, ctx, held_direct={})
    st = PF.State(region=region, cash=capital)
    res = PF.rebalance(st, tg["targets"], ctx["prices"], ctx["asOf"], band=0.0, cash_reserve=ctx["alloc"]["cashReserve"])
    new = res["state"]
    sleeve = {"KR": "K4_GROUP", "US": "SPMO"}[region]
    lines = []
    for t, p in sorted(new.positions.items(), key=lambda kv: -kv[1].qty * ctx["prices"][kv[0]]):
        if not p.qty:
            continue
        role = ("CORE_ETF" if t == tg["core"] else "STRATEGY_ETF" if t == "SPMO" else
                "DIRECT" if t in tg["direct"] else sleeve + "_SLEEVE")
        amt = p.qty * ctx["prices"][t]
        ln = {"ticker": t, "role": role, "targetWeight": round(tg["targets"].get(t, 0), 6), "qty": p.qty,
              "price": ctx["prices"][t], "amount": round(amt, 2), "weight": round(amt / capital, 6)}
        if role == "DIRECT":
            ln.update(line_detail(t, ctx, region))
        elif role.endswith("_SLEEVE") and t in tg["direct"]:
            ln.update(line_detail(t, ctx, region))
        lines.append(ln)
    if ctx.get("economics") and "activeNameMax" in ctx["alloc"]:
        cap = ctx["alloc"]["activeNameMax"]
        tg["notes"].extend(f"{line['ticker']}: actual whole-share weight {line['weight']:.2%} exceeds the {cap:.2%} "
                           "target cap" for line in lines if line["role"] == "DIRECT" and line["weight"] > cap + 1e-6)
    return {"region": region, "capital": capital, "asOf": ctx["asOf"], "targetsSummary": {
        "coreEtf": tg["core"], "coreWeight": round(tg["coreWeight"], 6), "strategyWeight": tg["strategyWeight"],
        "strategySleeveIntegerDeviation": tg["strategySleeveDeviation"], "directWeights": tg["direct"]},
        "namesHeld": sum(1 for x in lines), "buyCost": res["tradingCost"], "cashAfter": round(new.cash, 2),
        "cashAfterPct": res["cashAfterPct"], "targetDeviationOneWay": res["targetDeviationOneWay"],
        "lines": lines, "watchList": tg["watch"], "notBought": tg["rejected"], "notes": tg["notes"],
        "state": new.to_json()}


def opportunity_table(region: str, ctx: dict) -> list[dict]:
    """Every name with an economic thesis competes with the region's ETF on the same yardstick:
    the thesis's own computed base/bear/bull, annualised, against ETF reference + margin + round-trip cost.
    Ordered by base-case excess over the hurdle; level and cluster stay beside the number, because a
    name that clears the hurdle but has unconfirmed conditions is not bought."""
    out = []
    for t, r in ctx["rows"].items():
        if r["region"] != region or t not in ctx["theses"]:
            continue
        th = ctx["theses"][t]
        d = r.get("directBook") or {}
        cmp = investment_comparison(t, region, ctx)
        out.append({"ticker": t, "name": r.get("name") or th.get("name"), "level": d.get("level"),
                    "status": th.get("status"), "sufficiency": th.get("evidenceSufficiency"),
                    "cluster": r.get("cluster") or th.get("cluster"), "source": th.get("reviewDepth"),
                    "analysisRecord": th.get("analysisRecord"), "conditions": d.get("conditions", []),
                    "reviewRequired": d.get("reviewRequired", False), **{k: cmp.get(k) for k in (
                        "passes", "baseAnnualised", "bearAnnualised", "bullAnnualised", "horizonMonths", "hurdle",
                        "excessOverHurdle", "reason")}})
    out.sort(key=lambda x: (x["excessOverHurdle"] is None, -(x["excessOverHurdle"] or 0), x["ticker"]))
    return out


def etf_alternatives(region: str, ctx: dict) -> list[dict]:
    """ETFs compete for the same capital. Only the core ETF carries a stated reference return, and it is an
    assumption (policy allocation.etfReferenceReturn), not an estimate; QQQ and SPMO get no invented number."""
    a = ctx["alloc"]
    if "etfReference" in a:  # v2: every ETF valued by the same scenario method as a stock (agent analysis)
        out = []
        for t in (["069500.KS"] if region == "KR" else ["SPY", "QQQ", "SPMO"]):
            th = ctx["theses"].get(t) or {}
            sa = scenario_annualised(th, gate_closes(ctx))
            role = ("CORE" if t == a["core"][region] else "STRATEGY_SLEEVE" if t == "SPMO" else "ALTERNATIVE_NOT_HELD")
            out.append({"ticker": t, "role": role, "annualised": {k: round(v, 4) for k, v in sa.items()
                                                                if k != "horizonMonths"} if sa else None,
                        "horizonMonths": sa["horizonMonths"] if sa else None,
                        "currentImplied": th.get("currentImplied"), "status": th.get("status"),
                        "basis": "AGENT_ANALYSIS_V2_SCENARIOS (no probability)" if sa else "NOT_ANALYSED",
                        "analysisRecord": th.get("analysisRecord")})
        if region == "KR":
            sleeve_w = a["strategySleeve"]["KR"]["weight"]
            out.append({"ticker": "K4_GROUP_BOOK", "role": "STRATEGY_SLEEVE" if sleeve_w else "COMPARISON_PATH_C",
                        "annualised": None,
                        "basis": ("academic K4 (#416); no scenario valuation" if sleeve_w else
                                  "attempt 2 (2016-04~2026-11, price return, after cost): K4 4.73% vs KOSPI200 proxy "
                                  "9.39% CAGR; academic premium measured against a CAPPED market, not this ETF")})
        return out
    rows = [{"ticker": a["core"][region], "role": "CORE", "referenceReturn": a["etfReferenceReturn"][region],
             "basis": "ASSUMPTION_NOT_ESTIMATE", "why": a["why"]["core"]}]
    if region == "US":
        rows += [{"ticker": "SPMO", "role": "STRATEGY_SLEEVE", "referenceReturn": None, "basis": "IAR/GAB evidence",
                  "why": a["why"]["strategySleeve"]},
                 {"ticker": "QQQ", "role": "ALTERNATIVE_NOT_HELD", "referenceReturn": None, "basis": "IAR",
                  "why": a["why"]["qqq"]}]
    else:
        rows += [{"ticker": "K4_GROUP_BOOK", "role": "STRATEGY_SLEEVE", "referenceReturn": None,
                  "basis": "academic K4 (#416); historical replay NOT_READY", "why": a["why"]["strategySleeve"]}]
    return rows


def conditional_portfolio(region: str, capital: float, ctx: dict) -> dict:
    """What the book becomes if every level-2 name's stated conditions are confirmed and its own base case
    still clears the ETF hurdle. A planning view; nothing here is bought before the condition is observed."""
    lvl2 = frozenset(t for t, r in ctx["rows"].items()
                     if r["region"] == region and (r.get("directBook") or {}).get("level") == 2
                     and not (r.get("directBook") or {}).get("reviewRequired"))  # a crossed REVIEW falsifier goes back first
    tg = build_targets(region, capital, ctx, held_direct={}, promote=lvl2)
    return {"region": region, "capital": capital, "promoted": sorted(lvl2),
            "direct": {t: round(w, 4) for t, w in tg["direct"].items()},
            "coreWeight": round(tg["coreWeight"], 4), "strategyWeight": tg["strategyWeight"],
            "notChosen": tg["rejected"], "notes": tg["notes"]}


def rebalance_from(prev: PF.State, ctx: dict, held_direct: set, *, selected_switch=None) -> dict:
    region = prev.region
    v = prev.value(ctx["prices"])
    w_now = prev.weights(ctx["prices"])
    tg = build_targets(region, v, ctx, held_direct={t: w_now.get(t, 0.0) for t in held_direct},
                       held_group={t: w for t, w in w_now.items() if t in ctx["k4"] and t not in held_direct}
                       if region == "KR" else None)
    reasons = {}
    for t in set(w_now) | set(tg["targets"]):
        if t not in tg["targets"]:
            reasons[t] = ("previous-policy holding without a direct thesis or group membership in the new policy; "
                          "sold to the new targets (KR: no capital-gains tax; sell tax applies)")
    if selected_switch:
        tg["targets"] = selected_switch["target"]
        reasons = {ticker: "same-period after-tax switch improves all three joint scenarios"
                   for ticker in (selected_switch["incumbent"], selected_switch["alternative"])}
    res = PF.rebalance(prev, tg["targets"], ctx["prices"], ctx["asOf"],
                       band=0 if selected_switch else ctx["alloc"]["noTradeBand"],
                       reasons=reasons, cash_reserve=0 if selected_switch else ctx["alloc"]["cashReserve"])
    return {"region": region, "valueBefore": res["valueBefore"], "valueAfter": res["valueAfter"],
            "orders": res["orders"], "tradingCost": res["tradingCost"], "taxEstimate": res["taxEstimate"],
            "turnoverOneWay": res["turnoverOneWay"], "cashAfterPct": res["cashAfterPct"],
            "targetDeviationOneWay": res["targetDeviationOneWay"], "targets": tg["targets"], "notes": tg["notes"],
            "stateBefore": prev.to_json(), "stateAfter": res["state"].to_json(),
            **({"adoptedSwitch": selected_switch} if selected_switch else {})}


def state_from_orders(plan: dict, region: str) -> PF.State:
    st = PF.State(region=region, cash=plan["capital"] - plan["invested"])
    for ln in plan["lines"]:
        if ln["shares"]:
            st.positions[ln["ticker"]] = PF.Position(ln["shares"], ln["price"])
    return st


def portfolio_comparison(state: dict, initial: float, ctx: dict) -> dict:
    """Value a whole-share book under matched joint scenarios and its actual modeled cost basis."""
    from research.integrated_decision_tool_v1.codex_active_portfolio import exposure
    from research.integrated_decision_tool_v1.codex_investment_policy import annual_irr

    st = PF.State.from_json(state)
    market = st.region
    matched = ctx["matched"]
    assets = matched["assets"]
    months = str(matched["commonMonths"])
    horizon = int(months)
    flows = {t: assets.get(t, {}).get("paths", {}).get(months, {}) for t in st.positions}
    missing = [t for t, p in flows.items() if not set(("bear", "base", "bull")) <= p.get("cashFlows", {}).keys()]
    income, gains = matched["tax"][market]["income"], matched["tax"][market]["capitalGains"]
    cash_rates = assets["CASH_KRW" if market == "KR" else "CASH_USD"]["paths"][months]["netAnnualIRR"]
    joint = {}
    for case in ("bear", "base", "bull", "noRerating"):
        if missing:
            break
        if case == "noRerating" and any(case not in p["cashFlows"] for p in flows.values()):
            continue
        interest = cash_rates.get(case, cash_rates["base"])
        payout_months = [*range(12, horizon, 12), horizon]
        payouts = {end: st.cash * interest * (end - start) / 12
                   for start, end in zip([0, *payout_months[:-1]], payout_months, strict=True)}
        payouts[horizon] += st.cash
        for t, p in st.positions.items():
            end, distributions = flows[t]["cashFlows"][case]
            rate = PF.cost_rates(market, ctx["asOf"], t in PF.ETFS)["sell"]
            proceeds = end * (1 - rate)
            tax = gains * max(0, proceeds - p.avg_cost)
            dates = flows[t].get("paymentMonths", {}).get(case) or payout_months
            for month, amount in zip(dates, distributions, strict=True):
                payouts[month] = payouts.get(month, 0.0) + p.qty * amount * (1 - income)
            payouts[horizon] += p.qty * (proceeds - tax)
        dates = sorted(payouts)
        joint[case] = annual_irr([-initial, *(payouts[x] for x in dates)], payment_months=dates)
    funds = parse(DECIDE.resolve(ctx["manifest"]["inputs"]["referenceFunds"]))
    return {"netAnnualIRR": joint, "missingCashFlowPaths": missing, "months": int(months),
            "diagnosticPaths": [t for t, p in flows.items() if p.get("basis") == "DIAGNOSTIC_FLAT_EXTENSION"],
            "condition": "aligned shocks by scenario label; no estimated correlation, probability or drawdown",
            "lookThroughAsOf": funds["asOf"], "lookThrough": exposure(st.weights(ctx["prices"]), funds)}


def incumbent_switches(prior, incumbents: set, hold: dict, ctx: dict) -> list[dict]:
    """Measure whole-share switches at the existing cost basis, under the same three scenarios."""
    prices = ctx["prices"]
    weights = prior.weights(prices)
    from_value = prior.value(prices)
    switches = []
    deep = ctx.get("economics", {}).get("applyDominance")
    book_targets = build_targets(prior.region, from_value, ctx, held_direct={})["direct"] if deep else {}
    options = {"069500.KS"} if prior.region == "KR" else {"SPY", "QQQ", "SPMO"}
    if deep and prior.region == "US":
        incumbents = incumbents | ({"SPMO"} & weights.keys())
    for ticker in sorted(incumbents):
        gate = investment_comparison(ticker, prior.region, ctx)
        alt = gate.get("etfReferenceSource", ctx["alloc"]["core"][prior.region])
        if ticker not in weights:
            continue
        alternatives = (options | book_targets.keys()) if deep else ({alt} if alt in ETF_SET else set())
        for alternative in sorted(alternatives - {ticker}):
            if alternative not in prices:
                continue
            # Stock replacements inherit the feasible weight of the independently constructed fresh book.
            if alternative in book_targets and weights.get(alternative, 0) + weights[ticker] > book_targets[alternative] + 1e-9:
                continue
            target = {t: w for t, w in weights.items() if t != ticker}
            target[alternative] = target.get(alternative, 0) + weights[ticker]
            proposed = PF.rebalance(prior, target, prices, ctx["asOf"], band=0.0, cash_reserve=0.0)
            result = portfolio_comparison(proposed["state"].to_json(), from_value, ctx)
            deltas = switch_advantage(hold, result)
            dominates = bool(deltas and min(deltas.values()) > 0)
            switches.append({"incumbent": ticker, "alternative": alternative, "scenarioDelta": deltas,
                             "switchCost": proposed["tradingCost"], "switchTax": proposed["taxEstimate"],
                             "dominatesAllMatchedCases": dominates,
                             **({"target": target} if deep and dominates else {}),
                             "scope": "Paired whole-share switch under the common three scenarios"})
    return switches


def switch_advantage(hold: dict, proposal: dict) -> dict:
    """Compare value under the same investable scenario paths."""
    if hold["diagnosticPaths"] or proposal["diagnosticPaths"]:
        return {}
    cases = ("bear", "base", "bull")
    prior, after = hold["netAnnualIRR"], proposal["netAnnualIRR"]
    if not all(case in prior and case in after for case in cases):
        return {}
    return {case: after[case] - prior[case] for case in cases}


def economic_stress(ctx: dict, event: dict) -> dict:
    """Run the same hypothetical tape with price-only and repriced fundamentals on a held research book."""
    from research.integrated_decision_tool_v1.compare import price_for_hurdle, stress_paths

    if event["classification"] != "HYPOTHETICAL" or event["asOf"] != ctx["asOf"]:
        raise ValueError("Stress requires a hypothetical packet anchored to the decision date")
    references = parse(DECIDE.resolve(ctx["manifest"]["inputs"]["referenceHoldings"]))["portfolios"]
    out = {"event": event["id"], "asOf": ctx["asOf"], "classification": "HYPOTHETICAL", "runs": {}}
    for mode in ("priceOnly", "joint"):
        matched = stress_paths(ctx["matched"], event, ctx["asOf"], price_only=mode == "priceOnly")
        assets = matched["assets"]
        prices = {ticker: row["price"] for ticker, row in assets.items() if row["price"] is not None}
        sim = {**ctx, "matched": matched, "prices": prices}
        by_market = {}
        for region, capital in ctx["manifest"]["sharedReview"]["referenceCapital"].items():
            book = next(b for b in references[region] if b["capital"] == capital)
            prior = PF.State.from_json(book["state"])
            required = set(prior.positions) | {ctx["alloc"]["core"][region]}
            if required - prices.keys():
                raise ValueError(f"{region}: stress omitted held or benchmark assets {sorted(required - prices.keys())}")
            nav = prior.value(prices)
            hold = portfolio_comparison(book["state"], nav, sim)
            if hold["missingCashFlowPaths"]:
                raise ValueError(f"{region}: missing scoped held valuation paths")
            comparisons, opportunities, candidates = [], {}, []
            core = ctx["alloc"]["core"][region]
            for ticker, row in assets.items():
                if row["market"] != region or ticker not in prices:
                    continue
                comparison = investment_comparison(ticker, region, sim)
                h = str(comparison["horizonMonths"])
                path = row["paths"].get(h)
                if not path:
                    continue
                cash_symbol = "CASH_KRW" if region == "KR" else "CASH_USD"
                alternatives = {t: x for t, x in comparison.get("alternatives", {}).items()
                                if t != ticker and x is not None}
                if ticker in ETF_SET and not alternatives:  # The core is itself the only eligible equity fund in KR.
                    alternatives[cash_symbol] = assets[cash_symbol]["paths"][h]["netAnnualIRR"]["base"]
                hurdle = max(alternatives.values()) if alternatives else None
                trigger = {
                    c: price_for_hurdle(ticker, row["price"], *path["cashFlows"][c], ctx["asOf"],
                                        path["paymentMonths"][c], hurdle)
                    for c in ("bear", "base", "bull") if hurdle is not None}
                tier = sizing_tier(ctx["theses"].get(ticker), ctx["rows"].get(ticker))
                needs_review = mode == "joint" and event["assets"][ticker]["review"] == "UNRESOLVED"
                impaired = mode == "joint" and path["priceValueState"] == "VALUE_FELL_MORE"
                opportunities[ticker] = {**comparison, "entryPrice": row["price"], "evidenceTier": tier,
                                         "valueVsPrice": path["priceValueState"], "valueChanges": path["entryValueChangeAtOriginalHurdle"],
                                         "triggerAtHighestBaseAlternative": trigger, "needsReview": needs_review,
                                         "scenarioIRR": path["netAnnualIRR"]}
                if (ticker not in ETF_SET and tier != "OTHER" and comparison["passes"]
                        and not (needs_review or impaired) and str(matched["commonMonths"]) in row["paths"]):
                    candidates.append((ticker, ctx["alloc"]["activeNameMax"] * ctx["alloc"]["sizing"][tier]))
            weights = prior.weights(prices)

            def try_trade(ticker, funding, target, starting, locked):
                initial = starting.value(prices)
                reb = PF.rebalance(starting, target, prices, ctx["asOf"], band=0, cash_reserve=0)
                state = reb["state"].to_json()
                result = portfolio_comparison(state, initial, sim)
                delta = switch_advantage(locked, result)
                hit = (reb["state"].cash > starting.cash if ticker == "CASH" else
                       any(x["ticker"] == ticker and x["side"] == "BUY" for x in reb["orders"]))
                funded_as_named = funding in {"CASH", "NEW_DEPOSIT"} or any(
                    x["ticker"] == funding and x["side"] == "SELL" for x in reb["orders"])
                comparisons.append({"buy": ticker, "funding": funding, "orders": reb["orders"],
                                    "cost": reb["tradingCost"], "immediateTax": reb["taxEstimate"],
                                    "delta": delta, "joint": result["netAnnualIRR"], "risk": result["lookThrough"]["riskBuckets"],
                                    "state": state, "dominates": bool(hit and funded_as_named and delta and min(delta.values()) > 0)})

            for ticker, cap in sorted(candidates):
                cluster = ctx["rows"].get(ticker, {}).get("cluster")
                cluster_room = ctx["alloc"]["activeClusterMax"] - sum(
                    w for t, w in weights.items() if t not in ETF_SET and cluster
                    and ctx["rows"].get(t, {}).get("cluster") == cluster)
                available_cap = min(cap - weights.get(ticker, 0), cluster_room, ctx["alloc"]["activeBudget"] -
                                    sum(w for t, w in weights.items() if t not in ETF_SET))
                if available_cap <= 0:
                    continue
                for funding, amount in sorted({**weights, "CASH": prior.cash / nav}.items()):
                    if funding == ticker or amount <= 0:
                        continue
                    transfer = min(amount, available_cap)
                    target = {**weights, ticker: weights.get(ticker, 0) + transfer}
                    if funding != "CASH":
                        target[funding] -= transfer
                    try_trade(ticker, funding, target, prior, hold)
                deposit = capital * ctx["economics"].get("depositFraction", .1)
                funded = PF.State.from_json(book["state"])
                funded.cash += deposit
                total = funded.value(prices)
                target = {t: w * nav / total for t, w in weights.items()}
                target[ticker] = target.get(ticker, 0) + min(deposit / total, available_cap)
                locked = portfolio_comparison(funded.to_json(), total, sim)
                try_trade(ticker, "NEW_DEPOSIT", target, funded, locked)
            if mode == "joint":
                for ticker in sorted(weights.keys() - ETF_SET):
                    if opportunities.get(ticker, {}).get("valueVsPrice") != "VALUE_FELL_MORE":
                        continue
                    reduction = weights[ticker] * ctx["alloc"]["reduceFraction"]
                    target = {**weights, ticker: weights[ticker] - reduction}
                    try_trade("CASH", ticker, target, prior, hold)
                    target[core] += reduction
                    try_trade(core, ticker, target, prior, hold)
            if "SPMO" in weights and core != "SPMO":
                target = {t: w for t, w in weights.items() if t != "SPMO"}
                target[core] += weights["SPMO"]
                try_trade(core, "SPMO", target, prior, hold)
            best = max((x for x in comparisons if x["dominates"] and x["funding"] != "NEW_DEPOSIT"),
                       key=lambda x: min(x["delta"].values()), default=None)
            by_market[region] = {"markMove": nav / prior.value(ctx["prices"]) - 1,
                                 "hold": hold["netAnnualIRR"], "holdRisk": hold["lookThrough"]["riskBuckets"],
                                 "opportunities": opportunities, "comparisons": comparisons, "preferredSwitch": best}
        out["runs"][mode] = by_market
    return out


def deposit_only(prior, deposit: float, ctx: dict) -> dict:
    """Apply aggregate target deficits to new cash while preserving each incumbent lot."""
    prices, region = ctx["prices"], prior.region
    total = prior.value(prices) + deposit
    aggregate = build_targets(region, total, ctx, held_direct={})["targets"]
    deficits = {t: max(0.0, w * total - (prior.positions[t].qty * prices[t] if t in prior.positions else 0.0))
                for t, w in aggregate.items()}
    scale = max(sum(deficits.values()), deposit)
    targets = {t: amount / scale for t, amount in deficits.items() if amount > 0}
    result = PF.rebalance(PF.State(region=region, cash=deposit), targets, prices, ctx["asOf"],
                          band=0.0, cash_reserve=ctx["alloc"]["cashReserve"])
    new = result["state"]
    combined = PF.State.from_json(prior.to_json())
    combined.cash += new.cash
    combined.costs_paid += new.costs_paid
    for ticker, lot in new.positions.items():
        previous = combined.positions.get(ticker, PF.Position(0, 0))
        qty = previous.qty + lot.qty
        combined.positions[ticker] = PF.Position(qty, (previous.avg_cost * previous.qty + lot.avg_cost * lot.qty) / qty)
    return {"deposit": deposit, "orders": result["orders"], "cost": result["tradingCost"],
            "incrementalState": new.to_json(), "combinedState": combined.to_json(),
            "matched": portfolio_comparison(combined.to_json(), total, ctx)}


# ------------------------------------------------------------------ STEP 2: quant (Q), general AI (G), research AI (K)
# One fixed allocation rule for all three arms, declared before any outcome; the arms differ only in WHICH names.
# Equal weight inside the direct sleeve (alpha-reliability: calibrated alphas do not separate names; Astra v2 S).
# The active share is an input (manifest qgk.activeShare), never chosen here from past results.
QUANT_IN = {"SELECTED", "BOUNDARY_IN"}
REMOVE_STATUSES = {"AVOID_ECONOMIC", "AVOID_RELIABILITY", "PRICE_UNATTRACTIVE"}
ACTION_LABEL = {"INCLUDE_REVIEW": "편입 검토", "HOLD": "유지", "EXCLUDE": "제외", "OBSERVE": "관찰",
                "DATA_HOLD": "데이터 확인 보류"}


def inclusion_gate(view: dict | None) -> dict:
    """When an AI arm's SUPPORT for a name the quant model left out becomes a research holding.

    All four must hold: a valid run, SUPPORT, no open FACT_VERIFICATION condition, and a base case that is comparable
    on the common valuation basis (a return the basis cannot reproduce is not a reason to buy)."""
    reasons = []
    if not view or view.get("runState") != "VALID":
        reasons.append("AI_NOT_AVAILABLE")
    else:
        if view.get("status") != "SUPPORT":
            reasons.append("NOT_SUPPORT")
        if view.get("openFactChecks"):
            reasons.append("OPEN_FACT_VERIFICATION")
        if not view.get("comparableOnCommonBasis"):
            reasons.append("NO_COMMON_VALUATION_BASIS")
    return {"pass": not reasons, "reasons": reasons}


def qgk_action(quant_status: str | None, ai_status: str | None, *, run_state: str = "VALID",
               gate: dict | None = None) -> dict:
    """What an arm does with one name. Q follows the model; an AI arm revises it only on a decisive verdict.

    - AI not run or failed: the quant decision stands and the arm is marked AI_NOT_AVAILABLE.
    - DATA_BLOCKED (the analysis could not establish the facts): not an economic exclusion; the name is held back
      from the arm's research book (DATA_HOLD) and sent to the common fact ledger.
    - SUPPORT for a name outside the quant selection is INCLUDE_REVIEW; it is held only when inclusion_gate passes."""
    in_q = quant_status in QUANT_IN
    if ai_status is None and run_state == "VALID":  # the quant arm itself
        action, change, held = ("HOLD", None, True) if in_q else ("EXCLUDE", None, False)
    elif run_state != "VALID":
        action, change, held = ("HOLD" if in_q else "EXCLUDE"), "AI_NOT_AVAILABLE", in_q
    elif ai_status == "DATA_BLOCKED":
        action, change, held = "DATA_HOLD", "TO_FACT_LEDGER", False
    elif in_q:
        if ai_status in REMOVE_STATUSES:
            action, change, held = "EXCLUDE", "REMOVE", False
        else:
            action, change, held = "HOLD", None, True
    elif ai_status == "SUPPORT":
        gate = gate if gate is not None else {"pass": True, "reasons": []}
        action, change, held = "INCLUDE_REVIEW", ("ADD" if gate["pass"] else "ADD_PENDING"), gate["pass"]
    elif ai_status in {"CONDITIONAL", "OBSERVE"}:
        action, change, held = "OBSERVE", None, False
    else:
        action, change, held = "EXCLUDE", None, False
    out = {"action": action, "label": ACTION_LABEL[action], "revision": change, "held": held,
           "revisionKind": ("DATA" if action == "DATA_HOLD" else "ECONOMIC" if change in {"REMOVE", "ADD"} else None)}
    if action == "INCLUDE_REVIEW":
        out["gate"] = gate
    return out


def fixed_mix_targets(etf: str, names: list[str], active_share: float) -> dict:
    """ETF (1 - a) plus names equally weighted in a; no names means the ETF holds everything."""
    if not 0 <= active_share <= 1:
        raise ValueError("activeShare must lie in [0, 1]")
    names = sorted(set(names) - {etf})
    if not names or active_share == 0:
        return {etf: 1.0}
    return {etf: 1 - active_share, **{t: active_share / len(names) for t in names}}


def book_diagnostics(targets: dict, etf: str, *, prices: dict, state, capital: float,
                     industries: dict | None = None, fund_weights: dict | None = None,
                     cov: dict | None = None) -> dict:
    """Descriptive facts about one built book; nothing here changes a weight.

    Look-through: a name's exposure is ETF weight x its weight in the ETF plus any direct weight. Tracking error
    against the ETF uses active = direct - activeShare x ETF weight, and is computed only when every name in that
    vector has a covariance row (annualised, supplied from the return data); otherwise it says what is missing."""
    direct = {t: w for t, w in targets.items() if t != etf}
    a = sum(direct.values())
    fund = (fund_weights or {}).get(etf)
    ind = {}
    for t, w in direct.items():
        k = (industries or {}).get(t) or "UNKNOWN"
        ind[k] = ind.get(k, 0.0) + w / a
    look = {}
    if fund is not None:
        etf_w = targets.get(etf, 0.0)
        for t in set(fund) | set(direct):
            look[t] = etf_w * fund.get(t, 0.0) + direct.get(t, 0.0)
    te = {"status": "NOT_COMPUTED", "reason": "no covariance supplied"}
    if fund is not None and cov:
        active = {t: direct.get(t, 0.0) - a * fund.get(t, 0.0) for t in set(fund) | set(direct)}
        active = {t: x for t, x in active.items() if abs(x) > 1e-12}
        missing = sorted(t for t in active if t not in cov or any(u not in cov[t] for u in active))
        if missing:
            te = {"status": "NOT_COMPUTED", "reason": "covariance missing", "missing": missing[:20],
                  "missingCount": len(missing)}
        else:
            var = sum(active[i] * active[j] * cov[i][j] for i in active for j in active)
            te = {"status": "COMPUTED", "annualTrackingError": max(var, 0.0) ** 0.5}
    elif fund is None:
        te = {"status": "NOT_COMPUTED", "reason": "no ETF constituent weights supplied"}
    realised = {t: p.qty * prices[t] / capital for t, p in state.positions.items() if p.qty}
    return {"names": len(direct), "activeShareTarget": a,
            "activeShareRealised": sum(w for t, w in realised.items() if t != etf),
            "industryShareOfDirect": dict(sorted(ind.items(), key=lambda kv: -kv[1])),
            "topIndustryShare": max(ind.values(), default=0.0),
            "industryHHI": sum(v * v for v in ind.values()),
            "lookThroughTop": dict(sorted(look.items(), key=lambda kv: -kv[1])[:10]) if look else None,
            "etfWeightCoveredByKnownHoldings": sum(fund.values()) if fund is not None else None,
            "directAlsoInEtf": {t: (fund or {}).get(t, 0.0) for t in direct} if fund is not None else None,
            "trackingError": te,
            "targetVsRealised": {t: {"target": targets.get(t, 0.0), "realised": realised.get(t, 0.0),
                                     "gap": realised.get(t, 0.0) - targets.get(t, 0.0)}
                                 for t in sorted(set(targets) | set(realised))},
            "cashRealised": state.cash / capital}


def qgk_books(rows: list[dict], *, etf: str, active_share: float, capital: float, prices: dict, as_of: str,
              region: str, industries: dict | None = None, fund_weights: dict | None = None,
              cov: dict | None = None) -> dict:
    """The three research books from one quant candidate list and two AI verdict sets, under one rule.

    rows: [{"ticker", "quantStatus", "G": status or None, "K": status or None, optional "GRun"/"KRun" run states
    and "GGate"/"KGate" inclusion gates}]. Integer shares and dated costs come from portfolio.rebalance, the same
    engine every other book here uses. The active share is identical for every arm."""
    out = {}
    for arm in ("Q", "G", "K"):
        names, actions = [], {}
        for r in rows:
            if arm == "Q":
                a = qgk_action(r.get("quantStatus"), None)
            else:
                a = qgk_action(r.get("quantStatus"), r.get(arm), run_state=r.get(arm + "Run", "VALID"),
                               gate=r.get(arm + "Gate"))
            actions[r["ticker"]] = a
            if a["held"]:
                names.append(r["ticker"])
        targets = fixed_mix_targets(etf, names, active_share)
        missing = [t for t in targets if not prices.get(t)]
        if missing:
            out[arm] = {"status": "NOT_PRICED", "missing": missing, "actions": actions}
            continue
        res = PF.rebalance(PF.State(region=region, cash=capital), targets, prices, as_of, band=0, reasons={})
        out[arm] = {"status": "BUILT", "targets": targets, "actions": actions,
                    "orders": res["orders"], "tradingCost": res["tradingCost"],
                    "cashAfterPct": res["cashAfterPct"], "targetDeviationOneWay": res["targetDeviationOneWay"],
                    "diagnostics": book_diagnostics(targets, etf, prices=prices, state=res["state"], capital=capital,
                                                    industries=industries, fund_weights=fund_weights, cov=cov)}
    q, g, k = (set(out[a].get("targets", {})) for a in ("Q", "G", "K"))
    out["differences"] = {"GvsQ": {"added": sorted(g - q), "removed": sorted(q - g)},
                          "KvsQ": {"added": sorted(k - q), "removed": sorted(q - k)},
                          "KvsG": {"onlyK": sorted(k - g), "onlyG": sorted(g - k)}}
    out["rule"] = {"etf": etf, "activeShare": active_share, "weighting": "equal weight inside the direct sleeve",
                   "capital": capital, "asOf": as_of,
                   "note": "an arm with no held names keeps the whole active share in the ETF"}
    return out


def allocation_output(ctx: dict) -> dict:
    out = {"schema": "model-portfolios-v1", "asOf": ctx["asOf"], "decisionsSha256": ctx["decisionsSha"],
           "evidenceClass": "RESEARCH_MODEL_PORTFOLIO_NOT_AN_ORDER_NOT_A_BACKTEST",
           "allocationPolicy": ctx["alloc"], "portfolios": {}}
    for region, caps in ctx["alloc"]["capitals"].items():
        out["portfolios"][region] = [model_portfolio(region, c, ctx) for c in caps]
    out["opportunityTable"] = {r: opportunity_table(r, ctx) for r in ctx["alloc"]["capitals"]}
    out["etfAlternatives"] = {r: etf_alternatives(r, ctx) for r in ctx["alloc"]["capitals"]}
    out["conditionalPortfolios"] = {r: [conditional_portfolio(r, c, ctx) for c in caps]
                                    for r, caps in ctx["alloc"]["capitals"].items()}
    # second step from the book just built: the rebalance that follows if the level-2 conditions are confirmed
    # (same prices; a what-if that exercises add/buy/band logic, not a forecast of when conditions resolve)
    out["whatIfConditionsConfirmed"] = {}
    for region, cap in (("KR", 100_000_000), ("US", 30_000)):
        mp = next(p for p in out["portfolios"][region] if p["capital"] == cap)
        st = PF.State.from_json(mp["state"])
        cp = conditional_portfolio(region, cap, ctx)
        tg = build_targets(region, st.value(ctx["prices"]), ctx, held_direct={}, promote=frozenset(cp["promoted"]))
        res = PF.rebalance(st, tg["targets"], ctx["prices"], ctx["asOf"], band=ctx["alloc"]["noTradeBand"],
                           cash_reserve=ctx["alloc"]["cashReserve"])
        out["whatIfConditionsConfirmed"][region] = {
            "capital": cap, "promoted": cp["promoted"], "direct": cp["direct"], "orders": res["orders"],
            "tradingCost": res["tradingCost"], "turnoverOneWay": res["turnoverOneWay"],
            "stateAfter": res["state"].to_json()}
    prev = ctx["manifest"].get("previousPortfolio")
    if prev:
        orders = json.loads(DECIDE.resolve(prev["path"]).read_text())
        rb = {}
        for region, key, cap in (("KR", "krPrimaryPlans", prev["krCapital"]), ("US", "usEtfPlans", prev["usCapital"])):
            plan = next(p for p in orders[key] if p["capital"] == cap)
            st = state_from_orders(plan, region)
            # only lines bought on a direct thesis are direct holdings; a group-book line follows the new targets
            kept = set(prev.get("directHoldings", {}).get(region, [])) & set(st.positions)
            rb[region] = rebalance_from(st, ctx, held_direct=kept)
        out["rebalanceFromPrevious"] = {"source": prev["path"], "note": prev["note"], **rb}
    if "matched" in ctx:
        reference = parse(DECIDE.resolve(ctx["manifest"]["inputs"]["referenceHoldings"]))["portfolios"]
        out["rebalanceFromV5"] = {}
        out["matchedPortfolioComparison"] = {}
        if ctx.get("economics"):
            out["depositOnly"] = {}
        for region, cap in ctx["manifest"]["sharedReview"]["referenceCapital"].items():
            old = next(b for b in reference[region] if b["capital"] == cap)
            prior = PF.State.from_json(old["state"])
            incumbents = {line["ticker"] for line in old["lines"] if line["role"] == "DIRECT"}
            hold = portfolio_comparison(old["state"], prior.value(ctx["prices"]), ctx)
            switches = (incumbent_switches(prior, incumbents, hold, ctx)
                        if ctx["manifest"]["integratedReview"].get("canonical") else [])
            mandatory_exit = any(ctx["rows"].get(t, {}).get("directBook", {}).get("level") == 5 for t in incumbents)
            selected = None
            if ctx.get("economics", {}).get("applyDominance") and not mandatory_exit:
                selected = max((s for s in switches if s["dominatesAllMatchedCases"]),
                               key=lambda s: (min(s["scenarioDelta"].values()), s["scenarioDelta"]["base"]), default=None)
            rb = rebalance_from(prior, ctx, incumbents, selected_switch=selected)
            if ctx.get("economics", {}).get("applyDominance") and rb["orders"] and not (selected or mandatory_exit):
                candidate = portfolio_comparison(rb["stateAfter"], rb["valueBefore"], ctx)
                delta = switch_advantage(hold, candidate)
                if not delta or min(delta.values()) <= 0:
                    rb = {**rb, "candidateOrders": rb["orders"], "candidateScenarioDelta": delta,
                          "orders": [], "tradingCost": 0, "taxEstimate": 0, "turnoverOneWay": 0,
                          "targetDeviationOneWay": 0, "cashAfterPct": 100 * prior.cash / rb["valueBefore"],
                          "stateAfter": prior.to_json(), "valueAfter": rb["valueBefore"],
                          "targets": prior.weights(ctx["prices"]),
                          "notes": [*rb["notes"], "Retain: discretionary trades do not improve all matched cases after costs."]}
            out["rebalanceFromV5"][region] = {**rb, "incumbents": sorted(incumbents)}
            fresh = next(b for b in out["portfolios"][region] if b["capital"] == cap)
            market = PF.rebalance(PF.State(region=region, cash=cap), {ctx["alloc"]["core"][region]: 1.0},
                                  ctx["prices"], ctx["asOf"], band=0.0, cash_reserve=ctx["alloc"]["cashReserve"])
            out["matchedPortfolioComparison"][region] = {
                "market": portfolio_comparison(market["state"].to_json(), cap, ctx),
                "fresh": portfolio_comparison(fresh["state"], cap, ctx),
                "retainV5": hold,
                "rebalanceV5": portfolio_comparison(rb["stateAfter"], rb["valueBefore"], ctx)}
            if ctx["manifest"]["integratedReview"].get("canonical"):
                out["rebalanceFromV5"][region]["switchEconomics"] = switches
            if ctx.get("economics"):
                deposit = cap * ctx["economics"].get("depositFraction", .1)
                out["depositOnly"][region] = deposit_only(prior, deposit, ctx)
        out["fundAlternativesMatched"] = {
            r: {ticker: asset for ticker, asset in ctx["matched"]["assets"].items()
                if ticker in ETF_SET | {"CASH_KRW", "CASH_USD"} and asset["market"] == r}
            for r in ctx["alloc"]["capitals"]}
    return out


def selection_ledger(ctx: dict, out: dict) -> dict:
    """Link discovery, review, alternative and order explanations for the same security."""
    results = {}
    for region, cap in ctx["manifest"]["sharedReview"]["referenceCapital"].items():
        views = {}
        for name, book in (("standard", out), ("wider", out["sizingSensitivity"])):
            plan = next(p for p in book["portfolios"][region] if p["capital"] == cap)
            rb = book["rebalanceFromV5"][region]
            views[name] = ({p["ticker"]: p for p in plan["lines"]},
                           {p["ticker"]: p for p in plan["notBought"]},
                           rb["stateBefore"]["positions"], rb["stateAfter"]["positions"],
                           {p["ticker"]: p for p in rb["orders"]})
        rows = []
        for ticker, src in ctx["rows"].items():
            if src["region"] != region:
                continue
            th = ctx["theses"].get(ticker)
            match = ctx["matched"]["assets"].get(ticker)
            detail = {name: {"fresh": {key: lines[ticker][key] for key in ("qty", "role", "targetWeight", "weight")}
                                       if ticker in lines else None,
                             "notBought": rejected.get(ticker), "heldBefore": before.get(ticker),
                             "heldAfter": after.get(ticker), "proposedOrder": orders.get(ticker)}
                      for name, (lines, rejected, before, after, orders) in views.items()}
            gate = investment_comparison(ticker, region, ctx) if th else None
            row = {**src, "analysis": ({"record": th.get("analysisRecord"), "scenarioGrid": th.get("scenarioGrid"),
                                        "mechanism": th.get("mechanism"), "currentImplied": th.get("currentImplied"),
                                        "horizon": th.get("horizon"), "knowledgeApplied": th.get("knowledgeApplied")}
                                       if th else None),
                   "matchedCases": match, "alternativesGate": gate, "modeledAllocation": detail}
            if ctx.get("economics"):
                decision = src["directBook"]
                facts = src.get("discoveryFacts") or {}
                tier = sizing_tier(th, src)
                required = [c for c in decision.get("conditionStates", []) if c["type"] == "FACT_VERIFICATION"
                            and c["state"] not in ("SETTLED", "RECLASSIFIED_FUTURE")]
                standard = detail["standard"]
                flags = {
                    "undiscovered": not facts.get("discovery"),
                    "noRecordedJudgment": decision.get("level") is None,
                    "noEconomicScenario": not (th or {}).get("scenarioGrid"),
                    "currentFactBlocks": bool(required or decision.get("reviewRequired")
                                              or decision.get("status") == "DATA_BLOCKED"),
                    "noMatchedAlternative": bool(gate and gate.get("etfReference") is None),
                    "belowAlternative": bool(gate and gate.get("etfReference") is not None and not gate["passes"]),
                    "ineligibleEvidenceTier": bool(th and tier == "OTHER"),
                    "allocationConstraint": (standard.get("notBought") or {}).get("why")
                    if gate and gate["passes"] and tier != "OTHER" else None,
                    "survivesPortfolio": bool(standard["fresh"] and standard["fresh"]["qty"] > 0),
                }
                row["stageAssessment"] = {"inScope": facts.get("eligible"), "routes": sorted(facts.get("discovery", {})),
                                          "lowCostReview": (decision.get("lowCostReview") or {}).get("triage"),
                                          "evidenceTier": tier, "hypotheses": flags}
            rows.append(row)
        results[region] = rows
    return {"schema": "integrated-selection-ledger-v1", "asOf": ctx["asOf"], "decisionsSha256": ctx["decisionsSha"],
            "referenceCapital": ctx["manifest"]["sharedReview"]["referenceCapital"],
            "evidenceClass": "RESEARCH_SELECTION_NOT_ORDERS", "rows": results}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--economic-stress", type=Path, help="hypothetical event packet; report only")
    ap.add_argument("--stress-output", type=Path, help="new private JSON path for the hypothetical output")
    a = ap.parse_args(argv)
    if bool(a.economic_stress) != bool(a.stress_output):
        ap.error("--economic-stress and --stress-output are required together")
    ctx = context(Path(a.manifest).resolve())
    if a.economic_stress:
        events = parse(a.economic_stress)
        reports = [economic_stress(ctx, event) for event in events["events"]]
        with a.stress_output.open("x") as stream:
            json.dump({"cases": reports}, stream, ensure_ascii=False, indent=1, allow_nan=False)
        return
    od = ROOT / ctx["manifest"]["output"]
    out = allocation_output(ctx)
    if "matched" in ctx:
        wide = parse(DECIDE.resolve(ctx["manifest"]["inputs"]["sensitivityPolicy"]))
        alt_ctx = {**ctx, "policy": wide, "alloc": wide["allocation"]}
        alt = allocation_output(alt_ctx)
        out["sizingSensitivity"] = {key: alt[key] for key in (
            "allocationPolicy", "portfolios", "rebalanceFromV5", "rebalanceFromPrevious", "matchedPortfolioComparison")}
        if "depositOnly" in alt:
            out["sizingSensitivity"]["depositOnly"] = alt["depositOnly"]
        ledger = selection_ledger(ctx, out)
        (od / "selection-ledger.json").write_text(json.dumps(ledger, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    (od / "model-portfolios.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    if ctx["manifest"].get("publicOutput"):  # prices, theses and weights only; nothing from the private snapshot
        pd_ = ROOT / ctx["manifest"]["publicOutput"]
        pd_.mkdir(parents=True, exist_ok=True)
        (pd_ / "model-portfolios.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print(json.dumps({r: [(p["capital"], p["namesHeld"], p["cashAfterPct"]) for p in ps]
                      for r, ps in out["portfolios"].items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
