"""판정. protocol.json의 일곱 기준만 쓴다. 뒤쪽 취약성 표는 공개용이며 판정을 바꾸지 않는다."""
import json

import engine as en
import numpy as np
import pandas as pd
import panel
import run_c

OUT = en.HERE / "results"
# 폐쇄로 적혔지만 신탁을 옮기며 시리즈 번호만 바뀐 것으로 보이는 펀드(fund_list.csv의 비고)
RENAMED = {"S000029564", "S000039100", "S000064047", "S000038355"}


def verdict(passed: dict[str, bool]) -> str:
    if not passed["3"] or not passed["5"]:
        return "REJECT"
    return "ADOPT_CANDIDATE" if all(passed.values()) else "INCONCLUSIVE"


def criterion3_variants(c: pd.Series) -> pd.DataFrame:
    raw, _, _, k = run_c.composite(c)
    w, y, use, n0 = k["wide"], k["yahoo"], k["use"], k["n0"]
    alive = set(use[use.status == "ALIVE"].series_id)
    kid = use[use.yahoo_ticker == "KMLM"].series_id.iloc[0]
    w2 = w.copy()
    w2[kid] = y["KMLM"].reindex(w.index).where(w[kid].notna())
    bil = panel.monthly(panel.yahoo("BIL")).pct_change().dropna()
    rows = []
    for name, ww, al, cash in (("규약", w, alive, c), ("이름만 바뀐 4개를 생존으로 셈", w, alive | RENAMED, c), ("KMLM을 Yahoo 수익으로 교체", w2, alive, c), ("현금을 BIL로 교체", w, alive, bil)):
        a = run_c.ew(ww)
        b = 100 * (en.cagr(run_c.ew(ww[[i for i in ww if i in al]])) - en.cagr(a))
        v = raw.copy()
        v[a.index] = a
        v[v.index < n0] -= max(b, 0) / 1200
        r = run_c.excess(v, cash)
        rows.append({"case": name, "haircutPp": b, "excessCagrPp": r["excessCagrPp"], "arithExcessPct": r["arithExcessPct"], "t": r["tArith"], "months": r["months"]})
    x = json.loads((OUT / "c_category_crosscheck.json").read_text())
    rows.append({"case": "2011~2014년을 분류 평균과의 차이로 보정(원문 미확인)", "haircutPp": x["impliedBias2011to2014PpPerYear"], "excessCagrPp": x["criterion3IfCategoryGapUsedPp"]})
    d = pd.DataFrame(rows)
    d["ci95HalfWidthPp"] = 1.96 * (d.arithExcessPct / d.t).abs()
    return d


def main() -> None:
    m = pd.read_csv(OUT / "monthly_main.csv", index_col=0)
    m.index = pd.PeriodIndex(m.index, freq="M")
    s, k = m["sp500"], m["stack"]
    full = en.compare(k, s)
    sub = {f"{a}~{b}": en.compare(en.cut(k, a, b), en.cut(s, a, b))["advantagePp"] for a, b in (("1973-01", "1989-12"), ("1990-01", "2007-12"), ("2008-01", "2026-11"))}
    half = en.compare(en.stack(s, m.gold_excess, m.trend_excess_gross - 0.5 * m.trend_excess_gross.mean()), s)
    c3 = pd.read_csv(OUT / "c_fund_excess.csv").set_index("case").excessCagrPp
    v3 = {"2010-02~2026-11": long_excess(), "2019-07~2026-06": float(c3["N-PORT 전체(폐쇄 포함, 판정 3)"])}
    c4 = pd.read_csv(OUT / "c_real_stack.csv").iloc[0]
    d5 = json.loads((OUT / "d_summary.json").read_text())["criterion5MedianPp"]
    passed = {"1": full["advantagePp"] >= 0.7 and full["t"] >= 2.0, "2": all(v > 0 for v in sub.values()), "3": all(v > 0 for v in v3.values()), "4": float(c4.advantagePp) > 0, "5": d5 >= 0.3,
              "6": full["mddPct"] >= full["benchMddPct"] - 5, "7": half["advantagePp"] > 0}
    vals = {"1": {"advantagePp": full["advantagePp"], "t": full["t"]}, "2": sub, "3": v3, "4": {"advantagePp": float(c4.advantagePp), "t": float(c4.t)}, "5": {"medianPp": d5},
            "6": {"stackMddPct": full["mddPct"], "sp500MddPct": full["benchMddPct"]}, "7": {"advantagePp": half["advantagePp"], "t": half["t"]}}
    crit = en.PROTOCOL["decision"]["criteria"]
    passed = {a: bool(b) for a, b in passed.items()}
    rows = [{"criterion": i, "rule": crit[i], "value": json.dumps({a: round(b, 3) for a, b in vals[i].items()}, ensure_ascii=False), "passed": passed[i]} for i in crit]
    pd.DataFrame(rows).to_csv(OUT / "verdict.csv", index=False)
    fr = criterion3_variants(panel.cash())
    fr.round(3).to_csv(OUT / "c_criterion3_fragility.csv", index=False)
    out = {"verdict": verdict(passed), "passed": passed, "values": vals}
    (OUT / "verdict.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    assert np.isfinite([full["advantagePp"], d5]).all()
    print(json.dumps(out, indent=1, ensure_ascii=False), "\n", fr.round(3).to_string())


def long_excess() -> float:
    """합성 월수익에서 판정 3의 긴 구간 값을 다시 계산한다(반올림 전 값)."""
    f = pd.read_csv(OUT / "c_composite_monthly.csv", index_col=0)
    return 100 * (en.cagr(f.fund_adj) - en.cagr(f.cash))


if __name__ == "__main__":
    main()
