"""Outcome-free audit of the stored knowledge/no-knowledge current valuation pairs."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from .codex_investment_policy import annual_irr, case_flows
from .discovery import market_region
from .portfolio import ETFS, cost_rates

ROOT = Path(__file__).resolve().parent
RECORDS = ROOT / "analyses/2026-12-09"


def _base(a):
    rows = [s for s in a.get("scenarioGrid", []) if s["name"] == "base"]
    return rows[0] if len(rows) == 1 else None


def _value_fields(x):
    return {k: x.get(k) for k in ("metric", "metricPeriod", "metricValue", "multiple", "netCashPerShare",
                                  "horizonMonths", "impliedPrice", "cumulativeDistributionsPerShare")}


def net(ticker, entry, terminal, distributions, as_of, *, payment_months=None):
    region = market_region(ticker)
    kr = region == "KR"
    rates = cost_rates(region, as_of, ticker in ETFS)
    flows = case_flows({"terminal_equity": terminal, "cash_distributions": distributions},
                       entry, rates["buy"], rates["sell"], .154 if kr else .15, 0 if kr else .22)
    return annual_irr(flows, payment_months=payment_months)


def pair(left, right):
    a, b = left["analysis"], right["analysis"]
    x, y = _base(a), _base(b)
    ap, bp = a.get("priceRef", {}), b.get("priceRef", {})
    fields = {"statusWith": a.get("status"), "statusWithout": b.get("status"),
              "evidenceWith": a.get("evidenceSufficiency"), "evidenceWithout": b.get("evidenceSufficiency"),
              "priceWith": ap, "priceWithout": bp, "samePrice": bool(ap.get("close")) and ap == bp,
              "assumptionWith": _value_fields(x) if x else None, "assumptionWithout": _value_fields(y) if y else None,
              "decisionFactsWith": len([c for c in a.get("conditions", []) if c.get("type") == "FACT_TO_VERIFY"]),
              "decisionFactsWithout": len([c for c in b.get("conditions", []) if c.get("type") == "FACT_TO_VERIFY"])}
    if x and y:
        same_period = x.get("horizonMonths") == y.get("horizonMonths")
        same_metric = x.get("metric") == y.get("metric") and x.get("metricPeriod") == y.get("metricPeriod")
        fields.update(sameHorizon=same_period, sameMetricDefinition=same_metric)
        if same_period and same_metric and fields["samePrice"] and ap.get("close"):
            months = x.get("horizonMonths")
            if isinstance(months, int) and months > 0 and x.get("impliedPrice") is not None and y.get("impliedPrice") is not None:
                from .compare import payment_schedule

                def read_net(s):
                    payment_months, amounts = payment_schedule(s, months)
                    return net(a["ticker"], ap["close"], s["impliedPrice"], amounts, a["asOf"],
                               payment_months=payment_months)

                fields.update(matchedNetWith=read_net(x), matchedNetWithout=read_net(y))
    return fields


def paired_review():
    paths = {arm: {p.stem: p for p in (RECORDS / arm).glob("*.json")} for arm in ("v2", "v2-noknowledge")}
    if paths["v2"].keys() != paths["v2-noknowledge"].keys() or not paths["v2"]:
        raise ValueError("The recorded controls must preserve the same security family")
    rows = {}
    for t in sorted(paths["v2"]):
        labels = tuple(paths)
        raw = [paths[label][t].read_bytes() for label in labels]
        row = pair(*map(json.loads, raw))
        row["sha256"] = {k: sha256(data).hexdigest() for k, data in zip(labels, raw, strict=True)}
        rows[t] = row
    counts = Counter(total=len(rows))
    for row in rows.values():
        counts["matchedPrice"] += int(row["samePrice"])
        counts["statusChanged"] += int(row["statusWith"] != row["statusWithout"])
        counts["evidenceChanged"] += int(row["evidenceWith"] != row["evidenceWithout"])
        counts["sameHorizon"] += int(row.get("sameHorizon") is True)
        counts["sameExactMetricDefinition"] += int(row.get("sameMetricDefinition") is True)
        counts["matchedNetComputed"] += int("matchedNetWith" in row)
    return {"counts": counts, "pairs": rows, "evidenceClass": "CURRENT_CASES_SINGLE_SAMPLE_PER_ARM"}


def refresh_reasons(previous_facts_sha, facts_sha, *, due_falsifier, invalid_source, crossed_price_threshold):
    """A quote alone reprices cached facts; only a decision-changing trigger queues fresh analysis."""
    return [reason for flag, reason in (
        (previous_facts_sha != facts_sha, "PUBLIC_FACTS_CHANGED"),
        (due_falsifier, "FALSIFIER_OR_SCHEDULED_DISCLOSURE"),
        (invalid_source, "SOURCE_INVALIDATED"),
        (crossed_price_threshold, "DECISION_PRICE_CROSSED"),
    ) if flag]


def spy_bridge():
    c = json.loads((ROOT / "codex_cases_20261209.json").read_text())["assets"]
    a = json.loads((RECORDS / "v2/SPY.json").read_text())["analysis"]
    b = _base(a)
    latest = c["SPY"]
    price = latest["entryValue"]
    now_claude = a["currentImplied"]["metricValue"]
    now_ssga = price / latest["disclosedFundMetrics"]["forwardPER"]
    term_eps = b["metricValue"]
    y = b["horizonMonths"] // 12
    growth_claude = (term_eps / now_claude) ** (1/y) - 1
    growth_codex = latest["cases"]["base"]["growth"]
    m = latest["disclosedFundMetrics"]["forwardPER"]
    d = latest["cases"]["base"]["cash_distributions"][:y]
    assumptions = [
        ("Codex on same 24 months", now_ssga, growth_codex, m, d),
        ("replace starting EPS basis", now_claude, growth_codex, m, d),
        ("replace growth", now_claude, growth_claude, m, d),
        ("replace exit multiple", now_claude, growth_claude, b["multiple"], d),
        ("replace payouts", now_claude, growth_claude, b["multiple"], [b["cumulativeDistributionsPerShare"]/y]*y),
    ]
    result = []
    for label, eps, growth, pe, payouts in assumptions:
        terminal = eps * (1+growth)**y * pe
        result.append({"step": label, "openingEPS": eps, "annualEPSGrowth": growth, "terminalPE": pe,
                       "endPrice": terminal, "distributions": payouts,
                       "netAnnualIRR": net("SPY", price, terminal, payouts, a["asOf"])})
    return {"price": price, "months": y*12, "currency": "USD_CONSTANT_FX", "orderedBridge": result}


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    doc = paired_review()
    doc["spyBridge"] = spy_bridge()
    with args.out.open("x") as out:
        json.dump(doc, out, indent=2, ensure_ascii=False, allow_nan=False)
        out.write("\n")


if __name__ == "__main__":
    main()
