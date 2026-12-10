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
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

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

    kr_ids = sorted(set(km) | {t for t in notes if t.endswith(".KS")})
    us_ids = sorted(set(um) | set(sp) | set(nd) | {t for t in notes if not t.endswith(".KS")})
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
    inp = {k: (ROOT / v if v else None) for k, v in m["inputs"].items()}
    notes = json.loads(inp["economicNotes"].read_text())["notes"]
    idx = thesis_index(json.loads(inp["theses"].read_text()), json.loads(inp["carryover"].read_text()), notes)
    for rel in m.get("thesisOverlays", []):
        for th in json.loads((ROOT / rel).read_text())["theses"]:
            prior = idx.get(th["ticker"])
            idx[th["ticker"]] = {**th, "priorStatus": (prior or {}).get("status")}
    return idx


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
        action = policy["directBook"]["actions"][table][str(level)]
        if review and level < 5:
            action = {"held": "HOLD_PENDING_REVIEW", "previouslyExited": "REVIEW_BEFORE_REENTRY"}.get(
                table, "REVIEW_BEFORE_BUY")
            why = "재분석 필요(분석자 임계 초과): " + why
        direct = {"level": level, "verdict": policy["directBook"]["levels"][str(level)],
                  "action": action, "reason": why, "reviewRequired": review,
                  "status": th["status"], "evidenceSufficiency": th.get("evidenceSufficiency"),
                  "reviewDepth": th.get("reviewDepth"), "conditions": th.get("conditions") or [],
                  "falsifiers": fstates, "validUntil": th.get("validUntil"), "nextEvent": th.get("nextEvent"),
                  "independentThesis": not rec["validLegs"], "correction": th.get("correction"),
                  "priorStatus": th.get("priorStatus")}
    cluster = (th or {}).get("cluster") or rec.get("cluster")
    if th is not None and th.get("name") and rec["name"] == t:
        rec["name"] = th["name"]
    return {**rec, "cluster": cluster, "groupBook": group, "directBook": direct,
            "counterEvidence": counter_evidence(rec, th, policy),
            "decisionScope": "RESEARCH_DECISION_NOT_TARGET_WEIGHT"}


def independent_rows(theses_idx: dict, seen: set) -> list:
    """Theses for names no producer selected (independent discovery route)."""
    rows = []
    for t, th in sorted(theses_idx.items()):
        if t in seen:
            continue
        rows.append({"ticker": t, "name": th.get("name", t), "region": "KR" if t.endswith(".KS") else "US",
                     "groupMember": False, "groupWeight": 0.0, "legs": [], "validLegs": [], "invalidLegs": [],
                     "mom121": None, "cluster": None})
    return rows


def merge_opportunity_snapshot(records, snapshot, as_of):
    if snapshot.get("schema") != "independent-opportunity-snapshot-v4" or snapshot["asOf"] != as_of:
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


def run(manifest_path: Path) -> dict:
    m = json.loads(manifest_path.read_text())
    inp = {k: (ROOT / v if v else None) for k, v in m["inputs"].items()}
    policy = json.loads(inp["policy"].read_text())
    k, u = parse(inp["krGroupBook"]), parse(inp["usGroupBook"])
    notes = json.loads(inp["economicNotes"].read_text())["notes"]
    book = json.loads(inp["currentDirectBook"].read_text()) if inp.get("currentDirectBook") else {"held": [], "exited": []}
    held, exited = set(book.get("held", [])), set(book.get("exited", []))

    cand = join_candidates(k, u, notes)
    bp = k["legBreakpoints"]["ret_12_1"]["top_tercile_breakpoint"]
    idx = load_theses(m)
    kr = [ROUTES.kr_record(r, {}, bp) for r in cand["kr"]]
    us = [ROUTES.us_record(r) for r in cand["us"]]
    seen = {r["ticker"] for r in kr + us}
    extra = independent_rows(idx, seen)
    records = kr + us + extra
    source = inp.get("discoverySnapshot")
    if source:
        records = merge_opportunity_snapshot(records, parse(source), m["asOf"])
    rows = [decide_row(r, idx.get(r["ticker"]), policy, held, exited, m["asOf"]) for r in records]

    # Review queue: research-selected names with no thesis (more valid legs first, then weight) + expired theses.
    q = {}
    for region in ("KR", "US"):
        if source:
            pool = [r["discoveryFacts"] for r in rows if r["region"] == region and "discoveryFacts" in r]
            q[region] = DISCOVERY.review_order(pool, idx, min(m["reviewQueueSize"][region], DISCOVERY.REVIEW_LIMIT))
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
                   **{f"thesisOverlay{i}": {"path": rel, "sha256": sha256(ROOT / rel)}
                      for i, rel in enumerate(m.get("thesisOverlays", []))}},
        "signalDates": {"kr": k["signalDate"], "us": u["asOf"]},
        "counts": {"rows": len(rows), "kr": sum(r["region"] == "KR" for r in rows),
                   "us": sum(r["region"] == "US" for r in rows), "independentOnly": len(extra),
                   "byLevel": {str(lv): sum(r["directBook"]["level"] == lv for r in rows) for lv in (1, 2, 3, 4, 5)},
                   "groupOnly": sum(r["directBook"]["action"] == "GROUP_ONLY" for r in rows)},
        "clusterOverlapAmongLevel1And2": {c: ts for c, ts in sorted(clusters.items()) if len(ts) > 1},
        "reviewQueue": q, "recheck": recheck, "diffVsPrevious": diff, "rows": rows,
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
    L += ["", "## 이전 판정 대비 변경", "", "| 종목 | 이전 | 현재 | 사유 |", "|---|---:|---:|---|"]
    L += [f"| {x['name']} ({x['ticker']}) | {x['previousLevel']} | {x['level']} | {x['reason']} |" for x in out["diffVsPrevious"]]
    return "\n".join(L) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    a = ap.parse_args(argv)
    mp = Path(a.manifest).resolve()
    out = run(mp)
    od = ROOT / json.loads(mp.read_text())["output"]
    od.mkdir(parents=True, exist_ok=True)
    (od / "decisions.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    (od / "DECISIONS-ko.md").write_text(report(out))
    print(json.dumps(out["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
