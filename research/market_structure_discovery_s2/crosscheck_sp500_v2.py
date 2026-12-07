"""S&P 500 ledger audit v2: survivorship bias of the v1 check and the causes of missing events.

v1 (crosscheck_sp500.py) compared parsed additions with Wikipedia's CURRENT members only, so an
addition that later left the index could never be counted as missed: the denominator is
survivor-conditioned. v2 uses the repository's pinned membership intervals
(data/universe-history.json, current AND departed members, joins from 2012-12-27) and:
  * recall for current vs departed joiners separately (the survivorship gap, measured),
  * a lag-tolerant match: the pinned file records a join on its own snapshot date, up to months
    after the effective date, so a parsed add 0-200 days before the pinned join counts,
  * a parsed add of the same ticker at any distance is MATCHED_PINNED_LAG_OVER_200D,
  * cause of each miss: ticker present in the collected release texts (PARSE_MISS) or absent from
    every collected listing/body (LISTING_MISS), or a pinned row that is a rename/label artifact,
  * precision: parsed adds that never appear as members in the pinned file.
No price or return is read. Output: results/sp500-coverage-crosscheck-v2.json
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))


def main() -> None:
    uh = json.load(open(os.path.join(REPO, "data", "universe-history.json"), encoding="utf-8"))
    led = json.load(open(os.path.join(HERE, "results", "institutional-event-ledger.json"), encoding="utf-8"))
    rows = led["sp500"]["rows"]
    first_eff = min(r["effectiveDate"] for r in rows)
    adds = collections.defaultdict(list)
    for r in rows:
        if r["action"] == "ADD":
            adds[r["ticker"]].append(r["effectiveDate"])
    texts = []
    for name in ("spdji_releases.jsonl", "spdji_bodies.jsonl"):
        for line in open(os.path.join(HERE, "data", name), encoding="utf-8"):
            r = json.loads(line)
            texts.append(r.get("text", "") + "\n" + r.get("body", ""))
    blob = "\n".join(texts)

    def in_text(t: str) -> bool:
        return re.search(r"[:(]\s*" + re.escape(t) + r"\s*[)/;]", blob) is not None

    joins = [(t, v["listed"], v.get("delisted")) for t, v in uh.items()
             if v.get("region") == "US" and "2013-01-01" <= v["listed"] <= "2026-11-26"]
    out_rows = []
    for t, d, dl in joins:
        label_artifact = not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}", t)
        cand = [x for x in adds.get(t, []) if 0 <= (dt.date.fromisoformat(d) - dt.date.fromisoformat(x)).days <= 200]
        if label_artifact:
            cause = "PINNED_LABEL_ARTIFACT"
        elif cand:
            cause = "MATCHED"
        elif adds.get(t):
            # parsed, but the pinned file's snapshot lag exceeds 200 days (seen up to ~2 years)
            cause = "MATCHED_PINNED_LAG_OVER_200D"
        elif d < first_eff:
            cause = "BEFORE_LISTING_START"
        elif in_text(t):
            cause = "PARSE_MISS_TICKER_IN_COLLECTED_TEXT"
        else:
            cause = "LISTING_MISS_TICKER_NOT_IN_ANY_COLLECTED_TEXT"
        out_rows.append({"ticker": t, "pinnedJoin": d, "departed": dl is not None, "cause": cause})
    usable = [r for r in out_rows if r["cause"] not in ("PINNED_LABEL_ARTIFACT", "BEFORE_LISTING_START")]

    def recall(sel):
        n = len(sel)
        m = sum(r["cause"].startswith("MATCHED") for r in sel)
        return {"matched": m, "of": n, "pct": round(100 * m / n, 1) if n else None}

    by_year = collections.defaultdict(list)
    for r in usable:
        by_year[r["pinnedJoin"][:4]].append(r)
    members = {t for t, _, _ in joins} | {t for t, v in uh.items() if v.get("region") == "US"}
    parsed_adds = sorted({(t, x) for t, xs in adds.items() for x in xs})
    not_member = [{"ticker": t, "effectiveDate": x} for t, x in parsed_adds if t not in members]
    out = {
        "pinnedJoins2013to2026": len(joins),
        "excludedPinnedLabelArtifacts": sum(r["cause"] == "PINNED_LABEL_ARTIFACT" for r in out_rows),
        "excludedBeforeListingStart": sum(r["cause"] == "BEFORE_LISTING_START" for r in out_rows),
        "recallAll": recall(usable),
        "recallStillMember": recall([r for r in usable if not r["departed"]]),
        "recallDepartedLater": recall([r for r in usable if r["departed"]]),
        "matchedWithPinnedLagOver200Days": sum(r["cause"] == "MATCHED_PINNED_LAG_OVER_200D" for r in usable),
        "missCauses": dict(collections.Counter(r["cause"] for r in usable if not r["cause"].startswith("MATCHED"))),
        "recallByPinnedYear": {y: recall(v) for y, v in sorted(by_year.items())},
        "parsedAdds": len(parsed_adds),
        "parsedAddsNeverInPinnedMembership": len(not_member),
        "parsedAddsNeverInPinnedMembershipList": not_member,
        "misses": [r for r in usable if not r["cause"].startswith("MATCHED")],
        "note": "Pinned joins lag effective dates and carry upstream symbol errors (v2.27); "
                "recall here is a lower bound on parse/listing coverage.",
    }
    json.dump(out, open(os.path.join(HERE, "results", "sp500-coverage-crosscheck-v2.json"), "w"), indent=1)
    print(json.dumps({k: v for k, v in out.items() if k not in ("misses", "parsedAddsNeverInPinnedMembershipList")}, indent=1))


if __name__ == "__main__":
    main()
