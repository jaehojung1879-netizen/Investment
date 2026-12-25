"""A. 예비 결과 재현과 규약에 적은 민감도."""
import json

import engine as en
import numpy as np
import pandas as pd
import panel

OUT = en.HERE / "results"
P0, P1 = "1973-01", "2026-11"


def main() -> None:
    p, checks = panel.build()
    x = p[[f"x_{a}" for a in en.ASSETS]].rename(columns=lambda c: c[2:])
    x = x[x.index >= pd.Period("1962-01", "M")]
    t, w = en.trend(x)
    s, g, c = p["S"], p["x_gold"], p["C"]
    r = en.stack(s, g, t)
    pd.DataFrame({"sp500": s, "cash": c, "gold_excess": g, "trend_excess_gross": t, "stack": r}).loc[pd.Period(P0, "M"):].round(8).to_csv(
        OUT / "monthly_main.csv", index_label="month")
    rows = []

    def add(name: str, rr: pd.Series, a: str = P0, b: str = P1) -> None:
        rows.append({"case": name, **en.compare(en.cut(rr, a, b), en.cut(s, a, b))})

    add("주 구성 전체", r)
    add("예비 기간 1973~2025", r, P0, "2025-12")
    add("예비 기간 2010-02~2026-11(모형)", r, "2010-02")
    for a, b in (("1973-01", "1989-12"), ("1990-01", "2007-12"), ("2008-01", P1)):
        add(f"구간 {a}~{b}", r, a, b)
    for a in range(1973, 2026, 10):
        add(f"10년 {a}~", r, f"{a}-01", f"{min(a + 9, 2026)}-{'11' if a + 9 > 2026 else '12'}")
    tm = en.cut(t, P0, P1).mean()
    half = t - 0.5 * tm
    add("추세 평균 절반(판정 7)", en.stack(s, g, half))
    add("추세 평균 0", en.stack(s, g, t - tm))
    gm = en.cut(g, P0, P1).mean()
    add("금 초과수익 0", en.stack(s, g - gm, t))
    add("금 0 + 추세 절반", en.stack(s, g - gm, half))
    add("금만", en.stack(s, g, None))
    add("추세만", en.stack(s, None, t))
    add("연 1회 복원", en.stack_annual_reset(en.cut(s, P0, P1), en.cut(g, P0, P1), en.cut(t, P0, P1)))
    add("0.4%를 순자산 전체에 부과", r - (1 - 0.3) * en.FIN / 12)
    tc = en.trading_cost(w)
    add("추세 거래비용 추가", en.stack(s, g, t - tc))
    add("추세 신호 1개월 지연", en.stack(s, g, en.trend(x, lag=1)[0]))
    for a in en.ASSETS:
        add(f"추세에서 {a} 제거", en.stack(s, g, en.trend(x.drop(columns=a))[0]))
    add("금 시작 1975", r, "1975-01")
    d = pd.read_excel(panel.RAW / "aqr_tsmom.xlsx", sheet_name=0, header=None, skiprows=18)
    ts = pd.Series(pd.to_numeric(d[1]).values, index=pd.to_datetime(d[0]).dt.to_period("M"))
    ts = ts * 0.10 / (ts.std() * 12**0.5)
    both = (str(ts.index[0]), str(ts.index[-1]))
    add("추세=AQR TSMOM(연변동 10%)", en.stack(s, g, ts), *both)
    add("같은 기간 TREND6", r, *both)
    for f in (0.01, 0.02, 0.03):
        add(f"조달비용 +{f:.0%}p", en.stack(s, g, t, fin=en.FIN + f))
    tv = en.cut(t, P0, "2025-12")
    add("원인 분해: 실현 변동성을 10%로 맞춘 추세(1973~2025)", en.stack(s, g, t * 0.10 / (tv.std() * 12**0.5)), P0, "2025-12")
    # 예비 우위 1.6%p를 그대로 만드는 추세 보수 전 초과수익(산술, 연)을 거꾸로 구한다
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if en.compare(en.cut(en.stack(s, g, t * mid), P0, "2025-12"), en.cut(s, P0, "2025-12"))["advantagePp"] < 1.6:
            lo = mid
        else:
            hi = mid
    df = pd.DataFrame(rows)
    df.round(3).to_csv(OUT / "a_replication.csv", index=False)
    contrib = {}
    for k, (a, b) in {"1973-2025": (P0, "2025-12"), "2010-2026": ("2010-02", P1), "full": (P0, P1)}.items():
        gg, tt, ss = (en.cut(v, a, b) for v in (g, t, s))
        contrib[k] = {"goldExcessArithPct": gg.mean() * 1200, "trendExcessArithPct": tt.mean() * 1200, "trendVolPct": tt.std() * 12**0.5 * 100,
                      "trendSharpe": tt.mean() / tt.std() * 12**0.5, "cashPct": en.cut(c, a, b).mean() * 1200,
                      "corrTrendSp": tt.corr(ss), "corrGoldSp": gg.corr(ss), "corrGoldTrend": gg.corr(tt)}
    contrib["trendScaleThatGivesPreliminary1.6pp"] = {"scale": lo, "impliedTrendExcessPct": lo * tv.mean() * 1200,
                                                      "impliedTrendVolPct": lo * tv.std() * 12**0.5 * 100}
    contrib["perAssetFullPct"] = {a: float(en.cut(w[a] * x[a], P0, P1).mean() * 1200) for a in en.ASSETS}
    contrib["tradingCostAnnualPct"] = float(en.cut(tc, P0, P1).mean() * 1200)
    contrib["avgGrossTrendLeverage"] = float(en.cut(w.abs().sum(axis=1), P0, P1).mean())
    (OUT / "a_diagnostics.json").write_text(json.dumps({"checks": checks, "contrib": contrib}, indent=1, ensure_ascii=False, default=float) + "\n")
    print(df.drop(columns=["start", "months"]).round(2).to_string(index=False))
    print(json.dumps(contrib, indent=1, default=float))
    assert np.isfinite(df.advantagePp).all()


if __name__ == "__main__":
    main()
