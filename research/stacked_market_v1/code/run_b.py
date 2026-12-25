"""B. 1973년 이전 미국과 미국 외 국가."""
import json
import zipfile

import engine as en
import numpy as np
import pandas as pd
import panel

OUT = en.HERE / "results"


def us_early() -> list[dict]:
    p, _ = panel.build()
    c, s = panel.cash(), panel.sp500()[0]
    y = pd.concat([panel.monthly(panel.fred("LTGOVTBD"))[lambda v: v.index < pd.Period("1953-04", "M")], panel.monthly(panel.fred("GS10"))])
    x = pd.DataFrame({"sp500": s - c, "bond": panel.bond_return(y) - c, "commodity": panel.commodity()}).loc[: pd.Period("1971-08", "M")]
    x = x[x.index >= pd.Period("1926-08", "M")]
    t, _ = en.trend(x)
    r = en.stack(s, None, t)
    first = t.dropna().index[0]
    rows = []
    for name, a, b in (("미국 금 없이 추세 15%", str(first), "1971-08"), ("미국 1929~1945", "1929-01", "1945-12"), ("미국 1946~1971-08", "1946-01", "1971-08"),
                       ("미국 1929-09~1932-06 대공황", "1929-09", "1932-06")):
        tt = en.cut(t, a, b)
        rows.append({"case": name, **en.compare(en.cut(r, a, b), en.cut(s, a, b)), "trendExcessPct": tt.mean() * 1200, "trendVolPct": tt.std() * 12**0.5 * 100})
    lagged = en.stack(s, None, en.trend(x, lag=1)[0])
    rows.append({"case": "미국 금 없이, 신호 1개월 지연(월평균 금리의 영향 점검)", **en.compare(en.cut(lagged, str(first + 1), "1971-08"), en.cut(s, str(first + 1), "1971-08"))})
    del p
    return rows


def annual_t(d: pd.Series) -> float:
    return float(d.mean() / d.std() * np.sqrt(len(d))) if len(d) > 2 and d.std() > 0 else float("nan")


def jst() -> tuple[pd.DataFrame, dict]:
    d = pd.read_excel(panel.RAW / "jst.xlsx")
    g = panel.build()[0]["G"].dropna()
    gold = (1 + g).groupby(g.index.year).prod() - 1
    gold = gold[gold.index >= 1972]
    usa = d[d.iso == "USA"].set_index("year")
    out, paths = [], {}
    for iso, k in d.groupby("iso"):
        k = k.set_index("year").sort_index()
        bill = k.bill_rate.where(k.bill_rate.notna(), k.stir / 100)
        eq, bd = k.eq_tr - bill, k.bond_tr - bill
        infl = k.cpi.pct_change()
        ok = (infl <= 0.25) & eq.notna()
        spot = k.xrusd.shift(1) / k.xrusd - 1  # 자국 통화의 대달러 수익
        ubill = usa.bill_rate.where(usa.bill_rate.notna(), usa.stir / 100)
        fx = (spot + bill - ubill).where(k.index >= 1973) if iso != "USA" else pd.Series(np.nan, index=k.index)
        gx = (gold - ubill).reindex(k.index)
        for era, a, b, with_gold in (("~1971", 1871, 1971, False), ("1972~2020", 1972, 2020, True)):
            x = pd.DataFrame({"eq": eq.where(ok), "bond": bd.where(ok)})
            if with_gold:
                x["gold"], x["fx"] = gx, fx
            sig = np.sign(x).shift(1)
            vol = x.rolling(10, min_periods=5).std().shift(1)
            raw = (sig / vol.clip(lower=0.01)).where(x.notna())
            n = raw.notna().sum(axis=1)
            w = raw.mul(0.10 / np.sqrt(n.where(n > 0)), axis=0).clip(-4, 4)
            t = (w * x).sum(axis=1, min_count=1)
            r = k.eq_tr + en.W["trendOverlay"] * (t - en.FIN - en.TREND_FEE)
            if with_gold:
                r = r + en.W["goldOverlay"] * (gx - en.FIN - en.GOLD_FEE)
            use = pd.concat([r, k.eq_tr, t, gx], axis=1, keys=["r", "b", "t", "g"]).loc[a:b]
            use = use[ok.reindex(use.index).fillna(False)].dropna(subset=["r", "b"])
            if len(use) < 15:
                continue
            diff = np.log1p(use.r) - np.log1p(use.b)
            out.append({"iso": iso, "era": era, "start": use.index[0], "end": use.index[-1], "years": len(use), "stockCagrPct": 100 * (np.exp(np.log1p(use.b).mean()) - 1),
                        "advantagePp": 100 * (np.exp(np.log1p(use.r).mean()) - np.exp(np.log1p(use.b).mean())), "t": annual_t(diff),
                        "trendExcessPct": use.t.mean() * 100, "goldExcessPct": use.g.mean() * 100 if with_gold else np.nan,
                        "worstYearDiffPp": 100 * float((use.r - use.b).min())})
            paths[(iso, era)] = diff
    df = pd.DataFrame(out)
    summ = {}
    for era, k in df.groupby("era"):
        for label, kk in (("all", k), ("exUSA", k[k.iso != "USA"])):
            m = pd.concat([paths[(i, era)] for i in kk.iso], axis=1).mean(axis=1)  # 해마다 나라 평균: 나라 사이 상관을 반영
            summ[f"{era} {label}"] = {"countries": len(kk), "positive": int((kk.advantagePp > 0).sum()), "medianAdvPp": float(kk.advantagePp.median()),
                                      "medianTrendExcessPct": float(kk.trendExcessPct.median()), "pooledMeanLogDiffPct": float(m.mean() * 100), "pooledT": annual_t(m)}
    return df, summ


def french() -> pd.DataFrame:
    p, _ = panel.build()
    x = p[[f"x_{a}" for a in en.ASSETS]].rename(columns=lambda c: c[2:]).loc[pd.Period("1962-01", "M"):]
    t, _ = en.trend(x)
    rows = []
    with zipfile.ZipFile(panel.RAW / "ff_countries.zip") as z:
        for n in sorted(z.namelist()):
            vals = {}
            for line in z.read(n).decode("latin1").splitlines()[1:]:
                f = line.split()
                if len(f) > 1 and len(f[0]) == 6 and f[0].isdigit():
                    vals.setdefault(pd.Period(f[0], "M"), float(f[1]) / 100)
                elif vals and f and len(f[0]) == 4:
                    break
            m = pd.Series(vals)
            m = m[m > -0.99]
            rows.append({"market": n[:-4], **en.compare(en.stack(m, p["x_gold"], t).dropna(), m)})
    return pd.DataFrame(rows)


def main() -> None:
    us = pd.DataFrame(us_early())
    j, summ = jst()
    f = french()
    summ["french"] = {"markets": len(f), "positive": int((f.advantagePp > 0).sum()), "medianAdvPp": float(f.advantagePp.median()), "medianT": float(f.t.median())}
    us.round(3).to_csv(OUT / "b_us_pre1971.csv", index=False)
    j.round(3).to_csv(OUT / "b_jst_countries.csv", index=False)
    f.round(3).to_csv(OUT / "b_french_countries.csv", index=False)
    (OUT / "b_summary.json").write_text(json.dumps(summ, indent=1, ensure_ascii=False) + "\n")
    print(us.round(2).to_string(), "\n", j.round(2).to_string(), "\n", f.round(2)[["market", "start", "end", "cagrPct", "advantagePp", "t", "mddPct", "benchMddPct"]].to_string())
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
