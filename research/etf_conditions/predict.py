"""Read only feature and ridge functions and archived forecasts from pinned #433."""

import sys

import re
import pandas as pd
from sources import ROOT


def schedule(index):
    s = index.to_series().groupby(index.to_period("M")).first()
    return pd.DataFrame(dict(entry=s.shift(-1), exit=s.shift(-2)))


def returns(p, clock):
    a = p.reindex(clock.entry).set_axis(clock.index)
    b = p.reindex(clock.exit).set_axis(clock.index)
    return b / a - 1


def calc(g, y):
    return 1 - ((g.M4 - y) ** 2).sum() / ((g.M3 - y) ** 2).sum()


def forecast(model, panel, x, y, months):
    # h=2 imposes both t-2 outer bound and one skipped decision in inner CV.
    return model.forecast(x.assign(label=y), "label", {m: panel.MODELS[m] for m in ["M3", "M4"]}, 2, months, "1990-01")


def predict(raw, ref, r, clock):
    sys.path.insert(0, str(ref))
    import evaluate, model, panel, io_raw as io

    d = {
        k: io.read_french(raw / f)
        for k, f in zip(
            ["ff", "ind", "ff_d", "ind_d", "mom10", "umd"],
            [
                "F-F_Research_Data_Factors",
                "12_Industry_Portfolios",
                "F-F_Research_Data_Factors_daily",
                "12_Industry_Portfolios_daily",
                "mom",
                "umd",
            ],
        )
    }
    d.update(
        emv=io.read_emv(raw / "emv"),
        employ=io.read_rtdsm(raw / "employMvMd.xlsx", "EMPLOY"),
        profit=io.read_rtdsm(raw / "ncprofatwMvQd.xlsx", "NCPROFATW"),
    )
    for k in ["BAA", "VIXCLS", "DTB3"]:
        d[k] = io.read_fred(raw / k)
    xml = (raw / "yields").read_text()
    for i in [2, 10]:
        k = f"DGS{i}"
        z = io.read_fred(ROOT / f"data/kr-market-risk-anatomy-v1/sources/FRED_{k}/normalized.csv")
        more = {
            pd.Timestamp(m[0]): float(m[1])
            for m in re.findall(
                r"<d:NEW_DATE[^>]+>([0-9-]+)T[^\n]*?</d:NEW_DATE>.*?<d:BC_" + str(i) + r"YEAR[^>]+>([.0-9]+)", xml, re.S
            )
        }
        assert len(more) > 180
        d[k] = z.combine_first(pd.Series(more))
    a = pd.read_csv(raw / "cpi", sep="\t", dtype=str)
    a = a.apply(lambda c: c.str.strip())
    a = a[(a.iloc[:, 0] == "CUUR0000SA0") & (a.period != "M13")]
    d["CPIAUCNS"] = pd.Series(
        pd.to_numeric(a.iloc[:, 3], errors="coerce").values,
        index=pd.to_datetime(a.year + "-" + a.period.str[1:] + "-01"),
    )
    x = panel.build(d)
    ff = d["ff_d"]
    levels = (1 + pd.DataFrame(dict(mkt=ff["Mkt-RF"] + ff.RF, bus=d["ind_d"].BusEq)).dropna()).cumprod()
    sc = schedule(levels.index)
    rc = returns(levels, sc)
    proxy = rc.bus - rc.mkt
    actual = r.QQQ - r.SPY
    # Descriptive single-proxy covariance, never a decision input.
    detail = []
    for asset in ["QQQ", "SPMO"]:
        y = (r[asset] - r.SPY).loc["1999-12" if asset == "QQQ" else "2017-10" :]
        for k, control in [
            ("BusEq", proxy),
            ("cap", r.SPY - r.RSP),
            ("growth", r.IWF - r.IWD),
            ("tech", r.XLK - r.SPY),
        ]:
            z = pd.DataFrame(dict(y=y, x=control.reindex(y.index))).dropna()
            if len(z) < 12:
                continue
            beta = z.y.cov(z.x) / z.x.var()
            detail.append(
                [
                    asset,
                    k,
                    z.index[0],
                    z.index[-1],
                    len(z),
                    z.y.corr(z.x),
                    beta,
                    z.y.mean() * 12,
                    beta * z.x.mean() * 12,
                    (z.y - beta * z.x).mean() * 12,
                ]
            )
    pd.DataFrame(
        detail, columns="asset proxy start end n correlation beta annual_mean fitted_mean residual_mean".split()
    ).to_csv("results/exposures.csv", index=False)
    common = clock.index.intersection(sc.index)
    assert (sc.loc[common].dropna() == clock.loc[sc.loc[common].dropna().index]).all().all()
    months = pd.period_range("1999-12", "2026-10", freq="M")
    print("last proxy", proxy.last_valid_index(), x.loc["1990-01":"2026-10", panel.MODELS["M4"]].isna().sum())
    # #433 original forecast receipts, unchanged ETF file including its missing distribution
    saved = (
        pd.read_csv(ref / "results/tables/forecasts.csv")
        .query("target=='y_proxy_h1' and weighting=='EQ' and variant=='proxy_rows'")
        .set_index("decision")
    )
    saved.index = pd.PeriodIndex(saved.index, freq="M")
    old = panel.actual_targets(
        io.read_etf(ROOT / "data/research/us-dual-benchmark-v1/spy-qqq-total-return.csv.gz")
    ).y_actual_h1
    ab = forecast(model, panel, x, proxy, months)
    c = forecast(model, panel, x, actual, months)
    pred = clock.loc[months].join(ab.add_prefix("AB_")).join(c.add_prefix("C_")).assign(proxy=proxy, actual=actual)
    pred["last_allowed_exit"] = clock.exit.shift(2)
    pred.to_csv("results/forecasts.csv", index_label="decision")
    out = []

    def report(group, arm, g, y):
        z = g[["M3", "M4"]].assign(y=y).dropna()
        for case, s in [
            ("all", z),
            ("excludeEntry2020", z[(z.index + 1).year != 2020]),
            ("exclude2020", z[z.index.year != 2020]),
            ("excludeMay", z[z.index != "2020-05"]),
        ]:
            stats = evaluate.compare(s.y, s.M4, s.M3)
            out.append(
                [
                    group,
                    arm,
                    case,
                    s.index.min(),
                    s.index.max(),
                    len(s),
                    calc(s, s.y),
                    (s.M4 < 0).sum(),
                    stats["cw_p"],
                    stats["mse_gain_lo"],
                    stats["mse_gain_hi"],
                ]
            )

    report("archive", "A", saved, saved.realised)
    report("archive", "B", saved, old)
    for name, s in [("common", pred.dropna()), ("187", pred.loc[old.index]), ("full", pred)]:
        for k, g, y in [("A", ab, proxy), ("B", ab, actual), ("C", c, actual)]:
            report(name, k, g.loc[s.index], y)
    pd.DataFrame(out, columns="window arm filter start end n R2 negative cw_p lo hi".split()).to_csv(
        "results/r2.csv", index=False
    )
    return pred
