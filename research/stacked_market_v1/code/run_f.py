"""F. 실제 상품의 추적 차이·분배금·조합, 그리고 2019년 이전 추세펀드 합성의 외부 대조."""
import json

import engine as en
import numpy as np
import pandas as pd
import panel

OUT = en.HERE / "results"
TICKERS = en.PROTOCOL["workPackages"]["F"]
# 보수: 발행사 또는 검색으로 확인한 값과 확인 수준
FEES = {"RSST": (0.99, "발행사 홈페이지"), "RSSB": (0.39, "발행사 홈페이지"), "GDE": (0.20, "발행사 페이지의 검색 요약"), "NTSX": (0.20, "발행사 페이지의 검색 요약"), "GLD": (0.40, "언론 검색 요약"),
        "IAU": (0.25, "언론 검색 요약"), "DBMF": (0.85, "언론 검색 요약"), "KMLM": (0.90, "언론 검색 요약, 0.76~0.92로 엇갈림"), "CTA": (0.75, "언론 검색 요약, 0.75~0.78로 엇갈림"), "WTMF": (0.65, "언론 검색 요약")}
ROLE = {"RSST": "주식 100+추세 100", "RSSB": "세계주식 100+미국채 100", "GDE": "미국주식 90+금 90", "NTSX": "미국주식 90+미국채 60", "GLD": "금 현물", "IAU": "금 현물", "DBMF": "추세", "KMLM": "추세", "CTA": "추세", "WTMF": "추세"}
# 웹 검색 요약에 나온 Morningstar 관리선물 분류 연수익. 원문 PDF는 열지 못했다(522)
CATEGORY = {2011: -6.92, 2012: -7.39, 2013: -0.95, 2014: 9.07}


def ret(t: str) -> pd.Series:
    return panel.monthly(panel.yahoo(t)).pct_change().dropna()


def dividends(t: str) -> pd.Series:
    r = json.loads((panel.RAW / "yahoo" / f"{t}.json").read_text())["chart"]["result"][0]
    ev = r.get("events", {}).get("dividends", {})
    return pd.Series([v["amount"] for v in ev.values()], index=pd.DatetimeIndex([pd.to_datetime(v["date"], unit="s") for v in ev.values()]), dtype=float).sort_index()


def main() -> None:
    c = panel.cash()
    f = pd.read_csv(OUT / "c_composite_monthly.csv", index_col=0)
    f.index = pd.PeriodIndex(f.index, freq="M")
    spy, gld, vt = ret("SPY"), ret("GLD"), ret("VT")
    m = pd.read_csv(OUT / "monthly_main.csv", index_col=0)
    m.index = pd.PeriodIndex(m.index, freq="M")
    model_t = m.trend_excess_gross - en.TREND_FEE / 12
    p, _ = panel.build()
    bond_x = p.x_bond
    ref = {"RSST": ("SPY + 추세펀드 합성 초과수익(보정 전)", spy + f.fund_raw - c), "GDE": ("0.9 SPY + 0.9 GLD + (1-1.8) 현금", 0.9 * spy + 0.9 * gld - 0.8 * c),
           "RSSB": ("VT + 10년 국채 초과수익", vt + bond_x), "NTSX": ("0.9 SPY + 0.6 10년 국채 초과 + 0.1 현금", 0.9 * spy + 0.6 * bond_x + 0.1 * c),
           "GLD": ("GC=F 월수익", p.G), "IAU": ("GC=F 월수익", p.G)}
    for t in ("DBMF", "KMLM", "CTA", "WTMF"):
        ref[t] = ("추세펀드 합성(보정 전)", f.fund_raw)
    rows = []
    for t in TICKERS:
        r = ret(t)
        px = panel.monthly(panel.yahoo(t, adjusted=False))
        dv = dividends(t)
        z = pd.concat([r, ref[t][1]], axis=1).dropna()
        a, b = z.iloc[:, 0], z.iloc[:, 1]
        cx = pd.concat([r, spy, c], axis=1).dropna()
        yl = {}
        for y in (2023, 2024, 2025):
            k = px[px.index == pd.Period(f"{y}-12", "M")]
            yl[f"distYield{y}Pct"] = 100 * dv[dv.index.year == y].sum() / k.iloc[0] if len(k) else np.nan
        rows.append({"ticker": t, "role": ROLE[t], "feePct": FEES[t][0], "feeSource": FEES[t][1], "start": str(r.index[0]), "end": str(r.index[-1]), "months": len(r), "cagrPct": 100 * en.cagr(r),
                     "spyCagrSameWindowPct": 100 * en.cagr(cx.iloc[:, 1]), "excessOverCashPp": 100 * (en.cagr(cx.iloc[:, 0]) - en.cagr(cx.iloc[:, 2])), "mddPct": 100 * en.mdd(r), "reference": ref[t][0],
                     "trackingDiffPp": 100 * (en.cagr(a) - en.cagr(b)), "trackingErrorPct": 100 * (a - b).std() * 12**0.5, "corrWithReference": a.corr(b), **yl})
    d = pd.DataFrame(rows)
    d.round(2).to_csv(OUT / "f_products.csv", index=False)

    rsst, gde, dbmf = ret("RSST"), ret("GDE"), ret("DBMF")
    wr, wg = 0.15, 0.15 / 0.9
    combos = {"A: SPY 68.3 + GDE 16.7 + RSST 15": (wr * rsst + wg * gde + (1 - wr - wg) * spy, wr * 0.99 + wg * 0.20 + (1 - wr - wg) * 0.0945, "98.3/15/15"),
              "B: SPY 83.3 + GDE 16.7(추세 없음)": (wg * gde + (1 - wg) * spy, wg * 0.20 + (1 - wg) * 0.0945, "98.3/15/0"),
              "C: SPY 85 + RSST 15(금 없음)": (wr * rsst + (1 - wr) * spy, wr * 0.99 + (1 - wr) * 0.0945, "100/0/15"),
              "D: 레버리지 없음 SPY 70 + GLD 15 + DBMF 15": (0.7 * spy + 0.15 * gld + 0.15 * dbmf, 0.7 * 0.0945 + 0.15 * 0.40 + 0.15 * 0.85, "70/15/15")}
    rows = []
    for k, (r, fee, exp) in combos.items():
        r = r.dropna()
        q = en.compare(r, spy)
        mod = (m.sp500 + 0.15 * (m.gold_excess - (en.FIN + en.GOLD_FEE) / 12) + 0.15 * (model_t - en.FIN / 12)).reindex(r.index)
        zz = pd.concat([r, mod], axis=1).dropna()
        rows.append({"combo": k, "exposure": exp, "weightedFeePct": fee, "productModelGapPp": 100 * (en.cagr(zz.iloc[:, 0]) - en.cagr(zz.iloc[:, 1])), **q})
    e = pd.DataFrame(rows)
    e.round(3).to_csv(OUT / "f_combinations.csv", index=False)

    y = pd.read_csv(OUT / "c_composite_yearly.csv", index_col=0)
    cat = pd.Series(CATEGORY)
    gap = y.fund_raw.reindex(cat.index) - cat
    g = np.prod(1 + y.fund_raw.reindex(cat.index) / 100) ** 0.25 - np.prod(1 + cat / 100) ** 0.25
    raw = f.fund_raw.copy()
    b = json.loads((OUT / "c_summary.json").read_text())["survivorshipBiasPpPerYear"]
    alt = raw.copy()
    alt[(alt.index.year >= 2010) & (alt.index.year <= 2014)] -= g / 12
    alt[(alt.index.year >= 2015) & (alt.index < pd.Period("2019-07", "M"))] -= b / 1200
    z = pd.concat([alt, c], axis=1).dropna()
    st = en.stack(spy, gld - c, alt - c, gold_fee=0, trend_fee=0).dropna()
    chk = {"categoryAnnualPct": CATEGORY, "compositeMinusCategoryPp": {int(k): round(float(v), 2) for k, v in gap.items()}, "impliedBias2011to2014PpPerYear": 100 * g,
           "criterion3IfCategoryGapUsedPp": 100 * (en.cagr(z.iloc[:, 0]) - en.cagr(z.iloc[:, 1])), "criterion4IfCategoryGapUsedPp": en.compare(st, spy)["advantagePp"],
           "note": "성과를 본 뒤 추가한 대조. 규약 밖이라 판정에 쓰지 않음. 분류 평균은 검색 요약의 숫자이며 원문을 열지 못함"}
    (OUT / "c_category_crosscheck.json").write_text(json.dumps(chk, indent=1, ensure_ascii=False) + "\n")
    pd.set_option("display.width", 260)
    print(d.drop(columns=["feeSource", "role"]).round(2).to_string(), "\n", e.round(2).to_string(), "\n", json.dumps(chk, ensure_ascii=False))


if __name__ == "__main__":
    main()
