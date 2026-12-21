"""표준 라이브러리만 쓰는 독립 검산. 엔진 코드를 불러오지 않고 results/*.csv에서 핵심 수치를 다시 계산한 뒤 LOCK 판정표를 적용한다.

python research/kr_structural_edge_v1/verify.py           커밋된 results/decisions.json과도 대조한다. 불일치가 있으면 종료코드 1
python research/kr_structural_edge_v1/verify.py --write   results/decisions.json을 새로 쓴다
"""
from __future__ import annotations

import csv
import json
import random
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = HERE / "results"
TAX = [("2026-01-01", 20), ("2025-01-01", 15), ("2024-01-01", 18), ("2023-01-01", 20), ("2021-01-01", 23), ("2019-06-03", 25), ("0", 30)]
YEARS = 5 + (date(2026, 12, 18) - date(2025, 12, 31)).days / 365
checks = []


def tax(day):
    return next(b for s, b in TAX if day >= s)


def near(name, mine, theirs, tol=1e-6):
    ok = abs(mine - theirs) <= tol * max(1.0, abs(theirs))
    checks.append(ok)
    print("일치" if ok else "불일치", name, round(mine, 4), round(theirs, 4))


def rows(f):
    with open(R / f, encoding="utf-8") as h:
        return list(csv.DictReader(h))


def num(x):
    return float(x) if x not in ("", "nan") else None


def ipo():
    J = json.loads((R / "ipo.json").read_text())
    facts = {r["corp_code"]: r for r in csv.DictReader(open(HERE / "inputs/ipo_facts.csv", encoding="utf-8"))}
    T = [r for r in rows("ipo_outcomes.csv") if r["regime"] == "EQUAL" and r["spac"] == "0" and r["sub_start"] >= "2021-01-01"
         and (r["list_date"] or r["sub_start"]) <= "2026-12-18"]
    pnl, lag, month = {}, {}, {}
    for r in T:
        f = facts[r["corp_code"]]
        q = min(10.0, float(f["eq_q"]) / float(f["sub_n"]))
        keep = 1 - (5.5 + tax(r["list_date"] or r["sub_start"])) / 1e4
        p = num(r["open"]) if r["state"] in ("OK", "LEDGER") else None
        offer = float(f["offer_price"])
        pnl[r["corp_code"]] = None if p is None else q * (p * keep - offer) - 2000
        g = p or num(r["lag_open"]) or (num(r["open"]) if r["state"] == "OFFTICK" else None)
        lag[r["corp_code"]] = None if g is None else q * (g * keep - offer) - 2000
        month[r["corp_code"]] = r["sub_start"][:7]

    def total(v, ids=None):
        by = defaultdict(list)
        for k in ids or v:
            if v[k] is not None:
                by[month[k][:4]].append(v[k])
        n = defaultdict(int)
        for k in v:
            n[month[k][:4]] += 1
        return sum(sum(by[y]) / len(by[y]) * n[y] for y in n) / YEARS, {y: sum(by[y]) / len(by[y]) * n[y] for y in n}

    A = J["A1_equal_account"]
    t, by = total(pnl)
    near("A1 주 추정(원/년)", t, A["primary"]["annualKrw"])
    for y in by:
        near(f"A1 {y}", by[y], A["primary"]["byYearKrw"][y])
    near("A1 대안① 첫 Yahoo 시가", total(lag)[0], A["missing_lagged_first_yahoo_open"]["annualKrw"])
    near("A1 대안② 손익 0", total({k: v or 0.0 for k, v in pnl.items()})[0], A["missing_zero"]["annualKrw"])
    # 다른 난수기로 구간을 다시 만든다. 하한 부호와 대략적 위치만 비교한다.
    rng, cl = random.Random(7), defaultdict(list)
    for k, m in month.items():
        cl[m].append(k)
    yrs = defaultdict(list)
    for m in cl:
        yrs[m[:4]].append(m)
    d = []
    for _ in range(2000):
        ids = [k for y in yrs for m in rng.choices(yrs[y], k=len(yrs[y])) for k in cl[m]]
        d.append(total(pnl, ids)[0])
    d.sort()
    lo = d[int(0.00625 * len(d))]
    near("A1 98.75% 하한(별도 난수, 허용 10%)", lo, A["primary"]["ciPrimaryKrw"][0], 0.10)
    P = J["A2_proportional_1e8"]["primary_band_top"]
    near("A2 연 초과수익(%)", sum(float(r["prop_pnl"]) for r in rows("ipo_outcomes.csv") if num(r["prop_pnl"]) is not None) / YEARS / 1e8 * 100, P["annualExcessPctOfCapital"])
    miss = [k for k, v in pnl.items() if v is None]
    base = sum(v for v in pnl.values() if v is not None)
    extra = {"missingIpos": len(miss), "breakEvenMissingPnlKrwPerIpo": round(-base / len(miss), 2),
             "measuredP10PnlKrw": round(J["A1_per_ipo"]["pnlKrw"]["p10"], 2)}
    g1 = {"연 50만원 이상": A["primary"]["annualKrw"] >= 5e5, "98.75% 하한 > 0": A["primary"]["ciPrimaryKrw"][0] > 0,
          "매년 > 0": all(v > 0 for v in A["primary"]["byYearKrw"].values()),
          "대안① 95% 하한 > 0": A["missing_lagged_first_yahoo_open"]["ci95Krw"][0] > 0, "대안② 95% 하한 > 0": A["missing_zero"]["ci95Krw"][0] > 0,
          "상위 10건 제외 > 0": A["exclude_top10_ipos_as_zero"]["annualKrw"] > 0,
          "시가 -5%·수수료 5,000원 > 0": A["stress_open_minus5pct_fee5000"]["annualKrw"] > 0}
    g2 = {"연 +1.0%p 이상": P["annualExcessPctOfCapital"] >= 1, "98.75% 하한 > 0": P["ciPrimaryPct"][0] > 0,
          "매년 > 0": all(v > 0 for v in P["byYearPct"].values()),
          "종가 매도 > 0": J["A2_proportional_1e8"]["exit_at_close"]["annualExcessPctOfCapital"] > 0}
    return g1, A["primary"]["ciPrimaryKrw"], g2, P["ciPrimaryPct"], extra


def pairs():
    J = json.loads((R / "pairs.json").read_text())
    kr, fx = rows("pair_months_kr.csv"), rows("pair_months_foreign.csv")

    def annual(rs, f):
        m = defaultdict(lambda: defaultdict(list))
        for r in rs:
            m[r["signal"][:7]][r["issuer"]].append(f(r))
        s = [sum(sum(v) / len(v) for v in i.values()) / len(i) for i in m.values()]
        return sum(s) / len(s) * 1200

    diff = lambda r: float(r["rp"]) - float(r["rc"])
    rev = lambda r: (float(r["w"]) - 0.5) * diff(r) - float(r["cost"])
    s1 = [r for r in kr if r["signal"] >= "2013-01-01"]
    s2 = [r for r in kr if "2005-10-01" <= r["signal"] <= "2012-12-31"]
    B1, B2, S = J["B1_REV_minus_5050"], J["B2_pref_minus_common"], J["sensitivity"]
    for n, rs in (("S1_KR_2013_2026", s1), ("S2_KR_2005_2012", s2), ("S3_foreign", fx)):
        near(f"B1 {n}(%/년)", annual(rs, rev), B1[n]["annualPct"], 1e-4)
        near(f"B2 {n}(%/년)", annual(rs, diff), B2[n]["annualPct"], 1e-4)
    a, b = B1["S1_KR_2013_2026"], B2["S1_KR_2013_2026"]
    sign = lambda x, y: x * y > 0
    g1 = {"98.75% 하한 > 0": a["ciPrimaryPct"][0] > 0, "S2 부호 같음": sign(a["annualPct"], B1["S2_KR_2005_2012"]["annualPct"]),
          "S3 부호 같음": sign(a["annualPct"], B1["S3_foreign"]["annualPct"]), "비용 2배 > 0": S["cost_x2"]["annualPct"] > 0,
          "5세션 지연 > 0": S["delay_5_sessions"]["annualPct"] > 0, "최대 도움 발행사 제외 > 0": a["excludeMostHelpfulIssuerPct"] > 0,
          "한 발행사 기여 < 50%": abs(a["largestAbsIssuerSharePct"]) < 50, "위약 p < 0.05": S["placebo_rotation"]["pOneSided"] < 0.05}
    g2 = {"98.75% 하한 > 0": b["ciPrimaryPct"][0] > 0, "S2 부호 같음": sign(b["annualPct"], B2["S2_KR_2005_2012"]["annualPct"]),
          "S3 부호 같음": sign(b["annualPct"], B2["S3_foreign"]["annualPct"]),
          "전후반 부호 같음": sign(S["B2_2013_2019"]["annualPct"], S["B2_2020_2026"]["annualPct"]),
          "최대 도움 발행사 제외 > 0": b["excludeMostHelpfulIssuerPct"] > 0, "한 발행사 기여 < 50%": abs(b["largestAbsIssuerSharePct"]) < 50}
    return g1, a["ciPrimaryPct"], g2, b["ciPrimaryPct"]


def verdict(gates, ci):
    return "REFUTED" if ci[1] < 0 else "NOT_SUPPORTED" if ci[0] <= 0 else "CANDIDATE" if all(gates.values()) else "HOLD"


def main():
    a1, c1, a2, c2, extra = ipo()
    b1, d1, b2, d2 = pairs()
    out = {k: {"verdict": verdict(g, c), "gates": g} for k, g, c in (("A1", a1, c1), ("A2", a2, c2), ("B1", b1, d1), ("B2", b2, d2))}
    out["A1"]["missingBreakEven"] = extra
    out["promotionEligible"] = False
    if "--write" in sys.argv[1:]:
        (R / "decisions.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    checks.append(json.loads((R / "decisions.json").read_text(encoding="utf-8")) == out)
    print("일치" if checks[-1] else "불일치", "커밋된 decisions.json")
    print({k: v["verdict"] for k, v in out.items() if isinstance(v, dict)}, extra)
    print(f"검산 {sum(checks)}/{len(checks)} 일치")
    return 0 if all(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
