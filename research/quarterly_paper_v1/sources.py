"""Read only. The financial list comes from one resolved signal-history commit (#441); the five largest
issuers come from the daily caps.jsonl written by scripts/build_desk_feed.py."""

import hashlib
import json
import math
import re
import subprocess
import tempfile
from datetime import datetime, date
from pathlib import Path

import exchange_calendars as xc
from research.top5_free_data_ops_v1.ops import paper, site_payload

OPS = Path(paper.__file__).parent
CFG = json.loads((OPS / "data/store.json").read_text())
CAP = "SP500-ISSUER-CAP-ops-v1"  # not the SAT-01 back-test universe; its results do not carry over
CAP_TOLERANCE, CAP_MAX_AGE = 0.05, 200  # same bounds as build_desk_feed.py and issuer_market_cap.py
CAL = xc.get_calendar("XNYS", start="2013-01-01", end="2035-12-31")
CODE = hashlib.sha256(b"".join((OPS / f).read_bytes() for f in ("signals.py", "rules.py", "run_month.py"))).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def utc(s):
    require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", s), "UTC_REQUIRED")
    return datetime.fromisoformat(s)


def period(month):
    require(month % 100 in (3, 6, 9, 12), "NOT_QUARTER")
    d = paper.last_session(month)
    nxt = paper.next_session(d)
    require(CAL.is_session(d) and CAL.next_session(d).date() == nxt and nxt.month != d.month, "CALENDAR_CONFLICT")
    return str(d), paper.stamp(CAL.session_close(d)), str(nxt)


def symbol(s):
    require(re.fullmatch("[A-Z][A-Z0-9.-]{0,14}", s), "SECURITY")
    return s


def issuer(s):
    require(re.fullmatch(r"CIK[0-9]{10}", s) and int(s[3:]), "ISSUER")
    return s


def snapshot(commit, month, repo=OPS):
    require(re.fullmatch("[0-9a-f]{40}", commit), "PIN_REQUIRED")
    files = {}
    for name in (
        "ledger.jsonl",
        "ledger.jsonl.head.json",
        "site/latest.json",
        "site/publication-status.json",
        f"status/{month}.json",
        f"runs/{month}/list.json",
    ):
        p = subprocess.run(["git", "show", f"{commit}:{CFG['path']}/{name}"], capture_output=True, cwd=repo)
        if p.returncode:
            require(name.startswith(("status/", "runs/")), "SOURCE_MISSING")
        else:
            files[name] = p.stdout
    return files


def financial(files, month, now):
    latest, ledger = files["site/latest.json"], files["ledger.jsonl"]
    p = json.loads(latest)
    pub = json.loads(files["site/publication-status.json"])
    require(pub["latestSha256"] == sha(latest) and pub["ledgerSha256"] == sha(ledger), "HASH_MISMATCH")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ledger.jsonl"
        path.write_bytes(ledger)
        paper.head_path(path).write_bytes(files["ledger.jsonl.head.json"])
        try:
            rows = paper.read(path)
            site_payload.scan(p)
        except SystemExit:
            raise ValueError("CHAIN_OR_FORBIDDEN_FIELD") from None
    require(
        rows
        and set(CFG["pins"]) <= {r["digest"] for r in rows}
        and rows[-1]["digest"] == p["paper"]["lastDigest"]
        and len(rows) == pub["ledgerRecords"] == p["paper"]["records"],
        "LEDGER_PIN",
    )
    require(
        pub["schema"] == "top5-publication-1"
        and pub["status"] == "PUBLISHED"
        and pub["generatedAt"] == p["generatedAt"]
        and utc(p["generatedAt"]) <= now,
        "PUBLICATION",
    )
    require(
        p["schema"] == "top5-site-2"
        and p["id"] == "top5-free-data-v1"
        and p["approximate"] is True
        and p["status"] == "APPROXIMATE"
        and p["shareBasis"] == "REPLICA"
        and p["ruleVersion"] == "corrected-E-scalefix-1"
        and p["codeSha256"] == CODE,
        "E_RULE",
    )
    require(all(e["affectsScore"] is False for e in p.get("extensions", [])), "EXTENSION")
    require(p["signalMonth"] == month, "STALE_MONTH")
    d = p["asOf"]
    require(
        d[:7] == f"{month // 100}-{month % 100:02}"
        and CAL.is_session(d)
        and CAL.session_close(d) <= utc(p["generatedAt"]),
        "AS_OF",
    )
    require(
        p["coverage"]["universe"] == paper.UNIVERSE
        and paper.MIN_COVERAGE * paper.UNIVERSE <= p["coverage"]["eightSignals"] <= paper.UNIVERSE,
        "COVERAGE",
    )
    require(p["paper"]["monthlyReceipts"] == sum(paper.kind(r) == "MONTHLY" for r in rows), "LEDGER_PIN")
    candidates = p["candidates"]
    require(len(candidates) == 20 and len({symbol(c["ticker"]) for c in candidates}) == 20, "E_COUNT")
    for i, c in enumerate(candidates, 1):
        require(
            len({item["signal"] for item in c["allSignals"]} & set(site_payload.SIGNALS))
            == c["signals"]
            == len(c["allSignals"]),
            "E_SIGNALS",
        )
        require(
            c["rank"] == i
            and math.isfinite(c["score"])
            and type(c["signals"]) is int
            and 8 <= c["signals"] <= 13
            and c["price"]["date"] == d,
            "E_RANK",
        )
        require(c["price"]["close"] > 0 and math.isfinite(c["price"]["close"]), "PRICE")
        filed = [
            date.fromisoformat(c["filings"][key]) for key in ("annualFiled", "quarterFiled") if c["filings"].get(key)
        ]
        require(filed and max(filed) <= date.fromisoformat(d), "FILING")
    matches = [r for r in rows if paper.kind(r) == "MONTHLY" and r["signalMonth"] == month]
    if not matches:
        require(p["recordState"] == "PREVIEW_NOT_RECORDED", "NO_RECEIPT")
        return p, None
    end, cut, entry = period(month)
    require(len(matches) == 1 and p["recordState"] == "RECORDED" and d == end, "RECEIPT_STATE")
    r = matches[0]
    s = json.loads(files[f"status/{month}.json"])
    lst = json.loads(files[f"runs/{month}/list.json"])
    a, b = paper.window(month)
    require(
        s["schema"] == "top5-status-1"
        and s["signalMonth"] == month
        and s["siteCurrent"] is True
        and s["ledgerSaved"] is True
        and s["result"] == "RECORDED"
        and s["receiptDigest"] == r["digest"]
        and s["ledgerRecords"] == len(rows)
        and s["selection"]["REPLICA"] == r["holdings"]
        and s["selection"]["COMPANY"] == r["alternate"]["lists"]
        and s["window"] == [paper.stamp(a), paper.stamp(b)]
        and s["receiptCreatedAt"] == r["createdAt"]
        and s["coverage"] == r["coverage"]
        and s["executionSession"] == entry
        and s["codeCommit"] == r["codeCommit"]
        and re.fullmatch("[a-f0-9]{40}", r["codeCommit"]),
        "MONTHLY_STATUS",
    )
    require(
        a <= utc(r["createdAt"]) <= utc(s["updatedAt"]) <= now
        and utc(r["createdAt"]) < b
        and r["executionSession"] == entry
        and utc(p["generatedAt"]) >= a,
        "MONTHLY_TIME",
    )
    require(
        r["schema"] == "top5-paper-2"
        and not r["unresolved"]
        and r["listStatus"] == lst["status"] == p["status"]
        and r["inputs"]
        and re.fullmatch("[a-f0-9]{64}", r["inputs"]["facts"]),
        "MONTHLY_BLOCK",
    )
    for k in ("asOf", "ruleVersion", "shareBasis", "signalMonth", "codeSha256", "inputs", "coverage"):
        require(p[k] == r[k] == lst[k], "MONTHLY_MIX")
    paper.check_list(lst)
    require(r["alternate"]["lists"] == p["companyBasisLists"] == lst["companyBasisLists"], "BASIS")
    for n in (5, 10, 20):
        require(r["holdings"][f"top{n}"] == [c["ticker"] for c in candidates[:n]], "LIST_MIX")
    for x, c in zip(lst["lists"]["top20"], candidates):
        t = c["ticker"]
        require(
            x == dict(r["evidence"][t], ticker=t)
            and x["score"] == r["scores"][t] == c["score"]
            and x["signals"] == c["signals"]
            and x["price"] == c["price"]["close"],
            "E_EVIDENCE",
        )
        issuer(x["issuer"])
        for key in ("annualFiled", "quarterFiled"):
            filed = x.get(key)
            require(filed == c["filings"].get(key), "FILING_MIX")
            if filed:
                # #441 has dates only. Do not assume a same-day release preceded the close.
                require(date.fromisoformat(filed) < date.fromisoformat(d), "FILING_TIME_UNPROVEN")
    return p, r


def capital(raw, month, now):
    """The quarter-end row of caps.jsonl: five issuers, each re-checked against its filed share count."""
    day, cut, _ = period(month)
    rows = [(line, json.loads(line)) for line in raw.splitlines() if line.strip()]
    rows = [(line, r) for line, r in rows if r["asOf"] == day]
    require(rows, "CAP_NOT_READY")
    ready = [(line, r) for line, r in rows if r["state"] == "READY"]
    require(ready, "CAP_UNVERIFIED")
    line, r = ready[-1]
    top = r["top"]
    require(utc(cut) <= utc(r["recordedAt"]) <= now, "CAP_TIME")
    require(
        len(top) >= 6
        and [x["rank"] for x in top] == list(range(1, len(top) + 1))
        and len({issuer(x["issuerId"]) for x in top}) == len({symbol(x["ticker"]) for x in top}) == len(top)
        and all(type(x["mcap"]) in (int, float) and math.isfinite(x["mcap"]) and x["mcap"] > 0 for x in top)
        and all(a["mcap"] > b["mcap"] for a, b in zip(top, top[1:])),
        "CAP_RANK",
    )
    for x in top[:5]:
        c = r["checks"][x["ticker"]]
        require(c["shares"] > 0 and c["mcap"] > 0 and abs(x["mcap"] / c["mcap"] - 1) <= CAP_TOLERANCE, "CAP_CONFLICT")
        held, filed, end = (date.fromisoformat(d) for d in (c["sharesAsOf"], c["filed"], day))
        require(held <= filed <= end and (end - held).days <= CAP_MAX_AGE, "CAP_FILING")
    return {x["issuerId"]: x["ticker"] for x in top[:5]}, sha(line)
