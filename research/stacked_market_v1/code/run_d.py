"""D. 한국 거주자 세후 20년 코호트. 규약의 workPackages.D 그대로."""
import json

import engine as en
import numpy as np
import pandas as pd
import panel

OUT = en.HERE / "results"
CGT, DEDUCT, WHT, N = 0.22, 2_500_000.0, 0.15, 240
MIX = np.array([1 - en.W["goldOverlay"] - en.W["trendOverlay"], en.W["goldOverlay"], en.W["trendOverlay"]])


def tax_due(gain: float, gain_ratio: float) -> float:
    """세금을 내려고 파는 몫에도 이익이 섞여 있다. 그 이익까지 포함해 같은 해에 정산한다."""
    if gain <= DEDUCT:
        return 0.0
    return CGT * (gain - DEDUCT) / (1 - CGT * gain_ratio)


def fx_krw() -> pd.Series:
    late, early = panel.monthly(panel.fred("DEXKOUS")), panel.bis("KR")
    return pd.concat([early[early.index < late.index[0]], late]).rename("krw")


def simulate(amount: float, price: np.ndarray, div: np.ndarray, over: np.ndarray, fx: np.ndarray, mix: np.ndarray, *, payout: float = 1.0,
             reset: str = "monthly", cost: float = 0.0, harvest: bool = False,
             top_rate: float = WHT) -> dict:
    """price/div는 월별(T), over는 월별 상품별(T,k) 초과수익, fx는 월별 원화 환율 변화 배수(T). 1월에 시작해 12월에 끝난다."""
    v = amount * (1 - cost) * mix
    basis = amount * mix
    gain, ytd, big, dist_year, paid = 0.0, np.zeros(len(mix)), 0, 0.0, 0.0
    last = len(price) - 1
    limit = 20_000_000

    def extra(dist: float) -> float:
        """금융소득이 2천만 원을 넘은 몫에 원천징수보다 높은 세율이 붙는 경우(민감도)."""
        return max(dist - limit, 0) * (top_rate - WHT)

    for t in range(last + 1):
        dv = v * div[t] * fx[t]
        pnl = v * over[t] * fx[t]
        v = v * (1 + price[t]) * fx[t] + pnl
        ytd = ytd * fx[t] + pnl
        v += dv * (1 - WHT)
        basis += dv * (1 - WHT)
        dist_year += dv.sum()
        dec = t % 12 == 11
        if dec:
            pay = np.clip(ytd, 0, None) * payout
            pay = np.minimum(pay, v)
            v -= pay * WHT
            basis += pay * (1 - WHT)
            # 분배로 빠진 몫의 원가는 그대로 남는다(한국 세법상 분배는 원가를 줄이지 않는다)
            dist_year += pay.sum()
            ytd = np.zeros(len(mix))
        if t == last:
            break
        if len(mix) > 1 and (reset == "monthly" or dec):
            tgt = v.sum() * mix
            sell, buy = np.clip(v - tgt, 0, None), np.clip(tgt - v, 0, None)
            frac = sell / v
            gain += (sell * (1 - cost) - basis * frac).sum()
            fee = cost * (sell.sum() + buy.sum())
            basis = basis * (1 - frac) + buy
            v = tgt * (1 - fee / tgt.sum())
        if dec:
            if harvest and v.sum() > basis.sum() and gain < DEDUCT:
                g = min(DEDUCT - gain, v.sum() - basis.sum())
                basis = basis + g * (v - basis) / (v - basis).sum()
                gain += g
            x = tax_due(gain, 1 - basis.sum() / v.sum())
            x += extra(dist_year)
            f = x / v.sum()
            v, basis = v * (1 - f), basis * (1 - f)
            paid += x
            big += dist_year > limit
            gain, dist_year = 0.0, 0.0
    gain += v.sum() * (1 - cost) - basis.sum()
    big += dist_year > limit
    x = CGT * max(gain - DEDUCT, 0) + extra(dist_year)
    end = v.sum() * (1 - cost) - x
    return {"final": end, "irrPct": 100 * ((end / amount) ** (12 / (last + 1)) - 1), "taxPaid": paid + x, "yearsOver20m": big}


def inputs() -> pd.DataFrame:
    m = pd.read_csv(OUT / "monthly_main.csv", index_col=0)
    m.index = pd.PeriodIndex(m.index, freq="M")
    p, _ = panel.build()
    m["price"] = p.S_price
    m["div"] = m.sp500 - m.price
    # 1988년부터는 배당재투자 지수와 가격지수의 차이다. 지수 반올림으로 생기는 음수는 0으로 본다
    m["div"] = m["div"].clip(lower=0)
    m["price"] = m.sp500 - m["div"]
    m["fx"] = fx_krw().pct_change() + 1
    return m


def cohorts(m: pd.DataFrame, amount: float, stack_kw: dict, bench_kw: dict, trend_scale: float = 1.0) -> pd.DataFrame:
    tx = m.trend_excess_gross - (1 - trend_scale) * m.trend_excess_gross.mean()
    over = np.column_stack([np.zeros(len(m)), m.gold_excess - (en.FIN + en.GOLD_FEE) / 12, tx - (en.FIN + en.TREND_FEE) / 12])
    rows = []
    for y in range(1972, 2006):
        a = m.index.get_loc(pd.Period(f"{y + 1}-01", "M"))
        s = slice(a, a + N)
        pr, dv, fx = m.price.values[s], m["div"].values[s], m.fx.values[s]
        k = simulate(amount, pr, dv, over[s], fx, MIX, **stack_kw)
        b = simulate(amount, pr, dv, np.zeros((N, 1)), fx, np.array([1.0]), **bench_kw)
        pre_k = np.prod((1 + m.sp500.values[s] + over[s] @ MIX) * fx) ** (12 / N) - 1
        pre_b = np.prod((1 + m.sp500.values[s]) * fx) ** (12 / N) - 1
        rows.append({"start": f"{y}-12", "end": str(m.index[a + N - 1]), "stackAfterTaxPct": k["irrPct"], "spAfterTaxPct": b["irrPct"], "advantagePp": k["irrPct"] - b["irrPct"],
                     "preTaxAdvantagePp": 100 * (pre_k - pre_b), "finalStackKrw": k["final"], "finalSpKrw": b["final"], "taxStackKrw": k["taxPaid"], "taxSpKrw": b["taxPaid"],
                     "yearsOver20mStack": k["yearsOver20m"], "yearsOver20mSp": b["yearsOver20m"]})
    return pd.DataFrame(rows)


CASES = {"주 규약(월 복원, 얹은 이익 전액 분배)": ({}, {}, 1.0), "연 1회 복원": ({"reset": "annual"}, {}, 1.0), "얹은 이익 분배 0%": ({"payout": 0.0}, {}, 1.0),
         "S&P500도 매년 250만 원 공제 활용": ({}, {"harvest": True}, 1.0), "매매비용 0.25%": ({"cost": 0.0025}, {"cost": 0.0025}, 1.0),
         "금융소득 2천만 원 초과분 38.5% 가정(규약 밖 참고)": ({"top_rate": 0.385}, {"top_rate": 0.385}, 1.0), "추세 평균 절반(규약 밖 참고)": ({}, {}, 0.5), "추세 평균 0(규약 밖 참고)": ({}, {}, 0.0)}


def main() -> None:
    m = inputs()
    rows, main_rows = [], []
    # 추세의 보수 후 초과수익이 실제 펀드 합성(보정 후)과 같아지도록 평균만 낮춘 경우
    fund = json.loads((OUT / "c_summary.json").read_text())["modelVsFunds"]["fundExcessPct"]
    real = (fund + 100 * en.TREND_FEE) / (1200 * m.trend_excess_gross.mean())
    for name, (sk, bk, scale) in {**CASES, "추세 평균을 실제 펀드 수준으로(규약 밖 참고)": ({}, {}, real)}.items():
        for amt in en.PROTOCOL["workPackages"]["D"]["amountsKrw"]:
            c = cohorts(m, float(amt), sk, bk, scale)
            a = c.advantagePp
            rows.append({"case": name, "amountKrw": amt, "medianPp": a.median(), "minPp": a.min(), "p25Pp": a.quantile(0.25), "maxPp": a.max(), "positiveCohorts": int((a > 0).sum()),
                         "cohorts": len(a), "medianPreTaxPp": c.preTaxAdvantagePp.median(), "medianStackPct": c.stackAfterTaxPct.median(), "medianSpPct": c.spAfterTaxPct.median(),
                         "medianFinalRatio": (c.finalStackKrw / c.finalSpKrw).median(), "medianYearsOver20mStack": c.yearsOver20mStack.median(), "medianYearsOver20mSp": c.yearsOver20mSp.median(),
                         "medianSince1990Pp": a[c.start >= "1990"].median()})
            if name.startswith("주 규약"):
                main_rows.append(c.assign(amountKrw=amt))
    df = pd.DataFrame(rows)
    df.round(3).to_csv(OUT / "d_after_tax_summary.csv", index=False)
    pd.concat(main_rows).round(3).to_csv(OUT / "d_after_tax_cohorts.csv", index=False)
    stat = float(df[df.case.str.startswith("주 규약")].medianPp.min())
    (OUT / "d_summary.json").write_text(json.dumps({"criterion5MedianPp": stat, "fxFirst": str(fx_krw().index[0])}, indent=1) + "\n")
    print(df.round(2).to_string(), "\n", main_rows[0].round(2).to_string(), stat)


if __name__ == "__main__":
    main()
