"""Integrity checks, source receipt and descriptive robustness."""

import hashlib
import numpy as np
import pandas as pd
from study import setup, P, net, norm
from collect import filings
from wealth import simulate


def receipt(f):
    rows = []
    for a in filings():
        key = a["accessionNumber"].replace("-", "")
        if key not in set(f.key):
            continue
        rows.append(
            dict(
                date=a["reportDate"],
                accession=a["accessionNumber"],
                form=a["form"],
                filed=a["filingDate"],
                acceptedUTC=a["acceptanceDateTime"],
                session=f.loc[a["reportDate"], "public"],
                xmlSHA256=hashlib.sha256((P / (key + ".xml")).read_bytes()).hexdigest(),
            )
        )
    pd.DataFrame(rows).sort_values("date").to_csv(P / "receipt.csv", index=False)
    with (P / "SHA256SUMS").open("w") as file:
        for path in sorted(P.iterdir()):
            if path.suffix in (".json", ".xml", ".htm"):
                print(hashlib.sha256(path.read_bytes()).hexdigest(), path.name, file=file)


def verify(f, q, px, tr):
    receipt(f)
    assert f.p1check.abs().max() < 0.001
    assert f.accepted.str[:10].eq(f.filed).all()
    assert f["public"].gt(pd.to_datetime(f.filed)).all()
    assert len(q.columns) == 390 and (q > 0).sum().sum() == 4678
    assert f.index.equals(q.index)
    assert (f.flowScale.iloc[1:] > 0).all()
    z = pd.read_csv(P / "cohorts.csv")
    s = z.query("clock=='public' and h==12").set_index("date")
    a = pd.read_csv(P / "events.csv").query("clock=='public'")
    assert len(s) == 24 and len(a) == s["count"].sum()
    assert np.allclose(a.groupby("date").w.sum(), 1)
    assert np.allclose(a.groupby("date").u.sum(), 1)
    assert np.allclose((a.delta * a.ret).groupby(a.date).sum(), s.H4)
    assert (a["new"] == (a["first"] | a["again"])).all()
    assert (a["exit"] == (a.w == 0)).all()
    print(
        "first-ex VST", (a[a["first"] & (a.t != "VST")].groupby("date").ret.mean() - s.old).mean(), s.firstMatch.count()
    )
    print("new non-repeat", (s["first"] - s.old).median())
    print("net lag and flow")
    rows = []
    for i, d in enumerate(q.index):
        end = f.at[d, "end"]
        pub = f.at[d, "public"]
        v = q.loc[d]
        v = v[v > 0]
        w = norm(v * px.loc[end, v.index])
        r = net(tr.loc[pub] / tr.loc[end] - 1)
        lag = w.dot(r[w.index]) - r.SPY
        if i == len(q) - 1:
            break
        nextday = f.end.iloc[i + 1]
        gross = tr.loc[nextday] / tr.loc[end] - 1
        shadow = w.dot(gross[w.index])
        cov = f.at[d, "coverage"] / 100
        rows.append(
            dict(
                date=d,
                lag=lag,
                gap=gross.FCNTX - shadow,
                unexplained=gross.FCNTX - cov * shadow,
                shadow=shadow,
                spyfill=shadow * cov + (1 - cov) * gross.SPY,
            )
        )
    gaps = pd.DataFrame(rows)
    print(gaps.mean(numeric_only=True))
    gaps.to_csv(P / "gaps.csv", index=False)
    for b in ["P2", "P3", "freeze", "SPY", "QQQ", "SPMO", "FCNTX"]:
        o, parts, n = simulate(f, q, px, tr, "public", b)
        assert abs(o["wealth"] - n.iloc[-1]) < 1e-9
        assert o["dd"] < 0 and abs(parts.contribution.sum() - o["wealth"] + 1) < 1e-9
        if b == "P2":
            print("all quarter dates", parts.date.nunique())
            print(
                "new from first", parts.loc[parts.t.map((q > 0).idxmax()) > q.index[0], ["contribution", "SPY"]].sum()
            )
            print("long held", parts.loc[parts.t.isin(q.columns[(q > 0).all()]), ["contribution", "SPY"]].sum())
            print("negative securities", (parts.groupby(parts.t).contribution.sum() < 0).sum())
    print("ok")


if __name__ == "__main__":
    verify(*setup())
