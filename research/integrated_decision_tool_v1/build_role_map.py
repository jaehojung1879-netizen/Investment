"""Research role map: every PR #1..latest deduplicated into research units, each unit
assigned one role in the decision chain.

Inputs (committed, no network):
  pr-index.json      every PR returned by GitHub REST (pulls?state=all), with the
                     research units its changed files touch
  roles-manual.json  hand-reviewed role, source path, applied function/field or unused
                     reason, verdict, market, period, constraints, corrections
  roles-triage-106.json  second review of every unit the manual file did not cover:
                     one of eight decision categories, the decision it changes (appliedAt,
                     resolved like the manual entries) or why it changes none

Units the manual file does not cover are PRESERVE_ONLY until reviewed; a keyword rule only
suggests a roleHint (KEYWORD_RULE_UNREVIEWED), so no unreviewed or refuted study can enter a decision.
Nothing here is an alpha score.

    python3 -I research/integrated_decision_tool_v1/build_role_map.py
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROLES = ("DISCOVERY", "ECONOMIC_ANALYSIS", "RISK_ENTRY", "ALLOCATION_REPLACEMENT",
         "COUNTER_EVIDENCE_DATA_CONSTRAINT", "PRESERVE_ONLY")

# GPT 7538529263 §2 minimum scope. Each number must be covered by a MANUAL entry.
REQUIRED_PRS = ([22, 35, 44, 55, 145, 131, 134, 135, 136, 138, 139, 140, 141, 212, 217,
                 310, 329, 331] + list(range(343, 370)) + [376, 382, 383, 391, 399]
                + list(range(400, 425)))
# Information families that must each have at least one manual unit.
REQUIRED_FAMILIES = ("ACADEMIC_FACTOR_PREMIA", "KR_K4_GROUP", "US_MOMENTUM_GROUP", "ETF_ALTERNATIVES",
                     "INDUSTRY_ALLOCATION", "WITHIN_INDUSTRY_SELECTION", "PRICE_LEADS_EARNINGS",
                     "EXPECTATION_FILTER", "CONTRACT_TO_EARNINGS", "COMPANY_EXPECTATIONS",
                     "MARKET_RISK_TIMING", "TURNOVER_HURDLE", "REPLACEMENT_RULES", "EARNINGS_SURPRISE",
                     "INSIDER_BUYS", "ML_MODEL", "MACRO_STRATEGY_SWITCH", "DELISTING", "DATA_FOUNDATION",
                     "FOUR_FACTOR_SLEEVES", "KR_FACTOR_MAP")

CATEGORIES = ("DISCOVERY", "ECONOMIC_ANALYSIS", "PRICE_EXPECTATION", "MARKET_RISK_ENTRY_EXIT",
              "ALLOCATION_CONCENTRATION", "HOLDING_REPLACEMENT", "COUNTER_EVIDENCE_DATA_RELIABILITY", "PRESERVE_ONLY")
ROLE_TO_CATEGORY = {"DISCOVERY": "DISCOVERY", "ECONOMIC_ANALYSIS": "ECONOMIC_ANALYSIS",
                    "RISK_ENTRY": "MARKET_RISK_ENTRY_EXIT", "ALLOCATION_REPLACEMENT": "ALLOCATION_CONCENTRATION",
                    "COUNTER_EVIDENCE_DATA_CONSTRAINT": "COUNTER_EVIDENCE_DATA_RELIABILITY", "PRESERVE_ONLY": "PRESERVE_ONLY"}
FAMILY_TO_CATEGORY = {"TURNOVER_HURDLE": "HOLDING_REPLACEMENT", "REPLACEMENT_RULES": "HOLDING_REPLACEMENT",
                      "EXPECTATION_FILTER": "PRICE_EXPECTATION", "COMPANY_EXPECTATIONS": "PRICE_EXPECTATION",
                      "PRICE_LEADS_EARNINGS": "PRICE_EXPECTATION"}


def category_of(entry: dict) -> str:
    return FAMILY_TO_CATEGORY.get(entry.get("family"), ROLE_TO_CATEGORY[entry["role"]])


KEYWORD_RULES = (  # first match wins; applied to the unit id
    (r"readiness|manifest|provenance|seal|execution-started|sha256|input-audit|environment|recovery", "PRESERVE_ONLY"),
    (r"calibration|inference|diagnostic|audit|validation|lineage|coverage|termination|terminal|xbrl|parsing|source|foundation|receipt|collection|data", "COUNTER_EVIDENCE_DATA_CONSTRAINT"),
    (r"market|risk|regime|macro|recovery|drawdown|prebreak", "RISK_ENTRY"),
    (r"portfolio|construction|selection|allocation|switch|breadth|hurdle", "ALLOCATION_REPLACEMENT"),
    (r"industry|economic|expectation|earnings|fundamental|event|guidance|narrative|reasoning", "ECONOMIC_ANALYSIS"),
    (r"alpha|discovery|screen|tournament|search|strategy|factor|cocktail|momentum|value", "DISCOVERY"),
)


def keyword_role(unit: str) -> str:
    for pat, role in KEYWORD_RULES:
        if re.search(pat, unit):
            return role
    return "PRESERVE_ONLY"


def _walk(obj, path: str) -> bool:
    """Resolve a dotted path whose keys may themselves contain dots or '#' (longest key first)."""
    if path == "":
        return True
    if not isinstance(obj, dict):
        return False
    for key in sorted(obj, key=len, reverse=True):
        if path == key:
            return True
        if path.startswith(key + ".") and _walk(obj[key], path[len(key) + 1:]):
            return True
    return False


def resolve_applied(ref: str, base: Path = HERE) -> bool:
    """'file.json#a.b' must be a key path in that JSON; 'file.py:NAME[.KEY]' must be defined in that file."""
    if "#" in ref.split(":")[0] and ref.split("#")[0].endswith(".json"):
        f, path = ref.split("#", 1)
        return (base / f).exists() and _walk(json.loads((base / f).read_text()), path)
    if ":" in ref:
        f, ident = ref.split(":", 1)
        if not (base / f).exists():
            return False
        text = (base / f).read_text()
        name, _, key = ident.partition(".")
        defined = re.search(rf"^(def {name}\(|{name} = )", text, re.M) is not None
        return defined and (not key or f'"{key}"' in text)
    return False


def build(index: dict, manual: dict, triage: dict | None = None) -> dict:
    prs = {p["n"]: p for p in index["prs"]}
    entries = [dict(e, category=category_of(e)) for e in manual["entries"]]
    reviewed = {t["unitId"]: t for t in (triage or {}).get("entries", [])}
    for t in reviewed.values():
        if t["category"] not in CATEGORIES:
            raise ValueError(f"unknown category {t['category']} in {t['unitId']}")
        if (t["appliedAt"] is None) == (t["unusedReason"] is None):
            raise ValueError(f"{t['unitId']}: exactly one of appliedAt / unusedReason")
    for e in entries:
        if e["role"] not in ROLES:
            raise ValueError(f"unknown role {e['role']} in {e['unitId']}")
        if (e["appliedAt"] is None) == (e["unusedReason"] is None):
            raise ValueError(f"{e['unitId']}: exactly one of appliedAt / unusedReason")
        for n in e["prs"]:
            if n not in prs:
                raise ValueError(f"{e['unitId']}: PR #{n} not in pr-index")
        if e["role"] == "DISCOVERY" and e.get("registryCategory") == "A":
            raise ValueError(f"{e['unitId']}: a refuted (registry A) unit cannot be a discovery route")
    covered_prs = {n for e in entries for n in e["prs"]}
    manual_paths = [e["sourcePath"].rstrip("/") for e in entries]

    def manual_for(unit: str):
        for e, path in zip(entries, manual_paths):
            if path == unit or path.startswith(unit + "/") or unit.startswith(path):
                return e["unitId"]
        return None

    units = {}
    for p in index["prs"]:
        for u in p["researchUnits"]:
            units.setdefault(u, []).append(p["n"])
    keyword_units = []
    for u, ns in sorted(units.items()):
        mid = manual_for(u)
        if mid is None and u in reviewed:
            t = reviewed[u]
            keyword_units.append({"unitId": u, "prs": ns, "role": t["category"], "basis": "TRIAGE_REVIEWED",
                                  "originalVerdict": t["originalVerdict"], "decisionEffect": t["decisionEffect"],
                                  "appliedAt": t["appliedAt"], "unusedReason": t["unusedReason"]})
        elif mid is None and not (set(ns) & covered_prs):
            keyword_units.append({"unitId": u, "prs": ns, "role": "PRESERVE_ONLY", "roleHint": keyword_role(u),
                                  "basis": "KEYWORD_RULE_UNREVIEWED"})
        elif mid is None:
            keyword_units.append({"unitId": u, "prs": ns, "role": "PRESERVE_ONLY", "roleHint": keyword_role(u),
                                  "basis": "KEYWORD_RULE_PR_COVERED_BY_MANUAL",
                                  "manualEntriesForSamePr": sorted({e["unitId"] for e in entries if set(e["prs"]) & set(ns)})})
    non_research = [n for n, p in prs.items() if not p["researchUnits"] and n not in covered_prs]
    missing_required = [n for n in REQUIRED_PRS if n not in covered_prs]
    unresolved = [e["unitId"] for e in entries if e["appliedAt"] and not resolve_applied(e["appliedAt"])]
    unresolved += [k["unitId"] for k in keyword_units if k.get("appliedAt") and not resolve_applied(k["appliedAt"])]
    families = {e["family"] for e in entries}
    missing_families = [f for f in REQUIRED_FAMILIES if f not in families]
    return {
        "schema": "research-role-map-v1",
        "inputs": {"prIndex": "pr-index.json", "manual": "roles-manual.json", "prCount": len(prs),
                   "prRange": [min(prs), max(prs)]},
        "summary": {
            "manualUnits": len(entries),
            "manualByRole": {r: sum(e["role"] == r for e in entries) for r in ROLES},
            "manualApplied": sum(e["appliedAt"] is not None for e in entries),
            "manualUnused": sum(e["unusedReason"] is not None for e in entries),
            "keywordUnits": len(keyword_units),
            "keywordUnreviewed": sum(k["basis"] == "KEYWORD_RULE_UNREVIEWED" for k in keyword_units),
            "triageReviewed": sum(k["basis"] == "TRIAGE_REVIEWED" for k in keyword_units),
            "triageApplied": sum(k["basis"] == "TRIAGE_REVIEWED" and k["appliedAt"] is not None for k in keyword_units),
            "byCategory": {c: sum(e["category"] == c for e in entries)
                           + sum(k["role"] == c and k["basis"] == "TRIAGE_REVIEWED" for k in keyword_units)
                           for c in CATEGORIES},
            "nonResearchPrs": len(non_research),
            "prsCoveredByManual": len(covered_prs),
            "missingRequiredPrs": missing_required,
            "missingRequiredFamilies": missing_families,
            "unresolvedAppliedAt": unresolved,
        },
        "manual": entries,
        "keywordUnits": keyword_units,
        "nonResearchPrs": [{"n": n, "title": prs[n]["title"]} for n in sorted(non_research)],
    }


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default=str(HERE / "pr-index.json"))
    ap.add_argument("--manual", default=str(HERE / "roles-manual.json"))
    ap.add_argument("--triage", default=str(HERE / "roles-triage-106.json"))
    ap.add_argument("--out", default=str(HERE / "research-role-map.json"))
    a = ap.parse_args(argv)
    triage = json.loads(Path(a.triage).read_text()) if Path(a.triage).exists() else None
    out = build(json.loads(Path(a.index).read_text()), json.loads(Path(a.manual).read_text()), triage)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(out["summary"], ensure_ascii=False))
    if any(out["summary"][k] for k in ("missingRequiredPrs", "missingRequiredFamilies", "unresolvedAppliedAt")):
        raise SystemExit("required coverage missing")


if __name__ == "__main__":
    main()
