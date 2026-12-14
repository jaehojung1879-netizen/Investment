"""Company-specific research knowledge for the analysis packet (policy v4, prompt v3).

The v2 packet handed every company the same general list. Here each company receives only the entries of the
information ledger (information-ledger-v1.json) that apply to it, each with WHY it applies (its route, its industry
method, its own metric value, its weight in the benchmark), the own-evidence numbers, the scope and the failure
conditions, and the matching Codex decision-evidence entry (codex_decision_evidence_20261210.json). Prompt v3 makes the
analyst account for every item it was given (knowledgeApplied), and the validator refuses an output that skips one or
cites one it was not given, so the run record shows which research reached which judgment.

Facts are separate from knowledge: quantitative position and sourced fact checks go to BOTH arms of the
with/without-knowledge comparison, so the two arms judge the same facts.
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEDGER = HERE / "information-ledger-v1.json"
CODEX = HERE / "codex_decision_evidence_20261210.json"

STRUCTURAL_METHODS = {"MEMORY", "POWER_EQUIPMENT", "SHIPBUILDING", "PLATFORM_SOFTWARE", "REFINING_CHEM", "AUTO",
                      "SEMICONDUCTORS"}
# Industries whose revenue is a customer's capital spending: the contract-to-cash question applies without a route.
CAPEX_DRIVEN_METHODS = {"MEMORY", "SEMICONDUCTORS", "POWER_EQUIPMENT", "SHIPBUILDING"}
# Cyclical industries: the downside case carries the risk; market-direction timing failed (#415, C0/C1).
CYCLICAL_METHODS = {"MEMORY", "SEMICONDUCTORS", "SHIPBUILDING", "REFINING_CHEM", "AUTO", "ENERGY_E&P"}
KNOWN_METHODS = {"MEMORY", "BANK", "INSURANCE", "SHIPBUILDING", "AUTO", "ENERGY_E&P", "REFINING_CHEM", "PHARMA",
                 "PLATFORM_SOFTWARE", "POWER_EQUIPMENT", "TELECOM_UTILITY", "CONSUMER", "GENERIC", "INDEX",
                 "SEMICONDUCTORS", "HOLDING", "FINANCIALS"}
# Which part of an analysis a piece of information can legitimately move. A K-arm claim that it "changed the
# judgment" is credited only when the G-K difference shows up in one of these channels (compare.explain_pair).
CHANNELS = {
    "VALUE_PRICE_VS_CASH_EARNINGS_BOOK": ("VALUATION_MULTIPLE", "CASH_BRIDGE_AND_DISTRIBUTIONS", "STATUS"),
    "PROFITABILITY_LEVEL_AND_PERSISTENCE": ("EARNINGS_OUTLOOK", "DURATION_OR_CYCLE_VIEW"),
    "PRICE_MOMENTUM_12_1": ("STATUS", "DOWNSIDE_RISK_VIEW"),
    "FACTOR_MIX_NOT_INTERSECTION": ("STATUS",),
    "CAP_WEIGHT_CONCENTRATION_AND_BENCHMARK": ("STATUS",),
    "INDUSTRY_ALLOCATION_VS_WITHIN_INDUSTRY_SELECTION": ("STATUS",),
    "STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS": ("EARNINGS_OUTLOOK", "DURATION_OR_CYCLE_VIEW", "DOWNSIDE_RISK_VIEW"),
    "SCENARIO_VALUATION_BY_AGENT": ("VALUATION_MULTIPLE", "STATUS"),
    "HOLDING_PERIOD_TURNOVER_REPLACEMENT": ("STATUS",),
    "MARKET_RISK_AND_TIMING": ("DOWNSIDE_RISK_VIEW", "STATUS"),
    "ETF_PRODUCT_RECORDS": ("STATUS",),
    "DATA_RELIABILITY_AND_SOURCES": ("DIFFERENT_FACTS_READ", "STATUS"),
    "REGION_ALLOCATION": ("STATUS",),
    "CONTRACT_TO_CASH_VS_RETURN_TRANSMISSION": ("EARNINGS_OUTLOOK", "DURATION_OR_CYCLE_VIEW", "DIFFERENT_FACTS_READ"),
    "NOT_USED_EXHAUSTED_INFORMATION_SETS": ("STATUS",),
    "QUANT_MODEL_OVERRIDE_DISCIPLINE": ("STATUS",),
}


def method_code(method: str | None) -> str:
    """The industry method as a code. Older theses stored a paragraph here; routing on that text silently failed
    (a MEMORY name missed the structural-change card), and passing the paragraph on carried an earlier view."""
    import re
    head = re.match(r"\s*([A-Z][A-Z_&]*)", method or "")
    code = head.group(1) if head else "GENERIC"
    if code.startswith("SEMICONDUCTOR"):
        return "SEMICONDUCTORS"
    return code if code in KNOWN_METHODS else "GENERIC"


def evidence_status(entry: dict) -> str:
    """How far the information is established, read from the ledger fields; refuted uses stay in failureConditions."""
    if entry.get("netInvestableValidated") is True:
        return "NET_INVESTABLE_SUPPORTED"
    if isinstance(entry.get("netInvestableValidated"), str):
        return "NET_SUPPORTED_IN_SCOPE_ONLY"
    level = entry["basis"]["level"]
    if level in {"ACADEMIC", "OWN_HISTORICAL", "LIVE_PRODUCT"}:
        return "GROSS_OR_HISTORICAL_ONLY"
    return "MECHANISM_UNTESTED"
LOOK_THROUGH_MIN = 0.02  # a benchmark weight above this makes the benchmark comparison part of the thesis


def _load(p: Path) -> dict:
    return json.loads(p.read_text())


def applicable(row: dict, method: str, routes: list[dict], look_through: float | None, asset_type: str,
               *, contract_evidence: bool = False, quant_status: str | None = None) -> list[tuple[str, str]]:
    """(ledger id, reason) pairs that apply to this asset, in ledger order. ETFs get the product/benchmark entries."""
    method = method_code(method)
    rids = {r["route"] for r in routes}
    # Codex snapshot routes (CODEX_<ROUTE>) mean the same information as the in-repo scan's routes
    codex = {r[len("CODEX_"):] for r in rids if r.startswith("CODEX_")}
    rids |= {f"{m}_{c}" for c in codex & {"VALUE", "MOMENTUM", "PROFITABILITY"} for m in ("KR", "US")}
    if codex & {"EARNINGS_CHANGE", "RECOVERY", "INDUSTRY_SUPPLY", "ECONOMIC_LINK"}:
        rids.add("KR_EARNINGS_CHANGE")
    mom = row.get("mom121") if row.get("mom121") is not None else row.get("ret_12_1")
    if mom is None:
        mom = ((row.get("metrics") or {}).get("momentum121") or {}).get("value")
    out = []
    if asset_type == "ETF":
        return [("ETF_PRODUCT_RECORDS", "the asset is an ETF competing for the same capital"),
                ("CAP_WEIGHT_CONCENTRATION_AND_BENCHMARK", "index concentration decides what the ETF holds")]
    out.append(("VALUE_PRICE_VS_CASH_EARNINGS_BOOK", "every stock: what the current price requires"
                + ("; found by the value route" if rids & {"KR_VALUE", "US_VALUE", "KR_CONTRARIAN"} else "")))
    out.append(("PROFITABILITY_LEVEL_AND_PERSISTENCE", "every stock: is today's profitability the future level"
                + ("; found by the profitability route" if rids & {"KR_PROFITABILITY", "US_PROFITABILITY"} else "")))
    if rids & {"KR_MOMENTUM", "US_MOMENTUM"}:
        out.append(("PRICE_MOMENTUM_12_1", "found by the momentum route"))
    elif mom is not None and mom < 0:
        out.append(("PRICE_MOMENTUM_12_1", f"12-1 return {mom:+.1%}: the price may know something the filings do not"))
    earnings_routes = {"KR_EARNINGS_CHANGE", "KR_CONTRARIAN", "US_EARNINGS_CHANGE", "US_CONTRARIAN"}
    if contract_evidence:
        earnings_routes |= {"KR_INDUSTRY_SUPPLY", "US_INDUSTRY_SUPPLY"}
    if method in STRUCTURAL_METHODS or rids & earnings_routes:
        out.append(("STRUCTURAL_CHANGE_VS_PAST_NORMAL_EARNINGS",
                    f"industry method {method}" if method in STRUCTURAL_METHODS else "found by an earnings-path route"))
    if contract_evidence and rids & {"KR_ECONOMIC_LINK", "US_ECONOMIC_LINK", "KR_INDUSTRY_SUPPLY", "US_INDUSTRY_SUPPLY"}:
        out.append(("CONTRACT_TO_CASH_VS_RETURN_TRANSMISSION",
                    "dated economic-link or industry-supply evidence; test quantity, terms and collections"))
    elif method in CAPEX_DRIVEN_METHODS:
        out.append(("CONTRACT_TO_CASH_VS_RETURN_TRANSMISSION",
                    f"industry method {method}: revenue is customers' capital spending; test volume, terms, capacity "
                    "and collections rather than the customers' own momentum"))
    if "KR_VALUE" in rids or "KR_CONTRARIAN" in rids:
        out.append(("INDUSTRY_ALLOCATION_VS_WITHIN_INDUSTRY_SELECTION",
                    "Korean value candidate: the past edge was industry allocation, not the rank inside the industry"))
    if look_through is not None and look_through >= LOOK_THROUGH_MIN:
        out.append(("CAP_WEIGHT_CONCENTRATION_AND_BENCHMARK",
                    f"benchmark already holds {look_through:.1%}: a direct position is an overweight on top of it"))
    if method in CYCLICAL_METHODS or (mom is not None and mom < 0):
        out.append(("MARKET_RISK_AND_TIMING", "cyclical or falling price: the bear case and the position size carry "
                    "the risk; market direction is not a reason to buy or sell"))
    if quant_status and quant_status != "NOT_IN_QUANT_CANDIDATE_FILE":
        out.append(("QUANT_MODEL_OVERRIDE_DISCIPLINE", f"the quant model's status is {quant_status}: a revision in "
                    "either direction names the specific information the model lacks"))
    out.append(("SCENARIO_VALUATION_BY_AGENT", "every analysis: a base case is a scenario, never an expected return"))
    return out


def packet_items(row: dict, method: str, routes: list[dict], look_through: float | None, asset_type: str,
                 *, contract_evidence: bool = False, quant_status: str | None = None) -> list[dict]:
    led = {e["id"]: e for e in _load(LEDGER)["entries"]}
    codex = _load(CODEX)["information"]
    items = []
    for lid, why in applicable(row, method, routes, look_through, asset_type, contract_evidence=contract_evidence,
                               quant_status=quant_status):
        e = led[lid]
        cx = [c for c in codex if lid in c.get("claudeLedgerEntries", [])]
        items.append({
            "id": lid, "information": e["information"], "applicableBecause": why,
            "evidenceStatus": evidence_status(e), "canMove": list(CHANNELS.get(lid, ())),
            "basis": e["basis"], "ownEvidence": [o["text"] for o in e["ownEvidence"]],
            "netInvestableValidated": e["netInvestableValidated"], "scope": e["conditions"],
            "failureConditions": e["failureConditions"], "decisionUse": e["decisionUse"],
            "codex": [{k: c.get(k) for k in ("id", "use", "localEvidence", "netEvidence", "failed", "liveInputs")}
                      for c in cx]})
    return items


def validate_knowledge_applied(analysis: dict, packet: dict) -> list[str]:
    given = {k["id"] for k in packet.get("applicableKnowledge") or []}
    if not given:
        return []
    errs = []
    got = analysis.get("knowledgeApplied")
    if not isinstance(got, list):
        return ["missing knowledgeApplied"]
    ids = [g.get("id") for g in got if isinstance(g, dict)]
    for x in sorted(given - set(ids)):
        errs.append(f"knowledgeApplied misses {x}")
    for x in sorted(set(ids) - given):
        errs.append(f"knowledgeApplied cites {x}, which the packet did not give")
    for g in got:
        if not isinstance(g, dict):
            continue
        if g.get("effect") not in ("CHANGED_JUDGMENT", "CONFIRMED", "CONTRADICTED_BY_COMPANY_FACTS", "NOT_DECISIVE"):
            errs.append(f"knowledgeApplied {g.get('id')} effect {g.get('effect')} not allowed")
        if not (g.get("how") or "").strip():
            errs.append(f"knowledgeApplied {g.get('id')} without how")
    return errs


def credit(knowledge_applied: list[dict], explanation: dict) -> list[dict]:
    """Credit a research card only where its channel moved between the arms; the arm's own word is not enough.

    CREDIT_CANDIDATE still means one run per arm: until run variance is measured it is a candidate, not a finding."""
    moved = {d["cause"] for d in explanation.get("drivers", [])}
    if explanation.get("statusDiffers"):
        moved.add("STATUS")
    noise = "WITHIN_RUN_VARIANCE" in moved or explanation.get("runVariance", {}).get("status") != "MEASURED"
    out = []
    for item in knowledge_applied or []:
        lid = item.get("id")
        channels = set(CHANNELS.get(lid, ()))
        hit = sorted(channels & moved)
        if item.get("effect") != "CHANGED_JUDGMENT":
            verdict = "NOT_CLAIMED"
        elif not hit:
            verdict = "CLAIM_WITHOUT_CHANNEL_DIFFERENCE"
        else:
            verdict = "CREDIT_CANDIDATE_RUN_VARIANCE_UNMEASURED" if noise else "CREDITED"
        out.append({"id": lid, "claimedEffect": item.get("effect"), "channels": sorted(channels),
                    "channelsMoved": hit, "verdict": verdict})
    return out
