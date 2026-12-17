"""Post-result source and mechanism diagnostics. No changes to selections."""

from panel import pd, D, px, price, ret, save, out, us, nextday, annual, root
import json

docs = pd.read_csv(out / "candidates.csv")
docs["discard"] = docs.url.str.contains("erccexhibit|d82915dex991", case=False)
real = docs[~docs.discard].copy()


def table(name):
    return pd.read_csv(out / (name + ".csv"))


ev = table("events")
assert len(real) == len(ev) and not real.duplicated(["t", "annual"]).any()
cross = ev.merge(real, left_on=["t", "day"], right_on=["t", "annual"], validate="one_to_one")
rec = []
for r in cross.itertuples():
    day = D(r.date)
    a = us[us.searchsorted(day) - 1]
    b = nextday(day)
    # Anchor only the reaction to 8-K. Trade at the later locked 10-K date.
    x = ret(r.t, a, b) - ret("SPY", a, b)
    rec.append(
        dict(
            t=r.t,
            y=r.y,
            release=r.utc,
            source=r.url,
            tenK=r.day,
            start=r.start,
            lag=(D(r.day) - day).days,
            rx=x,
            ex=r.ex,
        )
    )
rec = pd.DataFrame(rec)
save(rec, "timing")
print(
    "reaction", rec.lag.median(), rec.groupby(rec.rx > 0).ex.agg(["count", "mean", "median", lambda v: (v > 0).sum()])
)
# Price alone vs refreshed denominator. Same 36m dates and zero interest.
m = table("membership")
w = table("windows")
res = []
for r in w[(w.h == 36) & (w.g == "A")].itertuples():
    x = m[(m.t == r.t) & (m.y == r.y)].iloc[0]
    d = D(r.d)
    e = D(r.e)
    for rule in ["pure", "all", "spyFirst"]:
        day = None
        for j in [1, 2]:
            k = m[m.y == r.y + j].dropna(subset="date").iloc[0]
            if (
                rule == "spyFirst"
                or (rule == "all" and (m[(m.t == r.t) & (m.y == r.y + j)].pf == "F").any())
                or (rule == "pure" and px[r.t].at[D(k.date), "c"] / px[r.t].at[D(x.date), "c"] > x.ratio)
            ):
                day = D(k.buy)
                break
        delta = (1 + ret(r.t, d, day)) * 0.999**2 * (1 + ret("SPY", day, e)) * 0.9997**2 - 1 - r.net if day else 0
        res.append(dict(y=r.y, t=r.t, rule=rule, day=day, delta=delta, initial=x.pf))
s = pd.DataFrame(res)
save(s, "exit_audit")
for k, v in s.groupby("rule"):
    print(
        k, v.day.count(), v.delta.mean(), v.groupby("y").delta.mean().mean(), v.delta.gt(0).sum(), v.delta.lt(0).sum()
    )
v = s[(s.rule == "pure") & (s.initial == "P")]
print("initial pass", len(v), v.day.count(), v.delta.mean(), v.groupby("y").delta.mean().mean())
# Diagnostic matched 36m realization and stock returns.
p = w[(w.h == 36) & (w.g == "A")].merge(m[["t", "y", "real", "required", "projection", "multiple"]], on=["t", "y"])
p["surplus"] = p.real / p.required - 1
print(p.groupby(["pf", "hit"])[["surplus", "ex"]].median())
print(p[p.hit == 1][["t", "y", "pf", "surplus", "ex"]].round(3))
# KRX dates. Ex-dividend check compares adjustment ratios, never adds to adjusted close.
for day in ["2022-10-28", "2024-03-20"]:
    d = D(day)
    e = nextday(d + pd.DateOffset(years=1) - pd.Timedelta(1, "d"), px["069500.KS"].index)
    t = "069500.KS"
    a = json.loads((root / (t + ".px")).read_bytes())["chart"]["result"][0]
    div = {pd.to_datetime(r["date"], unit="s").normalize(): r["amount"] for r in a["events"]["dividends"].values()}
    yrs = [(j, x) for j, x in div.items() if d < j <= e]
    print(
        "KR",
        d,
        e,
        price(t, d, "c"),
        price(t, e, "c"),
        ret(t, d, e),
        [(str(j.date()), x, price(t, j, "c")) for j, x in yrs],
    )
    print("once, cash", (price(t, e, "c") + sum(x for j, x in yrs)) / price(t, d, "c") - 1)
for t in ["META", "COST", "MSFT", "PYPL"]:
    x = table("cases").query("t==@t").iloc[0]
    r = annual[(annual.t == t) & (annual.end.dt.year == dict(META=2022, COST=2022, MSFT=2022, PYPL=2021)[t])].iloc[0]
    for k in [0.08, 0.10, 0.12]:
        # 5y FCF/share expansion then 3% terminal. No separate net-cash allocation.
        def val(g):
            return r.fps * (
                sum(((1 + g) / (1 + k)) ** i for i in range(1, 6)) + ((1 + g) / (1 + k)) ** 5 * 1.03 / (k - 0.03)
            )

        lo, hi = -0.99, 3
        for _ in range(75):
            mid = (lo + hi) / 2
            if val(mid) < x.close:
                lo = mid
            else:
                hi = mid
        print("dcf", t, k, round(r.fps, 3), round(mid * 100, 2))
# Matched alternatives and tax stresses for known examples only.
for r in table("cases").itertuples():
    if r.b != "069500.KS":
        continue
    d = D(r.buy)
    e = D(r.end12)

    def cash(t):
        a = json.loads((root / (t + ".px")).read_bytes())["chart"]["result"][0]
        div = sum(
            v["amount"]
            for v in a.get("events", {}).get("dividends", {}).values()
            if d < pd.to_datetime(v["date"], unit="s").normalize() <= e
        )
        etf = t in ["069500.KS", "091160.KS"]
        sell = 0.0003 if etf else 0.001 + (0.002 if e.year == 2023 else 0.0015)
        buy = 0.0003 if etf else 0.001
        return (price(t, e, "c") * (1 - sell) + div * (1 - 0.154)) / (price(t, d, "c") * (1 + buy)) - 1

    print("cash KR", r.t, r.buy, cash(r.t), cash(r.b), cash(r.t) - cash(r.b))
x = table("cases")
for t, pes in [
    ("META", [15, 20, 25]),
    ("NVDA", [25, 35, 45]),
    ("PYPL", [18, 24, 30]),
    ("COST", [25, 35, 45]),
    ("MSFT", [20, 25, 30]),
    ("MU", [10, 15, 20]),
]:
    p = x[x.t == t].iloc[-1].close
    print("reverse", t, [(k, [round(p * (1 + k) ** 3 / pe, 2) for pe in pes]) for k in [0.08, 0.12]])
# Fix exposure to initial eligible names only. Actual post-entry P/FCF multiple.
for t, y in [("CRM", 2023), ("AAPL", 2019), ("INTC", 2019)]:
    v = m[(m.t == t) & (m.y == y)].iloc[0]
    z = w[(w.t == t) & (w.y == y) & (w.h == 36)].iloc[0]
    print("exit multiple", t, px[t].at[D(z.e), "c"] / v.real, v.multiple)
