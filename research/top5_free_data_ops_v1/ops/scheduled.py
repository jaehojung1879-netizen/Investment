"""예약 실행기. 월말 기록 구간이면 기록하고, 아니면 아무것도 하지 않는다. 몇 번을 불러도 한 달에 한 번만 기록된다.

- 원격 원장에 그 달 영수증이 있으면 다시 만들지 않는다. 화면 자료만 뒤처졌으면 그것만 갱신한다.
- 시도할 때마다 빈 폴더에 원장을 새로 받는다. 실패한 시도의 원장 조각은 다음 시도에 섞이지 않는다.
- 성공이든 실패든 status/<월>.json에 시도 내역, 원장 저장 커밋, 충족률, 누락 기업, 두 시총 기준의 명단을 남긴다.
종료 코드: 0 기록됐거나 할 일이 없음, 7 충족률 미달로 막힌 달이 기록됨, 1 실패(구간이 남았으면 다시 부른다)
"""
import argparse
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import monthly                                 # noqa: E402
import paper                                   # noqa: E402
import schedule                                # noqa: E402
import store                                   # noqa: E402

DONE = ("RECORDED", "BLOCKED_LOW_COVERAGE")


def clock(): return datetime.now(timezone.utc)


def next_window(now):
    m = now.year * 100 + now.month
    while paper.window(m)[1] <= now:
        m = paper._add(m, 1)
    return m, *paper.window(m)


def receipt_of(folder, m): return next((r for r in paper.read(Path(folder) / store.LEDGER) if r.get("signalMonth") == m), None)


def report(folder, m, attempts, where, pins, now):
    """상태 파일을 만들어 저장한다. 원장 저장 완료 여부는 원격에서 새로 받은 원장으로만 판단한다"""
    folder = Path(folder); f = folder / f"status/{m}.json"; old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}; r = receipt_of(folder, m); a, b = paper.window(m); tries = old.get("attempts", []) + attempts
    s = dict(schema="top5-status-1", signalMonth=m, result=("BLOCKED_LOW_COVERAGE" if r["unresolved"] else "RECORDED") if r else "NOT_RECORDED", ledgerSaved=r is not None, siteCurrent=bool(tries) and tries[-1]["result"] in (*DONE, "OK"), updatedAt=paper.stamp(now), window=[paper.stamp(a), paper.stamp(b)], attempts=tries)
    if r:
        s.update(receiptCreatedAt=r["createdAt"], receiptDigest=r["digest"], ledgerRecords=len(paper.read(folder / store.LEDGER)), executionSession=r["executionSession"], codeCommit=r["codeCommit"], coverage=r["coverage"], coveragePct=round(r["coverage"]["eightSignals"] / r["coverage"]["universe"] * 100, 1), missing=r["missing"], selection=dict(REPLICA=r["holdings"], COMPANY=(r.get("alternate") or {}).get("lists")))
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(s, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"); store.publish(*where, folder, f"paper: {m} 실행 상태 {s['result']}", pins=pins); return s


def run(work, where, pins=(), tries=2, wait=120, clock=clock, sleep=time.sleep, record=monthly.run):
    now = clock(); go, m = schedule.resolve(None, now)
    if go != "yes":
        k, a, b = next_window(now); return dict(result="NOT_DUE", nextMonth=k, window=[paper.stamp(a), paper.stamp(b)])
    work = Path(work); log, saved = [], False
    for i in range(tries):
        if i:
            sleep(wait)
        now = clock()
        if now >= paper.window(m)[1]:
            break
        with tempfile.TemporaryDirectory() as d:
            try:
                st = Path(d) / "probe"; store.restore(*where, st, pins); saved = receipt_of(st, m) is not None; f = st / f"status/{m}.json"
                if saved and f.exists() and json.loads(f.read_text(encoding="utf-8")).get("siteCurrent"):
                    return dict(json.loads(f.read_text(encoding="utf-8")), result="ALREADY_RECORDED")
            except BaseException as e:
                log.append(dict(at=paper.stamp(now), mode="restore", result="FAILED", error=f"{type(e).__name__}: {e}"[:300])); continue
            mode = "evaluate" if saved else "record"; L = record(mode, work / f"{m}-{now:%Y%m%dT%H%M%S}", Path(d) / "store", None, None, where, None, True, pins)
        log.append(dict(at=L["startedAt"], finishedAt=L.get("finishedAt"), mode=mode, result=L["result"], error=L.get("error"), failedStep=next((s["step"] for s in L["steps"] if s["status"] == "FAILED"), None), codeCommit=L["commit"], ledgerCommit=L.get("receiptSaved")))
        if L["result"] in (*DONE, "OK"):
            break
    try:
        with tempfile.TemporaryDirectory() as d:
            store.restore(*where, Path(d) / "store", pins); return report(Path(d) / "store", m, log, where, pins, clock())
    except BaseException as e:
        return dict(signalMonth=m, result="STATUS_NOT_SAVED", error=f"{type(e).__name__}: {e}"[:300], attempts=log, window=[paper.stamp(x) for x in paper.window(m)])


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--work", default="work"); a.add_argument("--tries", type=int, default=2); a = a.parse_args(argv); c = store.config()
    r = run(a.work, (os.environ.get("TOP5_STORE_REMOTE") or c["remote"], c["branch"], c["path"]), c.get("pins", ()), a.tries)
    end = r.get("window", [None, None])[1]; r["retryUntil"] = end if r["result"] in ("NOT_RECORDED", "STATUS_NOT_SAVED") and end and clock() + timedelta(minutes=15) < datetime.fromisoformat(end.replace("Z", "+00:00")) else None
    print(json.dumps(r, ensure_ascii=False)); return 7 if r["result"] == "BLOCKED_LOW_COVERAGE" else 1 if r["result"] in ("NOT_RECORDED", "STATUS_NOT_SAVED") or r.get("siteCurrent") is False else 0


if __name__ == "__main__":
    sys.exit(main())
