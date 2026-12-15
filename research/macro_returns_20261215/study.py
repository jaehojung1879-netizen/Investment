"""Exploratory research only. Run on frozen files. No orders, ledger access or downloads."""

import gzip
import io
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import log_ndtr, ndtr
from scipy.stats import rankdata

R = Path("raw")
O = Path("results")
O.mkdir(exist_ok=True)


def save(name, x):
    pd.DataFrame(x).to_csv(O / (name + ".csv"), index=False, float_format="%.9g")


def month(x):
    x = x.copy()
    x.index = pd.to_datetime(x.index).to_period("M")
    return x


def fred(n):
    return (
        pd.read_csv(R / (n + ".csv"), index_col=0, parse_dates=True)
        .iloc[:, 0]
        .astype(float)
    )


def mm(s):
    return s.groupby(s.index.to_period("M")).mean()


def french(name):
    path = R / name
    with zipfile.ZipFile(
        io.BytesIO(gzip.decompress(path.read_bytes())) if name.endswith(".gz") else path
    ) as z:
        lines = z.read(z.namelist()[0]).decode("latin1").splitlines()
    start = next(i for i, l in enumerate(lines) if re.match(r"^\s*\d{6},", l))
    end = next(
        i for i in range(start, len(lines)) if not re.match(r"^\s*\d{6},", lines[i])
    )
    x = pd.read_csv(io.StringIO("\n".join(lines[start - 1 : end])), index_col=0)
    x.columns = x.columns.str.strip()
    x.index = pd.to_datetime(x.index.astype(str), format="%Y%m").to_period("M")
    assert x.index.is_unique and len(x) == len(pd.period_range(x.index[0], x.index[-1]))
    return x.where(x > -99) / 100


ff = french("ff-research-data-factors.zip.gz")
ff["stock"] = ff["Mkt-RF"] + ff.RF
rec = month(fred("USRECM"))
gw = pd.read_excel(R / "gw.xlsx").set_index("yyyymm")
gw.index = pd.to_datetime(gw.index.astype(str), format="%Y%m").to_period("M")


def prod(x, h):
    return np.expm1(np.log1p(x).rolling(h).sum())


def fwd(x, h):
    return prod(x, h).shift(-h)


def curve():
    d = pd.read_csv(R / "gsw.csv", skiprows=9, index_col=0, parse_dates=True).dropna(
        subset=["TAU1"]
    )

    def y(t):
        x = t / d.TAU1
        z = t / d.TAU2.where(d.TAU2 > 0, 1)
        a = -np.expm1(-x) / x
        return (
            d.BETA0
            + d.BETA1 * a
            + d.BETA2 * (a - np.exp(-x))
            + d.BETA3 * (-np.expm1(-z) / z - np.exp(-z))
        )

    assert (d.loc[d.TAU2 < 0, "BETA3"] == 0).all()
    v = 7 * y(1.75) - 6 * y(1.5)
    assert abs((v - y(0.25)).loc["2026-12-04"] - 0.4559) < 0.0001
    a = pd.DataFrame(dict(f=v, z=y(0.25), day=v - fred("DTB3").reindex(v.index)))
    b = mm(a)
    b["tb"] = month(fred("TB3MS"))
    b["nt"] = b.f - b.tb
    b["single"] = b.f - b.z
    return a, b.loc[:"2026-11"]


daily, sp = curve()


def fit(x, y, b=None):
    X = np.column_stack((np.ones(len(x)), x))
    s = 2 * np.asarray(y, dtype=float) - 1

    def loss(v):
        z = (X @ v) * s
        a = log_ndtr(z)
        return -a.sum(), -X.T @ (s * np.exp(-z * z / 2 - 0.5 * np.log(2 * np.pi) - a))

    res = minimize(
        loss,
        np.zeros(X.shape[1]) if b is None else b,
        jac=True,
        method="BFGS",
        tol=1e-6,
    )
    assert np.max(abs(res.jac)) < 0.0002
    return res.x


def auc(y, z):
    n = y.sum()
    return (
        (rankdata(z)[np.asarray(y) == 1].sum() - n * (n + 1) / 2) / (n * (len(y) - n))
        if 0 < n < len(y)
        else np.nan
    )


def ols(x, y):
    return np.linalg.lstsq(np.column_stack([np.ones(len(x)), x]), y, rcond=None)[0]


def r2(y, p, b):
    return 1 - ((y - p) ** 2).sum() / ((y - b) ** 2).sum()


def es():
    q = sp.groupby(sp.index.asfreq("Q")).mean().loc[:"2026Q3"]
    q["nt"] = daily.f.groupby(daily.index.to_period("Q")).mean() - q.tb
    for col in ["day", "single"]:
        v = daily.day if col == "day" else daily.f - daily.z
        q[col] = v.groupby(v.index.to_period("Q")).mean()
    q["zlb"] = q.index.isin(pd.period_range("2009Q1", "2015Q4", freq="Q"))
    a = ff.groupby(ff.index.asfreq("Q"))
    m = (1 + ff[["stock", "RF"]]).groupby(ff.index.asfreq("Q")).prod() - 1
    m = m[a.size() == 3]
    q["e"] = m.stock - m.RF
    q["ann"] = fwd(m.stock, 4) - fwd(m.RF, 4)
    recq = month(fred("USREC")).groupby(lambda x: x.asfreq("Q")).max()
    q["down"] = recq
    q["next"] = recq.rolling(4).max().shift(-4)
    for c in ["nt", "day", "single"]:
        q["w" + c] = (q[c].rolling(4).min() >= 0).astype(float)
    audit = []
    for tag, lo, hi in [("paper", "1972Q1", "2018Q4"), ("later", "2019Q1", "2026Q3")]:
        t = q.loc[lo:hi].dropna(subset=["e"])
        for k in ["hold", "nt", "day", "single"]:
            w = t.wnt * 0 + 1 if k == "hold" else t["w" + k]
            r = t.e * w
            audit.append(
                dict(
                    window=tag,
                    signal=k,
                    n=len(r),
                    switch_vs_nt=(w != t.wnt).sum(),
                    equity=w.mean(),
                    excess=r.mean(),
                    sd=r.std(),
                    sr=r.mean() / r.std(),
                    min4=prod(r, 4).min(),
                    timing=((w - w.mean()) * t.e).mean(),
                    lost_up=((1 - w) * t.e.clip(lower=0)).sum(),
                    saved=((w - 1) * t.e.clip(upper=0)).sum(),
                )
            )
    save("ES4", audit)
    # Terminal return date fixed at sample end.
    tests = []
    for s, lo, hi in [("paper_end", "1972Q1", "2017Q4"), ("post", "2019Q1", "2025Q3")]:
        t = q.loc[lo:hi].query("not zlb").dropna(subset=["ann", "next"])
        x = np.c_[t.nt, (t.nt < 0).astype(float)]
        y = t.ann.values
        b = ols(x, y)
        e = y - b[0] - x @ b[1:]
        z = t[t.down == 0]
        p = (
            ndtr(np.c_[np.ones(len(z)), z.nt] @ fit(z.nt, z.next))
            if s == "paper_end"
            else None
        )
        if p is not None:
            coef = fit(z.nt, z.next)
            base = b
            mu = y.mean()
        else:
            p = ndtr(coef[0] + coef[1] * z.nt.values)
        tests.append(
            dict(
                period=s,
                n=len(t),
                level=b[1],
                inversion=b[2],
                adjR2=1 - e.var() / y.var() * (len(t) - 1) / (len(t) - 3),
                fixedR2=r2(y, base[0] + x @ base[1:], mu),
                nonrec=len(z),
                events=int(z.next.sum()),
                AUC=auc(z.next, p),
                brier=np.mean((z.next - p) ** 2),
                pHit=p[z.next.values == 1].mean(),
                pMiss=p[z.next.values == 0].mean(),
            )
        )
    save("ES13", tests)
    normal = (q.nt >= 0) & (q.nt.shift() < 0)
    save(
        "normal",
        q.assign(
            df=q.f.diff(),
            dtb=q.tb.diff(),
            route=np.where(q.f.diff() > -q.tb.diff(), "forward rises", "bill falls"),
        )[normal]
        .loc["1972":, ["df", "dtb", "route", "ann"]]
        .reset_index(),
    )
    q.to_csv(O / "private_q.csv")
    return q


def ms():
    t = (gw.lty - gw.tbl) * 100
    d = (
        pd.DataFrame(
            dict(s=t, ma=t.rolling(36).mean(), r=gw.CRSP_SPvw, rf=gw.Rfree, y=rec)
        )
        .loc["1951-03":"2025-12"]
        .copy()
    )
    assert d.notna().all().all() and d.y.loc[:"2020"].sum() == 124
    d["l"] = np.log1p(d.r) - np.log1p(d.rf)
    d["e"] = d.r - d.rf
    d["var"] = d.e.rolling(120).var()
    X = d[["s", "ma"]].values
    fore = []
    books = []
    save(
        "MS1",
        [
            dict(state=k, n=len(z), mean=z.l.mean() * 12, sd=z.l.std() * np.sqrt(12))
            for k, z in d.loc[:"2020"].groupby("y")
        ],
    )
    for h in [1, 3, 6, 12]:
        Y = d.y.rolling(h).max().shift(-h).values
        L = d.l.rolling(h).sum().shift(-h).values
        E = d.e.shift(-1).values
        b = None
        rows = []
        for i in range(d.index.get_loc("1979-12"), len(d) - h):
            j = i + 1 - h - 24
            b = fit(X[:j], Y[:j], b)
            pr = ndtr(b[0] + X[: i + 1] @ b[1:])
            u = i + 1 - h

            def pred(y):
                a, c = ols(pr[:u], y[:u])
                return a + c * pr[i]

            rows.append(
                dict(
                    signal=d.index[i],
                    end=d.index[i + h],
                    actual=L[i],
                    y=Y[i],
                    pr=pr[i],
                    mu=L[:u].mean(),
                    estimate=pred(L),
                )
            )
            if h == 1:
                d.loc[d.index[i], "ms"] = np.clip(
                    pred(E) / (3 * d["var"].iloc[i]), 0, 1
                )
                d.loc[d.index[i], "mean"] = np.clip(
                    E[:u].mean() / (3 * d["var"].iloc[i]), 0, 1
                )
                d.loc[d.index[i], "p"] = pr[i]
        f = pd.DataFrame(rows)
        for key, start, end in [
            ("paper", "1980-01", "2020-12"),
            ("later", "2021-01", "2025-12"),
        ]:
            r = f[(f.signal >= pd.Period(start) - 1) & (f.end <= pd.Period(end))]
            fore.append(
                dict(
                    span=key,
                    h=h,
                    n=len(r),
                    recession_windows=int(r.y.sum()),
                    auc=auc(r.y, r.pr),
                    brier=np.mean((r.y - r.pr) ** 2),
                    r2=r2(r.actual, r.estimate, r.mu),
                )
            )
            if h == 1:
                for name in ["ms", "mean", "hold"]:
                    w = (
                        (d.ms * 0 + 1 if name == "hold" else d[name])
                        .shift()
                        .loc[start:end]
                    )
                    ex = d.e.reindex(w.index) * w
                    ret = ex + d.rf.reindex(w.index)
                    assert ret.notna().all()
                    books.append(
                        dict(
                            span=key,
                            name=name,
                            n=len(w),
                            w=w.mean(),
                            sr=ex.mean() / ex.std() * np.sqrt(12),
                            cer=(ret.mean() - 1.5 * ret.var()) * 12,
                            cagr=np.expm1(np.log1p(ret).mean() * 12),
                            mdd=dd(ret),
                            turn=w.diff().abs().sum() * 12 / len(w),
                        )
                    )
    save("MS24", fore)
    save("MS7", books)
    d.to_csv(O / "private_ms.csv")
    return d


def dd(r):
    v = np.r_[1, np.cumprod(1 + np.asarray(r))]
    return min(v / np.maximum.accumulate(v) - 1)


if __name__ == "__main__":
    q = es()
    d = ms()
