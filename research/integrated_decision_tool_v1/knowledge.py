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

STRUCTURAL_METHODS = {"MEMORY", "POWER_EQUIPMENT", "SHIPBUILDING", "PLATFORM_SOFTWARE", "REFINING_CHEM", "AUTO"}
LOOK_THROUGH_MIN = 0.02  # a benchmark weight above this makes the benchmark comparison part of the thesis


def _load(p: Path) -> dict:
    return json.loads(p.read_text())


def applicable(row: dict, method: str, routes: list[dict], look_through: float | None, asset_type: str,
               *, contract_evidence: bool = False) -> list[tuple[str, str]]:
    """(ledger id, reason) pairs that apply to this asset, in ledger order. ETFs get the product/benchmark entries."""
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
    if "KR_VALUE" in rids or "KR_CONTRARIAN" in rids:
        out.append(("INDUSTRY_ALLOCATION_VS_WITHIN_INDUSTRY_SELECTION",
                    "Korean value candidate: the past edge was industry allocation, not the rank inside the industry"))
    if look_through is not None and look_through >= LOOK_THROUGH_MIN:
        out.append(("CAP_WEIGHT_CONCENTRATION_AND_BENCHMARK",
                    f"benchmark already holds {look_through:.1%}: a direct position is an overweight on top of it"))
    out.append(("SCENARIO_VALUATION_BY_AGENT", "every analysis: a base case is a scenario, never an expected return"))
    return out


def packet_items(row: dict, method: str, routes: list[dict], look_through: float | None, asset_type: str,
                 *, contract_evidence: bool = False) -> list[dict]:
    led = {e["id"]: e for e in _load(LEDGER)["entries"]}
    codex = _load(CODEX)["information"]
    items = []
    for lid, why in applicable(row, method, routes, look_through, asset_type, contract_evidence=contract_evidence):
        e = led[lid]
        cx = [c for c in codex if lid in c.get("claudeLedgerEntries", [])]
        items.append({
            "id": lid, "information": e["information"], "applicableBecause": why,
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
