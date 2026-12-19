import numpy as np, pandas as pd


def choose(a, days, ref):
    v = a.loc[(a.public <= ref) & (a.reportDate <= ref) & ((ref - a.reportDate).dt.days <= 365)]
    if v.empty:
        return None
    return v.sort_values(["reportDate", "public"]).iloc[-1]


def candidates(days):
    a = pd.read_csv("snap.csv", parse_dates=["reportDate", "filingDate"])
    a = a[a.ok].copy()
    a["public"] = [days[days > d][0] for d in a.filingDate]
    out = []
    for book in ["I", "V"]:
        for yr in range(1995, 2020):
            for mo in [3, 9]:
                start = pd.Timestamp(yr, mo, 1)
                ref = start - pd.Timedelta(days=1)
                row = choose(a[a.book == book], days, ref)
                third = start + pd.Timedelta(days=14 + (4 - start.weekday()) % 7)
                d = days[days <= third][-1]
                out.append(
                    dict(
                        book=book,
                        d=d,
                        ref=ref,
                        key=row.key if row is not None else "",
                        public=row.public if row is not None else None,
                        age=(ref - row.reportDate).days if row is not None else None,
                    )
                )
    return pd.DataFrame(out)


def make():
    p = pd.read_pickle("p.pkl")
    d = pd.read_pickle("d.pkl")
    a = pd.read_pickle("a.pkl")
    h = pd.read_csv("mapped.csv", keep_default_na=False)
    cal = candidates(p.index)
    q = h[h.key.isin(cal.key)].copy()
    sel = sorted(set(q.code) - {""})
    W = [c for c in sel if c.startswith("W:")]
    cols = [c for c in sel if not c.startswith("W:")] + ["SPY", "QQQ", "SPMO", "%5ESP500TR"]
    P = p[cols].copy()
    D = d[cols].copy()
    A = a[cols].copy()
    # Source F's adjusted series supplies the total return check
    for col in W:
        v = np.fromfile("W/" + col[2:] + ".bin").reshape(-1, 5)
        v = v[(v[:, 0] >= 0) & (v[:, 1] > 0)]
        v = v[v[:, 0].argsort()]
        f = np.where(v[:, 2] > 0, v[:, 2], 1)
        mult = np.cumprod(f[::-1])[::-1] / f
        ix = p.index[v[:, 0].astype(int)]
        P.loc[ix, col] = v[:, 1] / mult
        D.loc[ix, col] = np.nan_to_num(v[:, 3]) / mult
        A.loc[ix, col] = v[:, 4]
    P = P.copy()
    D = D.copy()
    A = A.copy()
    y = (P + D) / P.shift()
    diff = (y - A / A.shift()).abs()
    extreme = ((y > 2.2) | (y < 0.4)) | (diff > 0.15)
    rows = []
    for i, j in zip(*np.where(extreme)):
        rows.append([P.columns[j], P.index[i], y.iloc[i, j], diff.iloc[i, j]])
    pd.DataFrame(rows, columns=["id", "date", "ratio", "err"]).to_csv("large.csv", index=False)
    # Preserve all seats with no prices in full book
    q.loc[q.code == "", "code"] = "?" + q.loc[q.code == "", "norm"]
    q.to_csv("sample.csv", index=False)
    cal.to_csv("cal.csv", index=False)
    print(cal.groupby("book").age.agg(["size", "count", "max"]), len(W), len(cols))
    for k, t in [("price", P), ("income", D), ("adj", A)]:
        t.to_pickle(k + ".pkl")


if __name__ == "__main__":
    make()
