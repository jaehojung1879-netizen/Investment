"""Offline synthetic inputs. Exercise the actual #441 serializer and receipt functions."""

import argparse
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from .publication import encode
from .run import step
from .sources import CFG, CODE, paper, period, site_payload


def identity(i):
    return f"CIK{i:010d}"


def ticker(i):
    return f"DEMO{i}"


def inputs(m, cap=range(1, 6), start=3, preview=False):
    d = period(m)[0]
    a, _ = paper.window(m)
    filed = str(paper.last_session(m) - timedelta(days=10))
    metrics = list(site_payload.SIGNALS)[:9]
    top = [
        dict(
            ticker=ticker(i),
            issuer=identity(i),
            score=90 - j,
            signals=9,
            price=10,
            priceDate=d,
            annualFiled=filed,
            percentiles=dict.fromkeys(metrics, 90 - j),
            contributions=dict.fromkeys(metrics, round((40 - j) / 9, 2)),
        )
        for j, i in enumerate(range(start, start + 20))
    ]
    lists = {f"top{n}": top[:n] for n in (5, 10, 20)}
    other = {k: [x["ticker"] for x in v] for k, v in lists.items()}
    lst = dict(
        status="APPROXIMATE",
        asOf=d,
        lastPrice=d,
        signalMonth=m,
        inputs={"facts": "1" * 64},
        codeSha256=CODE,
        ruleVersion="corrected-E-scalefix-1",
        shareBasis="REPLICA",
        lists=lists,
        companyBasisLists=other,
        coverage=dict(universe=1000, eightSignals=950),
    )
    files = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / "ledger.jsonl"
        paper.append(path, dict(recordType="REGISTRATION", createdAt=paper.stamp(a - timedelta(days=12))), [])
        if not preview:
            r = paper.receipt(lst, path, a, dict(inputs=lst["inputs"], commit="a" * 40, alternate=dict(lists=other)))
            files[f"runs/{m}/list.json"] = encode(lst)
            files[f"status/{m}.json"] = encode(
                dict(
                    schema="top5-status-1",
                    signalMonth=m,
                    siteCurrent=True,
                    ledgerSaved=True,
                    result="RECORDED",
                    receiptDigest=r["digest"],
                    ledgerRecords=2,
                    updatedAt=paper.stamp(a),
                    selection=dict(REPLICA=r["holdings"], COMPANY=other),
                    window=[paper.stamp(t) for t in paper.window(m)],
                    receiptCreatedAt=r["createdAt"],
                    coverage=r["coverage"],
                    executionSession=r["executionSession"],
                    codeCommit=r["codeCommit"],
                )
            )
        site_payload.write(site_payload.build(lst, path, now=a), path, root / "site")
        files.update({str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()})
    order = [*cap, *[i for i in range(90, 99) if i not in cap]][:8]
    rows = [dict(issuerId=identity(i), ticker=ticker(i), rank=j + 1, mcap=(20 - j) * 1e11) for j, i in enumerate(order)]
    checks = {
        x["ticker"]: dict(mcap=x["mcap"], shares=x["mcap"] / 10, sharesAsOf=filed, filed=filed, form="10-Q")
        for x in rows[:5]
    }
    caps = encode(dict(asOf=d, recordedAt=paper.stamp(a), state="READY", top=rows, checks=checks))
    return "f" * 40, files, caps


def simulate(old, m, load, now=None):
    """One synthetic day. Real ledger pins are lifted because these ledgers are invented."""
    with patch.dict(CFG, pins=[]):
        return step(old, now or paper.window(m)[0], load, synthetic=True)


def denied(m):
    raise PermissionError("SEC 403")


def scene(state):
    """WAITING, PREVIEW, RECORDED, BLOCKED, STALE and MISSED for 2026Q4. NEXT adds 2027Q1 to the recorded one."""
    m = 202612
    a, b = paper.window(m)
    first = simulate(None, m, denied, a - timedelta(hours=2))
    if state == "WAITING":
        return first
    if state == "MISSED":
        return simulate(first, m, denied, b)
    load = {
        "PREVIEW": lambda m: inputs(m, preview=True),
        "BLOCKED": denied,
        "STALE": lambda m: inputs(202609),
    }.get(state, inputs)
    done = simulate(first, m, load, a)
    return simulate(done, 202703, lambda m: inputs(m, range(2, 7), 5)) if state == "NEXT" else done


STATES = ("WAITING", "PREVIEW", "RECORDED", "BLOCKED", "STALE", "MISSED", "NEXT")


def main():
    ap = argparse.ArgumentParser(description="Rewrite the fixtures the page tests read")
    ap.add_argument("folder", type=Path, nargs="?", default=Path(__file__).parent / "fixtures")
    root = ap.parse_args().folder
    for state in STATES:
        (root / state).mkdir(parents=True, exist_ok=True)
        for name, data in scene(state).items():
            (root / state / name).write_bytes(data)


if __name__ == "__main__":
    main()
