"""키가 있는 환경에서만 실행: 미수집 26개사와 결손 재무상태표를 격리 폴더에 다시 받아 SEC 원문 보완본과 값으로 대조한다.

기존 원장은 읽지도 쓰지도 않는다. 재조회로 받은 값은 관측 시각부터만 유효한 별도 자료다.
사용: repair.py --repo <Investment 체크아웃> --out <격리 폴더> --scope 31|all [--run]
"""
import argparse
import gzip
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect                                 # noqa: E402

HERE = Path(__file__).resolve().parent
MISSING = ("FCNCA BSY PINS MANH LOGI LAMR DT FIVE PTGX SNAP ONTO ENTG AEIS AMKR RMBS CLS NXT TTMI ASTS DOCN CRDO FN RBLX NET ZS AVAV").split()
FIVE = "LW MSFT LRCX KLAC SMCI".split()


def rows(folder):
    return [json.loads(x) for p in sorted(Path(folder).glob("finnhub-*.jsonl.gz")) for x in gzip.open(p)]


def supplement():
    return {r["accession"]: r for r in map(json.loads, gzip.open(HERE / "data/bs_supplement_sec.jsonl.gz"))}


def compare(served, sec):
    """재조회 결과와 SEC 원문 보완본을 접수번호·계정별로 대조"""
    got = {r["accession"]: r for r in served}; out = []
    for acc, s in sorted(sec.items()):
        f = got.get(acc); o = dict(accession=acc, ticker=s["ticker"], form=s["form"], periodEnd=s["periodEnd"])
        if f is None:
            out.append({**o, "status": "NOT_RETURNED"}); continue
        b = {str(e["concept"]).split("_")[-1]: e["value"] for e in (f["statements"].get("bs") or []) if isinstance(e.get("value"), (int, float))}; t = {e["concept"].split("_")[-1]: e["value"] for e in s["statements"]["bs"]}
        if not b:
            out.append({**o, "status": "RETURNED_WITHOUT_BALANCE_SHEET"}); continue
        k = [x for x in b if x in t]; same = sum(abs(b[x] - t[x]) <= max(1, 1e-6 * abs(t[x])) for x in k); a, le = b.get("Assets"), b.get("LiabilitiesAndStockholdersEquity")
        out.append({**o, "status": "RESTORED", "commonItems": len(k), "sameValue": same, "assetsEqualLiabilitiesAndEquity": None if a is None or le is None else abs(a - le) <= max(1, 1e-6 * abs(a)), "observedAt": f.get("collectedAt")})
    return pd.DataFrame(out)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__); a.add_argument("--repo", default="."); a.add_argument("--out", required=True); a.add_argument("--scope", choices=["31", "all"], default="31"); a.add_argument("--through", default="2026-12-24"); a.add_argument("--run", action="store_true"); a = a.parse_args(argv)
    sec = supplement(); sec = {k: v for k, v in sec.items() if v["filedDate"] >= "2026-01-01" and (a.scope == "all" or v["ticker"] in FIVE)}; names = sorted({v["ticker"] for v in sec.values()}); calls = len(MISSING) * 10 + len(names) * 2
    print(f"계획: 신규 {len(MISSING)}종목(2020년부터), 재조회 {len(names)}종목 {len(sec)}건(2026년분), 약 {calls}회 호출, 약 {calls * 1.6 / 60:.0f}분")
    if not a.run:
        return 0
    out = Path(a.out); s1 = collect.finnhub_gap(a.repo, out / "missing", MISSING, a.through, 2020, 400); print("신규", s1)
    if s1 == "KEY_NOT_INJECTED":
        print("키 미주입 — 호출하지 않았다"); return 4
    s2 = collect.finnhub_gap(a.repo, out / "repair", names, a.through, 2026, 1200); print("재조회", s2); m = rows(out / "missing"); got = {r["ticker"] for r in m}
    pd.DataFrame([dict(ticker=t, filings=sum(r["ticker"] == t for r in m), withBalanceSheet=sum(r["ticker"] == t and bool(r["statements"].get("bs")) for r in m), status="SERVED" if t in got else "NO_RECORDS") for t in MISSING]).to_csv(out / "missing26.csv", index=False, encoding="utf-8-sig")
    c = compare(rows(out / "repair"), sec); c.to_csv(out / "repair_vs_sec.csv", index=False, encoding="utf-8-sig"); print(c.status.value_counts().to_dict()); return 0


if __name__ == "__main__":
    sys.exit(main())
