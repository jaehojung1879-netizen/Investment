"""Integrated Investment Decision Tool v1 (research; not a target weight, not an order).

One path: existing quant producers discover -> economic theses review -> alternatives compared ->
hold / buy-add / observe / reduce-exit / re-enter decision records -> (performance verification is the
separately approved backtest, see BACKTEST-PREREG-ko.md).

    python3 -I research/integrated_decision_tool_v1/decide.py \
        --manifest research/integrated_decision_tool_v1/manifest-20261209.json

Everything the run reads is named in the manifest and hashed into the output; the same manifest and
inputs reproduce byte-identical outputs. No network, no clock: the as-of date comes from the manifest.

Reused, not re-implemented:
  join            port of #423 integrate-existing-evidence.cjs (verified equal to its committed output)
  leg validity    #424 apply_research_routes.kr_record / us_record (accounting class, valid/invalid legs)
  group producers #416 kr_vmp_model_portfolio_v1/build.py, active_alpha_portfolio_v1/us_book.py (inputs)
Replaced (GPT 7538529263): #424 decide() -- price direction capped levels, #409 applied to every
independent thesis, independent theses could not exceed "observe".
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# Inputs written outside the repository are named "../outputs/..." in manifests (the folder beside the clone).
# INVESTMENT_PRIVATE_ROOT points those at a private folder instead, so private inputs never enter the public repo.
PRIVATE_ROOT_ENV = "INVESTMENT_PRIVATE_ROOT"


def resolve(rel) -> Path:
    """A manifest path: repository-relative, or '../x' under $INVESTMENT_PRIVATE_ROOT when it is set."""
    rel = str(rel)
    private = os.environ.get(PRIVATE_ROOT_ENV)
    if rel.startswith("../") and private:
        return Path(private) / rel[3:]
    return ROOT / rel

_spec = importlib.util.spec_from_file_location(
    "apply_research_routes", ROOT / "research/investment_opportunities_v1/apply_research_routes.py")
ROUTES = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ROUTES)

_discovery_spec = importlib.util.spec_from_file_location("decision_discovery", HERE / "discovery.py")
DISCOVERY = importlib.util.module_from_spec(_discovery_spec)
_discovery_spec.loader.exec_module(DISCOVERY)

FIN_TICKERS = ["105560.KS", "055550.KS", "086790.KS", "402340.KS", "034730.KS"]  # as in #423 join
LEGACY_DECISION_KEYS = ("researchSupport", "counterEvidence", "againstNormalizationBearCase", "level", "verdict", "reason")


def parse(path: Path) -> dict:
    return json.loads(re.sub(r":\s*(NaN|-?Infinity)(?=\s*[,}])", ": null", path.read_text()))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- join (#423 port)
def join_candidates(k: dict, u: dict, notes: dict) -> dict:
    """Python port of #423 integrate(); field for field."""
    km = {x["ticker"]: x for x in k["holdings"]}
    um = {x["ticker"]: x for x in u["holdings"]}
    sp = u["books"]["SPMO_REPLICA_SP500"]["weights"]
    nd = u["books"]["SPMO_REPLICA_NDX"]["weights"]
    spy = u["books"]["SP500_CAPWEIGHT_PROXY(SPY)"]["weights"]
    qqq = u["books"]["NDX_CAPWEIGHT_PROXY(QQQ)"]["weights"]

    def note(t):
        n = notes.get(t)
        return {"name": n[0], "status": n[1], "implication": n[2]} if n else None

    kr_ids = sorted(set(km) | {t for t in notes if DISCOVERY.market_region(t) == "KR"})
    us_ids = sorted(set(um) | set(sp) | set(nd) | {t for t in notes if DISCOVERY.market_region(t) == "US"})
    leg_route = {"ocf_me": "K_VALUE", "ope_be": "K_PROFIT", "ret_12_1": "K_MOM"}
    kr = []
    for t in kr_ids:
        h, n = km.get(t), note(t)
        legs = (h or {}).get("legs") or []
        ind = (h or {}).get("industry")
        fin = bool(ind and re.search(r"FINANC|BANK|INSUR|HOLDING", ind)) or t in FIN_TICKERS
        kr.append({
            "ticker": t, "name": (h or {}).get("name") or (n or {}).get("name") or t,
            "sourceMember": bool(h), "sourceLegs": legs if h else None,
            "sourceLegWeights": h.get("legWeights") if h else None, "sourceWeight": h.get("weight") if h else None,
            "industry": ind, "price": h.get("close") if h else None, "sourceSignalDate": k["signalDate"],
            "metrics": {"ocfMe": h["ocf_me"], "opBe": h["ope_be"], "mom121": h["ret_12_1"]} if h else None,
            "filing": h.get("filing") if h else None, "evidenceRoutes": [leg_route[x] for x in legs],
            "accountingReview": fin, "economicReview": n, "decisionScope": "RESEARCH_CANDIDATE_NOT_TARGET_WEIGHT"})
    us = []
    for t in us_ids:
        h, n = um.get(t), note(t)
        mw, nw = sp.get(t), nd.get(t)
        us.append({
            "ticker": t, "name": (h or {}).get("name") or (n or {}).get("name") or t,
            "primaryMember": bool(h), "sourceFamilies": h.get("families") if h else None,
            "sourcePrimaryWeight": h.get("weight") if h else None,
            "sp500MomentumProxyWeight": mw, "ndxMomentumProxyWeight": nw,
            "sp500MarketProxyWeight": spy.get(t), "ndxMarketProxyWeight": qqq.get(t),
            "price": h.get("close") if h else None, "sourceSignalDate": u["asOf"],
            "metrics": ({"ocfMe": h.get("ocfMe"), "opBe": h.get("opBe"), "mom121": h.get("mom121"),
                         "fcfMe": h.get("fcfMe"), "vol252": h.get("vol252")} if h else None),
            "filing": h.get("filing") if h else None,
            "evidenceRoutes": (["U_VALUE_PROFIT"] if h else []) + (["U_MOM"] if (mw is not None or nw is not None) else []),
            "equityReview": bool(h) and (h.get("filing") or {}).get("equityFrom") != "2026-Q3",
            "economicReview": n, "decisionScope": "RESEARCH_CANDIDATE_NOT_TARGET_WEIGHT"})
    return {"kr": kr, "us": us}


# ---------------------------------------------------------------- theses
def falsifier_state(f: dict, as_of: str) -> dict:
    """Evaluate one falsifier at as_of from its dated observation.

    An observation counts only once it was public (disclosedOn <= as_of). A value without a disclosure
    date is a data error, never silently used. An observation public before the rule's own effective
    date is still applied: a threshold already crossed when it was written is an authoring defect, and the
    thesis is withdrawn rather than the threshold re-specified (knownBeforeRule records it)."""
    obs = f.get("observed")
    out = {"id": f["id"], "state": "UNKNOWN"}
    if obs is None:
        return out
    disclosed = f.get("observedDisclosedOn")
    if not disclosed:
        raise ValueError(f"{f['id']}: observed value without observedDisclosedOn")
    if disclosed > as_of:
        return {**out, "pendingObservationDisclosedOn": disclosed}
    thr, op = f["threshold"], f["comparator"]
    num = (int, float)
    if not isinstance(thr, num) or isinstance(thr, bool):
        # an event condition ("발생", "true") is not machine-evaluable: it stays with the agent's next review
        return {**out, "kind": "EVENT_CONDITION", "observedText": obs, "observedDisclosedOn": disclosed}
    if not isinstance(obs, num) or isinstance(obs, bool):
        # a prose observation ("약 170", "3조원 초과") is never parsed into a number by this tool
        return {**out, "kind": "UNPARSED_OBSERVATION", "observedText": obs, "observedDisclosedOn": disclosed}
    hit = {"<": lambda a, b: a < b, ">": lambda a, b: a > b, "==": lambda a, b: a == b}[op](obs, thr)
    eff = f.get("ruleEffectiveFrom")
    return {**out, "state": "TRIGGERED" if hit else "NOT_TRIGGERED", "observed": obs,
            "observedPeriodEnd": f.get("observedPeriodEnd"), "observedDisclosedOn": disclosed,
            "ruleEffectiveFrom": eff, "knownBeforeRule": bool(eff and disclosed < eff)}


def thesis_index(theses: dict, carry: dict, notes: dict) -> dict:
    """Deep/light theses win; otherwise the 38 prior reviews with the corrections file applied."""
    out = {}
    for t, n in notes.items():
        ov = carry["overrides"].get(t)
        out[t] = {"ticker": t, "name": n[0], "reviewDepth": "CARRYOVER",
                  "status": ov["status"] if ov else carry["defaultStatusMap"][n[1]],
                  "evidenceSufficiency": "PARTIAL_SECONDARY_SOURCES", "conditions": ov["conditions"] if ov else [],
                  "correction": ov["correction"] if ov else None, "priorStatus": n[1], "priorImplication": n[2],
                  "falsifiers": [], "cluster": None,
                  "validUntil": ov.get("validUntil") if ov else None,
                  "nextEvent": ov.get("nextEvent") if ov else None}
    for th in theses["theses"]:
        prior = out.get(th["ticker"])
        out[th["ticker"]] = {**th, "priorStatus": prior["priorStatus"] if prior else None}
    return out


def load_theses(m: dict) -> dict:
    """Thesis index for one manifest: prior reviews + corrections, then dated theses, then agent overlays
    (later overlays replace earlier entries for the same ticker)."""
    inp = {k: (resolve(v) if v else None) for k, v in m["inputs"].items()}
    notes = json.loads(inp["economicNotes"].read_text())["notes"]
    idx = thesis_index(json.loads(inp["theses"].read_text()), json.loads(inp["carryover"].read_text()), notes)
    for rel in m.get("thesisOverlays", []):
        for th in json.loads(resolve(rel).read_text())["theses"]:
            prior = idx.get(th["ticker"])
            idx[th["ticker"]] = {**th, "priorStatus": (prior or {}).get("status")}
    for ticker, resolution in m.get("integratedReview", {}).get("adjudications", {}).items():
        thesis = idx[ticker]
        if (thesis.get("analysisRecord") != resolution["analysisRecord"]
                or resolution["decisionInputsAsOf"] > m["asOf"]):
            raise ValueError(f"Adjudication uses a different thesis or future information: {ticker}")
        idx[ticker] = {**thesis, "analysedOn": resolution["decisionInputsAsOf"],
                       "status": resolution.get("status", thesis["status"]),
                       "adjudication": resolution["reason"]}
    reconciliation = m["inputs"].get("factReconciliation")
    if reconciliation:
        apply_fact_reconciliation(idx, parse(resolve(reconciliation)), m["asOf"])
        if m.get("integratedReview"):
            for th in idx.values():
                if "factReconciliation" not in th and th.get("scenarioGrid"):
                    conditions = th.get("conditions") or []
                    types = th.get("conditionTypes") or [None] * len(conditions)
                    if len(types) != len(conditions):
                        raise ValueError(f"Mismatched conditions for {th['ticker']}")
                    th["factReconciliation"] = {"facts": [], "conditions": [
                        {"kind": kind, "text": value, "factIds": [],
                         "state": "PROSPECTIVE" if kind == "FUTURE_EVENT" else "OPEN"}
                        for kind, value in zip(types, conditions, strict=True)],
                        "originalStatus": th["status"], "note": "Unmapped prior conditions kept at their stated status."}
    return idx


def condition_digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def fact_digest(fact: dict) -> str:
    fields = ("factId", "status", "definition", "value", "unit", "period", "availableOn", "source")
    return condition_digest(json.dumps({k: fact.get(k) for k in fields}, sort_keys=True))


def apply_fact_reconciliation(idx: dict, bundle: dict, as_of: str) -> None:
    """Join economic facts by ID. A digest pins the legacy condition being replaced, not the fact match."""
    if bundle["schema"] != "decision-fact-reconciliation-v1" or bundle["asOf"] > as_of:
        raise ValueError("Ineligible fact reconciliation")
    for ticker, review in bundle["companies"].items():
        old = idx.get(ticker) or {}
        if not old and not review.get("revisedThesis"):
            raise ValueError(f"No economic review for {ticker}")
        original = old.get("conditions") or []
        types = old.get("conditionTypes") or [None] * len(original)
        if len(types) != len(original):
            raise ValueError(f"Mismatched conditions for {ticker}")
        facts = {f["id"]: f for f in review["facts"]}
        if len(facts) != len(review["facts"]):
            raise ValueError(f"Duplicate fact IDs for {ticker}")
        for fact in facts.values():
            if fact["state"] not in {"VERIFIED", "UNVERIFIED", "CONTRADICTED"}:
                raise ValueError(f"Invalid fact state: {fact['id']}")
            if fact["state"] != "UNVERIFIED" and (not fact.get("source") or not fact.get("period")
                    or not fact.get("unit") or not fact.get("availableOn") or fact["availableOn"] > as_of
                    or fact.get("value") is None):
                raise ValueError(f"Unusable primary fact: {fact['id']}")
        conditions = []
        for i, (kind, label) in enumerate(zip(types, original, strict=True)):
            binding = review["bindings"].get(str(i))
            if not binding:
                conditions.append({"kind": kind, "text": label, "factIds": [],
                                   "state": "OPEN" if kind != "FUTURE_EVENT" else "PROSPECTIVE"})
                continue
            if binding["conditionSha256"] != condition_digest(label):
                raise ValueError(f"Stale legacy condition binding: {ticker} {i}")
            for item in binding["replaces"]:
                refs = [facts[key]["state"] for key in item["factIds"]]
                state = ("PROSPECTIVE" if item["kind"] == "FUTURE_EVENT" else
                         "CONTRADICTED" if "CONTRADICTED" in refs else
                         "VERIFIED" if refs and all(ref == "VERIFIED" for ref in refs) else "OPEN")
                conditions.append({**item, "state": state})
        if any(int(i) not in range(len(original)) for i in review["bindings"]):
            raise ValueError(f"Unknown legacy condition: {ticker}")
        updated = old
        if review.get("revisedThesis"):
            path = resolve(review["revisedThesis"])
            revised = next(th for th in parse(path)["theses"] if th["ticker"] == ticker)
            updated = {**old, **revised, "priorStatus": old.get("status"),
                       "revisedInputSha256": sha256(path)}
        idx[ticker] = {**updated, "conditions": [c["text"] for c in conditions if c["state"] != "VERIFIED"],
                       "conditionTypes": [c["kind"] for c in conditions if c["state"] != "VERIFIED"],
                       "factReconciliation": {"facts": list(facts.values()), "conditions": conditions,
                                              "originalStatus": old.get("status"), "note": review["note"],
                                              "originalScenario": thesis_summary(old)}}


# ---------------------------------------------------------------- decisions
def direct_level(th: dict, policy: dict, as_of: str) -> tuple[int, str, list]:
    """A crossed falsifier withdraws the thesis only when it was declared WITHDRAW (a reliability event).
    An analyst-set threshold (onCross REVIEW, the default) sends the name back to the agent: the level stands,
    buying is blocked until the re-analysis is ingested."""
    dp = policy["directBook"]
    fstates = []
    for f in th.get("falsifiers") or []:
        st = falsifier_state(f, as_of)
        st["onCross"] = f.get("onCross", "REVIEW")
        st["thresholdBasis"] = f.get("thresholdBasis", "ANALYST_HYPOTHESIS")
        fstates.append(st)
    if any(s["state"] == "TRIGGERED" and s["onCross"] == "WITHDRAW" for s in fstates):
        return dp["falsifierTriggeredLevel"], "철회 조건 충족(WITHDRAW)", fstates
    status = th["status"]
    level = dp["statusToLevel"][status]
    if status == "SUPPORT" and any(c["kind"] == "FACT_VERIFICATION" and c["state"] != "VERIFIED"
                                  for c in th.get("factReconciliation", {}).get("conditions", [])):
        return 2, "중요한 현재 사실 미확인", fstates
    if status == "SUPPORT" and th.get("evidenceSufficiency") != dp["supportRequiresSufficiency"]:
        return dp["supportWithoutSufficiencyLevel"], "논거는 지지하나 원문 확인 전(증거 충분성 미달)", fstates
    why = {1: "논거·증거 충분", 2: "조건부: " + "; ".join(th.get("conditions") or []), 3: "관찰",
           4: "현재 가격 매력 부족", 5: "회피"}[level]
    if status == "DATA_BLOCKED":
        why = "자료 부족(UNKNOWN): 판정 보류"
    return level, why, fstates


def counter_evidence(rec: dict, th: dict | None, policy: dict) -> list:
    ce, out = policy["counterEvidence"], []
    mom = rec.get("mom121")
    if mom is not None and mom < 0:
        out.append({"ref": "#408", "kind": "ATTRIBUTE", "text": ce["#408"], "mom121": mom})
    if rec["validLegs"] == ["ocf_me"] and th is not None:
        out.append({"ref": "#406", "kind": "COUNTER", "text": ce["#406"]})
    cl = (th or {}).get("cluster") or rec.get("cluster")
    if cl in ("AI_MEMORY", "POWER_EQUIPMENT", "SHIPBUILDING", "AI_INFRA_POWER_COOLING"):
        out.append({"ref": "#410", "kind": "NOTE", "text": ce["#410"]})
    return out


# ---------------------------------------------------------------- common facts (economic fact units)
FACTS: dict = {"facts": {}, "settles": {}, "checks": {}}  # filled by run() from the manifest's factChecks input
VIEWS: dict = {}  # ticker -> [other analysts' judgments], from the manifest's analystViews input
TRIAGE: dict = {}  # ticker -> tier-2 low-cost review entry (analyze.py triage), a review priority only
EXTENDED: dict = {"on": False}  # integration fields; off for earlier manifests so their committed outputs reproduce


def condition_id(ticker: str, text: str) -> str:
    """Stable id of one thesis condition. A link in the facts ledger names this id, not a phrase, so two
    analysts wording the same fact differently cannot leave one side's check unread by the other."""
    return f"{ticker}:{hashlib.sha256(text.encode()).hexdigest()[:10]}"


def load_facts(path: Path | None, as_of: str | None = None) -> dict:
    out = {"facts": {}, "settles": {}, "checks": {}}
    if not path:
        return out
    doc = json.loads(path.read_text())
    for f in doc.get("facts", []):
        if f["factId"] in out["facts"]:
            raise ValueError(f"Duplicate fact ID: {f['factId']}")
        if as_of and f["status"] in {"VERIFIED", "PARTIAL", "CONTRADICTED"}:
            if (not f.get("availableOn") or not f.get("source") or not f.get("period")
                    or not f.get("unit") or f.get("value") is None):
                raise ValueError(f"Incomplete sourced fact: {f['factId']}")
            if f["availableOn"] > as_of:
                continue
        out["facts"][f["factId"]] = f
    for s in doc.get("settles", []):
        out["settles"][s["conditionId"]] = s
    for c in doc.get("checks", []):
        out["checks"].setdefault(c["ticker"], []).append(c)
    return out


def condition_states(th: dict, facts: dict | None = None) -> list[dict]:
    """Each condition with its id and state. FACT_VERIFICATION (a public fact) is SETTLED when every fact unit the
    ledger links to it is VERIFIED, or by a legacy dated check; RECLASSIFIED_FUTURE when the ledger records that
    the figure is not yet disclosed at the decision date (it is then priced as a future event, never verified);
    CONTRADICTED when a linked fact or check contradicts it. FUTURE_EVENT never blocks a buy."""
    facts = facts if facts is not None else FACTS
    t = th.get("ticker")
    conds = th.get("conditions") or []
    types = th.get("conditionTypes") or [None] * len(conds)
    out = []
    for i, text in enumerate(conds):
        ty = types[i] if i < len(types) else None
        cid = condition_id(t, text)
        st = {"id": cid, "type": ty, "text": text, "state": "OPEN" if ty == "FACT_VERIFICATION" else ty,
              "factIds": [], "note": None}
        link = facts["settles"].get(cid)
        legacy = next((c for c in facts["checks"].get(t, [])
                       if c.get("conditionPrefix") and c["conditionPrefix"] in text), None)
        if ty == "FACT_VERIFICATION" and link:
            st["factIds"], st["note"] = link.get("factIds", []), link.get("note")
            found = [facts["facts"].get(f) for f in st["factIds"]]
            if link.get("resolution") == "RECLASSIFIED_FUTURE":
                st["state"] = "RECLASSIFIED_FUTURE"
            elif any(f and f["status"] == "CONTRADICTED" for f in found):
                st["state"] = "CONTRADICTED"
            elif found and all(f and f["status"] == "VERIFIED" for f in found):
                st["state"] = "SETTLED"
            elif any(f and f["status"] == "VERIFIED" for f in found):
                st["state"] = "PARTIAL"
        elif ty == "FACT_VERIFICATION" and legacy:
            st["note"] = legacy.get("value")
            st["state"] = {"VERIFIED": "SETTLED", "CONTRADICTED": "CONTRADICTED"}.get(legacy["status"], "OPEN")
        out.append(st)
    return out


def facts_after_thesis(th: dict, facts: dict | None = None) -> list[str]:
    """VERIFIED fact units for this company checked after the thesis was written: the judgment has not seen them.
    A new fact is never an automatic buy; it sends the name back for re-judgment."""
    facts = facts if facts is not None else FACTS
    t, as_of = th.get("ticker"), th.get("analysedOn") or th.get("asOf") or ""  # the day the judgment was made
    if not as_of and not th.get("scenarioGrid"):
        return []
    reviewed = th.get("reviewedFactDigests")
    if reviewed is not None:
        return sorted(f["factId"] for f in facts["facts"].values()
                      if f["ticker"] == t and f["status"] in {"VERIFIED", "CONTRADICTED"}
                      and reviewed.get(f["factId"]) != fact_digest(f))
    return sorted(f["factId"] for f in facts["facts"].values()
                  if f["ticker"] == t and f["status"] == "VERIFIED" and (f.get("checkedOn") or "") > as_of)


def decide_row(rec: dict, th: dict | None, policy: dict, held: set, exited: set, as_of: str) -> dict:
    for k in LEGACY_DECISION_KEYS:
        rec.pop(k, None)
    t = rec["ticker"]
    # A group member is a name the group book actually holds (weight > 0). The #423 join also lists the
    # Nasdaq research replica's names; those with zero group weight are a research set, never a rebalance.
    member = bool(rec["groupMember"]) and (rec.get("groupWeight") or 0) > 0
    research_only = bool(rec["groupMember"]) and not member
    route = ("KR_K4_GROUP" if rec["region"] == "KR" else "US_MOMENTUM_ETF") if member else None
    # policy v3: a route may be a discovery source and comparison path without being a capital sleeve
    action = (policy["groupBook"].get("actionByRoute", {}).get(route, policy["groupBook"]["action"])
              if member else None)
    group = {"member": member, "action": action, "route": route,
             "researchSetOnly": "US_NDX_MOMENTUM_REPLICA_UNVALIDATED" if research_only else None}
    if th is None:
        direct = {"level": None, "action": "GROUP_ONLY" if member else "NOT_REVIEWED",
                  "reason": "개별 경제 검토 없음"}
    else:
        level, why, fstates = direct_level(th, policy, as_of)
        table = ("held" if t in held else "previouslyExited" if t in exited else "notHeld")
        review = any(f["state"] == "TRIGGERED" and f["onCross"] == "REVIEW" for f in fstates)
        cstates = condition_states(th) if EXTENDED["on"] else []
        pending = facts_after_thesis(th) if EXTENDED["on"] else []
        action = policy["directBook"]["actions"][table][str(level)]
        if review and level < 5:
            action = {"held": "HOLD_PENDING_REVIEW", "previouslyExited": "REVIEW_BEFORE_REENTRY"}.get(
                table, "REVIEW_BEFORE_BUY")
            why = "재분석 필요(분석자 임계 초과): " + why
        if pending and level < 5 and not review:
            review = True
            action = {"held": "HOLD_PENDING_REVIEW", "previouslyExited": "REVIEW_BEFORE_REENTRY"}.get(
                table, "REVIEW_BEFORE_BUY")
            why = "재판단 필요(논거 이후 확인된 사실 " + ", ".join(pending) + "): " + why
        direct = {"level": level, "verdict": policy["directBook"]["levels"][str(level)],
                  "action": action, "reason": why, "reviewRequired": review,
                  "status": th["status"], "evidenceSufficiency": th.get("evidenceSufficiency"),
                  "reviewDepth": th.get("reviewDepth"), "conditions": th.get("conditions") or [],
                  "falsifiers": fstates, "validUntil": th.get("validUntil"), "nextEvent": th.get("nextEvent"),
                  "independentThesis": not rec["validLegs"], "correction": th.get("correction"),
                  "priorStatus": th.get("priorStatus")}
        if EXTENDED["on"]:
            direct.update({"conditionStates": cstates, "factsAfterThesis": pending, "thesisAsOf": th.get("asOf"),
                           "analysisRecord": th.get("analysisRecord")})
        if th.get("adjudication"):
            direct["adjudication"] = th["adjudication"]
        if "factReconciliation" in th:
            direct["factReconciliation"] = th["factReconciliation"]
    cluster = (th or {}).get("cluster") or rec.get("cluster")
    if th is not None and th.get("name") and rec["name"] == t:
        rec["name"] = th["name"]
    if t in TRIAGE and direct.get("level") is None:
        e = TRIAGE[t]
        direct["lowCostReview"] = {k: e.get(k) for k in ("triage", "keyVariable", "reason", "flags")}
        direct["reason"] = f"2차 저비용 검토 {e['triage']} (판정 아님)"
    views = VIEWS.get(t, [])
    if views and direct.get("level") is not None:
        direct["otherViews"] = [{**v, "sameLevel": v.get("level") == direct["level"]} for v in views]
    elif views:
        direct["otherViews"] = views
    return {**rec, "cluster": cluster, "groupBook": group, "directBook": direct,
            "counterEvidence": counter_evidence(rec, th, policy),
            "decisionScope": "RESEARCH_DECISION_NOT_TARGET_WEIGHT"}


def independent_rows(theses_idx: dict, seen: set) -> list:
    """Theses for names no producer selected (independent discovery route)."""
    rows = []
    for t, th in sorted(theses_idx.items()):
        if t in seen:
            continue
        rows.append({"ticker": t, "name": th.get("name", t), "region": DISCOVERY.market_region(t),
                     "groupMember": False, "groupWeight": 0.0, "legs": [], "validLegs": [], "invalidLegs": [],
                     "mom121": None, "cluster": None})
    return rows


def thesis_summary(th: dict | None) -> dict | None:
    """The comparable part of a thesis: scenario returns with their horizon, best horizon, and (v3 prompt) why the
    name was found, what it is worth without re-rating and how the applied research moved the judgment."""
    if not th or not th.get("scenarioGrid"):
        return None
    grid = {g["name"]: {"months": g.get("horizonMonths"), "totalReturn": g.get("impliedTotalReturn")}
            for g in th["scenarioGrid"]}
    ka = th.get("knowledgeApplied") or []
    return {"scenarios": grid, "bestHorizonMonths": th.get("bestHorizonMonths"),
            "whyDiscovered": (th.get("discovery") or {}).get("whyDiscovered"),
            "valueWithoutRerating": th.get("valueWithoutRerating"),
            "knowledgeEffects": {e: sorted(k["id"] for k in ka if k.get("effect") == e)
                                 for e in sorted({k.get("effect") for k in ka})} or None,
            "referencePrice": (th.get("referencePrice") or {}).get("value"),
            "referenceDate": (th.get("referencePrice") or {}).get("date")}


def discovery_queue(scan_path: Path, idx: dict, rows: list, sizes: dict) -> tuple[dict, dict]:
    """Queue and selection ledger from the discovery scan. The ledger keeps each route's own metric value and
    market / industry percentile (no combined score) beside the name's current thesis state."""
    import pandas as pd
    spec = importlib.util.spec_from_file_location("discovery_for_decide", HERE / "discovery_scan.py")
    disc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(disc)
    scan = json.loads(scan_path.read_text())
    by_row = {r["ticker"]: r for r in rows}
    analysed = set(idx)
    q, ledger = {}, {}
    for region in ("KR", "US"):
        df = pd.DataFrame(scan["rows"][region])
        q[region] = disc.review_queue(df, region, analysed, sizes[region])
        found = {}
        for route, v in disc.ROUTES.items():
            if v[0] != region:
                continue
            for x in disc.route_members(df, route).itertuples():
                found.setdefault(x.ticker, {"name": x.name, "industry": x.industry, "routes": []})["routes"].append(
                    {"route": route, "evidenceLevel": v[3], "metric": v[1], "value": round(float(x.value), 6),
                     "mktPct": round(float(x.mktPct), 4),
                     "indPct": round(float(x.indPct), 4) if pd.notna(x.indPct) else None})
        for r in rows:  # independent theses the routes did not find still compete for the same capital
            if r["region"] == region and r["directBook"]["level"] in (1, 2) and r["ticker"] not in found:
                found[r["ticker"]] = {"name": r["name"], "industry": r.get("industry"), "routes": []}
        out = []
        for t, f in found.items():
            r = by_row.get(t)
            th = idx.get(t)
            out.append({"ticker": t, "name": f["name"], "industry": f["industry"], "routes": f["routes"],
                        "thesis": (th or {}).get("status"), "reviewDepth": (th or {}).get("reviewDepth"),
                        "level": r["directBook"]["level"] if r else None,
                        "action": r["directBook"]["action"] if r else "NOT_A_CANDIDATE_ROW",
                        "groupMember": bool(r and r["groupBook"]["member"]),
                        "thesisSummary": thesis_summary(th)})
        out.sort(key=lambda e: (e["level"] or 9, -len(e["routes"]), e["ticker"]))
        ledger[region] = {"scope": scan["coverage"][region]["scope"], "found": len(out),
                          "withThesis": sum(e["thesis"] is not None for e in out), "rows": out}
    return q, ledger


def merge_opportunity_snapshot(records, snapshot, as_of, *, retain_earlier=False):
    day = snapshot.get("asOf")
    dated = isinstance(day, str) and (day <= as_of if retain_earlier else day == as_of)
    if snapshot.get("schema") != "independent-opportunity-snapshot-v4" or not dated:
        raise ValueError("Discovery snapshot schema and decision date must match the manifest")
    by_id = {r["ticker"]: r for r in records}
    seen = set()
    for fact in snapshot["rows"]:
        ticker = fact["ticker"]
        if ticker in seen or fact["snapshot"] > as_of:
            raise ValueError(f"Duplicate or future discovery entry: {ticker}")
        seen.add(ticker)
        r = by_id.get(ticker)
        if r is None:
            r = {"ticker": ticker, "name": fact["name"], "region": fact["region"],
                 "groupMember": False, "groupWeight": 0.0, "legs": [], "validLegs": [], "invalidLegs": [],
                 "mom121": None, "cluster": None}
            records.append(r)
        r["industry"] = fact["industry"] or r.get("industry")
        mom = fact["metrics"].get("momentum121")
        if mom and mom["value"] is not None:
            r["mom121"] = mom["value"]
        r["discoveryFacts"] = fact
    return records


def economic_triage(fact: dict, thesis: dict | None) -> dict:
    """Point reviewers to the economic question raised by each observation."""
    metrics = fact["metrics"]
    questions = []
    for route, evidence in fact["discovery"].items():
        if route in {"VALUE", "RECOVERY"}:
            ocf = metrics.get("operatingCashYield", {}).get("value")
            fcf = metrics.get("freeCashYield", {}).get("value")
            question = ("운전자본·투자 지출을 차감하면 현금수익이 남는가?"
                        if ocf is not None and fcf is not None and ocf > 0 >= fcf else
                        "가격 대비 이익이 보통주에 귀속되며 경기 정상화 이후에도 지속되는가?")
        elif route == "PROFITABILITY":
            question = "동일한 수익률로 재투자할 기회와 필요한 자본이 얼마나 남는가?"
        elif route == "MOMENTUM":
            question = "가격 변화가 이익 전망 상향인지 배수 확대인지 확인한다."
        else:
            question = "물량·단가·제품 믹스와 추가 자본이 주주 현금흐름으로 언제 전환되는가?"
        questions.append({"route": route, "question": question, **evidence})
    if thesis:
        state = "ANALYSIS_REUSED" if thesis.get("scenarioGrid") else "PRIOR_REVIEW_ONLY"
    elif not fact["eligible"]:
        state = "SOURCE_INELIGIBLE"
    elif any(q["events"] for q in questions):
        state = "DATED_ECONOMIC_EVENT"
    else:
        state = "QUANT_ROUTE_ONLY" if questions else "NO_ACTIVE_ROUTE"
    ocf = metrics.get("operatingCashYield", {}).get("value")
    fcf = metrics.get("freeCashYield", {}).get("value")
    recon = (thesis or {}).get("factReconciliation") or {}
    return {"state": state, "questions": questions, "accountingClass": fact.get("accountingClass"),
            "operatingVsFreeCashYieldSpread": ocf - fcf if ocf is not None and fcf is not None else None,
            "cashConversionConcern": ocf is not None and fcf is not None and ocf > 0 >= fcf,
            "knownCurrentExpectations": (thesis or {}).get("currentImplied"),
            "factIds": [f["id"] for f in recon.get("facts", []) if f["state"] == "VERIFIED"],
            "missingMetrics": [name for name, v in metrics.items() if v.get("value") is None]}


def run(manifest_path: Path) -> dict:
    m = json.loads(manifest_path.read_text())
    inp = {k: (resolve(v) if v else None) for k, v in m["inputs"].items()}
    source = inp.get("discoverySnapshot")
    shared = m.get("sharedReview")
    if (shared or m.get("requiresFullPopulation")) and (not source or not source.exists()):
        raise SystemExit(f"FULL_POPULATION_INPUT_MISSING: {m['inputs'].get('discoverySnapshot')} is not present here; "
                         "the decision ledger needs the full snapshot and is not produced from a partial roster")
    policy = json.loads(inp["policy"].read_text())
    k, u = parse(inp["krGroupBook"]), parse(inp["usGroupBook"])
    notes = json.loads(inp["economicNotes"].read_text())["notes"]
    book = json.loads(inp["currentDirectBook"].read_text()) if inp.get("currentDirectBook") else {"held": [], "exited": []}
    held, exited = set(book.get("held", [])), set(book.get("exited", []))
    if m.get("integratedReview", {}).get("canonical") and not inp.get("currentDirectBook"):
        refs = parse(inp["referenceHoldings"])["portfolios"]
        for region, capital in m["sharedReview"]["referenceCapital"].items():
            ref = next(b for b in refs[region] if b["capital"] == capital)
            held.update(line["ticker"] for line in ref["lines"] if line["role"] == "DIRECT")

    EXTENDED["on"] = bool(m.get("requiresFullPopulation"))
    FACTS.clear()
    FACTS.update(load_facts(inp.get("factChecks"), m["asOf"] if m.get("integratedReview", {}).get("canonical") else None))
    TRIAGE.clear()
    if inp.get("lowCostReview"):
        TRIAGE.update({e["ticker"]: e for e in json.loads(inp["lowCostReview"].read_text())["entries"]})
    VIEWS.clear()
    if inp.get("analystViews"):
        for v in json.loads(inp["analystViews"].read_text())["views"]:
            VIEWS.setdefault(v["ticker"], []).append(v)
    cand = join_candidates(k, u, notes)
    bp = k["legBreakpoints"]["ret_12_1"]["top_tercile_breakpoint"]
    idx = load_theses(m)
    kr = [ROUTES.kr_record(r, {}, bp) for r in cand["kr"]]
    us = [ROUTES.us_record(r) for r in cand["us"]]
    seen = {r["ticker"] for r in kr + us}
    extra = independent_rows(idx, seen)
    records = kr + us + extra
    if m.get("integratedReview") and not (source and shared):
        raise ValueError("Integrated review requires the full discovery snapshot and shared review")
    if source:
        snapshot = parse(source)
        snapshot_sha = m.get("integratedReview", {}).get("snapshotSha256")
        if snapshot_sha and sha256(source) != snapshot_sha:
            raise ValueError("Full discovery snapshot SHA-256 differs from the canonical decision input")
        target = m.get("integratedReview", {}).get("universe")
        if target:
            observed = {r: [sum(f["region"] == r for f in snapshot["rows"]),
                            sum(f["region"] == r and f["eligible"] for f in snapshot["rows"])]
                        for r in ("KR", "US")}
            if observed != target:
                raise ValueError(f"Full discovery snapshot coverage differs: {observed}")
        if shared:
            top_share = shared.get("topShare", 0.20)
            if not 0 < top_share <= 1 or inp.get("discoveryScan"):
                raise ValueError("Shared review takes a single ranked snapshot and a valid review fraction")
            events = DISCOVERY.admissible_events(shared.get("events", []), m["asOf"],
                                                  {r["ticker"] for r in snapshot["rows"]})
            for r in snapshot["rows"]:
                r["events"] = list(r.get("events", [])) + events.get(r["ticker"], [])
                r["discovery"] = DISCOVERY.routes(r, top_share)
        records = merge_opportunity_snapshot(records, snapshot, m["asOf"], retain_earlier=bool(shared))
    rows = [decide_row(r, idx.get(r["ticker"]), policy, held, exited, m["asOf"]) for r in records]
    if m.get("integratedReview", {}).get("canonical"):
        for row in rows:
            row["directBook"]["strictCommonFacts"] = True
    if m.get("integratedReview"):
        for row in rows:
            if "discoveryFacts" in row:
                row["economicTriage"] = economic_triage(row["discoveryFacts"], idx.get(row["ticker"]))

    # Review queue. inputs.discoveryScan (Claude v4, in-repo scan): discovery_scan.review_queue over the scanned
    # population, route round robin by evidence level, names without a thesis. inputs.discoverySnapshot (Codex v4,
    # private full-roster snapshot): discovery.review_order. Earlier manifests: valid legs, then group weight.
    q = {}
    ledger = None
    scan = inp.get("discoveryScan")
    if scan:
        q, ledger = discovery_queue(scan, idx, rows, m["reviewQueueSize"])
    if shared:
        if not source:
            raise ValueError("Shared review requires a ranked discovery snapshot")
        ledger = {}
    for region in (() if scan else ("KR", "US")):
        if source:
            pool = [r["discoveryFacts"] for r in rows if r["region"] == region and "discoveryFacts" in r]
            cap = m.get("integratedReview", {}).get("reviewLimit", DISCOVERY.REVIEW_LIMIT)
            q[region] = DISCOVERY.review_order(pool, idx, min(m["reviewQueueSize"][region], cap))
            if shared:
                regional = [r for r in rows if r["region"] == region and "discoveryFacts" in r]
                ledger[region] = {
                    "scope": "KOSPI_TOP300" if region == "KR" else "SP500_UNION_NASDAQ100",
                    "population": len(pool), "eligible": sum(f["eligible"] for f in pool),
                    "sourceAsOf": snapshot["asOf"], "topShare": top_share,
                    "found": sum(bool(f["discovery"]) for f in pool),
                    "withThesis": sum(r["ticker"] in idx for r in regional),
                    "rows": [{"ticker": r["ticker"], "name": r["name"], "industry": r.get("industry"),
                              "routes": [{"route": k, **v} for k, v in r["discoveryFacts"]["discovery"].items()],
                              "eligible": r["discoveryFacts"]["eligible"],
                              "thesis": (idx.get(r["ticker"]) or {}).get("status"),
                              "level": r["directBook"]["level"], "action": r["directBook"]["action"],
                              "lowCostReview": (r["directBook"].get("lowCostReview") or {}).get("triage"),
                              **({"economicTriage": r["economicTriage"]} if "economicTriage" in r else {}),
                              "thesisSummary": thesis_summary(idx.get(r["ticker"]))} for r in regional]}
        else:
            pend = [r for r in rows if r["region"] == region and r["groupBook"]["member"]
                    and r["directBook"]["level"] is None and r["validLegs"]]
            pend.sort(key=lambda r: (-len(r["validLegs"]), -(r["groupWeight"] or 0), r["ticker"]))
            q[region] = [{"ticker": r["ticker"], "name": r["name"], "validLegs": r["validLegs"],
                          "groupWeight": r["groupWeight"], "mom121": r["mom121"]}
                         for r in pend[:m["reviewQueueSize"][region]]]
    recheck = [{"ticker": r["ticker"], "validUntil": r["directBook"]["validUntil"]} for r in rows
               if r["directBook"].get("validUntil") and r["directBook"]["validUntil"] < m["asOf"]]

    prev = None
    if inp.get("previousDecisions"):
        p = parse(inp["previousDecisions"])
        prev = {x["ticker"]: x.get("level") if "level" in x else (x.get("directBook") or {}).get("level")
                for x in p.get("kr", []) + p.get("us", []) + p.get("rows", [])}
    diff = []
    if prev is not None:
        for r in rows:
            a, b = prev.get(r["ticker"]), r["directBook"]["level"]
            if a != b and (a is not None or b is not None):
                diff.append({"ticker": r["ticker"], "name": r["name"], "previousLevel": a, "level": b,
                             "reason": r["directBook"].get("correction") or r["directBook"].get("reason")})

    clusters = {}
    for r in rows:
        if r["cluster"] and r["directBook"]["level"] in (1, 2):
            clusters.setdefault(r["cluster"], []).append(r["ticker"])
    return {
        "schema": "integrated-decisions-v1", "asOf": m["asOf"],
        "evidenceClass": "RESEARCH_DECISIONS_NOT_TARGET_WEIGHTS_NOT_A_BACKTEST",
        "inputs": {**{key: {"path": os.path.relpath(p, ROOT), "sha256": sha256(p)} for key, p in inp.items() if p},
                   **{f"thesisOverlay{i}": {"path": rel, "sha256": sha256(resolve(rel))}
                      for i, rel in enumerate(m.get("thesisOverlays", []))}},
        "signalDates": {"kr": k["signalDate"], "us": u["asOf"]},
        "counts": {"rows": len(rows), "kr": sum(r["region"] == "KR" for r in rows),
                   "us": sum(r["region"] == "US" for r in rows), "independentOnly": len(extra),
                   "byLevel": {str(lv): sum(r["directBook"]["level"] == lv for r in rows) for lv in (1, 2, 3, 4, 5)},
                   "groupOnly": sum(r["directBook"]["action"] == "GROUP_ONLY" for r in rows),
                   **({} if not EXTENDED["on"] else {"conditionStates": {k: sum(c["state"] == k for r in rows for c in r["directBook"].get("conditionStates", []))
                                       for k in ("OPEN", "PARTIAL", "SETTLED", "RECLASSIFIED_FUTURE", "CONTRADICTED")},
                   "lowCostReview": {c: sum((r["directBook"].get("lowCostReview") or {}).get("triage") == c for r in rows)
                                     for c in sorted({e["triage"] for e in TRIAGE.values()})},
                   "reJudgmentPending": sorted(r["ticker"] for r in rows if r["directBook"].get("factsAfterThesis"))})},
        "clusterOverlapAmongLevel1And2": {c: ts for c, ts in sorted(clusters.items()) if len(ts) > 1},
        "reviewQueue": q, "recheck": recheck, "diffVsPrevious": diff, "rows": rows,
        **({"marketContext": [p for p in shared.get("marketContext", []) if p["availableOn"] <= m["asOf"]]}
           if m.get("integratedReview", {}).get("canonical") else {}),
        **({"selectionLedger": ledger} if ledger is not None else {}),
    }


def report(out: dict) -> str:
    L = [f"# 통합 판단 도구 출력 ({out['asOf']})", "",
         f"신호일: KR {out['signalDates']['kr']}, US {out['signalDates']['us']}. {out['evidenceClass']}.", "",
         "| 수준 | 종목 수 |", "|---|---:|"]
    L += [f"| {lv} | {n} |" for lv, n in out["counts"]["byLevel"].items()]
    L += ["", "## 직접 보유 판정 (수준 1~2)", "", "| 시장 | 종목 | 수준 | 행동 | 그룹 경로 | 군집 | 조건 |", "|---|---|---:|---|---|---|---|"]
    for r in sorted(out["rows"], key=lambda r: (r["directBook"]["level"] or 9, r["region"], r["ticker"])):
        d = r["directBook"]
        if d["level"] in (1, 2):
            L.append(f"| {r['region']} | {r['name']} ({r['ticker']}) | {d['level']} | {d['action']} | "
                     f"{r['groupBook']['route'] or '독립'} | {r['cluster'] or ''} | {'; '.join(d['conditions'])} |")
    L += ["", "## 군집 중복(수준 1~2)", ""] + [f"- {c}: {', '.join(ts)}" for c, ts in out["clusterOverlapAmongLevel1And2"].items()]
    L += ["", "## 검토 대기열", ""]
    for reg, items in out["reviewQueue"].items():
        L.append(f"- {reg}: " + ", ".join(f"{x['name']}({x['ticker']})" for x in items))
    for reg, led in (out.get("selectionLedger") or {}).items():
        L += ["", f"## 선택 장부 {reg} ({led['scope']}; 경로 발견 {led['found']}, 그중 판정 {led['withThesis']})", "",
              "경로별 값은 지표 원값 / 시장 백분위 / 산업 백분위. 합산 점수 없음.", "",
              "| 종목 | 경로 | 판정 | 수준 | 행동 | 약세/기준/강세 (개월) |", "|---|---|---|---:|---|---|"]
        for e in led["rows"]:
            if e["thesis"] is None and len(e["routes"]) < 2:
                continue
            if "sourceAsOf" in led:
                rt = ", ".join(x["route"] for x in e["routes"]) or "독립"
            else:
                rt = "; ".join(f"{x['route'][3:]} {x['value']:.3g}/{x['mktPct']:.2f}/"
                           f"{'' if x['indPct'] is None else format(x['indPct'], '.2f')}" for x in e["routes"]) or "독립"
            ts = e["thesisSummary"]
            sc = ("" if not ts else " / ".join(
                f"{(ts['scenarios'].get(k) or {}).get('totalReturn', 0):+.0%}" for k in ("bear", "base", "bull"))
                + f" ({(ts['scenarios'].get('base') or {}).get('months')})")
            L.append(f"| {e['name']} ({e['ticker']}) | {rt} | {e['thesis'] or ''} | {e['level'] or ''} | "
                     f"{e['action']} | {sc} |")
    L += ["", "## 이전 판정 대비 변경", "", "| 종목 | 이전 | 현재 | 사유 |", "|---|---:|---:|---|"]
    L += [f"| {x['name']} ({x['ticker']}) | {x['previousLevel']} | {x['level']} | {x['reason']} |" for x in out["diffVsPrevious"]]
    return "\n".join(L) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--complete", action="store_true", help="run the integrated research comparison, allocation and shadow build")
    ap.add_argument("--reanalyze-changed", action="store_true",
                    help="use the configured agent for bounded reanalysis of changed facts or falsifiers")
    a = ap.parse_args(argv)
    mp = Path(a.manifest).resolve()
    m = parse(mp)
    if a.complete and not m.get("integratedReview"):
        ap.error("--complete needs an integrated research manifest")
    if a.reanalyze_changed:
        if not a.complete or not m.get("integratedReview", {}).get("canonical"):
            ap.error("--reanalyze-changed needs the complete canonical research path")
        if not shutil.which("claude"):
            ap.error("The bounded reanalysis path needs an available Claude CLI")
    out = run(mp)
    od = ROOT / m["output"]
    od.mkdir(parents=True, exist_ok=True)
    (od / "decisions.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    (od / "DECISIONS-ko.md").write_text(report(out))
    pub = json.loads(mp.read_text()).get("publicOutput")
    if pub:
        pd_ = ROOT / pub
        pd_.mkdir(parents=True, exist_ok=True)
        po = public_view(out)
        (pd_ / "decisions.json").write_text(json.dumps(po, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
        (pd_ / "DECISIONS-ko.md").write_text(report(po))
    print(json.dumps(out["counts"], ensure_ascii=False))
    if a.complete:
        for file, args in (("compare.py", []), ("allocate.py", []), ("shadow_paths.py", ["build", "--skip-d"])):
            subprocess.run([sys.executable, "-I", str(HERE / file), *args, "--manifest", str(mp)], check=True)
        if m["integratedReview"].get("canonical"):
            with (od / "update-queue.json").open("w") as queue:
                subprocess.run([sys.executable, "-I", str(HERE / "analyze.py"), "queue",
                                "--manifest", str(mp)], stdout=queue, check=True)
        if a.reanalyze_changed:
            queue = [q for q in parse(od / "update-queue.json") if q["priority"] == 0]
            if queue:
                agent = [sys.executable, "-I", str(HERE / "analyze.py")]
                flags = ["--manifest", str(mp), "--prompt-version", "v3", "--no-web"]
                subprocess.run([*agent, "run", *flags, "--workers", "2",
                                "--tickers", ",".join(q["ticker"] for q in queue)], check=True)
                response = subprocess.run([*agent, "overlay", *flags], check=True, capture_output=True, text=True)
                overlay = Path(response.stdout.strip())
                refreshed = {**m, "thesisOverlays": [*m.get("thesisOverlays", []), str(overlay)]}
                refreshed_manifest = od / "effective-manifest.json"
                refreshed_manifest.write_text(json.dumps(refreshed, ensure_ascii=False, indent=1) + "\n")
                subprocess.run([sys.executable, "-I", str(HERE / "decide.py"), "--manifest",
                                str(refreshed_manifest), "--complete"], check=True)


PRIVATE_ROW_KEYS = ("discoveryFacts",)


def public_view(out: dict) -> dict:
    """The decision ledger without per-name values derived from the access-controlled snapshot (metric values,
    ranks, percentiles, accounting facts). Route names, statuses, theses, levels and actions stay; the private
    snapshot's sha256 stays in inputs so anyone holding it can reproduce the full ledger."""
    po = json.loads(json.dumps(out))
    for r in po["rows"]:
        df = r.pop("discoveryFacts", None)
        r.pop("economicTriage", None)
        if df is not None:
            r["discoveryRoutes"] = {k: v.get("status") for k, v in (df.get("discovery") or {}).items()}
            r["eligible"] = df.get("eligible")
    for led in (po.get("selectionLedger") or {}).values():
        for e in led["rows"]:
            e.pop("economicTriage", None)
            e["routes"] = [{"route": x["route"], "status": x.get("status")} for x in e["routes"]]
    for reg, items in (po.get("reviewQueue") or {}).items():
        po["reviewQueue"][reg] = [{k: v for k, v in x.items() if k in ("ticker", "name", "routes", "reason", "region")}
                                  for x in items]
    po["redaction"] = "PUBLIC_VIEW: snapshot-derived per-name values removed; full ledger in the private output"
    return po


if __name__ == "__main__":
    main()
