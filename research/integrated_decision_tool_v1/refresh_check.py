"""Between-run refresh check: what changed since the theses were written, and which names actually need work.

Code only, no model calls. Run it before any analysis so that a full deep review is spent only where a
decision input changed (instructions s.8: no repeated full analysis of the same company; arithmetic in code).

  1. inputs    every path the manifest names must exist; a missing one stops the run (exit 2) and is listed,
               because a decision that cannot be rebuilt from its inputs cannot be checked
  2. reprice   each thesis's scenarios at today's close (allocate.repriced) against the core ETF repriced at
               the same close; reports the ETF gate at the analysis-date price and at today's price
  3. triggers  falsifiers crossed or due (checkAt reached, no observation since), open fact checks, and a
               change of the thesis's own facts against the previous refresh (codex_paired_review.refresh_reasons)

Each name gets one action:
  REANALYSE           facts changed, a falsifier crossed or fell due: the only case that queues fresh analysis
  REVIEW_DECISION     only the price moved the ETF gate: a code repricing changes the decision, no analysis
  FACT_CHECK_PENDING  the thesis waits on fact verification (a filing check, not a new analysis)
  NO_CHANGE           nothing that changes the decision

    python3 -I research/integrated_decision_tool_v1/refresh_check.py \
        --manifest research/integrated_decision_tool_v1/manifest-refresh-20261214.json \
        [--prices <snapshot.json>] [--previous <earlier refresh output>] [--out <refresh.json>]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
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
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ALLOC = _load("idt_alloc_refresh", HERE / "allocate.py")
DECIDE = ALLOC.DECIDE
sys.path.insert(0, str(ROOT))  # codex_paired_review uses package-relative imports (namespace package)
REVIEW = importlib.import_module("research.integrated_decision_tool_v1.codex_paired_review")

CORE_ETFS = {"069500.KS", "SPY", "QQQ", "SPMO"}


# ------------------------------------------------------------------------------------------ 1. inputs
PATHLIKE = re.compile(r"^(?:\.\./|research/)[^\s]+\.(?:json|csv|md|parquet)$")


def manifest_paths(m: dict, where: str = "") -> list[tuple[str, str]]:
    """Every file path the manifest names, at any depth (inputs, overlays, reviews, previous portfolio).
    The run's own output folder is not an input."""
    if isinstance(m, dict):
        return [x for k, v in m.items() if k != "output" for x in manifest_paths(v, f"{where}.{k}" if where else k)]
    if isinstance(m, list):
        return [x for i, v in enumerate(m) for x in manifest_paths(v, f"{where}[{i}]")]
    return [(where, m)] if isinstance(m, str) and PATHLIKE.match(m) else []


def missing_inputs(m: dict) -> list[dict]:
    """Paths are repository-relative; '../outputs/...' paths point outside the repository and are usually the
    reason a manifest cannot be replayed."""
    return [{"field": f, "path": p} for f, p in manifest_paths(m) if not DECIDE.resolve(p).exists()]


# ------------------------------------------------------------------------------------------ 3. triggers
DATE = re.compile(r"(\d{4})-(\d{2})(?:-(\d{2}))?")
KO_MONTH = re.compile(r"(\d{4})년\s*(\d{1,2})월\s*(초|중|말)?")
YEAR_QUARTER = re.compile(r"(\d{4})\s*([1-4])\s*분기|([1-4])Q(\d{2})\b|FY(\d{4})\s*([1-4])\s*분기")
QUARTERLY = re.compile(r"분기|quarter|10-Q|10-K", re.I)
MONTHLY = re.compile(r"매월|monthly", re.I)
RECUR = re.compile(r"매\s*분기|분기마다|분기별|every|each", re.I)
EVENT = re.compile(r"event|상시|결정 시|발생 시", re.I)
# Quarterly results are due 45 days after quarter end (Korean quarterly report deadline; US 10-Q is 40-45
# days): a check tied to "each quarter's results" is due on these days. Earlier releases only make it early.
RESULTS_DAYS = ((2, 14), (5, 15), (8, 14), (11, 14))


def _quarter_results(year: int, q: int) -> str:
    y = year + 1 if q == 4 else year
    m, d = RESULTS_DAYS[q % 4]
    return f"{y}-{m:02d}-{d:02d}"


def _month_end(year: int, month: int) -> int:
    return ((dt.date(year + month // 12, month % 12 + 1, 1)) - dt.timedelta(days=1)).day


def check_schedule(text) -> dict:
    """A free-text checkAt as a machine schedule.
    DATE: one dated check (an ISO date, "2027년 1월 말", "4Q26", "2027 1분기"); QUARTERLY / MONTHLY: recurring
    (results days / the 1st); EVENT: no calendar, waits for the event; UNSCHEDULED: nothing readable."""
    t = str(text or "")
    dated = "QUARTERLY_FROM" if RECUR.search(t) else "DATE"  # "매 분기 (다음은 2027년 2월 초)": recurring from it
    mt = DATE.search(t)
    if mt:
        return {"rule": dated, "on": f"{mt.group(1)}-{mt.group(2)}-{mt.group(3) or '01'}"}
    mt = KO_MONTH.search(t)
    if mt:
        y, mo = int(mt.group(1)), int(mt.group(2))
        day = {"초": 1, "중": 15, "말": _month_end(y, mo)}.get(mt.group(3) or "초")
        return {"rule": dated, "on": f"{y}-{mo:02d}-{day:02d}"}
    mt = YEAR_QUARTER.search(t)
    if mt:
        if mt.group(1):
            y, q = int(mt.group(1)), int(mt.group(2))
        elif mt.group(3):
            y, q = 2000 + int(mt.group(4)), int(mt.group(3))
        else:
            y, q = int(mt.group(5)), int(mt.group(6))
        return {"rule": dated, "on": _quarter_results(y, q)}
    if EVENT.search(t) and not QUARTERLY.search(t):
        return {"rule": "EVENT", "on": None}
    if QUARTERLY.search(t):
        return {"rule": "QUARTERLY", "on": None}
    if MONTHLY.search(t):
        return {"rule": "MONTHLY", "on": None}
    if EVENT.search(t):
        return {"rule": "EVENT", "on": None}
    return {"rule": "UNSCHEDULED", "on": None}


def check_date(text) -> str | None:
    """The single dated check in a checkAt, if it names one (kept for callers of the first version)."""
    sch = check_schedule(text)
    return sch["on"] if sch["rule"] == "DATE" else None


def _recurring(rule: str, start: str | None, as_of: str) -> tuple[str | None, str]:
    """(latest occurrence <= as_of, next occurrence > as_of) of a recurring check, not before start."""
    d = dt.date.fromisoformat(as_of)
    if rule == "MONTHLY":
        last = d.replace(day=1)
        nxt = (last + dt.timedelta(days=32)).replace(day=1)
    else:
        days = sorted(_quarter_results(y, q) for y in (d.year - 1, d.year) for q in (1, 2, 3, 4))
        last = max(x for x in days if x <= as_of)
        nxt = min(_quarter_results(y, q) for y in (d.year, d.year + 1) for q in (1, 2, 3, 4)
                  if _quarter_results(y, q) > as_of)
        last, nxt = dt.date.fromisoformat(last), dt.date.fromisoformat(nxt)
    last_s = last.isoformat()
    if start and last_s < start:
        return None, max(nxt.isoformat(), start)
    return last_s, nxt.isoformat()


def falsifier_schedule(f: dict, as_of: str) -> dict:
    """When this falsifier was last due and is next due, and whether it is due now (no observation since)."""
    sch = check_schedule(f.get("checkAt"))
    seen = f.get("observedDisclosedOn") or ""
    baseline = max(seen, f.get("ruleEffectiveFrom") or "")
    rule, last, nxt = sch["rule"], None, None
    if rule == "DATE":
        last, nxt = (sch["on"], None) if sch["on"] <= as_of else (None, sch["on"])
    elif rule == "QUARTERLY_FROM":
        last, nxt = _recurring("QUARTERLY", sch["on"], as_of)
    elif rule in ("QUARTERLY", "MONTHLY"):
        last, nxt = _recurring(rule, None, as_of)
    due = bool(last) and seen < last and (rule == "DATE" or baseline < last)
    return {"id": f["id"], "checkAt": f.get("checkAt"), "rule": rule, "lastDue": last, "nextDue": nxt, "due": due}


def falsifier_status(th: dict, as_of: str) -> dict:
    crossed, due, unscheduled, unobserved, events, upcoming = [], [], 0, 0, 0, []
    for f in th.get("falsifiers") or []:
        try:
            st = DECIDE.falsifier_state(f, as_of)
        except ValueError:
            st = {"state": "DATA_ERROR"}
        if st.get("state") == "TRIGGERED":
            crossed.append(f["id"])
        if f.get("observed") is None:
            unobserved += 1
        sch = falsifier_schedule(f, as_of)
        if sch["rule"] == "UNSCHEDULED":
            unscheduled += 1
        elif sch["rule"] == "EVENT":
            events += 1
        if sch["due"]:
            due.append({"id": f["id"], "checkAt": f.get("checkAt"), "lastDue": sch["lastDue"]})
        if sch["nextDue"]:
            upcoming.append({"id": f["id"], "nextDue": sch["nextDue"]})
    return {"crossed": crossed, "due": due, "unscheduled": unscheduled, "eventDriven": events,
            "unobserved": unobserved, "total": len(th.get("falsifiers") or []),
            "nextDue": min((u["nextDue"] for u in upcoming), default=None)}


def open_fact_checks(th: dict) -> int:
    rec = th.get("factReconciliation")
    if rec:
        return sum(1 for c in rec.get("conditions") or []
                   if c.get("kind") == "FACT_VERIFICATION" and c.get("state") == "OPEN")
    return sum(1 for k in th.get("conditionTypes") or [] if k == "FACT_VERIFICATION")


def facts_digest(th: dict) -> str:
    """The thesis's own decision inputs (targets, falsifier observations, conditions, status); a quote is excluded."""
    keep = {"status": th.get("status"),
            "targets": [(s.get("name"), s.get("impliedPrice"), s.get("cumulativeDistributionsPerShare"))
                        for s in th.get("scenarioGrid") or []],
            "falsifiers": [(f.get("id"), f.get("observed"), f.get("observedDisclosedOn"), f.get("threshold"))
                           for f in th.get("falsifiers") or []],
            "conditions": th.get("conditions"), "conditionTypes": th.get("conditionTypes"),
            "reconciliation": [(c.get("text"), c.get("state")) for c in
                               (th.get("factReconciliation") or {}).get("conditions") or []]}
    return hashlib.sha256(json.dumps(keep, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


# ------------------------------------------------------------------------------------------ run
def region_of(ticker: str) -> str:
    return "KR" if ticker.endswith((".KS", ".KQ")) else "US"


def refresh(m: dict, closes: dict, price_dates: dict, previous: dict | None = None,
            move_threshold: float = 0.05, price_meta: dict | None = None) -> dict:
    as_of = m["asOf"]
    alloc = json.loads(DECIDE.resolve(m["inputs"]["policy"]).read_text())["allocation"]
    theses = DECIDE.load_theses(m)
    prev_rows = {r["ticker"]: r for r in (previous or {}).get("rows", [])}
    rows = []
    for t, th in sorted(theses.items()):
        if not th.get("scenarioGrid") or t in CORE_ETFS:
            continue
        region = region_of(t)
        then = ALLOC.etf_comparison(th, region, as_of, alloc, theses)
        now = ALLOC.etf_comparison(th, region, as_of, alloc, theses, closes)
        ref_close = (th.get("priceRef") or {}).get("close")
        close = closes.get(t)
        move = round(close / ref_close - 1, 4) if close and ref_close else None
        fal = falsifier_status(th, as_of)
        fv = open_fact_checks(th)
        digest = facts_digest(th)
        prev = prev_rows.get(t)
        flipped = now.get("priceBasis") == "CURRENT_CLOSE" and then["passes"] != now["passes"]
        reasons = REVIEW.refresh_reasons(prev["factsSha"] if prev else digest, digest,
                                         due_falsifier=bool(fal["due"] or fal["crossed"]), invalid_source=False,
                                         crossed_price_threshold=flipped)
        if {"PUBLIC_FACTS_CHANGED", "FALSIFIER_OR_SCHEDULED_DISCLOSURE", "SOURCE_INVALIDATED"} & set(reasons):
            action = "REANALYSE"
        elif flipped:
            action = "REVIEW_DECISION"
        elif fv:
            action = "FACT_CHECK_PENDING"
        else:
            action = "NO_CHANGE"
        rows.append({
            "ticker": t, "name": th.get("name"), "region": region, "status": th.get("status"),
            "analysedOn": th.get("analysedOn"), "action": action, "reasons": reasons,
            "priceRef": ref_close, "close": close, "closeDate": price_dates.get(t), "priceMove": move,
            "closeOfficial": (price_meta or {}).get(t, {}).get("official", region == "US" or None),
            "closeSource": (price_meta or {}).get(t, {}).get("source"),
            "bigMove": move is not None and abs(move) >= move_threshold,
            "gateAtAnalysisPrice": {k: then.get(k) for k in ("passes", "baseAnnualised", "hurdle", "excessOverHurdle")},
            "gateAtCurrentPrice": {k: now.get(k) for k in ("passes", "priceBasis", "baseAnnualised", "bearAnnualised",
                                                          "hurdle", "excessOverHurdle", "horizonMonths")},
            "falsifiers": fal, "openFactChecks": fv, "factsSha": digest})
    order = {"REANALYSE": 0, "REVIEW_DECISION": 1, "FACT_CHECK_PENDING": 2, "NO_CHANGE": 3}
    rows.sort(key=lambda r: (order[r["action"]], -((r["gateAtCurrentPrice"].get("excessOverHurdle")) or -9)))
    counts = {a: sum(r["action"] == a for r in rows) for a in order}
    etf = {r: {"ticker": alloc["core"][r],
               "analysisDate": ALLOC.etf_reference(r, alloc, theses),
               "currentClose": ALLOC.etf_reference(r, alloc, theses, closes)} for r in ("KR", "US")}
    soon = (dt.date.fromisoformat(as_of) + dt.timedelta(days=60)).isoformat()
    upcoming = sorted((r["falsifiers"]["nextDue"], r["ticker"]) for r in rows
                      if r["falsifiers"]["nextDue"] and r["falsifiers"]["nextDue"] <= soon)
    return {"schema": "refresh-check-v2", "asOf": as_of, "baseline": previous is None, "counts": counts,
            "etfReference": etf,
            "krClosesNotOfficial": sorted(r["ticker"] for r in rows if r["region"] == "KR" and not r["closeOfficial"]),
            "falsifierChecksNext60Days": [{"ticker": t, "nextDue": d} for d, t in upcoming], "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--prices", type=Path, help="price snapshot (default: the manifest's prices input)")
    ap.add_argument("--previous", type=Path, help="an earlier refresh output; without it this run is the baseline")
    ap.add_argument("--move", type=float, default=0.05, help="price move flagged as big (default 5%%)")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    m = json.loads(a.manifest.read_text())
    missing = missing_inputs(m)
    if missing:
        print(f"STOP: {len(missing)} manifest input(s) missing; this decision cannot be rebuilt from the repository")
        for x in missing:
            print(f"  {x['field']}: {x['path']}")
        return 2
    snap = json.loads((a.prices or DECIDE.resolve(m["inputs"]["prices"])).read_text())["closes"]
    closes = {t: v["close"] for t, v in snap.items() if v.get("close")}
    dates = {t: v.get("date") for t, v in snap.items()}
    meta = {t: {"official": v.get("official"), "source": v.get("source")} for t, v in snap.items()}
    prev = json.loads(a.previous.read_text()) if a.previous else None
    out = refresh(m, closes, dates, prev, a.move, meta)
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if a.out:
        a.out.write_text(text + "\n")
    c = out["counts"]
    print(f"asOf {out['asOf']}  baseline={out['baseline']}  " + "  ".join(f"{k} {v}" for k, v in c.items()))
    if out["krClosesNotOfficial"]:
        print(f"  WARNING {len(out['krClosesNotOfficial'])} KR closes are not KRX official closes "
              "(set KRX_API_KEY and rebuild the price snapshot with prices.py)")
    print(f"  falsifier checks due within 60 days: {len(out['falsifierChecksNext60Days'])}")
    for r in out["rows"]:
        if r["action"] in ("REANALYSE", "REVIEW_DECISION"):
            g0, g1 = r["gateAtAnalysisPrice"], r["gateAtCurrentPrice"]
            print(f"  {r['action']:<16} {r['ticker']:<10} move {r['priceMove']}  gate {g0['passes']}->{g1['passes']}  "
                  f"excess {g1['excessOverHurdle']}  {','.join(r['reasons'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
