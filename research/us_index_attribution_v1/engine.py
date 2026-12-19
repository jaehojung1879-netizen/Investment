import pandas as pd, numpy as np
from metrics import risk, compare, save, holm, irr
from data_io import load, funds


class Market:
    def __init__(self):
        h, data = load()
        self.h = h
        self.days = data["SPY"].index
        self.months = self.days.to_series().groupby(self.days.to_period("M")).last().values
        self.codes = np.array(sorted(set(h.code) | set(funds)))
        self.num = {x: i for i, x in enumerate(self.codes)}
        self.fx = data["KRW=X"].p.reindex(self.days, method="ffill")
        ix = self.days[self.days >= "2018"]
        self.p = pd.DataFrame({k: q.p for k, q in data.items()}, index=ix).reindex(columns=self.codes)
        self.p.loc[:"2020-03-31", "HWM"] = np.nan
        div = pd.DataFrame({k: q.d for k, q in data.items()}, index=ix).reindex(columns=self.codes).fillna(0)
        prev = self.p.shift()
        self.total = ((self.p + div) / prev).fillna(1).cumprod()
        self.net = ((self.p + 0.85 * div) / prev).fillna(1).cumprod()
        self.div = (self.net.shift() * 0.85 * div / prev).fillna(0).cumsum()
        self.books = {}
        rows = []
        for (k, d), g in h.groupby(["fund", "date"]):
            f = g.filed.iloc[0]
            obs = self.days[self.days <= d][-1]
            pub = self.days[self.days > f][0]
            w = np.zeros(len(self.codes))
            for x in g.itertuples():
                w[self.num[x.code]] += x.val
            w /= w.sum()
            missing = self.p.loc[obs].isna().values
            rows.append(
                dict(
                    fund=k,
                    report=d,
                    filed=f,
                    accession=g.accession.iloc[0],
                    public=pub.date(),
                    lag=(pub - pd.Timestamp(d)).days,
                    n=len(g),
                    equity_pct=g.pct.sum(),
                    missing_n=(missing & (w > 0)).sum(),
                    missing_weight=w[missing].sum(),
                )
            )
            self.books.setdefault(k, []).append((obs, pub, w))
        save("coverage", rows)

    def latest(self, k, t, vis):
        rows = [x for x in self.books[k] if x[vis] <= t]
        return rows[-1] if rows else None

    def dates(self, t, u, extra=()):
        return pd.DatetimeIndex(sorted(set([t, u] + [pd.Timestamp(x) for x in self.months if t < x < u] + list(extra))))


def normalize(x):
    return x / x.sum()


def weights(w, scheme):
    return normalize((w > 0).astype(float)) if scheme == "equal" else w.copy()


def move(mode, orig, live, previous, now):
    if mode == "A":
        return live
    if mode == "B":
        return orig
    if mode == "C":
        ok = (orig > 0) & (now > 0)
        if not ok.any():
            return live
        return np.where(ok, normalize(now * ok) * live[ok].sum(), live)
    if mode == "D":
        sold = (previous > 0) & (now == 0)
        new = (now > 0) & (previous == 0)
        kept = live * (~sold)
        if not new.any():
            return normalize(kept)
        return kept + live[sold].sum() * normalize(now * new)
    return now


def taxable(m, dt, g, inc, plan, fee, dca, dates, spread=None):
    fx = m.fx.loc[dt].values
    v = np.zeros(g.shape[1])
    basis = v.copy()
    gain = tax = 0.0
    pay = np.zeros(len(dt) - 1)
    pay[dt[:-1].isin(dates)] = 1e6
    if not dca:
        pay[:] = 0
        pay[0] = 1e8
    if spread is None:
        spread = fee
    for j, x in enumerate(pay):
        old = v.copy()
        addition = x * (1 - spread) / fx[j]
        total = old.sum() + addition
        target = plan[j] if j in plan else normalize(old)
        cost = fee * np.abs(target * total - old).sum()
        for _ in range(3):
            cost = fee * np.abs(target * (total - cost) - old).sum()
        v = target * (total - cost)
        sale = np.maximum(old - v, 0)
        released = basis * np.divide(sale, old, out=np.zeros_like(old), where=old > 0)
        gain += sale.sum() * fx[j] * (1 - fee) - released.sum()
        basis += np.maximum(v - old, 0) * fx[j] * (1 + fee) - released + v * inc[j] * fx[j + 1]
        v *= g[j]
        if dt[j + 1].year != dt[j].year:
            tax += 0.22 * max(gain - 2.5e6, 0)
            gain = 0.0
    final = v.sum() * fx[-1] * (1 - fee)
    tax += 0.22 * max(gain + final - basis.sum() - 2.5e6, 0)
    wealth = final * (1 - spread) - tax
    return wealth, irr(dt, pay, wealth) if wealth > 0 else None


class Period:
    def __init__(self, m, t, u, extra=()):
        self.m = m
        self.dates = m.dates(t, u)
        self.dt = m.dates(t, u, extra)
        self.loc = self.dt.get_indexer(self.dates)
        self.n = len(self.dates) - 1

        def get(a):
            return a.loc[self.dt].values

        z = get(m.total)
        self.ret = z[1:] / z[:-1] - 1
        z = get(m.net)
        self.g = z[1:] / z[:-1]
        self.inc = np.diff(get(m.div), axis=0) / z[:-1]
        self.bad = np.isnan(get(m.p))
        self.bench = {}
        for k in ["SPY", "QQQ", "SPMO"]:
            v = get(m.total)[self.loc, m.num[k]]
            r = v[1:] / v[:-1] - 1
            r[0] = (1 + r[0]) / 1.0003 - 1
            r[-1] = (1 + r[-1]) * 0.9997 - 1
            self.bench[k] = r

    def run(self, targets, mode="E", tax=False, stress=False, drop=()):
        m = self.m
        orig = targets[0].copy()
        if drop:
            orig[list(drop)] = 0
            orig = normalize(orig)
        w = prev = orig
        gross = net = double = 1.0
        hist = [net]
        con = np.zeros(len(w))
        turn = replace = newpl = oldpl = exitpl = 0
        plan = {}
        enter = np.zeros(len(w), bool)
        worst = 0.0
        hhi = []
        top = []
        since = np.zeros(len(w))
        for i, r in enumerate(self.ret):
            fee = 0
            if i in targets:
                now = targets[i].copy()
                if drop:
                    now[list(drop)] = 0
                    now = normalize(now)
                if i:
                    new = move(mode, orig, w, prev, now)
                    fee = np.abs(new - w).sum()
                    turn += fee
                    replace += new[w == 0].sum() + w[new == 0].sum()
                    enter = (new > 0) & (w == 0)
                    exitpl += since[(new == 0) & (w > 0)].sum()
                    since = np.zeros(len(w))
                    w = new
                if i == 0 or mode != "A":
                    plan[i] = w
                prev = now
            bad = self.bad[i] | self.bad[i + 1]
            worst = max(worst, w[bad].sum())
            if stress:
                r = np.where(bad, -1, r)
            hhi.append(w @ w)
            top.append(w.max())
            last = gross * w * r
            con += last
            since += last
            newpl += last[enter].sum()
            oldpl += last[~enter].sum()
            growth = 1 + w @ r
            gross *= growth
            net *= growth * (1 - 0.001 * fee)
            double *= growth * (1 - 0.002 * fee)
            w = w * (1 + r) / growth
            hist.append(net)
        assert abs(con.sum() + 1 - gross) < 1e-7
        net *= 0.999 / 1.001
        double *= 0.998 / 1.002
        series = np.array(hist)[self.loc]
        series[1:] /= 1.001
        series[-1] *= 0.999
        returns = series[1:] / series[:-1] - 1
        result = dict(
            gross=gross,
            net=net,
            double=double,
            one_way_pa=turn * 6 / self.n,
            names_pa=replace * 6 / self.n,
            retarget_pa=(turn - replace) * 6 / self.n,
            max_unpriced=worst,
            mean_hhi=np.mean(hhi),
            peak_weight=max(top),
            entry_pl=newpl,
            continuing_pl=oldpl,
            last_interval_exit_pl=exitpl,
            **risk(returns),
        )
        if tax:
            for mult in (1, 2):
                for dca in [False, True]:
                    tag = "dca" if dca else "lump"
                    result[f"{tag}_krw{mult}"], result[f"{tag}_irr{mult}"] = taxable(
                        m, self.dt, self.g, self.inc, plan, 0.001 * mult, dca, self.dates
                    )
        return result, returns, con


def cohorts(m):
    rows = []
    miss = []
    top = []
    pair = []
    flash = []
    effects = []
    for k, book in m.books.items():
        for vis in [0, 1]:
            for cur, nxt in zip(book, book[1:]):
                t, u = cur[vis], nxt[vis]
                a = m.total.loc[u].values / m.total.loc[t].values - 1
                w = cur[2]
                b = {"IVV": "SPY", "QQQM": "QQQ"}.get(k, k)
                flash.append(
                    dict(
                        fund=k,
                        clock=vis,
                        start=t.date(),
                        end=u.date(),
                        n=(w > 0).sum(),
                        missing=w[m.p.loc[t].isna() | m.p.loc[u].isna()].sum(),
                        basket=w @ a,
                        etf=a[m.num[b]],
                        active=w @ a - a[m.num[b]],
                    )
                )
            for year in range(2019, 2026):
                t = m.days[m.days.year == year][-1]
                base = m.latest(k, t, vis)
                for horizon in (12, 36, 60):
                    meta = dict(fund=k, clock=vis, year=year, months=horizon)
                    if base is None or year + horizon // 12 > 2025:
                        miss.append(dict(**meta, reason="no_snapshot" if base is None else "immature"))
                        continue
                    u = m.days[m.days.year == year + horizon // 12][-1]
                    p = Period(m, t, u)
                    assert p.n == horizon
                    obs = {i: m.latest(k, d, vis)[2] for i, d in enumerate(p.dt[:-1]) if i % 3 == 0}
                    for scheme in ["equal", "reported", "top10"]:
                        targets = {i: weights(a, scheme) for i, a in obs.items()}
                        if scheme == "top10":
                            x = targets[0].copy()
                            x[x.argsort()[:-10]] = 0
                            targets[0] = normalize(x)
                        data = {}
                        for mode in "AB" if scheme == "top10" else "ABCDE":
                            key = dict(**meta, scheme=scheme, mode=mode)
                            used = {**obs, 0: targets[0]} if mode == "C" else targets
                            record, r, con = p.run(used, mode, tax=vis == 1 and scheme != "top10")
                            if record["max_unpriced"] > 0:
                                record["loss_at_first_gap"] = p.run(used, mode, stress=True)[0]["net"]
                            else:
                                record["loss_at_first_gap"] = record["net"]
                            data[mode] = record
                            if mode in "ABE":
                                combined = con.copy()
                                combined[m.num["GOOGL"]] += combined[m.num["GOOG"]]
                                combined[m.num["GOOG"]] = 0
                                ix = combined.argsort()[::-1][:3]
                                for j in [1, 3]:
                                    drop = list(ix[:j])
                                    if m.num["GOOGL"] in drop:
                                        drop.append(m.num["GOOG"])
                                    record["drop" + str(j)] = p.run(targets, mode, drop=drop)[0]["net"]
                                top.append(
                                    dict(
                                        **key,
                                        companies="|".join(m.codes[ix]),
                                        first_pl=combined[ix[0]],
                                        three_pl=combined[ix].sum(),
                                    )
                                )
                            rows.append(dict(**key, source=base[0].date(), initial_n=(targets[0] > 0).sum(), **record))
                            if vis and scheme != "top10":
                                for b, v in p.bench.items():
                                    pair.append(dict(**key, bench=b, **compare(r, v)))
                        if scheme != "top10":
                            for cost in ["gross", "net", "double", "loss_at_first_gap"]:
                                a, b, c, d, e = (data[i][cost] for i in "ABCDE")
                                effects.append(
                                    dict(
                                        **meta,
                                        scheme=scheme,
                                        cost=cost,
                                        hold=a - 1,
                                        restore=b - a,
                                        update=c - a,
                                        replace=d - a,
                                        interaction=e - d - b + a,
                                        total=e - 1,
                                    )
                                )
    holm(pair)
    for name, x in [
        ("cohorts", rows),
        ("incomplete", miss),
        ("leaders", top),
        ("direct_paired", pair),
        ("flash", flash),
        ("effects", effects),
    ]:
        save(name, x)


if __name__ == "__main__":
    cohorts(Market())
