"""Read sealed positions, dates and stored-field presence for the source audit."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal
import gzip
import hashlib
import io
import json
from pathlib import Path
from statistics import median
import subprocess

FROZEN = "27922322bd64e755d96c403c95135275259ff780"
AUDITED = "8c9ab1b39c4eff555313338693ac1ffbe299e3a7"
BATCH = "research/kr_us_strategy_batch_v1/results/"
ATLAS = "research/long_horizon_alpha_atlas_v1/mission02/"
ORIGINAL = "research/historical_total_return_source_feasibility/"
BENCHMARKS = {"069500.KS", "SPY", "QQQ", "BIL", "CASH"}


def blob(ref, path):
    return subprocess.check_output(["git", "show", f"{ref}:{path}"])


def rows(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def run():
    manifest = json.loads(blob(FROZEN, BATCH + "artifact-manifest.json"))

    def sealed(path):
        data = blob(FROZEN, BATCH + path)
        if hashlib.sha256(data).hexdigest() != manifest["results/" + path]["sha256"]:
            raise ValueError(f"Sealed digest mismatch for {path}")
        return gzip.decompress(data)

    kr = json.loads(sealed("KR/books.json.gz"), parse_float=Decimal)
    kr.update(json.loads(sealed("KR/policy-books.json.gz"), parse_float=Decimal))
    us = defaultdict(lambda: defaultdict(dict))
    for row in rows(sealed("US/books.csv.gz")):
        us[row["config"]][row["date"]][row["ticker"]] = Decimal(row["weight"])
    books = {"KR": kr, "US": us}

    windows = {}
    for h in (126, 252):
        windows["KR", h] = {r["date"]: r for r in rows(sealed(f"KR/cohorts-{h}.csv.gz"))}
        dates = {r[""]: r for r in rows(sealed(f"US/cohort-dates-{h}.csv.gz"))}
        stored = {r[""]: r for r in rows(sealed(f"US/cohorts-excess-{h}.csv.gz"))}
        if dates.keys() != stored.keys():
            raise ValueError("US cohort dates do not match stored field keys")
        windows["US", h] = {d: r | stored[d] for d, r in dates.items()}

    observed = rows(blob(AUDITED, ORIGINAL + "holding-event-overlaps.csv"))
    bridge = rows(gzip.decompress(blob(AUDITED, ATLAS + "kr-corporate-action-bridge.csv.gz")))
    candidates = defaultdict(list)
    for r in bridge:
        if r["kind"] == "LARGE_SHARE_COUNT_CHANGE_TERMS_UNVERIFIED":
            candidates[r["ticker"]].append(r["date"])

    result = {}
    for (region, h), ws in windows.items():
        subset = [r for r in observed if r["region"] == region and int(r["horizon"]) == h]
        by_window = defaultdict(list)
        for r in subset:
            by_window[r["model"], r["decision"]].append(r)

        def presence(model, date):
            field = model + "_excess" if region == "KR" else model
            row = ws[date]
            if field not in row:
                return "NO_SAVED_FIELD"
            return "SAVED_VALUE_PRESENT" if row[field].strip() else "SAVED_VALUE_ABSENT"

        for (model, date), rr in by_window.items():
            assert all(r["saved_result_presence"] == presence(model, date) for r in rr)
        missing = {k: sorted(r["event_id"] for r in rr) for k, rr in by_window.items()
                   if presence(*k) != "SAVED_VALUE_PRESENT"}
        weights = [Decimal(r["weight"]) for r in subset]
        nonterminal = [r for r in subset if r["boundary"] != "LAST_MARK_PROXY"]
        continuing = []
        asof = {}
        for r in nonterminal:
            k = (r["model"], r["anchor"])
            history = books[region][r["model"]]
            if k not in asof:
                asof[k] = max((day for day in history if day < r["anchor"]), default=None)
            if history.get(asof[k], {}).get(r["ticker"], 0) > 0:
                continuing.append(r)

        effective = {(r["decision"], r["ticker"], r["event_id"]) for r in subset}
        s = {
            "event_rows": len(subset),
            "label_date_windows": len(by_window),
            "extra_event_rows": len(subset) - len(by_window),
            "distinct_date_weight_vectors": len({
                (d, tuple(sorted((t, w) for t, w in books[region][m][d].items() if w > 0)))
                for m, d in by_window
            }),
            "distinct_date_holding_sets": len({
                (d, frozenset(t for t, w in books[region][m][d].items() if w > 0)) for m, d in by_window
            }),
            "distinct_undated_holding_sets": len({
                frozenset(t for t, w in books[region][m][d].items() if w > 0) for m, d in by_window
            }),
            "distinct_decision_security_event": len(effective),
            "distinct_security_event": len({(t, e) for _, t, e in effective}),
            "rows_by_presence": dict(Counter(r["saved_result_presence"] for r in subset)),
            "windows_by_presence": dict(Counter(presence(m, d) for m, d in by_window)),
            "missing_window_event_combinations": [
                {"events": list(events), "count": count}
                for events, count in sorted(Counter(tuple(v) for v in missing.values()).items())
            ],
            "median_crossing_row_weight": str(median(weights)),
            "crossing_rows_weight_at_least_5pct": sum(w >= Decimal(".05") for w in weights),
            "nonterminal_rows": len(nonterminal),
            "latest_book_still_holds_rows": len(continuing),
            "latest_book_still_holds_model_event_pairs": len({(r["model"], r["event_id"]) for r in continuing}),
        }
        if region == "KR":
            candidate_windows = set()
            for m, history in kr.items():
                for d, holdings in history.items():
                    if d not in ws:
                        continue
                    entry, exit_ = ws[d]["entry"], ws[d]["exit"]
                    if entry and exit_ and any(
                        t not in BENCHMARKS and w > 0 and any(entry < e <= exit_ for e in candidates[t])
                        for t, w in holdings.items()
                    ):
                        candidate_windows.add((m, d))
            s["unclassified_candidate_windows"] = len(candidate_windows)
            s["unclassified_candidate_windows_without_saved_value"] = sum(
                presence(m, d) != "SAVED_VALUE_PRESENT" for m, d in candidate_windows
            )
            s["identified_or_candidate_windows"] = len(candidate_windows | set(by_window))
        result[f"{region}_H{h}"] = s
    return {"archived_commit": FROZEN, "audited_commit": AUDITED,
            "candidate_security_dates": sum(map(len, candidates.values())),
            "measures": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    payload = json.dumps(run(), indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(payload)
    else:
        print(payload, end="")
