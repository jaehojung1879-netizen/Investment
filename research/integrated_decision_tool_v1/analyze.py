"""AI economic-analysis execution path for the Integrated Investment Decision Tool.

    queue   which names need (re)analysis now, and why        (no network, deterministic)
    packet  the exact input an agent receives for one name     (no network, deterministic)
    run     hand packets to a headless agent and ingest output (network; uses the agent's own subscription)
    ingest  validate an agent's JSON, diff it against the prior thesis, store a reproducible run record

The agent is whatever reads the packet and writes the analysis: the interactive Claude Code session, a
headless `claude -p` run (runner "claude-cli"), or Codex. Every stored record pins the prompt, knowledge
pack and packet by SHA-256, keeps the raw response, and states which runner produced it. A model identifier is
kept in session metadata, not in the repository (repository rule).

Nothing here sets a weight. Analyses become thesis overlays that decide.py reads; allocate.py sizes.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROMPT_VERSION = "v2"
PROMPT = HERE / f"prompts/company-analysis-{PROMPT_VERSION}.md"
KNOWLEDGE = HERE / "prompts/knowledge-pack-v2.json"  # v1 records keep their own hash
STATUSES = {"SUPPORT", "CONDITIONAL", "OBSERVE", "PRICE_UNATTRACTIVE", "AVOID_ECONOMIC", "AVOID_RELIABILITY",
            "DATA_BLOCKED"}
REQUIRED = ("ticker", "name", "asOf", "priceRef", "industryMethod", "mechanism", "chain", "currentState",
            "shareholderCash", "priceRequires", "expectationGap", "scenarioGrid", "horizonView", "falsifiers",
            "risks", "versusAlternatives", "status", "evidenceSufficiency", "conditions", "validUntil", "nextEvent",
            "sources", "uncertainty", "changesVsPrior")
REQUIRED_V2 = ("assetType", "currentImplied", "cyclePosition", "dilutionAndReinvestment", "bestHorizonMonths")
HORIZONS = (6, 12, 24, 36, 60)
ETF_TICKERS = {"069500.KS": ("KODEX 200", "KR"), "SPY": ("SPDR S&P 500 ETF", "US"), "QQQ": ("Invesco QQQ", "US"),
               "SPMO": ("Invesco S&P 500 Momentum ETF", "US")}
PRICE_MOVE_REVIEW = 0.20          # |price / thesis reference - 1| that sends a thesis back for review (hypothesis)
ARITH_TOL = 0.02                  # tolerance on the agent's own scenario arithmetic
CLUSTER_METHOD = {"AI_MEMORY": "MEMORY", "BANK": "BANK", "BANKS": "BANK", "SHIPBUILDING": "SHIPBUILDING",
                  "AUTO": "AUTO", "AUTOS": "AUTO", "ENERGY": "ENERGY_E&P", "POWER_EQUIPMENT": "POWER_EQUIPMENT",
                  "AI_INFRA_POWER_COOLING": "POWER_EQUIPMENT", "AI_COMPUTE": "PLATFORM_SOFTWARE"}


ARM = {"knowledge": True, "web": True, "repeat": None}  # False: the paired no-research-knowledge arm (same prompt, budget, tickers, validator)


def set_prompt_version(v: str) -> None:
    """v3 (policy v4): discovery facts for both arms, company-specific applicable knowledge for the knowledge arm."""
    global PROMPT_VERSION, PROMPT
    PROMPT_VERSION = v
    PROMPT = HERE / f"prompts/company-analysis-{v}.md"


def _mod(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


market_region = _mod("idt_market_discovery", HERE / "discovery.py").market_region


def arm_suffix() -> str:
    return (("" if ARM["knowledge"] else "-noknowledge") + ("" if ARM.get("web", True) else "-noweb")
            + (f"-r{ARM['repeat']}" if ARM.get("repeat") else ""))


def record_dir(as_of: str) -> Path:
    """v1 records stay where they were written; each prompt version after v1 has its own folder."""
    return (HERE / "analyses" / as_of if PROMPT_VERSION == "v1"
            else HERE / "analyses" / as_of / (PROMPT_VERSION + arm_suffix()))


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256(p: Path) -> str:
    return sha256_bytes(p.read_bytes())


def load_json(p: Path):
    return json.loads(p.read_text())


# ------------------------------------------------------------------------------------------ context
def context(manifest_path: Path) -> dict:
    m = load_json(manifest_path)
    out_dir = ROOT / m["output"]
    dec = load_json(out_dir / "decisions.json")
    prices = load_json(ROOT / m["inputs"]["prices"]) if m["inputs"].get("prices") else {"closes": {}}
    import importlib.util
    spec = importlib.util.spec_from_file_location("idt_decide_for_analyze", HERE / "decide.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    theses = mod.load_theses(m)
    observed = m["inputs"].get("discoveryFactOverlay")
    facts = load_json(ROOT / observed) if observed else {}
    if facts and dt.date.fromisoformat(facts["asOf"]) > dt.date.fromisoformat(m["asOf"]):
        raise ValueError("Company fact overlay cannot be later than the analysis date")
    ctx = {"manifest": m, "decisions": dec, "rows": {r["ticker"]: r for r in dec["rows"]}, "prices": prices,
           "theses": theses, "asOf": m["asOf"], "discovery": mod.DISCOVERY, "verified": facts,
           "scan": None, "routesOf": {}, "factChecks": {}}
    if m.get("sharedReview"):
        ctx["referenceHoldings"] = load_json(ROOT / m["inputs"]["referenceHoldings"])["portfolios"]
        ctx["referenceFunds"] = load_json(ROOT / m["inputs"]["referenceFunds"])
        if m["inputs"].get("valuationBasis"):
            ctx["valuationBasis"] = load_json(ROOT / m["inputs"]["valuationBasis"])
            if dt.date.fromisoformat(ctx["valuationBasis"]["asOf"]) > dt.date.fromisoformat(m["asOf"]):
                raise ValueError("Valuation basis cannot be later than the analysis date")
        if m["inputs"].get("quantCandidates"):
            ctx["quantCandidates"] = load_quant_candidates(ROOT / m["inputs"]["quantCandidates"], m["asOf"])
    if m["inputs"].get("discoveryScan"):
        disc = _mod("idt_discovery_for_analyze", HERE / "discovery_scan.py")
        import pandas as pd
        scan = load_json(ROOT / m["inputs"]["discoveryScan"])
        ctx["scan"] = {r["ticker"]: r for mk in ("KR", "US") for r in scan["rows"][mk]}
        for mk in ("KR", "US"):
            df = pd.DataFrame(scan["rows"][mk])
            for route, v in disc.ROUTES.items():
                if v[0] != mk:
                    continue
                for x in disc.route_members(df, route).itertuples():
                    ctx["routesOf"].setdefault(x.ticker, []).append(
                        {"route": route, "metric": v[1], "value": x.value, "mktPct": round(x.mktPct, 4),
                         "indPct": round(x.indPct, 4) if x.indPct == x.indPct else None, "evidenceLevel": v[3],
                         "meaning": v[4]})
    private = (m.get("privateInputs") or {}).get("discoverySnapshot")
    if private and (ROOT / private).exists():
        # Codex v4 full-roster snapshot (vendor-derived, kept outside git): quant facts for names the in-repo scan
        # does not cover (US beyond PRIMARY 100). The in-repo scan row wins where both exist.
        ctx["scan"] = ctx["scan"] or {}
        for row in load_json(ROOT / private)["rows"]:
            t = row["ticker"]
            if t in ctx["scan"] or not row.get("eligible"):
                continue
            ctx["scan"][t] = {"ticker": t, "name": row.get("name"), "industry": row.get("industry"),
                              "marketCap": row.get("marketCap"), "source": "codex discovery snapshot v4 (private input)",
                              "filing": row.get("filing"),
                              "metrics": {k: {f: v.get(f) for f in ("value", "basis", "asOf", "market", "industry",
                                                                     "prior", "change", "qualification")}
                                          for k, v in row["metrics"].items() if v.get("value") is not None}}
            ctx["routesOf"][t] = [{"route": "CODEX_" + rt, "status": x["status"], "triggers": x["triggers"],
                                   "events": x["events"]} for rt, x in row.get("discovery", {}).items()]
    if m["inputs"].get("factChecks"):
        for c in load_json(ROOT / m["inputs"]["factChecks"]).get("checks", []):
            ctx["factChecks"].setdefault(c["ticker"], []).append(
                {k: c.get(k) for k in ("conditionPrefix", "status", "value", "source", "checkedOn")})
    return ctx


def industry_method(row: dict, thesis: dict | None) -> str:
    if thesis and thesis.get("industryMethod"):
        return thesis["industryMethod"]
    cl = (thesis or {}).get("cluster") or row.get("cluster")
    if cl in CLUSTER_METHOD:
        return CLUSTER_METHOD[cl]
    if row.get("accountingClass") == "INSURANCE":  # #424 accounting class (scan row): an insurer is not a bank
        return "INSURANCE"
    if re.search(r"조선|마린|중공업|미포|Ocean", row.get("name") or ""):  # shipbuilding and marine engines/equipment
        return "SHIPBUILDING"
    ind = (row.get("industry") or row.get("sector") or "").upper()
    for key, meth in (("BANK", "BANK"), ("FINANC", "BANK"), ("INSUR", "INSURANCE"), ("ENERGY", "ENERGY_E&P"),
                      ("HEALTH", "PHARMA"), ("PHARMA", "PHARMA"), ("TRANSPORT", "GENERIC"),  # shipping and logistics are not shipbuilding (v5: 팬오션)
                      ("COMMUNICATION", "TELECOM_UTILITY"), ("UTIL", "TELECOM_UTILITY"),
                      ("CONSUMER", "CONSUMER"), ("FOOD", "CONSUMER"), ("TECH", "PLATFORM_SOFTWARE")):
        if key in ind:
            return meth
    return "GENERIC"


# ------------------------------------------------------------------------------------------ queue
def queue(ctx: dict, limit: int | None = None) -> list[dict]:
    """Names to analyse now, most decision-relevant first. Never 'everything from scratch'."""
    as_of, rows, theses, closes = ctx["asOf"], ctx["rows"], ctx["theses"], ctx["prices"].get("closes", {})
    tasks: dict[str, dict] = {}
    inputs = ctx.get("manifest", {}).get("inputs", {})
    v4 = bool(inputs.get("discoverySnapshot"))
    new_checks = {}
    if v4 and inputs.get("factChecks"):
        for check in load_json(ROOT / inputs["factChecks"]).get("checks", []):
            day = check["checkedOn"]
            if day <= as_of:
                t = check["ticker"]
                new_checks[t] = max(day, new_checks.get(t, ""))

    def add(t, reason, prio):
        cur = tasks.get(t)
        if cur is None or prio < cur["priority"]:
            tasks[t] = {"ticker": t, "name": (rows.get(t) or {}).get("name", t), "reason": reason, "priority": prio}
        elif reason not in cur["reason"]:
            cur["reason"] += "; " + reason

    for t, r in rows.items():
        d = r["directBook"]
        if d.get("factsAfterThesis"):
            add(t, "changed primary facts: " + ", ".join(d["factsAfterThesis"]), 0)
        for f in d.get("falsifiers") or []:
            if f.get("state") == "TRIGGERED" and f.get("onCross", "REVIEW") == "REVIEW":
                add(t, f"falsifier {f['id']} crossed (review)", 0)
        th = theses.get(t) or {}
        prior_date = th.get("asOf") or ""
        event_note = th.get("nextEvent")
        event = event_note.get("date", "") if isinstance(event_note, dict) else ""
        day_changed = new_checks.get(t, "") > prior_date or bool(prior_date < event <= as_of)
        if d.get("level") == 2 and (not v4 or day_changed):
            add(t, "conditional: verify conditions for promotion or demotion", 1)
        if d.get("validUntil") and d["validUntil"] < as_of:
            add(t, f"thesis expired {d['validUntil']}", 2)
        ref = ((th or {}).get("referencePrice") or {}).get("value")
        px = (closes.get(t) or {}).get("close")
        if ref and px and abs(px / ref - 1) >= PRICE_MOVE_REVIEW:
            add(t, f"price moved {px / ref - 1:+.0%} since thesis reference", 2)
    if v4:
        selected = []
        for region in ("KR", "US"):
            discoveries = ctx["decisions"]["reviewQueue"].get(region, [])
            existing = sorted((x for t, x in tasks.items() if rows[t]["region"] == region),
                              key=lambda x: (x["priority"], x["ticker"]))
            ceiling = ctx["manifest"].get("integratedReview", {}).get("reviewLimit", ctx["discovery"].REVIEW_LIMIT)
            cap = min(ctx["manifest"]["reviewQueueSize"][region], ceiling)
            new = [{"ticker": q["ticker"], "name": q["name"], "reason": q["route"], "priority": 3}
                   for q in discoveries]
            if cap > 0:
                followup = existing[:min(2, cap)]
                selected.extend((followup + new + existing[len(followup):])[:cap])
        return selected[:limit] if limit is not None else selected
    for region in ("KR", "US"):
        for q in ctx["decisions"]["reviewQueue"].get(region, []):
            add(q["ticker"], "new research-selected candidate without analysis", 3)
    out = sorted(tasks.values(), key=lambda x: (x["priority"], x["ticker"]))
    return out[:limit] if limit else out


# ------------------------------------------------------------------------------------------ packet
def packet(ctx: dict, ticker: str, reason: str = "") -> dict:
    etf = ETF_TICKERS.get(ticker)
    r = ctx["rows"].get(ticker) or {"ticker": ticker, "name": etf[0] if etf else ticker,
                                    "region": etf[1] if etf else market_region(ticker)}
    th = ctx["theses"].get(ticker)
    kp = load_json(KNOWLEDGE)
    meth = "INDEX" if etf else industry_method({**((ctx.get("scan") or {}).get(ticker) or {}), **r}, th)
    px = ctx["prices"].get("closes", {}).get(ticker)
    region = r.get("region")
    alts = ["KODEX 200 (069500)"] if region == "KR" else ["SPY", "QQQ", "SPMO"]
    if etf:
        alts = [a for a in alts if ticker not in a] + (["cash (KRW deposit)"] if region == "KR" else ["cash (USD T-bill)"])
    look = {k: r.get(k) for k in ("groupWeight", "spyWeight", "qqqWeight", "ndxMomentumWeight", "kospi200ProxyWeight")
            if r.get(k) is not None}
    if ctx.get("manifest", {}).get("sharedReview"):
        return shared_packet(ctx, r, th, px, meth, alts, etf, reason)
    if ctx.get("manifest", {}).get("inputs", {}).get("discoverySnapshot"):
        return discovery_packet(ctx, r, px, meth, alts, etf, reason)
    if PROMPT_VERSION == "v3":
        return packet_v3(ctx, ticker, reason, r, th, kp, meth, px, region, alts, look, etf)
    if not ARM["knowledge"]:
        # paired control: the same asset, price, alternatives and output discipline, none of the repository's research
        return {"schema": "analysis-packet-v1-noknowledge", "asOf": ctx["asOf"], "ticker": ticker, "name": r.get("name"),
                "region": region, "assetType": "ETF" if etf else "STOCK", "trigger": "", "priceRef": px,
                "alternatives": alts, "industryMethod": meth}
    return {
        "schema": "analysis-packet-v1", "asOf": ctx["asOf"], "ticker": ticker, "name": r.get("name"), "region": region,
        "assetType": "ETF" if etf else "STOCK",
        "trigger": reason, "priceRef": px,
        "quant": {k: r.get(k) for k in ("validLegs", "invalidLegs", "legs", "mom121", "groupBook", "cluster")},
        "lookThrough": look, "alternatives": alts, "industryMethod": meth,
        "industryMethodGuide": kp["industryMethods"].get(meth, kp["industryMethods"]["GENERIC"]),
        "researchKnowledge": kp["general"], "researchNotes": kp.get("researchNotes", {}),
        "priorThesis": th,
        "priorDecision": {k: r["directBook"].get(k) for k in ("level", "status", "action", "conditions", "falsifiers")}
        if r.get("directBook") else None,
    }


def packet_v3(ctx, ticker, reason, r, th, kp, meth, px, region, alts, look, etf) -> dict:
    """FACTS go to both arms (discovery routes with values and percentiles, the scan row, sourced fact checks); the
    knowledge arm adds only the research that applies to this company, the industry method guide and the prior view."""
    know = _mod("idt_knowledge", HERE / "knowledge.py")
    scan_row = (ctx.get("scan") or {}).get(ticker) or {}
    routes = ctx.get("routesOf", {}).get(ticker, [])
    facts = {"discovery": routes or [{"route": "INDEPENDENT_OR_PRIOR_THESIS", "note": "no scan route; queued by " + (reason or "prior thesis")}],
             "quantPosition": scan_row or None,
             "verifiedFacts": ctx.get("factChecks", {}).get(ticker, [])}
    # v5 fairness: holdings, look-through, the prior thesis and the trigger are FACTS and go to both arms; only the
    # Investment Lab research knowledge (applicable ledger entries and the industry method guide) differs.
    base = {"asOf": ctx["asOf"], "ticker": ticker, "name": r.get("name"), "region": region,
            "assetType": "ETF" if etf else "STOCK", "priceRef": px, "alternatives": alts, "industryMethod": meth,
            "facts": facts, "trigger": reason, "lookThrough": look, "priorThesis": th,
            "priorDecision": {k: r["directBook"].get(k) for k in ("level", "status", "action", "conditions", "falsifiers")}
            if r.get("directBook") else None}
    if not ARM.get("web", True):
        base["sourcePolicy"] = ("NO_NEW_SOURCES: no web tools in this run. Use only the facts in this packet and the "
                                "sources already cited in priorThesis; cite those sources, add none.")
    if not ARM["knowledge"]:
        return {"schema": "analysis-packet-v3-noknowledge", **base}
    lt = max([v for v in look.values() if isinstance(v, (int, float))] or [0.0]) or None
    items = know.packet_items({**r, **scan_row}, meth, routes, lt, base["assetType"])
    return {"schema": "analysis-packet-v3", **base,
            "industryMethodGuide": kp["industryMethods"].get(meth, kp["industryMethods"]["GENERIC"]),
            "applicableKnowledge": items}


def validate_v3(a: dict, pkt: dict) -> list[str]:
    know = _mod("idt_knowledge", HERE / "knowledge.py")
    errs = [f"missing {k}" for k in ("discovery", "knowledgeApplied", "valueWithoutRerating", "peerComparison")
            if k not in a]
    if errs:
        return errs
    if not isinstance(a["discovery"], dict) or not (a["discovery"].get("whyDiscovered") or "").strip():
        errs.append("discovery.whyDiscovered empty")
    if pkt.get("applicableKnowledge"):
        errs += know.validate_knowledge_applied(a, pkt)
    elif a["knowledgeApplied"]:
        errs.append("knowledgeApplied must be empty when the packet carries no knowledge")
    return errs


def validate_reasoning_evidence(evidence, *, as_of: str, has_knowledge: bool) -> list[str]:
    """Check the shape of a prospective reasoning record, independent of investment eligibility."""
    if not isinstance(evidence, dict):
        return ["missing economicReasoning"]
    errs = []
    for key in ("ordinaryInference", "alternativeExplanation", "decisionImpact"):
        if not isinstance(evidence.get(key), str) or not evidence[key].strip():
            errs.append(f"economicReasoning.{key} is required")
    increment = evidence.get("incrementalInference")
    if increment is not None and (not has_knowledge or not isinstance(increment, str) or not increment.strip()):
        errs.append("economicReasoning.incrementalInference requires supplied research or must be null")
    forecasts = evidence.get("forecasts")
    if not isinstance(forecasts, list) or not 1 <= len(forecasts) <= 4:
        return [*errs, "economicReasoning.forecasts requires one to four observations"]
    for i, f in enumerate(forecasts):
        label = f"economicReasoning.forecasts[{i}]"
        required = ("metric", "period", "unit", "source", "reviewBy", "falsifier")
        if not isinstance(f, dict) or any(not isinstance(f.get(k), str) or not f[k].strip() for k in required):
            errs.append(f"{label} needs metric, period, unit, source, reviewBy and falsifier")
            continue
        try:
            review = dt.date.fromisoformat(f["reviewBy"])
        except ValueError:
            errs.append(f"{label}.reviewBy must be an ISO date")
        else:
            if review <= dt.date.fromisoformat(as_of):
                errs.append(f"{label}.reviewBy must follow asOf")
        point, bounds = f.get("point"), f.get("range")
        point_ok = _num(point) and math.isfinite(point)
        bounds_ok = (isinstance(bounds, list) and len(bounds) == 2
                     and all(_num(v) and math.isfinite(v) for v in bounds) and bounds[0] <= bounds[1])
        if (point is not None and not point_ok) or (bounds is not None and not bounds_ok):
            errs.append(f"{label} must use a finite point or ordered finite range")
        elif point_ok and bounds_ok and not bounds[0] <= point <= bounds[1]:
            errs.append(f"{label}.point must be within its range")
        if not point_ok and not bounds_ok and not f.get("conditional"):
            errs.append(f"{label} requires a point, range, or explicit conditional forecast")
        if f.get("conditional") is not None and (
                not isinstance(f["conditional"], str) or not f["conditional"].strip()):
            errs.append(f"{label}.conditional must be text")
    return errs


def validate_full(a: dict, as_of: str, pkt: dict) -> list[str]:
    if "parseError" in a:
        return [a["parseError"]]
    errs = validate(a, as_of)
    if (PROMPT_VERSION == "v3" or pkt.get("schema") == "analysis-packet-v5") and not any(
            e.startswith("missing ") for e in errs):
        errs += validate_v3(a, pkt)
    errs += validate_basis_metric(a, pkt)
    if pkt.get("economicReasoningReview"):
        errs += validate_reasoning_evidence(a.get("economicReasoning"), as_of=as_of,
                                            has_knowledge=bool(pkt.get("applicableKnowledge")))
    return errs


def shared_packet(ctx, row, thesis, price, method, alternatives, etf, reason):
    """V5 uses the common discovery facts and the existing v3 company-knowledge validator."""
    # Build only the shared portion of the v4 snapshot packet.
    packet = discovery_packet(ctx, row, price, method, alternatives, etf, reason, include_research=False)
    reference = ctx["referenceHoldings"].get(row["region"], [])
    settings = ctx["manifest"]["sharedReview"]
    capital = settings["referenceCapital"][row["region"]]
    book = next(b for b in reference if b["capital"] == capital)
    issuer = row["ticker"]
    fund_source = ctx["referenceFunds"]
    aliases = fund_source.get("issuerAliases", {})
    parent = aliases.get(issuer, issuer)
    fund_exposures = {}
    exposures = {}
    for t, fund in fund_source["funds"].items():
        weights = fund.get("issuerWeights", {})
        weight = sum(w for name, w in weights.items() if aliases.get(name, name) == parent)
        if weight > 0:
            fund_exposures[t] = weight
    for line in book["lines"]:
        t = line["ticker"]
        if t in fund_exposures:
            exposures[t] = fund_exposures[t] * line["weight"]
    snapshot = row.get("discoveryFacts", {})
    routes = []
    for key, val in snapshot.get("discovery", {}).items():
        route = {"VALUE": "VALUE", "MOMENTUM": "MOMENTUM", "PROFITABILITY": "PROFITABILITY",
                 "RECOVERY": "CONTRARIAN"}.get(key, "EARNINGS_CHANGE")
        routes.append({"route": row["region"] + "_" + route, "discoveryKey": key, **val})
    know = _mod("idt_shared_knowledge", HERE / "knowledge.py")
    reviewed = (_mod("idt_compare_for_analyze", HERE / "compare.py").basis_company(
        ctx.get("valuationBasis"), issuer) or {}).get("industryMethod")
    method = reviewed or know.method_code(packet["industryMethod"])
    prior = row.get("directBook") or {}
    facts = {**packet["commonFacts"], "referenceHoldings": {"capital": capital, "bookAsOf": book["asOf"],
                            "direct": [{"ticker": v["ticker"], "qty": v["qty"], "weight": v["weight"], "price": v["price"]}
                                       for v in book["lines"] if v["ticker"] == issuer],
                            "funds": [{"ticker": v["ticker"], "weight": v["weight"]}
                                      for v in book["lines"] if v["ticker"] in fund_source["funds"]]},
             "indirectWeights": exposures, "fundConstituentWeights": fund_exposures,
             "fundSnapshotAsOf": fund_source["asOf"], "indirectCoverage": "known holdings only",
             "priorThesis": thesis, "priorDecision": {k: prior.get(k) for k in ("level", "status", "conditions", "falsifiers", "conditionStates", "factsAfterThesis", "otherViews")},
             "comparativeBudget": settings["budget"], "discoveryRoutes": routes, "comparisonMonths": settings["comparisonMonths"]}
    packet["schema"] = "analysis-packet-v5"
    packet["commonFacts"] = facts
    packet["commonFactsSha256"] = ctx["discovery"].stamp(facts)
    del packet["instructions"]
    packet["inputUse"] = ("Use the common facts under the frozen budget. This budget takes precedence over any general "
                          "instruction to search. Keep the alternative, costs, and comparison horizon identical. "
                          "commonFacts.commonFactUnits are the shared fact ledger: a VERIFIED unit is a settled public "
                          "fact (use its value and definition; do not ask to verify it again); an UNVERIFIED unit stays a "
                          "FACT_VERIFICATION condition. A figure not yet disclosed at asOf (results, dividends, guidance "
                          "to come) is a FUTURE_EVENT, never a FACT_VERIFICATION.")
    research_routes = routes
    economics_review = settings.get("economicReasoningReview", False)
    if economics_review:
        # Only the new review uses a specific link/contract topic and omits unmatched route aliases.
        research_routes = [{"route": row["region"] + "_" + {
            "RECOVERY": "CONTRARIAN"}.get(r["discoveryKey"], r["discoveryKey"])}
            for r in routes]
        # Out-of-universe discoveries can carry an explicit topic on a verified, dated ledger unit.
        research_routes.extend({"route": row["region"] + "_" + f["route"]}
                               for f in facts["commonFactUnits"]
                               if f["status"] == "VERIFIED" and f.get("route") in {"ECONOMIC_LINK", "INDUSTRY_SUPPLY"})
        packet["economicReasoningReview"] = (
            "Return economicReasoning in addition to the ordinary output. State ordinaryInference, "
            "incrementalInference (null when supplied research adds nothing), an alternativeExplanation, "
            "and decisionImpact (including why a small model advantage may not justify a trade). "
            "Report one to four forecasts: metric, period, unit, official source, reviewBy (YYYY-MM-DD), "
            "falsifier, and a finite point, range [low, high], or conditional explanation. "
            "Name the comparable ordinary baseline or issuer guidance if available. "
            "Keep issuer guidance, model estimates and conditions separate. Do not invent consensus or probabilities. "
            "This is evidence for later review, not an investment gate.")
    attach_valuation_basis(packet, ctx, issuer)
    quant_status = None
    if settings.get("priorConclusions") == "WITHHELD":
        # The method travels as a code: an older thesis's method paragraph carries that thesis's view.
        packet["industryMethod"] = packet["commonFacts"]["industryMethod"] = method
        withhold_prior_conclusions(packet, ctx, issuer)
        quant_status = packet["commonFacts"]["quantModel"]["status"]
    packet["applicableKnowledge"] = know.packet_items(row, method, research_routes,
        max(fund_exposures.values(), default=0) or None, packet["assetType"],
        contract_evidence=economics_review, quant_status=quant_status) if ARM["knowledge"] else []
    return packet


VALUATION_CONTRACT = (
    "commonFacts.valuationBasis holds the observable starting point every analysis shares: price, share basis, "
    "trailing per-share metrics rebuilt from printed components, net cash, and today's multiples computed from them "
    "(todayMultiples). Do not restate today's multiple, share count or net cash. In every scenarioGrid case set "
    "basisMetric to one VERIFIED metric id in valuationBasis.metrics and give metricValue on that same definition "
    "for the 12 months ending at the horizon end. Your future earnings, growth, duration and terminal multiple are "
    "your own judgment; the multiple-hold return is computed from your metricValue at today's multiple. A metric "
    "marked DEFINITION_MIXED or UNVERIFIED has no value: do not construct one, and do not invent consensus figures.")


def attach_valuation_basis(packet: dict, ctx: dict, ticker: str) -> None:
    """Both arms get the same observable valuation facts and the multiples computed from them."""
    comp = _mod("idt_compare_for_analyze", HERE / "compare.py")
    company = comp.basis_company(ctx.get("valuationBasis"), ticker)
    if not company:
        return
    packet["commonFacts"]["valuationBasis"] = {**company, "todayMultiples": comp.basis_multiples(company),
                                               "contract": ctx["valuationBasis"]["contract"]}
    packet["valuationContract"] = VALUATION_CONTRACT
    packet["commonFactsSha256"] = ctx["discovery"].stamp(packet["commonFacts"])


def validate_basis_metric(a: dict, pkt: dict) -> list[str]:
    basis = (pkt.get("commonFacts") or {}).get("valuationBasis")
    if not basis:
        return []
    verified = {k for k, v in basis["todayMultiples"].items() if v.get("status") == "VERIFIED"}
    if not verified:
        return []
    errs = []
    for case in a.get("scenarioGrid") or []:
        if isinstance(case, dict) and case.get("basisMetric") not in verified:
            errs.append(f"scenarioGrid {case.get('name')}: basisMetric must be one of {sorted(verified)}")
    return errs


# A fact unit keeps what was disclosed; an Investment note or a past verdict is not a fact.
FACT_UNIT_FIELDS = ("factId", "ticker", "kind", "definition", "value", "unit", "period", "availableOn",
                    "source", "status")


def withhold_prior_conclusions(packet: dict, ctx: dict, ticker: str) -> None:
    """Q/G/K: both AI arms see the same disclosed facts and the quant model's own output, and neither sees an
    earlier Investment thesis, verdict, peer idea, ETF scenario or analyst note. Only applicableKnowledge (added
    after this, in the K arm alone) may differ between them."""
    facts = packet["commonFacts"]
    for key in ("priorThesis", "priorDecision", "verifiedAdditions", "businessPeerIdeas", "comparatorScenarios"):
        facts.pop(key, None)
    facts["commonFactUnits"] = [{k: u[k] for k in FACT_UNIT_FIELDS if k in u} for u in facts["commonFactUnits"]]
    facts["factChecks"] = [{k: c[k] for k in ("ticker", "conditionPrefix", "status", "value", "source", "checkedOn")
                            if k in c} for c in facts.get("factChecks", [])]
    facts["peers"] = [{k: v for k, v in peer.items() if k != "hasPriorAnalysis"} for peer in facts.get("peers", [])]
    quant = ctx.get("quantCandidates", {}).get(ticker)
    facts["quantModel"] = quant or {"status": "NOT_IN_QUANT_CANDIDATE_FILE"}
    packet["priorConclusions"] = "WITHHELD"
    packet["commonFactsSha256"] = ctx["discovery"].stamp(facts)


def load_quant_candidates(path: Path, as_of: str) -> dict:
    """The quant model's output as handed over (ticker, status, rank, weight, reason); never recomputed here."""
    doc = load_json(path)
    if dt.date.fromisoformat(doc["asOf"]) > dt.date.fromisoformat(as_of):
        raise ValueError("Quant candidates cannot be later than the analysis date")
    allowed = {"SELECTED", "BOUNDARY_IN", "BOUNDARY_OUT", "NOT_SELECTED", "EXCLUDED_DATA", "PENDING_QUANT"}
    out = {}
    for c in doc["candidates"]:
        if c["status"] not in allowed:
            raise ValueError(f"{c['ticker']}: unknown quant status {c['status']}")
        if c["ticker"] in out:
            raise ValueError(f"{c['ticker']}: duplicate quant candidate")
        out[c["ticker"]] = {k: c[k] for k in ("status", "industry", "rankInIndustry", "activeWeight", "reason") if k in c}
        out[c["ticker"]]["model"] = doc["model"]
    return out


def discovery_packet(ctx, r, price, method, alternatives, etf, reason, *, include_research=True):
    d = ctx["discovery"]
    snapshot = r.get("discoveryFacts", {})
    universe = [v["discoveryFacts"] for v in ctx["rows"].values() if "discoveryFacts" in v]
    method = d.analysis_method(snapshot, method) if snapshot else method
    ticker = r["ticker"]
    verified = ctx.get("verified", {})
    updates = verified.get("companies", {}).get(ticker, {})
    additions = [a for a in updates.get("observations", []) if a["availableOn"] <= ctx["asOf"]]
    quote = updates.get("priceRef")
    if quote and quote["date"] <= ctx["asOf"] and (not price or quote["date"] >= price["date"]):
        price = quote
    fact_path = ctx["manifest"]["inputs"].get("factChecks")
    fact_doc = load_json(ROOT / fact_path) if fact_path else {}
    checks = fact_doc.get("checks", [])
    units = [f for f in fact_doc.get("facts", [])
             if f["ticker"] == ticker and (f["status"] != "VERIFIED" or (f.get("availableOn") or "") <= ctx["asOf"])]
    facts = {"data": {k: v for k, v in snapshot.items() if k not in {"discovery"}},
             "commonFactUnits": units,
             "priceRef": price or snapshot.get("snapshotPrice"),
             "factChecks": [c for c in checks if c["ticker"] == ticker and c["checkedOn"] <= ctx["asOf"]],
             "verifiedAdditions": additions, "businessPeerIdeas": updates.get("businessPeerIdeas", []),
             "comparatorScenarios": verified.get("comparators", {}).get(r["region"], []),
             "peers": d.peer_facts(snapshot, universe, ctx["theses"]) if snapshot else [],
             "alternatives": alternatives, "comparisonMonths": 24,
             "comparisonConvention": "same entry date, currency, tax and fees; missing inputs are unknown",
             "industryMethod": method}
    if ctx["manifest"].get("integratedReview"):
        if ctx["manifest"]["integratedReview"].get("canonical"):
            facts.pop("verifiedAdditions")
            decide = _mod("idt_decide_fact_digests", HERE / "decide.py")
            facts["reviewedFactDigests"] = {f["factId"]: decide.fact_digest(f) for f in units}
            facts["marketContext"] = ctx["decisions"].get("marketContext", [])
        else:
            facts["reconciledFacts"] = (r.get("directBook", {}).get("factReconciliation") or {}).get("facts", [])
        facts["economicTriage"] = r.get("economicTriage")
    packet = {"schema": "analysis-packet-discovery-v4", "asOf": ctx["asOf"], "ticker": ticker,
              "name": r["name"], "region": r["region"], "assetType": "ETF" if etf else "STOCK",
              "commonFacts": facts, "commonFactsSha256": d.stamp(facts), "priceRef": facts["priceRef"],
              "industryMethod": method, "alternatives": alternatives,
              "inputUse": "Use the frozen commonFacts first. In a paired comparison set the same no-new-source budget.",
              "instructions": "Compare both to cash and the same-horizon ETF. State required earnings, adverse evidence, "
                              "no-rerating case and falsifiers. Identify facts versus future assumptions. "
                              "List researchApplied entries with evidenceId and changedDecision when the research arm supplies evidence."}
    if ARM["knowledge"] and include_research:
        kp = load_json(KNOWLEDGE)
        packet["research"] = {**d.economic_context(snapshot or {"discovery": {}}, method),
                              "routeReason": reason,
                              "industryMethodGuide": kp["industryMethods"].get(method, kp["industryMethods"]["GENERIC"])}
    return packet


def run_record_dir(ctx):
    manifest = ctx.get("manifest", {})
    if manifest.get("inputs", {}).get("discoverySnapshot"):
        review_suffix = "-reasoning" if (manifest.get("sharedReview") or {}).get("economicReasoningReview") else ""
        return ROOT / manifest["output"] / ("analysis-records" + arm_suffix() + review_suffix)
    return record_dir(ctx["asOf"])


# ------------------------------------------------------------------------------------------ validate / ingest
def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def validate(a: dict, as_of: str) -> list[str]:
    errs = [f"missing {k}" for k in REQUIRED if k not in a]
    if errs:
        return errs
    if a["status"] not in STATUSES:
        errs.append(f"status {a['status']}")
    if a["evidenceSufficiency"] not in ("SUFFICIENT", "PARTIAL_SECONDARY_SOURCES"):
        errs.append("evidenceSufficiency")
    close = (a.get("priceRef") or {}).get("close")
    if not _num(close) or close <= 0:
        errs.append("priceRef.close")
    names = sorted(s.get("name") for s in a["scenarioGrid"])
    if names != ["base", "bear", "bull"]:
        errs.append(f"scenario names {names}")
    for s in a["scenarioGrid"]:
        need = ("horizonMonths", "metricValue", "multiple", "cumulativeDistributionsPerShare", "impliedPrice",
                "impliedTotalReturn")
        if not all(_num(s.get(k)) for k in need):
            errs.append(f"scenario {s.get('name')} non-numeric field")
            continue
        price = s["metricValue"] * s["multiple"] + (s.get("netCashPerShare") or 0)
        if abs(price - s["impliedPrice"]) > ARITH_TOL * max(abs(price), 1e-9):
            errs.append(f"scenario {s['name']} impliedPrice {s['impliedPrice']} != metric x multiple {price:.4g}")
        if _num(close) and close > 0:
            ret = (s["impliedPrice"] + s["cumulativeDistributionsPerShare"]) / close - 1
            if abs(ret - s["impliedTotalReturn"]) > ARITH_TOL:
                errs.append(f"scenario {s['name']} impliedTotalReturn {s['impliedTotalReturn']} != {ret:.4f}")
    grid = {s.get("name"): s.get("impliedTotalReturn") for s in a["scenarioGrid"]}
    if all(_num(grid.get(k)) for k in ("bear", "base", "bull")) and not grid["bear"] <= grid["base"] <= grid["bull"]:
        errs.append("scenario order bear <= base <= bull violated")
    for f in a["falsifiers"]:
        for k in ("id", "metric", "comparator", "threshold", "thresholdBasis", "onCross"):
            if k not in f:
                errs.append(f"falsifier missing {k}")
        if f.get("onCross") not in ("REVIEW", "WITHDRAW"):
            errs.append(f"falsifier {f.get('id')} onCross")
        if f.get("observed") is not None and not f.get("observedDisclosedOn"):
            errs.append(f"falsifier {f.get('id')} observed without disclosure date")
        if f.get("observedDisclosedOn") and f["observedDisclosedOn"] > as_of:
            errs.append(f"falsifier {f.get('id')} disclosed after asOf")
    if not a["sources"]:
        errs.append("no sources")
    for s in a["sources"]:
        if not s.get("url") or not s.get("published"):
            errs.append(f"source without url/published: {s.get('title')}")
        elif s["published"][:10] > as_of:
            errs.append(f"source published after asOf: {s.get('url')}")
    if a["evidenceSufficiency"] == "SUFFICIENT" and not any(s.get("primary") for s in a["sources"]):
        errs.append("SUFFICIENT without a primary source")
    if PROMPT_VERSION != "v1":
        errs += validate_v2(a, as_of)
    return errs


def validate_v2(a: dict, as_of: str) -> list[str]:
    """v2 valuation discipline: one horizon, forward-NTM metric dated to the horizon end, stated multiple basis,
    typed conditions, numeric falsifiers."""
    errs = [f"missing {k}" for k in REQUIRED_V2 if k not in a]
    if errs:
        return errs
    h = a["bestHorizonMonths"]
    if h not in HORIZONS:
        errs.append(f"bestHorizonMonths {h} not in {HORIZONS}")
    end_year = int(as_of[:4]) + (int(as_of[5:7]) - 1 + int(h or 0)) // 12
    for s in a["scenarioGrid"]:
        if s.get("horizonMonths") != h:
            errs.append(f"scenario {s.get('name')} horizon {s.get('horizonMonths')} != bestHorizonMonths {h}")
        if not s.get("multipleBasis"):
            errs.append(f"scenario {s.get('name')} without multipleBasis")
        years = [int(y) for y in re.findall(r"20\d\d", str(s.get("metricPeriod") or ""))]
        if not years:
            errs.append(f"scenario {s.get('name')} metricPeriod missing a year")
        elif max(years) not in (end_year, end_year + 1):
            errs.append(f"scenario {s.get('name')} metricPeriod {s.get('metricPeriod')} is not the forward 12 months "
                        f"at the horizon end ({end_year}/{end_year + 1})")
    for c in a["conditions"]:
        if not isinstance(c, dict) or c.get("type") not in ("FACT_VERIFICATION", "FUTURE_EVENT"):
            errs.append(f"condition without type: {str(c)[:60]}")
    for f in a["falsifiers"]:
        if f.get("comparator") not in ("<", ">") or not _num(f.get("threshold")):
            errs.append(f"falsifier {f.get('id')} not numeric")
        if f.get("observed") is not None and not _num(f.get("observed")):
            errs.append(f"falsifier {f.get('id')} observed not numeric")
    return errs


def to_thesis(a: dict, record_path: str) -> dict:
    th = {k: a[k] for k in REQUIRED if k in a}
    th.update({"market": market_region(a["ticker"]), "reviewDepth": "AGENT_ANALYSIS_V1",
               "cluster": a.get("cluster"), "horizon": a.get("horizon"), "strengtheners": a.get("strengtheners", []),
               "referencePrice": {"value": a["priceRef"]["close"], "currency": a["priceRef"].get("currency"),
                                  "date": a["priceRef"].get("date"), "source": "agent priceRef"},
               "aiChange": a["changesVsPrior"], "analysisRecord": record_path})
    for f in th["falsifiers"]:
        f.setdefault("ruleEffectiveFrom", a["asOf"])
    typed = [c for c in th.get("conditions") or [] if isinstance(c, dict)]
    if typed:  # v2: text list for decide.py, types kept beside it for sizing
        th["conditionTypes"] = [c.get("type") for c in typed]
        th["conditions"] = [f"[{c.get('type')}] {c.get('text')}" + (f" (by {c['by']})" if c.get("by") else "")
                            for c in typed]
    for k in ("assetType", "currentImplied", "cyclePosition", "dilutionAndReinvestment", "bestHorizonMonths",
              "discovery", "knowledgeApplied", "valueWithoutRerating", "peerComparison", "economicReasoning"):
        if k in a:
            th[k] = a[k]
    if PROMPT_VERSION != "v1":
        th["reviewDepth"] = f"AGENT_ANALYSIS_{PROMPT_VERSION.upper()}"
    return th


def diff_vs_prior(a: dict, prior: dict | None) -> dict:
    if not prior:
        return {"prior": None}
    return {"priorStatus": prior.get("status"), "status": a["status"],
            "priorSufficiency": prior.get("evidenceSufficiency"), "sufficiency": a["evidenceSufficiency"],
            "statusChanged": prior.get("status") != a["status"]}


def extract_json(text: str) -> dict:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def ingest(ctx: dict, analysis: dict, *, raw: str, pkt: dict, runner: str, started: str, model=None) -> dict:
    as_of = ctx["asOf"]
    errs = validate_full(analysis, as_of, pkt)
    if pkt.get("schema") == "analysis-packet-discovery-v4":
        if analysis.get("ticker") != pkt["ticker"]:
            errs.append("agent ticker does not match discovery packet")
        allowed = {e["id"] for e in (pkt.get("research") or {}).get("evidence", [])}
        applied = analysis.get("researchApplied", [])
        if not isinstance(applied, list) or any(
                not isinstance(x, dict) or x.get("evidenceId") not in allowed or not x.get("changedDecision")
                for x in applied):
            errs.append("researchApplied must cite an evidenceId from the packet and explain its effect")
    rec_dir = run_record_dir(ctx)
    rec_dir.mkdir(parents=True, exist_ok=True)
    destination = rec_dir / f"{pkt['ticker']}.json"
    rel = os.path.relpath(destination, ROOT)
    record = {"schema": "analysis-run-record-v1", "promptVersion": PROMPT_VERSION, "asOf": as_of, "ticker": pkt["ticker"], "runner": runner,
              "startedAt": started, "promptSha256": sha256(PROMPT), "knowledgePackSha256": sha256(KNOWLEDGE),
              "packetSha256": sha256_bytes(json.dumps(pkt, sort_keys=True, ensure_ascii=False).encode()),
              "packet": pkt, "rawResponseSha256": sha256_bytes(raw.encode()), "rawResponse": raw,
              "valid": not errs, "errors": errs, "analysis": analysis,
              "diffVsPrior": diff_vs_prior(analysis, ctx["theses"].get(pkt["ticker"])),
              "model": model}  # None when unknown; a paired comparison then refuses the pair (compare.pair_eligibility)
    if pkt.get("schema") == "analysis-packet-v5":
        record["commonFactsSha256"] = pkt["commonFactsSha256"]
        if ctx["manifest"].get("integratedReview", {}).get("canonical"):
            record.update({"model": model, "pairedPromptSha256": sha256(PROMPT),
                           "knowledgeEnabled": ARM["knowledge"],
                           "analysisBudget": {"maxTurnsPerCall": 60, "web": ARM["web"],
                                              "declared": pkt["commonFacts"]["comparativeBudget"]}})
            if destination.exists():
                archived = rec_dir / "prior-inputs"
                archived.mkdir(exist_ok=True)
                (archived / f"{pkt['ticker']}-{sha256(destination)}.json").write_bytes(destination.read_bytes())
    if pkt.get("schema") == "analysis-packet-discovery-v4":
        record["commonFactsSha256"] = pkt["commonFactsSha256"]
        record["researchApplied"] = analysis.get("researchApplied", [])
    destination.write_text(json.dumps(record, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    return {"ticker": pkt["ticker"], "valid": not errs, "errors": errs, "record": rel}


def build_overlay(as_of: str, ctx=None) -> Path:
    """All valid run records of one date -> a deterministic thesis overlay decide.py reads."""
    theses = []
    directory = run_record_dir(ctx) if ctx else record_dir(as_of)
    for p in sorted(directory.glob("*.json")):
        rec = load_json(p)
        if rec["valid"]:
            th = to_thesis(rec["analysis"], os.path.relpath(p, ROOT))
            if rec.get("startedAt"):
                th["analysedOn"] = rec["startedAt"][:10]  # facts checked after this date send the name back
            digests = (rec.get("packet", {}).get("commonFacts") or {}).get("reviewedFactDigests")
            if digests is not None:
                th["reviewedFactDigests"] = digests
            theses.append(th)
    tag = "" if PROMPT_VERSION == "v1" else f"-{PROMPT_VERSION}{arm_suffix()}"
    out = HERE / f"theses-overlay-{as_of.replace('-', '')}{tag}.json"
    if ctx and ctx["manifest"]["inputs"].get("discoverySnapshot"):
        output_suffix = directory.name.removeprefix("analysis-records")
        out = directory.parent / f"theses-overlay-discovery-v4{output_suffix}.json"
    out.write_text(json.dumps({"schema": "thesis-overlay-v1", "asOf": as_of, "theses": theses},
                              ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    return out


# ------------------------------------------------------------------------------------------ runner
def run_claude_cli(prompt_text: str, timeout: int = 1800, max_turns: int = 60) -> dict:
    """Headless Claude Code in an empty directory: web tools only (none in the no-web arm), no repository, no MCP."""
    tools = "WebSearch,WebFetch" if ARM.get("web", True) else ""
    with tempfile.TemporaryDirectory() as tmp:
        cmd = ["claude", "-p", prompt_text, "--tools", tools, "--allowedTools", tools,
               "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--setting-sources", "",
               "--output-format", "json", "--max-turns", str(max_turns)]
        res = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(f"claude-cli exit {res.returncode}: {res.stderr[-300:]} | {res.stdout[-300:]}")
    out = json.loads(res.stdout)
    return {"text": out.get("result", ""), "turns": out.get("num_turns"), "costUsd": out.get("total_cost_usd"),
            "isError": out.get("is_error"), "model": sorted((out.get("modelUsage") or {}).keys()) or None}


def run(ctx: dict, tickers: list[str], reasons: dict, runner: str, workers: int, repair: bool = True) -> list[dict]:
    if ctx.get("manifest", {}).get("inputs", {}).get("discoverySnapshot"):
        # packets carry vendor-derived per-name values: an automated run is allowed only when its records land in
        # the private output (outside the repository), never in a directory that could be committed
        rec = run_record_dir(ctx).resolve()
        if ROOT.resolve() in rec.parents:
            raise SystemExit("Use the v4 packet/ingest path in the approved private workspace "
                             "(snapshot packets may not be written inside the repository)")
    if runner != "claude-cli":
        raise SystemExit("only runner claude-cli is automated; an interactive agent writes JSON and calls ingest")
    prompt = PROMPT.read_text()

    def one(t):
        pkt = packet(ctx, t, reasons.get(t, ""))
        prior = run_record_dir(ctx) / f"{t}.json"
        previous = load_json(prior) if prior.exists() else None
        if (previous and ctx["manifest"].get("integratedReview", {}).get("canonical")
                and previous.get("commonFactsSha256") != pkt.get("commonFactsSha256")):
            previous = None
        if previous and previous["valid"]:
            return {"ticker": t, "skipped": "valid record already stored"}
        if repair and previous and not previous["valid"]:
            rec = previous
            raw, errs = rec["rawResponse"], rec["errors"]
            fix = (prompt + "\n\n## 패킷\n" + json.dumps(pkt, ensure_ascii=False, indent=1)
                   + "\n\n## 이전 출력의 검증 오류 (수정한 JSON 전체를 다시 출력)\n" + json.dumps(errs, ensure_ascii=False)
                   + "\n\n## 이전 출력\n" + raw)
            res2 = run_claude_cli(fix)
            try:
                analysis = extract_json(res2["text"])
            except (ValueError, json.JSONDecodeError) as e:
                analysis = {"ticker": t, "parseError": str(e)}
            return ingest(ctx, analysis, raw=raw + "\n\n=== REPAIR ROUND ===\n" + res2["text"], pkt=pkt,
                          started=rec["startedAt"], model=res2.get("model"), runner=rec["runner"] + f"; repair round turns={res2['turns']}, "
                          f"reportedCostUsd={res2['costUsd']}, prior errors={errs}")
        started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        text = prompt + "\n\n## 패킷\n" + json.dumps(pkt, ensure_ascii=False, indent=1)
        res = run_claude_cli(text)
        model = res.get("model")
        raw = res["text"]
        try:
            analysis = extract_json(raw)
        except (ValueError, json.JSONDecodeError) as e:
            analysis = {"ticker": t, "parseError": str(e)}
        runner = f"claude-cli headless, web tools only, turns={res['turns']}, reportedCostUsd={res['costUsd']}"
        errs = validate_full(analysis, ctx["asOf"], pkt)
        if errs and repair:
            # one repair round: the agent gets its own JSON and the validator's errors, nothing else
            fix = (prompt + "\n\n## 패킷\n" + json.dumps(pkt, ensure_ascii=False, indent=1)
                   + "\n\n## 이전 출력의 검증 오류 (수정한 JSON 전체를 다시 출력)\n" + json.dumps(errs, ensure_ascii=False)
                   + "\n\n## 이전 출력\n" + raw)
            res2 = run_claude_cli(fix)
            if res2.get("model") != model:
                model = None
            raw = raw + "\n\n=== REPAIR ROUND ===\n" + res2["text"]
            try:
                analysis = extract_json(res2["text"])
            except (ValueError, json.JSONDecodeError) as e:
                analysis = {"ticker": t, "parseError": str(e)}
            runner += f"; repair round turns={res2['turns']}, reportedCostUsd={res2['costUsd']}, prior errors={errs}"
        return ingest(ctx, analysis, raw=raw, pkt=pkt, started=started, runner=runner, model=model)

    def guarded(t):
        try:
            return one(t)
        except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
            # a failed call (usage limit, timeout) leaves no record; the next run retries the ticker
            return {"ticker": t, "failed": f"{type(e).__name__}: {str(e)[:300]}"}

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(guarded, tickers))


# ------------------------------------------------------------------------------------------ tier 2: low-cost triage
TRIAGE_CLASSES = ("DEEP_REVIEW", "LOWER_PRIORITY", "LIKELY_ACCOUNTING_ARTIFACT", "DATA_INSUFFICIENT", "METHOD_MISMATCH")
TRIAGE_PROMPT = """You triage stocks for a long-only investor who compares every name with a cheap market ETF
(KODEX 200 in Korea, SPY in the US) after costs and tax. The quantitative routes below only say a name is worth
reading; they are not buy signals. For EACH name decide where deep analysis time should go, using the facts given
and your own knowledge of the company and its industry. Your knowledge may be months old: say so when it matters.

Classes:
- DEEP_REVIEW: a plausible economic reason that future shareholder earnings/cash could beat what the price implies
  (structural demand/supply change, margin repair with evidence, customer capex reaching this supplier, capital
  return capacity) AND no obvious reason the signal is an artefact.
- LOWER_PRIORITY: the signal is real but the price already reflects it, or the upside is ETF-like with more risk.
- LIKELY_ACCOUNTING_ARTIFACT: the route is driven by a one-off (impairment reversal, tax valuation allowance, asset
  sale, base effect where the change exceeds the level, holding-company double counting).
- DATA_INSUFFICIENT: the facts given are too thin to say anything.
- METHOD_MISMATCH: the metric does not fit the business (banks/insurers on earnings yield vs book, REITs, holdcos).

Rules: one entry per name, same order. keyVariable = the one economic variable that would change the verdict.
reason <= 240 characters, in Korean, no repetition of the input numbers (refer to them in words).
Return ONLY a JSON array: [{"ticker": "...", "triage": "<class>", "keyVariable": "...", "reason": "..."}]

Names:
"""


def triage_flags(df: dict) -> list[str]:
    """Deterministic pre-screen on the snapshot facts (no AI): arithmetic warnings, never a verdict."""
    m = {k: (v or {}).get("value") for k, v in (df.get("metrics") or {}).items()}
    a = df.get("accountingFacts") or {}
    out = []
    ey, dc = m.get("earningsYield"), m.get("earningsChangeToCap")
    if isinstance(ey, (int, float)) and isinstance(dc, (int, float)) and ey > 0 and dc > ey:
        out.append("EARNINGS_CHANGE_EXCEEDS_LEVEL")
    if isinstance(a.get("ni"), (int, float)) and a["ni"] <= 0:
        out.append("LOSS_MAKING")
    if sum(isinstance(m.get(k), (int, float)) for k in ("earningsYield", "operatingCashYield", "freeCashYield")) < 2:
        out.append("THIN_VALUE_DATA")
    return out


def triage_item(r: dict) -> dict:
    df = r["discoveryFacts"]
    sig = lambda x: None if not isinstance(x, (int, float)) else float(f"{x:.3g}")  # noqa: E731
    met = {k: [sig(v.get("value")), None if not v.get("market") else round(v["market"]["percentile"])]
           for k, v in (df.get("metrics") or {}).items() if v}
    acc = {k: sig(v / 1e9) for k, v in (df.get("accountingFacts") or {}).items()
           if k in ("ni", "priorNi", "ocfTtm", "capex", "sales", "bookEquity", "opIncomeTtm") and isinstance(v, (int, float))}
    return {"ticker": r["ticker"], "name": r["name"], "region": r["region"], "industry": df.get("industry"),
            "routes": sorted(df.get("discovery") or {}), "marketCapBn": sig((df.get("marketCap") or 0) / 1e9),
            "metrics[value, marketPct]": met, "accountingBn": acc, "flags": triage_flags(df)}


def triage(ctx: dict, batch_size: int, limit: int | None, workers: int) -> dict:
    """Tier 2: every route-qualified name without a judgment, in batches, one CLI call per batch, no web. Output is
    a review priority, never a level, weight or expected return; records stay in the private output."""
    m = ctx["manifest"]
    dec = load_json(ROOT / m["output"] / "decisions.json")
    rows = [r for r in dec["rows"] if (r.get("discoveryFacts") or {}).get("discovery")
            and r["directBook"].get("level") is None]
    rows.sort(key=lambda r: (r["region"], r["ticker"]))
    rows = rows[:limit] if limit else rows
    items = [triage_item(r) for r in rows]
    out_dir = ROOT / m["output"] / "triage"
    if ROOT.resolve() in out_dir.resolve().parents:
        raise SystemExit("triage records hold snapshot values and must be written outside the repository")
    out_dir.mkdir(parents=True, exist_ok=True)
    batches = [items[i:i + batch_size] for i in range(0, len(items), batch_size)]
    ARM["web"] = False

    def one(i_b):
        i, b = i_b
        dest = out_dir / f"batch-{i:03d}.json"
        if dest.exists():
            prev = load_json(dest)
            if prev.get("valid") and "missing" in prev:
                return prev
            if prev.get("raw") and prev.get("inputSha256") == sha256_bytes((TRIAGE_PROMPT + json.dumps(b, ensure_ascii=False)).encode()):
                res = {"text": prev["raw"], "costUsd": prev.get("costUsd")}  # re-parse a stored answer, no new call
                return finish(i, b, res, dest)
        res = run_claude_cli(TRIAGE_PROMPT + json.dumps(b, ensure_ascii=False), timeout=1200, max_turns=2)
        return finish(i, b, res, dest)

    def finish(i, b, res, dest):
        text = TRIAGE_PROMPT + json.dumps(b, ensure_ascii=False)
        txt = res["text"]
        try:
            ans = json.loads(txt[txt.index("["):txt.rindex("]") + 1])
        except Exception as e:  # noqa: BLE001
            ans = {"parseError": str(e)}
        want = [x["ticker"] for x in b]
        if isinstance(ans, list):  # keep every well-formed entry for a name in this batch; list the rest as missing
            ans = [x for x in ans if isinstance(x, dict) and x.get("ticker") in want and x.get("triage") in TRIAGE_CLASSES]
        ok = isinstance(ans, list) and bool(ans)
        missing = [t for t in want if not isinstance(ans, list) or t not in {x["ticker"] for x in ans}]
        rec = {"batch": i, "promptSha256": sha256_bytes(TRIAGE_PROMPT.encode()), "inputSha256": sha256_bytes(text.encode()),
               "costUsd": res.get("costUsd"), "valid": ok, "answer": ans, "missing": missing, "flags": {x["ticker"]: x["flags"] for x in b},
               "raw": res["text"]}
        dest.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n")
        return rec
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        recs = list(ex.map(one, enumerate(batches)))
    entries = []
    for rec in recs:
        if not rec["valid"]:
            continue
        for x in rec["answer"]:
            entries.append({"ticker": x["ticker"], "triage": x["triage"], "keyVariable": x.get("keyVariable"),
                            "reason": x.get("reason"), "flags": rec["flags"].get(x["ticker"], [])})
    summary = {"schema": "low-cost-review-v1", "asOf": ctx["asOf"], "manifestOutput": m["output"],
               "evidenceClass": "TRIAGE_PRIORITY_NOT_A_JUDGMENT_NOT_AN_EXPECTED_RETURN",
               "method": "one headless CLI call per batch, no web, snapshot facts + model knowledge (may be months old)",
               "promptSha256": sha256_bytes(TRIAGE_PROMPT.encode()), "batchSize": batch_size,
               "population": len(items), "classified": len(entries),
               "invalidBatches": [r["batch"] for r in recs if not r["valid"]],
               "unclassified": sorted(t for r in recs for t in r.get("missing", [])),
               "costUsd": round(sum(r.get("costUsd") or 0 for r in recs), 4),
               "counts": {c: sum(e["triage"] == c for e in entries) for c in TRIAGE_CLASSES}, "entries": entries}
    return summary


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["queue", "packet", "run", "ingest", "overlay", "triage"])
    ap.add_argument("--batch-size", type=int, default=30)
    ap.add_argument("--out", default=None, help="triage: where to write the public summary (no snapshot values)")
    ap.add_argument("--manifest", default=str(HERE / "manifest-20261209.json"))
    ap.add_argument("--tickers", default="")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--runner", default="claude-cli")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--file", default=None, help="agent JSON for ingest")
    ap.add_argument("--prompt-version", default="v2", choices=["v2", "v3"])
    ap.add_argument("--no-knowledge", action="store_true",
                    help="paired control arm: strip research knowledge, routes and prior theses from the packet")
    ap.add_argument("--no-web", action="store_true",
                    help="no web tools: the agent works from the packet and the prior thesis's sources only")
    ap.add_argument("--repeat", type=int, default=None, help="repeat index for a paired run (own record folder)")
    a = ap.parse_args(argv)
    ARM["knowledge"] = not a.no_knowledge
    ARM["web"] = not a.no_web
    ARM["repeat"] = a.repeat
    set_prompt_version(a.prompt_version)
    ctx = context(Path(a.manifest))
    if a.mode == "overlay":
        print(build_overlay(ctx["asOf"], ctx))
        return
    if a.mode == "triage":
        res = triage(ctx, a.batch_size, a.limit, a.workers)
        if a.out:
            Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
        print(json.dumps({k: res[k] for k in ("population", "classified", "invalidBatches", "costUsd", "counts")}))
        return
    q = queue(ctx, a.limit)
    if a.mode == "queue":
        print(json.dumps(q, ensure_ascii=False, indent=1))
        return
    reasons = {x["ticker"]: x["reason"] for x in q}
    tickers = [t for t in a.tickers.split(",") if t] or [x["ticker"] for x in q]
    if a.mode == "packet":
        for t in tickers:
            print(json.dumps(packet(ctx, t, reasons.get(t, "")), ensure_ascii=False, indent=1))
        return
    if a.mode == "ingest":
        raw = Path(a.file).read_text()
        pkt = packet(ctx, tickers[0], reasons.get(tickers[0], ""))
        print(json.dumps(ingest(ctx, extract_json(raw), raw=raw, pkt=pkt, runner=a.runner,
                                started=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")),
                         ensure_ascii=False))
        return
    print(json.dumps(run(ctx, tickers, reasons, a.runner, a.workers), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
