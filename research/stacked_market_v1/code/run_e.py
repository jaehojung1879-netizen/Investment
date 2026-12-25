"""E. 최악 상황, 조달금리, 단순 레버리지 비교."""
import json

import engine as en
import numpy as np
import pandas as pd

OUT = en.HERE / "results"


def load(name: str) -> pd.DataFrame:
    d = pd.read_csv(OUT / name, index_col=0)
    d.index = pd.PeriodIndex(d.index, freq="M")
    return d


def lever(s: pd.Series, c: pd.Series, k: float) -> pd.Series:
    return s + (k - 1) * (s - c - en.FIN / 12)


def solve(f, lo: float = 1.0, hi: float = 2.0) -> float:
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) < 0 else (lo, mid)
    return (lo + hi) / 2


def leverage_rows(r: pd.Series, s: pd.Series, c: pd.Series, tag: str) -> list[dict]:
    kv = solve(lambda k: lever(s, c, k).std() - r.std())
    km = solve(lambda k: en.mdd(r) - en.mdd(lever(s, c, k)))
    out = []
    for nm, k in (("변동성 같은 S&P500 레버리지", kv), ("낙폭 같은 S&P500 레버리지", km), ("S&P500 130% 레버리지", 1.3)):
        x = lever(s, c, k)
        q = en.compare(r, x)
        out.append({"window": tag, "case": nm, "multiple": k, "leverCagrPct": q["benchCagrPct"], "leverMddPct": q["benchMddPct"], "leverVolPct": q["benchVolPct"],
                    "stackCagrPct": q["cagrPct"], "stackMddPct": q["mddPct"], "stackVolPct": q["volPct"], "stackMinusLeverPp": q["advantagePp"], "t": q["t"]})
    return out


def total(x: pd.Series) -> float:
    return 100 * ((1 + x).prod() - 1)


def main() -> None:
    m = load("monthly_main.csv")
    m = m[m.index >= pd.Period("1973-01", "M")].rename(columns={"stack": "mix"})
    f = load("c_composite_monthly.csv")
    m["gold"] = m.gold_excess + m.cash
    m["fund_x"] = (f.fund_adj - f.cash).reindex(m.index)
    m["realish"] = en.stack(m.sp500, m.gold_excess, m.fund_x, trend_fee=0)
    nav = (1 + m.sp500).cumprod()
    # 2024-12 이후 S&P500 월말 최대 하락 구간
    w = nav[nav.index >= pd.Period("2024-11", "M")]
    dd = w / w.cummax() - 1
    low = dd.idxmin()
    peak = w[:low].idxmax()
    ep = {"2008년": ("2008-01", "2008-12"), "2007-11~2009-02(고점~저점)": ("2007-11", "2009-02"), "2020년": ("2020-01", "2020-12"), "2020-01~2020-03": ("2020-01", "2020-03"),
          "2022년": ("2022-01", "2022-12"), "1973-01~1974-09": ("1973-01", "1974-09"), "2000-09~2002-09": ("2000-09", "2002-09"),
          f"최근 급락 {peak + 1}~{low}": (str(peak + 1), str(low)), "2018-02~2018-12": ("2018-02", "2018-12")}
    rows = []
    for k, (a, b) in ep.items():
        z = en.cut(m, a, b)
        rows.append({"episode": k, "sp500Pct": total(z.sp500), "stackPct": total(z.mix), "diffPp": total(z.mix) - total(z.sp500), "goldPct": total(z.gold), "trendExcessPct": total(z.trend_excess_gross - en.TREND_FEE / 12),
                     "stackMddPct": 100 * en.mdd(z.mix), "sp500MddPct": 100 * en.mdd(z.sp500), "fundExcessPct": total(z.fund_x) if z.fund_x.notna().all() else np.nan,
                     "stackWithFundsPct": total(z.realish) if z.fund_x.notna().all() else np.nan})
    e1 = pd.DataFrame(rows)
    e1.round(2).to_csv(OUT / "e_episodes.csv", index=False)
    t = m[(m.sp500 < 0) & (m.gold < 0) & (m.trend_excess_gross < 0)]
    d = 100 * (t.mix - t.sp500)
    joint = {"months": len(t), "sharePct": 100 * len(t) / len(m), "sharesOfSpDownMonthsPct": 100 * len(t) / int((m.sp500 < 0).sum()), "meanSp500Pct": 100 * t.sp500.mean(), "meanStackPct": 100 * t.mix.mean(),
             "meanDiffPp": d.mean(), "worstDiffPp": d.min(), "worstDiffMonth": str(d.idxmin()), "worstStackMonth": str(t.mix.idxmin()), "worstStackPct": 100 * t.mix.min()}
    t.assign(diffPp=d).round(4).to_csv(OUT / "e_joint_down_months.csv", index_label="month")
    reg = []
    for add in (0, 0.01, 0.02, 0.03):
        r = en.stack(m.sp500, m.gold_excess, m.trend_excess_gross, fin=en.FIN + add)
        reg.append({"case": f"조달비용 +{add:.0%}p", **en.compare(r, m.sp500)})
    hi = m.cash.shift(0) * 12 >= 0.05
    for nm, q in (("현금금리 5% 이상인 달", hi), ("현금금리 5% 미만인 달", ~hi), ("현금금리 2% 미만인 달", m.cash * 12 < 0.02)):
        reg.append({"case": nm, **en.compare(m.mix[q], m.sp500[q])})
    e2 = pd.DataFrame(reg)
    e2.round(3).to_csv(OUT / "e_financing.csv", index=False)
    lv = leverage_rows(m.mix, m.sp500, m.cash, "1973-01~2026-11 모형")
    z = m[m.fund_x.notna()]
    lv += leverage_rows(z.realish, z.sp500, z.cash, "2010-02~2026-11 실제 추세펀드(보정 후)")
    e3 = pd.DataFrame(lv)
    e3.round(3).to_csv(OUT / "e_leverage.csv", index=False)
    lr = np.log1p(m.mix) - np.log1p(m.sp500)
    cum = lr.cumsum()
    rdd = cum - cum.cummax().clip(lower=0)
    under = rdd < 0
    run = under.groupby((~under).cumsum()).sum()
    roll = {f"{y}y": {"min": 100 * float((np.exp(lr.rolling(12 * y).mean() * 12) - 1).min()), "sharePositive": float((lr.rolling(12 * y).sum().dropna() > 0).mean())} for y in (1, 3, 5, 10, 20)}
    summ = {"jointDown": joint, "relativeMaxDrawdownPct": 100 * float(np.exp(rdd.min()) - 1), "relativeTrough": str(rdd.idxmin()), "longestMonthsBelowRelativePeak": int(run.max()),
            "rollingLogDiffAnnualPct": roll, "corrTrendSp500": float(m.trend_excess_gross.corr(m.sp500)), "corrGoldSp500": float(m.gold_excess.corr(m.sp500)), "corrGoldTrend": float(m.gold_excess.corr(m.trend_excess_gross))}
    (OUT / "e_summary.json").write_text(json.dumps(summ, indent=1, ensure_ascii=False, default=float) + "\n")
    pd.set_option("display.width", 250)
    print(e1.round(1).to_string(), "\n", e2.round(2).to_string(), "\n", e3.round(2).to_string(), "\n", json.dumps(summ, ensure_ascii=False, default=float))


if __name__ == "__main__":
    main()
