"""C. 폐쇄 펀드를 포함한 실제 추세추종 펀드, 그리고 판정 3·4에 쓰는 합성 시계열."""
import csv
import glob
import json

import engine as en
import numpy as np
import pandas as pd
import panel

OUT = en.HERE / "results"
START = pd.Period("2010-02", "M")


def fund_list() -> pd.DataFrame:
    with open(en.HERE / "data" / "fund_list.csv") as fh:
        return pd.DataFrame(list(csv.DictReader(fh)))


def nport_returns(ids: set[str]) -> tuple[pd.DataFrame, dict]:
    """시리즈 x 월 순수익. 정정 제출은 가장 늦게 제출된 것을 쓴다."""
    d = panel.RAW / "nport"
    info = pd.concat([pd.read_parquet(f, columns=["ACCESSION_NUMBER", "SERIES_ID"]) for f in sorted(glob.glob(str(d / "FUND_REPORTED_INFO_*")))])
    info = info[info.SERIES_ID.isin(ids)].drop_duplicates()
    sub = pd.concat([pd.read_parquet(f, columns=["ACCESSION_NUMBER", "FILING_DATE", "REPORT_DATE"]) for f in sorted(glob.glob(str(d / "SUBMISSION_*")))])
    ret = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(str(d / "MONTHLY_TOTAL_RETURN_*")))])
    m = info.merge(sub.drop_duplicates("ACCESSION_NUMBER"), on="ACCESSION_NUMBER").merge(ret, on="ACCESSION_NUMBER")
    m["end"] = pd.to_datetime(m.REPORT_DATE).dt.to_period("M")
    m = m.sort_values("FILING_DATE").drop_duplicates(["SERIES_ID", "CLASS_ID", "end"], keep="last")
    long = []
    for k, col in enumerate(["MONTHLY_TOTAL_RETURN1", "MONTHLY_TOTAL_RETURN2", "MONTHLY_TOTAL_RETURN3"]):
        long.append(pd.DataFrame({"sid": m.SERIES_ID, "month": m.end - (2 - k), "r": pd.to_numeric(m[col], errors="coerce") / 100}))
    lg = pd.concat(long).dropna()
    bad = lg.r.abs() > 0.5
    wide = lg[~bad].groupby(["month", "sid"]).r.median().unstack()
    return wide.sort_index(), {"classMonths": int(len(lg)), "droppedOver50pct": int(bad.sum())}


def ew(w: pd.DataFrame) -> pd.Series:
    return w.mean(axis=1, skipna=True).dropna()


def excess(r: pd.Series, c: pd.Series) -> dict:
    d = pd.concat([r, c], axis=1).dropna()
    f, cc = d.iloc[:, 0], d.iloc[:, 1]
    return {"start": str(d.index[0]), "end": str(d.index[-1]), "months": len(d), "fundCagrPct": 100 * en.cagr(f), "cashCagrPct": 100 * en.cagr(cc),
            "excessCagrPp": 100 * (en.cagr(f) - en.cagr(cc)), "arithExcessPct": (f - cc).mean() * 1200, "tArith": en.nw_t(f - cc), "volPct": f.std() * 12**0.5 * 100,
            "mddPct": 100 * en.mdd(f)}


def composite(c: pd.Series) -> tuple[pd.Series, pd.Series, dict, dict]:
    """합성 추세 펀드 순수익(보정 전), 보정치를 뺀 것, 요약, 부품."""
    fl = fund_list()
    use = fl[fl.tier.isin(["CORE", "BROAD"])]
    ids = set(use.series_id) - {""}
    wide, meta = nport_returns(ids)
    alive = set(use[use.status == "ALIVE"].series_id)
    y = {}
    for t in sorted(set(use.yahoo_ticker) - {""}):
        s = panel.monthly(panel.yahoo(t)).pct_change().dropna()
        if len(s) > 6:
            y[t] = s
    yh = pd.DataFrame(y)
    n0, n1 = wide.index[0], wide.index[-1]
    counts = wide.notna().sum(axis=1)
    n0 = counts[counts >= 10].index[0]
    n1 = counts[counts >= 10].index[-1]
    wide = wide.loc[n0:n1]
    all_, surv = ew(wide), ew(wide[[i for i in wide if i in alive]])
    gone = ew(wide[[i for i in wide if i not in alive]])
    b = 100 * (en.cagr(surv) - en.cagr(all_))
    before = ew(yh.loc[START: n0 - 1])
    after = ew(yh.loc[n1 + 1:])
    raw = pd.concat([before, all_, after])
    adj = raw.copy()
    adj[adj.index < n0] -= max(b, 0) / 100 / 12
    # N-PORT 월 순서와 단위가 맞는지 Yahoo와 대조
    chk = []
    for _, k in use[(use.yahoo_ticker != "") & (use.series_id != "")].iterrows():
        if k.yahoo_ticker in yh and k.series_id in wide:
            z = pd.concat([wide[k.series_id], yh[k.yahoo_ticker]], axis=1).dropna()
            if len(z) > 12:
                chk.append({"ticker": k.yahoo_ticker, "n": len(z), "corr": z.corr().iloc[0, 1], "meanDiffAnnualPct": (z.iloc[:, 0] - z.iloc[:, 1]).mean() * 1200})
    summ = {"nport": meta, "nportWindow": [str(n0), str(n1)], "seriesUsed": int(wide.notna().any().sum()), "seriesGone": int(sum(i not in alive for i in wide)),
            "survivorshipBiasPpPerYear": b, "goneFundsExcess": excess(gone, c), "survivorExcess": excess(surv, c), "allExcess": excess(all_, c),
            "yahooFundsBefore2019": int(yh.loc[START: n0 - 1].notna().any().sum()), "medianFundsBefore2019": float(yh.loc[START: n0 - 1].notna().sum(axis=1).median()),
            "medianFundsNport": float(counts.loc[n0:n1].median())}
    return raw.rename("fund"), adj.rename("fund_adj"), summ, {"wide": wide, "yahoo": yh, "check": pd.DataFrame(chk), "use": use, "n0": n0, "n1": n1, "b": max(b, 0)}


def main() -> None:
    c = panel.cash()
    raw, adj, summ, parts = composite(c)
    n0, n1, wide, use = parts["n0"], parts["n1"], parts["wide"], parts["use"]
    core = [i for i in wide if i in set(use[use.tier == "CORE"].series_id)]
    rows = [{"case": "보정 전, 2010-02~", **excess(raw, c)}, {"case": "보정 후, 2010-02~ (판정 3)", **excess(adj, c)},
            {"case": "N-PORT 전체(폐쇄 포함, 판정 3)", **excess(ew(wide), c)}, {"case": "N-PORT CORE만", **excess(ew(wide[core]), c)},
            {"case": "N-PORT 생존만", **summ["survivorExcess"]}, {"case": "N-PORT 폐쇄만", **summ["goneFundsExcess"]},
            {"case": "2010-02~2019 보정 전(생존 편향 있음)", **excess(raw[raw.index < n0], c)}, {"case": "2010-02~2019 보정 후", **excess(adj[adj.index < n0], c)}]
    for h in (0.01, 0.02, 0.034):
        v = raw.copy()
        v[v.index < n0] -= h / 12
        rows.append({"case": f"2019년 전에 연 {h:.1%} 보정", **excess(v, c)})
    df = pd.DataFrame(rows)
    span = (raw.index < n0).mean()
    summ["breakEvenHaircutPre2019PpPerYear"] = float(df.excessCagrPp[0] / span)
    summ["yahooCheckMedianCorr"] = float(parts["check"]["corr"].median())
    summ["yahooCheckWorst"] = parts["check"].sort_values("corr").head(6).round(3).to_dict("records")
    s = panel.sp500()[0]
    summ["corrWithSp500"] = float(pd.concat([adj, s], axis=1).dropna().corr().iloc[0, 1])
    p = pd.read_csv(OUT / "monthly_main.csv", index_col=0)
    p.index = pd.PeriodIndex(p.index, freq="M")
    z = pd.concat([adj - c, p.trend_excess_gross - en.TREND_FEE / 12], axis=1).dropna()
    summ["modelVsFunds"] = {"corr": float(z.corr().iloc[0, 1]), "fundExcessPct": z.iloc[:, 0].mean() * 1200, "modelNetExcessPct": z.iloc[:, 1].mean() * 1200,
                            "fundVolPct": z.iloc[:, 0].std() * 12**0.5 * 100, "modelVolPct": z.iloc[:, 1].std() * 12**0.5 * 100}
    # 펀드별 전체 기간 요약(폐쇄 포함)
    per = []
    for _, k in use[use.series_id != ""].iterrows():
        if k.series_id in wide and wide[k.series_id].notna().sum() >= 6:
            per.append({"series_id": k.series_id, "name": k["name"], "status": k.status, "tier": k.tier, **excess(wide[k.series_id].dropna(), c)})
    per = pd.DataFrame(per)
    summ["shareOfFundsWithPositiveExcess"] = float((per.excessCagrPp > 0).mean())
    summ["yahooTickersMissing"] = sorted(set(use.yahoo_ticker) - {""} - set(parts["yahoo"].columns))
    df.round(3).to_csv(OUT / "c_fund_excess.csv", index=False)
    per.round(3).to_csv(OUT / "c_per_fund.csv", index=False)
    yearly = pd.DataFrame({"fund_raw": raw, "fund_adj": adj, "cash": c, "sp500": s}).loc[START:raw.index[-1]]
    yearly.round(6).to_csv(OUT / "c_composite_monthly.csv", index_label="month")
    ((1 + yearly).groupby(yearly.index.year).prod() - 1).mul(100).round(2).to_csv(OUT / "c_composite_yearly.csv", index_label="year")
    # 판정 4: SPY + 15% GLD + 15% 추세 펀드
    px = {t: panel.monthly(panel.yahoo(t)).pct_change().dropna() for t in ("SPY", "GLD")}
    gx = px["GLD"] - c
    rows4 = []
    for name, f in (("보정 후(판정 4)", adj), ("보정 전", raw)):
        r = en.stack(px["SPY"], gx, f - c, gold_fee=0, trend_fee=0)
        rows4.append({"case": f"SPY+GLD15+추세펀드15 {name}", **en.compare(r.loc[START:], px["SPY"].loc[START:])})
    r = en.stack(px["SPY"], None, adj - c, gold_fee=0, trend_fee=0)
    rows4.append({"case": "추세 펀드만 얹음(보정 후)", **en.compare(r.loc[START:], px["SPY"].loc[START:])})
    r = en.stack(px["SPY"], gx, None, gold_fee=0)
    rows4.append({"case": "GLD만 얹음", **en.compare(r.loc[START:], px["SPY"].loc[START:])})
    r = en.stack(px["SPY"], gx, adj - c, gold_fee=0, trend_fee=0)
    for a, b in (("2010-02", "2014-12"), ("2015-01", "2019-12"), ("2020-01", "2026-11"), (str(n0), str(n1))):
        rows4.append({"case": f"보정 후 {a}~{b}", **en.compare(en.cut(r, a, b), en.cut(px["SPY"], a, b))})
    r4 = pd.DataFrame(rows4)
    r4.round(3).to_csv(OUT / "c_real_stack.csv", index=False)
    (OUT / "c_summary.json").write_text(json.dumps(summ, indent=1, ensure_ascii=False, default=float) + "\n")
    print(json.dumps(summ, indent=1, ensure_ascii=False, default=float))
    print(df.round(2).to_string(), "\n", r4.round(2).to_string())
    print(per.sort_values("excessCagrPp")[["name", "status", "start", "end", "excessCagrPp"]].round(1).to_string())
    print(pd.read_csv(OUT / "c_composite_yearly.csv").to_string())
    assert np.isfinite(df.excessCagrPp).all()


if __name__ == "__main__":
    main()
