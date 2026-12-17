from bs4 import BeautifulSoup
from study import setup, P, norm, net
import pandas as pd
import re
from older import old

ref = {
    "NVDA": [97456850, 94422250, 89240050, 85242150],
    "META": [41185591, 40988091, 36423191, 28374859],
    "AMZN": [47433020, 46961520, 46414620, 43389820],
    "MSFT": [20626063, 17743863, 17152426, 12668301],
    "AAPL": [22053663, 19639292, 16316145, 14546100],
    "GOOGL": [20514693, 19026846, 21992291, 21351091],
    "GOOG": [16907264, 15142045, 13766670, 13254870],
    "AVGO": [6194194, 6845197, 7744887, 9533513],
}
names = [
    "NVIDIA",
    "Meta Platforms",
    "Amazon",
    "Microsoft",
    "Apple",
    "Alphabet Inc Class A",
    "Alphabet Inc Class C",
    "Broadcom",
]


def check(f, q, px, tr):
    h = pd.read_csv(P / "matched.csv")
    dt = ["2024-09-30", "2025-03-31", "2025-09-30", "2026-03-31"]
    ex = pd.DataFrame(ref, index=dt)
    xml = h.pivot(index="date", columns="t", values="q").loc[dt, ex.columns]
    print("xml differences", (xml - ex).where(xml != ex).stack())
    for d in dt:
        text = [
            r.get_text(" ", strip=True)
            for r in BeautifulSoup((P / (f.at[pd.Timestamp(d), "key"] + ".htm")).read_bytes(), "lxml").select("tr")
        ]
        for t, name in zip(ref, names):
            assert any(name.lower() in r.lower() and format(ex.at[d, t], ",") in r for r in text), (d, t)
        a = f.loc[d, "public"]
        b = a + pd.DateOffset(months=12)
        if b <= tr.index[-1]:
            y = net(tr.loc[:b].iloc[-1] / tr.loc[a] - 1)
            v = q.loc[d][q.loc[d] > 0].copy()
            orig = norm(v * px.loc[a, v.index]).dot(y[v.index])
            v.loc[ex.columns] *= ex.loc[d] / xml.loc[d]
            print("HTML sensitivity bp", d, 10000 * (norm(v * px.loc[a, v.index]).dot(y[v.index]) - orig))
    for i, end in [(1, "2025-09-30"), (2, "2026-03-31")]:
        a = f.loc[dt[i], "public"]
        r = px.loc[end] / px.loc[a] - 1
        print(
            a,
            [
                norm(x * px.loc[a, x.index]).dot(r[x.index])
                for _, x in ex.drop(columns="GOOG").iloc[i - 1 : i + 1].iterrows()
            ],
            r.SPY,
            r.QQQ,
        )


def legacy(px, tr):
    # Separate name-based audit. Stop before another series or fund.
    out = []
    for a, body in old():
        d = a["reportDate"]
        text = BeautifulSoup(body, "lxml").get_text(" ", strip=True)
        marker = re.search(r"Fidelity®? Contrafund®? (?:Quarterly|Semi-Annual|Annual|[A-Z][a-z]+ \d)", text)
        if not marker:
            print("no marker", d)
            continue
        text = text[marker.start() :]
        text = text[text.find("Showing Percentage of Net Assets") :].split("TOTAL COMMON STOCKS")[0]
        text = text.split("NET ASSETS - 100%")[0]
        day = px.index[px.index.searchsorted(pd.Timestamp(d), "right") - 1]
        entry = px.index[px.index.searchsorted(pd.Timestamp(a["filingDate"]), "right")]
        val = {}
        for t, n in zip(
            list(ref)[:5] + ["AVGO"], ["NVIDIA", "Facebook", "Amazon.com", "Microsoft", "Apple", "Broadcom"]
        ):
            m = re.search(re.escape(n) + r"[^\d]{0,50}([\d,]+)\s+\$?([\d,]+)", text)
            if not m:
                continue
            qty, v = [int(s.replace(",", "")) for s in m.groups()]
            factor = v * 1000 / qty / px.at[day, t]
            if abs(factor / round(max(1, factor)) - 1) < 0.002:
                val[t] = qty * round(factor)
        if val:
            w = norm(pd.Series(val) * px.loc[entry, list(val)])
            r = net(tr.loc[: entry + pd.DateOffset(months=12)].iloc[-1] / tr.loc[entry] - 1)
            out.append(dict(date=d, n=len(w), entry=entry, excess=w.dot(r[w.index]) - r.SPY, **val))
    print(pd.DataFrame(out)[["date", "n", "excess"]])
    pd.DataFrame(out).to_csv(P / "legacy.csv", index=False)


if __name__ == "__main__":
    f, q, px, tr = setup()
    check(f, q, px, tr)
    legacy(px, tr)
