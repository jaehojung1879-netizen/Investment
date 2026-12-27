"""월 1회 실행기. 한 단계라도 실패하면 0이 아닌 코드로 끝나고, 실행 기록에 어느 단계에서 멈췄는지 남긴다.

record  : 원장 복원 -> 가격 -> 재무 -> 명단(두 시총 경로) -> 점수 이후 공시 -> 영수증 -> 평가 -> 사이트 자료 -> 원격 저장
preview : 영수증과 원격 저장만 뺀다. 아무 때나 돌릴 수 있고 원장은 바뀌지 않는다
evaluate: 새 명단 없이 원장의 성과와 사이트 자료만 갱신한다
기록 가능 시각이 아니면 record는 자료를 받기 전에 멈춘다. 지난 달을 나중에 채우는 방법은 없다.
"""
import argparse
import json
import os
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import collect                                 # noqa: E402
import events                                  # noqa: E402
import paper                                   # noqa: E402
import run_month                               # noqa: E402
import schedule                                # noqa: E402
import site_payload                            # noqa: E402
import store                                   # noqa: E402


def commit():
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=HERE, capture_output=True, text=True); d = subprocess.run(["git", "status", "--porcelain", "--", str(HERE)], cwd=HERE, capture_output=True, text=True)
    return r.stdout.strip() + ("+uncommitted" if d.stdout.strip() else "") if r.returncode == 0 else None


def py(script, *a):
    r = subprocess.run([sys.executable, str(HERE / script), *map(str, a)])
    if r.returncode:
        raise SystemExit(f"{script} 종료 코드 {r.returncode}")


def facts(work, month):
    """그 달 상위 1,000종목 기업만 SEC에서 받는다. SEC가 막힌 환경이면 멈춘다(부분 자료로 순위를 만들지 않는다)"""
    ok, s = collect.sec_reachable()
    if not ok:
        raise SystemExit(f"SEC 접근 불가({s}). 이 환경에서는 기준 충족률 90%를 채울 재무 자료가 없다")
    u = run_month.universe(pd.read_parquet(work / "prices/px.parquet"), pd.read_csv(HERE / "data/universe_map.csv", dtype={"sic": str}), month); c = sorted({int(x) for x in u.cik.dropna()}); (work / "ciks.txt").write_text(" ".join(map(str, c)), encoding="utf-8")
    S = collect.sec(c, work / "cf"); bad = {k: v for k, v in S.items() if v not in ("SERVED", "HTTP_404")}
    if bad:
        raise SystemExit(f"SEC 재무 수신 실패 {len(bad)}건: {dict(list(bad.items())[:5])}")
    py("facts_sec.py", work / "cf", work / "facts", work / "ciks.txt"); py("facts_foreign.py", work / "cf", work / "facts", HERE / "data/foreign_ciks.txt"); return dict(companies=len(c), notFound=sum(v == "HTTP_404" for v in S.values()))


def ranking(out, month):
    d = pd.read_csv(out / f"ranking_{month}.csv", encoding="utf-8-sig").set_index("ticker"); return {t: dict(rank=None if r["rank"] != r["rank"] else int(r["rank"]), excluded=None if r.excluded != r.excluded else r.excluded) for t, r in d.iterrows()}, d


def run(mode, work, folder, month=None, now=None, remote=None, sector=None, publish=True, pins=()):
    fixed_now = now is not None; now = now or datetime.now(timezone.utc); work, folder = Path(work), Path(folder); work.mkdir(parents=True, exist_ok=True); L = dict(schema="top5-run-1", mode=mode, startedAt=paper.stamp(now), commit=commit(), steps=[], result=None); ledger = folder / store.LEDGER

    def step(name, f):
        try:
            r = f(); L["steps"].append(dict(step=name, status="OK", detail=r if isinstance(r, (dict, str, int)) and len(str(r)) < 600 else None)); return r
        except BaseException as e:
            L["steps"].append(dict(step=name, status="FAILED", error=f"{type(e).__name__}: {e}"[:400])); L["result"] = "FAILED"; raise
    try:
        if mode == "record":
            go, m = schedule.resolve(month, now)
            a, b = paper.window(m)
            if go != "yes" or not a <= now < b:
                raise SystemExit(f"기록 가능 시각이 아니다. {m} 기록 구간은 {a:%Y-%m-%d %H:%M}~{b:%Y-%m-%d %H:%M} UTC다")
            asof = paper.last_session(m)
        else:
            asof = paper.closed_through(now) if not month else min(paper.last_session(int(month)), paper.closed_through(now)); m = int(month) if month else asof.year * 100 + asof.month
        if remote:
            step("restore", lambda: store.restore(*remote, folder, pins))
        step("ledger", lambda: dict(records=len(paper.read(ledger))))
        if mode == "record" and any(r.get("signalMonth") == m for r in paper.read(ledger)):
            raise SystemExit(f"{m} 영수증이 이미 있다")
        out, lst = work / "out", None; out.mkdir(exist_ok=True)
        if mode != "evaluate":
            tick = pd.read_csv(HERE / "data/universe_map.csv").ticker.tolist()

            def get_prices():
                S = collect.prices(tick, work / "prices"); lost = {k: v for k, v in S.items() if v != "SERVED"}; (work / "price_missing.json").write_text(json.dumps(lost), encoding="utf-8"); retry = {k: v for k, v in lost.items() if v not in ("HTTP_404", "HTTP_400", "PARSE_ERROR")}
                if retry:      # 일시 오류로 빠진 종목이 있으면 유니버스가 달라질 수 있다. 없는 종목(404)과 구분한다
                    raise SystemExit(f"가격 일시 오류 {len(retry)}건: {dict(list(retry.items())[:5])}")
                return dict(served=len(S) - len(lost), requested=len(tick), notServed=sorted(lost))
            step("prices", get_prices); step("facts", lambda: facts(work, m))
            sec = Path(sector) if sector else HERE / f"data/sector_{m // 100}.csv"
            if not sec.exists():      # 연 1회 규칙이다. 그해에 확정한 분류가 원장에 있으면 다시 계산하지 않는다(임시 분류는 제외)
                sec = min((folder / "runs").glob(f"*/sector_{m // 100}.csv"), default=sec)
            if not sec.exists():
                def classify():
                    collect.french(work / "french"); py("sector.py", "--prices", work / "prices", "--ff12", work / "french/ff12.zip", "--ff3", work / "french/ff3.zip", "--year", m // 100, "--out", work / f"sector_{m // 100}.csv"); return str(sorted(work.glob(f"sector_{m // 100}*.csv"))[0])
                sec = Path(step("sector", classify))
            step("rank", lambda: run_month.main(["--prices", str(work / "prices"), "--facts", str(work / "facts"), "--month", str(m), "--asof", str(asof), "--sector", str(sec), "--out", str(out)])); lst = json.loads((out / f"list_{m}.json").read_text(encoding="utf-8"))
            ev = None
            if lst["lists"]:
                ev = step("events", lambda: events.collect_events(lst)); (out / "events.json").write_text(json.dumps(ev, ensure_ascii=False), encoding="utf-8")
                step("check", lambda: paper.check_list(lst))
            if mode == "record":
                R, table = ranking(out, m); miss = dict(noFacts=int((table.signals == 0).sum()), fewerThan8=int((table.signals < 8).sum()), companies=sorted(table.index[table.signals < 8]), priceNotServed=sorted(json.loads((work / "price_missing.json").read_text(encoding="utf-8"))) if (work / "price_missing.json").exists() else None, stalePrice=lst["coverage"].get("staleOrMissingPrice"), eventsFailed=(ev or {}).get("failed"))
                r = step("receipt", lambda: paper.receipt(lst, ledger, now if fixed_now else datetime.now(timezone.utc), dict(ranking=R, inputs=lst["inputs"], commit=L["commit"], alternate=dict(basis="COMPANY", lists=lst["companyBasisLists"]), missing=miss))["digest"]); L["receipt"] = r
                keep = folder / "runs" / str(m); keep.mkdir(parents=True, exist_ok=True); table.drop(columns=["price"]).to_csv(keep / "ranking.csv.gz", compression=dict(method="gzip", mtime=0)); (keep / "list.json").write_text(json.dumps(lst, ensure_ascii=False, indent=1), encoding="utf-8"); (keep / "events.json").write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
                if not str(sec).startswith(str(HERE)):
                    (keep / sec.name).write_bytes(sec.read_bytes())
                if remote and publish:      # 뒤의 화면 자료 단계가 실패해도 기한이 있는 영수증은 먼저 남긴다
                    L["receiptSaved"] = step("save_receipt", lambda: store.publish(*remote, folder, f"paper: {m} 영수증", pins=pins))["commit"]
        else:
            last = max((folder / "runs").glob("*/list.json"), default=None)
            if last is None:
                raise SystemExit("평가할 월별 기록이 없다")
            lst = json.loads(last.read_text(encoding="utf-8")); ev = json.loads((last.parent / "events.json").read_text(encoding="utf-8")); step("events", lambda: ev.update(events.collect_events(lst)) if lst["lists"] else None)

        def prices_daily():
            r = collect.daily(ledger, work / "daily.parquet")
            if r["failed"]:
                raise SystemExit(f"일별 가격 수신 실패: {r['failed']}")
            return r
        step("daily", prices_daily); prev = json.loads((HERE / "data/previous_list_20261224.json").read_text(encoding="utf-8")); ext = folder / "extensions"; site = folder / "site" if mode != "preview" else work / "site"
        step("site", lambda: site_payload.write(site_payload.build(lst, ledger, pd.read_parquet(work / "daily.parquet"), ev, prev, ext if ext.exists() else None, now), ledger, site))
        L["result"] = "BLOCKED_LOW_COVERAGE" if lst["status"] != "APPROXIMATE" else "RECORDED" if mode == "record" else "OK"
    except BaseException as e:
        L["result"] = "RECORDED_SITE_STALE" if L.get("receiptSaved") else "FAILED"; L["error"] = f"{type(e).__name__}: {e}"[:400]
        if not isinstance(e, SystemExit):
            traceback.print_exc()
    L["finishedAt"] = paper.stamp(datetime.now(timezone.utc)); (work / "run.json").write_text(json.dumps(L, ensure_ascii=False, indent=1), encoding="utf-8")
    if mode != "preview" and L["result"] not in ("FAILED", "RECORDED_SITE_STALE"):
        with (folder / "runs.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(L, ensure_ascii=False) + "\n")
        if remote and publish:
            try:
                L["publish"] = store.publish(*remote, folder, f"paper: {lst['signalMonth']} {mode}", pins=pins)
            except BaseException as e:      # 원격 저장에 실패한 기록은 성공이 아니다
                L.update(result="RECORDED_SITE_STALE" if L.get("receiptSaved") else "FAILED", error=f"원격 저장 실패: {e}"[:400])
        (work / "run.json").write_text(json.dumps(L, ensure_ascii=False, indent=1), encoding="utf-8")
    return L


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("mode", choices=["record", "preview", "evaluate"]); a.add_argument("--work", default="work"); a.add_argument("--store", default="store"); a.add_argument("--month"); a.add_argument("--sector"); a.add_argument("--local-only", action="store_true", help="원격 복원·저장 없이(시험용)"); a.add_argument("--no-publish", action="store_true", help="복원만 하고 저장은 하지 않는다"); a = a.parse_args(argv); c = store.config()
    L = run(a.mode, a.work, a.store, a.month, None, None if a.local_only else (os.environ.get("TOP5_STORE_REMOTE") or c["remote"], c["branch"], c["path"]), a.sector, not a.no_publish, c.get("pins", ()))
    print(json.dumps({k: v for k, v in L.items() if k != "steps"}, ensure_ascii=False)); print(*(f"{s['step']}: {s['status']} {s.get('error') or s.get('detail') or ''}" for s in L["steps"]), sep="\n"); return 0 if L["result"] in ("OK", "RECORDED") else 7 if L["result"] == "BLOCKED_LOW_COVERAGE" else 1


if __name__ == "__main__":
    sys.exit(main())
