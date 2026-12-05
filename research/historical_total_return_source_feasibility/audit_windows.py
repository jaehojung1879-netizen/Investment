"""Intersect documented corporate events with archived H126/H252 books.

Finance values are never parsed or recomputed. Saved-result fields are checked
only for the presence of a published observation.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import subprocess
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ATLAS = HERE.parent / "long_horizon_alpha_atlas_v1"
FROZEN = "27922322bd64e755d96c403c95135275259ff780"
BATCH = "research/kr_us_strategy_batch_v1/"


def git_bytes(path):
    return subprocess.check_output(["git", "show", f"{FROZEN}:{path}"], cwd=REPO)


def rows(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def archived_books():
    manifest = json.loads(git_bytes(BATCH + "results/artifact-manifest.json"))
    used = {}

    def archived(name):
        raw = git_bytes(BATCH + name)
        digest = hashlib.sha256(raw).hexdigest()
        if digest != manifest[name]["sha256"]:
            raise ValueError(f"Frozen batch manifest mismatch: {name}")
        used[name] = digest
        return gzip.decompress(raw)

    kr = json.loads(archived("results/KR/books.json.gz"), parse_float=Decimal)
    kr.update(json.loads(archived("results/KR/policy-books.json.gz"), parse_float=Decimal))
    us = defaultdict(lambda: defaultdict(dict))
    for row in rows(archived("results/US/books.csv.gz")):
        book = us[row["config"]][row["date"]]
        if row["ticker"] in book:
            raise ValueError("Duplicate US position in frozen book")
        book[row["ticker"]] = Decimal(row["weight"])
    result = {}
    for h in (126, 252):
        result["KR", h] = rows(archived(f"results/KR/cohorts-{h}.csv.gz"))
        dates = rows(archived(f"results/US/cohort-dates-{h}.csv.gz"))
        marks = {r[""]: r for r in rows(archived(f"results/US/cohorts-excess-{h}.csv.gz"))}
        if {r[""] for r in dates} != marks.keys():
            raise ValueError("US dates and saved-result keys differ")
        result["US", h] = [r | marks[r[""]] | {"date": r[""]} for r in dates]
    return {"KR": kr, "US": us}, result, used


def events():
    inventory = []

    def add(region, event_id, ticker, anchor, boundary, kind, source):
        inventory.append(dict(region=region, event_id=event_id, ticker=ticker, anchor=anchor,
                              boundary=boundary, kind=kind, source=source))

    for row in rows((ATLAS / "mission04/official-rights-identities.csv").read_bytes()):
        add("KR", row["event"], row["underlying"] + ".KS", row["entitlement_ex_session"],
            "EX_SESSION", "LISTED_SUBSCRIPTION_RIGHT", row["exchange_notice"])
    for key, ticker, anchor, kind, source in (
        ("DOOSAN_DEMERGER", "000150.KS", "2019-09-27", "SUSPENSION_OPEN_SPINOFF",
         "https://kind.krx.co.kr/external/2019/04/15/000472/20190415001220/11345.htm"),
        ("DOOSAN_FUEL_CELL_RIGHT", "336260.KS", "2020-10-27", "LISTED_SUBSCRIPTION_RIGHT",
         "https://kind.krx.co.kr/external/2020/10/26/000303/20201026000791/99301.htm"),
        ("LG_DEMERGER", "003550.KS", "2021-04-29", "SUSPENSION_OPEN_SPINOFF",
         "https://kind.krx.co.kr/external/2021/03/11/001658/20210311003486/00591.htm"),
        ("OCI_DEMERGER", "010060.KS", "2023-04-27", "SUSPENSION_OPEN_SPINOFF",
         "research/alpha_mechanism_decomposition_v1/kr_followup/010060-corporate-action-reconciliation.json"),
    ):
        add("KR", key, ticker, anchor, "EX_SESSION", kind, source)
    bridge = gzip.decompress((ATLAS / "mission02/kr-corporate-action-bridge.csv.gz").read_bytes())
    for row in rows(bridge):
        if row["kind"] == "TERMINAL":
            ticker = row["ticker"]
            add("KR", "KR_TERMINAL_" + ticker, ticker, row["date"], "LAST_MARK_PROXY",
                "TERMINAL_PATH", "docs/results/kr-terminal-action-reconstruction-v2.json")
    for row in json.loads(git_bytes("data/replay-corporate-actions.json"))["actions"]:
        if row["region"] == "US":
            add("US", "US_ACTION_" + row["ticker"] + "_" + row["effectiveDate"], row["ticker"],
                row["effectiveDate"], "LEGAL_EFFECTIVE", row["type"], "|".join(row["sources"]))
    for ticker, child, date, source in (
        ("PFE", "VTRS", "2020-11-17", "https://www.pfizer.com/news/press-release/press-release-detail/"
         "pfizer-announces-details-when-issued-and-ex-distribution"),
        ("MRK", "OGN", "2021-06-03", "https://www.merck.com/news/merck-announces-completion-of-organon-co-spinoff/"),
        ("IBM", "KD", "2021-11-04", "https://newsroom.ibm.com/2021-11-03-IBM-Completes-the-Separation-of-Kyndryl"),
        ("GE", "GEHC", "2023-01-04", "https://www.ge.com/news/press-releases/ge-completes-separation-of-ge-healthcare"),
        ("DHR", "VLTO", "2023-10-02", "https://investors.danaher.com/2023-09-30-Danaher-Corporation-"
         "Completes-Separation-of-Veralto-Corporation"),
        ("MMM", "SOLV", "2024-04-01", "https://news.3m.com/2024-04-01-3M-Completes-Spin-off-of-Solventum"),
        ("GE", "GEV", "2024-04-02", "https://www.ge.com/sites/default/files/ge_spin-off_faq_040224.pdf"),
    ):
        add("US", f"US_SPIN_{ticker}_{child}", ticker, date, "EX_SESSION", "ISSUER_SPINOFF_TEST", source)
    repair = "research/kr_us_strategy_batch_v1/results/us-ctva-repair-receipt.json"
    # The stored Unix timestamp 1790861400 is 2026-10-01 at New York market open.
    if json.loads(git_bytes(repair))["event"]["date"] != 1790861400:
        raise ValueError("CTVA fixture event date differs")
    add("US", "US_CTVA_REPLAY_EVENT", "CTVA", "2026-10-01", "EX_SESSION",
        "VENDOR_ADJUSTMENT_REPAIR", repair)
    return inventory


def intersects(event, entry, exit_):
    at = event["anchor"]
    if event["boundary"] == "LAST_MARK_PROXY":
        return entry <= at < exit_
    return entry < at <= exit_


def audit(books, result, inventory):
    equity_events = defaultdict(list)
    for event in inventory:
        equity_events[event["region"], event["ticker"]].append(event)
    output = []
    denominators = []
    for (region, h), frames in result.items():
        matured = [r for r in frames if r["entry"] and r["exit"]]
        if region == "KR":
            assert all((r["mature"] == "True") == bool(r["entry"] and r["exit"]) for r in frames)
        assert len({r["date"] for r in frames}) == len(frames)
        assert all(r["date"] < r["entry"] < r["exit"] for r in matured)
        equity_total = 0
        saved_equity = 0
        equity_labels = set()
        for model, by_date in sorted(books[region].items()):
            field = model + "_excess" if region == "KR" else model
            for r in matured:
                decision, entry, exit_ = r["date"], r["entry"], r["exit"]
                held = by_date.get(decision, {})
                if any(w < 0 for w in held.values()):
                    raise ValueError("Negative exposure needs a different entitlement rule")
                stock = {t: w for t, w in held.items() if w > 0 and t not in
                         {"069500.KS", "SPY", "QQQ", "BIL", "CASH"}}
                if not stock:
                    continue
                recorded = ("NO_SAVED_FIELD" if field not in r else
                            "SAVED_VALUE_PRESENT" if r[field] else "SAVED_VALUE_ABSENT")
                equity_labels.add(model)
                equity_total += 1
                saved_equity += recorded == "SAVED_VALUE_PRESENT"
                for t, w in stock.items():
                    for event in equity_events[region, t]:
                        if intersects(event, entry, exit_):
                            output.append(event | dict(
                                horizon=h, model=model, decision=decision, entry=entry, exit=exit_,
                                weight=str(w), saved_result_presence=recorded,
                            ))
        denominators.append(dict(region=region, horizon=h, decisions=len(frames), matured=len(matured),
                                 book_labels=len(books[region]), equity_labels=len(equity_labels),
                                 equity_book_windows=equity_total, saved_equity_windows=saved_equity))
    return output, denominators


def write_csv(name, data):
    with (HERE / name).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)


def main():
    books, result, sources = archived_books()
    inventory = events()
    output, denominators = audit(books, result, inventory)
    keys = [(r["region"], r["horizon"], r["model"], r["decision"], r["event_id"]) for r in output]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate model-window-event")
    summary = []
    for scope in denominators:
        region, h = scope["region"], scope["horizon"]
        for event in inventory:
            if event["region"] != region:
                continue
            found = [r for r in output if r["region"] == region and r["horizon"] == h
                     and r["event_id"] == event["event_id"]]
            statuses = Counter(r["saved_result_presence"] for r in found)
            summary.append(event | dict(
                horizon=h, overlaps=len(found), labels=len({r["model"] for r in found}),
                unique_decisions=len({r["decision"] for r in found}),
                saved_value_present=statuses["SAVED_VALUE_PRESENT"],
                saved_value_absent=statuses["SAVED_VALUE_ABSENT"],
                no_saved_field=statuses["NO_SAVED_FIELD"],
            ))
    write_csv("holding-event-overlaps.csv", output)
    write_csv("event-coverage.csv", summary)
    out = {
        "sealed_source_commit": FROZEN, "sha256_verified_from_saved_manifest": sources,
        "scope": denominators, "events": dict(Counter(r["region"] for r in inventory)),
        "new_returns_or_nav_calculated": 0, "duplicate_model_window_event_rows": 0,
    }
    for scope in denominators:
        h, region = scope["horizon"], scope["region"]
        found = [r for r in output if r["region"] == region and r["horizon"] == h]
        scope["positive_weight_overlaps"] = len(found)
        scope["overlap_unique_model_windows"] = len({(r["model"], r["decision"]) for r in found})
        scope["overlap_labels"] = len({r["model"] for r in found})
        scope["overlap_unique_dates"] = len({r["decision"] for r in found})
        scope["overlap_unique_model_windows_with_saved_value"] = len({
            (r["model"], r["decision"]) for r in found
            if r["saved_result_presence"] == "SAVED_VALUE_PRESENT"
        })
    (HERE / "audit-scope.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
