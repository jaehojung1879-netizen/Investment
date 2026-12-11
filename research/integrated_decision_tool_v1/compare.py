"""Peer and cross-industry comparison of analysed candidates on one common basis (research; no score, no weight).

Every analysed thesis carries its own horizon. For comparison each scenario is restated as an annual rate
(r_a = (1 + r_H)^(12/H) - 1) after re-pricing it at today's close, so a 12-month and a 24-month thesis sit in one
column without extending a cyclical 12-month path to a second year. That is arithmetic on the analyst's own
scenario, not a forecast; the native horizon and return are printed beside it. Costs and taxes are not in these
columns: allocate.py charges them in the ETF hurdle, the same for every name of a market.

    python3 -I research/integrated_decision_tool_v1/compare.py \
        --manifest research/integrated_decision_tool_v1/manifest-20261210-v5.json

Groups are economic peer sets fixed in PEERS (same profit driver), not industry ranks: #406 found no
within-industry selection edge, so a group's order here is only the order the economics are read in.
The ETF of the same market is in every group's comparison line.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COMMON_MONTHS = 12  # restated as an annual rate

PEERS = {
    "KR_BANKS": ("KR", ["105560.KS", "055550.KS", "086790.KS", "139130.KS", "316140.KS"],
                 "common-equity ROE vs cost of equity, CET1 surplus that can be returned, credit cost"),
    "MEMORY": ("ALL", ["000660.KS", "005930.KS", "MU", "SNDK"],
               "DRAM/HBM/NAND price x volume, capacity additions, duration of excess margin"),
    "AI_COMPONENTS_KR": ("KR", ["009150.KS", "042700.KS", "066570.KS"],
                         "AI server demand reaching component makers: MLCC, substrates, equipment"),
    "SHIPBUILDING_MARINE": ("KR", ["071970.KS", "443060.KS", "042660.KS", "267260.KS", "028670.KS"],
                            "backlog to revenue, margin and cash; ship cycle; power equipment as the other order book"),
    "KR_CONSUMER": ("KR", ["278470.KS", "003230.KS", "271560.KS", "017670.KS"],
                    "volume, price and brand; export growth; reinvestment and cash conversion"),
    "KR_AUTO_CONSTRUCTION": ("KR", ["000270.KS", "005380.KS", "000720.KS"],
                             "unit margins, tariffs, order intake; net cash and return policy"),
    "US_PLATFORMS": ("US", ["GOOGL", "MSFT", "AMZN", "META", "AAPL", "BKNG", "CHTR"],
                     "recurring revenue, AI capex against free cash flow, pricing power, disruption risk"),
    "US_HEALTH_INSURERS": ("US", ["CNC", "CVS", "UNH", "ELV"],
                           "medical cost ratio reset, membership mix, statutory capital"),
    "US_ENERGY_POWER": ("US", ["EOG", "VST", "APA", "PSX"],
                        "commodity price deck, data-center power demand vs supply additions"),
    "US_INDUSTRIAL_HW": ("US", ["SWK", "HPE", "HAS", "QCOM", "TTWO"],
                         "margin repair and cash normalisation; product cycles"),
}
ETF = {"KR": ["069500.KS"], "US": ["SPY", "QQQ", "SPMO"]}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def restate(r: float, months: float) -> float | None:
    if r is None or months in (None, 0) or r <= -1:
        return None
    return (1 + r) ** (COMMON_MONTHS / months) - 1


def summary(ticker: str, th: dict | None, row: dict | None, closes: dict) -> dict:
    px = (closes.get(ticker) or {})
    out = {"ticker": ticker, "name": (th or {}).get("name") or (row or {}).get("name") or ticker,
           "price": px.get("close"), "priceDate": px.get("date"), "analysed": bool(th and th.get("scenarioGrid")),
           "status": (th or {}).get("status"), "reviewDepth": (th or {}).get("reviewDepth"),
           "level": ((row or {}).get("directBook") or {}).get("level"),
           "action": ((row or {}).get("directBook") or {}).get("action")}
    if not out["analysed"]:
        return out
    grid = {g["name"]: g for g in th["scenarioGrid"]}
    ref = (th.get("referencePrice") or {}).get("value")
    scale = (ref / px["close"]) if ref and px.get("close") else 1.0  # re-price the analyst's scenario at today's close
    for k in ("bear", "base", "bull"):
        g = grid.get(k) or {}
        native = g.get("impliedTotalReturn")
        if native is not None and scale != 1.0:
            native = (1 + native) * scale - 1
        out[k] = {"native": None if native is None else round(native, 4), "months": g.get("horizonMonths"),
                  "annual": None if native is None else round(restate(native, g.get("horizonMonths")), 4)}
    ci = th.get("currentImplied") or {}
    out["priceImplies"] = {k: ci.get(k) for k in ("metric", "metricPeriod", "metricValue", "impliedMultiple")} or None
    out["cyclePosition"] = th.get("cyclePosition")
    out["evidence"] = th.get("evidenceSufficiency")
    out["openFactChecks"] = sum(1 for t in th.get("conditionTypes") or [] if t == "FACT_VERIFICATION")
    out["noRerating"] = th.get("valueWithoutRerating")
    out["referencePriceDate"] = (th.get("referencePrice") or {}).get("date")
    out["repriced"] = round(scale - 1, 4) if scale != 1.0 else 0.0
    return out


def run(manifest: Path) -> dict:
    m = json.loads(manifest.read_text())
    dec = _load("idt_decide_cmp", HERE / "decide.py")
    idx = dec.load_theses(m)
    rows = {r["ticker"]: r for r in json.loads((ROOT / m["output"] / "decisions.json").read_text())["rows"]}
    closes = json.loads((ROOT / m["inputs"]["prices"]).read_text())["closes"]
    groups = {}
    for g, (region, members, driver) in PEERS.items():
        regions = ("KR", "US") if region == "ALL" else (region,)
        etfs = [summary(t, idx.get(t), rows.get(t), closes) for r in regions for t in ETF[r]]
        groups[g] = {"driver": driver, "members": [summary(t, idx.get(t), rows.get(t), closes) for t in members],
                     "etf": etfs}
    return {"schema": "peer-comparison-v1", "asOf": m["asOf"], "unit": "ANNUAL_RATE",
            "evidenceClass": "ANALYST_SCENARIOS_RESTATED_NOT_EXPECTED_RETURNS", "groups": groups}


def report(out: dict) -> str:
    def pct(x):
        return "" if x is None else f"{x:+.0%}"
    L = [f"# 동종·대안 비교 ({out['asOf']}, 연환산 공통 단위)", "",
         "시나리오는 분석자 경로를 오늘 종가로 재가격한 뒤 연율로 환산한 값이다. 기대수익률이 아니다. "
         "비용·세금은 allocate.py의 ETF 기준선에서 시장별로 같게 차감한다.", ""]
    for g, x in out["groups"].items():
        L += [f"## {g}", "", f"이익 동인: {x['driver']}", "",
              "| 종목 | 판정 | 수준 | 약세 연 | 기준 연 | 강세 연 | 원 기간·기준 | 가격이 요구하는 것 | 사이클 | 원문 확인 미결 |",
              "|---|---|---:|---:|---:|---:|---:|---|---|---:|"]
        for s in x["members"] + x["etf"]:
            if not s["analysed"]:
                L.append(f"| {s['name']} ({s['ticker']}) | 미분석 | {s['level'] or ''} |  |  |  |  |  |  |  |")
                continue
            pi = s.get("priceImplies") or {}
            req = f"{pi.get('metric') or ''} {pi.get('metricValue') or ''} x{pi.get('impliedMultiple') or ''}".strip()
            L.append(f"| {s['name']} ({s['ticker']}) | {s['status']} | {s['level'] or ''} | {pct(s['bear']['annual'])} | "
                     f"{pct(s['base']['annual'])} | {pct(s['bull']['annual'])} | {s['base']['months']}M {pct(s['base']['native'])} | {req[:60]} | "
                     f"{s.get('cyclePosition') or ''} | {s.get('openFactChecks') or 0} |")
        L.append("")
    return "\n".join(L) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    a = ap.parse_args(argv)
    out = run(Path(a.manifest).resolve())
    od = ROOT / json.loads(Path(a.manifest).read_text())["output"]
    od.mkdir(parents=True, exist_ok=True)
    (od / "peer-comparison.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    (od / "PEER-COMPARISON-ko.md").write_text(report(out))
    print(od / "PEER-COMPARISON-ko.md")


if __name__ == "__main__":
    main()
