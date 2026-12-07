"""Separate EX-POST SOURCE FACTS from REAL-TIME DECISION INPUTS for the index-change ledgers.

v1 (build_ledgers.py, preserved byte-for-byte with its outputs) mixed two things:
  * the 35-day re-entry rule (PDF_TEMPORARY_EXCLUSION) reads PDFs up to 35 days AFTER an event,
  * the regular-review 'after' snapshot is the following Monday's PDF,
  * the effective date was taken from when the PDF changed,
all of which are legitimate for describing WHAT HAPPENED but are unavailable to a trader on the
decision date. This module reads the v1 ledger and the raw snapshots and writes
results/index-events-v2.json with two layers per event:

  fact      (EX_POST_SOURCE_FACT)       may use later observations; never a trading input.
  realtime  (REALTIME_DECISION_INPUT)   only what was observable at the decision time:
     KR  earliest observation = the base date of the first PDF that shows the change (the PDF
         base-date convention is unresolved, so the conservative assumption is that it is known
         at the END of that base date); first tradable close = the next KRX session. The change
         is NOT observable before the effective date from PDFs, so pre-effective trading is not
         historically executable from this source (needs dated KRX announcements).
         A basket drop is a real-time DROP observation; whether it reverses is unknown then.
     US  earliest observation = the S&P DJI release timestamp (ET). Releases at or after 16:00 ET
         (or on a weekend) are first tradable at the next weekday open; the last session before a
         BEFORE_OPEN effective date is the effective date's previous weekday.
No price or return is read. US exchange holidays are not modelled (weekday calendar), stated.
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def next_weekday(d: dt.date) -> dt.date:
    d += dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d


def prev_weekday(d: dt.date) -> dt.date:
    d -= dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def weekdays_between(a: dt.date, b: dt.date) -> int:
    """Number of weekdays w with a <= w <= b (0 if b < a)."""
    n, d = 0, a
    while d <= b:
        n += d.weekday() < 5
        d += dt.timedelta(days=1)
    return n


def kr_layer(ledger: dict, index: str) -> list[dict]:
    out = []
    for e in ledger["events"]:
        observed = dt.date.fromisoformat(e.get("firstSeen") or e.get("firstAbsent"))
        prior = dt.date.fromisoformat(e.get("lastAbsent") or e.get("lastSeen"))
        out.append({
            "index": index, "code": e["code"], "name": e["name"], "action": e["action"],
            "fact": {
                "class": "EX_POST_SOURCE_FACT",
                "changeBetween": [prior.isoformat(), observed.isoformat()],
                "regularReview": e["regularReview"],
                "pdfTemporaryExclusion": bool(e.get("pdfArtifact")),
                "note": "pdfTemporaryExclusion reads PDFs up to 35 days later; descriptive only",
            },
            "realtime": {
                "class": "REALTIME_DECISION_INPUT",
                "observableAtEndOf": observed.isoformat(),
                "firstTradableCloseNotBefore": next_weekday(observed).isoformat(),
                "preEffectiveTradable": False,
                "reversalUnknownAtDecision": True,
                "weightPctAtObservation": e.get("weightPct"),
                "observationIntervalDays": e.get("intervalDays"),
            },
        })
    return out


def us_layer(sp: dict) -> list[dict]:
    out = []
    for r in sp["rows"]:
        released = dt.datetime.fromisoformat(r["announcedEt"])
        d = released.date()
        if released.time() >= dt.time(16, 0) or d.weekday() >= 5:
            first_open = next_weekday(d)
        else:
            first_open = d
        eff = dt.date.fromisoformat(r["effectiveDate"])
        last_close = prev_weekday(eff) if r["timing"] == "BEFORE_OPEN" else eff
        out.append({
            "index": "SP500", "ticker": r["ticker"], "action": r["action"],
            "fact": {"class": "EX_POST_SOURCE_FACT", "effectiveDate": r["effectiveDate"],
                     "timing": r["timing"], "url": r["url"]},
            "realtime": {"class": "REALTIME_DECISION_INPUT", "announcedEt": r["announcedEt"],
                         "firstTradableOpen": first_open.isoformat(),
                         "lastIndexTradeClose": last_close.isoformat(),
                         "preEffectiveWeekdaysAvailable": weekdays_between(first_open, last_close)},
        })
    return out


def main() -> None:
    led = json.load(open(os.path.join(HERE, "results", "institutional-event-ledger.json"), encoding="utf-8"))
    kr = kr_layer(led["kospi200"], "KOSPI200") + kr_layer(led["kosdaq150"], "KOSDAQ150")
    us = us_layer(led["sp500"])
    pre = [e["realtime"]["preEffectiveWeekdaysAvailable"] for e in us]
    none = sum(1 for x in pre if x <= 0)
    c = collections.Counter(min(x, 10) for x in pre)
    summary = {
        "kr": {"events": len(kr),
               "eventsFlaggedTemporaryExclusionExPost": sum(e["fact"]["pdfTemporaryExclusion"] for e in kr),
               "realtimePreEffectiveTradable": 0,
               "realtimeRule": "post-observation only: first tradable close is the session after the PDF base date",
               "observedChangesUsableInRealtime": len(kr),
               "realtimeNote": "every observed change, including later-reversed basket drops, is a real-time observation"},
        "us": {"rows": len(us), "noPreEffectiveSessionAfterAnnouncement": none,
               "preEffectiveWeekdaysDistribution": {str(k): v for k, v in sorted(c.items())},
               "calendarNote": "weekday calendar, US exchange holidays not removed"},
    }
    json.dump({"summary": summary, "kr": kr, "us": us},
              open(os.path.join(HERE, "results", "index-events-v2.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
