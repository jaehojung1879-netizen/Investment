import pandas as pd, numpy as np, json
from metrics import save, out
from data_io import read, Path


def audit():
    def table(n):
        return pd.read_csv(out / (n + ".csv"))

    a = table("cohorts")
    b = table("effects")
    assert np.allclose(b.hold + b.restore + b["replace"] + b.interaction, b.total, atol=2e-6)
    assert np.allclose(a.entry_pl + a.continuing_pl + 1, a.gross, atol=2e-6)
    assert np.allclose(a.names_pa + a.retarget_pa, a.one_way_pa, atol=2e-6)
    assert (a.double <= a.net).all() and (a.net <= a.gross).all()
    p = (
        a.query("scheme!='top10'")
        .pivot(index=["fund", "clock", "year", "months", "mode"], columns="scheme", values="net")
        .reset_index()
    )
    p["allocation"] = p.reported - p.equal
    save("allocation", p)
    f = table("flash")
    for _, s in f.groupby(["fund", "clock"]):
        assert list(s.start[1:]) == list(s.end[:-1])
    fx = read(Path("px/KRW=X")).p
    dex = pd.Series(json.load(open("dex"))["daily"])
    dex.index = pd.to_datetime(dex.index)
    v = (fx / dex - 1).dropna()
    rows = [
        dict(source="DEXKOUS #425", obs=len(v), median_abs_bp=v.abs().median() * 1e4, max_abs_bp=v.abs().max() * 1e4)
    ]
    for k in ["SPY", "QQQ", "SPMO"]:
        df = read(Path("px", k))
        old = read(Path("old", k + ".px"))
        diff = (df.p / old.p - 1).dropna()
        rows.append(
            dict(
                source=k + " #430",
                obs=len(diff),
                median_abs_bp=diff.abs().median() * 1e4,
                max_abs_bp=diff.abs().max() * 1e4,
            )
        )
    save("reuse", rows)
    q = pd.read_csv("verify.csv")
    rows = []
    for k, g in q.groupby("ticker"):
        err = (g.k - 1).abs()
        rows.append(
            dict(
                ticker=k,
                observed=len(g),
                over_1pct=(err > 0.01).sum(),
                over_5pct=(err > 0.05).sum(),
                max_error=err.max(),
            )
        )
    save("valuation_check", rows)
    h = pd.read_csv("h.csv", keep_default_na=False)
    q = table("coverage")
    assert len(q) == 159 and q.n.sum() == len(h)
    assert not h[h.ticker != ""].duplicated(["fund", "date", "ticker"]).any()
    g = table("signals")
    assert (g.double <= g.net).all() and (g.net <= g.gross).all()
    assert np.allclose(g.entry_pl + g.continuing_pl + 1, g.gross, atol=2e-6)
    b = table("signal_paired")
    assert b.holm.between(0, 1).all() and (b.holm >= b.p).all()
    print("reconciled", len(a), len(g), len(h))


if __name__ == "__main__":
    audit()
