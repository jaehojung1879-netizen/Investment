"""Deterministic retrieval and eligibility checks over the reasoning-primitive ledger.

This module never produces a forecast, a probability or an investment signal. It
answers four narrower questions about the ledger in ``ledger-v2.json``:

1. which cards bear on an economic question (``Ledger.search``);
2. whether two cards can be chained: variable, unit, frequency, entity level and
   market scope (``check_link``), and whether a proposed relation is blocked by a
   constraint card (``evaluate_proposed_link``);
3. whether a target variable can be reached from given inputs using only cards
   whose use permits a positive inference (``plan``), returning ``HOLD`` or
   ``UNKNOWN`` with reasons when it cannot;
4. how many evidence units are actually independent once shared lineage and shared
   data are merged (``lineage_groups``; provenance groups, not independent samples).

Arithmetic lives in separate functions that return ``EXACT`` only for identities
with every input supplied, ``SCENARIO`` when an explicit assumption is needed and
``UNKNOWN`` when an input is missing. No function multiplies correlations, combines
probabilities or weights cards into a score.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from itertools import product
from pathlib import Path

LEDGER_PATH = Path(__file__).with_name("ledger-v2.json")

POSITIVE_USES = {"IDENTITY_CALC", "CANDIDATE_ONLY"}
ASSUMPTION_KINDS = {"IDENTITY_WITH_ASSUMPTIONS", "IDENTITY_WITH_RESIDUAL"}

# Words that must never appear as keys of anything this module returns.
PACKET_FIELDS = ("id", "title", "type", "use", "state", "relationKind", "direction", "inputs", "output", "economicMeaning", "scope",
                 "horizonDays", "conditionsHold", "conditionsFail", "observedEffect", "uncertainty", "counterEvidence",
                 "dataLimits", "lineage", "sources", "prohibitedInference")

FORBIDDEN_OUTPUT_KEYS = {"weight", "position", "buy", "sell", "target_price", "alpha", "score", "probability"}


# --------------------------------------------------------------------------- ledger


@dataclass
class Ledger:
    doc: dict
    cards: dict = field(init=False)
    variables: dict = field(init=False)

    def __post_init__(self) -> None:
        self.cards = {c["id"]: c for c in self.doc["cards"]}
        self.variables = self.doc["variables"]
        if len(self.cards) != len(self.doc["cards"]):
            raise ValueError("DUPLICATE_CARD_ID")

    @classmethod
    def load(cls, path: Path | str = LEDGER_PATH) -> "Ledger":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    # .................................................................. search
    def search(self, terms=(), variables=(), market=None, industry=None) -> list[dict]:
        """Return cards matching any term or variable, filtered by scope. Deterministic order."""
        terms = [t.lower() for t in terms]
        variables = set(variables)
        hits = []
        for cid in sorted(self.cards):
            c = self.cards[cid]
            if not scope_matches(c, market, industry):
                continue
            card_vars = {i["variable"] for i in c["inputs"]} | {c["output"]["variable"]}
            text = " ".join([c["title"], c["economicMeaning"], cid]).lower()
            matched = sorted(card_vars & variables) + [t for t in terms if t in text]
            if matched:
                hits.append({"id": cid, "use": c["use"], "type": c["type"], "matchedOn": matched})
        return hits


def scope_matches(card: dict, market=None, industry=None) -> bool:
    """Lenient retrieval filter: excludes a card only when a stated market/industry contradicts it.

    Used for search and context. It never establishes that a card APPLIES; ``scope_check`` does.
    """
    sc = card["scope"]
    if market and "all" not in sc["markets"] and market not in sc["markets"]:
        return False
    if industry and not ({"all", industry} & set(sc["industries"])) and not any(i.startswith("all") for i in sc["industries"]):
        return False
    return True


def scope_check(card: dict, market=None, industry=None, universe=None):
    """Strict applicability. ``None`` if the card applies; otherwise a reason code.

    Unknown market, industry or universe cannot establish applicability. An industry tag
    ``all_<u>`` (e.g. ``all_top120``) is a wildcard only inside universe ``<u>``.
    """
    sc = card["scope"]
    if "all" not in sc["markets"]:
        if market is None:
            return "SCOPE_MARKET_UNSPECIFIED"
        if market not in sc["markets"]:
            return "SCOPE_MISMATCH"
    inds = sc["industries"]
    if "all" in inds:
        return None
    universes = [i[4:] for i in inds if i.startswith("all_")]
    if universes:
        if universe is None:
            return "SCOPE_UNIVERSE_UNSPECIFIED"
        return None if universe in universes else "SCOPE_UNIVERSE_MISMATCH"
    if industry is None:
        return "SCOPE_INDUSTRY_UNSPECIFIED"
    return None if industry in inds else "SCOPE_MISMATCH"


# --------------------------------------------------------------------- link checks


def _edge_reasons(out: dict, inp: dict) -> list[str]:
    reasons = []
    if inp["unit"] != out["unit"]:
        reasons.append(f"UNIT_MISMATCH:{out['unit']}!={inp['unit']}")
    if inp["frequency"] != out["frequency"]:
        reasons.append(f"FREQUENCY_MISMATCH:{out['frequency']}!={inp['frequency']}")
    if inp["entityLevel"] != out["entityLevel"]:
        reasons.append(f"AGGREGATION_LEVEL_MISMATCH:{out['entityLevel']}!={inp['entityLevel']}")
    return reasons


def check_link(ledger: Ledger, upstream_id: str, downstream_id: str) -> list[str]:
    """Reasons the output of ``upstream`` cannot feed ``downstream``. Empty list means compatible."""
    up, down = ledger.cards[upstream_id], ledger.cards[downstream_id]
    out = up["output"]
    match = [i for i in down["inputs"] if i["variable"] == out["variable"]]
    if not match:
        return [f"VARIABLE_MISMATCH:{out['variable']}->{[i['variable'] for i in down['inputs']]}"]
    reasons = _edge_reasons(out, match[0])
    if not (set(up["scope"]["markets"]) & set(down["scope"]["markets"]) or "all" in up["scope"]["markets"] + down["scope"]["markets"]):
        reasons.append("MARKET_SCOPE_MISMATCH")
    for c, role in ((up, "upstream"), (down, "downstream")):
        if c["use"] not in POSITIVE_USES:
            reasons.append(f"NOT_A_POSITIVE_EDGE:{role}:{c['id']}:{c['use']}")
    return reasons


def blocking_constraints(ledger: Ledger, inputs, output: str, market=None, industry=None, universe=None) -> dict:
    """Constraint cards whose ``blocks`` entry covers inputs -> output, split by applicability.

    ``inScope`` blocks a relation. ``outOfScope`` (including unspecified scope) is reported as a
    precaution only: a US refutation is not a KR refutation.
    """
    inputs = set(inputs)
    found = {"inScope": [], "outOfScope": []}
    for cid in sorted(ledger.cards):
        c = ledger.cards[cid]
        for b in c.get("blocks", []):
            if b["output"] == output and set(b["inputs"]) & inputs:
                why = scope_check(c, market, industry, universe)
                entry = {"by": cid, "reason": b["reason"], "state": c["state"]}
                if why is None:
                    found["inScope"].append(entry)
                else:
                    found["outOfScope"].append({**entry, "scope": why})
    return found


def source_gaps(ledger: Ledger, variable: str, market=None, industry=None) -> list[str]:
    """Data-gap cards (leniently in scope) that declare ``variable`` missing from admitted sources.

    Absence of a gap card is NOT positive source admission.
    """
    return sorted(cid for cid, c in ledger.cards.items()
                  if variable in c.get("missingVariables", []) and scope_matches(c, market, industry))


def evaluate_proposed_link(ledger: Ledger, inputs, output: str, market=None, industry=None, universe=None) -> dict:
    """Judge a relation an analyst (human or LLM) proposes, which may not be in the ledger.

    Verdicts: REJECTED (in-scope constraint), CARD_EXISTS (a card applies and every one of its
    inputs is proposed), CARD_INCOMPLETE_INPUTS (a card applies but inputs are missing),
    UNSUPPORTED. Prose conditions are listed as unchecked; CARD_EXISTS is not admissibility.
    """
    inputs = list(inputs)
    blocks = blocking_constraints(ledger, inputs, output, market, industry, universe)
    base = {"precautionaryConstraints": blocks["outOfScope"]}
    if blocks["inScope"]:
        return {"verdict": "REJECTED", "blockedBy": blocks["inScope"], **base}
    levels_in = {ledger.variables[v]["entityLevel"] for v in inputs}
    level_out = ledger.variables[output]["entityLevel"]
    reasons = []
    if level_out not in levels_in:
        reasons.append(f"AGGREGATION_LEVEL_MISMATCH:{sorted(levels_in)}->{level_out}:needs exposure bridge")
    gaps = sorted({g for v in inputs for g in source_gaps(ledger, v, market, industry)})
    if gaps:
        reasons.append(f"SOURCE_BLOCKED:{gaps}")
    complete, incomplete, out_of_scope = [], [], []
    for cid, c in sorted(ledger.cards.items()):
        card_in = {i["variable"] for i in c["inputs"]}
        if c["output"]["variable"] != output or not card_in & set(inputs) or c["use"] not in POSITIVE_USES:
            continue
        why = scope_check(c, market, industry, universe)
        if why is not None:
            out_of_scope.append({"card": cid, "scope": why})
            continue
        missing = sorted(card_in - set(inputs))
        entry = {"card": cid, "use": c["use"], "missingInputs": missing, "conditionsUnchecked": c["conditionsHold"]}
        (incomplete if missing else complete).append(entry)
    base["cardsOutOfScope"] = out_of_scope
    if complete:
        return {"verdict": "CARD_EXISTS", "cards": complete, "reasons": reasons, **base}
    if incomplete:
        return {"verdict": "CARD_INCOMPLETE_INPUTS", "cards": incomplete, "reasons": reasons, **base}
    return {"verdict": "UNSUPPORTED", "reasons": reasons or ["NO_APPLICABLE_CARD_FOR_RELATION"], **base}


# ------------------------------------------------------------------------- planning

MAX_DERIVATIONS = 256


@dataclass
class Trace:
    used: list = field(default_factory=list)
    rejected: list = field(default_factory=list)
    context: list = field(default_factory=list)
    constraints: list = field(default_factory=list)
    precautions: list = field(default_factory=list)
    missing: list = field(default_factory=list)

    def as_dict(self) -> dict:
        dedup = lambda xs: [dict(t) for t in sorted({tuple(sorted(x.items())) for x in xs})]  # noqa: E731
        return {"used": sorted(set(self.used)), "rejected": dedup(self.rejected), "context": sorted(set(self.context)),
                "constraintsApplied": dedup(self.constraints), "precautionsOutOfScope": dedup(self.precautions),
                "missing": dedup(self.missing)}


def plan(ledger: Ledger, question: dict) -> dict:
    """Find a derivation of ``question['target']`` from ``question['givens']``.

    AND-OR backward chain over cards with a positive use that strictly apply to the question's
    market, industry and universe (``scope_check``). Every edge is checked for unit, frequency
    and entity level. All derivations are enumerated (bounded by ``MAX_DERIVATIONS``), the horizon
    filter is applied, and only then is one chosen, so ranking cannot discard a feasible path.
    """
    target, givens = question["target"], set(question.get("givens", ()))
    market, industry, universe = question.get("market"), question.get("industry"), question.get("universe")
    hz = question.get("horizonDays")
    trace = Trace()

    for cid in sorted(ledger.cards):
        c = ledger.cards[cid]
        if c["use"] == "CONTEXT_ONLY" and scope_matches(c, market, industry):
            vs = {i["variable"] for i in c["inputs"]} | {c["output"]["variable"]}
            if target in vs or vs & givens:
                trace.context.append(cid)

    def leaf_meta(var):
        u = ledger.variables[var]
        return {"variable": var, "unit": u["unit"], "frequency": u["frequency"], "entityLevel": u["entityLevel"]}

    def derive(var: str, visiting: frozenset) -> list:
        if var in givens:
            return [{"variable": var, "given": True, "horizon": [0, 0], "out": leaf_meta(var)}]
        if var in visiting:
            return []
        options = []
        for cid in sorted(ledger.cards):
            c = ledger.cards[cid]
            if c["output"]["variable"] != var:
                continue
            why = scope_check(c, market, industry, universe)
            if why is not None:
                trace.rejected.append({"card": cid, "reason": why})
                continue
            if c["use"] not in POSITIVE_USES:
                if c["use"] == "CONSTRAINT_ONLY":
                    trace.rejected.append({"card": cid, "reason": f"CONSTRAINT_CARD_NOT_AN_EDGE:{c['state']}"})
                continue
            ins = c["inputs"]
            blocks = blocking_constraints(ledger, [i["variable"] for i in ins], var, market, industry, universe)
            for b in blocks["outOfScope"]:
                trace.precautions.append({"card": cid, "by": b["by"], "scope": b["scope"]})
            if blocks["inScope"]:
                for b in blocks["inScope"]:
                    trace.constraints.append({"card": cid, "by": b["by"], "reason": b["reason"]})
                trace.rejected.append({"card": cid, "reason": "BLOCKED_BY:" + ",".join(b["by"] for b in blocks["inScope"])})
                continue
            per_input, ok = [], True
            for inp in ins:
                subs = []
                for sub in derive(inp["variable"], visiting | {var}):
                    bad = _edge_reasons(sub["out"], inp)
                    if bad:
                        trace.rejected.append({"card": cid, "reason": f"LINK_INCOMPATIBLE:{inp['variable']}:{';'.join(bad)}"})
                    else:
                        subs.append(sub)
                if not subs:
                    ok = False
                    gaps = source_gaps(ledger, inp["variable"], market, industry)
                    trace.missing.append({"variable": inp["variable"], "neededBy": cid, "status": "SOURCE_BLOCKED:" + ",".join(gaps) if gaps else "NOT_GIVEN"})
                    break
                per_input.append(subs)
            if not ok:
                trace.rejected.append({"card": cid, "reason": "INPUT_NOT_DERIVABLE"})
                continue
            for combo in product(*per_input):
                lo = c["horizonDays"][0] + max(ch["horizon"][0] for ch in combo)
                hi = c["horizonDays"][1] + max(ch["horizon"][1] for ch in combo)
                if hz is not None and lo > hz[1]:
                    trace.rejected.append({"card": cid, "reason": f"HORIZON_MISMATCH:[{lo}, {hi}]vs{hz}"})
                    continue
                options.append({"variable": var, "card": cid, "inputs": list(combo), "horizon": [lo, hi], "out": c["output"]})
                if len(options) >= MAX_DERIVATIONS:
                    break
        return options

    for g in sorted(givens):
        gaps = source_gaps(ledger, g, market, industry)
        if gaps:
            trace.missing.append({"variable": g, "neededBy": "GIVEN", "status": "GIVEN_BUT_SOURCE_BLOCKED:" + ",".join(gaps)})
    direct = blocking_constraints(ledger, givens, target, market, industry, universe)
    for b in direct["inScope"]:
        trace.constraints.append({"card": "DIRECT_RELATION", "by": b["by"], "reason": b["reason"]})
        trace.rejected.append({"card": "DIRECT_RELATION", "reason": "BLOCKED_BY:" + b["by"]})
    for b in direct["outOfScope"]:
        trace.precautions.append({"card": "DIRECT_RELATION", "by": b["by"], "scope": b["scope"]})

    options = derive(target, frozenset())
    if hz is not None:
        feasible = [o for o in options if not (o["horizon"][1] < hz[0] or o["horizon"][0] > hz[1])]
        for o in options:
            if o not in feasible:
                trace.rejected.append({"card": o.get("card", "GIVEN"), "reason": f"HORIZON_MISMATCH:{o['horizon']}vs{hz}"})
        options = feasible

    if not options:
        blocked = any(r["reason"].startswith("BLOCKED_BY") for r in trace.rejected)
        source = any(m["status"].startswith(("SOURCE_BLOCKED", "GIVEN_BUT_SOURCE_BLOCKED")) for m in trace.missing)
        status = "HOLD" if (blocked or source) else "UNKNOWN"
        return {"status": status, "target": target, "derivation": None, "trace": trace.as_dict(),
                "why": _why(status, trace)}

    def rank(o):  # identities before candidates, then fewest cards, then card ids
        cs = _cards_in(o)
        return (sum(ledger.cards[x]["use"] != "IDENTITY_CALC" for x in cs), len(cs), cs)
    tree = sorted(options, key=rank)[0]
    cards = _cards_in(tree)
    trace.used.extend(cards)
    uses = {ledger.cards[x]["use"] for x in cards}
    kinds = {ledger.cards[x]["relationKind"] for x in cards}
    if uses - {"IDENTITY_CALC"}:
        status = "HYPOTHESIS_ONLY"
    elif kinds & ASSUMPTION_KINDS:
        status = "COMPUTABLE_SCENARIO"
    else:
        status = "COMPUTABLE_EXACT"
    gap_givens = [m["variable"] for m in trace.missing if m["status"].startswith("GIVEN_BUT_SOURCE_BLOCKED")]
    return {"status": status, "target": target, "derivation": _strip(tree), "alternatives": len(options) - 1,
            "trace": trace.as_dict(),
            # Logical calculability only. The ledger records known gaps; it never admits a source.
            "sourceAdmission": "UNVERIFIED", "knownGivenSourceGaps": gap_givens,
            "lineage": lineage_groups(ledger, [x for x in cards if ledger.cards[x]["use"] == "CANDIDATE_ONLY"]),
            "why": _why(status, trace)}


def _strip(node):
    out = {k: v for k, v in node.items() if k != "out"}
    if "inputs" in out:
        out["inputs"] = [_strip(ch) for ch in out["inputs"]]
    return out


def _cards_in(node) -> list[str]:
    if node.get("given"):
        return []
    out = [node["card"]]
    for ch in node["inputs"]:
        out += _cards_in(ch)
    return out


def _why(status: str, trace: Trace) -> str:
    return {
        "COMPUTABLE_EXACT": "모든 연결이 항등식이고 입력이 주어졌다. 값은 산술 결과이며 예측이 아니다.",
        "COMPUTABLE_SCENARIO": "항등식이지만 명시 가정(할인율·안정 ROC 등)이 필요하다. 결과는 가정 격자다.",
        "HYPOTHESIS_ONLY": "후보 관계가 포함됐다. 수치 전이 없이 연구 가설로만 쓴다.",
        "HOLD": "제약 카드가 연결을 거부했거나 필요한 원천이 차단됐다.",
        "UNKNOWN": "주어진 입력으로 도달하는 카드가 없다.",
    }[status]


# --------------------------------------------------------------------- independence


def lineage_groups(ledger: Ledger, card_ids) -> dict:
    """Merge evidence units that share a research lineage or a dataset; count the groups.

    A group is a provenance group, not a statistically independent sample: two groups can
    still share market regimes, periods or unrecorded data. It only prevents counting one
    lineage twice.
    """
    units = []  # (label, lineage, frozenset(data))
    for cid in sorted(set(card_ids)):
        c = ledger.cards[cid]
        if c.get("independentSupport"):
            for u in c["independentSupport"]:
                units.append((f"{cid}:{u['lineage']}", u["lineage"], frozenset(u.get("dataLineage", ()))))
        else:
            units.append((cid, c["lineage"], frozenset(c.get("dataLineage", ()))))
    parent = list(range(len(units)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    merges = []
    for i in range(len(units)):
        for j in range(i + 1, len(units)):
            shared = sorted(units[i][2] & units[j][2])
            if units[i][1] == units[j][1] or shared:
                if find(i) != find(j):
                    parent[find(i)] = find(j)
                    merges.append({"a": units[i][0], "b": units[j][0],
                                   "because": "SAME_LINEAGE:" + units[i][1] if units[i][1] == units[j][1] else "SHARED_DATA:" + ",".join(shared)})
    groups = {}
    for i, u in enumerate(units):
        groups.setdefault(find(i), []).append(u[0])
    return {"units": len(units), "lineageGroups": len(groups),
            "groups": sorted(sorted(g) for g in groups.values()), "merges": merges,
            "note": "provenance groups, not statistically independent samples"}


# ----------------------------------------------------------------------- arithmetic


def _result(status, value=None, assumptions=(), missing=(), card=None, note=None):
    return {"status": status, "value": value, "assumptions": list(assumptions), "missing": list(missing), "card": card, "note": note}


def _missing(**kw):
    return [k for k, v in kw.items() if v is None]


def revenue_from_volume_price(base_volume, base_price, volume_growth, price_growth):
    """RP-022. Exact multiplicative identity; refuses to add growth rates."""
    miss = _missing(base_volume=base_volume, base_price=base_price, volume_growth=volume_growth, price_growth=price_growth)
    if miss:
        return _result("UNKNOWN", missing=miss, card="RP-022")
    base = base_volume * base_price
    new = base_volume * (1 + volume_growth) * base_price * (1 + price_growth)
    g = (1 + volume_growth) * (1 + price_growth) - 1
    return _result("EXACT", {"baseRevenue": base, "revenue": new, "revenueGrowth": g,
                             "additiveApproximationError": (volume_growth + price_growth) - g}, card="RP-022")


def operating_income(revenue, variable_cost_ratio, fixed_cost):
    """RP-023. OI = R(1-v) - F. Without the cost structure the answer is UNKNOWN, not a guess."""
    miss = _missing(revenue=revenue, variable_cost_ratio=variable_cost_ratio, fixed_cost=fixed_cost)
    if miss:
        return _result("UNKNOWN", missing=miss, card="RP-023", note="비용 구조 없이 영업 레버리지를 추정하지 않는다")
    return _result("EXACT", revenue * (1 - variable_cost_ratio) - fixed_cost, card="RP-023")


def incremental_return(delta_earnings, incremental_capital):
    """RP-019. Exact ratio; a non-positive capital base is undefined, not infinite."""
    miss = _missing(delta_earnings=delta_earnings, incremental_capital=incremental_capital)
    if miss:
        return _result("UNKNOWN", missing=miss, card="RP-019")
    if incremental_capital <= 0:
        return _result("UNKNOWN", card="RP-019", note="UNDEFINED_NON_POSITIVE_CAPITAL")
    return _result("EXACT", delta_earnings / incremental_capital, card="RP-019")


def expected_ebit_growth(reinvestment_rate, return_on_capital, roc_stable: bool | None):
    """RP-021. Valid only under a stable return on capital; that condition is an explicit input."""
    miss = _missing(reinvestment_rate=reinvestment_rate, return_on_capital=return_on_capital, roc_stable=roc_stable)
    if miss:
        return _result("UNKNOWN", missing=miss, card="RP-021")
    if not roc_stable:
        return _result("UNKNOWN", card="RP-021", note="ROC_NOT_STABLE: 안정 ROC 식을 적용하지 않는다")
    return _result("SCENARIO", reinvestment_rate * return_on_capital, assumptions=["신규 투자 ROC = 기존 ROC"], card="RP-021")


def value_identity_residual(value, price, volume, base=100.0):
    """RP-016. Log residual of value = price * volume / base."""
    miss = _missing(value=value, price=price, volume=volume)
    if miss:
        return _result("UNKNOWN", missing=miss, card="RP-016")
    return _result("EXACT", math.log(value) - math.log(price * volume / base), card="RP-016")


def variance_shares(value_change, price_change, volume_change):
    """RP-016. Cov(dV,dP)/Var(dV) and Cov(dV,dQ)/Var(dV) for log changes; shares sum to 1 only if dV = dP + dQ."""
    n = len(value_change)
    if n < 3 or n != len(price_change) or n != len(volume_change):
        return _result("UNKNOWN", note="LENGTH_MISMATCH_OR_TOO_SHORT", card="RP-016")
    mean = lambda x: sum(x) / len(x)  # noqa: E731
    mv, mp, mq = mean(value_change), mean(price_change), mean(volume_change)
    var = sum((v - mv) ** 2 for v in value_change) / n
    if var == 0:
        return _result("UNKNOWN", note="ZERO_VARIANCE", card="RP-016")
    cp = sum((v - mv) * (p - mp) for v, p in zip(value_change, price_change)) / n
    cq = sum((v - mv) * (q - mq) for v, q in zip(value_change, volume_change)) / n
    return _result("EXACT", {"priceShare": cp / var, "volumeShare": cq / var, "n": n}, card="RP-016")


def _dcf(fcf0, g, years, r, gt):
    pv, f = 0.0, fcf0
    for t in range(1, years + 1):
        f *= 1 + g
        pv += f / (1 + r) ** t
    return pv + f * (1 + gt) / ((r - gt) * (1 + r) ** years)


def implied_growth(enterprise_value, fcf0, years, discount_rate, terminal_growth, lo=-0.5, hi=1.0):
    """Solve EV = DCF(g) for g by bisection. One assumption set -> one SCENARIO value."""
    miss = _missing(enterprise_value=enterprise_value, fcf0=fcf0, years=years, discount_rate=discount_rate, terminal_growth=terminal_growth)
    if miss:
        return _result("UNKNOWN", missing=miss, card="RP-015")
    if fcf0 <= 0:
        return _result("UNKNOWN", card="RP-015", note="NON_POSITIVE_FCF0: 성장률 역산이 정의되지 않는다")
    if discount_rate <= terminal_growth:
        return _result("UNKNOWN", card="RP-015", note="DISCOUNT_RATE_NOT_ABOVE_TERMINAL_GROWTH")
    f_lo = _dcf(fcf0, lo, years, discount_rate, terminal_growth) - enterprise_value
    f_hi = _dcf(fcf0, hi, years, discount_rate, terminal_growth) - enterprise_value
    if f_lo * f_hi > 0:
        return _result("UNKNOWN", card="RP-015", note="NO_ROOT_IN_BRACKET")
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = _dcf(fcf0, mid, years, discount_rate, terminal_growth) - enterprise_value
        if f_lo * f_mid <= 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    assumptions = [f"years={years}", f"discount_rate={discount_rate}", f"terminal_growth={terminal_growth}", "FCF 정의·순부채·주식수 일관"]
    return _result("SCENARIO", (lo + hi) / 2, assumptions=assumptions, card="RP-015")


def implied_growth_grid(enterprise_value, fcf0, years_set, discount_rates, terminal_growths):
    """RP-015. Every assumption combination; the spread is reported because it measures non-identification."""
    cells = []
    for n in years_set:
        for r in discount_rates:
            for gt in terminal_growths:
                res = implied_growth(enterprise_value, fcf0, n, r, gt)
                cells.append({"years": n, "discountRate": r, "terminalGrowth": gt, "status": res["status"], "impliedGrowth": res["value"], "note": res["note"]})
    vals = [c["impliedGrowth"] for c in cells if c["status"] == "SCENARIO"]
    if not vals:
        return _result("UNKNOWN", {"cells": cells}, card="RP-015", note="NO_SOLVABLE_CELL")
    return _result("SCENARIO", {"cells": cells, "min": min(vals), "max": max(vals), "spread": max(vals) - min(vals),
                                "solvable": len(vals), "total": len(cells)},
                   assumptions=["격자 전체가 결과다. 한 점을 '시장 기대'로 인용하지 않는다"], card="RP-015")


# ---------------------------------------------------------------- LLM context packet


def context_packet(ledger: Ledger, question: dict) -> dict:
    """Structured evidence an analyst arm (protocol arm C) receives. Contains no outcome and no price.

    Observed estimates are passed as EVIDENCE CONTEXT with their scope, uncertainty, sources and
    counter-evidence, never as transfer coefficients (``evidenceRole``).
    """
    result = plan(ledger, question)
    relevant = ledger.search(terms=question.get("terms", ()), variables=[question["target"], *question.get("givens", ())],
                             market=question.get("market"), industry=question.get("industry"))
    ids = sorted({h["id"] for h in relevant} | set(result["trace"]["used"]) | {c["by"] for c in result["trace"]["constraintsApplied"]})
    return {
        "question": question,
        "planStatus": result["status"],
        "cards": [{**{k: ledger.cards[i].get(k) for k in PACKET_FIELDS},
                   "sourceAccess": {s: ledger.doc["sources"][s].get("access") for s in ledger.cards[i]["sources"]},
                   "evidenceRole": "CONTEXT_NOT_TRANSFER_COEFFICIENT"} for i in ids],
        "trace": result["trace"],
        "rules": ["CANDIDATE 관계의 수치를 전이하지 않는다", "CONSTRAINT가 거부한 연결을 다시 제안하지 않는다", "같은 계보를 독립 근거로 세지 않는다", "근거가 없으면 UNKNOWN/HOLD"],
    }


def assert_no_forbidden_keys(obj) -> None:
    """Raise if an output carries a key from a fixed list that would read as an instruction.

    Key-list check only. It is not semantic validation and does not prevent advice written in prose.
    """
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in FORBIDDEN_OUTPUT_KEYS:
                raise ValueError(f"FORBIDDEN_OUTPUT_KEY:{k}")
            assert_no_forbidden_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            assert_no_forbidden_keys(v)


def validate_ledger(ledger: Ledger) -> list[str]:
    """Structural checks a reviewer can rerun. Returns problems; empty means valid."""
    req = ["id", "version", "title", "type", "relationKind", "inputs", "output", "economicMeaning", "scope", "horizonDays",
           "conditionsHold", "conditionsFail", "observedEffect", "uncertainty", "sources", "lineage", "counterEvidence",
           "dataLimits", "dependsOn", "allowedUse", "prohibitedInference", "nextTest", "use", "state"]
    problems = []
    for cid, c in sorted(ledger.cards.items()):
        for k in req:
            if k not in c:
                problems.append(f"{cid}:MISSING_FIELD:{k}")
        for v in [i["variable"] for i in c.get("inputs", [])] + [c.get("output", {}).get("variable")]:
            if v not in ledger.variables:
                problems.append(f"{cid}:UNKNOWN_VARIABLE:{v}")
        for s in c.get("sources", []):
            if s not in ledger.doc["sources"]:
                problems.append(f"{cid}:UNKNOWN_SOURCE:{s}")
        for d in c.get("dependsOn", []) + c.get("conflictsWith", []):
            if d not in ledger.cards:
                problems.append(f"{cid}:UNKNOWN_DEPENDENCY:{d}")
        if c.get("causalVerified") or c.get("liveAuthorized"):
            problems.append(f"{cid}:FORBIDDEN_FLAG")
        for slot in c.get("inputs", []) + [c.get("output", {})]:
            canon = ledger.variables.get(slot.get("variable"))
            if canon and any(slot.get(k) != canon[k] for k in ("unit", "frequency", "entityLevel")):
                problems.append(f"{cid}:NON_CANONICAL_VARIABLE_METADATA:{slot['variable']}")
        if (c["relationKind"] == "IDENTITY" and c["type"] != "A") or (c["relationKind"] == "CAUSAL_HYPOTHESIS" and c["type"] != "C"):
            problems.append(f"{cid}:TYPE_KIND_CONFLICT")
        if c["relationKind"] in {"ASSOCIATION", "CONTEMPORANEOUS_ASSOCIATION", "CAUSAL_HYPOTHESIS"} and c["use"] == "IDENTITY_CALC":
            problems.append(f"{cid}:NON_IDENTITY_USED_AS_CALC")
        if c["use"] == "CONSTRAINT_ONLY" and not c.get("blocks") and not c.get("missingVariables"):
            problems.append(f"{cid}:CONSTRAINT_WITHOUT_BLOCKS")
        if c["state"].startswith("EXTERNAL") and c["use"] == "IDENTITY_CALC":
            problems.append(f"{cid}:EXTERNAL_HYPOTHESIS_AS_CALC")
    return problems
