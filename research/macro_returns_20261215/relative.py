"""Pre-specified economic links, no security optimization."""

from scipy.stats import norm
from study import (
    R,
    ff,
    fred,
    french,
    fwd,
    mm,
    month,
    np,
    ols,
    pd,
    prod,
    r2,
    rec,
    save,
    sp,
)


def hac(X, y, h):
    x = np.c_[np.ones(len(y)), X]
    b = np.linalg.lstsq(x, y, rcond=None)[0]
    g = x * (y - x @ b)[:, None]
    S = g.T @ g
    for lag in range(1, h + 1):
        v = g[lag:].T @ g[:-lag]
        S += (1 - lag / (h + 1)) * (v + v.T)
    u = np.linalg.pinv(x.T @ x)
    se = np.sqrt(max((u @ S @ u)[1, 1], 0))
    return b[1], se, 2 * norm.sf(abs(b[1] / se))


def pressure():
    rate = fred("IORB").combine_first(fred("IOER"))
    x = pd.DataFrame({k: (fred(k) - rate) * 100 for k in ["SOFR", "TGCRRATE"]}).dropna()
    x = x.loc[:"2026-12-14"]
    rows = []
    for t, z in x.groupby(x.index.to_period("M")):
        if t == pd.Period("2026-12"):
            continue
        for key, v in [("last", z.tail(1)), ("other", z.iloc[:-1])]:
            for i, r in v.iterrows():
                rows.append(
                    dict(
                        regime="IOER" if i < pd.Timestamp("2021-07-29") else "IORB",
                        month_end=key,
                        quarter=i.month % 3 == 0,
                        so=r.SOFR,
                        tg=r.TGCRRATE,
                        day=i,
                    )
                )
    z = pd.DataFrame(rows)
    a = z.groupby(["regime", "quarter", "month_end"]).agg(
        n=("so", "size"),
        mean=("so", "mean"),
        median=("so", "median"),
        p95=("so", lambda s: s.quantile(0.95)),
        max_bp=("so", "max"),
        tg=("tg", "mean"),
    )
    save("plumbing", a.reset_index())
    return mm(x.SOFR).loc[:"2026-11"]


def asset(z, h):
    return sum(s * fwd(x, h) for s, x in z)


def mid(z):
    return sum(s * x for s, x in z)


def extended():
    x = pd.read_excel(R / "acm.xlsx")
    x.index = pd.to_datetime(x.DATE, format="%d-%b-%Y").dt.to_period("M")
    return x.ACMTP10


def alfred():
    z = []
    for key in ["BAA", "GS10"]:
        v = pd.read_csv(next(R.glob("alfred-" + key + "*")), index_col=0)
        v = month(v)
        v.loc[
            (v.servedVintage > v.vintageRequested) | v.servedVintage.isna(), "value"
        ] = np.nan
        z.append(v)
    return (z[0].value - z[1].value).where(z[0].observationDate == z[1].observationDate)


def test():
    fac = french("F-F_Research_Data_5_Factors_2x3.zip")
    mom = french("F-F_Momentum_Factor.zip").Mom
    sec = french("12_Industry_Portfolios.zip")
    ind = french("30_Industry_Portfolios.zip")
    trend = prod(ff.stock, 10)
    vol = ff.stock.rolling(6).std()
    acm = extended()
    eb = month(pd.read_csv(R / "ebp.csv", index_col=0)).ebp
    repo = pressure()
    credit = alfred()
    a = month(fred("INDPRO")).pct_change(12, fill_method=None) * 100
    cpi = month(fred("CPIAUCSL")).pct_change(12, fill_method=None) * 100

    def dif(x, y):
        return [(1, x), (-1, y)]

    m = dif(ff.stock, ff.RF)
    sm = [(1, ff.SMB)]
    cases = [
        ("real_HML", mm(fred("DFII10")).diff(), [(1, ff.HML)]),
        ("IP_cyclic", a.diff(3), dif(sec.Durbl, sec.NoDur)),
        ("vintage_SMB", credit.diff(), sm),
        ("CPI_defensive", cpi.diff(), dif(sec.NoDur, sec.Hlth)),
        (
            "oil_users",
            mm(fred("DCOILWTICO")).pct_change(fill_method=None),
            dif(ind.Oil, ind.Trans),
        ),
        ("USD_market", mm(fred("DTWEXBGS")).pct_change(fill_method=None), m),
        ("repo_SMB", repo, sm),
        ("NT_market", sp.nt, m),
        ("NT_MOM", sp.nt, [(1, mom)]),
        ("NT_RMW", sp.nt, [(1, fac.RMW)]),
        ("EBP_market", eb.diff(), m),
        ("EBP_SMB", eb.diff(), sm),
        ("ACM_HML", acm.diff(), [(1, ff.HML)]),
    ]
    results = []
    for name, x, z in cases:
        current = mid(z)
        own = current.rolling(10).sum()
        ov = current.rolling(6).std()
        controls = pd.DataFrame(dict(x=x, trend=trend, vol=vol, own=own, ov=ov))
        market = name.endswith("_market")
        for h in [0, 1, 3, 6, 12]:
            y = asset(z, h) if h else current
            mr = asset(m, h) if h else mid(m)
            d = controls.assign(y=y, m=mr).loc["1963-07":"2026-10"].dropna()
            d.x = (d.x - d.x.mean()) / d.x.std()
            n = len(d)
            X = d[["x", "trend", "vol", "own", "ov"]].values
            # ex post market control is for attribution only
            if not market:
                X = np.c_[X, d.m]
            b, se, p = hac(X, d.y.values, max(3, h))
            i = np.arange(n)

            def sub(g):
                a = d[g]
                return ols(X[g], a.y.values)[1]

            valid = ~d.index.year.isin([2008, 2009, 2020])
            g = d[valid]
            nb = ~(
                d.index.year.isin([2008, 2009, 2020])
                | (d.index + h).year.isin([2008, 2009, 2020])
            )
            b0 = ols(d.x, d.y)[1]
            # Recursive nested regression. Standardization is immaterial under OLS with intercept.
            B = d[["trend", "vol", "own", "ov"]].values
            F = np.c_[B, d.x]
            y = d.y.values
            preds = []
            if h:
                for j in range(n // 2, n):
                    k = d.index.searchsorted(d.index[j] - h, side="right")
                    if k < 36:
                        continue
                    preds.append(
                        [y[j]] + [np.r_[1, U[j]] @ ols(U[:k], y[:k]) for U in [B, F]]
                    )
            out = r2(*np.array(preds).T[[0, 2, 1]]) if preds else np.nan
            results.append(
                dict(
                    pair=name,
                    h=h,
                    start=d.index[0],
                    end=d.index[-1],
                    n=n,
                    raw=b0,
                    b=b,
                    se=se,
                    p=p,
                    lo=b - 1.96 * se,
                    hi=b + 1.96 * se,
                    early=sub(i < n // 2),
                    late=sub(i >= n // 2),
                    no_crisis=sub(nb),
                    addR2=out,
                    eval_n=len(preds),
                )
            )
    v = pd.DataFrame(results)
    for g in [v.h > 0, v.h == 0]:
        p = v.loc[g, "p"].sort_values()
        k = len(p)
        q = p * k * sum(1 / np.arange(1, k + 1)) / np.arange(1, k + 1)
        v.loc[q.index, "BY"] = np.minimum(1, q.iloc[::-1].cummin().iloc[::-1])
    save("links", v)
    # Separate description of regimes, no NBER labels in a trading policy.
    r = (
        pd.DataFrame(
            dict(market=ff["Mkt-RF"], MOM=mom, HML=ff.HML, RMW=fac.RMW, SMB=ff.SMB)
        )
        .loc["1963-07":"2025-12"]
        .dropna()
    )
    y = rec.reindex(r.index)
    state = pd.Series("expansion", index=r.index)
    onset = y.diff() == 1
    bottom = y.diff() == -1
    state[(y == 0) & (sp.nt.shift(1).reindex(y.index) < 0)] = "prior_negative"
    state[y == 1] = "ongoing"
    state[onset] = "entry"
    state[(bottom.rolling(6, min_periods=1).max() == 1) & (y == 0)] = "recovery6"
    t = r.groupby(state).mean() * 100
    t["months"] = state.value_counts()
    t["runs"] = (state != state.shift()).groupby(state).sum()
    save("state", t.rename_axis("state").reset_index())
    # Do not equate subsequent NBER outcome to the real-time state.
    aux = []
    for name, xx in [
        ("NT", sp.nt),
        ("EBP", eb),
        ("Credit_asof", credit),
        ("Repo", repo),
        ("Real", mm(fred("DFII10"))),
    ]:
        for kind, s in [
            ("level", xx),
            ("change", xx.diff()),
            ("acceleration", xx.diff().diff()),
        ]:
            z = pd.concat([s, ff["Mkt-RF"], asset(m, 1), asset(m, 12)], axis=1).dropna()
            z.columns = ["x", "same", "f1", "f12"]
            aux.append(
                dict(
                    variable=name,
                    form=kind,
                    n=len(z),
                    first=z.index[0],
                    last=z.index[-1],
                    **z.corr().x.drop("x").to_dict(),
                )
            )
    save("diagnostic", aux)


if __name__ == "__main__":
    test()
