"""Collect publicly displayed series once. Keep originals outside git."""

import base64, hashlib, html, re, sys, zipfile, time, subprocess
from pathlib import Path
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
PRIMARY = "SPY QQQ SPMO MTUM XMMO IJH IVV QQQE RSP OMFL".split()
AUX = "QUAL USMV IWD IWF XLB XLC XLE XLF XLI XLK XLP XLRE XLU XLV XLY".split()


def urls():
    u = {"tr" + k: "https://totalrealreturns.com/n/" + k for k in PRIMARY}
    u.update({("dv" if k == "SPMO" else "dv" + k): f"https://www.digrin.com/stocks/detail/{k}/" for k in PRIMARY[:-1]})
    u.update({"sp" + k: f"https://www.digrin.com/stocks/detail/{k}/stock_split" for k in PRIMARY[:-1]})
    u.update(
        kc="https://www.kaggle.com/api/v1/datasets/download/jacksoncrow/stock-market-dataset",
        fed="https://www.federalreserve.gov/releases/h10/hist/dat00_ko.htm",
        fxold="https://www.federalreserve.gov/releases/h10/hist/dat96_ko.htm",
        cpi="https://download.bls.gov/pub/time.series/cu/cu.data.1.AllItems",
        yields="https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value=2026",
        emv="https://www.policyuncertainty.com/media/EMV_Data.xlsx",
    )
    u["d3"] = "https://www.digrin.com/stocks/detail/SPMO/price"
    for k in ["employMvMd.xlsx", "ncprofatwMvQd.xlsx"]:
        u[k] = (
            "https://www.philadelphiafed.org/-/media/FRBP/Assets/Surveys-And-Data/real-time-data/data-files/xlsx/" + k
        )
    for k in ["BAA", "DTB3", "VIXCLS"]:
        u[k] = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=" + k
    for k in [
        "F-F_Research_Data_Factors",
        "12_Industry_Portfolios",
        "F-F_Research_Data_Factors_daily",
        "12_Industry_Portfolios_daily",
        "10_Portfolios_Prior_12_2",
        "F-F_Momentum_Factor",
    ]:
        u[{"10_Portfolios_Prior_12_2": "mom", "F-F_Momentum_Factor": "umd"}.get(k, k)] = (
            f"https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/{k}_CSV.zip"
        )
    return u


def receipt(raw):
    files = {raw / k: v for k, v in urls().items()}
    for f in [
        *ROOT.glob("data/kr-market-risk-anatomy-v1/sources/FRED_DGS[12]*/normalized.csv"),
        *ROOT.glob("data/research/us-dual-benchmark-v1/spy*gz"),
    ]:
        files[f] = str(f.relative_to(ROOT))
    rows = []
    for f, url in files.items():
        with f.open("rb") as s:
            rows.append([f.name, url, f.stat().st_size, hashlib.file_digest(s, "sha256").hexdigest()])
    pd.DataFrame(rows, columns=["file", "location", "bytes", "sha256"]).to_csv("results/sources.csv", index=False)


def chart(path):
    s = path.read_text()
    d = re.search(r"let sharedDatesColumnInput = \[(.*?)\]", s)[1]
    days = pd.to_datetime(np.cumsum(list(map(int, d.split(",")))), unit="D")
    data = base64.b64decode(re.search(r'decodeFloat32Column\("([^"]+)', s)[1])
    a = pd.Series(np.frombuffer(data, "<f4").astype(float), index=days)
    assert a.index.is_unique and a.index.is_monotonic_increasing and a.gt(0).all()
    return a.loc[:"2026-12-01"]


def table(file):
    for r in re.findall("<tr.*?</tr>", file.read_text(), re.S):
        yield html.unescape(re.sub("<.*?>", " ", r)).split()


def fx_rates(raw):
    out = {}
    for f in ["fxold", "fed"]:
        for row in table(raw / f):
            if row[-1] in ["ND", "Rate"]:
                continue
            out[pd.to_datetime("".join(row[:-1]), format="%d-%b-%y")] = float(row[-1])
    return pd.Series(out).sort_index()


def collect(raw):
    receipt(raw)
    prices = pd.DataFrame({k: chart(raw / ("tr" + k)) for k in PRIMARY})
    spy = prices.SPY.dropna()
    assert prices.index.equals(spy.index)
    dist = pd.DataFrame(0.0, index=prices.index, columns=PRIMARY)
    legacy = pd.read_csv(ROOT / "data/research/us-dual-benchmark-v1/spy-qqq-total-return.csv.gz", parse_dates=["date"])
    fx = fx_rates(raw)
    fx2 = legacy.query("ticker=='SPY'").set_index("date").usdKrw
    print("FX overlap bp", ((fx / fx2 - 1) * 1e4).abs().dropna().describe())
    rates = fx.reindex(spy.index, method="ffill", tolerance=pd.Timedelta("5D"))
    coverage = []
    splits = []
    divcheck = []
    with zipfile.ZipFile(raw / "kc") as z:
        for k in PRIMARY + AUX:
            if "etfs/" + k + ".csv" not in z.namelist():
                continue
            a = pd.read_csv(z.open("etfs/" + k + ".csv"), index_col=0, parse_dates=True)
            b = a["Adj Close"]
            if k in AUX:
                prices[k] = b.where(a.Volume > 0)
            elif k != "OMFL":
                for day, ratio in list(table(raw / ("sp" + k)))[1:]:
                    splits.append(
                        [
                            k,
                            day,
                            ratio,
                            prices[k].pct_change(fill_method=None).loc[day],
                            a.Close.pct_change().get(pd.Timestamp(day)),
                        ]
                    )
            x = prices[k].dropna()
            if k != "OMFL" and k in PRIMARY:
                for row in list(table(raw / ("dv" if k == "SPMO" else "dv" + k)))[1:]:
                    t = pd.Timestamp(row[0])
                    if t > x.index[-1] or t < x.index[0] or t not in prices.index:
                        continue
                    if row[-1] == "USD":
                        dist.loc[t, k] += float(row[row.index("USD") - 1]) / float(row[-2])
                    elif t in a.index:
                        dist.loc[t, k] += float(row[row.index("USD") - 1]) / a.Close[t]
                    else:
                        m, c = (
                            next(
                                (pd.Timestamp(r[0] + " " + r[1]), float(r[-1].replace("$", "")))
                                for r in list(table(raw / "d3"))[1:]
                                if pd.Timestamp(r[0] + " " + r[1]).to_period("M") == t.to_period("M")
                            )
                            if k == "SPMO"
                            else (t, legacy.query("ticker==@k and date==@t").rawClose.item())
                        )
                        dist.loc[t, k] += float(row[2]) / c
            if k in PRIMARY[:-1]:
                yy = dist[k][dist[k] > 0]
                for year, group in yy.groupby(yy.index.year):
                    divcheck.append([k, year, len(group), group.sum(), group.index.isin(x.index).sum()])

            def compare(y):
                q = ((x.pct_change() - y.pct_change()) * 10000).dropna()
                same = x.index.to_series().shift().eq(y.index.to_series().shift())
                q = q[same.reindex(q.index)].abs()
                return [len(q), q.median(), q.max(), q.idxmax().date() if len(q) else None]

            old = legacy[legacy.ticker == k].set_index("date")
            span = spy.loc[x.index[0] : x.index[-1]].index
            missing = span.difference(x.index)
            coverage.append(
                [
                    k,
                    "B/TRR" if k in PRIMARY else "C/Kaggle",
                    x.index[0],
                    x.index[-1],
                    len(x),
                    len(missing),
                    missing.max(),
                    (a.Volume == 0).sum(),
                    *(compare(b) if k in PRIMARY else [None] * 4),
                    *compare(old.totalReturnClose),
                    int(dist[k].gt(0).sum()) if k in PRIMARY[:-1] else None,
                ]
            )
            if k in PRIMARY:
                prices.loc[a.index[a.Volume == 0].intersection(prices.index), k] = np.nan
    pd.DataFrame(
        coverage,
        columns="symbol grade start end days missing last_gap zero_vol_archive n_archive median_bp max_bp worst n_repo repo_median_bp repo_max_bp repo_worst distributions".split(),
    ).to_csv("results/coverage.csv", index=False)
    pd.DataFrame(splits, columns="ticker day factor tr_return archive_price_return".split()).to_csv(
        "results/splits.csv", index=False
    )
    pd.DataFrame(divcheck, columns="ticker year events sum_yield matched_dates".split()).to_csv(
        "results/distributions.csv", index=False
    )
    return prices, dist, rates


if __name__ == "__main__":
    raw = Path(sys.argv[1])
    raw.mkdir(exist_ok=True)
    for k, v in urls().items():
        if (raw / k).exists():
            continue
        time.sleep(12)
        tmp = raw / (k + ".part")
        subprocess.run(["curl", "-fsSL", v, "-o", tmp], check=True)
        tmp.rename(raw / k)
