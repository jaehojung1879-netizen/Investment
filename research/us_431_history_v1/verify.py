import pandas as pd, numpy as np, xlrd
from history import Book, PathRun, annual, save, ETFS, adj
from pathlib import Path


def indexes():
    wb = xlrd.open_workbook("hist1")
    ws = wb.sheet_by_index(0)
    assert "Gross Total Return" in ws.cell_value(6, 1)
    mi = pd.Series(
        {
            xlrd.xldate_as_datetime(row[0].value, wb.datemode): row[1].value
            for row in list(ws.get_rows())[7:]
            if row[0].ctype in (2, 3) and row[1].ctype == 2
        }
    ).loc[:"2019"]
    p = pd.read_pickle("price.pkl")
    d = pd.read_pickle("income.pkl").fillna(0)
    a = pd.read_pickle("adj.pkl")
    tr = adj(p, d)
    qa = []
    for name in ETFS:
        ok = p[name].notna()
        z = tr[name][ok]
        v = a[name][ok]
        qa.append(
            dict(
                ticker=name,
                first=z.index[0],
                last=z.index[-1],
                n=len(z),
                dated_distributions=(d[name] > 0).sum(),
                yearly_log_bp=np.log((z.iloc[-1] / z.iloc[0]) / (v.iloc[-1] / v.iloc[0])) * 252e4 / len(z),
                daily_max_bp=(v.pct_change() - z.pct_change()).abs().max() * 10000,
            )
        )
    save("etf_audit", qa)
    rec = []
    for start in [mi.index[0], pd.Timestamp("2016-12-30")]:
        q = (
            pd.DataFrame(dict(momentum_TR=mi, market_TR=tr["%5ESP500TR"], SPMO=tr.SPMO, SPY=tr.SPY))
            .loc[start:"2019"]
            .dropna()
        )
        assert q.index.equals(p.loc[start:"2019"].index)
        for k in q:
            base = "momentum_TR" if k == "SPMO" else "market_TR"
            c = (q[k].iloc[-1] / q[k].iloc[0]) ** (365.25 / (q.index[-1] - q.index[0]).days) - 1
            rec.append(
                dict(
                    start=start,
                    end=q.index[-1],
                    n=len(q),
                    series=k,
                    cagr=c,
                    compare=base,
                    te=(q[k].pct_change() - q[base].pct_change()).std() * np.sqrt(252),
                )
            )
    save("official", rec)


def extra():
    m = Book()
    rows = []
    val = []
    events = []
    # Keep the planned disclosure schedule. No tax shield on an unverified write-off.
    for book in ["I", "V"]:
        for start in [min(m.plans[book]["full"]), m.p.SPMO.first_valid_index()]:
            path = PathRun(m, book, start)
            for k in ["score1", "limit1"]:
                plan = {path.dt.get_loc(d): w for d, w in m.plan(book, k, start).items()}
                active = np.flatnonzero(np.array(list(plan.values())).sum(0) > 0)
                for loss in [False, True]:
                    for dca in [False, True]:
                        g = path.g[:, active].copy()
                        inc = path.div[:, active].copy()
                        if loss:
                            g[path.bad[:, active]] = 0
                            inc[path.bad[:, active]] = 0
                        a, b, _ = annual(
                            m,
                            path.dt,
                            g,
                            inc,
                            {i: v[active] for i, v in plan.items()},
                            0.001,
                            dca,
                            path.month,
                            0.001,
                            writeoff=loss,
                        )
                        rows.append(
                            dict(
                                book=book,
                                start=start,
                                rule=k,
                                loss=loss,
                                account="monthly" if dca else "lump",
                                wealth=a,
                                xirr=b,
                            )
                        )
            for name in ["score1", "limit1", "cap0", "eligible"]:
                for d, v in m.plan(book, name, start).items():
                    end = next(
                        (i for i, t in enumerate(path.dt) if t > d and t in m.plans[book][name]), len(path.dt) - 1
                    )
                    for test in pd.read_csv("large.csv", parse_dates=["date"]).itertuples():
                        if d < test.date <= path.dt[end] and v[m.idx[test.id]] > 0:
                            events.append(
                                dict(
                                    book=book,
                                    start=start,
                                    rule=name,
                                    event_date=test.date,
                                    code=test.id,
                                    price_factor=test.ratio,
                                    abs_diff=test.err,
                                )
                            )
    save("tax_loss", rows)
    save("flagged_events", events)
    s = pd.read_csv("snap.csv")
    s["unit"] = np.where(s.book == "I", "USD", "1000 USD")
    s["used"] = s.key.isin(pd.read_csv("result/coverage.csv").key)
    save(
        "sources",
        s[
            [
                "book",
                "key",
                "reportDate",
                "form",
                "filingDate",
                "acceptanceDateTime",
                "url",
                "sha256",
                "start",
                "end",
                "n",
                "unit",
                "value",
                "target",
                "gap",
                "ok",
                "used",
            ]
        ],
    )
    h = pd.read_csv("sample.csv", keep_default_na=False)
    for k, b in h.groupby("key"):
        z = b[~b.code.str.startswith("?")]
        val.append(
            dict(
                key=k,
                n=len(b),
                unmapped=len(b) - len(z),
                matched_label=(z["mode"] == "label").sum(),
                repeated_price=(z["mode"] == "repeat").sum(),
                wiki=z.code.str.startswith("W:").sum(),
                archive_F=sum(
                    Path("F", x + ".csv").exists()
                    and x not in ["AAPL", "AMZN", "MSFT", "JNJ", "XOM"]
                    and not Path("prices", x).exists()
                    for x in z.code
                ),
                median_error=pd.to_numeric(z.err).median(),
                max_error=pd.to_numeric(z.err).max(),
            )
        )
    save("matches", val)


if __name__ == "__main__":
    indexes()
    extra()
