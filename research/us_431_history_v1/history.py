from pathlib import Path
import sys, numpy as np, pandas as pd

sys.path.insert(0, str(Path("previous").resolve()))
from signal_lab import score, select, bounds
from engine import normalize, taxable
from metrics import irr, longest

ETFS = ["SPY", "QQQ", "SPMO"]
RULES = ["full", "eligible", "cap0", "cap1", "score0", "score1", "limit0", "limit1"]
ERAS = [(1995, 1999), (2000, 2002), (2003, 2006), (2007, 2009), (2010, 2014), (2015, 2019)]
PAIRS = [("score1", "limit1"), ("cap0", "eligible"), ("cap1", "cap0"), ("score1", "cap1"), ("score1", "score0")]


def save(name, a):
    pd.DataFrame(a).to_csv("result/" + name + ".csv", index=False, float_format="%.10g")


def adj(p, d, tax=0):
    return ((p + d * (1 - tax)) / p.shift()).fillna(1).cumprod()


def growth(r, bad, loss):
    return np.where(bad & loss, 0, r)


def industry(codes):
    g = pd.read_csv("../ix/gics")
    m = dict(zip(g.Symbol.str.replace(".", "-", regex=False), g["GICS Sector"]))
    return pd.factorize(np.array([m.get(t.removeprefix("W:").replace("_", "-"), "unknown") for t in codes]))[
        0
    ], np.array([t.removeprefix("W:").replace("_", "-") not in m for t in codes])


def cash_tax(v, basis, fx, gain, fee, spread):
    gross = v.sum() * fx * (1 - fee)
    margin = gross - basis.sum()
    bill = 0.22 * max(0, gain - 2500000)
    if not bill:
        return v, basis, 0
    # Proportional sale to pay tax. Sale gain is included in the closing tax year.
    den = gross * (1 - spread) - 0.22 * margin
    if den <= bill:
        raise ValueError("tax exhausts account")
    f = bill / den
    return v * (1 - f), basis * (1 - f), gross * (1 - spread) * f


def annual(m, dt, g, inc, plan, fee, dca, dates, spread=0.001, writeoff=False):
    fx = m.fx.loc[dt].values
    v = np.zeros(g.shape[1])
    basis = v.copy()
    gain = paid = 0.0
    pay = np.zeros(len(dt) - 1)
    pay[dt[:-1].isin(dates)] = 1e6
    if not dca:
        pay[:] = 0
        pay[0] = 1e8
    for j, x in enumerate(pay):
        old = v.copy()
        total = old.sum() + x * (1 - spread) / fx[j]
        w = plan[j] if j in plan else normalize(old)
        cost = fee * np.abs(w * total - old).sum()
        for _ in range(3):
            cost = fee * np.abs(w * (total - cost) - old).sum()
        v = w * (total - cost)
        sale = np.maximum(old - v, 0)
        released = basis * np.divide(sale, old, out=np.zeros_like(old), where=old > 0)
        gain += sale.sum() * fx[j] * (1 - fee) - released.sum()
        basis += np.maximum(v - old, 0) * fx[j] * (1 + fee) - released + v * inc[j] * fx[j + 1]
        v *= g[j]
        if writeoff:
            basis[g[j] == 0] = 0
        if dt[j + 1].year != dt[j].year and j + 1 < len(pay):
            v, basis, bill = cash_tax(v, basis, fx[j + 1], gain, fee, spread)
            paid += bill
            gain = 0.0
    final = v.sum() * fx[-1] * (1 - fee)
    bill = 0.22 * max(gain + final - basis.sum() - 2.5e6, 0)
    wealth = final * (1 - spread) - bill
    return wealth, irr(dt, pay, wealth), paid + bill


class Book:
    def __init__(self):
        self.p = pd.read_pickle("price.pkl").sort_index(axis=1)
        self.days = self.p.index
        self.fx = pd.read_pickle("fx.pkl")
        d = pd.read_pickle("income.pkl").reindex(columns=self.p.columns).fillna(0)
        self.t = adj(self.p, d)
        self.n = adj(self.p, d, 0.15)
        self.inc = (self.n.shift() * 0.85 * d / self.p.shift()).fillna(0).cumsum()
        self.h = pd.read_csv("sample.csv", keep_default_na=False)
        self.c = pd.read_csv("cal.csv", parse_dates=["d", "ref", "public"])
        self.codes = list(self.p.columns) + sorted(set(self.h.code) - set(self.p.columns))
        self.idx = {v: i for i, v in enumerate(self.codes)}
        self.ind, self.unk = industry(self.codes)
        self.me = self.days.to_series().groupby(self.days.to_period("M")).last()
        self.plans = {}
        rows = []
        self.full = {}
        for book in ["I", "V"]:
            self.plans[book] = {k: {} for k in RULES}
            prev = np.zeros(len(self.p.columns), bool)
            cal = self.c[(self.c.book == book) & self.c.key.notna()]
            assert (cal.d.diff().dropna().dt.days < 200).all()
            for j, r in enumerate(cal.itertuples()):
                d = r.d
                end = cal.d.iloc[j + 1] if j + 1 < len(cal) else self.days[-1]
                assert r.public <= r.ref < d and r.age <= 365
                h = self.h[self.h.key == r.key]
                w = np.zeros(len(self.codes))
                for x in h.itertuples():
                    w[self.idx[x.code]] += x.w
                assert np.isclose(w.sum(), 1)
                self.full[book, d] = w
                x = w[: len(self.p.columns)]
                s = score(self, x, r.ref)
                target = {"full": w, "eligible": normalize(x * (s > 0))}
                for buf in [0, 1]:
                    mask = select(s, prev, buf)
                    if buf:
                        prev = mask
                    base = normalize(x * mask)
                    raw = normalize(base * s)
                    lim = bounds(raw, base, None)
                    assert lim is not None and lim.max() < 0.090001
                    for name, v in [("cap", base), ("score", raw), ("limit", lim)]:
                        target[name + str(buf)] = v
                p0 = self.p.loc[d].isna().values
                p1 = self.p.loc[end].isna().values
                unmatched = w[len(x) :].sum()
                for name, v in target.items():
                    self.plans[book][name][d] = np.pad(v, (0, len(w) - len(v)))
                rows.append(
                    dict(
                        book=book,
                        trade=d,
                        end=end,
                        key=r.key,
                        ref=r.ref,
                        public=r.public,
                        age=r.age,
                        n=len(h),
                        mapped=(~h.code.str.startswith("?")).sum(),
                        unmapped=unmatched,
                        priced=w[: len(x)][~p0].sum(),
                        unpriced=unmatched + x[p0].sum(),
                        scored=(s > 0).sum(),
                        scored_weight=x[s > 0].sum(),
                        selected=mask.sum(),
                        lost_price=x[~p0 & p1].sum(),
                        score1_unpriced=target["score1"][p0].sum(),
                        score1_unresolved=target["score1"][~p0 & p1].sum(),
                        limit1_unresolved=target["limit1"][~p0 & p1].sum(),
                    )
                )
        cov = pd.DataFrame(rows).merge(
            pd.read_csv("snap.csv")[
                [
                    "key",
                    "reportDate",
                    "acceptanceDateTime",
                    "filingDate",
                    "form",
                    "value",
                    "target",
                    "gap",
                    "url",
                    "sha256",
                ]
            ],
            on="key",
        )
        save("coverage", cov)
        both = []
        for (k, t), x in self.full.items():
            if k == "I" and ("V", t) in self.full:
                v = self.full["V", t]
                n = len(self.p.columns)
                common = (x[:n] > 0) & (v[:n] > 0)
                both.append(
                    dict(
                        trade=t,
                        common=common.sum(),
                        common_w_I=x[:n][common].sum(),
                        common_w_V=v[:n][common].sum(),
                        half_L1=0.5 * abs(x - v).sum(),
                        half_L1_common=0.5 * abs(normalize(x[:n][common]) - normalize(v[:n][common])).sum(),
                    )
                )
        save("overlap", both)
        for k in ETFS:
            v = np.zeros(len(self.codes))
            v[self.idx[k]] = 1
            self.plans[k] = {k: {self.p[k].first_valid_index(): v}}

    def plan(self, book, name, t):
        targets = self.plans[book][name]
        d = max(x for x in targets if x <= t)
        f = self.t.loc[t].values / self.t.loc[d].values
        first = normalize(targets[d] * np.pad(f, (0, len(self.codes) - len(f)), constant_values=1))
        return {t: first, **{x: v for x, v in targets.items() if x > t}}


class PathRun:
    def __init__(self, m, book, t):
        self.m = m
        self.t = t
        self.month = pd.DatetimeIndex(sorted({t, *m.me[m.me > t].tolist()}))
        self.dt = pd.DatetimeIndex(sorted({*self.month, *[x for x in m.plans[book]["full"] if x > t]}))
        self.loc = self.dt.get_indexer(self.month)

        def data(a, fill):
            return np.pad(a.loc[self.dt].values, ((0, 0), (0, len(m.codes) - len(m.p.columns))), constant_values=fill)

        g = data(m.t, 1)
        n = data(m.n, 1)
        self.r = g[1:] / g[:-1]
        self.g = n[1:] / n[:-1]
        self.div = np.diff(data(m.inc, 0), axis=0) / n[:-1]
        bad = np.isnan(data(m.p, np.nan))
        self.bad = bad[1:] | bad[:-1]

    def run(self, book, name, drop=(), loss=False, taxes=False):
        m = self.m
        plan = {self.dt.get_loc(k): v.copy() for k, v in m.plan(book, name, self.t).items()}
        fee = 0.0003 if name in ETFS else 0.001
        cols = len(m.codes)
        con = np.zeros(cols)
        turn = names = peak = sector = unknown = 0
        w = plan[0]
        hist = np.ones((len(self.dt), 3))
        rates = np.array([0, fee, fee * 2])
        for i, r in enumerate(self.r):
            cut = 0.0
            if i in plan:
                v = plan[i]
                v[list(drop)] = 0
                w2 = normalize(v)
                if i:
                    cut = np.abs(w2 - w).sum()
                    turn += cut
                    names += w2[w == 0].sum() + w[w2 == 0].sum()
                w = w2
            peak = max(peak, w.max())
            unknown = max(unknown, w[m.unk].sum())
            sector = max(sector, np.bincount(m.ind, weights=w * (~m.unk)).max())
            y = growth(r, self.bad[i], loss)
            con += hist[i, 0] * w * (y - 1)
            h = w @ y
            hist[i + 1] = hist[i] * h * (1 - rates * cut)
            if h <= 0:
                raise ValueError("depleted")
            w = w * y / h
        assert np.isclose(con.sum(), hist[-1, 0] - 1)
        hist[1:] /= 1 + rates
        hist[-1] *= 1 - rates
        path = hist[self.loc]
        lr = np.diff(np.log(path), axis=0)
        yrs = (self.dt[-1] - self.t).days / 365.25
        z = dict(
            start=self.t,
            end=self.dt[-1],
            months=len(lr),
            gross=path[-1, 0],
            net=path[-1, 1],
            double=path[-1, 2],
            cagr=path[-1, 1] ** (1 / yrs) - 1,
            turnover=turn / 2 / yrs,
            replacement=names / 2 / yrs,
            retarget=(turn - names) / 2 / yrs,
            peak_stock=peak,
            sector_lower=sector,
            unknown_sector=unknown,
            **risk(lr[:, 1]),
        )
        tax = []
        if taxes:
            assert m.fx.loc[self.dt].notna().all()
            used = np.flatnonzero(np.array(list(plan.values())).sum(0) > 0)
            trim = {k: v[used] for k, v in plan.items()}
            for mult in (1, 2):
                for dca in (False, True):
                    args = (
                        m,
                        self.dt,
                        self.g[:, used],
                        self.div[:, used],
                        trim,
                        fee * mult,
                        dca,
                        self.month,
                        0.001 * mult,
                    )
                    x, y = taxable(*args)
                    a, b, c = annual(*args)
                    tax.append(
                        dict(
                            mult=mult,
                            account="monthly" if dca else "lump",
                            final_tax_krw=x,
                            final_irr=y,
                            annual_tax_krw=a,
                            annual_irr=b,
                            timing_drag=x - a,
                            taxes_paid=c,
                        )
                    )
        return z, lr, con, tax


def risk(log):
    w = np.exp(np.r_[0, log.cumsum()])
    dd = w / np.maximum.accumulate(w) - 1
    t = dd.argmin()
    re = np.where(dd[t:] >= 0)[0]
    return dict(
        mdd=dd.min(),
        recovery=int(re[0]) if len(re) else None,
        underwater=longest(dd < 0),
        vol=np.expm1(log).std(ddof=1) * 12**0.5,
    )


def paired(a, b, partial):
    v = a - b
    n = len(v)
    diff = v[:, 1]
    rng = np.random.default_rng(431)
    ix = (rng.integers(n, size=(5000, (n + 11) // 12))[:, :, None] + np.arange(12)) % n
    boot = diff[ix.reshape(5000, -1)[:, :n]].mean(1) * 12
    avg = diff.mean() * 12
    lo, hi = np.quantile(boot, [0.025, 0.975])
    p = (1 + (np.abs(boot - avg) >= abs(avg)).sum()) / 5001
    w = np.exp(np.r_[0, diff.cumsum()])
    rec = dict(
        gross_log_pa=v[:, 0].mean() * 12,
        net_log_pa=avg,
        double_log_pa=v[:, 2].mean() * 12,
        cost_effect=(v[:, 1] - v[:, 0]).mean() * 12,
        lo=lo,
        hi=hi,
        p=p,
        tracking_error=(np.expm1(a[:, 1]) - np.expm1(b[:, 1])).std(ddof=1) * 12**0.5,
        relative_lag=longest(w < np.maximum.accumulate(w)),
    )
    for k in (36, 60):
        d = diff[int(partial) :]
        rec[f"windows{k}"] = max(0, len(d) - k + 1)
        rec[f"independent_max{k}"] = len(d) // k
        if len(d) >= k:
            rec[f"win{k}"] = (np.convolve(d, np.ones(k), "valid") > 0).mean()
    return rec
