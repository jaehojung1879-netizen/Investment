"""Compute the four locked comparisons, no production dependencies."""

from panel import pd, np, panel, save, px, ret, exitday, us, nextday, members, metric, sig, spl


def net(r, c=0.001):
    return (1 + r) * (1 - c) ** 2 - 1


def tax(r):
    return r - 0.22 * np.maximum(r, 0)


def risk(path):
    dd = path / path.cummax() - 1
    trough = dd.idxmin()
    peak = path.loc[:trough].idxmax()
    x = path.loc[trough:]
    recovered = x[x >= path[peak]]
    return dict(
        mdd=dd.min(),
        peak=peak,
        trough=trough,
        recoveryDays=(recovered.index[0] - trough).days if len(recovered) else np.nan,
    )


def path(t, d, e):
    p = px[t].loc[d:e, "a"]
    return p / p.iloc[0]


bench = ["SPY", "QQQ", "SPMO", "DIA"]
u = panel[panel.status == "eligible"].copy()
u["momentum"] = u.groupby("y").mom.rank(ascending=False, method="first") <= np.ceil(
    u.groupby("y").t.transform("size") / 2
)
rows = []
events = []
swaps = []
for r in u.itertuples():
    t, y, d = r.t, r.y, r.buy
    assert r.filed < r.date < d and r.date == sig(y)
    for h in [6, 12, 24, 36, 48, 60]:
        e = exitday(y, h)
        if pd.isna(e):
            continue
        raw = ret(t, d, e)
        n = net(raw)
        x = dict(
            t=t,
            y=y,
            h=h,
            d=d,
            e=e,
            g=r.g,
            pf=r.pf,
            sec=r.sec,
            strict=r.strict,
            ratio=r.ratio,
            momentum=r.momentum,
            mkt=r.mkt,
            hit=r.hit,
            gross=raw,
            net=n,
            cagr=(1 + n) ** (12 / h) - 1,
            sector=net(ret(r.sec, d, e), 0.0003),
            action=any(d < z <= e and a % 1 != 0 for z, a in spl[t].items()),
        )
        for b in bench:
            x[b] = net(ret(b, d, e), 0.0003)
        x.update(
            ex=n - x["SPY"],
            sectorEx=n - x["sector"],
            taxEx=tax(n) - tax(x["SPY"]),
            doubleEx=net(raw, 0.002) - net(ret("SPY", d, e), 0.0006),
            **risk(path(t, d, e)),
        )
        rows.append(x)
        if h != 36 or r.g != "A":
            continue
        for rule in ["price", "damage"]:
            sell = None
            for j in [1, 2]:
                k = metric(t, y + j)
                if k.get("pf") == "F" if rule == "price" else k.get("breaks", False):
                    sell = exitday(y, j * 12)
                    break
            cash = etf = n
            if sell is not None:
                cash = net(ret(t, d, sell))
                etf = (1 + cash) * (1 + net(ret("SPY", sell, e), 0.0003)) - 1
            swaps.append(
                dict(t=t, y=y, rule=rule, when=sell, hold=n, cash=cash, etf=etf, delta=etf - n, dcash=cash - n)
            )
    if r.g == "A" and t in members(r.filed):
        a = us[us.searchsorted(r.filed) - 1]
        b = nextday(r.filed)
        c = nextday(b)
        e = nextday(c + pd.DateOffset(years=1) - pd.Timedelta(days=1))
        rx = ret(t, a, b) - ret("SPY", a, b)
        w = net(ret(t, c, e))
        f = net(ret("SPY", c, e), 0.0003)
        events.append(dict(t=t, y=y, acc=r.acc, day=r.filed, start=c, end=e, rx=rx, net=w, spy=f, ex=w - f))
z = pd.DataFrame(rows)
ev = pd.DataFrame(events).drop_duplicates("acc")
sw = pd.DataFrame(swaps)
assert z.net.notna().all() and ev.rx.notna().all()
for obj, name in [(z, "windows"), (ev, "events"), (sw, "sales")]:
    save(obj, name)
q = z[z.h == 12]


def groups(a):
    return dict(
        A=a[a.g == "A"],
        B=a[a.g == "B"],
        P=a[(a.g == "A") & (a.pf == "P")],
        F=a[(a.g == "A") & (a.pf == "F")],
        EW=a,
        MOM=a[a.momentum],
    )


def summary(x):
    return dict(
        n=len(x),
        years=x.y.nunique(),
        firms=x.t.nunique(),
        avg=x.net.mean(),
        median=x.net.median(),
        win=(x.ex > 0).mean(),
        loss=(x.net < 0).mean(),
        medEx=x.ex.median(),
        meanEx=x.ex.mean(),
        balanced=x.groupby("y").ex.mean().mean(),
        worst=x.mdd.min(),
        medDD=x.mdd.median(),
        unrecovered=x.recoveryDays.isna().sum(),
        days=x.recoveryDays.dropna().median() if x.recoveryDays.notna().any() else np.nan,
        **{b: (x.net - x[b]).mean() for b in ["QQQ", "SPMO", "DIA", "sector"]},
        double=x.doubleEx.mean(),
        tax=x.taxEx.mean(),
        cagr=x.cagr.mean(),
        gross=x.gross.mean(),
        secN=x.sector.notna().sum(),
    )


summarytab = pd.DataFrame([dict(group=k, h=h, **summary(x)) for h, f in z.groupby("h") for k, x in groups(f).items()])
save(summarytab, "summary")
strata = []
for part, tab in [
    ("industry", q.groupby("sec")),
    ("time", q.groupby(q.y >= 2022)),
    ("strict", q.groupby("strict")),
    ("year", q.groupby("y")),
    ("action", q.groupby("action")),
]:
    for label, f in tab:
        for k, x in groups(f).items():
            if len(x):
                strata.append(dict(part=part, label=label, group=k, **summary(x)))
save(pd.DataFrame(strata), "strata")


def byyear(x, col):
    return x.groupby("y")[col].mean()


def compare(a, b, col):
    v = (byyear(a, col) - byyear(b, col)).dropna()
    if not len(v):
        return {}
    rng = np.random.default_rng(292)
    low, high = np.quantile(rng.choice(v, (10000, len(v))).mean(1), [0.025, 0.975])
    return dict(
        years=len(v), avg=v.mean(), median=v.median(), lo=low, hi=high, pos=sum(v > 0), worst=v.min(), best=v.max()
    )


contrasts = []


def contrast(k, a, b, col):
    contrasts.append(
        dict(
            test=k,
            metric=col,
            n1=a[col].count(),
            n0=b[col].count(),
            m1=a[col].mean(),
            m0=b[col].mean(),
            **compare(a, b, col),
        )
    )


allacc = panel[panel.g.notna()]
for v in ["opUp", "fcUp"]:
    contrast("H1", allacc[allacc.g == "A"], allacc[allacc.g == "B"], v)
    contrast("H1 priced", u[u.g == "A"], u[u.g == "B"], v)
for h, w in z.groupby("h"):
    gg = groups(w)
    contrast("H2 " + str(h), gg["P"], gg["F"], "ex")
gg = groups(q)
contrast("H2 realized", gg["P"], gg["F"], "hit")
contrast("H3", ev[ev.rx > 0], ev[ev.rx <= 0], "ex")
for k in ["A", "P"]:
    for other in ["MOM", "EW"]:
        contrast(k + "-" + other, gg[k], gg[other], "ex")
for rate in [0.08, 0.10, 0.12]:
    for mul in [0.8, 1.0, 1.2]:
        a = gg["A"].dropna(subset="ratio")
        mask = a.ratio * mul >= (1 + rate) ** 3 / 1.1**3
        contrast(f"H2 {rate} {mul}", a[mask], a[~mask], "ex")
save(pd.DataFrame(contrasts), "comparisons")
# One annual path per selector. Trading takes place at the next close.
books = []
legs = []
paths = {}
for k in list(gg) + ["CAP"] + bench:
    hist = []
    last = {}
    wealth = 1
    series = []
    for y, frame in q.groupby("y"):
        v = groups(frame).get(k, frame)
        d = frame.d.iloc[0]
        e = frame.e.iloc[0]
        if not len(v):
            continue
        weights = dict(zip(v.t, v.mkt / v.mkt.sum() if k == "CAP" else [1 / len(v)] * len(v)))
        cost = 0.001
        if k in bench:
            weights = {k: 1}
            cost = 0.0003
        old = set(last)
        new = set(weights)
        traded = sum(abs(weights.get(t, 0) - last.get(t, 0)) for t in new | old)
        repl = sum(last[t] for t in old - new)
        both = sum(max(0, last[t] - weights[t]) for t in old & new)
        unit = pd.DataFrame({t: path(t, d, e) * w for t, w in weights.items()})
        assert not unit.isna().any().any() and unit.index.equals(us[(us >= d) & (us <= e)])
        gross = unit.sum(axis=1)
        last = (unit.iloc[-1] / gross.iloc[-1]).to_dict()
        a = wealth * (1 - cost * traded) * gross
        if y == 2025:
            a.iloc[-1] *= 1 - cost
        hist.append(
            dict(
                book=k,
                y=y,
                n=len(new),
                net=a.iloc[-1] / wealth - 1,
                gross=gross.iloc[-1] - 1,
                replace=repl,
                trim=both,
                traded=traded,
            )
        )
        for t, w in weights.items():
            legs.append(dict(book=k, t=t, y=y, contrib=wealth * (unit[t].iloc[-1] - w)))
        wealth = a.iloc[-1]
        series.append(a)
    books.extend(hist)
    if len(hist) == 10:
        p = pd.concat(series)
        p = p[~p.index.duplicated(keep="last")]
        p.iloc[0] = 1
        paths[k] = p
books = pd.DataFrame(books)
save(books, "books")
save(pd.DataFrame(legs), "contributions")
port = []
for k, p in paths.items():
    a = books[books.book == k]
    r = a.net.to_numpy()
    c = p.iloc[-1] ** 0.1 - 1
    s = paths["SPY"]
    sr = books[books.book == "SPY"].net.to_numpy()
    m = pd.DataFrame(dict(f=p, s=s)).resample("ME").last().pct_change().dropna()
    m = m.iloc[:-1]
    port.append(
        dict(
            book=k,
            cagr=c,
            avg=r.mean(),
            annEx=c - (s.iloc[-1] ** 0.1 - 1),
            arith=(r - sr).mean(),
            compound=c - (s.iloc[-1] ** 0.1 - 1) - (r - sr).mean(),
            win=sum(r > sr),
            loss=sum(r < 0),
            replace=a["replace"].sum() / 9,
            trim=a.trim.sum() / 9,
            tax=(1 + tax(p.iloc[-1] - 1)) ** 0.1 - 1,
            beta=m.cov().iloc[0, 1] / m.s.var(),
            up=m[m.s > 0].f.mean(),
            down=m[m.s < 0].f.mean(),
            **risk(p),
        )
    )
save(pd.DataFrame(port), "paths")
save(pd.DataFrame(paths).rename_axis("date").reset_index(), "nav")
# Same initial A, same entry+exit costs, switch or reconstitute.
co = []
for y, w in sw[sw.rule == "price"].groupby("y"):
    b = books[(books.book == "A") & books.y.between(y, y + 2)]
    if len(b) == 3:
        reset = (1 + b.gross).prod() * (1 - 0.001) ** 2 * (1 - 0.001 * b.traded.iloc[1:]).prod() - 1
        co.append(
            dict(
                y=y,
                n=len(w),
                hold=w.hold.mean(),
                reset=reset,
                delta=reset - w.hold.mean(),
                spy=net(ret("SPY", exitday(y, 0), exitday(y, 36)), 0.0003),
            )
        )
save(pd.DataFrame(co), "replacement")
print(pd.DataFrame(port).round(4).to_string(index=False))
print(pd.DataFrame(contrasts).round(4).to_string(index=False))
