"""Inference and reconciliation of the fixed panels; no parameter selection."""

from relative import extended
from study import O, R, fred, gw, month, np, pd, rec, save, sp


def audit():
    q = pd.read_csv(O / "private_q.csv", index_col=0)
    assert len(pd.read_csv(O / "private_ms.csv")) == 898
    a = pd.read_csv(O / "private_assets.csv", index_col=0).loc[:"2025-12"]
    books = pd.read_csv(O / "implementation.csv")
    assert len(a) == 223 and np.allclose(a.SPY, (a.SPYprice + (a.SPYnet - a.SPYprice) / 0.85), atol=2e-6)
    for win, g in books.groupby("window"):
        for name in ["ES", "MS", "TV"]:
            t = g.set_index("policy")
            if name in t.index:
                assert abs(t.w[name] - t.w[name + "_avg"]) < 1e-8
                if name + "_netrisk" in t.index:
                    assert abs(t.sd[name] - t.sd[name + "_netrisk"]) < 1e-7
    assert len(pd.read_csv(O / "links.csv").query("h>0")) == 52
    rng = np.random.default_rng(427)
    rows = []

    def blocks(x, w, k):
        n = len(x)
        i = (rng.integers(n, size=(4000, (n + k - 1) // k, 1)) + np.arange(k)).reshape(4000, -1)[:, :n] % n
        return (x[i] * (w[i] - w[i].mean(axis=1, keepdims=True))).mean(axis=1)

    for name, table, delta, hold, k, ann in [
        ("ES_original", q.loc["1972Q1":"2018Q4"], q.e, q.wnt, 12, 4),
        ("ES_after", q.loc["2019Q1":"2026Q3"], q.e, q.wnt, 12, 4),
    ] + [(name, a, a.SPY - a.BIL, a[name], 12, 12) for name in ["ES", "MS", "TV"]]:
        x = delta.reindex(table.index).values
        w = hold.reindex(table.index).values
        lo, hi = np.quantile(blocks(x, w, k), [0.025, 0.975]) * ann
        keep = ~table.index.str.startswith("2008")
        rows.append(
            dict(
                name=name,
                n=len(x),
                block=k,
                timing=np.mean(x * (w - w.mean())) * ann,
                lo=lo,
                hi=hi,
                ex2008=np.mean(x[keep] * (w[keep] - w[keep].mean())) * ann,
            )
        )
    save("uncertainty", rows)
    # Peak month is recession entry in MS. Fixed event window; no policy depends on these dates.
    rows = []
    ends = rec.index[(rec.diff() == 1) & (rec.index >= pd.Period("1951-03")) & (rec.index <= pd.Period("2020-12"))]
    r = np.log1p(gw.CRSP_SPvw) - np.log1p(gw.Rfree)
    for t in ends:
        for j in [-6, 0, 6]:
            sample = r.loc[t + j : t + j + 5].loc[:"2020-12"]
            rows.append(dict(peak=str(t), offset=j, n=len(sample), log_excess_sum=sample.sum()))
    save("cycles", rows)
    # Actual delayed announcements (month only). Returns over the following months, not after the backdated peak.
    rows = []
    for peak, release in [("2007-12", "2008-12"), ("2020-02", "2020-06")]:
        z = a.loc[peak:release].iloc[1:]
        v = a.loc[release:].iloc[1:7]
        rows.append(
            dict(
                peak=peak,
                release=release,
                delay=len(z),
                through_release=(1 + z.SPY).prod() - 1,
                subsequent6=(1 + v.SPY).prod() - 1,
            )
        )
    save("announcement", rows)
    # As-of published vintage check only for ALFRED.
    x = month(pd.read_csv(next(R.glob("alfred-BAA*")), index_col=0))
    y = month(pd.read_csv(next(R.glob("alfred-GS10*")), index_col=0))
    print(
        "paired vintage",
        len(x),
        sum(x.revisedSinceVintage.eq(True)),
        sum(y.revisedSinceVintage.eq(True)),
    )
    # Nontrade cross-asset diagnostic extending #427 at monthly frequency.
    rows = []
    for low, high in [
        ("1962", "1989"),
        ("1990", "1999"),
        ("2000", "2019"),
        ("2020", "2025"),
    ]:
        z = gw.loc[low:high]
        rows.append(dict(start=low, end=high, n=len(z), stock_bond=z.CRSP_SPvw.corr(z.ltr)))
    save("bonds", rows)
    x = extended()
    print("TP", x.tail(3).round(3).tolist())
    for k in ["DTWEXBGS", "DEXKOUS", "DFII10", "DGS10", "DGS3MO"]:
        t = fred(k).dropna()
        print(k, t.loc[:"2026-10-31"].iloc[-1], t.loc[:"2026-11-30"].iloc[-1], t.iloc[-1])
    print("NT", sp.nt.tail(3))


if __name__ == "__main__":
    audit()


def context():
    data = pd.read_csv(O / "private_assets.csv", index_col=0)
    windows = []
    for lo, hi in [("2009-03", "2009-08"), ("2020-04", "2020-09"), ("2022-01", "2022-12"), ("2023-01", "2025-12")]:
        b = data.loc[lo:hi]
        windows.append(
            {
                "start": lo,
                "end": hi,
                **{key: (1 + b.BIL + (b.SPY - b.BIL) * b[key]).prod() - 1 for key in ["Hold", "ES", "MS", "TV"]},
            }
        )
    save("episodes", windows)
    # Small end-of-sample public Fed extract. Not a contemporaneous archive.
    save("curve_excerpt", sp.loc["2025-12":, ["f", "tb", "nt", "single"]].reset_index())
    assert abs((2992.295 + 0.281) / 33056.203 * 100 - 9.053) < 0.001
    assert abs((fred("SOFR").loc["2026-12-14"] - fred("IORB").loc["2026-12-14"]) * 100 + 1) < 1e-6


if __name__ == "__main__":
    context()
