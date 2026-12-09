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


def etf_comparison(th: dict | None, region: str, as_of: str, alloc: dict) -> dict:
    """Base-case annualised return from the thesis's own computed scenarios against the ETF reference.
    A thesis without computed scenarios cannot pass (text scenarios are not arithmetic)."""
    ref = alloc["etfReferenceReturn"][region]
    grid = {s["name"]: s for s in (th or {}).get("scenarioGrid") or []}
    if not {"bear", "base", "bull"} <= set(grid):
        return {"passes": False, "reason": "no computed scenario grid", "etfReference": ref}
    h = grid["base"]["horizonMonths"]
    rt = PF.cost_rates(region, as_of, False)
    cost_pa = (rt["buy"] + rt["sell"]) / (h / 12)
    base = annualised(grid["base"]["impliedTotalReturn"], h)
    bear = annualised(grid["bear"]["impliedTotalReturn"], grid["bear"]["horizonMonths"])
    bull = annualised(grid["bull"]["impliedTotalReturn"], grid["bull"]["horizonMonths"])
    hurdle = ref + alloc["evidenceMargin"] + cost_pa
    return {"passes": base >= hurdle, "baseAnnualised": round(base, 4), "bearAnnualised": round(bear, 4),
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


def build_targets(region: str, capital: float, ctx: dict, held_direct: dict, promote: frozenset = frozenset()) -> dict:
    """Target weights for one region and capital. held_direct: {ticker: current weight} of direct holdings.
    promote: level-2 tickers treated as level 1 (what-if: their stated conditions confirmed)."""
    alloc, rows, theses, prices, k4 = ctx["alloc"], ctx["rows"], ctx["theses"], ctx["prices"], ctx["k4"]
    core = alloc["core"][region]
    notes, direct, watch, rejected = [], {}, [], []
    reserve = alloc["cashReserve"]

    # strategy sleeve, implementable or not at this capital
    s_w = alloc["strategySleeve"][region]["weight"]
    if region == "KR":
        sleeve = {t: h["weight"] for t, h in k4.items()}
        dev = integer_deviation(sleeve, prices, s_w * capital)
        if dev > alloc["sleeveMaxDeviation"]:
            notes.append(f"K4 group sleeve not implementable at {capital:,.0f} (integer-share deviation {dev:.1%} > "
                         f"{alloc['sleeveMaxDeviation']:.0%}); its {s_w:.0%} stays in {core}")
            s_w, sleeve = 0.0, {}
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
        cmp = etf_comparison(theses.get(t), region, ctx["asOf"], alloc)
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
    policy = json.loads((ROOT / m["inputs"]["policy"]).read_text())
    dec = json.loads((ROOT / m["output"] / "decisions.json").read_text())
    prices = {t: v["close"] for t, v in json.loads((ROOT / m["inputs"]["prices"]).read_text())["closes"].items()}
    k4 = {h["ticker"]: h for h in parse(ROOT / m["inputs"]["krGroupBook"])["holdings"]}
    return {"manifest": m, "asOf": m["asOf"], "alloc": policy["allocation"], "policy": policy,
            "rows": {r["ticker"]: r for r in dec["rows"]}, "theses": DECIDE.load_theses(m), "prices": prices,
            "k4": k4, "decisionsSha": DECIDE.sha256(ROOT / m["output"] / "decisions.json")}


def line_detail(t: str, ctx: dict, region: str) -> dict:
    r, th = ctx["rows"].get(t) or {}, ctx["theses"].get(t) or {}
    d = r.get("directBook") or {}
    return {"name": r.get("name") or th.get("name") or t, "level": d.get("level"), "mechanism": th.get("mechanism"),
            "risks": th.get("risks"), "horizon": th.get("horizon"), "nextEvent": th.get("nextEvent"),
            "validUntil": th.get("validUntil"), "falsifiers": d.get("falsifiers"),
            "etfComparison": etf_comparison(th, region, ctx["asOf"], ctx["alloc"]),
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
        cmp = etf_comparison(th, region, ctx["asOf"], ctx["alloc"])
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


def rebalance_from(prev: PF.State, ctx: dict, held_direct: set) -> dict:
    region = prev.region
    v = prev.value(ctx["prices"])
    w_now = prev.weights(ctx["prices"])
    tg = build_targets(region, v, ctx, held_direct={t: w_now.get(t, 0.0) for t in held_direct})
    reasons = {}
    for t in set(w_now) | set(tg["targets"]):
        if t not in tg["targets"]:
            reasons[t] = ("previous-policy holding without a direct thesis or group membership in the new policy; "
                          "sold to the new targets (KR: no capital-gains tax; sell tax applies)")
    res = PF.rebalance(prev, tg["targets"], ctx["prices"], ctx["asOf"], band=ctx["alloc"]["noTradeBand"],
                       reasons=reasons, cash_reserve=ctx["alloc"]["cashReserve"])
    return {"region": region, "valueBefore": res["valueBefore"], "valueAfter": res["valueAfter"],
            "orders": res["orders"], "tradingCost": res["tradingCost"], "taxEstimate": res["taxEstimate"],
            "turnoverOneWay": res["turnoverOneWay"], "cashAfterPct": res["cashAfterPct"],
            "targetDeviationOneWay": res["targetDeviationOneWay"], "targets": tg["targets"], "notes": tg["notes"],
            "stateBefore": prev.to_json(), "stateAfter": res["state"].to_json()}


def state_from_orders(plan: dict, region: str) -> PF.State:
    st = PF.State(region=region, cash=plan["capital"] - plan["invested"])
    for ln in plan["lines"]:
        if ln["shares"]:
            st.positions[ln["ticker"]] = PF.Position(ln["shares"], ln["price"])
    return st


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    a = ap.parse_args(argv)
    ctx = context(Path(a.manifest).resolve())
    od = ROOT / ctx["manifest"]["output"]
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
        orders = json.loads((ROOT / prev["path"]).read_text())
        rb = {}
        for region, key, cap in (("KR", "krPrimaryPlans", prev["krCapital"]), ("US", "usEtfPlans", prev["usCapital"])):
            plan = next(p for p in orders[key] if p["capital"] == cap)
            st = state_from_orders(plan, region)
            # only lines bought on a direct thesis are direct holdings; a group-book line follows the new targets
            kept = set(prev.get("directHoldings", {}).get(region, [])) & set(st.positions)
            rb[region] = rebalance_from(st, ctx, held_direct=kept)
        out["rebalanceFromPrevious"] = {"source": prev["path"], "note": prev["note"], **rb}
    (od / "model-portfolios.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print(json.dumps({r: [(p["capital"], p["namesHeld"], p["cashAfterPct"]) for p in ps]
                      for r, ps in out["portfolios"].items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
