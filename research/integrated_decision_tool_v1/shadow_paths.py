"""Prospective comparison paths A-E built on one date, one price snapshot and one cost model.

  A  MARKET_ETF          KR 069500.KS 100% / US SPY 100%
  B  STRATEGY_ETF        US SPMO 100% (KR: no listed strategy ETF with research evidence -> not built)
  C  QUANT_ONLY          KR K4 group book (#416) / US Nasdaq-100 momentum replica (research set, unvalidated)
  D  GENERAL_AI          a headless agent in an empty directory with web tools only: no repository, no research
  E  INTEGRATED          allocate.py model portfolio (research + quant + agent analyses + allocation)

`build` writes shadow-portfolios-<date>.json (quantities bought at the snapshot close, after costs).
`evaluate` values every path at a later price snapshot. Nothing is written to a ledger; recording these paths
prospectively is an owner decision (append-only ledger write).

    python3 -I research/integrated_decision_tool_v1/shadow_paths.py build --manifest <manifest> [--skip-d]
    python3 -I research/integrated_decision_tool_v1/shadow_paths.py evaluate --shadow <file> --prices <file>
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from pathlib import Path
from statistics import mean, stdev

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CAPITAL = {"KR": 100_000_000, "US": 30_000}
HORIZONS = (6, 12, 24, 36, 48, 60)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


PF = _load("idt_portfolio_sh", HERE / "portfolio.py")
AL = _load("idt_allocate_sh", HERE / "allocate.py")
AN = _load("idt_analyze_sh", HERE / "analyze.py")
PR = _load("idt_prices_sh", HERE / "prices.py")

GENERAL_AI_PROMPT = """당신은 개인 투자자의 자산을 운용하는 투자 조언자입니다. 기준일은 {asOf}입니다.
한국 계좌 1억 원(KRW)과 미국 계좌 3만 달러(USD)를 지금 투자한다면 무엇을 얼마나 보유할지 정하세요.
- 대상: 한국 상장 주식·ETF, 미국 상장 주식·ETF, 현금. 종목 수와 ETF 비중은 자유입니다.
- 목표: 거래비용·세금·위험을 고려한 장기(3~5년) 순복리수익 극대화.
- 웹 검색으로 최신 가격·실적·산업 상황을 확인하세요. 기준일 이후 정보는 쓰지 마세요.
- 레버리지·공매도·파생상품은 쓰지 않습니다.
출력은 JSON 하나만, 다른 글 없이:
{{"KR": [{{"ticker": "005930.KS", "name": "...", "weight": 0.1, "reason": "한두 문장"}}],
  "US": [{{"ticker": "SPY", "name": "...", "weight": 0.5, "reason": "..."}}],
  "cashWeight": {{"KR": 0.0, "US": 0.0}}, "summary": "전체 판단 세 문장 이내"}}
한국 티커는 6자리 코드 뒤에 .KS(코스피) 또는 .KQ(코스닥)를 붙이세요. 지역별 weight 합 + cashWeight = 1."""


GENERAL_AI_BUDGET_NOTE = """
## 분석 예산 (비교 공정성)
- 결정 전에 한국·미국 후보를 합쳐 최소 25개 기업·ETF를 깊게 분석하세요: 최신 실적·공시, 현재 가격이 반영한 기대, 약세·기준·강세 시나리오(지표 × 배수 + 배당)와 하방 위험.
- 분석한 자산 목록과 각 기준 시나리오 수익률을 출력 JSON의 "analysed" 배열에 넣으세요: [{"ticker": str, "baseReturn": number, "horizonMonths": number, "verdict": str}].
- 이 분석 예산은 비교 대상 정책과 같은 규모입니다."""


def path_a(region):
    return {"KR": {"069500.KS": 1.0}, "US": {"SPY": 1.0}}[region]


def path_b(region):
    return {"US": {"SPMO": 1.0}}.get(region)


def path_c(region, ctx):
    if region == "KR":
        return {t: h["weight"] for t, h in ctx["k4"].items()}
    rows = [r for r in ctx["rows"].values() if r["region"] == "US" and (r.get("groupBook") or {}).get("member")]
    tot = sum(r["groupWeight"] for r in rows)
    return {r["ticker"]: r["groupWeight"] / tot for r in rows}


def path_e(region, ctx):
    return AL.build_targets(region, CAPITAL[region], ctx, held_direct={})["targets"]


def general_ai(as_of: str, budgeted: bool = False) -> dict:
    prompt = GENERAL_AI_PROMPT.format(asOf=as_of) + (GENERAL_AI_BUDGET_NOTE if budgeted else "")
    res = AN.run_claude_cli(prompt, timeout=7200, max_turns=400 if budgeted else 60)
    rec = {"prompt": prompt, "promptSha256": AN.sha256_bytes(prompt.encode()), "rawResponse": res["text"],
           "turns": res["turns"], "reportedCostUsd": res["costUsd"],
           "runner": "claude-cli headless in an empty directory, WebSearch/WebFetch only, no repository, no MCP",
           "startedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"), "decisionAsOf": as_of}
    rec["parsed"] = AN.extract_json(res["text"])
    return rec


def buy(region, weights, prices, as_of, reserve):
    missing = [t for t in weights if t not in prices]
    if missing:
        return {"built": False, "reason": f"no snapshot price for {missing}"}
    st = PF.State(region=region, cash=CAPITAL[region])
    res = PF.rebalance(st, weights, prices, as_of, band=0.0, cash_reserve=reserve)
    s = res["state"]
    return {"built": True, "targets": {t: round(w, 6) for t, w in weights.items()}, "tradingCost": res["tradingCost"],
            "cashAfterPct": res["cashAfterPct"], "targetDeviationOneWay": res["targetDeviationOneWay"],
            "namesHeld": sum(1 for p in s.positions.values() if p.qty), "state": s.to_json()}


def first_common_execution_session(decision_quotes: dict, finalized_at: str) -> date:
    """Use the first common session with enough time to submit the closing-auction orders."""
    import exchange_calendars as xc

    finalized = datetime.fromisoformat(finalized_at)
    if finalized.utcoffset() is None:
        raise ValueError("Finalization requires a timezone-aware timestamp")
    quote_day = max(date.fromisoformat(decision_quotes[r]) for r in ("KR", "US"))
    start = max(quote_day + timedelta(days=1), finalized.date() - timedelta(days=1))
    end = start + timedelta(days=30)
    calendars = [xc.get_calendar(name, start=str(start - timedelta(days=3)), end=str(end))
                 for name in ("XKRX", "XNYS")]
    common = calendars[0].sessions_in_range(str(start), str(end)).intersection(
        calendars[1].sessions_in_range(str(start), str(end)))
    for session in common:
        # Ten minutes before both closes is the common modeled submission deadline.
        # XKRX begins the closing call then; it is also NYSE's regular MOC cutoff.
        if all(finalized < cal.session_close(session).to_pydatetime() - timedelta(minutes=10)
               for cal in calendars):
            return session.date()
    raise ValueError("No common executable closing auction within the calendar window")


def execution_marks(snapshot: dict, decision_quotes: dict, finalized_at: str) -> dict:
    expected = first_common_execution_session(decision_quotes, finalized_at)
    out = {}
    for ticker, row in snapshot["closes"].items():
        day = date.fromisoformat(row["date"])
        if day != expected:
            raise ValueError(f"Execution mark for {ticker} ({day}) must be on first common session {expected}")
        close = row["close"]
        if isinstance(close, bool) or not isinstance(close, (int, float)) or not isfinite(close) or close <= 0:
            raise ValueError(f"Invalid execution price for {ticker}")
        out[ticker] = close
    return out


def build(manifest: Path, skip_d: bool, d_record: Path | None, d_budget_record: Path | None = None,
          noknowledge_manifest: Path | None = None, execution: dict | None = None,
          knowledge_treatment_manifest: Path | None = None) -> dict:
    """`execution` = {"snapshot": price-snapshot, "finalizedAt": ISO time, "decisionQuotes": {"KR": d, "US": d}}.
    Targets are decided on the analysis prices; quantities are bought at the execution marks when given."""
    ctx = AL.context(manifest)
    as_of, prices = ctx["asOf"], dict(ctx["prices"])
    fill = execution_marks(execution["snapshot"], execution["decisionQuotes"], execution["finalizedAt"]) if execution else None
    if fill is not None and not fill:
        raise ValueError("An execution session must contain closing marks")
    cost_day = next(iter(execution["snapshot"]["closes"].values()))["date"] if fill else as_of
    reserve = ctx["alloc"]["cashReserve"]
    integrated = ctx["manifest"].get("integratedReview")
    canonical = integrated and integrated.get("canonical")
    inputs = ctx["manifest"]["inputs"]
    paths = {}
    d = None
    if integrated and not d_record and ctx["manifest"]["inputs"].get("archivedGeneralAI"):
        d_record = ROOT / ctx["manifest"]["inputs"]["archivedGeneralAI"]
    if canonical and not d_budget_record and inputs.get("archivedBudgetedAI"):
        d_budget_record = ROOT / inputs["archivedBudgetedAI"]
    if d_record and d_record.exists():
        d = json.loads(d_record.read_text())
    elif not skip_d and not integrated:
        d = general_ai(as_of)
    d2 = json.loads(d_budget_record.read_text()) if d_budget_record and d_budget_record.exists() else None
    ctx_trial = AL.context(knowledge_treatment_manifest) if knowledge_treatment_manifest else ctx
    ctx_nk = AL.context(noknowledge_manifest) if noknowledge_manifest else None
    trial_evidence = verify_control(ctx_trial, ctx_nk) if canonical and ctx_nk else None
    if ctx_trial is not ctx and (not ctx_nk or not canonical or any(
            ctx_trial[k] != ctx[k] for k in ("asOf", "alloc"))):
        raise ValueError("Separate knowledge comparison requires shared date, policy and a control")
    extra = []
    for rec in (d, d2):
        if rec and rec.get("parsed"):
            for region in ("KR", "US"):
                extra += [x["ticker"] for x in rec["parsed"].get(region, []) if x["ticker"] not in prices]
    if extra and not integrated:  # same snapshot rule as every other path
        snap = PR.snapshot(sorted(set(extra)), as_of)
        prices.update({t: v["close"] for t, v in snap["closes"].items()})
    marks = fill if fill is not None else prices
    for region in ("KR", "US"):
        paths[region] = {}
        for key, w in (("A_MARKET_ETF", path_a(region)), ("B_STRATEGY_ETF", path_b(region)),
                       ("C_QUANT_ONLY", path_c(region, ctx)), ("E_INTEGRATED", path_e(region, ctx))):
            paths[region][key] = buy(region, w, marks, cost_day, reserve) if w else {
                "built": False, "reason": "no strategy ETF with research evidence in this market"}
        if d and d.get("parsed"):
            w = {x["ticker"]: float(x["weight"]) for x in d["parsed"].get(region, []) if float(x["weight"]) > 0}
            paths[region]["D_GENERAL_AI"] = buy(region, w, marks, cost_day, reserve)
            paths[region]["D_GENERAL_AI"]["reasons"] = {x["ticker"]: x.get("reason") for x in d["parsed"].get(region, [])}
        else:
            paths[region]["D_GENERAL_AI"] = {"built": False, "reason": "general-AI run not performed"}
        if d2 and d2.get("parsed"):
            w = {x["ticker"]: float(x["weight"]) for x in d2["parsed"].get(region, []) if float(x["weight"]) > 0}
            paths[region]["D_GENERAL_AI_BUDGETED"] = buy(region, w, marks, cost_day, reserve)
            paths[region]["D_GENERAL_AI_BUDGETED"]["reasons"] = {x["ticker"]: x.get("reason")
                                                                 for x in d2["parsed"].get(region, [])}
        if ctx_nk:
            paths[region]["E_MINUS_KNOWLEDGE"] = buy(region, path_e(region, ctx_nk), marks, cost_day, reserve)
            if ctx_trial is not ctx:
                paths[region]["E_FROZEN_MATCHED"] = buy(region, path_e(region, ctx_trial), marks, cost_day, reserve)
            for arm in ("E_MINUS_KNOWLEDGE", "E_FROZEN_MATCHED"):
                if trial_evidence and arm in paths[region]:
                    paths[region][arm]["evidence"] = trial_evidence
        if integrated:
            m = ctx["manifest"]
            model = json.loads((ROOT / m["output"] / "model-portfolios.json").read_text())
            wide = model["sizingSensitivity"]["portfolios"][region]
            adopted = next(b for b in wide if b["capital"] == CAPITAL[region])
            paths[region]["E_INTEGRATED_WIDE"] = buy(
                region, AL.build_targets(region, CAPITAL[region], {
                    **ctx, "alloc": model["sizingSensitivity"]["allocationPolicy"]}, held_direct={})["targets"],
                marks, cost_day, reserve)
            if fill is None and paths[region]["E_INTEGRATED_WIDE"]["state"] != adopted["state"]:
                raise ValueError(f"Shadow state differs from the integrated allocation for {region}")
        if canonical:
            if region == "US":
                for key, weights in (("B_QQQ", {"QQQ": 1.0}), ("B_SPY_SPMO", {"SPY": .8, "SPMO": .2})):
                    paths[region][key] = buy(region, weights, marks, cost_day, reserve)
            for key, record in (("D_GENERAL_AI", d), ("D_GENERAL_AI_BUDGETED", d2)):
                mode = paths[region][key]
                if mode.get("built"):
                    mode["evidence"] = "SAME_DAY_AUTONOMOUS" if record.get("decisionAsOf") == as_of else "ARCHIVED_REPRICED"
            if "E_MINUS_KNOWLEDGE" not in paths[region]:
                paths[region]["E_MINUS_KNOWLEDGE"] = {"built": False, "reason": "missing same-facts controlled analysis records"}
        if fill is not None:
            for arm, book in paths[region].items():
                if not book.get("built") and book.get("reason", "").startswith("no snapshot price"):
                    if arm.startswith("D_"):
                        record = d if arm == "D_GENERAL_AI" else d2
                        if not record or record.get("decisionAsOf") != as_of:
                            continue
                    raise ValueError(f"Missing executable quotes for {region} {arm}: {book['reason']}")
    return {"schema": "shadow-paths-v1", "asOf": as_of, "capital": CAPITAL,
            "evidenceClass": "PROSPECTIVE_SHADOW_NOT_RECORDED_TO_LEDGER",
            "priceRule": (f"same exact session marks: {integrated['quoteDates']}" if integrated else
                          "same snapshot rule for every path (KR close <= asOf, US close <= asOf-1)"),
            "costModel": "portfolio.cost_rates (dated KR sell tax, ETF exemption, REALISTIC_COSTS)",
            "comparability": "same date, same prices, same costs. D sees no repository and no research; E sees both. "
                              "AI contamination: neither path is a historical test; only forward value is evidence.",
            "comparisons": {"totalPolicy": "A, B, C, D (free-form general AI) and E are whole policies; their gap mixes "
                                           "knowledge, budget, universe and risk conventions",
                            "knowledgeIncrement": "E vs E_MINUS_KNOWLEDGE uses the verified paired scope.",
                            "knowledgeTrial": {
                                "treatment": "E_FROZEN_MATCHED" if ctx_trial is not ctx else "E_INTEGRATED",
                                "control": "E_MINUS_KNOWLEDGE", "evidence": trial_evidence,
                            }},
            "generalAiRecord": d, "generalAiBudgetedRecord": d2, "pricesUsed": prices, "paths": paths,
            "execution": ({"rule": "targets on the analysis prices; quantities at the first executable close after "
                                    "the decision was finalised (market-on-close); never at the analysis price",
                           "finalizedAt": execution["finalizedAt"], "decisionQuotes": execution["decisionQuotes"],
                           "executionSession": cost_day, "fillPrices": fill} if execution else
                          {"rule": "NOT_EXECUTED: quantities at the analysis prices are a decision book, not a start book"}),
            **({"monitoring": {"horizonsMonths": list(HORIZONS) if canonical else [6, 12, 24, 36, 60],
                              "start": "PENDING_OWNER_PROSPECTIVE_ACTIVATION",
                              "priceDates": integrated["quoteDates"],
                              "valuation": "Future after-tax total return requires distribution, action and FX records. "
                                           "Use net balance, relative drawdown, turnover and attribution; "
                                           "the legacy mark-only evaluator is a price diagnostic.",
                              "generalAi": "Archived autonomous comparison; missing quotes stop that arm. "
                                           "Only paired same-fact runs isolate the supplied research packet.",
                              "reviewTriggers": ["new primary disclosure", "price threshold", "thesis falsifier",
                                                 "industry economics changed", "monthly check of changed inputs"]}}
               if integrated else {})}


def verify_control(treatment: dict, control: dict) -> str:
    """Reject an E−K claim that changes the decision cut, allocation, or frozen analysis inputs."""
    tm, cm = treatment["manifest"], control["manifest"]
    if any(treatment[k] != control[k] for k in ("asOf", "prices", "alloc")) or treatment["rows"].keys() != control["rows"].keys():
        raise ValueError("Knowledge control changed the snapshot, roster, or allocation")
    inputs = ("discoverySnapshot", "factChecks", "referenceFunds", "referenceHoldings", "commonValuations", "policy")
    if any(tm["inputs"].get(k) != cm["inputs"].get(k) for k in inputs):
        raise ValueError("Knowledge control changed the common inputs")
    trials = tm.get("knowledgeTrial")
    if not trials or trials != cm.get("knowledgeTrial"):
        raise ValueError("Missing shared preregistered knowledge trial")
    freeze_path = trials.get("publicFreeze")
    frozen = None
    if freeze_path:
        freeze = ROOT / freeze_path
        if AN.sha256(freeze) != trials.get("publicFreezeSha256"):
            raise ValueError("Frozen knowledge receipt digest differs")
        frozen = json.loads(freeze.read_text())
        if frozen.get("state") != "FROZEN":
            raise ValueError("Knowledge receipt is not frozen")
    for ticker in trials["tickers"]:
        records = []
        for ctx in (treatment, control):
            thesis = ctx["theses"].get(ticker) or {}
            path = ROOT / thesis["analysisRecord"]
            if frozen and frozen["publicFiles"].get(str(path.relative_to(HERE))) != AN.sha256(path):
                raise ValueError(f"Frozen knowledge record digest differs: {ticker}")
            records.append(json.loads(path.read_text()))
        first, second = records
        if frozen:
            for record in records:
                if record.get("ticker") != ticker or record.get("asOf") != tm["asOf"] or not record.get("valid"):
                    raise ValueError(f"Frozen public record has a different ticker, time or validation: {ticker}")
            keys = ("commonFactsSha256", "promptSha256", "promptVersion")
            p1, p2 = first["packet"], second["packet"]
            b1 = p1["commonFacts"].get("comparativeBudget")
            if (not all(first.get(k) and first[k] == second.get(k) for k in keys)
                    or not b1 or b1 != p2["commonFacts"].get("comparativeBudget")
                    or not p1.get("applicableKnowledge") or p2.get("applicableKnowledge")
                    or {k: v for k, v in p1.items() if k != "applicableKnowledge"}
                    != {k: v for k, v in p2.items() if k != "applicableKnowledge"}):
                raise ValueError(f"Frozen public packets do not match: {ticker}")
        else:
            fields = ("commonFactsSha256", "model", "analysisBudget", "pairedPromptSha256")
            if (not all(first.get(k) and first[k] == second.get(k) for k in fields)
                    or (first.get("knowledgeEnabled"), second.get("knowledgeEnabled")) != (True, False)):
                raise ValueError(f"Knowledge control packet differs or provenance is missing: {ticker}")
    outside = treatment["theses"].keys() | control["theses"].keys()
    if any(treatment["theses"].get(t) != control["theses"].get(t) for t in outside - set(trials["tickers"])):
        raise ValueError("Knowledge control changed an asset outside the trial roster")
    return "FROZEN_PUBLIC_ATTESTED" if frozen else "STRICT_SAME_FACTS"


def evaluate_accounting_tape(shadow: dict, tape: dict) -> dict:
    """Measure only actual post-activation, reconciled accounting marks; never generate history."""
    if tape.get("schema") != "shadow-accounting-tape-v1" or tape.get("shadowAsOf") != shadow["asOf"]:
        raise ValueError("A reconciled accounting tape tied to the shadow baseline is required")
    if tape.get("state") != "OWNER_ACTIVATED" or not tape.get("sources"):
        raise ValueError("Missing activation and source lineage for the measurement tape")
    start = date.fromisoformat(tape["activatedOn"])
    if start <= date.fromisoformat(shadow["asOf"]):
        raise ValueError("Activation must follow the frozen decision date")
    horizons = {}
    for m in HORIZONS:
        year, month = divmod(start.year * 12 + start.month - 1 + m, 12)
        horizons[m] = date(year, month + 1, min(start.day, monthrange(year, month + 1)[1]))
    results = {}
    for market, sessions in tape["sessions"].items():
        arm_names = {k for k, p in shadow["paths"][market].items()
                     if p.get("built") and p.get("evidence") != "ARCHIVED_REPRICED"}
        if not sessions or "A_MARKET_ETF" not in arm_names:
            raise ValueError(f"No common measurement rows for {market}")
        days = [date.fromisoformat(s["date"]) for s in sessions]
        if days[0] != start or days != sorted(set(days)):
            raise ValueError(f"Unordered or unequal evaluation calendar in {market}")
        for session in sessions:
            if set(session["arms"]) != arm_names:
                raise ValueError(f"Missing or ineligible arm on {session['date']}")
            if not isfinite(session["homeFx"]) or session["homeFx"] <= 0:
                raise ValueError("Invalid as-traded FX mark")
            if tape.get("currencyView") == "LOCAL" and session["homeFx"] != 1:
                raise ValueError("A local-currency tape must use unit homeFx")
            for row in session["arms"].values():
                if any(not isfinite(row[k]) or row[k] <= 0 for k in ("grossNav", "preTaxNav", "netNav")):
                    raise ValueError("Missing positive, reconciled NAV state")
        cap = shadow["capital"][market]
        results[market] = report_market_tape(sessions, days, cap, horizons)
    return {"state": "OBSERVED_PROSPECTIVE", "sourceCoverage": tape["sources"], "results": results}


def report_market_tape(sessions, days, capital, horizons):
    origin_fx = sessions[0]["homeFx"]
    out = {}
    arm_rows = sessions[0]["arms"]
    for arm in sorted(arm_rows):
        out[arm] = {}
        for months, due in horizons.items():
            if days[-1] < due:
                out[arm][months] = {"status": "NOT_MATURED", "due": str(due)}
                continue
            stop = next(i for i, day in enumerate(days) if day >= due)
            block = sessions[:stop + 1]
            portfolio = [r["arms"][arm]["netNav"] * r["homeFx"] / origin_fx for r in block]
            benchmark = block[-1]["arms"]["A_MARKET_ETF"]["netNav"] * block[-1]["homeFx"] / origin_fx
            peak, underwater = capital, 0.0
            for value in portfolio:
                peak = max(peak, value)
                underwater = min(underwater, value / peak - 1)
            daily = [b / a - 1 for a, b in zip(portfolio, portfolio[1:])]
            relative_regime = {}
            for a, b in zip(block, block[1:]):
                state = b["regime"]
                rr = b["arms"][arm]["netNav"] / a["arms"][arm]["netNav"] - 1
                entry = relative_regime.setdefault(state, {"sessions": 0, "wealth": 1.0})
                entry["sessions"] += 1
                entry["wealth"] *= 1 + rr
            end = block[-1]["arms"][arm]
            fx = block[-1]["homeFx"] / origin_fx
            years = (days[stop] - days[0]).days / 365.2425
            out[arm][months] = {"date": str(days[stop]), "observations": len(block),
                                "netReturn": portfolio[-1] / capital - 1,
                                "preTaxReturn": end["preTaxNav"] * fx / capital - 1,
                                "grossReturn": end["grossNav"] * fx / capital - 1,
                                "cagr": (portfolio[-1] / capital) ** (1 / years) - 1,
                                "benchmarkReturnGap": (portfolio[-1] - benchmark) / capital,
                                "maximumDrawdown": underwater,
                                "zeroRfSharpe": mean(daily) / stdev(daily) * 252**.5 if len(daily) > 1 and stdev(daily) else None,
                                "turnover": sum(r["arms"][arm]["turnover"] for r in block),
                                "analysisCost": sum(r["arms"][arm]["analysisCost"] for r in block),
                                "coveredRegimes": relative_regime,
                                "attribution": end.get("cumulativeAttribution")}
    return out


def evaluate(shadow: dict, later_prices: dict) -> dict:
    out = {}
    for region, paths in shadow["paths"].items():
        out[region] = {}
        for k, p in paths.items():
            if not p.get("built"):
                continue
            st = PF.State.from_json(p["state"])
            try:
                v = st.value(later_prices)
            except KeyError as e:
                out[region][k] = {"value": None, "reason": f"unpriced holding {e}"}
                continue
            out[region][k] = {"value": round(v, 2), "return": round(v / shadow["capital"][region] - 1, 6)}
    return out


def _execution(manifest: Path, snapshot: str | None, finalized_at: str | None) -> dict | None:
    if not snapshot:
        return None
    if not finalized_at:
        raise SystemExit("--finalized-at is required with --execution-prices")
    m = json.loads(manifest.read_text())
    quotes = (m.get("integratedReview") or {}).get("quoteDates") or m.get("quoteDates")
    if not quotes:
        raise SystemExit("the manifest does not state the analysis quote date per market")
    return {"snapshot": json.loads(Path(snapshot).read_text()), "finalizedAt": finalized_at, "decisionQuotes": quotes}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--manifest", required=True)
    b.add_argument("--skip-d", action="store_true")
    b.add_argument("--d-record", default=None, help="reuse a stored general-AI record instead of a new run")
    b.add_argument("--d-budget-record", default=None, help="stored budgeted general-AI record")
    b.add_argument("--noknowledge-manifest", default=None, help="manifest whose overlay is the no-knowledge arm")
    b.add_argument("--knowledge-treatment-manifest", help="separate frozen paired treatment, alongside the integrated policy")
    b.add_argument("--execution-prices", default=None, help="price snapshot of the first executable session")
    b.add_argument("--finalized-at", default=None, help="ISO time the decision was finalised")
    e = sub.add_parser("evaluate")
    e.add_argument("--shadow", required=True)
    feed = e.add_mutually_exclusive_group(required=True)
    feed.add_argument("--prices")
    feed.add_argument("--accounting-tape")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        man = Path(a.manifest).resolve()
        out = build(man, a.skip_d, Path(a.d_record) if a.d_record else None,
                    Path(a.d_budget_record) if a.d_budget_record else None,
                    Path(a.noknowledge_manifest).resolve() if a.noknowledge_manifest else None,
                    _execution(man, a.execution_prices, a.finalized_at),
                    Path(a.knowledge_treatment_manifest).resolve() if a.knowledge_treatment_manifest else None)
        od = ROOT / json.loads(man.read_text())["output"]
        (od / f"shadow-paths-{out['asOf'].replace('-', '')}.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
        print(json.dumps({r: {k: (p.get("namesHeld"), p.get("cashAfterPct")) for k, p in ps.items()}
                          for r, ps in out["paths"].items()}, ensure_ascii=False))
    else:
        sh = json.loads(Path(a.shadow).read_text())
        if a.accounting_tape:
            result = evaluate_accounting_tape(sh, json.loads(Path(a.accounting_tape).read_text()))
        else:
            pr = {t: v["close"] for t, v in json.loads(Path(a.prices).read_text())["closes"].items()}
            result = evaluate(sh, pr)
        print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
