"""결과를 본 뒤 추가한 서술 통계. 판정에 쓰지 않는다. results/*.csv만 읽는다.

python research/kr_structural_edge_v1/supplement.py   → results/supplement.json
"""
from __future__ import annotations

import csv
import json
import statistics as st
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(p):
    with open(HERE / p, encoding="utf-8") as h:
        return list(csv.DictReader(h))


def main():
    facts = {r["corp_code"]: r for r in read("inputs/ipo_facts.csv")}
    main_ = [r for r in read("results/ipo_outcomes.csv") if r["regime"] == "EQUAL" and r["spac"] == "0" and r["sub_start"] >= "2021-01-01"
             and (r["list_date"] or r["sub_start"]) <= "2026-12-18"]
    locked = {}
    for r in main_:
        f = facts[r["corp_code"]]
        a, b = date.fromisoformat(f["sub_end"]), date.fromisoformat(f["pay_date"])
        while a < b:
            locked[a] = locked.get(a, 0) + 10 * float(f["offer_price"]) * 0.5
            a += timedelta(1)
    ok = [r for r in main_ if r["equal_pnl"]]
    pnl = [float(r["equal_pnl"]) for r in ok]
    m, s = st.mean(pnl), st.stdev(pnl)
    full = [r for r in ok if float(r["eq_shares"]) >= 10]
    part = [r for r in ok if float(r["eq_shares"]) < 10]
    days = sorted(locked.values())
    prop = {r["corp"]: float(r["prop_pnl"]) for r in main_ if r["prop_pnl"]}
    top = max(prop, key=prop.get)
    years = 5 + (date(2026, 12, 18) - date(2025, 12, 31)).days / 365
    out = {
        "note": "결과를 본 뒤 계산한 서술 통계. 판정에 쓰지 않음",
        "ipoPerYear": len(main_) / years,
        "medianDeposit10SharesKrw": st.median(10 * float(facts[r["corp_code"]]["offer_price"]) * 0.5 for r in main_),
        "peakLockedDepositKrw": days[-1], "p95LockedDepositKrw_onLockedDays": days[int(0.95 * len(days))],
        "peakLockedDepositExcludingOver1mKrw": max(v for v in days if v < 1e6),
        "pnlSdPerIpoKrw": s, "iposForHalfWidthEqualToMean": (1.96 * s / m) ** 2,
        "fullyAllotted": {"n": len(full), "meanOpenReturn": st.mean(float(r["open_ret"]) for r in full), "meanPnlKrw": st.mean(float(r["equal_pnl"]) for r in full)},
        "partlyAllotted": {"n": len(part), "meanOpenReturn": st.mean(float(r["open_ret"]) for r in part), "meanPnlKrw": st.mean(float(r["equal_pnl"]) for r in part)},
        "A2_topIpo": {"corp": top, "pnlKrw": prop[top], "annualPctWithoutIt": (sum(prop.values()) - prop[top]) / years / 1e6},
    }
    out = json.loads(json.dumps(out), parse_float=lambda x: round(float(x), 6))      # 파이썬 버전별 합산 오차를 없앤다
    (HERE / "results/supplement.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
